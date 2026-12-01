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
Unit tests for cmdb.framework.access_engine.legacy_type_acl - the type ACL's own reading, frozen

The group path, the permission list, the ``framework.types`` filter of the Types the groups may NOT access, and the
decision on one block (``acl_grants_access``): absent or switched off grants everything, switched on grants the union of
the groups' entries, no groups grant nothing
"""
from typing import Any

import pytest

from cmdb.framework.access_engine.legacy_type_acl import (
    AclKey,
    acl_grants_access,
    build_denied_types_criteria,
    build_group_permissions_path,
    default_acl_block,
    normalize_permissions,
    normalize_stored_acl,
)
from cmdb.models.access_model import AccessControlPermission
# -------------------------------------------------------------------------------------------------------------------- #

# "no stages at all" is the contract for an unrestricted group, so these assert the exact empty list
# rather than falsiness - a None slipping through would break every caller that splices the result
# pylint: disable=use-implicit-booleaness-not-comparison

GROUP_ID: int = 7
OTHER_GROUP_ID: int = 3
GROUPS: list[int] = [GROUP_ID]
THIRD_GROUP_ID: int = 9


# -------------------------------------------------------------------------------------------------------------------- #
#                                          build_group_permissions_path                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class TestBuildGroupPermissionsPath:
    """The dotted path addressing one group's permission list inside a stored type's ACL."""

    def test_path_shape(self) -> None:
        """The path walks acl -> groups -> includes -> <group_id>."""
        assert build_group_permissions_path(GROUP_ID) == f'acl.groups.includes.{GROUP_ID}'

    def test_group_id_is_interpolated(self) -> None:
        """A different group addresses a different key."""
        assert build_group_permissions_path(1).endswith('.1')


# -------------------------------------------------------------------------------------------------------------------- #
#                                           build_denied_types_criteria                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class TestBuildDeniedTypesCriteria:
    """The framework.types filter selecting the types a user's groups may not access."""

    @staticmethod
    def _clauses() -> list[dict[str, Any]]:
        """The two $and clauses of the criteria."""
        return build_denied_types_criteria(GROUPS, AccessControlPermission.READ)['$and']

    def test_only_an_activated_acl_can_deny(self) -> None:
        """
        Only `activated: true` denies - a type with no ACL, one switched off, one carrying no `activated` key
        or a null one is never denied

        That is the model's reading (`AccessControlList.from_data` defaults the flag to False). The flag is
        stored as a boolean only, so an equality test is that reading exactly and a listing and a single object
        read never disagree on the same stored document.
        """
        assert {'acl.activated': True} in self._clauses()

    def test_negates_the_permission_check(self) -> None:
        """The group is denied unless its list carries the permission, via $nor over an equality on the array"""
        expected = {'$nor': [{f'acl.groups.includes.{GROUP_ID}': 'READ'}]}

        assert expected in self._clauses()

    def test_uses_the_permission_string_value(self) -> None:
        """A stored ACL holds permission strings, so the query must compare against .value."""
        criteria = build_denied_types_criteria(GROUPS, AccessControlPermission.UPDATE)

        assert criteria['$and'][1]['$nor'][0][f'acl.groups.includes.{GROUP_ID}'] == 'UPDATE'

    @pytest.mark.parametrize('permission', list(AccessControlPermission))
    def test_every_permission_builds_a_criteria(self, permission: AccessControlPermission) -> None:
        """Each of the four permissions produces a well-formed two-clause criteria."""
        assert len(build_denied_types_criteria(GROUPS, permission)['$and']) == 2


# -------------------------------------------------------------------------------------------------------------------- #
#                                the user-facing functions delegate to the access engine                               #
# -------------------------------------------------------------------------------------------------------------------- #
# ------------------------------------------------ normalize_permissions --------------------------------------------- #

