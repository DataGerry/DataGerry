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
Functional tests: the person records of a user holding the person group Type only through a conditional assignment
(the group's ``name`` equals ``Ops``), the person Type in full

One person, Ada, a member of two groups - Ops in scope, Dev not. Pinned over the real routes: the group list shows Ops
and not Dev (rows and total alike); Ada's record and her object's group selection name Ops only; a membership change
naming Dev is a 403 and changes nothing, and saving the groups the user sees keeps Ada in Dev
"""
import json
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.object_model import CmdbObject
from cmdb.models.special_type_model.person_type_constants import PersonGroupField
from cmdb.models.special_type_model.special_type_enum import SpecialType
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.person_objects import (
    TEST_PERSON_GROUP_TYPE_ID,
    TEST_PERSON_TYPE_ID,
    person_object_doc,
    purge_person_objects,
    seed_person_objects,
)
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 99820
ADA: int = 99851
OPS, DEV = 99852, 99853
GROUPS: dict[int, str] = {OPS: 'Ops', DEV: 'Dev'}
OBJECT_IDS: list[int] = [ADA, OPS, DEV]
ADA_BODY: dict[str, Any] = {'display_name': 'Ada', 'first_name': 'Ada', 'last_name': 'Lovelace', 'phone_number': '',
                             'email': ''}

PERSONS_URL: str = '/persons'
GROUPS_URL: str = '/person_groups'
OBJECT_GROUPS_URL: str = '/objects/{object_id}/person_groups'


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """Ada, both groups holding her, and the grants; removed after"""
    seed_person_objects(database_manager, database_name, persons={ADA: 'Ada'})
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)

    for group_id, name in GROUPS.items():
        document: dict[str, Any] = person_object_doc(group_id, SpecialType.PERSON_GROUP, name)
        document['fields'].append({'name': PersonGroupField.MEMBERS.value, 'value': [ADA]})
        objects.replace_one({'public_id': group_id}, document, upsert=True)

    database = database_manager.connector.client[database_name]
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (TEST_PERSON_GROUP_TYPE_ID,), PersonGroupField.NAME.value, 'Ops',
        full_type_ids=(TEST_PERSON_TYPE_ID,), operations=('view', 'edit')))

    yield access

    remove_conditional_access(database, access)
    purge_person_objects(database_manager, database_name, OBJECT_IDS)


def _members(database_manager: MongoDatabaseManager, database_name: str, group_id: int) -> Any:
    """A group's stored members"""
    document: dict[str, Any] = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one(
        {'public_id': group_id})

    return next(entry['value'] for entry in document['fields'] if entry['name'] == PersonGroupField.MEMBERS.value)


def test_the_group_list_shows_the_group_in_scope(rest_api, access: ConditionalAccess) -> None:
    """Ops, not Dev; rows and total alike"""
    response = rest_api.get(f'{GROUPS_URL}/', user=access.user, query_string={
        'limit': 0, 'filter': json.dumps({'public_id': {'$in': list(GROUPS)}})})

    assert response.status_code == HTTPStatus.OK, response.get_json()
    body: dict[str, Any] = response.get_json()
    assert ([row['public_id'] for row in body['results']], body['total']) == ([OPS], 1)


def test_the_person_record_names_the_group_in_scope(rest_api, access: ConditionalAccess) -> None:
    """Ada's groups: Ops only"""
    response = rest_api.get(f'{PERSONS_URL}/{ADA}', user=access.user)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert response.get_json()['result']['groups'] == [OPS]


def test_the_object_s_group_selection_names_the_group_in_scope(rest_api, access: ConditionalAccess) -> None:
    """The person tab of Ada's object: Ops only"""
    response = rest_api.get(OBJECT_GROUPS_URL.format(object_id=ADA), user=access.user)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert [group['object_id'] for group in response.get_json()['results']] == [OPS]


def test_a_membership_change_naming_the_hidden_group_is_refused(rest_api, access: ConditionalAccess,
                                                                database_manager: MongoDatabaseManager,
                                                                database_name: str) -> None:
    """Dev named: a 403; nothing changes"""
    database_manager.get_collection(CmdbObject.COLLECTION, database_name).update_one(
        {'public_id': DEV, 'fields.name': PersonGroupField.MEMBERS.value}, {'$set': {'fields.$.value': []}})

    response = rest_api.put(f'{PERSONS_URL}/{ADA}', user=access.user, json={**ADA_BODY, 'groups': [OPS, DEV]})

    assert response.status_code == HTTPStatus.FORBIDDEN, response.get_json()
    assert _members(database_manager, database_name, DEV) == []


def test_the_hidden_membership_is_kept(rest_api, access: ConditionalAccess, database_manager: MongoDatabaseManager,
                                       database_name: str) -> None:
    """Saving the groups the user sees leaves Dev - which it does not see - as it is"""
    response = rest_api.put(f'{PERSONS_URL}/{ADA}', user=access.user, json={**ADA_BODY, 'groups': [OPS]})

    assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
    assert _members(database_manager, database_name, DEV) == [ADA]
    assert _members(database_manager, database_name, OPS) == [ADA]
