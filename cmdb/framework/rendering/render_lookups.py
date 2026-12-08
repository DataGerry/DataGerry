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
The types and users several renders of one request share

A bulk write renders one edit log per object it writes, and every render reads the same type and the same users.
Handed one ``RenderLookups``, each ``CmdbMultiRender`` starts from what the earlier ones read and adds what it reads
itself - its lookups only fetch the ids they do not hold yet. Types and users are shared: neither can change
while an object write runs. The objects a render references are not - a bulk write can change an object that a later
target references, and each render reads them through its own read scope. The one exception is the person selections
(``selections``), shared only where a request opts in: an update renders its edit logs only after every target is
written (``objects_bulk_update_helper.apply_object_updates``), so every render sees the persons as the request leaves
them, all made for the same user. A bulk delete renders between its deletes and does not share them

Internal renders (no access judged - the change log) share lookups of their own (``for_internal_renders``): a Type
they load may be one the user may not read, and their person selections hide nothing, so neither may reach the
user's renders. They start from the Types the user's renders read and share the users
"""
from dataclasses import dataclass, field
from typing import Any

from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

@dataclass
class RenderLookups:
    """
    The type and user lookups shared by the renders of one request, filled in place

    Attributes:
        types (dict[int, CmdbType]): The CmdbTypes read so far, by public_id
        users (dict[int, CmdbUser]): The CmdbUsers read so far, by public_id
        selections (dict[int, dict[str, Any] | None] | None): The person selections resolved so far, by object id -
            None for an id the render user may not see; the whole attribute None when the request does not share them
        internal (RenderLookups | None): The lookups of the request's internal renders, made at the first one
    """
    types: dict[int, CmdbType] = field(default_factory=dict)
    users: dict[int, CmdbUser] = field(default_factory=dict)
    selections: dict[int, dict[str, Any] | None] | None = None
    internal: 'RenderLookups | None' = field(default=None, repr=False)

    def for_internal_renders(self) -> 'RenderLookups':
        """
        The lookups the request's internal renders share - kept apart from these, made at the first call

        Returns:
            RenderLookups: The Types read so far (copied), the same users, person selections of their own when these
                share them
        """
        if self.internal is None:
            self.internal = RenderLookups(types=dict(self.types), users=self.users,
                                          selections={} if self.selections is not None else None)

        return self.internal
