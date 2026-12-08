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
Functional coverage of the Service Portal's `is_admin` flag on both cloud entry points

In hosted cloud mode a portal user the tenant does not hold yet is created on their first login or API request: in the
administrator group when the subscription's `is_admin` is true, in the default user group when it is false. Without a
boolean flag nothing is created and the request answers 500 - the portal's fault, not the caller's credentials. A
stored user keeps their groups whatever the flag says, and needs none. Only the portal call is stubbed (with the answer
shapes of ``tests.utils.service_portal_answers``); the tenant user is created and read for real
"""
import base64
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.interface import route_utils
from cmdb.interface.route_utils import API_KEY_HEADER
from cmdb.interface.rest_api.routes import auth_helper
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.models.cached_user_model import PORTAL_ADMIN_FLAG_MISSING_MESSAGE
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID, USER_GROUP_ID
from cmdb.models.user_model import CmdbUser

from tests.utils.cloud_mode import enable_hosted_cloud_mode
from tests.utils.service_portal_answers import portal_api_key_answer, portal_login_answer, portal_subscription
# -------------------------------------------------------------------------------------------------------------------- #

LOGIN_URL: str = '/auth/login'
PROBE_URL: str = '/types/?limit=1'

EMAIL: str = 'portal-flag@cloud.io'
USER_NAME: str = 'portal-flag'
PASSWORD: str = 'portal-password'
PASSWORD_DIGEST: str = 'portal-password-digest'
API_KEY: str = 'portal-flag-key'
STORED_USER_ID: int = 93991
STORED_GROUP_IDS: list[int] = [USER_GROUP_ID]

API_KEY_ENVIRON: str = f'HTTP_{API_KEY_HEADER.upper().replace("-", "_")}'
BASIC_AUTH: str = 'Basic ' + base64.b64encode(f'{EMAIL}:{PASSWORD}'.encode('ascii')).decode('ascii')

# The flag as the portal sends it (None: left out) and the groups a new user gets from it
FLAGGED: list[tuple[bool, list[int]]] = [(True, [ADMIN_GROUP_ID]), (False, [USER_GROUP_ID])]
NOT_A_FLAG: list[Any] = [None, 'true']


@pytest.fixture(name='users')
def fixture_users(rest_api, monkeypatch: pytest.MonkeyPatch, database_manager: MongoDatabaseManager,
                  database_name: str):
    """A hosted-cloud, licensed app; yields the users collection, the portal user removed around the test."""
    users = database_manager.get_collection(CmdbUser.COLLECTION, database_name)
    users.delete_many({'email': EMAIL})
    enable_hosted_cloud_mode(rest_api, monkeypatch, database_manager)
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, _feature: True)
    # The test tenant is set up already; the login's setup step is not what these tests are about
    monkeypatch.setattr(auth_helper, 'ensure_tenant_database', lambda *_args: None)

    yield users

    users.delete_many({'email': EMAIL})


def _subscription(database_name: str, is_admin: Any) -> dict[str, Any]:
    """The tenant's subscription; the flag as given, a value of None leaves it out."""
    subscription: dict[str, Any] = portal_subscription(database_name, api_level=3, api_key=API_KEY, is_admin=None)

    if is_admin is not None:
        subscription['is_admin'] = is_admin

    return subscription


def _login(rest_api, monkeypatch: pytest.MonkeyPatch, database_name: str, is_admin: Any):
    """POST /auth/login with the portal answering one subscription carrying the flag."""
    answer = portal_login_answer(EMAIL, USER_NAME, PASSWORD_DIGEST, [_subscription(database_name, is_admin)])
    monkeypatch.setattr(auth_helper, 'check_user_in_service_portal', lambda *_args, **_kwargs: answer)

    return rest_api.post(LOGIN_URL, json={'user_name': EMAIL, 'password': PASSWORD}, unauthorized=True)


def _api_request(rest_api, monkeypatch: pytest.MonkeyPatch, database_name: str, is_admin: Any):
    """A Basic + x-api-key request with the portal answering the key's subscription carrying the flag."""
    answer = portal_api_key_answer(EMAIL, USER_NAME, PASSWORD_DIGEST, _subscription(database_name, is_admin))
    monkeypatch.setattr(route_utils, 'check_user_in_service_portal', lambda *_args, **_kwargs: answer)

    return rest_api.get(PROBE_URL, environ_overrides={'HTTP_AUTHORIZATION': BASIC_AUTH, API_KEY_ENVIRON: API_KEY})


ENTRY_POINTS: dict[str, Any] = {'login': _login, 'api-key': _api_request}


def _stored(users) -> dict[str, Any] | None:
    """The portal user as the tenant stores it."""
    return users.find_one({'email': EMAIL}, {'_id': 0})


@pytest.mark.parametrize('entry', sorted(ENTRY_POINTS))
class TestNewTenantUser:
    """A portal user the tenant does not hold yet"""

    @pytest.mark.parametrize('is_admin, group_ids', FLAGGED)
    def test_the_flag_names_the_group(self, rest_api, monkeypatch, database_name, users, entry: str,
                                      is_admin: bool, group_ids: list[int]) -> None:
        """Created in the administrator group or the default user group"""
        response = ENTRY_POINTS[entry](rest_api, monkeypatch, database_name, is_admin)

        assert response.status_code == HTTPStatus.OK
        assert _stored(users)['group_ids'] == group_ids

    @pytest.mark.parametrize('is_admin', NOT_A_FLAG, ids=['missing', 'a-string'])
    def test_without_a_flag_nothing_is_created(self, rest_api, monkeypatch, database_name, users, entry: str,
                                               is_admin: Any) -> None:
        """A 500 naming the portal; no user stored"""
        response = ENTRY_POINTS[entry](rest_api, monkeypatch, database_name, is_admin)

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert response.get_json()['message'] == PORTAL_ADMIN_FLAG_MISSING_MESSAGE
        assert _stored(users) is None


@pytest.mark.parametrize('entry', sorted(ENTRY_POINTS))
class TestStoredTenantUser:
    """A portal user the tenant holds already keeps their groups"""

    @pytest.fixture(name='stored_user')
    def fixture_stored_user(self, users, database_name: str) -> None:
        """The user, stored in the default user group."""
        users.insert_one({
            'public_id': STORED_USER_ID, 'user_name': USER_NAME, 'email': EMAIL, 'active': True,
            'group_ids': STORED_GROUP_IDS, 'database': database_name, 'api_level': 1, 'config_items_limit': 0,
            'password': PASSWORD_DIGEST, 'registration_time': datetime.now(timezone.utc),
        })

    @pytest.mark.parametrize('is_admin', [True, False, None], ids=['admin', 'member', 'missing'])
    def test_the_flag_changes_nothing(self, rest_api, monkeypatch, database_name, users, stored_user, entry: str,
                                      is_admin: Any) -> None:
        """Served; the groups stay as stored, the subscription's level is taken"""
        del stored_user  # the fixture only has to have run
        response = ENTRY_POINTS[entry](rest_api, monkeypatch, database_name, is_admin)

        assert response.status_code == HTTPStatus.OK
        stored: dict[str, Any] = _stored(users)
        assert (stored['group_ids'], stored['api_level']) == (STORED_GROUP_IDS, 3)
