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
Integration of the Field Protection group view with the stored access rules, against the test MongoDB

A user group's view of a field is read from its stored assignments and roles: ``none`` on a Type no assignment of the
group names (deny by default), ``read`` once a view-only role names it
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import field_protection_rows
from cmdb.models.access_model import ScopeOperation
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser

from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

# The rows are read through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID: int = 98121
GROUP_ID: int = 98131
CALLER: CmdbUser = CmdbUser(public_id=CmdbUser.ADMIN_PUBLIC_ID, user_name='admin', active=True, group_ids=[1])
FIELD_NAME: str = 'host'


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Database]:
    """One Type with one regular field and one user group without an assignment; removed after"""
    database: Database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': f'field-protection-view-{TYPE_ID}', 'label': 'T', 'author_id': 1,
        'active': True, 'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': FIELD_NAME, 'label': 'Host'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': [FIELD_NAME]},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [FIELD_NAME]}]},
    })
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': GROUP_ID, 'name': f'field-protection-{GROUP_ID}',
                                                   'label': 'G', 'rights': []})

    yield database

    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': GROUP_ID})


def _access() -> list[str]:
    """What the group may do with the field, per Type of its reach."""
    rows: list[dict[str, Any]] = field_protection_rows(CALLER, type_id=TYPE_ID, group_id=GROUP_ID)

    return [entry['access'] for row in rows if row['name'] == FIELD_NAME for entry in row['group']]


def test_a_group_without_an_assignment_sees_none() -> None:
    """Deny by default: nothing names the Type for the group"""
    assert _access() == ['none']


def test_a_view_only_assignment_reads(database: Database) -> None:
    """A stored role viewing the Type: the field is shown, not written"""
    access: SeededAccess = seed_type_access(database, GROUP_ID, [TYPE_ID], [ScopeOperation.VIEW])

    try:
        assert _access() == ['read']
    finally:
        remove_type_access(database, access)
