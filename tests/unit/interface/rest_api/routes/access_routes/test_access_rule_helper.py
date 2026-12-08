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
Unit tests for the access rule of the Rule Wizard (``access_rule_helper``) and the identical-role criteria

The criteria compare the grants as sets and ignore the name; the pending-role reader answers the new role under
``PENDING_ROLE_ID`` beside the stored ones, in id order; ``judge_rule`` asks for both edit rights only when it creates
a role, never in the dry run, and judges a reused role as stored
"""
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import BadRequest, Forbidden

from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.manager.scope_roles_manager import identical_role_criteria
from cmdb.interface.rest_api.routes.access_routes import access_delegation, access_rule_helper
from cmdb.interface.rest_api.routes.access_routes.access_rule_helper import JudgedRule, PendingRoleReader, judge_rule
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import PENDING_ROLE_ID, AccessRightName
# -------------------------------------------------------------------------------------------------------------------- #

STORED_ROLE_ID, OTHER_ROLE_ID, GROUP_ID = 31, 32, 7
NEW_ROLE: dict[str, Any] = {'name': 'new', 'description': '', 'types': [5, 6], 'operations': ['view', 'edit'],
                            'write_regular_fields': True, 'field_classes': ['pii']}


class TestIdenticalRoleCriteria:
    """What makes two roles the same"""

    def test_the_grants_compare_as_sets_and_the_name_does_not_count(self) -> None:
        """Types, operations and classes by size and members; the regular-field right as it is"""
        assert identical_role_criteria(NEW_ROLE) == {
            'types': {'$size': 2, '$all': [5, 6]},
            'operations': {'$size': 2, '$all': ['view', 'edit']},
            'field_classes': {'$size': 1, '$all': ['pii']},
            'write_regular_fields': True,
        }

    def test_every_type_and_empty_grants(self) -> None:
        """Every Type as stored; an empty set or a false right also matches a role without the key"""
        criteria = identical_role_criteria({**NEW_ROLE, 'types': '*', 'field_classes': [],
                                            'write_regular_fields': False})

        assert criteria['types'] == '*'
        assert criteria['field_classes'] == {'$in': [[], None]}
        assert criteria['write_regular_fields'] == {'$in': [False, None]}


class TestPendingRoleReader:
    """The new role answered beside the stored ones"""

    @staticmethod
    def _reader() -> tuple[PendingRoleReader, MagicMock]:
        """A reader over stored roles answering their own ids"""
        roles = MagicMock()
        roles.get_item.side_effect = lambda public_id, as_dict=False: {'public_id': public_id}
        roles.find_existing_public_ids.side_effect = lambda ids: set(ids)
        roles.roles_by_ids.side_effect = lambda ids: [{'public_id': public_id} for public_id in ids]

        return PendingRoleReader(roles, NEW_ROLE), roles

    def test_the_pending_role_is_answered_under_its_id(self) -> None:
        """Never asked of the stored roles"""
        reader, roles = self._reader()

        assert reader.get_item(PENDING_ROLE_ID, as_dict=True) == {**NEW_ROLE, 'public_id': PENDING_ROLE_ID}
        roles.get_item.assert_not_called()

    def test_a_stored_role_is_asked_of_the_stored_roles(self) -> None:
        """Handed through"""
        reader, roles = self._reader()

        assert reader.get_item(STORED_ROLE_ID, as_dict=True) == {'public_id': STORED_ROLE_ID}
        roles.get_item.assert_called_once_with(STORED_ROLE_ID, as_dict=True)

    def test_the_pending_role_exists(self) -> None:
        """Beside the stored ones; the stored roles are not asked about it"""
        reader, roles = self._reader()

        assert reader.find_existing_public_ids([PENDING_ROLE_ID, STORED_ROLE_ID]) == {PENDING_ROLE_ID, STORED_ROLE_ID}
        roles.find_existing_public_ids.assert_called_once_with([STORED_ROLE_ID])

    def test_roles_by_ids_keeps_the_id_order(self) -> None:
        """The pending role first - its id is below every stored one"""
        reader, _ = self._reader()

        assert [role['public_id'] for role in reader.roles_by_ids([STORED_ROLE_ID, PENDING_ROLE_ID, OTHER_ROLE_ID])] \
            == [PENDING_ROLE_ID, STORED_ROLE_ID, OTHER_ROLE_ID]


class TestJudgeRule:
    """The rights and the role a rule is judged with"""

    @pytest.fixture(name='judged')
    def fixture_judged(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        """The managers and the halves' judges stood in; records what was asked"""
        asked: dict[str, Any] = {'rights': [], 'identical': None, 'beyond': []}
        roles = MagicMock()
        roles.find_identical_role.side_effect = lambda _role: asked['identical']
        monkeypatch.setattr(access_rule_helper.ManagerProvider, 'get_manager', lambda kind, _user:
                            roles if kind.name == 'SCOPE_ROLES' else MagicMock())
        monkeypatch.setattr(access_rule_helper, 'abort_unless_right',
                            lambda _user, right: asked['rights'].append(right))
        monkeypatch.setattr(access_rule_helper, 'scope_role_payload', lambda *args: dict(args[4]))
        monkeypatch.setattr(access_rule_helper, 'assignment_payload', lambda *args, **_kwargs: dict(args[3]))
        monkeypatch.setattr(access_rule_helper, 'guard_scope_rule_fields', lambda *_args: None)
        monkeypatch.setattr(access_delegation, 'abort_if_beyond_own_reach',
                            lambda _user, role_id, _role, _groups, scope: asked['beyond'].append((role_id, scope)))
        # An empty list is judged by nobody - the real check returns before reading anything
        monkeypatch.setattr(access_delegation, 'abort_unless_delegable',
                            lambda _user, delegated, _roles=None: delegated and asked['beyond'].append(
                                ('delegate', *delegated)))

        return asked

    @staticmethod
    def _body() -> dict[str, Any]:
        """A rule for GROUP_ID"""
        return {'group_id': GROUP_ID, 'role': dict(NEW_ROLE), 'scope': '*'}

    def test_a_new_role_needs_both_edit_rights(self, judged: dict[str, Any]) -> None:
        """Judged under the pending id, through the pending-role reader"""
        rule: JudgedRule = judge_rule(MagicMock(group_ids=[1]), self._body())

        assert judged['rights'] == [AccessRightName.SCOPE_ROLE_EDIT, AccessRightName.ASSIGNMENT_EDIT]
        assert (rule.reused, rule.role_id, rule.assignment['role_id']) == (False, PENDING_ROLE_ID, PENDING_ROLE_ID)
        assert isinstance(rule.roles, PendingRoleReader)

    def test_a_reused_role_is_an_assignment_write(self, judged: dict[str, Any]) -> None:
        """No role right asked; the delegate rule judges the stored role"""
        judged['identical'] = {**NEW_ROLE, 'public_id': STORED_ROLE_ID, 'name': 'stored'}
        rule: JudgedRule = judge_rule(MagicMock(group_ids=[1]), self._body())

        assert judged['rights'] == []
        assert (rule.reused, rule.role_id, rule.role['name']) == (True, STORED_ROLE_ID, 'stored')
        assert judged['beyond'] == [('delegate', (STORED_ROLE_ID, '*'))]

    @pytest.mark.parametrize('identical', [None, {**NEW_ROLE, 'public_id': STORED_ROLE_ID,
                                                  'write_regular_fields': False, 'field_classes': []}],
                             ids=['new', 'reused'])
    def test_a_writing_role_without_a_field_choice_is_refused(self, judged: dict[str, Any],
                                                              identical: dict[str, Any] | None) -> None:
        """Also when an identical stored role (saved before the rule) would be reused"""
        judged['identical'] = identical
        body: dict[str, Any] = {**self._body(), 'role': {**NEW_ROLE, 'write_regular_fields': False,
                                                         'field_classes': []}}

        with pytest.raises(BadRequest) as refused:
            judge_rule(MagicMock(group_ids=[1]), body, enforce_rights=False)

        assert AccessRuleMessage.SCOPE_ROLE_NO_FIELD_CHOICE.value in refused.value.description

    def test_the_callers_own_group_names_a_new_role_by_its_name(self, judged: dict[str, Any]) -> None:
        """Its id is not one yet"""
        judge_rule(MagicMock(group_ids=[GROUP_ID]), self._body())

        assert judged['beyond'] == [("'new'", '*')]

    def test_the_dry_run_judges_no_right(self, judged: dict[str, Any]) -> None:
        """Only the 400s"""
        judge_rule(MagicMock(group_ids=[GROUP_ID]), self._body(), enforce_rights=False)

        assert (judged['rights'], judged['beyond']) == ([], [])

    def test_a_missing_right_stops_before_the_halves_are_judged(self, judged: dict[str, Any],
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
        """The 403 comes first"""
        def _refuse(_user: Any, _right: Any) -> None:
            raise Forbidden()

        payloads = MagicMock()
        monkeypatch.setattr(access_rule_helper, 'abort_unless_right', _refuse)
        monkeypatch.setattr(access_rule_helper, 'scope_role_payload', payloads)

        with pytest.raises(Forbidden):
            judge_rule(MagicMock(group_ids=[1]), self._body())

        payloads.assert_not_called()
        assert judged['beyond'] == []
