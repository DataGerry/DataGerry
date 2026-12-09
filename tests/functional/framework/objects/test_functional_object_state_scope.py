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
Functional tests: ``PUT /objects/state/<id>`` judges the object itself, like every edit route

The caller views every server but edits only those whose site is fulda. Pinned over the real route: deactivating the
fulda server passes; deactivating the kassel server is a 403 and leaves it active - the same answer the edit route
gives for that object; re-sending the stored state of the kassel server writes nothing and passes
"""
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType

from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 97650
SERVER: int = 97690
FULDA_SERVER, KASSEL_SERVER = 97691, 97692
VIEW_ROLE, VIEW_ASSIGNMENT = 97693, 97694
SITE: str = 'site'
STATE_URL: str = '/objects/state/{public_id}'


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The server Type, two servers, an edit grant where the site is fulda and a view grant on every server"""
    database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_one(
        make_type_doc(SERVER, 'state-scope-server', None, [{'type': 'text', 'name': SITE, 'label': 'Site'}]))
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(FULDA_SERVER, SERVER, [{'name': SITE, 'value': 'fulda'}]),
        make_object_doc(KASSEL_SERVER, SERVER, [{'name': SITE, 'value': 'kassel'}])])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SERVER,), SITE, 'fulda', operations=('view', 'edit')))
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': VIEW_ROLE, 'name': 'state-scope-view', 'description': '', 'types': [SERVER],
        'operations': ['view'], 'write_regular_fields': False, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': VIEW_ASSIGNMENT, 'group_id': access.group_id, 'role_id': VIEW_ROLE, 'scope': '*',
        'description': ''})

    yield access

    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': VIEW_ASSIGNMENT})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': VIEW_ROLE})
    remove_conditional_access(database, access)
    database[CmdbObject.COLLECTION].delete_many({'type_id': SERVER})
    database[CmdbType.COLLECTION].delete_many({'public_id': SERVER})


def _active(database_manager: MongoDatabaseManager, database_name: str, public_id: int) -> Any:
    """The stored active flag of an object"""
    return database_manager.connector.client[database_name][CmdbObject.COLLECTION].find_one(
        {'public_id': public_id}, {'active': 1})['active']


class TestStateChangeIsJudgedOnTheObject:
    """The edit grant's condition decides, not the Type alone"""

    def test_an_object_in_scope_is_deactivated(self, rest_api, access: ConditionalAccess,
                                               database_manager: MongoDatabaseManager, database_name: str) -> None:
        """The fulda server matches the edit grant"""
        response = rest_api.put(STATE_URL.format(public_id=FULDA_SERVER), json=False, user=access.user)

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        assert _active(database_manager, database_name, FULDA_SERVER) is False

    def test_an_object_out_of_scope_is_a_403_and_stays_active(
            self, rest_api, access: ConditionalAccess, database_manager: MongoDatabaseManager,
            database_name: str) -> None:
        """The kassel server is viewable but not editable"""
        response = rest_api.put(STATE_URL.format(public_id=KASSEL_SERVER), json=False, user=access.user)

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert _active(database_manager, database_name, KASSEL_SERVER) is True

    def test_the_edit_route_gives_the_same_answer(self, rest_api, access: ConditionalAccess) -> None:
        """The state route and the edit route agree on the out-of-scope object"""
        stored: dict[str, Any] = make_object_doc(KASSEL_SERVER, SERVER, [{'type': 'text', 'name': SITE,
                                                                          'value': 'kassel'}])
        payload: dict[str, Any] = {key: stored[key] for key in ('public_id', 'type_id', 'author_id', 'version')}
        response = rest_api.put(f'/objects/{KASSEL_SERVER}', json={**payload, 'fields': stored['fields'],
                                                                   'active': False}, user=access.user)

        assert response.status_code == HTTPStatus.FORBIDDEN

    def test_resending_the_stored_state_writes_nothing_and_passes(self, rest_api, access: ConditionalAccess) -> None:
        """No change, so nothing to judge - the answer is the stored object"""
        response = rest_api.put(STATE_URL.format(public_id=KASSEL_SERVER), json=True, user=access.user)

        assert response.status_code == HTTPStatus.ACCEPTED
