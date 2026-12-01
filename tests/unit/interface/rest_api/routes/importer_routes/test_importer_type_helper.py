# DataGerry - OpenSource Enterprise CMDB
# Copyright (C) 2026 becon GmbH
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Unit tests for cmdb.interface.rest_api.routes.importer_routes.importer_type_helper

The orchestration layer: parsing the multipart upload, the authorship stamps, the update payload, the
batch runner that assembles the partial report, the two per-entry steps and the persistence side
effects that follow the write. The rules and repairs the steps call are covered by their own modules -
here they are only checked to run, in the right order, with their findings reported. The manager is
stubbed throughout.
"""
import json
from typing import Any

from unittest.mock import MagicMock, patch

import pytest
from flask import Flask, request
from werkzeug.exceptions import HTTPException

from cmdb.models.access_model import ScopeOperation
from cmdb.models.type_model import LEGACY_ACL_KEY, CmdbType, TypeSchemaKey
from cmdb.utils import MAX_JSON_UPLOAD_DEPTH
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.errors.database import DocumentDuplicateKeyError, DocumentNetworkError
from cmdb.errors.manager.types_manager import TypesManagerAlignmentError, TypesManagerInsertError
from cmdb.manager.manager_provider_model import ManagerProvider
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import TypeAlignmentStep
from cmdb.interface.rest_api.routes.importer_routes.importer_type_constants import (
    ACCESS_NOT_IMPORTED_NOTE,
    DEFAULT_TYPE_ICON,
    TypeImportError,
)
from cmdb.interface.rest_api.routes.importer_routes.importer_type_helper import (
    parse_uploaded_types,
    stamp_import_authorship,
    stamp_import_edit,
    build_import_update_payload,
    run_type_import_batch,
    apply_import_create_side_effects,
    apply_import_update_side_effects,
    _templates_the_update_still_claims,
    repaired_structure_error,
    create_type_from_entry,
    insert_refusal_message,
    update_type_from_entry,
)
from tests.utils.ipam_doc_builders import make_type_doc
from tests.utils.type_acl_engine_stub import decide_by_type_access
from tests.utils.type_import_builders import (
    BOOM,
    EXISTING_PUBLIC_ID,
    MISSING_PUBLIC_ID,
    NEW_PUBLIC_ID,
    IMPORTER,
    IMPORTER_GROUP_ID,
    IMPORTER_ID,
    RULES,
    HELPER,
    StubTypesManager,
    StubSectionTemplatesManager,
    no_templates,
    raise_boom,
    ref_section_entry,
    unreachable,
)
# -------------------------------------------------------------------------------------------------------------------- #

# Far past what the JSON parser itself can descend
EXTREME_DEPTH: int = 200_000

# A group other than the importer's, the only one a hidden stored type grants READ
OTHER_GROUP_ID: int = IMPORTER_GROUP_ID + 1

# A render_meta the import rules let through and only CmdbType.from_data refuses: a summary that is no object
UNBUILDABLE_RENDER_META: dict[str, Any] = {'summary': 'not-an-object'}


@pytest.fixture(autouse=True)
def _no_section_dependents():
    """
    Stubs the CmdbType lookup the import's update rules perform, keeping these tests DB-free

    `stored_type_update_blocker` delegates to the same blockers the PUT route aborts with, and two of
    them ask the types collection whether another CmdbType references a section this entry removes.
    That lookup goes through ManagerProvider, which needs an application context; these tests hand
    their managers in explicitly and have none. Patched on the class, which every guard module reads it from, to
    "nothing references it", so the rules the module is actually about are what gets exercised - the reference
    guard has its own suites.
    """
    manager = MagicMock(name='types_manager')
    manager.find.return_value = []

    with patch.object(ManagerProvider, 'get_manager', return_value=manager):
        yield


app = Flask(__name__)


def _raise_on_read(_public_id: int) -> None:
    """Stands in for a manager whose existence read fails."""
    raise RuntimeError(BOOM)


class TestParseUploadedTypes:
    """parse_uploaded_types decodes the upload form field or aborts 400 when it is absent."""

    def test_decodes_uploaded_json_list(self) -> None:
        """A JSON list in the upload field is decoded into Python objects."""
        payload = [{'name': 'first'}, {'name': 'second'}]

        with app.test_request_context(
            '/', method='POST',
            data={'uploadFile': json.dumps(payload)},
            content_type='multipart/form-data',
        ):
            assert parse_uploaded_types(request) == payload

    def test_decodes_empty_list(self) -> None:
        """An empty JSON list is a valid upload and yields no entries."""
        with app.test_request_context(
            '/', method='POST',
            data={'uploadFile': json.dumps([])},
            content_type='multipart/form-data',
        ):
            assert parse_uploaded_types(request) == []

    @pytest.mark.parametrize('form_data', [{}, {'uploadFile': ''}], ids=['absent', 'empty'])
    def test_missing_upload_aborts_400(self, form_data: dict[str, Any]) -> None:
        """A missing or empty upload field aborts with 400."""
        with app.test_request_context('/', method='POST', data=form_data, content_type='multipart/form-data'):
            with pytest.raises(HTTPException) as exc:
                parse_uploaded_types(request)

            assert exc.value.code == 400

    def test_malformed_json_aborts_400(self) -> None:
        """An upload that is not valid JSON is a bad request, not an internal error."""
        with app.test_request_context(
            '/', method='POST',
            data={'uploadFile': '[{"name": '},
            content_type='multipart/form-data',
        ):
            with pytest.raises(HTTPException) as exc:
                parse_uploaded_types(request)

            assert exc.value.code == 400
            assert exc.value.description.startswith('The uploaded data is not valid JSON:')

    @pytest.mark.parametrize('upload', ['[{"a": {"$oid": "zz"}}]', '[{"a": {"$date": "zz"}}]',
                                        '[{"a": {"$numberDecimal": "x"}}]'], ids=['oid', 'date', 'decimal'])
    def test_an_unreadable_extended_json_value_aborts_400(self, upload: str) -> None:
        """A value the BSON hook cannot read is refused like text that is not JSON - never a 500."""
        with app.test_request_context('/', method='POST', data={'uploadFile': upload},
                                      content_type='multipart/form-data'):
            with pytest.raises(HTTPException) as exc:
                parse_uploaded_types(request)

            assert exc.value.code == 400
            assert exc.value.description.startswith('The uploaded data is not valid JSON:')

    @pytest.mark.parametrize('depth', [MAX_JSON_UPLOAD_DEPTH + 1, EXTREME_DEPTH], ids=['past-the-limit', 'extreme'])
    def test_an_upload_nested_too_deeply_aborts_400(self, depth: int) -> None:
        """Refused before any later step walks it recursively - the parser's own RecursionError included."""
        with app.test_request_context('/', method='POST', data={'uploadFile': '[' * depth + ']' * depth},
                                      content_type='multipart/form-data'):
            with pytest.raises(HTTPException) as exc:
                parse_uploaded_types(request)

            assert exc.value.code == 400
            assert exc.value.description == TypeImportError.NESTED_TOO_DEEP.format(limit=MAX_JSON_UPLOAD_DEPTH)

    @pytest.mark.parametrize(
        'payload',
        [{'name': 'single-type'}, 'a string', 42],
        ids=['single-dict', 'string', 'number'],
    )
    def test_non_list_payload_aborts_400(self, payload: Any) -> None:
        """A payload that does not decode to a list is rejected instead of being iterated."""
        with app.test_request_context(
            '/', method='POST',
            data={'uploadFile': json.dumps(payload)},
            content_type='multipart/form-data',
        ):
            with pytest.raises(HTTPException) as exc:
                parse_uploaded_types(request)

            assert exc.value.code == 400
            assert TypeImportError.INVALID_UPLOAD_PAYLOAD.value in exc.value.description


