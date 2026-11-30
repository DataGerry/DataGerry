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
This module contains the implementation of the ScopeFiltersManager
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database import MongoDatabaseManager
from cmdb.manager.generic_manager import GenericManager

from cmdb.models.access_model import CmdbScopeFilter

from cmdb.errors.manager.scope_filters_manager import SCOPE_FILTERS_MANAGER_ERRORS

LOGGER: Logger = getLogger(__name__)

class ScopeFiltersManager(GenericManager):
    """
    The ScopeFiltersManager manages the saved scope filters - named condition lists an assignment dialog copies into
    an assignment's scope. A filter grants nothing, so its writes leave the request's access grants as they are

    Extends: GenericManager
    """
    def __init__(self, dbm: MongoDatabaseManager, database: str | None = None) -> None:
        """
        Set the database connection for the ScopeFiltersManager

        Args:
            dbm (MongoDatabaseManager): Database interaction manager
            database (str | None): Name of the database the dbm should connect to. Only used in cloud mode
        """
        super().__init__(dbm, CmdbScopeFilter, SCOPE_FILTERS_MANAGER_ERRORS, database)


    def store_filter(self, payload: dict[str, Any]) -> int:
        """
        Stores a new scope filter

        Args:
            payload (dict[str, Any]): The judged document, without a public_id

        Raises:
            ScopeFiltersManagerInsertError: When the write fails - a taken name included (the unique index)

        Returns:
            int: The new public_id
        """
        return self.insert_item(payload)


    def replace_filter(self, public_id: int, document: dict[str, Any]) -> bool:
        """
        Writes a scope filter whole

        Args:
            public_id (int): The filter's public_id
            document (dict[str, Any]): The judged document, its public_id pinned to ``public_id``

        Raises:
            ScopeFiltersManagerUpdateError: When the write fails - a taken name included (the unique index)

        Returns:
            bool: True when a stored filter carried the public_id
        """
        return self.update_item(public_id, document)


    def remove_filter(self, public_id: int) -> bool:
        """
        Deletes a scope filter - the assignments that copied its conditions keep them

        Args:
            public_id (int): The filter's public_id

        Raises:
            ScopeFiltersManagerDeleteError: When the write fails

        Returns:
            bool: True when a filter was deleted
        """
        return self.delete_item(public_id)
