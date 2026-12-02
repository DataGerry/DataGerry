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
Functional tests for the icon field kind, through the real REST app

An icon is uploaded inline in the object write as ``data:image/...;base64,...`` and stored as a small PNG the server
converted; what the server cannot convert is refused with 400:

  - ``POST`` / ``PUT`` / ``PATCH /objects/``: an upload is stored converted, an SVG or a non-image refused, a stored
    icon sent back unchanged kept byte for byte
  - ``POST /types/``: an icon default is stored converted; an icon in the summary line is refused
  - ``POST /relations/``: an icon field is refused
  - ``GET /export/object/``: CSV writes ``[icon]``, JSON the image
"""
import base64
import io
import json
from http import HTTPStatus
from typing import Any

import pytest
from PIL import Image

from cmdb.database import MongoDatabaseManager
from cmdb.framework.object_field_value_constants import FieldValueError
from cmdb.framework.object_icon_constants import ICON_TEXT_PLACEHOLDER, IconProblem
from cmdb.framework.object_icon_values import is_stored_icon
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.relation_model import CmdbRelation
from cmdb.models.type_model import ICON_MAX_SIDE, CmdbType
from cmdb.models.type_model.type_constants import TypeStructureError

from tests.utils.ipam_doc_builders import make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

OBJECTS_URL: str = '/objects'
TYPES_URL: str = '/types'
RELATIONS_URL: str = '/relations'
EXPORT_URL: str = '/export/object/'

TYPE_ID: int = 98661
NEW_TYPE_ID: int = 98662
OBJECT_ID: int = 98671
NEW_TYPE_NAME: str = f'icon-field-{NEW_TYPE_ID}'
NEW_RELATION_NAME: str = 'icon-field-relation'

ICON_FIELD: str = 'if-logo'
NAME_FIELD: str = 'if-name'
SVG_UPLOAD: str = 'data:image/svg+xml;base64,' + base64.b64encode(b'<svg onload="alert(1)"/>').decode('ascii')


def _upload(image_format: str = 'JPEG', size: tuple[int, int] = (400, 200)) -> str:
    """An image as the client sends it"""
    buffer = io.BytesIO()
    Image.new('RGB', size, (10, 120, 200)).save(buffer, format=image_format)

    return f'data:image/{image_format.lower()};base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def _fields(icon_default: Any = None) -> list[dict[str, Any]]:
    """A name field and the icon field"""
    return [{'type': 'text', 'name': NAME_FIELD, 'label': 'Name'},
            {'type': 'icon', 'name': ICON_FIELD, 'label': 'Logo', 'value': icon_default}]


def _object(icon: Any, name: str = 'router') -> dict[str, Any]:
    """A POST / PUT /objects/ body"""
    return {'public_id': OBJECT_ID, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'fields': [{'type': 'text', 'name': NAME_FIELD, 'value': name},
                       {'type': 'icon', 'name': ICON_FIELD, 'value': icon}]}


@pytest.fixture(name='db')
def fixture_db(database_manager: MongoDatabaseManager, database_name: str):
    """Seeds the icon type; removes every type, object, relation and log this module creates"""
    def collection(model: Any) -> Any:
        return database_manager.get_collection(model.COLLECTION, database_name)

    types, objects = collection(CmdbType), collection(CmdbObject)

    def _purge() -> None:
        types.delete_many({'$or': [{'public_id': {'$in': [TYPE_ID, NEW_TYPE_ID]}}, {'name': NEW_TYPE_NAME}]})
        objects.delete_many({'public_id': OBJECT_ID})
        collection(CmdbRelation).delete_many({'relation_name': NEW_RELATION_NAME})
        collection(CmdbMetaLog).delete_many({'object_id': OBJECT_ID})

    _purge()
    types.insert_one(make_type_doc(TYPE_ID, 'icon-field-type', fields=_fields()))
    yield types, objects
    _purge()


def _stored_icon(objects: Any) -> Any:
    """The stored icon value of the object"""
    stored: dict[str, Any] = objects.find_one({'public_id': OBJECT_ID})

    return next(field['value'] for field in stored['fields'] if field['name'] == ICON_FIELD)


def _opened(value: str) -> Image.Image:
    """A stored icon, opened"""
    return Image.open(io.BytesIO(base64.b64decode(value.split(',', 1)[1])))


def _refused(response: Any, message: str) -> None:
    """A 400 with exactly this message"""
    assert response.status_code == HTTPStatus.BAD_REQUEST, response.get_json()
    assert response.get_json()['message'] == message


class TestObjectWrites:
    """POST / PUT / PATCH /objects/"""

    @pytest.mark.parametrize('image_format', ['JPEG', 'PNG', 'GIF', 'WEBP'])
    def test_an_upload_is_stored_converted(self, rest_api, db, image_format: str) -> None:
        """A PNG within the side limit, answered as stored"""
        _, objects = db

        assert rest_api.post(f'{OBJECTS_URL}/', json=_object(_upload(image_format))).status_code == HTTPStatus.OK
        stored: str = _stored_icon(objects)

        assert is_stored_icon(stored) and _opened(stored).size == (ICON_MAX_SIDE, ICON_MAX_SIDE // 2)

    @pytest.mark.parametrize(('icon', 'problem'), [
        (SVG_UPLOAD, IconProblem.NOT_AN_IMAGE.value),
        ('https://example.com/logo.png', IconProblem.NOT_A_DATA_URI.value),
    ], ids=['svg', 'url'])
    def test_what_cannot_be_converted_is_refused(self, rest_api, db, icon: str, problem: str) -> None:
        """400 naming the field and why; nothing created"""
        _, objects = db

        _refused(rest_api.post(f'{OBJECTS_URL}/', json=_object(icon)),
                 FieldValueError.NOT_AN_ICON.format(field=ICON_FIELD, problem=problem))
        assert objects.find_one({'public_id': OBJECT_ID}) is None

    def test_a_stored_icon_sent_back_is_kept_byte_for_byte(self, rest_api, db) -> None:
        """An update changing another field leaves the icon as stored"""
        _, objects = db
        rest_api.post(f'{OBJECTS_URL}/', json=_object(_upload()))
        stored: str = _stored_icon(objects)

        assert rest_api.put(f'{OBJECTS_URL}/{OBJECT_ID}', json=_object(stored, name='renamed')).status_code == \
            HTTPStatus.ACCEPTED
        assert _stored_icon(objects) == stored

    def test_a_patched_upload_is_converted_and_a_refused_one_keeps_the_stored(self, rest_api, db) -> None:
        """PATCH like PUT"""
        _, objects = db
        rest_api.post(f'{OBJECTS_URL}/', json=_object(None))

        _refused(rest_api.patch(f'{OBJECTS_URL}/{OBJECT_ID}', json={'fields': [{'name': ICON_FIELD,
                                                                                 'value': SVG_UPLOAD}]}),
                 FieldValueError.NOT_AN_ICON.format(field=ICON_FIELD, problem=IconProblem.NOT_AN_IMAGE.value))
        assert _stored_icon(objects) is None

        assert rest_api.patch(f'{OBJECTS_URL}/{OBJECT_ID}', json={'fields': [{'name': ICON_FIELD,
                                                                               'value': _upload('PNG')}]}).status_code \
            == HTTPStatus.ACCEPTED
        assert is_stored_icon(_stored_icon(objects))


class TestTypeWrites:
    """POST /types/, POST /relations/"""

    def _type(self, **render_meta: Any) -> dict[str, Any]:
        """A POST /types/ body with an icon default"""
        document: dict[str, Any] = make_type_doc(NEW_TYPE_ID, NEW_TYPE_NAME, fields=_fields(_upload()))
        document.pop('creation_time', None)
        document['render_meta'].update(render_meta)

        return document

    def test_an_icon_default_is_stored_converted(self, rest_api, db) -> None:
        """What every new object starts from"""
        types, _ = db
        response = rest_api.post(f'{TYPES_URL}/', json=self._type())

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        stored: dict[str, Any] = types.find_one({'public_id': response.get_json()['result_id']})
        assert is_stored_icon(next(field['value'] for field in stored['fields'] if field['name'] == ICON_FIELD))

    def test_an_icon_in_the_summary_is_refused(self, rest_api, db) -> None:
        """The summary line is text"""
        _refused(rest_api.post(f'{TYPES_URL}/', json=self._type(summary={'fields': [ICON_FIELD]})),
                 TypeStructureError.ICON_FIELD_AS_TEXT.format(names=[ICON_FIELD]))

    def test_a_relation_cannot_declare_an_icon(self, rest_api, db) -> None:
        """No conversion path on the relation writes"""
        body: dict[str, Any] = {
            'relation_name': NEW_RELATION_NAME, 'relation_name_parent': 'a', 'relation_name_child': 'b',
            'parent_type_ids': [TYPE_ID], 'child_type_ids': [TYPE_ID],
            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [ICON_FIELD]}],
            'fields': [{'type': 'icon', 'name': ICON_FIELD, 'label': 'Logo'}]}

        assert rest_api.post(f'{RELATIONS_URL}/', json=body).status_code == HTTPStatus.BAD_REQUEST


class TestExport:
    """GET /export/object/"""

    def _export(self, rest_api: Any, export_format: str) -> bytes:
        """The seeded object, exported"""
        return rest_api.get(EXPORT_URL, query_string={'filter': json.dumps({'public_id': OBJECT_ID}),
                                                      'classname': export_format}).data

    def test_csv_writes_the_placeholder_json_the_image(self, rest_api, db) -> None:
        """A text export has no image; the JSON export imports back"""
        _, objects = db
        rest_api.post(f'{OBJECTS_URL}/', json=_object(_upload()))
        stored: str = _stored_icon(objects)

        csv_text: str = self._export(rest_api, 'CsvExportFormat').decode('utf-8')
        json_text: str = self._export(rest_api, 'JsonExportFormat').decode('utf-8')

        assert ICON_TEXT_PLACEHOLDER in csv_text and stored not in csv_text
        assert stored in json_text