class TestRunTypeImportBatch:
    """run_type_import_batch reports every entry in the shape the object import answers with."""

    def test_counts_the_imported_entries_whose_acl_was_activated(self) -> None:
        """Only imported ones, judged on the upload (before the repair replaced it); named in the summary"""
        activated = {'activated': True, 'groups': {'includes': {'2': ['READ']}}}

        def reset_then_fail_the_third(type_entry: dict[str, Any]) -> str | None:
            type_entry['acl'] = {'activated': False, 'groups': {'includes': {}}}
            return BOOM if type_entry[TypeSchemaKey.NAME.value] == 'third' else None

        report = run_type_import_batch(
            [{TypeSchemaKey.NAME.value: 'first', 'acl': activated},
             {TypeSchemaKey.NAME.value: 'second', 'acl': {'activated': False}},
             {TypeSchemaKey.NAME.value: 'third', 'acl': activated}, 'not-a-type'],
            reset_then_fail_the_third,
        )

        assert report.access_not_imported == 1
        assert report.message.endswith(ACCESS_NOT_IMPORTED_NOTE.format(count=1))

    def test_counts_the_imported_entries(self) -> None:
        """A batch nothing failed in reports the imported count, not the imported types."""
        entries: list[Any] = [
            {TypeSchemaKey.PUBLIC_ID.value: EXISTING_PUBLIC_ID},
            {TypeSchemaKey.PUBLIC_ID.value: NEW_PUBLIC_ID},
        ]

        report = run_type_import_batch(entries, lambda _entry: None)

        assert report.message == 'Imported 2 of 2 types, 0 failed'
        assert report.success_imports == 2
        assert report.failed_imports == []

    def test_failure_carries_the_uploaded_data_and_the_reason(self) -> None:
        """A rejected entry is reported with the data the user uploaded, not with the mutated entry."""
        uploaded: dict[str, Any] = {
            TypeSchemaKey.NAME.value: 'uploaded',
            TypeSchemaKey.PUBLIC_ID.value: EXISTING_PUBLIC_ID,
        }

        def repair_then_fail(type_entry: dict[str, Any]) -> str:
            del type_entry[TypeSchemaKey.PUBLIC_ID.value]
            type_entry[TypeSchemaKey.NAME.value] = 'repaired'

            return BOOM

        report = run_type_import_batch([dict(uploaded)], repair_then_fail)
        (failure,) = report.failed_imports

        assert failure.failed_type == uploaded
        assert failure.errors == [BOOM]

    def test_a_rejected_entry_does_not_discard_its_siblings(self) -> None:
        """Both outcomes end up in the report and the summary states the split."""
        report = run_type_import_batch(
            [{TypeSchemaKey.NAME.value: 'bad'}, {TypeSchemaKey.NAME.value: 'good'}],
            lambda type_entry: BOOM if type_entry[TypeSchemaKey.NAME.value] == 'bad' else None,
        )

        assert report.message == 'Imported 1 of 2 types, 1 failed'
        assert report.success_imports == 1
        assert [failure.failed_type[TypeSchemaKey.NAME.value] for failure in report.failed_imports] == ['bad']

    def test_an_unexpected_error_fails_only_that_entry(self) -> None:
        """An error the per-entry step did not anticipate is reported like any other rejection."""
        def raise_for_the_first(type_entry: dict[str, Any]) -> None:
            if type_entry[TypeSchemaKey.NAME.value] == 'bad':
                raise RuntimeError(BOOM)

            return None

        report = run_type_import_batch(
            [{TypeSchemaKey.NAME.value: 'bad'}, {TypeSchemaKey.NAME.value: 'good'}],
            raise_for_the_first,
        )

        assert report.success_imports == 1
        assert report.failed_imports[0].errors == [
            TypeImportError.UNEXPECTED_IMPORT_ERROR.format(detail=BOOM),
        ]

    @pytest.mark.parametrize('entry', ['not-a-dict', None, 42], ids=['string', 'none', 'number'])
    def test_an_unusable_entry_is_reported_as_provided(self, entry: Any) -> None:
        """An entry that is not a type dictionary is still reported back with its value."""
        report = run_type_import_batch([entry], lambda _entry: TypeImportError.NOT_A_TYPE_ENTRY.value)
        (failure,) = report.failed_imports

        assert failure.failed_type == entry
        assert failure.errors == [TypeImportError.NOT_A_TYPE_ENTRY.value]

    def test_an_empty_upload_reports_nothing(self) -> None:
        """An empty list is a completed batch with no outcomes, not an error."""
        report = run_type_import_batch([], unreachable)

        assert report.message == 'Imported 0 of 0 types, 0 failed'
        assert report.success_imports == 0
        assert report.failed_imports == []

    def test_a_failure_serializes_with_the_type_named_key(self) -> None:
        """The wire contract: a rejected entry is `failed_type`, not the object import's `failed_object`."""
        entry: dict[str, Any] = {TypeSchemaKey.PUBLIC_ID.value: NEW_PUBLIC_ID}

        report = run_type_import_batch(
            [entry, {TypeSchemaKey.NAME.value: 'bad'}],
            lambda type_entry: BOOM if TypeSchemaKey.NAME.value in type_entry else None,
        )
        (failure,) = report.failed_imports

        assert report.success_imports == 1
        assert failure.__dict__ == {'failed_type': {TypeSchemaKey.NAME.value: 'bad'}, 'errors': [BOOM]}


