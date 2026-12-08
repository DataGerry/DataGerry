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
Unit tests: the translated type ACLs, read as the release the ACL was replaced in, decide exactly as the type ACLs do

For generated scenarios (see tests/utils/type_acl_scenarios.py), every membership of up to three existing groups and
every permission list: each Type's answer of the type ACL (its own frozen reading ``acl_grants_access`` on the
stored ``acl``, every permission held) equals the frozen reading of the translated roles and assignments
(``translated_allows`` - a Type no translated role names is open, the administrators not exempt), the reading the
migration's self-check (``acl_differences``) judges by; an object of a gone Type passes both. Today's engine denies by
default and is deliberately not compared. A user still carrying a deleted group is the one intended difference (E7):
the translation answers as the type ACL does for the user without that group
"""
from typing import Any

import pytest

from cmdb.framework.access_engine import (
    PERMISSION_OPERATIONS,
    AccessGrants,
    TypeSet,
    assemble_grants,
    assignment_documents,
    role_documents,
    translate_type_acls,
)
from cmdb.framework.access_engine.access_grants import grant_entries
from cmdb.framework.access_engine.type_acl_migration import translated_allows
from cmdb.models.access_model import AccessControlPermission
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine.legacy_type_acl import ACL_FIELD, acl_grants_access
from tests.utils.type_acl_scenarios import (
    EXISTING_GROUP_IDS,
    GONE_GROUP_ID,
    OPERATOR_GROUP_ID,
    PERMISSION_LISTS,
    USER_GROUP_SETS,
    scenario,
)
# -------------------------------------------------------------------------------------------------------------------- #

SCENARIO_COUNT: int = 150
TYPE_IDS: list[int] = [9901, 9902, 9903, 9904, 9905, 9906]
GONE_TYPE_ID: int = 9999
FIRST_ROLE_ID: int = 1
FIRST_ASSIGNMENT_ID: int = 1
MAX_REPORTED: int = 10


def _user(group_ids: tuple[int, ...]) -> CmdbUser:
    """A user in the given groups"""
    return CmdbUser(public_id=9941, user_name='equivalence', active=True, group_ids=list(group_ids))


def _engine_documents(types: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The scenario's type ACLs translated and numbered: (roles, assignments)"""
    roles = translate_type_acls(types, EXISTING_GROUP_IDS, ADMIN_GROUP_ID)

    return (role_documents(roles, FIRST_ROLE_ID),
            assignment_documents(roles, FIRST_ROLE_ID, FIRST_ASSIGNMENT_ID))


def _acl_allows(type_document: dict[str, Any], user: CmdbUser, permissions: list[AccessControlPermission]) -> bool:
    """
    The type ACL's answer, read by its own frozen rule - not through the access helpers, which ask the engine

    Args:
        type_document (dict[str, Any]): The CmdbType document; a missing ``acl`` grants everything
        user (CmdbUser): The user whose groups are judged
        permissions (list[AccessControlPermission]): Every permission that must be held

    Returns:
        bool: True when the type ACL grants every permission
    """
    return all(acl_grants_access(type_document.get(ACL_FIELD), user.group_ids, permission)
               for permission in permissions)


class _Translation:
    """The translated roles and assignments of one scenario, read by the frozen rule"""

    def __init__(self, roles: list[dict[str, Any]], assignments: list[dict[str, Any]]) -> None:
        self.roles_by_id: dict[int, dict[str, Any]] = {role['public_id']: role for role in roles}
        self.assignments: list[dict[str, Any]] = assignments
        self.restricted: TypeSet = TypeSet.union_of(TypeSet.from_role_types(role['types']) for role in roles)

    def grants(self, group_ids: tuple[int, ...]) -> AccessGrants:
        """The grants of a user in the groups - no administrator exemption"""
        return assemble_grants(grant_entries(self.assignments, self.roles_by_id, group_ids))

    def allows(self, grants: AccessGrants, permissions: list[AccessControlPermission], type_id: int) -> bool:
        """Every permission held on the Type"""
        return all(translated_allows(grants, self.restricted, PERMISSION_OPERATIONS[permission], type_id)
                   for permission in permissions)


def _mismatches(types: list[dict[str, Any]], translation: _Translation, grants: AccessGrants,
                user: CmdbUser) -> list[str]:
    """Every answer of the translation that differs from the type ACL's, for one user"""
    found: list[str] = []

    for permissions in PERMISSION_LISTS:
        names: list[str] = [permission.value for permission in permissions]

        for type_document in types:
            if _acl_allows(type_document, user, permissions) != translation.allows(grants, permissions,
                                                                                    type_document['public_id']):
                found.append(f"type {type_document['public_id']} {names} groups {user.group_ids}")

        if not translation.allows(grants, permissions, GONE_TYPE_ID):
            found.append(f'gone type {names} groups {user.group_ids}')

    return found


@pytest.mark.parametrize('number', range(SCENARIO_COUNT))
def test_the_engine_decides_as_the_type_acl(number: int) -> None:
    """Every membership, every permission list, every Type"""
    types: list[dict[str, Any]] = scenario(number, TYPE_IDS)
    translation: _Translation = _Translation(*_engine_documents(types))
    found: list[str] = []

    for group_ids in USER_GROUP_SETS:
        found += _mismatches(types, translation, translation.grants(group_ids), _user(group_ids))

    assert not found, f'scenario {number}: {found[:MAX_REPORTED]}'


def test_a_deleted_group_is_the_one_difference() -> None:
    """A user still carrying a gone group: the translation answers as the type ACL for the user without it - and the
    two differ somewhere, so the case is really exercised"""
    with_gone: tuple[int, ...] = (OPERATOR_GROUP_ID, GONE_GROUP_ID)
    differs: int = 0

    for number in range(SCENARIO_COUNT):
        types: list[dict[str, Any]] = scenario(number, TYPE_IDS)
        translation: _Translation = _Translation(*_engine_documents(types))
        grants: AccessGrants = translation.grants(with_gone)

        assert not _mismatches(types, translation, grants, _user((OPERATOR_GROUP_ID,))), f'scenario {number}'
        differs += len(_mismatches(types, translation, grants, _user(with_gone)))

    assert differs
