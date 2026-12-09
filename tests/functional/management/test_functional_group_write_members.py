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
Functional tests: a user group created or updated together with its members - ``POST /groups`` and
``PUT /groups/<id>`` carrying ``members``

One call writes the group and its users, all or nothing: a refused user writes no group (and no group change), a
failed write after the group undoes both. Without ``members`` both routes answer as before. With ``members`` the
caller also needs the user edit right; the members are judged against the group as the update saves it
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.class_schema.user_model.cmdb_user_schema import MAX_GROUPS_PER_USER
from cmdb.database import MongoDatabaseManager
from cmdb.errors.person_sync.person_sync_errors import PersonSyncError
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.user_management_routes.users_constants import UserAccessRight
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups import groups_routes
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_constants import (
    GROUP_ADD_RIGHT,
    GROUP_CREATE_MEMBERS_REMOVE_MSG,
    GROUP_EDIT_RIGHT,
    GROUP_MEMBERS_RIGHT_MSG,
    MEMBER_GROUP_LIMIT_REASON,
    MEMBER_ONLY_GROUP_REASON,
)
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 94840
OTHER_GROUP_ID: int = 94841
GROUP_WRITERS_ID: int = 94842
FULL_WRITERS_ID: int = 94843
STRONG_GROUP_ID: int = 94844
JOINER: int = 94851
SECOND_JOINER: int = 94852
LEAVER: int = 94853
SOLE_MEMBER: int = 94854
CALLER: int = 94855
MISSING_USER: int = 94859
USER_IDS: list[int] = [JOINER, SECOND_JOINER, LEAVER, SOLE_MEMBER, CALLER]
GROUP_IDS: list[int] = [GROUP_ID, OTHER_GROUP_ID, GROUP_WRITERS_ID, FULL_WRITERS_ID, STRONG_GROUP_ID]
NEW_NAME: str = 'write-members-new'
UNHELD_RIGHT: str = 'base.framework.type.edit'
FULL_GROUPS_START: int = 95000
URL: str = f'/groups/{GROUP_ID}'


