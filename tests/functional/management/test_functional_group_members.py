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
Functional tests: ``PATCH /groups/<id>/members`` over HTTP

Adds and removes users in one call and answers what changed; a user already where the change puts it is reported,
not refused. All or nothing: one refused user (its only group, an unknown id, a user named twice) and nobody is
changed. The user edit right is asked, not the group edit right; a non-administrator neither adds to the administrator
group nor changes an administrator; the bootstrap administrator keeps it. A directory user of an LDAP-synced group is
named under ``ldap_managed``
"""
from copy import deepcopy
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import SettingsManager
from cmdb.models.group_model import ADMIN_GROUP_ID, CmdbUserGroup
from cmdb.models.security_models.auth_settings_constants import AUTH_SETTINGS_ID
from cmdb.models.user_model import CmdbUser
from cmdb.security.auth.providers.ldap_auth_config import LdapAuthenticationProviderConfig
from cmdb.security.auth.providers.ldap_constants import LDAP_PROVIDER_CLASS_NAME
from cmdb.interface.rest_api.routes.user_management_routes.users_constants import UserAccessRight
from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_constants import (
    GROUP_EDIT_RIGHT,
    MAX_GROUP_MEMBER_CHANGES,
    MEMBER_BOOTSTRAP_ADMIN_REASON,
    MEMBER_ONLY_GROUP_REASON,
)
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 94810
OTHER_GROUP_ID: int = 94811
USER_EDITORS_ID: int = 94812
GROUP_EDITORS_ID: int = 94813
JOINER: int = 94821
LEAVER: int = 94822
MEMBER: int = 94823
SOLE_MEMBER: int = 94824
CALLER: int = 94825
MISSING_USER: int = 94829
MISSING_GROUP: int = 94819
USER_IDS: list[int] = [JOINER, LEAVER, MEMBER, SOLE_MEMBER, CALLER]
GROUP_IDS: list[int] = [GROUP_ID, OTHER_GROUP_ID, USER_EDITORS_ID, GROUP_EDITORS_ID]
URL: str = f'/groups/{GROUP_ID}/members'


@pytest.fixture(name='users')
def fixture_users(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """Four groups (two of them for callers) and the users: a joiner, a leaver, a member, a sole member"""
    groups = database_manager.get_collection(CmdbUserGroup.COLLECTION, database_name)
    users = database_manager.get_collection(CmdbUser.COLLECTION, database_name)

    def _purge() -> None:
        users.delete_many({'public_id': {'$in': USER_IDS}})
        groups.delete_many({'public_id': {'$in': GROUP_IDS}})

    _purge()
    groups.insert_many([
        {'public_id': GROUP_ID, 'name': 'members-group', 'label': 'Members', 'rights': []},
        {'public_id': OTHER_GROUP_ID, 'name': 'members-other', 'label': 'Other', 'rights': []},
        {'public_id': USER_EDITORS_ID, 'name': 'members-user-editors', 'label': 'User editors',
         'rights': [UserAccessRight.EDIT.value]},
        {'public_id': GROUP_EDITORS_ID, 'name': 'members-group-editors', 'label': 'Group editors',
         'rights': [GROUP_EDIT_RIGHT]},
    ])
    users.insert_many([_document(JOINER, [OTHER_GROUP_ID]), _document(LEAVER, [GROUP_ID, OTHER_GROUP_ID]),
                       _document(MEMBER, [GROUP_ID, OTHER_GROUP_ID]), _document(SOLE_MEMBER, [GROUP_ID])])

    yield users

    _purge()


def _document(public_id: int, group_ids: list[int]) -> dict[str, Any]:
    """A stored user"""
    return {'public_id': public_id, 'user_name': f'members-{public_id}', 'active': True, 'group_ids': group_ids,
            'registration_time': datetime.now(timezone.utc)}


def _caller(users: Any, group_ids: list[int]) -> CmdbUser:
    """Stores the calling user in the given groups and answers it as the client's identity"""
    users.insert_one(_document(CALLER, group_ids))

    return CmdbUser(public_id=CALLER, user_name=f'members-{CALLER}', active=True, group_ids=group_ids)


