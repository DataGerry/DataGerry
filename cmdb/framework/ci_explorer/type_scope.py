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
Which CmdbTypes a CI Explorer neighbour may be of

Two constraints decide it, and every source of the graph - object relations, dg_location, IPAM, port connections -
applies both **inside its Mongo read**, before its share of the ``item_limit`` budget is spent:

* the caller's own ``types`` filter (an allow-list; empty allows every type)
* what the caller may READ: the Types it reaches no object of (a deny-list on stamped type ids), and the access
  engine's object filter on every object read - a Type held only through a conditional assignment answers the objects
  its condition matches (both worked out once per request)

So a capped graph counts readable neighbours only: an unreadable neighbour neither takes a slot nor - by leaving a
capped graph emptier than an uncapped one - reveals that it exists
"""
from dataclasses import dataclass, field
from typing import Any

from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS, HiddenObjects
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'NeighbourTypeScope',
    'TYPE_ID_KEY',
]

#: The key a CmdbObject document carries its type under
TYPE_ID_KEY: str = 'type_id'

#: The key a CmdbObject document carries its id under
PUBLIC_ID_KEY: str = 'public_id'

#: The Mongo operators the scope's type clause is built from
IN_OPERATOR: str = '$in'
NOT_IN_OPERATOR: str = '$nin'
AND_OPERATOR: str = '$and'


@dataclass(frozen=True)
class NeighbourTypeScope:
    """
    The neighbours a graph may hold: of a type in ``allowed`` (when it is not empty), not in ``denied``, and readable

    Attributes:
        allowed (frozenset[int]): The caller's ``types`` filter; empty allows every type
        denied (frozenset[int]): The types the caller reaches no object of
        object_filter (dict[str, Any]): The access engine's filter of the objects the caller may read; empty for none
        hidden (HiddenObjects): The objects the caller may not see - for a document already read
    """
    allowed: frozenset[int] = field(default_factory=frozenset)
    denied: frozenset[int] = field(default_factory=frozenset)
    object_filter: dict[str, Any] = field(default_factory=dict)
    hidden: HiddenObjects = NO_HIDDEN_OBJECTS

    def type_clause(self) -> dict[str, Any]:
        """
        The condition on a type_id value, for whichever key a read stores the type under

        Returns:
            dict[str, Any]: ``{'$in': [...], '$nin': [...]}`` - each half only when it constrains; empty when
                nothing does
        """
        clause: dict[str, Any] = {}

        if self.allowed:
            clause[IN_OPERATOR] = sorted(self.allowed)

        if self.denied:
            clause[NOT_IN_OPERATOR] = sorted(self.denied)

        return clause

    def object_criteria(self) -> dict[str, Any]:
        """
        The scope as a criteria fragment on a CmdbObject read

        Returns:
            dict[str, Any]: ``{'type_id': <type_clause>}`` and, when the caller may not read everything, ``'$and':
                [<object filter>]`` - merged into a read's criteria beside its own keys; empty when nothing constrains
        """
        clause: dict[str, Any] = self.type_clause()
        criteria: dict[str, Any] = {TYPE_ID_KEY: clause} if clause else {}

        if self.object_filter:
            criteria[AND_OPERATOR] = [self.object_filter]

        return criteria

    def admits(self, type_id: Any) -> bool:
        """
        Whether an object of this type may be a neighbour - for a source that reads one object by id

        Args:
            type_id (Any): The object's type_id

        Returns:
            bool: True when the type is allowed and not denied
        """
        return (not self.allowed or type_id in self.allowed) and type_id not in self.denied

    def admits_object(self, document: dict[str, Any]) -> bool:
        """
        Whether an object read by id may be a neighbour - its type admitted, and the object readable

        Args:
            document (dict[str, Any]): The CmdbObject document (``public_id``, ``type_id``)

        Returns:
            bool: True when it may
        """
        type_id: Any = document.get(TYPE_ID_KEY)

        return self.admits(type_id) and not self.hidden.hides(document.get(PUBLIC_ID_KEY), type_id)
