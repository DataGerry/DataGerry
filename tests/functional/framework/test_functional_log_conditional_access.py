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
The object logs of a user who views a Type only through a conditional assignment: the logs of the objects the condition
matches now, and no other

A Type with a ``site`` field; the readers view it where the site is ``fulda``. One fulda object, one kassel object, and
the logs of a gone object of the Type. Pinned: the lists (``exists`` / ``notexists`` / ``deleted``) and the object's own
list answer the fulda object's logs only - rows and count; a single read and ``/corresponding`` open a fulda log and
refuse a kassel one and a gone object's (fail closed); an object moved out of the condition takes its logs along; the
administrator still reads every log
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.log_model.object_log_constants import OBJECT_LOG_TYPE
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_constants import LogRight
# -------------------------------------------------------------------------------------------------------------------- #

READERS, READER = 94871, 94872
TYPE_ID, ROLE_ID, ASSIGNMENT_ID = 94873, 94874, 94875
FULDA_ID, KASSEL_ID, GONE_ID = 94876, 94877, 94878
FULDA_LOG, FULDA_SIBLING_LOG, KASSEL_LOG, GONE_LOG, GONE_DELETE_LOG = 94881, 94882, 94883, 94884, 94885
ALL_LOGS: list[int] = [FULDA_LOG, FULDA_SIBLING_LOG, KASSEL_LOG, GONE_LOG, GONE_DELETE_LOG]
FULDA_LOGS: list[int] = [FULDA_LOG, FULDA_SIBLING_LOG]
EDIT_ACTION, DELETE_ACTION = (1, 'EDIT'), (3, 'DELETE')
LOGS: str = '/logs'


