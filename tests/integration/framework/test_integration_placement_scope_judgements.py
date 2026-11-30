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
Integration tests: the Rack membership and the supernet detach judge their objects against the stored access rules

A group viewing every object of a Type and editing those whose name starts with ``srv``. ``object_scope_blocker`` (the
Rack routes' member and Rack judgement) passes an ``srv`` object and names the update refusal for another, and the
read refusal for an object the group may not read; ``verify_subnet_detaches_allowed`` (the supernet unassign) refuses
the whole batch when one SUBNET is outside the edit grant
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest
from werkzeug.exceptions import Forbidden

from cmdb.database import MongoDatabaseManager
from cmdb.framework.ipam.supernet_membership import verify_subnet_detaches_allowed
from cmdb.interface.rest_api.routes.rack_routes.rack_access_helper import object_scope_blocker
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.special_type_model.ipam_constants import SubnetField
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID: int = 96401
GROUP_ID: int = 96402
VIEW_ROLE, EDIT_ROLE = 96403, 96404
SUPERNET_ID: int = 96405
USER: CmdbUser = CmdbUser(public_id=96406, user_name='placement-scope', active=True, group_ids=[GROUP_ID])
READ_DENIED, UPDATE_DENIED = 'read {object_id}', 'update {object_id}'


def _document(public_id: int, name: str) -> dict[str, Any]:
    """A stored object of the Type - with a supernet reference, so it can stand for a SUBNET too"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': 'name', 'value': name, 'type': 'text'},
                       {'name': SubnetField.PARENT_SUPERNET.value, 'value': SUPERNET_ID, 'type': 'ref'}]}


@pytest.fixture(autouse=True)
def fixture_rules(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The Type and the group's grants; removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': 'placement-scope', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': 'name', 'label': 'Name'},
                   {'type': 'ref', 'name': SubnetField.PARENT_SUPERNET.value, 'label': 'Supernet', 'ref_types': []}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['name']},
                        'sections': [{'type': 'section', 'name': 'm', 'label': 'M',
                                      'fields': ['name', SubnetField.PARENT_SUPERNET.value]}]},
        'acl': {'activated': False, 'groups': {'includes': {}}}})
    database[CmdbScopeRole.COLLECTION].insert_many([
        {'public_id': role_id, 'name': f'placement-scope-{role_id}', 'description': '', 'types': [TYPE_ID],
         'operations': operations, 'write_regular_fields': True, 'field_classes': []}
        for role_id, operations in ((VIEW_ROLE, ['view']), (EDIT_ROLE, ['edit']))])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        {'public_id': 96407, 'group_id': GROUP_ID, 'role_id': VIEW_ROLE, 'description': '',
         'scope': [{'field': 'name', 'op': 'not_equals', 'value': 'hidden'}]},
        {'public_id': 96408, 'group_id': GROUP_ID, 'role_id': EDIT_ROLE, 'description': '',
         'scope': [{'field': 'name', 'op': 'starts_with', 'value': 'srv'}]}])

    yield

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [VIEW_ROLE, EDIT_ROLE]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})


class TestTheRackMemberAndRackJudgement:
    """object_scope_blocker on the stored rules"""

    def test_an_object_inside_the_edit_grant_passes(self) -> None:
        """srv-1"""
        assert object_scope_blocker(_document(1, 'srv-1'), USER, READ_DENIED, UPDATE_DENIED) is None

    def test_an_object_outside_the_edit_grant_names_the_update_refusal(self) -> None:
        """Readable, not changeable"""
        assert object_scope_blocker(_document(2, 'db-1'), USER, READ_DENIED, UPDATE_DENIED) == 'update 2'

    def test_an_object_the_group_may_not_read_names_the_read_refusal(self) -> None:
        """Hidden first"""
        assert object_scope_blocker(_document(3, 'hidden'), USER, READ_DENIED, UPDATE_DENIED) == 'read 3'


class TestTheSupernetDetachJudgement:
    """verify_subnet_detaches_allowed on the stored rules"""

    def test_subnets_inside_the_edit_grant_pass(self) -> None:
        """Both srv-*"""
        verify_subnet_detaches_allowed([_document(1, 'srv-1'), _document(2, 'srv-2')], SUPERNET_ID, USER)

    def test_one_subnet_outside_refuses_the_batch(self) -> None:
        """All or nothing"""
        with pytest.raises(Forbidden):
            verify_subnet_detaches_allowed([_document(1, 'srv-1'), _document(2, 'db-1')], SUPERNET_ID, USER)
