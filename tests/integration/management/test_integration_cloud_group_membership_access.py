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
Integration of a cloud membership change with the access rules, against a real MongoDB

In hosted cloud mode a tenant administrator moves a portal user out of the administrator group into a group of their
own. From the next request on the user holds what the access rules give that group, and nothing else: a Type no
assignment names is refused, and an assignment on the new group gives it back. The user is read anew on every
request, so the change needs no new login
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID
from cmdb.models.type_model import CmdbType
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.section_type_enum import SectionType
from cmdb.models.user_model import CmdbUser

from tests.utils.cloud_mode import cloud_auth_header, enable_hosted_cloud_mode
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 89701
MEMBERS_GROUP_ID: int = 89711
TENANT_ADMIN_ID: int = 89721
MEMBER_ID: int = 89722
USER_IDS: list[int] = [TENANT_ADMIN_ID, MEMBER_ID]

MEMBERS_GROUP_NAME: str = 'cloud-members'
EVERY_RIGHT: str = 'base.*'
NAME_FIELD: str = 'name'


def _type_doc() -> dict[str, Any]:
    """A Type no assignment names - only administrators hold it."""
    return {
        'public_id': TYPE_ID, 'name': f'cloud-membership-{TYPE_ID}', 'label': 'Cloud membership',
        'author_id': CmdbUser.ADMIN_PUBLIC_ID, 'creation_time': datetime.now(timezone.utc), 'active': True,
        'version': '1.0.0',
        'fields': [{'type': FieldType.TEXT.value, 'name': NAME_FIELD, 'label': 'Name'}],
        'render_meta': {
            'icon': 'fa-cube', 'summary': {'fields': [NAME_FIELD]}, 'externals': [],
            'sections': [{'type': SectionType.SECTION.value, 'name': 'main', 'label': 'Main', 'fields': [NAME_FIELD]}],
        },
    }


def _portal_user(public_id: int, database: str) -> dict[str, Any]:
    """A portal user of the tenant in the administrator group - what every first cloud login stores."""
    user_name: str = f'cloud-membership-{public_id}'

    return {
        'public_id': public_id, 'user_name': user_name, 'email': f'{user_name}@tenant.example.com', 'active': True,
        'group_ids': [ADMIN_GROUP_ID], 'database': database, 'api_level': 0, 'config_items_limit': 0,
        'registration_time': datetime.now(timezone.utc),
    }


@pytest.fixture(name='database')
def fixture_database(database_manager: MongoDatabaseManager, database_name: str):
    """Stores the Type, the members' group (every functional right) and both portal users; removes them after."""
    database: Database = database_manager.connector.client[database_name]

    def _purge() -> None:
        database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
        database[CmdbUserGroup.COLLECTION].delete_many({'public_id': MEMBERS_GROUP_ID})
        database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': USER_IDS}})

    _purge()
    database[CmdbType.COLLECTION].insert_one(_type_doc())
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': MEMBERS_GROUP_ID, 'name': MEMBERS_GROUP_NAME,
                                                   'label': MEMBERS_GROUP_NAME, 'rights': [EVERY_RIGHT]})
    database[CmdbUser.COLLECTION].insert_many([_portal_user(public_id, database_name) for public_id in USER_IDS])
    yield database
    _purge()


@pytest.fixture(name='headers')
def fixture_headers(rest_api, monkeypatch, database_manager: MongoDatabaseManager,
                    database_name: str) -> dict[int, dict[str, str]]:
    """Hosted cloud mode on; the Bearer header of each portal user by id."""
    enable_hosted_cloud_mode(rest_api, monkeypatch, database_manager)

    return {public_id: cloud_auth_header(rest_api, public_id, database_name) for public_id in USER_IDS}


def _read_type(rest_api, header: dict[str, str]) -> int:
    """The status of the member's read of the Type."""
    return rest_api.get(f'/types/{TYPE_ID}', environ_overrides=header).status_code


def test_a_moved_member_holds_what_the_new_group_is_assigned(rest_api, database: Database,
                                                             headers: dict[int, dict[str, str]]) -> None:
    """Administrator: the Type; moved out: refused; assigned to the new group: the Type again"""
    assert _read_type(rest_api, headers[MEMBER_ID]) == HTTPStatus.OK

    moved = rest_api.patch(f'/users/{MEMBER_ID}', json={'group_ids': [MEMBERS_GROUP_ID]},
                           environ_overrides=headers[TENANT_ADMIN_ID])

    assert moved.status_code == HTTPStatus.ACCEPTED
    assert _read_type(rest_api, headers[MEMBER_ID]) == HTTPStatus.FORBIDDEN

    access: SeededAccess = seed_type_access(database, MEMBERS_GROUP_ID, [TYPE_ID], [ScopeOperation.VIEW])

    try:
        assert _read_type(rest_api, headers[MEMBER_ID]) == HTTPStatus.OK
    finally:
        remove_type_access(database, access)
