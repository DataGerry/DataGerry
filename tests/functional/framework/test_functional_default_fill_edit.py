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
An edit filling an empty field with its declared default writes no field: an object an API or import write stored
without a field's value, saved through the form, which fills that default in

A Type with a regular ``kind`` (default ``ipv4``) and a ``price`` of the class ``pricing`` - both at the top level and
in a multi-data section. The pricers write only the ``pricing`` class. Pinned: the price changes while ``kind`` goes
from empty to its default (top level and table row) - accepted; ``kind`` set to another value, or a stored ``kind``
changed to the default - refused naming it
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbFieldClass, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

PRICERS, PRICER = 94861, 94862
TYPE_ID, ROLE_ID, ASSIGNMENT_ID, CLASS_ID = 94863, 94864, 94865, 94866
OBJECT_ID: int = 94867
PRICING: str = 'pricing'
SECTION: str = 'interfaces'
DEFAULT_KIND, OTHER_KIND = 'ipv4', 'ipv6'
FIELDS: list[dict[str, Any]] = [
    {'type': 'text', 'name': 'kind', 'label': 'Kind', 'value': DEFAULT_KIND},
    {'type': 'text', 'name': 'price', 'label': 'Price', 'protection': PRICING},
    {'type': 'text', 'name': 'row_kind', 'label': 'Row kind', 'value': DEFAULT_KIND},
    {'type': 'text', 'name': 'row_price', 'label': 'Row price', 'protection': PRICING},
]


def _object(kind: Any) -> dict[str, Any]:
    """The object as an API write stored it: ``kind`` as given, the table row without ``row_kind``"""
    return {'public_id': OBJECT_ID, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc),
            'fields': [{'name': 'kind', 'value': kind, 'type': 'text'},
                       {'name': 'price', 'value': '1', 'type': 'text'}],
            'multi_data_sections': [{'section_id': SECTION, 'highest_id': 1, 'values': [
                {'multi_data_id': 1, 'data': [{'name': 'row_price', 'value': '1', 'type': 'text'}]}]}]}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The class, the Type, the group, the user, the role, its assignment and the object; all removed after"""
    database = database_manager.connector.client[database_name]
    database[CmdbFieldClass.COLLECTION].insert_one({'public_id': CLASS_ID, 'name': PRICING, 'description': ''})
    database[CmdbType.COLLECTION].insert_one({
        'public_id': TYPE_ID, 'name': f'default-fill-{TYPE_ID}', 'label': 'T', 'author_id': 1, 'active': True,
        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'global_template_ids': [], 'fields': FIELDS,
        'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['kind']}, 'sections': [
            {'type': 'section', 'name': 'main', 'label': 'Main', 'fields': ['kind', 'price']},
            {'type': 'multi-data-section', 'name': SECTION, 'label': 'Interfaces',
             'fields': ['row_kind', 'row_price']}]}})
    database[CmdbUserGroup.COLLECTION].insert_one({'public_id': PRICERS, 'name': f'default-fill-{PRICERS}',
                                                   'label': 'G', 'rights': ['base.framework.*']})
    database[CmdbUser.COLLECTION].insert_one({'public_id': PRICER, 'user_name': f'default-fill-{PRICER}',
                                              'active': True, 'group_ids': [PRICERS],
                                              'registration_time': datetime.now(timezone.utc)})
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': f'default-fill-{ROLE_ID}', 'description': '', 'types': [TYPE_ID],
        'operations': ['view', 'edit'], 'write_regular_fields': False, 'field_classes': [PRICING]})
    database[CmdbAccessAssignment.COLLECTION].insert_one({'public_id': ASSIGNMENT_ID, 'group_id': PRICERS,
                                                          'role_id': ROLE_ID, 'scope': '*', 'description': ''})
    database[CmdbObject.COLLECTION].insert_one(_object(None))

    yield database

    database[CmdbFieldClass.COLLECTION].delete_many({'public_id': CLASS_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': PRICERS})
    database[CmdbUser.COLLECTION].delete_many({'public_id': PRICER})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': ASSIGNMENT_ID})
    database[CmdbObject.COLLECTION].delete_many({'public_id': OBJECT_ID})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': OBJECT_ID})


def _patch(rest_api: Any, body: dict[str, Any]) -> Any:
    """PATCH the object as the pricer"""
    return rest_api.patch(f'/objects/{OBJECT_ID}', json=body, user=CmdbUser(
        public_id=PRICER, user_name=f'default-fill-{PRICER}', active=True, group_ids=[PRICERS]))


def _row(kind: str) -> dict[str, Any]:
    """The form's table row: the price changed, ``row_kind`` filled in"""
    return {'edited_mds_rows': [{'section_id': SECTION, 'multi_data_id': 1, 'data': [
        {'name': 'row_kind', 'value': kind}, {'name': 'row_price', 'value': '2'}]}]}


class TestFillingTheDefaultIsNoWrite:
    """The form sends the default it filled into an empty field"""

    def test_the_top_level_default_passes(self, rest_api, db: Any) -> None:
        """price changes, kind goes from empty to its default - stored"""
        response = _patch(rest_api, {'fields': [{'name': 'kind', 'value': DEFAULT_KIND},
                                                {'name': 'price', 'value': '2'}]})

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        stored = db[CmdbObject.COLLECTION].find_one({'public_id': OBJECT_ID})
        assert {field['name']: field['value'] for field in stored['fields']} == {'kind': DEFAULT_KIND, 'price': '2'}

    def test_the_table_rows_default_passes(self, rest_api) -> None:
        """The edited row carries the default the stored row lacks"""
        response = _patch(rest_api, _row(DEFAULT_KIND))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()


class TestAnythingElseStaysAWrite:
    """Only the declared default, only into an empty field"""

    def test_another_value_is_refused(self, rest_api) -> None:
        """The empty table field set to a value of the editor's"""
        response = _patch(rest_api, _row(OTHER_KIND))

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert 'row_kind' in response.get_json()['message']

    def test_a_stored_value_changed_to_the_default_is_refused(self, rest_api, db: Any) -> None:
        """Not empty before - the editor changes it"""
        db[CmdbObject.COLLECTION].replace_one({'public_id': OBJECT_ID}, _object(OTHER_KIND))

        response = _patch(rest_api, {'fields': [{'name': 'kind', 'value': DEFAULT_KIND},
                                                {'name': 'price', 'value': '2'}]})

        assert response.status_code == HTTPStatus.FORBIDDEN
        assert 'kind' in response.get_json()['message']
