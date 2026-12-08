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
Unit tests for cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_helper

Pure tests: no Mongo. The render path patches RenderList at the helper module path; the
validation helper drives a MagicMock ObjectsManager. Only the helpers' own branch logic is
exercised (view dispatch, the type-schema / field-name guards, the special_type comparison)
"""
from datetime import datetime, timezone
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from flask import Flask
from werkzeug.exceptions import BadRequest, Forbidden, HTTPException

from cmdb.models.access_model import ScopeOperation

from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_helper import (
    _location_scope,
    build_count_criteria,
    render_or_native,
    render_mds_reference,
    build_field_value_map,
    build_mds_value_map,
    build_object_value_view,
    is_special_type_changed,
    validate_and_fill_object_fields,
    validate_required_object_fields,
    validate_object_field_values,
    guard_object_write_license,
    to_normalized_cmdb_object,
    _check_new_object,
    with_decoded_values,
    build_new_object_data,
    apply_object_update,
    write_object_update,
    sync_select_field_options,
    collect_unknown_select_values,
    guard_predefined_select_options,
    delete_one_cascade,
    guard_config_item_limit,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_patch_helper import (
    build_patched_object_data,
    create_patch_multi_data_rows,
    delete_patch_multi_data_rows,
    edit_patch_multi_data_rows,
    merge_patch_fields,
    validate_object_patch_payload,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper import (
    RELATION_DELETE_LOG_PROJECTION,
    emit_object_state_change_events,
    emit_object_update_events,
    handle_create_object_log,
    handle_delete_invalid_object_relations,
    handle_delete_object_location,
    handle_notify_webhooks,
    render_single_object,
)
from cmdb.manager.objects_config_item_helper import config_item_criteria
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import ObjectViewMode
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_write_context import ObjectWriteContext
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_update_read import (
    UpdateTarget,
    resolve_object_type,
)
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType, SectionType
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model import TEXT_VALUE_MAX_LENGTH
from cmdb.framework.object_field_value_constants import FieldValueError
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import (
    FIELD_VALUE_ERROR_SEPARATOR,
)
from cmdb.models.webhook_model.webhook_event_type_enum import WebhookEventType
from cmdb.models.log_model.log_action_enum import LogAction
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.security.license.license_constants import LicenseFeature
from tests.utils.ipam_doc_builders import make_type_doc
from cmdb.errors.manager import BaseManagerGetError, BaseManagerUpdateError
from cmdb.errors.manager.media_files_manager import MediaFileManagerUpdateError
from cmdb.errors.manager.ports_manager import PortsManagerDeleteError
from cmdb.errors.manager.rack_mounts_manager import RackMountsManagerDeleteError
# -------------------------------------------------------------------------------------------------------------------- #

HTTP_INTERNAL_SERVER_ERROR: int = 500
HTTP_BAD_REQUEST: int = 400

HELPER_PATH: str = 'cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_helper'
READ_PATH: str = 'cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_update_read'


@pytest.fixture(name='flask_app')
def fixture_flask_app() -> Flask:
    """Minimal app carrying the cloud_mode flag the cloud-only guards branch on."""
    app = Flask(__name__)
    app.cloud_mode = False

    return app

# A select field owned by a predefined section template: its options may not be extended by a write
PREDEFINED_TEMPLATE: str = 'dg-ipam-interface'
PROTECTED_SELECT_FIELD: str = 'dg-interface-type'


def _context(objects_manager: MagicMock) -> ObjectWriteContext:
    """A write context around the given objects manager, every other handle a MagicMock."""
    return ObjectWriteContext(MagicMock(), objects_manager, MagicMock(), MagicMock())


# Millisecond precision, as MongoDB stores a datetime - an update decodes its candidate at that precision
STORED_CREATION_TIME: datetime = datetime(2026, 11, 30, 12, 0, 0, 123000, tzinfo=timezone.utc)


def _make_object(fields: list[dict[str, Any]], special_type: Any = None, public_id: int = 1) -> CmdbObject:
    """Builds a minimal valid CmdbObject for the helper unit tests."""
    return CmdbObject(
        public_id=public_id,
        type_id=1,
        version='1.0.0',
        creation_time=STORED_CREATION_TIME,
        author_id=1,
        active=True,
        fields=fields,
        special_type=special_type,
    )


# -------------------------------------------------------------------------------------------------------------------- #
#                                                 render_or_native                                                     #
# -------------------------------------------------------------------------------------------------------------------- #
class TestRenderOrNative:
    """render_or_native dispatches on the view mode and rejects unknown views with 400."""

    def test_native_returns_object_dicts(self) -> None:
        """The native view returns each object's __dict__ unchanged."""
        objects = [SimpleNamespace(public_id=1), SimpleNamespace(public_id=2)]

        result = render_or_native(ObjectViewMode.NATIVE, objects, MagicMock())

        assert result == [{'public_id': 1}, {'public_id': 2}]

    def test_render_delegates_to_render_list(self) -> None:
        """The render view delegates to RenderList(...).render_result_list(raw=True)."""
        objects = [SimpleNamespace()]

        with patch(f'{HELPER_PATH}.RenderList') as render_list_ctor:
            render_list_ctor.return_value.render_result_list.return_value = ['rendered']

            result = render_or_native(ObjectViewMode.RENDER, objects, MagicMock())

        assert result == ['rendered']
        render_list_ctor.return_value.render_result_list.assert_called_once_with(raw=True)

    def test_values_returns_name_keyed_maps(self) -> None:
        """The values view reshapes each object's fields into a name-keyed map."""
        objects = [SimpleNamespace(public_id=1,
                                   fields=[{'name': 'hostname', 'value': 'srv-01', 'type': 'text'}],
                                   multi_data_sections=[])]

        result = render_or_native(ObjectViewMode.VALUES, objects, MagicMock())

        assert result == [{'public_id': 1, 'fields': {'hostname': 'srv-01'}, 'multi_data_sections': {}}]

    def test_values_answers_one_view_per_object_in_order(self) -> None:
        """A list page keeps its order, and each object is reshaped on its own"""
        objects = [SimpleNamespace(public_id=public_id,
                                   fields=[{'name': 'hostname', 'value': f'srv-{public_id}', 'type': 'text'}],
                                   multi_data_sections=[])
                   for public_id in (3, 1, 2)]

        result = render_or_native(ObjectViewMode.VALUES, objects, MagicMock())

        assert [(view['public_id'], view['fields']) for view in result] == [
            (3, {'hostname': 'srv-3'}), (1, {'hostname': 'srv-1'}), (2, {'hostname': 'srv-2'}),
        ]

    def test_values_never_renders(self) -> None:
        """
        The values view is built from the stored document, never from a render

        Its whole purpose is to skip the renderer, so RenderList must not be constructed - that is
        what makes it cheaper than the render view rather than a reshape on top of it.
        """
        objects = [SimpleNamespace(public_id=1, fields=[], multi_data_sections=[])]

        with patch(f'{HELPER_PATH}.RenderList') as render_list_ctor:
            render_or_native(ObjectViewMode.VALUES, objects, MagicMock())

        render_list_ctor.assert_not_called()

    def test_unknown_view_aborts_400(self) -> None:
        """An unrecognised view mode aborts with HTTP 400."""
        with pytest.raises(HTTPException) as exc_info:
            render_or_native('something-else', [], MagicMock())

        assert exc_info.value.code == 400


MDS_OBJECT_ID: int = 7


class TestRenderMdsReference:
    """render_mds_reference builds an object's reference block from a render of the object itself."""

    def test_it_renders_without_reference_expansion(self) -> None:
        """The block reads the object's own values; what it references is not loaded"""
        referenced, user = SimpleNamespace(public_id=MDS_OBJECT_ID), MagicMock(name='user')

        with patch(f'{HELPER_PATH}.CmdbMultiRender') as render_ctor:
            render_mds_reference(referenced, user)

        render_ctor.assert_called_once_with([referenced], user)

    def test_it_answers_the_objects_own_reference(self) -> None:
        """The reference is asked for the rendered object's own id"""
        referenced = SimpleNamespace(public_id=MDS_OBJECT_ID)

        with patch(f'{HELPER_PATH}.CmdbMultiRender') as render_ctor:
            render_ctor.return_value.get_mds_reference.return_value = {'object_id': MDS_OBJECT_ID}

            assert render_mds_reference(referenced, MagicMock()) == {'object_id': MDS_OBJECT_ID}

        render_ctor.return_value.get_mds_reference.assert_called_once_with(MDS_OBJECT_ID)


# -------------------------------------------------------------------------------------------------------------------- #
#                                              is_special_type_changed                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
class TestIsSpecialTypeChanged:
    """is_special_type_changed reports a difference between two special_type values."""

    @pytest.mark.parametrize('old,new,expected', [
        (None, None, False),
        ('SUBNET', 'SUBNET', False),
        (None, 'SUBNET', True),
        ('SUBNET', None, True),
        ('SUBNET', 'VLAN', True),
        # Falsy values all mean "no special type" and must be treated as equivalent
        ('', None, False),   # stored empty-string vs omitted payload key (the Update-Error report)
        (None, '', False),
        ('', '', False),
        ('', 'SUBNET', True),
        ('SUBNET', '', True),
    ])
    def test_difference_detection(self, old: Any, new: Any, expected: bool) -> None:
        """Returns True only when the two values differ (falsy values normalised to 'no special type')."""
        assert is_special_type_changed(old, new) is expected


