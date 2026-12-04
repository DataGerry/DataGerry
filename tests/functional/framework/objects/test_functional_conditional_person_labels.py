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
Functional tests: a person Type held only through a conditional assignment - its persons are judged one by one

The person Type is granted where ``department`` equals ``it``; the owning Type in full. Ada (it) is in the user's scope,
Bob (hr) is not, Eve is of a Type granted to another group only. Pinned over the real routes: the picker offers Ada only
(and counts her only); the render labels Ada and withholds Bob and Eve; selecting Bob is a 403 naming him; sending back
what was seen keeps Bob and Eve stored
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.object_model import CmdbObject
from cmdb.models.right_model.right_constants import ObjectRightName
from cmdb.models.type_model import CmdbType
from tests.functional.framework.objects.test_functional_person_selector_objects import _labelled, _type
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
# -------------------------------------------------------------------------------------------------------------------- #

OBJECTS_URL: str = '/objects'
PICKER_URL: str = '/objects/selectable/persons?kinds=PERSON'
BASE_ID: int = 98200
PERSON_TYPE, OTHER_PERSON_TYPE, OWNING_TYPE = 98211, 98212, 98213
ADA, BOB, EVE, HOLDER = 98221, 98222, 98223, 98224
TYPE_IDS: list[int] = [PERSON_TYPE, OTHER_PERSON_TYPE, OWNING_TYPE]
OBJECT_IDS: list[int] = [ADA, BOB, EVE, HOLDER]
DEPARTMENT: str = 'department'
OWNER, MEMBERS = 'owner', 'members'


def _person(public_id: int, type_id: int, label: str, department: str) -> dict[str, Any]:
    """A person with a department"""
    person: dict[str, Any] = _labelled(public_id, type_id, label)
    person['fields'].append({'name': DEPARTMENT, 'type': 'text', 'value': department})

    return person


def _holder(owner: Any, members: Any) -> dict[str, Any]:
    """The owning object's payload"""
    return {'public_id': HOLDER, 'type_id': OWNING_TYPE, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'fields': [{'name': OWNER, 'type': 'person', 'value': owner},
                       {'name': MEMBERS, 'type': 'person', 'value': members}]}


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the persons, the holder and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    person_fields: list[dict[str, Any]] = [{'type': 'text', 'name': 'display_name', 'label': 'Name'},
                                           {'type': 'text', 'name': DEPARTMENT, 'label': 'Department'}]
    selectors: list[dict[str, Any]] = [
        {'type': 'person', 'name': OWNER, 'label': 'Owner', 'selectable': ['PERSON'], 'multiple': False,
         'required': True},
        {'type': 'person', 'name': MEMBERS, 'label': 'Members', 'selectable': ['PERSON'], 'multiple': True},
    ]
    database[CmdbType.COLLECTION].insert_many([
        _type(PERSON_TYPE, 'cond-person', 'PERSON', person_fields),
        _type(OTHER_PERSON_TYPE, 'cond-other-person', 'PERSON', person_fields),
        _type(OWNING_TYPE, 'cond-owning', fields=selectors),
    ])
    database[CmdbObject.COLLECTION].insert_many([
        _person(ADA, PERSON_TYPE, 'Ada', 'it'), _person(BOB, PERSON_TYPE, 'Bob', 'hr'),
        _person(EVE, OTHER_PERSON_TYPE, 'Eve', 'it'),
        {**_holder(ADA, [ADA, BOB, EVE]), 'creation_time': datetime.now(timezone.utc)},
    ])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (PERSON_TYPE,), DEPARTMENT, 'it', full_type_ids=(OWNING_TYPE,), hidden_type_ids=(OTHER_PERSON_TYPE,),
        operations=('view', 'create', 'edit', 'delete'), rights=tuple(right.value for right in ObjectRightName)))

    yield access

    remove_conditional_access(database, access)
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


def _stored(database_manager: MongoDatabaseManager, database_name: str) -> dict[str, Any]:
    """The holder's stored selector values"""
    stored = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one({'public_id': HOLDER})

    return {entry['name']: entry['value'] for entry in stored['fields']}


class TestThePicker:
    """GET /objects/selectable/persons"""

    def test_only_the_person_in_scope_is_offered_and_counted(self, rest_api, access: ConditionalAccess) -> None:
        """Ada - not Bob (out of scope), not Eve (another group's Type)"""
        body = rest_api.get(PICKER_URL, **_as(access)).get_json()

        assert ([entry['object_id'] for entry in body['results']], body['total']) == ([ADA], 1)

    def test_resolving_ids_withholds_the_out_of_scope_person(self, rest_api, access: ConditionalAccess) -> None:
        """Asked by id, Bob is not resolved"""
        body = rest_api.get(f'{PICKER_URL}&ids={ADA},{BOB}', **_as(access)).get_json()

        assert [entry['object_id'] for entry in body['results']] == [ADA]


class TestTheRenderAndTheWrite:
    """GET and PUT /objects/<id>"""

    def test_the_render_labels_the_person_in_scope_only(self, rest_api, access: ConditionalAccess) -> None:
        """Bob and Eve withheld"""
        response = rest_api.get(f'{OBJECTS_URL}/{HOLDER}', **_as(access))

        assert response.status_code == HTTPStatus.OK
        fields = {field['name']: field for field in response.get_json()['fields']}
        assert fields[MEMBERS]['value'] == [ADA]
        assert [person['object_id'] for person in fields[MEMBERS]['persons']] == [ADA]

    def test_selecting_the_out_of_scope_person_is_a_403_naming_him(self, rest_api, access: ConditionalAccess) -> None:
        """Bob as the owner"""
        response = rest_api.put(f'{OBJECTS_URL}/{HOLDER}', json=_holder(BOB, [ADA]), **_as(access))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert str(BOB) in response.get_json()['message']

    def test_sending_back_what_was_seen_keeps_the_withheld_persons(self, rest_api, access: ConditionalAccess,
                                                                    database_manager, database_name) -> None:
        """Bob and Eve, never seen, stay"""
        response = rest_api.put(f'{OBJECTS_URL}/{HOLDER}', json=_holder(ADA, [ADA]), **_as(access))

        assert response.status_code == HTTPStatus.ACCEPTED
        assert sorted(_stored(database_manager, database_name)[MEMBERS]) == [ADA, BOB, EVE]
