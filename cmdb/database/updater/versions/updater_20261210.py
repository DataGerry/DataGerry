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
Database update 20261210: deny by default

From this release on a Type allows nothing to a user outside the administrator group unless an assignment of one of
the user's groups names it. Before, a Type no assigned scope role named was open to everyone - those Types are now
visible to the administrators only, until assignments name them. The administrator group holds every access without an
assignment, so its own assignments grant nothing any more.

This update writes nothing (the switch is deliberate). It logs what an administrator has to configure:

- the formerly open Types with their object counts - the person and person group Types first, since without a view
  grant on them the person names and pickers stay empty for everyone but the administrators
- the assignments granting to the administrator group - kept, but without effect
- the active webhooks whose owner is not an administrator - their deliveries skip every object the owner may not view

Re-run safe: it only reads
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
OBJECT_COLLECTION: str = 'framework.objects'
WEBHOOK_COLLECTION: str = 'framework.webhooks'
USER_COLLECTION: str = 'management.users'
PUBLIC_ID_FIELD: str = 'public_id'
ROLE_ID_FIELD: str = 'role_id'
GROUP_ID_FIELD: str = 'group_id'
ROLE_TYPES_FIELD: str = 'types'
TYPE_LABEL_FIELD: str = 'label'
TYPE_NAME_FIELD: str = 'name'
SPECIAL_TYPE_FIELD: str = 'special_type'
OBJECT_TYPE_FIELD: str = 'type_id'
WEBHOOK_ACTIVE_FIELD: str = 'active'
WEBHOOK_OWNER_FIELD: str = 'owner_id'
USER_GROUPS_FIELD: str = 'group_ids'
EVERY_TYPE: str = '*'
ADMIN_GROUP_ID: int = 1
PERSON_MARKERS: tuple[str, ...] = ('PERSON', 'PERSON_GROUP')
COUNT_FIELD: str = 'count'


def formerly_open_type_ids(type_ids: list[int], assigned_role_types: list[Any]) -> list[int]:
    """
    The Types no assigned scope role named - open to everyone before this release

    Args:
        type_ids (list[int]): Every Type's public_id
        assigned_role_types (list[Any]): The ``types`` of every role some assignment grants - id lists or ``'*'``

    Returns:
        list[int]: The Types, ascending; none when a role names every Type
    """
    named: set[int] = set()

    for role_types in assigned_role_types:
        if role_types == EVERY_TYPE:
            return []

        if isinstance(role_types, list):
            named.update(type_id for type_id in role_types if isinstance(type_id, int))

    return sorted(type_id for type_id in type_ids if type_id not in named)


