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
Functional tests: an import overwrite keeps the stored value of a ``system`` field the file does not carry

No user writes a system field - a Field Rule stamps it. An overwrite replaces the whole object, and a field the row
leaves out used to be stored empty, which the write check refuses as a change: every overwrite of a stamped object
failed. Pinned over ``POST /import/object/``: a file without the column overwrites the object and keeps the stamp; a
file carrying another value for it is still refused, the stored object unchanged
"""
import json
from http import HTTPStatus
from io import BytesIO
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from tests.utils.ipam_doc_builders import make_field, make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

IMPORT_URL: str = '/import/object/'
TYPE_ID: int = 14501
OBJECT_ID: int = 14511
NAME_FIELD: str = 'dg-name'
STAMP_FIELD: str = 'reviewed'
STAMPED: str = 'stamped by a rule'


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """A Type with a system field and an object whose stamp is stored; removed afterwards"""
    types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    types.insert_one(make_type_doc(TYPE_ID, 'import-system-field', fields=[
        {'type': 'text', 'name': NAME_FIELD, 'label': 'Name'},
        {'type': 'text', 'name': STAMP_FIELD, 'label': 'Reviewed', 'protection': 'system'}]))
    objects.insert_one(make_object_doc(OBJECT_ID, TYPE_ID, [make_field(NAME_FIELD, 'before'),
                                                            make_field(STAMP_FIELD, STAMPED)]))

    yield

    types.delete_one({'public_id': TYPE_ID})
    objects.delete_many({'public_id': OBJECT_ID})
    database_manager.get_collection(CmdbMetaLog.COLLECTION, database_name).delete_many({'object_id': OBJECT_ID})


def _import(rest_api, columns: list[str], row: list[Any]) -> dict[str, Any]:
    """Imports one CSV row with overwrite on"""
    body: bytes = (','.join(columns) + '\n' + ','.join(str(value) for value in row) + '\n').encode()
    config: dict[str, Any] = {'type_id': TYPE_ID, 'overwrite_public': True, 'mapping': [
        {'name': name, 'value': index, 'type': 'property' if name == 'public_id' else 'field'}
        for index, name in enumerate(columns)]}
    response = rest_api.post(IMPORT_URL, content_type='multipart/form-data', data={
        'file': (BytesIO(body), 'import.csv'), 'file_format': 'csv', 'parser_config': json.dumps({}),
        'importer_config': json.dumps(config)})

    assert response.status_code == HTTPStatus.OK
    return response.get_json()


def _values(database_manager: MongoDatabaseManager, database_name: str) -> dict[str, Any]:
    """The stored object's field values"""
    stored = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one({'public_id': OBJECT_ID})

    return {field['name']: field['value'] for field in stored['fields']}


def test_a_file_without_the_system_column_overwrites_and_keeps_the_stamp(
        rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
    """The row's own field written, the stamp the stored one"""
    report = _import(rest_api, ['public_id', NAME_FIELD], [OBJECT_ID, 'after'])

    assert (report['success_imports'], report['failed_imports']) == (1, [])
    assert _values(database_manager, database_name) == {NAME_FIELD: 'after', STAMP_FIELD: STAMPED}


def test_a_file_changing_the_system_field_is_still_refused(
        rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
    """Nobody writes it - the row fails, the object unchanged"""
    report = _import(rest_api, ['public_id', NAME_FIELD, STAMP_FIELD], [OBJECT_ID, 'after', 'forged'])

    assert report['success_imports'] == 0
    assert _values(database_manager, database_name) == {NAME_FIELD: 'before', STAMP_FIELD: STAMPED}
