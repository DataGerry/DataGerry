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
Which CmdbLocation nodes a reader may see

A node carries its object's name and its Type's label and icon, so a node is exactly as visible as its object: a
reader who may not READ the node's object does not see the node. And a hidden node hides its whole branch - a readable
node below it is not shown either, so the tree never presents a hierarchy that is not the real one (the rule the CI
Explorer follows by omitting a denied node). The synthetic root carries no Type and is never hidden.

``TypeVisibility`` is the reading by Type alone - the nodes of the excluded Types hidden, nothing judged per object;
the location routes hand the manager a subclass that also judges the objects of the Types the reader holds only
through conditional assignments (``location_read_scope.LocationReadScope``). ``EVERY_NODE_VISIBLE`` hides nothing
"""
from typing import Any, Collection, Iterable

from cmdb.models.location_model.location_constants import LocationKey, RootLocationDefault
# -------------------------------------------------------------------------------------------------------------------- #

__all__ = ['EVERY_NODE_VISIBLE', 'TypeVisibility', 'chain_is_hidden', 'node_is_hidden']


def node_is_hidden(node: dict[str, Any], denied_type_ids: Collection[int]) -> bool:
    """
    Answers whether one node's own Type is one the reader may not READ

    Args:
        node (dict[str, Any]): A stored or canonical CmdbLocation document
        denied_type_ids (Collection[int]): The Types the reader may not READ

    Returns:
        bool: True when the node's ``type_id`` is denied
    """
    return node.get(LocationKey.TYPE_ID.value) in denied_type_ids


def chain_is_hidden(chain: Iterable[dict[str, Any]], denied_type_ids: Collection[int]) -> bool:
    """
    Answers whether a node is hidden from the reader - itself or any node above it is of a denied Type

    Args:
        chain (Iterable[dict[str, Any]]): The node and its ancestors, in any order
        denied_type_ids (Collection[int]): The Types the reader may not READ

    Returns:
        bool: True when any node of the chain is hidden; False for an empty denial
    """
    if not denied_type_ids:
        return False

    return any(node_is_hidden(node, denied_type_ids) for node in chain)


class TypeVisibility:
    """
    The nodes a reader may see, by Type alone: a node of an excluded Type is hidden
    """

    def __init__(self, excluded_type_ids: Collection[int] = ()) -> None:
        """
        Args:
            excluded_type_ids (Collection[int]): The Types whose nodes are hidden
        """
        self._excluded: frozenset[int] = frozenset(excluded_type_ids)

    @property
    def excluded_type_ids(self) -> frozenset[int]:
        """
        The Types whose nodes are hidden outright - what a read's query may leave out by ``type_id``

        Returns:
            frozenset[int]: Their public_ids
        """
        return self._excluded

    @property
    def judges_objects(self) -> bool:
        """
        Whether some nodes are judged by their object, beyond their Type - only then do the reads collect what that
        judgement needs

        Returns:
            bool: False - by Type alone
        """
        return False

    def hidden_nodes(self, nodes: Iterable[dict[str, Any]]) -> frozenset[int]:
        """
        Which of the given nodes are hidden themselves (their ancestors not considered)

        Args:
            nodes (Iterable[dict[str, Any]]): Stored or canonical CmdbLocation documents

        Returns:
            frozenset[int]: The hidden nodes' public_ids; the synthetic root never among them
        """
        return frozenset(node[LocationKey.PUBLIC_ID.value] for node in nodes
                         if node.get(LocationKey.PUBLIC_ID.value) != RootLocationDefault.PUBLIC_ID
                         and node_is_hidden(node, self.excluded_type_ids))

    def chain_hidden(self, chain: list[dict[str, Any]]) -> bool:
        """
        Whether a node is hidden from the reader - itself or a node above it

        Args:
            chain (list[dict[str, Any]]): The node and its ancestors, in any order

        Returns:
            bool: True when any node of the chain is hidden
        """
        return bool(self.hidden_nodes(chain))

    def visible(self, nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        The given nodes the reader may see themselves, in their order

        Args:
            nodes (list[dict[str, Any]]): Stored or canonical CmdbLocation documents

        Returns:
            list[dict[str, Any]]: The visible ones
        """
        hidden: frozenset[int] = self.hidden_nodes(nodes)

        return [node for node in nodes if node.get(LocationKey.PUBLIC_ID.value) not in hidden]


# The visibility of a read that hides nothing - an internal one, or a reader denied nothing
EVERY_NODE_VISIBLE: TypeVisibility = TypeVisibility()
