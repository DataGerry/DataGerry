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
Unit tests for cmdb.framework.access_rules.role_reader

A known role is answered from memory (None: known not to exist), every other read handed to the stored roles - and a
read made only for roles that are not known
"""
from typing import Any
from unittest.mock import MagicMock

from cmdb.framework.access_rules.role_reader import RoleReader
# -------------------------------------------------------------------------------------------------------------------- #

KNOWN, MISSING, STORED = 3, 4, 7
ROLE: dict[str, Any] = {'public_id': KNOWN, 'name': 'known'}
STORED_ROLE: dict[str, Any] = {'public_id': STORED, 'name': 'stored'}


def _reader() -> tuple[RoleReader, MagicMock]:
    """A reader knowing one role and one missing id over stored roles holding another"""
    roles = MagicMock()
    roles.get_item.return_value = dict(STORED_ROLE)
    roles.find_existing_public_ids.side_effect = lambda ids: {STORED} & set(ids)
    roles.roles_by_ids.side_effect = lambda ids: [dict(STORED_ROLE)] if STORED in ids else []

    return RoleReader(roles, {KNOWN: ROLE, MISSING: None}), roles


def test_a_known_role_is_answered_without_a_read() -> None:
    """A copy - the caller may change it"""
    reader, roles = _reader()

    answer = reader.get_item(KNOWN, as_dict=True)

    assert answer == ROLE and answer is not ROLE
    assert reader.get_item(MISSING) is None
    roles.get_item.assert_not_called()


def test_another_role_is_read() -> None:
    """Handed to the stored roles"""
    reader, roles = _reader()

    assert reader.get_item(STORED, as_dict=True) == STORED_ROLE
    roles.get_item.assert_called_once_with(STORED, as_dict=True)


def test_the_existing_ids_read_only_the_unknown_ones() -> None:
    """The known role exists, the missing one does not"""
    reader, roles = _reader()

    assert reader.find_existing_public_ids([KNOWN, MISSING, STORED]) == {KNOWN, STORED}
    roles.find_existing_public_ids.assert_called_once_with([STORED])


def test_only_known_ids_read_nothing() -> None:
    """No read at all"""
    reader, roles = _reader()

    assert reader.find_existing_public_ids([KNOWN]) == {KNOWN}
    assert reader.roles_by_ids([KNOWN, MISSING]) == [ROLE]
    roles.find_existing_public_ids.assert_not_called()
    roles.roles_by_ids.assert_not_called()


def test_the_roles_by_ids_ascend() -> None:
    """Known and stored together, by public_id"""
    reader, roles = _reader()

    assert reader.roles_by_ids([STORED, KNOWN]) == [ROLE, STORED_ROLE]
    roles.roles_by_ids.assert_called_once_with([STORED])