# -------------------------------------------------------------------------------------------------------------------- #
#                                          validate_and_fill_object_fields                                             #
# -------------------------------------------------------------------------------------------------------------------- #
class TestValidateAndFillObjectFields:
    """validate_and_fill_object_fields guards type / field validity and stamps every entry with its declared type"""

    @staticmethod
    def _manager(type_schema: dict[str, Any] | None) -> MagicMock:
        """A MagicMock ObjectsManager whose get_object_type returns the given schema."""
        manager = MagicMock()
        manager.get_object_type.return_value = type_schema
        return manager

    def test_missing_type_id_aborts_400(self) -> None:
        """An object payload without type_id is rejected with 400."""
        with pytest.raises(HTTPException) as exc_info:
            validate_and_fill_object_fields(self._manager({'fields': []}), {'fields': []})

        assert exc_info.value.code == 400

    def test_missing_type_schema_aborts_400(self) -> None:
        """When the type cannot be resolved the request is rejected with 400 (not a 500 crash)."""
        with pytest.raises(HTTPException) as exc_info:
            validate_and_fill_object_fields(self._manager(None), {'type_id': 5, 'fields': []})

        assert exc_info.value.code == 400

    def test_unknown_field_aborts_400(self) -> None:
        """A field not declared by the type is rejected with 400."""
        manager = self._manager({'fields': [{'name': 'known', 'type': 'text'}]})

        with pytest.raises(HTTPException) as exc_info:
            validate_and_fill_object_fields(manager, {'type_id': 5, 'fields': [{'name': 'ghost', 'value': 'x'}]})

        assert exc_info.value.code == 400

    def test_backfills_missing_field_type(self) -> None:
        """A field present in the type but missing its 'type' key gets the type backfilled in place."""
        manager = self._manager({'fields': [{'name': 'known', 'type': 'text'}]})
        object_data = {'type_id': 5, 'fields': [{'name': 'known', 'value': 'x'}]}

        validate_and_fill_object_fields(manager, object_data)

        assert object_data['fields'][0]['type'] == 'text'

    def test_a_sent_type_is_overwritten_with_the_declared_one(self) -> None:
        """The entry's type is the server's: a client cannot store a type its field does not have"""
        manager = self._manager({'fields': [{'name': 'known', 'type': 'select'}]})
        object_data = {'type_id': 5, 'fields': [{'name': 'known', 'type': 'text', 'value': 'x'}]}

        validate_and_fill_object_fields(manager, object_data)

        assert object_data['fields'][0] == {'name': 'known', 'type': 'select', 'value': 'x'}

    def test_an_mds_row_entry_is_stamped_too(self) -> None:
        """Rows carry the same triple, and the same rule"""
        manager = self._manager({'fields': [{'name': 'row-field', 'type': 'date'}]})
        object_data = {
            'type_id': 5,
            'fields': [],
            'multi_data_sections': [{'values': [{'data': [
                {'name': 'row-field', 'type': 'text', 'value': 'y'},
                {'name': 'row-field', 'value': 'z'},
            ]}]}],
        }

        validate_and_fill_object_fields(manager, object_data)

        row = object_data['multi_data_sections'][0]['values'][0]['data']
        assert [entry['type'] for entry in row] == ['date', 'date']
        assert [entry['value'] for entry in row] == ['y', 'z']

    def test_validates_multi_data_section_rows(self) -> None:
        """MDS row fields are validated too: an unknown MDS field aborts with 400."""
        manager = self._manager({'fields': [{'name': 'known', 'type': 'text'}]})
        object_data = {
            'type_id': 5,
            'fields': [{'name': 'known', 'type': 'text', 'value': 'x'}],
            'multi_data_sections': [{'values': [{'data': [{'name': 'ghost', 'value': 'y'}]}]}],
        }

        with pytest.raises(HTTPException) as exc_info:
            validate_and_fill_object_fields(manager, object_data)

        assert exc_info.value.code == 400


# -------------------------------------------------------------------------------------------------------------------- #
#                                          validate_required_object_fields                                             #
# -------------------------------------------------------------------------------------------------------------------- #
class TestValidateRequiredObjectFields:
    """validate_required_object_fields refuses a write that leaves a required field of the type empty."""

    REQUIRED_FIELD: str = 'req-name'
    OPTIONAL_FIELD: str = 'opt-note'
    ROW_FIELD: str = 'req-row'
    MDS_SECTION: str = 'rows'

    @classmethod
    def _type(cls, required: bool = True) -> CmdbType:
        """A CmdbType with one (optionally required) plain field and one required MDS row field"""
        fields: list[dict[str, Any]] = [
            {'type': FieldType.TEXT.value, 'name': cls.REQUIRED_FIELD, 'label': 'Name', 'required': required},
            {'type': FieldType.TEXT.value, 'name': cls.OPTIONAL_FIELD, 'label': 'Note'},
            {'type': FieldType.TEXT.value, 'name': cls.ROW_FIELD, 'label': 'Row', 'required': required},
        ]
        sections: list[dict[str, Any]] = [
            {
                'type': SectionType.SECTION.value,
                'name': 'information',
                'label': 'Information',
                'fields': [cls.REQUIRED_FIELD, cls.OPTIONAL_FIELD],
            },
            {
                'type': SectionType.MDS_SECTION.value,
                'name': cls.MDS_SECTION,
                'label': 'Rows',
                'fields': [cls.ROW_FIELD],
            },
        ]

        return CmdbType.from_data(make_type_doc(5, 'required-demo', fields=fields, sections=sections))

    def test_a_complete_object_passes(self) -> None:
        """Every required field carrying a value is accepted."""
        object_data = {
            'fields': [{'name': self.REQUIRED_FIELD, 'value': 'x'}],
            'multi_data_sections': [{
                'section_id': self.MDS_SECTION,
                'values': [{'multi_data_id': 1, 'data': [{'name': self.ROW_FIELD, 'value': 'y'}]}],
            }],
        }

        validate_required_object_fields(object_data, self._type())

    def test_a_type_without_required_fields_is_never_rejected(self) -> None:
        """Nothing being required short-circuits the check, whatever the payload carries."""
        validate_required_object_fields({'fields': [{'name': self.REQUIRED_FIELD, 'value': ''}]},
                                        self._type(required=False))

    @pytest.mark.parametrize('fields', [
        [],
        [{'name': 'req-name', 'value': ''}],
        [{'name': 'req-name', 'value': None}],
    ])
    def test_an_empty_or_absent_required_field_aborts_400(self, fields: list[dict[str, Any]]) -> None:
        """A required field the payload leaves empty - or does not carry at all - is a 400."""
        with pytest.raises(HTTPException) as exc_info:
            validate_required_object_fields({'fields': fields}, self._type())

        assert exc_info.value.code == 400
        assert self.REQUIRED_FIELD in exc_info.value.description

    def test_an_empty_required_row_field_aborts_400(self) -> None:
        """A multi-data row leaving its required field empty is a 400 naming the section."""
        object_data = {
            'fields': [{'name': self.REQUIRED_FIELD, 'value': 'x'}],
            'multi_data_sections': [{
                'section_id': self.MDS_SECTION,
                'values': [{'multi_data_id': 1, 'data': [{'name': self.ROW_FIELD, 'value': ''}]}],
            }],
        }

        with pytest.raises(HTTPException) as exc_info:
            validate_required_object_fields(object_data, self._type())

        assert exc_info.value.code == 400
        assert self.MDS_SECTION in exc_info.value.description

    def test_both_scopes_are_reported_in_one_message(self) -> None:
        """A payload failing on both scopes is rejected once, with both messages joined."""
        object_data = {
            'fields': [],
            'multi_data_sections': [{
                'section_id': self.MDS_SECTION,
                'values': [{'multi_data_id': 1, 'data': []}],
            }],
        }

        with pytest.raises(HTTPException) as exc_info:
            validate_required_object_fields(object_data, self._type())

        assert exc_info.value.description.count('Missing value for required field(s)') == 2


# -------------------------------------------------------------------------------------------------------------------- #
#                                          validate_object_field_values                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class TestValidateObjectFieldValues:
    """validate_object_field_values refuses a write storing a value its field does not allow."""

    TEXT_FIELD: str = 'a-text'
    CODE_FIELD: str = 'a-code'
    CODE_REGEX: str = '[A-Z]+'
    TOO_LONG: str = 'x' * (TEXT_VALUE_MAX_LENGTH + 1)

    @classmethod
    def _type(cls) -> CmdbType:
        """A CmdbType with a plain text field and a patterned one"""
        fields: list[dict[str, Any]] = [
            {'type': FieldType.TEXT.value, 'name': cls.TEXT_FIELD, 'label': 'Text'},
            {'type': FieldType.TEXT.value, 'name': cls.CODE_FIELD, 'label': 'Code', 'regex': cls.CODE_REGEX},
        ]
        sections: list[dict[str, Any]] = [{
            'type': SectionType.SECTION.value, 'name': 'information', 'label': 'Information',
            'fields': [cls.TEXT_FIELD, cls.CODE_FIELD],
        }]

        return CmdbType.from_data(make_type_doc(6, 'value-rules-demo', fields=fields, sections=sections))

    def test_valid_values_pass(self) -> None:
        """Nothing aborts"""
        validate_object_field_values({'fields': [{'name': self.CODE_FIELD, 'value': 'ABC'}]}, self._type())

    def test_every_broken_rule_is_one_400_message(self) -> None:
        """Both fields' messages, joined"""
        object_data = {'fields': [
            {'name': self.TEXT_FIELD, 'value': self.TOO_LONG}, {'name': self.CODE_FIELD, 'value': 'abc'},
        ]}

        with pytest.raises(HTTPException) as exc_info:
            validate_object_field_values(object_data, self._type())

        assert exc_info.value.code == 400
        assert exc_info.value.description == FIELD_VALUE_ERROR_SEPARATOR.join([
            FieldValueError.TOO_LONG.format(
                field=self.TEXT_FIELD, length=len(self.TOO_LONG), max_length=TEXT_VALUE_MAX_LENGTH,
            ),
            FieldValueError.PATTERN_MISMATCH.format(field=self.CODE_FIELD, regex=self.CODE_REGEX),
        ])

    def test_a_value_the_stored_object_holds_is_not_judged(self) -> None:
        """The update passes the stored object; an unchanged value is not its business"""
        stored = {'fields': [{'name': self.TEXT_FIELD, 'value': self.TOO_LONG}]}

        validate_object_field_values(stored, self._type(), previous_object=stored)


class TestValidateAndFillWithAHeldType:
    """The update's cached type is used instead of a read"""

    @staticmethod
    def _held(type_id: int) -> MagicMock:
        """A CmdbType declaring field 'a' as text"""
        held = MagicMock()
        held.public_id = type_id
        held.get_fields.return_value = [{'name': 'a', 'type': 'text'}]

        return held

    def test_a_held_type_validates_and_fills_without_a_read(self) -> None:
        """The missing field type is backfilled from the held type"""
        manager = MagicMock()
        object_data: dict[str, Any] = {'type_id': 5, 'fields': [{'name': 'a', 'value': 'x'}]}

        validate_and_fill_object_fields(manager, object_data, self._held(5))

        assert object_data['fields'][0]['type'] == 'text'
        manager.get_object_type.assert_not_called()

    def test_a_held_type_refuses_an_undeclared_field(self) -> None:
        """Same rule, same 400"""
        with pytest.raises(HTTPException) as exc_info:
            validate_and_fill_object_fields(MagicMock(), {'type_id': 5, 'fields': [{'name': 'ghost'}]},
                                            self._held(5))

        assert exc_info.value.code == 400

    def test_a_held_type_of_another_id_falls_back_to_the_read(self) -> None:
        """Only the object's own type is trusted"""
        manager = MagicMock()
        manager.get_object_type.return_value = {'fields': [{'name': 'a', 'type': 'text'}]}

        validate_and_fill_object_fields(manager, {'type_id': 5, 'fields': [{'name': 'a'}]}, self._held(6))

        manager.get_object_type.assert_called_once_with(5, as_dict=True)


