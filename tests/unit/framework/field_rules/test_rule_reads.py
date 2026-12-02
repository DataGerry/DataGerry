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
Unit tests for the write-side entry of the Field Rules: ``apply_field_rules_or_refuse`` and ``detach_field_entries``

DB-free: the active rules are given in memory (``load_active_rules`` replaced), the Type is a stand-in answering its
field definitions. Pinned: the rule value lands in the state and is answered as a change; an untriggered rule changes
nothing; an invalid value is a 400 naming the rule and nothing is answered; and - what the IPAM and placement writes
need, whose state shares the stored entries - the stored document is never changed through the state. The writer's
person (``user_person_id``) is read once per request and user
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from flask import Flask
from werkzeug.exceptions import HTTPException

from cmdb.models.object_model import CmdbObjectFieldKey, CmdbObjectKey
from cmdb.framework.field_rules import rule_reads
from cmdb.framework.field_rules.rule_reads import apply_field_rules_or_refuse, detach_field_entries
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 7
OTHER_TYPE_ID: int = 8
RULE_ID: int = 31
RULE_NAME: str = 'mark-moved'
TRIGGER: str = 'place'
TARGET: str = 'note'
RULE_VALUE: str = 'moved'
TYPE_FIELDS: list[dict[str, Any]] = [
    {'type': 'text', 'name': TRIGGER, 'label': 'Place'},
    {'type': 'text', 'name': TARGET, 'label': 'Note'},
]


def _rule(value: str = RULE_VALUE, types: Any = None) -> dict[str, Any]:
    """An active rule writing ``value`` into the note when the place changes"""
    return {'public_id': RULE_ID, 'name': RULE_NAME, 'active': True, 'types': types or [TYPE_ID],
            'when': {'changed': [TRIGGER]}, 'unless': None, 'set': {TARGET: value}}


def _field(name: str, value: Any) -> dict[str, Any]:
    """One stored field entry"""
    return {CmdbObjectFieldKey.NAME.value: name, CmdbObjectFieldKey.VALUE.value: value,
            CmdbObjectFieldKey.TYPE.value: 'text'}


def _stored() -> dict[str, Any]:
    """The stored object"""
    return {CmdbObjectKey.PUBLIC_ID.value: 1, CmdbObjectKey.TYPE_ID.value: TYPE_ID,
            CmdbObjectKey.FIELDS.value: [_field(TRIGGER, 'a'), _field(TARGET, 'old')]}


def _shallow_edit(stored: dict[str, Any], place: str) -> dict[str, Any]:
    """The edited state as the IPAM / placement writes build it: a new list, the untouched entries SHARED"""
    entries: list[dict[str, Any]] = stored[CmdbObjectKey.FIELDS.value]

    return {**stored, CmdbObjectKey.FIELDS.value: [{**entries[0], CmdbObjectFieldKey.VALUE.value: place}, entries[1]]}


def _value(state: dict[str, Any], name: str) -> Any:
    """One field's value in a state"""
    return next(entry[CmdbObjectFieldKey.VALUE.value] for entry in state[CmdbObjectKey.FIELDS.value]
                if entry[CmdbObjectFieldKey.NAME.value] == name)


def _type(fields: list[dict[str, Any]] | None = None) -> MagicMock:
    """A Type stand-in answering its field definitions and no multi-data section field"""
    object_type = MagicMock(name='object_type')
    object_type.get_fields.return_value = TYPE_FIELDS if fields is None else fields
    object_type.get_all_mds_fields.return_value = []

    return object_type


