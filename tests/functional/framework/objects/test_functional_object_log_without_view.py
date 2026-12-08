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
Functional coverage of the object change log of a writer who may not view what they wrote

A create-only role may create objects of a Type it cannot view. The change log records the create all the same,
credited to the writer, with the object as it was stored - the log is rendered as an internal caller, not for the
writer. The writer still cannot read the object back
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.log_model.log_action_enum import LogAction
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType

from tests.utils.access_caller import AccessCaller, act_as, remove_access_caller, seed_access_caller
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 98321
NAME_FIELD: str = 'name'
VALUE: str = 'created-unseen'


@pytest.fixture(name='caller')
def fixture_caller(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[AccessCaller]:
    """The Type, the caller and its create-only access; the objects and their logs removed after"""
    database: Database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': f'log-without-view-{TYPE_ID}', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': NAME_FIELD, 'label': 'Name'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': [NAME_FIELD]},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [NAME_FIELD]}]},
    })
    caller: AccessCaller = seed_access_caller(database)
    access: SeededAccess = seed_type_access(database, caller.group_id, [TYPE_ID], [ScopeOperation.CREATE])

    yield caller

    object_ids: list[int] = [document['public_id'] for document in
                             database[CmdbObject.COLLECTION].find({'type_id': TYPE_ID}, {'public_id': 1})]
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': object_ids}})
    database[CmdbObject.COLLECTION].delete_many({'type_id': TYPE_ID})
    remove_type_access(database, access)
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    remove_access_caller(database)


def test_a_create_only_writer_s_create_is_logged(rest_api, monkeypatch: pytest.MonkeyPatch, caller: AccessCaller,
                                                 database_manager: MongoDatabaseManager, database_name: str) -> None:
    """The CREATE entry, credited to the writer, carries the stored value; the writer cannot read the object"""
    act_as(monkeypatch, rest_api, caller.user)

    response = rest_api.post('/objects/', json={
        'type_id': TYPE_ID, 'active': True, 'fields': [{'type': 'text', 'name': NAME_FIELD, 'value': VALUE}]})

    assert response.status_code == HTTPStatus.OK, response.get_json()
    object_id: int = response.get_json()
    logs: list[dict[str, Any]] = list(database_manager.get_collection(CmdbMetaLog.COLLECTION, database_name).find(
        {'object_id': object_id}))
    assert [(log['action'], log['user_id']) for log in logs] == [(LogAction.CREATE.value, caller.user.public_id)]
    assert VALUE.encode('UTF-8') in logs[0]['render_state']
    assert rest_api.get(f'/objects/{object_id}').status_code == HTTPStatus.FORBIDDEN
