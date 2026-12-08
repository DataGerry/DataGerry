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
Unit tests for cmdb.framework.access_rules.escalation_rules

A role reaching one of the caller's own groups may grant only what the caller holds: each operation on each of its
Types (deny by default - a Type no role names is held by nobody but the administrators), every Type for a role on every
Type, and writing fields where it grants create / edit with write_regular_fields. An administrator holds everything. A
role for groups the caller is not in is not judged
"""
from typing import Any

import pytest

from cmdb.framework.access_engine import AccessGrants, TypeSet, administrator_grants, build_grants
from cmdb.framework.access_rules import (
    AccessRuleMessage,
    ReachPart,
    beyond_reach,
    delegable_scopes,
    delegation_problem,
    own_reach_problem,
    types_beyond,
)
# -------------------------------------------------------------------------------------------------------------------- #

SERVER_TYPE_ID: int = 11
ROUTER_TYPE_ID: int = 12
FREE_TYPE_ID: int = 13
CALLER_GROUP_ID: int = 21
OTHER_GROUP_ID: int = 22
NEW_ROLE_ID: int = 39

# The caller views and edits servers without writing fields (31); routers are held by another group only (32)
CALLER_GRANTS: AccessGrants = build_grants(
    [{'public_id': 41, 'group_id': CALLER_GROUP_ID, 'role_id': 31, 'scope': '*'}],
    [{'public_id': 31, 'types': [SERVER_TYPE_ID], 'operations': ['view', 'edit'], 'write_regular_fields': False},
     {'public_id': 32, 'types': [ROUTER_TYPE_ID], 'operations': ['view'], 'write_regular_fields': True}],
    [CALLER_GROUP_ID],
)


FINANCE_CLASS: str = 'finance'
# The caller edits servers and writes the 'finance' field class there
FINANCE_GRANTS: AccessGrants = build_grants(
    [{'public_id': 41, 'group_id': CALLER_GROUP_ID, 'role_id': 33, 'scope': '*'}],
    [{'public_id': 33, 'types': [SERVER_TYPE_ID], 'operations': ['view', 'edit'], 'write_regular_fields': False,
      'field_classes': [FINANCE_CLASS]}],
    [CALLER_GROUP_ID],
)


SITE_A: dict[str, int] = {'within': 107}
SITE_B: dict[str, int] = {'within': 108}
ACTIVE: dict[str, Any] = {'field': 'status', 'op': 'equals', 'value': 'active'}
# The caller views and edits routers only within site A (43), views them within site A + active (44) and views
# servers in full (42)
SCOPED_GRANTS: AccessGrants = build_grants(
    [{'public_id': 42, 'group_id': CALLER_GROUP_ID, 'role_id': 34, 'scope': '*'},
     {'public_id': 43, 'group_id': CALLER_GROUP_ID, 'role_id': 35, 'scope': [SITE_A]},
     {'public_id': 44, 'group_id': CALLER_GROUP_ID, 'role_id': 36, 'scope': [ACTIVE, SITE_A]}],
    [{'public_id': 34, 'types': [SERVER_TYPE_ID], 'operations': ['view'], 'write_regular_fields': False},
     {'public_id': 35, 'types': [ROUTER_TYPE_ID], 'operations': ['view', 'edit'], 'write_regular_fields': False},
     {'public_id': 36, 'types': [ROUTER_TYPE_ID], 'operations': ['view'], 'write_regular_fields': False}],
    [CALLER_GROUP_ID],
)


def _role(types: Any, operations: list[str], write_regular_fields: bool = False) -> dict[str, Any]:
    """A scope role as it would be stored"""
    return {'public_id': NEW_ROLE_ID, 'name': 'new', 'types': types, 'operations': operations,
            'write_regular_fields': write_regular_fields, 'field_classes': []}


class TestTypesBeyond:
    """types_beyond"""

    def test_listed_types(self) -> None:
        """Every Type not allowed is beyond - also one no role names"""
        lacking = types_beyond(TypeSet.of([SERVER_TYPE_ID]), TypeSet.of([SERVER_TYPE_ID, ROUTER_TYPE_ID, FREE_TYPE_ID]))

        assert lacking == TypeSet.of([ROUTER_TYPE_ID, FREE_TYPE_ID])

    @pytest.mark.parametrize('allowed, expected', [
        (TypeSet.of([SERVER_TYPE_ID]), TypeSet.everything()),
        (TypeSet.of([SERVER_TYPE_ID, ROUTER_TYPE_ID]), TypeSet.everything()),
        (TypeSet.everything(), TypeSet()),
    ], ids=['one-type-held', 'several-types-held', 'every-type-held'])
    def test_a_role_on_every_type(self, allowed: TypeSet, expected: TypeSet) -> None:
        """Needs every Type"""
        assert types_beyond(allowed, TypeSet.everything()) == expected


class TestBeyondReach:
    """beyond_reach"""

    def test_within_reach(self) -> None:
        """View + edit on servers"""
        assert not beyond_reach(CALLER_GRANTS, _role([SERVER_TYPE_ID], ['view', 'edit']))

    def test_a_type_no_role_names_is_beyond(self) -> None:
        """Held by nobody but the administrators"""
        assert beyond_reach(CALLER_GRANTS, _role([SERVER_TYPE_ID, FREE_TYPE_ID], ['view'])) == [
            f'view on Types [{FREE_TYPE_ID}]']

    def test_an_administrator_reaches_everything(self) -> None:
        """Every operation on every Type, writing fields too"""
        assert not beyond_reach(administrator_grants(), _role('*', ['view', 'create', 'edit', 'delete'],
                                                              write_regular_fields=True))

    def test_an_operation_beyond(self) -> None:
        """Delete on servers, view on routers - each named, in operation order"""
        assert beyond_reach(CALLER_GRANTS, _role([SERVER_TYPE_ID, ROUTER_TYPE_ID], ['delete', 'view'])) == [
            'view on Types [12]', 'delete on Types [11, 12]']

    def test_writing_fields_beyond(self) -> None:
        """Edit on servers is held, writing fields there is not"""
        assert beyond_reach(CALLER_GRANTS, _role([SERVER_TYPE_ID], ['edit'], write_regular_fields=True)) == [
            'writing fields on Types [11]']

    def test_writing_fields_needs_a_writing_operation(self) -> None:
        """A view-only role writes nothing"""
        assert not beyond_reach(CALLER_GRANTS, _role([SERVER_TYPE_ID], ['view'], write_regular_fields=True))

    def test_a_role_on_every_type(self) -> None:
        """Only servers and routers are held"""
        assert beyond_reach(CALLER_GRANTS, _role('*', ['view'])) == ['view on every Type']

    def test_a_field_class_the_caller_does_not_write_is_beyond(self) -> None:
        """The caller edits servers without any field class: a role writing 'finance' there reaches beyond"""
        role = {**_role([SERVER_TYPE_ID], ['edit']), 'field_classes': [FINANCE_CLASS]}

        assert beyond_reach(CALLER_GRANTS, role) == [f"writing the field class '{FINANCE_CLASS}' on Types [11]"]

    def test_a_field_class_the_caller_writes_is_within_reach(self) -> None:
        """Held through the caller's own assignment on the same Type and operation"""
        role = {**_role([SERVER_TYPE_ID], ['edit']), 'field_classes': [FINANCE_CLASS]}

        assert not beyond_reach(FINANCE_GRANTS, role)

    def test_a_field_class_needs_a_writing_operation(self) -> None:
        """A view-only role writes no class"""
        assert not beyond_reach(CALLER_GRANTS, {**_role([SERVER_TYPE_ID], ['view']), 'field_classes': [FINANCE_CLASS]})