class TestStampImportAuthorship:
    """stamp_import_authorship rewrites an uploaded type's authorship onto the importing user."""

    def test_replaces_the_foreign_authorship(self) -> None:
        """The importing user becomes the author and the foreign edit history is dropped."""
        entry = {
            TypeSchemaKey.AUTHOR_ID.value: 777,
            TypeSchemaKey.EDITOR_ID.value: 888,
            TypeSchemaKey.LAST_EDIT_TIME.value: '2020-01-01T00:00:00',
        }

        stamp_import_authorship(entry, IMPORTER_ID)

        assert entry[TypeSchemaKey.AUTHOR_ID.value] == IMPORTER_ID
        assert entry[TypeSchemaKey.EDITOR_ID.value] is None
        assert entry[TypeSchemaKey.LAST_EDIT_TIME.value] is None

    def test_sets_the_fields_when_the_upload_omits_them(self) -> None:
        """An upload carrying no authorship at all still ends up fully stamped."""
        entry: dict[str, Any] = {}

        stamp_import_authorship(entry, IMPORTER_ID)

        assert entry == {
            TypeSchemaKey.AUTHOR_ID.value: IMPORTER_ID,
            TypeSchemaKey.EDITOR_ID.value: None,
            TypeSchemaKey.LAST_EDIT_TIME.value: None,
        }


class TestStampImportEdit:
    """stamp_import_edit records the importing user as the editor of a replaced type."""

    def test_records_the_importer_as_editor(self) -> None:
        """The editor becomes the importer and the edit time is stamped server-side."""
        entry: dict[str, Any] = {TypeSchemaKey.EDITOR_ID.value: 888}

        stamp_import_edit(entry, IMPORTER_ID)

        assert entry[TypeSchemaKey.EDITOR_ID.value] == IMPORTER_ID
        assert entry[TypeSchemaKey.LAST_EDIT_TIME.value] is not None

    def test_leaves_the_authorship_fields_alone(self) -> None:
        """Unlike the create stamp, this one never touches author_id or creation_time."""
        entry: dict[str, Any] = {
            TypeSchemaKey.AUTHOR_ID.value: 777,
            TypeSchemaKey.CREATION_TIME.value: 'original',
        }

        stamp_import_edit(entry, IMPORTER_ID)

        assert entry[TypeSchemaKey.AUTHOR_ID.value] == 777
        assert entry[TypeSchemaKey.CREATION_TIME.value] == 'original'


