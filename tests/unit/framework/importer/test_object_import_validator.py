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
Unit tests for cmdb.framework.importer.helper.object_import_validator

DB-free. Covers the strict import-bool parser and the per-object normalization+validation: forced
lifecycle fields, type-derived special_type, defaulted optional fields, and the active validation
(default when absent/empty, reject when an unrecognised value is provided).
"""
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cmdb.framework.object_section_structure_constants import (
    FIELDS_REPEATED,
    ROW_FIELDS_REPEATED,
    ROW_FIELDS_UNDECLARED,
    SECTION_REPEATED,
    SECTION_UNDECLARED,
)
from cmdb.framework.rack.rack_constants import RackLimits, RackValidationError
from cmdb.framework.importer.helper.object_import_validator import (
    parse_import_bool,
    normalize_and_validate_object,
    reference_field_names,
    clear_reference_values,
    build_field_type_map,
    build_import_type_context,
    apply_new_select_options,
    ImportTypeContext,
)
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.special_type_model.rack_constants import RackField
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model import TEXT_VALUE_MAX_LENGTH
from cmdb.framework.object_field_value_constants import FieldValueError
from cmdb.framework.object_field_value_rules import FieldValueRule, build_field_value_rules


IMPORTER_ID: int = 7  # the importing user these tests run as; author_id is forced from it

# A select field owned by a predefined section template: its options may not be extended by an import
PREDEFINED_TEMPLATE: str = 'dg-ipam-interface'
PROTECTED_SELECT_FIELD: str = 'dg-interface-type'


def _normalize(working_object, special_type, type_context=None) -> list:
    """Calls the validator as a fixed importing user - the author id is not what these tests vary."""
    return normalize_and_validate_object(working_object, special_type, IMPORTER_ID, type_context)

# -------------------------------------------------------------------------------------------------------------------- #


def _ctx(clearable=None, type_map=None, required_top=None, required_mds=None,
         top_defaults=None, mds_defaults=None, field_options=None, new_select_options=None,
         predefined_select=None, field_value_rules=None, person_selectors=None) -> ImportTypeContext:
    """Builds an ImportTypeContext with only the parts a test needs (others default empty)."""
    return ImportTypeContext(
        clearable_reference_fields=clearable or set(),
        field_type_map=type_map or {},
        required_top_level=required_top or set(),
        required_mds_by_section=required_mds or {},
        top_level_field_defaults=top_defaults or {},
        mds_field_defaults_by_section=mds_defaults or {},
        field_options=field_options if field_options is not None else {},
        predefined_select_fields=predefined_select if predefined_select is not None else {},
        new_select_options=new_select_options if new_select_options is not None else {},
        field_value_rules=field_value_rules or {},
        person_selectors=person_selectors or {},
    )


class TestParseImportBool:
    """The strict import-bool parser."""

    @pytest.mark.parametrize('value', [True, 1, '1', 'true', 'True', 'TRUE', 'yes', 'Yes', ' yes '])
    def test_truthy(self, value) -> None:
        """Accepted truthy forms parse to True."""
        assert parse_import_bool(value) is True

    @pytest.mark.parametrize('value', [False, 0, '0', 'false', 'False', 'FALSE', 'no', 'No', ' NO '])
    def test_falsy(self, value) -> None:
        """Accepted falsy forms parse to False."""
        assert parse_import_bool(value) is False

    @pytest.mark.parametrize('value', ['maybe', 2, '2', -1, None, '', 'y', 'n', [], {}])
    def test_invalid_returns_none(self, value) -> None:
        """Any unrecognised value returns None (rejected)."""
        assert parse_import_bool(value) is None


class TestNormalizeAndValidateObject:
    """Per-object normalization + validation."""

    def test_forces_lifecycle_fields(self) -> None:
        """version/creation_time/last_edit_time/editor_id are forced, ignoring provided values."""
        obj = {'version': '9.9', 'last_edit_time': 'x', 'editor_id': 42, 'creation_time': 'old'}

        errors = _normalize(obj, None)

        assert not errors
        assert obj['version'] == '1.0.0'
        assert obj['last_edit_time'] is None
        assert obj['editor_id'] is None
        assert isinstance(obj['creation_time'], datetime)

    def test_author_id_is_not_required_from_the_import(self) -> None:
        """An object carrying no author_id is valid - the importing user supplies it."""
        obj: dict = {'fields': []}

        errors = _normalize(obj, None)

        assert not errors
        assert obj['author_id'] == IMPORTER_ID

    def test_provided_author_id_is_ignored(self) -> None:
        """An author_id that reached the object (e.g. via a property mapping) is overwritten."""
        obj = {'fields': [], 'author_id': 999}

        errors = _normalize(obj, None)

        assert not errors
        assert obj['author_id'] == IMPORTER_ID

    def test_special_type_is_taken_from_the_type(self) -> None:
        """special_type is set from the target type, ignoring any provided value."""
        obj = {'special_type': 'SUPERNET'}

        _normalize(obj, SpecialType.SUBNET)

        assert obj['special_type'] == SpecialType.SUBNET

    def test_the_sync_keys_of_the_file_are_dropped(self) -> None:
        """A link and fingerprint name records of the exporting system - an imported object never brings them"""
        obj = {'system_ref': {'kind': 'user', 'id': IMPORTER_ID}, 'sync_hash': 'exported-fingerprint'}

        _normalize(obj, None)

        assert 'system_ref' not in obj and 'sync_hash' not in obj

    def test_special_type_none_when_type_has_none(self) -> None:
        """special_type defaults to None when the type has no special type."""
        obj: dict = {}

        _normalize(obj, None)

        assert obj['special_type'] is None

    def test_ci_explorer_tooltip_kept_or_defaulted(self) -> None:
        """A provided ci_explorer_tooltip is kept; an absent one defaults to None."""
        provided = {'ci_explorer_tooltip': 'hover me'}
        absent: dict = {}

        _normalize(provided, None)
        _normalize(absent, None)

        assert provided['ci_explorer_tooltip'] == 'hover me'
        assert absent['ci_explorer_tooltip'] is None

    def test_active_defaults_true_when_absent_or_empty(self) -> None:
        """active defaults to True when absent, None, or an empty string."""
        for obj in ({}, {'active': None}, {'active': ''}):
            assert not _normalize(obj, None)
            assert obj['active'] is True

    def test_active_valid_value_is_coerced(self) -> None:
        """A recognised active value is coerced to a real bool."""
        obj = {'active': 'no'}

        assert not _normalize(obj, None)
        assert obj['active'] is False

    def test_active_invalid_value_is_rejected(self) -> None:
        """An unrecognised active value produces an error (and the object is a reject)."""
        obj = {'active': 'maybe'}

        errors = _normalize(obj, None)

        assert errors == ["Invalid value for 'active': 'maybe'"]


class TestLocationFieldRule:
    """Rule 3: the location field (dg_location) at most once and never inside a multi-data section."""

    def test_single_top_level_location_is_valid(self) -> None:
        """A single dg_location top-level field is accepted."""
        obj = {'fields': [{'name': 'dg_location', 'value': 3}, {'name': 'dg-name', 'value': 'h'}]}

        assert not _normalize(obj, None)

    def test_location_assigned_twice_is_rejected(self) -> None:
        """dg_location appearing twice in the top-level fields is rejected."""
        obj = {'fields': [{'name': 'dg_location', 'value': 3}, {'name': 'dg_location', 'value': 4}]}

        errors = _normalize(obj, None)

        assert "The location field 'dg_location' can only be assigned once" in errors

    def test_location_inside_mds_is_rejected(self) -> None:
        """dg_location appearing inside a multi-data-section row is rejected."""
        obj = {
            'fields': [],
            'multi_data_sections': [
                {'section_id': 's1', 'values': [{'multi_data_id': 1, 'data': [{'name': 'dg_location', 'value': 3}]}]}
            ],
        }

        errors = _normalize(obj, None)

        assert "The location field 'dg_location' is not allowed inside a multi-data section" in errors

    def test_no_location_field_is_valid(self) -> None:
        """An object without any location field passes the location rule."""
        obj = {'fields': [{'name': 'dg-name', 'value': 'h'}]}

        assert not _normalize(obj, None)


class TestUniqueFieldNamesRule:
    """Rule 4: field names (identifiers) are unique in the flat fields and within each MDS row."""

    def test_unique_top_level_fields_are_valid(self) -> None:
        """Distinct top-level field names are accepted."""
        obj = {'fields': [{'name': 'a', 'value': 1}, {'name': 'b', 'value': 2}]}

        assert not _normalize(obj, None)

    def test_duplicate_top_level_field_is_rejected(self) -> None:
        """A repeated top-level field name is rejected."""
        obj = {'fields': [{'name': 'a', 'value': 1}, {'name': 'a', 'value': 2}]}

        errors = _normalize(obj, None)

        assert FIELDS_REPEATED.format(names=['a']) in errors

    def test_duplicate_within_one_mds_row_is_rejected(self) -> None:
        """A field name repeated within a single MDS row is rejected."""
        obj = {
            'fields': [],
            'multi_data_sections': [
                {'section_id': 's1',
                 'values': [{'multi_data_id': 1, 'data': [{'name': 'x', 'value': 1}, {'name': 'x', 'value': 2}]}]}
            ],
        }

        errors = _normalize(obj, None)

        assert ROW_FIELDS_REPEATED.format(section_id='s1', position=0, names=['x']) in errors

    def test_same_names_across_mds_rows_are_allowed(self) -> None:
        """The same field names repeating across different MDS rows is allowed (by design)."""
        obj = {
            'fields': [],
            'multi_data_sections': [
                {'section_id': 's1', 'values': [
                    {'multi_data_id': 1, 'data': [{'name': 'nic', 'value': 'eth0'}]},
                    {'multi_data_id': 2, 'data': [{'name': 'nic', 'value': 'eth1'}]},
                ]}
            ],
        }

        assert not _normalize(obj, None)


class TestReferenceFieldNames:
    """reference_field_names collects the ref / ref-section / location field names of a type."""

    def test_collects_only_clearable_types(self) -> None:
        """Only ref, ref-section-field and location fields are collected; a person selector's ids are imported"""
        type_fields = [
            {'name': 'owner', 'type': 'ref'},
            {'name': 'rack-field', 'type': 'ref-section-field'},
            {'name': 'dg_location', 'type': 'location'},
            {'name': 'hostname', 'type': 'text'},
            {'name': 'members', 'type': 'person'},
        ]

        assert reference_field_names(type_fields) == {'owner', 'rack-field', 'dg_location'}

    def test_empty_or_none_is_empty_set(self) -> None:
        """No fields yields an empty set."""
        assert reference_field_names([]) == set()
        assert reference_field_names(None) == set()


