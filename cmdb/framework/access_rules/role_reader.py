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
The scope roles one judgement reads, each read once: the roles it already knows answered from memory, every other read
handed to the stored roles

An assignment write names one role, and its payload, the Field Rule guard and the own-reach check each read it; a
``RoleReader`` built around that one read answers them all. A role not stored yet (a Rule Wizard's new one) is known
the same way. Only the reads the judging code makes are answered
"""
from collections.abc import Iterable, Mapping
from typing import Any

from cmdb.manager.scope_roles_manager import ScopeRolesManager
from cmdb.models.access_model import ScopeRoleKey
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'RoleReader',
]


class RoleReader:
    """
    The scope roles with some known up front - a known role is answered as given (None: known not to exist), every
    other one read from the stored roles
    """

    def __init__(self, roles: ScopeRolesManager, known: Mapping[int, dict[str, Any] | None]) -> None:
        """
        Args:
            roles (ScopeRolesManager): The stored scope roles
            known (Mapping[int, dict[str, Any] | None]): The roles already read, by public_id - None for one that does
                not exist
        """
        self.roles: ScopeRolesManager = roles
        self.known: dict[int, dict[str, Any] | None] = dict(known)

    def get_item(self, public_id: int, as_dict: bool = False) -> Any:
        """
        One role - a known one, or a stored one

        Args:
            public_id (int): The role's public_id
            as_dict (bool): Whether a stored role is answered as a dict. Defaults to False

        Raises:
            ScopeRolesManagerGetError: When a stored role could not be read

        Returns:
            Any: The role (a known one as a dict); None when it does not exist
        """
        if public_id in self.known:
            role: dict[str, Any] | None = self.known[public_id]

            return dict(role) if role is not None else None

        return self.roles.get_item(public_id, as_dict=as_dict)

    def find_existing_public_ids(self, public_ids: Iterable[int]) -> set[int]:
        """
        Which of the roles exist - the known ones answered without a read

        Args:
            public_ids (Iterable[int]): The roles' public_ids

        Raises:
            ScopeRolesManagerGetError: When the read fails

        Returns:
            set[int]: The existing ones
        """
        wanted: list[int] = list(public_ids)
        unknown: list[int] = [role_id for role_id in wanted if role_id not in self.known]
        stored: set[int] = self.roles.find_existing_public_ids(unknown) if unknown else set()

        return stored | {role_id for role_id in wanted if self.known.get(role_id) is not None}

    def roles_by_ids(self, public_ids: list[int]) -> list[dict[str, Any]]:
        """
        The roles of the given ids - the known ones among them, ascending by public_id

        Args:
            public_ids (list[int]): The roles' public_ids

        Raises:
            ScopeRolesManagerGetError: When the read fails

        Returns:
            list[dict[str, Any]]: The roles
        """
        unknown: list[int] = [role_id for role_id in public_ids if role_id not in self.known]
        stored: list[dict[str, Any]] = self.roles.roles_by_ids(unknown) if unknown else []
        known: list[dict[str, Any]] = [dict(role) for role_id, role in self.known.items()
                                       if role is not None and role_id in public_ids]

        return sorted([*known, *stored], key=lambda role: role[ScopeRoleKey.PUBLIC_ID.value])
