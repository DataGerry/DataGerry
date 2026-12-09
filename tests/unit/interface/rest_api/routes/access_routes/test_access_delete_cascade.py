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
Unit tests for the confirmed, cascading deletes of the access rules

Inside a request, past MagicMock managers and stubbed reads: the confirmation is the exact text, its message names the
kind of text but never the name; a missing kind right is the 403 naming it; a scope role's cascade judges the
assignment right before anything runs, then records the batch in the ledger before the one delete
and writes one entry per assignment; a field class's cascade asks the role and the field right only for what
references it, takes the class off the fields before the roles and records every role first; nothing referencing a
document is no cascade. And ``delete_response`` runs a cascade first, in its ledger, answering what it returns
"""
import json
from typing import Any
from unittest.mock import MagicMock, call

import pytest
from flask import Flask
from werkzeug.exceptions import BadRequest, Forbidden

from cmdb.models.access_model import HistoryAction, HistoryKind, HistorySource
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.access_routes import access_delete_cascade, access_routes_helper
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import ChangeContext
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    ASSIGNMENT_CONFIRM_WORD,
    CONFIRM_PARAM,
    AccessRightName,
)
from cmdb.interface.rest_api.routes.access_routes.access_delete_cascade import (
    abort_unless_assignment_confirmed,
    abort_unless_confirmed,
    abort_unless_right,
    field_class_cascade,
    scope_role_cascade,
)
from cmdb.interface.rest_api.routes.access_routes.access_routes_helper import delete_response
# -------------------------------------------------------------------------------------------------------------------- #

LABEL: str = 'Scope role'
PUBLIC_ID: int = 21
NAME: str = 'Operator'
CLASS_NAME: str = 'audit'
USER: Any = MagicMock()
COMMENT: str = 'cleanup'
PRIORS: list[dict[str, Any]] = [
    {'_id': 'a', 'public_id': 31, 'group_id': 4, 'role_id': PUBLIC_ID, 'scope': '*', 'description': ''},
    {'_id': 'b', 'public_id': 32, 'group_id': 5, 'role_id': PUBLIC_ID, 'scope': '*', 'description': ''}]
ROLES: list[dict[str, Any]] = [
    {'public_id': 41, 'name': 'r1', 'field_classes': [CLASS_NAME, 'other']},
    {'public_id': 42, 'name': 'r2', 'field_classes': [CLASS_NAME]}]
FIELDS: list[dict[str, Any]] = [{'source': 'type', 'source_id': 7, 'name': 'iso'}]
CLASS_STORED: dict[str, Any] = {'public_id': 11, 'name': CLASS_NAME, 'description': ''}
# Editing through the class alone, and through it beside the regular fields
ONLY_CHOICE_ROLE: dict[str, Any] = {'public_id': 43, 'name': 'r3', 'operations': ['view', 'edit'],
                                    'write_regular_fields': False, 'field_classes': [CLASS_NAME]}
REGULAR_TOO_ROLE: dict[str, Any] = {**ONLY_CHOICE_ROLE, 'public_id': 44, 'name': 'r4', 'write_regular_fields': True}


def _request(**query: str) -> Any:
    """A request context with the query"""
    return Flask(__name__).test_request_context('/', query_string=query)


@pytest.fixture(name='recorded')
def fixture_recorded(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Every outside call of the cascade module, on one recorder: rights, guards, history, grants"""
    recorder = MagicMock()
    recorder.user_has_right.return_value = True
    recorder.concerned_groups_each.side_effect = lambda _context, changes: [
        {before.get('group_id', 0)} for before, _after in changes]

    for name in ('user_has_right', 'record_changes', 'concerned_groups_each', 'forget_grants', 'fields_carrying_class',
                 'strip_field_class', 'abort_unless_class_fields_within_reach'):
        monkeypatch.setattr(access_delete_cascade, name, getattr(recorder, name))

    return recorder


