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
What a reader of the location tree may see - the read side of the location routes

Every location read is narrowed to the reader: a node is as visible as its object, and a hidden node hides its whole
branch (``location_visibility``). The reader's view is worked out once per request (``read_location_scope``): the
Types it reaches no object of are left out of the level reads by ``type_id``, and the nodes of the Types it holds only
through conditional assignments are judged by their object - the objects of a batch of nodes read once, through the
access engine's object filter. A read that names one node is refused with a 403 when the node or any node above it is
hidden (``abort_unless_location_readable``) - the answer ``GET /objects/<id>`` gives for an unreadable object
"""
from functools import cached_property
from typing import Any, Iterable

from flask import abort

from cmdb.manager import LocationsManager
from cmdb.models.location_model import TypeVisibility
from cmdb.models.location_model.location_constants import LocationKey, RootLocationDefault
from cmdb.models.user_model import CmdbUser
from cmdb.framework import access_engine
from cmdb.models.access_model import ScopeOperation
from cmdb.framework.ipam.reference_disclosure import HiddenObjects, hidden_types_of
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_constants import (
    LOCATION_NOT_READABLE_MSG,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__ = ['LocationReadScope', 'abort_unless_location_readable', 'read_location_scope']


class LocationReadScope(TypeVisibility):
    """
    What one reader of the location tree may see: by Type, and by object for a conditionally held Type
    """

    def __init__(self, user: CmdbUser) -> None:
        """
        Args:
            user (CmdbUser): The reader
        """
        super().__init__()
        self.user: CmdbUser = user
        self._hidden_objects: HiddenObjects = hidden_types_of(user)

    @cached_property
    def excluded_type_ids(self) -> frozenset[int]:
        """
        The Types the reader reaches no object of - their nodes hidden outright

        Raises:
            BaseManagerGetError: When the grants, the Types or the objects' Type ids could not be read

        Returns:
            frozenset[int]: Their public_ids
        """
        return frozenset(access_engine.unreachable_type_ids(self.user, ScopeOperation.VIEW))

    @cached_property
    def judges_objects(self) -> bool:
        """
        Whether a conditional assignment grants the reader VIEW - only then are nodes judged by their object

        Raises:
            BaseManagerGetError: When the grants could not be read

        Returns:
            bool: True when one does
        """
        return access_engine.object_reach(self.user, ScopeOperation.VIEW).conditional

    def hidden_nodes(self, nodes: Iterable[dict[str, Any]]) -> frozenset[int]:
        """
        Which of the given nodes are hidden themselves - by Type, or by their object (one read for the batch)

        Args:
            nodes (Iterable[dict[str, Any]]): Stored or canonical CmdbLocation documents carrying ``object_id``

        Raises:
            BaseManagerGetError: When the grants, a condition's references or the objects could not be read

        Returns:
            frozenset[int]: The hidden nodes' public_ids; the synthetic root never among them
        """
        judged: list[dict[str, Any]] = [node for node in nodes
                                        if node.get(LocationKey.PUBLIC_ID.value) != RootLocationDefault.PUBLIC_ID]
        hidden_objects: frozenset[Any] = self._hidden_objects.hidden_ids(
            {node.get(LocationKey.OBJECT_ID.value): node.get(LocationKey.TYPE_ID.value) for node in judged})

        return frozenset(node[LocationKey.PUBLIC_ID.value] for node in judged
                         if node.get(LocationKey.OBJECT_ID.value) in hidden_objects)


def read_location_scope(request_user: CmdbUser) -> LocationReadScope:
    """
    The view of one reader of the location tree, worked out lazily for the request

    Args:
        request_user (CmdbUser): The reader

    Returns:
        LocationReadScope: The reader's view
    """
    return LocationReadScope(request_user)


def abort_unless_location_readable(
        locations_manager: LocationsManager,
        public_id: int | None,
        visibility: TypeVisibility) -> None:
    """
    Refuses a read that names a node the reader may not see

    Costs nothing for the synthetic root, a node-less read or a reader nothing is hidden from; otherwise one read of
    the node's chain (and, for a conditionally held Type on it, one read of the chain's objects). A node that does not
    exist passes - the route answers that case as it always did

    Args:
        locations_manager (LocationsManager): Reads the node's chain
        public_id (int | None): The node the read names; None (a node without one) passes
        visibility (TypeVisibility): The reader's view

    Raises:
        HTTPException: 403 when the node, or a node above it, is hidden from the reader
    """
    if public_id is None or public_id == RootLocationDefault.PUBLIC_ID:
        return

    # A reader nothing is hidden from costs no read at all
    if not visibility.excluded_type_ids and not visibility.judges_objects:
        return

    if visibility.chain_hidden(locations_manager.get_location_chain(public_id)):
        abort(403, LOCATION_NOT_READABLE_MSG.format(public_id=public_id))
