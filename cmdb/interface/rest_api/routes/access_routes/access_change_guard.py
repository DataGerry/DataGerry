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
The guard of a user group delete, which takes the group's access assignments along

Deleting assignments is an assignment write: a group holding any needs the assignment edit right besides the group
delete right. No Type is judged - deny by default leaves a Type no group is assigned visible to the administrators
"""
from flask import abort

from cmdb.manager import AccessAssignmentsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import AccessAssignmentKey
from cmdb.models.user_model import CmdbUser
from cmdb.interface.route_utils import user_has_right
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import AccessRightName, AccessRouteMessage
# -------------------------------------------------------------------------------------------------------------------- #


def group_assignment_ids(request_user: CmdbUser, group_id: int) -> list[int]:
    """
    The assignments granting to a user group - they are deleted with it

    Args:
        request_user (CmdbUser): The caller
        group_id (int): The group's public_id

    Raises:
        AccessAssignmentsManagerGetError: When the read fails

    Returns:
        list[int]: Their public_ids, in stored order
    """
    assignments: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS, request_user)

    return [assignment[AccessAssignmentKey.PUBLIC_ID.value]
            for assignment in assignments.assignments_of_group(group_id)]


def guard_group_delete(request_user: CmdbUser, group_id: int) -> None:
    """
    Judges a user group delete, which takes the group's assignments along - deleting assignments is an assignment
    write, so a group holding any needs the assignment edit right as well, as the scope role delete's cascade does

    Args:
        request_user (CmdbUser): The caller
        group_id (int): The group's public_id

    Raises:
        HTTPException: 403 naming the assignment edit right
    """
    if group_assignment_ids(request_user, group_id) and not user_has_right(AccessRightName.ASSIGNMENT_EDIT.value,
                                                                           request_user):
        abort(403, AccessRouteMessage.MISSING_RIGHT.value.format(right=AccessRightName.ASSIGNMENT_EDIT.value))
