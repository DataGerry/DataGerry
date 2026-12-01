# DATAGERRY - OpenSource Enterprise CMDB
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
Unit tests for cmdb.manager.objects_manager summary-line helpers

Covers the projection-aware ``find_objects``, the batch type loader ``_load_types_lookup``, the
batch ``get_summary_lines_lookup`` (including its pre-loaded ``object_docs`` fast path), the reference
scrub and the delegation of the ISMS cascade to ``risk_assessment_cascade_helper``. Mongo
touch-points are stubbed via MagicMock on a ``MagicMock``-typed self so the method body
runs without an actual database connection
"""
# pylint: disable=protected-access
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.errors.manager.objects_manager import (
    ObjectsManagerGetError,
    ObjectsManagerInsertError,
    ObjectsManagerUpdateError,
    ObjectsManagerDeleteError,
    ObjectsManagerIterationError,
    ObjectsManagerGetTypeError,
)
from cmdb.errors.database import DocumentLockTimeoutError, DocumentNetworkError
from cmdb.errors.manager import (
    BaseManagerDeleteError,
    BaseManagerGetError,
    BaseManagerInsertError,
    BaseManagerIterationError,
    BaseManagerUpdateError,
)
from cmdb.errors.models.cmdb_object import CmdbObjectInitFromDataError
from cmdb.errors.models.cmdb_type import CmdbTypeInitFromDataError
from cmdb.errors.security import AccessDeniedError
from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from cmdb.manager.objects_manager import ObjectsManager
from cmdb.manager.objects_config_item_helper import config_item_criteria
from cmdb.manager.objects_propagation_helper import RawUpdate
from cmdb.models.object_model import CmdbObject
from cmdb.errors.models.cmdb_object import CmdbObjectToJsonError
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.cmdb_type import CmdbType
from cmdb.database.database_constants import QUERY_TIME_LIMIT_MS
from cmdb.models.object_group_model import ObjectReferenceType
from cmdb.manager.objects_reference_helper import MdsReferenceScope
# -------------------------------------------------------------------------------------------------------------------- #


OWNER_OBJECT_ID: int = 700
CASCADE_IDS: list[int] = [701, 702, 703]
OWNER_TYPE_ID: int = 50
OTHER_OWNER_OBJECT_ID: int = 701
OTHER_OWNER_TYPE_ID: int = 51

PATH: str = 'cmdb.manager.objects_manager'
ENGINE_PATH: str = 'cmdb.framework.access_engine'
# A budget no constant has, to tell a passed-on value from the default
MDS_TIME_LIMIT_MS: int = 4321
# The Types a reference listing's reader may not read
REFERENCE_DENIED_TYPE_IDS: list[int] = [81, 82]
# A caller's object filter and reached-Types filter, as the engine answers them for a reference listing
REFERENCE_SCOPE: dict[str, Any] = {'type_id': {'$nin': REFERENCE_DENIED_TYPE_IDS}}
REFERENCE_TYPES: dict[str, Any] = {'public_id': {'$nin': [REFERENCE_DENIED_TYPE_IDS[0]]}}


# -------------------------------------------------------------------------------------------------------------------- #
#                                                    FIXTURES                                                          #
# -------------------------------------------------------------------------------------------------------------------- #
def _make_object_doc(public_id: int, type_id: int, fields: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Builds a minimal CmdbObject doc with the given public_id, type_id, and field list."""
    return {
        'public_id': public_id,
        'type_id': type_id,
        'fields': fields or [],
    }


def _make_full_object_doc(public_id: int, type_id: int = OWNER_TYPE_ID) -> dict[str, Any]:
    """Builds an aggregation row carrying every key CmdbObject.from_data requires."""
    return {
        'public_id': public_id,
        'type_id': type_id,
        'creation_time': datetime(2026, 1, 1, tzinfo=timezone.utc),
        'author_id': 1,
        'active': True,
        'fields': [],
    }


def _make_type_mock(public_id: int, label: str, *, has_summaries: bool = False,
                    summary_fields: list[dict[str, Any]] | None = None) -> MagicMock:
    """Builds a MagicMock that quacks like a CmdbType for summary-line composition."""
    type_mock = MagicMock()
    type_mock.public_id = public_id
    type_mock.label = label
    type_mock.has_summaries.return_value = has_summaries

    summary_obj = MagicMock()
    summary_obj.fields = summary_fields or []
    type_mock.get_summary.return_value = summary_obj

    return type_mock


# -------------------------------------------------------------------------------------------------------------------- #
#                                              _load_types_lookup                                                      #
# -------------------------------------------------------------------------------------------------------------------- #
def test_load_types_lookup_returns_empty_dict_for_empty_type_ids() -> None:
    """No type ids → empty result and no DB call issued"""
    mock_self = MagicMock()

    result = ObjectsManager._load_types_lookup(mock_self, [])

    assert not result
    mock_self.get_many_from_other_collection.assert_not_called()


def test_load_types_lookup_returns_loaded_types_keyed_by_public_id() -> None:
    """Every successfully deserialised type lands in the result keyed by its public_id"""
    type_a = _make_type_mock(OWNER_TYPE_ID, 'Server')
    type_b = _make_type_mock(OTHER_OWNER_TYPE_ID, 'Printer')
    mock_self = MagicMock()
    mock_self.get_many_from_other_collection.return_value = [
        {'public_id': OWNER_TYPE_ID, 'label': 'Server'},
        {'public_id': OTHER_OWNER_TYPE_ID, 'label': 'Printer'},
    ]

    with patch(f'{PATH}.CmdbType.from_data', side_effect=[type_a, type_b]):
        result = ObjectsManager._load_types_lookup(mock_self, [OWNER_TYPE_ID, OTHER_OWNER_TYPE_ID])

    assert result == {OWNER_TYPE_ID: type_a, OTHER_OWNER_TYPE_ID: type_b}


def test_load_types_lookup_skips_types_that_fail_to_deserialise() -> None:
    """A drifted type doc that raises during deserialisation is skipped silently"""
    type_b = _make_type_mock(OTHER_OWNER_TYPE_ID, 'Printer')
    mock_self = MagicMock()
    mock_self.get_many_from_other_collection.return_value = [
        {'public_id': OWNER_TYPE_ID, 'label': 'Broken'},
        {'public_id': OTHER_OWNER_TYPE_ID, 'label': 'Printer'},
    ]

    with patch(f'{PATH}.CmdbType.from_data', side_effect=[CmdbTypeInitFromDataError('drifted'), type_b]):
        result = ObjectsManager._load_types_lookup(mock_self, [OWNER_TYPE_ID, OTHER_OWNER_TYPE_ID])

    assert result == {OTHER_OWNER_TYPE_ID: type_b}


# -------------------------------------------------------------------------------------------------------------------- #
#                                          get_summary_lines_lookup                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
def test_get_summary_lines_lookup_returns_empty_dict_for_empty_input() -> None:
    """No public_ids → empty result and no DB call issued"""
    mock_self = MagicMock()

    result = ObjectsManager.get_summary_lines_lookup(mock_self, [])

    assert not result
    mock_self.find_objects.assert_not_called()


def test_get_summary_lines_lookup_dedups_public_ids_before_bulk_fetch() -> None:
    """Duplicate ids in the input are collapsed in the find_objects criteria"""
    mock_self = MagicMock()
    mock_self.find_objects.return_value = []
    mock_self._load_types_lookup.return_value = {}

    ObjectsManager.get_summary_lines_lookup(
        mock_self,
        [OWNER_OBJECT_ID, OWNER_OBJECT_ID, OTHER_OWNER_OBJECT_ID],
    )

    call_kwargs = mock_self.find_objects.call_args.kwargs
    in_clause = call_kwargs['criteria']['public_id']['$in']
    assert sorted(in_clause) == sorted({OWNER_OBJECT_ID, OTHER_OWNER_OBJECT_ID})


def test_get_summary_lines_lookup_passes_the_reader_scope_to_the_find() -> None:
    """user + permission reach find_objects, which narrows the read to the types the reader may access"""
    mock_self = MagicMock()
    mock_self.find_objects.return_value = []
    mock_self._load_types_lookup.return_value = {}
    reader = MagicMock()

    ObjectsManager.get_summary_lines_lookup(
        mock_self, [OWNER_OBJECT_ID], user=reader, permission=AccessControlPermission.READ,
    )

    call_kwargs = mock_self.find_objects.call_args.kwargs
    assert call_kwargs['user'] is reader
    assert call_kwargs['permission'] == AccessControlPermission.READ


def test_get_summary_lines_lookup_reads_unscoped_by_default() -> None:
    """Without a reader the read stays unscoped - the server-side callers that compose lines for storage"""
    mock_self = MagicMock()
    mock_self.find_objects.return_value = []
    mock_self._load_types_lookup.return_value = {}

    ObjectsManager.get_summary_lines_lookup(mock_self, [OWNER_OBJECT_ID])

    call_kwargs = mock_self.find_objects.call_args.kwargs
    assert call_kwargs['user'] is None
    assert call_kwargs['permission'] is None


def test_get_summary_lines_lookup_maps_each_object_to_its_summary_line() -> None:
    """Happy path: each resolved object/type pair produces one summary line in the result"""
    obj_a = _make_object_doc(OWNER_OBJECT_ID, OWNER_TYPE_ID)
    obj_b = _make_object_doc(OTHER_OWNER_OBJECT_ID, OTHER_OWNER_TYPE_ID)
    type_a = _make_type_mock(OWNER_TYPE_ID, 'Server')
    type_b = _make_type_mock(OTHER_OWNER_TYPE_ID, 'Printer')

    mock_self = MagicMock()
    mock_self.find_objects.return_value = [obj_a, obj_b]
    mock_self._load_types_lookup.return_value = {OWNER_TYPE_ID: type_a, OTHER_OWNER_TYPE_ID: type_b}
    mock_self._compose_summary_line.side_effect = lambda obj, t, with_type=True: f"{t.label} #{obj['public_id']}"

    result = ObjectsManager.get_summary_lines_lookup(
        mock_self, [OWNER_OBJECT_ID, OTHER_OWNER_OBJECT_ID],
    )

    assert result == {
        OWNER_OBJECT_ID: f"Server #{OWNER_OBJECT_ID}",
        OTHER_OWNER_OBJECT_ID: f"Printer #{OTHER_OWNER_OBJECT_ID}",
    }


def test_get_summary_lines_lookup_reads_only_what_a_line_needs() -> None:
    """The bulk read projects the id, the type and the field values"""
    mock_self = MagicMock()
    mock_self.find_objects.return_value = []
    mock_self._load_types_lookup.return_value = {}

    ObjectsManager.get_summary_lines_lookup(mock_self, [OWNER_OBJECT_ID])

    assert mock_self.find_objects.call_args.kwargs['projection'] == {
        'public_id': 1, 'type_id': 1, 'fields': 1, '_id': 0,
    }