def persons_first(open_types: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The formerly open Types in the order the log names them: the person and person group Types first, then the rest,
    each part ascending by id

    Args:
        open_types (list[dict[str, Any]]): The Types (``public_id``, ``special_type``)

    Returns:
        list[dict[str, Any]]: The same Types, ordered
    """
    return sorted(open_types, key=lambda a_type: (a_type.get(SPECIAL_TYPE_FIELD) not in PERSON_MARKERS,
                                                  a_type[PUBLIC_ID_FIELD]))


def type_line(a_type: dict[str, Any], counts: dict[int, int]) -> str:
    """
    One formerly open Type as the log names it

    Args:
        a_type (dict[str, Any]): The Type (``public_id``, ``label``, ``name``, ``special_type``)
        counts (dict[int, int]): The object count per Type id

    Returns:
        str: ``<id> '<label>' (<n> objects)``, the person marker added for a person Type
    """
    type_id: int = a_type[PUBLIC_ID_FIELD]
    label: Any = a_type.get(TYPE_LABEL_FIELD) or a_type.get(TYPE_NAME_FIELD)
    marker: Any = a_type.get(SPECIAL_TYPE_FIELD)
    person: str = f" [{marker}]" if marker in PERSON_MARKERS else ''

    return f"{type_id} '{label}'{person} ({counts.get(type_id, 0)} objects)"

# ---------------------------------------------- Update20261210 - CLASS ---------------------------------------------- #

class Update20261210(BaseDatabaseUpdate):
    """
    Logs what deny by default takes from the users outside the administrator group

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261210


    def description(self) -> str:
        return "Lists the Types now visible to administrators only, admin-group assignments and webhooks concerned"


    def start_update(self) -> None:
        """
        Reads the assignments, their roles, the Types, the objects' counts, the webhooks and their owners, logs what
        an administrator has to configure, then bumps the version

        Raises:
            UpdaterException: If a read fails, or the version cannot be written
        """
        try:
            assignments: list[dict[str, Any]] = list(self._collection(ASSIGNMENT_COLLECTION).find(
                {}, {PUBLIC_ID_FIELD: 1, ROLE_ID_FIELD: 1, GROUP_ID_FIELD: 1}))
            self._log_open_types(assignments)
            self._log_admin_assignments(assignments)
            self._log_webhooks()
            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err


    def _collection(self, name: str) -> Any:
        """
        A collection of the database being updated

        Args:
            name (str): The collection's name

        Returns:
            Any: The collection
        """
        return self.dbm.get_collection(name, self.db_name)


    def _log_open_types(self, assignments: list[dict[str, Any]]) -> None:
        """
        Logs the Types no assigned role named, with their object counts - the person Types first

        Args:
            assignments (list[dict[str, Any]]): Every assignment
        """
        role_ids: list[int] = sorted({assignment.get(ROLE_ID_FIELD) for assignment in assignments
                                      if isinstance(assignment.get(ROLE_ID_FIELD), int)})
        role_types: list[Any] = [role.get(ROLE_TYPES_FIELD) for role in self._collection(ROLE_COLLECTION).find(
            {PUBLIC_ID_FIELD: {'$in': role_ids}}, {ROLE_TYPES_FIELD: 1})]
        types: list[dict[str, Any]] = [a_type for a_type in self._collection(TYPE_COLLECTION).find(
            {}, {'_id': 0, PUBLIC_ID_FIELD: 1, TYPE_LABEL_FIELD: 1, TYPE_NAME_FIELD: 1, SPECIAL_TYPE_FIELD: 1})
                                       if isinstance(a_type.get(PUBLIC_ID_FIELD), int)]
        open_ids: set[int] = set(formerly_open_type_ids([a_type[PUBLIC_ID_FIELD] for a_type in types], role_types))

        if not open_ids:
            return

        counts: dict[int, int] = {
            row['_id']: row[COUNT_FIELD] for row in self._collection(OBJECT_COLLECTION).aggregate([
                {'$match': {OBJECT_TYPE_FIELD: {'$in': sorted(open_ids)}}},
                {'$group': {'_id': f'${OBJECT_TYPE_FIELD}', COUNT_FIELD: {'$sum': 1}}}])}
        lines: list[str] = [type_line(a_type, counts)
                            for a_type in persons_first([a_type for a_type in types
                                                         if a_type[PUBLIC_ID_FIELD] in open_ids])]

        LOGGER.warning("[updater_20261210] Deny by default: %d Type(s) no assignment named are now visible to the "
                       "administrators only - assign them to the user groups that need them: %s",
                       len(lines), '; '.join(lines))


    def _log_admin_assignments(self, assignments: list[dict[str, Any]]) -> None:
        """
        Logs the assignments granting to the administrator group - they grant nothing any more

        Args:
            assignments (list[dict[str, Any]]): Every assignment
        """
        admin_ids: list[int] = sorted(assignment[PUBLIC_ID_FIELD] for assignment in assignments
                                      if assignment.get(GROUP_ID_FIELD) == ADMIN_GROUP_ID)

        if admin_ids:
            LOGGER.warning("[updater_20261210] Assignments %s grant to the administrator group, which holds every "
                           "access without one - they are kept but have no effect", admin_ids)


    def _log_webhooks(self) -> None:
        """
        Logs the active webhooks whose owner is not an administrator - a delivery carries only what its owner views
        """
        owners: dict[int, list[int]] = {}

        for webhook in self._collection(WEBHOOK_COLLECTION).find({WEBHOOK_ACTIVE_FIELD: {'$ne': False}},
                                                                 {PUBLIC_ID_FIELD: 1, WEBHOOK_OWNER_FIELD: 1}):
            if isinstance(webhook.get(WEBHOOK_OWNER_FIELD), int):
                owners.setdefault(webhook[WEBHOOK_OWNER_FIELD], []).append(webhook[PUBLIC_ID_FIELD])

        if not owners:
            return

        administrators: set[int] = {user[PUBLIC_ID_FIELD] for user in self._collection(USER_COLLECTION).find(
            {PUBLIC_ID_FIELD: {'$in': sorted(owners)}, USER_GROUPS_FIELD: ADMIN_GROUP_ID}, {PUBLIC_ID_FIELD: 1})}
        concerned: list[int] = sorted(webhook_id for owner_id, webhook_ids in owners.items()
                                      if owner_id not in administrators for webhook_id in webhook_ids)

        if concerned:
            LOGGER.warning("[updater_20261210] Webhooks %s belong to users outside the administrator group - their "
                           "deliveries now skip every object the owner's assignments do not let them view", concerned)
