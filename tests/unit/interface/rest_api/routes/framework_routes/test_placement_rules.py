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
Unit tests for the Field Rules of a placement change (``cmdb_locations.placement_rules``)

DB-free: the active rules are given in memory, the Type is a stand-in answering its field definitions, the
ObjectsManager a MagicMock. Pinned: the placed copy (every location field takes the parent, the stored document left
as it was); no rule runs on a placement that changes nothing; a plan only when a rule changed something, carrying the
placement and the rule's value; a 400 on an invalid value; the write after the placement - fields, version and stamp
in one compare-and-swap on the version planned from, the edit handed to the change log with the given comment; a
missed write hands nothing over
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.models.access_model import AccessControlPermission
from cmdb.models.object_model import CmdbObjectFieldKey, CmdbObjectKey
from cmdb.models.object_model.cmdb_object import CmdbObject
from cmdb.framework.field_rules import rule_reads
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_helper import PlacementTarget
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_helper import placed_document
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.placement_rules import (
    plan_placement_rules,
    plan_target_placement_rules,
    write_placement_rules,
)
# -------------------------------------------------------------------------------------------------------------------- #

MODULE: str = 'cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.placement_rules'
OBJECT_ID: int = 41
TYPE_ID: int = 9
EDITOR_ID: int = 6
STORED_PARENT: int = 3
NEW_PARENT: int = 4
START_VERSION: str = '1.0.0'
# Both of the object's fields change (the placement and the rule's value): the version rule's major bump
BUMPED_VERSION: str = '2.0.0'
LOCATION_FIELD: str = 'dg_location'
NOTE_FIELD: str = 'note'
RULE_VALUE: str = 'moved'
RULE_NAME: str = 'mark-moved'
COMMENT: str = 'Moved in the location tree'
TYPE_FIELDS: list[dict[str, Any]] = [
    {'type': 'text', 'name': NOTE_FIELD, 'label': 'Note'},
    {'type': 'location', 'name': LOCATION_FIELD, 'label': 'Location'},
]


def _field(name: str, value: Any, kind: str) -> dict[str, Any]:
    """One stored field entry"""
    return {CmdbObjectFieldKey.NAME.value: name, CmdbObjectFieldKey.VALUE.value: value,
            CmdbObjectFieldKey.TYPE.value: kind}


def _stored(parent: Any = STORED_PARENT) -> dict[str, Any]:
    """The stored object: a note and a location field"""
    return {CmdbObjectKey.PUBLIC_ID.value: OBJECT_ID, CmdbObjectKey.TYPE_ID.value: TYPE_ID,
            CmdbObjectKey.AUTHOR_ID.value: 1, CmdbObjectKey.VERSION.value: START_VERSION,
            CmdbObjectKey.FIELDS.value: [_field(NOTE_FIELD, 'old', 'text'),
                                         _field(LOCATION_FIELD, parent, 'location')]}


def _type(fields: list[dict[str, Any]] | None = None) -> MagicMock:
    """A Type stand-in"""
    object_type = MagicMock(name='object_type', public_id=TYPE_ID)
    object_type.get_fields.return_value = TYPE_FIELDS if fields is None else fields
    object_type.get_all_mds_fields.return_value = []

    return object_type


def _user() -> MagicMock:
    """The placing user"""
    return MagicMock(public_id=EDITOR_ID)


