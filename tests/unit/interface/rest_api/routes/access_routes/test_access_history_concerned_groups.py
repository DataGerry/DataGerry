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
Unit tests for the concerned groups of the access history (``access_history_helper.concerned_groups_each``)

A cascade judges its documents together: one assignments read for every role (and every class's roles), the Types
and every group's grants once for every rule; an assignment needs no read. Each change still gets its own groups, in
the order given, and a single change answers as the batch of one
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.interface.rest_api.routes.access_routes import access_history_helper
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import (
    ChangeContext,
    concerned_groups,
    concerned_groups_each,
    field_concerned_groups,
    field_concerned_groups_each,
)
from cmdb.models.access_model import HistoryKind
# -------------------------------------------------------------------------------------------------------------------- #

FIRST_ROLE, SECOND_ROLE, LONE_ROLE = 31, 32, 33
GROUP_A, GROUP_B, GROUP_C = 21, 22, 23
CLASS_ONE, CLASS_TWO = 'pii', 'finance'
ASSIGNMENTS: list[dict[str, Any]] = [
    {'public_id': 1, 'group_id': GROUP_A, 'role_id': FIRST_ROLE},
    {'public_id': 2, 'group_id': GROUP_B, 'role_id': FIRST_ROLE},
    {'public_id': 3, 'group_id': GROUP_C, 'role_id': SECOND_ROLE},
]
ROLES_BY_CLASS: dict[str, list[dict[str, Any]]] = {CLASS_ONE: [{'public_id': FIRST_ROLE}],
                                                   CLASS_TWO: [{'public_id': SECOND_ROLE}]}


@pytest.fixture(name='managers')
def fixture_managers(monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
    """The assignments, roles and Types managers the provider answers"""
    managers: dict[str, MagicMock] = {'ACCESS_ASSIGNMENTS': MagicMock(), 'SCOPE_ROLES': MagicMock(),
                                      'TYPES': MagicMock()}
    managers['ACCESS_ASSIGNMENTS'].assignments_of_roles.side_effect = lambda ids: [
        assignment for assignment in ASSIGNMENTS if assignment['role_id'] in ids]
    managers['SCOPE_ROLES'].roles_granting_class.side_effect = lambda name: ROLES_BY_CLASS[name]
    managers['TYPES'].find.return_value = [{'public_id': 7, 'fields': []}]
    monkeypatch.setattr(access_history_helper.ManagerProvider, 'get_manager',
                        lambda manager_type, _user: managers[manager_type.name])

    return managers


def _context(kind: HistoryKind) -> ChangeContext:
    """A change of one kind"""
    return ChangeContext(MagicMock(public_id=1), kind)


def test_assignments_need_no_read(managers: dict[str, MagicMock]) -> None:
    """Each change concerns its own group, before and after"""
    changes = [({'group_id': GROUP_A}, None), ({'group_id': GROUP_B}, {'group_id': GROUP_C})]

    assert concerned_groups_each(_context(HistoryKind.ASSIGNMENT), changes) == [{GROUP_A}, {GROUP_B, GROUP_C}]
    managers['ACCESS_ASSIGNMENTS'].assignments_of_roles.assert_not_called()


def test_roles_are_judged_with_one_assignments_read(managers: dict[str, MagicMock]) -> None:
    """Three roles, one read; a role no assignment grants concerns nobody"""
    changes = [({'public_id': role_id}, None) for role_id in (FIRST_ROLE, SECOND_ROLE, LONE_ROLE)]

    assert concerned_groups_each(_context(HistoryKind.SCOPE_ROLE), changes) == [{GROUP_A, GROUP_B}, {GROUP_C}, set()]
    managers['ACCESS_ASSIGNMENTS'].assignments_of_roles.assert_called_once_with(
        [FIRST_ROLE, SECOND_ROLE, LONE_ROLE])


def test_classes_reach_their_roles_groups_with_one_assignments_read(managers: dict[str, MagicMock]) -> None:
    """Each class's roles read once by name; the assignments once for all"""
    changes = [({'name': CLASS_ONE}, None), ({'name': CLASS_TWO}, None)]

    assert concerned_groups_each(_context(HistoryKind.FIELD_CLASS), changes) == [{GROUP_A, GROUP_B}, {GROUP_C}]
    assert managers['SCOPE_ROLES'].roles_granting_class.call_count == 2
    managers['ACCESS_ASSIGNMENTS'].assignments_of_roles.assert_called_once()


def test_rules_read_the_types_and_the_grants_once(managers: dict[str, MagicMock],
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """Every group's grants and the rules' Types read once; each rule judged on its own"""
    grants_reads: list[Any] = []
    monkeypatch.setattr(access_history_helper, '_grants_by_group',
                        lambda _user: grants_reads.append(1) or {GROUP_A: 'a', GROUP_B: 'b'})
    monkeypatch.setattr(access_history_helper, 'group_may_trigger',
                        lambda grants, rule, _documents: grants in rule['triggered_by'])
    changes = [({'types': [7], 'triggered_by': ['a']}, None), ({'types': '*', 'triggered_by': ['a', 'b']}, None)]

    assert concerned_groups_each(_context(HistoryKind.FIELD_RULE), changes) == [{GROUP_A}, {GROUP_A, GROUP_B}]
    assert len(grants_reads) == 1
    managers['TYPES'].find.assert_called_once()


def test_one_change_is_the_batch_of_one(managers: dict[str, MagicMock]) -> None:
    """concerned_groups answers what the batch answers for it"""
    before: dict[str, Any] = {'public_id': FIRST_ROLE}

    assert concerned_groups(_context(HistoryKind.SCOPE_ROLE), before, None) == \
        concerned_groups_each(_context(HistoryKind.SCOPE_ROLE), [(before, None)])[0] == {GROUP_A, GROUP_B}


def test_fields_read_the_grants_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Several fields' protection changes: one read of every group's grants, each field judged on its own - the same
    answer field_concerned_groups gives for one"""
    grants_reads: list[Any] = []
    monkeypatch.setattr(access_history_helper, '_grants_by_group',
                        lambda _user: grants_reads.append(1) or {GROUP_A: CLASS_ONE, GROUP_B: CLASS_TWO})
    monkeypatch.setattr(access_history_helper, 'groups_writing_field', lambda grants, classes, _types: {
        group_id for group_id, held in grants.items() if held in classes})
    changes = [([None, CLASS_ONE], [7]), ([None, CLASS_TWO], [7])]

    assert field_concerned_groups_each(MagicMock(), changes) == [{GROUP_A}, {GROUP_B}]
    assert len(grants_reads) == 1
    assert field_concerned_groups(MagicMock(), *changes[1]) == {GROUP_B}


def test_no_fields_read_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing to judge"""
    read = MagicMock()
    monkeypatch.setattr(access_history_helper, '_grants_by_group', read)

    assert not field_concerned_groups_each(MagicMock(), [])
    read.assert_not_called()