class TestOwnReachProblem:
    """own_reach_problem"""

    def test_another_groups_role_is_not_judged(self) -> None:
        """Assigning beyond reach to a group the caller is not in"""
        assert own_reach_problem(CALLER_GRANTS, NEW_ROLE_ID, _role('*', ['delete']), [OTHER_GROUP_ID],
                                 [CALLER_GROUP_ID]) is None

    def test_an_own_group_beyond_reach(self) -> None:
        """Every part named"""
        problem = own_reach_problem(CALLER_GRANTS, NEW_ROLE_ID, _role([ROUTER_TYPE_ID], ['view', 'edit']),
                                    [OTHER_GROUP_ID, CALLER_GROUP_ID], [CALLER_GROUP_ID])

        assert problem == AccessRuleMessage.BEYOND_OWN_REACH.value.format(
            role_id=NEW_ROLE_ID, beyond=ReachPart.SEPARATOR.value.join(['view on Types [12]', 'edit on Types [12]']))

    def test_an_own_group_within_reach(self) -> None:
        """No problem"""
        assert own_reach_problem(CALLER_GRANTS, NEW_ROLE_ID, _role([SERVER_TYPE_ID], ['view']), [CALLER_GROUP_ID],
                                 [CALLER_GROUP_ID]) is None


