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
What an IPAM reader may see

The IPAM views read CmdbObjects that belong to other people: a subnet's IP table is built from the
``dg-ipam-interface`` rows of servers, clients and anything else carrying one, and a supernet's overview from its
subnets. Whether the reader may see one is the access engine's object decision - a Type held only through a
conditional assignment shows the objects its condition matches.

``resolve_read_scope`` turns the requesting user into an ``IpamReadScope`` **once per request**, and every read below
narrows its criteria through it (``narrow`` - the engine's ``scope_filter``, ANDed in) or asks it which objects to mask
(``hidden`` - a ``HiddenObjects``). A read by id stays **untyped** (``narrow(criteria)``): a filter narrowed to the
special Type would let an object of another, unreadable Type through to the "not a SUPERNET" refusal instead of the
"not found" one.

**Presentation reads scope; invariant reads must not.** The validators check a candidate against every
existing object, not only the visible ones, because the rule they enforce is global: an ACL-filtered
check would report an overlapping CIDR as valid and the write would then accept it. Those callers pass
no user and get an unscoped read (``UNSCOPED_READ``).
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import scope_filter
from cmdb.models.access_model import ScopeOperation
from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS, HiddenObjects, hidden_types_of
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

__all__: list[str] = [
    'IpamReadScope',
    'UNSCOPED_READ',
    'resolve_read_scope',
]


class IpamReadScope:
    """
    What one IPAM request's reader may see - worked out on first use and kept for the request
    """

    def __init__(self, user: CmdbUser | None) -> None:
        """
        Args:
            user (CmdbUser | None): The reader; None reads unscoped (an invariant check)
        """
        self.user: CmdbUser | None = user
        self._filters: dict[int | None, dict[str, Any]] = {}
        self._hidden: HiddenObjects | None = None

    def object_filter(self, type_id: int | None = None) -> dict[str, Any]:
        """
        The filter of the objects the reader may see

        Args:
            type_id (int | None): The one Type the read is narrowed to already, when it is; None for any Type

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The CmdbObject filter; empty when unscoped or nothing is denied
        """
        if self.user is None:
            return {}

        if type_id not in self._filters:
            self._filters[type_id] = scope_filter(self.user, ScopeOperation.VIEW, type_id)

        return self._filters[type_id]

    def narrow(self, criteria: dict[str, Any], type_id: int | None = None) -> dict[str, Any]:
        """
        A read's criteria narrowed to the objects the reader may see - the caller's criteria left as they are

        Args:
            criteria (dict[str, Any]): The read's criteria
            type_id (int | None): The one Type ``criteria`` already narrows to, when it does - only then may the
                filter be the Type's own; None for a read by id or over several Types

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The criteria, ANDed with the filter when there is one
        """
        visible: dict[str, Any] = self.object_filter(type_id)

        return {'$and': [criteria, visible]} if visible else criteria

    @property
    def hidden(self) -> HiddenObjects:
        """
        The objects the reader may not see - for a mask of rows already read, or the person labels

        Returns:
            HiddenObjects: Nothing hidden when unscoped
        """
        if self._hidden is None:
            self._hidden = NO_HIDDEN_OBJECTS if self.user is None else hidden_types_of(self.user)

        return self._hidden


# An unscoped read - an invariant check judged over every object
UNSCOPED_READ: IpamReadScope = IpamReadScope(None)


def resolve_read_scope(request_user: CmdbUser | None) -> IpamReadScope:
    """
    The read scope of one IPAM request

    Args:
        request_user (CmdbUser | None): The user the read is performed for, or None for an unscoped read - which is
            what an invariant check passes

    Returns:
        IpamReadScope: The scope; ``UNSCOPED_READ`` without a user
    """
    return UNSCOPED_READ if request_user is None else IpamReadScope(request_user)
