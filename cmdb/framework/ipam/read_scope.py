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
existing object, not only the visible ones, because the rule they enforce is global: a check filtered by the
caller's access rules would report an overlapping CIDR as valid and the write would then accept it. Those callers
pass no user and get an unscoped read (``UNSCOPED_READ``).
"""
from logging import Logger, getLogger

from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import RecordReadScope
from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS, HiddenObjects
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

__all__: list[str] = [
    'IpamReadScope',
    'UNSCOPED_READ',
    'resolve_read_scope',
]


class IpamReadScope(RecordReadScope):
    """
    What one IPAM request's reader may see - the access engine's record read scope (``object_filter``, ``narrow``),
    plus the hidden objects in the shape the IPAM refusals take
    """

    def __init__(self, user: CmdbUser | None) -> None:
        """
        Args:
            user (CmdbUser | None): The reader; None reads unscoped (an invariant check)
        """
        super().__init__(user)
        self._hidden: HiddenObjects | None = None

    @property
    def hidden(self) -> HiddenObjects:
        """
        The objects the reader may not see - for a mask of rows already read, or the person labels

        Returns:
            HiddenObjects: Nothing hidden when unscoped
        """
        if self._hidden is None:
            self._hidden = NO_HIDDEN_OBJECTS if self.user is None else HiddenObjects(scope=self)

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
