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
Functional tests: the object relations of a user holding the server Type only through a conditional assignment
(``site`` equals ``fulda``), the switch Type in full

Two servers - the fulda one in scope, the kassel one not - each related to the same switch. Pinned over the real routes:
the global list shows the fulda relation and not the kassel one (rows and total alike, also when ``?filter=`` names
it); the switch's tab counts one relation and its instances page shows that one; a single read, a delete and a bulk
delete of the kassel relation are a 403 and leave it stored; the fulda relation reads and deletes
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.log_model.cmdb_object_relation_log import CmdbObjectRelationLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model import CmdbObjectRelation
from cmdb.models.relation_model import CmdbRelation
from cmdb.models.type_model import CmdbType
from cmdb.interface.rest_api.routes.relation_routes.relation_constants import BulkDeleteKey
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98900
SERVER_TYPE, SWITCH_TYPE = 98911, 98912
FULDA_SERVER, KASSEL_SERVER, SWITCH = 98921, 98922, 98923
OBJECT_IDS: list[int] = [FULDA_SERVER, KASSEL_SERVER, SWITCH]
RELATION_ID: int = 98931
FULDA_RELATION, KASSEL_RELATION = 98941, 98942
SITE, NAME = 'site', 'name'

LIST_URL: str = '/object_relations/'
TABS_URL: str = '/object_relations/tabs/{object_id}'
INSTANCES_URL: str = '/object_relations/tabs/{object_id}/instances?relation_id={relation_id}&role={role}'
SINGLE_URL: str = '/object_relations/{public_id}'
BULK_URL: str = '/object_relations/delete/many'


def _object(public_id: int, type_id: int, site: str) -> dict[str, Any]:
    """A stored object of the given site"""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc),
            'fields': [{'name': NAME, 'value': f'cond-rel-{public_id}'}, {'name': SITE, 'value': site}]}


