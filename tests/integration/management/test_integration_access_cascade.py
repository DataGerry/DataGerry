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
Integration tests: the pieces of the cascading access deletes against the test MongoDB

The class pull changes exactly the listed roles still granting the class and keeps their other classes; a role's
delete effect names its assignments and the Types their removal locks or opens; taking a class off the fields changes
a Type's field, a global template's field and its copy on a Type in one go, writes an entry per field, and the
ledger puts every one back
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.write_ledger import WriteLedger
from cmdb.manager import ScopeRolesManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbAccessHistory, CmdbScopeRole
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.section_template_model.cmdb_section_template import CmdbSectionTemplate
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.access_routes.access_change_guard import (
    AssignmentRemovalEffect,
    role_delete_effect,
)
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import (
    fields_carrying_class,
    strip_field_class,
)
# -------------------------------------------------------------------------------------------------------------------- #

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID, COPY_TYPE_ID = 96701, 96702
TEMPLATE_ID: int = 96703
VIEW_ROLE, EDIT_ROLE, OTHER_ROLE = 96704, 96705, 96706
VIEWERS, EDITORS = 96707, 96708
TEMPLATE_NAME: str = 'dg-cascade-96703'
CLASS_NAME: str = 'audit'
OTHER_CLASS: str = 'finance'
CALLER: CmdbUser = CmdbUser(public_id=1, user_name='admin', active=True, group_ids=[ADMIN_GROUP_ID])
TEMPLATE_FIELD: dict[str, Any] = {'type': 'text', 'name': 'note', 'label': 'Note', 'protection': CLASS_NAME}


def _type(type_id: int, fields: list[dict[str, Any]], template: bool) -> dict[str, Any]:
    """A Type - carrying the template's field when it uses it"""
    return {'public_id': type_id, 'name': f'cascade-{type_id}', 'label': 'T', 'author_id': 1, 'active': True,
            'version': '1.0.0', 'creation_time': datetime.now(timezone.utc),
            'global_template_ids': [TEMPLATE_NAME] if template else [],
            'fields': [*fields, *([dict(TEMPLATE_FIELD)] if template else [])],
            'render_meta': {'icon': '', 'externals': [], 'summary': {'fields': []}, 'sections': [
                {'type': 'section', 'name': 'main', 'label': 'M', 'fields': [field['name'] for field in fields]},
                *([{'type': 'section', 'name': TEMPLATE_NAME, 'label': 'N', 'fields': ['note']}] if template else [])]},
            'acl': {'activated': False, 'groups': {'includes': {}}}}


def _role(public_id: int, operations: list[str], classes: list[str]) -> dict[str, Any]:
    """A stored scope role on the first Type"""
    return {'public_id': public_id, 'name': f'cascade-{public_id}', 'description': '', 'types': [TYPE_ID],
            'operations': operations, 'write_regular_fields': True, 'field_classes': classes}


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The Types, the template, the roles and two assignments; removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    database[CmdbSectionTemplate.COLLECTION].insert_one({
        'public_id': TEMPLATE_ID, 'name': TEMPLATE_NAME, 'label': 'N', 'type': 'section', 'is_global': True,
        'predefined': False, 'fields': [dict(TEMPLATE_FIELD)]})
    database[CmdbType.COLLECTION].insert_many([
        _type(TYPE_ID, [{'type': 'text', 'name': 'iso', 'label': 'ISO', 'protection': CLASS_NAME},
                        {'type': 'text', 'name': 'cost', 'label': 'Cost', 'protection': OTHER_CLASS}], False),
        _type(COPY_TYPE_ID, [{'type': 'text', 'name': 'host', 'label': 'Host'}], True)])
    database[CmdbScopeRole.COLLECTION].insert_many([
        _role(VIEW_ROLE, ['view'], [CLASS_NAME, OTHER_CLASS]), _role(EDIT_ROLE, ['edit'], [CLASS_NAME]),
        _role(OTHER_ROLE, ['view'], [CLASS_NAME])])
    database[CmdbAccessAssignment.COLLECTION].insert_many([
        {'public_id': 96711, 'group_id': VIEWERS, 'role_id': VIEW_ROLE, 'scope': '*', 'description': ''},
        {'public_id': 96712, 'group_id': EDITORS, 'role_id': EDIT_ROLE, 'scope': '*', 'description': ''}])

    yield database

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [VIEW_ROLE, EDIT_ROLE, OTHER_ROLE]}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [TYPE_ID, COPY_TYPE_ID]}})
    database[CmdbSectionTemplate.COLLECTION].delete_many({'public_id': TEMPLATE_ID})
    database[CmdbAccessHistory.COLLECTION].delete_many({})