class TestBuildImportUpdatePayload:
    """build_import_update_payload drops the fields an import update must not write."""

    def test_omits_the_preserved_fields(self) -> None:
        """The stored-fact fields are absent, so the $set leaves the stored values untouched."""
        instance = CmdbType.from_data(make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'))

        payload = build_import_update_payload(instance)

        assert TypeSchemaKey.AUTHOR_ID.value not in payload
        assert TypeSchemaKey.CREATION_TIME.value not in payload
        assert TypeSchemaKey.VERSION.value not in payload
        assert TypeSchemaKey.SPECIAL_TYPE.value not in payload

    def test_keeps_everything_else(self) -> None:
        """The rest of the type is still written, so an update remains a full replacement."""
        instance = CmdbType.from_data(make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'))

        payload = build_import_update_payload(instance)

        assert payload[TypeSchemaKey.PUBLIC_ID.value] == EXISTING_PUBLIC_ID
        assert payload[TypeSchemaKey.NAME.value] == 'imported-type'
        assert 'fields' in payload


class TestCreateTypeFromEntry:
    """create_type_from_entry assigns a server-side public_id and reports failures as messages."""

    def test_locked_special_type_is_rejected_without_consuming_a_public_id(self) -> None:
        """A blocked entry is reported before any id is assigned, so the counter is not advanced."""
        entry = make_type_doc(0, 'imported-ipam-type', special_type='SUBNET')
        types_manager = StubTypesManager()

        result = create_type_from_entry(entry, types_manager, no_templates(), IMPORTER, ipam_locked=True)

        assert result == TypeImportError.SPECIAL_TYPE_NOT_LICENSED.format(special_type='SUBNET')
        assert not types_manager.inserted
        # the uploaded id is dropped up front and no fresh one was assigned - the counter never moved
        assert TypeSchemaKey.PUBLIC_ID.value not in entry

    def test_authorship_is_rewritten_onto_the_importer(self) -> None:
        """The uploaded author/editor ids are replaced, so no id from the source system survives."""
        entry = make_type_doc(0, 'imported-type')
        entry[TypeSchemaKey.AUTHOR_ID.value] = 777
        entry[TypeSchemaKey.EDITOR_ID.value] = 888

        assert create_type_from_entry(entry, StubTypesManager(), no_templates(), IMPORTER) is None
        assert entry[TypeSchemaKey.AUTHOR_ID.value] == IMPORTER_ID
        assert entry[TypeSchemaKey.EDITOR_ID.value] is None
        assert entry[TypeSchemaKey.LAST_EDIT_TIME.value] is None

    def test_inserts_type_and_returns_none(self) -> None:
        """A valid entry is inserted with a freshly assigned public_id and reports no error."""
        entry = make_type_doc(0, 'imported-type')
        entry.pop('public_id')
        types_manager = StubTypesManager()

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert entry['public_id'] == NEW_PUBLIC_ID
        assert len(types_manager.inserted) == 1

    def test_the_reserved_id_is_not_raised_again(self) -> None:
        """The import draws every type's id from the counter, so its insert tells the manager so"""
        types_manager = StubTypesManager()

        entry = make_type_doc(0, 'imported-type')

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert types_manager.inserted_from_counter == [True]

    def test_public_id_from_upload_is_overwritten(self) -> None:
        """A public_id present in the upload is replaced by the server-assigned one."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager()

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert entry['public_id'] == NEW_PUBLIC_ID

    def test_public_id_assignment_failure_is_reported(self) -> None:
        """A failing public_id assignment is reported instead of aborting the batch."""
        entry = make_type_doc(0, 'imported-type')
        types_manager = StubTypesManager(new_public_id=RuntimeError(BOOM))

        result = create_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        assert result == TypeImportError.PUBLIC_ID_ASSIGNMENT_FAILED.format(detail=BOOM)
        assert not types_manager.inserted

    def test_non_dict_entry_is_reported_without_consuming_an_id(self) -> None:
        """A malformed entry is reported as such, and the public_id counter never moves."""
        types_manager = StubTypesManager()

        assert create_type_from_entry('not-a-dict', types_manager, no_templates(), IMPORTER) \
            == TypeImportError.NOT_A_TYPE_ENTRY.value
        assert not types_manager.inserted

    def test_invalid_type_data_is_reported(self) -> None:
        """An entry that cannot be built into a CmdbType is reported like on the update path."""
        # named (so the name rules pass) but with an unusable summary, which only CmdbType.from_data rejects
        result = create_type_from_entry(
            {'name': 'broken', 'render_meta': UNBUILDABLE_RENDER_META}, StubTypesManager(), no_templates(), IMPORTER,
        )

        assert result.startswith('Failed to create a Type instance from the provided data:')

    def test_entry_without_a_name_is_reported(self) -> None:
        """A type carrying no name is rejected before anything is assigned or written."""
        types_manager = StubTypesManager()

        assert create_type_from_entry({}, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.MISSING_TYPE_NAME.value
        assert not types_manager.inserted

    def test_insert_failure_is_reported(self) -> None:
        """A failing insert is reported with the underlying detail."""
        entry = make_type_doc(0, 'imported-type')
        types_manager = StubTypesManager(insert_error=RuntimeError(BOOM))

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.IMPORT_FAILED.format(detail=BOOM)


def _stored_type_granting(monkeypatch: pytest.MonkeyPatch, group_id: int) -> CmdbType:
    """
    The stored type an update addresses, restricted by access rules granting READ to that group alone - the access
    engine answering from those rules

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
        group_id (int): The one group granted READ

    Returns:
        CmdbType: The stored type
    """
    doc = make_type_doc(EXISTING_PUBLIC_ID, 'stored-type')
    decide_by_type_access(monkeypatch, {EXISTING_PUBLIC_ID: {group_id: [ScopeOperation.VIEW]}})

    return CmdbType.from_data(doc)


class TestUpdateRefusesAStoredTypeTheImporterMayNotRead:
    """The stored type's access decides - an uploaded ACL that lets the importer in changes nothing."""

    def test_a_hidden_stored_type_is_reported_and_not_written(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """One failed entry naming the type, no write"""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(stored_type_instance=_stored_type_granting(monkeypatch, OTHER_GROUP_ID))

        result = update_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        assert result == TypeImportError.TYPE_ACCESS_DENIED.format(public_id=EXISTING_PUBLIC_ID)
        assert not types_manager.updated

    def test_an_uploaded_acl_granting_the_importer_does_not_open_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The upload's ACL is never consulted: rewriting the ACL that keeps the caller out is the escalation"""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        entry[LEGACY_ACL_KEY] = {
            'activated': True, 'groups': {'includes': {str(IMPORTER_GROUP_ID): ['READ', 'UPDATE']}},
        }
        types_manager = StubTypesManager(stored_type_instance=_stored_type_granting(monkeypatch, OTHER_GROUP_ID))

        result = update_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        assert result == TypeImportError.TYPE_ACCESS_DENIED.format(public_id=EXISTING_PUBLIC_ID)
        assert not types_manager.updated

    def test_a_stored_type_granting_the_importer_is_written(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The control: the same access rules granting the importer's group let the update through"""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(stored_type_instance=_stored_type_granting(monkeypatch, IMPORTER_GROUP_ID))

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert len(types_manager.updated) == 1


class TestUpdateTypeFromEntry:
    """update_type_from_entry writes once and reads the outcome off the returned UpdateResult."""

    def test_updates_existing_type_and_returns_none(self) -> None:
        """An entry whose update matches a document reports no error."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(matched_count=1)

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert len(types_manager.updated) == 1

    def test_writes_once_without_a_separate_existence_query(self) -> None:
        """Only the update is issued - the outcome comes from matched_count, not a preceding read."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(matched_count=1)

        update_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        # a get_type call would raise AttributeError on this stub, which deliberately has no such method
        assert not hasattr(types_manager, 'get_type')

    def test_locked_special_type_is_rejected_without_writing(self) -> None:
        """A blocked special-type entry is reported and never reaches the update."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-ipam-type', special_type='VLAN')
        types_manager = StubTypesManager(matched_count=1)

        result = update_type_from_entry(entry, types_manager, no_templates(), IMPORTER, ipam_locked=True)

        assert result == TypeImportError.SPECIAL_TYPE_NOT_LICENSED.format(special_type='VLAN')
        assert not types_manager.updated

    def test_importer_is_recorded_as_the_editor(self) -> None:
        """The importing user becomes the editor and the edit time is stamped server-side."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        entry[TypeSchemaKey.EDITOR_ID.value] = 888
        types_manager = StubTypesManager(matched_count=1)

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None

        (_, written), = types_manager.updated
        assert written[TypeSchemaKey.EDITOR_ID.value] == IMPORTER_ID
        assert written[TypeSchemaKey.LAST_EDIT_TIME.value] is not None

    def test_author_and_creation_time_are_never_written(self) -> None:
        """The stored author/creation time survive: an update payload simply omits both fields."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        entry[TypeSchemaKey.AUTHOR_ID.value] = 777
        types_manager = StubTypesManager(matched_count=1)

        update_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        (_, written), = types_manager.updated
        assert TypeSchemaKey.AUTHOR_ID.value not in written
        assert TypeSchemaKey.CREATION_TIME.value not in written

    def test_a_type_deleted_between_the_read_and_the_write_is_reported(self) -> None:
        """The read found it, the write matched nothing - reported instead of a silent success."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(matched_count=0)

        result = update_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        assert result == TypeImportError.TYPE_NOT_FOUND.format(public_id=EXISTING_PUBLIC_ID)

    def test_invalid_type_data_is_reported(self) -> None:
        """An entry that cannot be built into a CmdbType is reported with the underlying detail."""
        # the type exists, but the entry carries an unusable summary, which only CmdbType.from_data rejects
        entry = {'name': 'broken', TypeSchemaKey.PUBLIC_ID.value: EXISTING_PUBLIC_ID,
                 'render_meta': UNBUILDABLE_RENDER_META}
        result = update_type_from_entry(entry, StubTypesManager(), no_templates(), IMPORTER)

        assert result.startswith('Failed to create a Type instance from the provided data:')

    def test_an_entry_without_a_public_id_cannot_identify_a_type(self) -> None:
        """The update is applied by public_id, so an entry without one has nothing to update."""
        types_manager = StubTypesManager()

        assert update_type_from_entry({'name': 'nameless'}, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.TYPE_NOT_FOUND.format(public_id=None)
        assert not types_manager.instance_reads  # not even looked up

    def test_entry_without_a_name_is_reported(self) -> None:
        """A type carrying no name is rejected before anything is written."""
        types_manager = StubTypesManager()
        entry = {TypeSchemaKey.PUBLIC_ID.value: EXISTING_PUBLIC_ID}

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.MISSING_TYPE_NAME.value
        assert not types_manager.updated

    def test_update_failure_is_reported(self) -> None:
        """A failing update is reported with the underlying detail."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(update_error=RuntimeError(BOOM))

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.UPDATE_FAILED.format(detail=BOOM)


class TestNormalizationDuringImport:
    """Both per-entry steps repair the entry before it is written."""

    @pytest.fixture(autouse=True)
    def _allow_identifier_changes(self, monkeypatch) -> None:
        """
        These tests are about the repairs, not the identifier rules

        An import replaces a Type's fields wholesale, so a replacement entry routinely looks
        rename-shaped to `field_identifier_change_blocker` - which would then reach for the real
        ObjectsManager. The rules themselves are covered in test_importer_type_rules.py.
        """
        monkeypatch.setattr(f'{RULES}.field_identifier_change_blocker', lambda *_args: None)
        monkeypatch.setattr(f'{RULES}.mds_section_identifier_change_blocker', lambda *_args: None)

    def test_create_stamps_the_default_icon(self) -> None:
        """A created type without an icon is stored with the placeholder."""
        entry = make_type_doc(0, 'imported-type')
        entry['render_meta'].pop('icon')
        types_manager = StubTypesManager()

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert types_manager.inserted[0].render_meta.icon == DEFAULT_TYPE_ICON

    def test_create_clears_a_dangling_reference(self) -> None:
        """A reference the target system does not know is cleared instead of failing the entry."""
        entry = ref_section_entry(7)
        types_manager = StubTypesManager()

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert types_manager.inserted[0].render_meta.sections[0].reference.type_id is None

    def test_update_clears_a_dangling_reference(self) -> None:
        """The update path repairs the replacement the same way the create path does."""
        entry = ref_section_entry(7)
        entry[TypeSchemaKey.PUBLIC_ID.value] = EXISTING_PUBLIC_ID
        entry[TypeSchemaKey.AUTHOR_ID.value] = 1
        types_manager = StubTypesManager()

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None

        _, payload = types_manager.updated[0]

        assert payload['render_meta']['sections'][0]['reference']['type_id'] is None

    def test_failing_reference_lookup_is_reported_per_entry(self) -> None:
        """A failing existence lookup fails this entry, not the whole batch."""
        entry = ref_section_entry(7)
        types_manager = StubTypesManager(existence_error=RuntimeError(BOOM))

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.NORMALIZATION_FAILED.format(detail=BOOM)
        assert not types_manager.inserted


class TestApplyImportCreateSideEffects:
    """A created type is wired up exactly like a hand-created one - today that is the SpecialType."""

    @pytest.mark.parametrize('entry', [{'name': 'plain'}, {'name': 'plain', 'special_type': ''}],
                             ids=['absent', 'empty'])
    def test_an_ordinary_type_has_no_side_effects(self, entry: dict[str, Any], monkeypatch) -> None:
        """Nothing to wire for an ordinary type."""
        monkeypatch.setattr(f'{HELPER}.handle_special_types', unreachable)

        apply_import_create_side_effects(StubTypesManager(), no_templates(), entry)

    def test_a_special_type_is_cross_wired(self, monkeypatch) -> None:
        """handle_special_types runs for the freshly assigned public_id, as the create route does."""
        wired: list[tuple] = []
        monkeypatch.setattr(f'{HELPER}.handle_special_types', lambda *args: wired.append(args))

        types_manager = StubTypesManager()
        section_templates = no_templates()
        entry = {'name': 'subnet', 'special_type': SpecialType.SUBNET.value,
                 TypeSchemaKey.PUBLIC_ID.value: NEW_PUBLIC_ID}

        apply_import_create_side_effects(types_manager, section_templates, entry)

        assert wired == [(types_manager, SpecialType.SUBNET.value, section_templates, NEW_PUBLIC_ID)]


class TestApplyImportUpdateSideEffects:
    """An import update owes the stored data the same follow-up work as the normal update route."""

    @staticmethod
    def _patch(monkeypatch) -> list:
        """Records the route helper this delegates to instead of running it."""
        applied: list = []
        monkeypatch.setattr(f'{HELPER}.apply_type_update_side_effects', lambda *args: applied.append(args))

        return applied

    def test_delegates_to_the_route_helper_with_both_states(self, monkeypatch) -> None:
        """The pre-update type and the re-read post-update type are both handed over."""
        applied = self._patch(monkeypatch)
        types_manager = StubTypesManager()
        old_type = CmdbType.from_data(make_type_doc(EXISTING_PUBLIC_ID, 'old-type'))

        apply_import_update_side_effects(IMPORTER, types_manager, old_type)

        (request_user, manager, passed_old, passed_new), = applied

        assert request_user is IMPORTER
        assert manager is types_manager
        assert passed_old is old_type
        assert passed_new is types_manager.stored_type  # the re-read, not the uploaded entry

    def test_the_type_is_re_read_because_the_payload_omits_preserved_fields(self, monkeypatch) -> None:
        """special_type is never written by an update, so only the stored document is authoritative."""
        self._patch(monkeypatch)
        types_manager = StubTypesManager()

        apply_import_update_side_effects(
            IMPORTER, types_manager, CmdbType.from_data(make_type_doc(EXISTING_PUBLIC_ID, 'old-type')),
        )

        assert types_manager.instance_reads == [EXISTING_PUBLIC_ID]

    def test_a_type_deleted_after_the_update_is_skipped(self, monkeypatch) -> None:
        """Nothing left to reconcile, so the side effects are not attempted."""
        applied = self._patch(monkeypatch)

        apply_import_update_side_effects(
            IMPORTER, StubTypesManager(stored_type_instance=None),
            CmdbType.from_data(make_type_doc(EXISTING_PUBLIC_ID, 'old-type')),
        )

        assert not applied


class TestTheImportUpdateWrite:
    """What update_type_from_entry writes: the dropped templates out, the alignment marker set."""

    def test_the_written_payload_carries_the_marker(self) -> None:
        """Set with the write - the follow-up clears it"""
        types_manager = StubTypesManager()

        assert update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
        ) is None

        (_public_id, payload), = types_manager.updated
        assert payload[TypeSchemaKey.ALIGNMENT_PENDING.value] is True

    def test_removed_templates_are_stripped_before_the_write(self, monkeypatch) -> None:
        """Computed from the stored type and what the upload still claims, then taken out of the payload"""
        seen: list[tuple] = []
        monkeypatch.setattr(f'{HELPER}.compute_removed_global_templates',
                            lambda *args: seen.append(args) or ({'tpl'}, {}))
        monkeypatch.setattr(f'{HELPER}.strip_removed_global_templates',
                            lambda payload, removed: {**payload, 'stripped': removed})
        types_manager = StubTypesManager()

        update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
        )

        (passed_old, _claimed), = seen
        assert passed_old is types_manager.stored_type
        (_public_id, payload), = types_manager.updated
        assert payload['stripped'] == ({'tpl'}, {})

    def test_a_created_type_never_takes_an_uploaded_marker_over(self) -> None:
        """An export of a type mid-save carries alignment_pending: the created type starts without it"""
        entry = make_type_doc(0, 'imported-type')
        entry[TypeSchemaKey.ALIGNMENT_PENDING.value] = True
        types_manager = StubTypesManager()

        create_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        (created,), = [types_manager.inserted]
        assert created.alignment_pending is False

    def test_a_created_type_is_never_a_system_type(self) -> None:
        """An export of a system type carries system_type: the created type is an ordinary one"""
        entry = make_type_doc(0, 'imported-type')
        entry[TypeSchemaKey.SYSTEM_TYPE.value] = True
        types_manager = StubTypesManager()

        create_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        (created,), = [types_manager.inserted]
        assert created.system_type is False


class TestSideEffectsAreRunByTheEntrySteps:
    """Both per-entry steps end in their side effects, and report a failure without hiding the write."""

    def test_create_runs_its_side_effects(self, side_effect_calls: dict[str, list]) -> None:
        """A created type reaches apply_import_create_side_effects with the stored entry."""
        entry = make_type_doc(0, 'imported-type')
        types_manager = StubTypesManager()

        assert create_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None

        (manager, section_templates, passed_entry), = side_effect_calls['create']

        assert manager is types_manager
        assert isinstance(section_templates, StubSectionTemplatesManager)
        assert passed_entry is entry

    def test_update_runs_its_side_effects_with_the_pre_update_type(
        self, side_effect_calls: dict[str, list]
    ) -> None:
        """The type read before the write is what the side effects diff against."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager()

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None

        (request_user, manager, old_type), = side_effect_calls['update']

        assert request_user is IMPORTER
        assert manager is types_manager
        assert old_type is types_manager.stored_type

    def test_the_update_reads_the_type_once_before_writing(self) -> None:
        """One read serves both the existence check and the side effects - not two queries."""
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager()

        update_type_from_entry(entry, types_manager, no_templates(), IMPORTER)

        assert types_manager.instance_reads == [EXISTING_PUBLIC_ID]

    def test_an_unknown_public_id_is_reported_from_the_read(self) -> None:
        """The pre-update read doubles as the existence check, so nothing is written."""
        entry = make_type_doc(MISSING_PUBLIC_ID, 'imported-type')
        types_manager = StubTypesManager(stored_type_instance=None)

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.TYPE_NOT_FOUND.format(public_id=MISSING_PUBLIC_ID)
        assert not types_manager.updated

    def test_failing_create_side_effects_are_reported_as_a_follow_up(self, monkeypatch) -> None:
        """The type is already stored, so the message says so instead of claiming the import failed."""
        monkeypatch.setattr(f'{HELPER}.apply_import_create_side_effects', raise_boom)
        types_manager = StubTypesManager()

        assert create_type_from_entry(make_type_doc(0, 'imported-type'), types_manager, no_templates(), IMPORTER) \
            == TypeImportError.CREATE_SIDE_EFFECTS_FAILED.format(detail=BOOM)
        assert len(types_manager.inserted) == 1  # the Type itself was written

    def test_failing_update_side_effects_are_reported_as_a_follow_up(self, monkeypatch) -> None:
        """Same for the update: the write happened, the reconciliation did not - and the step is named."""
        def _fail(*_args) -> None:
            raise TypesManagerAlignmentError(BOOM, TypeAlignmentStep.LOCATIONS.value)

        monkeypatch.setattr(f'{HELPER}.apply_import_update_side_effects', _fail)
        types_manager = StubTypesManager()

        assert update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
        ) == TypeImportError.UPDATE_SIDE_EFFECTS_FAILED.format(
            step=TypeAlignmentStep.LOCATIONS.value, detail=BOOM,
        )
        assert len(types_manager.updated) == 1  # the Type itself was written

    def test_an_unexpected_follow_up_failure_is_reported_too(self, monkeypatch) -> None:
        """Not an alignment step - the message names no step, the write still happened"""
        monkeypatch.setattr(f'{HELPER}.apply_import_update_side_effects', raise_boom)
        types_manager = StubTypesManager()

        assert update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
        ) == TypeImportError.UPDATE_SIDE_EFFECTS_FAILED.format(
            step=TypeImportError.UNKNOWN_STEP.value, detail=BOOM,
        )


class TestUpdateAppliesTheStoredTypeRules:
    """update_type_from_entry runs the stored-type rules before it writes."""

    def test_a_blocked_update_is_reported_and_nothing_is_written(self, monkeypatch) -> None:
        """The blocker's message becomes the entry's error and the write is skipped."""
        monkeypatch.setattr(f'{HELPER}.stored_type_update_blocker', lambda *_args: 'blocked')
        types_manager = StubTypesManager()

        assert update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
        ) == 'blocked'
        assert not types_manager.updated

    def test_the_blocker_sees_the_stored_and_the_uploaded_state(self, monkeypatch) -> None:
        """Both sides of the comparison are handed over, along with the licence state."""
        seen: list[tuple] = []
        monkeypatch.setattr(f'{HELPER}.stored_type_update_blocker',
                            lambda *args: seen.append(args) or None)
        types_manager = StubTypesManager()

        update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
            ipam_locked=True,
        )

        (request_user, old_type, new_type, ipam_locked), = seen

        assert request_user is IMPORTER
        assert old_type is types_manager.stored_type
        assert new_type.public_id == EXISTING_PUBLIC_ID
        assert ipam_locked is True

    @pytest.mark.parametrize('entry', ['a string', 42, ['a', 'list']], ids=['str', 'int', 'list'])
    def test_a_non_dict_entry_is_reported_not_raised(self, entry: Any) -> None:
        """An unusable entry must not escape the batch loop - it is reported like any other."""
        types_manager = StubTypesManager()

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) \
            == TypeImportError.NOT_A_TYPE_ENTRY.value
        assert not types_manager.updated