class TestTheLocationScopeCache:
    """The caller's view of the location tree, worked out once per request"""

    def test_with_a_cache_they_are_read_once(self) -> None:
        """Two located targets of one request"""
        cache: dict[str, list[int]] = {}
        user = SimpleNamespace(public_id=1)

        with patch(f'{HELPER_PATH}.read_location_scope', return_value=[9]) as read:
            first = _location_scope(user, cache)
            second = _location_scope(user, cache)

        assert first == second == [9]
        read.assert_called_once_with(user)

    def test_without_a_cache_they_are_read_each_time(self) -> None:
        """The create path passes none"""
        with patch(f'{HELPER_PATH}.read_location_scope', return_value=[9]) as read:
            _location_scope(SimpleNamespace(public_id=1), None)
            _location_scope(SimpleNamespace(public_id=1), None)

        assert read.call_count == 2

    def test_a_new_context_starts_with_an_empty_cache(self) -> None:
        """Per request, never shared"""
        assert not _context(MagicMock()).read_scope_cache
        assert _context(MagicMock()).read_scope_cache is not _context(MagicMock()).read_scope_cache


# -------------------------------------------------------------------------------------------------------------------- #
#                                          guard_object_write_license                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGuardObjectWriteLicense:
    """guard_object_write_license delegates to the IPAM license guard only for gated writes."""

    def test_aborts_when_write_requires_license(self) -> None:
        """A gated write (special-type / interface-subnet) is handed to the license guard."""
        request_user = MagicMock()

        with patch(f'{HELPER_PATH}.object_write_requires_ipam_license', return_value=True), \
             patch(f'{HELPER_PATH}.abort_if_feature_locked') as guard:
            guard_object_write_license(MagicMock(), request_user, {}, None)

        guard.assert_called_once_with(LicenseFeature.IPAM, request_user)

    def test_noop_when_write_not_gated(self) -> None:
        """A write that touches no IPAM surface never consults the license guard."""
        with patch(f'{HELPER_PATH}.object_write_requires_ipam_license', return_value=False), \
             patch(f'{HELPER_PATH}.abort_if_feature_locked') as guard:
            guard_object_write_license(MagicMock(), MagicMock(), {}, None)

        guard.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  _check_new_object                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
class TestCheckNewObjectDefaults:
    """A create's defaults: the writer's before the check, the ones it may not write after it, as the server"""

    def test_unwritable_defaults_are_filled_after_the_check(self) -> None:
        """regular and open: before; secret (unwritable) and stamp (system): after - in that order"""
        calls: list[Any] = []
        object_type = MagicMock()
        object_type.get_fields.return_value = [{'name': 'open', 'type': 'text'},
                                               {'name': 'secret', 'type': 'text', 'protection': 'finance'},
                                               {'name': 'stamp', 'type': 'text', 'protection': 'system'}]
        user, data = MagicMock(), {'type_id': 1, 'fields': []}

        with patch(f'{HELPER_PATH}.unwritable_fields', return_value=('secret',)) as unwritable, \
             patch(f'{HELPER_PATH}.fill_object_defaults',
                   side_effect=lambda _data, _type, **kwargs: calls.append(('fill', kwargs))), \
             patch(f'{HELPER_PATH}.abort_unless_write_allowed', side_effect=lambda *_args: calls.append('check')), \
             patch(f'{HELPER_PATH}.apply_object_field_rules', return_value=[]):
            _check_new_object(user, data, object_type)

        unwritable.assert_called_once_with(user, data, ['open', 'secret'], ScopeOperation.CREATE,
                                           {'secret': 'finance', 'stamp': 'system'})
        assert calls == [('fill', {'skipped': {'secret', 'stamp'}}), 'check',
                         ('fill', {'names': {'secret', 'stamp'}})]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                 with_decoded_values                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
class TestWithDecodedValues:
    """An update candidate decoded before it is judged, as a create's is"""

    def test_an_extended_json_date_becomes_the_datetime_it_is_stored_as(self) -> None:
        """{"$date": ms} - an aware UTC datetime, the instant the stored naive one is"""
        sent = {'fields': [{'name': 'seen', 'value': {'$date': 1795996800000}}]}

        assert with_decoded_values(sent)['fields'][0]['value'] == datetime(2026, 11, 30, tzinfo=timezone.utc)

    def test_the_payload_is_not_mutated(self) -> None:
        """A copy - a bulk PATCH reuses its payload"""
        sent = {'fields': [{'name': 'seen', 'value': {'$date': 1795996800000}}]}

        with_decoded_values(sent)

        assert sent == {'fields': [{'name': 'seen', 'value': {'$date': 1795996800000}}]}


# -------------------------------------------------------------------------------------------------------------------- #
#                                              to_normalized_cmdb_object                                               #
# -------------------------------------------------------------------------------------------------------------------- #
class TestToNormalizedCmdbObject:
    """to_normalized_cmdb_object rebuilds a CmdbObject from a payload via a BSON-safe round-trip."""

    def test_builds_cmdb_object_preserving_core_fields(self) -> None:
        """The returned CmdbObject carries the payload's type_id and fields (datetimes survive)."""
        payload = {
            'public_id': 4,
            'type_id': 7,
            'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc),
            'author_id': 3,
            'active': True,
            'fields': [{'name': 'a', 'value': 1, 'type': 'text'}],
        }

        result = to_normalized_cmdb_object(payload)

        assert isinstance(result, CmdbObject)
        assert result.type_id == 7
        assert result.fields == [{'name': 'a', 'value': 1, 'type': 'text'}]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                build_new_object_data                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
AUTHOR_ID: int = 7
FOREIGN_AUTHOR_ID: int = 4242


def _a_type() -> MagicMock:
    """A CmdbType declaring no sections"""
    a_type = MagicMock()
    a_type.get_sections.return_value = []

    return a_type


class TestBuildNewObjectData:
    """build_new_object_data normalises the insert payload (id / type / defaults / version)."""

    @staticmethod
    def _manager(new_id: int = 111, existing: Any = None, object_type: Any = None,
                 resolves: bool = True) -> MagicMock:
        """A MagicMock ObjectsManager driving the id / existence / type-resolution branches."""
        manager = MagicMock()
        manager.get_new_object_public_id.return_value = new_id
        manager.get_object.return_value = existing
        manager.get_object_type.return_value = (object_type or _a_type()) if resolves else None
        return manager

    def test_assigns_new_public_id_and_defaults(self) -> None:
        """Without a supplied public_id a fresh id is assigned and active / version / time defaulted."""
        a_type: MagicMock = _a_type()
        manager = self._manager(new_id=111, object_type=a_type)

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields') as validate:
            new_data, object_type = build_new_object_data(manager, {'type_id': 5, 'fields': []}, AUTHOR_ID)

        assert new_data['public_id'] == 111
        assert new_data['active'] is True
        assert new_data['version'] == '1.0.0'
        assert 'creation_time' in new_data
        assert (new_data['author_id'], new_data['last_edit_time'], new_data['editor_id']) == (AUTHOR_ID, None, None)
        assert object_type is a_type
        validate.assert_called_once_with(manager, new_data, a_type)

    def test_the_body_cannot_claim_an_author_or_an_edit_stamp(self) -> None:
        """The creator is the request user; a sent edit stamp, time and version are replaced"""
        body: dict[str, Any] = {'type_id': 5, 'fields': [], 'author_id': FOREIGN_AUTHOR_ID,
                                'editor_id': FOREIGN_AUTHOR_ID, 'last_edit_time': {'$date': 0},
                                'creation_time': {'$date': 0}, 'version': '9.9.9'}

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields'):
            new_data, _ = build_new_object_data(self._manager(), body, AUTHOR_ID)

        assert (new_data['author_id'], new_data['editor_id'], new_data['last_edit_time'], new_data['version']) == (
            AUTHOR_ID, None, None, '1.0.0')
        assert new_data['creation_time'].year > 1970

    @pytest.mark.parametrize('type_marker, sent, stored', [
        ('SUPERNET', None, 'SUPERNET'),
        ('SUBNET', 'SUPERNET', 'SUBNET'),
        (None, 'SUBNET', None),
        ('', 'RACK', None),
    ], ids=['omitted', 'another-marker', 'marker-on-a-plain-type', 'legacy-empty-type-marker'])
    def test_the_marker_is_the_types(self, type_marker: Any, sent: Any, stored: Any) -> None:
        """Whatever the body sends, or when it sends nothing"""
        a_type: MagicMock = _a_type()
        a_type.special_type = type_marker
        body: dict[str, Any] = {'type_id': 5, 'fields': []}

        if sent is not None:
            body['special_type'] = sent

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields'):
            new_data, _ = build_new_object_data(self._manager(object_type=a_type), body, AUTHOR_ID)

        assert new_data['special_type'] == stored

    def test_the_structure_rule_runs_first_against_the_types_sections(self) -> None:
        """No stored object: the declared sections of the type, nothing stored to keep a counter from"""
        manager = self._manager()

        with patch(f'{HELPER_PATH}.guard_object_structure') as guard, \
             patch(f'{HELPER_PATH}.declared_sections_of', return_value={'nics': {'nic'}}), \
             patch(f'{HELPER_PATH}.validate_and_fill_object_fields'):
            new_data, _ = build_new_object_data(manager, {'type_id': 5, 'fields': []}, AUTHOR_ID)

        guard.assert_called_once_with(new_data, {'nics': {'nic'}}, None)

    def test_a_section_breaking_the_rule_is_refused_before_the_field_check(self) -> None:
        """The 400 comes from the structure rule; the field check never sees the section"""
        manager = self._manager()

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields') as validate:
            with pytest.raises(HTTPException) as exc_info:
                build_new_object_data(manager, {'type_id': 5, 'fields': [], 'multi_data_sections': ['oops']},
                                      AUTHOR_ID)

        assert exc_info.value.code == HTTPStatus.BAD_REQUEST
        validate.assert_not_called()

    def test_supplied_existing_public_id_aborts_400(self) -> None:
        """A supplied public_id that already exists is rejected with 400."""
        manager = self._manager(existing={'public_id': 9})

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields'):
            with pytest.raises(HTTPException) as exc_info:
                build_new_object_data(manager, {'public_id': 9, 'type_id': 5, 'fields': []}, AUTHOR_ID)

        assert exc_info.value.code == 400

    def test_unknown_type_aborts_404(self) -> None:
        """When the referenced type does not exist the request is rejected with 404."""
        manager = self._manager(resolves=False)

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields'):
            with pytest.raises(HTTPException) as exc_info:
                build_new_object_data(manager, {'type_id': 5, 'fields': []}, AUTHOR_ID)

        assert exc_info.value.code == 404

    def test_preserves_supplied_active_flag(self) -> None:
        """An explicit active flag in the payload is preserved (not overwritten to True)."""
        manager = self._manager()

        with patch(f'{HELPER_PATH}.validate_and_fill_object_fields'):
            new_data, _ = build_new_object_data(manager, {'type_id': 5, 'active': False, 'fields': []}, AUTHOR_ID)

        assert new_data['active'] is False


