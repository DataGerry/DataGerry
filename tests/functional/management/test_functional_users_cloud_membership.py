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
Functional coverage of the group membership of a tenant user in the cloud edition

In hosted cloud mode an administrator changes a user's groups and ``active`` through `PUT/PATCH /users/<id>`, under
the same guards as on premise. The ``email`` and the ``user_name`` are the Service Portal's: a change to either is
refused with 400, since a cloud login finds the tenant user by the portal's email. The caller is the tenant's
administrator, authenticated with the frontend's Bearer token
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.user_model import CmdbUser, CmdbUserKey
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID, USER_GROUP_ID

from tests.utils.cloud_mode import cloud_auth_header, enable_hosted_cloud_mode
# -------------------------------------------------------------------------------------------------------------------- #

ROUTE_URL: str = '/users'

MEMBER_ID: int = 9711
TENANT_ADMIN_ID: int = 9712
USER_IDS: list[int] = [MEMBER_ID, TENANT_ADMIN_ID]
MEMBER_NAME: str = 'cloud-member'
MEMBER_EMAIL: str = f'{MEMBER_NAME}@tenant.example.com'
TENANT_ADMIN_NAME: str = 'cloud-tenant-admin'
UNKNOWN_GROUP_ID: int = 987_654
PORTAL_REFUSAL_HINT: str = 'Service Portal'

# A changed value per field the Service Portal owns
PORTAL_OWNED_CHANGES: dict[CmdbUserKey, str] = {
    CmdbUserKey.EMAIL: 'member@elsewhere.example.com',
    CmdbUserKey.USER_NAME: 'cloud-member-renamed',
}


def _portal_user_document(public_id: int, user_name: str, group_id: int, database: str) -> dict[str, Any]:
    """A portal user stored in the tenant, bound to its database."""
    return {
        'public_id': public_id,
        'user_name': user_name,
        'email': f'{user_name}@tenant.example.com',
        'active': True,
        'group_ids': [group_id],
        'registration_time': datetime.now(timezone.utc),
        'authenticator': 'LocalAuthenticationProvider',
        'database': database,
        'api_level': 0,
        'config_items_limit': 0,
        'password': 'portal-digest',
    }


@pytest.fixture(name='users')
def fixture_users(database_manager: MongoDatabaseManager, database_name: str):
    """Stores the member and a tenant administrator; yields the users collection and removes both afterwards."""
    collection = database_manager.get_collection(CmdbUser.COLLECTION, database_name)
    collection.delete_many({'public_id': {'$in': USER_IDS}})
    collection.insert_many([
        _portal_user_document(MEMBER_ID, MEMBER_NAME, USER_GROUP_ID, database_name),
        _portal_user_document(TENANT_ADMIN_ID, TENANT_ADMIN_NAME, ADMIN_GROUP_ID, database_name),
    ])
    yield collection
    collection.delete_many({'public_id': {'$in': USER_IDS}})


@pytest.fixture(name='admin_header')
def fixture_admin_header(rest_api, monkeypatch, database_manager: MongoDatabaseManager,
                         database_name: str) -> dict[str, str]:
    """Hosted cloud mode on, and the tenant administrator's Bearer header."""
    enable_hosted_cloud_mode(rest_api, monkeypatch, database_manager)

    return cloud_auth_header(rest_api, TENANT_ADMIN_ID, database_name)


def _stored(users, public_id: int) -> dict[str, Any]:
    """The user document as it sits in the database."""
    return users.find_one({'public_id': public_id}, {'_id': 0})


def _read_back(rest_api, header: dict[str, str], public_id: int, **overrides: Any) -> dict[str, Any]:
    """What the frontend sends: the user as the single read answers it, with the edits merged in."""
    document: dict[str, Any] = rest_api.get(f'{ROUTE_URL}/{public_id}', environ_overrides=header).get_json()['result']

    return {**document, **overrides}


class TestCloudGroupMembership:
    """The administrator manages the tenant user's groups"""

    def test_a_patch_adds_a_group(self, rest_api, users, admin_header) -> None:
        """Only the groups sent - the portal-owned fields left out are no change"""
        response = rest_api.patch(f'{ROUTE_URL}/{MEMBER_ID}', json={'group_ids': [ADMIN_GROUP_ID, USER_GROUP_ID]},
                                  environ_overrides=admin_header)

        assert response.status_code == HTTPStatus.ACCEPTED
        assert _stored(users, MEMBER_ID)['group_ids'] == [ADMIN_GROUP_ID, USER_GROUP_ID]

    def test_a_put_of_the_read_user_moves_the_group(self, rest_api, users, admin_header) -> None:
        """The edit screen's request: the read user sent back, the groups changed"""
        body = _read_back(rest_api, admin_header, MEMBER_ID, group_ids=[ADMIN_GROUP_ID])
        response = rest_api.put(f'{ROUTE_URL}/{MEMBER_ID}', json=body, environ_overrides=admin_header)

        assert response.status_code == HTTPStatus.ACCEPTED
        stored: dict[str, Any] = _stored(users, MEMBER_ID)
        assert stored['group_ids'] == [ADMIN_GROUP_ID]
        assert stored['email'] == MEMBER_EMAIL
        assert stored['user_name'] == MEMBER_NAME

    def test_the_user_is_deactivated(self, rest_api, users, admin_header) -> None:
        """active stays the tenant's"""
        response = rest_api.patch(f'{ROUTE_URL}/{MEMBER_ID}', json={'active': False}, environ_overrides=admin_header)

        assert response.status_code == HTTPStatus.ACCEPTED
        assert _stored(users, MEMBER_ID)['active'] is False

    @pytest.mark.parametrize('field', sorted(PORTAL_OWNED_CHANGES))
    def test_a_portal_owned_field_is_refused(self, rest_api, users, admin_header, field: CmdbUserKey) -> None:
        """Refused naming the field and the portal; nothing is stored, the groups sent along neither"""
        body = _read_back(rest_api, admin_header, MEMBER_ID, group_ids=[ADMIN_GROUP_ID],
                          **{field.value: PORTAL_OWNED_CHANGES[field]})
        response = rest_api.put(f'{ROUTE_URL}/{MEMBER_ID}', json=body, environ_overrides=admin_header)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        message: str = response.get_json()['message']
        assert field.value in message
        assert PORTAL_REFUSAL_HINT in message
        stored: dict[str, Any] = _stored(users, MEMBER_ID)
        assert (stored['email'], stored['user_name'], stored['group_ids']) == (MEMBER_EMAIL, MEMBER_NAME,
                                                                               [USER_GROUP_ID])

    def test_an_unknown_group_is_refused(self, rest_api, users, admin_header) -> None:
        """The on-premise guards apply in the cloud too"""
        response = rest_api.patch(f'{ROUTE_URL}/{MEMBER_ID}', json={'group_ids': [UNKNOWN_GROUP_ID]},
                                  environ_overrides=admin_header)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert _stored(users, MEMBER_ID)['group_ids'] == [USER_GROUP_ID]

    def test_the_bootstrap_administrator_keeps_the_administrator_group(self, rest_api, users, admin_header) -> None:
        """Taking the tenant's first administrator out of group 1 is refused as on premise"""
        response = rest_api.patch(f'{ROUTE_URL}/{CmdbUser.ADMIN_PUBLIC_ID}', json={'group_ids': [USER_GROUP_ID]},
                                  environ_overrides=admin_header)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert ADMIN_GROUP_ID in _stored(users, CmdbUser.ADMIN_PUBLIC_ID)['group_ids']
