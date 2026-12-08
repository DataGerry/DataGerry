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
Integration of the Service Portal's `is_admin` flag with the access rules, against a real MongoDB

A portal user's first cloud login creates them in the group the flag names. With the token that login answers, an
administrator reads a Type no assignment names; a member - the default user group, deny by default - is refused it
until an assignment on that group names the Type. Only the portal call and the tenant setup step are stubbed
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.routes import auth_helper
from cmdb.models.access_model import ScopeOperation
from cmdb.models.group_model.group_constants import USER_GROUP_ID
from cmdb.models.type_model import CmdbType
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.section_type_enum import SectionType
from cmdb.models.user_model import CmdbUser

from tests.utils.cloud_mode import enable_hosted_cloud_mode
from tests.utils.service_portal_answers import portal_login_answer, portal_subscription
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

LOGIN_URL: str = '/auth/login'
TYPE_ID: int = 89801
EMAIL: str = 'portal-flag-access@cloud.io'
USER_NAME: str = 'portal-flag-access'
PASSWORD: str = 'portal-password'
NAME_FIELD: str = 'name'
TOKEN_KEY: str = 'token'


def _type_doc() -> dict[str, Any]:
    """A Type no assignment names - only administrators hold it."""
    return {
        'public_id': TYPE_ID, 'name': f'portal-flag-{TYPE_ID}', 'label': 'Portal flag',
        'author_id': CmdbUser.ADMIN_PUBLIC_ID, 'creation_time': datetime.now(timezone.utc), 'active': True,
        'version': '1.0.0',
        'fields': [{'type': FieldType.TEXT.value, 'name': NAME_FIELD, 'label': 'Name'}],
        'render_meta': {
            'icon': 'fa-cube', 'summary': {'fields': [NAME_FIELD]}, 'externals': [],
            'sections': [{'type': SectionType.SECTION.value, 'name': 'main', 'label': 'Main', 'fields': [NAME_FIELD]}],
        },
    }


@pytest.fixture(name='database')
def fixture_database(rest_api, monkeypatch: pytest.MonkeyPatch, database_manager: MongoDatabaseManager,
                     database_name: str):
    """Hosted cloud mode, the unassigned Type stored; the Type and the portal user removed afterwards."""
    database: Database = database_manager.connector.client[database_name]

    def _purge() -> None:
        database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
        database[CmdbUser.COLLECTION].delete_many({'email': EMAIL})

    _purge()
    database[CmdbType.COLLECTION].insert_one(_type_doc())
    enable_hosted_cloud_mode(rest_api, monkeypatch, database_manager)
    # The test tenant is set up already; the login's setup step is not what this test is about
    monkeypatch.setattr(auth_helper, 'ensure_tenant_database', lambda *_args: None)
    yield database
    _purge()


def _first_login(rest_api, monkeypatch: pytest.MonkeyPatch, database_name: str, is_admin: bool) -> dict[str, str]:
    """The portal user's first login; answers the Bearer header of the token it issues."""
    answer = portal_login_answer(EMAIL, USER_NAME, 'digest', [portal_subscription(database_name, is_admin=is_admin)])
    monkeypatch.setattr(auth_helper, 'check_user_in_service_portal', lambda *_args, **_kwargs: answer)
    response = rest_api.post(LOGIN_URL, json={'user_name': EMAIL, 'password': PASSWORD}, unauthorized=True)

    assert response.status_code == HTTPStatus.OK

    return {'HTTP_AUTHORIZATION': f'Bearer {response.get_json()[TOKEN_KEY]}'}


def _read_type(rest_api, header: dict[str, str]) -> int:
    """The status of the user's read of the unassigned Type."""
    return rest_api.get(f'/types/{TYPE_ID}', environ_overrides=header).status_code


def test_an_administrator_holds_the_unassigned_type(rest_api, monkeypatch, database: Database,
                                                    database_name: str) -> None:
    """is_admin true: the administrator group, every Type without an assignment"""
    del database  # the fixture only has to have run
    header: dict[str, str] = _first_login(rest_api, monkeypatch, database_name, is_admin=True)

    assert _read_type(rest_api, header) == HTTPStatus.OK


def test_a_member_holds_only_what_the_user_group_is_assigned(rest_api, monkeypatch, database: Database,
                                                             database_name: str) -> None:
    """is_admin false: the default user group - refused, until an assignment on that group names the Type"""
    header: dict[str, str] = _first_login(rest_api, monkeypatch, database_name, is_admin=False)

    assert _read_type(rest_api, header) == HTTPStatus.FORBIDDEN

    access: SeededAccess = seed_type_access(database, USER_GROUP_ID, [TYPE_ID], [ScopeOperation.VIEW])

    try:
        assert _read_type(rest_api, header) == HTTPStatus.OK
    finally:
        remove_type_access(database, access)