class TestRepairedStructureError:
    """The structural rules are re-run on what the repairs completed."""

    def test_a_sound_entry_passes(self) -> None:
        """Nothing the repairs did broke the type."""
        assert repaired_structure_error(make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')) is None

    def test_a_finding_is_worded_as_a_repair_failure(self) -> None:
        """The upload was sound, so a finding here can only come from a template's fields."""
        entry = make_type_doc(
            EXISTING_PUBLIC_ID, 'imported-type',
            fields=[{'type': 'text', 'name': 'no-label'}],
            sections=[{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['no-label']}],
        )

        result = repaired_structure_error(entry)

        assert result.startswith('Completing this Type from its global section template(s) made it invalid:')
        assert "without a label: ['no-label']" in result


class TestTemplatesTheUpdateStillClaims:
    """A claim the repair dropped is not a section the user removed."""

    def test_an_unknown_template_stays_claimed_for_the_cleanup(self) -> None:
        """It does not exist here, so the repair dropped it - the section must survive."""
        old_type = CmdbType.from_data(
            make_type_doc(EXISTING_PUBLIC_ID, 'stored-type', global_template_ids=['dg-gone'])
        )

        still_claimed = _templates_the_update_still_claims(
            no_templates(), old_type, {'global_template_ids': []},
        )

        assert still_claimed == {'dg-gone'}

    def test_a_template_the_user_dropped_is_reported_as_removed(self) -> None:
        """It exists here, so the upload really took it off the Type."""
        old_type = CmdbType.from_data(
            make_type_doc(EXISTING_PUBLIC_ID, 'stored-type', global_template_ids=['dg-real'])
        )
        section_templates = StubSectionTemplatesManager([
            {'public_id': 1, 'name': 'dg-real', 'label': 'Real', 'type': 'section',
             'is_global': True, 'fields': []},
        ])

        still_claimed = _templates_the_update_still_claims(
            section_templates, old_type, {'global_template_ids': []},
        )

        assert still_claimed == set()

    def test_a_claim_kept_by_the_upload_needs_no_lookup(self) -> None:
        """Nothing disappeared, so there is nothing to tell apart."""
        old_type = CmdbType.from_data(
            make_type_doc(EXISTING_PUBLIC_ID, 'stored-type', global_template_ids=['dg-real'])
        )
        section_templates = no_templates()

        still_claimed = _templates_the_update_still_claims(
            section_templates, old_type, {'global_template_ids': ['dg-real']},
        )

        assert still_claimed == {'dg-real'}
        assert not section_templates.queries

    def test_the_update_write_uses_it(self, monkeypatch) -> None:
        """The removed-template set the strip runs on comes from this, not from the raw upload."""
        seen: list[tuple] = []
        monkeypatch.setattr(f'{HELPER}.compute_removed_global_templates',
                            lambda *args: seen.append(args) or (set(), {}))
        monkeypatch.setattr(f'{HELPER}._templates_the_update_still_claims', lambda *_args: {'dg-gone'})

        update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), StubTypesManager(), no_templates(), IMPORTER,
        )

        (_passed_old, incoming), = seen

        assert incoming == {'dg-gone'}


