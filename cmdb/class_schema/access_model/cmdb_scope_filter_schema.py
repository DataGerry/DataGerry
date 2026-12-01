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
Validation schema for CmdbScopeFilter

A CmdbScopeFilter is a named, shared list of scope conditions (collection ``access.scopeFilters``) an assignment dialog
copies into an assignment's scope. Its name is unique; its conditions are a non-empty list - what each condition says
is the scope filter payload's to judge, and an assignment using them judges them against its role's Types.

This module is the single source of the document's Cerberus validation schema,
consumed as CmdbScopeFilter.SCHEMA.
"""
from typing import Any

from cmdb.class_schema.access_model.access_schema_helper import check_not_blank, get_description_rule

def get_cmdb_scope_filter_schema() -> dict[str, Any]:
    """
    Builds the Cerberus validation schema for a CmdbScopeFilter document

    Returns:
        dict[str, Any]: Field name to Cerberus rule mapping, consumed as CmdbScopeFilter.SCHEMA
    """
    # pylint: disable=import-outside-toplevel
    # Resolved at call time, not at module import time: the model imports this builder while its own
    # package __init__ is still running (see class_schema/__init__.py)
    from cmdb.models.access_model.access_constants import NAME_MAX_LENGTH, ScopeFilterKey

    return {
        ScopeFilterKey.PUBLIC_ID.value: {  # public_id of the CmdbScopeFilter
            'type': 'integer',
            'min': 1,
        },
        ScopeFilterKey.NAME.value: {  # The unique name the filter is listed under
            'type': 'string',
            'required': True,
            'empty': False,
            'maxlength': NAME_MAX_LENGTH,
            'check_with': check_not_blank,
        },
        ScopeFilterKey.DESCRIPTION.value: get_description_rule(),  # What the filter selects
        ScopeFilterKey.SCOPE.value: {  # The conditions - judged by the scope filter payload
            'type': 'list',
            'required': True,
            'minlength': 1,
        },
    }
