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
Integration tests for cmdb.database.updater.versions.updater_20261202 against a real MongoDB

A database from an older version: a Type whose location field is called ``client-location`` with an object placed
through it and a report naming it; a Type with two location fields; a Type a Field Rule's trigger names the field of;
and a Type already sound. The first is renamed on its objects, its report and itself - and then passes the structure
rule every Type write applies; the two the rename would guess on stay as they were; the sound one is untouched. A
second run writes nothing, and a run interrupted after the objects resumes to the same end
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.database.updater.versions import updater_20261202 as module
from cmdb.database.updater.versions.updater_20261202 import Update20261202
from cmdb.models.type_model.type_structure_rules import validate_type_structure
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-updater-20261202'
TYPES: str = 'framework.types'
OBJECTS: str = 'framework.objects'
REPORTS: str = 'framework.reports'
FIELD_RULES: str = 'access.fieldRules'
RESERVED: str = 'dg_location'
OLD: str = 'client-location'
CLIENT_TYPE_ID: int = 61
TWO_LOCATIONS_TYPE_ID: int = 62
RULED_TYPE_ID: int = 63
SOUND_TYPE_ID: int = 64
CLIENT_ID: int = 611
UNPLACED_ID: int = 612
RULED_OBJECT_ID: int = 631
REPORT_ID: int = 71
NODE_ID: int = 81
REPORT_QUERY: str = (f"{{'$and': [{{'fields': {{'$elemMatch': {{'name': '{OLD}', 'value': {{'$eq': {NODE_ID}}}}}}}}}, "
                     f"{{'type_id': {CLIENT_TYPE_ID}}}]}}")


def _type(public_id: int, *fields: dict[str, Any]) -> dict[str, Any]:
    """A stored Type: a host field plus the given ones, one section, summary on the host."""
    all_fields: list[dict[str, Any]] = [{'type': 'text', 'name': 'host', 'label': 'Host'}, *fields]

    return {'public_id': public_id, 'name': f'type-{public_id}', 'label': f'Type {public_id}', 'author_id': 1,
            'active': True, 'version': '1.0.0', 'fields': all_fields,
            'render_meta': {'icon': 'fa-cube', 'externals': [],
                            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main',
                                          'fields': [field['name'] for field in all_fields]}],
                            'summary': {'fields': ['host']}}}


def _location(name: str) -> dict[str, Any]:
    """A location field definition."""
    return {'type': 'location', 'name': name, 'label': 'Raum:'}


def _object(public_id: int, type_id: int, location_name: str, node: int | None) -> dict[str, Any]:
    """A stored object with a host row and a location row."""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'fields': [{'name': 'host', 'value': f'pc-{public_id}', 'type': 'text'},
                       {'name': location_name, 'value': node, 'type': 'location'}]}


@pytest.fixture(name='scratch')
def fixture_scratch(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[str, Any]]:
    """A database from an older version; dropped before and after"""
    name: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(name)
    database = client[name]
    database[TYPES].insert_many([
        _type(CLIENT_TYPE_ID, _location(OLD)),
        _type(TWO_LOCATIONS_TYPE_ID, _location('room'), _location('desk')),
        _type(RULED_TYPE_ID, _location(OLD)),
        _type(SOUND_TYPE_ID, _location(RESERVED)),
    ])
    database[OBJECTS].insert_many([
        _object(CLIENT_ID, CLIENT_TYPE_ID, OLD, NODE_ID), _object(UNPLACED_ID, CLIENT_TYPE_ID, OLD, None),
        _object(RULED_OBJECT_ID, RULED_TYPE_ID, OLD, NODE_ID),
    ])
    database[REPORTS].insert_one({
        'public_id': REPORT_ID, 'type_id': CLIENT_TYPE_ID, 'name': 'placed clients', 'selected_fields': ['host', OLD],
        'conditions': {'condition': 'and', 'rules': [{'field': OLD, 'operator': '=', 'value': NODE_ID}]},
        'report_query': {'data': REPORT_QUERY},
    })
    database[FIELD_RULES].insert_one({'public_id': 1, 'name': 'moved', 'active': True, 'types': [RULED_TYPE_ID],
                                      'when': {'changed': [OLD]}, 'set': {'host': 'moved'}})

    yield name, database

    client.drop_database(name)


def _stored(database: Any, collection: str) -> dict[int, dict[str, Any]]:
    """A collection without _id, by public_id"""
    return {document['public_id']: document for document in database[collection].find({}, {'_id': 0})}


def _row_names(document: dict[str, Any]) -> list[str]:
    """The names of an object's rows"""
    return [row['name'] for row in document['fields']]


