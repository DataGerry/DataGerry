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
The names of location nodes a reader may see - for the outputs that print a location field's value as its name

A node's name is its object's summary line, so a node is as visible as its object, and a hidden node hides every node
below it (``location_visibility``). The location routes refuse such a node; an export or a document that prints a
location field leaves its name empty instead, judged the same way: one read of the nodes' chains and one batch judgement
of their objects - neither when nothing is hidden from the reader
"""
from typing import Any

from cmdb.manager import LocationsManager
from cmdb.models.location_model.location_constants import LocationKey, RootLocationDefault
from cmdb.models.user_model import CmdbUser
from cmdb.framework.ipam.reference_disclosure import HiddenObjects, hidden_types_of
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['readable_location_names']


def _object_nodes(chain: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The nodes of a chain that stand for an object - every node but the synthetic root

    Args:
        chain (list[dict[str, Any]]): A node and its ancestors

    Returns:
        list[dict[str, Any]]: The nodes judged by their object
    """
    return [node for node in chain if node.get(LocationKey.PUBLIC_ID.value) != RootLocationDefault.PUBLIC_ID]


def readable_location_names(
        locations_manager: LocationsManager,
        public_ids: list[int],
        request_user: CmdbUser | None) -> dict[int, str]:
    """
    The names of the given location nodes, of the ones the reader may see - a node whose own object or an object above
    it is hidden from the reader is left out, as a node that does not exist is

    Args:
        locations_manager (LocationsManager): Reads the names and the chains
        public_ids (list[int]): The nodes' public_ids; an empty list reads nothing
        request_user (CmdbUser | None): The reader; None (an internal caller) sees every name

    Raises:
        LocationsManagerGetError: When the names or the chains could not be read
        BaseManagerGetError: When the reader's access rules or the nodes' objects could not be read

    Returns:
        dict[int, str]: {public_id: name} of every visible, named node
    """
    names: dict[int, str] = locations_manager.get_location_names(public_ids)

    if request_user is None or not names:
        return names

    hidden: HiddenObjects = hidden_types_of(request_user)

    # Every Type held in full - nothing hidden from the reader, no chain to read
    if not hidden.hides_anything():
        return names

    chains: dict[int, list[dict[str, Any]]] = locations_manager.get_location_chains(list(names))
    hidden_objects: frozenset[Any] = hidden.hidden_ids({
        node.get(LocationKey.OBJECT_ID.value): node.get(LocationKey.TYPE_ID.value)
        for chain in chains.values() for node in _object_nodes(chain)
    })

    return {
        public_id: name for public_id, name in names.items()
        if not any(node.get(LocationKey.OBJECT_ID.value) in hidden_objects
                   for node in _object_nodes(chains.get(public_id, [])))
    }