class TestClearReferenceValues:
    """clear_reference_values nulls ref/ref-section/location values, top-level and in MDS rows."""

    def test_clears_top_level_and_mds_values(self) -> None:
        """Matching field values are set to None in both the flat fields and MDS rows."""
        obj = {
            'fields': [{'name': 'owner', 'value': 3}, {'name': 'hostname', 'value': 'h'}],
            'multi_data_sections': [
                {'section_id': 's1', 'values': [
                    {'multi_data_id': 1, 'data': [{'name': 'ref_in_mds', 'value': 9},
                                                  {'name': 'plain', 'value': 'keep'}]},
                ]}
            ],
        }

        clear_reference_values(obj, {'owner', 'ref_in_mds'})

        assert obj['fields'] == [{'name': 'owner', 'value': None}, {'name': 'hostname', 'value': 'h'}]
        mds_data = obj['multi_data_sections'][0]['values'][0]['data']
        assert mds_data == [{'name': 'ref_in_mds', 'value': None}, {'name': 'plain', 'value': 'keep'}]

    def test_empty_clearable_set_is_a_noop(self) -> None:
        """With no clearable field names nothing is changed."""
        obj = {'fields': [{'name': 'owner', 'value': 3}]}

        clear_reference_values(obj, set())

        assert obj['fields'] == [{'name': 'owner', 'value': 3}]

    def test_normalize_clears_via_context(self) -> None:
        """normalize_and_validate_object clears the context's reference fields end-to-end."""
        obj = {'fields': [{'name': 'owner', 'value': 3}, {'name': 'dg_location', 'value': 42}]}

        errors = _normalize(obj, None, _ctx(clearable={'owner', 'dg_location'}))

        assert not errors
        assert obj['fields'] == [{'name': 'owner', 'value': None}, {'name': 'dg_location', 'value': None}]


