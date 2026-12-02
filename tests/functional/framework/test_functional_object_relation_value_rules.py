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
Functional tests for the value rules of a relation's fields, through the real REST app

A CmdbRelation declares its fields like a CmdbType, so their values follow the same rules as an object's - the length
cap of a text, textarea or link, a link's shape and the field's pattern:

  - ``POST /relations/`` and ``PUT /relations/<id>`` refuse a field default its own rules refuse
  - ``POST /object_relations/`` refuses a value its field's rules refuse; ``PUT /object_relations/<id>`` too, except a
    value the stored instance already holds for that field - an instance stored before the rules stays editable
"""
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.object_field_value_constants import FieldDefaultError, FieldValueError
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model import CmdbObjectRelation
from cmdb.models.relation_model import CmdbRelation
from cmdb.models.type_model import CmdbType, TEXT_VALUE_MAX_LENGTH

from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

RELATIONS_URL: str = '/relations'
OBJECT_RELATIONS_URL: str = '/object_relations'

PARENT_TYPE_ID: int = 98631
CHILD_TYPE_ID: int = 98632
PARENT_ID: int = 98641
CHILD_ID: int = 98642
RELATION_ID: int = 98651
INSTANCE_ID: int = 98652
NEW_RELATION_NAME: str = 'value-rules-new-relation'

CABLE_FIELD: str = 'cable'
CODE_FIELD: str = 'code'
CODE_REGEX: str = r'[A-Z]{2}-\d+'
VALID_CODE: str = 'AB-1'
INVALID_CODE: str = 'ab-1'
TOO_LONG_TEXT: str = 'x' * (TEXT_VALUE_MAX_LENGTH + 1)


def _fields(code_default: Any = None) -> list[dict[str, Any]]:
    """A capped text field and a patterned one"""
    return [{'type': 'text', 'name': CABLE_FIELD, 'label': 'Cable'},
            {'type': 'text', 'name': CODE_FIELD, 'label': 'Code', 'regex': CODE_REGEX, 'value': code_default}]


def _relation(code_default: Any = None) -> dict[str, Any]:
    """A POST /relations/ body"""
    return {'relation_name': NEW_RELATION_NAME, 'relation_name_parent': 'feeds', 'relation_name_child': 'is-fed-by',
            'parent_type_ids': [PARENT_TYPE_ID], 'child_type_ids': [CHILD_TYPE_ID],
            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [CABLE_FIELD, CODE_FIELD]}],
            'fields': _fields(code_default)}


def _instance(cable: Any = 'cat6', code: Any = VALID_CODE) -> dict[str, Any]:
    """A POST / PUT /object_relations/ body"""
    return {'relation_id': RELATION_ID, 'relation_parent_id': PARENT_ID, 'relation_parent_type_id': PARENT_TYPE_ID,
            'relation_child_id': CHILD_ID, 'relation_child_type_id': CHILD_TYPE_ID,
            'field_values': [{'name': CABLE_FIELD, 'value': cable}, {'name': CODE_FIELD, 'value': code}]}


@pytest.fixture(name='db')
def fixture_db(database_manager: MongoDatabaseManager, database_name: str):
    """Seeds the types, objects and the relation; removes everything this module creates"""
    def collection(model: Any) -> Any:
        return database_manager.get_collection(model.COLLECTION, database_name)

    types, objects = collection(CmdbType), collection(CmdbObject)
    relations, instances = collection(CmdbRelation), collection(CmdbObjectRelation)

    def _purge() -> None:
        types.delete_many({'public_id': {'$in': [PARENT_TYPE_ID, CHILD_TYPE_ID]}})
        objects.delete_many({'public_id': {'$in': [PARENT_ID, CHILD_ID]}})
        relations.delete_many({'$or': [{'public_id': RELATION_ID}, {'relation_name': NEW_RELATION_NAME}]})
        instances.delete_many({'relation_id': RELATION_ID})

    _purge()
    types.insert_many([make_type_doc(PARENT_TYPE_ID, 'value-rules-parent'),
                       make_type_doc(CHILD_TYPE_ID, 'value-rules-child')])
    objects.insert_many([make_object_doc(PARENT_ID, PARENT_TYPE_ID, []), make_object_doc(CHILD_ID, CHILD_TYPE_ID, [])])
    relations.insert_one({**_relation(), 'public_id': RELATION_ID, 'relation_name': 'value-rules-relation'})
    yield instances
    _purge()


def _refused(response: Any, message: str) -> None:
    """A 400 with exactly this message"""
    assert response.status_code == HTTPStatus.BAD_REQUEST, response.get_json()
    assert response.get_json()['message'] == message


class TestRelationDefaults:
    """POST /relations/"""

    def test_a_default_off_its_pattern_is_refused(self, rest_api, db) -> None:
        """Worded about the default; a matching one is stored"""
        _refused(rest_api.post(f'{RELATIONS_URL}/', json=_relation(INVALID_CODE)),
                 FieldDefaultError.PATTERN_MISMATCH.format(field=CODE_FIELD, regex=CODE_REGEX))
        assert rest_api.post(f'{RELATIONS_URL}/', json=_relation(VALID_CODE)).status_code == HTTPStatus.CREATED


class TestInstanceValues:
    """POST / PUT /object_relations/"""

    @pytest.mark.parametrize(('values', 'message'), [
        ({'cable': TOO_LONG_TEXT}, FieldValueError.TOO_LONG.format(field=CABLE_FIELD, length=len(TOO_LONG_TEXT),
                                                                   max_length=TEXT_VALUE_MAX_LENGTH)),
        ({'code': INVALID_CODE}, FieldValueError.PATTERN_MISMATCH.format(field=CODE_FIELD, regex=CODE_REGEX)),
    ], ids=['too-long', 'pattern'])
    def test_a_broken_rule_is_refused_and_nothing_is_created(self, rest_api, db, values: dict[str, Any],
                                                             message: str) -> None:
        """400 naming the field"""
        _refused(rest_api.post(f'{OBJECT_RELATIONS_URL}/', json=_instance(**values)), message)
        assert db.find_one({'relation_id': RELATION_ID}) is None

    def test_valid_values_are_stored(self, rest_api, db) -> None:
        """The control"""
        assert rest_api.post(f'{OBJECT_RELATIONS_URL}/', json=_instance()).status_code == HTTPStatus.CREATED

    def test_an_instance_stored_before_the_rules_stays_editable(self, rest_api, db) -> None:
        """Its old values pass an update that keeps them; a changed one is judged"""
        db.insert_one({**_instance(cable=TOO_LONG_TEXT, code=INVALID_CODE), 'public_id': INSTANCE_ID, 'author_id': 1,
                       'creation_time': None})

        assert rest_api.put(f'{OBJECT_RELATIONS_URL}/{INSTANCE_ID}',
                            json=_instance(cable=TOO_LONG_TEXT, code=INVALID_CODE)).status_code == HTTPStatus.ACCEPTED
        _refused(rest_api.put(f'{OBJECT_RELATIONS_URL}/{INSTANCE_ID}',
                              json=_instance(cable=TOO_LONG_TEXT, code='cd-2')),
                 FieldValueError.PATTERN_MISMATCH.format(field=CODE_FIELD, regex=CODE_REGEX))
