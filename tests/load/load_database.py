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
The load run's scratch database: its name guard, its boot and its removal

The session database ``cmdb-test`` carries no production index, so the load database is its own: ``<test db>-load``,
booted the way a production start boots a fresh on-premise database (``CollectionValidator`` - every collection with
its indexes, the keys, the fixed groups, the administrator, the root location) and dropped again at the end. The name
guard refuses any other name, and the whole harness refuses to run in cloud mode - nothing it drops can be
a tenant's
"""
import cmdb
from cmdb.database import MongoDatabaseManager
from cmdb.database.database_services.collection_validator import CollectionValidator

from tests.load.load_constants import CLOUD_MODE_MESSAGE, LOAD_DATABASE_SUFFIX, NOT_A_LOAD_DATABASE_MESSAGE


def load_database_name(test_database: str) -> str:
    """
    The load database of a test database

    Args:
        test_database (str): The session's test database

    Returns:
        str: ``<test database>-load``
    """
    return f'{test_database}{LOAD_DATABASE_SUFFIX}'


def guard_load_database(name: str, cloud_mode: bool) -> None:
    """
    Refuses a database the harness must not create or drop

    Args:
        name (str): The database about to be dropped and booted
        cloud_mode (bool): Whether the process runs in cloud mode

    Raises:
        RuntimeError: In cloud mode, or for a name not ending in ``-load``
    """
    if cloud_mode:
        raise RuntimeError(CLOUD_MODE_MESSAGE)

    if not name.endswith(LOAD_DATABASE_SUFFIX):
        raise RuntimeError(NOT_A_LOAD_DATABASE_MESSAGE.format(name=name))


def boot_load_database(dbm: MongoDatabaseManager, name: str) -> None:
    """
    Drops whatever an earlier run left and boots the database as a fresh on-premise installation

    Args:
        dbm (MongoDatabaseManager): A manager whose default database is the load database
        name (str): The load database

    Raises:
        RuntimeError: When the guard refuses the name
    """
    guard_load_database(name, cmdb.__CLOUD_MODE__)
    dbm.connector.client.drop_database(name)
    validator = CollectionValidator(name, dbm, on_premise=True)
    validator.init_database()
    collections: list[str] = validator.get_all_db_collections(name)
    validator.init_framework_collections(collections)
    validator.init_management_collections(collections)


def drop_load_database(dbm: MongoDatabaseManager, name: str) -> None:
    """
    Drops the load database - guarded like the boot

    Args:
        dbm (MongoDatabaseManager): The load database's manager
        name (str): The load database

    Raises:
        RuntimeError: When the guard refuses the name
    """
    guard_load_database(name, cmdb.__CLOUD_MODE__)
    dbm.connector.client.drop_database(name)