class TestUpdateReadsTheTypeFirst:
    """The existence check runs before the rules and the repairs, not after them."""

    def test_an_unknown_public_id_costs_no_further_query(self) -> None:
        """No name lookup, no reference / group / template resolution for an id nobody has."""
        types_manager = StubTypesManager(stored_type_instance=None)
        section_templates = no_templates()
        entry = make_type_doc(MISSING_PUBLIC_ID, 'imported-type')

        assert update_type_from_entry(entry, types_manager, section_templates, IMPORTER) \
            == TypeImportError.TYPE_NOT_FOUND.format(public_id=MISSING_PUBLIC_ID)
        assert types_manager.instance_reads == [MISSING_PUBLIC_ID]
        assert not types_manager.existence_lookups
        assert not types_manager.group_lookups
        assert not section_templates.queries

    def test_a_string_public_id_identifies_the_type(self) -> None:
        """An upload may carry the id as a string; it still resolves."""
        types_manager = StubTypesManager()
        entry = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')
        entry[TypeSchemaKey.PUBLIC_ID.value] = str(EXISTING_PUBLIC_ID)

        assert update_type_from_entry(entry, types_manager, no_templates(), IMPORTER) is None
        assert types_manager.instance_reads == [EXISTING_PUBLIC_ID]

    def test_a_read_failure_is_reported_per_entry(self) -> None:
        """A database error on the existence read fails this entry, not the batch."""
        types_manager = StubTypesManager()
        types_manager.get_type_instance = _raise_on_read

        assert update_type_from_entry(
            make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), types_manager, no_templates(), IMPORTER,
        ) == TypeImportError.UPDATE_FAILED.format(detail=BOOM)


