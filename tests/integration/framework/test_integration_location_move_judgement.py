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
Integration tests: ``location_helper.abort_unless_move_allowed`` against the stored access rules and the location tree

A group editing only within location A: the judgement computes the moved state's scope block from the stored tree - a
move inside A passes, a move to B or to the top level is refused, and an object the group may not read is refused
before its edit is judged
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest
from werkzeug.exceptions import Forbidden

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_helper import abort_unless_move_allowed
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID: int = 96351
LOCATION_A, LOCATION_B, SUB_A, PLACED, HIDDEN = 96352, 96353, 96354, 96355, 96356
NODE_A, NODE_B, NODE_SUB_A = 96357, 96358, 96359
GROUP_ID: int = 96360
VIEW_ROLE, EDIT_ROLE = 96361, 96362
ROOT_NODE: int = 1
OBJECT_IDS: list[int] = [LOCATION_A, LOCATION_B, SUB_A, PLACED, HIDDEN]
USER: CmdbUser = CmdbUser(public_id=96363, user_name='move-judgement', active=True, group_ids=[GROUP_ID])


def _object(public_id: int, host: str, parent: int) -> dict[str, Any]:
    """An object placed under a node"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': 'host', 'value': host, 'type': 'text'},
                       {'name': 'loc', 'value': parent, 'type': 'location'}]}


@pytest.fixture(name='type_document', autouse=True)
def fixture_seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[CmdbType]:
    """A Type (both a location and its placed objects), A > sub-A, B, two objects in A; view all but 'hidden'"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    type_document: dict[str, Any] = {
        'public_id': TYPE_ID, 'name': 'move-judgement', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'selectable_as_parent': True,
        'fields': [{'type': 'text', 'name': 'host', 'label': 'H'}, {'type': 'location', 'name': 'loc', 'label': 'L'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['host']},
                        'sections': [{'type': 'section', 'name': 'm', 'label': 'M', 'fields': ['host', 'loc']}]},
        'acl': {'activated': False, 'groups': {'includes': {}}}}
    database[CmdbType.COLLECTION].insert_one(type_document)
    database[CmdbObject.COLLECTION].insert_many([
        _object(LOCATION_A, 'site-a', ROOT_NODE), _object(LOCATION_B, 'site-b', ROOT_NODE),
        _object(SUB_A, 'room-a', NODE_A), _object(PLACED, 'srv-1', NODE_A), _object(HIDDEN, 'hidden', NODE_A)])
    database[CmdbLocation.COLLECTION].insert_many([
        {'public_id': node, 'name': str(object_id), 'parent': parent, 'object_id': object_id, 'type_id': TYPE_ID}
        for node, object_id, parent in ((NODE_A, LOCATION_A, ROOT_NODE), (NODE_B, LOCATION_B, ROOT_NODE),
                                        (NODE_SUB_A, SUB_A, NODE_A))])
    database[CmdbScopeRole.COLLECTION].insert_many([
        {'public_id': role_id, 'name': f'move-judgement-{role_id}', 'description': '', 'types': [TYPE_ID],
         'operations': operations, 'write_regular_fields': True, 'field_classes': []}
        for role_id, operations in ((VIEW_ROLE, ['view']), (EDIT_ROLE, ['edit']))])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        {'public_id': 96364, 'group_id': GROUP_ID, 'role_id': VIEW_ROLE, 'description': '',
         'scope': [{'field': 'host', 'op': 'not_equals', 'value': 'hidden'}]},
        {'public_id': 96365, 'group_id': GROUP_ID, 'role_id': EDIT_ROLE, 'description': '',
         'scope': [{'within': LOCATION_A}]}])

    yield CmdbType.from_data(type_document)

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [VIEW_ROLE, EDIT_ROLE]}})
    database[CmdbLocation.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})


def _stored(database_manager: MongoDatabaseManager, database_name: str, public_id: int) -> CmdbObject:
    """The object as stored"""
    return CmdbObject.from_data(database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one(
        {'public_id': public_id}, {'_id': 0}))


def test_a_move_inside_the_scope_passes(database_manager: MongoDatabaseManager, database_name: str,
                                        type_document: CmdbType) -> None:
    """From A into sub-A: both states within A"""
    abort_unless_move_allowed(_stored(database_manager, database_name, PLACED), type_document, NODE_SUB_A, USER)


@pytest.mark.parametrize('parent', [NODE_B, ROOT_NODE], ids=['to-B', 'to-the-top'])
def test_a_move_out_of_the_scope_is_refused(database_manager: MongoDatabaseManager, database_name: str,
                                            type_document: CmdbType, parent: int) -> None:
    """The moved state's chain, computed from the stored tree, no longer names A"""
    with pytest.raises(Forbidden):
        abort_unless_move_allowed(_stored(database_manager, database_name, PLACED), type_document, parent, USER)


def test_an_object_the_group_may_not_read_is_refused(database_manager: MongoDatabaseManager, database_name: str,
                                                     type_document: CmdbType) -> None:
    """Within A, but not readable: refused before its edit is judged"""
    with pytest.raises(Forbidden) as refused:
        abort_unless_move_allowed(_stored(database_manager, database_name, HIDDEN), type_document, NODE_SUB_A, USER)

    assert 'read' in refused.value.description
