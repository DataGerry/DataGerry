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
Integration tests: a full and a conditional assignment on one Type add up, against the access rules stored in MongoDB

One group holds a role on the Type for every object that writes no field, and a role on it for the objects of site
fulda that writes the regular fields. The engine reads both itself. Pinned: on a fulda object the conditional role's
field rights count beside the full grant - the write is allowed and no field is unwritable; elsewhere only the full
grant counts and the changed field is refused
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine import ScopeOperation, can
from cmdb.framework.access_engine.access_decision import unwritable_fields
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

# The engine reaches the database through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

GROUP_ID: int = 93501
TYPE_ID: int = 93511
FULL_ROLE_ID: int = 93521
CONDITIONAL_ROLE_ID: int = 93522
OBJECT_ID: int = 93531
USER: CmdbUser = CmdbUser(public_id=93541, user_name='grants-add-up', active=True, group_ids=[GROUP_ID])
SCOPE: list[dict[str, Any]] = [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]


def _role(role_id: int, writes: bool) -> dict[str, Any]:
    """View and edit on the Type, writing the regular fields or not"""
    return {'public_id': role_id, 'name': f'grants-add-up-{role_id}', 'description': '', 'types': [TYPE_ID],
            'operations': ['view', 'edit'], 'write_regular_fields': writes, 'field_classes': []}


def _object(site: str, note: str = 'n') -> dict[str, Any]:
    """An object of the Type"""
    return {'public_id': OBJECT_ID, 'type_id': TYPE_ID, 'active': True,
            'fields': [{'name': 'site', 'value': site, 'type': 'text'},
                       {'name': 'note', 'value': note, 'type': 'text'}]}


@pytest.fixture(autouse=True)
def _seeded(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The Type, the two roles and their assignments; removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': 'grants-add-up', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': 'site', 'label': 's'}, {'type': 'text', 'name': 'note', 'label': 'n'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': []},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'M', 'fields': ['site', 'note']}]}})
    database[CmdbScopeRole.COLLECTION].insert_many([_role(FULL_ROLE_ID, False), _role(CONDITIONAL_ROLE_ID, True)])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        {'public_id': 93551, 'group_id': GROUP_ID, 'role_id': FULL_ROLE_ID, 'scope': '*', 'description': ''},
        {'public_id': 93552, 'group_id': GROUP_ID, 'role_id': CONDITIONAL_ROLE_ID, 'scope': SCOPE, 'description': ''},
    ])

    yield

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbType.COLLECTION].delete_one({'public_id': TYPE_ID})


@pytest.mark.parametrize('site, allowed', [('fulda', True), ('berlin', False)])
def test_an_edit_counts_the_matching_conditional_roles_field_rights(site: str, allowed: bool) -> None:
    """The full grant writes no field; the conditional one does where it matches"""
    assert can(USER, ScopeOperation.EDIT, _object(site), _object(site, 'changed')).allowed is allowed


@pytest.mark.parametrize('site, unwritable', [('fulda', ()), ('berlin', ('note',))])
def test_the_form_asks_the_same(site: str, unwritable: tuple[str, ...]) -> None:
    """The render's field access and the required rule read unwritable_fields"""
    assert unwritable_fields(USER, _object(site), ['note']) == unwritable
