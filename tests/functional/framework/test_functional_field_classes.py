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
The end-to-end check of field classes: an operator / auditor example through the real routes

A server Type with a regular field (``host``), a field of the class ``compliance`` (``iso``, required) and a ``system``
field (``iso_at``); a global template ``iso-audit`` carried by a second Type. The operators write regular fields, the
auditors only the compliance class, the administrators both. Pinned: each writes only its fields (403 naming the
others), nobody writes a system field, the operator saves without the required compliance field and is warned; the
render answers each user's ``field_access``; the Field Protection list (with a group's view), its update (a template
field reaching every Type carrying it), its refusals and the pattern test; a type write may not change a class; the
usage of a class lists the fields carrying it, and its confirmed delete makes them regular fields - a global template's
copies on its Types included - takes it out of the roles, and lets the operators write those fields
"""
import json
from datetime import datetime, timezone
from http import HTTPStatus
from io import BytesIO
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbAccessHistory, CmdbFieldClass, CmdbScopeRole
from cmdb.framework.access_rules import AccessRuleMessage
from cmdb.interface.rest_api.routes.access_routes import field_class_fields_helper, field_protection_helper
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import CONFIRM_PARAM
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.section_template_model.cmdb_section_template import CmdbSectionTemplate
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

OPERATORS, AUDITORS = 93901, 93902
OPERATOR, AUDITOR = 93911, 93912
SERVER, AUDITED = 93921, 93922
OPERATOR_ROLE, AUDITOR_ROLE, ADMIN_ROLE = 93931, 93932, 93933
CLASS_ID: int = 93941
TEMPLATE_ID: int = 93951
OBJECT_ID, CREATED = 93961, 93962
CONDITIONAL_ROLE, CONDITIONAL_ASSIGNMENT = 93937, 93978
ADMIN_GROUP_ID: int = 1
TEMPLATE_NAME: str = 'dg-iso-audit-93951'
COMPLIANCE: str = 'compliance'
SERVER_FIELDS: list[dict[str, Any]] = [
    {'type': 'text', 'name': 'host', 'label': 'Host'},
    {'type': 'checkbox', 'name': 'iso', 'label': 'ISO verified', 'protection': COMPLIANCE, 'required': True},
    {'type': 'text', 'name': 'iso_at', 'label': 'ISO verified at', 'protection': 'system'},
]
TEMPLATE_FIELDS: list[dict[str, Any]] = [{'type': 'text', 'name': 'audit_note', 'label': 'Audit note'}]
FIELD_PROTECTION: str = '/access/field_protection'
FIELD_CLASSES: str = '/access/field_classes'
NEW_CLASS: str = 'dg-picked-class'
STAMPED_AT: datetime = datetime(2026, 11, 30, 12, 0)


def _type(type_id: int, fields: list[dict[str, Any]], template: bool = False) -> dict[str, Any]:
    """A Type - with the global template's section when it carries it"""
    sections: list[dict[str, Any]] = [{'type': 'section', 'name': 'main', 'label': 'Main',
                                       'fields': [field['name'] for field in fields]}]

    if template:
        sections.append({'type': 'section', 'name': TEMPLATE_NAME, 'label': 'Audit',
                         'fields': [field['name'] for field in TEMPLATE_FIELDS]})

    return {'public_id': type_id, 'name': f'field-classes-{type_id}', 'label': 'T', 'author_id': 1, 'active': True,
            'version': '1.0.0', 'creation_time': datetime.now(timezone.utc),
            'global_template_ids': [TEMPLATE_NAME] if template else [],
            'fields': [*fields, *(TEMPLATE_FIELDS if template else [])],
            'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': ['host']}, 'sections': sections}}


