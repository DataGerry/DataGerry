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
Unit tests for access_routes.access_delegation

Pure: the right check, the role read and the grants are stand-ins; the rule is the real one on a patched grants
object where needed. Pinned: who writes as a delegate; a delegate's roles judged in order, each with its
assignment's scope, a missing one skipped, the first beyond refused; an editor and an administrator read nothing; the
roles a caller may hand out with their scopes
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.access_routes import access_delegation
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.access_routes.access_delegation import (
    abort_if_assignment_beyond_caller,
    abort_unless_assigned_role_within_reach,
    abort_unless_delegable,
    delegable_role_scopes,
    delegates_only,
)
# -------------------------------------------------------------------------------------------------------------------- #

DELEGATE: CmdbUser = CmdbUser(public_id=71, user_name='delegate', active=True, group_ids=[21])
ADMINISTRATOR: CmdbUser = CmdbUser(public_id=72, user_name='admin', active=True, group_ids=[21, 1])
WITHIN_ROLE: dict[str, Any] = {'public_id': 31, 'types': [5], 'operations': ['view']}
BEYOND_ROLE: dict[str, Any] = {'public_id': 32, 'types': [6], 'operations': ['edit']}
PROBLEM: str = 'beyond'
EVERY: str = '*'
WITHIN_SITE: list[dict[str, Any]] = [{'within': 107}]
OTHER_SITE: list[dict[str, Any]] = [{'within': 108}]
WITHIN: tuple[int, Any] = (31, EVERY)
BEYOND: tuple[int, Any] = (32, EVERY)


