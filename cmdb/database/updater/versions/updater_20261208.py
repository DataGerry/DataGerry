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
Database update 20261208: the default user group's new rights

The fixed ``user`` group (public_id 2), which every new user joins, held ``base.framework.object.*``, the object change
history and the user and group administration views, but neither the CI Explorer nor the cabling. Its default is now:
objects viewed, added and edited (no delete, no deactivation), types, categories, relations, locations, racks, ports,
port connections, the CI Explorer, extendable options and DocAPI templates viewed.

A group still holding one of the two earlier defaults exactly - compared as sets - gets the new one: the default before
racks (seeded until 2026-08-04, plus the two relation rights ``updater_20261008`` granted) and the default since. A
group an administrator changed keeps its rights, and the update logs that it left it. A missing group (deleted on
premise) and a ``rights`` that is no list are left alone.

Re-run safe: once replaced the rights match no earlier default, so a second run changes nothing. The replacing write
names the rights it read, so a group changed in between is not overwritten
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

# The default before racks, as stored after updater_20261008 granted the two relation rights
DEFAULT_BEFORE_RACKS: frozenset[str] = frozenset({
    'base.framework.object.*',
    'base.framework.type.view',
    'base.framework.category.view',
    'base.framework.log.view',
    'base.user-management.user.view',
    'base.user-management.group.view',
    'base.docapi.template.view',
    'base.framework.relation.view',
    'base.framework.objectRelation.view',
})

# The default since racks
DEFAULT_WITH_RACKS: frozenset[str] = DEFAULT_BEFORE_RACKS | {'base.framework.rack.view'}

EARLIER_DEFAULTS: tuple[frozenset[str], ...] = (DEFAULT_BEFORE_RACKS, DEFAULT_WITH_RACKS)

NEW_DEFAULT: list[str] = [
    'base.framework.object.view', 'base.framework.object.add', 'base.framework.object.edit',
    'base.framework.type.view', 'base.framework.category.view', 'base.framework.relation.view',
    'base.framework.objectRelation.view', 'base.framework.location.view', 'base.framework.rack.view',
    'base.framework.port.view', 'base.framework.connection.view', 'base.framework.ciExplorer.view',
    'base.framework.extendableOption.view', 'base.docapi.template.view',
]


def holds_an_earlier_default(rights: Any) -> bool:
    """
    Whether stored rights are exactly one of the earlier defaults, in any order

    Args:
        rights (Any): The group's stored ``rights``

    Returns:
        bool: True for a list whose names equal an earlier default as a set (each once)
    """
    if not isinstance(rights, list) or not all(isinstance(name, str) for name in rights):
        return False

    return len(rights) == len(set(rights)) and frozenset(rights) in EARLIER_DEFAULTS


def holds_the_new_default(rights: Any) -> bool:
    """
    Whether stored rights are the new default already, in any order - nothing to do and nothing to report

    Args:
        rights (Any): The group's stored ``rights``

    Returns:
        bool: True for a list whose names equal the new default as a set
    """
    return isinstance(rights, list) and all(isinstance(name, str) for name in rights) \
        and frozenset(rights) == frozenset(NEW_DEFAULT)

# ---------------------------------------------- Update20261208 - CLASS ---------------------------------------------- #

class Update20261208(BaseDatabaseUpdate):
    """
    Replaces the default user group's rights with the new default when it still holds an earlier one

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261208


    def description(self) -> str:
        return "The default user group gets its new rights"


    def start_update(self) -> None:
        """
        Reads the default user group, replaces an untouched earlier default, then bumps the version

        Raises:
            UpdaterException: If the read or the write fails, or the version cannot be written
        """
        try:
            groups: Any = self.dbm.get_collection(GROUP_COLLECTION, self.db_name)
            group: dict[str, Any] | None = groups.find_one({PUBLIC_ID_FIELD: USER_GROUP_ID}, {RIGHTS_FIELD: 1})

            if group is not None and holds_an_earlier_default(group.get(RIGHTS_FIELD)):
                result: Any = groups.update_one({PUBLIC_ID_FIELD: USER_GROUP_ID, RIGHTS_FIELD: group[RIGHTS_FIELD]},
                                                {'$set': {RIGHTS_FIELD: NEW_DEFAULT}})

                if result.modified_count:
                    LOGGER.info("[updater_20261208] The default user group got the new default rights")
            elif group is not None and not holds_the_new_default(group.get(RIGHTS_FIELD)):
                LOGGER.info("[updater_20261208] The default user group's rights were changed by an administrator - "
                            "left as they are")

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