# -------------------------------------------------------------------------------------------------------------------- #
#                                             emit_object_update_events                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class TestSyncSelectFieldOptions:
    """sync_select_field_options appends new free-text select values back onto the CmdbType."""

    @staticmethod
    def _object_type() -> MagicMock:
        """A type carrying one select field 'os' whose only known option is 'Windows'."""
        object_type = MagicMock()
        object_type.public_id = 1
        object_type.global_template_ids = []  # no global section template -> nothing is protected
        object_type.get_fields_with_type.return_value = {
            'os': {'name': 'os', 'type': FieldType.SELECT, 'options': [{'name': 'Windows', 'label': 'Windows'}]}
        }
        object_type.fields = [
            {'name': 'os', 'type': FieldType.SELECT, 'options': [{'name': 'Windows', 'label': 'Windows'}]}
        ]
        return object_type

    def test_new_value_is_appended_and_type_persisted(self) -> None:
        """An object select value unknown to the type is added as a new option and the type saved."""
        object_type = self._object_type()
        target_object = SimpleNamespace(
            fields=[{'name': 'os', 'type': FieldType.SELECT, 'value': 'Linux'}],
            multi_data_sections=[],
        )
        types_manager = MagicMock()

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=types_manager):
            sync_select_field_options(MagicMock(), target_object, object_type)

        types_manager.update_type.assert_called_once()
        assert {opt['name'] for opt in object_type.fields[0]['options']} == {'Windows', 'Linux'}

    def test_known_value_does_not_persist(self) -> None:
        """When every select value is already a known option the type is not written."""
        object_type = self._object_type()
        target_object = SimpleNamespace(
            fields=[{'name': 'os', 'type': FieldType.SELECT, 'value': 'Windows'}],
            multi_data_sections=[],
        )
        types_manager = MagicMock()

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=types_manager):
            sync_select_field_options(MagicMock(), target_object, object_type)

        types_manager.update_type.assert_not_called()

    def test_new_value_from_mds_row_is_appended(self) -> None:
        """A new select value carried inside a multi-data-section row is also captured."""
        object_type = self._object_type()
        target_object = SimpleNamespace(
            fields=[],
            multi_data_sections=[{'values': [{'data': [{'name': 'os', 'type': FieldType.SELECT, 'value': 'Linux'}]}]}],
        )
        types_manager = MagicMock()

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=types_manager):
            sync_select_field_options(MagicMock(), target_object, object_type)

        types_manager.update_type.assert_called_once()

    def test_a_predefined_template_select_field_is_never_extended(self) -> None:
        """A select field owned by a predefined section template is skipped, so the type is not written."""
        object_type = self._object_type()
        target_object = SimpleNamespace(
            fields=[{'name': 'os', 'type': FieldType.SELECT, 'value': 'Linux'}],
            multi_data_sections=[],
        )
        types_manager = MagicMock()

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=types_manager), \
             patch(f'{HELPER_PATH}.resolve_predefined_select_fields', return_value={'os': PREDEFINED_TEMPLATE}):
            sync_select_field_options(MagicMock(), target_object, object_type)

        types_manager.update_type.assert_not_called()
        assert {opt['name'] for opt in object_type.fields[0]['options']} == {'Windows'}


# -------------------------------------------------------------------------------------------------------------------- #
#                                            collect_unknown_select_values                                             #
# -------------------------------------------------------------------------------------------------------------------- #
class TestCollectUnknownSelectValues:
    """collect_unknown_select_values reports the select values a type does not offer yet."""

    TYPE_SELECT_FIELDS: dict[str, Any] = {
        'os': {'name': 'os', 'type': FieldType.SELECT, 'options': [{'name': 'Windows', 'label': 'Windows'}]},
    }

    def test_unknown_top_level_value_is_collected(self) -> None:
        """A regular field's unknown value is reported under its field name."""
        fields = [{'name': 'os', 'type': FieldType.SELECT, 'value': 'Linux'}]

        assert collect_unknown_select_values(fields, None, self.TYPE_SELECT_FIELDS) == {'os': {'Linux'}}

    def test_unknown_mds_row_value_is_collected(self) -> None:
        """An MDS row's unknown value is reported the same way."""
        mds = [{'values': [{'data': [{'name': 'os', 'type': FieldType.SELECT, 'value': 'Linux'}]}]}]

        assert collect_unknown_select_values([], mds, self.TYPE_SELECT_FIELDS) == {'os': {'Linux'}}

    def test_known_value_is_ignored(self) -> None:
        """A value the type already offers is not reported."""
        fields = [{'name': 'os', 'type': FieldType.SELECT, 'value': 'Windows'}]

        assert collect_unknown_select_values(fields, [], self.TYPE_SELECT_FIELDS) == {}

    @pytest.mark.parametrize('value', [None, '', [], {}])
    def test_empty_value_is_ignored(self, value: Any) -> None:
        """An empty value never becomes an option."""
        fields = [{'name': 'os', 'type': FieldType.SELECT, 'value': value}]

        assert collect_unknown_select_values(fields, [], self.TYPE_SELECT_FIELDS) == {}

    def test_field_the_type_does_not_define_is_ignored(self) -> None:
        """A select entry naming a field the type has no select definition for is skipped."""
        fields = [{'name': 'other', 'type': FieldType.SELECT, 'value': 'x'}]

        assert collect_unknown_select_values(fields, [], self.TYPE_SELECT_FIELDS) == {}

    def test_non_select_entry_is_ignored(self) -> None:
        """Only select entries are inspected."""
        fields = [{'name': 'os', 'type': FieldType.TEXT, 'value': 'Linux'}]

        assert collect_unknown_select_values(fields, [], self.TYPE_SELECT_FIELDS) == {}

    def test_missing_field_list_is_tolerated(self) -> None:
        """A payload without fields / multi_data_sections yields nothing."""
        assert collect_unknown_select_values(None, None, self.TYPE_SELECT_FIELDS) == {}


# -------------------------------------------------------------------------------------------------------------------- #
#                                           guard_predefined_select_options                                            #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGuardPredefinedSelectOptions:
    """guard_predefined_select_options refuses a write that would edit a predefined template's field."""

    @staticmethod
    def _object_type() -> MagicMock:
        """A type whose select field 'dg-interface-type' only offers 'ipv4' / 'ipv6'."""
        object_type = MagicMock()
        object_type.public_id = 1
        object_type.global_template_ids = [PREDEFINED_TEMPLATE]
        object_type.get_fields_with_type.return_value = {
            PROTECTED_SELECT_FIELD: {
                'name': PROTECTED_SELECT_FIELD,
                'type': FieldType.SELECT,
                'options': [{'name': 'ipv4', 'label': 'IPv4'}, {'name': 'ipv6', 'label': 'IPv6'}],
            },
        }
        return object_type

    def test_unknown_value_aborts_400(self) -> None:
        """An unknown value on the protected field is rejected before the object is written."""
        fields = [{'name': PROTECTED_SELECT_FIELD, 'type': FieldType.SELECT, 'value': 'IPv4'}]

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()), \
             patch(f'{HELPER_PATH}.resolve_predefined_select_fields',
                   return_value={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}):
            with pytest.raises(HTTPException) as err:
                guard_predefined_select_options(MagicMock(), fields, None, self._object_type())

        assert err.value.code == 400
        assert PREDEFINED_TEMPLATE in err.value.description
        assert 'IPv4' in err.value.description

    def test_unknown_value_in_an_mds_row_aborts_400(self) -> None:
        """The MDS rows of the predefined section are checked too."""
        mds = [{'values': [{'data': [{'name': PROTECTED_SELECT_FIELD,
                                     'type': FieldType.SELECT, 'value': 'IPv6'}]}]}]

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()), \
             patch(f'{HELPER_PATH}.resolve_predefined_select_fields',
                   return_value={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}):
            with pytest.raises(HTTPException) as err:
                guard_predefined_select_options(MagicMock(), [], mds, self._object_type())

        assert err.value.code == 400

    def test_known_value_passes(self) -> None:
        """A value the predefined template offers is written without complaint."""
        fields = [{'name': PROTECTED_SELECT_FIELD, 'type': FieldType.SELECT, 'value': 'ipv6'}]

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()), \
             patch(f'{HELPER_PATH}.resolve_predefined_select_fields',
                   return_value={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}):
            guard_predefined_select_options(MagicMock(), fields, None, self._object_type())  # must not raise

    def test_unprotected_field_passes(self) -> None:
        """An unknown value of a normal select field is left to sync_select_field_options."""
        fields = [{'name': PROTECTED_SELECT_FIELD, 'type': FieldType.SELECT, 'value': 'IPv4'}]

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()), \
             patch(f'{HELPER_PATH}.resolve_predefined_select_fields', return_value={}):
            guard_predefined_select_options(MagicMock(), fields, None, self._object_type())  # must not raise

    def test_known_values_only_skips_the_template_lookup(self) -> None:
        """With nothing to add there is nothing to protect - the section templates are not read."""
        fields = [{'name': PROTECTED_SELECT_FIELD, 'type': FieldType.SELECT, 'value': 'ipv4'}]

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager') as get_manager, \
             patch(f'{HELPER_PATH}.resolve_predefined_select_fields') as resolver:
            guard_predefined_select_options(MagicMock(), fields, None, self._object_type())

        get_manager.assert_not_called()
        resolver.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                             handle_delete_object_location                                            #