def test_normalize_permissions_wraps_a_single_permission() -> None:
    """The single form is the special case of the list form, so only this function knows the difference."""
    assert normalize_permissions(AccessControlPermission.READ) == [AccessControlPermission.READ]


def test_normalize_permissions_keeps_a_list_in_order() -> None:
    """The order survives, so a built criteria is stable and comparable."""
    asked = [AccessControlPermission.READ, AccessControlPermission.CREATE]

    assert normalize_permissions(asked) == asked


def test_normalize_permissions_drops_repeats() -> None:
    """`?acl=READ,READ` is the same question asked once."""
    asked = [AccessControlPermission.READ, AccessControlPermission.CREATE, AccessControlPermission.READ]

    assert normalize_permissions(asked) == [AccessControlPermission.READ, AccessControlPermission.CREATE]


def test_normalize_permissions_refuses_an_empty_list() -> None:
    """
    An empty `$all` matches no document at all

    So an empty permission list would deny every ACL-carrying type rather than restrict nothing - a
    silently wrong answer that still returns 200.
    """
    with pytest.raises(ValueError):
        normalize_permissions([])


# ------------------------------------------- criteria over several permissions -------------------------------------- #

def test_denied_criteria_requires_all_of_several_permissions() -> None:
    """Denied when ANY permission is missing - so all of them are required, the Angular getAclFilter reading"""
    criteria = build_denied_types_criteria(
        GROUPS, [AccessControlPermission.READ, AccessControlPermission.CREATE],
    )

    assert criteria['$and'][1] == {'$or': [
        {'$nor': [{build_group_permissions_path(GROUP_ID): 'READ'}]},
        {'$nor': [{build_group_permissions_path(GROUP_ID): 'CREATE'}]},
    ]}


def test_denied_criteria_for_one_permission_needs_no_or() -> None:
    """A single permission is the plain two-clause criteria"""
    assert build_denied_types_criteria(GROUPS, AccessControlPermission.READ) == {
        '$and': [
            {'acl.activated': True},
            {'$nor': [{build_group_permissions_path(GROUP_ID): 'READ'}]},
        ]
    }


# ---------------------------------------------- criteria over several groups ---------------------------------------- #

def test_denied_criteria_asks_every_group_for_the_permission() -> None:
    """A permission is missing only when no group lists it - one $nor over every group's entry, in id order"""
    criteria = build_denied_types_criteria([GROUP_ID, OTHER_GROUP_ID], AccessControlPermission.READ)

    assert criteria['$and'][1] == {'$nor': [
        {build_group_permissions_path(OTHER_GROUP_ID): 'READ'},
        {build_group_permissions_path(GROUP_ID): 'READ'},
    ]}


def test_denied_criteria_combines_the_groups_per_permission() -> None:
    """Several groups and permissions: each permission may come from a different group (the union)"""
    criteria = build_denied_types_criteria(
        [GROUP_ID, OTHER_GROUP_ID], [AccessControlPermission.READ, AccessControlPermission.CREATE],
    )

    assert criteria['$and'][1] == {'$or': [
        {'$nor': [{build_group_permissions_path(group): permission} for group in (OTHER_GROUP_ID, GROUP_ID)]}
        for permission in ('READ', 'CREATE')
    ]}


def test_denied_criteria_reads_each_group_once() -> None:
    """Repeated and string ids are one int entry each"""
    assert build_denied_types_criteria([GROUP_ID, str(GROUP_ID), GROUP_ID], AccessControlPermission.READ) == \
        build_denied_types_criteria(GROUPS, AccessControlPermission.READ)


def test_no_groups_deny_every_activated_acl() -> None:
    """Fail closed - and no empty $nor, which MongoDB refuses"""
    assert build_denied_types_criteria([], AccessControlPermission.READ) == {'acl.activated': True}


def _acl_data(activated: bool, includes: dict | None = None) -> dict[str, Any]:
    """Builds a stored-shape ACL document."""
    return {AclKey.ACTIVATED.value: activated, AclKey.GROUPS.value: {AclKey.INCLUDES.value: includes or {}}}


