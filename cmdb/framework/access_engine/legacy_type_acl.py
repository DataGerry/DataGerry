# DATAGERRY - OpenSource Enterprise CMDB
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
The type ACL's own reading, frozen - for the migrations and the equivalence proof only

A type ACL decides nothing: the access engine does, on the scope roles and assignments the type ACL migration
(``updater_20261125``) translated the stored blocks into. The block is no part of a CmdbType any more, and the updater
after the migration removes it from the stored documents. Until then a database upgraded from before the access rules
- and the staging database of an old configuration export - still carries it, and the migration, the older updaters
that rewrote it before (``updater_20261001``, ``updater_20261003``) and the equivalence tests read it the way it was
read when it decided. So that reading is kept here, on the raw stored block, unchanged and never extended:

- the block's keys (``ACL_FIELD``, ``AclKey``, ``ACL_GROUP_KEY_PATTERN``), the switched-off default
  (``default_acl_block``) and the block a stored value reads as (``normalize_stored_acl``)
- the group readers: ``acl_includes``, ``group_key_id``, ``acl_group_ids``, ``granting_group_ids``,
  ``group_permissions`` - each tolerates a missing or malformed block and a key that is no group id
- ``acl_grants_access``: one block, one user's groups, one permission - an absent or switched-off block grants
  everything; a switched-on one grants when any of the groups holds the permission, and no groups grant nothing
- ``build_denied_types_criteria`` (with ``normalize_permissions`` and ``build_group_permissions_path``): the same rule
  as a ``framework.types`` filter selecting the Types the groups may NOT access

