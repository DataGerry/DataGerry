# DATAGERRY - OpenSource Enterprise CMDB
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
Functional tests: the user list never hands out a password digest, whatever the client's filter or sort

The digest is projected away ahead of every client stage, in the rows and the count alike. Pinned with the stored
digest of the seeded administrator: a stage copying it into a public field answers no digest, a filter on it matches
nobody (so the total is no oracle), and a sort by it orders nothing by it
"""
import json
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

USERS_URL: str = '/users/'
ADMIN_USER_ID: int = 1
PASSWORD_KEY: str = 'password'
# Stages the pipeline guard lets through and that would copy the digest into a field the answer shows, with what each
# answers now: the copy is null - an emptied name leaves a user no list can read (500, like any unreadable user)
COPYING_FILTERS: list[tuple[list[dict[str, Any]], HTTPStatus]] = [
    ([{'$addFields': {'first_name': f'${PASSWORD_KEY}'}}], HTTPStatus.OK),
    ([{'$project': {'user_name': f'${PASSWORD_KEY}', 'public_id': 1}}], HTTPStatus.INTERNAL_SERVER_ERROR),
]
COPYING_IDS: list[str] = ['addFields', 'project']


@pytest.fixture(name='digest')
def fixture_digest(database_manager: MongoDatabaseManager, database_name: str) -> str:
    """The administrator's stored password digest"""
    stored = database_manager.get_collection(CmdbUser.COLLECTION, database_name).find_one({'public_id': ADMIN_USER_ID})
    digest: Any = stored[PASSWORD_KEY]

    return digest if isinstance(digest, str) else str(digest)


def _list(rest_api, **query: str):
    """GET /users/ with the given query parameters"""
    return rest_api.get(USERS_URL, query_string=query)


@pytest.mark.parametrize('stages, status', COPYING_FILTERS, ids=COPYING_IDS)
def test_a_stage_copying_the_digest_answers_none(rest_api, digest: str, stages: list[dict[str, Any]],
                                                 status: HTTPStatus) -> None:
    """The digest is gone before the client's stage runs - nothing to copy"""
    response = _list(rest_api, filter=json.dumps(stages))

    assert response.status_code == status, response.get_json()
    assert digest not in response.get_data(as_text=True)


def test_a_filter_on_the_digest_matches_nobody(rest_api, digest: str) -> None:
    """Not even the exact digest finds the user - the total is no oracle"""
    for condition in ({PASSWORD_KEY: digest}, {PASSWORD_KEY: {'$regex': '^.'}}, {PASSWORD_KEY: {'$exists': True}}):
        response = _list(rest_api, filter=json.dumps(condition))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert response.get_json()['results'] == []
        assert int(response.headers['X-Total-Count']) == 0


def test_the_answer_never_holds_the_digest(rest_api, digest: str) -> None:
    """The control: the plain list answers the administrator, without the digest"""
    response = _list(rest_api)
    body: dict[str, Any] = response.get_json()

    assert ADMIN_USER_ID in {user['public_id'] for user in body['results']}
    assert digest not in response.get_data(as_text=True)


def test_a_sort_by_the_digest_orders_by_nothing(rest_api) -> None:
    """Sorted by a key no user carries any more: the public_id tie-break alone decides the order"""
    by_digest = _list(rest_api, sort=PASSWORD_KEY, order='1', limit='0').get_json()['results']
    by_digest_desc = _list(rest_api, sort=PASSWORD_KEY, order='-1', limit='0').get_json()['results']
    ids = [user['public_id'] for user in by_digest]

    assert ids == sorted(ids)
    assert [user['public_id'] for user in by_digest_desc] == sorted(ids, reverse=True)