class TestFieldTypeStamping:
    """The field `type` is stamped from the target type; fields the type doesn't define are rejected."""

    def test_build_field_type_map(self) -> None:
        """The map is {field name: field type} over the type's fields."""
        type_fields = [{'name': 'host', 'type': 'text'}, {'name': 'owner', 'type': 'ref'}]

        assert build_field_type_map(type_fields) == {'host': 'text', 'owner': 'ref'}

    def test_types_stamped_top_level_and_mds_overwriting_provided(self) -> None:
        """Each field's type is set from the map, overwriting any provided type, top-level and in MDS."""
        obj = {
            'fields': [{'name': 'host', 'value': 'h', 'type': 'WRONG'}],
            'multi_data_sections': [
                {'section_id': 's1', 'values': [{'multi_data_id': 1, 'data': [{'name': 'nic', 'value': 'eth0'}]}]}
            ],
        }
        errors = _normalize(
            obj, None, _ctx(type_map={'host': 'text', 'nic': 'text'}, mds_defaults={'s1': {'nic': None}}),
        )

        assert not errors
        assert obj['fields'][0]['type'] == 'text'  # overwrote 'WRONG'
        assert obj['multi_data_sections'][0]['values'][0]['data'][0]['type'] == 'text'

    def test_unknown_top_level_field_is_rejected(self) -> None:
        """A top-level field not defined on the type rejects the object."""
        obj = {'fields': [{'name': 'ghost', 'value': 'x'}]}

        errors = _normalize(obj, None, _ctx(type_map={'host': 'text'}))

        assert "Field name(s) not defined on the type: ['ghost']" in errors

    def test_a_repeated_unknown_field_is_refused_as_repeated_first(self) -> None:
        """The structure rule runs before the stamping: the repeat is the one reason, named once"""
        obj = {'fields': [{'name': 'ghost', 'value': 'x'}, {'name': 'ghost', 'value': 'y'}]}

        errors = _normalize(obj, None, _ctx(type_map={'host': 'text'}))

        assert errors == [FIELDS_REPEATED.format(names=['ghost'])]

    def test_unknown_mds_field_is_rejected(self) -> None:
        """A field inside an MDS row its section does not declare rejects the object."""
        obj = {
            'fields': [],
            'multi_data_sections': [
                {'section_id': 's1', 'values': [{'multi_data_id': 1, 'data': [{'name': 'ghost', 'value': 'x'}]}]}
            ],
        }

        errors = _normalize(obj, None, _ctx(type_map={'host': 'text'}, mds_defaults={'s1': {'host': None}}))

        assert errors == [ROW_FIELDS_UNDECLARED.format(section_id='s1', position=0, names=['ghost'])]

    def test_no_context_skips_stamping_and_rejection(self) -> None:
        """Without a type_context, types are not stamped and unknown fields are not rejected."""
        obj = {'fields': [{'name': 'ghost', 'value': 'x'}]}

        errors = _normalize(obj, None)

        assert not errors
        assert 'type' not in obj['fields'][0]


class TestBuildImportTypeContext:
    """build_import_type_context derives the clearable / type-map / required sets from a type."""

    @staticmethod
    def _type_instance():
        """A fake CmdbType with a ref, a required text field, a required MDS field and a plain field."""
        mds_section = MagicMock()
        mds_section.type = 'multi-data-section'
        mds_section.name = 'nics'
        mds_section.get_fields.return_value = ['nic']
        regular_section = MagicMock()
        regular_section.type = 'section'

        type_instance = MagicMock()
        type_instance.get_fields.return_value = [
            {'name': 'host', 'type': 'text', 'required': True},
            {'name': 'owner', 'type': 'ref', 'required': True},   # required ref -> exempt
            {'name': 'nic', 'type': 'text', 'required': True},    # required MDS field
            {'name': 'note', 'type': 'text', 'value': 'n/a'},     # default value under 'value'
        ]
        type_instance.get_sections.return_value = [regular_section, mds_section]
        return type_instance

    def test_splits_required_and_excludes_reference(self) -> None:
        """A required ref is excluded; a required MDS field lands under its section, not top-level."""
        context = build_import_type_context(self._type_instance())

        assert context.clearable_reference_fields == {'owner'}
        assert context.field_type_map == {'host': 'text', 'owner': 'ref', 'nic': 'text', 'note': 'text'}
        assert context.required_top_level == {'host'}
        assert context.required_mds_by_section == {'nics': {'nic'}}

    def test_derives_the_field_value_rules(self) -> None:
        """Every text field gets its kind's cap; the reference field has no rule"""
        context = build_import_type_context(self._type_instance())

        assert context.field_value_rules == {
            name: FieldValueRule(max_length=TEXT_VALUE_MAX_LENGTH) for name in ('host', 'nic', 'note')
        }

    def test_collects_field_defaults_split_top_level_and_mds(self) -> None:
        """Defaults come from the field's `value`; MDS fields are grouped per section, not top-level."""
        context = build_import_type_context(self._type_instance())

        # nic is an MDS field -> not a top-level default
        assert context.top_level_field_defaults == {'host': None, 'owner': None, 'note': 'n/a'}
        assert context.mds_field_defaults_by_section == {'nics': {'nic': None}}

    def test_collects_select_and_radio_options(self) -> None:
        """Select and radio option names are collected; new_select_options starts empty."""
        type_instance = MagicMock()
        type_instance.get_fields.return_value = [
            {'name': 'kind', 'type': 'select', 'options': [{'name': 'a'}, {'name': 'b'}]},
            {'name': 'mode', 'type': 'radio', 'options': [{'name': 'on'}]},
            {'name': 'host', 'type': 'text'},
        ]
        type_instance.get_sections.return_value = []

        context = build_import_type_context(type_instance)

        assert context.field_options == {'kind': {'a', 'b'}, 'mode': {'on'}}
        assert context.new_select_options == {}