@pytest.fixture(name='users')
def fixture_users(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The groups (two of them for callers, one holding a right they lack) and the users"""
    groups = database_manager.get_collection(CmdbUserGroup.COLLECTION, database_name)
    users = database_manager.get_collection(CmdbUser.COLLECTION, database_name)

    def _purge() -> None:
        users.delete_many({'public_id': {'$in': USER_IDS}})
        groups.delete_many({'$or': [{'public_id': {'$in': GROUP_IDS}}, {'name': NEW_NAME}]})

    _purge()
    groups.insert_many([
        {'public_id': GROUP_ID, 'name': 'write-members-group', 'label': 'Members', 'rights': []},
        {'public_id': OTHER_GROUP_ID, 'name': 'write-members-other', 'label': 'Other', 'rights': []},
        {'public_id': GROUP_WRITERS_ID, 'name': 'write-members-group-writers', 'label': 'Group writers',
         'rights': [GROUP_ADD_RIGHT, GROUP_EDIT_RIGHT]},
        {'public_id': FULL_WRITERS_ID, 'name': 'write-members-full-writers', 'label': 'Full writers',
         'rights': [GROUP_ADD_RIGHT, GROUP_EDIT_RIGHT, UserAccessRight.EDIT.value]},
        {'public_id': STRONG_GROUP_ID, 'name': 'write-members-strong', 'label': 'Strong', 'rights': [UNHELD_RIGHT]},
    ])
    users.insert_many([_document(JOINER, [OTHER_GROUP_ID]), _document(SECOND_JOINER, [OTHER_GROUP_ID]),
                       _document(LEAVER, [GROUP_ID, OTHER_GROUP_ID]), _document(SOLE_MEMBER, [GROUP_ID])])

    yield users

    _purge()


def _document(public_id: int, group_ids: list[int]) -> dict[str, Any]:
    """A stored user"""
    return {'public_id': public_id, 'user_name': f'write-members-{public_id}', 'active': True,
            'group_ids': group_ids, 'registration_time': datetime.now(timezone.utc)}


def _caller(users: Any, group_ids: list[int]) -> CmdbUser:
    """Stores the calling user in the given groups and answers it as the client's identity"""
    users.insert_one(_document(CALLER, group_ids))

    return CmdbUser(public_id=CALLER, user_name=f'write-members-{CALLER}', active=True, group_ids=group_ids)


def _groups(users: Any, user_id: int) -> list[int]:
    """A user's stored groups"""
    return users.find_one({'public_id': user_id})['group_ids']


def _new_group(database_manager: MongoDatabaseManager, database_name: str) -> dict[str, Any] | None:
    """The group the create stored, if any"""
    return database_manager.get_collection(CmdbUserGroup.COLLECTION, database_name).find_one({'name': NEW_NAME})


def _label(database_manager: MongoDatabaseManager, database_name: str, group_id: int) -> str:
    """A group's stored label"""
    return database_manager.get_collection(CmdbUserGroup.COLLECTION, database_name).find_one(
        {'public_id': group_id})['label']


def _update(label: str, rights: list[str] | None = None, **members: list[int]) -> dict[str, Any]:
    """An update body of the members group"""
    return {'name': 'write-members-group', 'label': label, 'rights': rights or [], 'members': members}


class TestTheCreate:
    """``POST /groups`` with members"""

    def test_the_group_and_its_members_are_written_in_one_call(self, rest_api, users: Any,
                                                               database_manager: MongoDatabaseManager,
                                                               database_name: str) -> None:
        """201; every named user joins the new group; the answer names them"""
        response = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': [],
                                                   'members': {'add': [SECOND_JOINER, JOINER]}})

        assert response.status_code == HTTPStatus.CREATED
        new_id: int = response.get_json()['result_id']
        assert response.get_json()['raw']['name'] == NEW_NAME
        assert response.get_json()['members'] == {'group_id': new_id, 'added': [JOINER, SECOND_JOINER],
                                                  'removed': [], 'unchanged': [], 'ldap_managed': []}
        assert (_groups(users, JOINER), _groups(users, SECOND_JOINER)) == (
            sorted([OTHER_GROUP_ID, new_id]), sorted([OTHER_GROUP_ID, new_id]))
        assert _new_group(database_manager, database_name)['public_id'] == new_id

    def test_without_members_the_answer_is_as_before(self, rest_api, users: Any) -> None:
        """No members key, nobody changed"""
        response = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': []})

        assert response.status_code == HTTPStatus.CREATED
        assert 'members' not in response.get_json()
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    @pytest.mark.parametrize('members, expected', [
        ({'remove': [LEAVER]}, GROUP_CREATE_MEMBERS_REMOVE_MSG.format(ids=[LEAVER])),
        ({'add': [JOINER, MISSING_USER]}, str(MISSING_USER)),
    ], ids=['remove', 'unknown-user'])
    def test_a_refused_change_writes_no_group(self, rest_api, users: Any, database_manager: MongoDatabaseManager,
                                              database_name: str, members: dict[str, Any], expected: str) -> None:
        """400 naming what is refused; neither the group nor the known user is written"""
        response = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': [], 'members': members})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert expected in response.get_json()['message']
        assert _new_group(database_manager, database_name) is None
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    def test_a_user_at_the_group_limit_writes_no_group(self, rest_api, users: Any,
                                                       database_manager: MongoDatabaseManager,
                                                       database_name: str) -> None:
        """The user's own checks run before the insert"""
        full: list[int] = list(range(FULL_GROUPS_START, FULL_GROUPS_START + MAX_GROUPS_PER_USER))
        users.update_one({'public_id': JOINER}, {'$set': {'group_ids': full}})

        response = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': [],
                                                   'members': {'add': [JOINER]}})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert MEMBER_GROUP_LIMIT_REASON.format(limit=MAX_GROUPS_PER_USER) in response.get_json()['message']
        assert _new_group(database_manager, database_name) is None

    def test_a_failure_after_the_members_undoes_both(self, rest_api, users: Any, monkeypatch: pytest.MonkeyPatch,
                                                     database_manager: MongoDatabaseManager,
                                                     database_name: str) -> None:
        """500; the group is gone again and the joiner keeps only its old group"""
        real_write = groups_routes.write_and_sync_members

        def _write_then_fail(*args: Any) -> Any:
            real_write(*args)
            raise PersonSyncError('the sync failed')

        monkeypatch.setattr(groups_routes, 'write_and_sync_members', _write_then_fail)

        response = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': [],
                                                   'members': {'add': [JOINER]}})

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert _new_group(database_manager, database_name) is None
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]


