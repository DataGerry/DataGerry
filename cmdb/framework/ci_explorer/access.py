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
Object-ACL filtering for the CI Explorer graph

The ACL is applied to **every** source - object relations, dg_location, IPAM, and the focal object
itself - not only to the one a caller enters through. Without that, a user who can open the CI
Explorer learns the label, type and neighbourhood of objects they are not allowed to read anywhere
else in the product.

Whether the caller may read a neighbour is the access engine's object decision - a Type held only through a
conditional assignment answers the objects its condition matches. It is asked twice:

* **once before any source reads** - ``load_unreachable_type_ids`` (the Types reached on no object, for the stamped
  type ids of the relation edges) and the engine's object filter on every object read (``type_scope.
  NeighbourTypeScope``), so unreadable neighbours spend none of the ``item_limit`` budget. Were they read and dropped
  afterwards, a capped graph would come back emptier than an uncapped one - fewer nodes than the cap while readable
  neighbours exist, and, by trying caps, a count of what the caller may not see. The focal object is judged itself
  straight away
* **once over the objects actually loaded** - ``collect_hidden_object_ids``, one batch, as the safety net that keeps an
  object whose access changed between the two reads out of the payload

Two rules govern what comes out:

**A denied neighbour is omitted silently.** No placeholder node, no count, no slot of the cap - nothing in the
payload that distinguishes "there is a neighbour you may not see" from "there is no neighbour". A placeholder,
or a cap spent on it, would leak exactly what the ACL hides: that the object exists.

**A denied focal object is a 404, identical to a missing one.** Same reasoning - a 403 would confirm
the object exists. ``build_ci_explorer_graph`` raises ``CiExplorerTargetNotFoundError`` for both, so
the route needs no new branch and the frontend no new state.

An object whose ``type_id`` resolves to no CmdbType at all is judged like everywhere else by the engine (an
unrestricted Type passes; with every Type restricted it is hidden). Such an object is dropped a step later anyway, by
``resolve_composable``, because it has no type to draw
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import unreachable_type_ids
from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from cmdb.framework.ipam.reference_disclosure import HiddenObjects
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

#: The CI Explorer is a read surface, so READ is the only permission any of its nodes is checked for
CI_EXPLORER_PERMISSION: AccessControlPermission = AccessControlPermission.READ

PUBLIC_ID_KEY: str = 'public_id'
TYPE_ID_KEY: str = 'type_id'


def load_unreachable_type_ids(user: CmdbUser | None) -> frozenset[int]:
    """
    Reads, once per request, the CmdbTypes the requesting user reaches no object of

    Known before any source reads, it keeps the edges to such neighbours out of the relation read (their stamped type
    ids); the objects of every other Type are judged by the access engine's object filter on each object read

    Args:
        user (CmdbUser | None): The CmdbUser the request was made for, or None to skip the check

    Raises:
        BaseManagerGetError: When the grants or the Types could not be read

    Returns:
        frozenset[int]: public_ids of the CmdbTypes the user reaches no object of; empty without a user
    """
    if user is None:
        return frozenset()

    return frozenset(unreachable_type_ids(user, ScopeOperation.VIEW))


def collect_hidden_object_ids(documents: list[dict[str, Any]], hidden: HiddenObjects) -> frozenset[int]:
    """
    Resolves which of the loaded objects the requesting user may NOT read - one batch for the whole graph

    Args:
        documents (list[dict[str, Any]]): Every CmdbObject loaded for the graph
        hidden (HiddenObjects): The objects the user may not see

    Raises:
        BaseManagerGetError: When the grants, a condition's references or the objects could not be read

    Returns:
        frozenset[int]: public_ids of the objects that must not appear in the response; empty when nothing is
            hidden, which is the common case
    """
    hidden_ids: frozenset[int] = hidden.hidden_ids({document.get(PUBLIC_ID_KEY): document.get(TYPE_ID_KEY)
                                                    for document in documents})

    if hidden_ids:
        LOGGER.debug("[ci_explorer] %s of the %s objects in scope are hidden from the user",
                     len(hidden_ids), len(documents))

    return hidden_ids


def is_denied(document: dict[str, Any], hidden_object_ids: set[int] | frozenset[int]) -> bool:
    """
    Whether one object document is one the requesting user may not read

    Args:
        document (dict[str, Any]): A CmdbObject document
        hidden_object_ids (set[int] | frozenset[int]): The hidden objects (``collect_hidden_object_ids``)

    Returns:
        bool: True when the object must not appear in the response
    """
    return document.get(PUBLIC_ID_KEY) in hidden_object_ids


def filter_accessible_objects(
        documents: list[dict[str, Any]],
        hidden_object_ids: set[int] | frozenset[int]) -> list[dict[str, Any]]:
    """
    Drops every object the requesting user may not read, keeping the order of the rest

    Applied before the enrichment pass rather than after it, so a hidden object costs no summary or
    dg_location lookup and never reaches the composers. With nothing hidden the input list is
    returned unchanged

    Args:
        documents (list[dict[str, Any]]): Every CmdbObject in scope - root, relation, location, IPAM
        hidden_object_ids (set[int] | frozenset[int]): The hidden objects (``collect_hidden_object_ids``)

    Returns:
        list[dict[str, Any]]: The documents the requesting user may read
    """
    if not hidden_object_ids:
        return documents

    return [document for document in documents if not is_denied(document, hidden_object_ids)]
