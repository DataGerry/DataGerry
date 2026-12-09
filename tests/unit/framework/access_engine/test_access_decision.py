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
Unit tests for cmdb.framework.access_engine.access_decision

Each operation is judged on its states - view and delete the stored object, create the new one, edit both; a missing
state is a caller's mistake (ValueError). A denied Type answers the scope step with that Type; a write changing a field
the granting roles may not write answers the field step with the refused names - an unchanged form passes, and so does
an edit only filling an empty field with its declared default (the Type's defaults read only then). A Type
nothing grants is denied (deny by default); an administrator is allowed every operation on every Type by the
administrator step and writes every field but a system one. A trace names the granting assignments; can() reads the
grants once
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.access_engine import access_decision
from cmdb.framework.access_engine import (
    FIELDS_REFUSED_MESSAGE,
    MISSING_STATE_MESSAGE,
    OPERATION_REFUSED_MESSAGE,
    AccessDecision,
    AccessDecisionStep,
    AccessGrants,
    administrator_grants,
    build_grants,
    can,
    decide,
    judged_states,
    refusal_message,
    refused_fields,
)
from cmdb.models.access_model import SYSTEM_FIELD_CLASS, ScopeOperation
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

SERVER_TYPE_ID: int = 11
ROUTER_TYPE_ID: int = 12
FREE_TYPE_ID: int = 13
GONE_TYPE_ID: int = 99
USER_GROUP_ID: int = 21
VIEW = ScopeOperation.VIEW
CREATE = ScopeOperation.CREATE
EDIT = ScopeOperation.EDIT
DELETE = ScopeOperation.DELETE
SCOPE = AccessDecisionStep.SCOPE
FIELD_CLASS = AccessDecisionStep.FIELD_CLASS
ADMINISTRATOR = AccessDecisionStep.ADMINISTRATOR

# Servers: view + create + edit + delete, regular fields written (41) and view again (43); routers: view + edit + delete
# but no regular field (42)
GRANTS: AccessGrants = build_grants(
    [{'public_id': 41, 'group_id': USER_GROUP_ID, 'role_id': 31, 'scope': '*'},
     {'public_id': 42, 'group_id': USER_GROUP_ID, 'role_id': 32, 'scope': '*'},
     {'public_id': 43, 'group_id': USER_GROUP_ID, 'role_id': 33, 'scope': '*'}],
    [{'public_id': 31, 'types': [SERVER_TYPE_ID], 'operations': ['view', 'create', 'edit', 'delete'],
      'write_regular_fields': True},
     {'public_id': 32, 'types': [ROUTER_TYPE_ID], 'operations': ['view', 'edit', 'delete'],
      'write_regular_fields': False},
     {'public_id': 33, 'types': [SERVER_TYPE_ID], 'operations': ['view'], 'write_regular_fields': False}],
    [USER_GROUP_ID],
)
# Servers and routers granted to another group's role; the user holds nothing
NO_GRANTS: AccessGrants = build_grants(
    [], [{'public_id': 31, 'types': [SERVER_TYPE_ID, ROUTER_TYPE_ID], 'operations': ['view']}], [USER_GROUP_ID])


def _object(type_id: int, hostname: Any = 'srv-1', extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """An object of a Type with a hostname field"""
    fields: list[dict[str, Any]] = [{'name': 'hostname', 'value': hostname, 'type': 'text'}]
    fields += [{'name': name, 'value': value, 'type': 'text'} for name, value in (extra or {}).items()]

    return {'public_id': 61, 'type_id': type_id, 'fields': fields}


class TestJudgedStates:
    """judged_states"""

    @pytest.mark.parametrize('operation, before, after, state', [
        (VIEW, None, {}, 'before'), (DELETE, None, {}, 'before'), (EDIT, None, {'a': 1}, 'before'),
        (CREATE, {}, None, 'after'), (EDIT, {'a': 1}, None, 'after'),
    ], ids=['view', 'delete', 'edit-before', 'create', 'edit-after'])
    def test_a_missing_state_is_a_callers_mistake(self, operation: ScopeOperation, before: Any, after: Any,
                                                  state: str) -> None:
        """Never a refusal"""
        with pytest.raises(ValueError) as raised:
            judged_states(operation, before, after)

        assert str(raised.value) == MISSING_STATE_MESSAGE.format(operation=operation.value, state=state)

    def test_edit_judges_both_in_order(self) -> None:
        """Before, then after"""
        before: dict[str, Any] = _object(SERVER_TYPE_ID)
        after: dict[str, Any] = _object(ROUTER_TYPE_ID)

        assert judged_states(EDIT, before, after) == [before, after]


@pytest.mark.parametrize('operation, expected', [
    (VIEW, ('doc', None)), (CREATE, (None, 'doc')), (EDIT, ('doc', 'doc')), (DELETE, ('doc', None)),
], ids=['view', 'create', 'edit', 'delete'])
def test_unchanged_states_reads_the_object_in_every_judged_state(operation: ScopeOperation,
                                                                 expected: tuple[Any, Any]) -> None:
    """The object kept as it is, in the states the operation is judged on - and judged_states accepts them"""
    document: dict[str, Any] = _object(SERVER_TYPE_ID)
    states = access_decision.unchanged_states(operation, document)

    assert states == tuple(document if state == 'doc' else None for state in expected)
    assert judged_states(operation, *states)


class TestMatchingCollected:
    """The conditional assignments beside a full grant are evaluated for every judged state"""

    def test_every_state_is_evaluated(self) -> None:
        """An edit granted in full on both states evaluates the conditions on each, answered per state"""
        grants = MagicMock()
        grants.allows.return_value = True
        evaluation = MagicMock()
        evaluation.matching.side_effect = [('before',), ('after',)]
        before, after = _object(SERVER_TYPE_ID), _object(ROUTER_TYPE_ID)

        # pylint: disable-next=protected-access
        answer = access_decision._judge_states(grants, evaluation, EDIT, [before, after], collect_matching=True)

        assert answer == (access_decision._ALLOWED, (('before',), ('after',)))  # pylint: disable=protected-access
        assert [call.args for call in evaluation.matching.call_args_list] == [(EDIT, before), (EDIT, after)]


class TestTheSameObjectTwice:
    """An edit asked "as kept" - before and after the very same object - is judged on one state, nothing diffed"""

    def test_one_state_is_evaluated_and_nothing_compared(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The conditions run once; the changed-field diff never runs"""
        evaluation = MagicMock()
        evaluation.matching.return_value = ('granting',)
        document = _object(ROUTER_TYPE_ID)
        monkeypatch.setattr(access_decision, 'changed_field_names', MagicMock(side_effect=AssertionError('diffed')))

        decision = decide(NO_GRANTS, EDIT, document, document, evaluation=evaluation)

        assert decision.allowed
        evaluation.matching.assert_called_once_with(EDIT, document)


class TestScopeStep:
    """The Types of the judged states"""

    def test_a_granted_type(self) -> None:
        """Allowed through the assignments"""
        assert decide(GRANTS, VIEW, before=_object(SERVER_TYPE_ID)) == AccessDecision(True, VIEW, SCOPE,
                                                                                      SERVER_TYPE_ID)

    def test_a_type_no_role_names_is_denied(self) -> None:
        """Deny by default - the user holds servers and routers, not the free Type"""
        decision: AccessDecision = decide(GRANTS, CREATE, after=_object(FREE_TYPE_ID))

        assert decision == AccessDecision(False, CREATE, SCOPE, FREE_TYPE_ID)

    @pytest.mark.parametrize('operation', list(ScopeOperation), ids=lambda operation: operation.value)
    def test_an_administrator_is_allowed_by_the_administrator_step(self, operation: ScopeOperation) -> None:
        """Every operation, on a Type no role names, every field written"""
        before: dict[str, Any] = _object(FREE_TYPE_ID, 'a')
        after: dict[str, Any] = _object(FREE_TYPE_ID, 'b')

        decision: AccessDecision = decide(administrator_grants(), operation, before, after,
                                          field_classes={'hostname': 'secret'})

        assert decision == AccessDecision(True, operation, ADMINISTRATOR, FREE_TYPE_ID)

    def test_an_administrator_writes_no_system_field(self) -> None:
        """No user writes a system field"""
        decision: AccessDecision = decide(administrator_grants(), EDIT, _object(FREE_TYPE_ID, 'a'),
                                          _object(FREE_TYPE_ID, 'b'), field_classes={'hostname': SYSTEM_FIELD_CLASS})

        assert decision == AccessDecision(False, EDIT, FIELD_CLASS, FREE_TYPE_ID, ('hostname',))

    def test_a_denied_type_names_itself(self) -> None:
        """Create on servers is granted nowhere in NO_GRANTS"""
        assert decide(NO_GRANTS, CREATE, after=_object(SERVER_TYPE_ID)) == AccessDecision(False, CREATE, SCOPE,
                                                                                          SERVER_TYPE_ID)

    @pytest.mark.parametrize('before_type, after_type, denied', [
        (FREE_TYPE_ID, SERVER_TYPE_ID, FREE_TYPE_ID), (SERVER_TYPE_ID, FREE_TYPE_ID, FREE_TYPE_ID),
    ], ids=['into-reach', 'out-of-reach'])
    def test_edit_judges_both_states(self, before_type: int, after_type: int, denied: int) -> None:
        """Nobody moves an object out of or into a Type they may not edit - the servers are edited, the free Type not"""
        decision: AccessDecision = decide(GRANTS, EDIT, _object(before_type), _object(after_type))

        assert (decision.allowed, decision.step, decision.type_id) == (False, SCOPE, denied)

    def test_create_ignores_a_before_and_delete_an_after(self) -> None:
        """Each its own state"""
        assert decide(GRANTS, CREATE, before=_object(ROUTER_TYPE_ID), after=_object(SERVER_TYPE_ID)).allowed
        assert decide(GRANTS, DELETE, before=_object(SERVER_TYPE_ID), after=_object(GONE_TYPE_ID)).allowed


class TestFieldStep:
    """The changed fields of a create or an edit"""

    def test_a_change_the_roles_may_not_write(self) -> None:
        """Routers: edit without regular fields - the changed names are refused"""
        before: dict[str, Any] = _object(ROUTER_TYPE_ID, 'r-1', {'ip': '10.0.0.1', 'rack': 'A'})
        after: dict[str, Any] = _object(ROUTER_TYPE_ID, 'r-2', {'ip': '10.0.0.2', 'rack': 'A'})

        assert decide(GRANTS, EDIT, before, after) == AccessDecision(False, EDIT, FIELD_CLASS, ROUTER_TYPE_ID,
                                                                     ('hostname', 'ip'))

    def test_an_unchanged_form_passes(self) -> None:
        """Edit granted, nothing written"""
        state: dict[str, Any] = _object(ROUTER_TYPE_ID)

        assert decide(GRANTS, EDIT, state, dict(state)).allowed

    def test_a_writing_role_on_the_type_writes(self) -> None:
        """Servers: the edit role writes regular fields"""
        assert decide(GRANTS, EDIT, _object(SERVER_TYPE_ID, 'a'), _object(SERVER_TYPE_ID, 'b')).allowed

    def test_the_fields_are_judged_on_every_state(self) -> None:
        """Edit is granted on both Types, but only the servers' role writes regular fields - a change into routers or
        out of them is refused, the refusal naming the Type stored as"""
        into: AccessDecision = decide(GRANTS, EDIT, _object(SERVER_TYPE_ID, 'a'), _object(ROUTER_TYPE_ID, 'b'))
        out_of: AccessDecision = decide(GRANTS, EDIT, _object(ROUTER_TYPE_ID, 'a'), _object(SERVER_TYPE_ID, 'b'))

        assert into == AccessDecision(False, EDIT, FIELD_CLASS, ROUTER_TYPE_ID, ('hostname',))
        assert out_of == AccessDecision(False, EDIT, FIELD_CLASS, SERVER_TYPE_ID, ('hostname',))

    def test_delete_writes_no_field(self) -> None:
        """Routers may be deleted without writing fields"""
        assert decide(GRANTS, DELETE, before=_object(ROUTER_TYPE_ID)).allowed

    def test_refused_fields_answers_nothing_for_a_writing_role(self) -> None:
        """Every change allowed"""
        assert not refused_fields(GRANTS, EDIT, SERVER_TYPE_ID, ['hostname'])
        assert refused_fields(GRANTS, EDIT, ROUTER_TYPE_ID, ['hostname', 'ip']) == ('hostname', 'ip')


class TestTrace:
    """trace=True"""

    def test_the_granting_assignments(self) -> None:
        """Both server roles grant view"""
        assert decide(GRANTS, VIEW, before=_object(SERVER_TYPE_ID), trace=True).assignment_ids == (41, 43)

    def test_a_field_refusal_names_the_granting_assignment(self) -> None:
        """Edit on routers is granted by 42 - which writes no regular field"""
        decision: AccessDecision = decide(GRANTS, EDIT, _object(ROUTER_TYPE_ID), _object(ROUTER_TYPE_ID, 'x'),
                                          trace=True)

        assert (decision.step, decision.assignment_ids) == (FIELD_CLASS, (42,))

    def test_without_a_trace_no_assignment_is_named(self) -> None:
        """Nothing computed"""
        assert not decide(GRANTS, VIEW, before=_object(SERVER_TYPE_ID)).assignment_ids


def test_can_decides_from_the_users_grants(monkeypatch: pytest.MonkeyPatch) -> None:
    """One grants read, the user handed through"""
    asked: list[CmdbUser] = []
    user: CmdbUser = CmdbUser(public_id=51, user_name='editor', active=True, group_ids=[USER_GROUP_ID])
    monkeypatch.setattr(access_decision, 'load_grants', lambda reader: asked.append(reader) or GRANTS)

    assert can(user, VIEW, before=_object(SERVER_TYPE_ID)).allowed
    assert asked == [user]


@pytest.mark.parametrize('operation, before, expected_calls', [
    (EDIT, _object(SERVER_TYPE_ID, 'r-1'), 1),
    (CREATE, None, 1),
    (VIEW, _object(ROUTER_TYPE_ID, 'r-1'), 0),
], ids=['edit', 'create', 'view'])
def test_can_works_out_the_changed_fields_once(monkeypatch: pytest.MonkeyPatch, operation: ScopeOperation,
                                                before: dict[str, Any] | None, expected_calls: int) -> None:
    """One comparison of the states per write decision - the class read and the field step share it; none for a read"""
    user: CmdbUser = CmdbUser(public_id=51, user_name='editor', active=True, group_ids=[USER_GROUP_ID])
    calls: list[Any] = []
    original = access_decision.changed_field_names
    monkeypatch.setattr(access_decision, 'load_grants', lambda _reader: GRANTS)
    monkeypatch.setattr(access_decision, 'changed_field_names',
                        lambda *args: calls.append(args) or original(*args))
    after: dict[str, Any] | None = None if operation is VIEW else _object(SERVER_TYPE_ID, 'r-2')

    decision: AccessDecision = can(user, operation, before=before, after=after, field_classes={})

    assert len(calls) == expected_calls
    assert decision.allowed


def test_decide_takes_the_changed_fields_it_is_handed() -> None:
    """Handed names are judged as given - the states are not compared again"""
    state: dict[str, Any] = _object(ROUTER_TYPE_ID)

    assert decide(GRANTS, EDIT, state, dict(state), changed=['hostname']) == AccessDecision(
        False, EDIT, FIELD_CLASS, ROUTER_TYPE_ID, ('hostname',))
    assert decide(GRANTS, EDIT, state, dict(state), changed=[]).allowed


DEFAULT_HOST: str = 'srv-default'
EDITOR: CmdbUser = CmdbUser(public_id=51, user_name='editor', active=True, group_ids=[USER_GROUP_ID])


@pytest.fixture(name='defaults')
def fixture_defaults(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The routers' hostname declares a default; the grants are GRANTS (no regular field written on routers)"""
    read = MagicMock(return_value={'hostname': DEFAULT_HOST})
    monkeypatch.setattr(access_decision, 'load_grants', lambda _reader: GRANTS)
    monkeypatch.setattr(access_decision, 'type_field_defaults', read)

    return read


class TestDefaultFills:
    """A form fills the declared default into a field an API or import write left empty"""

    @pytest.mark.parametrize('stored', [None, '', []], ids=['null', 'empty-text', 'empty-list'])
    def test_filling_the_default_writes_no_field(self, defaults: MagicMock, stored: Any) -> None:
        """Allowed without the right to write the field - the Type's defaults read for it"""
        decision = can(EDITOR, EDIT, before=_object(ROUTER_TYPE_ID, stored),
                       after=_object(ROUTER_TYPE_ID, DEFAULT_HOST), field_classes={})

        assert decision.allowed
        defaults.assert_called_once_with(EDITOR, ROUTER_TYPE_ID)

    def test_a_missing_entry_filled_with_the_default_writes_no_field(self, defaults: MagicMock) -> None:
        """The stored object has no entry at all"""
        before: dict[str, Any] = {'public_id': 61, 'type_id': ROUTER_TYPE_ID, 'fields': []}

        assert can(EDITOR, EDIT, before=before, after=_object(ROUTER_TYPE_ID, DEFAULT_HOST), field_classes={}).allowed

    def test_another_value_is_a_write(self, defaults: MagicMock) -> None:
        """Empty before, not the default after"""
        decision = can(EDITOR, EDIT, before=_object(ROUTER_TYPE_ID, None), after=_object(ROUTER_TYPE_ID, 'mine'),
                       field_classes={})

        assert decision == AccessDecision(False, EDIT, FIELD_CLASS, ROUTER_TYPE_ID, ('hostname',))

    def test_a_stored_value_changed_to_the_default_is_a_write(self, defaults: MagicMock) -> None:
        """Not empty before - no Type read needed"""
        decision = can(EDITOR, EDIT, before=_object(ROUTER_TYPE_ID, 'old'),
                       after=_object(ROUTER_TYPE_ID, DEFAULT_HOST), field_classes={})

        assert decision.refused_fields == ('hostname',)
        defaults.assert_not_called()

    def test_a_field_without_a_default_is_a_write(self, defaults: MagicMock) -> None:
        """The Type declares none for it"""
        defaults.return_value = {}

        assert not can(EDITOR, EDIT, before=_object(ROUTER_TYPE_ID, None), after=_object(ROUTER_TYPE_ID, DEFAULT_HOST),
                       field_classes={}).allowed

    def test_only_the_filled_field_is_exempt(self, defaults: MagicMock) -> None:
        """Beside it, another changed field still counts"""
        decision = can(EDITOR, EDIT, before=_object(ROUTER_TYPE_ID, None, {'note': 'a'}),
                       after=_object(ROUTER_TYPE_ID, DEFAULT_HOST, {'note': 'b'}), field_classes={})

        assert decision.refused_fields == ('note',)

    def test_an_allowed_edit_reads_no_default(self, defaults: MagicMock) -> None:
        """Servers write regular fields - nothing refused, nothing to exempt"""
        assert can(EDITOR, EDIT, before=_object(SERVER_TYPE_ID, None), after=_object(SERVER_TYPE_ID, DEFAULT_HOST),
                   field_classes={}).allowed
        defaults.assert_not_called()

    def test_a_create_is_judged_as_before(self, defaults: MagicMock) -> None:
        """Create fills defaults on the server - the client's values are its own"""
        decision = can(EDITOR, CREATE, after=_object(SERVER_TYPE_ID, DEFAULT_HOST), field_classes={})

        assert decision.allowed
        defaults.assert_not_called()


class TestRefusalMessage:
    """refusal_message"""

    def test_an_allowed_decision_says_nothing(self) -> None:
        """No refusal"""
        assert refusal_message(AccessDecision(True, VIEW, SCOPE, SERVER_TYPE_ID)) is None

    def test_refused_fields_are_named(self) -> None:
        """The field step names the fields and the Type"""
        decision = AccessDecision(False, EDIT, FIELD_CLASS, ROUTER_TYPE_ID, ('hostname', 'ip'))

        expected: str = FIELDS_REFUSED_MESSAGE.format(names='hostname, ip', type_id=ROUTER_TYPE_ID)

        assert refusal_message(decision) == expected

    def test_a_refused_operation_names_it_and_the_type(self) -> None:
        """The scope step"""
        assert refusal_message(AccessDecision(False, CREATE, SCOPE, SERVER_TYPE_ID)) == \
            OPERATION_REFUSED_MESSAGE.format(operation='create', type_id=SERVER_TYPE_ID)
