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
Functional tests for a Type whose location field an older version let be named otherwise than ``dg_location``

Before the update such a Type cannot be saved at all - not unchanged, not renamed, not without the field. After
``updater_20261202`` the same Type is saved unchanged, and its object keeps the room it is placed in under the
reserved name
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions.updater_20261202 import Update20261202
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.type_model.type_constants import DG_LOCATION_FIELD_NAME, TypeStructureError
# -------------------------------------------------------------------------------------------------------------------- #

ROOM_TYPE_ID: int = 57801
CLIENT_TYPE_ID: int = 57802
ROOM_ID: int = 57811
CLIENT_ID: int = 57812
NODE_ID: int = 57821
LEGACY_NAME: str = 'client-location'
ROOM_NAME: str = 'Raum 101'


def _type_doc(public_id: int, name: str, fields: list[dict[str, Any]], selectable: bool) -> dict[str, Any]:
    """A stored CmdbType with its fields in one section."""
    return {'public_id': public_id, 'name': name, 'label': name, 'author_id': 1, 'active': True, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'selectable_as_parent': selectable, 'fields': fields,
            'render_meta': {'icon': 'fa-cube', 'externals': [], 'summary': {'fields': ['hostname']},
                            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main',
                                          'fields': [field['name'] for field in fields]}]}}


def _object_doc(public_id: int, type_id: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """A stored CmdbObject."""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'fields': rows}


@pytest.fixture(name='database', autouse=True)
def fixture_database(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """A room with its node and a client placed in it through a location field called 'client-location'"""
    database = database_manager.connector.client[database_name]

    def _purge() -> None:
        database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [ROOM_TYPE_ID, CLIENT_TYPE_ID]}})
        database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': [ROOM_ID, CLIENT_ID]}})
        database[CmdbLocation.COLLECTION].delete_many({'public_id': NODE_ID})

    _purge()
    hostname: dict[str, Any] = {'type': 'text', 'name': 'hostname', 'label': 'Hostname'}
    database[CmdbType.COLLECTION].insert_many([
        _type_doc(ROOM_TYPE_ID, 'legacy-location-room', [hostname], selectable=True),
        _type_doc(CLIENT_TYPE_ID, 'legacy-location-client',
                  [hostname, {'type': 'location', 'name': LEGACY_NAME, 'label': 'Raum:'}], selectable=False),
    ])
    database[CmdbObject.COLLECTION].insert_many([
        _object_doc(ROOM_ID, ROOM_TYPE_ID, [{'name': 'hostname', 'value': ROOM_NAME, 'type': 'text'}]),
        _object_doc(CLIENT_ID, CLIENT_TYPE_ID, [{'name': 'hostname', 'value': 'pc-7', 'type': 'text'},
                                                {'name': LEGACY_NAME, 'value': NODE_ID, 'type': 'location'}]),
    ])
    database[CmdbLocation.COLLECTION].insert_one({
        'public_id': NODE_ID, 'name': ROOM_NAME, 'parent': 1, 'object_id': ROOM_ID, 'type_id': ROOM_TYPE_ID,
        'type_label': 'legacy-location-room', 'type_icon': 'fa-cube', 'type_selectable': True})

    yield database

    _purge()


def _stored_type(rest_api) -> dict[str, Any]:
    """The client Type as the API answers it"""
    return rest_api.get(f'/types/{CLIENT_TYPE_ID}').get_json()['result']


def _location_rows(database: Any) -> list[dict[str, Any]]:
    """The client's stored location rows"""
    stored: dict[str, Any] = database[CmdbObject.COLLECTION].find_one({'public_id': CLIENT_ID})

    return [row for row in stored['fields'] if row['type'] == 'location']


class TestBeforeTheUpdate:
    """The reported trap: no way to save the Type."""

    def test_the_unchanged_type_cannot_be_saved(self, rest_api) -> None:
        """The structure rule refuses the stored Type itself"""
        response = rest_api.put(f'/types/{CLIENT_TYPE_ID}', json=_stored_type(rest_api))

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert TypeStructureError.RESERVED_LOCATION_FIELD_NAME.format(
            reserved=DG_LOCATION_FIELD_NAME, names=[LEGACY_NAME]) in response.get_json()['message']

    @pytest.mark.parametrize('payload', ['renamed', 'without the field'])
    def test_neither_a_rename_nor_a_removal_gets_out(self, rest_api, payload: str) -> None:
        """The field identifier is immutable while objects exist; a location still held cannot be removed"""
        stored: dict[str, Any] = _stored_type(rest_api)
        location: dict[str, Any] = stored['fields'][1]
        section: dict[str, Any] = stored['render_meta']['sections'][0]

        if payload == 'renamed':
            location['name'] = DG_LOCATION_FIELD_NAME
            section['fields'] = ['hostname', DG_LOCATION_FIELD_NAME]
        else:
            stored['fields'] = stored['fields'][:1]
            section['fields'] = ['hostname']

        assert rest_api.put(f'/types/{CLIENT_TYPE_ID}', json=stored).status_code == HTTPStatus.BAD_REQUEST


class TestAfterTheUpdate:
    """The field renamed on the Type and its objects - the Type saves, the location resolves."""

    @pytest.fixture(autouse=True)
    def _updated(self, database_manager: MongoDatabaseManager, database_name: str) -> None:
        """Runs the update, as at boot"""
        Update20261202(database_manager, database_name).start_update()

    def test_the_unchanged_type_saves(self, rest_api) -> None:
        """The same PUT the reporter's builder sends"""
        stored: dict[str, Any] = _stored_type(rest_api)

        assert [field['name'] for field in stored['fields']] == ['hostname', DG_LOCATION_FIELD_NAME]
        assert rest_api.put(f'/types/{CLIENT_TYPE_ID}', json=stored).status_code == HTTPStatus.ACCEPTED

    def test_the_object_keeps_its_room_under_the_reserved_name(self, database: Any) -> None:
        """The stored node is kept - one location row, renamed"""
        assert _location_rows(database) == [{'name': DG_LOCATION_FIELD_NAME, 'value': NODE_ID, 'type': 'location'}]

    def test_the_object_still_saves(self, rest_api) -> None:
        """An object PUT of the renamed row passes the field checks"""
        stored: dict[str, Any] = rest_api.get(f'/objects/native/{CLIENT_ID}').get_json()

        assert rest_api.put(f'/objects/{CLIENT_ID}', json=stored).status_code == HTTPStatus.ACCEPTED