class TestValueSuitabilityRule:
    """Rule 7: a value must be suitable for its field type or the object is rejected."""

    def test_number_coerces_numeric_string(self) -> None:
        """A numeric string in a number field is coerced; the coerced value is written back."""
        obj = {'fields': [{'name': 'port', 'value': '42'}]}

        assert not _normalize(obj, None, _ctx(type_map={'port': 'number'}))
        assert obj['fields'][0]['value'] == 42

    def test_number_rejects_non_numeric(self) -> None:
        """A non-numeric value in a number field rejects the object."""
        errors = _normalize(
            {'fields': [{'name': 'port', 'value': 'abc'}]}, None, _ctx(type_map={'port': 'number'}))

        assert any("not a valid number" in error for error in errors)

    def test_reference_rejects_non_integer(self) -> None:
        """A non-integer reference value rejects the object (validated before it is cleared)."""
        errors = _normalize(
            {'fields': [{'name': 'owner', 'value': 'abc'}]}, None,
            _ctx(type_map={'owner': 'ref'}, clearable={'owner'}))

        assert any("not a valid reference id" in error for error in errors)

    def test_reference_integer_is_validated_then_cleared(self) -> None:
        """A valid integer reference passes the check and is then cleared to None."""
        obj = {'fields': [{'name': 'owner', 'value': '7'}]}

        assert not _normalize(
            obj, None, _ctx(type_map={'owner': 'ref'}, clearable={'owner'}))
        assert obj['fields'][0]['value'] is None  # cleared after validation

    def test_date_rejects_unparseable(self) -> None:
        """An unparseable date value rejects the object."""
        errors = _normalize(
            {'fields': [{'name': 'when', 'value': 'not-a-date'}]}, None, _ctx(type_map={'when': 'date'}))

        assert any("not a valid date" in error for error in errors)

    def test_radio_rejects_unknown_option(self) -> None:
        """An unknown radio value rejects the object; options are not extended."""
        errors = _normalize(
            {'fields': [{'name': 'mode', 'value': 'off'}]}, None,
            _ctx(type_map={'mode': 'radio'}, field_options={'mode': {'on'}}))

        assert any("not an allowed option" in error for error in errors)

    def test_select_unknown_value_extends_the_options(self) -> None:
        """An unknown select value is accepted and recorded as a new option to persist."""
        options = {'kind': {'a'}}
        new_options: dict = {}
        obj = {'fields': [{'name': 'kind', 'value': 'c'}]}

        errors = _normalize(
            obj, None, _ctx(type_map={'kind': 'select'}, field_options=options, new_select_options=new_options))

        assert not errors
        assert 'c' in options['kind']          # recognised for the rest of the batch
        assert new_options == {'kind': ['c']}   # recorded for persistence

    def test_empty_value_is_not_type_checked(self) -> None:
        """An empty value is skipped by the suitability check (handled by the required rule)."""
        obj = {'fields': [{'name': 'port', 'value': ''}]}

        assert not _normalize(obj, None, _ctx(type_map={'port': 'number'}))

    def test_number_rejects_non_scalar_value(self) -> None:
        """A non-scalar (e.g. list) value in a number field is rejected."""
        errors = _normalize(
            {'fields': [{'name': 'port', 'value': [1, 2]}]}, None, _ctx(type_map={'port': 'number'}))

        assert any("not a valid number" in error for error in errors)

    def test_reference_rejects_float(self) -> None:
        """A non-integer (float) reference value is rejected (ids must be integers)."""
        errors = _normalize(
            {'fields': [{'name': 'owner', 'value': 3.14}]}, None,
            _ctx(type_map={'owner': 'ref'}, clearable={'owner'}))

        assert any("not a valid reference id" in error for error in errors)

    def test_number_rejects_boolean(self) -> None:
        """A boolean is not a valid number (bool is excluded)."""
        errors = _normalize(
            {'fields': [{'name': 'port', 'value': True}]}, None, _ctx(type_map={'port': 'number'}))

        assert any("not a valid number" in error for error in errors)

    def test_reference_rejects_boolean(self) -> None:
        """A boolean is not a valid reference id (bool is excluded)."""
        errors = _normalize(
            {'fields': [{'name': 'owner', 'value': True}]}, None,
            _ctx(type_map={'owner': 'ref'}, clearable={'owner'}))

        assert any("not a valid reference id" in error for error in errors)

    def test_reference_accepts_integer_value_then_clears(self) -> None:
        """An integer (not string) reference value is valid and then cleared."""
        obj = {'fields': [{'name': 'owner', 'value': 7}]}

        assert not _normalize(
            obj, None, _ctx(type_map={'owner': 'ref'}, clearable={'owner'}))
        assert obj['fields'][0]['value'] is None

    def test_text_value_is_kept_unchanged(self) -> None:
        """A text field's value passes the suitability check unchanged."""
        obj = {'fields': [{'name': 'label', 'value': 'hello'}]}

        assert not _normalize(obj, None, _ctx(type_map={'label': 'text'}))
        assert obj['fields'][0]['value'] == 'hello'

    def test_checkbox_coerced_and_invalid_rejected(self) -> None:
        """A checkbox value is coerced to bool; an unrecognised one is rejected."""
        obj = {'fields': [{'name': 'flag', 'value': 'yes'}]}
        assert not _normalize(obj, None, _ctx(type_map={'flag': 'checkbox'}))
        assert obj['fields'][0]['value'] is True

        errors = _normalize(
            {'fields': [{'name': 'flag', 'value': 'maybe'}]}, None, _ctx(type_map={'flag': 'checkbox'}))
        assert any("not a valid boolean" in error for error in errors)

    def test_select_known_value_is_not_added(self) -> None:
        """A select value already in the options is accepted without extending the type."""
        options = {'kind': {'a', 'b'}}
        new_options: dict = {}
        obj = {'fields': [{'name': 'kind', 'value': 'a'}]}

        assert not _normalize(
            obj, None, _ctx(type_map={'kind': 'select'}, field_options=options, new_select_options=new_options))
        assert not new_options  # nothing new to persist

    def test_radio_known_value_is_allowed(self) -> None:
        """A radio value that matches an option is accepted."""
        obj = {'fields': [{'name': 'mode', 'value': 'on'}]}

        assert not _normalize(
            obj, None, _ctx(type_map={'mode': 'radio'}, field_options={'mode': {'on', 'off'}}))

    def test_select_unknown_value_of_a_predefined_template_field_is_rejected(self) -> None:
        """An unknown value of a predefined template's select field rejects the object, options untouched."""
        options = {PROTECTED_SELECT_FIELD: {'ipv4', 'ipv6'}}
        new_options: dict = {}
        obj = {'fields': [{'name': PROTECTED_SELECT_FIELD, 'value': 'IPv4'}]}

        errors = _normalize(
            obj, None,
            _ctx(type_map={PROTECTED_SELECT_FIELD: 'select'}, field_options=options,
                 new_select_options=new_options,
                 predefined_select={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}))

        assert any("not an allowed option" in error for error in errors)
        assert any(PREDEFINED_TEMPLATE in error for error in errors)
        assert options[PROTECTED_SELECT_FIELD] == {'ipv4', 'ipv6'}  # the batch's option set is untouched
        assert not new_options                                      # nothing is persisted to the type

    def test_select_known_value_of_a_predefined_template_field_passes(self) -> None:
        """A value the predefined template already offers is imported normally."""
        obj = {'fields': [{'name': PROTECTED_SELECT_FIELD, 'value': 'ipv6'}]}

        assert not _normalize(
            obj, None,
            _ctx(type_map={PROTECTED_SELECT_FIELD: 'select'},
                 field_options={PROTECTED_SELECT_FIELD: {'ipv4', 'ipv6'}},
                 predefined_select={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}))

    def test_select_unknown_value_in_an_mds_row_of_a_predefined_template_is_rejected(self) -> None:
        """The rule also applies inside a multi-data-section row (the predefined MDS template case)."""
        new_options: dict = {}
        obj = {
            'fields': [],
            'multi_data_sections': [{
                'section_id': PREDEFINED_TEMPLATE,
                'highest_id': 1,
                'values': [{'multi_data_id': 1, 'data': [{'name': PROTECTED_SELECT_FIELD, 'value': 'IPv6'}]}],
            }],
        }

        errors = _normalize(
            obj, None,
            _ctx(type_map={PROTECTED_SELECT_FIELD: 'select'},
                 required_mds={PREDEFINED_TEMPLATE: set()},
                 mds_defaults={PREDEFINED_TEMPLATE: {PROTECTED_SELECT_FIELD: 'ipv4'}},
                 field_options={PROTECTED_SELECT_FIELD: {'ipv4', 'ipv6'}},
                 new_select_options=new_options,
                 predefined_select={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}))

        assert any("not an allowed option" in error for error in errors)
        assert not new_options

    def test_unprotected_select_field_is_still_extended(self) -> None:
        """Protecting one field leaves the type's own select fields extendable as before."""
        new_options: dict = {}
        obj = {'fields': [{'name': 'kind', 'value': 'c'}]}

        errors = _normalize(
            obj, None,
            _ctx(type_map={'kind': 'select'}, field_options={'kind': {'a'}}, new_select_options=new_options,
                 predefined_select={PROTECTED_SELECT_FIELD: PREDEFINED_TEMPLATE}))

        assert not errors
        assert new_options == {'kind': ['c']}