def _acl(activated: bool, includes: dict | None = None) -> dict[str, Any]:
    """Builds a stored-shape ACL - the raw block the frozen reading takes."""
    return _acl_data(activated, includes)


# ---------------------------------------------------- acl_grants_access --------------------------------------------- #

class TestAclGrantsAccess:
    """The type ACL's own frozen reading of the opt-in rule."""

    def test_no_acl_grants(self) -> None:
        """None is the shape a CmdbType that was never given an ACL carries."""
        assert acl_grants_access(None, [GROUP_ID], AccessControlPermission.READ) is True

    def test_a_deactivated_acl_grants(self) -> None:
        """The switch is consulted before the groups are."""
        assert acl_grants_access(_acl(activated=False), [GROUP_ID], AccessControlPermission.READ) is True

    def test_an_activated_acl_decides_per_group(self) -> None:
        """Only the requesting group's own entry is read."""
        acl = _acl(activated=True, includes={str(GROUP_ID): ['READ']})

        assert acl_grants_access(acl, [GROUP_ID], AccessControlPermission.READ) is True
        assert acl_grants_access(acl, [OTHER_GROUP_ID], AccessControlPermission.READ) is False

    def test_an_activated_acl_without_the_permission_denies(self) -> None:
        """A group entry that exists but lacks the permission is still a denial."""
        acl = _acl(activated=True, includes={str(GROUP_ID): ['READ']})

        assert acl_grants_access(acl, [GROUP_ID], AccessControlPermission.DELETE) is False

    def test_one_granting_group_is_enough(self) -> None:
        """The groups combine: a user in a denied and a granted group is granted"""
        acl = _acl(activated=True, includes={str(GROUP_ID): ['READ']})

        assert acl_grants_access(acl, [OTHER_GROUP_ID, GROUP_ID], AccessControlPermission.READ) is True

    def test_no_granting_group_denies(self) -> None:
        """Several groups none of which holds the permission are still denied"""
        acl = _acl(activated=True, includes={str(GROUP_ID): ['READ'], str(OTHER_GROUP_ID): ['CREATE']})

        assert acl_grants_access(acl, [OTHER_GROUP_ID, THIRD_GROUP_ID], AccessControlPermission.READ) is False

    def test_no_groups_deny_an_activated_acl(self) -> None:
        """Fail closed - the listing criteria's reading"""
        assert acl_grants_access(_acl(activated=True), [], AccessControlPermission.READ) is False

    def test_no_groups_still_pass_a_deactivated_acl(self) -> None:
        """The switch is consulted first"""
        assert acl_grants_access(_acl(activated=False), [], AccessControlPermission.READ) is True


# ------------------------------------------------ default + normalize ----------------------------------------------- #

COMPLETE_DEFAULT: dict[str, Any] = {AclKey.ACTIVATED.value: False, AclKey.GROUPS.value: {AclKey.INCLUDES.value: {}}}
GRANTED_INCLUDES: dict[str, list[str]] = {str(GROUP_ID): ['READ', 'UPDATE']}
UNKNOWN_GROUP_ID: int = 99


class TestDefaultBlock:
    """The one spelling of the default block."""

    def test_is_switched_off_and_grants_no_group(self) -> None:
        """The complete block, nothing granted"""
        assert default_acl_block() == COMPLETE_DEFAULT

    def test_is_a_new_dict_on_every_call(self) -> None:
        """A caller may modify its copy without touching the next one's"""
        first = default_acl_block()
        first[AclKey.GROUPS.value][AclKey.INCLUDES.value]['1'] = ['READ']

        assert default_acl_block() == COMPLETE_DEFAULT


