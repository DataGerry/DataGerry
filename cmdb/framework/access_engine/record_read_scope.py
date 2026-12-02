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
What one reader may see of the objects and of the records naming them - worked out lazily, kept for the request

Every path that reads records naming an object (a relation, a location node, an IPAM row, a CI Explorer neighbour, a
refusal naming objects) needs the same four answers, and asks them through one ``RecordReadScope``:

- ``unreachable_type_ids`` - the Types the reader reaches no object of (their records hidden by the stamped Type,
  no object read)
- ``judges_objects`` - whether a conditional assignment grants the operation at all; without one no object is judged
- ``object_filter`` / ``narrow`` - the CmdbObject filter of what the reader may see (one per Type a read narrows to)
- ``hidden_ids`` / ``hides`` - which given objects are hidden: by Type first, the objects of the conditionally held
  Types read once per batch through the filter (and remembered for the request's later batches)

An unscoped scope (no reader - an internal check) hides nothing and reads nothing
"""
from collections.abc import Iterable, Mapping
from functools import cached_property
from typing import Any

from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine.access_filters import scope_filter, unreachable_type_ids
from cmdb.framework.access_engine.access_reach import ObjectReach, admitted_object_ids, object_reach
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['RecordReadScope']


class RecordReadScope:
    """
    What one reader may see - every answer read on first use and kept
    """

    def __init__(self, user: CmdbUser | None,
                 operations: ScopeOperation | Iterable[ScopeOperation] = ScopeOperation.VIEW) -> None:
        """
        Args:
            user (CmdbUser | None): The reader; None reads unscoped (an internal check)
            operations (ScopeOperation | Iterable[ScopeOperation]): What the reader must hold. Defaults to VIEW
        """
        self.user: CmdbUser | None = user
        self.operations: ScopeOperation | list[ScopeOperation] = operations if isinstance(
            operations, ScopeOperation) else list(operations)
        self._filters: dict[int | None, dict[str, Any]] = {}
        self._admitted: dict[Any, bool] = {}

    @cached_property
    def reach(self) -> ObjectReach | None:
        """
        The reader's reach by Type - None when unscoped

        Raises:
            BaseManagerGetError: When the grants could not be read
        """
        return object_reach(self.user, self.operations) if self.user is not None else None

    @cached_property
    def unreachable_type_ids(self) -> list[int]:
        """
        The Types the reader reaches no object of, ascending - empty when unscoped

        Raises:
            BaseManagerGetError: When the grants, the Types or the objects' Type ids could not be read
        """
        return unreachable_type_ids(self.user, self.operations) if self.user is not None else []

    @property
    def judges_objects(self) -> bool:
        """
        Whether a conditional assignment grants the operations - only then is an object judged by itself

        Raises:
            BaseManagerGetError: When the grants could not be read
        """
        return self.reach is not None and self.reach.conditional

    def object_filter(self, type_id: int | None = None) -> dict[str, Any]:
        """
        The filter of the objects the reader may see

        Args:
            type_id (int | None): The one Type the read narrows to already, when it does; None for any Type

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The CmdbObject filter; empty when unscoped or nothing is denied
        """
        if self.user is None:
            return {}

        if type_id not in self._filters:
            self._filters[type_id] = scope_filter(self.user, self.operations, type_id)

        return self._filters[type_id]

    def narrow(self, criteria: dict[str, Any], type_id: int | None = None) -> dict[str, Any]:
        """
        A read's criteria narrowed to the objects the reader may see - the caller's criteria left as they are

        Args:
            criteria (dict[str, Any]): The read's criteria
            type_id (int | None): The one Type ``criteria`` narrows to, when it does; None for a read by id or over
                several Types

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The criteria, ANDed with the filter when there is one
        """
        visible: dict[str, Any] = self.object_filter(type_id)

        return {'$and': [criteria, visible]} if visible else criteria

    def hides_anything(self) -> bool:
        """
        Whether anything can be hidden - a Type not held in full. From the grants alone, no Type or object read

        Raises:
            BaseManagerGetError: When the grants could not be read

        Returns:
            bool: True when some object may be hidden; False when unscoped
        """
        return self.reach is not None and not self.reach.full.denies_nothing()

    def hides_type(self, type_id: Any) -> bool:
        """
        Whether a Type is held on no object at all - every object of it hidden

        Args:
            type_id (Any): The Type's public_id

        Raises:
            BaseManagerGetError: When the grants could not be read

        Returns:
            bool: True when no object of it is reached; False when unscoped
        """
        return self.reach is not None and self.reach.hides_type(type_id)

    def hidden_ids(self, type_ids: Mapping[Any, Any]) -> frozenset[Any]:
        """
        Which of the given objects are hidden - the objects of conditionally held Types read once, together

        Args:
            type_ids (Mapping[Any, Any]): The objects' Type ids, by public_id

        Raises:
            BaseManagerGetError: When the grants, a condition's references or the objects could not be read

        Returns:
            frozenset[Any]: The hidden public_ids; none when unscoped
        """
        if self.reach is None:
            return frozenset()

        reach: ObjectReach = self.reach
        hidden: set[Any] = {object_id for object_id, type_id in type_ids.items() if reach.hides_type(type_id)}
        judged: list[Any] = [object_id for object_id, type_id in type_ids.items() if reach.judges_objects(type_id)]
        pending: list[Any] = [object_id for object_id in judged if object_id not in self._admitted]

        if pending:
            admitted: frozenset[int] = admitted_object_ids(self.user, self.operations, pending)
            self._admitted.update({object_id: object_id in admitted for object_id in pending})

        return frozenset(hidden | {object_id for object_id in judged if not self._admitted.get(object_id, False)})

    def hides(self, object_id: Any, type_id: Any) -> bool:
        """
        Whether one object is hidden

        Args:
            object_id (Any): The object's public_id
            type_id (Any): Its Type's public_id

        Raises:
            BaseManagerGetError: When a read fails

        Returns:
            bool: True when the reader may not see it
        """
        return object_id in self.hidden_ids({object_id: type_id})
