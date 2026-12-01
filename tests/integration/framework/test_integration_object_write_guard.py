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
Integration tests for `ObjectsManager.guard_writable_type` against real stored CmdbTypes

The guard the object delete routes run for every target before their first side effect. What only a
real database shows: the ACL and the ``active`` flag are read from the stored type document, so a type
whose ACL grants READ but not DELETE, a deactivated type, and a missing type are each refused the
way the routes rely on - and a type granting DELETE passes and comes back resolved. With the stored object handed in
(every delete does), the object is judged against the caller's scope conditions too: a conditional delete grant
reaches only the objects its condition matches
"""
from datetime import datetime, timezone
from collections.abc import Iterator
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.models.object_model import ObjectWriteVerb
from cmdb.models.group_model.group_constants import ADMIN_GROUP_ID
from cmdb.security.acl.permission import AccessControlPermission

from cmdb.errors.manager.objects_manager import ObjectsManagerDeleteError
from cmdb.errors.security import AccessDeniedError
from tests.utils.type_access_seed import SeededAccess, remove_type_access, store_type_access
# -------------------------------------------------------------------------------------------------------------------- #

# The access engine reads the stored access rules through the ManagerProvider - it needs the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

READ_ONLY_TYPE_ID: int = 96910
DELETABLE_TYPE_ID: int = 96911
DEACTIVATED_TYPE_ID: int = 96912
MISSING_TYPE_ID: int = 96919
TYPE_IDS: list[int] = [READ_ONLY_TYPE_ID, DELETABLE_TYPE_ID, DEACTIVATED_TYPE_ID]


def _type_document(public_id: int, permissions: list[str] | None, active: bool = True) -> dict[str, Any]:
    """A stored CmdbType; `permissions` None means no ACL at all."""
    acl: dict[str, Any] = (
        {'activated': False, 'groups': {'includes': None}} if permissions is None
        else {'activated': True, 'groups': {'includes': {str(ADMIN_GROUP_ID): permissions}}}
    )

    return {
        'public_id': public_id, 'name': f'write-guard-{public_id}', 'label': f'Write Guard {public_id}',
        'author_id': 1, 'creation_time': datetime.now(timezone.utc), 'active': active, 'fields': [],
        'render_meta': {'icon': '', 'sections': [], 'summary': {'fields': []}}, 'acl': acl, 'version': '1.0.0',
    }


@pytest.fixture(name='objects_manager')
def fixture_objects_manager(database_manager: MongoDatabaseManager, database_name: str):
    """
    Seeds the three types (with the access rules their ACLs translate to) and yields an ObjectsManager over the test
    database.
    """
    types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
    types.delete_many({'public_id': {'$in': TYPE_IDS}})
    types.insert_many([
        _type_document(READ_ONLY_TYPE_ID, [AccessControlPermission.READ.value]),
        _type_document(DELETABLE_TYPE_ID, [AccessControlPermission.READ.value, AccessControlPermission.DELETE.value]),
        _type_document(DEACTIVATED_TYPE_ID, None, active=False),
    ])
    access: SeededAccess = store_type_access(database_manager.connector.client[database_name], TYPE_IDS)
    yield ObjectsManager(database_manager)
    remove_type_access(database_manager.connector.client[database_name], access)
    types.delete_many({'public_id': {'$in': TYPE_IDS}})


def _admin() -> CmdbUser:
    """A member of the admin group - the group each ACL above names."""
    return CmdbUser(public_id=1, user_name='admin', active=True, group_ids=[ADMIN_GROUP_ID])


def _guard(objects_manager: ObjectsManager, type_id: int) -> CmdbType:
    """Asks the guard exactly what the delete routes ask it."""
    return objects_manager.guard_writable_type(
        type_id, _admin(), AccessControlPermission.DELETE, ObjectsManagerDeleteError, ObjectWriteVerb.REMOVED.value,
    )


class TestGuardWritableType:
    """The type's stored ACL and active flag decide, before anything is written"""

    def test_a_type_granting_delete_passes_and_is_resolved(self, objects_manager: ObjectsManager) -> None:
        """The resolved type comes back, so a caller does not read it a second time"""
        assert _guard(objects_manager, DELETABLE_TYPE_ID).public_id == DELETABLE_TYPE_ID

    def test_an_acl_without_delete_is_refused(self, objects_manager: ObjectsManager) -> None:
        """READ alone does not allow a delete"""
        with pytest.raises(AccessDeniedError):
            _guard(objects_manager, READ_ONLY_TYPE_ID)

    def test_a_deactivated_type_is_refused_with_the_verb(self, objects_manager: ObjectsManager) -> None:
        """The message names the operation the caller attempted"""
        with pytest.raises(AccessDeniedError) as refused:
            _guard(objects_manager, DEACTIVATED_TYPE_ID)

        assert f'cannot be {ObjectWriteVerb.REMOVED.value}' in str(refused.value)

    def test_a_missing_type_raises_the_callers_error(self, objects_manager: ObjectsManager) -> None:
        """Each caller names its own failure for a type that is gone"""
        with pytest.raises(ObjectsManagerDeleteError):
            _guard(objects_manager, MISSING_TYPE_ID)