def _classes(db: Any) -> dict[int, list[str]]:
    """Each role's classes"""
    return {role['public_id']: role['field_classes'] for role in db[CmdbScopeRole.COLLECTION].find(
        {'public_id': {'$in': [VIEW_ROLE, EDIT_ROLE, OTHER_ROLE]}})}


def _protections(db: Any) -> dict[tuple[str, int, str], Any]:
    """The class of every field the test cares about"""
    found: dict[tuple[str, int, str], Any] = {}

    for collection, source, ids in ((CmdbType.COLLECTION, 'type', [TYPE_ID, COPY_TYPE_ID]),
                                    (CmdbSectionTemplate.COLLECTION, 'template', [TEMPLATE_ID])):
        for document in db[collection].find({'public_id': {'$in': ids}}):
            for field in document['fields']:
                found[(source, document['public_id'], field['name'])] = field.get('protection')

    return found


def test_the_pull_changes_exactly_the_listed_roles(database_manager: MongoDatabaseManager, db: Any) -> None:
    """The other role keeps the class; the view role keeps its other class"""
    changed: int = ScopeRolesManager(database_manager).pull_class_from_roles(CLASS_NAME, [VIEW_ROLE, EDIT_ROLE])

    assert changed == 2
    assert _classes(db) == {VIEW_ROLE: [OTHER_CLASS], EDIT_ROLE: [], OTHER_ROLE: [CLASS_NAME]}
    assert ScopeRolesManager(database_manager).pull_class_from_roles(CLASS_NAME, [VIEW_ROLE]) == 0


def test_a_role_delete_effect_names_its_assignments_and_the_type_locked(db: Any) -> None:
    """The view role's only assignment goes - the edit assignment keeps the Type restricted, so it locks"""
    assert role_delete_effect(CALLER, VIEW_ROLE) == AssignmentRemovalEffect([96711], [TYPE_ID], [])
    assert role_delete_effect(CALLER, EDIT_ROLE) == AssignmentRemovalEffect([96712], [], [])
    assert role_delete_effect(CALLER, OTHER_ROLE) == AssignmentRemovalEffect([], [], [])
    assert db[CmdbAccessAssignment.COLLECTION].count_documents({}) == 2


class TestStripFieldClass:
    """The fields carrying the class become regular - and come back with the ledger"""

    def test_the_type_field_the_template_field_and_its_copy(self, db: Any) -> None:
        """The other class stays; one entry per defined field"""
        rows: list[dict[str, Any]] = fields_carrying_class(CALLER, CLASS_NAME)

        strip_field_class(CALLER, WriteLedger(), CLASS_NAME, rows, 'gone')

        assert _protections(db) == {('type', TYPE_ID, 'iso'): None, ('type', TYPE_ID, 'cost'): OTHER_CLASS,
                                    ('type', COPY_TYPE_ID, 'host'): None, ('type', COPY_TYPE_ID, 'note'): None,
                                    ('template', TEMPLATE_ID, 'note'): None}
        entries: list[dict[str, Any]] = list(db[CmdbAccessHistory.COLLECTION].find())
        assert sorted(entry['document_id'] for entry in entries) == [f'template:{TEMPLATE_ID}:note',
                                                                     f'type:{TYPE_ID}:iso']
        assert {(entry['kind'], entry['source'], entry['comment']) for entry in entries} == {
            ('field_protection', 'field_class_delete', 'gone')}

    def test_the_ledger_puts_every_field_and_entry_back(self, db: Any) -> None:
        """Undone: as before, no entry left"""
        before: dict[tuple[str, int, str], Any] = _protections(db)
        ledger: WriteLedger = WriteLedger()

        strip_field_class(CALLER, ledger, CLASS_NAME, fields_carrying_class(CALLER, CLASS_NAME), None)

        assert not ledger.undo()
        assert _protections(db) == before
        assert db[CmdbAccessHistory.COLLECTION].count_documents({}) == 0
