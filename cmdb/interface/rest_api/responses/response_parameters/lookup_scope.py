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
The caller's access rules inside a client-supplied ``$lookup`` into the objects

**Why a join needs its own access filter.** The access filter of a list route is a ``$match`` on the **outer**
documents. A client ``$lookup`` into ``framework.objects`` pulls whole object documents into an array of
an outer document that has already passed, so the exclusion never sees them - and the client's own
``$match`` after the join can test their values: the total (or whether any row comes back) answers "does a
hidden object's field match my guess?", which reads any value of any hidden object one guess at a time.
Dropping the array from the response does not help, because the test runs inside the database.

**What this module does.** ``scope_object_lookups`` puts the caller's object filter (the access engine's,
``access_engine.scope_filter``) at the start of every
``$lookup``'s sub-pipeline that targets ``framework.objects`` - at any depth, since a ``$lookup``'s own
pipeline may join again. For the ``localField`` / ``foreignField`` form the filter goes into a
``pipeline`` next to the two fields, which MongoDB 5.0+ runs as an additional filter on the joined
documents. A join then sees exactly the objects the caller may read - the rule ``?search=`` already follows
- and nothing else about the query changes. A join into any other collection is left as it is: the client
pipeline guard refuses every other target, so only server-built criteria carry one.

**Where it runs.** On the client's filter as it enters, once the request user is known
(``scope_client_filter_lookups`` from the parameter decorators of ``APIBlueprint``) - the one place every
``?filter=`` passes through, including the routes that read the filter without the access filter at all
(the ISMS reports and every list that iterates without a user). It reads the caller's grants (once per request), and
only for a filter that joins the objects.

The caller's own value is never modified: a new criteria is built, so the ``filter`` echoed in a list
response stays what the client sent and does not reveal which types are denied
"""
from typing import Any

from cmdb.interface.rest_api.responses.response_parameters.response_parameters_constants import (
    LookupKey,
    OBJECTS_LOOKUP_TARGET,
)
from cmdb.framework.access_engine import scope_filter
from cmdb.models.access_model import ScopeOperation
from cmdb.utils import Builder
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'filter_joins_objects',
    'scope_client_filter_lookups',
    'scope_object_lookups',
]

#: The stage key of a join, as a client filter spells it
LOOKUP_STAGE: str = '$lookup'

#: Raised when a filter joins the objects but no request user is known to scope the join for
UNSCOPED_OBJECT_JOIN_MESSAGE: str = (
    "A '$lookup' into the objects can only be run for a known user - the join is narrowed to the types they may read!"
)


def filter_joins_objects(criteria: Any) -> bool:
    """
    Whether a client filter contains a ``$lookup`` into ``framework.objects``, at any depth

    Args:
        criteria (Any): The parsed ``?filter=`` - a filter document or a list of stages

    Returns:
        bool: True when at least one join targets the objects
    """
    if not isinstance(criteria, list):
        return False

    return any(_stage_joins_objects(stage) for stage in criteria)


def _stage_joins_objects(stage: Any) -> bool:
    """
    Whether one stage is, or nests, a ``$lookup`` into ``framework.objects``

    Args:
        stage (Any): One element of a list-shaped filter

    Returns:
        bool: True when the stage joins the objects itself or inside its own pipeline
    """
    lookup: Any = stage.get(LOOKUP_STAGE) if isinstance(stage, dict) else None

    if not isinstance(lookup, dict):
        return False

    return lookup.get(LookupKey.FROM.value) == OBJECTS_LOOKUP_TARGET or filter_joins_objects(
        lookup.get(LookupKey.PIPELINE.value)
    )


def scope_object_lookups(criteria: Any, scope_criteria: dict[str, Any]) -> Any:
    """
    Narrows every ``$lookup`` into ``framework.objects`` to the objects the caller may read

    Answers a NEW criteria and leaves the given one untouched. Nothing changes when nothing is denied or the
    filter is a filter document (which cannot hold a stage)

    Args:
        criteria (Any): The parsed ``?filter=`` - a filter document or a list of stages
        scope_criteria (dict[str, Any]): The caller's object filter (``access_engine.scope_filter``); empty when nothing
            is denied

    Returns:
        Any: The criteria with each object join opening on the caller's object filter
    """
    if not scope_criteria or not isinstance(criteria, list):
        return criteria

    return [_scope_stage(stage, scope_criteria) for stage in criteria]


def _scope_stage(stage: Any, scope_criteria: dict[str, Any]) -> Any:
    """
    Scopes one stage: a ``$lookup`` is rebuilt, every other stage is returned as it is

    Args:
        stage (Any): One element of a list-shaped filter
        scope_criteria (dict[str, Any]): The caller's object filter

    Returns:
        Any: The stage, with its join narrowed when it is one
    """
    lookup: Any = stage.get(LOOKUP_STAGE) if isinstance(stage, dict) else None

    if not isinstance(lookup, dict):
        return stage

    return {LOOKUP_STAGE: _scope_lookup(lookup, scope_criteria)}


def _scope_lookup(lookup: dict[str, Any], scope_criteria: dict[str, Any]) -> dict[str, Any]:
    """
    Rebuilds one ``$lookup`` body: its own pipeline scoped recursively, and opened by the caller's object
    filter when it joins the objects

    A join into the objects without a pipeline (the ``localField`` / ``foreignField`` form) gets one holding
    only the object filter

    Args:
        lookup (dict[str, Any]): The body of a ``$lookup`` stage
        scope_criteria (dict[str, Any]): The caller's object filter

    Returns:
        dict[str, Any]: A new body; the given one is not modified
    """
    nested: Any = lookup.get(LookupKey.PIPELINE.value)
    scoped_nested: list[Any] = scope_object_lookups(nested, scope_criteria) if isinstance(nested, list) else []

    if lookup.get(LookupKey.FROM.value) == OBJECTS_LOOKUP_TARGET:
        scoped_nested = [Builder.match_(scope_criteria), *scoped_nested]

    if not scoped_nested and LookupKey.PIPELINE.value not in lookup:
        return dict(lookup)

    return {**lookup, LookupKey.PIPELINE.value: scoped_nested}


def scope_client_filter_lookups(criteria: Any, request_user: Any) -> Any:
    """
    Narrows a client filter's object joins to the objects the request user may view

    Resolves the caller's object filter only when the filter joins the objects, so an ordinary filter costs nothing

    Args:
        criteria (Any): The parsed, guard-checked ``?filter=``
        request_user (Any): The CmdbUser the request is made for, or None when the route knows none

    Raises:
        ValueError: When the filter joins the objects and no request user is known

    Returns:
        Any: The criteria to run - the given one when there is nothing to scope
    """
    if not filter_joins_objects(criteria):
        return criteria

    if request_user is None:
        raise ValueError(UNSCOPED_OBJECT_JOIN_MESSAGE)

    return scope_object_lookups(criteria, scope_filter(request_user, ScopeOperation.VIEW))
