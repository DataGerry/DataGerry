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
Functional tests for the link field kind and the external links' href, through the real REST app

A link field stores one web address the client opens with a click, so only an http or https URL with a host is
stored - never a ``javascript:`` or ``data:`` one, never a scheme-less one the server would have to guess:

  - ``POST`` / ``PUT`` / ``PATCH /objects/`` refuse a link value that is no safe web address with 400 and store a
    valid one as sent
  - ``POST`` / ``PUT /types/`` refuse a link field whose default is none, and an external link whose href can never be
    one; an href taking its scheme from a field value is accepted and left out of the rendered object when the value
    makes it unsafe
  - a text field changed to a link field loses its values, like any field changing its kind
  - ``POST /relations/`` refuses a link default, ``POST /object_relations/`` a link value that is no safe web address
"""
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.object_field_value_constants import FieldDefaultError, FieldValueError
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model import CmdbObjectRelation
from cmdb.models.relation_model import CmdbRelation
from cmdb.models.type_model import CmdbType
from cmdb.models.type_model.type_constants import TypeStructureError
from cmdb.utils import UrlProblem

from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
# -------------------------------------------------------------------------------------------------------------------- #

OBJECTS_URL: str = '/objects'
TYPES_URL: str = '/types'
RELATIONS_URL: str = '/relations'
OBJECT_RELATIONS_URL: str = '/object_relations'

TYPE_ID: int = 98601
NEW_TYPE_ID: int = 98602
CHILD_TYPE_ID: int = 98603
OBJECT_ID: int = 98611
CHILD_ID: int = 98612
RELATION_ID: int = 98621
NEW_RELATION_NAME: str = 'link-field-new-relation'
# The name of the Type a create stores - its public_id is the server's
NEW_TYPE_NAME: str = f'link-field-{NEW_TYPE_ID}'

LINK_FIELD: str = 'lf-docs'
NAME_FIELD: str = 'lf-name'
EXTERNAL_NAME: str = 'lf-wiki'
GOOD_LINK: str = 'https://docs.test/page'
OTHER_LINK: str = 'http://wiki.test/a%20b'
SCRIPT_LINK: str = 'javascript:alert(1)'
SCHEMELESS_LINK: str = 'www.docs.test'
SPACED_LINK: str = 'https://docs.test/a b'

ALL_TYPE_IDS: list[int] = [TYPE_ID, NEW_TYPE_ID, CHILD_TYPE_ID]
ALL_OBJECT_IDS: list[int] = [OBJECT_ID, CHILD_ID]


def _fields(link_default: Any = None, link_kind: str = 'link') -> list[dict[str, Any]]:
    """A name field and the link field"""
    return [{'type': 'text', 'name': NAME_FIELD, 'label': 'Name'},
            {'type': link_kind, 'name': LINK_FIELD, 'label': 'Docs', 'value': link_default}]


def _type_payload(public_id: int, link_default: Any = None, href: str | None = None,
                  link_kind: str = 'link') -> dict[str, Any]:
    """A POST / PUT /types/ body; an external link filled from the name field when an href is given"""
    document: dict[str, Any] = make_type_doc(public_id, f'link-field-{public_id}',
                                             fields=_fields(link_default, link_kind))
    document.pop('creation_time', None)

    if href is not None:
        document['render_meta']['externals'] = [{'name': EXTERNAL_NAME, 'label': 'Wiki', 'href': href, 'icon': 'fa',
                                                  'fields': [NAME_FIELD]}]

    return document


def _object_payload(link: Any, name: str = 'cable') -> dict[str, Any]:
    """A POST / PUT /objects/ body"""
    return {'public_id': OBJECT_ID, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'fields': [{'type': 'text', 'name': NAME_FIELD, 'value': name},
                       {'type': 'link', 'name': LINK_FIELD, 'value': link}]}


def _link_message(problem: UrlProblem) -> str:
    """The 400 of a link value"""
    return FieldValueError.NOT_A_LINK.format(field=LINK_FIELD, problem=problem.value)


@pytest.fixture(name='db')
def fixture_db(database_manager: MongoDatabaseManager, database_name: str):
    """Seeds the link type; removes every type, object, relation, instance and log this module creates"""
    def collection(model: Any) -> Any:
        return database_manager.get_collection(model.COLLECTION, database_name)

    types, objects = collection(CmdbType), collection(CmdbObject)
    relations, instances = collection(CmdbRelation), collection(CmdbObjectRelation)

    def _purge() -> None:
        types.delete_many({'$or': [{'public_id': {'$in': ALL_TYPE_IDS}}, {'name': NEW_TYPE_NAME}]})
        objects.delete_many({'public_id': {'$in': ALL_OBJECT_IDS}})
        relations.delete_many({'$or': [{'public_id': RELATION_ID}, {'relation_name': NEW_RELATION_NAME}]})
        instances.delete_many({'relation_id': RELATION_ID})
        collection(CmdbMetaLog).delete_many({'object_id': {'$in': ALL_OBJECT_IDS}})

    _purge()
    types.insert_many([make_type_doc(TYPE_ID, 'link-field-type', fields=_fields()),
                       make_type_doc(CHILD_TYPE_ID, 'link-field-child')])
    yield types, objects, relations
    _purge()


def _stored_link(objects: Any) -> dict[str, Any]:
    """The stored link entry of the object"""
    stored: dict[str, Any] = objects.find_one({'public_id': OBJECT_ID})

    return next(field for field in stored['fields'] if field['name'] == LINK_FIELD)


def _refused(response: Any, message: str) -> None:
    """A 400 with exactly this message"""
    assert response.status_code == HTTPStatus.BAD_REQUEST, response.get_json()
    assert response.get_json()['message'] == message


# -------------------------------------------------------------------------------------------------------------------- #
#                                                    OBJECT WRITES                                                     #
# -------------------------------------------------------------------------------------------------------------------- #
class TestObjectWrites:
    """POST / PUT / PATCH /objects/"""

    @pytest.mark.parametrize('link', [GOOD_LINK, None], ids=['address', 'none'])
    def test_a_web_address_or_no_value_is_stored(self, rest_api, db, link: Any) -> None:
        """Stored as sent"""
        _, objects, _ = db

        assert rest_api.post(f'{OBJECTS_URL}/', json=_object_payload(link)).status_code == HTTPStatus.OK
        assert _stored_link(objects)['value'] == link

    @pytest.mark.parametrize(('link', 'problem'), [
        (SCRIPT_LINK, UrlProblem.SCHEME), (SCHEMELESS_LINK, UrlProblem.SCHEME), (SPACED_LINK, UrlProblem.WHITESPACE),
        (42, UrlProblem.NOT_TEXT),
    ], ids=['javascript', 'no-scheme', 'space', 'number'])
    def test_anything_else_is_refused_and_nothing_is_created(self, rest_api, db, link: Any,
                                                              problem: UrlProblem) -> None:
        """400 naming the field and why"""
        _, objects, _ = db

        _refused(rest_api.post(f'{OBJECTS_URL}/', json=_object_payload(link)), _link_message(problem))
        assert objects.find_one({'public_id': OBJECT_ID}) is None

    def test_an_update_is_judged_and_a_refused_one_keeps_the_stored_link(self, rest_api, db) -> None:
        """PUT and PATCH alike"""
        _, objects, _ = db
        rest_api.post(f'{OBJECTS_URL}/', json=_object_payload(GOOD_LINK))

        _refused(rest_api.put(f'{OBJECTS_URL}/{OBJECT_ID}', json=_object_payload(SCRIPT_LINK)),
                 _link_message(UrlProblem.SCHEME))
        _refused(rest_api.patch(f'{OBJECTS_URL}/{OBJECT_ID}', json={'fields': [{'name': LINK_FIELD,
                                                                                 'value': 'data:text/html,x'}]}),
                 _link_message(UrlProblem.SCHEME))
        assert _stored_link(objects)['value'] == GOOD_LINK

        assert rest_api.patch(f'{OBJECTS_URL}/{OBJECT_ID}', json={'fields': [{'name': LINK_FIELD,
                                                                               'value': OTHER_LINK}]}).status_code \
            == HTTPStatus.ACCEPTED
        assert _stored_link(objects) == {'name': LINK_FIELD, 'value': OTHER_LINK, 'type': 'link'}


# -------------------------------------------------------------------------------------------------------------------- #
#                                                     TYPE WRITES                                                      #
# -------------------------------------------------------------------------------------------------------------------- #
class TestTypeWrites:
    """POST / PUT /types/"""

    def test_a_link_field_with_a_web_address_default_is_stored(self, rest_api, db) -> None:
        """The kind and its default as sent"""
        types, _, _ = db

        response = rest_api.post(f'{TYPES_URL}/', json=_type_payload(NEW_TYPE_ID, GOOD_LINK))

        assert response.status_code == HTTPStatus.CREATED
        stored: dict[str, Any] = types.find_one({'public_id': response.get_json()['result_id']})
        assert next(field for field in stored['fields'] if field['name'] == LINK_FIELD)['type'] == 'link'

    def test_a_link_default_that_is_no_web_address_is_refused(self, rest_api, db) -> None:
        """Worded about the default"""
        _refused(rest_api.post(f'{TYPES_URL}/', json=_type_payload(NEW_TYPE_ID, SCRIPT_LINK)),
                 FieldDefaultError.NOT_A_LINK.format(field=LINK_FIELD, problem=UrlProblem.SCHEME.value))

    def test_a_default_key_that_is_no_web_address_is_refused(self, rest_api, db) -> None:
        """The form reads ``default`` ahead of ``value`` - judged the same, on create and update"""
        types, _, _ = db
        message: str = FieldDefaultError.NOT_A_LINK.format(field=LINK_FIELD, problem=UrlProblem.SCHEME.value)

        writes: list[tuple[str, str, int]] = [('post', f'{TYPES_URL}/', NEW_TYPE_ID),
                                              ('put', f'{TYPES_URL}/{TYPE_ID}', TYPE_ID)]

        for method, url, public_id in writes:
            payload: dict[str, Any] = _type_payload(public_id)
            next(field for field in payload['fields'] if field['name'] == LINK_FIELD)['default'] = SCRIPT_LINK

            _refused(getattr(rest_api, method)(url, json=payload), message)

        assert types.count_documents({'public_id': NEW_TYPE_ID}) == 0
        assert 'default' not in next(field for field in types.find_one({'public_id': TYPE_ID})['fields']
                                     if field['name'] == LINK_FIELD)

    @pytest.mark.parametrize('href', ['javascript:alert("{}")', 'mailto:{}@docs.test', 'docs.test/{}'],
                             ids=['javascript', 'mailto', 'no-scheme'])
    def test_an_external_href_that_is_never_a_web_address_is_refused(self, rest_api, db, href: str) -> None:
        """On create and on update"""
        message: str = TypeStructureError.EXTERNAL_HREF_UNSAFE.format(
            links=f"'{EXTERNAL_NAME}' ({UrlProblem.SCHEME.value})")

        _refused(rest_api.post(f'{TYPES_URL}/', json=_type_payload(NEW_TYPE_ID, href=href)), message)
        _refused(rest_api.put(f'{TYPES_URL}/{TYPE_ID}', json=_type_payload(TYPE_ID, href=href)), message)


class TestTheRenderedExternalLink:
    """An href whose scheme a field value sets is judged filled"""

    def test_an_unsafe_value_leaves_the_link_out_a_safe_one_keeps_it(self, rest_api, db) -> None:
        """Accepted on save; rendered per object"""
        assert rest_api.put(f'{TYPES_URL}/{TYPE_ID}', json=_type_payload(TYPE_ID, href='{}')).status_code \
            == HTTPStatus.ACCEPTED
        rest_api.post(f'{OBJECTS_URL}/', json=_object_payload(None, name=SCRIPT_LINK))

        assert rest_api.get(f'{OBJECTS_URL}/{OBJECT_ID}').get_json()['externals'] == []

        rest_api.patch(f'{OBJECTS_URL}/{OBJECT_ID}', json={'fields': [{'name': NAME_FIELD, 'value': GOOD_LINK}]})

        assert [link['href'] for link in rest_api.get(f'{OBJECTS_URL}/{OBJECT_ID}').get_json()['externals']] == \
            [GOOD_LINK]


def test_a_text_field_turned_into_a_link_loses_its_values(rest_api, db) -> None:
    """Like any field changing its kind - an old text is no checked link"""
    types, objects, _ = db
    types.replace_one({'public_id': TYPE_ID},
                      make_type_doc(TYPE_ID, 'link-field-type', fields=_fields(link_kind='text')))
    objects.insert_one(make_object_doc(OBJECT_ID, TYPE_ID, [{'type': 'text', 'name': NAME_FIELD, 'value': 'cable'},
                                                            {'type': 'text', 'name': LINK_FIELD,
                                                             'value': SCHEMELESS_LINK}]))

    assert rest_api.put(f'{TYPES_URL}/{TYPE_ID}', json=_type_payload(TYPE_ID)).status_code == HTTPStatus.ACCEPTED
    assert _stored_link(objects) == {'name': LINK_FIELD, 'value': None, 'type': 'link'}


# -------------------------------------------------------------------------------------------------------------------- #
#                                                      RELATIONS                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
def _relation(link_default: Any = None) -> dict[str, Any]:
    """A relation between the link type and the child type, declaring a link field"""
    return {'relation_name': NEW_RELATION_NAME, 'relation_name_parent': 'documents',
            'relation_name_child': 'is-documented-by', 'parent_type_ids': [TYPE_ID], 'child_type_ids': [CHILD_TYPE_ID],
            'sections': [{'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [LINK_FIELD]}],
            'fields': [{'type': 'link', 'name': LINK_FIELD, 'label': 'Docs', 'value': link_default}]}


class TestRelations:
    """POST /relations/ and POST /object_relations/"""

    def test_a_relation_link_default_that_is_no_web_address_is_refused(self, rest_api, db) -> None:
        """Worded about the default; a web address is stored"""
        _refused(rest_api.post(f'{RELATIONS_URL}/', json=_relation(SCRIPT_LINK)),
                 FieldDefaultError.NOT_A_LINK.format(field=LINK_FIELD, problem=UrlProblem.SCHEME.value))
        assert rest_api.post(f'{RELATIONS_URL}/', json=_relation(GOOD_LINK)).status_code == HTTPStatus.CREATED

    def test_an_object_relation_link_value_is_judged(self, rest_api, db) -> None:
        """400 for a javascript: value; a web address is stored"""
        _, objects, relations = db
        relations.insert_one({**_relation(), 'public_id': RELATION_ID})
        objects.insert_many([make_object_doc(OBJECT_ID, TYPE_ID, []), make_object_doc(CHILD_ID, CHILD_TYPE_ID, [])])

        def _body(link: str) -> dict[str, Any]:
            return {'relation_id': RELATION_ID, 'relation_parent_id': OBJECT_ID, 'relation_parent_type_id': TYPE_ID,
                    'relation_child_id': CHILD_ID, 'relation_child_type_id': CHILD_TYPE_ID,
                    'field_values': [{'name': LINK_FIELD, 'value': link}]}

        _refused(rest_api.post(f'{OBJECT_RELATIONS_URL}/', json=_body(SCRIPT_LINK)), _link_message(UrlProblem.SCHEME))
        assert rest_api.post(f'{OBJECT_RELATIONS_URL}/', json=_body(GOOD_LINK)).status_code == HTTPStatus.CREATED