class TestApplyNewSelectOptions:
    """apply_new_select_options extends the type's select fields with the imported values."""

    def test_adds_missing_options_only(self) -> None:
        """Only values not already present are appended; fields with no new values are skipped."""
        kind = {'name': 'kind', 'type': 'select', 'options': [{'name': 'a', 'label': 'a'}]}
        other = {'name': 'other', 'type': 'select', 'options': [{'name': 'z', 'label': 'z'}]}
        type_instance = MagicMock()
        type_instance.get_fields.return_value = [kind, other]

        # only 'kind' has new values; 'other' is skipped (no entry in the map)
        apply_new_select_options(type_instance, {'kind': ['a', 'b']})

        assert kind['options'] == [{'name': 'a', 'label': 'a'}, {'name': 'b', 'label': 'b'}]
        assert other['options'] == [{'name': 'z', 'label': 'z'}]  # untouched

    def test_an_unusable_option_list_is_left_alone(self) -> None:
        """A field whose options are not a list at all is skipped rather than crashing the import."""
        broken = {'name': 'kind', 'type': 'select', 'options': 'nonsense'}
        type_instance = SimpleNamespace(get_fields=lambda: [broken])

        apply_new_select_options(type_instance, {'kind': ['b']})

        assert broken['options'] == 'nonsense'

    def test_a_field_without_an_option_list_gets_one(self) -> None:
        """A select that never had options yet still collects the newly seen value."""
        field = {'name': 'kind', 'type': 'select'}
        type_instance = SimpleNamespace(get_fields=lambda: [field])

        apply_new_select_options(type_instance, {'kind': ['b']})

        assert field['options'] == [{'name': 'b', 'label': 'b'}]


