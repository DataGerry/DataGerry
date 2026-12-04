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
The permissions the managers and routes ask an access check with - CREATE, READ, UPDATE, DELETE

The access engine decides in its own operations (``ScopeOperation``: create, view, edit, delete);
``access_engine.permission_operations`` reads a permission as the operation it is
"""
from enum import unique, Enum, auto
from typing import Any
# -------------------------------------------------------------------------------------------------------------------- #

@unique
class AccessControlPermission(Enum):
    """
    The permission an access check is asked with; each reads as one engine operation (``ScopeOperation``)
    """

    def _generate_next_value_(self, start: int, count: int, last_values: list[Any]) -> str:
        """
        The value of a member declared with ``auto()``: its own name - Enum hands the name in as the first argument

        Args:
            start (int): The start value ``auto()`` would count from - unused
            count (int): The number of members declared before this one - unused
            last_values (list[Any]): The values assigned so far - unused

        Returns:
            str: The member's name (``READ`` -> ``'READ'``)
        """
        return self

    CREATE = auto()
    READ = auto()
    UPDATE = auto()
    DELETE = auto()
