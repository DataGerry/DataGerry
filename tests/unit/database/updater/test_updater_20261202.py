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
Unit tests for cmdb.database.updater.versions.updater_20261202

The frozen literals match the code; the pure renames - a name list, the Type's fields and render_meta, a report's
condition tree and stored query - replace exactly the old name; the reasons a Type is left as it is; a Field Rule
naming the field only when it applies to the Type; a failure is the UpdaterException carrying the error
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261202 as module
from cmdb.database.updater.versions.updater_20261202 import (
    Update20261202,
    location_field_name,
    renamed,
    renamed_conditions,
    renamed_report,
    renamed_report_query,
    renamed_type,
    rule_names_field,
)
from cmdb.errors.updater import UpdaterException
from cmdb.models.access_model import ALL_TYPES, FieldRuleKey
from cmdb.models.access_model.cmdb_field_rule import CmdbFieldRule
from cmdb.models.object_model import CmdbObject
from cmdb.models.reports_model.cmdb_report import CmdbReport
from cmdb.models.reports_model.report_constants import ReportConditionKey, ReportKey, ReportQueryKey
from cmdb.models.type_model import CmdbType, TypeSchemaKey
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.type_constants import DG_LOCATION_FIELD_NAME, LEGACY_EXTERNALS_KEY
from cmdb.framework.field_rules.field_rule_constants import TriggerKey
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261202
OLD: str = 'client-location'
TYPE_ID: int = 7
OTHER_TYPE_ID: int = 8


def _type(*fields: dict[str, Any]) -> dict[str, Any]:
    """A stored Type with the given fields, all in one section, summary and external link naming them."""
    names: list[str] = [field['name'] for field in fields]

    return {
        'public_id': TYPE_ID,
        'fields': list(fields),
        'render_meta': {
            'icon': 'fa-cube',
            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': names}],
            'summary': {'fields': names},
            'externals': [{'name': 'map', 'href': 'https://map/{}', 'label': 'Map', 'fields': names}],
        },
    }


def _location(name: str = OLD) -> dict[str, Any]:
    """A location field definition."""
    return {'type': 'location', 'name': name, 'label': 'Raum:'}


def _text(name: str) -> dict[str, Any]:
    """A text field definition."""
    return {'type': 'text', 'name': name, 'label': name}

# ------------------------------------------------- frozen literals -------------------------------------------------- #


def test_the_frozen_literals_match_the_code() -> None:
    """The collections, keys and kinds the code names today"""
    assert (module.TYPES, module.OBJECTS, module.REPORTS, module.FIELD_RULES) == (
        CmdbType.COLLECTION, CmdbObject.COLLECTION, CmdbReport.COLLECTION, CmdbFieldRule.COLLECTION)
    assert module.RESERVED_NAME == DG_LOCATION_FIELD_NAME
    assert module.LOCATION_KIND == FieldType.LOCATION.value
    assert module.EXTERNALS == (TypeSchemaKey.EXTERNALS.value, LEGACY_EXTERNALS_KEY)
    assert (module.SELECTED_FIELDS, module.CONDITIONS, module.REPORT_QUERY) == (
        ReportKey.SELECTED_FIELDS.value, ReportKey.CONDITIONS.value, ReportKey.REPORT_QUERY.value)
    assert (module.RULES, module.CONDITION_FIELD, module.QUERY_DATA) == (
        ReportConditionKey.RULES.value, ReportConditionKey.FIELD.value, ReportQueryKey.DATA.value)
    assert (module.RULE_TYPES, module.ALL_TYPES, module.CHANGED) == (
        FieldRuleKey.TYPES.value, ALL_TYPES, TriggerKey.CHANGED.value)
    assert module.TRIGGERS == (FieldRuleKey.WHEN.value, FieldRuleKey.UNLESS.value)

# ------------------------------------------------------ renames ----------------------------------------------------- #


def test_a_name_list_has_only_the_old_name_replaced() -> None:
    """Order kept, other names untouched; no list stays as it was"""
    assert renamed(['host', OLD, 'room'], OLD) == ['host', DG_LOCATION_FIELD_NAME, 'room']
    assert renamed(None, OLD) is None


