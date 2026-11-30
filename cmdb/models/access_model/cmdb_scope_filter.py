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
Implementation of CmdbScopeFilter in DataGerry

A scope filter is a named, shared list of scope conditions. An assignment dialog copies its conditions into an
assignment's scope: the assignment keeps them as copied, so a later change or delete of the filter changes nobody's
access. It grants nothing itself
"""
from typing import Any
from logging import Logger, getLogger

from cmdb.models.cmdb_dao import CmdbDAO

from cmdb.class_schema.access_model.cmdb_scope_filter_schema import get_cmdb_scope_filter_schema
from cmdb.models.access_model.access_constants import ScopeFilterKey

from cmdb.errors.models.cmdb_scope_filter import (
    CmdbScopeFilterInitError,
    CmdbScopeFilterInitFromDataError,
    CmdbScopeFilterToJsonError,
)

LOGGER: Logger = getLogger(__name__)

class CmdbScopeFilter(CmdbDAO):
    """
    Implementation of CmdbScopeFilter

    Extends: CmdbDAO
    """
    COLLECTION = 'access.scopeFilters'
    # What its own from_data / to_json raise - declared so a manager can tell a document that no longer
    # fits the model from a programming error (GenericManager._model_errors)
    INIT_FROM_DATA_ERROR: type[Exception] = CmdbScopeFilterInitFromDataError
    TO_JSON_ERROR: type[Exception] = CmdbScopeFilterToJsonError
    INDEX_KEYS = [
        {'keys': [(ScopeFilterKey.NAME.value, CmdbDAO.DAO_ASCENDING)], 'name': ScopeFilterKey.NAME.value,
         'unique': True},
    ]

    SCHEMA: dict[str, Any] = get_cmdb_scope_filter_schema()


    def __init__(self, *, public_id: int, name: str, scope: list[dict[str, Any]], description: str = '') -> None:
        """
        Initialises a CmdbScopeFilter

        Args:
            public_id (int): public_id of the CmdbScopeFilter
            name (str): The unique name it is listed under
            scope (list[dict[str, Any]]): The conditions
            description (str): What the filter selects. Defaults to ''

        Raises:
            CmdbScopeFilterInitError: When the CmdbScopeFilter could not be initialised
        """
        try:
            self.name: str = name
            self.scope: list[dict[str, Any]] = scope
            self.description: str = description or ''

            super().__init__(public_id=public_id)
        except Exception as err:
            raise CmdbScopeFilterInitError(err) from err


    @classmethod
    def from_data(cls, data: dict[str, Any]) -> "CmdbScopeFilter":
        """
        Initialises a CmdbScopeFilter from a dict

        Args:
            data (dict[str, Any]): Data with which the CmdbScopeFilter should be initialised

        Raises:
            CmdbScopeFilterInitFromDataError: If the initialisation with the given data fails

        Returns:
            CmdbScopeFilter: CmdbScopeFilter with the given data
        """
        try:
            return cls(
                public_id=data.get(ScopeFilterKey.PUBLIC_ID.value),
                name=data.get(ScopeFilterKey.NAME.value),
                scope=data.get(ScopeFilterKey.SCOPE.value),
                description=data.get(ScopeFilterKey.DESCRIPTION.value, ''),
            )
        except Exception as err:
            raise CmdbScopeFilterInitFromDataError(err) from err


    @classmethod
    def to_json(cls, instance: "CmdbScopeFilter") -> dict[str, Any]:
        """
        Converts a CmdbScopeFilter into a json compatible dict

        Args:
            instance (CmdbScopeFilter): The CmdbScopeFilter which should be converted

        Raises:
            CmdbScopeFilterToJsonError: If the CmdbScopeFilter could not be converted to a json compatible dict

        Returns:
            dict[str, Any]: Json compatible dict of the CmdbScopeFilter values
        """
        try:
            return {
                ScopeFilterKey.PUBLIC_ID.value: instance.get_public_id(),
                ScopeFilterKey.NAME.value: instance.name,
                ScopeFilterKey.DESCRIPTION.value: instance.description,
                ScopeFilterKey.SCOPE.value: instance.scope,
            }
        except Exception as err:
            raise CmdbScopeFilterToJsonError(err) from err
