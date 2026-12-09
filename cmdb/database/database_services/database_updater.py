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
Implementation of DatabaseUpdater
"""
from logging import Logger, getLogger
from typing import Any
import time

from cmdb.database.database_constants import BASELINE_UPDATER_VERSION
from cmdb.database.database_services.database_services_constants import UpdaterSetting, Updater
from cmdb.database.mongo_database_manager import MongoDatabaseManager

from cmdb.manager import SettingsManager

from cmdb.utils import is_strict_int, load_class, process_bar

from cmdb.errors.system_config import SectionError
from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #

class DatabaseUpdater:
    """
    Applies the versioned schema/data migrations a database is missing

    Each migration is a dated module under cmdb.database.updater.versions (updater_<YYYYMMDD>) whose
    version int is registered in __UPDATE_VERSIONS__. The updater reads the version last applied to
    the database (stored in the 'updater' settings section), then runs every registered migration
    newer than it, in ascending order, recording progress as it goes. The run is idempotent: on a
    database already at the highest version nothing is executed.

    Note: __UPDATE_VERSIONS__ is maintained by hand and must list every updater module; a new
    migration also needs a PyInstaller --hidden-import entry (see the Makefile) to ship in the binary.
    """
    # Registry of every available migration version; keep in sync with cmdb.database.updater.versions
    __UPDATE_VERSIONS__: list[int] = [
        20250619,
        20251203,
        20260225,
        20260226,
        20260417,
        20260604,
        20260720,
        20260731,
        20260804,
        20260824,
        20260901,
        20260902,
        20260907,
        20260908,
        20260909,
        20260910,
        20260916,
        20260918,
        20261001,
        20261002,
        20261003,
        20261004,
        20261005,
        20261008,
        20261009,
        20261010,
        20261011,
        20261012,
        20261013,
        20261014,
        20261015,
        20261016,
        20261017,
        20261019,
        20261021,
        20261028,
        20261029,
        20261030,
        20261102,
        20261105,
        20261106,
        20261107,
        20261109,
        20261110,
        20261111,
        20261112,
        20261113,
        20261114,
        20261115,
        20261116,
        20261117,
        20261118,
        20261119,
        20261120,
        20261121,
        20261122,
        20261125,
        20261126,
        20261127,
        20261128,
        20261129,
        20261130,
        20261201,
        20261202,
        20261203,
        20261204,
        20261207,
        20261208,
        20261209,
        20261210,
        20261211,
    ]


    def __init__(self, dbm: MongoDatabaseManager, db_name: str | None = None) -> None:
        """
        Initialises the DatabaseUpdater

        Args:
            dbm (MongoDatabaseManager): The database operations manager for MongoDB
            db_name (str | None): Name of the database to update; None targets the manager default
        """
        self.dbm: MongoDatabaseManager = dbm
        self.db_name: str | None = db_name
        self.settings_manager: SettingsManager = SettingsManager(dbm, db_name)

# -------------------------------------------------------------------------------------------------------------------- #

    def is_update_available(self) -> bool:
        """
        Checks if a new database update is available

        Returns:
            bool: True if a newer version is available, else False
        """
        return self.get_highest_update_version() > self.get_current_update_version()


    def run_updates(self) -> None:
        """
        Runs every registered migration newer than the database's current version

        Walks the registered versions in ascending order; for each version above the current one it
        dynamically loads the matching cmdb.database.updater.versions.updater_<version>.Update<version>
        class, runs its start_update, and reports progress. A short delay between migrations avoids
        throttling. Does nothing when the database is already at the highest version.
        """
        all_versions: list[int] = self.get_updater_versions()
        current_version: int = self.get_current_update_version()

        for index, update_version in enumerate(sorted(all_versions)):
            if current_version < update_version:
                process_bar(Updater.PROCESS_BAR_LABEL, len(all_versions), index + 1)
                updater_class: type = load_class(Updater.CLASS_PATH_TEMPLATE.format(version=update_version))
                updater_instance = updater_class(self.dbm, self.db_name)
                updater_instance.start_update()

                # Small delay to avoid throttling
                time.sleep(Updater.THROTTLE_SECONDS)


    def set_update_version(self, version: int) -> None:
        """
        Sets the update version of the database to the provided version

        Args:
            version (int): The new value for the update version of the database
        """
        new_version: dict[str, Any] = {
            UpdaterSetting.ID: UpdaterSetting.SECTION,
            UpdaterSetting.VERSION: version
        }

        self.settings_manager.write(_id=UpdaterSetting.SECTION, data=new_version)


    def read_stored_update_version(self) -> int | None:
        """
        The update version stored in the database, or None when the database carries no stamp - read only

        No stamp means one of two things, and the caller tells them apart by the data
        (`database_bring_up.decide_update_action`): a database whose first setup never finished, or one from before
        the updater existed. A stamp without a ``version`` reads as no stamp. A version that is not a number is
        refused, never read as no stamp: re-stamping it would hide a damaged database

        Raises:
            UpdaterException: When the stored version is not an integer

        Returns:
            int | None: The stored version; None when the 'updater' section or its version is missing
        """
        try:
            stored: dict[str, Any] = self.settings_manager.get_all_values_from_section(UpdaterSetting.SECTION)
        except SectionError:
            return None

        version: Any = stored.get(UpdaterSetting.VERSION)

        if version is None:
            return None

        if not is_strict_int(version):
            raise UpdaterException(f"The stored update version of '{self.db_name}' is not a number: {version!r}")

        return version


    def get_current_update_version(self) -> int:
        """
        The update version the migrations run from: the stored one, or BASELINE_UPDATER_VERSION without a stamp

        Read only - a database without a stamp is not stamped by asking. Every registered migration above the version
        answered is applied by `run_updates`, so an unstamped database is migrated from the baseline; whether it should
        be stamped instead is `database_bring_up.bring_database_up_to_date`'s decision

        Returns:
            int: The stored version, BASELINE_UPDATER_VERSION when there is none
        """
        stored: int | None = self.read_stored_update_version()

        return BASELINE_UPDATER_VERSION if stored is None else stored


    def get_updater_versions(self) -> list[int]:
        """
        Retrieve all available Updater versions

        Returns:
            list[int]: Sorted list of all updater versions
        """
        return sorted(DatabaseUpdater.__UPDATE_VERSIONS__)


    def get_highest_update_version(self) -> int:
        """
        Retrieves the highest available update version

        Returns:
            int: The highest update version
        """
        return sorted(DatabaseUpdater.__UPDATE_VERSIONS__)[-1]
