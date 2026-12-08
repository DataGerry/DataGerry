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
Functional coverage of the Type pre-checks for a caller who sees only some Objects of the Type

The caller holds the Type through a conditional assignment ("author is me"): two of the five Objects are theirs. Every
Object is placed in the location tree and holds several persons. The pre-checks and the update refusal are judged
over all five, but name only the caller's two: the location usage counts five and lists two, the person usage lists
two and counts three hidden, the narrowing 400 names two and counts three; the delete pre-check counts all five
"""
import json
from http import HTTPStatus
from typing import Any, Iterator

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import PERSON_SELECTOR_SINGLE_MESSAGE
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType

from tests.utils.access_caller import AccessCaller, act_as, remove_access_caller, seed_access_caller
from tests.utils.ipam_doc_builders import make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 98421
ROLE_ID: int = 98431
ASSIGNMENT_ID: int = 98441
CALLERS_IDS: list[int] = [98451, 98452]
OTHER_IDS: list[int] = [98453, 98454, 98455]
SELECTOR: str = 'owner'
LOCATION: str = 'dg_location'
TYPES_URL: str = '/types'
AUTHOR_IS_ME: list[dict[str, Any]] = [{'field': 'author_id', 'op': 'equals', 'value': {'user': 'me'}}]


def _type(multiple: bool = True) -> dict[str, Any]:
    """The Type: a location field and a person selector"""
    return make_type_doc(TYPE_ID, f'pre-check-hidden-{TYPE_ID}', fields=[
        {'type': 'location', 'name': LOCATION, 'label': 'Placed in'},
        {'type': 'person', 'name': SELECTOR, 'label': 'Owner', 'selectable': ['PERSON', 'PERSON_GROUP'],
         'multiple': multiple},
    ])


def _object(public_id: int, author_id: int) -> dict[str, Any]:
    """Placed, holding several persons"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': author_id, 'version': '1.0.0',
            'multi_data_sections': [], 'fields': [{'name': LOCATION, 'type': 'location', 'value': 1},
                                                  {'name': SELECTOR, 'type': 'person', 'value': [11, 12]}]}


@pytest.fixture(name='caller')
def fixture_caller(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[AccessCaller]:
    """The Type, its five Objects, the caller and its conditional assignment; all removed after"""
    database: Database = database_manager.connector.client[database_name]
    caller: AccessCaller = seed_access_caller(database)
    database[CmdbType.COLLECTION].insert_one(_type())
    database[CmdbObject.COLLECTION].insert_many(
        [_object(public_id, caller.user.public_id) for public_id in CALLERS_IDS]
        + [_object(public_id, 1) for public_id in OTHER_IDS])
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': f'pre-check-hidden-{ROLE_ID}', 'description': '', 'types': [TYPE_ID],
        'operations': ['view', 'edit'], 'write_regular_fields': True, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ASSIGNMENT_ID, 'group_id': caller.group_id, 'role_id': ROLE_ID, 'scope': AUTHOR_IS_ME,
        'description': ''})

    yield caller

    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': ASSIGNMENT_ID})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    database[CmdbObject.COLLECTION].delete_many({'type_id': TYPE_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    remove_access_caller(database)


@pytest.fixture(name='as_caller')
def fixture_as_caller(rest_api, monkeypatch: pytest.MonkeyPatch, caller: AccessCaller) -> None:
    """The test client sends the caller"""
    act_as(monkeypatch, rest_api, caller.user)


@pytest.mark.usefixtures('as_caller')
class TestTheConditionalViewer:
    """Judged over every Object, only the visible ones named"""

    def test_the_location_usage(self, rest_api) -> None:
        """Five placed, the caller's two listed"""
        response = rest_api.get(f'{TYPES_URL}/location_field_usage/{TYPE_ID}')

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert response.get_json() == {'in_use': True, 'count': 5, 'object_public_ids': CALLERS_IDS}

    def test_the_person_usage(self, rest_api) -> None:
        """The caller's two listed, three counted"""
        response = rest_api.get(f'{TYPES_URL}/person_field_usage/{TYPE_ID}/{SELECTOR}')

        assert response.status_code == HTTPStatus.OK, response.get_json()
        body: dict[str, Any] = response.get_json()
        assert (body['objects_with_several'], body['hidden_count']) == (CALLERS_IDS, len(OTHER_IDS))

    def test_the_delete_pre_check_counts_every_object(self, rest_api) -> None:
        """What the delete acts on"""
        response = rest_api.get(f'{TYPES_URL}/count_objects/{TYPE_ID}')

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert response.get_json() == len(CALLERS_IDS) + len(OTHER_IDS)

    def test_the_narrowing_refusal_names_only_the_visible_objects(self, rest_api) -> None:
        """A 400 naming the caller's two, the rest counted"""
        response = rest_api.put(f'{TYPES_URL}/{TYPE_ID}',
                                json=json.loads(json.dumps(_type(multiple=False), default=str)))

        assert response.status_code == HTTPStatus.BAD_REQUEST, response.get_json()
        assert response.get_json()['message'] == PERSON_SELECTOR_SINGLE_MESSAGE.format(
            name=SELECTOR, object_ids=f'{CALLERS_IDS[0]}, {CALLERS_IDS[1]}, plus 3 object(s) you cannot see')


def test_an_administrator_sees_every_object(rest_api, caller: AccessCaller) -> None:
    """Nothing hidden: every id listed, nothing counted"""
    del caller  # the fixture only has to have run
    location = rest_api.get(f'{TYPES_URL}/location_field_usage/{TYPE_ID}').get_json()
    persons = rest_api.get(f'{TYPES_URL}/person_field_usage/{TYPE_ID}/{SELECTOR}').get_json()

    assert location['object_public_ids'] == CALLERS_IDS + OTHER_IDS
    assert (persons['objects_with_several'], persons['hidden_count']) == (CALLERS_IDS + OTHER_IDS, 0)
