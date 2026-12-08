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
Helper methods shared by the CmdbLocation REST routes
"""
from copy import deepcopy
from logging import Logger, getLogger
from typing import Any, NamedTuple

from flask import abort

from cmdb.manager import ObjectsManager, LocationsManager
from cmdb.manager.locations_manager import usable_object_ids
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks

from cmdb.models.object_model import CmdbObject, CmdbObjectFieldKey, CmdbObjectKey, CmdbObjectScopeKey
from cmdb.models.type_model.cmdb_type import CmdbType
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.user_model import CmdbUser
from cmdb.models.location_model.location_node import LocationNode
from cmdb.framework.rendering.cmdb_multi_render import CmdbMultiRender
from cmdb.framework.rendering.render_lookups import RenderLookups
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.framework.write_ledger import WriteLedger
from cmdb.framework.access_engine import (
    AccessDecision,
    can,
    classes_of_fields,
    verify_object_allowed,
    verify_type_reachable,
)
from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from cmdb.models.object_model.object_constants import ObjectWriteVerb
from cmdb.models.location_model.location_constants import RootLocationDefault, LocationKey
from cmdb.models.location_model import EVERY_NODE_VISIBLE, TypeVisibility

from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_read_scope import (
    abort_unless_location_readable,
    LocationReadScope,
    read_location_scope,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_constants import (
    LINKED_OBJECT_DENIED_MSG,
    LINKED_OBJECT_NOT_FOUND_MSG,
    LINKED_OBJECT_UPDATE_DENIED_MSG,
    LOCATION_DELETE_UNDO_INCOMPLETE_MSG,
    OBJECT_ID_NAME_TEMPLATE,
    LOCATION_TREE_HAS_CHILDREN_KEY,
)
from cmdb.interface.rest_api.routes.routes_helper import undone_on_failure

from cmdb.errors.manager.objects_manager import ObjectsManagerGetError
from cmdb.errors.security import AccessDeniedError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# CmdbLocation keys the lazy tree nodes omit - the frontend tree does not use them. type_selectable
# is intentionally KEPT so a drag-and-drop can gray out nodes that are not selectable as a parent
_TRIMMED_LOCATION_NODE_KEYS: frozenset[str] = frozenset({
    LocationKey.TYPE_ID.value,
    LocationKey.TYPE_LABEL.value,
})


class PlacementTarget(NamedTuple):
    """
    An object a placement change was validated for, with its type

    Handed from the validation to the write, so the write neither reads the object again nor its type
    """
    cmdb_object: CmdbObject
    object_type: CmdbType


def read_linked_object(object_id: int, objects_manager: ObjectsManager, request_user: CmdbUser | None) -> CmdbObject:
    """
    Reads the CmdbObject a CmdbLocation is written for, through the caller's access rules (view)

    A node carries its object's summary as its name, so writing one for an object is a read of that
    object. Without a user the read is unscoped - for a caller whose own write already authorized the
    object (the object write path mirroring its node)

    Args:
        object_id (int): public_id of the linked CmdbObject
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser | None): The caller, or None to read unscoped

    Raises:
        HTTPException: 404 when the object does not exist, 403 when the caller may not read it
        ObjectsManagerGetError: When the read fails

    Returns:
        CmdbObject: The linked CmdbObject
    """
    try:
        linked_object: CmdbObject | None = objects_manager.get_object(
            object_id, request_user, AccessControlPermission.READ, as_dict=False,
        )
    except AccessDeniedError:
        abort(403, LINKED_OBJECT_DENIED_MSG.format(object_id=object_id))

    if not linked_object:
        abort(404, LINKED_OBJECT_NOT_FOUND_MSG.format(object_id=object_id))

    return linked_object


def resolve_placed_object_type(cmdb_object: CmdbObject, objects_manager: ObjectsManager) -> CmdbType:
    """
    Resolves the CmdbType of an object a placement is written for

    Args:
        cmdb_object (CmdbObject): The CmdbObject being placed
        objects_manager (ObjectsManager): db interface for CmdbObjects

    Raises:
        HTTPException: 500 when the object's type cannot be resolved

    Returns:
        CmdbType: The object's CmdbType
    """
    object_type: CmdbType | None = objects_manager.get_object_type(cmdb_object.get_type_id())

    if not object_type:
        abort(500, f"Type of Object with ID:{cmdb_object.get_public_id()} not found in database!")

    return object_type


def object_write_blocker(
        object_id: int,
        type_id: int,
        object_type: CmdbType,
        objects_manager: ObjectsManager,
        request_user: CmdbUser,
        read_denied_message: str = LINKED_OBJECT_DENIED_MSG,
        update_denied_message: str = LINKED_OBJECT_UPDATE_DENIED_MSG) -> str | None:
    """
    Answers why the caller may not make a write that both reads and changes an object - or None when they may

    The rule of a placement write (and of a rack membership write, which is one): the caller's access rules have to
    reach view and edit on the object's type, and the type has to be active, as on every other object write
    (``ObjectsManager.guard_writable_type``). Decided on the type alone, so a batch asks once per type. Answers
    the reason rather than aborting, so a write (which refuses) and a dry run (which reports) share it

    Args:
        object_id (int): public_id of the CmdbObject the write is for, named in the reason
        type_id (int): The object's type_id, as stored on it
        object_type (CmdbType): Its resolved CmdbType
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser): The caller
        read_denied_message (str): The reason when READ is not granted; ``{object_id}`` is filled in
        update_denied_message (str): The reason when UPDATE is not granted; ``{object_id}`` is filled in

    Returns:
        str | None: The reason the write is refused - not readable, not changeable, or the type deactivated -
            or None when it is allowed
    """
    try:
        # Reached on some objects is enough here: every caller judges the object itself next
        verify_type_reachable(request_user, ScopeOperation.VIEW, object_type.public_id)
    except AccessDeniedError:
        return read_denied_message.format(object_id=object_id)

    try:
        objects_manager.guard_writable_type(
            type_id, request_user, AccessControlPermission.UPDATE, ObjectsManagerGetError,
            ObjectWriteVerb.UPDATED, object_type=object_type,
        )
    except AccessDeniedError as err:
        if not object_type.active:
            return str(err)

        return update_denied_message.format(object_id=object_id)

    return None


def authorize_object_placement(
        cmdb_object: CmdbObject,
        object_type: CmdbType,
        objects_manager: ObjectsManager,
        request_user: CmdbUser) -> None:
    """
    Refuses a placement write the caller may not make on the object it is for

    A placement write is both a READ of the object - its node is named after the object's summary - and an
    UPDATE of it, because the object's location field is written. See ``object_write_blocker`` for the rule

    Args:
        cmdb_object (CmdbObject): The CmdbObject the placement is written for
        object_type (CmdbType): Its resolved CmdbType
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 403 when the caller may not read the object, may not change it, or its type is
            deactivated - each with its own message
    """
    blocker: str | None = object_write_blocker(
        cmdb_object.get_public_id(), cmdb_object.get_type_id(), object_type, objects_manager, request_user,
    )

    if blocker:
        abort(403, blocker)


def abort_unless_move_allowed(cmdb_object: CmdbObject, object_type: CmdbType, parent: int | None,
                              request_user: CmdbUser) -> None:
    """
    Judges a placement write as the edit of the object it is - on the object, not only its Type

    The caller has to READ the stored object and may EDIT it from the stored state into the state placed at
    ``parent`` (``can()``, both states with their scope blocks): a conditional edit grant moves only the objects its
    conditions match, and never one out of them - a ``within`` condition judges the new placement. The location field
    is the one changed field, so the granting roles have to write it

    Args:
        cmdb_object (CmdbObject): The object as stored
        object_type (CmdbType): Its resolved CmdbType - the fields' classes are read from it
        parent (int | None): The new parent CmdbLocation id, or None to remove the placement
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 403 when the caller may not read the object, or may not change it into the moved state
    """
    before: dict[str, Any] = CmdbObject.to_json(cmdb_object)

    try:
        verify_object_allowed(request_user, ScopeOperation.VIEW, before)
    except AccessDeniedError:
        abort(403, LINKED_OBJECT_DENIED_MSG.format(object_id=cmdb_object.get_public_id()))

    after: dict[str, Any] = CmdbObject.to_json(with_location_parent(cmdb_object, parent))
    decision: AccessDecision = can(request_user, ScopeOperation.EDIT, before, after,
                                   field_classes=classes_of_fields(object_type.get_fields()))

    if not decision.allowed:
        abort(403, LINKED_OBJECT_UPDATE_DENIED_MSG.format(object_id=cmdb_object.get_public_id()))


def read_placeable_object(
        object_id: int,
        objects_manager: ObjectsManager,
        request_user: CmdbUser) -> PlacementTarget:
    """
    Reads the CmdbObject a placement is written for and refuses the write the caller may not make

    The first step of the single move: read through the caller's access rules
    (``read_linked_object``), the type resolved, then ``authorize_object_placement``. Runs before any other
    check, so a caller who may not touch the object learns nothing else about the placement

    Args:
        object_id (int): public_id of the CmdbObject being placed
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 404 when the object does not exist; 403 when the caller may not read or change it or
            its type is deactivated; 500 when its type cannot be resolved
        ObjectsManagerGetError: When the read fails

    Returns:
        PlacementTarget: The object and its CmdbType, for the placement checks and the write to reuse
    """
    linked_object: CmdbObject = read_linked_object(object_id, objects_manager, request_user)
    object_type: CmdbType = resolve_placed_object_type(linked_object, objects_manager)

    authorize_object_placement(linked_object, object_type, objects_manager, request_user)

    return PlacementTarget(linked_object, object_type)


def placed_document(object_doc: dict[str, Any], parent: int | None) -> dict[str, Any]:
    """
    A copy of an object document as a placement leaves it - every location-kind field holding ``parent``

    The one rule of a placement on an object's fields (``with_location_parent`` builds on it); the field entries are
    copied, so the stored document is left as it was whatever is later written into the copy

    Args:
        object_doc (dict[str, Any]): The stored object document
        parent (int | None): The parent CmdbLocation id the placement stores; None clears it

    Returns:
        dict[str, Any]: The placed copy
    """
    fields: list[Any] = [
        {**entry, CmdbObjectFieldKey.VALUE.value: parent}
        if isinstance(entry, dict) and entry.get(CmdbObjectFieldKey.TYPE.value) == FieldType.LOCATION
        else dict(entry) if isinstance(entry, dict) else entry
        for entry in object_doc.get(CmdbObjectKey.FIELDS.value) or []
    ]

    return {**object_doc, CmdbObjectKey.FIELDS.value: fields}


def with_location_parent(cmdb_object: CmdbObject, parent: int | None) -> CmdbObject:
    """
    Answers a copy of an object as it reads once its location field is pointed at ``parent``

    The in-memory twin of ``ObjectsManager.set_location_field_for_objects`` (``placed_document`` on the object's
    document). A caller that read the object before that write hands this on, so what is derived from it - the node
    name, when the location field is a summary field - matches the stored object without reading it again

    Args:
        cmdb_object (CmdbObject): The object as read before the write; left untouched
        parent (int | None): The parent CmdbLocation id the write stores

    Returns:
        CmdbObject: The copy carrying the new placement
    """
    # The serialised form still shares its nested values with the object, so it is copied whole
    return CmdbObject.from_data(placed_document(deepcopy(CmdbObject.to_json(cmdb_object)), parent))


def is_explicit_location_name(raw_name: str | None) -> bool:
    """
    Tells whether a request names its CmdbLocation itself, or leaves the name to be derived

    Args:
        raw_name (str | None): The name supplied in the request payload

    Returns:
        bool: True for a non-empty name; False for an empty string or None
    """
    return raw_name not in ('', None)


def derive_location_name(cmdb_object: CmdbObject, request_user: CmdbUser,
                         object_type: CmdbType | None = None) -> str:
    """
    Derives a CmdbLocation's name from its object: the rendered summary line, else ``ObjectID: <id>``

    Rendered without reference expansion: the summary line is built from the object's own values, so
    loading what the object references would only cost queries. The object's Type, when the caller holds it, is
    handed to the render as already read: the name is stored data the write itself authorized, so it is derived from
    the Type whoever writes (the render keeps only the Types its user may read among those it loads itself). An
    object whose type cannot be read renders nothing, and takes the fallback name too

    Args:
        cmdb_object (CmdbObject): The linked CmdbObject, already read by the caller
        request_user (CmdbUser): The user the summary line is rendered for
        object_type (CmdbType | None): The object's Type when the caller holds it. Defaults to None

    Returns:
        str: The derived name
    """
    known: RenderLookups = RenderLookups(types={object_type.public_id: object_type} if object_type else {})
    rendered_list: list[RenderResult] = CmdbMultiRender([cmdb_object], request_user, shared_lookups=known).result()

    if rendered_list:
        summary_line: str | None = rendered_list[0].summary_line

        if summary_line not in ('', None):
            return summary_line

    return OBJECT_ID_NAME_TEMPLATE.format(object_id=cmdb_object.public_id)


def _annotate_has_children(nodes: list[dict[str, Any]], parents_with_children: set[int]) -> None:
    """
    Recursively adds a ``has_children`` flag to every node of a serialized location forest

    The flag reflects whether the node has any direct child in the FULL tree (not merely in the
    pruned forest), so a search result can tell the frontend a shown node still has children to
    expand even when they were filtered out. Mutates the nodes in place

    Args:
        nodes (list[dict[str, Any]]): Serialized location nodes (each may carry a ``children`` list)
        parents_with_children (set[int]): public_ids known to have at least one direct child
    """
    for node in nodes:
        node[LOCATION_TREE_HAS_CHILDREN_KEY] = node[LocationKey.PUBLIC_ID.value] in parents_with_children

        child_nodes: list[dict[str, Any]] = node.get('children', [])

        if child_nodes:
            _annotate_has_children(child_nodes, parents_with_children)


def build_location_forest(
        locations: list[dict[str, Any]],
        parents_with_children: set[int] | None = None) -> list[dict[str, Any]]:
    """
    Assembles a flat list of CmdbLocation dicts into a nested location forest

    Locations whose ``parent`` is the root id become the roots of the forest; every other
    location is attached beneath its parent via ``LocationNode`` (which guards against parent
    cycles). Each root is then serialized to a nested, JSON-compatible dict. When
    ``parents_with_children`` is supplied (e.g. for the pruned search forest) every node also gets a
    ``has_children`` flag telling whether it has direct children in the FULL tree, even ones the
    prune left out

    Args:
        locations (list[dict[str, Any]]): Flat list of CmdbLocation dicts (e.g. from ``to_json``)
        parents_with_children (set[int] | None): public_ids that have at least one direct child in
            the full tree; when given, each node is annotated with ``has_children``

    Returns:
        list[dict[str, Any]]: The root locations serialized as nested trees
    """
    root_locations: list[LocationNode] = []
    descendant_locations: list[dict[str, Any]] = []

    for location in locations:
        if location['parent'] == RootLocationDefault.PUBLIC_ID:
            root_locations.append(LocationNode(location))
        else:
            descendant_locations.append(location)

    for root_location in root_locations:
        root_location.children = root_location.get_children(root_location.public_id, descendant_locations)

    forest: list[dict[str, Any]] = [LocationNode.to_json(root_location) for root_location in root_locations]

    if parents_with_children is not None:
        _annotate_has_children(forest, parents_with_children)

    return forest


def build_location_level(
        child_locations: list[dict[str, Any]],
        locations_manager: LocationsManager,
        visibility: TypeVisibility = EVERY_NODE_VISIBLE) -> list[dict[str, Any]]:
    """
    Serialises one level of the location tree, flagging which nodes have children of their own

    Powers the lazily-expanded sidebar tree: each returned node carries a ``has_children`` boolean so
    the frontend can render an expand control (and fetch the next level on demand) without loading the
    whole forest. The has-children hint for the entire level is resolved in a single grouped query
    rather than one lookup per node. Type metadata the tree does not use (type_id, type_label) is
    dropped from each node; type_selectable is kept so a drag-and-drop can gray out nodes that are
    not selectable as a parent

    Args:
        child_locations (list[dict[str, Any]]): The CmdbLocation dicts of a single tree level
        locations_manager (LocationsManager): db interface used for the grouped children lookup
        visibility (TypeVisibility): What the reader may see (``read_location_scope``)

    Returns:
        list[dict[str, Any]]: The level's nodes, each with an added ``has_children`` boolean
    """
    node_ids: list[int] = [location[LocationKey.PUBLIC_ID.value] for location in child_locations]
    parents_with_children: set[int] = locations_manager.get_parents_with_children(node_ids, visibility)

    nodes: list[dict[str, Any]] = []

    for location in child_locations:
        node: dict[str, Any] = {
            key: value for key, value in location.items() if key not in _TRIMMED_LOCATION_NODE_KEYS
        }
        node[LOCATION_TREE_HAS_CHILDREN_KEY] = location[LocationKey.PUBLIC_ID.value] in parents_with_children
        nodes.append(node)

    return nodes


# ------------------------------------------ OBJECT-DRIVEN LOCATION SYNC --------------------------------------------- #

def placement_unchanged(previous_object: dict[str, Any], new_data: dict[str, Any], location_name: str | None) -> bool:
    """
    Whether an update leaves the object's placement as it is - the same location value and no explicit node name

    Such an update neither moves the object nor renames its node, so nothing about the placement is judged or mirrored
    again: an update judges only what it changes - also a stored placement that became invalid since
    no longer blocks an unrelated edit

    Args:
        previous_object (dict[str, Any]): The stored object
        new_data (dict[str, Any]): The candidate document
        location_name (str | None): The transient node name the write carries; None when it carries none

    Returns:
        bool: True when both carry a location field with the same value and no name is given
    """
    had_field, previous_parent = extract_object_location_parent(previous_object.get(CmdbObjectKey.FIELDS.value) or [])
    has_field, parent = extract_object_location_parent(new_data.get(CmdbObjectKey.FIELDS.value) or [])

    return had_field and has_field and parent == previous_parent and location_name is None


def extract_object_location_parent(fields: list[dict[str, Any]]) -> tuple[bool, int | None]:
    """
    Reads the parent-location id from an object's location-typed field

    A CmdbType has at most one location field and its stored value is the public_id of the parent
    CmdbLocation. The first return flags whether the object even has a location field, so callers can
    skip the whole location sync for types without one; the second is the coerced parent id, where
    None means "no parent / remove" (a null or non-positive value)

    Args:
        fields (list[dict[str, Any]]): The object's fields (each a name+value+type triple)

    Returns:
        tuple[bool, int | None]: (has_location_field, parent_location_id_or_None)
    """
    location_field: dict[str, Any] | None = next(
        (field for field in fields if field.get(CmdbObjectFieldKey.TYPE) == FieldType.LOCATION),
        None,
    )

    if location_field is None:
        return False, None

    try:
        parent: int = int(location_field.get(CmdbObjectFieldKey.VALUE))
    except (TypeError, ValueError):
        return True, None

    return True, parent if parent > 0 else None


def validate_shared_move_parent(
        parent: int | None,
        locations_manager: LocationsManager,
        visibility: TypeVisibility) -> None:
    """
    Validates the target parent of a placement change - the half that does not depend on the object

    The synthetic root is always a valid, selectable parent; any other parent must exist, **be readable by the caller**
    and belong to a type that is selectable as a parent (``type_selectable``, denormalized onto the location node).
    Removing the placement (``parent`` None) is always allowed. Split out so a bulk move can check the parent it
    shares across the whole batch once instead of once per object.

    **A caller may only place under a node it can see** - the branch rule of the reads
    (``location_read_scope.abort_unless_location_readable``): the node and every node above it must hold an object of
    a Type the caller may READ, else the 403 a read naming that node answers. Checked after the existence (a missing
    node is the 400, as a read's 404) and before the selectability, so a hidden node reveals nothing about itself

    Args:
        parent (int | None): The new parent CmdbLocation id, or None to remove the placement
        locations_manager (LocationsManager): db interface for CmdbLocations
        visibility (TypeVisibility): What the reader may see (``read_location_scope``)

    Raises:
        HTTPException: 400 when the parent does not exist or is not selectable as a parent; 403 when the parent, or a
            node above it, holds an object of a Type the caller may not read
    """
    if parent is None or parent == RootLocationDefault.PUBLIC_ID:
        return

    parent_location: dict[str, Any] | None = locations_manager.get_location(parent)

    if not parent_location:
        abort(400, f"The selected parent Location (ID:{parent}) does not exist!")

    abort_unless_location_readable(locations_manager, parent, visibility)

    if not parent_location.get(LocationKey.TYPE_SELECTABLE.value, True):
        abort(400, f"The selected parent Location (ID:{parent}) is not selectable as a parent!")


def validate_object_location_change(
        object_id: int,
        parent: int | None,
        locations_manager: LocationsManager,
        visibility: TypeVisibility) -> None:
    """
    Validates a pending change to an object's location placement, aborting 400 (or 403) when invalid

    Only a real change is validated (an unchanged parent is a no-op). Setting a parent requires that
    parent CmdbLocation to exist, to belong to a type that is selectable as a parent, and to not sit
    inside the object's own location subtree (which would create a cycle). Removing the parent is
    always allowed: the location node's direct children are promoted onto its own parent rather than
    being orphaned. The synthetic root is always a valid, selectable parent. A new parent must be readable by the
    caller (``validate_shared_move_parent``); an unchanged one is not judged again, so an object already under a node
    that became hidden can still be saved

    Args:
        object_id (int): public_id of the CmdbObject whose location is changing
        parent (int | None): The new parent CmdbLocation id, or None to remove the placement
        locations_manager (LocationsManager): db interface for CmdbLocations
        visibility (TypeVisibility): What the reader may see (``read_location_scope``)

    Raises:
        HTTPException: 400 when the parent does not exist, is not selectable as a parent, or the
            change would create a cycle; 403 when the new parent, or a node above it, is hidden from the caller
    """
    existing: dict[str, Any] | None = locations_manager.get_location_for_object(object_id)

    if not is_new_parent(existing, parent):
        return

    validate_shared_move_parent(parent, locations_manager, visibility)
    abort_if_location_cycle(existing, parent, locations_manager)


def is_new_parent(existing: dict[str, Any] | None, parent: int | None) -> bool:
    """
    Reports whether a placement change sets a parent the object does not already have

    An unchanged parent is no change at all, and removing the placement (``parent`` None) is always allowed: the
    location node is deleted and its direct children are promoted onto its own parent (see
    LocationsManager.delete_location). Only a new parent is validated

    Args:
        existing (dict[str, Any] | None): The object's current location node, None when it has none
        parent (int | None): The requested parent CmdbLocation id

    Returns:
        bool: True when a parent is set that differs from the current one
    """
    current_parent: int | None = existing['parent'] if existing else None

    return parent is not None and parent != current_parent


def abort_if_location_cycle(existing: dict[str, Any] | None, parent: int, locations_manager: LocationsManager) -> None:
    """
    Refuses a new parent inside the object's own location subtree, which would create a cycle

    The per-object half of a placement check: it depends on where the object sits, so a bulk move runs it once per
    object while the shared parent is judged once (``validate_shared_move_parent``)

    Args:
        existing (dict[str, Any] | None): The object's current location node; None (no node yet) cannot cycle
        parent (int): The new parent CmdbLocation id
        locations_manager (LocationsManager): Reads the node's descendants

    Raises:
        HTTPException: 400 when the parent is the node itself or one of its descendants
    """
    if not existing:
        return

    forbidden: set[int] = {existing['public_id']}
    forbidden |= {
        descendant['public_id']
        for descendant in locations_manager.get_all_descendant_locations(existing['public_id'])
    }

    if parent in forbidden:
        abort(400, f"The selected parent Location (ID:{parent}) would create a cycle in the location tree!")


def delete_location_with_reparenting(
        location: dict[str, Any],
        locations_manager: LocationsManager,
        objects_manager: ObjectsManager) -> bool:
    """
    Deletes a CmdbLocation node and re-parents its direct children onto the node's own parent

    Keeps the object<->location mirror consistent across both collections: the child location NODES
    are promoted onto the deleted node's parent by LocationsManager.delete_location, and the owning
    child OBJECTS' location field (which stores their parent-location id) is re-pointed at the same
    grandparent here. Without the object-side update those fields would dangle at the deleted node
    and the objects would fail validate_object_location_change on their next edit. It is THE delete path for a
    CmdbLocation - every caller goes through it, never through LocationsManager.delete_location alone

    **All-or-nothing by compensation.** The three writes - the children promoted, the node removed, the object
    fields re-pointed - are recorded in a WriteLedger before each runs, so a failure part-way undoes them (the
    children back under this node, the node back under its old id, the fields back at it) and the request fails
    with the error it hit. MongoDB transactions would need a replica set, which DataGerry does not run on

    Args:
        location (dict[str, Any]): The CmdbLocation to delete (carries its public_id and parent)
        locations_manager (LocationsManager): db interface for CmdbLocations
        objects_manager (ObjectsManager): db interface for CmdbObjects

    Raises:
        LocationsManagerDeleteError: When the CmdbLocation is the synthetic root, when it has
            children but no parent to promote them onto, or when the deletion itself fails - with every
            write already made undone
        werkzeug.exceptions.InternalServerError: When a failure's undo could not finish - the 500 names the
            writes still in effect
        BaseManagerGetError | BaseManagerIterationError | BaseManagerUpdateError: If the scope blocks of the objects
            below the node could not be refreshed - the delete itself stands

    Returns:
        bool: True if the location was deleted
    """
    public_id: int = location[LocationKey.PUBLIC_ID.value]

    # Everything the three writes change, read BEFORE the first of them: the node itself, its direct children
    # (whose parent the promotion rewrites) and the objects owning those children (whose field is re-pointed)
    stored_node: dict[str, Any] | None = locations_manager.get_one_by({LocationKey.PUBLIC_ID.value: public_id})
    children: list[dict[str, Any]] = locations_manager.find(criteria={LocationKey.PARENT.value: public_id})
    child_object_ids: list[int] = usable_object_ids(children)

    # All-or-nothing by compensation (MongoDB transactions need a replica set): each write is recorded before it
    # runs, so a failure part-way puts the children back under this node, the node back, and the object fields
    # back at it - and the request fails with the error it hit. The scope blocks below the node follow the tree as it
    # ends up - removed, or put back by the undo
    scoped_ids: list[int] = [*usable_object_ids([location]), *child_object_ids]

    try:
        with undone_on_failure(LOCATION_DELETE_UNDO_INCOMPLETE_MSG) as ledger:
            ack: bool = _delete_and_reparent(ledger, location, stored_node, children, locations_manager,
                                             objects_manager)
    except BaseException:
        # The undo re-points the fields before it restores the node, so the blocks it left were computed against a
        # half-restored tree: recompute them against the restored one. Best-effort - the request fails with its error
        ObjectScopeBlocks(objects_manager).try_refresh_naming(scoped_ids, (CmdbObjectScopeKey.LOCATIONS,))
        raise

    ObjectScopeBlocks(objects_manager).refresh_naming(scoped_ids, (CmdbObjectScopeKey.LOCATIONS,))

    return ack


def _delete_and_reparent(
        ledger: WriteLedger,
        location: dict[str, Any],
        stored_node: dict[str, Any] | None,
        children: list[dict[str, Any]],
        locations_manager: LocationsManager,
        objects_manager: ObjectsManager) -> bool:
    """
    The three ledgered writes of a location delete: the children promoted, the node removed, the object fields
    re-pointed - each recorded before it runs

    Args:
        ledger (WriteLedger): Records every write, so a failure part-way is undone
        location (dict[str, Any]): The CmdbLocation to delete
        stored_node (dict[str, Any] | None): The node as stored
        children (list[dict[str, Any]]): Its direct children as stored
        locations_manager (LocationsManager): db interface for CmdbLocations
        objects_manager (ObjectsManager): db interface for CmdbObjects

    Returns:
        bool: True if the location was deleted
    """
    public_id: int = location[LocationKey.PUBLIC_ID.value]
    # 'parent' is nullable in the schema; a node without one is refused by delete_location below,
    # unless it has no children at all - in which case there is no object field to re-point either
    grandparent_id: int | None = location.get(LocationKey.PARENT.value)
    child_object_ids: list[int] = usable_object_ids(children)

    for child in children:
        ledger.updated(locations_manager, child[LocationKey.PUBLIC_ID.value], child)

    if stored_node:
        ledger.deleted(locations_manager, public_id, stored_node)

    # promotes the child location NODES onto the grandparent, then removes this node
    ack: bool = locations_manager.delete_location(public_id, stored_node, children)

    if child_object_ids:
        # Only the location field is put back - a full-object snapshot would also overwrite any other edit
        # made to one of these objects in the meantime
        ledger.compensated(
            CmdbObject.COLLECTION,
            f"the location field of CmdbObject(s) {child_object_ids}",
            undo=lambda: objects_manager.set_location_field_for_objects(child_object_ids, public_id),
            verify=lambda: location_fields_point_at(objects_manager, child_object_ids, public_id),
        )

        # keep the mirrored object fields in sync with the re-parented nodes
        objects_manager.set_location_field_for_objects(child_object_ids, grandparent_id)

    return ack


def location_fields_point_at(objects_manager: ObjectsManager, object_ids: list[int], parent_id: int | None) -> bool:
    """
    Answers whether every listed CmdbObject's location field holds the given parent CmdbLocation id

    The verification of an undone location-field write: one projected read, only each object's fields

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        object_ids (list[int]): The CmdbObjects to check
        parent_id (int | None): The parent CmdbLocation id every one of them should carry

    Returns:
        bool: True when every listed object is stored and carries it; objects without a location field do not
            count against it
    """
    documents: list[dict[str, Any]] = objects_manager.find_objects(
        {CmdbObjectKey.PUBLIC_ID.value: {'$in': object_ids}}, as_dict=True,
        projection={CmdbObjectKey.PUBLIC_ID.value: 1, CmdbObjectKey.FIELDS.value: 1},
    )

    if len(documents) != len(set(object_ids)):
        return False

    for document in documents:
        location_field: dict[str, Any] | None = next(
            (field for field in document.get(CmdbObjectKey.FIELDS.value) or []
             if field.get(CmdbObjectFieldKey.TYPE) == FieldType.LOCATION),
            None,
        )

        if location_field is not None and location_field.get(CmdbObjectFieldKey.VALUE) != parent_id:
            return False

    return True


def normalize_parent_id(raw_parent: Any) -> int | None:
    """
    Coerces a request-supplied parent id to a positive int, or None for "no placement"

    Mirrors the object location field semantics (see extract_object_location_parent): a null,
    non-integer, or non-positive value (e.g. 0) means "remove the placement", any positive value is
    a parent CmdbLocation id

    Args:
        raw_parent (Any): The raw ``parent`` value from the request body

    Returns:
        int | None: The positive parent id, or None to remove the placement
    """
    try:
        parent: int = int(raw_parent)
    except (TypeError, ValueError):
        return None

    return parent if parent > 0 else None


def abort_if_not_placeable(current_object: CmdbObject) -> None:
    """
    Refuses an object that cannot sit in the location tree

    Only an object whose type declares a location field can be placed

    Args:
        current_object (CmdbObject): The CmdbObject being placed

    Raises:
        HTTPException: 400 when the object has no location field
    """
    if not current_object.has_fields_of_type(FieldType.LOCATION):
        abort(400, f"Object with ID:{current_object.get_public_id()} has no location field and cannot be placed in "
                   "the location tree!")


def validate_object_location_move(
        object_id: int,
        parent: int | None,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        request_user: CmdbUser) -> PlacementTarget:
    """
    Read-only validation of a placement move; returns the object and its type for the caller to reuse

    Reads the object and refuses a caller who may not move it (``read_placeable_object``, then the move judged as an
    edit of the object - ``abort_unless_move_allowed``), then confirms the object declares a location field and the
    target placement is legal (parent exists, is readable by the caller, is selectable-as-parent, no cycle - via
    validate_object_location_change). The type is the one the read resolved, read once. Writes nothing. The bulk move
    (``validate_object_location_moves``) runs the same checks with the batch's shared reads hoisted

    Args:
        object_id (int): public_id of the CmdbObject to move
        parent (int | None): The new parent CmdbLocation id, or None to remove the placement
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        request_user (CmdbUser): The caller, whose READ and UPDATE the object's type has to grant

    Raises:
        HTTPException: 404 when the object is missing; 403 when the caller may not read or change it, its
            type is deactivated, or the new parent sits in a branch hidden from the caller; 400 when it has no
            location field or the placement is invalid; 500 when the object's type cannot be resolved

    Returns:
        PlacementTarget: The moved object and its resolved CmdbType (reused by move_object_location)
    """
    target: PlacementTarget = read_placeable_object(object_id, objects_manager, request_user)
    abort_unless_move_allowed(target.cmdb_object, target.object_type, parent, request_user)

    abort_if_not_placeable(target.cmdb_object)
    validate_object_location_change(object_id, parent, locations_manager, read_location_scope(request_user))

    return target


def validate_object_location_moves(
        object_ids: list[int],
        parent: int | None,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        request_user: CmdbUser) -> dict[int, PlacementTarget]:
    """
    Read-only validation of a BULK placement move; returns each object and its type for the caller to reuse

    Runs the same checks as ``validate_object_location_move``, but without re-reading what the whole batch
    shares:

    - the objects are fetched in ONE ``$in`` query instead of one read per object
    - each distinct type is resolved ONCE, and the caller's READ + UPDATE on it is decided once
      (``authorize_object_placement``), however many objects of it are in the batch; each object is then judged
      itself - READ, and the move as an edit (``abort_unless_move_allowed``)
    - the target parent is the same for the entire batch, so its existence, readability (the caller's denied
      Types are resolved once) and selectable-as-parent checks run once rather than per object; the per-object
      cycle check still runs individually, because it depends on where each object currently sits

    Every object is found and authorized before anything about the placement is checked, so a caller who
    may not move one of them learns nothing else: a missing object is the 404 and a denied one the 403,
    whatever the parent is. One denied object refuses the whole batch

    Args:
        object_ids (list[int]): public_ids of the CmdbObjects to move
        parent (int | None): The new parent CmdbLocation id, or None to remove the placements
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        request_user (CmdbUser): The caller, whose READ and UPDATE every object's type has to grant

    Raises:
        HTTPException: 404 when a listed object is missing; 403 when the caller may not read or change one, its
            type is deactivated, or the parent sits in a branch hidden from the caller; 400 when one has no
            location field or a placement is invalid; 500 when an object's type cannot be resolved

    Returns:
        dict[int, PlacementTarget]: The object and its resolved CmdbType per object_id (reused by
            move_object_location)
    """
    objects_by_id: dict[int, CmdbObject] = {
        current_object.get_public_id(): current_object
        for current_object in objects_manager.get_objects_by(
            criteria={CmdbObjectKey.PUBLIC_ID.value: {'$in': object_ids}},
        )
    }

    types_by_id: dict[int, CmdbType] = {}

    for object_id in object_ids:
        current_object: CmdbObject | None = objects_by_id.get(object_id)

        if not current_object:
            abort(404, f"Object with ID:{object_id} not found!")

        type_id: int = current_object.get_type_id()

        if type_id not in types_by_id:
            object_type: CmdbType = resolve_placed_object_type(current_object, objects_manager)
            authorize_object_placement(current_object, object_type, objects_manager, request_user)
            types_by_id[type_id] = object_type

        # The Type allows moving some of its objects; this one has to be among them
        abort_unless_move_allowed(current_object, types_by_id[type_id], parent, request_user)

    # The caller's denied Types, once for the batch: the parent is shared, and so is the question whether it may be seen
    visibility: LocationReadScope = read_location_scope(request_user)
    validate_shared_move_parent(parent, locations_manager, visibility)

    validated_targets: dict[int, PlacementTarget] = {}

    for object_id in object_ids:
        current_object = objects_by_id[object_id]
        type_id = current_object.get_type_id()

        abort_if_not_placeable(current_object)

        # The shared parent was judged once above; what is left depends on where this object sits
        existing: dict[str, Any] | None = locations_manager.get_location_for_object(object_id)

        if is_new_parent(existing, parent):
            abort_if_location_cycle(existing, parent, locations_manager)

        validated_targets[object_id] = PlacementTarget(current_object, types_by_id[type_id])

    return validated_targets


def move_object_location(
        object_id: int,
        parent: int | None,
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        target: PlacementTarget | None = None) -> None:
    """
    Moves one object's location placement to a new parent, mirroring both sides of the tree

    Validates the move (unless a pre-validated ``target`` is supplied by a bulk caller), then
    updates BOTH sides of the object<->location mirror: the object's location field value and its
    CmdbLocation node (created / re-parented / removed by sync_object_location, which promotes the
    node's children onto its own parent when the placement is removed). ``parent`` None removes the
    placement. This is a targeted placement change - it does NOT bump the object version or emit an edit log /
    webhook itself; when a Field Rule fires on the move, the routes write its values afterwards and record the edit
    (``placement_rules``)

    Args:
        object_id (int): public_id of the CmdbObject to move
        parent (int | None): The new parent CmdbLocation id, or None to remove the placement
        request_user (CmdbUser): The user making the request (authorized on the object when ``target`` is None,
            and used to derive the node name)
        objects_manager (ObjectsManager): db interface for CmdbObjects
        locations_manager (LocationsManager): db interface for CmdbLocations
        target (PlacementTarget | None): The object and type validate_object_location_move(s) answered;
            when None the move is validated here first. The object is handed on to the mirror, so a move
            reads it once

    Raises:
        HTTPException: 404 / 403 / 400 / 500 as raised by validate_object_location_move
    """
    if target is None:
        target = validate_object_location_move(object_id, parent, objects_manager, locations_manager, request_user)

    objects_manager.set_location_field_for_objects([object_id], parent)
    sync_object_location(
        object_id, parent, None, target.object_type, request_user, objects_manager, locations_manager,
        cmdb_object=with_location_parent(target.cmdb_object, parent),
    )


def sync_object_location(
        object_id: int,
        parent: int | None,
        location_name: str | None,
        object_type: CmdbType,
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        locations_manager: LocationsManager,
        cmdb_object: CmdbObject | None = None) -> None:
    """
    Mirrors an object's location placement into the CmdbLocation tree (best-effort)

    Creates, updates or deletes the object's CmdbLocation so the separate location tree matches the
    object's location field: a parent with no existing location -> create; a changed parent (or an
    explicit name) on an existing location -> update; a removed parent -> delete. An unchanged parent
    with no name given is a no-op. Any failure is logged and swallowed so the already-persisted object
    is never lost - there are no cross-collection transactions here (best-effort). Call
    validate_object_location_change first to reject an invalid placement before the object is saved

    Args:
        object_id (int): public_id of the CmdbObject
        parent (int | None): The parent CmdbLocation id, or None to remove the placement
        location_name (str | None): Optional custom tree name; when None the name is derived
        object_type (CmdbType): The object's CmdbType (supplies label/icon/selectable for a new node)
        request_user (CmdbUser): The user making the request (used to render a derived name)
        objects_manager (ObjectsManager): db interface used to derive the name
        locations_manager (LocationsManager): db interface for CmdbLocations
        cmdb_object (CmdbObject | None): The object as the caller already holds it; when None and the
            name has to be derived, the stored object is read - unscoped, because every caller's own
            write already authorized it
    """
    try:
        existing: dict[str, Any] | None = locations_manager.get_location_for_object(object_id)
        current_parent: int | None = existing['parent'] if existing else None

        # Nothing changed and no explicit rename requested -> leave the location untouched
        if parent == current_parent and location_name is None:
            return

        if parent is None:
            if existing:
                delete_location_with_reparenting(existing, locations_manager, objects_manager)
            return

        # The stored object is read only when the name has to be derived from it
        resolved_name: str = location_name if is_explicit_location_name(location_name) else derive_location_name(
            cmdb_object or read_linked_object(object_id, objects_manager, None), request_user, object_type,
        )

        if existing:
            locations_manager.update_location(object_id, {'parent': parent, 'name': resolved_name})
        else:
            locations_manager.insert_location({
                'object_id': object_id,
                'parent': parent,
                'type_id': object_type.public_id,
                'type_label': object_type.label,
                'type_icon': object_type.get_icon(),
                'type_selectable': object_type.selectable_as_parent,
                'name': resolved_name,
            })

        # The object's own chain, and the chain of every object placed below it
        ObjectScopeBlocks(objects_manager).refresh_naming([object_id], (CmdbObjectScopeKey.LOCATIONS,))
    except Exception as err:
        LOGGER.error("[sync_object_location] Failed to sync Location for Object ID:%s: %s. Type: %s",
                     object_id, err, type(err))