def _object(public_id: int, site: str) -> dict[str, Any]:
    """An object of the Type at a site"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
            'fields': [{'name': 'site', 'value': site, 'type': 'text'}]}


def _log(public_id: int, object_id: int, action: tuple[int, str] = EDIT_ACTION) -> dict[str, Any]:
    """A stored object log stamped with the Type"""
    return {'public_id': public_id, 'log_type': OBJECT_LOG_TYPE, 'object_id': object_id, 'type_id': TYPE_ID,
            'action': action[0], 'action_name': action[1], 'version': '1.0.1', 'user_id': 1, 'user_name': 'admin',
            'comment': '', 'changes': [], 'render_state': b'{}', 'log_time': None}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The Type, the readers, the conditional assignment, two objects and their logs; all removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': f'log-conditional-{TYPE_ID}', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [],
        'fields': [{'type': 'text', 'name': 'site', 'label': 'Site'}],
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['site']},
                        'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['site']}]}})
    database[CmdbUserGroup.COLLECTION].insert_one({
        'public_id': READERS, 'name': f'log-conditional-{READERS}', 'label': 'G',
        'rights': ['base.framework.object.view', LogRight.VIEW.value]})
    database[CmdbUser.COLLECTION].insert_one({'public_id': READER, 'user_name': f'log-conditional-{READER}',
                                              'active': True, 'group_ids': [READERS],
                                              'registration_time': datetime.now(timezone.utc)})
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': f'log-conditional-{ROLE_ID}', 'description': '', 'types': [TYPE_ID],
        'operations': ['view'], 'write_regular_fields': False, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ASSIGNMENT_ID, 'group_id': READERS, 'role_id': ROLE_ID, 'description': '',
        'scope': [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]})
    database[CmdbObject.COLLECTION].insert_many([_object(FULDA_ID, 'fulda'), _object(KASSEL_ID, 'kassel')])
    database[CmdbMetaLog.COLLECTION].insert_many([
        _log(FULDA_LOG, FULDA_ID), _log(FULDA_SIBLING_LOG, FULDA_ID), _log(KASSEL_LOG, KASSEL_ID),
        _log(GONE_LOG, GONE_ID), _log(GONE_DELETE_LOG, GONE_ID, DELETE_ACTION)])

    yield database

    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': READERS})
    database[CmdbUser.COLLECTION].delete_many({'public_id': READER})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': ASSIGNMENT_ID})
    database[CmdbObject.COLLECTION].delete_many({'type_id': TYPE_ID})
    database[CmdbMetaLog.COLLECTION].delete_many({'public_id': {'$in': ALL_LOGS}})


def _reader() -> dict[str, Any]:
    """The request kwargs sending it as the conditional reader"""
    return {'user': CmdbUser(public_id=READER, user_name=f'log-conditional-{READER}', active=True,
                             group_ids=[READERS])}


def _listed(response: Any) -> tuple[list[int], int]:
    """The seeded log ids a list answers, and its total"""
    body: dict[str, Any] = response.get_json()

    return sorted(row['public_id'] for row in body['results'] if row['public_id'] in ALL_LOGS), body['total']


class TestTheLists:
    """Rows and count: the logs of the objects the condition matches now"""

    def test_logs_of_existing_objects(self, rest_api) -> None:
        """The fulda object's logs - not the kassel one's"""
        response = rest_api.get(f'{LOGS}/object/exists', query_string={'limit': 0}, **_reader())

        assert response.status_code == HTTPStatus.OK
        assert _listed(response) == (FULDA_LOGS, len(FULDA_LOGS))

    @pytest.mark.parametrize('path', ['notexists', 'deleted'])
    def test_a_gone_objects_logs_stay_hidden(self, rest_api, path: str) -> None:
        """No object state left to judge the condition on"""
        response = rest_api.get(f'{LOGS}/object/{path}', query_string={'limit': 0}, **_reader())

        assert response.status_code == HTTPStatus.OK
        assert _listed(response) == ([], 0)

    def test_the_objects_own_list(self, rest_api) -> None:
        """The fulda object answers its logs; the kassel object is refused like the object itself"""
        own = rest_api.get(f'{LOGS}/object/{FULDA_ID}', query_string={'limit': 0}, **_reader())
        other = rest_api.get(f'{LOGS}/object/{KASSEL_ID}', query_string={'limit': 0}, **_reader())

        assert _listed(own) == (FULDA_LOGS, len(FULDA_LOGS))
        assert other.status_code == HTTPStatus.FORBIDDEN

    def test_an_object_moved_out_of_the_condition_takes_its_logs(self, rest_api, db: Any) -> None:
        """Judged on the object as it is stored now"""
        db[CmdbObject.COLLECTION].update_one({'public_id': FULDA_ID, 'fields.name': 'site'},
                                             {'$set': {'fields.$.value': 'kassel'}})

        response = rest_api.get(f'{LOGS}/object/exists', query_string={'limit': 0}, **_reader())

        assert _listed(response) == ([], 0)

    def test_the_administrator_reads_every_log(self, rest_api) -> None:
        """Every Type held - nothing narrowed"""
        response = rest_api.get(f'{LOGS}/object/exists', query_string={'limit': 0})

        assert _listed(response)[0] == [FULDA_LOG, FULDA_SIBLING_LOG, KASSEL_LOG]


class TestOneLog:
    """A single read and /corresponding make the same decision"""

    def test_a_log_of_a_matching_object_reads(self, rest_api) -> None:
        """The fulda log"""
        response = rest_api.get(f'{LOGS}/{FULDA_LOG}', **_reader())

        assert response.status_code == HTTPStatus.OK
        assert response.get_json()['public_id'] == FULDA_LOG

    @pytest.mark.parametrize('log_id', [KASSEL_LOG, GONE_LOG], ids=['out-of-scope', 'gone-object'])
    def test_any_other_log_is_refused(self, rest_api, log_id: int) -> None:
        """The kassel log, and a gone object's"""
        assert rest_api.get(f'{LOGS}/{log_id}', **_reader()).status_code == HTTPStatus.FORBIDDEN

    def test_corresponding_of_a_matching_object(self, rest_api) -> None:
        """Not refused"""
        response = rest_api.get(f'{LOGS}/{FULDA_LOG}/corresponding', **_reader())

        assert response.status_code != HTTPStatus.FORBIDDEN

    def test_corresponding_of_another_object_is_refused(self, rest_api) -> None:
        """The kassel log"""
        assert rest_api.get(f'{LOGS}/{KASSEL_LOG}/corresponding', **_reader()).status_code == HTTPStatus.FORBIDDEN
