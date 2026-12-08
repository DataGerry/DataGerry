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
Integration of the change-log snapshot masking with stored access rules and objects, against MongoDB

The reader holds the referenced Type through a conditional assignment ("author is me") and the person Type in full.
A raw snapshot references the reader's object, someone else's and one deleted since; a reference section points at
someone else's; the person selector holds a person and a group of a Type the reader may not view. The masking judges
each on the stored data: only the reader's object stays, the gone one is hidden like an unmatched one
"""
import json
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest
from pymongo.database import Database

from cmdb.database import MongoDatabaseManager
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_snapshot_helper import mask_log_snapshots
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole, ScopeOperation
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType

from tests.utils.access_caller import AccessCaller, remove_access_caller, seed_access_caller
from tests.utils.ipam_doc_builders import make_object_doc, make_type_doc
from tests.utils.person_objects import TEST_PERSON_TYPE_ID, purge_person_objects, seed_person_objects
from tests.utils.type_access_seed import SeededAccess, remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

# The access engine and the person read go through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

REFERENCED_TYPE_ID: int = 98721
ROLE_ID: int = 98731
ASSIGNMENT_ID: int = 98741
MINE_ID: int = 98751
THEIRS_ID: int = 98752
GONE_ID: int = 98753
PERSON_ID: int = 98761
GROUP_ID: int = 98762
OWNER: str = 'owner'
AUTHOR_IS_ME: list[dict[str, Any]] = [{'field': 'author_id', 'op': 'equals', 'value': {'user': 'me'}}]


@pytest.fixture(name='caller')
def fixture_caller(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[AccessCaller]:
    """The referenced Type and two of its objects, the person and the group, the reader's two assignments"""
    database: Database = database_manager.connector.client[database_name]
    caller: AccessCaller = seed_access_caller(database)
    database[CmdbType.COLLECTION].insert_one(make_type_doc(REFERENCED_TYPE_ID, f'log-mask-ref-{REFERENCED_TYPE_ID}'))
    database[CmdbObject.COLLECTION].insert_many([
        {**make_object_doc(MINE_ID, REFERENCED_TYPE_ID, []), 'author_id': caller.user.public_id},
        make_object_doc(THEIRS_ID, REFERENCED_TYPE_ID, []),
    ])
    seed_person_objects(database_manager, database_name, persons={PERSON_ID: 'Ada'}, groups={GROUP_ID: 'Hidden'})
    database[CmdbScopeRole.COLLECTION].insert_one({
        'public_id': ROLE_ID, 'name': f'log-mask-{ROLE_ID}', 'description': '', 'types': [REFERENCED_TYPE_ID],
        'operations': ['view'], 'write_regular_fields': False, 'field_classes': []})
    database[CmdbAccessAssignment.COLLECTION].insert_one({
        'public_id': ASSIGNMENT_ID, 'group_id': caller.group_id, 'role_id': ROLE_ID, 'scope': AUTHOR_IS_ME,
        'description': ''})
    persons: SeededAccess = seed_type_access(database, caller.group_id, [TEST_PERSON_TYPE_ID], [ScopeOperation.VIEW])

    yield caller

    remove_type_access(database, persons)
    database[CmdbAccessAssignment.COLLECTION].delete_many({'public_id': ASSIGNMENT_ID})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': ROLE_ID})
    purge_person_objects(database_manager, database_name, [PERSON_ID, GROUP_ID])
    database[CmdbObject.COLLECTION].delete_many({'type_id': REFERENCED_TYPE_ID})
    database[CmdbType.COLLECTION].delete_many({'public_id': REFERENCED_TYPE_ID})
    remove_access_caller(database)


def _reference(object_id: int) -> dict[str, Any]:
    """A stored reference payload to an object of the referenced Type"""
    return {'object_id': object_id, 'type_id': REFERENCED_TYPE_ID, 'type_label': 'R', 'line': '',
            'summaries': [{'name': 'dg-name', 'type': 'text', 'value': f'name-{object_id}'}]}


def _log() -> dict[str, Any]:
    """A serialised log whose raw snapshot shows all of them"""
    snapshot = RenderResult()
    snapshot.object_information = {'object_id': 1}
    snapshot.type_information = {'type_label': 'Logged'}
    snapshot.fields = [
        {'name': OWNER, 'type': 'person', 'multiple': True, 'value': [PERSON_ID, GROUP_ID]},
        *[{'name': f'ref-{object_id}', 'type': 'ref', 'value': object_id, 'reference': _reference(object_id)}
          for object_id in (MINE_ID, THEIRS_ID, GONE_ID)],
        {'name': 'hw-field', 'type': 'ref-section-field', 'value': THEIRS_ID, 'references': {
            'type_id': REFERENCED_TYPE_ID, 'fields': [{'name': 'dg-name', 'type': 'text', 'value': 'theirs'}]}},
    ]
    snapshot.current_render_time = datetime.now(timezone.utc).isoformat()

    return {'public_id': 1, 'render_state': json.dumps({**snapshot.to_json(), 'persons_raw': True}).encode('UTF-8')}


def test_each_shown_object_is_judged_on_the_stored_data(caller: AccessCaller) -> None:
    """The reader's own object stays; someone else's and the gone one are emptied; the section holds no value"""
    logs: list[dict[str, Any]] = [_log()]

    mask_log_snapshots(logs, caller.user)

    answered: dict[str, Any] = json.loads(logs[0]['render_state'])
    fields: dict[str, dict[str, Any]] = {entry['name']: entry for entry in answered['fields']}
    assert [fields[f'ref-{object_id}']['reference']['object_id'] for object_id in (MINE_ID, THEIRS_ID, GONE_ID)] == [
        MINE_ID, 0, 0]
    assert fields['hw-field']['references']['fields'][0]['value'] is None


def test_only_the_persons_the_reader_may_view_are_labelled(caller: AccessCaller) -> None:
    """The person of the viewed Type, not the group"""
    logs: list[dict[str, Any]] = [_log()]

    mask_log_snapshots(logs, caller.user)

    owner: dict[str, Any] = json.loads(logs[0]['render_state'])['fields'][0]
    assert (owner['value'], [entry['label'] for entry in owner['persons']]) == ([PERSON_ID], ['Ada'])
