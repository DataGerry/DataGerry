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
Database update 20261211: the default user group views IPAM instead of the DocAPI templates

The fixed ``user`` group (public_id 2), which every new user joins, gains ``base.framework.ipam.view`` and loses
``base.docapi.template.view``. Without the template view right its members no longer render documents; an
administrator grants it to the groups that should.

Only a group still holding the previous default exactly - compared as a set - gets the new one. A group an
administrator changed keeps its rights, and the update logs that it left it. A missing group (deleted on premise) and a
``rights`` that is no list are left alone.

Re-run safe: once replaced the rights match the previous default no more, so a second run changes nothing. The replacing
write names the rights it read, so a group changed in between is not overwritten
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
GROUP_COLLECTION: str = 'management.groups'
PUBLIC_ID_FIELD: str = 'public_id'
RIGHTS_FIELD: str = 'rights'
USER_GROUP_ID: int = 2

GRANTED_RIGHT: str = 'base.framework.ipam.view'
WITHDRAWN_RIGHT: str = 'base.docapi.template.view'

PREVIOUS_DEFAULT: frozenset[str] = frozenset({
    'base.framework.object.view', 'base.framework.object.add', 'base.framework.object.edit',
    'base.framework.type.view', 'base.framework.category.view', 'base.framework.relation.view',
    'base.framework.objectRelation.view', 'base.framework.location.view', 'base.framework.rack.view',
    'base.framework.port.view', 'base.framework.connection.view', 'base.framework.ciExplorer.view',
    'base.framework.extendableOption.view', WITHDRAWN_RIGHT,
})

NEW_DEFAULT: list[str] = [
    'base.framework.object.view', 'base.framework.object.add', 'base.framework.object.edit',
    'base.framework.type.view', 'base.framework.category.view', 'base.framework.relation.view',
    'base.framework.objectRelation.view', 'base.framework.location.view', 'base.framework.rack.view',
    'base.framework.port.view', 'base.framework.connection.view', 'base.framework.ciExplorer.view',
    'base.framework.extendableOption.view', GRANTED_RIGHT,
]


def _names(rights: Any) -> frozenset[str] | None:
    """
    The stored rights as a set of names

    Args:
        rights (Any): The group's stored ``rights``

    Returns:
        frozenset[str] | None: The names; None for anything but a list of distinct strings
    """
    if not isinstance(rights, list) or not all(isinstance(name, str) for name in rights):
        return None

    names: frozenset[str] = frozenset(rights)

    return names if len(names) == len(rights) else None


def holds_the_previous_default(rights: Any) -> bool:
    """
    Whether stored rights are exactly the previous default, in any order

    Args:
        rights (Any): The group's stored ``rights``

    Returns:
        bool: True for a list whose names equal the previous default as a set (each once)
    """
    return _names(rights) == PREVIOUS_DEFAULT


def holds_the_new_default(rights: Any) -> bool:
    """
    Whether stored rights are the new default already, in any order - nothing to do and nothing to report

    Args:
        rights (Any): The group's stored ``rights``

    Returns:
        bool: True for a list whose names equal the new default as a set (each once)
    """
    return _names(rights) == frozenset(NEW_DEFAULT)

# ---------------------------------------------- Update20261211 - CLASS ---------------------------------------------- #

class Update20261211(BaseDatabaseUpdate):
    """
    Replaces the default user group's rights with the new default when it still holds the previous one

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261211


    def description(self) -> str:
        return "The default user group views IPAM instead of the DocAPI templates"


    def start_update(self) -> None:
        """
        Reads the default user group, replaces an untouched previous default, then bumps the version

        Raises:
            UpdaterException: If the read or the write fails, or the version cannot be written
        """
        try:
            groups: Any = self.dbm.get_collection(GROUP_COLLECTION, self.db_name)
            group: dict[str, Any] | None = groups.find_one({PUBLIC_ID_FIELD: USER_GROUP_ID}, {RIGHTS_FIELD: 1})

            if group is not None and holds_the_previous_default(group.get(RIGHTS_FIELD)):
                result: Any = groups.update_one({PUBLIC_ID_FIELD: USER_GROUP_ID, RIGHTS_FIELD: group[RIGHTS_FIELD]},
                                                {'$set': {RIGHTS_FIELD: NEW_DEFAULT}})

                if result.modified_count:
                    LOGGER.info("[updater_20261211] The default user group got the new default rights")
            elif group is not None and not holds_the_new_default(group.get(RIGHTS_FIELD)):
                LOGGER.info("[updater_20261211] The default user group's rights were changed by an administrator - "
                            "left as they are")

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
