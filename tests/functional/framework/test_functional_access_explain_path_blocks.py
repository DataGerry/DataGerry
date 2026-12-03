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
Functional tests: ``GET /access/explain`` and ``GET /access/objects/<id>/explain`` on conditions that read the scope
block - ``within``, ``in_network`` and ``related_to``

A device placed in a site (the location tree), with an interface row naming a subnet, linked by an object relation to
an anchor object. A user group views devices through one assignment whose one condition is each kind in turn; the
administrators view them unconditionally. Pinned per kind: the condition naming what the device is in (or linked to)
is marked met and the view allowed at the scope step; naming something else it is marked not met and the view refused;
the group explanation answers the same verdict - the block is computed from the stored placement, rows and relations,
never read from the object
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.location_model.location_constants import RootLocationDefault
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model import CmdbObjectRelation
from cmdb.models.special_type_model.ipam_constants import InterfaceField, IpamSection
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

DEVICE_TYPE, SITE_TYPE = 96501, 96502
GROUP_ID, USER_ID = 96511, 96512
ROLE_ID, ADMIN_ROLE_ID = 96521, 96522
ASSIGNMENT_ID, ADMIN_ASSIGNMENT_ID = 96531, 96532
DEVICE, SITE, OTHER_SITE, ANCHOR, OTHER_ANCHOR = 96541, 96542, 96543, 96544, 96545
SITE_NODE, OTHER_SITE_NODE, DEVICE_NODE = 96551, 96552, 96553
SUBNET, OTHER_SUBNET = 96561, 96562
RELATION_ID, OBJECT_RELATION_ID = 96571, 96572
ADMIN_GROUP_ID: int = 1
ROOT_NODE: int = RootLocationDefault.PUBLIC_ID
OBJECTS: list[int] = [DEVICE, SITE, OTHER_SITE, ANCHOR, OTHER_ANCHOR]

# Per kind: the condition naming what the device is in or linked to, and one naming something else
CONDITIONS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    'within': ({'within': SITE}, {'within': OTHER_SITE}),
    'in_network': ({'in_network': SUBNET}, {'in_network': OTHER_SUBNET}),
    'related_to': ({'related_to': ANCHOR, 'relation': RELATION_ID}, {'related_to': OTHER_ANCHOR}),
}
CASES: list[tuple[str, int, bool]] = [(kind, index, index == 0) for kind in CONDITIONS for index in (0, 1)]
CASE_IDS: list[str] = [f'{kind}-{"met" if met else "not-met"}' for kind, _, met in CASES]


def _object(public_id: int, type_id: int, **extra: Any) -> dict[str, Any]:
    """A stored object without fields"""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'fields': [], 'multi_data_sections': [], **extra}


def _node(node_id: int, object_id: int, parent: int, type_id: int) -> dict[str, Any]:
    """A node of the location tree"""
    return {'public_id': node_id, 'name': str(object_id), 'parent': parent, 'object_id': object_id,
            'type_id': type_id, 'type_label': 'T', 'type_icon': 'fa-cube', 'type_selectable': True}


def _role(role_id: int) -> dict[str, Any]:
    """A role viewing devices"""
    return {'public_id': role_id, 'name': f'path-blocks-{role_id}', 'description': '', 'types': [DEVICE_TYPE],
            'operations': ['view'], 'write_regular_fields': False, 'field_classes': []}