No access decision may use them: a tripwire allows the module only in the migration, the updaters and the tests
"""
import re
from collections.abc import Collection
from typing import Any

from cmdb.models.access_model import AccessControlPermission
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

# The key a stored CmdbType carries its block under
ACL_FIELD: str = 'acl'

# A key of the INCLUDES mapping: a CmdbUserGroup public_id, written as the string a JSON / BSON object key is
ACL_GROUP_KEY_PATTERN: str = r'^[1-9][0-9]*$'


class AclKey(BaseStrEnum):
    """
    Keys of a stored ``acl`` block: ACTIVATED switches it on or off; GROUPS nests its INCLUDES mapping of
    ``{group public_id: [permission values]}``
    """
    ACTIVATED = 'activated'
    GROUPS = 'groups'
    INCLUDES = 'includes'


def default_acl_block() -> dict[str, Any]:
    """
    The block of a CmdbType nobody configured access control for - switched off, no group granted anything

    Returns:
        dict[str, Any]: ``{'activated': False, 'groups': {'includes': {}}}``, a new dict on every call
    """
    return {AclKey.ACTIVATED.value: False, AclKey.GROUPS.value: {AclKey.INCLUDES.value: {}}}


def acl_includes(acl: Any) -> dict[Any, Any]:
    """
    The ``includes`` mapping of a raw block

    Args:
        acl (Any): The block as stored

    Returns:
        dict[Any, Any]: The group key -> permissions mapping; empty when the block or any level of it is missing or
            not a document
    """
    groups: Any = acl.get(AclKey.GROUPS.value) if isinstance(acl, dict) else None
    includes: Any = groups.get(AclKey.INCLUDES.value) if isinstance(groups, dict) else None

    return includes if isinstance(includes, dict) else {}


def group_key_id(key: Any) -> int | None:
    """
    A group public_id read out of an ``includes`` key - a positive number without leading zeros, as a string, or the
    int itself

    Args:
        key (Any): The key

    Returns:
        int | None: The public_id; None for a key that is no group id
    """
    if isinstance(key, str) and re.fullmatch(ACL_GROUP_KEY_PATTERN, key):
        return int(key)

    if isinstance(key, int) and not isinstance(key, bool) and key > 0:
        return key

    return None


def acl_group_ids(acl: Any) -> list[int]:
    """
    Every group a block names, whatever it grants

    Args:
        acl (Any): The block as stored

    Returns:
        list[int]: The group public_ids, sorted
    """
    return sorted({group_id for group_id in map(group_key_id, acl_includes(acl)) if group_id is not None})


def granting_group_ids(acl: Any) -> set[int]:
    """
    The groups a block grants at least one permission

    Args:
        acl (Any): The block as stored

    Returns:
        set[int]: The group public_ids whose permission list is not empty
    """
    return {group_id for key, permissions in acl_includes(acl).items()
            if (group_id := group_key_id(key)) is not None and isinstance(permissions, list) and permissions}


def group_permissions(acl: Any) -> dict[int, list[str]]:
    """
    The permission values each group a block names holds, whatever its ``activated`` says

    Args:
        acl (Any): The block as stored

    Returns:
        dict[int, list[str]]: Per group public_id, its string values in stored order; a key that is no group id is
            left out, a permission list that is no list holds nothing, a value that is no string is passed over
    """
    held: dict[int, list[str]] = {}

    for key, permissions in acl_includes(acl).items():
        group_id: int | None = group_key_id(key)

        if group_id is not None:
            listed: list[Any] = permissions if isinstance(permissions, list) else []
            held[group_id] = [permission for permission in listed if isinstance(permission, str)]

    return held


def _permission_values(permissions: Any) -> set[Any]:
    """
    A group's stored permissions as the set of their values - an AccessControlPermission member read as its value

    Args:
        permissions (Any): The stored container

    Returns:
        set[Any]: The values; empty for an empty or missing container
    """
    if not permissions:
        return set()

    return {permission.value if isinstance(permission, AccessControlPermission) else permission
            for permission in permissions}


def _keyed_includes(acl: Any) -> dict[int, Any]:
    """
    The ``includes`` of a block keyed by group id - a key that is no group id left out, as the stored block was read

    Args:
        acl (Any): The block as stored

    Returns:
        dict[int, Any]: Group id -> stored permission container
    """
    groups: Any = (acl.get(AclKey.GROUPS.value) or {}) if isinstance(acl, dict) else {}
    includes: Any = groups.get(AclKey.INCLUDES.value) if isinstance(groups, dict) else None

    if not isinstance(includes, dict):
        return {}

    return {group_id: permissions for key, permissions in includes.items()
            if (group_id := group_key_id(key)) is not None}


def normalize_stored_acl(acl: Any) -> dict[str, Any]:
    """
    The complete block a stored value reads as: a value that is no document reads as the default, a missing or null
    ``activated`` as False (a non-boolean by its truthiness), a missing or null ``groups`` / ``includes`` as no group;
    group keys written as strings, each permission container as a sorted list of its values

    Args:
        acl (Any): The stored ``acl`` value, whatever its shape

    Returns:
        dict[str, Any]: The complete block, ``activated`` a real boolean
    """
    if not isinstance(acl, dict):
        return default_acl_block()

    return {
        AclKey.ACTIVATED.value: bool(acl.get(AclKey.ACTIVATED.value, False)),
        AclKey.GROUPS.value: {AclKey.INCLUDES.value: {
            str(group_id): sorted(_permission_values(permissions))
            for group_id, permissions in _keyed_includes(acl).items()
        }},
    }


def acl_grants_access(
        acl: Any,
        group_ids: Collection[int],
        permission: AccessControlPermission) -> bool:
    """
    Decides whether one stored block grants a user's groups a permission

    The single expression of the opt-in rule: a block that is absent, or present but not activated, grants
    everything. Only an activated block is consulted, and that decision fails closed: it grants when any of the
    groups holds the permission (the union of their entries), and no groups grant nothing - the reading
    ``build_denied_types_criteria`` has for a listing

    Args:
        acl (Any): The stored ``acl`` block of the CmdbType being accessed; None or no document when it has none
        group_ids (Collection[int]): public_ids of the CmdbUserGroups the requesting user belongs to
        permission (AccessControlPermission): The permission one of the groups must hold

    Returns:
        bool: True when access is granted
    """
    if not isinstance(acl, dict) or not acl.get(AclKey.ACTIVATED.value, False):
        return True

    includes: dict[int, Any] = _keyed_includes(acl)

    return any(permission.value in includes.get(int(group_id), ()) for group_id in group_ids)


def build_group_permissions_path(group_id: int) -> str:
    """
    Builds the dotted path to one group's permission list inside a stored CmdbType's ACL

    Args:
        group_id (int): public_id of the CmdbUserGroup

    Returns:
        str: The path, e.g. `acl.groups.includes.1`
    """
    return (
        f'{ACL_FIELD}'
        f'.{AclKey.GROUPS.value}'
        f'.{AclKey.INCLUDES.value}'
        f'.{group_id}'
    )


def normalize_permissions(
        permission: AccessControlPermission | list[AccessControlPermission]) -> list[AccessControlPermission]:
    """
    Accepts one permission or several and answers the list form, de-duplicated in the given order

    The single-permission form is the special case of the list form, so every caller of the rule can
    pass either and only this function has to know the difference

    Args:
        permission (AccessControlPermission | list[AccessControlPermission]): One permission, or the
            permissions that must **all** be held

    Raises:
        ValueError: When the list is empty. An empty `$all` matches no document at all, so an empty
            permission list would deny every ACL-carrying type rather than restrict nothing - a
            silently wrong answer, not a harmless one

    Returns:
        list[AccessControlPermission]: The permissions, in order, without repeats
    """
    permissions = [permission] if isinstance(permission, AccessControlPermission) else list(permission)

    if not permissions:
        raise ValueError('At least one AccessControlPermission is required to build an ACL criteria!')

    return list(dict.fromkeys(permissions))


def build_denied_types_criteria(
        group_ids: Collection[int],
        permission: AccessControlPermission | list[AccessControlPermission]) -> dict[str, Any]:
    """
    Builds the `framework.types` filter selecting the CmdbTypes a user's groups may NOT access

    A type is denied when it carries an ACL, that ACL is switched **on**, and the groups taken together lack a
    required permission: some permission is listed by none of the groups. Everything else passes: no `acl` key, an
    `acl` that is switched off, and groups that between them hold every required permission.

    **"Switched on" is `activated: true`, and nothing else.** The type write schema stores the flag only as a
    boolean, and `updater_20261001` rewrote every older non-boolean value to the boolean the model reads it as -
    so an equality test is the model's reading exactly: an `acl` with no `activated` key, or a null one, is off
    here as it is in `acl_grants_access` (which defaults the flag to
    False), and a single object read and a listing cannot disagree on a type

    **The groups combine.** A user in several groups holds the union of their entries, the same reading the rights
    have (`EffectiveRights`). So the rule is per permission: one `$nor` over the groups' entries matches a type no
    group lists that permission for - a missing entry included, since an equality test on an array field matches
    only an array holding the value. The type is denied when that is true for **any** required permission (`$or`)

    **Several permissions mean ALL of them** - held between the groups. Asking for `[READ, CREATE]` denies groups
    that hold only READ; one group holding READ and another CREATE pass. With a single group this is the
    conjunction the Angular `getAclFilter` has always applied to an array

    **No groups grant nothing**: an empty collection denies every activated ACL (fail closed) - and an empty `$nor`
    is not a query MongoDB accepts. A stored user always has at least one group

    Permissions are compared against `permission.value` because that is what a stored ACL holds: the
    permission's string value, which is also what the Angular ACL editor writes

    Args:
        group_ids (Collection[int]): public_ids of the CmdbUserGroups the request is made for - the user's
            ``group_ids``
        permission (AccessControlPermission | list[AccessControlPermission]): The permission, or
            every permission, the groups must hold between them

    Raises:
        ValueError: When an empty permission list is given (see `normalize_permissions`)

    Returns:
        dict[str, Any]: The criteria for a `framework.types` query
    """
    activated_path = f'{ACL_FIELD}.{AclKey.ACTIVATED.value}'
    required = [entry.value for entry in normalize_permissions(permission)]
    groups: list[int] = sorted({int(group_id) for group_id in group_ids})

    if not groups:
        return {activated_path: True}

    missing_permission: list[dict[str, Any]] = [
        {'$nor': [{build_group_permissions_path(group_id): required_value} for group_id in groups]}
        for required_value in required
    ]

    return {
        '$and': [
            {activated_path: True},
            missing_permission[0] if len(missing_permission) == 1 else {'$or': missing_permission},
        ]
    }