@pytest.fixture(name='managers')
def fixture_managers(monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
    """The assignments and the scope roles answered by the provider"""
    managers: dict[str, MagicMock] = {'ACCESS_ASSIGNMENTS': MagicMock(), 'SCOPE_ROLES': MagicMock()}
    managers['ACCESS_ASSIGNMENTS'].assignments_of_role.return_value = [dict(prior) for prior in PRIORS]
    managers['SCOPE_ROLES'].roles_granting_class.return_value = [dict(role) for role in ROLES]
    monkeypatch.setattr(access_delete_cascade.ManagerProvider, 'get_manager',
                        lambda manager_type, _user: managers[manager_type.name])

    return managers


class TestTheConfirmation:
    """The exact text, or a 400 telling what to send"""

    @pytest.mark.parametrize('query', [{}, {CONFIRM_PARAM: NAME.lower()}, {CONFIRM_PARAM: f'{NAME} '}])
    def test_a_missing_or_other_text_is_refused(self, query: dict[str, str]) -> None:
        """Case and spaces count; the message never carries the name"""
        with _request(**query), pytest.raises(BadRequest) as raised:
            abort_unless_confirmed(LABEL, PUBLIC_ID, NAME)

        assert CONFIRM_PARAM in raised.value.description
        assert NAME not in raised.value.description
        assert f'{LABEL} {PUBLIC_ID}' in raised.value.description

    def test_the_name_confirms(self) -> None:
        """Nothing raised"""
        with _request(**{CONFIRM_PARAM: NAME}):
            abort_unless_confirmed(LABEL, PUBLIC_ID, NAME)

    def test_an_assignment_is_confirmed_by_the_word(self) -> None:
        """The word confirms, a name does not; the message names the word"""
        with _request(**{CONFIRM_PARAM: ASSIGNMENT_CONFIRM_WORD}):
            abort_unless_assignment_confirmed(LABEL, PUBLIC_ID)

        with _request(**{CONFIRM_PARAM: NAME}), pytest.raises(BadRequest) as raised:
            abort_unless_assignment_confirmed(LABEL, PUBLIC_ID)

        assert ASSIGNMENT_CONFIRM_WORD in raised.value.description


def test_a_missing_right_is_the_403_naming_it(recorded: MagicMock) -> None:
    """The right asked of the caller"""
    recorded.user_has_right.return_value = False

    with pytest.raises(Forbidden) as raised:
        abort_unless_right(USER, AccessRightName.FIELD_EDIT)

    assert AccessRightName.FIELD_EDIT.value in raised.value.description
    recorded.user_has_right.assert_called_once_with(AccessRightName.FIELD_EDIT.value, USER)


class TestTheScopeRoleCascade:
    """Judged first, then the batch in the ledger, the delete, the entries"""

    def test_no_assignment_is_no_cascade(self, recorded: MagicMock, managers: dict[str, MagicMock]) -> None:
        """Nothing asked, nothing judged"""
        managers['ACCESS_ASSIGNMENTS'].assignments_of_role.return_value = []

        assert scope_role_cascade(USER, PUBLIC_ID, COMMENT) is None
        recorded.user_has_right.assert_not_called()

    def test_judged_before_it_runs(self, recorded: MagicMock, managers: dict[str, MagicMock]) -> None:
        """The assignment right - the read keeps the Mongo ids"""
        scope_role_cascade(USER, PUBLIC_ID, COMMENT)

        managers['ACCESS_ASSIGNMENTS'].assignments_of_role.assert_called_once_with(PUBLIC_ID, with_mongo_id=True)
        recorded.user_has_right.assert_called_once_with(AccessRightName.ASSIGNMENT_EDIT.value, USER)

    @pytest.mark.usefixtures('recorded', 'managers')
    def test_it_carries_the_groups_holding_the_role(self) -> None:
        """Its assignments' groups - the role's delete entry reads them not again"""
        assert scope_role_cascade(USER, PUBLIC_ID, COMMENT).group_ids == frozenset({4, 5})

    @pytest.mark.usefixtures('managers')
    def test_a_missing_assignment_right_runs_nothing(self, recorded: MagicMock) -> None:
        """403 before any write"""
        recorded.user_has_right.return_value = False

        with pytest.raises(Forbidden):
            scope_role_cascade(USER, PUBLIC_ID, COMMENT)

        recorded.record_changes.assert_not_called()

    def test_the_cascade_records_deletes_and_writes_an_entry_each(self, recorded: MagicMock,
                                                                  managers: dict[str, MagicMock]) -> None:
        """Ledger first; the entries without the Mongo id, each with its group; the ids answered"""
        assignments: MagicMock = managers['ACCESS_ASSIGNMENTS']
        order = MagicMock()
        ledger = MagicMock()
        order.attach_mock(ledger.deleted_many, 'record')
        order.attach_mock(assignments.delete_assignments, 'delete')
        order.attach_mock(recorded.record_changes, 'history')
        order.attach_mock(recorded.forget_grants, 'forget')

        answer: dict[str, Any] = scope_role_cascade(USER, PUBLIC_ID, COMMENT)(ledger)

        assert answer == {'deleted_assignment_ids': [31, 32]}
        assert [name for name, *_ in order.mock_calls] == ['record', 'delete', 'history', 'forget']
        assert ledger.deleted_many.call_args.args[1] == PRIORS
        assignments.delete_assignments.assert_called_once_with([31, 32])
        context, changes, _ledger = recorded.record_changes.call_args.args
        assert (context.kind, context.source, context.comment) == (HistoryKind.ASSIGNMENT,
                                                                   HistorySource.SCOPE_ROLE_DELETE, COMMENT)
        assert [(action, document_id, '_id' in before, after, groups)
                for action, document_id, before, after, groups in changes] == [
            (HistoryAction.DELETE, 31, False, None, {4}), (HistoryAction.DELETE, 32, False, None, {5})]


class TestTheFieldClassCascade:
    """Each referencing kind asks its right; fields before roles"""

    def test_nothing_referencing_is_no_cascade(self, recorded: MagicMock, managers: dict[str, MagicMock]) -> None:
        """No right asked"""
        managers['SCOPE_ROLES'].roles_granting_class.return_value = []
        recorded.fields_carrying_class.return_value = []

        assert field_class_cascade(USER, CLASS_STORED, COMMENT) is None
        recorded.user_has_right.assert_not_called()

    @pytest.mark.parametrize('roles, fields, rights', [
        (ROLES, [], [AccessRightName.SCOPE_ROLE_EDIT.value]),
        ([], FIELDS, [AccessRightName.FIELD_EDIT.value]),
        (ROLES, FIELDS, [AccessRightName.SCOPE_ROLE_EDIT.value, AccessRightName.FIELD_EDIT.value]),
    ], ids=['roles', 'fields', 'both'])
    def test_only_the_referencing_kinds_ask_their_right(self, recorded: MagicMock, managers: dict[str, MagicMock],
                                                        roles: list, fields: list, rights: list[str]) -> None:
        """In that order"""
        managers['SCOPE_ROLES'].roles_granting_class.return_value = roles
        recorded.fields_carrying_class.return_value = fields

        field_class_cascade(USER, CLASS_STORED, COMMENT)

        assert recorded.user_has_right.call_args_list == [call(right, USER) for right in rights]

    def test_the_cascade_strips_the_fields_then_pulls_the_recorded_roles(self, recorded: MagicMock,
                                                                         managers: dict[str, MagicMock]) -> None:
        """Fields, each role recorded, one pull, one entry per role; both answered"""
        roles_manager: MagicMock = managers['SCOPE_ROLES']
        recorded.fields_carrying_class.return_value = FIELDS
        recorded.strip_field_class.return_value = FIELDS
        order = MagicMock()
        ledger = MagicMock()
        order.attach_mock(recorded.strip_field_class, 'strip')
        order.attach_mock(ledger.updated, 'record')
        order.attach_mock(roles_manager.pull_class_from_roles, 'pull')
        order.attach_mock(recorded.record_changes, 'history')
        order.attach_mock(recorded.forget_grants, 'forget')

        answer: dict[str, Any] = field_class_cascade(USER, CLASS_STORED, COMMENT)(ledger)

        assert answer == {'changed_role_ids': [41, 42], 'changed_fields': FIELDS}
        assert [name for name, *_ in order.mock_calls] == ['strip', 'record', 'record', 'pull', 'history', 'forget']
        recorded.strip_field_class.assert_called_once_with(USER, ledger, CLASS_NAME, FIELDS, COMMENT)
        roles_manager.pull_class_from_roles.assert_called_once_with(CLASS_NAME, [41, 42])
        context, changes, _ledger = recorded.record_changes.call_args.args
        assert (context.kind, context.source) == (HistoryKind.SCOPE_ROLE, HistorySource.FIELD_CLASS_DELETE)
        assert [(document_id, after['field_classes']) for _action, document_id, _before, after, _groups
                in changes] == [(41, ['other']), (42, [])]

    def test_the_carrying_fields_are_judged_on_the_caller_s_reach(self, recorded: MagicMock,
                                                                   managers: dict[str, MagicMock]) -> None:
        """Read with their reach, judged before anything runs"""
        del managers
        recorded.fields_carrying_class.return_value = FIELDS

        field_class_cascade(USER, CLASS_STORED, COMMENT)

        recorded.fields_carrying_class.assert_called_once_with(USER, CLASS_NAME, with_reach=True)
        recorded.abort_unless_class_fields_within_reach.assert_called_once_with(USER, CLASS_NAME, FIELDS)

    def test_a_field_beyond_the_reach_refuses_the_delete(self, recorded: MagicMock,
                                                         managers: dict[str, MagicMock]) -> None:
        """The 403 answers before the cascade is built"""
        del managers
        recorded.fields_carrying_class.return_value = FIELDS
        recorded.abort_unless_class_fields_within_reach.side_effect = Forbidden('beyond')

        with pytest.raises(Forbidden):
            field_class_cascade(USER, CLASS_STORED, COMMENT)

        recorded.strip_field_class.assert_not_called()

    def test_it_carries_the_groups_holding_a_granting_role(self, recorded: MagicMock,
                                                           managers: dict[str, MagicMock]) -> None:
        """The roles' groups together - the class's delete entry reads them not again"""
        del managers
        recorded.fields_carrying_class.return_value = []
        recorded.concerned_groups_each.side_effect = lambda _context, changes: [{4}, {4, 6}][:len(changes)]

        assert field_class_cascade(USER, CLASS_STORED, COMMENT).group_ids == frozenset({4, 6})

    def test_the_only_field_choice_of_a_writing_role_is_refused(self, recorded: MagicMock,
                                                                managers: dict[str, MagicMock]) -> None:
        """400 naming only the roles left without a choice; nothing to run"""
        managers['SCOPE_ROLES'].roles_granting_class.return_value = [*ROLES, ONLY_CHOICE_ROLE, REGULAR_TOO_ROLE]
        recorded.fields_carrying_class.return_value = FIELDS

        with pytest.raises(BadRequest) as refused:
            field_class_cascade(USER, CLASS_STORED, COMMENT)

        assert refused.value.description == AccessRuleMessage.FIELD_CLASS_LAST_FIELD_CHOICE.value.format(
            name=CLASS_NAME, ids=[ONLY_CHOICE_ROLE['public_id']])
        recorded.strip_field_class.assert_not_called()

    def test_a_missing_right_answers_before_the_field_choice(self, recorded: MagicMock,
                                                             managers: dict[str, MagicMock]) -> None:
        """403, not 400"""
        managers['SCOPE_ROLES'].roles_granting_class.return_value = [ONLY_CHOICE_ROLE]
        recorded.fields_carrying_class.return_value = []
        recorded.user_has_right.return_value = False

        with pytest.raises(Forbidden):
            field_class_cascade(USER, CLASS_STORED, COMMENT)

    @pytest.mark.usefixtures('managers')
    def test_no_carrying_field_strips_nothing(self, recorded: MagicMock) -> None:
        """Only the roles"""
        recorded.fields_carrying_class.return_value = []

        answer: dict[str, Any] = field_class_cascade(USER, CLASS_STORED, COMMENT)(MagicMock())

        recorded.strip_field_class.assert_not_called()
        assert answer['changed_fields'] == []


class TestTheDeleteRunsTheCascade:
    """delete_response: the cascade first, in the delete's ledger, its answer beside the document"""

    @pytest.fixture(autouse=True)
    def _no_history(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Only the order and the answer are under test"""
        monkeypatch.setattr(access_routes_helper, 'concerned_groups', lambda *_args: set())
        monkeypatch.setattr(access_routes_helper, 'record_change', lambda *_args: None)

    def test_the_cascade_runs_first_and_its_answer_is_added(self) -> None:
        """Before the delete; the same ledger the delete records in"""
        manager = MagicMock()
        seen: list[Any] = []

        def _cascade(ledger: Any) -> dict[str, Any]:
            seen.append(ledger)
            manager.delete_item.assert_not_called()

            return {'changed_role_ids': [41]}

        with _request():
            response = delete_response(manager, dict(CLASS_STORED), ChangeContext(USER, HistoryKind.FIELD_CLASS),
                                       _cascade)

        assert json.loads(response.get_data())['changed_role_ids'] == [41]
        assert len(seen) == 1
        manager.delete_item.assert_called_once_with(CLASS_STORED['public_id'])

    def test_a_failing_cascade_deletes_nothing(self) -> None:
        """Its error raised; the document stays"""
        manager = MagicMock()

        def _cascade(_ledger: Any) -> dict[str, Any]:
            raise RuntimeError('down')

        with _request(), pytest.raises(RuntimeError):
            delete_response(manager, dict(CLASS_STORED), ChangeContext(USER, HistoryKind.FIELD_CLASS), _cascade)

        manager.delete_item.assert_not_called()

    def test_no_cascade_adds_nothing(self) -> None:
        """Only the document"""
        with _request():
            response = delete_response(MagicMock(), dict(CLASS_STORED), ChangeContext(USER, HistoryKind.FIELD_CLASS))

        assert 'changed_role_ids' not in json.loads(response.get_data())

    def test_known_groups_are_not_read_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The cascade's groups go into the entry; concerned_groups is not asked"""
        asked = MagicMock(return_value=set())
        entry = MagicMock()
        monkeypatch.setattr(access_routes_helper, 'concerned_groups', asked)
        monkeypatch.setattr(access_routes_helper, 'record_change', entry)

        with _request():
            delete_response(MagicMock(), dict(CLASS_STORED), ChangeContext(USER, HistoryKind.FIELD_CLASS), None,
                            frozenset({4, 6}))

        asked.assert_not_called()
        assert entry.call_args.args[5] == {4, 6}
