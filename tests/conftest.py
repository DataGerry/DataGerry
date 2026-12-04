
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
This module provides pytest configuration and database setup for testing.
It includes command-line options for MongoDB connection settings and a fixture
for preparing the database before running tests.

**The session database carries no production index.** ``preset_database`` drops it and seeds only the keys, the fixed
groups, the admin and the root location - it does not run the collection setup a production boot runs, so none of
the unique indexes production keeps (names, ``public_id``, the relation pair, ...) exists here. A test that relies on
one creates it itself (e.g. ``tests/utils/media_library_indexes.py``, ``create_indexes`` in the test). Two documents
production would refuse as duplicates can therefore stand side by side here, so a test must not assume a name is
unique because production keeps it unique.

**A test writes nothing into the session database it does not remove again.** Whatever writes beyond its own seeds -
a configuration import, a reset - goes to a scratch database the test drops (the managers' tenant resolver pointed at
it). The session's end checks the one leftover that has broken another module before: a predefined section template
(``assert_no_predefined_template_left``).
"""
from logging import Logger, getLogger
from datetime import datetime

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import (
    SecurityManager,
    GroupsManager,
    UsersManager,
)

from cmdb.database.database_services.collection_validator import CollectionValidator
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.security.key.generator import KeyGenerator
from cmdb.security.key.holder import clear_stored_keypair_cache
from cmdb.models.user_management_constants import __FIXED_GROUPS__
from cmdb.models.section_template_model.cmdb_section_template import CmdbSectionTemplate
from cmdb.models.section_template_model.section_template_constants import SectionTemplateKey
from cmdb.models.user_model import CmdbUser

# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
def pytest_addoption(parser):
    """
    Adds custom command-line options for pytest

    These options allow configuring the MongoDB connection details for testing
    
    Args:
        parser (pytest.Parser): The pytest argument parser
    """
    parser.addoption(
        '--mongodb-host',
        action='store',
        default='localhost',
        help='Host of mongodb test instance'
    )
    parser.addoption(
        '--mongodb-port',
        action='store',
        default=27017,
        help='Port of mongodb test instance'
    )
    parser.addoption(
        '--mongodb-database',
        action='store',
        default='cmdb-test',
        help='Database of mongodb test instance'
    )


pytest_plugins = [
    'tests.fixtures.fixture_database',
    'tests.fixtures.fixture_management',
    'tests.fixtures.fixture_rest_api',
    'tests.load.load_options',
]


@pytest.fixture(autouse=True)
def _fresh_stored_keypair():
    """
    Every test starts and ends with no process-wide keypair: one that patches the settings read must reach the
    patched read, not a keypair an earlier test left behind - whatever order the tests run in
    """
    clear_stored_keypair_cache()

    yield

    clear_stored_keypair_cache()


@pytest.fixture(scope="session", autouse=True)
def preset_database(database_manager: MongoDatabaseManager, database_name: str):
    """
    Prepares the database before running tests
    
    This fixture resets the test database, generates cryptographic keys,
    creates predefined user groups, inserts an admin user, and seeds the root CmdbLocation with its
    public_id counter the way a production boot does - without it the first node a test creates
    takes the root's id, and a location test can pass by coincidence.
    
    At the session's end it checks that no test left a predefined section template behind
    (``assert_no_predefined_template_left``).

    Args:
        database_manager (MongoDatabaseManager): Instance of the database manager
        database_name (str): Name of the test database
    """
    try:
        database_manager.drop_database(database_name)
    except Exception:
        pass

    kg = KeyGenerator(database_manager)
    kg.generate_rsa_keypair()
    kg.generate_symmetric_aes_key()

    groups_manager = GroupsManager(database_manager)
    users_manager = UsersManager(database_manager)
    security_manager = SecurityManager(database_manager)

    for group in __FIXED_GROUPS__:
        groups_manager.insert_group(group)

    admin_name = 'admin'
    admin_pass = 'admin'

    admin_user = CmdbUser(
        public_id=1,
        user_name=admin_name,
        active=True,
        api_level = 2,
        group_ids=[__FIXED_GROUPS__[0].public_id],
        registration_time=datetime.now(),
        password=security_manager.generate_hmac(admin_pass),
    )

    users_manager.insert_user(admin_user)

    # The production boot seeds this (CollectionValidator._seed_root_location): the root node and a
    # counter past it, so no other node is ever given the root's public_id
    CollectionValidator(database_name, database_manager).set_root_location(
        CmdbLocation.COLLECTION, database_name, create=True,
    )

    yield

    assert_no_predefined_template_left(database_manager, database_name)


def assert_no_predefined_template_left(database_manager: MongoDatabaseManager, database_name: str) -> None:
    """
    Fails the session when a predefined section template is left in the session database

    The session seeds none, so one left at the end was written by a test that did not clean up - a configuration
    import against the session database re-seeds them, and a later test that seeds a template of the same name then
    reads the wrong one (the predefined names are unique in production, not here)

    Args:
        database_manager (MongoDatabaseManager): The session's manager
        database_name (str): The session database

    Raises:
        AssertionError: Naming the templates left behind
    """
    left: list[str] = [
        template[SectionTemplateKey.NAME.value] for template in database_manager.get_collection(
            CmdbSectionTemplate.COLLECTION, database_name,
        ).find({SectionTemplateKey.PREDEFINED.value: True}, {SectionTemplateKey.NAME.value: 1})
    ]

    assert not left, f"Predefined section templates left in the session database by a test: {left}"
