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
Integration tests: the synthesised ``acl`` blocks kept per request against the stored access rules

Many groups with conditional and unconditional assignments on two Types: within one request, the kept blocks equal
what the plain synthesis over the stored rules answers, the rules are read once however often and for however many
Types the blocks are asked, and an access write's ``forget_grants`` reads them again
"""
from collections.abc import Iterator
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine import forget_grants, load_synthesised_acls, synthesised_acls
from cmdb.manager import AccessAssignmentsManager
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.user_model import CmdbUser

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

FIRST_TYPE_ID, SECOND_TYPE_ID, FREE_TYPE_ID = 97591, 97592, 97593
VIEW_ROLE_ID, EDIT_ROLE_ID = 97594, 97595
FIRST_GROUP_ID: int = 97600
GROUP_COUNT: int = 20
FIRST_ASSIGNMENT_ID: int = 97620
TYPE_IDS: list[int] = [FIRST_TYPE_ID, SECOND_TYPE_ID, FREE_TYPE_ID]
CALLER: CmdbUser = CmdbUser(public_id=1, user_name='admin', active=True, group_ids=[1])


def _role(public_id: int, types: list[int], operations: list[str]) -> dict[str, Any]:
    """A stored scope role"""
    return {'public_id': public_id, 'name': f'memo-{public_id}', 'description': '', 'types': types,
            'operations': operations, 'write_regular_fields': True, 'field_classes': []}


@pytest.fixture(name='rules', autouse=True)
def fixture_rules(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[tuple[list, list]]:
    """Two roles; every group views both Types, every second one edits the first under a condition"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    roles: list[dict[str, Any]] = [_role(VIEW_ROLE_ID, [FIRST_TYPE_ID, SECOND_TYPE_ID], ['view']),
                                   _role(EDIT_ROLE_ID, [FIRST_TYPE_ID], ['edit'])]
    assignments: list[dict[str, Any]] = []

    for offset in range(GROUP_COUNT):
        group_id: int = FIRST_GROUP_ID + offset
        assignments.append({'public_id': FIRST_ASSIGNMENT_ID + 2 * offset, 'group_id': group_id,
                            'role_id': VIEW_ROLE_ID, 'scope': '*', 'description': ''})

        if offset % 2:
            assignments.append({'public_id': FIRST_ASSIGNMENT_ID + 2 * offset + 1, 'group_id': group_id,
                                'role_id': EDIT_ROLE_ID, 'description': '',
                                'scope': [{'field': 'host', 'op': 'starts_with', 'value': 'srv'}]})

    database[CmdbScopeRole.COLLECTION].insert_many(roles)
    database[CmdbAccessAssignment.COLLECTION].insert_many(assignments)

    yield assignments, roles

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [VIEW_ROLE_ID, EDIT_ROLE_ID]}})


@pytest.fixture(name='reads')
def fixture_reads(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Counts the reads of every stored assignment"""
    counted: list[int] = []
    original = AccessAssignmentsManager.all_assignments

    def _counting(manager: AccessAssignmentsManager) -> list[dict[str, Any]]:
        counted.append(1)
        return original(manager)

    monkeypatch.setattr(AccessAssignmentsManager, 'all_assignments', _counting)

    return counted


def test_the_kept_blocks_are_the_synthesis(rules: tuple[list, list], rest_api: Any) -> None:
    """What a render answers per object is what the plain synthesis over the stored rules answers"""
    assignments, roles = rules

    with rest_api.application.test_request_context('/'):
        kept = load_synthesised_acls(CALLER, TYPE_IDS)

    assert kept == synthesised_acls(TYPE_IDS, assignments, roles)
    assert len(kept[FIRST_TYPE_ID]['groups']['includes']) == GROUP_COUNT


def test_one_read_per_request_however_often_asked(rest_api: Any, reads: list[int]) -> None:
    """A page of objects of two Types: one read; another request reads again"""
    with rest_api.application.test_request_context('/'):
        for _ in range(GROUP_COUNT):
            load_synthesised_acls(CALLER, [FIRST_TYPE_ID])

        load_synthesised_acls(CALLER, [SECOND_TYPE_ID, FIRST_TYPE_ID])

    with rest_api.application.test_request_context('/'):
        load_synthesised_acls(CALLER, [FIRST_TYPE_ID])

    assert len(reads) == 2


def test_an_access_write_reads_the_rules_again(rest_api: Any, reads: list[int]) -> None:
    """forget_grants drops the kept blocks with the rules"""
    with rest_api.application.test_request_context('/'):
        load_synthesised_acls(CALLER, [FIRST_TYPE_ID])
        forget_grants()
        load_synthesised_acls(CALLER, [FIRST_TYPE_ID])

    assert len(reads) == 2