def test_the_misnamed_type_is_renamed_everywhere(database_manager: MongoDatabaseManager,
                                                 scratch: tuple[str, Any]) -> None:
    """Its objects' rows, its report, itself - and it now passes the rule every Type write applies"""
    name, database = scratch
    assert validate_type_structure(_stored(database, TYPES)[CLIENT_TYPE_ID])

    Update20261202(database_manager, name).start_update()

    client_type: dict[str, Any] = _stored(database, TYPES)[CLIENT_TYPE_ID]
    objects = _stored(database, OBJECTS)
    report = _stored(database, REPORTS)[REPORT_ID]

    assert [field['name'] for field in client_type['fields']] == ['host', RESERVED]
    assert client_type['render_meta']['sections'][0]['fields'] == ['host', RESERVED]
    assert validate_type_structure(client_type) is None
    assert _row_names(objects[CLIENT_ID]) == _row_names(objects[UNPLACED_ID]) == ['host', RESERVED]
    assert objects[CLIENT_ID]['fields'][1]['value'] == NODE_ID
    assert report['selected_fields'] == ['host', RESERVED]
    assert report['conditions']['rules'][0]['field'] == RESERVED
    assert f"'name': '{RESERVED}'" in report['report_query']['data'] and OLD not in report['report_query']['data']


def test_the_types_the_rename_would_guess_on_are_left(database_manager: MongoDatabaseManager,
                                                      scratch: tuple[str, Any],
                                                      caplog: pytest.LogCaptureFixture) -> None:
    """Two location fields; a Field Rule trigger naming the field - each untouched and warned about by id"""
    name, database = scratch
    before_types, before_objects = _stored(database, TYPES), _stored(database, OBJECTS)

    Update20261202(database_manager, name).start_update()

    after_types, after_objects = _stored(database, TYPES), _stored(database, OBJECTS)
    for type_id in (TWO_LOCATIONS_TYPE_ID, RULED_TYPE_ID, SOUND_TYPE_ID):
        assert after_types[type_id] == before_types[type_id]
    assert after_objects[RULED_OBJECT_ID] == before_objects[RULED_OBJECT_ID]
    assert f'Type ID:{TWO_LOCATIONS_TYPE_ID}' in caplog.text and module.SKIP_SEVERAL_LOCATIONS in caplog.text
    assert f'Type ID:{RULED_TYPE_ID}' in caplog.text and module.SKIP_FIELD_RULE in caplog.text
    assert f'Type ID:{SOUND_TYPE_ID}' not in caplog.text


def test_an_object_holding_both_names_leaves_its_type(database_manager: MongoDatabaseManager,
                                                     scratch: tuple[str, Any]) -> None:
    """Which row is the location would be a guess - the Type and its objects stay"""
    name, database = scratch
    database[OBJECTS].update_one({'public_id': CLIENT_ID},
                                 {'$push': {'fields': {'name': RESERVED, 'value': None, 'type': 'location'}}})
    before = [_stored(database, collection) for collection in (TYPES, OBJECTS, REPORTS)]

    Update20261202(database_manager, name).start_update()

    after = [_stored(database, collection) for collection in (TYPES, OBJECTS, REPORTS)]
    assert after[0][CLIENT_TYPE_ID] == before[0][CLIENT_TYPE_ID]
    assert after[1] == before[1] and after[2] == before[2]


def test_a_second_run_writes_nothing(database_manager: MongoDatabaseManager, scratch: tuple[str, Any]) -> None:
    """Re-run safe"""
    name, database = scratch
    Update20261202(database_manager, name).start_update()
    after = [_stored(database, collection) for collection in (TYPES, OBJECTS, REPORTS)]

    Update20261202(database_manager, name).start_update()

    assert [_stored(database, collection) for collection in (TYPES, OBJECTS, REPORTS)] == after


def test_a_run_interrupted_after_the_objects_resumes_to_the_same_end(database_manager: MongoDatabaseManager,
                                                                     scratch: tuple[str, Any]) -> None:
    """The objects renamed, the Type not yet: the next run finds the Type again and finishes"""
    name, database = scratch
    database[OBJECTS].update_many({'type_id': CLIENT_TYPE_ID, 'fields.name': OLD},
                                  {'$set': {'fields.$[row].name': RESERVED}}, array_filters=[{'row.name': OLD}])

    Update20261202(database_manager, name).start_update()

    assert validate_type_structure(_stored(database, TYPES)[CLIENT_TYPE_ID]) is None
    assert _row_names(_stored(database, OBJECTS)[CLIENT_ID]) == ['host', RESERVED]
    assert _stored(database, REPORTS)[REPORT_ID]['selected_fields'] == ['host', RESERVED]
