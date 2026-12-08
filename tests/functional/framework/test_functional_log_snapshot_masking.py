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
Functional coverage of a change log's snapshot read by someone who may view the logged object but not all it shows

An administrator creates an object whose reference section points at an object of a Type the reader may not view,
its person selector holding a person the reader may view and a group they may not. The create's log stores
everything; every log read answers the reader only what a live render would show them - the section of the hidden Type
left out, the group withheld - and the administrator everything
"""
import json
from http import HTTPStatus
from typing import Any, Iterator

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType

from tests.utils.access_caller import AccessCaller, act_as, remove_access_caller, seed_access_caller
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
from tests.utils.person_objects import TEST_PERSON_TYPE_ID, purge_person_objects, seed_person_objects
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

LOGGED_TYPE_ID: int = 98621
HIDDEN_TYPE_ID: int = 98622
HIDDEN_OBJECT_ID: int = 98652
PERSON_ID: int = 98661
GROUP_ID: int = 98662
HIDDEN_HOST: str = 'hidden-host-98652'
PERSON_NAME: str = 'Ada Visible'
GROUP_NAME: str = 'Group Hidden 98662'
NAME: str = 'name'
SECTION: str = 'hw'
SECTION_FIELD: str = f'{SECTION}-field'
HIDDEN_TYPE_NAME: str = f'log-mask-hidden-{HIDDEN_TYPE_ID}'
OWNER: str = 'owner'


@pytest.fixture(name='caller')
def fixture_caller(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[AccessCaller]:
    """Both Types, the hidden object, the person and the group, the reader viewing the logged Type and persons"""
    database: Database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_many([
        make_type_doc(HIDDEN_TYPE_ID, HIDDEN_TYPE_NAME, fields=[{'type': 'text', 'name': 'host', 'label': 'Host'}]),
        make_type_doc(LOGGED_TYPE_ID, f'log-mask-logged-{LOGGED_TYPE_ID}', fields=[
            {'type': 'text', 'name': NAME, 'label': 'Name'},
            {'type': 'person', 'name': OWNER, 'label': 'Owner', 'selectable': ['PERSON', 'PERSON_GROUP'],
             'multiple': True},
            {'type': 'ref-section-field', 'name': SECTION_FIELD, 'label': 'HW', 'ref_types': [HIDDEN_TYPE_ID]},
        ], sections=[
            {'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [NAME, OWNER]},
            {'type': 'ref-section', 'name': SECTION, 'label': 'HW', 'fields': [SECTION_FIELD],
             'reference': {'type_id': HIDDEN_TYPE_ID, 'section_name': 'information', 'selected_fields': []}},
        ]),
    ])
    database[CmdbObject.COLLECTION].insert_one(
        make_object_doc(HIDDEN_OBJECT_ID, HIDDEN_TYPE_ID, [{'name': 'host', 'value': HIDDEN_HOST, 'type': 'text'}]))
    seed_person_objects(database_manager, database_name, persons={PERSON_ID: PERSON_NAME},
                        groups={GROUP_ID: GROUP_NAME})
    caller: AccessCaller = seed_access_caller(database)
    access: SeededAccess = seed_type_access(database, caller.group_id, [LOGGED_TYPE_ID, TEST_PERSON_TYPE_ID],
                                            [ScopeOperation.VIEW])

    yield caller

    object_ids: list[int] = [document['public_id'] for document in
                             database[CmdbObject.COLLECTION].find({'type_id': LOGGED_TYPE_ID}, {'public_id': 1})]
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': object_ids}})
    database[CmdbObject.COLLECTION].delete_many({'type_id': {'$in': [LOGGED_TYPE_ID, HIDDEN_TYPE_ID]}})
    purge_person_objects(database_manager, database_name, [PERSON_ID, GROUP_ID])
    remove_type_access(database, access)
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [LOGGED_TYPE_ID, HIDDEN_TYPE_ID]}})
    remove_access_caller(database)


def _fields(name: str) -> list[dict[str, Any]]:
    """The object's fields, named as given"""
    return [{'name': NAME, 'type': 'text', 'value': name},
            {'name': SECTION_FIELD, 'type': 'ref-section-field', 'value': HIDDEN_OBJECT_ID},
            {'name': OWNER, 'type': 'person', 'value': [PERSON_ID, GROUP_ID]}]


