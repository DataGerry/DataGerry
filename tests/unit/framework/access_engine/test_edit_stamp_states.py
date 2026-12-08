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
Unit tests for access_engine.edit_stamp_states - an edit's new state judged with the stored edit stamp

Pinned: the stamp the caller set on the new state is replaced by the stored one, a stamp key the stored object lacks
is left out, everything else of the new state kept; the same object, a missing state or an unchanged stamp pass
through as they are (the identity ``decide`` reads stays)
"""
from datetime import datetime
from typing import Any

import pytest

from cmdb.framework.access_engine.edit_stamp_states import with_stored_edit_stamp
# -------------------------------------------------------------------------------------------------------------------- #

STORED_TIME: datetime = datetime(2026, 11, 1, 9, 0)
NEW_TIME: datetime = datetime(2026, 12, 7, 15, 0)
BEFORE: dict[str, Any] = {'public_id': 1, 'editor_id': 4, 'last_edit_time': STORED_TIME, 'fields': [{'name': 'a'}]}


def test_the_callers_stamp_is_replaced_by_the_stored_one() -> None:
    """The rest of the new state kept as it is"""
    after: dict[str, Any] = {'public_id': 1, 'editor_id': 9, 'last_edit_time': NEW_TIME, 'fields': [{'name': 'b'}]}

    judged = with_stored_edit_stamp(BEFORE, after)

    assert judged == {'public_id': 1, 'editor_id': 4, 'last_edit_time': STORED_TIME, 'fields': [{'name': 'b'}]}
    assert after['editor_id'] == 9, 'the caller\'s state is not changed'


def test_a_stamp_the_stored_object_lacks_is_left_out() -> None:
    """Never edited before: no editor, no edit time - as stored"""
    judged = with_stored_edit_stamp({'public_id': 1}, {'public_id': 1, 'editor_id': 9, 'last_edit_time': NEW_TIME})

    assert judged == {'public_id': 1}


@pytest.mark.parametrize('before, after', [
    (BEFORE, BEFORE), (None, {'editor_id': 9}), (BEFORE, None),
    (BEFORE, {'public_id': 1, 'editor_id': 4, 'last_edit_time': STORED_TIME, 'fields': []}),
], ids=['same-object', 'no-stored-object', 'no-new-state', 'stamp-unchanged'])
def test_passed_through_as_it_is(before: dict[str, Any] | None, after: dict[str, Any] | None) -> None:
    """The very object"""
    assert with_stored_edit_stamp(before, after) is after