# -------------------------------------------------------------------------------------------------------------------- #
class TestApplyObjectUpdate:
    """apply_object_update guards the per-object update before touching the write path."""

    def test_missing_object_aborts_404(self) -> None:
        """A target object that no longer exists aborts with 404 before any write."""
        objects_manager = MagicMock()
        objects_manager.get_one.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            apply_object_update(5, {'fields': []}, None, _context(objects_manager))

        assert exc_info.value.code == 404
        objects_manager.update_object.assert_not_called()

    def test_special_type_change_aborts_400(self) -> None:
        """Changing an object's special_type is refused with 400."""
        objects_manager = MagicMock()
        objects_manager.get_one.return_value = CmdbObject.to_json(
            _make_object([{'name': 'a', 'value': 1}], special_type='SUBNET'),
        )

        with patch(f'{READ_PATH}.verify_object_allowed'), pytest.raises(HTTPException) as exc_info:
            apply_object_update(5, {'fields': [], 'special_type': 'VLAN'}, None, _context(objects_manager))

        assert exc_info.value.code == 400
        objects_manager.update_object.assert_not_called()

    def test_missing_type_aborts_500(self) -> None:
        """When the object's type cannot be resolved the update aborts with 500."""
        objects_manager = MagicMock()
        objects_manager.get_one.return_value = CmdbObject.to_json(_make_object([{'name': 'a', 'value': 1}]))
        objects_manager.get_object_type.return_value = None

        with pytest.raises(HTTPException) as exc_info:
            apply_object_update(5, {'fields': []}, None, _context(objects_manager))

        assert exc_info.value.code == HTTP_INTERNAL_SERVER_ERROR
        objects_manager.update_object.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                              render_single_object                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGuardConfigItemLimit:
    """guard_config_item_limit only applies in cloud mode, where subscriptions have a budget."""

    def test_outside_cloud_mode_nothing_is_counted(self, flask_app: Flask) -> None:
        """On-premise has no ConfigItem limit, so the count is never even taken."""
        objects_manager = MagicMock()
        flask_app.cloud_mode = False

        with flask_app.test_request_context('/'):
            guard_config_item_limit(MagicMock(), objects_manager)

        objects_manager.count_documents.assert_not_called()

    def test_below_the_limit_passes(self, flask_app: Flask) -> None:
        """A subscription with budget left is allowed to create another object."""
        flask_app.cloud_mode = True
        request_user = MagicMock()
        request_user.is_config_item_limit_reached.return_value = False

        with flask_app.test_request_context('/'):
            guard_config_item_limit(request_user, MagicMock())

    def test_only_config_items_are_counted(self, flask_app: Flask) -> None:
        """The limit is asked with the ConfigItem count - synced persons left out - not the raw object count"""
        flask_app.cloud_mode = True
        request_user = MagicMock()
        request_user.is_config_item_limit_reached.return_value = False
        objects_manager = MagicMock()

        with flask_app.test_request_context('/'):
            guard_config_item_limit(request_user, objects_manager)

        objects_manager.count_documents.assert_called_once_with(config_item_criteria())
        request_user.is_config_item_limit_reached.assert_called_once_with(objects_manager.count_documents.return_value)

    def test_at_the_limit_aborts_400(self, flask_app: Flask) -> None:
        """A subscription at its ConfigItem limit is refused before the write."""
        flask_app.cloud_mode = True
        request_user = MagicMock()
        request_user.is_config_item_limit_reached.return_value = True

        with flask_app.test_request_context('/'):
            with pytest.raises(HTTPException) as exc_info:
                guard_config_item_limit(request_user, MagicMock())

        assert exc_info.value.code == 400
        assert 'amount' in exc_info.value.description


# -------------------------------------------------------------------------------------------------------------------- #
#                                    the remaining guard / error arms of the helpers                                   #
# -------------------------------------------------------------------------------------------------------------------- #
class TestHelperErrorArms:
    """The guards and error mappings that only fire when something upstream has already gone wrong."""

    @pytest.mark.parametrize('cloud_mode', [True, False], ids=['cloud', 'on-premise'])
    def test_delete_cascade_syncs_the_config_item_count_in_cloud_mode(self, flask_app: Flask, cloud_mode: bool) -> None:
        """The delete always asks the sync; whether anything is reported is the sync's one decision"""
        flask_app.cloud_mode = cloud_mode
        # A real CmdbObject: the shared to_json type-checks its instance and reads the document keys
        # as attributes, so a MagicMock is refused - which is the guard working, not a test-only quirk
        deleted = _make_object([])

        with flask_app.test_request_context('/'):
            with patch(f'{HELPER_PATH}.handle_delete_from_object_groups'), \
                 patch(f'{HELPER_PATH}.handle_delete_invalid_object_relations'), \
                 patch(f'{HELPER_PATH}.handle_notify_webhooks'), \
                 patch(f'{HELPER_PATH}.handle_create_object_log'), \
                 patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()), \
                 patch(f'{HELPER_PATH}.handle_sync_config_item_count') as sync:
                delete_one_cascade(MagicMock(), deleted, MagicMock(), LogAction.DELETE)

        # no count is forwarded - the sync derives the total from its own aggregation
        sync.assert_called_once_with(sync.call_args.args[0])

    def test_the_delete_cascade_detaches_the_object_from_its_attachments(self, flask_app: Flask) -> None:
        """With the object's id alone; the files are the media library's"""
        flask_app.cloud_mode = False
        deleted = _make_object([])
        request_user = MagicMock()

        with flask_app.test_request_context('/'):
            with patch(f'{HELPER_PATH}.handle_delete_from_object_groups'), \
                 patch(f'{HELPER_PATH}.handle_delete_invalid_object_relations'), \
                 patch(f'{HELPER_PATH}.handle_notify_webhooks'), \
                 patch(f'{HELPER_PATH}.handle_create_object_log'), \
                 patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()), \
                 patch(f'{HELPER_PATH}.handle_delete_object_attachments') as detach:
                delete_one_cascade(request_user, deleted, MagicMock(), LogAction.DELETE)

        detach.assert_called_once_with(request_user, [deleted.get_public_id()])

    def test_the_deleted_objects_type_reaches_the_rack_clean_up_and_the_log(self, flask_app: Flask) -> None:
        """The route's one read of the type: the Rack hook and the deletion log's render read it no more"""
        flask_app.cloud_mode = False
        deleted = _make_object([])
        held = MagicMock()
        held.public_id = deleted.get_type_id()

        with flask_app.test_request_context('/'):
            with patch(f'{HELPER_PATH}.handle_delete_from_object_groups'), \
                 patch(f'{HELPER_PATH}.handle_delete_invalid_object_relations'), \
                 patch(f'{HELPER_PATH}.handle_delete_object_attachments'), \
                 patch(f'{HELPER_PATH}.handle_port_object_deleted'), \
                 patch(f'{HELPER_PATH}.handle_notify_webhooks'), \
                 patch(f'{HELPER_PATH}.handle_rack_object_deleted') as rack, \
                 patch(f'{HELPER_PATH}.handle_create_object_log') as log, \
                 patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()):
                delete_one_cascade(MagicMock(), deleted, MagicMock(), LogAction.DELETE, held)

        assert rack.call_args.kwargs['object_type'] is held
        assert log.call_args.args[3].types == {held.public_id: held}

    def test_without_a_type_the_log_gets_no_lookups(self, flask_app: Flask) -> None:
        """A caller that resolved no type: everything reads as before"""
        flask_app.cloud_mode = False

        with flask_app.test_request_context('/'):
            with patch(f'{HELPER_PATH}.handle_delete_from_object_groups'), \
                 patch(f'{HELPER_PATH}.handle_delete_invalid_object_relations'), \
                 patch(f'{HELPER_PATH}.handle_delete_object_attachments'), \
                 patch(f'{HELPER_PATH}.handle_port_object_deleted'), \
                 patch(f'{HELPER_PATH}.handle_notify_webhooks'), \
                 patch(f'{HELPER_PATH}.handle_rack_object_deleted') as rack, \
                 patch(f'{HELPER_PATH}.handle_create_object_log') as log, \
                 patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()):
                delete_one_cascade(MagicMock(), _make_object([]), MagicMock(), LogAction.DELETE)

        assert rack.call_args.kwargs['object_type'] is None
        assert log.call_args.args[3] is None

    @pytest.mark.parametrize('failing_step, failure', [
        ('handle_delete_from_object_groups', BaseManagerUpdateError('db')),
        ('handle_delete_invalid_object_relations', BaseManagerGetError('db')),
        ('handle_delete_object_attachments', MediaFileManagerUpdateError('db')),
        ('handle_rack_object_deleted', RackMountsManagerDeleteError('db')),
        ('handle_port_object_deleted', PortsManagerDeleteError('db')),
    ], ids=['groups', 'relations', 'attachments', 'rack', 'ports'])
    def test_a_failing_cleanup_step_lets_every_later_step_run(
            self, flask_app: Flask, failing_step: str, failure: Exception) -> None:
        """The object is gone: a failed step is logged and the webhook and the log still go out"""
        flask_app.cloud_mode = False
        steps: dict[str, MagicMock] = {name: MagicMock() for name in (
            'handle_delete_from_object_groups', 'handle_delete_invalid_object_relations',
            'handle_delete_object_attachments', 'handle_rack_object_deleted', 'handle_port_object_deleted',
            'handle_notify_webhooks', 'handle_create_object_log',
        )}
        steps[failing_step].side_effect = failure

        with flask_app.test_request_context('/'):
            with patch.multiple(HELPER_PATH, **steps), \
                 patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()):
                delete_one_cascade(MagicMock(), _make_object([]), MagicMock(), LogAction.DELETE)

        for mock in steps.values():
            mock.assert_called_once()

    def test_a_bug_in_a_cleanup_step_still_raises(self, flask_app: Flask) -> None:
        """Only a step's own typed errors are tolerated"""
        flask_app.cloud_mode = False

        with flask_app.test_request_context('/'):
            with patch(f'{HELPER_PATH}.handle_delete_from_object_groups', side_effect=KeyError('bug')), \
                 patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=MagicMock()):
                with pytest.raises(KeyError):
                    delete_one_cascade(MagicMock(), _make_object([]), MagicMock(), LogAction.DELETE)

    def test_a_field_without_a_name_aborts_400(self) -> None:
        """A field entry carrying no 'name' cannot be matched against the type schema."""
        objects_manager = MagicMock()
        objects_manager.get_object_type.return_value = {'fields': [{'name': 'a', 'type': 'text'}]}

        with pytest.raises(HTTPException) as exc_info:
            validate_and_fill_object_fields(objects_manager, {'type_id': 1, 'fields': [{'value': 'x'}]})

        assert exc_info.value.code == 400

    def test_a_patch_field_carrying_a_type_keeps_it(self) -> None:
        """A client that does send a 'type' has it preserved on the appended entry."""
        merged = merge_patch_fields([], [{'name': 'b', 'value': 2, 'type': 'number'}])

        assert merged == [{'name': 'b', 'value': 2, 'type': 'number'}]


    def test_an_object_that_vanishes_during_the_update_aborts_404(self) -> None:
        """
        The re-read after the write is what the response is built from

        A concurrent delete between the write and the re-read leaves nothing to report, so the update
        answers 404 rather than building a response from a half-known state.
        """
        stored = _make_object([{'name': 'a', 'value': 1, 'type': 'text'}])
        objects_manager = MagicMock()
        objects_manager.get_object_type.return_value = {'fields': [{'name': 'a', 'type': 'text'}]}
        target = UpdateTarget(CmdbObject.to_json(stored), stored, MagicMock())

        # first read: the object being updated; second read (after the write): gone
        with patch(f'{HELPER_PATH}.read_update_target', return_value=target), \
             patch(f'{HELPER_PATH}.stored_after_update', return_value=None), \
             patch(f'{HELPER_PATH}.validate_and_fill_object_fields'), \
             patch(f'{HELPER_PATH}.guard_object_write_license'), \
             patch(f'{HELPER_PATH}.enforce_object_write_invariants', return_value=None), \
             patch(f'{HELPER_PATH}.guard_predefined_select_options'), \
             patch(f'{HELPER_PATH}.extract_object_location_parent', return_value=(False, None)), \
             patch(f'{HELPER_PATH}.handle_rack_object_updated'), \
             patch(f'{HELPER_PATH}.to_normalized_cmdb_object', return_value=MagicMock()), \
             patch(f'{HELPER_PATH}.with_decoded_values', side_effect=lambda data: data), \
             patch(f'{HELPER_PATH}.compute_object_version', return_value=('1.0.1', {})):
            with pytest.raises(HTTPException) as exc_info:
                apply_object_update(5, {'type_id': 1, 'fields': [{'name': 'a', 'value': 2}]}, None,
                                    _context(objects_manager))

        assert exc_info.value.code == 404
        objects_manager.update_object.assert_called_once()


