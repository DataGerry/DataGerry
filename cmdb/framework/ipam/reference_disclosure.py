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
What an IPAM refusal may say about the objects that caused it

The IPAM invariants are judged over every stored object - a subnet still referenced by an interface row on an object of
a Type the caller may not READ still blocks its delete, an IP such an object uses is still taken. The **read** is
unscoped, deliberately. The **answer** is not: a refusal names an object only when the caller may READ its Type and
counts the rest ("…, plus 3 object(s) you cannot see"), the rule the reports, the reference listing and the cable views
follow (a hidden object is never named).

``hidden_types_of`` hands the refusals the caller's hidden objects lazily (``HiddenObjects``): the grants are read once,
and only when a refusal actually has an object to describe - an allowed write or delete reads nothing more. An object is
hidden when its Type is held on no object at all, or when the Type is held only through conditional assignments and the
object does not match one (its object read once, through ``scope_filter``). ``NO_HIDDEN_OBJECTS`` is the answer for a
caller nothing is hidden from (an internal check, a test), and every parameter's default; ``hidden_types_from`` the one
for a caller whose denied Types were read already (every object of them hidden)
"""
from collections.abc import Iterable, Mapping
from functools import cached_property
from typing import Any

from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import (
    ObjectReach,
    admitted_object_ids,
    denied_type_ids,
    object_reach,
    scope_filter,
)
from cmdb.models.access_model import ScopeOperation
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.framework.ipam.references_constants import (
    HIDDEN_REFERENCES_JOIN,
    HIDDEN_REFERENCES_PART,
    MORE_REFERENCES_PART,
    REFERENCE_ID_SEPARATOR,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'NO_HIDDEN_OBJECTS', 'HiddenObjects', 'describe_reference_ids', 'hidden_types_from', 'hidden_types_of',
]


class HiddenObjects:
    """
    The objects a reader may not see, answered lazily - per object, or as a filter for a query

    Three kinds: for a user (the engine's VIEW reach, a conditionally held Type judged per object), for a pre-read list
    of denied Types (every object of them hidden), and for nobody (nothing hidden). Calling it answers the Types not
    held in full - the Type-level list every caller used before objects were judged, still fail closed
    """

    def __init__(self, user: CmdbUser | None = None, type_ids: Iterable[int] | None = None) -> None:
        """
        Args:
            user (CmdbUser | None): The reader, whose VIEW decides; None for a pre-read list or nobody
            type_ids (Iterable[int] | None): The pre-read denied Types, when there is no user; None hides nothing
        """
        self._user: CmdbUser | None = user
        self._listed: frozenset[int] = frozenset(type_ids or ())
        self._admitted: dict[int, bool] = {}

    @cached_property
    def _reach(self) -> ObjectReach | None:
        """The reader's reach, read on first use; None without a reader"""
        return object_reach(self._user, ScopeOperation.VIEW) if self._user is not None else None

    @cached_property
    def _denied(self) -> frozenset[int]:
        """The Types not held in full, read on first use"""
        if self._user is None:
            return self._listed

        return frozenset(denied_type_ids(self._user, ScopeOperation.VIEW))

    def __call__(self) -> frozenset[int]:
        """
        The Types not held in full - every object of them treated as hidden (the Type-level answer)

        Raises:
            BaseManagerGetError: When the grants or the Types could not be read

        Returns:
            frozenset[int]: Their public_ids
        """
        return self._denied

    def hides_type(self, type_id: Any) -> bool:
        """
        Whether a Type is held on no object at all - its definition and every object of it hidden

        Args:
            type_id (Any): The Type's public_id

        Raises:
            BaseManagerGetError: When the grants could not be read

        Returns:
            bool: True when nothing of it is reached
        """
        if self._reach is None:
            return type_id in self._listed

        return self._reach.hides_type(type_id)

    def hidden_ids(self, type_ids: Mapping[Any, Any]) -> frozenset[Any]:
        """
        Which of the given objects are hidden - the objects of conditionally held Types read once, together

        Args:
            type_ids (Mapping[Any, Any]): The objects' Type ids, by public_id

        Raises:
            BaseManagerGetError: When the grants, a condition's references or the objects could not be read

        Returns:
            frozenset[Any]: The hidden public_ids
        """
        if self._reach is None:
            return frozenset(object_id for object_id, type_id in type_ids.items() if type_id in self._listed)

        reach: ObjectReach = self._reach
        hidden: set[Any] = {object_id for object_id, type_id in type_ids.items() if reach.hides_type(type_id)}
        judged: list[Any] = [object_id for object_id, type_id in type_ids.items() if reach.judges_objects(type_id)]
        pending: list[Any] = [object_id for object_id in judged if object_id not in self._admitted]

        if pending:
            admitted: frozenset[int] = admitted_object_ids(self._user, ScopeOperation.VIEW, pending)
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

    def object_criteria(self) -> dict[str, Any]:
        """
        The CmdbObject filter for the objects the reader may see - for a query counting or listing them

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The filter; empty when nothing is hidden
        """
        if self._user is not None:
            return scope_filter(self._user, ScopeOperation.VIEW)

        return {CmdbObjectKey.TYPE_ID.value: {'$nin': sorted(self._listed)}} if self._listed else {}


# The hidden objects of a caller nothing is hidden from (an internal check, a test) - every parameter's default.
# Holds no reader, so it reads nothing and keeps no state
NO_HIDDEN_OBJECTS: HiddenObjects = HiddenObjects()


def hidden_types_from(type_ids: Iterable[int] | None) -> HiddenObjects:
    """
    The hidden objects of a caller whose denied Types were already read - every object of them

    Args:
        type_ids (Iterable[int] | None): The denied Types' public_ids; None hides nothing

    Returns:
        HiddenObjects: Hiding the objects of those Types
    """
    return HiddenObjects(type_ids=type_ids)


def hidden_types_of(request_user: CmdbUser) -> HiddenObjects:
    """
    The caller's hidden objects, read lazily - once per request, and only when a refusal or a label has an object to
    describe; a bulk delete naming references on several targets reads them once

    Args:
        request_user (CmdbUser): The caller, whose VIEW decides what may be named

    Returns:
        HiddenObjects: The caller's hidden objects
    """
    return HiddenObjects(user=request_user)


def describe_reference_ids(listed: list[int], more: int, hidden: int) -> str:
    """
    The id description of a delete guard's 400: the listed readable ids, then the counts

    Args:
        listed (list[int]): The readable ids named, in their listing order
        more (int): How many more readable objects there are past the listed ones
        hidden (int): How many objects of Types the caller may not READ there are

    Returns:
        str: E.g. ``"1, 2"``, ``"1, 2 and 135 more"``, ``"1, 2 and 135 more, plus 3 object(s) you cannot see"``,
            ``"3 object(s) you cannot see"``; empty when there is nothing to describe
    """
    readable: str = REFERENCE_ID_SEPARATOR.join(str(public_id) for public_id in listed)

    if readable and more:
        readable = MORE_REFERENCES_PART.format(listed=readable, more=more)

    if not hidden:
        return readable

    hidden_part: str = HIDDEN_REFERENCES_PART.format(hidden=hidden)

    return f'{readable}{HIDDEN_REFERENCES_JOIN}{hidden_part}' if readable else hidden_part