def _role(role_id: int, operations: list[str], regular: bool, classes: list[str]) -> dict[str, Any]:
    """A scope role on the server Type"""
    return {'public_id': role_id, 'name': f'field-classes-{role_id}', 'description': '', 'types': [SERVER],
            'operations': operations, 'write_regular_fields': regular, 'field_classes': classes}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The class, the template, the Types, the groups, users, roles, assignments and one server; all removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbFieldClass.COLLECTION].insert_one({'public_id': CLASS_ID, 'name': COMPLIANCE,
                                                    'description': ''})
    database[CmdbSectionTemplate.COLLECTION].insert_one({
        'public_id': TEMPLATE_ID, 'name': TEMPLATE_NAME, 'label': 'Audit', 'type': 'section', 'is_global': True,
        'predefined': False, 'fields': TEMPLATE_FIELDS})
    database[CmdbType.COLLECTION].insert_many([_type(SERVER, SERVER_FIELDS), _type(AUDITED, [
        {'type': 'text', 'name': 'host', 'label': 'Host'}], template=True)])
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': group_id, 'name': f'field-classes-{group_id}', 'label': 'G', 'rights': ['base.framework.*']}
        for group_id in (OPERATORS, AUDITORS)])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'field-classes-{user_id}', 'active': True, 'group_ids': [group_id],
         'registration_time': datetime.now(timezone.utc)} for user_id, group_id in ((OPERATOR, OPERATORS),
                                                                                    (AUDITOR, AUDITORS))])
    database[CmdbScopeRole.COLLECTION].insert_many([
        _role(OPERATOR_ROLE, ['view', 'create', 'edit'], True, []),
        _role(AUDITOR_ROLE, ['view', 'edit'], False, [COMPLIANCE]),
        _role(ADMIN_ROLE, ['view', 'create', 'edit', 'delete'], True, [COMPLIANCE])])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        {'public_id': index, 'group_id': group_id, 'role_id': role_id, 'scope': '*', 'description': ''}
        for index, (group_id, role_id) in enumerate(((OPERATORS, OPERATOR_ROLE), (AUDITORS, AUDITOR_ROLE),
                                                     (ADMIN_GROUP_ID, ADMIN_ROLE)), start=93971)])
    database[CmdbObject.COLLECTION].insert_one(
        {'public_id': OBJECT_ID, 'type_id': SERVER, 'active': True, 'author_id': 1, 'version': '1.0.0',
         'creation_time': datetime.now(timezone.utc), 'multi_data_sections': [],
         'fields': [{'name': 'host', 'value': 'a', 'type': 'text'}, {'name': 'iso', 'value': False, 'type': 'checkbox'},
                    {'name': 'iso_at', 'value': None, 'type': 'text'}]})

    yield database

    database[CmdbFieldClass.COLLECTION].delete_many({'public_id': CLASS_ID})
    database[CmdbSectionTemplate.COLLECTION].delete_many({'public_id': TEMPLATE_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SERVER, AUDITED]}})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [OPERATORS, AUDITORS]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [OPERATOR, AUDITOR]}})
    database[CmdbScopeRole.COLLECTION].delete_many({})
    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbObject.COLLECTION].delete_many({'type_id': {'$in': [SERVER, AUDITED]}})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': [OBJECT_ID, CREATED]}})
    database[CmdbAccessHistory.COLLECTION].delete_many({})


def _as(user_id: int, group_id: int) -> dict[str, Any]:
    """The request kwargs sending it as a user of the group"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'field-classes-{user_id}', active=True,
                             group_ids=[group_id])}


def _body(public_id: int, host: str = 'a', iso: Any = False, iso_at: Any = None) -> dict[str, Any]:
    """A whole-object write body"""
    return {'public_id': public_id, 'type_id': SERVER, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'fields': [{'name': 'host', 'value': host}, {'name': 'iso', 'value': iso},
                       {'name': 'iso_at', 'value': iso_at}]}


def _put(rest_api: Any, body: dict[str, Any], **kwargs: Any) -> Any:
    """PUT the server"""
    return rest_api.put(f'/objects/{OBJECT_ID}', json=body, **kwargs)


class TestAConditionalGrantAddsUpWithAFullOne:
    """The auditors hold the servers in full (the compliance class only) and, where iso is false, a role writing the
    regular fields - both count"""

    @pytest.fixture(autouse=True)
    def _conditional_regular_role(self, db: Any) -> None:
        """The conditional role and its assignment; the module fixture removes every role and assignment after"""
        db[CmdbScopeRole.COLLECTION].insert_one(_role(CONDITIONAL_ROLE, ['view', 'edit'], True, []))
        db[CmdbAccessAssignment.COLLECTION].insert_one({
            'public_id': CONDITIONAL_ASSIGNMENT, 'group_id': AUDITORS, 'role_id': CONDITIONAL_ROLE,
            'scope': [{'field': 'iso', 'op': 'equals', 'value': False}], 'description': ''})

    def test_where_the_condition_holds_the_auditor_writes_a_regular_field(self, rest_api) -> None:
        """host changes on a server whose iso is false - the full grant does not hide the conditional role"""
        response = _put(rest_api, _body(OBJECT_ID, host='b'), **_as(AUDITOR, AUDITORS))

        assert response.status_code == HTTPStatus.ACCEPTED

    def test_the_render_shows_the_field_writable(self, rest_api) -> None:
        """The form asks the same question as the write"""
        rendered = rest_api.get(f'/objects/{OBJECT_ID}', **_as(AUDITOR, AUDITORS)).get_json()

        assert rendered['type_information']['field_access']['host'] == 'write'


class TestAnUnchangedDateIsNoWrite:
    """A system date stamped as a datetime, sent back unchanged as ``{"$date": ...}``"""

    def test_the_object_saved_unchanged_passes(self, rest_api, db: Any) -> None:
        """The stored value comes back naive, the sent one arrives aware - the same instant, no field written"""
        db[CmdbObject.COLLECTION].update_one({'public_id': OBJECT_ID, 'fields.name': 'iso_at'},
                                             {'$set': {'fields.$.value': STAMPED_AT}})
        sent: dict[str, Any] = {'$date': int(STAMPED_AT.replace(tzinfo=timezone.utc).timestamp() * 1000)}

        response = _put(rest_api, _body(OBJECT_ID, iso_at=sent))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()

    def test_the_forms_date_text_is_the_stored_datetime(self, rest_api, db: Any) -> None:
        """The form sends YYYY-MM-DD: the write stores dates as datetimes, so the stamped midnight is unchanged"""
        midnight: datetime = datetime(2026, 11, 30)
        db[CmdbObject.COLLECTION].update_one({'public_id': OBJECT_ID, 'fields.name': 'iso_at'},
                                             {'$set': {'fields.$.value': midnight}})
        db[CmdbType.COLLECTION].update_one({'public_id': SERVER, 'fields.name': 'iso_at'},
                                           {'$set': {'fields.$.type': 'date'}})

        response = _put(rest_api, _body(OBJECT_ID, iso_at='2026-11-30'))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()

    def test_a_date_text_is_stored_as_a_datetime(self, rest_api, db: Any) -> None:
        """A create sending the form's text stores the datetime it names"""
        db[CmdbType.COLLECTION].update_one({'public_id': SERVER, 'fields.name': 'iso_at'},
                                           {'$set': {'fields.$.type': 'date', 'fields.$.protection': None}})

        response = rest_api.post('/objects/', json=_body(CREATED, iso=True, iso_at='2026-11-30'))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        stored = db[CmdbObject.COLLECTION].find_one({'public_id': CREATED})
        assert {field['name']: field['value'] for field in stored['fields']}['iso_at'] == datetime(2026, 11, 30)

    def test_another_instant_is_still_refused(self, rest_api, db: Any) -> None:
        """Nobody writes a system field"""
        db[CmdbObject.COLLECTION].update_one({'public_id': OBJECT_ID, 'fields.name': 'iso_at'},
                                             {'$set': {'fields.$.value': STAMPED_AT}})
        sent: dict[str, Any] = {'$date': int(STAMPED_AT.replace(tzinfo=timezone.utc).timestamp() * 1000) + 1000}

        assert _put(rest_api, _body(OBJECT_ID, iso_at=sent)).status_code == HTTPStatus.FORBIDDEN