# -------------------------------------------------------------------------------------------------------------------- #
#                                        apply_object_update - the full path                                           #
# -------------------------------------------------------------------------------------------------------------------- #
UPDATE_OBJECT_ID: int = 5
UPDATE_TYPE_ID: int = 1
EDITOR_ID: int = 77
STORED_AUTHOR_ID: int = 3
LOCATION_PARENT_ID: int = 42
NEW_VERSION: str = '1.0.1'
UPDATE_COMMENT: str = 'why it changed'
TRANSIENT_LOCATION_NAME: str = 'Rack row 4'

#: Every pipeline step apply_object_update calls by name, patched so the tests see the order and the arguments
UPDATE_PIPELINE_STEPS: tuple[str, ...] = (
    'read_update_target',
    'guard_active_state_change',
    'validate_and_fill_object_fields',
    'validate_required_object_fields',
    'validate_object_field_values',
    'extract_object_location_parent',
    'read_location_scope',
    'validate_object_location_change',
    'guard_rack_location_change',
    'guard_object_write_license',
    'enforce_object_write_invariants',
    'guard_predefined_select_options',
    'to_normalized_cmdb_object',
    'compute_object_version',
    'sync_object_location',
    'handle_rack_object_updated',
    'reconcile_object_rack_membership',
    'stored_after_update',
    'sync_select_field_options',
    'emit_object_update_events',
    'log_active_state_change',
)


class _UpdatePipeline:
    """The patched pipeline of one apply_object_update call: every step, the managers and the call order."""

    def __init__(self, location_parent: int | None = None, has_select: bool = False) -> None:
        self.recorder = MagicMock()
        self.stored = _make_object([{'name': 'a', 'value': 1, 'type': 'text'}])
        self.stored.author_id = STORED_AUTHOR_ID
        self.stored.active = True
        self.after = MagicMock()
        self.after.has_fields_of_type.return_value = has_select
        self.objects_manager = MagicMock()
        self.stored_document: dict[str, Any] = {'public_id': UPDATE_OBJECT_ID, 'raw': True}
        self.current_type = MagicMock()
        self.recorder.attach_mock(self.objects_manager.update_object, 'update_object')
        self.types_manager = MagicMock()
        self.logs_manager = MagicMock()
        self.request_user = SimpleNamespace(public_id=EDITOR_ID)
        self.locations_manager = MagicMock()
        self.location_parent = location_parent
        self._patches: list[Any] = []

    def __enter__(self) -> '_UpdatePipeline':
        returns: dict[str, Any] = {
            'read_update_target': UpdateTarget(self.stored_document, self.stored, self.current_type),
            'stored_after_update': {'public_id': UPDATE_OBJECT_ID},
            'enforce_object_write_invariants': None,
            'to_normalized_cmdb_object': MagicMock(),
            'compute_object_version': (NEW_VERSION, {'a': 'changed'}),
            'extract_object_location_parent': (self.location_parent is not None, self.location_parent),
        }

        for step in UPDATE_PIPELINE_STEPS:
            mock = MagicMock(return_value=returns.get(step))
            self.recorder.attach_mock(mock, step)
            self._patches.append(patch(f'{HELPER_PATH}.{step}', mock))

        provider = MagicMock()
        provider.get_manager.return_value = self.locations_manager
        self._patches.append(patch(f'{HELPER_PATH}.ManagerProvider', provider))
        self._patches.append(patch(f'{HELPER_PATH}.CmdbObject.from_data', return_value=self.after))
        self.provider = provider

        for active in self._patches:
            active.start()

        return self

    def __exit__(self, *_exc: Any) -> None:
        for active in reversed(self._patches):
            active.stop()

    def step(self, name: str) -> MagicMock:
        """The mock standing in for one pipeline step."""
        return getattr(self.recorder, name)

    def order(self) -> list[str]:
        """The names of the pipeline steps and the write, in the order they were called."""
        return [name for name, _args, _kwargs in self.recorder.mock_calls if '.' not in name]

    def written(self) -> dict[str, Any]:
        """The document handed to update_object."""
        return self.objects_manager.update_object.call_args.args[1]


def _run_update(pipeline: _UpdatePipeline, payload: dict[str, Any], active_state: bool | None = None,
                type_cache: dict[int, Any] | None = None) -> dict[str, Any]:
    """Calls apply_object_update with the pipeline's managers."""
    context = ObjectWriteContext(
        pipeline.request_user, pipeline.objects_manager, pipeline.types_manager, pipeline.logs_manager,
        **({} if type_cache is None else {'type_cache': type_cache}),
    )

    return apply_object_update(UPDATE_OBJECT_ID, payload, active_state, context)


def _payload(**extra: Any) -> dict[str, Any]:
    """A full-object update payload."""
    return {'type_id': UPDATE_TYPE_ID, 'fields': [{'name': 'a', 'value': 2}], **extra}


class TestApplyObjectUpdateFullPath:
    """The successful update: what runs, in which order, and what is written."""

    def test_the_steps_run_validate_then_write_then_side_effects(self) -> None:
        """Every check before the write, the write once, the consequences and events after it"""
        with _UpdatePipeline(LOCATION_PARENT_ID, has_select=True) as pipeline:
            _run_update(pipeline, _payload())

        assert pipeline.order() == [
            'read_update_target',
            'guard_active_state_change',
            'validate_and_fill_object_fields',
            'validate_required_object_fields',
            'validate_object_field_values',
            'extract_object_location_parent',
            'read_location_scope',
            'validate_object_location_change',
            'guard_rack_location_change',
            'guard_object_write_license',
            'enforce_object_write_invariants',
            'guard_predefined_select_options',
            'to_normalized_cmdb_object',
            'compute_object_version',
            'update_object',
            'sync_object_location',
            'handle_rack_object_updated',
            'reconcile_object_rack_membership',
            'stored_after_update',
            'sync_select_field_options',
            'emit_object_update_events',
            'log_active_state_change',
        ]

    @pytest.mark.parametrize('active_state, candidate', [(None, True), (False, False), (True, True)])
    def test_the_active_guard_judges_the_stored_against_the_written_state(
            self, active_state: bool | None, candidate: bool,
    ) -> None:
        """The guard sees the stored flag and the one the candidate carries, before anything is written"""
        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload(), active_state)

        args = pipeline.step('guard_active_state_change').call_args.args
        assert args[:3] == (UPDATE_OBJECT_ID, True, candidate)

    def test_the_active_change_log_gets_the_stored_and_the_reread_object(self) -> None:
        """The ACTIVE_CHANGE log compares what was stored with what was read back"""
        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload(), False)

        args = pipeline.step('log_active_state_change').call_args.args
        assert args[1:] == (pipeline.stored, pipeline.after)

    def test_a_refused_active_change_writes_nothing(self) -> None:
        """A 403 from the guard stops the update before the write"""
        with _UpdatePipeline() as pipeline:
            pipeline.step('guard_active_state_change').side_effect = Forbidden()

            with pytest.raises(Forbidden):
                _run_update(pipeline, _payload(), False)

        pipeline.objects_manager.update_object.assert_not_called()

    def test_the_stored_document_keeps_its_server_owned_values(self) -> None:
        """Id pinned to the route's, creation and author kept, editor and edit time stamped, version computed"""
        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload(public_id=999, author_id=1, creation_time='forged'))

        written = pipeline.written()
        assert written['public_id'] == UPDATE_OBJECT_ID
        assert written['author_id'] == STORED_AUTHOR_ID
        assert written['creation_time'] == pipeline.stored.creation_time
        assert written['editor_id'] == EDITOR_ID
        assert isinstance(written['last_edit_time'], datetime)
        assert written['version'] == NEW_VERSION

    def test_the_comment_and_location_name_are_never_stored(self) -> None:
        """Both are transient: the comment goes to the edit log, the name to the location mirror"""
        with _UpdatePipeline(LOCATION_PARENT_ID) as pipeline:
            _run_update(pipeline, _payload(comment=UPDATE_COMMENT, location_name=TRANSIENT_LOCATION_NAME))

        written = pipeline.written()
        assert 'comment' not in written and 'location_name' not in written
        assert pipeline.step('emit_object_update_events').call_args.args[-1] == UPDATE_COMMENT
        assert TRANSIENT_LOCATION_NAME in pipeline.step('sync_object_location').call_args.args

    @pytest.mark.parametrize('active_state, expected', [(None, True), (False, False), (True, True)])
    def test_the_active_flag_is_applied_or_kept(self, active_state: bool | None, expected: bool) -> None:
        """None keeps the stored flag; True / False replace it"""
        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload(), active_state)

        assert pipeline.written()['active'] is expected

    def test_the_payload_is_not_mutated(self) -> None:
        """A bulk update applies one payload to many targets, so it must come back as it went in"""
        payload = _payload(comment=UPDATE_COMMENT)
        original = {key: value for key, value in payload.items()}

        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, payload)

        assert payload == original

    def test_the_type_cache_reaches_the_type_resolution(self) -> None:
        """The caller's cache is what lets a bulk update read each type once"""
        cache: dict[int, Any] = {}

        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload(), type_cache=cache)

        target_id, context = pipeline.step('read_update_target').call_args.args
        assert target_id == UPDATE_OBJECT_ID
        assert context.type_cache is cache

    def test_every_type_reading_step_gets_the_resolved_type(self) -> None:
        """Field validation, licence, invariants, write guard and Rack consequence read no type of their own"""
        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload())

        current_type = pipeline.current_type
        assert pipeline.step('validate_and_fill_object_fields').call_args.args[2] is current_type
        assert pipeline.step('guard_object_write_license').call_args.kwargs['object_type'] is current_type
        assert pipeline.step('enforce_object_write_invariants').call_args.kwargs['object_type'] is current_type
        assert pipeline.step('handle_rack_object_updated').call_args.kwargs['object_type'] is current_type
        assert pipeline.objects_manager.update_object.call_args.kwargs['object_type'] is current_type

    def test_the_read_after_the_write_is_raw(self) -> None:
        """No read check and no type read after the write - both were settled before it; the written update decides
        whether the stored object is read again at all (``stored_after_update``)"""
        with _UpdatePipeline() as pipeline:
            _run_update(pipeline, _payload())

        (written, objects_manager), _kwargs = pipeline.step('stored_after_update').call_args
        assert (written.obj_id, objects_manager) == (UPDATE_OBJECT_ID, pipeline.objects_manager)
        pipeline.objects_manager.get_object.assert_not_called()

    def test_without_a_location_field_nothing_location_shaped_runs(self) -> None:
        """No locations manager is resolved, and neither the location nor the membership sync runs"""
        with _UpdatePipeline(None) as pipeline:
            _run_update(pipeline, _payload())

        pipeline.provider.get_manager.assert_not_called()
        for step in ('validate_object_location_change', 'guard_rack_location_change', 'sync_object_location',
                     'reconcile_object_rack_membership'):
            pipeline.step(step).assert_not_called()

    def test_a_location_field_validates_before_and_mirrors_after_the_write(self) -> None:
        """One locations manager, resolved once, serves the pre-write checks and the post-write mirror"""
        with _UpdatePipeline(LOCATION_PARENT_ID) as pipeline:
            _run_update(pipeline, _payload())

        pipeline.provider.get_manager.assert_called_once()
        pipeline.step('validate_object_location_change').assert_called_once_with(
            UPDATE_OBJECT_ID, LOCATION_PARENT_ID, pipeline.locations_manager,
            pipeline.step('read_location_scope').return_value,
        )
        assert pipeline.step('sync_object_location').call_args.args[-1] is pipeline.locations_manager
        assert pipeline.step('reconcile_object_rack_membership').call_args.args[2] == LOCATION_PARENT_ID

    def test_select_options_are_synced_only_when_the_object_has_select_fields(self) -> None:
        """No select field, no option sync"""
        with _UpdatePipeline(has_select=False) as pipeline:
            _run_update(pipeline, _payload())

        pipeline.step('sync_select_field_options').assert_not_called()

    def test_an_invariant_error_refuses_the_update_before_the_write(self) -> None:
        """The invariant message is the 400, and nothing is written"""
        with _UpdatePipeline() as pipeline:
            pipeline.step('enforce_object_write_invariants').return_value = 'broken invariant'

            with pytest.raises(HTTPException) as exc_info:
                _run_update(pipeline, _payload())

        assert exc_info.value.code == 400
        assert exc_info.value.description == 'broken invariant'
        pipeline.objects_manager.update_object.assert_not_called()

    def test_the_answer_is_the_document_that_was_written(self) -> None:
        """The route builds its response from what was stored"""
        with _UpdatePipeline() as pipeline:
            result = _run_update(pipeline, _payload())

        assert result is pipeline.written()


