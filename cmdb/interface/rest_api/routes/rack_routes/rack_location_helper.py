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
Mirroring rack membership into the CmdbLocation tree

**The tree mirrors CmdbObjects.** A RESERVATION or a BLOCKER names none, so it never appears in the tree
at all - both mount hooks refuse anything that is not an object id, and every bulk path already filters on
the same test.

**The tree follows MEMBERSHIP, not placement.** An object assigned to a rack appears under it whether or
not it is placed in a slot, so unplacing, re-slotting or a height-driven displacement never moves anything
in the tree. Only joining, moving between racks and leaving do.

There is exactly one mechanism: the member's own location field is driven to the rack's node and the
ordinary mirror (``sync_object_location``) writes the node. The field is the record and the node is
derived from it, so the object's next save keeps it. This is why only a type that declares a location
field may be mounted at all - the picker filters on it and the mount write refuses it, so a member always
has somewhere to record where it is.

Moving a member from one rack to another **re-points its existing node** rather than deleting and
recreating it: ``sync_object_location`` updates the parent of a node that already exists, so the node
keeps its public_id and anything hanging beneath the moved object rides along with it. A delete would
promote those children onto the OLD rack.

Deleting is uniform, by decision: **whenever a rack stops holding a member, that member's node goes.** The
rack losing its location and the rack being deleted both remove the members from the tree rather than
promoting them onto whatever was above the rack.