class TestBackfillFromType:
    """Non-provided fields are backfilled from the type default (top-level + within provided MDS rows)."""

    def test_backfills_missing_top_level_field_with_default(self) -> None:
        """A top-level type field the object did not provide is added with its default + stamped type."""
        obj = {'fields': [{'name': 'host', 'value': 'h'}]}
        context = _ctx(type_map={'host': 'text', 'note': 'text'}, top_defaults={'host': '', 'note': 'n/a'})

        assert not _normalize(obj, None, context)
        by_name = {field['name']: field for field in obj['fields']}
        assert by_name['note']['value'] == 'n/a'      # backfilled from the default
        assert by_name['note']['type'] == 'text'      # and its type was stamped
        assert by_name['host']['value'] == 'h'         # provided value untouched

    def test_backfills_missing_mds_row_field(self) -> None:
        """A section field absent from a provided MDS row is backfilled from the type default."""
        obj = {'fields': [], 'multi_data_sections': [
            {'section_id': 'nics', 'values': [{'multi_data_id': 1, 'data': [{'name': 'nic', 'value': 'eth0'}]}]},
        ]}
        context = _ctx(type_map={'nic': 'text', 'speed': 'text'},
                       mds_defaults={'nics': {'nic': None, 'speed': '1G'}})

        assert not _normalize(obj, None, context)
        row = {entry['name']: entry['value'] for entry in obj['multi_data_sections'][0]['values'][0]['data']}
        assert row == {'nic': 'eth0', 'speed': '1G'}

    def test_backfilled_required_with_empty_default_is_rejected(self) -> None:
        """A required field not provided and backfilled with an empty default fails the required check."""
        context = _ctx(type_map={'host': 'text'}, required_top={'host'}, top_defaults={'host': ''})

        errors = _normalize({'fields': []}, None, context)

        assert "Missing value for required field(s): ['host']" in errors

    def test_backfilled_required_with_nonempty_default_passes(self) -> None:
        """A required field not provided but with a non-empty type default is satisfied by the backfill."""
        context = _ctx(type_map={'host': 'text'}, required_top={'host'}, top_defaults={'host': 'default-host'})

        assert not _normalize({'fields': []}, None, context)


class TestBackfillFillsEmptyValues:
    """A present but empty value takes the default too - the create-time rule the REST insert shares."""

    @pytest.mark.parametrize('empty', [None, ''], ids=['null', 'empty-string'])
    def test_a_present_empty_value_takes_the_default(self, empty) -> None:
        """Not only an absent field"""
        obj = {'fields': [{'name': 'note', 'value': empty}]}

        assert not _normalize(obj, None, _ctx(type_map={'note': 'text'}, top_defaults={'note': 'n/a'}))
        assert obj['fields'][0]['value'] == 'n/a'

    def test_a_present_empty_row_value_takes_the_default(self) -> None:
        """Inside a carried MDS row as well"""
        obj = {'fields': [], 'multi_data_sections': [
            {'section_id': 'nics', 'values': [{'multi_data_id': 1, 'data': [{'name': 'speed', 'value': ''}]}]},
        ]}

        assert not _normalize(obj, None, _ctx(type_map={'speed': 'text'}, mds_defaults={'nics': {'speed': '1G'}}))
        assert obj['multi_data_sections'][0]['values'][0]['data'][0]['value'] == '1G'

    def test_the_context_holds_only_usable_defaults(self) -> None:
        """A default breaking its own regex is not offered to the fill"""
        type_instance = MagicMock()
        type_instance.get_fields.return_value = [
            {'name': 'code', 'type': 'text', 'regex': '[A-Z]+', 'value': 'abc'},
            {'name': 'owner', 'type': 'ref', 'value': 7},
            {'name': 'note', 'type': 'text', 'value': 'n/a'},
        ]
        type_instance.get_sections.return_value = []

        context = build_import_type_context(type_instance)

        assert context.top_level_field_defaults == {'code': None, 'owner': None, 'note': 'n/a'}


class TestRequiredFieldsRule:
    """A required field left without a value rejects the object (top-level and per MDS row)."""

    def test_missing_top_level_required_value_is_rejected(self) -> None:
        """A required top-level field with an empty value is rejected."""
        obj = {'fields': [{'name': 'host', 'value': ''}]}

        errors = _normalize(obj, None, _ctx(type_map={'host': 'text'}, required_top={'host'}))

        assert "Missing value for required field(s): ['host']" in errors

    def test_absent_top_level_required_field_is_rejected(self) -> None:
        """A required top-level field not present at all is rejected."""
        errors = _normalize({'fields': []}, None, _ctx(required_top={'host'}))

        assert "Missing value for required field(s): ['host']" in errors

    def test_required_value_present_passes(self) -> None:
        """A required field with a value passes; 0 counts as a value."""
        obj = {'fields': [{'name': 'host', 'value': 'h'}, {'name': 'port', 'value': 0}]}
        context = _ctx(type_map={'host': 'text', 'port': 'number'}, required_top={'host', 'port'})

        assert not _normalize(obj, None, context)

    def test_missing_required_mds_value_in_a_row_is_rejected(self) -> None:
        """An empty required field in any MDS row rejects the object."""
        obj = {'fields': [], 'multi_data_sections': [
            {'section_id': 'nics', 'values': [
                {'multi_data_id': 1, 'data': [{'name': 'nic', 'value': 'eth0'}]},
                {'multi_data_id': 2, 'data': [{'name': 'nic', 'value': ''}]},
            ]},
        ]}

        errors = _normalize(obj, None, _ctx(
            type_map={'nic': 'text'}, required_mds={'nics': {'nic'}}, mds_defaults={'nics': {'nic': None}},
        ))

        assert "Missing value for required field(s) ['nic'] in multi-data section 'nics'" in errors

    def test_all_mds_rows_with_values_pass(self) -> None:
        """When every row has the required value the object passes."""
        obj = {'fields': [], 'multi_data_sections': [
            {'section_id': 'nics', 'values': [
                {'multi_data_id': 1, 'data': [{'name': 'nic', 'value': 'eth0'}]},
            ]},
        ]}

        assert not _normalize(
            obj, None,
            _ctx(type_map={'nic': 'text'}, required_mds={'nics': {'nic'}}, mds_defaults={'nics': {'nic': None}}),
        )