class TestResolveObjectType:
    """One type read per distinct type when a cache is handed in, one per call without one."""

    def test_without_a_cache_the_type_is_read(self) -> None:
        """No cache: the manager answers, and nothing is kept"""
        objects_manager = MagicMock()

        assert resolve_object_type(objects_manager, UPDATE_TYPE_ID) is objects_manager.get_object_type.return_value
        objects_manager.get_object_type.assert_called_once_with(UPDATE_TYPE_ID)

    def test_a_cached_type_is_not_read_again(self) -> None:
        """A type the cache holds is answered from it"""
        objects_manager = MagicMock()
        cached = MagicMock()

        assert resolve_object_type(objects_manager, UPDATE_TYPE_ID, {UPDATE_TYPE_ID: cached}) is cached
        objects_manager.get_object_type.assert_not_called()

    def test_a_read_type_is_kept_in_the_cache(self) -> None:
        """A miss reads the type once and stores it for the next target"""
        objects_manager = MagicMock()
        cache: dict[int, Any] = {}

        resolved = resolve_object_type(objects_manager, UPDATE_TYPE_ID, cache)

        assert cache == {UPDATE_TYPE_ID: resolved}

    def test_a_missing_type_is_a_500(self) -> None:
        """An object whose type is gone is the server's problem, and nothing is cached"""
        objects_manager = MagicMock()
        objects_manager.get_object_type.return_value = None
        cache: dict[int, Any] = {}

        with pytest.raises(HTTPException) as exc_info:
            resolve_object_type(objects_manager, UPDATE_TYPE_ID, cache)

        assert exc_info.value.code == HTTP_INTERNAL_SERVER_ERROR
        assert not cache


class TestWriteObjectUpdate:
    """The write half: everything up to the write, the ledger record, and nothing of the finish."""

    @staticmethod
    def _write(pipeline: _UpdatePipeline, ledger: Any = None) -> Any:
        """Calls write_object_update with the pipeline's managers."""
        context = ObjectWriteContext(
            pipeline.request_user, pipeline.objects_manager, pipeline.types_manager, pipeline.logs_manager,
        )

        return write_object_update(UPDATE_OBJECT_ID, _payload(), None, context, ledger)

    def test_the_raw_stored_document_is_recorded_right_before_the_write(self) -> None:
        """The snapshot is the raw document the target was read as - recorded after every check, before the write"""
        ledger = MagicMock()

        with _UpdatePipeline() as pipeline:
            pipeline.recorder.attach_mock(ledger.updated, 'ledger_updated')
            self._write(pipeline, ledger)

        ledger.updated.assert_called_once_with(pipeline.objects_manager, UPDATE_OBJECT_ID, pipeline.stored_document)
        assert pipeline.order()[-3:] == ['compute_object_version', 'ledger_updated', 'update_object']

    def test_the_snapshot_costs_no_read_of_its_own(self) -> None:
        """With or without a ledger, the target is read once - by read_update_target"""
        with _UpdatePipeline() as pipeline:
            self._write(pipeline, MagicMock())

        pipeline.objects_manager.get_one.assert_not_called()
        pipeline.step('read_update_target').assert_called_once()

    def test_nothing_after_the_write_runs(self) -> None:
        """The consequences, the re-read and the events are the finish half's"""
        with _UpdatePipeline(LOCATION_PARENT_ID, has_select=True) as pipeline:
            written = self._write(pipeline)

        assert pipeline.order()[-1] == 'update_object'
        pipeline.step('stored_after_update').assert_not_called()
        assert (written.obj_id, written.new_data) == (UPDATE_OBJECT_ID, pipeline.written())

    def test_a_payload_builder_gets_the_stored_object_and_its_type(self) -> None:
        """Called once both are read; what it answers is the candidate's payload"""
        builder = MagicMock(return_value=_payload())

        with _UpdatePipeline() as pipeline:
            context = ObjectWriteContext(
                pipeline.request_user, pipeline.objects_manager, pipeline.types_manager, pipeline.logs_manager,
            )
            written = write_object_update(UPDATE_OBJECT_ID, builder, None, context)

        builder.assert_called_once_with(pipeline.stored, pipeline.current_type)
        assert written.new_data['fields'] == _payload()['fields']

    def test_the_special_type_check_judges_the_built_payload(self) -> None:
        """A builder that changes the special_type is refused like a payload that does"""
        builder = MagicMock(return_value=_payload(special_type='VLAN'))

        with _UpdatePipeline() as pipeline:
            context = ObjectWriteContext(
                pipeline.request_user, pipeline.objects_manager, pipeline.types_manager, pipeline.logs_manager,
            )

            with pytest.raises(HTTPException) as exc_info:
                write_object_update(UPDATE_OBJECT_ID, builder, None, context)

        assert exc_info.value.code == HTTP_BAD_REQUEST
        pipeline.objects_manager.update_object.assert_not_called()

    def test_a_refused_candidate_records_nothing(self) -> None:
        """A check that aborts comes before the record: the ledger never holds an object that was not written"""
        ledger = MagicMock()

        with _UpdatePipeline() as pipeline:
            pipeline.step('enforce_object_write_invariants').return_value = 'broken invariant'

            with pytest.raises(HTTPException):
                self._write(pipeline, ledger)

        ledger.updated.assert_not_called()
        pipeline.objects_manager.update_object.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                              build_field_value_map                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
DOTTED_FIELD_NAME: str = 'ip.address'
DOTTED_FIELD_VALUE: str = '10.0.0.1'


class TestBuildFieldValueMap:
    """build_field_value_map turns a stored fields list into a name-keyed value map."""

    def test_maps_every_name_to_its_value(self) -> None:
        """Each entry contributes one key, and only its value survives."""
        fields = [
            {'name': 'hostname', 'value': 'srv-01', 'type': 'text'},
            {'name': 'cpus', 'value': 8, 'type': 'number'},
        ]

        assert build_field_value_map(fields) == {'hostname': 'srv-01', 'cpus': 8}

    def test_drops_the_type(self) -> None:
        """
        The type is deliberately not carried over

        This is what makes the view read-only: a stored entry must always be a complete
        {name, value, type} triple, so a map built from this can never be written back.
        """
        result = build_field_value_map([{'name': 'a', 'value': 1, 'type': 'text'}])

        assert result == {'a': 1}
        assert 'type' not in result

    @pytest.mark.parametrize('value', [None, '', 0, False, []])
    def test_keeps_falsy_values(self, value: Any) -> None:
        """A falsy value is a value: the key is present, not skipped."""
        result = build_field_value_map([{'name': 'a', 'value': value}])

        assert result == {'a': value}
        assert 'a' in result

    def test_a_field_without_a_value_key_maps_to_none(self) -> None:
        """An entry missing 'value' entirely still gets its key, holding None."""
        assert build_field_value_map([{'name': 'a', 'type': 'text'}]) == {'a': None}

    def test_an_empty_name_is_kept(self) -> None:
        """
        An empty field name is stored as a key rather than dropped

        The type schema does not forbid it, and silently losing a field would be
        worse than an awkward key.
        """
        assert build_field_value_map([{'name': '', 'value': 1}]) == {'': 1}

    @pytest.mark.parametrize('name', [None, 1, ['a'], {'a': 1}])
    def test_a_non_string_name_is_skipped(self, name: Any) -> None:
        """A name that cannot be a JSON key is skipped instead of raising."""
        assert build_field_value_map([{'name': name, 'value': 1}]) == {}

    def test_a_dotted_name_is_one_key(self) -> None:
        """
        A name is the key verbatim - a dot does not nest it

        Names derived from labels may carry a dot, so a consumer must look the name up whole rather than
        split it into a path
        """
        result = build_field_value_map([{'name': DOTTED_FIELD_NAME, 'value': DOTTED_FIELD_VALUE}])

        assert result == {DOTTED_FIELD_NAME: DOTTED_FIELD_VALUE}
        assert DOTTED_FIELD_NAME.split('.', maxsplit=1)[0] not in result

    def test_a_duplicate_name_resolves_to_the_last_entry(self) -> None:
        """
        Only reachable on corrupted data - a field name is unique within its CmdbType

        Pinned so the behaviour is a decision rather than an accident.
        """
        fields = [{'name': 'a', 'value': 'first'}, {'name': 'a', 'value': 'second'}]

        assert build_field_value_map(fields) == {'a': 'second'}

    def test_a_malformed_entry_does_not_cost_the_rest(self) -> None:
        """One unusable row is skipped; the usable ones around it still map."""
        fields = [{'name': 'a', 'value': 1}, 'not-a-dict', None, {'name': 'b', 'value': 2}]

        assert build_field_value_map(fields) == {'a': 1, 'b': 2}

    @pytest.mark.parametrize('fields', [None, 'text', 42, {'name': 'a'}])
    def test_a_non_list_input_maps_to_empty(self, fields: Any) -> None:
        """Anything that is not a list answers with an empty map rather than raising."""
        assert build_field_value_map(fields) == {}

    def test_an_empty_list_maps_to_empty(self) -> None:
        """An object with no fields is a normal state."""
        assert build_field_value_map([]) == {}


