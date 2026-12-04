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
Functional tests: the Field Rules run on a placement change - a location move, a Rack member joining or leaving

Over the real routes, on the Rack-locations fixture (a Rack type, a member type with a location field, a parent node). A
rule on the member type fires when its location field changes and sets its name. Pinned per route: the rule's value is
stored with the placement, the version bumped and the editor stamped, and the change log records an EDIT naming the
rule under the route's comment; without a rule the placement stays the plain field write (no version, no log); a value
the field refuses is a 400 naming the rule and nothing of the placement is written
"""
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbFieldRule
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.log_model.log_action_enum import LogAction
from cmdb.models.type_model import CmdbType
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import ObjectLogComment
# The Rack-locations fixture: its autouse fixtures seed the Types, the objects and the parent node for every test here
from tests.functional.framework.test_functional_rack_locations import (  # pylint: disable=unused-import
    ALL_OBJECT_IDS,
    LOCATION_FIELD,
    MEMBER_WITH_FIELD_ID,
    NAME_FIELD,
    PARENT_NODE_ID,
    RACK_ID,
    RACKS_URL,
    SECOND_MEMBER_ID,
    SEED_VERSION,
    WITH_LOCATION_TYPE_ID,
    _ipam_licensed,
    _mount,
    _node_of,
    _place_rack,
    _seed_types,
    fixture_collections,
)
# -------------------------------------------------------------------------------------------------------------------- #

FIELD_RULES_URL: str = '/access/field_rules'
RULE_NAME: str = 'mark-placed'
RULE_VALUE: str = 'placed'
REFUSING_PATTERN: str = '^[0-9]+$'
ADMIN_ID: int = 1
# Both of a member's own fields change - its location and the name the rule sets: the version rule's major bump
BUMPED_VERSION: str = '2.0.0'


@pytest.fixture(name='rules', autouse=True)
def fixture_rules(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The Field Rules collection, emptied after each test, with the change-log entries of the seeded objects"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbFieldRule.COLLECTION].count_documents({}) == 0, 'a Field Rule left by another test'

    yield database[CmdbFieldRule.COLLECTION]

    database[CmdbFieldRule.COLLECTION].delete_many({})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': ALL_OBJECT_IDS}})


def _create_rule(rest_api: Any) -> int:
    """The rule on the member type: its location changing sets its name"""
    response = rest_api.post(FIELD_RULES_URL, json={
        'name': RULE_NAME, 'description': 'Mark a placed member', 'types': [WITH_LOCATION_TYPE_ID],
        'when': {'changed': [LOCATION_FIELD]}, 'set': {NAME_FIELD: RULE_VALUE},
    })
    assert response.status_code == HTTPStatus.CREATED, response.get_json()

    return response.get_json()['result_id']


def _refuse_the_rule_value(database_manager: MongoDatabaseManager, database_name: str) -> None:
    """The member type's name pattern - set after the rule was stored - refuses the rule's value"""
    database_manager.get_collection(CmdbType.COLLECTION, database_name).update_one(
        {'public_id': WITH_LOCATION_TYPE_ID, 'fields.name': NAME_FIELD},
        {'$set': {'fields.$.regex': REFUSING_PATTERN}},
    )


@pytest.fixture(name='refusing_type')
def fixture_refusing_type(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The refusing pattern for one test - the Types are seeded once for the module, so it is taken off after"""
    _refuse_the_rule_value(database_manager, database_name)

    yield

    database_manager.get_collection(CmdbType.COLLECTION, database_name).update_one(
        {'public_id': WITH_LOCATION_TYPE_ID, 'fields.name': NAME_FIELD}, {'$unset': {'fields.$.regex': ''}},
    )


def _value(objects: Any, object_id: int, name: str) -> Any:
    """One stored field value"""
    stored: dict[str, Any] = objects.find_one({'public_id': object_id})

    return next(entry['value'] for entry in stored['fields'] if entry['name'] == name)


def _edit_logs(database_manager: MongoDatabaseManager, database_name: str, object_id: int) -> list[dict[str, Any]]:
    """The EDIT change-log entries of one object"""
    return list(database_manager.get_collection(CmdbMetaLog.COLLECTION, database_name).find(
        {'object_id': object_id, 'action': LogAction.EDIT.value}))