class TestInsertRefusalMessage:
    """The entry's message when its insert fails: a lost race reads like the read's refusal"""

    @staticmethod
    def _refused_on(key_pattern: dict[str, Any] | None) -> TypesManagerInsertError:
        """An insert error, with a duplicate-key refusal on the given index in its chain when one is given"""
        if key_pattern is None:
            return TypesManagerInsertError(BOOM)

        duplicate = DocumentDuplicateKeyError('duplicate', key_pattern=key_pattern)
        error = TypesManagerInsertError(duplicate)
        error.__cause__ = duplicate

        return error

    def test_a_taken_name_reads_like_the_name_rule(self) -> None:
        """TYPE_NAME_EXISTS naming the entry's name"""
        entry: dict[str, Any] = make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')

        assert insert_refusal_message(self._refused_on({TypeSchemaKey.NAME.value: 1}), entry) == \
            TypeImportError.TYPE_NAME_EXISTS.format(name='imported-type')

    def test_a_taken_special_type_reads_like_the_special_type_rule(self) -> None:
        """SPECIAL_TYPE_EXISTS naming the entry's SpecialType"""
        entry: dict[str, Any] = {**make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'),
                                 TypeSchemaKey.SPECIAL_TYPE.value: SpecialType.CABLE.value}

        assert insert_refusal_message(self._refused_on({TypeSchemaKey.SPECIAL_TYPE.value: 1}), entry) == \
            TypeImportError.SPECIAL_TYPE_EXISTS.format(special_type=SpecialType.CABLE.value)

    @pytest.mark.parametrize('key_pattern', [{CmdbType.PUBLIC_ID_KEY: 1}, None])
    def test_anything_else_is_the_failed_import(self, key_pattern: dict[str, Any] | None) -> None:
        """With the error's text"""
        error: TypesManagerInsertError = self._refused_on(key_pattern)

        assert insert_refusal_message(error, make_type_doc(EXISTING_PUBLIC_ID, 'imported-type')) == \
            TypeImportError.IMPORT_FAILED.format(detail=error)