class TestWritingFields:
    """Each writes only its fields"""

    def test_the_operator_writes_regular_fields_only(self, rest_api) -> None:
        """host passes, iso is the 403 naming it"""
        operator = _as(OPERATOR, OPERATORS)

        assert _put(rest_api, _body(OBJECT_ID, host='b'), **operator).status_code == HTTPStatus.ACCEPTED
        refused = _put(rest_api, _body(OBJECT_ID, host='b', iso=True), **operator)

        assert refused.status_code == HTTPStatus.FORBIDDEN
        assert 'iso' in refused.get_json()['message']

    def test_the_auditor_writes_the_compliance_class_only(self, rest_api) -> None:
        """iso passes, host is refused"""
        auditor = _as(AUDITOR, AUDITORS)

        assert _put(rest_api, _body(OBJECT_ID, iso=True), **auditor).status_code == HTTPStatus.ACCEPTED
        assert _put(rest_api, _body(OBJECT_ID, host='c', iso=True), **auditor).status_code == HTTPStatus.FORBIDDEN

    def test_nobody_writes_a_system_field(self, rest_api) -> None:
        """Not even the administrators"""
        assert _put(rest_api, _body(OBJECT_ID, iso_at='today')).status_code == HTTPStatus.FORBIDDEN

    def test_the_operator_creates_without_the_required_compliance_field_and_is_warned(self, rest_api, db) -> None:
        """Required only for whoever may write the class - the answer says so"""
        response = rest_api.post('/objects/', json=_body(CREATED, iso=None), **_as(OPERATOR, OPERATORS))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        warnings = json.loads(response.headers['X-Field-Warnings'])
        assert [warning['field'] for warning in warnings] == ['iso']
        assert db[CmdbObject.COLLECTION].count_documents({'public_id': CREATED}) == 1

    def test_a_default_of_a_class_the_operator_does_not_write_is_the_servers(self, rest_api, db) -> None:
        """iso defaults to true: filled after the check, as the server - the operator's create passes and stores it"""
        db[CmdbType.COLLECTION].update_one({'public_id': SERVER, 'fields.name': 'iso'},
                                           {'$set': {'fields.$.value': True}})

        response = rest_api.post('/objects/', json=_body(CREATED, iso=None), **_as(OPERATOR, OPERATORS))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        stored = db[CmdbObject.COLLECTION].find_one({'public_id': CREATED})
        assert {field['name']: field['value'] for field in stored['fields']}['iso'] is True

    def test_an_import_is_judged_like_the_rest_create(self, rest_api, db) -> None:
        """The operator imports a server without the required compliance field it may not write - as through POST
        /objects/ it is not held to it (before, every row failed as missing a required value); nothing defaulted"""
        db[CmdbUserGroup.COLLECTION].update_one({'public_id': OPERATORS}, {'$push': {'rights': 'base.import.object.*'}})
        config: dict[str, Any] = {'type_id': SERVER, 'mapping': [{'name': 'host', 'value': 0, 'type': 'field'}]}

        response = rest_api.post('/import/object/', content_type='multipart/form-data', data={
            'file': (BytesIO(b'host\nimported-host\n'), 'import.csv'), 'file_format': 'csv',
            'parser_config': json.dumps({}), 'importer_config': json.dumps(config)}, **_as(OPERATOR, OPERATORS))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert (response.get_json()['success_imports'], response.get_json()['failed_imports']) == (1, [])

    def test_the_administrator_is_held_to_the_required_field(self, rest_api) -> None:
        """They may write the class"""
        assert rest_api.post('/objects/', json=_body(CREATED, iso=None)).status_code == HTTPStatus.BAD_REQUEST