def _relation(public_id: int, server_id: int) -> dict[str, Any]:
    """A stored relation from a server to the switch"""
    return {'public_id': public_id, 'relation_id': RELATION_ID,
            'relation_parent_id': server_id, 'relation_parent_type_id': SERVER_TYPE,
            'relation_child_id': SWITCH, 'relation_child_type_id': SWITCH_TYPE, 'field_values': []}


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the objects, the relations and the grants; removed after, with the history the deletes wrote"""
    database = database_manager.connector.client[database_name]
    fields: list[dict[str, Any]] = [{'type': 'text', 'name': NAME, 'label': 'Name'},
                                    {'type': 'text', 'name': SITE, 'label': 'Site'}]
    database[CmdbType.COLLECTION].insert_many([make_type_doc(SERVER_TYPE, 'cond-rel-server', None, fields),
                                               make_type_doc(SWITCH_TYPE, 'cond-rel-switch', None, fields)])
    database[CmdbObject.COLLECTION].insert_many([_object(FULDA_SERVER, SERVER_TYPE, 'fulda'),
                                                 _object(KASSEL_SERVER, SERVER_TYPE, 'kassel'),
                                                 _object(SWITCH, SWITCH_TYPE, 'kassel')])
    database[CmdbRelation.COLLECTION].insert_one({
        'public_id': RELATION_ID, 'relation_name': 'cond-rel', 'relation_name_parent': 'Uplinks',
        'relation_name_child': 'Uplinked by', 'relation_icon_parent': 'fas fa-server',
        'relation_icon_child': 'fas fa-network-wired', 'relation_color_parent': '#111111',
        'relation_color_child': '#222222', 'parent_type_ids': [SERVER_TYPE], 'child_type_ids': [SWITCH_TYPE]})
    database[CmdbObjectRelation.COLLECTION].insert_many([_relation(FULDA_RELATION, FULDA_SERVER),
                                                         _relation(KASSEL_RELATION, KASSEL_SERVER)])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SERVER_TYPE,), SITE, 'fulda', full_type_ids=(SWITCH_TYPE,), operations=('view', 'edit')))

    yield access

    remove_conditional_access(database, access)
    database[CmdbObjectRelation.COLLECTION].delete_many({'relation_id': RELATION_ID})
    database[CmdbObjectRelationLog.COLLECTION].delete_many(
        {'object_relation_id': {'$in': [FULDA_RELATION, KASSEL_RELATION]}})
    database[CmdbRelation.COLLECTION].delete_many({'public_id': RELATION_ID})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SERVER_TYPE, SWITCH_TYPE]}})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


def _stored(database_manager: MongoDatabaseManager, database_name: str) -> set[int]:
    """The relations of the seeded definition still stored"""
    return {document['public_id'] for document in database_manager.connector.client[database_name][
        CmdbObjectRelation.COLLECTION].find({'relation_id': RELATION_ID})}


def test_the_list_shows_the_relation_in_scope(rest_api, access: ConditionalAccess) -> None:
    """Rows and total alike"""
    response = rest_api.get(f'{LIST_URL}?limit=0', **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    body: dict[str, Any] = response.get_json()
    listed: set[int] = {row['public_id'] for row in body['results']}
    assert FULDA_RELATION in listed and KASSEL_RELATION not in listed
    assert body['total'] == len(body['results'])


def test_a_filter_naming_the_hidden_relation_finds_nothing(rest_api, access: ConditionalAccess) -> None:
    """The join runs ahead of the caller's filter"""
    response = rest_api.get(f'{LIST_URL}?filter={{"public_id": {KASSEL_RELATION}}}', **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert (response.get_json()['results'], response.get_json()['total']) == ([], 0)


def test_the_switch_s_tab_counts_the_relation_in_scope(rest_api, access: ConditionalAccess) -> None:
    """One relation, not two"""
    response = rest_api.get(TABS_URL.format(object_id=SWITCH), **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert [tab['count'] for tab in response.get_json()['results']] == [1]


def test_the_switch_s_instances_show_the_relation_in_scope(rest_api, access: ConditionalAccess) -> None:
    """The fulda relation; total one"""
    response = rest_api.get(INSTANCES_URL.format(object_id=SWITCH, relation_id=RELATION_ID, role='child'),
                            **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    body: dict[str, Any] = response.get_json()
    assert body['total'] == 1
    assert [row['public_id'] for row in body['results']] == [FULDA_RELATION]


def test_the_single_read_judges_the_server(rest_api, access: ConditionalAccess) -> None:
    """The fulda relation answers, the kassel one is a 403"""
    assert rest_api.get(SINGLE_URL.format(public_id=FULDA_RELATION), **_as(access)).status_code == HTTPStatus.OK
    assert rest_api.get(SINGLE_URL.format(public_id=KASSEL_RELATION),
                        **_as(access)).status_code == HTTPStatus.FORBIDDEN


def test_a_delete_of_the_hidden_relation_is_refused(rest_api, access: ConditionalAccess,
                                                    database_manager: MongoDatabaseManager,
                                                    database_name: str) -> None:
    """A 403; both stay stored; the fulda relation then deletes"""
    assert rest_api.delete(SINGLE_URL.format(public_id=KASSEL_RELATION),
                           **_as(access)).status_code == HTTPStatus.FORBIDDEN
    assert _stored(database_manager, database_name) == {FULDA_RELATION, KASSEL_RELATION}

    assert rest_api.delete(SINGLE_URL.format(public_id=FULDA_RELATION),
                           **_as(access)).status_code == HTTPStatus.ACCEPTED
    assert _stored(database_manager, database_name) == {KASSEL_RELATION}


def test_a_bulk_delete_holding_the_hidden_relation_deletes_nothing(rest_api, access: ConditionalAccess,
                                                                   database_manager: MongoDatabaseManager,
                                                                   database_name: str) -> None:
    """All or nothing: a 403 naming the kassel relation"""
    response = rest_api.post(BULK_URL, json={BulkDeleteKey.TARGET_IDS.value: [FULDA_RELATION, KASSEL_RELATION]},
                             **_as(access))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert str(KASSEL_RELATION) in response.get_json()['message']
    assert _stored(database_manager, database_name) == {FULDA_RELATION, KASSEL_RELATION}


def test_a_bulk_delete_of_the_relation_in_scope_deletes_it(rest_api, access: ConditionalAccess,
                                                           database_manager: MongoDatabaseManager,
                                                           database_name: str) -> None:
    """The fulda relation only"""
    response = rest_api.post(BULK_URL, json={BulkDeleteKey.TARGET_IDS.value: [FULDA_RELATION]}, **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert _stored(database_manager, database_name) == {KASSEL_RELATION}
