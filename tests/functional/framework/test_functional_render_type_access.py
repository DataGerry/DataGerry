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
Functional tests: a render never brings the definition of a Type the reader may not read

Seeds a readable Type with a reference section targeting a hidden Type (named by no role), and an object of the readable
Type; the reader is a caller outside the administrator group, granted view on the readable Type only. Pinned over the real routes: a client stage rewriting ``type_id`` to the hidden Type renders nothing
of it; the reference section renders without the hidden Type's definition; the readable object renders as before
"""
import json
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from tests.utils.access_caller import AccessCaller, act_as, remove_access_caller, seed_access_caller
from tests.utils.type_access_seed import remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

OBJECTS_URL: str = '/objects/'
READABLE_TYPE, HIDDEN_TYPE = 49901, 49902
OBJECT_ID: int = 49911
NAME_FIELD: str = 'name'
HIDDEN_FIELD: str = 'secret-layout-field'
HIDDEN_SECTION: str = 'secret-section'
REF_SECTION: str = 'hidden-ref'
# What only the hidden Type defines - the readable Type's reference section names the field and section, never these
HIDDEN_FIELD_LABEL: str = 'Top Secret Label'
HIDDEN_TYPE_LABEL: str = 'Hidden Layout'
HIDDEN_SECTION_LABEL: str = 'Secret Section'


def _type(public_id: int, label: str, fields: list[dict[str, Any]], sections: list[dict[str, Any]]) -> dict[str, Any]:
    """A stored CmdbType"""
    return {'public_id': public_id, 'name': f'render-access-{public_id}', 'label': label, 'author_id': 1,
            'active': True, 'version': '1.0.0', 'creation_time': datetime.now(timezone.utc), 'fields': fields,
            'render_meta': {'icon': 'fa-cube', 'sections': sections, 'summary': {'fields': [fields[0]['name']]}}}


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str, rest_api,
          monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The readable Type (with a reference section on the hidden one), the hidden Type, one object, the caller"""
    database = database_manager.connector.client.get_database(database_name)
    types = database[CmdbType.COLLECTION]
    objects = database[CmdbObject.COLLECTION]
    types.delete_many({'public_id': {'$in': [READABLE_TYPE, HIDDEN_TYPE]}})
    objects.delete_many({'public_id': OBJECT_ID})
    types.insert_many([
        _type(HIDDEN_TYPE, HIDDEN_TYPE_LABEL, [{'type': 'text', 'name': HIDDEN_FIELD, 'label': HIDDEN_FIELD_LABEL}],
              [{'type': 'section', 'name': HIDDEN_SECTION, 'label': HIDDEN_SECTION_LABEL, 'fields': [HIDDEN_FIELD]}]),
        _type(READABLE_TYPE, 'Readable', [
            {'type': 'text', 'name': NAME_FIELD, 'label': 'Name'},
            {'type': 'ref', 'name': f'{REF_SECTION}-field', 'label': 'Ref', 'ref_types': [HIDDEN_TYPE]},
        ], [
            {'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [NAME_FIELD]},
            {'type': 'ref-section', 'name': REF_SECTION, 'label': 'Hidden Ref', 'fields': [],
             'reference': {'type_id': HIDDEN_TYPE, 'section_name': HIDDEN_SECTION, 'selected_fields': [HIDDEN_FIELD]}},
        ]),
    ])
    objects.insert_one({'public_id': OBJECT_ID, 'type_id': READABLE_TYPE, 'active': True, 'author_id': 1,
                        'version': '1.0.0', 'creation_time': datetime.now(timezone.utc),
                        'fields': [{'name': NAME_FIELD, 'value': 'visible', 'type': 'text'},
                                   {'name': f'{REF_SECTION}-field', 'value': None, 'type': 'ref'}]})
    caller: AccessCaller = seed_access_caller(database)
    seeded = seed_type_access(database, caller.group_id, [READABLE_TYPE], [ScopeOperation.VIEW])
    act_as(monkeypatch, rest_api, caller.user)

    yield

    remove_type_access(database, seeded)
    remove_access_caller(database)
    objects.delete_many({'public_id': OBJECT_ID})
    types.delete_many({'public_id': {'$in': [READABLE_TYPE, HIDDEN_TYPE]}})


def _render(rest_api, stages: list[dict[str, Any]]):
    """The rendered object list for the given client stages"""
    return rest_api.get(OBJECTS_URL, query_string={'view': 'render', 'filter': json.dumps(stages), 'limit': '0'})


def test_a_forged_type_id_renders_nothing_of_the_hidden_type(rest_api) -> None:
    """The object claims the hidden Type: it is not rendered, and no part of the hidden definition is answered"""
    response = _render(rest_api, [{'$match': {'public_id': OBJECT_ID}}, {'$addFields': {'type_id': HIDDEN_TYPE}}])
    body: str = response.get_data(as_text=True)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert all(label not in body for label in (HIDDEN_FIELD_LABEL, HIDDEN_TYPE_LABEL, HIDDEN_SECTION_LABEL))


def test_a_reference_section_on_a_hidden_type_renders_without_its_definition(rest_api) -> None:
    """The readable object renders; its reference section brings nothing of the hidden Type"""
    response = _render(rest_api, [{'$match': {'public_id': OBJECT_ID}}])
    body: str = response.get_data(as_text=True)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert OBJECT_ID in {row['object_information']['object_id'] for row in response.get_json()['results']}
    assert all(label not in body for label in (HIDDEN_FIELD_LABEL, HIDDEN_TYPE_LABEL, HIDDEN_SECTION_LABEL))
