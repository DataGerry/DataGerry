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
What a user reaches of the objects, for the paths that judge records carrying an object's id and its Type's id

A record of another collection - a location node, an object relation, a rack mount, a port connection, an interface
row - names an object (its ``public_id``) and stamps its Type. Such a path cannot put ``scope_filter`` on its own query,
and judging every object through ``can()`` costs a scope block per object. So it splits by Type first:

- a Type the user holds **in full** (or an unrestricted one): every record of it is visible - no object is read
- a Type the user holds **on no object at all**: every record of it is hidden - no object is read
- a Type held **only through conditional assignments**: the record is visible when its object is admitted - the objects
  of those records are read once, through ``scope_filter`` (``admitted_object_ids``)

``ObjectReach`` holds that split (no database read), ``visible_object_ids`` applies it to a batch of records,
``reachable_records_filter`` keeps the unreached Types out of a query on stamped Type ids (``access_filters.
unreachable_type_ids`` is the same as a list)
"""
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from cmdb.manager import ObjectsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import ScopeOperation
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine.access_denial import DeniedTypes, denied_types_of, id_criteria, operation_list
from cmdb.framework.access_engine.access_filters import scope_filter
from cmdb.framework.access_engine.access_grants import AccessGrants
from cmdb.framework.access_engine.access_grants_reads import load_grants
from cmdb.framework.access_engine.engine_read_errors import as_manager_read_error
# -------------------------------------------------------------------------------------------------------------------- #


@dataclass(frozen=True)
class ObjectReach:
    """
    The user's reach of the objects for some operations, by Type

    Attributes:
        full (DeniedTypes): The Types not held in full - a conditionally held Type among them
        unreachable (DeniedTypes): The Types held on no object at all
        conditional (bool): Whether any conditional assignment grants one of the operations - without one, ``full``
            and ``unreachable`` agree and no object is ever judged
    """
    full: DeniedTypes
    unreachable: DeniedTypes
    conditional: bool

    def hides_type(self, type_id: Any) -> bool:
        """
        Whether every object of a Type is hidden - the Type is held on no object

        Args:
            type_id (Any): The Type's public_id as a record stamps it

        Returns:
            bool: True when no object of it is reached
        """
        return self.unreachable.denies(type_id)

    def judges_objects(self, type_id: Any) -> bool:
        """
        Whether the objects of a Type are judged one by one - it is held only through conditional assignments

        Args:
            type_id (Any): The Type's public_id as a record stamps it

        Returns:
            bool: True when some objects of it may be reached, not all
        """
        return self.conditional and self.full.denies(type_id) and not self.unreachable.denies(type_id)

    def admits_type(self, type_id: Any) -> bool:
        """
        Whether every object of a Type is reached - held in full, or unrestricted

        Args:
            type_id (Any): The Type's public_id as a record stamps it

        Returns:
            bool: True when no object of it needs judging
        """
        return not self.full.denies(type_id)


def reach_of(grants: AccessGrants, operations: ScopeOperation | Iterable[ScopeOperation]) -> ObjectReach:
    """
    The reach the grants give for some operations - no database read

    Args:
        grants (AccessGrants): The user's grants
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held

    Raises:
        ValueError: When no operation is given

    Returns:
        ObjectReach: The split by Type
    """
    listed: list[ScopeOperation] = operation_list(operations)

    return ObjectReach(
        full=denied_types_of(grants, listed),
        unreachable=denied_types_of(grants, listed, reachable=True),
        conditional=any(grants.conditional_entries(operation) for operation in listed),
    )


@as_manager_read_error
def object_reach(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation]) -> ObjectReach:
    """
    The user's reach of the objects for some operations, by Type

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants could not be read

    Returns:
        ObjectReach: The split by Type
    """
    return reach_of(load_grants(user), operations)


@as_manager_read_error
def reachable_records_filter(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation],
                             key: str = CmdbObjectKey.TYPE_ID.value) -> dict[str, Any]:
    """
    The filter on a record's stamped Type id keeping out the Types the user reaches no object of - for a record that
    is as visible as its Type is reachable (a report, the definition of something on a Type), or the first, Type-level
    pass over records whose conditionally held objects are judged afterwards

    No database read: when every Type is restricted it is an ``$in`` of the reached Types (a record of a gone Type is
    out), otherwise a ``$nin`` of the unreached ones

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        key (str): The record's key holding the Type id. Defaults to ``type_id``

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants could not be read

    Returns:
        dict[str, Any]: The filter; empty when every Type is reached on some objects
    """
    return id_criteria(key, object_reach(user, operations).unreachable)


@as_manager_read_error
def admitted_object_ids(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation],
                        object_ids: Iterable[Any]) -> frozenset[int]:
    """
    Which of the given objects the user may perform the operations on - one read of their ids through
    ``scope_filter``, judged on the stored objects

    Nothing is read when no id is given, or when the filter restricts nothing (every given id is then admitted)

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        object_ids (Iterable[Any]): The objects' public_ids; anything but an int is never admitted

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants, a condition's references or the objects could not be read

    Returns:
        frozenset[int]: The admitted ids
    """
    candidates: list[int] = sorted({object_id for object_id in object_ids
                                    if isinstance(object_id, int) and not isinstance(object_id, bool)})

    if not candidates:
        return frozenset()

    criteria: dict[str, Any] = scope_filter(user, operations)

    if not criteria:
        return frozenset(candidates)

    objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, user)

    return frozenset(objects_manager.get_distinct(
        CmdbObjectKey.PUBLIC_ID.value,
        {'$and': [{CmdbObjectKey.PUBLIC_ID.value: {'$in': candidates}}, criteria]},
    ))


@as_manager_read_error
def visible_object_ids(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation],
                       records: Iterable[tuple[Any, Any]]) -> frozenset[int]:
    """
    The objects of a batch of records the user may perform the operations on - each record given as (its stamped Type
    id, its object's public_id)

    A Type held in full admits its records, an unreached one hides them, and the objects of the conditionally held Types
    are read once for the batch (``admitted_object_ids``)

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        records (Iterable[tuple[Any, Any]]): (type_id, object_id) per record

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants, a condition's references or the objects could not be read

    Returns:
        frozenset[int]: The visible object ids
    """
    reach: ObjectReach = object_reach(user, operations)
    visible: set[int] = set()
    judged: set[Any] = set()

    for type_id, object_id in records:
        if not isinstance(object_id, int) or isinstance(object_id, bool):
            continue

        if reach.admits_type(type_id):
            visible.add(object_id)
        elif reach.judges_objects(type_id):
            judged.add(object_id)

    return frozenset(visible | admitted_object_ids(user, operations, judged))
