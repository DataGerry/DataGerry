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
Implementation of all API routes for handling CmdbRackMounts

These routes are the only way a mount is written. Four invariants hold across them:

1. **The rack comes from the URL.** A body can not carry a rack_id, so no request can move a mount into
   another rack by editing its payload.
2. **The identity and the audit fields are server-owned.** A payload public_id is ignored, and
   `author_id` / `creation_time` / `last_edit_time` are stamped from the request.
3. **An object belongs to one rack.** Enforced by a unique index on `object_id`. Mounting an object that
   another rack holds is not refused - it MOVES it, deleting the old mount first because the index leaves
   no other order. Only mounting an object into the rack it is already in is refused, with a readable 400.
4. **Membership and placement are separate.** A `POST` with no area assigns the object to the rack
   without placing it (the UNASSIGNED bucket); a `PATCH` places, moves or unplaces it. `DELETE` is the
   stronger verb - it removes the object from the rack entirely, but never touches the object itself.

A Rack itself is an ordinary CmdbObject, so it is created and edited through the /objects routes.
The mount row is the authority and the location tree is a projection of it: a POST mirrors the mounted
object under the Rack's location and a DELETE removes that mirror again (see rack_location_helper). The
CI-Explorer is not wired up yet
"""
from logging import Logger, getLogger
from datetime import datetime, timezone
from typing import Any

from flask import request, abort
from werkzeug import Response

from cmdb.manager import LocationsManager, ObjectsManager, TypesManager
from cmdb.manager.rack_mounts_manager import RackMountsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType

from cmdb.models.user_model import CmdbUser
from cmdb.models.rack_model.rack_mount_constants import RackMountKey, RackMountKind
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import ObjectLogComment

from cmdb.utils import build_error

from cmdb.errors.manager.rack_mounts_manager import (
    RackMountsManagerInsertError,
    RackMountsManagerGetError,
    RackMountsManagerUpdateError,
    RackMountsManagerDeleteError,
)

from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.route_utils import abort_if_too_large, handle_route_errors, insert_request_user, verify_api_access
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses import (
    InsertSingleResponse,
    UpdateSingleResponse,
    DeleteSingleResponse,
    DefaultResponse,
)
from cmdb.framework.rack.height_change import get_height_conflicts
from cmdb.framework.rack.occupant_validator import read_stored_kind
from cmdb.framework.rack.overview import build_mount_row, build_rack_overview

from cmdb.interface.rest_api.routes.rack_routes.rack_location_helper import (
    MemberPlacementRules,
    handle_mount_created,
    handle_mount_removed,
    plan_member_placement_rules,
    plan_mount_member_rules,
    write_member_placement_rules,
)

from cmdb.interface.rest_api.routes.rack_routes.rack_route_constants import (
    RackRight,
    RackConflictKey,
    RackMountParam,
    RackMountRequestKey,
    RackValidationResponseKey,
)
from cmdb.interface.rest_api.routes.rack_routes.rack_access_helper import (
    authorize_member_or_abort,
    authorize_move_source_or_abort,
    authorize_object_read_or_abort,
    rack_access_blocker,
)
from cmdb.interface.rest_api.routes.rack_routes.rack_placement_guard import hold_rack_placement_lock
from cmdb.interface.rest_api.routes.rack_routes.rack_mount_helper import (
    apply_mount_changes,
    assign_position_if_needed,
    build_mount_candidate,
    collect_mount_blockers,
    get_area_filter_or_abort,
    get_mount_of_rack_or_abort,
    get_rack_display_name,
    get_rack_height,
    get_rack_or_abort,
    get_requested_height_or_abort,
    refuse_kind_change,
    resolve_kind_or_abort,
    resolve_move_source_or_abort,
    resolve_mounted_object_meta,
    validate_member_object_or_abort,
    validate_placement_or_abort,
    validate_shape_or_abort,
)
from cmdb.interface.rest_api.routes.routes_helper import pin_public_id
from cmdb.interface.iteration_error_answer import abort_on_manager_error
from cmdb.framework.ipam.reference_disclosure import hidden_types_of
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

rack_mounts_blueprint = APIBlueprint('rack_mounts', __name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                                   CRUD - CREATE                                                      #
# -------------------------------------------------------------------------------------------------------------------- #

@rack_mounts_blueprint.route('/<int:rack_id>/mounts/', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.EDIT.value)
@hold_rack_placement_lock
@handle_route_errors("while mounting the object into the Rack")
def insert_rack_mount(rack_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route to mount a CmdbObject into a Rack

    With no area the object is assigned to the rack without being placed in it (the UNASSIGNED bucket);
    with a main area it is placed, which requires a start slot and a height and is refused when the
    slots are taken or the mount would stick out of the rack

    An object that another Rack holds is MOVED here: its old mount is deleted and its place in the
    location tree follows. The frontend knows this is coming, because the picker row it was chosen from
    names the rack it is in. An object already in THIS rack is refused - a PATCH re-places it

    The whole request runs inside the rack's placement lock (``hold_rack_placement_lock``): the rack's height is
    read, the overlap checked and the mount written while no other placement on this rack can run, so two requests
    can never both claim the same slots

    A membership that writes the member's location field (under a placed Rack's node, or out of the tree for a member
    moved into an unplaced Rack) runs the member's Field Rules before anything is written: a value they set is written
    after the mount and recorded like an edit, an invalid one refuses the mount

    Args:
        rack_id (int): public_id of the Rack the object is mounted into
        request_user (CmdbUser): CmdbUser requesting this operation

    Raises:
        HTTPException: 403 when the caller may not read and change the Rack or the object it moves (the access rules),
                       400 when the object may not be mounted, the placement is invalid, a Field Rule's value would
                       be invalid or the rack stays busy with another placement (``RACK_BUSY``), 404 when the
                       Rack does not exist, 500 on an unexpected error

    Returns:
        InsertSingleResponse: The new CmdbRackMount and its public_id
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        payload: dict[str, Any] = request.get_json(silent=True) or {}

        rack: dict[str, Any] = get_rack_or_abort(objects_manager, types_manager, rack_id, request_user, write=True)

        kind: str = resolve_kind_or_abort(payload)

        object_id: int | None = None
        move_source: dict[str, Any] | None = None

        if not RackMountKind.is_occupant(kind):
            object_id = validate_member_object_or_abort(
                objects_manager, types_manager, rack_id, payload.get(RackMountRequestKey.OBJECT_ID.value),
                request_user,
            )

            # An object held by another rack is mounted by moving it out of that one. Resolved before the
            # geometry is validated but removed after, so a refused placement leaves it where it was
            move_source = resolve_move_source_or_abort(rack_mounts_manager, rack_id, object_id)
            # Leaving that rack is a membership write on it too
            authorize_move_source_or_abort(move_source, objects_manager, request_user)

        candidate: dict[str, Any] = build_mount_candidate(rack_id, object_id, payload, kind)

        validate_shape_or_abort(kind, payload, candidate)
        validate_placement_or_abort(rack_mounts_manager, candidate, get_rack_height(rack))
        assign_position_if_needed(rack_mounts_manager, candidate)

        candidate[RackMountKey.AUTHOR_ID.value] = request_user.get_public_id()
        candidate[RackMountKey.CREATION_TIME.value] = datetime.now(timezone.utc)
        candidate[RackMountKey.LAST_EDIT_TIME.value] = None

        locations_manager: LocationsManager = ManagerProvider.get_manager(ManagerType.LOCATIONS, request_user)
        # The Field Rules of the member's new placement, before anything is written: an invalid value refuses the
        # mount. Only a membership that writes the member's location field runs them
        member_rules: MemberPlacementRules | None = plan_mount_member_rules(
            request_user, rack_id, object_id, bool(move_source), objects_manager, locations_manager,
        )

        if move_source:
            # The unique index on 'object_id' forces this order, so there is a moment where the object is
            # in no rack. Not a transaction - the insert below is what completes the move, and a failure
            # between the two leaves the object unmounted rather than in two racks at once
            rack_mounts_manager.delete_item(move_source[RackMountKey.PUBLIC_ID.value])

        mount_id: int = rack_mounts_manager.insert_item(candidate)

        created: dict[str, Any] | None = rack_mounts_manager.get_item(mount_id, as_dict=True)

        if not created:
            abort(404, "Could not retrieve the created Rack mount from the database!")

        # The tree follows membership, so the member is placed under the rack as soon as it joins - whether
        # or not it was given a slot. A no-op while the rack itself has no location, unless the object
        # arrived from another rack, where its node would otherwise be left behind. Also a no-op for an
        # occupant, which names no object: the hook itself refuses a non-object id
        handle_mount_created(
            rack_id, object_id, request_user, objects_manager, locations_manager, moved_from_rack=bool(move_source),
        )
        write_member_placement_rules(objects_manager, request_user, object_id, member_rules,
                                     ObjectLogComment.MOUNTED_INTO_RACK.value)

        return InsertSingleResponse(created, mount_id).make_response()
    except RackMountsManagerInsertError as err:
        abort_if_too_large(err)
        LOGGER.error("[insert_rack_mount] %s", err, exc_info=True)
        abort(400, "Could not mount the object into the Rack!")
    except RackMountsManagerGetError as err:
        LOGGER.error("[insert_rack_mount] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the created Rack mount from the database!")
    except RackMountsManagerDeleteError as err:
        LOGGER.error("[insert_rack_mount] %s", err, exc_info=True)
        abort(400, "Could not remove the object from the Rack it is currently in!")

# -------------------------------------------------------------------------------------------------------------------- #
#                                                    CRUD - READ                                                       #
# -------------------------------------------------------------------------------------------------------------------- #

@rack_mounts_blueprint.route('/<int:rack_id>/mounts/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.VIEW.value)
@handle_route_errors("while retrieving the Rack mounts")
def get_rack_mounts(rack_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route to list the CmdbRackMounts of a Rack

    Returns the raw mounts, optionally limited to one area with `?area=`. This is the membership list,
    not the rack view: resolving each mounted object and grouping the mounts per area is the job of the
    overview route

    Args:
        rack_id (int): public_id of the Rack
        request_user (CmdbUser): CmdbUser requesting this data

    Raises:
        HTTPException: 403 when the caller may not read the Rack (the caller's access rules on it),
                       400 on an unknown area filter, 404 when the Rack does not exist, 500 on an
                       unexpected error

    Returns:
        DefaultResponse: The Rack's mounts
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        get_rack_or_abort(objects_manager, types_manager, rack_id, request_user)

        area: str | None = get_area_filter_or_abort(request.args.get(RackMountParam.AREA.value))

        return DefaultResponse(rack_mounts_manager.get_mounts_of_rack(rack_id, area)).make_response()
    except RackMountsManagerGetError as err:
        LOGGER.error("[get_rack_mounts] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the mounts of the Rack!")



@rack_mounts_blueprint.route('/<int:rack_id>/mounts/validate', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.VIEW.value)
@handle_route_errors("while checking the Rack mount candidate")
def validate_rack_mount(rack_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route that pre-validates a mount candidate without writing anything

    The dry run behind a drag-and-drop: it answers "would this be accepted, and if not why" for one candidate
    placement. Writes nothing, so it is safe to call while the user is still dragging

    It runs the same checks the real write runs, through the same blocker cores, so it can never accept a
    placement the write would refuse. `errors` names the reason - including which mounts hold the contested
    slots - so the UI can say why rather than just no

    Body: `object_id` (required), plus the optional `area`, `start_slot`, `height`, `position` of the intended
    placement, and `mount_id` when validating a MOVE of an existing mount (which excludes that mount from its
    own overlap and membership checks). With no area the candidate is an assignment to the rack without a
    placement, which is what the write would do too

    Args:
        rack_id (int): public_id of the Rack the object would be mounted into
        request_user (CmdbUser): CmdbUser requesting this check

    Raises:
        HTTPException: 403 when the caller may not read the Rack (the caller's access rules on it),
                       400 when the object is not a Rack, 404 when the Rack does not exist, 500 on an
                       unexpected error

    Returns:
        DefaultResponse: `{'valid': bool, 'errors': [{'message': str}, ...]}`
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        payload: dict[str, Any] = request.get_json(silent=True) or {}

        rack: dict[str, Any] = get_rack_or_abort(objects_manager, types_manager, rack_id, request_user)

        # The write asks READ and UPDATE on the Rack before anything else - so does the answer
        rack_blocker: str | None = rack_access_blocker(rack, objects_manager, request_user, write=True)
        blockers: list[str] = [rack_blocker] if rack_blocker else collect_mount_blockers(
            objects_manager, types_manager, rack_mounts_manager, rack, rack_id, payload, request_user,
        )

        return DefaultResponse({
            RackValidationResponseKey.VALID.value: not blockers,
            RackValidationResponseKey.ERRORS.value: [build_error(message) for message in blockers],
        }).make_response()
    except RackMountsManagerGetError as err:
        LOGGER.error("[validate_rack_mount] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to check the Rack mount candidate!")


@rack_mounts_blueprint.route('/<int:rack_id>/overview', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.VIEW.value)
@handle_route_errors("while building the Rack overview")
def get_rack_overview(rack_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route to retrieve everything needed to draw one Rack

    One document: the rack's own fields, its mounts grouped per area and resolved to each object's
    summary line and type metadata, a legend of the distinct types the rack holds and how many of each,
    and the member count. Three bulk reads regardless of how full the rack is, so opening a rack costs
    the same whether it holds one object or forty - the legend is tallied from the same batch the rows
    are projected from, not read separately

    A member the caller may not READ keeps its row - its slots are occupied - but is drawn blank: no summary line, and
    no type label, icon or colour when its Type is reached on no object (``mask_unreadable_members``)

    Which slots are free is deliberately not part of the answer: the frontend draws the rack from the
    buckets, so an unoccupied slot is visible without being told, and whether a specific placement is
    actually allowed is answered by POST /racks/<rack_id>/mounts/validate - which runs the very checks
    the write runs, so it can never offer something the write would refuse

    Args:
        rack_id (int): public_id of the Rack
        request_user (CmdbUser): CmdbUser requesting this data

    Raises:
        HTTPException: 403 when the caller may not read the Rack (the caller's access rules on it),
                       400 when the object is not a Rack or a read fails, 404 when the Rack does not
                       exist, 500 on an unexpected error

    Returns:
        DefaultResponse: The rack overview document
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        rack: dict[str, Any] = get_rack_or_abort(objects_manager, types_manager, rack_id, request_user)
        mounts: list[dict[str, Any]] = rack_mounts_manager.get_mounts_of_rack(rack_id)

        summary_lines, type_meta, object_types = resolve_mounted_object_meta(
            objects_manager, types_manager, mounts,
            hidden_types_of(request_user),
        )

        overview: dict[str, Any] = build_rack_overview(
            rack,
            get_rack_height(rack),
            get_rack_display_name(rack),
            mounts,
            summary_lines,
            type_meta,
            object_types,
        )

        return DefaultResponse(overview).make_response()
    except RackMountsManagerGetError as err:
        LOGGER.error("[get_rack_overview] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the mounts of the Rack!")


@rack_mounts_blueprint.route('/<int:rack_id>/height_conflicts', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.VIEW.value)
@handle_route_errors("while checking the Rack height")
def get_rack_height_conflicts(rack_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route to check which mounts a height reduction would displace

    The pre-check behind "these 3 objects no longer fit": a frontend calls it with the candidate height
    before saving so the user can confirm. Writes nothing - lowering the height is what actually unplaces
    the reported mounts, and it does so whether or not this route was called, so an API client that skips
    it still ends up consistent. A displaced member the caller may not READ is reported blank, as in the
    overview

    Args:
        rack_id (int): public_id of the Rack
        request_user (CmdbUser): CmdbUser requesting this data

    Raises:
        HTTPException: 403 when the caller may not read the Rack (the caller's access rules on it),
                       400 when the height is missing or unusable or the object is not a Rack, 404 when
                       the Rack does not exist, 500 on an unexpected error

    Returns:
        DefaultResponse: The tested height and the mounts that would be unplaced
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        get_rack_or_abort(objects_manager, types_manager, rack_id, request_user)

        height: int = get_requested_height_or_abort(request.args.get(RackMountParam.HEIGHT.value))

        conflicts: list[dict[str, Any]] = get_height_conflicts(rack_mounts_manager, rack_id, height)

        summary_lines, type_meta, object_types = resolve_mounted_object_meta(
            objects_manager, types_manager, conflicts,
            hidden_types_of(request_user),
        )

        return DefaultResponse({
            RackConflictKey.HEIGHT.value: height,
            RackConflictKey.CONFLICTS.value: [
                build_mount_row(mount, summary_lines, type_meta, object_types) for mount in conflicts
            ],
            RackConflictKey.TOTAL.value: len(conflicts),
        }).make_response()
    except RackMountsManagerGetError as err:
        LOGGER.error("[get_rack_height_conflicts] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the mounts of the Rack!")


@rack_mounts_blueprint.route('/mounts/object/<int:object_id>', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.VIEW.value)
@handle_route_errors("while retrieving the Rack mount of the object")
def get_rack_mount_of_object(object_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route to answer "where is this CmdbObject mounted?"

    An object belongs to at most one Rack, so this is a single mount or nothing. Backs the object view,
    which has no other way to know the object sits in a Rack - the mount lives in its own collection,
    not on the object

    Args:
        object_id (int): public_id of the CmdbObject
        request_user (CmdbUser): CmdbUser requesting this data

    Raises:
        HTTPException: 403 when the caller may not read the object or the Rack holding it, 400 when the lookup
                       fails, 500 on an unexpected error

    Returns:
        DefaultResponse: The CmdbRackMount holding the object, or None when it is not mounted
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        # A fact about the object, and about the Rack it names: READ on both
        authorize_object_read_or_abort(object_id, objects_manager, request_user)
        mount: dict[str, Any] | None = rack_mounts_manager.get_mount_of_object(object_id)

        if mount:
            get_rack_or_abort(objects_manager, types_manager, mount[RackMountKey.RACK_ID.value], request_user)

        return DefaultResponse(mount).make_response()
    except RackMountsManagerGetError as err:
        LOGGER.error("[get_rack_mount_of_object] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the Rack mount of the object!")

# -------------------------------------------------------------------------------------------------------------------- #
#                                                   CRUD - UPDATE                                                      #
# -------------------------------------------------------------------------------------------------------------------- #

@rack_mounts_blueprint.route('/<int:rack_id>/mounts/<int:mount_id>', methods=['PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.EDIT.value)
@hold_rack_placement_lock
@handle_route_errors("while updating the Rack mount")
def update_rack_mount(rack_id: int, mount_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `PATCH` route to place, move, resize, reorder or unplace a mounted CmdbObject

    Only the keys the body carries are applied, so a request naming just an area moves the mount without
    touching its geometry. Setting the area to UNASSIGNED unplaces the object: its slots are freed and
    it stays a member of the Rack, with its height kept as a hint for re-placing it. The mount being
    changed is excluded from its own overlap check, so re-slotting does not collide with where it is

    A side list and the unassigned bucket are ordered by `position`, and naming one is how a row is
    reordered. A move into another of those areas without a position appends the row to its end

    Runs inside the rack's placement lock (``hold_rack_placement_lock``), like the POST, so the overlap check and the
    write cannot be interleaved with another placement on this rack

    Args:
        rack_id (int): public_id of the Rack owning the mount
        mount_id (int): public_id of the CmdbRackMount to change
        request_user (CmdbUser): CmdbUser requesting this operation

    Raises:
        HTTPException: 403 when the caller may not read and change the Rack or the object it moves (the access rules),
                       400 when the requested placement is invalid or the rack stays busy with another
                       placement (``RACK_BUSY``), 404 when the Rack or the mount does
                       not exist, 500 on an unexpected error

    Returns:
        UpdateSingleResponse: The updated CmdbRackMount
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        payload: dict[str, Any] = request.get_json(silent=True) or {}

        rack: dict[str, Any] = get_rack_or_abort(objects_manager, types_manager, rack_id, request_user, write=True)
        stored: dict[str, Any] = get_mount_of_rack_or_abort(rack_mounts_manager, rack_id, mount_id)

        # Where an object sits in the rack is part of where it physically is: the same READ and UPDATE on the
        # member as joining or leaving the rack. An occupant names no object and skips it
        authorize_member_or_abort(stored.get(RackMountKey.OBJECT_ID.value), objects_manager, request_user)

        refuse_kind_change(stored, payload)
        kind: str = read_stored_kind(stored)

        candidate: dict[str, Any] = apply_mount_changes(stored, payload)

        validate_shape_or_abort(kind, payload, candidate)
        validate_placement_or_abort(
            rack_mounts_manager, candidate, get_rack_height(rack), exclude_mount_id=mount_id,
        )
        assign_position_if_needed(rack_mounts_manager, candidate)

        # The identity, the kind, the membership and the authorship are never taken from the body
        pin_public_id(candidate, mount_id)
        candidate[RackMountKey.RACK_ID.value] = rack_id
        candidate[RackMountKey.KIND.value] = kind

        # Re-asserted rather than merged, and only when the row has one: an occupant OMITS the key, and
        # writing it back as null would put it into the partial unique index
        if RackMountKey.OBJECT_ID.value in stored:
            candidate[RackMountKey.OBJECT_ID.value] = stored[RackMountKey.OBJECT_ID.value]
        candidate[RackMountKey.AUTHOR_ID.value] = stored.get(RackMountKey.AUTHOR_ID.value)
        candidate[RackMountKey.CREATION_TIME.value] = stored.get(RackMountKey.CREATION_TIME.value)
        candidate[RackMountKey.LAST_EDIT_TIME.value] = datetime.now(timezone.utc)

        rack_mounts_manager.update_item(mount_id, candidate)

        updated: dict[str, Any] | None = rack_mounts_manager.get_item(mount_id, as_dict=True)

        if not updated:
            abort(404, "Could not retrieve the updated Rack mount from the database!")

        return UpdateSingleResponse(updated).make_response()
    except RackMountsManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[update_rack_mount] %s", err, exc_info=True)
        abort(400, "Could not update the Rack mount!")
    except RackMountsManagerGetError as err:
        LOGGER.error("[update_rack_mount] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the updated Rack mount from the database!")

# -------------------------------------------------------------------------------------------------------------------- #
#                                                   CRUD - DELETE                                                      #
# -------------------------------------------------------------------------------------------------------------------- #

@rack_mounts_blueprint.route('/<int:rack_id>/mounts/<int:mount_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_mounts_blueprint.protect(auth=True, right=RackRight.EDIT.value)
@handle_route_errors("while removing the object from the Rack")
def delete_rack_mount(rack_id: int, mount_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `DELETE` route to remove a CmdbObject from a Rack

    Removes the MEMBERSHIP only - the CmdbObject itself is never touched and survives untouched. This is
    the stronger of the two removal verbs: to keep the object in the Rack but free its slots, PATCH its
    area to UNASSIGNED instead

    Note this is guarded by the Rack's edit right, not delete: deleting a Rack means deleting the Rack
    CmdbObject, while un-mounting is a change to the Rack's layout

    Leaving the Rack clears the member's location field, so the member's Field Rules run before the delete: a value
    they set is written after it and recorded like an edit, an invalid one refuses the removal

    Args:
        rack_id (int): public_id of the Rack owning the mount
        mount_id (int): public_id of the CmdbRackMount to remove
        request_user (CmdbUser): CmdbUser requesting this operation

    Raises:
        HTTPException: 403 when the caller may not read and change the Rack or the object it moves (the access rules),
                       404 when the Rack or the mount does not exist, 400 when the delete fails or a Field Rule's
                       value would be invalid, 500 on an unexpected error

    Returns:
        DeleteSingleResponse: The removed CmdbRackMount
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        get_rack_or_abort(objects_manager, types_manager, rack_id, request_user, write=True)
        mount: dict[str, Any] = get_mount_of_rack_or_abort(rack_mounts_manager, rack_id, mount_id)

        # Leaving the rack moves the member out of the tree: READ and UPDATE on it, decided before the delete
        authorize_member_or_abort(mount.get(RackMountKey.OBJECT_ID.value), objects_manager, request_user)

        # Leaving the rack clears the member's location field: its Field Rules run before the delete, an invalid
        # value refuses it
        member_rules: MemberPlacementRules | None = plan_member_placement_rules(
            request_user, mount.get(RackMountKey.OBJECT_ID.value), None, objects_manager,
        )

        if not rack_mounts_manager.delete_item(mount_id):
            abort(400, "Could not remove the object from the Rack!")

        # Leaving the rack means leaving the tree - unlike merely being unplaced, which keeps the member
        # under the rack because the tree follows membership. An occupant carries no object_id and never
        # had a node, so the hook refuses the id rather than the route testing the kind here
        handle_mount_removed(
            mount.get(RackMountKey.OBJECT_ID.value),
            objects_manager,
            ManagerProvider.get_manager(ManagerType.LOCATIONS, request_user),
        )
        write_member_placement_rules(objects_manager, request_user, mount.get(RackMountKey.OBJECT_ID.value),
                                     member_rules, ObjectLogComment.REMOVED_FROM_RACK.value)

        return DeleteSingleResponse(mount).make_response()
    except RackMountsManagerDeleteError as err:
        LOGGER.error("[delete_rack_mount] %s", err, exc_info=True)
        abort(400, "Could not remove the object from the Rack!")