def test_get_summary_lines_lookup_resolves_each_types_summary_once() -> None:
    """Two objects of one type ask that type for its summary once, not once per object"""
    type_a = _make_type_mock(OWNER_TYPE_ID, 'Server')
    type_a.has_summaries.return_value = True
    type_a.get_summary.return_value.fields = [{'name': 'hostname'}]
    docs = [
        _make_object_doc(public_id, OWNER_TYPE_ID) | {'fields': [{'name': 'hostname', 'value': f'h{public_id}'}]}
        for public_id in (OWNER_OBJECT_ID, OTHER_OWNER_OBJECT_ID)
    ]
    mock_self = MagicMock()
    mock_self.find_objects.return_value = docs
    mock_self._load_types_lookup.return_value = {OWNER_TYPE_ID: type_a}

    result = ObjectsManager.get_summary_lines_lookup(mock_self, [OWNER_OBJECT_ID, OTHER_OWNER_OBJECT_ID])

    assert result[OTHER_OWNER_OBJECT_ID] == f'Server #{OTHER_OWNER_OBJECT_ID} - h{OTHER_OWNER_OBJECT_ID}'
    type_a.get_summary.assert_called_once()


def test_get_summary_lines_lookup_skips_object_when_type_unresolvable() -> None:
    """An object whose type does not load is silently absent from the result"""
    obj_a = _make_object_doc(OWNER_OBJECT_ID, OWNER_TYPE_ID)
    obj_b = _make_object_doc(OTHER_OWNER_OBJECT_ID, OTHER_OWNER_TYPE_ID)
    type_b = _make_type_mock(OTHER_OWNER_TYPE_ID, 'Printer')

    mock_self = MagicMock()
    mock_self.find_objects.return_value = [obj_a, obj_b]
    mock_self._load_types_lookup.return_value = {OTHER_OWNER_TYPE_ID: type_b}
    mock_self._compose_summary_line.side_effect = lambda obj, t, with_type=True: f"{t.label} #{obj['public_id']}"

    result = ObjectsManager.get_summary_lines_lookup(
        mock_self, [OWNER_OBJECT_ID, OTHER_OWNER_OBJECT_ID],
    )

    assert OWNER_OBJECT_ID not in result
    assert OTHER_OWNER_OBJECT_ID in result


def test_get_summary_lines_lookup_skips_object_with_non_int_public_id() -> None:
    """Drifted documents whose public_id is not an int are excluded from the result"""
    obj = {'public_id': 'not-an-int', 'type_id': OWNER_TYPE_ID, 'fields': []}
    mock_self = MagicMock()
    mock_self.find_objects.return_value = [obj]
    mock_self._load_types_lookup.return_value = {OWNER_TYPE_ID: _make_type_mock(OWNER_TYPE_ID, 'Server')}

    result = ObjectsManager.get_summary_lines_lookup(mock_self, [OWNER_OBJECT_ID])

    assert not result


def test_get_summary_lines_lookup_skips_object_with_non_int_type_id() -> None:
    """Objects whose type_id is non-integer never look up a CmdbType and are excluded"""
    obj = {'public_id': OWNER_OBJECT_ID, 'type_id': None, 'fields': []}
    mock_self = MagicMock()
    mock_self.find_objects.return_value = [obj]
    mock_self._load_types_lookup.return_value = {}

    result = ObjectsManager.get_summary_lines_lookup(mock_self, [OWNER_OBJECT_ID])

    assert not result


def test_get_summary_lines_lookup_with_object_docs_skips_the_find() -> None:
    """Pre-loaded object_docs answer the batch without any find_objects round-trip"""
    obj_a = _make_object_doc(OWNER_OBJECT_ID, OWNER_TYPE_ID)
    type_a = _make_type_mock(OWNER_TYPE_ID, 'Server')

    mock_self = MagicMock()
    mock_self._load_types_lookup.return_value = {OWNER_TYPE_ID: type_a}
    mock_self._compose_summary_line.side_effect = lambda obj, t, with_type=True: f"{t.label} #{obj['public_id']}"

    result = ObjectsManager.get_summary_lines_lookup(
        mock_self, [OWNER_OBJECT_ID], object_docs=[obj_a],
    )

    assert result == {OWNER_OBJECT_ID: f"Server #{OWNER_OBJECT_ID}"}
    mock_self.find_objects.assert_not_called()


def test_get_summary_lines_lookup_with_object_docs_filters_to_requested_ids() -> None:
    """Docs outside the requested public_ids are ignored when object_docs is supplied"""
    obj_a = _make_object_doc(OWNER_OBJECT_ID, OWNER_TYPE_ID)
    obj_b = _make_object_doc(OTHER_OWNER_OBJECT_ID, OTHER_OWNER_TYPE_ID)
    type_a = _make_type_mock(OWNER_TYPE_ID, 'Server')

    mock_self = MagicMock()
    mock_self._load_types_lookup.return_value = {OWNER_TYPE_ID: type_a}
    mock_self._compose_summary_line.side_effect = lambda obj, t, with_type=True: f"{t.label} #{obj['public_id']}"

    result = ObjectsManager.get_summary_lines_lookup(
        mock_self, [OWNER_OBJECT_ID], object_docs=[obj_a, obj_b],
    )

    assert OWNER_OBJECT_ID in result
    assert OTHER_OWNER_OBJECT_ID not in result
    mock_self.find_objects.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                                get_objects_lookup                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
LOOKUP_IDS: list[int] = [41, 42]
DENIED_TYPE_IDS: list[int] = [7, 8]


def _lookup_self(found: list[CmdbObject]) -> MagicMock:
    """A MagicMock self whose find_objects answers `found`."""
    mock_self = MagicMock()
    mock_self.find_objects.return_value = found

    return mock_self


@pytest.mark.parametrize('scope_criteria', [None, {}], ids=['none', 'empty'])
def test_get_objects_lookup_without_a_filter_reads_unscoped(scope_criteria: dict[str, Any] | None) -> None:
    """No object filter: the criteria is the id match alone"""
    mock_self = _lookup_self([])

    ObjectsManager.get_objects_lookup(mock_self, LOOKUP_IDS, scope_criteria)

    mock_self.find_objects.assert_called_once_with(criteria={'public_id': {'$in': LOOKUP_IDS}})


def test_get_objects_lookup_is_narrowed_by_the_object_filter() -> None:
    """The caller's object filter joins the id match by $and"""
    mock_self = _lookup_self([])
    scope_criteria: dict[str, Any] = {'type_id': {'$nin': DENIED_TYPE_IDS}}

    ObjectsManager.get_objects_lookup(mock_self, LOOKUP_IDS, scope_criteria)

    mock_self.find_objects.assert_called_once_with(criteria={'$and': [{'public_id': {'$in': LOOKUP_IDS}},
                                                                      scope_criteria]})


def test_get_objects_lookup_keys_by_public_id() -> None:
    """Each loaded object is answered under its own public_id"""
    first, second = MagicMock(public_id=LOOKUP_IDS[0]), MagicMock(public_id=LOOKUP_IDS[1])

    result = ObjectsManager.get_objects_lookup(_lookup_self([first, second]), LOOKUP_IDS, DENIED_TYPE_IDS)

    assert result == {LOOKUP_IDS[0]: first, LOOKUP_IDS[1]: second}


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  find_objects                                                        #
# -------------------------------------------------------------------------------------------------------------------- #
def test_find_objects_rejects_projection_without_as_dict() -> None:
    """A projection on the CmdbObject-deserialising path is a caller error"""
    mock_self = MagicMock()

    with pytest.raises(ObjectsManagerGetError):
        ObjectsManager.find_objects(mock_self, {}, as_dict=False, projection={'public_id': 1})

    mock_self.find.assert_not_called()


def test_find_objects_merges_id_exclusion_into_projection() -> None:
    """A caller projection is forwarded with the default '_id' exclusion preserved"""
    mock_self = MagicMock()
    mock_self.find.return_value = []

    ObjectsManager.find_objects(mock_self, {}, as_dict=True, projection={'public_id': 1})

    forwarded = mock_self.find.call_args.kwargs['projection']
    assert forwarded == {'_id': 0, 'public_id': 1}


def test_find_objects_lets_caller_override_id_exclusion() -> None:
    """A projection that addresses '_id' explicitly wins over the default exclusion"""
    mock_self = MagicMock()
    mock_self.find.return_value = []

    ObjectsManager.find_objects(mock_self, {}, as_dict=True, projection={'_id': 1, 'public_id': 1})

    forwarded = mock_self.find.call_args.kwargs['projection']
    assert forwarded == {'_id': 1, 'public_id': 1}


def test_find_objects_without_projection_issues_plain_find() -> None:
    """No projection keeps the pre-existing call shape (criteria only)"""
    doc = _make_object_doc(OWNER_OBJECT_ID, OWNER_TYPE_ID)
    mock_self = MagicMock()
    mock_self.find.return_value = [doc]

    result = ObjectsManager.find_objects(mock_self, {}, as_dict=True)

    assert result == [doc]
    assert 'projection' not in mock_self.find.call_args.kwargs


@pytest.mark.parametrize('projection', [None, {'public_id': 1}], ids=['plain', 'projected'])
def test_find_objects_forwards_skip_and_limit(projection: dict | None) -> None:
    """A page is cut by the driver, on either call shape"""
    mock_self = MagicMock()
    mock_self.find.return_value = []

    ObjectsManager.find_objects(mock_self, {}, as_dict=True, projection=projection, skip=20, limit=10)

    assert (mock_self.find.call_args.kwargs['skip'], mock_self.find.call_args.kwargs['limit']) == (20, 10)


@pytest.mark.parametrize('projection', [None, {'public_id': 1}], ids=['plain', 'projected'])
def test_find_objects_forwards_a_sort(projection: dict | None) -> None:
    """An order reaches the driver on either call shape"""
    mock_self = MagicMock()
    mock_self.find.return_value = []

    ObjectsManager.find_objects(mock_self, {}, as_dict=True, projection=projection, sort=[('public_id', 1)])

    assert mock_self.find.call_args.kwargs['sort'] == [('public_id', 1)]


def test_find_objects_without_paging_passes_neither_skip_nor_limit() -> None:
    """An unpaged read is the exact call it always was"""
    mock_self = MagicMock()
    mock_self.find.return_value = []

    ObjectsManager.find_objects(mock_self, {}, as_dict=True)

    assert 'skip' not in mock_self.find.call_args.kwargs
    assert 'limit' not in mock_self.find.call_args.kwargs
    assert 'sort' not in mock_self.find.call_args.kwargs


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  count_objects                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
def test_count_objects_counts_the_acl_scoped_criteria() -> None:
    """The count runs on the criteria apply_acl_to_criteria answers - the same scoping find_objects uses"""
    mock_self = MagicMock()
    scoped: dict = {'type_id': {'$in': [1]}, 'denied': True}
    mock_self.apply_acl_to_criteria.return_value = scoped
    mock_self.count_documents.return_value = 7
    user, permission = MagicMock(name='user'), MagicMock(name='permission')

    assert ObjectsManager.count_objects(mock_self, {'type_id': {'$in': [1]}}, user, permission) == 7
    mock_self.apply_acl_to_criteria.assert_called_once_with({'type_id': {'$in': [1]}}, user, permission)
    mock_self.count_documents.assert_called_once_with(scoped)


