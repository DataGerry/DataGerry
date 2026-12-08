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
Database update 20261209: scope conditions naming the object's own keys

A scope condition may compare the object's own keys ``author_id``, ``editor_id``, ``creation_time`` and
``last_edit_time`` - reserved names: from this release on such a condition compares the object's key, never a Type
field of that name. A stored condition written for a Type field of one of these names now means the object's key.

This update writes nothing. It lists every assignment whose scope compares one of the four names while a Type of its
role carries a field of that name - a warning in the log naming the assignments and the names, so an administrator can
check them. Re-run safe: it only reads
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
ASSIGNMENT_COLLECTION: str = 'access.assignments'
ROLE_COLLECTION: str = 'access.scopeRoles'
TYPE_COLLECTION: str = 'framework.types'
PUBLIC_ID_FIELD: str = 'public_id'
SCOPE_FIELD: str = 'scope'
ROLE_ID_FIELD: str = 'role_id'
ROLE_TYPES_FIELD: str = 'types'
EVERY_TYPE: str = '*'
CONDITION_FIELD: str = 'field'
TYPE_FIELDS_FIELD: str = 'fields'
FIELD_NAME_FIELD: str = 'name'
RESERVED_NAMES: tuple[str, ...] = ('author_id', 'editor_id', 'creation_time', 'last_edit_time')
CONDITION_NAME_PATH: str = f'{SCOPE_FIELD}.{CONDITION_FIELD}'
TYPE_FIELD_NAME_PATH: str = f'{TYPE_FIELDS_FIELD}.{FIELD_NAME_FIELD}'


def reserved_names_compared(scope: Any) -> set[str]:
    """
    The reserved names a stored scope compares

    Args:
        scope (Any): The stored scope - ``'*'`` or a condition list

    Returns:
        set[str]: The names; empty for ``'*'`` or anything that is no list
    """
    if not isinstance(scope, list):
        return set()

    return {block[CONDITION_FIELD] for block in scope
            if isinstance(block, dict) and block.get(CONDITION_FIELD) in RESERVED_NAMES}


def carried_names(role_types: Any, carriers: dict[int, set[str]]) -> set[str]:
    """
    The reserved names a field of one of a role's Types carries

    Args:
        role_types (Any): The role's ``types`` - a list of ids or ``'*'``
        carriers (dict[int, set[str]]): Per Type id carrying a reserved name, those names

    Returns:
        set[str]: The names some Type of the role carries as a field
    """
    if role_types == EVERY_TYPE:
        return set().union(*carriers.values())

    if not isinstance(role_types, list):
        return set()

    return set().union(*(carriers.get(type_id, set()) for type_id in role_types))


def shadowed_assignments(assignments: list[dict[str, Any]], role_types: dict[int, Any],
                         carriers: dict[int, set[str]]) -> dict[int, list[str]]:
    """
    The assignments comparing a reserved name a Type of their role carries as a field

    Args:
        assignments (list[dict[str, Any]]): The stored assignments comparing a reserved name
        role_types (dict[int, Any]): Each role's ``types``, by role id
        carriers (dict[int, set[str]]): Per Type id carrying a reserved name, those names

    Returns:
        dict[int, list[str]]: The names, sorted, by assignment id
    """
    found: dict[int, list[str]] = {}

    for assignment in assignments:
        names: set[str] = reserved_names_compared(assignment.get(SCOPE_FIELD)) & carried_names(
            role_types.get(assignment.get(ROLE_ID_FIELD)), carriers)

        if names:
            found[assignment[PUBLIC_ID_FIELD]] = sorted(names)

    return found

# ---------------------------------------------- Update20261209 - CLASS ---------------------------------------------- #

class Update20261209(BaseDatabaseUpdate):
    """
    Lists the assignments whose conditions on a reserved name were written for a Type field of that name

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261209


    def description(self) -> str:
        return "Lists scope conditions on author, editor, creation or edit time a Type field shares the name of"


    def start_update(self) -> None:
        """
        Reads the assignments comparing a reserved name, their roles and the Types carrying such a field, logs the
        assignments concerned, then bumps the version

        Raises:
            UpdaterException: If a read fails, or the version cannot be written
        """
        try:
            assignments: list[dict[str, Any]] = list(self.dbm.get_collection(ASSIGNMENT_COLLECTION, self.db_name).find(
                {CONDITION_NAME_PATH: {'$in': list(RESERVED_NAMES)}},
                {PUBLIC_ID_FIELD: 1, ROLE_ID_FIELD: 1, SCOPE_FIELD: 1}))

            if assignments:
                self._log_shadowed(assignments)

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err


    def _log_shadowed(self, assignments: list[dict[str, Any]]) -> None:
        """
        Reads the assignments' roles and the Types carrying a reserved name, and logs the assignments concerned

        Args:
            assignments (list[dict[str, Any]]): The assignments comparing a reserved name
        """
        role_ids: list[int] = sorted({assignment.get(ROLE_ID_FIELD) for assignment in assignments
                                      if isinstance(assignment.get(ROLE_ID_FIELD), int)})
        role_types: dict[int, Any] = {
            role[PUBLIC_ID_FIELD]: role.get(ROLE_TYPES_FIELD)
            for role in self.dbm.get_collection(ROLE_COLLECTION, self.db_name).find(
                {PUBLIC_ID_FIELD: {'$in': role_ids}}, {PUBLIC_ID_FIELD: 1, ROLE_TYPES_FIELD: 1})}
        carriers: dict[int, set[str]] = {
            a_type[PUBLIC_ID_FIELD]: {field.get(FIELD_NAME_FIELD) for field in a_type.get(TYPE_FIELDS_FIELD) or []
                                      if isinstance(field, dict) and field.get(FIELD_NAME_FIELD) in RESERVED_NAMES}
            for a_type in self.dbm.get_collection(TYPE_COLLECTION, self.db_name).find(
                {TYPE_FIELD_NAME_PATH: {'$in': list(RESERVED_NAMES)}}, {PUBLIC_ID_FIELD: 1, TYPE_FIELDS_FIELD: 1})}

        for assignment_id, names in sorted(shadowed_assignments(assignments, role_types, carriers).items()):
            LOGGER.warning("[updater_20261209] Assignment %s compares %s - a Type of its role has a field of that "
                           "name; the condition now compares the object's own key", assignment_id, names)