INTERFACE_ROW: dict[str, Any] = {
    'section_id': IpamSection.INTERFACE.value, 'highest_id': 1,
    'values': [{'multi_data_id': 1, 'data': [{'name': InterfaceField.SUBNET.value, 'value': SUBNET}]}]}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The device in a site, with a subnet row, linked to an anchor; the group and the administrators' roles"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_many([
        {'public_id': type_id, 'name': f'path-blocks-{type_id}', 'label': 'T', 'author_id': 1, 'active': True,
         'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [], 'fields': [],
         'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': []}, 'sections': []}}
        for type_id in (DEVICE_TYPE, SITE_TYPE)])
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': GROUP_ID, 'name': 'path-blocks', 'label': 'P',
                                                   'rights': ['base.framework.*']})
    database[CmdbUser.COLLECTION].insert_one({'public_id': USER_ID, 'user_name': 'path-blocks', 'active': True,
                                              'group_ids': [GROUP_ID], 'registration_time': datetime.now(timezone.utc)})
    database[CmdbObject.COLLECTION].insert_many([
        _object(DEVICE, DEVICE_TYPE, multi_data_sections=[INTERFACE_ROW]),
        *[_object(object_id, SITE_TYPE) for object_id in (SITE, OTHER_SITE, ANCHOR, OTHER_ANCHOR)]])
    database[CmdbLocation.COLLECTION].insert_many([_node(SITE_NODE, SITE, ROOT_NODE, SITE_TYPE),
                                                   _node(OTHER_SITE_NODE, OTHER_SITE, ROOT_NODE, SITE_TYPE),
                                                   _node(DEVICE_NODE, DEVICE, SITE_NODE, DEVICE_TYPE)])
    database[CmdbObjectRelation.COLLECTION].insert_one({
        'public_id': OBJECT_RELATION_ID, 'relation_id': RELATION_ID, 'relation_parent_id': ANCHOR,
        'relation_parent_type_id': SITE_TYPE, 'relation_child_id': DEVICE, 'relation_child_type_id': DEVICE_TYPE,
        'field_values': []})
    database[CmdbScopeRole.COLLECTION].insert_many([_role(ROLE_ID), _role(ADMIN_ROLE_ID)])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        {'public_id': ASSIGNMENT_ID, 'group_id': GROUP_ID, 'role_id': ROLE_ID, 'scope': '*', 'description': ''},
        {'public_id': ADMIN_ASSIGNMENT_ID, 'group_id': ADMIN_GROUP_ID, 'role_id': ADMIN_ROLE_ID, 'scope': '*',
         'description': ''}])

    yield database

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbObjectRelation.COLLECTION].delete_many({'public_id': OBJECT_RELATION_ID})
    database[CmdbLocation.COLLECTION].delete_many({'public_id': {'$in': [SITE_NODE, OTHER_SITE_NODE, DEVICE_NODE]}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECTS}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': USER_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': GROUP_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [DEVICE_TYPE, SITE_TYPE]}})


def _condition(db: Any, kind: str, index: int) -> dict[str, Any]:
    """The group's assignment holds the kind's condition; the condition answered"""
    condition: dict[str, Any] = CONDITIONS[kind][index]
    db[CmdbAccessAssignment.COLLECTION].update_one({'public_id': ASSIGNMENT_ID}, {'$set': {'scope': [condition]}})

    return condition


@pytest.mark.parametrize('kind, index, met', CASES, ids=CASE_IDS)
def test_the_user_explanation_marks_the_condition(rest_api, db: Any, kind: str, index: int, met: bool) -> None:
    """Met: the view allowed by the scope; not met: refused by it - the mark says which"""
    condition: dict[str, Any] = _condition(db, kind, index)
    response = rest_api.get('/access/explain', query_string={'user_id': USER_ID, 'object_id': DEVICE})

    assert response.status_code == HTTPStatus.OK, response.get_json()
    answer: dict[str, Any] = response.get_json()['result']
    view: dict[str, Any] = next(row for row in answer['operations'] if row['operation'] == 'view')
    assert (view['allowed'], view['step']) == (met, 'scope')
    assert [(row['assignment_id'], row['conditions']) for row in answer['assignments']] == [
        (ASSIGNMENT_ID, [{'condition': condition, 'met': met}])]


@pytest.mark.parametrize('kind, index, met', CASES, ids=CASE_IDS)
def test_the_group_explanation_answers_the_same(rest_api, db: Any, kind: str, index: int, met: bool) -> None:
    """The group's view verdict follows the condition"""
    _condition(db, kind, index)
    response = rest_api.get(f'/access/objects/{DEVICE}/explain')

    assert response.status_code == HTTPStatus.OK, response.get_json()
    groups: dict[int, dict[str, str]] = {group['group_id']: {row['operation']: row['verdict']
                                                             for row in group['operations']}
                                         for group in response.get_json()['result']['groups']}
    assert groups[GROUP_ID]['view'] == ('allowed' if met else 'denied')
    assert groups[ADMIN_GROUP_ID]['view'] == 'allowed'


@pytest.mark.parametrize('kind, index, met', CASES, ids=CASE_IDS)
def test_the_verdict_is_what_the_object_read_answers(rest_api, db: Any, kind: str, index: int, met: bool) -> None:
    """The user reads the device exactly when the explanation allows the view"""
    _condition(db, kind, index)
    user: dict[str, Any] = {'user': CmdbUser(public_id=USER_ID, user_name='path-blocks', active=True,
                                             group_ids=[GROUP_ID])}

    assert (rest_api.get(f'/objects/{DEVICE}', **user).status_code == HTTPStatus.OK) is met