def test_count_objects_wraps_a_failure_with_the_error_itself() -> None:
    """A failed count is an ObjectsManagerGetError carrying the exception"""
    mock_self = MagicMock()
    failure = BaseManagerGetError('down')
    mock_self.count_documents.side_effect = failure

    with pytest.raises(ObjectsManagerGetError) as exc_info:
        ObjectsManager.count_objects(mock_self, {})

    assert exc_info.value.args[0] is failure


# -------------------------------------------------------------------------------------------------------------------- #
#                                            _ref_field_names_by_type                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
def test_ref_field_names_by_type_collects_only_ref_fields() -> None:
    """Only fields of type 'ref' contribute names, keyed by type public_id"""
    type_mock = MagicMock()
    type_mock.fields = [
        {'name': 'r1', 'type': FieldType.REFERENCE.value},
        {'name': 't1', 'type': FieldType.TEXT.value},
        {'name': 'r2', 'type': FieldType.REFERENCE.value},
    ]
    mock_self = MagicMock()
    mock_self._load_types_lookup.return_value = {OWNER_TYPE_ID: type_mock}

    result = ObjectsManager._ref_field_names_by_type(mock_self, [OWNER_TYPE_ID])

    assert result == {OWNER_TYPE_ID: {'r1', 'r2'}}


# -------------------------------------------------------------------------------------------------------------------- #
#                                          delete_all_object_references                                               #
# -------------------------------------------------------------------------------------------------------------------- #
def test_delete_all_object_references_empty_list_is_noop() -> None:
    """An empty list scrubs nothing and issues no update"""
    mock_self = MagicMock()

    ObjectsManager.delete_all_object_references(mock_self, [])

    mock_self.update_many_raw.assert_not_called()


def test_delete_all_object_references_falsy_non_list_raises() -> None:
    """A falsy non-list id (e.g. 0/None) is rejected"""
    mock_self = MagicMock()

    with pytest.raises(ObjectsManagerUpdateError):
        ObjectsManager.delete_all_object_references(mock_self, 0)


def test_delete_all_object_references_runs_two_scrubs_for_valid_ids() -> None:
    """A valid id list scrubs both the flat fields and the multi-data-section fields"""
    mock_self = MagicMock()
    mock_self._reference_scrub = ObjectsManager._reference_scrub

    ObjectsManager.delete_all_object_references(mock_self, [OWNER_OBJECT_ID])

    assert mock_self.update_many_raw.call_count == 2


@pytest.mark.parametrize('ids, ids_filter', [([OWNER_OBJECT_ID], {'$in': [OWNER_OBJECT_ID]}),
                                             (OWNER_OBJECT_ID, OWNER_OBJECT_ID)], ids=['list', 'scalar'])
def test_delete_all_object_references_empties_every_reference_row(ids: Any, ids_filter: Any) -> None:
    """Each scrub selects the reference rows holding the ids - plain and ref-section - and empties their value"""
    mock_self = MagicMock()
    mock_self._reference_scrub = ObjectsManager._reference_scrub
    reference_kinds: dict[str, list[str]] = {'$in': [FieldType.REFERENCE.value, FieldType.REF_SECTION.value]}

    ObjectsManager.delete_all_object_references(mock_self, ids)

    fields_call, mds_call = mock_self.update_many_raw.call_args_list
    assert fields_call.kwargs == {
        'filter_query': {'fields': {'$elemMatch': {'type': reference_kinds, 'value': ids_filter}}},
        'update': {'$set': {'fields.$[f].value': ''}},
        'array_filters': [{'f.type': reference_kinds, 'f.value': ids_filter}],
    }
    assert mds_call.kwargs == {
        'filter_query': {'multi_data_sections.values.data': {
            '$elemMatch': {'type': reference_kinds, 'value': ids_filter}}},
        'update': {'$set': {'multi_data_sections.$[].values.$[].data.$[f].value': ''}},
        'array_filters': [{'f.type': reference_kinds, 'f.value': ids_filter}],
    }


def test_delete_all_object_references_wraps_a_failed_write() -> None:
    """A failing scrub surfaces as ObjectsManagerUpdateError carrying the original error"""
    mock_self = MagicMock()
    mock_self._reference_scrub = ObjectsManager._reference_scrub
    failure = BaseManagerUpdateError('write failed')
    mock_self.update_many_raw.side_effect = failure

    with pytest.raises(ObjectsManagerUpdateError) as caught:
        ObjectsManager.delete_all_object_references(mock_self, [OWNER_OBJECT_ID])

    assert caught.value.args[0] is failure


# -------------------------------------------------------------------------------------------------------------------- #
#                                      get_objects_by (batch + ACL skip)                                               #
# -------------------------------------------------------------------------------------------------------------------- #
def test_get_objects_by_batches_types_and_skips_access_denied() -> None:
    """Types are resolved in one batch; objects failing the ACL check are skipped, others kept"""
    obj_a = MagicMock()
    obj_a.type_id = OWNER_TYPE_ID
    obj_b = MagicMock()
    obj_b.type_id = OTHER_OWNER_TYPE_ID

    mock_self = MagicMock()
    mock_self.get_many.return_value = [{'public_id': 1}, {'public_id': 2}]
    mock_self._load_types_lookup.return_value = {
        OWNER_TYPE_ID: MagicMock(), OTHER_OWNER_TYPE_ID: MagicMock(),
    }

    with patch(f'{PATH}.CmdbObject.from_data', side_effect=[obj_a, obj_b]), \
         patch(f'{PATH}.CmdbObject.to_json', side_effect=lambda obj: {'type_id': obj.type_id}), \
         patch(f'{ENGINE_PATH}.verify_object_allowed', side_effect=[None, AccessDeniedError('nope')]):
        result = ObjectsManager.get_objects_by(mock_self)

    assert result == [obj_a]
    # A single batched type load, not one per object
    mock_self._load_types_lookup.assert_called_once()


# -------------------------------------------------------------------------------------------------------------------- #
#                                      update_object / delete_object null type                                         #
# -------------------------------------------------------------------------------------------------------------------- #
def test_update_object_raises_when_type_missing() -> None:
    """
    A missing CmdbType surfaces as ObjectsManagerUpdateError, not an AttributeError

    The three checks (type exists, type active, ACL) live in guard_writable_type, so the update
    passes it the error type it wants raised - which is what this asserts.
    """
    mock_self = MagicMock()
    mock_self.guard_writable_type.side_effect = ObjectsManagerUpdateError('gone')

    with pytest.raises(ObjectsManagerUpdateError):
        ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []})

    assert mock_self.guard_writable_type.call_args.args[3] is ObjectsManagerUpdateError


def test_update_object_hands_a_held_type_of_the_written_id_to_the_guard() -> None:
    """The update's cached type: the write guard reads no type"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1
    held = MagicMock()
    held.public_id = OWNER_TYPE_ID

    ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []},
                                 object_type=held)

    assert mock_self.guard_writable_type.call_args.kwargs['object_type'] is held


def test_update_object_ignores_a_held_type_of_another_id() -> None:
    """A type that is not the written one is never trusted - the guard reads"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1
    held = MagicMock()
    held.public_id = OWNER_TYPE_ID + 1

    ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []},
                                 object_type=held)

    assert mock_self.guard_writable_type.call_args.kwargs['object_type'] is None


@pytest.mark.parametrize('deferred', [None, []], ids=['refreshed', 'collected'])
def test_update_object_refreshes_the_scope_blocks_unless_a_bulk_collects_them(deferred: list[int] | None) -> None:
    """A bulk update collects its ids in deferred_scope_ids and refreshes them once afterwards"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1
    mock_self.deferred_scope_ids = deferred

    with patch(f'{PATH}.ObjectScopeBlocks') as blocks:
        ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []})

    assert blocks.return_value.refresh_naming.called is (deferred is None)
    assert deferred in (None, [OWNER_OBJECT_ID])


def test_a_new_manager_refreshes_per_update() -> None:
    """Nothing collected until a bulk asks"""
    assert ObjectsManager(MagicMock(), 'tenant').deferred_scope_ids is None


def test_update_object_partial_writes_only_the_given_keys() -> None:
    """A partial update reads the type from the STORED object and $sets just the payload keys"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1
    mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'fields': []}

    with patch(f'{ENGINE_PATH}.verify_type_reachable'):
        ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'ci_explorer_tooltip': 'hint'}, partial=True)

    assert mock_self.guard_writable_type.call_args.args[0] == OWNER_TYPE_ID
    mock_self.update.assert_called_once_with({'public_id': OWNER_OBJECT_ID}, {'ci_explorer_tooltip': 'hint'})


def test_update_object_expected_values_join_the_filter_and_report_a_miss() -> None:
    """A compare-and-swap: the stored object must still hold them, and the answer says whether it did"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 0
    mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}

    with patch(f'{ENGINE_PATH}.verify_type_reachable'):
        landed = ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'version': '1.0.1'}, partial=True,
                                              expected={'version': '1.0.0'})

    assert landed is False
    mock_self.update.assert_called_once_with({'version': '1.0.0', 'public_id': OWNER_OBJECT_ID}, {'version': '1.0.1'})


def test_update_object_reports_a_landed_write() -> None:
    """matched_count 1 is True"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1

    assert ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []}) is True