@pytest.mark.parametrize('user, expected', [
    ((OPERATOR, OPERATORS), {'host': 'write', 'iso': 'read', 'iso_at': 'system'}),
    ((AUDITOR, AUDITORS), {'host': 'read', 'iso': 'write', 'iso_at': 'system'}),
], ids=['operator', 'auditor'])
def test_the_render_answers_each_user_s_field_access(rest_api, user: tuple[int, int], expected: dict[str, str]) -> None:
    """Per field of the object"""
    response = rest_api.get(f'/objects/{OBJECT_ID}', **_as(*user))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert response.get_json()['type_information']['field_access'] == expected


class TestFieldProtection:
    """The list, the update, the pattern test"""

    def test_the_list_with_a_group_s_view(self, rest_api) -> None:
        """The server's own fields, what the operators may do with each"""
        response = rest_api.get(FIELD_PROTECTION, query_string={'type_id': SERVER, 'group_id': OPERATORS})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        rows = {row['name']: row for row in response.get_json()['results']}
        assert set(rows) == {'host', 'iso', 'iso_at'}
        assert (rows['iso']['protection'], rows['iso']['required'], rows['iso']['reach']) == (COMPLIANCE, True,
                                                                                            [SERVER])
        assert [rows[name]['group'][0]['access'] for name in ('host', 'iso', 'iso_at')] == ['write', 'read',
                                                                                            'system']

    def test_a_type_the_group_cannot_view_answers_none(self, rest_api) -> None:
        """No role names the audited Type: the operators see none of its fields - deny by default"""
        response = rest_api.get(FIELD_PROTECTION, query_string={'type_id': AUDITED, 'group_id': OPERATORS})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert {row['name']: [entry['access'] for entry in row['group']] for row in response.get_json()['results']} \
            == {'audit_note': ['none'], 'host': ['none']}

    def test_the_administrator_group_writes_on_every_type(self, rest_api) -> None:
        """Group 1 holds every access without an assignment naming the audited Type"""
        response = rest_api.get(FIELD_PROTECTION, query_string={'type_id': AUDITED, 'group_id': ADMIN_GROUP_ID})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert {entry['access'] for row in response.get_json()['results'] for entry in row['group']} == {'write'}

    def test_one_type_s_list_keeps_a_template_s_whole_reach(self, rest_api, db) -> None:
        """Listed for the audited Type, its template's field still reaches the server claiming the template too; the
        server's own fields are not listed"""
        db[CmdbType.COLLECTION].update_one({'public_id': SERVER}, {'$push': {'global_template_ids': TEMPLATE_NAME}})

        response = rest_api.get(FIELD_PROTECTION, query_string={'type_id': AUDITED})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert [(row['source'], row['name'], row['reach']) for row in response.get_json()['results']] == [
            ('template', 'audit_note', [SERVER, AUDITED]), ('type', 'host', [AUDITED])]

    def test_a_list_for_an_unknown_type_is_empty(self, rest_api) -> None:
        """Nothing read beyond the Type"""
        response = rest_api.get(FIELD_PROTECTION, query_string={'type_id': 99999})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert response.get_json()['results'] == []

    def test_the_update_answers_the_row_without_reading_the_list(self, rest_api,
                                                                 monkeypatch: pytest.MonkeyPatch) -> None:
        """The answer is the row the list shows afterwards"""
        def _no_list(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
            raise AssertionError('the update read the whole list')

        monkeypatch.setattr(field_protection_helper, 'field_protection_rows', _no_list)
        response = rest_api.put(FIELD_PROTECTION, json={'source': 'type', 'source_id': SERVER, 'name': 'host',
                                                        'audit_relevant': True, 'regex': '^[a-z]+$'})
        monkeypatch.undo()

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        listed = rest_api.get(FIELD_PROTECTION, query_string={'type_id': SERVER}).get_json()['results']
        assert response.get_json()['result'] == next(row for row in listed if row['name'] == 'host')

    def test_a_template_field_reaches_every_type_carrying_it(self, rest_api, db) -> None:
        """Set on the template, copied into the Type"""
        response = rest_api.put(FIELD_PROTECTION, json={'source': 'template', 'source_id': TEMPLATE_ID,
                                                        'name': 'audit_note', 'protection': COMPLIANCE,
                                                        'audit_relevant': True})

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        assert response.get_json()['result']['reach'] == [AUDITED]
        copy = next(field for field in db[CmdbType.COLLECTION].find_one({'public_id': AUDITED})['fields']
                    if field['name'] == 'audit_note')
        assert (copy['protection'], copy['audit_relevant']) == (COMPLIANCE, True)

    @pytest.mark.parametrize('body, status', [
        ({'source': 'type', 'source_id': SERVER, 'name': 'host', 'protection': 'gone'}, HTTPStatus.BAD_REQUEST),
        ({'source': 'type', 'source_id': SERVER, 'name': 'host', 'regex': '('}, HTTPStatus.BAD_REQUEST),
        ({'source': 'type', 'source_id': SERVER, 'name': 'gone'}, HTTPStatus.NOT_FOUND),
        ({'source': 'type', 'source_id': AUDITED, 'name': 'audit_note'}, HTTPStatus.BAD_REQUEST),
        ({'source': 'object', 'source_id': SERVER, 'name': 'host'}, HTTPStatus.BAD_REQUEST),
        ({'source': 'type', 'source_id': 99999, 'name': 'host'}, HTTPStatus.NOT_FOUND),
    ], ids=['unknown-class', 'bad-pattern', 'unknown-field', 'template-owned', 'unknown-source-kind', 'gone-source'])
    def test_the_update_refusals(self, rest_api, body: dict[str, Any], status: HTTPStatus) -> None:
        """Nothing written"""
        assert rest_api.put(FIELD_PROTECTION, json=body).status_code == status

    def test_the_update_needs_the_field_edit_right(self, rest_api) -> None:
        """The operators hold none"""
        assert rest_api.put(FIELD_PROTECTION, json={'source': 'type', 'source_id': SERVER, 'name': 'host',
                                                    'required': True},
                            **_as(OPERATOR, OPERATORS)).status_code == HTTPStatus.FORBIDDEN

    @pytest.mark.parametrize('name, protection', [('iso', None), ('host', COMPLIANCE)],
                             ids=['free-the-class-field', 'protect-a-regular-field'])
    def test_a_class_change_beyond_the_callers_own_writes_is_a_403(self, rest_api, db: Any, name: str,
                                                                   protection: str | None) -> None:
        """The auditors write compliance but no regular field - neither direction is theirs to move; nothing written"""
        _grant_field_edit(db, AUDITORS)
        before = _field(db, SERVER, name)

        response = rest_api.put(FIELD_PROTECTION, json={'source': 'type', 'source_id': SERVER, 'name': name,
                                                        'protection': protection}, **_as(AUDITOR, AUDITORS))

        assert response.status_code == HTTPStatus.FORBIDDEN, response.get_json()
        assert _field(db, SERVER, name) == before

    def test_a_field_a_concurrent_type_write_added_survives(self, rest_api, db: Any,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
        """Between the update's read and its write another request adds a field - only the changed field is written,
        the added one stays"""
        original = field_protection_helper._changed_field

        def _changed_while_another_writes(*args: Any) -> dict[str, Any]:
            db[CmdbType.COLLECTION].update_one({'public_id': SERVER}, {'$push': {'fields': {
                'type': 'text', 'name': 'added_meanwhile', 'label': 'Added'}}})
            return original(*args)

        monkeypatch.setattr(field_protection_helper, '_changed_field', _changed_while_another_writes)

        response = rest_api.put(FIELD_PROTECTION, json={'source': 'type', 'source_id': SERVER, 'name': 'host',
                                                        'audit_relevant': True})

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()
        names = [field['name'] for field in db[CmdbType.COLLECTION].find_one({'public_id': SERVER})['fields']]
        assert 'added_meanwhile' in names
        assert _field(db, SERVER, 'host')['audit_relevant'] is True

    def test_a_change_leaving_the_class_passes(self, rest_api, db: Any) -> None:
        """Who writes the field is unchanged, and the auditors write the compliance field they flag"""
        _grant_field_edit(db, AUDITORS)

        response = rest_api.put(FIELD_PROTECTION, json={'source': 'type', 'source_id': SERVER, 'name': 'iso',
                                                        'audit_relevant': True}, **_as(AUDITOR, AUDITORS))

        assert response.status_code == HTTPStatus.ACCEPTED, response.get_json()

    @pytest.mark.parametrize('change', [{'required': True}, {'regex': '^[a-z]+$'}, {'audit_relevant': True}],
                             ids=['required', 'pattern', 'audit-flag'])
    def test_a_change_to_a_field_the_caller_does_not_write_is_a_403(self, rest_api, db: Any,
                                                                    change: dict[str, Any]) -> None:
        """The auditors write no regular field - the host's validation binds its writers, not theirs to set"""
        _grant_field_edit(db, AUDITORS)
        before = _field(db, SERVER, 'host')

        response = rest_api.put(FIELD_PROTECTION, json={'source': 'type', 'source_id': SERVER, 'name': 'host',
                                                        **change}, **_as(AUDITOR, AUDITORS))

        assert response.status_code == HTTPStatus.FORBIDDEN, response.get_json()
        assert _field(db, SERVER, 'host') == before

    def test_the_pattern_test(self, rest_api) -> None:
        """Anchored like an object write"""
        response = rest_api.post(f'{FIELD_PROTECTION}/regex_test', json={'regex': '[a-z]+', 'samples': ['abc', 'a1']})

        assert response.status_code == HTTPStatus.OK, response.get_json()
        assert [row['verdict'] for row in response.get_json()['result']] == ['match', 'mismatch']


def test_a_type_write_may_not_change_a_class(rest_api) -> None:
    """Sent as stored passes; changed is a 400 pointing to Field Protection"""
    stored = rest_api.get(f'/types/{SERVER}').get_json()['result']
    changed = json.loads(json.dumps(stored))
    next(field for field in changed['fields'] if field['name'] == 'iso')['protection'] = 'other'

    refused = rest_api.put(f'/types/{SERVER}', json=changed)

    assert refused.status_code == HTTPStatus.BAD_REQUEST, refused.get_json()
    assert 'Field Protection' in refused.get_json()['message']


class TestTheConfirmedDelete:
    """A class carried by fields: listed by its usage, refused unconfirmed, cascading once confirmed"""

    def test_the_usage_lists_the_field_and_an_unconfirmed_delete_changes_nothing(self, rest_api, db) -> None:
        """No confirmation, or another text: 400, the class and the field as they were"""
        usage = rest_api.get(f'/access/field_classes/{CLASS_ID}/usage').get_json()['result']

        assert {'source': 'type', 'source_id': SERVER, 'name': 'iso'} in usage['fields']

        for query in ({}, {CONFIRM_PARAM: 'Compliance'}):
            assert rest_api.delete(f'/access/field_classes/{CLASS_ID}',
                                   query_string=query).status_code == HTTPStatus.BAD_REQUEST

        assert db[CmdbFieldClass.COLLECTION].count_documents({'public_id': CLASS_ID}) == 1
        assert _field(db, SERVER, 'iso')['protection'] == COMPLIANCE

    def test_the_only_field_choice_of_a_writing_role_is_refused(self, rest_api, db) -> None:
        """The auditors edit through the class alone: 400 naming their role, the class, roles and fields kept"""
        response = rest_api.delete(f'/access/field_classes/{CLASS_ID}', query_string={CONFIRM_PARAM: COMPLIANCE})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == AccessRuleMessage.FIELD_CLASS_LAST_FIELD_CHOICE.value.format(
            name=COMPLIANCE, ids=[AUDITOR_ROLE])
        assert db[CmdbFieldClass.COLLECTION].count_documents({'public_id': CLASS_ID}) == 1
        assert db[CmdbScopeRole.COLLECTION].find_one({'public_id': AUDITOR_ROLE})['field_classes'] == [COMPLIANCE]
        assert _field(db, SERVER, 'iso')['protection'] == COMPLIANCE

    def test_the_fields_become_regular_and_the_roles_lose_the_class(self, rest_api, db) -> None:
        """The Type's field, the template's field and its copy; both roles; one history entry per change"""
        _give_the_auditors_regular_fields(db)
        rest_api.put(FIELD_PROTECTION, json={'source': 'template', 'source_id': TEMPLATE_ID, 'name': 'audit_note',
                                             'protection': COMPLIANCE})

        response = rest_api.delete(f'/access/field_classes/{CLASS_ID}', query_string={CONFIRM_PARAM: COMPLIANCE})
        answer: dict[str, Any] = response.get_json()

        assert response.status_code == HTTPStatus.ACCEPTED, answer
        assert answer['changed_role_ids'] == [AUDITOR_ROLE, ADMIN_ROLE]
        assert sorted((row['source'], row['source_id'], row['name']) for row in answer['changed_fields']) == [
            ('template', TEMPLATE_ID, 'audit_note'), ('type', SERVER, 'iso')]
        assert 'protection' not in _field(db, SERVER, 'iso')
        assert 'protection' not in _field(db, AUDITED, 'audit_note')
        assert 'protection' not in next(field for field in db[CmdbSectionTemplate.COLLECTION].find_one(
            {'public_id': TEMPLATE_ID})['fields'] if field['name'] == 'audit_note')
        assert [role['field_classes'] for role in db[CmdbScopeRole.COLLECTION].find(
            {'public_id': {'$in': [AUDITOR_ROLE, ADMIN_ROLE]}}, sort=[('public_id', 1)])] == [[], []]
        assert sorted((entry['kind'], entry['source']) for entry in db[CmdbAccessHistory.COLLECTION].find(
            {'source': 'field_class_delete'})) == [('field_protection', 'field_class_delete')] * 2 + [
            ('scope_role', 'field_class_delete')] * 2

    def test_the_operator_now_writes_the_former_compliance_field(self, rest_api, db) -> None:
        """A regular field: the operators write regular fields"""
        operator = _as(OPERATOR, OPERATORS)
        _give_the_auditors_regular_fields(db)
        rest_api.delete(f'/access/field_classes/{CLASS_ID}', query_string={CONFIRM_PARAM: COMPLIANCE})

        assert _put(rest_api, _body(OBJECT_ID, iso=True), **operator).status_code == HTTPStatus.ACCEPTED


class TestACreateWithFields:
    """A new class given to regular fields in its create - only the class, all or nothing"""

    @pytest.fixture(autouse=True)
    def _drop_the_new_class(self, db: Any) -> Iterator[None]:
        """The new class removed after, whatever the test left"""
        yield
        db[CmdbFieldClass.COLLECTION].delete_many({'name': NEW_CLASS})

    def _create(self, rest_api: Any, fields: list[dict[str, Any]], **kwargs: Any) -> Any:
        """POST the new class with the picked fields"""
        return rest_api.post(FIELD_CLASSES, json={'name': NEW_CLASS, 'description': '', 'comment': 'picked',
                                                  'fields': fields}, **kwargs)

    def test_the_picked_fields_get_only_the_class(self, rest_api, db: Any) -> None:
        """A Type field and a global template field (its copy too): the class set, the rest as stored; answered"""
        db[CmdbType.COLLECTION].update_one({'public_id': SERVER, 'fields.name': 'host'}, {'$set': {
            'fields.$.required': True, 'fields.$.regex': '^[a-z]+$', 'fields.$.audit_relevant': True}})
        host_before = _field(db, SERVER, 'host')

        response = self._create(rest_api, [_picked('type', SERVER, 'host'),
                                           _picked('template', TEMPLATE_ID, 'audit_note')])

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        assert response.get_json()['changed_fields'] == [_picked('type', SERVER, 'host'),
                                                         _picked('template', TEMPLATE_ID, 'audit_note')]
        assert response.get_json()['raw']['name'] == NEW_CLASS
        assert _field(db, SERVER, 'host') == {**host_before, 'protection': NEW_CLASS}
        assert _field(db, AUDITED, 'audit_note')['protection'] == NEW_CLASS
        template = db[CmdbSectionTemplate.COLLECTION].find_one({'public_id': TEMPLATE_ID})
        assert template['fields'][0]['protection'] == NEW_CLASS
        assert 'fields' not in db[CmdbFieldClass.COLLECTION].find_one({'name': NEW_CLASS})

    def test_the_field_protection_list_shows_the_class(self, rest_api) -> None:
        """Configured there afterwards"""
        self._create(rest_api, [_picked('type', SERVER, 'host')])
        listed = rest_api.get(FIELD_PROTECTION, query_string={'type_id': SERVER}).get_json()['results']

        assert next(row for row in listed if row['name'] == 'host')['protection'] == NEW_CLASS

    def test_the_history_has_the_class_and_one_entry_per_field(self, rest_api, db: Any) -> None:
        """The field entries' source names the create; the comment is the create's"""
        self._create(rest_api, [_picked('type', SERVER, 'host'), _picked('template', TEMPLATE_ID, 'audit_note')])
        entries = list(db[CmdbAccessHistory.COLLECTION].find({'kind': 'field_protection'}))

        assert sorted(entry['document_id'] for entry in entries) == [f'template:{TEMPLATE_ID}:audit_note',
                                                                    f'type:{SERVER}:host']
        assert {(entry['source'], entry['comment']) for entry in entries} == {('field_class_create', 'picked')}
        assert db[CmdbAccessHistory.COLLECTION].count_documents({'kind': 'field_class', 'action': 'create'}) == 1

    def test_no_fields_is_the_plain_create(self, rest_api) -> None:
        """Answered with an empty list"""
        response = rest_api.post(FIELD_CLASSES, json={'name': NEW_CLASS, 'description': ''})

        assert response.status_code == HTTPStatus.CREATED, response.get_json()
        assert response.get_json()['changed_fields'] == []

    def test_every_problem_is_one_400_and_nothing_is_stored(self, rest_api, db: Any) -> None:
        """Classed, unknown, template-owned and picked twice - all named; neither the class nor a field written"""
        host_before = _field(db, SERVER, 'host')
        response = self._create(rest_api, [
            _picked('type', SERVER, 'host'), _picked('type', SERVER, 'iso'), _picked('type', SERVER, 'gone'),
            _picked('type', AUDITED, 'audit_note'), _picked('type', 99999, 'host'), _picked('type', SERVER, 'host')])

        assert response.status_code == HTTPStatus.BAD_REQUEST, response.get_json()
        message: str = response.get_json()['message']
        for named in (f"'iso' of type {SERVER}", "'gone'", 'audit_note', '99999', 'more than once'):
            assert named in message
        assert db[CmdbFieldClass.COLLECTION].count_documents({'name': NEW_CLASS}) == 0
        assert _field(db, SERVER, 'host') == host_before

    @pytest.mark.parametrize('fields', [[{'source': 'object', 'source_id': SERVER, 'name': 'host'}],
                                        [{'source': 'type', 'source_id': 0, 'name': 'host'}],
                                        [{'source': 'type', 'source_id': SERVER, 'name': ''}],
                                        [{'source': 'type', 'source_id': SERVER}]],
                             ids=['unknown-kind', 'id-zero', 'blank-name', 'no-name'])
    def test_a_malformed_pick_fails_the_schema(self, rest_api, db: Any, fields: list[dict[str, Any]]) -> None:
        """400 before anything is read"""
        assert self._create(rest_api, fields).status_code == HTTPStatus.BAD_REQUEST
        assert db[CmdbFieldClass.COLLECTION].count_documents({'name': NEW_CLASS}) == 0

    def test_picking_fields_needs_the_field_edit_right(self, rest_api, db: Any) -> None:
        """The operators may create classes but not change field protections - without fields they still may"""
        db[CmdbUserGroup.COLLECTION].update_one({'public_id': OPERATORS},
                                                {'$push': {'rights': 'base.access.fieldclass.edit'}})

        refused = self._create(rest_api, [_picked('type', SERVER, 'host')], **_as(OPERATOR, OPERATORS))

        assert refused.status_code == HTTPStatus.FORBIDDEN, refused.get_json()
        assert db[CmdbFieldClass.COLLECTION].count_documents({'name': NEW_CLASS}) == 0
        assert self._create(rest_api, [], **_as(OPERATOR, OPERATORS)).status_code == HTTPStatus.CREATED

    def test_a_non_administrator_picks_only_fields_they_write(self, rest_api, db: Any) -> None:
        """The auditors write no regular field: 403, nothing stored; the operators write host: 201"""
        for group_id in (OPERATORS, AUDITORS):
            db[CmdbUserGroup.COLLECTION].update_one({'public_id': group_id}, {'$push': {'rights': {
                '$each': ['base.access.fieldclass.edit', 'base.access.field.edit']}}})

        refused = self._create(rest_api, [_picked('type', SERVER, 'host')], **_as(AUDITOR, AUDITORS))

        assert refused.status_code == HTTPStatus.FORBIDDEN, refused.get_json()
        assert 'host' in refused.get_json()['message']
        assert db[CmdbFieldClass.COLLECTION].count_documents({'name': NEW_CLASS}) == 0
        assert 'protection' not in _field(db, SERVER, 'host')

        allowed = self._create(rest_api, [_picked('type', SERVER, 'host')], **_as(OPERATOR, OPERATORS))

        assert allowed.status_code == HTTPStatus.CREATED, allowed.get_json()
        assert _field(db, SERVER, 'host')['protection'] == NEW_CLASS

    def test_a_failing_field_write_undoes_the_class_and_the_fields(self, rest_api, db: Any,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
        """The template's copies fail after the Type field and the template were written: all undone, a 500"""
        def _copies_fail(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError('copy write failed')

        monkeypatch.setattr(field_class_fields_helper, 'write_template_copies_with', _copies_fail)

        response = self._create(rest_api, [_picked('type', SERVER, 'host'),
                                           _picked('template', TEMPLATE_ID, 'audit_note')])

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert db[CmdbFieldClass.COLLECTION].count_documents({'name': NEW_CLASS}) == 0
        assert 'protection' not in _field(db, SERVER, 'host')
        assert 'protection' not in db[CmdbSectionTemplate.COLLECTION].find_one({'public_id': TEMPLATE_ID})['fields'][0]
        assert db[CmdbAccessHistory.COLLECTION].count_documents({}) == 0


def _picked(source: str, source_id: int, name: str) -> dict[str, Any]:
    """A field picked for the new class, as Field Protection names it"""
    return {'source': source, 'source_id': source_id, 'name': name}


def _give_the_auditors_regular_fields(db: Any) -> None:
    """The auditors' role writes the regular fields too - the class is no longer its only field choice"""
    db[CmdbScopeRole.COLLECTION].update_one({'public_id': AUDITOR_ROLE}, {'$set': {'write_regular_fields': True}})


def _grant_field_edit(db: Any, group_id: int) -> None:
    """The group may change field protections too; the module fixture removes the group after"""
    db[CmdbUserGroup.COLLECTION].update_one({'public_id': group_id}, {'$push': {'rights': 'base.access.field.edit'}})


def _field(db: Any, type_id: int, name: str) -> dict[str, Any]:
    """A stored field of a Type"""
    return next(field for field in db[CmdbType.COLLECTION].find_one({'public_id': type_id})['fields']
                if field['name'] == name)