class TestEveryEntryStepLetsAnOutageThrough:
    """A database outage is no entry's fault: each step passes it on, so the batch stops with the app's 503 / 423"""

    OUTAGE: DocumentNetworkError = DocumentNetworkError('lost')

    @staticmethod
    def _raise_outage(*_args: Any, **_kwargs: Any) -> Any:
        """Raises the shared outage"""
        raise TestEveryEntryStepLetsAnOutageThrough.OUTAGE

    @pytest.mark.parametrize('step', [
        'repair', 'public-id', 'model', 'insert', 'create-side-effects',
    ])
    def test_creating(self, monkeypatch, step: str) -> None:
        """Each step of the create, in order"""
        entry: dict[str, Any] = ref_section_entry(7) if step == 'repair' else make_type_doc(0, 'imported-type')
        stub_options: dict[str, Any] = {
            'repair': {'existence_error': self.OUTAGE},
            'public-id': {'new_public_id': self.OUTAGE},
            'insert': {'insert_error': self.OUTAGE},
        }.get(step, {})

        if step == 'model':
            # The helper's own name only: the rules build a CmdbType from the entry before this step
            monkeypatch.setattr(f'{HELPER}.CmdbType', MagicMock(from_data=self._raise_outage))
        if step == 'create-side-effects':
            monkeypatch.setattr(f'{HELPER}.apply_import_create_side_effects', self._raise_outage)

        with pytest.raises(DocumentNetworkError) as exc_info:
            create_type_from_entry(entry, StubTypesManager(**stub_options), no_templates(), IMPORTER)

        assert exc_info.value is self.OUTAGE

    @pytest.mark.parametrize('step', ['model', 'update', 'update-side-effects'])
    def test_updating(self, monkeypatch, step: str) -> None:
        """Each step of the update after the stored type is read"""
        stub_options: dict[str, Any] = {'update_error': self.OUTAGE} if step == 'update' else {}

        if step == 'model':
            monkeypatch.setattr(f'{HELPER}.stamp_import_edit', self._raise_outage)
        if step == 'update-side-effects':
            monkeypatch.setattr(f'{HELPER}.apply_import_update_side_effects', self._raise_outage)

        with pytest.raises(DocumentNetworkError) as exc_info:
            update_type_from_entry(
                make_type_doc(EXISTING_PUBLIC_ID, 'imported-type'), StubTypesManager(**stub_options), no_templates(),
                IMPORTER,
            )

        assert exc_info.value is self.OUTAGE
