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
Integration tests for the object-log read rule under a conditional assignment, against the test MongoDB

The reader views a Type only where its ``site`` is ``fulda``. Pinned with the real grants, objects and logs: the list
filter (``access_engine.object_record_scope_filter``) and the single-log decision (``is_log_readable``) agree log by
log; the page and its total run over the readable logs only
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine import object_record_scope_filter
from cmdb.manager import LogsManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole, ScopeOperation
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.log_model.object_log_constants import OBJECT_LOG_TYPE
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_helper import is_log_readable
# -------------------------------------------------------------------------------------------------------------------- #

# Every test here reaches the database through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

GROUP_ID, TYPE_ID, OTHER_TYPE_ID, ROLE_ID, ASSIGNMENT_ID = 94901, 94902, 94903, 94904, 94905
FULDA_ID, KASSEL_ID, OTHER_TYPE_OBJECT_ID, GONE_ID = 94911, 94912, 94913, 94914
READER: CmdbUser = CmdbUser(public_id=94906, user_name='log-conditional-reader', active=True, group_ids=[GROUP_ID])
# (log id, object id, type id, readable)
LOG_MATRIX: list[tuple[int, int, int, bool]] = [
    (94921, FULDA_ID, TYPE_ID, True),
    (94922, FULDA_ID, TYPE_ID, True),
    (94923, KASSEL_ID, TYPE_ID, False),
    (94924, GONE_ID, TYPE_ID, False),
    (94925, OTHER_TYPE_OBJECT_ID, OTHER_TYPE_ID, False),
    (94926, FULDA_ID, TYPE_ID, True),
]
ALL_LOG_IDS: list[int] = [row[0] for row in LOG_MATRIX]
READABLE_LOG_IDS: list[int] = [row[0] for row in LOG_MATRIX if row[3]]


def _object(public_id: int, type_id: int, site: str) -> dict[str, Any]:
    """An object at a site"""
    return {'public_id': public_id, 'type_id': type_id, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': 'site', 'value': site, 'type': 'text'}]}


@pytest.fixture(name='logs', autouse=True)
def fixture_logs(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """Two Types, the conditional assignment on one, the objects and the logs; all removed after"""
    database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_many([
        {'public_id': type_id, 'name': f'log-conditional-{type_id}', 'label': 'T', 'active': True,
         'fields': [{'type': 'text', 'name': 'site', 'label': 'Site'}],
         'render_meta': {'sections': [{'type': 'section', 'name': 'main', 'label': 'M', 'fields': ['site']}]}}
        for type_id in (TYPE_ID, OTHER_TYPE_ID)])
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': f'log-conditional-{ROLE_ID}', 'description': '', 'types': [TYPE_ID],
        'operations': ['view'], 'write_regular_fields': False, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ASSIGNMENT_ID, 'group_id': GROUP_ID, 'role_id': ROLE_ID, 'description': '',
        'scope': [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]})
    database[CmdbObject.COLLECTION].insert_many([_object(FULDA_ID, TYPE_ID, 'fulda'),
                                                 _object(KASSEL_ID, TYPE_ID, 'kassel'),
                                                 _object(OTHER_TYPE_OBJECT_ID, OTHER_TYPE_ID, 'fulda')])
    database[CmdbMetaLog.COLLECTION].insert_many([
        {'public_id': log_id, 'log_type': OBJECT_LOG_TYPE, 'object_id': object_id, 'type_id': type_id, 'action': 1,
         'action_name': 'EDIT', 'version': '1.0.1', 'user_id': 1, 'user_name': 'admin', 'changes': [],
         'render_state': b'{}'} for log_id, object_id, type_id, _readable in LOG_MATRIX])

    yield database[CmdbMetaLog.COLLECTION]

    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [TYPE_ID, OTHER_TYPE_ID]}})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': ASSIGNMENT_ID})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': [FULDA_ID, KASSEL_ID, OTHER_TYPE_OBJECT_ID]}})
    database[CmdbMetaLog.COLLECTION].delete_many({'public_id': {'$in': ALL_LOG_IDS}})


def _listed(database_manager: MongoDatabaseManager, limit: int = 0, skip: int = 0) -> tuple[list[int], int]:
    """The seeded logs as the list routes read them for the reader: the page's ids and the total"""
    params = BuilderParameters({'public_id': {'$in': ALL_LOG_IDS}}, limit=limit, skip=skip, sort='public_id',
                               order=1)
    params.add_criteria(object_record_scope_filter(READER, ScopeOperation.VIEW, 'object_id'))

    result = LogsManager(database_manager).iterate(params)

    return [log.public_id for log in result.results], result.total


@pytest.mark.parametrize('log_id, readable', [(row[0], row[3]) for row in LOG_MATRIX],
                         ids=[str(row[0]) for row in LOG_MATRIX])
def test_the_list_and_the_single_read_agree(logs: Any, database_manager: MongoDatabaseManager, log_id: int,
                                            readable: bool) -> None:
    """The same stored log asked both ways"""
    listed_ids, _total = _listed(database_manager)

    assert is_log_readable(logs.find_one({'public_id': log_id}), READER) is readable
    assert (log_id in listed_ids) is readable


def test_the_total_counts_the_readable_logs(database_manager: MongoDatabaseManager) -> None:
    """The pager is built from it"""
    assert _listed(database_manager) == (READABLE_LOG_IDS, len(READABLE_LOG_IDS))


def test_paging_runs_over_the_readable_logs(database_manager: MongoDatabaseManager) -> None:
    """The narrowing runs before $skip / $limit"""
    assert _listed(database_manager, limit=1, skip=1) == (READABLE_LOG_IDS[1:2], len(READABLE_LOG_IDS))
