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
Unit tests for access_change_guard.guard_group_delete

The effect and the right are patched. Pinned: a group holding assignments needs the assignment edit right (403 naming
it, judged before the lock / open census refuses anything); a group holding none needs no access right
"""
from http import HTTPStatus
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.interface.rest_api.routes.access_routes import access_change_guard
from cmdb.interface.rest_api.routes.access_routes.access_change_guard import (
    AssignmentRemovalEffect,
    guard_group_delete,
)
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 21


def _guard(assignment_ids: list[int], holds_right: bool) -> tuple[MagicMock, MagicMock]:
    """Runs the guard with the effect and the right answered"""
    with patch.object(access_change_guard, 'group_delete_effect',
                      return_value=AssignmentRemovalEffect(assignment_ids, [], [])), \
         patch.object(access_change_guard, 'user_has_right', return_value=holds_right) as right, \
         patch.object(access_change_guard, 'abort_if_effect_refused') as census:
        guard_group_delete(MagicMock(), GROUP_ID)

    return right, census


def test_a_group_holding_assignments_needs_the_assignment_edit_right() -> None:
    """403 naming the right"""
    with pytest.raises(HTTPException) as raised:
        _guard([3], holds_right=False)

    assert raised.value.code == HTTPStatus.FORBIDDEN
    assert 'base.access.assignment.edit' in raised.value.description


def test_with_the_right_the_census_judges() -> None:
    """Then the lock / open census"""
    right, census = _guard([3], holds_right=True)

    right.assert_called_once()
    census.assert_called_once_with([], [])


def test_a_group_holding_none_asks_no_right() -> None:
    """Nothing of the access rules is deleted"""
    right, _census = _guard([], holds_right=False)

    right.assert_not_called()