def test_update_object_expected_cannot_name_another_object() -> None:
    """The public_id of the call wins over one in ``expected``"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1

    ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []},
                                 expected={'public_id': OWNER_OBJECT_ID + 1})

    assert mock_self.update.call_args.args[0]['public_id'] == OWNER_OBJECT_ID


def test_update_object_a_stored_type_id_skips_the_object_read_and_joins_the_filter() -> None:
    """The caller read the object already: no second read, and a type changed meanwhile is a miss"""
    mock_self = MagicMock()
    mock_self.update.return_value.matched_count = 1

    ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'version': '1.0.1'}, partial=True,
                                 stored_type_id=OWNER_TYPE_ID)

    mock_self.get_one.assert_not_called()
    assert mock_self.guard_writable_type.call_args.args[0] == OWNER_TYPE_ID
    mock_self.update.assert_called_once_with(
        {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}, {'version': '1.0.1'},
    )


def test_update_object_partial_raises_for_a_missing_object() -> None:
    """A partial update of an unknown id fails with the manager error, not an AttributeError"""
    mock_self = MagicMock()
    mock_self.get_one.return_value = None

    with pytest.raises(ObjectsManagerUpdateError):
        ObjectsManager.update_object(mock_self, 9999, {'ci_explorer_tooltip': 'hint'}, partial=True)

    mock_self.update.assert_not_called()


def test_delete_object_returns_false_for_missing_object() -> None:
    """A missing object short-circuits to False before any type/permission work"""
    mock_self = MagicMock()
    mock_self.get_one.return_value = None

    assert ObjectsManager.delete_object(mock_self, 9999) is False
    mock_self.get_object_type.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                          count_objects_grouped_by_type                                              #
# -------------------------------------------------------------------------------------------------------------------- #
def test_count_objects_grouped_by_type_maps_type_id_to_count() -> None:
    """Each aggregation bucket becomes a type_id -> count entry, and the total sums them"""
    mock_self = MagicMock()
    mock_self.aggregate_objects.return_value = [
        {'_id': OWNER_TYPE_ID, 'count': 30},
        {'_id': OTHER_OWNER_TYPE_ID, 'count': 12},
    ]

    counts, total = ObjectsManager.count_objects_grouped_by_type_with_total(mock_self)

    assert counts == {OWNER_TYPE_ID: 30, OTHER_OWNER_TYPE_ID: 12}
    assert total == 42


def test_count_objects_grouped_by_type_skips_non_int_id() -> None:
    """
    A bucket whose _id is not an int is left out of the mapping but still counts toward the total

    The mapping answers 'how many objects per CmdbType', which a null type_id cannot; the total is
    what the Service Portal is billed on, so it has to match an unfiltered count_documents() exactly.
    """
    mock_self = MagicMock()
    mock_self.aggregate_objects.return_value = [
        {'_id': OWNER_TYPE_ID, 'count': 5},
        {'_id': None, 'count': 3},
    ]

    counts, total = ObjectsManager.count_objects_grouped_by_type_with_total(mock_self)

    assert counts == {OWNER_TYPE_ID: 5}
    assert total == 8


def test_count_objects_grouped_by_type_uses_single_group_aggregation() -> None:
    """The count keeps the ConfigItems only, then runs one $group stage (not one count per type)"""
    mock_self = MagicMock()
    mock_self.aggregate_objects.return_value = []

    ObjectsManager.count_objects_grouped_by_type_with_total(mock_self)

    pipeline = mock_self.aggregate_objects.call_args.args[0]
    assert pipeline == [
        {'$match': config_item_criteria()},
        {'$group': {'_id': '$type_id', 'count': {'$sum': 1}}},
    ]


def test_count_objects_grouped_by_type_returns_only_the_mapping() -> None:
    """The mapping-only helper is a thin projection of the with-total one"""
    mock_self = MagicMock()
    mock_self.count_objects_grouped_by_type_with_total.return_value = ({OWNER_TYPE_ID: 5}, 8)

    assert ObjectsManager.count_objects_grouped_by_type(mock_self) == {OWNER_TYPE_ID: 5}


def test_delete_object_raises_when_type_missing() -> None:
    """A present object whose type is gone surfaces as ObjectsManagerDeleteError, not AttributeError"""
    mock_self = MagicMock()
    mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}
    mock_self.guard_writable_type.side_effect = ObjectsManagerDeleteError('gone')

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
        with pytest.raises(ObjectsManagerDeleteError):
            ObjectsManager.delete_object(mock_self, OWNER_OBJECT_ID)


# -------------------------------------------------------------------------------------------------------------------- #
#                                       error wrapping: read / write delegations                                      #
# -------------------------------------------------------------------------------------------------------------------- #
def test_init_does_not_wrap_a_programming_error() -> None:
    """Building the manager touches no database: handed no dbm, the AttributeError is raised as itself"""
    with pytest.raises(AttributeError):
        ObjectsManager(None)


def test_get_object_wraps_unexpected_error() -> None:
    """A generic failure while fetching an object surfaces as ObjectsManagerGetError."""
    mock_self = MagicMock()
    mock_self.get_one.side_effect = BaseManagerGetError('boom')

    with pytest.raises(ObjectsManagerGetError):
        ObjectsManager.get_object(mock_self, 1)


def test_get_object_without_a_user_reads_no_type() -> None:
    """The type only judges the ACL - an ACL-less read (the importer, the delete route) skips it"""
    mock_self = MagicMock()
    mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'author_id': 1,
                                      'version': '1.0.0', 'fields': []}

    found = ObjectsManager.get_object(mock_self, OWNER_OBJECT_ID, as_dict=False)

    assert found.get_public_id() == OWNER_OBJECT_ID
    mock_self.get_object_type.assert_not_called()


def test_get_object_with_a_user_and_permission_judges_the_stored_object() -> None:
    """The object itself - its scope conditions included; no Type read for it"""
    mock_self = MagicMock()
    stored: dict[str, Any] = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'author_id': 1,
                              'version': '1.0.0', 'fields': []}
    mock_self.get_one.return_value = stored
    user = MagicMock()

    with patch(f'{ENGINE_PATH}.verify_object_allowed') as verify:
        ObjectsManager.get_object(mock_self, OWNER_OBJECT_ID, user, AccessControlPermission.READ)

    mock_self.get_object_type.assert_not_called()
    verify.assert_called_once_with(user, [ScopeOperation.VIEW], stored)


def test_iterate_wraps_failure_as_iteration_error() -> None:
    """A failure in the aggregation surfaces as ObjectsManagerIterationError."""
    mock_self = MagicMock()
    mock_self.iterate_query.side_effect = BaseManagerIterationError('boom')

    with pytest.raises(ObjectsManagerIterationError):
        ObjectsManager.iterate(mock_self, MagicMock())


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  iterate_results                                                     #
# -------------------------------------------------------------------------------------------------------------------- #
def test_iterate_results_returns_models_without_counting() -> None:
    """The rows come from aggregate_query - so no count aggregation runs - and arrive as CmdbObjects."""
    mock_self = MagicMock()
    mock_self.aggregate_query.return_value = [_make_full_object_doc(1), _make_full_object_doc(2)]
    params = MagicMock()

    result = ObjectsManager.iterate_results(mock_self, params)

    assert [obj.get_public_id() for obj in result] == [1, 2]
    assert all(isinstance(obj, CmdbObject) for obj in result)
    mock_self.aggregate_query.assert_called_once_with(params, None, None)
    mock_self.iterate_query.assert_not_called()


def test_iterate_results_forwards_user_and_permission() -> None:
    """The ACL arguments are handed to aggregate_query unchanged."""
    mock_self = MagicMock()
    mock_self.aggregate_query.return_value = []
    params, user, permission = MagicMock(), MagicMock(), MagicMock()

    ObjectsManager.iterate_results(mock_self, params, user, permission)

    mock_self.aggregate_query.assert_called_once_with(params, user, permission)


def test_iterate_results_empty_result_is_an_empty_list() -> None:
    """No matching rows yields an empty list rather than None."""
    mock_self = MagicMock()
    mock_self.aggregate_query.return_value = []

    assert ObjectsManager.iterate_results(mock_self, MagicMock()) == []


def test_iterate_results_wraps_failure_as_iteration_error() -> None:
    """A failure in the aggregation surfaces as ObjectsManagerIterationError."""
    mock_self = MagicMock()
    mock_self.aggregate_query.side_effect = BaseManagerIterationError('boom')

    with pytest.raises(ObjectsManagerIterationError):
        ObjectsManager.iterate_results(mock_self, MagicMock())


def test_get_objects_by_wraps_unexpected_error() -> None:
    """A generic failure while fetching objects surfaces as ObjectsManagerGetError."""
    mock_self = MagicMock()
    mock_self.get_many.side_effect = BaseManagerGetError('boom')

    with pytest.raises(ObjectsManagerGetError):
        ObjectsManager.get_objects_by(mock_self)


def test_get_object_type_wraps_base_get_error() -> None:
    """A BaseManagerGetError fetching the type surfaces as ObjectsManagerGetTypeError."""
    mock_self = MagicMock()
    mock_self.get_one_from_other_collection.side_effect = BaseManagerGetError('boom')

    with pytest.raises(ObjectsManagerGetTypeError):
        ObjectsManager.get_object_type(mock_self, 1)


def test_get_object_type_wraps_unexpected_error() -> None:
    """Any other failure fetching the type surfaces as ObjectsManagerGetTypeError."""
    mock_self = MagicMock()
    mock_self.get_one_from_other_collection.side_effect = CmdbTypeInitFromDataError('boom')

    with pytest.raises(ObjectsManagerGetTypeError):
        ObjectsManager.get_object_type(mock_self, 1)


def test_find_objects_wraps_unexpected_error() -> None:
    """A generic failure in the find surfaces as ObjectsManagerGetError."""
    mock_self = MagicMock()
    mock_self.find.side_effect = BaseManagerGetError('boom')

    with pytest.raises(ObjectsManagerGetError):
        ObjectsManager.find_objects(mock_self, {'public_id': 1})


def test_get_new_object_public_id_wraps_get_error() -> None:
    """A BaseManagerGetError from the id counter surfaces as ObjectsManagerGetError."""
    mock_self = MagicMock()
    mock_self.get_next_public_id.side_effect = BaseManagerGetError('boom')

    with pytest.raises(ObjectsManagerGetError):
        ObjectsManager.get_new_object_public_id(mock_self)


def test_aggregate_objects_wraps_iteration_error() -> None:
    """A BaseManagerIterationError from the aggregation surfaces as ObjectsManagerIterationError."""
    mock_self = MagicMock()
    mock_self.aggregate_all.side_effect = BaseManagerIterationError('boom')

    with pytest.raises(ObjectsManagerIterationError):
        ObjectsManager.aggregate_objects(mock_self, [])


def test_aggregate_objects_within_time_limit_reads_under_the_budget() -> None:
    """The pipeline and the budget reach the base method; its rows are the answer"""
    mock_self = MagicMock()
    mock_self.aggregate_within_time_limit.return_value = [{'public_id': 1}]

    assert ObjectsManager.aggregate_objects_within_time_limit(mock_self, ['PIPE'], 4321) == [{'public_id': 1}]
    mock_self.aggregate_within_time_limit.assert_called_once_with(['PIPE'], 4321)


def test_aggregate_objects_within_time_limit_wraps_iteration_error() -> None:
    """A BaseManagerIterationError surfaces as ObjectsManagerIterationError, the error itself inside"""
    mock_self = MagicMock()
    failure = BaseManagerIterationError('boom')
    mock_self.aggregate_within_time_limit.side_effect = failure

    with pytest.raises(ObjectsManagerIterationError) as exc_info:
        ObjectsManager.aggregate_objects_within_time_limit(mock_self, [], 4321)

    assert exc_info.value.args[0] is failure


def test_set_location_field_for_objects_wraps_unexpected_error() -> None:
    """A failure writing the mirrored location field surfaces as ObjectsManagerUpdateError."""
    mock_self = MagicMock()
    mock_self.update_many_raw.side_effect = BaseManagerUpdateError('boom')

    with pytest.raises(ObjectsManagerUpdateError):
        ObjectsManager.set_location_field_for_objects(mock_self, [1], 5)


def test_apply_raw_updates_runs_each_statement_in_order_and_sums_the_modified_counts() -> None:
    """Every statement goes to update_many_raw unchanged; the answer is the total of what they modified."""
    mock_self = MagicMock()
    mock_self.update_many_raw.side_effect = [MagicMock(modified_count=2), MagicMock(modified_count=3)]
    first = RawUpdate(filter_query={'type_id': 1}, update={'$pull': {'fields': {'name': {'$in': ['a']}}}})
    second = RawUpdate(
        filter_query={'type_id': 1}, update={'$push': {'x.$[s].y': 1}}, array_filters=[{'s.section_id': 'm'}],
    )

    assert ObjectsManager.apply_raw_updates(mock_self, [first, second]) == 5
    assert [c.kwargs for c in mock_self.update_many_raw.call_args_list] == [
        {'filter_query': first.filter_query, 'update': first.update, 'array_filters': None},
        {'filter_query': second.filter_query, 'update': second.update, 'array_filters': second.array_filters},
    ]


def test_apply_raw_updates_with_no_statement_touches_nothing() -> None:
    """An empty plan is no database call at all."""
    mock_self = MagicMock()

    assert ObjectsManager.apply_raw_updates(mock_self, []) == 0
    mock_self.update_many_raw.assert_not_called()


def test_apply_raw_updates_wraps_a_failing_statement_and_stops() -> None:
    """A failing statement surfaces as ObjectsManagerUpdateError carrying the cause; later ones do not run."""
    mock_self = MagicMock()
    cause = BaseManagerUpdateError('boom')
    mock_self.update_many_raw.side_effect = cause
    statements = [RawUpdate(filter_query={}, update={'$pull': {}}), RawUpdate(filter_query={}, update={'$pull': {}})]

    with pytest.raises(ObjectsManagerUpdateError) as exc_info:
        ObjectsManager.apply_raw_updates(mock_self, statements)

    assert exc_info.value.__cause__ is cause
    assert mock_self.update_many_raw.call_count == 1


def test_count_objects_by_type_skips_an_empty_match_and_lets_the_failure_through() -> None:
    """No filter and no ACL: the pipeline starts at the $group; a failing aggregation is its iteration error"""
    mock_self = MagicMock()
    mock_self.apply_acl_to_criteria.return_value = {}
    mock_self.aggregate_objects.side_effect = ObjectsManagerIterationError('boom')

    with pytest.raises(ObjectsManagerIterationError):
        ObjectsManager.count_objects_by_type(mock_self, match=None)

    pipeline = mock_self.aggregate_objects.call_args.args[0]
    assert '$match' not in pipeline[0]
    assert '$group' in pipeline[0]


def test_delete_object_wraps_get_type_error_as_delete_error() -> None:
    """An ObjectsManagerGetError while resolving the type surfaces as ObjectsManagerDeleteError."""
    mock_self = MagicMock()
    mock_self.get_one.return_value = {'public_id': 1, 'type_id': 5}
    mock_self.guard_writable_type.side_effect = ObjectsManagerGetTypeError('boom')

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5)):
        with pytest.raises(ObjectsManagerDeleteError):
            ObjectsManager.delete_object(mock_self, 1)


def test_get_mds_references_for_object_wraps_failure() -> None:
    """A failing cross-collection aggregation surfaces as ObjectsManagerIterationError."""
    mock_self = MagicMock()
    mock_self.aggregate_within_time_limit.side_effect = BaseManagerIterationError('boom')

    with pytest.raises(ObjectsManagerIterationError):
        ObjectsManager.get_mds_references_for_object(mock_self, MagicMock(type_id=5, public_id=1), {'$match': {}})


def _references_self(field_rows: list[dict[str, Any]] | None = None,
                     mds_rows: list[dict[str, Any]] | None = None) -> MagicMock:
    """A MagicMock self for references(): the id read answers field_rows, the MDS read mds_rows"""
    mock_self = MagicMock()
    mock_self.query_builder.build.return_value = []
    mock_self.aggregate_within_time_limit.return_value = field_rows or []
    mock_self.get_mds_references_for_object.return_value = mds_rows or []
    mock_self.aggregate_objects_within_time_limit.return_value = []
    return mock_self


def test_the_mds_reference_query_runs_on_the_types_under_its_budget() -> None:
    """A $lookup into the objects per Type, batch by batch: the server stops it on the budget, a later batch too"""
    mock_self = MagicMock()
    mock_self.aggregate_within_time_limit.return_value = []

    ObjectsManager.get_mds_references_for_object(mock_self, MagicMock(type_id=OWNER_TYPE_ID), None,
                                                 MDS_TIME_LIMIT_MS)

    call = mock_self.aggregate_within_time_limit.call_args
    assert (call.args[1], call.kwargs['collection']) == (MDS_TIME_LIMIT_MS, CmdbType.COLLECTION)
    mock_self.aggregate_all.assert_not_called()


def test_the_mds_reference_query_defaults_to_the_query_budget() -> None:
    """Called without one, it still has a budget"""
    mock_self = MagicMock()
    mock_self.aggregate_within_time_limit.return_value = []

    ObjectsManager.get_mds_references_for_object(mock_self, MagicMock(type_id=OWNER_TYPE_ID), None)

    assert mock_self.aggregate_within_time_limit.call_args.args[1] == QUERY_TIME_LIMIT_MS


def test_references_hands_its_budget_to_the_mds_half() -> None:
    """One budget for the whole listing: the parameters' budget reaches all three reads"""
    mock_self = _references_self()
    criteria: dict[str, Any] = {}

    ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), criteria, 0, 0, 'public_id', 1)

    budget: int = mock_self.aggregate_within_time_limit.call_args.args[1]
    assert mock_self.get_mds_references_for_object.call_args.args[2] == budget
    assert mock_self.aggregate_objects_within_time_limit.call_args.args[1] == budget