def _groups(users: Any, user_id: int) -> list[int]:
    """A user's stored groups"""
    return users.find_one({'public_id': user_id})['group_ids']


class TestTheChange:
    """What a change writes and answers"""

    def test_added_removed_and_unchanged_are_answered_and_stored(self, rest_api, users: Any) -> None:
        """The joiner's list stays sorted; the member and the non-member are reported, not refused"""
        response = rest_api.patch(URL, json={'add': [JOINER, MEMBER], 'remove': [LEAVER]})

        assert response.status_code == HTTPStatus.OK
        assert response.get_json() == {'group_id': GROUP_ID, 'added': [JOINER], 'removed': [LEAVER],
                                       'unchanged': [MEMBER], 'ldap_managed': []}
        assert (_groups(users, JOINER), _groups(users, LEAVER), _groups(users, MEMBER)) == (
            [GROUP_ID, OTHER_GROUP_ID], [OTHER_GROUP_ID], [GROUP_ID, OTHER_GROUP_ID])

    def test_a_repeated_change_changes_nothing(self, rest_api, users: Any) -> None:
        """A retry answers everyone unchanged"""
        rest_api.patch(URL, json={'add': [JOINER]})

        response = rest_api.patch(URL, json={'add': [JOINER]})

        assert response.get_json()['unchanged'] == [JOINER]
        assert _groups(users, JOINER) == [GROUP_ID, OTHER_GROUP_ID]

    def test_an_empty_body_changes_nothing(self, rest_api, users: Any) -> None:
        """200 with empty lists"""
        response = rest_api.patch(URL, json={})

        assert (response.status_code, response.get_json()['added']) == (HTTPStatus.OK, [])


class TestRefusals:
    """Every refusal leaves every user as stored"""

    def test_an_unknown_group_is_a_404(self, rest_api, users: Any) -> None:
        """Nothing written"""
        response = rest_api.patch(f'/groups/{MISSING_GROUP}/members', json={'add': [JOINER]})

        assert response.status_code == HTTPStatus.NOT_FOUND
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    def test_an_unknown_user_is_a_400_and_nobody_changes(self, rest_api, users: Any) -> None:
        """The known joiner is not added either"""
        response = rest_api.patch(URL, json={'add': [JOINER, MISSING_USER]})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert str(MISSING_USER) in response.get_json()['message']
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    def test_a_user_named_twice_is_a_400(self, rest_api, users: Any) -> None:
        """Added and removed at once"""
        response = rest_api.patch(URL, json={'add': [LEAVER], 'remove': [LEAVER]})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert _groups(users, LEAVER) == [GROUP_ID, OTHER_GROUP_ID]

    def test_one_refused_user_and_nobody_changes(self, rest_api, users: Any) -> None:
        """The sole member keeps its only group; the joiner and the leaver stay as stored"""
        response = rest_api.patch(URL, json={'add': [JOINER], 'remove': [LEAVER, SOLE_MEMBER]})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert f'User {SOLE_MEMBER}: {MEMBER_ONLY_GROUP_REASON}' in response.get_json()['message']
        assert (_groups(users, JOINER), _groups(users, LEAVER), _groups(users, SOLE_MEMBER)) == (
            [OTHER_GROUP_ID], [GROUP_ID, OTHER_GROUP_ID], [GROUP_ID])

    def test_too_many_ids_are_a_400(self, rest_api, users: Any) -> None:
        """The schema's bound"""
        response = rest_api.patch(URL, json={'add': list(range(1, MAX_GROUP_MEMBER_CHANGES + 2))})

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_the_bootstrap_administrator_keeps_the_administrator_group(self, rest_api, users: Any) -> None:
        """Even for an administrator"""
        response = rest_api.patch(f'/groups/{ADMIN_GROUP_ID}/members',
                                  json={'remove': [CmdbUser.ADMIN_PUBLIC_ID]})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert MEMBER_BOOTSTRAP_ADMIN_REASON in response.get_json()['message']
        assert ADMIN_GROUP_ID in _groups(users, CmdbUser.ADMIN_PUBLIC_ID)


