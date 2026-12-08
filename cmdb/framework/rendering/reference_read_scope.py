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
Implementation of ReferenceReadScope

What the user a render is performed for may read among the objects it references. A referenced object
is read through that user's access rules, and one the user may not view renders exactly like an unset
reference. One scope serves a whole render - every hop of the prefetch - so the user's object filter is worked out
once (``scope_filter``: a conditionally granted Type answers the objects its condition matches) and an id a load did
not answer is not asked for again
"""
from typing import Any

from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import permission_operations, scope_filter
from cmdb.models.access_model import AccessControlPermission
# -------------------------------------------------------------------------------------------------------------------- #

# -------------------------------------------------------------------------------------------------------------------- #
#                                              ReferenceReadScope - CLASS                                              #
# -------------------------------------------------------------------------------------------------------------------- #
class ReferenceReadScope:
    """
    The view scope a render applies to the objects it references

    Attributes:
        user (CmdbUser | None): The user the render is performed for; None reads unscoped, as everywhere
            else in the object layer
        permission (AccessControlPermission): The permission a referenced object's type must grant
        unreturned_ids (set[int]): Ids a scoped load asked for and did not get - unreadable or missing.
            A later hop of the same render does not ask for them again
    """

    def __init__(self, user: CmdbUser | None) -> None:
        """
        Initialises the scope of one render

        Args:
            user (CmdbUser | None): The user the render is performed for
        """
        self.user: CmdbUser | None = user
        self.permission: AccessControlPermission = AccessControlPermission.READ
        self.unreturned_ids: set[int] = set()
        self._object_criteria: dict[str, Any] | None = None


    @property
    def object_criteria(self) -> dict[str, Any]:
        """
        The filter of the referenced objects the user may read, worked out on first use and then kept

        Worked out lazily: a render that references nothing never reads the grants

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The CmdbObject filter; empty without a user or when nothing is denied
        """
        if self._object_criteria is None:
            self._object_criteria = {} if self.user is None else \
                scope_filter(self.user, permission_operations(self.permission))

        return self._object_criteria
