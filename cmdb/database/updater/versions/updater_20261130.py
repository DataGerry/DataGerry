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
Database update 20261130: the user sync's type overrides are stored one entry per Type

An override entry names a PERSON Type and every user whose person lives in it - ``{type_id, user_ids}`` - where it named
one user - ``{user_id, type_id}``. The stored entries are regrouped: users of the same Type join one entry, Types and
users ascending. An entry already in the grouped form is kept (its users merged with the Type's others).

Re-run safe: a section holding only grouped entries in that order is left as it is, so a second run writes nothing. A
database without the section, or without overrides, gets only the version stamp
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
SETTINGS: str = 'settings.conf'
SECTION_ID: str = 'person_sync'
USERS: str = 'users'
TYPE_OVERRIDES: str = 'type_overrides'
OVERRIDES_PATH: str = f'{USERS}.{TYPE_OVERRIDES}'
USER_ID: str = 'user_id'
USER_IDS: str = 'user_ids'
TYPE_ID: str = 'type_id'


def grouped_overrides(entries: Any) -> list[dict[str, Any]] | None:
    """
    The stored override entries regrouped one per Type - None when they need no change

    A per-user entry joins its Type's entry; a grouped entry's users join it too. An entry of neither form is dropped,
    as the settings reader would ignore it

    Args:
        entries (Any): The stored ``type_overrides``

    Returns:
        list[dict[str, Any]] | None: The entries to store, Types and users ascending; None when they are already so
    """
    if not isinstance(entries, list):
        return None

    users_by_type: dict[int, set[int]] = {}

    for entry in entries:
        if not isinstance(entry, dict) or TYPE_ID not in entry:
            continue

        if USER_ID in entry:
            users_by_type.setdefault(entry[TYPE_ID], set()).add(entry[USER_ID])
        elif isinstance(entry.get(USER_IDS), list):
            users_by_type.setdefault(entry[TYPE_ID], set()).update(entry[USER_IDS])

    grouped: list[dict[str, Any]] = [{TYPE_ID: type_id, USER_IDS: sorted(users_by_type[type_id])}
                                     for type_id in sorted(users_by_type) if users_by_type[type_id]]

    return None if grouped == entries else grouped

# ---------------------------------------------- Update20261130 - CLASS ---------------------------------------------- #

class Update20261130(BaseDatabaseUpdate):
    """
    Regroups the stored type overrides of the user sync one entry per Type

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261130


    def description(self) -> str:
        return "The user sync's type overrides are stored one entry per Type"


    def start_update(self) -> None:
        """
        Regroups the overrides when the section holds them in another form, then bumps the version

        Raises:
            UpdaterException: If the read, the write or the version write fails
        """
        try:
            settings: Any = self.dbm.get_collection(SETTINGS, self.db_name)
            section: dict[str, Any] | None = settings.find_one({'_id': SECTION_ID}, {OVERRIDES_PATH: 1})
            entries: Any = ((section or {}).get(USERS) or {}).get(TYPE_OVERRIDES)
            grouped: list[dict[str, Any]] | None = grouped_overrides(entries)

            if grouped is not None:
                settings.update_one({'_id': SECTION_ID}, {'$set': {OVERRIDES_PATH: grouped}})
                LOGGER.info("[updater_20261130] %d type override entries regrouped into %d", len(entries), len(grouped))

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