def _assert_the_rule_was_recorded(objects: Any, database_manager: MongoDatabaseManager, database_name: str,
                                  object_id: int, rule_id: int, comment: str) -> None:
    """The value stored, the version bumped, the editor stamped, one EDIT entry naming the rule under the comment"""
    stored: dict[str, Any] = objects.find_one({'public_id': object_id})
    assert _value(objects, object_id, NAME_FIELD) == RULE_VALUE
    assert (stored['version'], stored['editor_id']) == (BUMPED_VERSION, ADMIN_ID)

    logs: list[dict[str, Any]] = _edit_logs(database_manager, database_name, object_id)
    assert [log['comment'] for log in logs] == [comment]
    assert [(change['rule_id'], change['rule_name'], change['field'], change['after'])
            for change in logs[0]['rule_changes']] == [(rule_id, RULE_NAME, NAME_FIELD, RULE_VALUE)]


def _move(rest_api: Any, object_id: int, parent: int | None = PARENT_NODE_ID) -> Any:
    """PATCH one object's placement"""
    return rest_api.patch(f'/locations/{object_id}/parent', json={'parent': parent})


def _move_all(rest_api: Any, object_ids: list[int], parent: int | None = PARENT_NODE_ID) -> Any:
    """PATCH several objects' placements"""
    return rest_api.patch('/locations/parents', json={'object_ids': object_ids, 'parent': parent})


class TestTheSingleMove:
    """PATCH /locations/<object_id>/parent"""

    def test_a_triggered_rule_is_written_and_logged(self, rest_api, collections, database_manager,
                                                    database_name) -> None:
        """Placed, renamed by the rule, bumped, logged"""
        objects, _, _ = collections
        rule_id: int = _create_rule(rest_api)

        assert _move(rest_api, MEMBER_WITH_FIELD_ID).status_code == HTTPStatus.OK

        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) == PARENT_NODE_ID
        _assert_the_rule_was_recorded(objects, database_manager, database_name, MEMBER_WITH_FIELD_ID, rule_id,
                                      ObjectLogComment.LOCATION_MOVED.value)

    def test_without_a_rule_the_move_stays_the_field_write(self, rest_api, collections, database_manager,
                                                           database_name) -> None:
        """Placed; no version, no log"""
        objects, _, _ = collections

        assert _move(rest_api, MEMBER_WITH_FIELD_ID).status_code == HTTPStatus.OK

        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) == PARENT_NODE_ID
        assert objects.find_one({'public_id': MEMBER_WITH_FIELD_ID})['version'] == SEED_VERSION
        assert not _edit_logs(database_manager, database_name, MEMBER_WITH_FIELD_ID)

    @pytest.mark.usefixtures('refusing_type')
    def test_an_invalid_rule_value_moves_nothing(self, rest_api, collections) -> None:
        """A 400 naming the rule; no field, no node"""
        objects, locations, _ = collections
        _create_rule(rest_api)

        response = _move(rest_api, MEMBER_WITH_FIELD_ID)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert f"'{RULE_NAME}'" in response.get_json()['message']
        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) is None
        assert _node_of(locations, MEMBER_WITH_FIELD_ID) is None


class TestTheBulkMove:
    """PATCH /locations/parents"""

    def test_every_moved_object_gets_the_rule(self, rest_api, collections, database_manager, database_name) -> None:
        """Each object written and logged on its own"""
        objects, _, _ = collections
        rule_id: int = _create_rule(rest_api)

        assert _move_all(rest_api, [MEMBER_WITH_FIELD_ID, SECOND_MEMBER_ID]).status_code == HTTPStatus.OK

        for object_id in (MEMBER_WITH_FIELD_ID, SECOND_MEMBER_ID):
            _assert_the_rule_was_recorded(objects, database_manager, database_name, object_id, rule_id,
                                          ObjectLogComment.LOCATION_MOVED.value)

    @pytest.mark.usefixtures('refusing_type')
    def test_an_invalid_rule_value_moves_nothing_of_the_batch(self, rest_api, collections) -> None:
        """All-or-nothing: neither object is placed"""
        objects, locations, _ = collections
        _create_rule(rest_api)

        assert _move_all(rest_api, [MEMBER_WITH_FIELD_ID, SECOND_MEMBER_ID]).status_code == HTTPStatus.BAD_REQUEST

        for object_id in (MEMBER_WITH_FIELD_ID, SECOND_MEMBER_ID):
            assert _value(objects, object_id, LOCATION_FIELD) is None
            assert _node_of(locations, object_id) is None


