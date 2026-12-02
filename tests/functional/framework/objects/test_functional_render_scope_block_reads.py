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
Functional tests: a rendered page judged under a ``within`` condition reads the location tree once, not per object

A site and ten devices placed under it, each under the one before (a parent node of its own); a viewer whose only
grant is view + edit on the devices ``within`` the site. The rendered object list judges every object's
``allowed_operations`` on its scope block - computed for the whole page at once (``warm_scope_blocks``), so a page of
ten reads the location tree as often as a page of two
"""
from collections import Counter
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pymongo.collection
import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.object_model import CmdbObject
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.type_model import CmdbType, TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc

DEVICE_TYPE_ID, SITE_TYPE_ID = 96481, 96482
SITE_ID, SITE_NODE = 96483, 96484
FIRST_DEVICE_ID, FIRST_DEVICE_NODE = 96485, 96500
DEVICE_COUNT: int = 10
SMALL_PAGE: int = 2
GROUP_ID, USER_ID, ROLE_ID, ASSIGNMENT_ID = 96520, 96521, 96522, 96523
ROOT_NODE: int = 1
DEVICE_IDS: list[int] = list(range(FIRST_DEVICE_ID, FIRST_DEVICE_ID + DEVICE_COUNT))
OBJECT_IDS: list[int] = [SITE_ID, *DEVICE_IDS]
COUNTED_READS: tuple[str, ...] = ('find', 'aggregate', 'distinct', 'count_documents')
LOCATIONS: str = CmdbLocation.COLLECTION
RIGHTS: list[str] = ['base.framework.object.*', 'base.framework.type.view']


def _field(name: str, value: Any, kind: str) -> dict[str, Any]:
    """A stored field entry"""
    return {'name': name, 'value': value, 'type': kind}


def _parent_node(index: int) -> int:
    """Each device under the one before it, the first under the site - every device has a parent of its own"""
    return SITE_NODE if index == 0 else FIRST_DEVICE_NODE + index - 1


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The site, the devices and their nodes, the viewer and its conditional grant; removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    location_fields: list[dict[str, Any]] = [{'type': 'text', 'name': 'name', 'label': 'Name'},
                                             {'type': 'location', 'name': 'loc', 'label': 'Location'}]
    sections: list[dict[str, Any]] = [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['name', 'loc']}]
    site_type: dict[str, Any] = make_type_doc(SITE_TYPE_ID, 'render-blocks-site', fields=location_fields,
                                              sections=sections)
    site_type[TypeSchemaKey.SELECTABLE_AS_PARENT.value] = True
    database[CmdbType.COLLECTION].insert_many([
        make_type_doc(DEVICE_TYPE_ID, 'render-blocks-device', fields=location_fields, sections=sections), site_type])
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(SITE_ID, SITE_TYPE_ID, [_field('name', 'site', 'text'), _field('loc', ROOT_NODE, 'location')]),
        *[make_object_doc(device_id, DEVICE_TYPE_ID, [_field('name', f'dev-{device_id}', 'text'),
                                                      _field('loc', _parent_node(index), 'location')])
          for index, device_id in enumerate(DEVICE_IDS)]])
    database[CmdbLocation.COLLECTION].insert_many([
        {'public_id': SITE_NODE, 'name': 'site', 'parent': ROOT_NODE, 'object_id': SITE_ID, 'type_id': SITE_TYPE_ID},
        *[{'public_id': FIRST_DEVICE_NODE + index, 'name': f'dev-{index}', 'parent': _parent_node(index),
           'object_id': device_id, 'type_id': DEVICE_TYPE_ID} for index, device_id in enumerate(DEVICE_IDS)]])
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': GROUP_ID, 'name': 'render-blocks', 'label': 'G',
                                                   'rights': RIGHTS})
    database[CmdbUser.COLLECTION].insert_one({'public_id': USER_ID, 'user_name': 'render-blocks', 'active': True,
                                              'group_ids': [GROUP_ID],
                                              'registration_time': datetime.now(timezone.utc)})
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': 'render-blocks', 'description': '', 'types': [DEVICE_TYPE_ID],
        'operations': ['view', 'edit'], 'write_regular_fields': True, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ASSIGNMENT_ID, 'group_id': GROUP_ID, 'role_id': ROLE_ID, 'scope': [{'within': SITE_ID}],
        'description': ''})
    # The stored blocks the list query narrows by, as the object writes keep them
    ObjectScopeBlocks(ObjectsManager(database_manager, database_name)).refresh(OBJECT_IDS)

    yield

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    database[CmdbUser.COLLECTION].delete_many({'public_id': USER_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': GROUP_ID})
    database[CmdbLocation.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [DEVICE_TYPE_ID, SITE_TYPE_ID]}})


@pytest.fixture(name='reads')
def fixture_reads(monkeypatch: pytest.MonkeyPatch) -> Counter:
    """Counts every read the driver runs, by collection"""
    counter: Counter = Counter()

    for operation in COUNTED_READS:
        original = getattr(pymongo.collection.Collection, operation)

        def _counting(collection: Any, *args: Any, _original: Any = original, **kwargs: Any) -> Any:
            counter[collection.name] += 1
            return _original(collection, *args, **kwargs)

        monkeypatch.setattr(pymongo.collection.Collection, operation, _counting)

    return counter


def _viewer() -> dict[str, Any]:
    """The client keywords of the conditional viewer"""
    return {'user': CmdbUser(public_id=USER_ID, user_name='render-blocks', active=True, group_ids=[GROUP_ID])}


def _render_page(rest_api: Any, reads: Counter, limit: int) -> tuple[list[dict[str, Any]], int]:
    """The rendered device list's first page as the viewer, and how often it read the location tree"""
    reads.clear()
    response = rest_api.get('/objects/', query_string={
        'view': 'render', 'limit': limit, 'page': 1, 'sort': 'public_id', 'order': 1,
        'filter': f'{{"type_id": {DEVICE_TYPE_ID}}}'}, **_viewer())

    assert response.status_code == HTTPStatus.OK, response.get_json()

    return response.get_json()['results'], reads[LOCATIONS]


def test_a_larger_page_reads_the_location_tree_no_more_often(rest_api: Any, reads: Counter) -> None:
    """Ten devices judged on their placement with the reads of two"""
    small, small_reads = _render_page(rest_api, reads, SMALL_PAGE)
    full, full_reads = _render_page(rest_api, reads, DEVICE_COUNT)

    assert (len(small), len(full)) == (SMALL_PAGE, DEVICE_COUNT)
    assert full_reads == small_reads


def test_every_object_on_the_page_is_judged_by_its_placement(rest_api: Any, reads: Counter) -> None:
    """The condition holds for each device placed under the site: view and edit allowed"""
    page, _ = _render_page(rest_api, reads, DEVICE_COUNT)

    assert len(page) == DEVICE_COUNT
    assert all(result['type_information']['allowed_operations'] == ['view', 'edit'] for result in page)