def test_references_reraises_the_mds_iteration_error() -> None:
    """An ObjectsManagerIterationError from the MDS lookup reaches the route as it is"""
    mock_self = _references_self()
    mock_self.get_mds_references_for_object.side_effect = ObjectsManagerIterationError('boom')

    with pytest.raises(ObjectsManagerIterationError):
        ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), {}, 0, 0, 'public_id', 1)


def test_references_wraps_a_failed_id_read() -> None:
    """The field-reference read is a database read like any other"""
    mock_self = _references_self()
    cause = BaseManagerIterationError('boom')
    mock_self.aggregate_within_time_limit.side_effect = cause

    with pytest.raises(ObjectsManagerIterationError) as raised:
        ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), {}, 0, 0, 'public_id', 1)

    assert raised.value.__cause__ is cause


def test_a_bug_in_the_id_read_propagates_as_itself() -> None:
    """A programming error is not a database failure: it reaches the route's 500 unwrapped"""
    mock_self = _references_self()
    mock_self.aggregate_within_time_limit.side_effect = TypeError('bug')

    with pytest.raises(TypeError):
        ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), {}, 0, 0, 'public_id', 1)


def test_references_reads_only_ids_then_one_page() -> None:
    """The field references are read as ids under the ACL; the union is paged in the database"""
    user = MagicMock()
    mock_self = _references_self([{'public_id': 3}], [{'public_id': 4}, {'public_id': 3}])

    with patch(f'{PATH}.build_reference_page_query', return_value=['page']) as page_query, \
            patch(f'{ENGINE_PATH}.scope_filter', return_value=REFERENCE_SCOPE), \
            patch(f'{ENGINE_PATH}.permitted_types_criteria', return_value=REFERENCE_TYPES):
        result = ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), {}, 10, 20, 'author_id',
                                           -1, user, AccessControlPermission.READ)

    assert mock_self.query_builder.build.call_args.args[1:] == ()
    assert mock_self.query_builder.build.return_value[-1] == {'$project': {'public_id': 1, '_id': 0}}
    page_query.assert_called_once_with(mock_self.query_builder, [3, 4], 10, 20, 'author_id', -1, REFERENCE_SCOPE)
    assert mock_self.aggregate_objects_within_time_limit.call_args.args[0] == ['page']
    assert result.total == 2


def test_references_scopes_all_three_reads_by_the_object_filter() -> None:
    """The field half narrowed by the engine's object filter (the base manager's ACL step); the MDS half handed the
    object filter and the reached Types, the page read the object filter - worked out once"""
    user = MagicMock()
    mock_self = _references_self()
    referenced = MagicMock(public_id=1, type_id=5)

    with patch(f'{ENGINE_PATH}.scope_filter', return_value=REFERENCE_SCOPE) as scope, \
            patch(f'{ENGINE_PATH}.permitted_types_criteria', return_value=REFERENCE_TYPES) as reached, \
            patch(f'{PATH}.build_reference_page_query', return_value=[]) as page_query:
        ObjectsManager.references(mock_self, referenced, [{'$match': {'a': 1}}], 0, 0, 'public_id', 1, user,
                                  AccessControlPermission.READ)

    scope.assert_called_once_with(user, [ScopeOperation.VIEW])
    reached.assert_called_once_with(user, [ScopeOperation.VIEW])
    id_params = mock_self.query_builder.build.call_args.args[0]
    mock_self._apply_acl_to_builder_params.assert_called_once_with(id_params, user, AccessControlPermission.READ)
    assert id_params.criteria[0] == {'$match': {'a': 1}}
    assert mock_self.get_mds_references_for_object.call_args.args[3] == MdsReferenceScope(REFERENCE_SCOPE,
                                                                                         REFERENCE_TYPES)
    assert page_query.call_args.args[6] == REFERENCE_SCOPE


@pytest.mark.parametrize('user, permission', [(None, 'READ'), (MagicMock(), None), (None, None)],
                         ids=['no-user', 'no-permission', 'neither'])
def test_references_without_a_user_and_a_permission_reads_unscoped(user: Any, permission: Any) -> None:
    """No ACL asked for: nothing resolved, nothing narrowed"""
    mock_self = _references_self()

    with patch(f'{ENGINE_PATH}.scope_filter') as scope, \
            patch(f'{PATH}.build_reference_page_query', return_value=[]) as page_query:
        ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), [], 0, 0, 'public_id', 1,
                                  user, permission)

    scope.assert_not_called()
    assert '$nin' not in str(mock_self.query_builder.build.call_args.args[0].criteria)
    assert mock_self.get_mds_references_for_object.call_args.args[3] == MdsReferenceScope({}, None)
    assert page_query.call_args.args[6] == {}


def test_references_with_nothing_denied_does_not_narrow_the_field_half() -> None:
    """An empty exclusion is no stage"""
    mock_self = _references_self()

    with patch(f'{ENGINE_PATH}.scope_filter', return_value={}), \
            patch(f'{ENGINE_PATH}.permitted_types_criteria', return_value={}), \
            patch(f'{PATH}.build_reference_page_query', return_value=[]):
        ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), [], 0, 0, 'public_id', 1,
                                  MagicMock(), AccessControlPermission.READ)

    assert '$nin' not in str(mock_self.query_builder.build.call_args.args[0].criteria)