class TestMultiDataSectionRule:
    """An object may only carry multi-data sections its Type defines."""

    @staticmethod
    def _object_with_section(section_id: str) -> dict:
        """An object carrying one MDS section with a single row."""
        return {
            'fields': [],
            'multi_data_sections': [
                {'section_id': section_id, 'values': [{'multi_data_id': 1, 'data': []}]},
            ],
        }

    def test_a_known_section_passes(self) -> None:
        """The section is defined on the type, so its rows have somewhere to be rendered."""
        errors = _normalize(
            self._object_with_section('nics'), None, _ctx(mds_defaults={'nics': {}}),
        )

        assert not errors

    def test_an_unknown_section_is_reported(self) -> None:
        """Its rows would be stored and never shown again."""
        errors = _normalize(
            self._object_with_section('ghosts'), None, _ctx(mds_defaults={'nics': {}}),
        )

        assert errors == [SECTION_UNDECLARED.format(section_id='ghosts')]

    def test_a_type_without_any_mds_section_rejects_every_section(self) -> None:
        """Nothing to place the rows in at all."""
        errors = _normalize(self._object_with_section('nics'), None, _ctx())

        assert errors == [SECTION_UNDECLARED.format(section_id='nics')]

    def test_every_unknown_section_is_named_once(self) -> None:
        """In document order; a repeat of one is the repeat, not a second 'unknown'"""
        working_object = {
            'fields': [],
            'multi_data_sections': [
                {'section_id': 'b', 'values': []},
                {'section_id': 'a', 'values': []},
                {'section_id': 'a', 'values': []},
            ],
        }

        errors = _normalize(working_object, None, _ctx())

        assert errors == [
            SECTION_UNDECLARED.format(section_id='b'), SECTION_UNDECLARED.format(section_id='a'),
            SECTION_REPEATED.format(section_id='a'),
        ]

    def test_an_object_without_sections_is_unaffected(self) -> None:
        """The rule only looks at what the object actually carries."""
        assert not _normalize({'fields': []}, None, _ctx())

    def test_the_rule_runs_before_the_backfill(self) -> None:
        """Nothing is completed into a section the type does not know."""
        working_object = self._object_with_section('ghosts')

        _normalize(working_object, None, _ctx(mds_defaults={'nics': {'nic': 'x'}}))

        assert not working_object['multi_data_sections'][0]['values'][0]['data']


class TestRackValueRules:
    """
    The Rack value rules the generic import pipeline cannot express

    A number field accepts 0, -1 and 3.5, and a required-field check treats only None and '' as
    missing - so a Rack imported through the bulk importer would otherwise be storable with a
    nonsensical height or a whitespace-only name. Only the VALUE rules run on this path: presence is
    already covered by the generic required-field check, and running both would report it twice.
    """

    @staticmethod
    def _rack_object(name='rack-1', height=42) -> dict:
        """Builds a generated Rack import object carrying the two governed fields."""
        return {
            'fields': [
                {'name': RackField.NAME.value, 'value': name, 'type': FieldType.TEXT.value},
                {'name': RackField.HEIGHT.value, 'value': height, 'type': FieldType.NUMBER.value},
            ],
        }

    def test_a_valid_rack_passes(self) -> None:
        """A well-formed Rack reports nothing."""
        assert not _normalize(self._rack_object(), SpecialType.RACK, _ctx())

    @pytest.mark.parametrize('height', [0, -1, 3.5])
    def test_an_unusable_height_is_rejected(self, height) -> None:
        """_coerce_number accepts these as numbers; they are still not rack heights."""
        errors = _normalize(self._rack_object(height=height), SpecialType.RACK, _ctx())

        assert len(errors) == 1
        assert 'Height' in errors[0]

    @pytest.mark.parametrize('height', [RackLimits.MAX_HEIGHT + 1, str(RackLimits.MAX_HEIGHT + 1)])
    def test_a_height_above_the_cap_is_rejected(self, height) -> None:
        """An import is held to the same maximum as a REST write - a CSV carries it as a string."""
        errors = _normalize(self._rack_object(height=height), SpecialType.RACK, _ctx())

        assert errors == [RackValidationError.HEIGHT_ABOVE_MAXIMUM.format(
            maximum=RackLimits.MAX_HEIGHT, value=RackLimits.MAX_HEIGHT + 1,
        )]

    def test_the_cap_itself_is_importable(self) -> None:
        """The maximum is a valid height."""
        assert not _normalize(self._rack_object(height=RackLimits.MAX_HEIGHT), SpecialType.RACK, _ctx())

    def test_a_whitespace_only_name_is_rejected(self) -> None:
        """The generic required check treats '   ' as present, so the value rule catches it."""
        errors = _normalize(self._rack_object(name='   '), SpecialType.RACK, _ctx())

        assert errors == ['The Rackname of a Rack can not be blank!']

    def test_an_absent_value_is_not_reported_twice(self) -> None:
        """
        Presence is the generic pipeline's job

        With the field marked required, the generic check reports it; the Rack value rules must stay
        quiet so the user does not see the same problem twice.
        """
        context = _ctx(required_top={RackField.NAME.value, RackField.HEIGHT.value},
                       type_map={RackField.NAME.value: FieldType.TEXT.value,
                                 RackField.HEIGHT.value: FieldType.NUMBER.value})

        errors = _normalize(self._rack_object(name='', height=''), SpecialType.RACK, context)

        assert len(errors) == 1
        assert errors[0].startswith('Missing value for required field(s)')

    def test_the_height_is_canonicalised_to_an_int(self) -> None:
        """A CSV carries the height as a string; it is stored as an int."""
        working_object = self._rack_object(height='42')

        assert not _normalize(working_object, SpecialType.RACK, _ctx())

        height_field = next(
            field for field in working_object['fields'] if field['name'] == RackField.HEIGHT.value
        )
        assert height_field['value'] == 42
        assert isinstance(height_field['value'], int)

    def test_a_non_rack_object_is_unaffected(self) -> None:
        """The rules apply to the Rack special type only."""
        assert not _normalize(self._rack_object(name='  ', height=0), None, _ctx())