@pytest.fixture(name='object_id')
def fixture_object_id(rest_api, caller: AccessCaller) -> int:
    """The administrator's create and edit - their logs store everything"""
    del caller  # the fixture only has to have run
    response = rest_api.post('/objects/', json={'type_id': LOGGED_TYPE_ID, 'active': True, 'fields': _fields('a')})
    assert response.status_code == HTTPStatus.OK, response.get_json()
    object_id: int = response.get_json()
    edited = rest_api.patch(f'/objects/{object_id}', json={'fields': [{'name': NAME, 'value': 'b'}]})
    assert edited.status_code == HTTPStatus.ACCEPTED, edited.get_json()

    return object_id


def _logs(rest_api, object_id: int) -> list[dict[str, Any]]:
    """The object's logs as the client sends them"""
    response = rest_api.get(f'/logs/object/{object_id}')
    assert response.status_code == HTTPStatus.OK, response.get_json()

    return response.get_json()['results']


def _field(render_state: str, name: str) -> dict[str, Any] | None:
    """One rendered field of a snapshot; None when it is not there"""
    return next((entry for entry in json.loads(render_state)['fields'] if entry['name'] == name), None)


def test_the_administrator_reads_everything(rest_api, object_id: int) -> None:
    """The person and the group labelled, the section of the hidden Type there"""
    render_state: str = _logs(rest_api, object_id)[0]['render_state']

    assert [entry['label'] for entry in _field(render_state, OWNER)['persons']] == [PERSON_NAME, GROUP_NAME]
    assert _field(render_state, SECTION_FIELD)['references']['type_id'] == HIDDEN_TYPE_ID
    assert 'persons_raw' not in json.loads(render_state)


class TestTheReader:
    """Who may view the logged object, not the hidden Type nor the group"""

    @pytest.fixture(autouse=True)
    def as_reader(self, rest_api, monkeypatch: pytest.MonkeyPatch, caller: AccessCaller, object_id: int) -> None:
        """The test client sends the reader - once the administrator's create is done"""
        del object_id  # the fixture only has to have run
        act_as(monkeypatch, rest_api, caller.user)

    def test_the_list_shows_only_what_a_live_render_would(self, rest_api, object_id: int) -> None:
        """The group withheld, the section left out - nothing of either anywhere in the snapshot"""
        render_state: str = _logs(rest_api, object_id)[0]['render_state']
        owner: dict[str, Any] = _field(render_state, OWNER)

        assert (owner['value'], [entry['label'] for entry in owner['persons']]) == ([PERSON_ID], [PERSON_NAME])
        assert _field(render_state, SECTION_FIELD) is None
        assert GROUP_NAME not in render_state and HIDDEN_TYPE_NAME not in render_state

    def test_the_single_read_answers_the_same(self, rest_api, object_id: int) -> None:
        """The same masking on GET /logs/<id>"""
        listed: dict[str, Any] = _logs(rest_api, object_id)[0]
        response = rest_api.get(f'/logs/{listed["public_id"]}')

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert response.get_json()['render_state'] == listed['render_state']

    def test_the_corresponding_edit_logs_are_masked_too(self, rest_api, object_id: int) -> None:
        """The other edit logs of the object, read from one of them"""
        create_log: dict[str, Any] = next(log for log in _logs(rest_api, object_id) if log['action_name'] == 'CREATE')
        response = rest_api.get(f'/logs/{create_log["public_id"]}/corresponding')

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert [[entry['label'] for entry in _field(log['render_state'], OWNER)['persons']]
                for log in response.get_json()] == [[PERSON_NAME]]
        assert _field(response.get_json()[0]['render_state'], SECTION_FIELD) is None