def test_the_type_is_renamed_in_its_field_sections_summary_and_links() -> None:
    """Every place the Type names the field - the other field and the rest of render_meta untouched"""
    result = renamed_type(_type(_text('host'), _location()), OLD)
    expected: list[str] = ['host', DG_LOCATION_FIELD_NAME]

    assert result['fields'] == [_text('host'), _location(DG_LOCATION_FIELD_NAME)]
    assert result['render_meta']['sections'][0]['fields'] == expected
    assert result['render_meta']['summary'] == {'fields': expected}
    assert result['render_meta']['externals'][0]['fields'] == expected
    assert result['render_meta']['icon'] == 'fa-cube'


def test_the_legacy_external_key_is_renamed_too() -> None:
    """An older Type spells the link list 'external'"""
    stored = _type(_location())
    stored['render_meta']['external'] = stored['render_meta'].pop('externals')

    assert renamed_type(stored, OLD)['render_meta']['external'][0]['fields'] == [DG_LOCATION_FIELD_NAME]


def test_the_stored_type_is_not_mutated() -> None:
    """The rename builds new values - the read document stays as read"""
    stored = _type(_location())

    renamed_type(stored, OLD)

    assert stored == _type(_location())


def test_a_condition_tree_is_renamed_at_every_depth() -> None:
    """Nested groups too; another field's rule and the compared values untouched"""
    tree = {'condition': 'and', 'rules': [
        {'field': OLD, 'operator': '=', 'value': OLD},
        {'condition': 'or', 'rules': [{'field': OLD, 'operator': '!=', 'value': 3},
                                      {'field': 'host', 'operator': '=', 'value': 'pc'}]},
    ]}

    result = renamed_conditions(tree, OLD)

    assert result['rules'][0] == {'field': DG_LOCATION_FIELD_NAME, 'operator': '=', 'value': OLD}
    assert result['rules'][1]['rules'] == [{'field': DG_LOCATION_FIELD_NAME, 'operator': '!=', 'value': 3},
                                           {'field': 'host', 'operator': '=', 'value': 'pc'}]
    assert renamed_conditions(None, OLD) is None


def test_the_stored_query_renames_the_name_match_only() -> None:
    """The `'name': '<old>'` fragment - a compared value equal to the old name stays"""
    query = {'data': f"{{'fields': {{'$elemMatch': {{'name': '{OLD}', 'value': '{OLD}'}}}}}}"}

    assert renamed_report_query(query, OLD) == {
        'data': f"{{'fields': {{'$elemMatch': {{'name': '{DG_LOCATION_FIELD_NAME}', 'value': '{OLD}'}}}}}}"}


@pytest.mark.parametrize('query', [None, {}, {'data': 3}], ids=repr)
def test_a_query_of_another_shape_is_left_alone(query: Any) -> None:
    """Nothing to rename in it"""
    assert renamed_report_query(query, OLD) == query


def test_a_report_changes_only_what_names_the_field() -> None:
    """A report without a stored query does not get one; one not naming the field changes nothing"""
    report = {'selected_fields': ['host', OLD], 'conditions': {'condition': 'and', 'rules': []}}

    assert renamed_report(report, OLD) == {'selected_fields': ['host', DG_LOCATION_FIELD_NAME]}
    assert not renamed_report({'selected_fields': ['host']}, OLD)

# ------------------------------------------------- when to leave a Type --------------------------------------------- #


def test_the_one_location_field_is_found() -> None:
    """Its old name, no reason"""
    assert location_field_name(_type(_text('host'), _location())) == (OLD, None)


