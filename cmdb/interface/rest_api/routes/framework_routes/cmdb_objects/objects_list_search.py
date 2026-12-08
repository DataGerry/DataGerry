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
The ``?search=`` of the object list and the object reference listing, for the requesting user

Both routes search the same way (``framework.search.object_list_search``): own values, a reference row pointing at a
readable object whose values match, or a location row pointing at a location node whose name matches. The location
half is resolved here, because it needs the reader's view of the location tree: a node whose object - or an object
above it - is hidden from the reader is not found by its name, the rule the location tree's own search follows
"""
import re
from typing import Any

from cmdb.manager import LocationsManager, ObjectsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import ScopeOperation
from cmdb.models.location_model.location_constants import LocationKey, RootLocationDefault
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import scope_match_stages
from cmdb.framework.search.object_list_search import build_object_search_stages
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_read_scope import read_location_scope
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['build_object_list_search_stages', 'matching_location_ids']


def matching_location_ids(term: str, locations_manager: LocationsManager, request_user: CmdbUser) -> list[int]:
    """
    The location nodes whose name contains the term - case-insensitively, as a literal - and which the reader may see

    Runs the location tree's search (one aggregation, the nodes' visibility judged in one batch) and keeps only the
    matches themselves: that search also answers each match's ancestors, which are found by the term only when their
    own name contains it too. The synthetic root is never a match

    Args:
        term (str): The search term, already trimmed and known to be non-empty
        locations_manager (LocationsManager): Runs the search
        request_user (CmdbUser): The reader whose view of the location tree applies

    Raises:
        LocationsManagerIterationError: When the search failed or ran past its time budget
        BaseManagerGetError: When the reader's access rules or the nodes' objects could not be read

    Returns:
        list[int]: The public_ids of the matching visible nodes, possibly empty
    """
    pattern: re.Pattern[str] = re.compile(re.escape(term), re.IGNORECASE)

    found: list[dict[str, Any]] = locations_manager.search_locations_with_ancestors(
        term, read_location_scope(request_user),
    )

    return [
        node[LocationKey.PUBLIC_ID.value] for node in found
        if node.get(LocationKey.PUBLIC_ID.value) != RootLocationDefault.PUBLIC_ID
        and isinstance(node.get(LocationKey.NAME.value), str)
        and pattern.search(node[LocationKey.NAME.value])
    ]


def build_object_list_search_stages(
        search_term: str | None,
        objects_manager: ObjectsManager,
        request_user: CmdbUser) -> list[dict[str, Any]]:
    """
    Builds the ``?search=`` stages of an object listing for the requesting user

    Shared by the object list and the object reference listing, so both search the same way. The access stages and the
    matching location nodes are resolved only when there is a term, so an unsearched listing runs no extra query

    Args:
        search_term (str | None): The term as the request carried it; None or blank means no search
        objects_manager (ObjectsManager): Runs the query collecting the matching referenced objects
        request_user (CmdbUser): The CmdbUser whose READ access the referenced objects and whose view of the
            location tree the location nodes must pass

    Raises:
        ObjectsManagerIterationError: When the matching referenced objects could not be collected
        LocationsManagerIterationError: When the location search failed or ran past its time budget
        BaseManagerGetError: When the reader's access rules could not be read

    Returns:
        list[dict[str, Any]]: The stages to splice into the listing pipeline, possibly empty
    """
    term: str = (search_term or '').strip()

    if not term:
        return []

    acl_stages: list[dict[str, Any]] = scope_match_stages(request_user, ScopeOperation.VIEW)
    locations_manager: LocationsManager = ManagerProvider.get_manager(ManagerType.LOCATIONS, request_user)

    return build_object_search_stages(
        term, objects_manager, acl_stages, matching_location_ids(term, locations_manager, request_user),
    )