class TestFieldValueRulesOnImport:
    """The object write's value rules apply to an imported object too."""

    CODE_REGEX: str = '[A-Z]+'

    def _context(self) -> ImportTypeContext:
        """A context with a patterned text field 'code' and a plain text field 'host'."""
        type_fields: list[dict] = [
            {'name': 'code', 'type': 'text', 'regex': self.CODE_REGEX},
            {'name': 'host', 'type': 'text'},
        ]

        return _ctx(type_map={'code': 'text', 'host': 'text'}, field_value_rules=build_field_value_rules(type_fields))

    def test_a_value_over_the_cap_rejects_the_object(self) -> None:
        """The same cap as on POST /objects/"""
        obj = {'fields': [{'name': 'host', 'value': 'x' * (TEXT_VALUE_MAX_LENGTH + 1)}]}

        assert FieldValueError.TOO_LONG.format(
            field='host', length=TEXT_VALUE_MAX_LENGTH + 1, max_length=TEXT_VALUE_MAX_LENGTH,
        ) in _normalize(obj, None, self._context())

    def test_a_value_breaking_the_pattern_rejects_the_object(self) -> None:
        """A field's regex binds an import as it binds the form"""
        obj = {'fields': [{'name': 'code', 'value': 'abc'}]}

        assert FieldValueError.PATTERN_MISMATCH.format(field='code', regex=self.CODE_REGEX) \
            in _normalize(obj, None, self._context())

    def test_valid_values_pass(self) -> None:
        """Nothing to report"""
        obj = {'fields': [{'name': 'code', 'value': 'ABC'}, {'name': 'host', 'value': 'h'}]}

        assert not _normalize(obj, None, self._context())

    def test_a_context_built_without_rules_checks_nothing(self) -> None:
        """The namedtuple's default: an older caller's context judges no value"""
        context = ImportTypeContext(*([set(), {}, set(), {}, {}, {}, {}, {}, {}]))
        obj = {'fields': [{'name': 'host', 'value': 'x' * (TEXT_VALUE_MAX_LENGTH + 1)}]}

        assert context.field_value_rules == {}
        assert not _normalize(obj, None, context)


class TestPersonSelectorCells:
    """A person selector's imported value is read as ids - judging them is the importer's write check"""

    SELECTORS: dict = {
        'owner': {'type': 'person', 'name': 'owner', 'selectable': ['PERSON'], 'multiple': False},
        'members': {'type': 'person', 'name': 'members', 'selectable': ['PERSON'], 'multiple': True},
    }

    def _ctx(self) -> ImportTypeContext:
        return _ctx(type_map={'owner': 'person', 'members': 'person'}, person_selectors=self.SELECTORS)

    @pytest.mark.parametrize('owner, members, expected_owner, expected_members', [
        ('12', '12, 15', 12, [12, 15]),
        (12, [12, 15], 12, [12, 15]),
        (12.0, '15', 12, [15]),
    ], ids=['cells', 'native-json', 'spreadsheet-number'])
    def test_cells_become_ids(self, owner, members, expected_owner, expected_members) -> None:
        """One id, or ids separated by commas"""
        obj = {'fields': [{'name': 'owner', 'value': owner}, {'name': 'members', 'value': members}]}

        assert not _normalize(obj, None, self._ctx())
        assert [field['value'] for field in obj['fields']] == [expected_owner, expected_members]

    @pytest.mark.parametrize('name, value', [('owner', '12,15'), ('owner', 'ada'), ('members', '12,x')],
                             ids=['several-in-one', 'text', 'text-item'])
    def test_an_unreadable_cell_is_refused(self, name, value) -> None:
        """Named with the field"""
        errors = _normalize({'fields': [{'name': name, 'value': value}]}, None, self._ctx())

        assert any(error.startswith(f"Field '{name}':") and 'no object id' in error for error in errors)

    def test_the_context_names_the_selectors(self) -> None:
        """Built from the type"""
        type_instance = MagicMock()
        type_instance.get_fields.return_value = list(self.SELECTORS.values())
        type_instance.get_sections.return_value = []

        assert build_import_type_context(type_instance).person_selectors == self.SELECTORS


class TestTheImportersSwitches:
    """check_required and deferred_defaults - the importer judges required fields and fills classed defaults later"""

    def test_without_the_required_check_a_missing_value_is_no_error(self) -> None:
        """The importer judges it on the final state, after the write check and the Field Rules"""
        context = _ctx(type_map={'host': 'text'}, required_top={'host'})

        assert normalize_and_validate_object({'fields': []}, None, IMPORTER_ID, context, check_required=False) == []
        assert normalize_and_validate_object({'fields': []}, None, IMPORTER_ID, context)

    def test_a_deferred_default_is_not_filled(self) -> None:
        """The entry is there, empty - the server fills it past the check; the other default is filled"""
        obj: dict = {'fields': []}
        context = _ctx(type_map={'host': 'text', 'iso': 'text'}, top_defaults={'host': 'h', 'iso': 'yes'})

        normalize_and_validate_object(obj, None, IMPORTER_ID, context, deferred_defaults={'iso'})

        assert {entry['name']: entry['value'] for entry in obj['fields']} == {'host': 'h', 'iso': None}

    def test_a_deferred_default_in_a_multi_data_row_is_not_filled_either(self) -> None:
        """Rows are completed the same way"""
        obj: dict = {'fields': [], 'multi_data_sections': [{'section_id': 's1', 'values': [
            {'multi_data_id': 1, 'data': []}]}]}
        context = _ctx(type_map={'nic': 'text', 'iso': 'text'}, mds_defaults={'s1': {'nic': 'n', 'iso': 'yes'}})

        normalize_and_validate_object(obj, None, IMPORTER_ID, context, deferred_defaults={'iso'})

        row = obj['multi_data_sections'][0]['values'][0]['data']
        assert {entry['name']: entry['value'] for entry in row} == {'nic': 'n', 'iso': None}