@pytest.mark.parametrize('fields, reason', [
    ([_location('a'), _location('b')], module.SKIP_SEVERAL_LOCATIONS),
    ([_location(), _text(DG_LOCATION_FIELD_NAME)], module.SKIP_RESERVED_TAKEN),
    ([_location(), _text(OLD)], module.SKIP_NAME_SHARED),
    ([{'type': 'location', 'label': 'x'}], module.SKIP_NO_NAME),
], ids=['two location fields', 'reserved name taken', 'name shared', 'no name'])
def test_a_type_the_rename_would_have_to_guess_on_is_left(fields: list[dict[str, Any]], reason: str) -> None:
    """No name, the reason"""
    assert location_field_name({'fields': fields}) == (None, reason)


def test_a_non_location_field_named_like_the_old_one_elsewhere_is_no_reason() -> None:
    """Only a field on the same Type sharing the name is"""
    assert location_field_name(_type(_text('client-location-old'), _location()))[0] == OLD


@pytest.mark.parametrize('types, expected', [
    (ALL_TYPES, True), ([TYPE_ID], True), ([OTHER_TYPE_ID], False),
], ids=['every type', 'this type', 'another type'])
def test_a_rule_names_the_field_only_where_it_applies(types: Any, expected: bool) -> None:
    """A trigger naming the old name on a rule of another Type is about another field"""
    rule = {'types': types, 'when': {'changed': [OLD]}, 'set': {'note': 'x'}}

    assert rule_names_field(rule, TYPE_ID, OLD) is expected


def test_the_exception_trigger_counts_too() -> None:
    """`unless` names fields as much as `when` does"""
    assert rule_names_field({'types': ALL_TYPES, 'when': {'changed_any': {'flag': 'audit_relevant'}},
                             'unless': {'changed': [OLD]}}, TYPE_ID, OLD)


def test_a_rule_not_naming_the_field_is_no_reason() -> None:
    """Other fields, a flag trigger"""
    assert not rule_names_field({'types': ALL_TYPES, 'when': {'changed': ['host']}}, TYPE_ID, OLD)

# ------------------------------------------------------- the run ---------------------------------------------------- #


def _update(stored_types: list[dict[str, Any]]) -> tuple[Update20261202, MagicMock]:
    """An update on stood-in collections answering the stored Types, no object rows, no rules and no reports"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.find.side_effect = lambda criteria, *_args, **_kwargs: (
        list(stored_types) if criteria == module.MISNAMED_LOCATION else [])
    collection.find_one.return_value = None
    update = Update20261202(dbm, 'db')
    update.increase_updater_version = MagicMock()

    return update, collection


def test_a_database_without_such_a_type_is_only_stamped() -> None:
    """No write"""
    update, collection = _update([])

    update.start_update()

    collection.update_one.assert_not_called()
    collection.update_many.assert_not_called()
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_misnamed_type_is_renamed_on_objects_then_type() -> None:
    """The objects' location rows by array filter, then the Type's two keys"""
    stored = _type(_location())
    update, collection = _update([stored])

    update.start_update()

    collection.update_many.assert_called_once_with(
        {'type_id': TYPE_ID, 'fields.name': OLD}, {'$set': {'fields.$[row].name': DG_LOCATION_FIELD_NAME}},
        array_filters=[{'row.name': OLD}])
    collection.update_one.assert_called_once_with({'public_id': TYPE_ID}, {'$set': renamed_type(stored, OLD)})
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_type_with_an_object_holding_both_names_is_left(caplog: pytest.LogCaptureFixture) -> None:
    """An object storing both names - nothing written, a warning naming the Type, still stamped"""
    update, collection = _update([_type(_location())])
    collection.find_one.return_value = {'_id': 1}

    update.start_update()

    collection.find_one.assert_called_once_with(
        {'type_id': TYPE_ID, 'fields.name': {'$all': [OLD, DG_LOCATION_FIELD_NAME]}}, {'_id': 1})

    collection.update_many.assert_not_called()
    collection.update_one.assert_not_called()
    assert f'Type ID:{TYPE_ID}' in caplog.text and module.SKIP_OBJECT_ROWS in caplog.text
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_the_error() -> None:
    """The exception itself, not its text; no stamp"""
    update, collection = _update([_type(_location())])
    failure = RuntimeError('down')
    collection.update_many.side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
