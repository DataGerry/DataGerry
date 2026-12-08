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
Rights, request keys and query parameters of the Rack REST routes
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

class RackRight(BaseStrEnum):
    """
    Right identifiers guarding the Rack REST routes

    Every membership and placement write is guarded by EDIT: the requirement lists "add or remove an
    object" separately from "edit the values of the Rack", but both are the same right - there is no
    dedicated mount right. These guard the RACK ROUTES. The caller's access rules apply on top, to both objects a
    route touches (``rack_access_helper``): every read asks view on the Rack, every membership write view and edit
    on the Rack AND on the member (a membership write moves the member's location), each object judged with its
    scope conditions, and the picker and the overview show only what the caller may read of the members. A Rack is
    an ordinary CmdbObject, created and deleted through the object routes behind the object rights - so the family
    has no add or delete right
    """
    VIEW = 'base.framework.rack.view'
    EDIT = 'base.framework.rack.edit'


class RackMountRequestKey(BaseStrEnum):
    """
    Body keys a mount request may carry

    RACK_ID is deliberately absent: the rack comes from the URL, never from the body, so a request can
    not move a mount into a different rack by editing its payload.

    KIND says what is being created - a MOUNT (the default, so every existing client is unaffected), a
    RESERVATION or a BLOCKER. OBJECT_ID belongs to a MOUNT alone; START_DATE, END_DATE and COLOR to a
    RESERVATION alone; LABEL to any of them. Which of these a kind may carry is enforced by
    cmdb.framework.rack.occupant_validator, which refuses the wrong ones rather than dropping them.

    MOUNT_ID is accepted by the pre-validation route only, to say "I am validating a MOVE of this existing
    mount" - which excludes it from its own overlap and membership checks, exactly as the PATCH does
    """
    OBJECT_ID = 'object_id'
    KIND = 'kind'
    LABEL = 'label'
    START_DATE = 'start_date'
    END_DATE = 'end_date'
    COLOR = 'color'
    AREA = 'area'
    START_SLOT = 'start_slot'
    HEIGHT = 'height'
    POSITION = 'position'
    MOUNT_ID = 'mount_id'


class RackMountParam(BaseStrEnum):
    """
    Query parameters of the mount read routes

    ONLY_UNMOUNTED belongs to the assignable-objects picker, which by default also offers the objects
    held by ANOTHER rack (mounting one moves it). It narrows the list back to the objects in no rack at
    all - which a ``?filter=`` can not express, because the rack a candidate sits in is resolved after
    the query and filtering on it in the frontend would break the paging
    """
    AREA = 'area'
    HEIGHT = 'height'
    ONLY_UNMOUNTED = 'only_unmounted'


class RackValidationResponseKey(BaseStrEnum):
    """
    Response-envelope keys of the mount pre-validation route

    Same shape as every /ipam/validate/* route: VALID is the boolean summary and ERRORS carries the reasons,
    so a frontend that already speaks to those routes meets a familiar answer. The per-error keys are named
    in ValidationErrorKey
    """
    VALID = 'valid'
    ERRORS = 'errors'


class RackConflictKey(BaseStrEnum):
    """
    Keys of the shrink pre-check response

    HEIGHT echoes the height that was tested, so a frontend holding several in-flight checks can tell
    which answer belongs to which candidate height
    """
    HEIGHT = 'height'
    CONFLICTS = 'conflicts'
    TOTAL = 'total'


class RackMountRouteError(BaseStrEnum):
    """
    Messages the mount routes report for a malformed or impossible request

    The geometry messages live in cmdb.framework.rack.rack_constants; these are the route-level ones
    """
    MISSING_OBJECT_ID = 'An object_id is required to mount an object into a Rack!'
    INVALID_OBJECT_ID = "'{value}' is not a valid object_id!"
    MOUNT_NOT_FOUND = 'No mount with ID {mount_id} exists in Rack {rack_id}!'
    UNKNOWN_AREA_FILTER = "'{area}' is not a valid Rack area to filter by. Allowed: {allowed}"
    MISSING_HEIGHT = "A 'height' to check against is required!"
    INVALID_HEIGHT = "'{value}' is not a valid Rack height to check against!"
    RACK_BUSY = 'Another change to the slots of Rack {rack_id} is in progress - try again!'


class RackAssignableError(BaseStrEnum):
    """
    Messages of the assignable-objects picker when one of its reads fails (HTTP 400)

    One per read, so the answer says which part of the picker could not be built
    """
    CANDIDATES_FAILED = 'Failed to retrieve the objects assignable to the Rack!'
    DETAILS_FAILED = 'Failed to retrieve the Rack or the details of the objects assignable to it!'
    MOUNTS_FAILED = 'Failed to retrieve the objects already mounted in a Rack!'
    TYPES_FAILED = 'Failed to retrieve the Rack types!'


class RackAccessError(BaseStrEnum):
    """
    Messages of the access refusals on the Rack itself (HTTP 403)

    The member's refusals are the location writes' (``location_constants.LINKED_OBJECT_*``) - a membership write
    is a placement write. ``{object_id}`` is filled in
    """
    RACK_READ_DENIED = 'No permission to read the Rack with ID:{object_id}!'
    RACK_UPDATE_DENIED = 'No permission to change the Rack with ID:{object_id}!'
    OBJECT_READ_DENIED = 'No permission to read the Object with ID:{object_id}!'
