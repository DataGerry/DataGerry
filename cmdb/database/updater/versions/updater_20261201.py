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
Database update 20261201: the stored type ACL blocks are removed

A CmdbType carries no ``acl`` any more: the access engine decides on the scope roles and assignments the type ACL
migration (``updater_20261125``, which runs before this one) translated the stored blocks into, and the migration report
(``access.migrationReport``) keeps each translated block. The leftover blocks decide nothing, so every ``acl`` key is
removed from the stored Types in one write.

Re-run safe: a second run finds no Type carrying the key and writes nothing. A database without such a Type - a fresh
one included - gets only the version stamp
"""
from logging import Logger, getLogger

from pymongo.results import UpdateResult

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate
from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
TYPES: str = 'framework.types'
ACL: str = 'acl'
CARRIES_ACL: dict[str, dict[str, bool]] = {ACL: {'$exists': True}}
UNSET_ACL: dict[str, dict[str, str]] = {'$unset': {ACL: ''}}

# ---------------------------------------------- Update20261201 - CLASS ---------------------------------------------- #

class Update20261201(BaseDatabaseUpdate):
    """
    Removes the ``acl`` key from every stored CmdbType

    Extends: BaseDatabaseUpdate
    """

    def creation_date(self) -> int:
        return 20261201


    def description(self) -> str:
        return 'The stored type ACL blocks are removed'


    def start_update(self) -> None:
        """
        Unsets ``acl`` on every Type carrying it, then bumps the version

        Raises:
            UpdaterException: If the write or the version write fails
        """
        try:
            result: UpdateResult = self.dbm.get_collection(TYPES, self.db_name).update_many(CARRIES_ACL, UNSET_ACL)

            if result.modified_count:
                LOGGER.info("[updater_20261201] The acl block removed from %d Type(s)", result.modified_count)

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
