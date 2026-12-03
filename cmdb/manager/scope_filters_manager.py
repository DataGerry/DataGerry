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