class TestDelegationProblem:
    """delegation_problem - any group, measured against the delegate's grants together"""

    def test_a_role_within_the_delegates_access(self) -> None:
        """No problem"""
        assert delegation_problem(CALLER_GRANTS, NEW_ROLE_ID, _role([SERVER_TYPE_ID], ['view'])) is None

    def test_a_role_beyond_it_names_every_part(self) -> None:
        """Whatever group it is meant for"""
        problem = delegation_problem(CALLER_GRANTS, NEW_ROLE_ID, _role([ROUTER_TYPE_ID], ['view', 'edit']))

        assert problem == AccessRuleMessage.BEYOND_DELEGATION.value.format(
            role_id=NEW_ROLE_ID, beyond=ReachPart.SEPARATOR.value.join(['view on Types [12]', 'edit on Types [12]']))


class TestWithinAScope:
    """A role the caller holds only within a condition, handed on with a scope carrying it"""

    @pytest.mark.parametrize('scope, within', [
        ([SITE_A], True), ([ACTIVE, SITE_A], True), ('*', False), ([SITE_B], False), ([ACTIVE], False),
    ], ids=['same-condition', 'narrower', 'every-object', 'other-site', 'other-condition'])
    def test_delegation_within_the_scope(self, scope: Any, within: bool) -> None:
        """Contained conditions only - never wider"""
        problem = delegation_problem(SCOPED_GRANTS, NEW_ROLE_ID, _role([ROUTER_TYPE_ID], ['view', 'edit']), scope)

        assert (problem is None) is within

    def test_own_reach_within_the_scope(self) -> None:
        """The same measure for the caller's own group"""
        role = _role([ROUTER_TYPE_ID], ['edit'])

        assert own_reach_problem(SCOPED_GRANTS, NEW_ROLE_ID, role, [CALLER_GROUP_ID], [CALLER_GROUP_ID],
                                 [SITE_A]) is None
        refusal: str = AccessRuleMessage.BEYOND_OWN_REACH.value.format(role_id=NEW_ROLE_ID,
                                                                       beyond=f"edit on Types [{ROUTER_TYPE_ID}]")

        assert own_reach_problem(SCOPED_GRANTS, NEW_ROLE_ID, role, [CALLER_GROUP_ID], [CALLER_GROUP_ID]) == refusal


class TestDelegableScopes:
    """delegable_scopes - the smallest scopes a role may be handed on with"""

    def test_a_role_within_the_unconditional_grants(self) -> None:
        """Any scope"""
        assert delegable_scopes(SCOPED_GRANTS, _role([SERVER_TYPE_ID], ['view'])) == ['*']

    def test_the_smallest_condition_list(self) -> None:
        """Site A alone - site A + active carries it and is left out"""
        assert delegable_scopes(SCOPED_GRANTS, _role([ROUTER_TYPE_ID], ['view'])) == [[SITE_A]]

    def test_a_role_beyond_in_every_scope(self) -> None:
        """Delete is granted nowhere"""
        assert not delegable_scopes(SCOPED_GRANTS, _role([ROUTER_TYPE_ID], ['delete']))
