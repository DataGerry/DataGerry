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
Unit tests for access_change_guard

The assignment read and the right are patched. Pinned: a group holding assignments needs the assignment edit right
(403 naming it); a group holding none needs no access right; the group's assignment ids are read from the group's own
assignments, in stored order
"""
from http import HTTPStatus
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.interface.rest_api.routes.access_routes import access_change_guard
from cmdb.interface.rest_api.routes.access_routes.access_change_guard import (
    group_assignment_ids,
    guard_group_delete,
)
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 21
FIRST_ASSIGNMENT_ID: int = 7
SECOND_ASSIGNMENT_ID: int = 3


def _guard(assignment_ids: list[int], holds_right: bool) -> MagicMock:
    """Runs the guard with the group's assignments and the right answered"""
    with patch.object(access_change_guard, 'group_assignment_ids', return_value=assignment_ids), \
         patch.object(access_change_guard, 'user_has_right', return_value=holds_right) as right:
        guard_group_delete(MagicMock(), GROUP_ID)

    return right


def test_a_group_holding_assignments_needs_the_assignment_edit_right() -> None:
    """403 naming the right"""
    with pytest.raises(HTTPException) as raised:
        _guard([SECOND_ASSIGNMENT_ID], holds_right=False)

    assert raised.value.code == HTTPStatus.FORBIDDEN
    assert 'base.access.assignment.edit' in raised.value.description


def test_with_the_right_the_delete_goes_on() -> None:
    """No Type is judged any more - nothing else refuses"""
    right: MagicMock = _guard([SECOND_ASSIGNMENT_ID], holds_right=True)

    right.assert_called_once()


def test_a_group_holding_none_asks_no_right() -> None:
    """Nothing of the access rules is deleted"""
    right: MagicMock = _guard([], holds_right=False)

    right.assert_not_called()


def test_the_group_assignment_ids_in_stored_order() -> None:
    """One read of the group's assignments - their public_ids as stored"""
    manager: MagicMock = MagicMock()
    manager.assignments_of_group.return_value = [{'public_id': FIRST_ASSIGNMENT_ID},
                                                 {'public_id': SECOND_ASSIGNMENT_ID}]

    with patch.object(access_change_guard.ManagerProvider, 'get_manager', return_value=manager):
        assert group_assignment_ids(MagicMock(), GROUP_ID) == [FIRST_ASSIGNMENT_ID, SECOND_ASSIGNMENT_ID]

    manager.assignments_of_group.assert_called_once_with(GROUP_ID)
