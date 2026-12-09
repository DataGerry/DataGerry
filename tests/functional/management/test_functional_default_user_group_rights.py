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
What a member of the default user group reaches beside the objects - through the real REST app

The group as a fresh install seeds it views the IPAM surface (both features licensed here) but not the DocAPI
templates, and may not unassign IPAM addresses: the template list and the IPAM unassign write are the right gate's 403,
the IPAM subnet picker answers
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.models.group_model import USER_GROUP_ID
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

USER_ID: int = 89341
USER_NAME: str = 'default-group-rights'
MISSING_ID: int = 987654

IPAM_SUBNET_URL: str = '/ipam/subnet/'
IPAM_UNASSIGN_URL: str = f'/ipam/subnet/overview/{MISSING_ID}/unassign'
DOCAPI_TEMPLATES_URL: str = '/docapi/template/'
DOCAPI_TEMPLATE_VIEW: str = 'base.docapi.template.view'
IPAM_EDIT: str = 'base.framework.ipam.edit'


@pytest.fixture(autouse=True)
def _licensed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every feature licensed, so the routes answer their right gates rather than the licence"""
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, _feature: True)


@pytest.fixture(name='member')
def fixture_member(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[CmdbUser]:
    """An active user in the default user group alone"""
    users = database_manager.get_collection(CmdbUser.COLLECTION, database_name)
    users.delete_many({'public_id': USER_ID})
    users.insert_one({'public_id': USER_ID, 'user_name': USER_NAME, 'active': True, 'group_ids': [USER_GROUP_ID],
                      'registration_time': datetime.now(timezone.utc)})

    yield CmdbUser(public_id=USER_ID, user_name=USER_NAME, active=True, group_ids=[USER_GROUP_ID])

    users.delete_many({'public_id': USER_ID})


def _refused_for(response: Any, right: str) -> bool:
    """The right gate's 403 naming ``right``"""
    return response.status_code == HTTPStatus.FORBIDDEN and right in response.get_json()['message']


def test_the_ipam_subnet_picker_answers(rest_api, member: CmdbUser) -> None:
    """The IPAM view right"""
    assert rest_api.get(IPAM_SUBNET_URL, user=member).status_code == HTTPStatus.OK


def test_the_ipam_unassign_is_refused(rest_api, member: CmdbUser) -> None:
    """No IPAM edit right"""
    response = rest_api.post(IPAM_UNASSIGN_URL, json={'object_ids': []}, user=member)

    assert _refused_for(response, IPAM_EDIT)


def test_the_docapi_templates_are_refused(rest_api, member: CmdbUser) -> None:
    """No DocAPI template view right - the administrator still lists them"""
    assert _refused_for(rest_api.get(DOCAPI_TEMPLATES_URL, user=member), DOCAPI_TEMPLATE_VIEW)
    assert rest_api.get(DOCAPI_TEMPLATES_URL).status_code == HTTPStatus.OK