class TestTheUpdate:
    """``PUT /groups/<id>`` with members"""

    def test_the_group_and_its_members_are_written_in_one_call(self, rest_api, users: Any,
                                                               database_manager: MongoDatabaseManager,
                                                               database_name: str) -> None:
        """202; the label and both lists land; the answer carries the members"""
        response = rest_api.put(URL, json=_update('Renamed', add=[JOINER], remove=[LEAVER]))

        assert response.status_code == HTTPStatus.ACCEPTED
        assert response.get_json()['members'] == {'group_id': GROUP_ID, 'added': [JOINER], 'removed': [LEAVER],
                                                  'unchanged': [], 'ldap_managed': []}
        assert _label(database_manager, database_name, GROUP_ID) == 'Renamed'
        assert (_groups(users, JOINER), _groups(users, LEAVER)) == ([GROUP_ID, OTHER_GROUP_ID], [OTHER_GROUP_ID])

    def test_without_members_the_answer_is_as_before(self, rest_api, users: Any) -> None:
        """No members key"""
        response = rest_api.put(URL, json={'name': 'write-members-group', 'label': 'Renamed', 'rights': []})

        assert response.status_code == HTTPStatus.ACCEPTED
        assert 'members' not in response.get_json()

    def test_a_refused_user_leaves_the_group_as_stored(self, rest_api, users: Any,
                                                       database_manager: MongoDatabaseManager,
                                                       database_name: str) -> None:
        """400 naming the sole member; neither the label nor the joiner is written"""
        response = rest_api.put(URL, json=_update('Renamed', add=[JOINER], remove=[SOLE_MEMBER]))

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert f'User {SOLE_MEMBER}: {MEMBER_ONLY_GROUP_REASON}' in response.get_json()['message']
        assert _label(database_manager, database_name, GROUP_ID) == 'Members'
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]


class TestTheCaller:
    """Members ask the user edit right; the members are judged against the group as saved"""

    def test_a_group_writer_without_the_user_edit_right_is_refused_with_members(
            self, rest_api, users: Any, database_manager: MongoDatabaseManager, database_name: str) -> None:
        """403 naming the right - for the create and the update, nothing written"""
        caller: CmdbUser = _caller(users, [GROUP_WRITERS_ID])

        created = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': [],
                                                  'members': {'add': [JOINER]}}, user=caller)
        updated = rest_api.put(URL, json=_update('Renamed', add=[JOINER]), user=caller)

        message: str = GROUP_MEMBERS_RIGHT_MSG.format(right=UserAccessRight.EDIT.value)
        assert (created.status_code, created.get_json()['message']) == (HTTPStatus.FORBIDDEN, message)
        assert (updated.status_code, updated.get_json()['message']) == (HTTPStatus.FORBIDDEN, message)
        assert _new_group(database_manager, database_name) is None
        assert _label(database_manager, database_name, GROUP_ID) == 'Members'
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    def test_a_group_writer_without_members_writes_as_before(self, rest_api, users: Any) -> None:
        """The group rights alone suffice"""
        caller: CmdbUser = _caller(users, [GROUP_WRITERS_ID])

        response = rest_api.put(URL, json={'name': 'write-members-group', 'label': 'Renamed', 'rights': []},
                                user=caller)

        assert response.status_code == HTTPStatus.ACCEPTED

    def test_a_writer_with_the_user_edit_right_writes_both(self, rest_api, users: Any) -> None:
        """201 for the create with members"""
        caller: CmdbUser = _caller(users, [FULL_WRITERS_ID])

        response = rest_api.post('/groups/', json={'name': NEW_NAME, 'label': 'New', 'rights': [],
                                                   'members': {'add': [JOINER]}}, user=caller)

        assert response.status_code == HTTPStatus.CREATED

    @pytest.mark.parametrize('rights, expected', [([UNHELD_RIGHT], HTTPStatus.FORBIDDEN), ([], HTTPStatus.ACCEPTED)],
                             ids=['kept', 'dropped'])
    def test_the_members_are_judged_against_the_rights_saved(self, rest_api, users: Any, rights: list[str],
                                                             expected: HTTPStatus) -> None:
        """A group holding a right the caller lacks takes no member - unless the same save drops that right"""
        caller: CmdbUser = _caller(users, [FULL_WRITERS_ID])

        response = rest_api.put(f'/groups/{STRONG_GROUP_ID}', json={
            'name': 'write-members-strong', 'label': 'Strong', 'rights': rights, 'members': {'add': [JOINER]}},
            user=caller)

        assert response.status_code == expected
        assert (STRONG_GROUP_ID in _groups(users, JOINER)) is (expected == HTTPStatus.ACCEPTED)