CONDITIONAL_TYPE_ID: int = 96970
DELETERS_GROUP_ID: int = 96971
DELETER_ID: int = 96972
DELETER_ROLE_ID: int = 96973
DELETER_ASSIGNMENT_ID: int = 96974
MATCHING_OBJECT_ID, OTHER_OBJECT_ID = 96975, 96976
HOST_FIELD: str = 'host'


def _conditional_object(public_id: int, host: str) -> dict[str, Any]:
    """An object of the conditional Type"""
    return {'public_id': public_id, 'type_id': CONDITIONAL_TYPE_ID, 'active': True, 'author_id': 1,
            'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': HOST_FIELD, 'value': host, 'type': 'text'}]}


@pytest.fixture(name='conditional')
def fixture_conditional(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ObjectsManager]:
    """A Type whose deleters may delete only the objects whose host starts with 'srv'; one object each side"""
    database = database_manager.connector.client[database_name]
    document: dict[str, Any] = _type_document(CONDITIONAL_TYPE_ID, None)
    document['fields'] = [{'type': 'text', 'name': HOST_FIELD, 'label': 'Host'}]
    database[CmdbType.COLLECTION].insert_one(document)
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': DELETERS_GROUP_ID, 'name': 'write-guard-deleters',
                                                   'label': 'D', 'rights': ['base.framework.object.*']})
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': DELETER_ROLE_ID, 'name': 'write-guard-deleter', 'description': '', 'types': [CONDITIONAL_TYPE_ID],
        'operations': ['view', 'delete'], 'write_regular_fields': False, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': DELETER_ASSIGNMENT_ID, 'group_id': DELETERS_GROUP_ID, 'role_id': DELETER_ROLE_ID,
        'scope': [{'field': HOST_FIELD, 'op': 'starts_with', 'value': 'srv'}], 'description': ''})
    database[CmdbObject.COLLECTION].insert_many([_conditional_object(MATCHING_OBJECT_ID, 'srv-1'),
                                                 _conditional_object(OTHER_OBJECT_ID, 'db-1')])

    yield ObjectsManager(database_manager, database_name)

    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': [MATCHING_OBJECT_ID, OTHER_OBJECT_ID]}})
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': DELETER_ASSIGNMENT_ID})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': DELETER_ROLE_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': DELETERS_GROUP_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': CONDITIONAL_TYPE_ID})


def _deleter() -> CmdbUser:
    """A member of the conditional deleters"""
    return CmdbUser(public_id=DELETER_ID, user_name='write-guard-deleter', active=True, group_ids=[DELETERS_GROUP_ID])


class TestConditionalDelete:
    """The object a delete removes is judged against the caller's scope conditions, not only its Type"""

    def test_an_object_outside_the_condition_is_refused_and_stays(self, conditional: ObjectsManager) -> None:
        """The Type grants delete on some objects - not on this one"""
        with pytest.raises(AccessDeniedError):
            conditional.delete_object(OTHER_OBJECT_ID, _deleter(), AccessControlPermission.DELETE)

        assert conditional.get_one(OTHER_OBJECT_ID) is not None

    def test_the_follow_up_delete_refuses_before_its_cascade(self, conditional: ObjectsManager) -> None:
        """delete_with_follow_up is judged before the risk-assessment cascade"""
        with pytest.raises(AccessDeniedError):
            conditional.delete_with_follow_up(OTHER_OBJECT_ID, _deleter(), AccessControlPermission.DELETE)

        assert conditional.get_one(OTHER_OBJECT_ID) is not None

    def test_an_object_matching_the_condition_is_deleted(self, conditional: ObjectsManager) -> None:
        """The same caller, an object inside the condition"""
        assert conditional.delete_object(MATCHING_OBJECT_ID, _deleter(), AccessControlPermission.DELETE) is True
        assert conditional.get_one(MATCHING_OBJECT_ID) is None

    def test_the_guard_without_the_object_still_judges_only_the_type(self, conditional: ObjectsManager) -> None:
        """A create / an update judge their states with can(); the Type alone is reachable"""
        assert conditional.guard_writable_type(
            CONDITIONAL_TYPE_ID, _deleter(), AccessControlPermission.DELETE, ObjectsManagerDeleteError,
            ObjectWriteVerb.REMOVED.value).public_id == CONDITIONAL_TYPE_ID