def test_the_mds_half_builds_its_pipeline_from_the_scope() -> None:
    """The referenced object, the caller's stages and the scope reach the builder; None is an empty scope"""
    mock_self = MagicMock()
    mock_self.aggregate_within_time_limit.return_value = []
    referenced = MagicMock(type_id=OWNER_TYPE_ID)
    criteria: list[dict[str, Any]] = [{'$match': {'a': 1}}]

    with patch(f'{PATH}.build_mds_reference_pipeline', return_value=['mds']) as pipeline:
        ObjectsManager.get_mds_references_for_object(mock_self, referenced, criteria, MDS_TIME_LIMIT_MS,
                                                     MdsReferenceScope(REFERENCE_SCOPE, REFERENCE_TYPES))
        ObjectsManager.get_mds_references_for_object(mock_self, referenced, criteria)

    assert pipeline.call_args_list[0].args == (referenced, criteria, MdsReferenceScope(REFERENCE_SCOPE,
                                                                                       REFERENCE_TYPES))
    assert pipeline.call_args_list[1].args == (referenced, criteria, MdsReferenceScope())
    assert mock_self.aggregate_within_time_limit.call_args.args[0] == ['mds']


def test_an_unreadable_page_document_is_a_failed_read() -> None:
    """A stored document the model can not read is the read's 400, like everywhere else"""
    mock_self = _references_self([{'public_id': 3}])
    mock_self.aggregate_objects_within_time_limit.return_value = [{'public_id': 3}]

    with patch(f'{PATH}.IterationResult', side_effect=CmdbObjectInitFromDataError('bad')):
        with pytest.raises(ObjectsManagerIterationError):
            ObjectsManager.references(mock_self, MagicMock(public_id=1, type_id=5), {}, 0, 0, 'public_id', 1)


# -------------------------------------------------------------------------------------------------------------------- #
#                                     the shared write guard and the delete ordering                                   #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGuardWritableType:
    """
    The one place a write checks the type exists, is active, and that the ACL allows it

    Insert, update and delete wrote the three checks out separately, with three different errors for
    the missing type and three copies of the deactivated-type message.
    """

    def test_it_resolves_the_type_when_none_was_given(self) -> None:
        """The ordinary path: one lookup, and the resolved type handed back to the caller."""
        mock_self = MagicMock()
        object_type = MagicMock(active=True)
        mock_self.get_object_type.return_value = object_type

        with patch(f'{ENGINE_PATH}.verify_type_reachable'):
            resolved = ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, None, None, ObjectsManagerDeleteError, 'removed',
            )

        mock_self.get_object_type.assert_called_once_with(OWNER_TYPE_ID)
        assert resolved is object_type

    def test_a_supplied_type_skips_the_lookup(self) -> None:
        """
        What keeps a bulk delete from resolving the same type once per object

        The caller holding a type map passes it in, and the guard trusts it.
        """
        mock_self = MagicMock()
        object_type = MagicMock(active=True)

        with patch(f'{ENGINE_PATH}.verify_type_reachable'):
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, None, None, ObjectsManagerDeleteError, 'removed', object_type,
            )

        mock_self.get_object_type.assert_not_called()

    def test_a_missing_type_raises_the_callers_own_error(self) -> None:
        """
        Each write reports its own operation

        An insert failing because the type is gone must not surface as a delete error.
        """
        mock_self = MagicMock()
        mock_self.get_object_type.return_value = None

        with pytest.raises(ObjectsManagerInsertError):
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, None, None, ObjectsManagerInsertError, 'created',
            )

    def test_a_deactivated_type_is_refused_with_the_action_in_the_message(self) -> None:
        """The message tells the user what they were trying to do, which is why 'action' is passed."""
        mock_self = MagicMock()
        mock_self.get_object_type.return_value = MagicMock(active=False, name='Server')

        with pytest.raises(AccessDeniedError) as caught:
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, None, None, ObjectsManagerUpdateError, 'updated',
            )

        assert 'updated' in str(caught.value)

    def test_the_acl_is_consulted_with_the_user_and_permission(self) -> None:
        """The access check is the guard's last step: the Type must be reachable - the object is judged by can()"""
        mock_self = MagicMock()
        object_type = MagicMock(active=True)
        mock_self.get_object_type.return_value = object_type
        user = MagicMock()

        with patch(f'{ENGINE_PATH}.verify_type_reachable') as verify:
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, user, AccessControlPermission.DELETE,
                ObjectsManagerDeleteError, 'removed',
            )

        verify.assert_called_once_with(user, [ScopeOperation.DELETE], object_type.public_id)

    def test_a_stored_document_is_judged_with_its_conditions(self) -> None:
        """A delete hands the object it removes: the object is judged too, after the Type"""
        mock_self = MagicMock()
        object_type = MagicMock(active=True)
        user = MagicMock()
        document: dict[str, Any] = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'fields': []}

        with patch(f'{ENGINE_PATH}.verify_type_reachable'), patch(f'{ENGINE_PATH}.verify_object_allowed') as judged:
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, user, AccessControlPermission.DELETE,
                ObjectsManagerDeleteError, 'removed', object_type, document,
            )

        judged.assert_called_once_with(user, [ScopeOperation.DELETE], document)

    def test_an_object_outside_the_scope_is_refused(self) -> None:
        """The object judge's refusal is the guard's"""
        mock_self = MagicMock()

        with patch(f'{ENGINE_PATH}.verify_type_reachable'), \
                patch(f'{ENGINE_PATH}.verify_object_allowed', side_effect=AccessDeniedError('outside')), \
                pytest.raises(AccessDeniedError):
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, MagicMock(), AccessControlPermission.DELETE,
                ObjectsManagerDeleteError, 'removed', MagicMock(active=True), {'type_id': OWNER_TYPE_ID},
            )

    def test_without_a_document_only_the_type_is_judged(self) -> None:
        """A create or an update judges its states with can() - the guard judges no object for them"""
        mock_self = MagicMock()

        with patch(f'{ENGINE_PATH}.verify_type_reachable'), patch(f'{ENGINE_PATH}.verify_object_allowed') as judged:
            ObjectsManager.guard_writable_type(
                mock_self, OWNER_TYPE_ID, MagicMock(), AccessControlPermission.UPDATE,
                ObjectsManagerUpdateError, 'updated', MagicMock(active=True),
            )

        judged.assert_not_called()

    @pytest.mark.parametrize('follow_up', [False, True], ids=['delete_object', 'delete_with_follow_up'])
    def test_both_manager_deletes_hand_the_stored_object(self, follow_up: bool) -> None:
        """A direct manager caller is judged on the object too, not only the route"""
        mock_self = MagicMock()
        stored: dict[str, Any] = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'active': True,
                                  'author_id': 1, 'version': '1.0.0', 'fields': [],
                                  'creation_time': datetime.now(timezone.utc)}
        mock_self.get_one.return_value = stored

        if follow_up:
            ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID)
        else:
            ObjectsManager.delete_object(mock_self, OWNER_OBJECT_ID)

        assert mock_self.guard_writable_type.call_args.args[-1] is stored


class TestDeleteWithFollowUpChecksAccessFirst:
    """
    The ordering defect: the ISMS cascade used to run before the permission check

    A delete the caller was not allowed to make answered 403 with the object's risk assessments and
    their control-measure assignments already deleted - the object survived, its risk history did not.
    """

    def test_a_refused_delete_leaves_the_risk_assessments_alone(self) -> None:
        """Nothing is deleted when the guard refuses - not the cascade, not the object."""
        mock_self = MagicMock()
        mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}
        mock_self.guard_writable_type.side_effect = AccessDeniedError('denied')

        with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
            with pytest.raises(AccessDeniedError):
                ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID, MagicMock(),
                                                     AccessControlPermission.DELETE)

        mock_self.delete_objects_from_risk_assessment_cascade.assert_not_called()
        mock_self.delete_object.assert_not_called()

    def test_a_permitted_delete_cascades_then_deletes(self) -> None:
        """The order the ISMS data depends on: guard, cascade, delete."""
        mock_self = MagicMock()
        mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}
        order: list[str] = []
        mock_self.guard_writable_type.side_effect = lambda *_a, **_k: order.append('guard')
        mock_self.delete_objects_from_risk_assessment_cascade.side_effect = lambda *_: order.append('cascade')
        mock_self.delete_object.side_effect = lambda *_a, **_k: order.append('delete') or True

        with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
            assert ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID) is True

        assert order == ['guard', 'cascade', 'delete']

    def test_a_missing_object_neither_cascades_nor_raises(self) -> None:
        """
        There is nothing to authorise and nothing to delete

        Cascading here would delete the risk assessments of an object that is already gone, on a call
        that answers False.
        """
        mock_self = MagicMock()
        mock_self.get_one.return_value = None

        assert ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID) is False
        mock_self.delete_objects_from_risk_assessment_cascade.assert_not_called()

    def test_the_resolved_type_is_handed_to_the_delete(self) -> None:
        """The guard already resolved it, so delete_object must not look it up a second time."""
        mock_self = MagicMock()
        mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}
        object_type = MagicMock(active=True)
        mock_self.guard_writable_type.return_value = object_type

        with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
            ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID)

        assert mock_self.delete_object.call_args.args[3] is object_type

    def test_a_failing_read_is_wrapped(self) -> None:
        """The read happens outside delete_object now, so it needs its own mapping."""
        mock_self = MagicMock()
        mock_self.get_one.side_effect = BaseManagerGetError('boom')

        with pytest.raises(ObjectsManagerDeleteError):
            ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID)


class TestTheRiskAssessmentCascade:
    """The object delete's ISMS cascade is the shared helper, for OBJECT assessments."""

    def test_the_ids_reach_the_helper_as_an_in_clause(self) -> None:
        """One '$in' query per collection instead of a round trip per object, for OBJECT assessments only."""
        mock_self = MagicMock()

        with patch(f'{PATH}.delete_risk_assessments_of') as cascade:
            ObjectsManager.delete_objects_from_risk_assessment_cascade(mock_self, CASCADE_IDS)

        cascade.assert_called_once_with(
            mock_self.dbm, mock_self.db_name, ObjectReferenceType.OBJECT, {'$in': CASCADE_IDS},
        )

    def test_an_empty_list_does_nothing(self) -> None:
        """A bulk delete of nothing must not query, let alone delete."""
        with patch(f'{PATH}.delete_risk_assessments_of') as cascade:
            ObjectsManager.delete_objects_from_risk_assessment_cascade(MagicMock(), [])

        cascade.assert_not_called()

    def test_the_single_delete_cascades_its_one_object(self) -> None:
        """delete_with_follow_up runs the batched form with the one id"""
        mock_self = MagicMock()
        mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}

        with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
            ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID)

        mock_self.delete_objects_from_risk_assessment_cascade.assert_called_once_with([OWNER_OBJECT_ID])