class TestTheRackMembership:
    """POST and DELETE /racks/<rack_id>/mounts/"""

    def test_mounting_runs_the_rule(self, rest_api, collections, database_manager, database_name) -> None:
        """The member joins under the rack node; the rule's value is written and logged"""
        objects, locations, _ = collections
        _place_rack(rest_api)
        rule_id: int = _create_rule(rest_api)

        assert _mount(rest_api, MEMBER_WITH_FIELD_ID).status_code == HTTPStatus.CREATED

        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) == _node_of(locations, RACK_ID)['public_id']
        _assert_the_rule_was_recorded(objects, database_manager, database_name, MEMBER_WITH_FIELD_ID, rule_id,
                                      ObjectLogComment.MOUNTED_INTO_RACK.value)

    def test_mounting_into_an_unplaced_rack_runs_no_rule(self, rest_api, collections, database_manager,
                                                         database_name) -> None:
        """The member's field is not written, so nothing triggers"""
        objects, _, _ = collections
        _create_rule(rest_api)

        assert _mount(rest_api, MEMBER_WITH_FIELD_ID).status_code == HTTPStatus.CREATED

        assert objects.find_one({'public_id': MEMBER_WITH_FIELD_ID})['version'] == SEED_VERSION
        assert not _edit_logs(database_manager, database_name, MEMBER_WITH_FIELD_ID)

    @pytest.mark.usefixtures('refusing_type')
    def test_an_invalid_rule_value_mounts_nothing(self, rest_api, collections) -> None:
        """A 400 naming the rule; no membership, no field, no node"""
        objects, locations, mounts = collections
        _place_rack(rest_api)
        _create_rule(rest_api)

        response = _mount(rest_api, MEMBER_WITH_FIELD_ID)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert f"'{RULE_NAME}'" in response.get_json()['message']
        assert mounts.count_documents({'object_id': MEMBER_WITH_FIELD_ID}) == 0
        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) is None
        assert _node_of(locations, MEMBER_WITH_FIELD_ID) is None

    def test_leaving_the_rack_runs_the_rule(self, rest_api, collections, database_manager, database_name) -> None:
        """The field cleared, the rule's value written and logged under the removal"""
        objects, _, _ = collections
        _place_rack(rest_api)
        mount_id: int = _mount(rest_api, MEMBER_WITH_FIELD_ID).get_json()['result_id']
        rule_id: int = _create_rule(rest_api)

        assert rest_api.delete(f'{RACKS_URL}/{RACK_ID}/mounts/{mount_id}').status_code == HTTPStatus.ACCEPTED

        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) is None
        _assert_the_rule_was_recorded(objects, database_manager, database_name, MEMBER_WITH_FIELD_ID, rule_id,
                                      ObjectLogComment.REMOVED_FROM_RACK.value)

    def test_an_invalid_rule_value_keeps_the_member(self, rest_api, collections, database_manager,
                                                    database_name) -> None:
        """A 400; the membership, the field and the node stay"""
        objects, locations, mounts = collections
        _place_rack(rest_api)
        mount_id: int = _mount(rest_api, MEMBER_WITH_FIELD_ID).get_json()['result_id']
        _create_rule(rest_api)
        _refuse_the_rule_value(database_manager, database_name)

        try:
            response = rest_api.delete(f'{RACKS_URL}/{RACK_ID}/mounts/{mount_id}')
        finally:
            database_manager.get_collection(CmdbType.COLLECTION, database_name).update_one(
                {'public_id': WITH_LOCATION_TYPE_ID, 'fields.name': NAME_FIELD}, {'$unset': {'fields.$.regex': ''}},
            )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert mounts.count_documents({'object_id': MEMBER_WITH_FIELD_ID}) == 1
        assert _value(objects, MEMBER_WITH_FIELD_ID, LOCATION_FIELD) == _node_of(locations, RACK_ID)['public_id']
        assert _node_of(locations, MEMBER_WITH_FIELD_ID) is not None