This lives in the route layer rather than under cmdb/framework/rack/ because it orchestrates the
object<->location mirror helpers, which live here
"""
from logging import Logger, getLogger
from typing import Any, NamedTuple

from cmdb.manager import LocationsManager, ObjectsManager
from cmdb.manager.rack_mounts_manager import RackMountsManager

from cmdb.models.object_model import CmdbObject
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.type_model.cmdb_type import CmdbType
from cmdb.models.user_model import CmdbUser

from cmdb.models.location_model.location_constants import LocationKey
from cmdb.framework.object_edit import PlannedEdit

from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_helper import (
    abort_unless_move_allowed,
    sync_object_location,
    delete_location_with_reparenting,
    extract_object_location_parent,
    location_fields_point_at,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_constants import (
    LOCATION_DELETE_UNDO_INCOMPLETE_MSG,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.placement_rules import (
    plan_placement_rules,
    write_placement_rules,
)
from cmdb.interface.rest_api.routes.routes_helper import undone_on_failure
from cmdb.utils import is_strict_int
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #

def is_object_id(value: Any) -> bool:
    """
    Reports whether a value identifies a CmdbObject, as opposed to an occupant row's missing id

    The test both mount hooks apply before touching the tree. Booleans are excluded on purpose: bool is
    an int subclass in Python, so a drifted `object_id: true` would otherwise pass as the object with
    public_id 1 and hang a node under the rack for it - the same trap `coerce_whole_number` avoids

    Args:
        value (Any): The candidate object id

    Returns:
        bool: True when the value is a usable CmdbObject public_id
    """
    return is_strict_int(value)


class MemberPlacementRules(NamedTuple):
    """
    What the Field Rules set on a member whose location field a membership change writes, with the member's Type
    """
    plan: PlannedEdit
    member_type: CmdbType


def mounted_member_parent(rack_node: dict[str, Any] | None, moved_from_rack: bool) -> tuple[bool, int | None]:
    """
    Whether a new membership writes the member's location field, and the value it writes

    The same cases as ``handle_mount_created``: a Rack with a node places the member under it; without one only a
    member moved from another Rack is taken out of the tree (its field cleared); a plain new membership writes nothing

    Args:
        rack_node (dict[str, Any] | None): The Rack's own CmdbLocation node, None when the Rack is not placed
        moved_from_rack (bool): True when the object was taken out of another Rack to be mounted here

    Returns:
        tuple[bool, int | None]: (writes the field, the parent CmdbLocation id it writes - None clears it)
    """
    if rack_node:
        return True, rack_node[LocationKey.PUBLIC_ID.value]

    return moved_from_rack, None


def plan_member_placement_rules(request_user: CmdbUser, member_id: Any, parent: int | None,
                                objects_manager: ObjectsManager) -> MemberPlacementRules | None:
    """
    Judges and plans a Rack member's placement as a membership change writes it, before the membership is written

    A membership change that writes the member's location field is the edit of the member it is - judged as the
    location moves judge it (``abort_unless_move_allowed``): the caller has to read the member and may edit it into
    the placed state, its conditions judged on the new placement and the location field's class written by a granting
    role. Then the Field Rules run on that state

    Args:
        request_user (CmdbUser): The user changing the membership
        member_id (Any): public_id of the member; anything else is an occupant row, which has no fields
        parent (int | None): The parent CmdbLocation id the member's location field takes; None clears it
        objects_manager (ObjectsManager): db interface for CmdbObjects

    Raises:
        HTTPException: 403 when the caller may not read the member or not change it into the placed state; 400
            naming the rule whose value the field would refuse
        ObjectsManagerGetError: If the member or its Type cannot be read

    Returns:
        MemberPlacementRules | None: What to write after the membership; None when no rule changed anything
    """
    if not is_object_id(member_id):
        return None

    member: dict[str, Any] | None = objects_manager.get_object(member_id)

    if not member:
        return None

    member_type: CmdbType | None = objects_manager.get_object_type(member[CmdbObjectKey.TYPE_ID.value])

    if member_type is None:
        return None

    abort_unless_move_allowed(CmdbObject.from_data(member), member_type, parent, request_user)

    plan: PlannedEdit | None = plan_placement_rules(request_user, member, member_type, parent)

    return MemberPlacementRules(plan, member_type) if plan else None


def plan_mount_member_rules(request_user: CmdbUser, rack_id: int, member_id: Any, moved_from_rack: bool,
                            objects_manager: ObjectsManager,
                            locations_manager: LocationsManager) -> MemberPlacementRules | None:
    """
    The Field Rules of a new membership, before it is written - only when it writes the member's location field

    Args:
        request_user (CmdbUser): The user mounting the member
        rack_id (int): public_id of the Rack
        member_id (Any): public_id of the member; anything else is an occupant row, which runs nothing
        moved_from_rack (bool): True when the object is taken out of another Rack to be mounted here
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations

    Raises:
        HTTPException: 400 naming the rule whose value the field would refuse
        ObjectsManagerGetError | LocationsManagerGetError: If the member, its Type or the Rack's node cannot be read

    Returns:
        MemberPlacementRules | None: What to write after the mount; None when nothing is
    """
    if not is_object_id(member_id):
        return None

    writes_field, parent = mounted_member_parent(get_rack_location_node(locations_manager, rack_id), moved_from_rack)

    return plan_member_placement_rules(request_user, member_id, parent, objects_manager) if writes_field else None


def write_member_placement_rules(objects_manager: ObjectsManager, request_user: CmdbUser, member_id: Any,
                                 rules: MemberPlacementRules | None, comment: str) -> None:
    """
    Writes what the Field Rules set on a member, after its membership change, and records the edit

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser): The user changing the membership - credited as editor
        member_id (Any): public_id of the member
        rules (MemberPlacementRules | None): What ``plan_member_placement_rules`` answered; None writes nothing
        comment (str): The comment of the change-log entry

    Raises:
        ObjectsManagerUpdateError: If the write failed
        AccessDeniedError: If the caller may no longer UPDATE the member's Type
    """
    if rules is None:
        return

    write_placement_rules(objects_manager, request_user, member_id, rules.plan, rules.member_type, comment)


def get_rack_location_node(locations_manager: LocationsManager, rack_id: int) -> dict[str, Any] | None:
    """
    Returns the Rack's own CmdbLocation node, or None when the rack is not placed anywhere

    A member can only be hung off a rack that is itself in the tree; a rack with no location simply has no
    members in the tree either, which is the documented behaviour ("if not, the objects do not need to be
    displayed in the Location view")

    Args:
        locations_manager (LocationsManager): db interface for CmdbLocations
        rack_id (int): public_id of the Rack CmdbObject

    Returns:
        dict[str, Any] | None: The rack's location node, or None when it has none
    """
    return locations_manager.get_location_for_object(rack_id)


def attach_member_location(
        member_id: int,
        rack_node_id: int,
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager) -> None:
    """
    Places a rack member under the rack in the location tree

    Drives the member's own location field to the rack's node and lets the ordinary mirror write the
    node. A member that already has a node - because it is being MOVED here from another rack - has that
    node re-pointed by the mirror rather than replaced, so its public_id and its children survive the
    move. Best-effort: a failure is logged and swallowed, because the membership itself is already
    written and must not be rolled back over a tree side effect - the same contract
    ``sync_object_location`` already has

    Args:
        member_id (int): public_id of the mounted CmdbObject
        rack_node_id (int): public_id of the Rack's own CmdbLocation node
        request_user (CmdbUser): The user performing the mount (used to derive the node name)
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
    """
    try:
        member: dict[str, Any] | None = objects_manager.get_object(member_id)

        if not member:
            return

        member_type: CmdbType | None = objects_manager.get_object_type(member[CmdbObjectKey.TYPE_ID.value])

        # The field is the record and the node is derived from it, so the field is written first
        objects_manager.set_location_field_for_objects([member_id], rack_node_id)
        sync_object_location(
            member_id, rack_node_id, None, member_type, request_user, objects_manager, locations_manager,
        )
    except Exception as err:
        LOGGER.error("[attach_member_location] Failed to place Object ID:%s under Rack node ID:%s: %s. Type: %s",
                     member_id, rack_node_id, err, type(err))


def detach_member_location(
        member_id: int,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager) -> None:
    """
    Removes a member's CmdbLocation node when it stops being a member of the rack

    Uniform for every way membership ends - removed from the rack, the rack losing its location, the rack
    being deleted. The node is deleted rather than promoted onto whatever was above the rack: an object's
    place in the tree came from the rack, so it goes with the rack. Clears the object's own location field
    too when it has one, otherwise the field would dangle at a node that no longer exists and the object
    would fail validation on its next edit. The node goes through ``delete_location_with_reparenting``, the one
    delete path: objects placed UNDER the member (a chassis' blades) move to the rack node, node and field alike.
    The field clear and the delete are all-or-nothing - a delete that fails puts the member's field back

    Best-effort, for the same reason as attach_member_location

    Args:
        member_id (int): public_id of the CmdbObject leaving the rack
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
    """
    try:
        existing: dict[str, Any] | None = locations_manager.get_location_for_object(member_id)
        member: dict[str, Any] | None = objects_manager.get_object(member_id)
        _, stored_parent = extract_object_location_parent(member.get(CmdbObjectKey.FIELDS.value) or []) \
            if member else (False, None)

        # All-or-nothing by compensation: a node delete that fails puts the member's field back, so the member is
        # never left without a placement while its node still stands
        with undone_on_failure(LOCATION_DELETE_UNDO_INCOMPLETE_MSG) as ledger:
            ledger.compensated(
                CmdbObject.COLLECTION,
                f"the location field of CmdbObject {member_id}",
                undo=lambda: objects_manager.set_location_field_for_objects([member_id], stored_parent),
                verify=lambda: location_fields_point_at(objects_manager, [member_id], stored_parent),
            )

            # Cleared even without a node, so a field pointing at an already-gone node cannot linger
            objects_manager.clear_location_field_for_objects([member_id])

            if existing:
                # The one delete path: it promotes the member's child NODES onto the rack node AND re-points the
                # child OBJECTS' location fields there - deleting the node alone left those fields dangling at it
                delete_location_with_reparenting(existing, locations_manager, objects_manager)
    except Exception as err:
        LOGGER.error("[detach_member_location] Failed to remove the Location of Object ID:%s: %s. Type: %s",
                     member_id, err, type(err))


def attach_all_member_locations(
        rack_id: int,
        rack_node_id: int,
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        rack_mounts_manager: RackMountsManager) -> int:
    """
    Places every member of a rack under it in the tree

    Used when the rack gains a location, or moves to a different one: the members follow it. Each member
    takes whichever branch its own type calls for, so a rack holding both kinds of type ends up with both
    kinds of node - indistinguishable in the tree

    Args:
        rack_id (int): public_id of the Rack CmdbObject
        rack_node_id (int): public_id of the Rack's own CmdbLocation node
        request_user (CmdbUser): The user performing the operation
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        rack_mounts_manager (RackMountsManager): db interface for CmdbRackMounts

    Returns:
        int: The number of members processed
    """
    member_ids: list[int] = rack_mounts_manager.get_member_object_ids(rack_id)

    for member_id in member_ids:
        attach_member_location(
            member_id, rack_node_id, request_user, objects_manager, locations_manager,
        )

    return len(member_ids)


def detach_all_member_locations(
        rack_id: int,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        rack_mounts_manager: RackMountsManager) -> int:
    """
    Removes every member of a rack from the tree

    Used when the rack loses its location and when the rack itself is deleted - by decision both remove
    the members rather than promoting them

    Args:
        rack_id (int): public_id of the Rack CmdbObject
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        rack_mounts_manager (RackMountsManager): db interface for CmdbRackMounts

    Returns:
        int: The number of members processed
    """
    member_ids: list[int] = rack_mounts_manager.get_member_object_ids(rack_id)

    for member_id in member_ids:
        detach_member_location(member_id, objects_manager, locations_manager)

    return len(member_ids)


def handle_mount_created(
        rack_id: int,
        member_id: Any,
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        moved_from_rack: bool = False) -> None:
    """
    Mirrors a new membership into the tree

    **A no-op unless it is given an object id.** The tree mirrors CmdbObjects, so a RESERVATION or a
    BLOCKER - which names none - never gets a node. The guard lives here rather than at the call site so
    the invariant is stated once, in the module that owns the tree, and holds for any future caller; it
    is the same `isinstance(..., int)` test `get_member_object_ids`, `get_mounted_object_ids` and
    `delete_rack_memberships` apply, and together they are the house rule "anything keyed on the mounted
    object skips the rows that have none".

    When the new rack has a location the member is placed under it - which for a member arriving from
    another rack re-points the node it already had.

    When the new rack has NO location the two cases differ, which is what ``moved_from_rack`` is for. A
    plain new membership had no node to begin with, so there is nothing to do and the member will be
    placed later by reconcile_member_locations if the rack is ever given a location. A member MOVED here,
    though, still sits under its previous rack, so leaving it there would show the object in a rack it no
    longer belongs to - it is taken out of the tree instead

    Args:
        rack_id (int): public_id of the Rack
        member_id (Any): public_id of the newly mounted CmdbObject; anything else is an occupant row
        request_user (CmdbUser): The user performing the mount
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        moved_from_rack (bool): True when the object was taken out of another rack to be mounted here
    """
    if not is_object_id(member_id):
        return

    rack_node: dict[str, Any] | None = get_rack_location_node(locations_manager, rack_id)

    if not rack_node:
        if moved_from_rack:
            detach_member_location(member_id, objects_manager, locations_manager)

        return

    attach_member_location(
        member_id, rack_node[LocationKey.PUBLIC_ID.value],
        request_user, objects_manager, locations_manager,
    )


def handle_mount_removed(
        member_id: Any,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager) -> None:
    """
    Removes a member from the tree when it is taken out of the rack

    **A no-op unless it is given an object id**, for the same reason as handle_mount_created: an occupant
    never had a node to remove.

    Note this is NOT called when a member is merely unplaced: the tree follows membership, so an object
    moved into the unassigned bucket keeps its place under the rack

    Args:
        member_id (Any): public_id of the CmdbObject removed from the rack; anything else is an occupant
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
    """
    if not is_object_id(member_id):
        return

    detach_member_location(member_id, objects_manager, locations_manager)


def reconcile_member_locations(
        rack_id: int,
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        rack_mounts_manager: RackMountsManager) -> int:
    """
    Brings a rack's members into line with where the rack itself now is

    Deliberately stated as a reconcile rather than a diff of what changed: it reads the rack's CURRENT node
    and either places every member under it or removes every member from the tree. That makes it idempotent
    and correct for all three events at once - the rack gaining a location, moving to a different one, and
    losing it - with no before/after comparison to get wrong. Both branches are cheap when there is nothing
    to do, because a rack with no members reads one empty mount list

    Must run AFTER the rack's own location has been mirrored, since it reads the result of that

    **No member's access is asked.** A member only joins a rack through a write that asked READ and UPDATE on it - a
    mount (``rack_access_helper``) or a location move onto the rack's node (``location_helper``) - so where it
    sits is the rack's to decide from then on: the members follow the rack, whoever moves the rack. Refusing the
    rack's move over a member its mover may not change would make the rack hostage to its contents; moving only
    some members would leave the tree and the rack disagreeing

    Args:
        rack_id (int): public_id of the Rack CmdbObject
        request_user (CmdbUser): The user performing the operation
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        rack_mounts_manager (RackMountsManager): db interface for CmdbRackMounts

    Returns:
        int: The number of members reconciled
    """
    rack_node: dict[str, Any] | None = get_rack_location_node(locations_manager, rack_id)

    if rack_node:
        return attach_all_member_locations(
            rack_id, rack_node[LocationKey.PUBLIC_ID.value],
            request_user, objects_manager, locations_manager, rack_mounts_manager,
        )

    return detach_all_member_locations(rack_id, objects_manager, locations_manager, rack_mounts_manager)
