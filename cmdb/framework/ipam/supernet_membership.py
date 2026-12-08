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
Mutates the SUBNET <-> SUPERNET membership relation

The frontend's supernet overview lets a user pick one or more rows and detach them from the
supernet. Detach means clearing the SUBNET CmdbObject's 'dg-supernet-ref' field value to
None; the subnet (and any of its CIDR-children that still reference the same supernet) stay
in the database. CIDR-children are not auto-detached: a child that was nested under one of
the selected subnets keeps its own dg-supernet-ref and simply surfaces as a new top-level
row on the next overview load

This module is intentionally read/write-split from supernet_overview.py: the overview module
only shapes payloads, while every mutation against the membership relation lives here. The
helpers are decomposed so each step (input coercion, batch-size cap, supernet identity check,
access check, candidate membership query, batch field clear) is unit-testable in isolation.
``unassign_subnets_from_supernet`` is the single orchestrator the route layer calls

**The detach is a user's direct edit of the SUBNETs it names**, so it records what every object edit
records: the version bump and edit stamp go into the same single-document statement that clears the
reference, and every SUBNET it detached is handed to the orchestrator's ``on_write`` callback
afterwards, which the route turns into the change-log entry and the UPDATE webhook. The write itself
is one unordered bulk write whose statements re-assert the current supernet reference, so a SUBNET a
concurrent writer reassigned in between is skipped rather than clobbered - and is not reported as
detached. The access check runs before the write: ``verify_subnet_write_access`` refuses a caller the SUBNET Type
grants edit on no object, then ``verify_subnet_detaches_allowed`` judges every target SUBNET itself
"""
from typing import Any

from flask import abort
from pymongo import UpdateOne

from cmdb.manager import ObjectsManager, TypesManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.models.object_model import CmdbObjectKey, CmdbObjectFieldKey, CmdbObjectScopeKey
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.special_type_model.ipam_constants import (
    SubnetField,
    IpamUnassignKey,
    IpamUnassignLimits,
)
from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
from cmdb.models.type_model import CmdbType
from cmdb.framework.field_rules import apply_field_rules_or_refuse
from cmdb.framework.access_engine import AccessDecision, can, refusal_message, scope_filter, type_document_reachable
from cmdb.framework.ipam.references import resolve_special_type_id, resolve_special_type_document
from cmdb.framework.ipam.references_constants import EXISTENCE_LIMIT, REFERENCE_PROJECTION
from cmdb.framework.object_edit import (
    ObjectWriteCallback,
    PlannedEdit,
    build_edit_stamp,
    hand_over_object_writes,
    plan_object_edit,
)
from cmdb.utils import is_strict_int
# -------------------------------------------------------------------------------------------------------------------- #


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  PURE HELPERS                                                        #
# -------------------------------------------------------------------------------------------------------------------- #
def normalize_subnet_id_list(raw: Any) -> list[int]:
    """
    Coerces the request payload's ``subnet_ids`` value into a deduplicated list of ints

    The payload field is rejected with HTTP 400 when it is missing, not a list, empty, or
    contains a non-integer (booleans are rejected even though Python treats them as ints,
    so a stray ``true`` cannot silently target subnet id ``1``). Duplicates are removed
    while preserving the order of the first occurrence so the response payload echoes the
    list back in the caller's original order

    Args:
        raw (Any): The raw value read off the JSON body for the 'subnet_ids' key

    Returns:
        list[int]: The deduplicated, integer-typed subnet public_ids in input order
    """
    if not isinstance(raw, list) or not raw:
        abort(400, f"'{IpamUnassignKey.SUBNET_IDS.value}' must be a non-empty list of integers!")

    deduped: list[int] = []
    seen: set[int] = set()

    for entry in raw:
        if not is_strict_int(entry):
            abort(
                400,
                f"'{IpamUnassignKey.SUBNET_IDS.value}' contains a non-integer entry: {entry!r}",
            )

        if entry in seen:
            continue

        seen.add(entry)
        deduped.append(entry)

    return deduped


def diff_missing_ids(requested: list[int], present_objs: list[dict[str, Any]]) -> list[int]:
    """
    Returns the requested public_ids that were not present in ``present_objs``

    Used by the validate-all-or-nothing flow: ``present_objs`` is the result of querying the
    DB for SUBNET CmdbObjects that are assigned to the supernet and whose public_id is in
    ``requested``. Anything in ``requested`` that does not come back is either not a SUBNET,
    does not exist, or is not currently assigned to the supernet. The order of ``requested``
    is preserved in the returned list so error messages echo the caller's input order

    Args:
        requested (list[int]): The public_ids the caller asked to unassign
        present_objs (list[dict[str, Any]]): SUBNET CmdbObject documents that came back from
            the membership query

    Returns:
        list[int]: The subset of ``requested`` not represented in ``present_objs``,
            in input order
    """
    present_ids: set[Any] = {obj.get(CmdbObjectKey.PUBLIC_ID) for obj in present_objs}

    return [sid for sid in requested if sid not in present_ids]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                   DATA LOADING                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
def assert_supernet_exists(
    objects_manager: ObjectsManager,
    types_manager: TypesManager,
    supernet_public_id: int,
    request_user: CmdbUser | None = None,
) -> None:
    """
    Aborts the request when the public_id does not resolve to a SUPERNET CmdbObject the caller may view

    Aborts HTTP 400 when no SUPERNET CmdbType is defined or when the public_id refers to a
    CmdbObject of a different type; aborts HTTP 404 when no CmdbObject with the public_id
    exists **or the caller may not view it** - the read goes through the caller's VIEW filter
    (``scope_filter``, judged per object), so a hidden object answers exactly like a missing one and
    its type is not told. Returns nothing on success - the caller does not need the supernet
    document itself for the unassign flow

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        supernet_public_id (int): public_id the caller named as the supernet to detach from
        request_user (CmdbUser | None): The caller, whose VIEW filter narrows the read; None reads unscoped (an
            internal caller)

    Raises:
        BaseManagerGetError: When the caller's access rules could not be read
    """
    supernet_type_id: int | None = resolve_special_type_id(types_manager, SpecialType.SUPERNET)

    if supernet_type_id is None:
        abort(400, "No SUPERNET CmdbType is defined; cannot unassign subnets!")

    # Existence and type only: at most one match, its id and type - of the objects the caller may view
    criteria: dict[str, Any] = {CmdbObjectKey.PUBLIC_ID: supernet_public_id}
    view_filter: dict[str, Any] = scope_filter(request_user, ScopeOperation.VIEW) if request_user else {}

    if view_filter:
        criteria = {'$and': [criteria, view_filter]}

    candidates: list[dict[str, Any]] = objects_manager.find_objects(
        criteria,
        as_dict=True,
        projection=REFERENCE_PROJECTION,
        limit=EXISTENCE_LIMIT,
    )

    if not candidates:
        abort(404, f"Supernet with public_id {supernet_public_id} was not found!")

    if candidates[0].get(CmdbObjectKey.TYPE_ID) != supernet_type_id:
        abort(400, f"Object with public_id {supernet_public_id} is not a SUPERNET!")


def load_assigned_subnets(
    objects_manager: ObjectsManager,
    types_manager: TypesManager,
    supernet_public_id: int,
    subnet_ids: list[int],
    request_user: CmdbUser | None = None,
) -> list[dict[str, Any]]:
    """
    Returns SUBNET CmdbObject documents that are currently assigned to the supernet and
    whose public_id is in ``subnet_ids`` - of those, only the ones the caller may view

    A single Mongo query enforces the conditions at once: type is SUBNET, public_id is in
    the requested set, the dg-supernet-ref field value equals ``supernet_public_id``, and - with a
    caller - the caller's VIEW filter (``scope_filter``, judged per object). Any requested id that is
    not a SUBNET, does not exist, is not assigned to this supernet or is hidden from the caller is
    simply absent from the result - callers use ``diff_missing_ids`` to surface them, so a hidden
    SUBNET is reported exactly like a missing one

    Returns an empty list when no SUBNET CmdbType is defined yet so a virgin install cannot
    falsely report unassignable ids; the caller's downstream diff will then report every
    requested id as missing, which is still the correct outcome

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        supernet_public_id (int): public_id of the SUPERNET to check membership against
        subnet_ids (list[int]): SUBNET public_ids the caller asked to unassign
        request_user (CmdbUser | None): The caller, whose VIEW filter narrows the read; None reads unscoped (an
            internal caller)

    Raises:
        BaseManagerGetError: When the caller's access rules could not be read

    **Read whole, deliberately**: each document feeds ``plan_subnet_detaches`` → ``plan_object_edit``, whose diff
    over the whole document is the detach's version bump and edit-log ``changes`` - a partial document would diff
    wrong

    Returns:
        list[dict[str, Any]]: SUBNET CmdbObject documents matching all three conditions
    """
    subnet_type_id: int | None = resolve_special_type_id(types_manager, SpecialType.SUBNET)

    if subnet_type_id is None:
        return []

    criteria: dict[str, Any] = {
        CmdbObjectKey.PUBLIC_ID: {'$in': subnet_ids},
        CmdbObjectKey.TYPE_ID: subnet_type_id,
        CmdbObjectKey.FIELDS: {
            '$elemMatch': {
                CmdbObjectFieldKey.NAME: SubnetField.PARENT_SUPERNET,
                CmdbObjectFieldKey.VALUE: supernet_public_id,
            },
        },
    }

    view_filter: dict[str, Any] = scope_filter(request_user, ScopeOperation.VIEW) if request_user else {}

    if view_filter:
        criteria = {'$and': [criteria, view_filter]}

    return objects_manager.find_objects(criteria, as_dict=True)


# -------------------------------------------------------------------------------------------------------------------- #
#                                                      WRITES                                                          #
# -------------------------------------------------------------------------------------------------------------------- #
def verify_subnet_write_access(
    types_manager: TypesManager,
    request_user: CmdbUser | None,
) -> None:
    """
    Aborts 403 when the caller may UPDATE no SUBNET CmdbObject at all

    The Type-level half of the detach's check: a caller the SUBNET Type grants EDIT on no object is refused before
    anything is read. A grant on some SUBNETs (a conditional assignment) passes here - every target is judged itself
    next (``verify_subnet_detaches_allowed``), before the single write

    ``clear_supernet_ref`` writes the SUBNETs directly instead of through
    ``ObjectsManager.update_object``, so this is the access check that method would apply, asked at
    the one place a batch write can ask it

    Args:
        types_manager (TypesManager): db interface for CmdbTypes
        request_user (CmdbUser | None): The CmdbUser performing the detach; None skips the check,
            which is what an internal caller with no request context passes

    Returns:
        None: Returns normally when the caller may write, otherwise aborts the request
    """
    if request_user is None:
        return

    subnet_type_doc: dict[str, Any] | None = resolve_special_type_document(types_manager, SpecialType.SUBNET)

    if not subnet_type_doc:
        return

    # Reached on some SUBNETs is enough here: every target is judged itself next (verify_subnet_detaches_allowed)
    if not type_document_reachable(request_user, ScopeOperation.EDIT, subnet_type_doc):
        abort(403, "No permission to unassign SUBNETs from a supernet!")


def resolve_subnet_type(types_manager: TypesManager, request_user: CmdbUser | None) -> CmdbType | None:
    """
    The SUBNET Type the Field Rules of a detach read, when they run at all

    Args:
        types_manager (TypesManager): db interface for CmdbTypes
        request_user (CmdbUser | None): The caller; None (an internal caller) runs no rules, so nothing is read

    Returns:
        CmdbType | None: The SUBNET Type; None without a caller or a SUBNET Type
    """
    if request_user is None:
        return None

    subnet_type_id: int | None = resolve_special_type_id(types_manager, SpecialType.SUBNET)

    return types_manager.get_type_instance(subnet_type_id) if subnet_type_id is not None else None


def verify_subnet_detaches_allowed(assigned_objs: list[dict[str, Any]], supernet_public_id: int,
                                   request_user: CmdbUser | None) -> None:
    """
    Aborts 403 when the caller may not edit one of the SUBNETs from its stored state into the detached one

    ``verify_subnet_write_access`` answers whether the caller may update *some* SUBNETs; a conditional grant reaches
    only the SUBNETs its conditions match (judged on both states - a SUBNET in an ``in_network`` scope leaves it with
    its supernet), so every target is judged itself, before anything is written - the batch stays all-or-nothing

    Args:
        assigned_objs (list[dict[str, Any]]): The SUBNET documents about to be detached
        supernet_public_id (int): public_id of the supernet they are detached from
        request_user (CmdbUser | None): The caller; None skips the check (an internal caller)

    Raises:
        HTTPException: 403 with the access engine's refusal for the first SUBNET refused
    """
    if request_user is None:
        return

    for subnet_doc in assigned_objs:
        decision: AccessDecision = can(request_user, ScopeOperation.EDIT, subnet_doc,
                                       clear_supernet_ref_in_document(subnet_doc, supernet_public_id))

        if not decision.allowed:
            abort(403, refusal_message(decision))


def clear_supernet_ref_in_document(subnet_doc: dict[str, Any], supernet_public_id: int) -> dict[str, Any]:
    """
    Returns a copy of a SUBNET document whose dg-supernet-ref entry no longer names the supernet

    Only the entry that still carries ``supernet_public_id`` is cleared, which is exactly what the
    array filter of the write matches; every other field entry is forwarded unchanged. The input
    document is not modified

    Args:
        subnet_doc (dict[str, Any]): The stored SUBNET CmdbObject document
        supernet_public_id (int): public_id of the supernet being detached from

    Returns:
        dict[str, Any]: The document as the detach leaves it
    """
    fields: list[dict[str, Any]] = [
        {**entry, CmdbObjectFieldKey.VALUE.value: None}
        if entry.get(CmdbObjectFieldKey.NAME) == SubnetField.PARENT_SUPERNET
        and entry.get(CmdbObjectFieldKey.VALUE) == supernet_public_id
        else entry
        for entry in subnet_doc.get(CmdbObjectKey.FIELDS, []) or []
    ]

    return {**subnet_doc, CmdbObjectKey.FIELDS.value: fields}


def plan_subnet_detaches(
    subnet_docs: list[dict[str, Any]],
    supernet_public_id: int,
    request_user: CmdbUser | None = None,
    subnet_type: CmdbType | None = None,
) -> dict[int, PlannedEdit]:
    """
    Computes the version bump and diff of every detach, before anything is written

    The Field Rules run on every detach, as on every user's object write: a value they set joins the detach (the plan
    carries the fields to write), an invalid one refuses the whole batch before anything is written

    Args:
        subnet_docs (list[dict[str, Any]]): The SUBNETs to detach (from ``load_assigned_subnets``)
        supernet_public_id (int): public_id of the supernet being detached from
        request_user (CmdbUser | None): The CmdbUser detaching; None (an internal caller) runs no rules
        subnet_type (CmdbType | None): The SUBNET Type the rules read the field definitions from; None runs no rules

    Raises:
        HTTPException: 400 when a value a rule sets would be invalid

    Returns:
        dict[int, PlannedEdit]: One plan per SUBNET, keyed by its public_id
    """
    plans: dict[int, PlannedEdit] = {}

    for doc in subnet_docs:
        detached: dict[str, Any] = clear_supernet_ref_in_document(doc, supernet_public_id)
        rule_changes: list[dict[str, Any]] = (
            apply_field_rules_or_refuse(request_user, doc, detached, subnet_type)
            if request_user is not None and subnet_type is not None else []
        )
        plans[doc[CmdbObjectKey.PUBLIC_ID]] = plan_object_edit(doc, detached, rule_changes)

    return plans


def build_detach_operation(
    subnet_public_id: int,
    supernet_public_id: int,
    new_version: str,
    edit_stamp: dict[str, Any],
    rule_fields: list[dict[str, Any]] | None = None,
) -> UpdateOne:
    """
    Builds the single-document write that detaches one SUBNET from the supernet

    **The filter re-asserts the current supernet reference**, on the document and in the array filter:
    a SUBNET that a concurrent writer reassigned to another supernet after ``load_assigned_subnets``
    read it no longer matches, and its new assignment is left intact. The same statement writes the
    version bump and the edit stamp, so a SUBNET is never detached without them

    When a Field Rule changed a field, the SUBNET's whole ``fields`` (``rule_fields`` - the detach included) is written
    instead of the one reference; the document filter still pins the current supernet

    Args:
        subnet_public_id (int): public_id of the SUBNET to detach
        supernet_public_id (int): public_id of the supernet the SUBNET must still reference
        new_version (str): The version the detach bumps the SUBNET to
        edit_stamp (dict[str, Any]): ``last_edit_time`` / ``editor_id`` (see ``build_edit_stamp``)
        rule_fields (list[dict[str, Any]] | None): The detached SUBNET's fields when a Field Rule changed one
            (``PlannedEdit.rule_fields``); None writes only the reference

    Returns:
        UpdateOne: The operation for ``ObjectsManager.bulk_write``
    """
    filter_query: dict[str, Any] = {
        CmdbObjectKey.PUBLIC_ID.value: subnet_public_id,
        CmdbObjectKey.FIELDS.value: {
            '$elemMatch': {
                CmdbObjectFieldKey.NAME.value: SubnetField.PARENT_SUPERNET.value,
                CmdbObjectFieldKey.VALUE.value: supernet_public_id,
            },
        },
    }
    if rule_fields is not None:
        return UpdateOne(filter_query, {'$set': {
            CmdbObjectKey.FIELDS.value: rule_fields,
            CmdbObjectKey.VERSION.value: new_version,
            **edit_stamp,
        }})

    # 'f' is the array-filter identifier the positional path below refers back to
    update: dict[str, Any] = {'$set': {
        f'{CmdbObjectKey.FIELDS.value}.$[f].{CmdbObjectFieldKey.VALUE.value}': None,
        CmdbObjectKey.VERSION.value: new_version,
        **edit_stamp,
    }}
    array_filters: list[dict[str, Any]] = [{
        f'f.{CmdbObjectFieldKey.NAME.value}': SubnetField.PARENT_SUPERNET.value,
        f'f.{CmdbObjectFieldKey.VALUE.value}': supernet_public_id,
    }]

    return UpdateOne(filter_query, update, array_filters=array_filters)


def clear_supernet_ref(
    objects_manager: ObjectsManager,
    plans: dict[int, PlannedEdit],
    supernet_public_id: int,
    request_user: CmdbUser | None = None,
) -> int:
    """
    Detaches every planned SUBNET from the supernet in one unordered bulk write

    One ``UpdateOne`` per SUBNET (see ``build_detach_operation``), sent together: one round trip for
    the whole batch, each document written atomically with its version and edit stamp. Like the
    ``update_many`` this replaces, the batch is not a transaction across documents

    Pre-condition: ``plans`` is non-empty - the orchestrator only gets here with at least one SUBNET

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        plans (dict[int, PlannedEdit]): The detaches to write (from ``plan_subnet_detaches``)
        supernet_public_id (int): public_id of the supernet the SUBNETs must currently reference
        request_user (CmdbUser | None): The CmdbUser credited as editor; None stamps only the time

    Raises:
        BaseManagerUpdateError: If the detach or a scope block could not be written
        BaseManagerGetError | BaseManagerIterationError: If the scope blocks of the subnets' objects could not be read

    Returns:
        int: How many SUBNETs were detached; fewer than planned when a concurrent writer moved some
    """
    edit_stamp: dict[str, Any] = build_edit_stamp(request_user)
    detached: int = objects_manager.bulk_write([
        build_detach_operation(public_id, supernet_public_id, plan.version, edit_stamp, plan.rule_fields)
        for public_id, plan in plans.items()
    ])
    # The objects in these subnets are no longer in the supernet
    ObjectScopeBlocks(objects_manager).refresh_naming(list(plans), (CmdbObjectScopeKey.NETWORKS,))

    return detached


def is_detached_by_this_write(after_doc: dict[str, Any], plan: PlannedEdit) -> bool:
    """
    Tells whether a SUBNET read back after the detach carries this detach

    Needed only when the write modified fewer SUBNETs than it planned, because a bulk write reports a
    count, not which documents. A SUBNET this write detached holds the planned version and a cleared
    dg-supernet-ref; one a concurrent writer moved in between still holds its old version

    Args:
        after_doc (dict[str, Any]): The SUBNET document read back after the write
        plan (PlannedEdit): The detach planned for it

    Returns:
        bool: True when the document carries the planned detach
    """
    if after_doc.get(CmdbObjectKey.VERSION) != plan.version:
        return False

    return all(
        entry.get(CmdbObjectFieldKey.VALUE) is None
        for entry in after_doc.get(CmdbObjectKey.FIELDS, []) or []
        if entry.get(CmdbObjectFieldKey.NAME) == SubnetField.PARENT_SUPERNET
    )


# -------------------------------------------------------------------------------------------------------------------- #
#                                                   ORCHESTRATOR                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
def unassign_subnets_from_supernet(
    objects_manager: ObjectsManager,
    types_manager: TypesManager,
    supernet_public_id: int,
    raw_subnet_ids: Any,
    request_user: CmdbUser | None = None,
    on_write: ObjectWriteCallback | None = None,
) -> dict[str, Any]:
    """
    Validates the request payload and detaches the named SUBNETs from the supernet

    Pipeline:
      1. Coerce ``raw_subnet_ids`` to a deduplicated list of ints (aborts 400 on bad shape) and
         refuse a list longer than ``IpamUnassignLimits.MAX_SUBNET_IDS``
      2. Confirm ``supernet_public_id`` resolves to a SUPERNET CmdbObject the caller may view (aborts 400/404)
      3. Confirm the caller may update SUBNETs at all (aborts 403); one check for the batch on the Type, the
         objects are judged in step 6
      4. Load the SUBNETs that are currently assigned to the supernet AND whose public_id
         is in the requested list AND that the caller may view
      5. If any requested id is not present in step 4's result, abort 400 with the offending
         ids - the call is validate-all-or-nothing, so no write happens
      6. Otherwise judge every detach as an edit of its SUBNET (aborts 403 when one is outside the caller's edit
         scope - ``verify_subnet_detaches_allowed``), plan every detach (version bump + diff, the Field Rules' values -
         an invalid one aborts 400) and write them in one bulk write
      7. Read the detached SUBNETs back in one query and hand each to ``on_write``, best-effort; a
         SUBNET the write skipped because it was moved concurrently is not handed over

    Children of a detached SUBNET are intentionally left attached: if a CIDR-child of one of
    the requested SUBNETs also references this supernet, it stays assigned. Such children
    simply surface as new top-level rows on the next overview load because their CIDR-parent
    has dropped out of the tree

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes
        supernet_public_id (int): public_id of the SUPERNET to detach from
        raw_subnet_ids (Any): The raw value read off the JSON body for the 'subnet_ids' key
        request_user (CmdbUser | None): The CmdbUser performing the detach, whose access rules
            decide whether the write is permitted and who is stamped as editor; None skips the access
            check and stamps only the time
        on_write (ObjectWriteCallback | None): Receives every detached SUBNET after the write - the
            route writes its change log and webhook from it. None skips the read-back

    Returns:
        dict[str, Any]: {'subnet_ids': [int, ...], 'unassigned_count': int} where subnet_ids
            echoes the deduplicated input order and unassigned_count is len(subnet_ids)
    """
    subnet_ids: list[int] = normalize_subnet_id_list(raw_subnet_ids)

    if len(subnet_ids) > IpamUnassignLimits.MAX_SUBNET_IDS:
        abort(
            400,
            f"Cannot unassign more than {IpamUnassignLimits.MAX_SUBNET_IDS} subnets in one request"
            f" (received {len(subnet_ids)})!",
        )

    assert_supernet_exists(objects_manager, types_manager, supernet_public_id, request_user)

    # Before the write, not per object: see verify_subnet_write_access
    verify_subnet_write_access(types_manager, request_user)

    assigned_objs: list[dict[str, Any]] = load_assigned_subnets(
        objects_manager, types_manager, supernet_public_id, subnet_ids, request_user,
    )

    missing: list[int] = diff_missing_ids(subnet_ids, assigned_objs)

    if missing:
        abort(
            400,
            f"Cannot unassign subnets {missing} - they are not SUBNETs assigned to supernet"
            f" {supernet_public_id}!",
        )

    # Each SUBNET is judged itself before the write - the Type check above answers only "some SUBNETs"
    verify_subnet_detaches_allowed(assigned_objs, supernet_public_id, request_user)

    plans: dict[int, PlannedEdit] = plan_subnet_detaches(
        assigned_objs, supernet_public_id, request_user, resolve_subnet_type(types_manager, request_user),
    )
    modified: int = clear_supernet_ref(objects_manager, plans, supernet_public_id, request_user)

    # A full count means every planned SUBNET was detached; a short one needs the check that tells
    # this write's detaches apart from the SUBNETs it skipped
    hand_over_object_writes(
        objects_manager, plans, on_write,
        is_written=None if modified == len(plans) else is_detached_by_this_write,
    )

    return {
        IpamUnassignKey.SUBNET_IDS: subnet_ids,
        IpamUnassignKey.UNASSIGNED_COUNT: len(subnet_ids),
    }