# -------------------------------------------------------------------------------------------------------------------- #
#                                               build_mds_value_map                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
class TestBuildMdsValueMap:
    """build_mds_value_map turns stored MDS sections into a section-keyed map of row value maps."""

    def test_maps_each_section_to_its_rows(self) -> None:
        """A section becomes its section_id key, holding one value map per row in stored order."""
        sections = [{
            'section_id': 'mds-interfaces',
            'highest_id': 2,
            'values': [
                {'multi_data_id': 1, 'data': [{'name': 'ip', 'value': '10.0.0.1', 'type': 'text'}]},
                {'multi_data_id': 2, 'data': [{'name': 'ip', 'value': '10.0.0.2', 'type': 'text'}]},
            ],
        }]

        assert build_mds_value_map(sections) == {
            'mds-interfaces': [{'ip': '10.0.0.1'}, {'ip': '10.0.0.2'}],
        }

    def test_drops_the_row_identity_and_the_counter(self) -> None:
        """
        multi_data_id and highest_id are both absent from the result

        A row's identity IS its multi_data_id and never its position, so this view cannot be used to
        write rows back - the positional index must not be mistaken for the id.
        """
        sections = [{
            'section_id': 's1',
            'highest_id': 7,
            'values': [{'multi_data_id': 7, 'data': [{'name': 'a', 'value': 1}]}],
        }]

        result = build_mds_value_map(sections)

        assert result == {'s1': [{'a': 1}]}
        assert 'multi_data_id' not in result['s1'][0]

    def test_several_sections_stay_separate(self) -> None:
        """Each section keeps its own rows, keyed by its own name."""
        sections = [
            {'section_id': 's1', 'values': [{'multi_data_id': 1, 'data': [{'name': 'a', 'value': 1}]}]},
            {'section_id': 's2', 'values': [{'multi_data_id': 1, 'data': [{'name': 'b', 'value': 2}]}]},
        ]

        assert build_mds_value_map(sections) == {'s1': [{'a': 1}], 's2': [{'b': 2}]}

    def test_a_row_id_repeating_across_sections_is_not_a_conflict(self) -> None:
        """
        A multi_data_id is unique only WITHIN its section

        Two sections both holding a row 1 must map to two independent lists.
        """
        sections = [
            {'section_id': 's1', 'values': [{'multi_data_id': 1, 'data': [{'name': 'a', 'value': 'x'}]}]},
            {'section_id': 's2', 'values': [{'multi_data_id': 1, 'data': [{'name': 'a', 'value': 'y'}]}]},
        ]

        assert build_mds_value_map(sections) == {'s1': [{'a': 'x'}], 's2': [{'a': 'y'}]}

    def test_a_section_with_no_rows_maps_to_an_empty_list(self) -> None:
        """
        Kept rather than omitted

        A consumer must be able to tell "this section exists and is empty" from "no such section".
        """
        assert build_mds_value_map([{'section_id': 's1', 'highest_id': 0, 'values': []}]) == {'s1': []}

    def test_a_section_without_a_values_key_maps_to_an_empty_list(self) -> None:
        """A section missing 'values' is treated as an empty section, not skipped."""
        assert build_mds_value_map([{'section_id': 's1'}]) == {'s1': []}

    @pytest.mark.parametrize('section_id', [None, 1, ['s']])
    def test_a_section_without_a_usable_id_is_skipped(self, section_id: Any) -> None:
        """A section id that cannot be a JSON key is skipped instead of raising."""
        assert build_mds_value_map([{'section_id': section_id, 'values': []}]) == {}

    def test_a_malformed_section_is_skipped(self) -> None:
        """An entry of the sections list that is not a dict is skipped, not raised on."""
        sections = ['not-a-dict', None, 42, {'section_id': 's1', 'values': []}]

        assert build_mds_value_map(sections) == {'s1': []}

    def test_a_malformed_row_is_skipped(self) -> None:
        """One unusable row does not cost the section its other rows."""
        sections = [{
            'section_id': 's1',
            'values': ['not-a-dict', {'multi_data_id': 1, 'data': [{'name': 'a', 'value': 1}]}],
        }]

        assert build_mds_value_map(sections) == {'s1': [{'a': 1}]}

    @pytest.mark.parametrize('sections', [None, 'text', 42, {'section_id': 's1'}])
    def test_a_non_list_input_maps_to_empty(self, sections: Any) -> None:
        """Anything that is not a list answers with an empty map rather than raising."""
        assert build_mds_value_map(sections) == {}


# -------------------------------------------------------------------------------------------------------------------- #
#                                            build_object_value_view                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
class TestBuildObjectValueView:
    """build_object_value_view reshapes only the two field-carrying keys of a stored document."""

    @staticmethod
    def _document() -> dict[str, Any]:
        """One stored CmdbObject document with both field-carrying keys populated."""
        return {
            'public_id': 8802,
            'type_id': 42,
            'active': True,
            'author_id': 1,
            'version': '1.0.0',
            'fields': [{'name': 'hostname', 'value': 'srv-01', 'type': 'text'}],
            'multi_data_sections': [{
                'section_id': 'mds-interfaces',
                'highest_id': 1,
                'values': [{'multi_data_id': 1, 'data': [{'name': 'ip', 'value': '10.0.0.1'}]}],
            }],
        }

    def test_reshapes_both_field_carrying_keys(self) -> None:
        """fields and multi_data_sections both come back as name-keyed maps."""
        result = build_object_value_view(self._document())

        assert result['fields'] == {'hostname': 'srv-01'}
        assert result['multi_data_sections'] == {'mds-interfaces': [{'ip': '10.0.0.1'}]}

    def test_passes_every_other_key_through_untouched(self) -> None:
        """
        Only the two field-carrying keys change

        Everything else the native view returns is carried over as-is, so the two views differ in
        those two keys and nowhere else.
        """
        document = self._document()

        result = build_object_value_view(document)

        for key in ('public_id', 'type_id', 'active', 'author_id', 'version'):
            assert result[key] == document[key]

    def test_adds_and_removes_no_top_level_key(self) -> None:
        """The key set of the response is exactly the key set of the stored document."""
        document = self._document()

        assert set(build_object_value_view(document)) == set(document)

    def test_does_not_mutate_the_stored_document(self) -> None:
        """
        The source document must survive untouched

        On the list route the input is the live CmdbObject's __dict__, so reshaping in place would
        corrupt the object the caller still holds.
        """
        document = self._document()

        build_object_value_view(document)

        assert document['fields'] == [{'name': 'hostname', 'value': 'srv-01', 'type': 'text'}]
        assert isinstance(document['multi_data_sections'], list)

    def test_a_document_without_the_two_keys_maps_to_empty_maps(self) -> None:
        """A document carrying neither key still answers with both, empty."""
        result = build_object_value_view({'public_id': 1})

        assert result == {'public_id': 1, 'fields': {}, 'multi_data_sections': {}}

    def test_an_mds_field_appears_in_both_blocks(self) -> None:
        """
        The flat fields map keeps MDS field names as stored (decided, not an oversight)

        A CmdbObject's fields[] deliberately carries an entry for every field including MDS ones, and
        this view does not strip them - so an MDS field name is present in both blocks, with the
        per-row values under multi_data_sections being the authoritative ones.
        """
        document = {
            'public_id': 1,
            'fields': [{'name': 'ip', 'value': '', 'type': 'text'}],
            'multi_data_sections': [{
                'section_id': 's1',
                'values': [{'multi_data_id': 1, 'data': [{'name': 'ip', 'value': '10.0.0.1'}]}],
            }],
        }

        result = build_object_value_view(document)

        assert result['fields'] == {'ip': ''}
        assert result['multi_data_sections'] == {'s1': [{'ip': '10.0.0.1'}]}



# -------------------------------------------------------------------------------------------------------------------- #
#                                                 build_count_criteria                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
COUNTED_TYPE_ID: int = 7


class TestBuildCountCriteria:
    """The filter both object count routes hand to count_objects"""

    def test_without_the_active_flag_the_criteria_are_kept(self) -> None:
        """Nothing added - every object counts"""
        assert build_count_criteria(False, {'type_id': COUNTED_TYPE_ID}) == {'type_id': COUNTED_TYPE_ID}

    def test_with_the_active_flag_only_active_objects_count(self) -> None:
        """active: true joins the given criteria"""
        assert build_count_criteria(True, {'type_id': COUNTED_TYPE_ID}) == {'type_id': COUNTED_TYPE_ID, 'active': True}

    @pytest.mark.parametrize('only_active, expected', [(False, {}), (True, {'active': True})],
                             ids=['every-object', 'active-only'])
    def test_without_criteria_it_is_the_tenant_count(self, only_active: bool, expected: dict[str, Any]) -> None:
        """The /objects/count case"""
        assert build_count_criteria(only_active) == expected

    def test_the_given_criteria_are_not_mutated(self) -> None:
        """A new dict comes back"""
        criteria: dict[str, Any] = {'type_id': COUNTED_TYPE_ID}

        result = build_count_criteria(True, criteria)

        assert criteria == {'type_id': COUNTED_TYPE_ID}
        assert result is not criteria