class TestTheCaller:
    """The right asked and the administrator rules"""

    def test_a_group_editor_without_the_user_edit_right_is_refused(self, rest_api, users: Any) -> None:
        """403 - the users are what is written"""
        caller: CmdbUser = _caller(users, [GROUP_EDITORS_ID])

        response = rest_api.patch(URL, json={'add': [JOINER]}, user=caller)

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    def test_a_user_editor_changes_the_members(self, rest_api, users: Any) -> None:
        """The user edit right is enough for a group holding nothing beyond the caller"""
        caller: CmdbUser = _caller(users, [USER_EDITORS_ID])

        response = rest_api.patch(URL, json={'add': [JOINER]}, user=caller)

        assert response.status_code == HTTPStatus.OK
        assert _groups(users, JOINER) == [GROUP_ID, OTHER_GROUP_ID]

    def test_a_non_administrator_does_not_add_to_the_administrator_group(self, rest_api, users: Any) -> None:
        """403, nobody added"""
        caller: CmdbUser = _caller(users, [USER_EDITORS_ID])

        response = rest_api.patch(f'/groups/{ADMIN_GROUP_ID}/members', json={'add': [JOINER]}, user=caller)

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert _groups(users, JOINER) == [OTHER_GROUP_ID]

    def test_a_non_administrator_does_not_change_an_administrator(self, rest_api, users: Any) -> None:
        """403 for a user in the administrator group, here added to another group"""
        users.update_one({'public_id': JOINER}, {'$set': {'group_ids': [ADMIN_GROUP_ID, OTHER_GROUP_ID]}})
        caller: CmdbUser = _caller(users, [USER_EDITORS_ID])

        response = rest_api.patch(URL, json={'add': [JOINER]}, user=caller)

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert _groups(users, JOINER) == [ADMIN_GROUP_ID, OTHER_GROUP_ID]


class TestLdapManaged:
    """A directory user's membership in a group the LDAP group sync manages is named"""

    @pytest.fixture(autouse=True)
    def _ldap_settings(self, database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
        """LDAP with the group sync on, the group as its default; the stored section restored afterwards"""
        settings = database_manager.get_collection(SettingsManager.COLLECTION, database_name)
        before: dict[str, Any] | None = settings.find_one({'_id': AUTH_SETTINGS_ID})
        config: dict[str, Any] = {**deepcopy(LdapAuthenticationProviderConfig.DEFAULT_CONFIG_VALUES),
                                  'default_group': GROUP_ID, 'groups': {'active': True, 'mapping': []}}
        settings.replace_one({'_id': AUTH_SETTINGS_ID}, {'_id': AUTH_SETTINGS_ID, 'providers': [
            {'class_name': LDAP_PROVIDER_CLASS_NAME, 'config': config}]}, upsert=True)

        yield

        if before is None:
            settings.delete_one({'_id': AUTH_SETTINGS_ID})
        else:
            settings.replace_one({'_id': AUTH_SETTINGS_ID}, before)

    def test_only_the_directory_user_is_named(self, rest_api, users: Any) -> None:
        """The local joiner is not, though both are changed"""
        users.update_one({'public_id': LEAVER}, {'$set': {'authenticator': LDAP_PROVIDER_CLASS_NAME}})

        response = rest_api.patch(URL, json={'add': [JOINER], 'remove': [LEAVER]})

        assert response.status_code == HTTPStatus.OK
        assert response.get_json()['ldap_managed'] == [LEAVER]