@pytest.fixture(name='rule_on_the_location')
def fixture_rule_on_the_location(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """One active rule: the location changing sets the note"""
    rule: dict[str, Any] = {'public_id': 1, 'name': RULE_NAME, 'active': True, 'types': [TYPE_ID],
                            'when': {'changed': [LOCATION_FIELD]}, 'unless': None, 'set': {NOTE_FIELD: RULE_VALUE}}
    monkeypatch.setattr(rule_reads, 'load_active_rules', lambda _user: [rule])

    return rule


@pytest.fixture(name='no_rule')
def fixture_no_rule(monkeypatch: pytest.MonkeyPatch) -> None:
    """No rule is stored"""
    monkeypatch.setattr(rule_reads, 'load_active_rules', lambda _user: [])


class TestPlacedDocument:
    """The object as a placement leaves it"""

    @pytest.mark.parametrize('parent', [NEW_PARENT, None], ids=['a-parent', 'cleared'])
    def test_the_location_field_takes_the_parent(self, parent: Any) -> None:
        """Only the location-kind entry; the note as it was"""
        placed = placed_document(_stored(), parent)

        assert placed[CmdbObjectKey.FIELDS.value] == [_field(NOTE_FIELD, 'old', 'text'),
                                                      _field(LOCATION_FIELD, parent, 'location')]

    def test_the_stored_document_and_its_entries_are_left_as_they_were(self) -> None:
        """A later write into the copy reaches no stored entry"""
        stored = _stored()

        placed = placed_document(stored, NEW_PARENT)
        placed[CmdbObjectKey.FIELDS.value][0][CmdbObjectFieldKey.VALUE.value] = 'written'

        assert stored == _stored()

    def test_the_other_keys_are_kept(self) -> None:
        """Type, version, author ride along"""
        placed = placed_document(_stored(), NEW_PARENT)

        assert {key: value for key, value in placed.items() if key != CmdbObjectKey.FIELDS.value} == {
            key: value for key, value in _stored().items() if key != CmdbObjectKey.FIELDS.value}

    def test_a_drifted_entry_is_forwarded(self) -> None:
        """Not a dict: left as it is"""
        stored = {**_stored(), CmdbObjectKey.FIELDS.value: ['drifted']}

        assert placed_document(stored, NEW_PARENT)[CmdbObjectKey.FIELDS.value] == ['drifted']

    def test_an_object_without_fields_gets_an_empty_list(self) -> None:
        """Nothing to place"""
        assert placed_document({CmdbObjectKey.PUBLIC_ID.value: OBJECT_ID}, NEW_PARENT)[
            CmdbObjectKey.FIELDS.value] == []


class TestPlanPlacementRules:
    """Planned before any write"""

    def test_a_triggered_rule_plans_the_placement_with_its_value(self, rule_on_the_location: Any) -> None:
        """The plan writes the new parent and the note; it records the rule; the version is bumped"""
        del rule_on_the_location

        plan = plan_placement_rules(_user(), _stored(), _type(), NEW_PARENT)

        assert plan.rule_fields == [_field(NOTE_FIELD, RULE_VALUE, 'text'),
                                    _field(LOCATION_FIELD, NEW_PARENT, 'location')]
        assert [(change['rule_name'], change['field']) for change in plan.rule_changes] == [(RULE_NAME, NOTE_FIELD)]
        assert (plan.before.version, plan.version) == (START_VERSION, BUMPED_VERSION)

    def test_the_stored_document_is_not_changed(self, rule_on_the_location: Any) -> None:
        """The plan works on its copy"""
        del rule_on_the_location
        stored = _stored()

        plan_placement_rules(_user(), stored, _type(), NEW_PARENT)

        assert stored == _stored()

    def test_no_rule_change_plans_nothing(self, no_rule: None) -> None:
        """The placement stays the plain field write"""
        del no_rule

        assert plan_placement_rules(_user(), _stored(), _type(), NEW_PARENT) is None

    def test_a_placement_that_changes_nothing_runs_no_rule(self) -> None:
        """The same parent again: the rules are not even read"""
        with patch(f'{MODULE}.apply_field_rules_or_refuse') as rules:
            assert plan_placement_rules(_user(), _stored(), _type(), STORED_PARENT) is None

        rules.assert_not_called()

    def test_an_object_without_a_location_field_runs_no_rule(self) -> None:
        """Nothing the placement writes on it"""
        stored = {**_stored(), CmdbObjectKey.FIELDS.value: [_field(NOTE_FIELD, 'old', 'text')]}

        with patch(f'{MODULE}.apply_field_rules_or_refuse') as rules:
            assert plan_placement_rules(_user(), stored, _type(), NEW_PARENT) is None

        rules.assert_not_called()

    def test_an_invalid_value_is_a_400_naming_the_rule(self, rule_on_the_location: Any) -> None:
        """The note's pattern refuses the rule's value"""
        del rule_on_the_location
        fields: list[dict[str, Any]] = [{**TYPE_FIELDS[0], 'regex': '^[0-9]+$'}, TYPE_FIELDS[1]]

        with pytest.raises(HTTPException) as refused:
            plan_placement_rules(_user(), _stored(), _type(fields), NEW_PARENT)

        assert refused.value.code == HTTPStatus.BAD_REQUEST
        assert f"'{RULE_NAME}'" in refused.value.description

    def test_the_rules_see_the_stored_and_the_placed_state(self) -> None:
        """The user, the stored object, the placed copy and the Type"""
        user, object_type, stored = _user(), _type(), _stored()

        with patch(f'{MODULE}.apply_field_rules_or_refuse', return_value=[]) as rules:
            plan_placement_rules(user, stored, object_type, NEW_PARENT)

        assert rules.call_args.args == (user, stored, placed_document(stored, NEW_PARENT), object_type)


class TestPlanTargetPlacementRules:
    """The validated target, serialised"""

    def test_the_target_s_object_and_type_are_planned(self) -> None:
        """The object as its document; the Type and parent passed on"""
        target = PlacementTarget(CmdbObject.from_data(_stored()), _type())
        user = _user()

        with patch(f'{MODULE}.plan_placement_rules') as plan:
            answered = plan_target_placement_rules(user, target, NEW_PARENT)

        called_user, document, object_type, parent = plan.call_args.args
        assert (called_user, object_type, parent) == (user, target.object_type, NEW_PARENT)
        assert document[CmdbObjectKey.PUBLIC_ID.value] == OBJECT_ID
        assert document[CmdbObjectKey.FIELDS.value] == _stored()[CmdbObjectKey.FIELDS.value]
        assert answered is plan.return_value


class TestWritePlacementRules:
    """Written after the placement"""

    @staticmethod
    def _plan(rule_on_the_location: Any) -> Any:
        """The plan of a triggered rule"""
        del rule_on_the_location

        return plan_placement_rules(_user(), _stored(), _type(), NEW_PARENT)

    def test_no_plan_writes_nothing(self) -> None:
        """Nothing for the rules to write"""
        objects_manager = MagicMock()

        assert write_placement_rules(objects_manager, _user(), OBJECT_ID, None, _type(), COMMENT) is False
        objects_manager.update_object.assert_not_called()

    def test_the_fields_version_and_stamp_are_one_guarded_partial_write(self, rule_on_the_location: Any) -> None:
        """On the version planned from, the Type the guard judges, as the user"""
        plan = self._plan(rule_on_the_location)
        objects_manager, user, object_type = MagicMock(), _user(), _type()
        objects_manager.update_object.return_value = True

        with patch(f'{MODULE}.hand_over_object_writes'):
            assert write_placement_rules(objects_manager, user, OBJECT_ID, plan, object_type, COMMENT) is True

        call = objects_manager.update_object.call_args
        written: dict[str, Any] = call.args[1]
        assert call.args[0] == OBJECT_ID
        assert (written[CmdbObjectKey.FIELDS.value], written[CmdbObjectKey.VERSION.value],
                written[CmdbObjectKey.EDITOR_ID.value]) == (plan.rule_fields, BUMPED_VERSION, EDITOR_ID)
        assert CmdbObjectKey.LAST_EDIT_TIME.value in written
        assert (call.args[2], call.args[3]) == (user, AccessControlPermission.UPDATE)
        assert call.kwargs == {'partial': True, 'object_type': object_type,
                               'expected': {CmdbObjectKey.VERSION.value: START_VERSION},
                               'stored_type_id': TYPE_ID}

    def test_a_landed_write_hands_the_edit_to_the_change_log(self, rule_on_the_location: Any) -> None:
        """The plan, by the object's id, to the emitter built with the user and the comment"""
        plan = self._plan(rule_on_the_location)
        objects_manager, user = MagicMock(), _user()
        objects_manager.update_object.return_value = True

        with patch(f'{MODULE}.build_object_write_emitter') as emitter, \
             patch(f'{MODULE}.hand_over_object_writes') as hand_over:
            write_placement_rules(objects_manager, user, OBJECT_ID, plan, _type(), COMMENT)

        emitter.assert_called_once_with(user, COMMENT)
        hand_over.assert_called_once_with(objects_manager, {OBJECT_ID: plan}, emitter.return_value)

    def test_a_missed_write_hands_nothing_over(self, rule_on_the_location: Any,
                                               caplog: pytest.LogCaptureFixture) -> None:
        """A concurrent edit kept its values: logged, nothing recorded"""
        plan = self._plan(rule_on_the_location)
        objects_manager = MagicMock()
        objects_manager.update_object.return_value = False

        with patch(f'{MODULE}.hand_over_object_writes') as hand_over:
            assert write_placement_rules(objects_manager, _user(), OBJECT_ID, plan, _type(), COMMENT) is False

        hand_over.assert_not_called()
        assert f'Object ID:{OBJECT_ID}' in caplog.text