# -------------------------------------------------------------------------------------------------------------------- #
#                                  the ACL arms: refused, skipped, and re-raised                                       #
# -------------------------------------------------------------------------------------------------------------------- #
class TestAccessDeniedTravelsUnwrapped:
    """
    A denial is not a manager failure

    Every write and single read re-raises AccessDeniedError as-is, so the route can answer 403 rather
    than the 400 its manager-error arm would produce.
    """

    def test_insert_re_raises_a_denial(self) -> None:
        """The guard refuses, and the insert must not turn that into an insert error."""
        mock_self = MagicMock()
        mock_self.guard_writable_type.side_effect = AccessDeniedError('denied')

        with pytest.raises(AccessDeniedError):
            ObjectsManager.insert_object(
                mock_self,
                {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'author_id': 1, 'fields': []},
            )

        mock_self.insert.assert_not_called()

    @pytest.mark.parametrize('transient', [DocumentLockTimeoutError('lock'), DocumentNetworkError('net')],
                             ids=['lock-timeout', 'network'])
    def test_insert_re_raises_a_transient_database_error(self, transient: Exception) -> None:
        """
        A transient failure keeps its identity through the manager

        Re-wrapping it as an insert error would hide the one thing that distinguishes it - the request
        can simply be retried - and the route maps these to 423 / 503 rather than a flat 500.
        """
        mock_self = MagicMock()
        mock_self.insert.side_effect = transient

        with pytest.raises(type(transient)):
            ObjectsManager.insert_object(
                mock_self,
                {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID, 'author_id': 1, 'fields': []},
            )


    def test_update_re_raises_a_denial(self) -> None:
        """Same on the update path."""
        mock_self = MagicMock()
        mock_self.guard_writable_type.side_effect = AccessDeniedError('denied')

        with pytest.raises(AccessDeniedError):
            ObjectsManager.update_object(mock_self, OWNER_OBJECT_ID, {'type_id': OWNER_TYPE_ID, 'fields': []})

        mock_self.update.assert_not_called()

    def test_a_single_read_re_raises_a_denial(self) -> None:
        """
        Reading one object the caller may not see is a 403, not an empty result

        The list reads below are the deliberate exception to that.
        """
        mock_self = MagicMock()
        mock_self.get_one.return_value = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}

        with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)), \
             patch(f'{ENGINE_PATH}.verify_object_allowed', side_effect=AccessDeniedError('denied')):
            with pytest.raises(AccessDeniedError):
                ObjectsManager.get_object(mock_self, OWNER_OBJECT_ID, MagicMock(), AccessControlPermission.READ)

    def test_a_denial_raised_outside_the_per_object_loop_propagates(self) -> None:
        """
        get_objects_by skips the objects the caller may not see - but only those

        A denial from the query itself is a real refusal and reaches the caller.
        """
        mock_self = MagicMock()
        mock_self.get_many.side_effect = AccessDeniedError('denied')

        with pytest.raises(AccessDeniedError):
            ObjectsManager.get_objects_by(mock_self, user=MagicMock(), permission=AccessControlPermission.READ)


class TestListReadsSkipWhatTheCallerMayNotSee:
    """The deliberate exception: a list is filtered rather than refused."""

    def test_get_objects_by_drops_the_inaccessible_objects(self) -> None:
        """
        Two objects, one type the caller may not read - the other object is still returned

        Which also means the list is the caller's list, not the collection's.
        """
        mock_self = MagicMock()
        mock_self.get_many.return_value = [{'type_id': 1}, {'type_id': 2}]
        mock_self._load_types_lookup.return_value = {1: 'allowed-type', 2: 'denied-type'}

        def _verify(_user: Any, _operations: Any, document: dict[str, Any]) -> None:
            if document['type_id'] == 2:
                raise AccessDeniedError('denied')

        with patch(f'{PATH}.CmdbObject.from_data', side_effect=lambda doc: MagicMock(type_id=doc['type_id'])), \
             patch(f'{PATH}.CmdbObject.to_json', side_effect=lambda obj: {'type_id': obj.type_id}), \
             patch(f'{ENGINE_PATH}.verify_object_allowed', side_effect=_verify):
            result = ObjectsManager.get_objects_by(mock_self, user=MagicMock(), permission=AccessControlPermission.READ)

        assert [item.type_id for item in result] == [1]

    def test_count_objects_by_type_leaves_the_denied_types_out_in_its_pipeline(self) -> None:
        """
        The same rule on the grouped count, which feeds the dashboard chart - applied as the pipeline's $match

        So a count shown to a restricted user is their count, not the total, and no type is read per group
        """
        mock_self = MagicMock()
        user, permission = MagicMock(), AccessControlPermission.READ
        narrowed = {'active': True, 'type_id': {'$nin': [2]}}
        mock_self.apply_acl_to_criteria.return_value = narrowed
        mock_self.aggregate_objects.return_value = [{'_id': 1, 'count': 3}]

        grouped = ObjectsManager.count_objects_by_type(mock_self, {'active': True}, user, permission)

        mock_self.apply_acl_to_criteria.assert_called_once_with({'active': True}, user, permission)
        assert mock_self.aggregate_objects.call_args.args[0][0] == {'$match': narrowed}
        assert grouped == [{'_id': 1, 'count': 3}]
        mock_self.get_object_type.assert_not_called()


class TestTheFilterShapesBothQueryBuildersAccept:
    """A criterion may be one match stage or a whole pipeline, and both paths are live."""

    def test_the_mds_reference_query_accepts_a_single_match(self) -> None:
        """A dict filter is appended as one stage."""
        mock_self = MagicMock()
        mock_self.aggregate_within_time_limit.return_value = []
        referenced = MagicMock(type_id=OWNER_TYPE_ID)

        ObjectsManager.get_mds_references_for_object(mock_self, referenced, {'$match': {'active': True}})

        pipeline = mock_self.aggregate_within_time_limit.call_args.args[0]

        assert {'$match': {'active': True}} in pipeline

    def test_the_reference_query_accepts_a_single_match(self) -> None:
        """The same shape on the reference lookup."""
        mock_self = _references_self()

        with patch(f'{PATH}.BuilderParameters') as builder_params:
            ObjectsManager.references(mock_self, MagicMock(), {'$match': {'active': True}}, 10, 0, 'public_id', 1)

        pipeline = builder_params.call_args.kwargs['criteria']

        assert {'$match': {'active': True}} in pipeline


class TestTheMdsMerge:
    """Merging the MDS reference hits into the ordinary ones."""

    def test_the_mds_reference_query_tolerates_no_filter_at_all(self) -> None:
        """
        A criterion that is neither a match nor a pipeline contributes nothing

        Pinned as tolerated rather than refused: the reference lookup is called internally with
        whatever the route parsed, and an empty search there means "no extra filter", not an error.
        """
        mock_self = MagicMock()
        mock_self.aggregate_within_time_limit.return_value = []

        ObjectsManager.get_mds_references_for_object(mock_self, MagicMock(type_id=OWNER_TYPE_ID), None)

        pipeline = mock_self.aggregate_within_time_limit.call_args.args[0]

        assert all('$match' not in str(stage) or 'fields' in str(stage) for stage in pipeline[:1])

    def test_the_reference_query_tolerates_no_filter_at_all(self) -> None:
        """The same tolerance on the reference lookup."""
        mock_self = _references_self()

        with patch(f'{PATH}.BuilderParameters') as builder_params:
            ObjectsManager.references(mock_self, MagicMock(), None, 10, 0, 'public_id', 1)

        assert isinstance(builder_params.call_args.kwargs['criteria'], list)


# -------------------------------------------------------------------------------------------------------------------- #
#                                a programming error propagates as itself, not wrapped                                 #
# -------------------------------------------------------------------------------------------------------------------- #
def _delete_ready_mock() -> MagicMock:
    """A mock_self whose stored object exists, so delete_object reaches its write"""
    mock_self = MagicMock()
    mock_self.get_one.return_value = {'public_id': 1, 'type_id': 5}

    return mock_self


# Each method, the delegate a bug is injected into, and how the method is called
UNWRAPPED_BUG_CASES = [
    ('get_one', lambda mgr: ObjectsManager.get_object(mgr, 1)),
    ('iterate_query', lambda mgr: ObjectsManager.iterate(mgr, MagicMock())),
    ('aggregate_query', lambda mgr: ObjectsManager.iterate_results(mgr, MagicMock())),
    ('get_many', lambda mgr: ObjectsManager.get_objects_by(mgr)),
    ('aggregate_objects', lambda mgr: ObjectsManager.count_objects_by_type(mgr)),
    ('get_one_from_other_collection', lambda mgr: ObjectsManager.get_object_type(mgr, 5)),
    ('find', lambda mgr: ObjectsManager.find_objects(mgr, {})),
    ('count_documents', lambda mgr: ObjectsManager.count_objects(mgr, {})),
    ('aggregate_within_time_limit',
     lambda mgr: ObjectsManager.get_mds_references_for_object(mgr, MagicMock(), {})),
    ('aggregate_within_time_limit', lambda mgr: ObjectsManager.references(mgr, MagicMock(), {}, 10, 0, 'public_id', 1)),
    ('update', lambda mgr: ObjectsManager.update_object(mgr, 1, {'type_id': 5})),
    ('delete', lambda mgr: ObjectsManager.delete_object(mgr, 1)),
    ('get_one', lambda mgr: ObjectsManager.delete_with_follow_up(mgr, 1)),
    ('update_many_raw', lambda mgr: ObjectsManager.delete_all_object_references(mgr, [1])),
    ('update_many_raw', lambda mgr: ObjectsManager.set_location_field_for_objects(mgr, [1], 2)),
    ('update_many_raw', lambda mgr: ObjectsManager.apply_raw_updates(mgr, [MagicMock()])),
    ('insert', lambda mgr: ObjectsManager.insert_object(mgr, {'type_id': 5})),
]
UNWRAPPED_BUG_IDS = ['get_object', 'iterate', 'iterate_results', 'get_objects_by', 'count_objects_by_type',
                     'get_object_type', 'find_objects', 'count_objects', 'get_mds_references_for_object',
                     'references', 'update_object', 'delete_object', 'delete_with_follow_up',
                     'delete_all_object_references', 'set_location_field_for_objects', 'apply_raw_updates',
                     'insert_object']


@pytest.mark.parametrize('delegate, operation', UNWRAPPED_BUG_CASES, ids=UNWRAPPED_BUG_IDS)
def test_a_programming_error_propagates_as_itself(delegate: str, operation) -> None:
    """
    Wrapped, a bug read as "Failed to ... from the database" - the route's 400. Now only the delegate's own typed
    failure is the method's error; a TypeError reaches the route's generic tail, which answers 500
    """
    mock_self = _delete_ready_mock()
    failure = TypeError('a programming error')
    getattr(mock_self, delegate).side_effect = failure

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5, public_id=1)), \
         patch(f'{PATH}.CmdbObject.to_json', return_value={'type_id': 5}):
        with pytest.raises(TypeError) as caught:
            operation(mock_self)

    assert caught.value is failure