@pytest.fixture(name='reads')
def fixture_reads(monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
    """No edit right; the two roles stored; the rule refusing the beyond role only"""
    has_right = MagicMock(return_value=False)
    roles_manager = MagicMock()
    roles_manager.roles_by_ids.return_value = [WITHIN_ROLE, BEYOND_ROLE]
    provider = MagicMock()
    provider.get_manager.return_value = roles_manager
    load = MagicMock(return_value='grants')
    rule = MagicMock(side_effect=lambda _grants, role_id, _role, _scope:
                     PROBLEM if role_id == BEYOND_ROLE['public_id'] else None)
    reach = MagicMock(side_effect=lambda _grants, role: ['x'] if role is BEYOND_ROLE else [])
    scopes = MagicMock(side_effect=lambda _grants, role: [] if role is BEYOND_ROLE else [WITHIN_SITE])
    monkeypatch.setattr(access_delegation, 'user_has_right', has_right)
    monkeypatch.setattr(access_delegation, 'ManagerProvider', provider)
    monkeypatch.setattr(access_delegation, 'load_grants', load)
    monkeypatch.setattr(access_delegation, 'delegation_problem', rule)
    monkeypatch.setattr(access_delegation, 'beyond_reach', reach)
    monkeypatch.setattr(access_delegation, 'delegable_scopes', scopes)

    return {'has_right': has_right, 'roles': roles_manager, 'load': load, 'rule': rule}


class TestDelegatesOnly:
    """Who the delegation rule judges"""

    @pytest.mark.parametrize('user, holds_edit, expected', [
        (DELEGATE, False, True), (DELEGATE, True, False), (ADMINISTRATOR, False, False),
    ], ids=['delegate', 'editor', 'administrator'])
    def test_the_rule_judges_delegates_only(self, reads: dict[str, MagicMock], user: CmdbUser, holds_edit: bool,
                                            expected: bool) -> None:
        """The edit right or the administrator group lifts it"""
        reads['has_right'].return_value = holds_edit

        assert delegates_only(user) is expected


class TestAbortUnlessDelegable:
    """A delegate's write: every role before and after"""

    def test_within_reach_passes(self, reads: dict[str, MagicMock]) -> None:
        """The same role with the same scope twice is judged once"""
        abort_unless_delegable(DELEGATE, [WITHIN, WITHIN])

        reads['rule'].assert_called_once_with('grants', WITHIN_ROLE['public_id'], WITHIN_ROLE, EVERY)

    def test_each_scope_of_a_role_is_judged(self, reads: dict[str, MagicMock]) -> None:
        """An update moving the role into another scope judges it within both - the role read once"""
        abort_unless_delegable(DELEGATE, [(31, WITHIN_SITE), (31, OTHER_SITE)])

        assert reads['rule'].call_args_list == [
            (('grants', 31, WITHIN_ROLE, WITHIN_SITE),), (('grants', 31, WITHIN_ROLE, OTHER_SITE),),
        ]
        reads['roles'].roles_by_ids.assert_called_once_with([31])

    @pytest.mark.parametrize('delegated', [[BEYOND, WITHIN], [WITHIN, BEYOND]], ids=['before-beyond', 'after-beyond'])
    def test_a_role_beyond_on_either_side_is_a_403(self, reads: dict[str, MagicMock],
                                                   delegated: list[tuple[int, Any]]) -> None:
        """An update changing a role beyond into one within is refused too"""
        with pytest.raises(HTTPException) as raised:
            abort_unless_delegable(DELEGATE, delegated)

        assert (raised.value.code, raised.value.description) == (HTTPStatus.FORBIDDEN, PROBLEM)

    def test_a_missing_role_is_skipped(self, reads: dict[str, MagicMock]) -> None:
        """The reference rules refuse it"""
        reads['roles'].roles_by_ids.return_value = []

        abort_unless_delegable(DELEGATE, [(99, EVERY)])

        reads['rule'].assert_not_called()

    @pytest.mark.parametrize('user, holds_edit, delegated', [
        (DELEGATE, True, [BEYOND]), (ADMINISTRATOR, False, [BEYOND]), (DELEGATE, False, []),
    ], ids=['editor', 'administrator', 'no-role'])
    def test_reads_nothing(self, reads: dict[str, MagicMock], user: CmdbUser, holds_edit: bool,
                           delegated: list[tuple[int, Any]]) -> None:
        """Not a delegate, or nothing to judge"""
        reads['has_right'].return_value = holds_edit

        abort_unless_delegable(user, delegated)

        reads['roles'].roles_by_ids.assert_not_called()
        reads['load'].assert_not_called()


class TestTheAssignmentJudgement:
    """Own reach for a group of the caller's, then the delegation - one helper for the routes and the Rule Wizard"""

    @pytest.mark.parametrize('group_id, own_reach_judged', [(21, True), (99, False)], ids=['own-group', 'other-group'])
    def test_own_reach_only_for_the_callers_group(self, reads: dict[str, MagicMock], monkeypatch: pytest.MonkeyPatch,
                                                  group_id: int, own_reach_judged: bool) -> None:
        """The role as it will be stored, under the name given, within the assignment's scope"""
        own_reach = MagicMock()
        monkeypatch.setattr(access_delegation, 'abort_if_beyond_own_reach', own_reach)

        abort_if_assignment_beyond_caller(DELEGATE, {'group_id': group_id, 'scope': WITHIN_SITE}, "'new'",
                                          WITHIN_ROLE, [])

        assert own_reach.call_args_list == (
            [((DELEGATE, "'new'", WITHIN_ROLE, [group_id], WITHIN_SITE),)] if own_reach_judged else [])

    def test_the_delegation_reads_the_roles_through_the_reader_given(self, reads: dict[str, MagicMock]) -> None:
        """The role already read is not read again"""
        reader = MagicMock()
        reader.roles_by_ids.return_value = [BEYOND_ROLE]

        with pytest.raises(HTTPException) as raised:
            abort_if_assignment_beyond_caller(DELEGATE, {'group_id': 99, 'scope': EVERY}, 32, BEYOND_ROLE, [BEYOND],
                                              reader)

        assert (raised.value.code, raised.value.description) == (HTTPStatus.FORBIDDEN, PROBLEM)
        reader.roles_by_ids.assert_called_once_with([32])
        reads['roles'].roles_by_ids.assert_not_called()


class TestDelegableRoleScopes:
    """The within_reach list"""

    def test_a_caller_gets_the_roles_within_reach_with_their_scopes(self, reads: dict[str, MagicMock]) -> None:
        """A role beyond in every scope is absent"""
        assert delegable_role_scopes(DELEGATE, [BEYOND_ROLE, WITHIN_ROLE]) == {WITHIN_ROLE['public_id']: [WITHIN_SITE]}

    def test_an_administrator_gets_every_role_unconditionally(self, reads: dict[str, MagicMock]) -> None:
        """No grants read"""
        assert delegable_role_scopes(ADMINISTRATOR, [BEYOND_ROLE, WITHIN_ROLE]) == {32: [EVERY], 31: [EVERY]}
        reads['load'].assert_not_called()


HOLDER_GROUP_IDS: list[int] = [24, 23, 24]


class TestAssignedRoleWithinReach:
    """A role update by a caller who may not edit assignments: an assigned role stays within their access"""

    def test_an_assigned_role_beyond_is_refused(self, reads: dict[str, MagicMock]) -> None:
        """403 naming the holders (distinct, ascending) and what lies beyond"""
        with pytest.raises(HTTPException) as refused:
            abort_unless_assigned_role_within_reach(DELEGATE, BEYOND_ROLE['public_id'], BEYOND_ROLE,
                                                    HOLDER_GROUP_IDS)

        assert refused.value.code == HTTPStatus.FORBIDDEN
        assert refused.value.description == AccessRuleMessage.ASSIGNED_ROLE_BEYOND_REACH.value.format(
            role_id=BEYOND_ROLE['public_id'], group_ids=sorted(set(HOLDER_GROUP_IDS)), beyond='x')

    def test_an_assigned_role_within_passes(self, reads: dict[str, MagicMock]) -> None:
        """Judged, nothing beyond"""
        abort_unless_assigned_role_within_reach(DELEGATE, WITHIN_ROLE['public_id'], WITHIN_ROLE, HOLDER_GROUP_IDS)

        reads['load'].assert_called_once_with(DELEGATE)

    def test_an_unassigned_role_reads_nothing(self, reads: dict[str, MagicMock]) -> None:
        """No holder - nothing handed out, no grants read"""
        abort_unless_assigned_role_within_reach(DELEGATE, BEYOND_ROLE['public_id'], BEYOND_ROLE, [])

        reads['load'].assert_not_called()

    @pytest.mark.parametrize('user, holds_edit', [(DELEGATE, True), (ADMINISTRATOR, False)],
                             ids=['assignment-editor', 'administrator'])
    def test_an_editor_or_administrator_reads_nothing(self, reads: dict[str, MagicMock], user: CmdbUser,
                                                      holds_edit: bool) -> None:
        """They could assign the role themselves"""
        reads['has_right'].return_value = holds_edit

        abort_unless_assigned_role_within_reach(user, BEYOND_ROLE['public_id'], BEYOND_ROLE, HOLDER_GROUP_IDS)

        reads['load'].assert_not_called()