@pytest.fixture(name='rules')
def fixture_rules(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The active rules - filled by each test"""
    active: list[dict[str, Any]] = []
    monkeypatch.setattr(rule_reads, 'load_active_rules', lambda _user: active)

    return active


class TestDetachFieldEntries:
    """The state gets its own list and entries"""

    def test_every_entry_is_a_copy_with_the_same_content(self) -> None:
        """Equal, but none of them the stored one"""
        stored = _stored()
        state = dict(stored)

        detach_field_entries(state)

        assert state[CmdbObjectKey.FIELDS.value] == stored[CmdbObjectKey.FIELDS.value]
        assert state[CmdbObjectKey.FIELDS.value] is not stored[CmdbObjectKey.FIELDS.value]
        assert all(copied is not original for copied, original in
                   zip(state[CmdbObjectKey.FIELDS.value], stored[CmdbObjectKey.FIELDS.value]))

    @pytest.mark.parametrize('fields', [None, 'drifted', 3], ids=['null', 'a-string', 'a-number'])
    def test_a_state_without_a_list_is_left_as_it_is(self, fields: Any) -> None:
        """Nothing to copy - the validation answers a drifted shape, not this"""
        state: dict[str, Any] = {CmdbObjectKey.FIELDS.value: fields}

        detach_field_entries(state)

        assert state == {CmdbObjectKey.FIELDS.value: fields}

    def test_a_state_without_the_key_gets_none(self) -> None:
        """No key is added"""
        state: dict[str, Any] = {}

        detach_field_entries(state)

        assert not state

    def test_a_non_dict_entry_is_forwarded(self) -> None:
        """A drifted entry stays where it was, as it was"""
        state: dict[str, Any] = {CmdbObjectKey.FIELDS.value: ['drifted', _field(TARGET, 'x')]}

        detach_field_entries(state)

        assert state[CmdbObjectKey.FIELDS.value] == ['drifted', _field(TARGET, 'x')]


class TestApplyFieldRulesOrRefuse:
    """A triggered rule writes its value; an invalid one refuses the write"""

    def test_a_triggered_rule_writes_its_value_and_answers_the_change(self, rules: list[dict[str, Any]]) -> None:
        """The note takes the rule's value; the change names the rule, the field and both values"""
        rules.append(_rule())
        stored = _stored()
        state = _shallow_edit(stored, 'b')

        changes = apply_field_rules_or_refuse(MagicMock(), stored, state, _type())

        assert _value(state, TARGET) == RULE_VALUE
        assert changes == [{'rule_id': RULE_ID, 'rule_name': RULE_NAME, 'field': TARGET, 'before': 'old',
                            'after': RULE_VALUE}]

    def test_the_stored_document_is_not_changed_through_a_shared_entry(self, rules: list[dict[str, Any]]) -> None:
        """The state shares the note entry with the stored document; the rule's value reaches only the state"""
        rules.append(_rule())
        stored = _stored()
        state = _shallow_edit(stored, 'b')

        apply_field_rules_or_refuse(MagicMock(), stored, state, _type())

        assert _value(stored, TARGET) == 'old'

    def test_an_untriggered_rule_changes_nothing(self, rules: list[dict[str, Any]]) -> None:
        """The place is unchanged: no change, the note as it was"""
        rules.append(_rule())
        stored = _stored()
        state = _shallow_edit(stored, 'a')

        assert apply_field_rules_or_refuse(MagicMock(), stored, state, _type()) == []
        assert _value(state, TARGET) == 'old'

    def test_a_rule_of_another_type_changes_nothing(self, rules: list[dict[str, Any]]) -> None:
        """Only the rules covering the object's Type run"""
        rules.append(_rule(types=[OTHER_TYPE_ID]))
        stored = _stored()

        assert apply_field_rules_or_refuse(MagicMock(), stored, _shallow_edit(stored, 'b'), _type()) == []

    def test_an_invalid_value_is_a_400_naming_the_rule(self, rules: list[dict[str, Any]]) -> None:
        """The note's pattern refuses the rule's value"""
        rules.append(_rule(value='lower'))
        fields: list[dict[str, Any]] = [TYPE_FIELDS[0], {**TYPE_FIELDS[1], 'regex': '^[0-9]+$'}]
        stored = _stored()

        with pytest.raises(HTTPException) as refused:
            apply_field_rules_or_refuse(MagicMock(), stored, _shallow_edit(stored, 'b'), _type(fields))

        assert refused.value.code == HTTPStatus.BAD_REQUEST
        assert f"'{RULE_NAME}'" in refused.value.description

    def test_a_create_runs_without_a_stored_object(self, rules: list[dict[str, Any]]) -> None:
        """No before: the place counts as changed"""
        rules.append(_rule())
        state = _stored()

        assert [change['field'] for change in apply_field_rules_or_refuse(MagicMock(), None, state, _type())] == [
            TARGET]


class TestUserPersonId:
    """``${user.person}``: the writer's linked person, read once per request and user"""

    WRITER: Any = MagicMock(public_id=41)

    @pytest.fixture(name='resolver')
    def fixture_resolver(self, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
        """The resolver stood in; the tenant and the managers answer without a database"""
        resolver = MagicMock()
        resolver.return_value.resolve.return_value = MagicMock(person_ids=(50,))
        monkeypatch.setattr(rule_reads, 'ScopeResolver', resolver)
        monkeypatch.setattr(rule_reads.ManagerProvider, 'tenant_database', lambda _user: 'tenant')
        monkeypatch.setattr(rule_reads.ManagerProvider, 'get_manager', lambda *_args: MagicMock())

        return resolver

    def test_read_once_per_request_and_user(self, resolver: MagicMock) -> None:
        """A bulk write or an import asks per object; the person is read once"""
        with Flask(__name__).test_request_context('/'):
            assert [rule_reads.user_person_id(self.WRITER) for _ in range(3)] == [50, 50, 50]

        assert resolver.return_value.resolve.call_count == 1

    def test_another_user_is_read_on_its_own(self, resolver: MagicMock) -> None:
        """Keyed by the user"""
        with Flask(__name__).test_request_context('/'):
            rule_reads.user_person_id(self.WRITER)
            rule_reads.user_person_id(MagicMock(public_id=42))

        assert resolver.return_value.resolve.call_count == 2

    def test_no_linked_person_is_none(self, resolver: MagicMock) -> None:
        """Without a request nothing is kept; no person linked answers None"""
        resolver.return_value.resolve.return_value = MagicMock(person_ids=())

        assert rule_reads.user_person_id(self.WRITER) is None