@pytest.mark.parametrize('typed, expected', [
    (BaseManagerInsertError('write failed'), ObjectsManagerInsertError),
    (ObjectsManagerGetTypeError('type unreadable'), ObjectsManagerInsertError),
], ids=['insert-failed', 'type-unreadable'])
def test_insert_object_wraps_its_expected_failures(typed: Exception, expected: type[Exception]) -> None:
    """The write's own failure and the type read the guard makes are the insert error - the route's 400"""
    mock_self = MagicMock()
    mock_self.insert.side_effect = typed

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5)), \
         patch(f'{PATH}.CmdbObject.to_json', return_value={'type_id': 5}):
        with pytest.raises(expected) as caught:
            ObjectsManager.insert_object(mock_self, {'type_id': 5})

    assert caught.value.args[0] is typed


def test_insert_object_hands_a_known_type_to_the_guard() -> None:
    """A caller holding the type passes it, so the guard does not read it again"""
    mock_self = MagicMock()
    object_type = MagicMock()

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5)), \
         patch(f'{PATH}.CmdbObject.to_json', return_value={'type_id': 5}):
        ObjectsManager.insert_object(mock_self, {'type_id': 5}, object_type=object_type)

    assert mock_self.guard_writable_type.call_args.args[-1] is object_type


def test_delete_object_with_the_stored_object_reads_nothing() -> None:
    """The caller's copy of the stored object stands in for the read"""
    mock_self = MagicMock()

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5)):
        ObjectsManager.delete_object(mock_self, 1, stored_object={'public_id': 1, 'type_id': 5})

    mock_self.get_one.assert_not_called()
    mock_self.delete.assert_called_once_with({'public_id': 1})


def test_delete_with_follow_up_reads_the_object_once() -> None:
    """The object it read for the guard is handed to delete_object, which therefore reads nothing"""
    mock_self = MagicMock()
    stored = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}
    mock_self.get_one.return_value = stored

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
        ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID)

    mock_self.get_one.assert_called_once_with(OWNER_OBJECT_ID)
    assert mock_self.delete_object.call_args.args[-1] is stored


def test_delete_with_follow_up_with_the_stored_object_reads_nothing() -> None:
    """A caller that already read the object (the import's overwrite) costs no read at all"""
    mock_self = MagicMock()
    stored = {'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}
    object_type = MagicMock()

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=OWNER_TYPE_ID)):
        ObjectsManager.delete_with_follow_up(mock_self, OWNER_OBJECT_ID, object_type=object_type,
                                             stored_object=stored)

    mock_self.get_one.assert_not_called()
    assert mock_self.guard_writable_type.call_args.args[-2] is object_type
    assert mock_self.guard_writable_type.call_args.args[-1] is stored
    assert mock_self.delete_object.call_args.args[-1] is stored


def test_delete_object_wraps_a_failed_delete() -> None:
    """BaseManagerDeleteError is the delete error"""
    mock_self = _delete_ready_mock()
    failure = BaseManagerDeleteError('delete failed')
    mock_self.delete.side_effect = failure

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5)):
        with pytest.raises(ObjectsManagerDeleteError) as caught:
            ObjectsManager.delete_object(mock_self, 1)

    assert caught.value.args[0] is failure


def test_get_objects_by_refuses_an_object_whose_type_is_gone() -> None:
    """
    Read for a user, an object of a deleted type has no ACL to judge: the read fails, as it did before

    It used to fail inside the type check on the missing type, wrapped by the catch-all; the failure is explicit now
    """
    mock_self = MagicMock()
    mock_self.get_many.return_value = [{'public_id': 1, 'type_id': 5}]
    mock_self._load_types_lookup.return_value = {}  # pylint: disable=protected-access

    with patch(f'{PATH}.CmdbObject.from_data', return_value=MagicMock(type_id=5, public_id=1)):
        with pytest.raises(ObjectsManagerGetError, match='does not exist'):
            ObjectsManager.get_objects_by(mock_self, user=MagicMock(), permission=AccessControlPermission.READ)


def test_count_objects_by_type_returns_a_group_whose_type_is_gone() -> None:
    """A count judges no type: the group of a deleted type comes back, and the caller decides what to show"""
    mock_self = MagicMock()
    mock_self.apply_acl_to_criteria.return_value = {}
    mock_self.aggregate_objects.return_value = [{'_id': 5, 'count': 1}]

    assert ObjectsManager.count_objects_by_type(mock_self, user=MagicMock(), permission=MagicMock()) == [
        {'_id': 5, 'count': 1},
    ]


def test_load_types_lookup_lets_a_bug_through() -> None:
    """Only a drifted type document is skipped silently - a bug is not"""
    mock_self = MagicMock()
    mock_self.get_many_from_other_collection.return_value = [{'public_id': 5}]

    with patch(f'{PATH}.CmdbType.from_data', side_effect=TypeError('a programming error')):
        with pytest.raises(TypeError):
            ObjectsManager._load_types_lookup(mock_self, [5])  # pylint: disable=protected-access


def test_count_objects_by_type_groups_by_type_with_the_count_alone_largest_first() -> None:
    """No whole document per group ($$ROOT) - the type id and the count - and a stable order for equal counts"""
    mock_self = MagicMock()
    mock_self.apply_acl_to_criteria.return_value = {}
    mock_self.aggregate_objects.return_value = []

    ObjectsManager.count_objects_by_type(mock_self)

    group_stage, sort_stage = mock_self.aggregate_objects.call_args.args[0]
    assert group_stage == {'$group': {'_id': '$type_id', 'count': {'$sum': 1}}}
    assert sort_stage == {'$sort': {'count': -1, '_id': 1}}


def test_update_object_wraps_a_failed_write() -> None:
    """BaseManagerUpdateError is the update error - the route's 400"""
    mock_self = MagicMock()
    failure = BaseManagerUpdateError('write failed')
    mock_self.update.side_effect = failure

    with pytest.raises(ObjectsManagerUpdateError) as caught:
        ObjectsManager.update_object(mock_self, 1, {'type_id': 5})

    assert caught.value.args[0] is failure


@pytest.mark.parametrize('undecodable', [{'$oid': 'not-an-object-id'}, {'$uuid': 'nope'}, {'$regex': '('}],
                         ids=['oid', 'uuid', 'regex'])
def test_update_object_refuses_an_undecodable_wrapper_value(undecodable: dict[str, str]) -> None:
    """A wrapper value in the caller's document the codec cannot decode is the update's 400, and nothing is written"""
    mock_self = MagicMock()

    with pytest.raises(ObjectsManagerUpdateError):
        ObjectsManager.update_object(mock_self, 1, {'type_id': 5, 'fields': [{'name': 'f', 'value': undecodable}]})

    mock_self.update.assert_not_called()
    mock_self.guard_writable_type.assert_not_called()


def test_update_object_refuses_an_object_its_model_cannot_serialise() -> None:
    """The model's own to_json error is the update's 400, carried as the wrapper's argument; nothing is written"""
    mock_self = MagicMock()
    failure = CmdbObjectToJsonError('unserialisable')

    with patch(f'{PATH}.CmdbObject.to_json', side_effect=failure), pytest.raises(ObjectsManagerUpdateError) as caught:
        ObjectsManager.update_object(mock_self, 1, MagicMock(spec=CmdbObject))

    assert caught.value.args[0] is failure
    mock_self.update.assert_not_called()


def test_update_object_lets_a_bug_in_the_round_trip_through() -> None:
    """Only the codec's undecodable-value errors are the caller's - any other error there is a bug"""
    mock_self = MagicMock()

    with patch(f'{PATH}.bson_round_trip', side_effect=TypeError('bug')), pytest.raises(TypeError, match='bug'):
        ObjectsManager.update_object(mock_self, 1, {'type_id': 5})


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  iterate_documents                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
DENIED_TYPE_IDS: list[int] = [9, 3]


def test_iterate_documents_answers_the_raw_rows_and_the_total() -> None:
    """No CmdbObject is built: the rows are the aggregation's documents"""
    mock_self = MagicMock()
    rows = [{'public_id': 1, 'type_id': 5}]
    mock_self.iterate_query.return_value = (rows, 7)
    builder_params = MagicMock()

    assert ObjectsManager.iterate_documents(mock_self, builder_params) == (rows, 7)
    mock_self.iterate_query.assert_called_once_with(builder_params)


def test_iterate_documents_narrows_the_criteria_by_the_object_filter() -> None:
    """Into the criteria, so the rows and the total are narrowed alike"""
    mock_self = MagicMock()
    mock_self.iterate_query.return_value = ([], 0)
    builder_params = MagicMock()
    scope_criteria: dict[str, Any] = {'type_id': {'$nin': DENIED_TYPE_IDS}}

    ObjectsManager.iterate_documents(mock_self, builder_params, scope_criteria)

    builder_params.add_criteria.assert_called_once_with(scope_criteria)


def test_iterate_documents_without_denied_types_narrows_nothing() -> None:
    """The cable picker reads without the candidates' ACL (its deliberate exception)"""
    mock_self = MagicMock()
    mock_self.iterate_query.return_value = ([], 0)
    builder_params = MagicMock()

    ObjectsManager.iterate_documents(mock_self, builder_params)

    builder_params.add_criteria.assert_not_called()


def test_iterate_documents_wraps_a_failed_read_with_the_failure_itself() -> None:
    """The manager's own error, so a route catches ObjectsManagerIterationError and not a BaseManager one"""
    mock_self = MagicMock()
    failure = BaseManagerIterationError('db')
    mock_self.iterate_query.side_effect = failure

    with pytest.raises(ObjectsManagerIterationError) as caught:
        ObjectsManager.iterate_documents(mock_self, MagicMock())

    assert caught.value.args[0] is failure


def test_iterate_documents_lets_a_bug_through() -> None:
    """Not a failed read: it reaches the route as itself"""
    mock_self = MagicMock()
    mock_self.iterate_query.side_effect = TypeError('bug')

    with pytest.raises(TypeError, match='bug'):
        ObjectsManager.iterate_documents(mock_self, MagicMock())


def test_get_summary_lines_lookup_wraps_a_failed_type_read() -> None:
    """The types behind the lines are read too; that read failing is the lookup's error, not a raw BaseManager one"""
    mock_self = MagicMock()
    mock_self.find_objects.return_value = [{'public_id': OWNER_OBJECT_ID, 'type_id': OWNER_TYPE_ID}]
    failure = BaseManagerGetError('db')
    mock_self._load_types_lookup.side_effect = failure

    with pytest.raises(ObjectsManagerGetError) as caught:
        ObjectsManager.get_summary_lines_lookup(mock_self, [OWNER_OBJECT_ID])

    assert caught.value.args[0] is failure