class TestNormalizeStored:
    """The complete block a stored value reads as - what updater_20261003 writes back."""

    @pytest.mark.parametrize('stored', [None, 'on', 7, ['READ']], ids=['null', 'string', 'number', 'list'])
    def test_a_value_that_is_no_document_is_the_default(self, stored: Any) -> None:
        """Nothing to read: the default"""
        assert normalize_stored_acl(stored) == COMPLETE_DEFAULT

    @pytest.mark.parametrize('stored', [
        {},
        {AclKey.ACTIVATED.value: False},
        {AclKey.ACTIVATED.value: None},
        {AclKey.ACTIVATED.value: False, AclKey.GROUPS.value: None},
        {AclKey.ACTIVATED.value: False, AclKey.GROUPS.value: {}},
        {AclKey.ACTIVATED.value: False, AclKey.GROUPS.value: {AclKey.INCLUDES.value: None}},
    ], ids=['empty', 'no-groups', 'null-activated', 'null-groups', 'no-includes', 'null-includes'])
    def test_every_incomplete_switched_off_shape_is_the_default(self, stored: dict[str, Any]) -> None:
        """The shapes older types carry: all read as off with no group, so all become the default block"""
        assert normalize_stored_acl(stored) == COMPLETE_DEFAULT

    def test_groups_without_activated_keep_their_groups_and_read_off(self) -> None:
        """Groups but no switch: the groups stay, the switch is the False it reads as"""
        stored = {AclKey.GROUPS.value: {AclKey.INCLUDES.value: GRANTED_INCLUDES}}

        assert normalize_stored_acl(stored) == {
            AclKey.ACTIVATED.value: False,
            AclKey.GROUPS.value: {AclKey.INCLUDES.value: GRANTED_INCLUDES},
        }

    def test_a_complete_activated_block_is_unchanged(self) -> None:
        """Nothing to repair"""
        stored = {AclKey.ACTIVATED.value: True, AclKey.GROUPS.value: {AclKey.INCLUDES.value: GRANTED_INCLUDES}}

        assert normalize_stored_acl(stored) == stored

    def test_keys_are_strings_and_lists_sorted_and_a_non_group_key_dropped(self) -> None:
        """The stored form: int keys written as strings, permissions sorted, a key that is no group id left out"""
        stored = {AclKey.ACTIVATED.value: True,
                  AclKey.GROUPS.value: {AclKey.INCLUDES.value: {GROUP_ID: ['UPDATE', 'READ'], 'x': ['READ']}}}

        assert normalize_stored_acl(stored)[AclKey.GROUPS.value][AclKey.INCLUDES.value] == {
            str(GROUP_ID): ['READ', 'UPDATE']}

    @pytest.mark.parametrize(('stored', 'expected'), [('yes', True), (1, True), (0, False), ('', False)])
    def test_a_non_boolean_switch_becomes_the_boolean_it_reads_as(self, stored: Any, expected: bool) -> None:
        """The single read's truthiness"""
        assert normalize_stored_acl({AclKey.ACTIVATED.value: stored})[AclKey.ACTIVATED.value] is expected

    @pytest.mark.parametrize('stored', [
        {AclKey.ACTIVATED.value: False},
        {AclKey.GROUPS.value: {AclKey.INCLUDES.value: GRANTED_INCLUDES}},
        {AclKey.ACTIVATED.value: True, AclKey.GROUPS.value: {AclKey.INCLUDES.value: GRANTED_INCLUDES}},
        {AclKey.ACTIVATED.value: True, AclKey.GROUPS.value: None},
    ], ids=['off-no-groups', 'groups-no-switch', 'on-with-groups', 'on-null-groups'])
    def test_no_access_decision_changes(self, stored: dict[str, Any]) -> None:
        """For every group and permission the normalized block grants exactly what the stored one did"""
        normalized = normalize_stored_acl(stored)

        for group_id in [GROUP_ID, OTHER_GROUP_ID, UNKNOWN_GROUP_ID]:
            for permission in AccessControlPermission:
                assert acl_grants_access(stored, [group_id], permission) == \
                    acl_grants_access(normalized, [group_id], permission)
