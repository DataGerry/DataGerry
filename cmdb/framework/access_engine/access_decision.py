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
The access decision for one object: may a user perform an operation on it, judged on the states the operation needs,
and may the user write every field the write changes

View and delete judge the stored object, create the object as it would be stored, edit both - so nobody moves an
object out of their reach or into someone else's. A create or an edit must also be allowed to write each changed field:
a field without a class through a role granting the operation with ``write_regular_fields``, a classed field
through a role listing its class (an administrator writes both) and a ``system`` field never, by no user. With a
trace the decision also names the user's assignments granting the operation on the judged Types

A Type held only through **conditional assignments** allows the operation on a state its condition
matches - judged in memory (``scope_matcher``) on each judged state, so an edit may neither move an object out of the
user's scope nor into it from outside; the changed fields are judged against the assignments matching each judged
state - an edit writes a field only where the stored and the new state both allow it, so moving an object into a wider
scope does not unlock what the stored state forbids

An edit that only **fills an empty field with its declared default** does not write that field: a form fills the default
into a field an API or import write left empty and sends it back unchanged by the user (``_without_default_fills``)
"""
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from cmdb.models.access_model import SYSTEM_FIELD_CLASS, ScopeOperation
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine.edit_stamp_states import with_stored_edit_stamp
from cmdb.framework.access_engine.field_class_lookup import classes_of_fields, type_field_classes
from cmdb.framework.access_engine.field_default_lookup import type_field_defaults
from cmdb.framework.access_engine.engine_read_errors import as_manager_read_error
from cmdb.framework.access_engine.access_engine_constants import (
    FieldAccess,
    FIELD_WRITING_OPERATIONS,
    FIELDS_REFUSED_MESSAGE,
    OPERATION_REFUSED_MESSAGE,
    MISSING_STATE_MESSAGE,
    OPERATION_STATES,
    AccessDecisionStep,
    ObjectState,
)
from cmdb.framework.access_engine.access_grants import AccessGrants
from cmdb.framework.access_engine.access_grants_reads import load_grants
from cmdb.framework.access_engine.object_field_changes import changed_field_names, filled_values, same_value
from cmdb.framework.access_engine.scope_evaluation import ConditionalGrant, ScopeEvaluation, load_scope_evaluation
# -------------------------------------------------------------------------------------------------------------------- #


@dataclass(frozen=True)
class AccessDecision:
    """
    Whether one operation on one object is allowed, and what decided it

    Attributes:
        allowed (bool): True when the operation is allowed
        operation (ScopeOperation): The operation decided
        step (AccessDecisionStep): What decided: no restriction, the assignments, or a field that may not be written
        type_id (Any): The Type that decided - the denied one, else the Type the object is (to be) stored as
        refused_fields (tuple[str, ...]): The changed fields that may not be written, ascending
        assignment_ids (tuple[int, ...]): With a trace, the user's assignments granting the operation on the judged
            Types, ascending; empty without one
    """
    allowed: bool
    operation: ScopeOperation
    step: AccessDecisionStep
    type_id: Any
    refused_fields: tuple[str, ...] = ()
    assignment_ids: tuple[int, ...] = ()


def judged_states(operation: ScopeOperation, before: Mapping[str, Any] | None,
                  after: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    """
    The object states an operation is judged on, in OPERATION_STATES order

    Args:
        operation (ScopeOperation): The operation
        before (Mapping[str, Any] | None): The stored object
        after (Mapping[str, Any] | None): The object as it would be stored

    Raises:
        ValueError: When a state the operation is judged on is not given - a caller's mistake, never a refusal

    Returns:
        list[Mapping[str, Any]]: The states
    """
    given: dict[ObjectState, Mapping[str, Any] | None] = {ObjectState.BEFORE: before, ObjectState.AFTER: after}
    states: list[Mapping[str, Any]] = []

    for state in OPERATION_STATES[operation]:
        document: Mapping[str, Any] | None = given[state]

        if document is None:
            raise ValueError(MISSING_STATE_MESSAGE.format(operation=operation.value, state=state.value))

        states.append(document)

    return states


def unchanged_states(operation: ScopeOperation, document: Mapping[str, Any]
                     ) -> tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]:
    """
    The ``before`` and ``after`` an operation is judged on for one object kept as it is - the object in every state
    the operation reads (``OPERATION_STATES``): view and delete the stored object, create it as a new one, edit it
    unchanged

    Args:
        operation (ScopeOperation): The operation
        document (Mapping[str, Any]): The object

    Returns:
        tuple[Mapping[str, Any] | None, Mapping[str, Any] | None]: ``before`` and ``after``; None for a state the
            operation does not read
    """
    states: tuple[ObjectState, ...] = OPERATION_STATES[operation]

    return (document if ObjectState.BEFORE in states else None, document if ObjectState.AFTER in states else None)


def refused_fields(grants: AccessGrants, operation: ScopeOperation, type_id: Any, changed: list[str],
                   matching: tuple[ConditionalGrant, ...] = (),
                   field_classes: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """
    The changed fields the user may not write on a Type through roles granting the operation

    Args:
        grants (AccessGrants): The user's grants
        operation (ScopeOperation): The writing operation
        type_id (Any): The Type the object is to be stored as
        changed (list[str]): The changed field names, ascending
        matching (tuple[ConditionalGrant, ...]): The conditional assignments matching the state stored - their roles
            count too
        field_classes (Mapping[str, str] | None): The Type's classed fields (``field_class_lookup``). Defaults to None
            (no field carries a class)

    Returns:
        tuple[str, ...]: The refused names, ascending; empty when every one may be written
    """
    classes: Mapping[str, str] = field_classes or {}

    return tuple(name for name in changed
                 if not _may_write(grants, operation, type_id, classes.get(name), matching))


def _may_write(grants: AccessGrants, operation: ScopeOperation, type_id: Any, field_class: str | None,
               matching: tuple[ConditionalGrant, ...]) -> bool:
    """
    Whether the user may write one field of a class on a Type

    Args:
        grants (AccessGrants): The user's grants
        operation (ScopeOperation): The writing operation
        type_id (Any): The Type
        field_class (str | None): The field's class; None for a regular field
        matching (tuple[ConditionalGrant, ...]): The conditional assignments matching the state stored

    Returns:
        bool: False for a ``system`` field always; else a granting role must write it (an administrator writes it)
    """
    if field_class == SYSTEM_FIELD_CLASS:
        return False

    if field_class is None:
        return grants.writes_regular_fields(operation, type_id) or any(grant.entry.write_regular_fields
                                                                       for grant in matching)

    return grants.writes_class(operation, type_id, field_class) or any(field_class in grant.entry.field_classes
                                                                       for grant in matching)


def decide(grants: AccessGrants, operation: ScopeOperation, before: Mapping[str, Any] | None = None,
           after: Mapping[str, Any] | None = None, trace: bool = False,
           evaluation: ScopeEvaluation | None = None,
           field_classes: Mapping[str, str] | None = None,
           changed: list[str] | None = None) -> AccessDecision:
    """
    Decides one operation on one object from the user's grants

    Args:
        grants (AccessGrants): The user's grants
        operation (ScopeOperation): The operation
        before (Mapping[str, Any] | None): The stored object - needed by view, edit and delete
        after (Mapping[str, Any] | None): The object as it would be stored - needed by create and edit
        trace (bool): Whether the decision names the granting assignments. Defaults to False
        evaluation (ScopeEvaluation | None): The user's conditional assignments, compiled; None - none evaluated
            (a Type held only conditionally is then denied)
        field_classes (Mapping[str, str] | None): The classed fields of the Type the object is stored as. Defaults to
            None (no field carries a class)
        changed (list[str] | None): The field names the write changes, when the caller worked them out already;
            None works them out here (a create or an edit only)

    Raises:
        ValueError: When a state the operation is judged on is not given

    Returns:
        AccessDecision: The decision
    """
    states: list[Mapping[str, Any]] = _distinct_states(judged_states(operation, before, after))
    type_ids: list[Any] = [state.get(CmdbObjectKey.TYPE_ID.value) for state in states]
    assignment_ids: tuple[int, ...] = _granting_assignment_ids(grants, operation, type_ids) if trace else ()
    denied_type, matching = _judge_states(grants, evaluation, operation, states,
                                          operation in FIELD_WRITING_OPERATIONS or trace)

    if trace:
        assignment_ids = tuple(sorted({*assignment_ids, *(grant.entry.assignment_id
                                                          for state_matching in matching for grant in state_matching)}))

    if denied_type is not _ALLOWED:
        return AccessDecision(False, operation, AccessDecisionStep.SCOPE, denied_type, (), assignment_ids)

    stored_as: Any = type_ids[-1]

    if operation in FIELD_WRITING_OPERATIONS:
        refused: tuple[str, ...] = _refused_in_any_state(
            grants, operation, type_ids, matching,
            changed if changed is not None else _written_names(operation, before, after), field_classes)

        if refused:
            return AccessDecision(False, operation, AccessDecisionStep.FIELD_CLASS, stored_as, refused,
                                  assignment_ids)

    return AccessDecision(True, operation, AccessDecisionStep.ADMINISTRATOR if grants.administrator
                          else AccessDecisionStep.SCOPE, stored_as, (), assignment_ids)


def _written_names(operation: ScopeOperation, before: Mapping[str, Any] | None,
                   after: Mapping[str, Any] | None) -> list[str]:
    """
    The field names a create or an edit writes - an edit compared with the stored state, a create with nothing

    Args:
        operation (ScopeOperation): The operation (CREATE or EDIT)
        before (Mapping[str, Any] | None): The stored object
        after (Mapping[str, Any] | None): The object as it would be stored

    Returns:
        list[str]: The changed field names - none for an edit keeping the very object it judges
    """
    if operation is ScopeOperation.EDIT and before is after:
        return []

    return changed_field_names(before if operation is ScopeOperation.EDIT else None, after)


def _without_default_fills(user: CmdbUser, before: Mapping[str, Any] | None, after: Mapping[str, Any] | None,
                           changed: list[str]) -> list[str]:
    """
    An edit's changed fields without those it only fills with their declared default - each place that differs was
    empty in the stored state and holds the field's default now. Asked only for an edit refused for its fields; the
    Type's defaults are read only when a field is filled at all

    Args:
        user (CmdbUser): The user the request is made for (the Type is read for it)
        before (Mapping[str, Any] | None): The stored object
        after (Mapping[str, Any] | None): The object as it would be stored
        changed (list[str]): The changed field names

    Raises:
        TypesManagerGetError | BaseManagerGetError: When the Type's defaults could not be read

    Returns:
        list[str]: The changed field names the edit writes, ascending
    """
    filled: dict[str, list[Any]] = filled_values(before, after, changed)

    if not filled:
        return changed

    defaults: dict[str, Any] = type_field_defaults(user, (after or {}).get(CmdbObjectKey.TYPE_ID.value))

    return [name for name in changed if not (name in filled and name in defaults and all(
        same_value(defaults[name], value) for value in filled[name]))]


def _distinct_states(states: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """
    The judged states, a state given twice as the very same object judged once - an edit asked "as kept" (the render's
    allowed operations) judges one state, not the same one twice

    Args:
        states (list[Mapping[str, Any]]): The states, in OPERATION_STATES order

    Returns:
        list[Mapping[str, Any]]: The states, each object once, the stored-as state last
    """
    return [state for index, state in enumerate(states) if not any(state is later for later in states[index + 1:])]


# The operations judged on an object itself - create is judged on its Type
_OBJECT_JUDGED_OPERATIONS: tuple[ScopeOperation, ...] = (ScopeOperation.VIEW, ScopeOperation.EDIT,
                                                         ScopeOperation.DELETE)
# Marks "every judged state allowed" apart from any type_id a state may carry (None included)
_ALLOWED: object = object()


def _judge_states(grants: AccessGrants, evaluation: ScopeEvaluation | None, operation: ScopeOperation,
                  states: list[Mapping[str, Any]],
                  collect_matching: bool = False) -> tuple[Any, tuple[tuple[ConditionalGrant, ...], ...]]:
    """
    Judges each state: granted in full on its Type, or matched by a conditional assignment

    The assignments add up: a state granted in full may still be matched by conditional assignments, and their
    field-write rights count beside the full grant's. They are collected for every state, and only when asked
    (``collect_matching``) - a view or delete without a trace has no use for them

    Args:
        grants (AccessGrants): The user's grants
        evaluation (ScopeEvaluation | None): The conditional assignments, compiled; None - none evaluated
        operation (ScopeOperation): The operation
        states (list[Mapping[str, Any]]): The judged states, the stored-as state last
        collect_matching (bool): Whether a state granted in full collects its matching conditional assignments too.
            Defaults to False

    Returns:
        tuple[Any, tuple[tuple[ConditionalGrant, ...], ...]]: The Type of the first state refused (``_ALLOWED`` when
            none is), and the conditional assignments matching each state, in the order of the states
    """
    matching: list[tuple[ConditionalGrant, ...]] = []

    for state in states:
        type_id: Any = state.get(CmdbObjectKey.TYPE_ID.value)

        if grants.allows(operation, type_id):
            matching.append(_matching_beside_full_grant(grants, evaluation, operation, state)
                            if collect_matching else ())
            continue

        state_matching: tuple[ConditionalGrant, ...] = evaluation.matching(operation, state) \
            if evaluation is not None else ()

        if not state_matching:
            return type_id, ()

        matching.append(state_matching)

    return _ALLOWED, tuple(matching)


def _refused_in_any_state(grants: AccessGrants, operation: ScopeOperation, type_ids: list[Any],
                          matching: tuple[tuple[ConditionalGrant, ...], ...], names: list[str],
                          field_classes: Mapping[str, str] | None) -> tuple[str, ...]:
    """
    The changed fields some judged state does not let the user write - each state judged with its own matching
    assignments, so an edit cannot move an object into a wider scope to write what the stored state forbids

    Args:
        grants (AccessGrants): The user's grants
        operation (ScopeOperation): CREATE or EDIT
        type_ids (list[Any]): Each judged state's Type, in the order of the states
        matching (tuple[tuple[ConditionalGrant, ...], ...]): Each state's matching conditional assignments
        names (list[str]): The changed field names
        field_classes (Mapping[str, str] | None): The classed fields of the Type the object is stored as

    Returns:
        tuple[str, ...]: The refused names, in the order changed
    """
    refused: set[str] = {name for type_id, state_matching in zip(type_ids, matching)
                         for name in refused_fields(grants, operation, type_id, names, state_matching, field_classes)}

    return tuple(name for name in names if name in refused)


def _matching_beside_full_grant(grants: AccessGrants, evaluation: ScopeEvaluation | None, operation: ScopeOperation,
                                state: Mapping[str, Any]) -> tuple[ConditionalGrant, ...]:
    """
    The conditional assignments matching a state whose Type is also granted in full - evaluated only when one covers it

    Args:
        grants (AccessGrants): The user's grants
        evaluation (ScopeEvaluation | None): The conditional assignments, compiled; None - none evaluated
        operation (ScopeOperation): The operation
        state (Mapping[str, Any]): The state

    Raises:
        ScopeResolutionError: When the state's scope block could not be computed

    Returns:
        tuple[ConditionalGrant, ...]: The matching assignments; empty when none covers the Type
    """
    if evaluation is None or not grants.conditional_entries(operation, state.get(CmdbObjectKey.TYPE_ID.value)):
        return ()

    return evaluation.matching(operation, state)


def refusal_message(decision: AccessDecision) -> str | None:
    """
    What a refused decision says - the fields refused, or the operation refused on the Type

    Args:
        decision (AccessDecision): The decision

    Returns:
        str | None: The message; None for an allowed decision
    """
    if decision.allowed:
        return None

    if decision.step is AccessDecisionStep.FIELD_CLASS:
        return FIELDS_REFUSED_MESSAGE.format(names=', '.join(decision.refused_fields), type_id=decision.type_id)

    return OPERATION_REFUSED_MESSAGE.format(operation=decision.operation.value, type_id=decision.type_id)


@as_manager_read_error
def can(user: CmdbUser, operation: ScopeOperation, before: Mapping[str, Any] | None = None,
        after: Mapping[str, Any] | None = None, trace: bool = False,
        field_classes: Mapping[str, str] | None = None) -> AccessDecision:
    """
    Decides whether a user may perform an operation on one object - the grants read once per request

    Functional rights are not part of it: the route's right check decides those before

    Args:
        user (CmdbUser): The user the request is made for
        operation (ScopeOperation): The operation
        before (Mapping[str, Any] | None): The stored object - needed by view, edit and delete
        after (Mapping[str, Any] | None): The object as it would be stored - needed by create and edit; an edit's is
            judged with the stored last editor and last edit time (``with_stored_edit_stamp``)
        trace (bool): Whether the decision names the granting assignments. Defaults to False
        field_classes (Mapping[str, str] | None): The classed fields of the Type the object is stored as, when the
            caller holds that Type; None reads them (once per request, only for a write changing a field)

    Raises:
        ValueError: When a state the operation is judged on is not given
        BaseManagerGetError: When the grants or a conditional assignment's references could not be read

    Returns:
        AccessDecision: The decision
    """
    grants: AccessGrants = load_grants(user)
    evaluation: ScopeEvaluation | None = load_scope_evaluation(user, grants) \
        if grants.conditional_entries(operation) else None

    if operation is ScopeOperation.EDIT:
        # The edit stamp is the server's, not the editor's change - judged as stored
        after = with_stored_edit_stamp(before, after)

    # The changed fields are worked out once, here; the Type's classes are read only for a write that changes a field
    changed: list[str] = _written_names(operation, before, after) if operation in FIELD_WRITING_OPERATIONS else []
    classes: Mapping[str, str] = field_classes if field_classes is not None else type_field_classes(
        user, (after or {}).get(CmdbObjectKey.TYPE_ID.value)) if changed else {}
    decision: AccessDecision = decide(grants, operation, before, after, trace, evaluation, classes, changed)

    # Only an edit refused for its fields asks whether some of them were only filled with their default
    if operation is ScopeOperation.EDIT and decision.refused_fields:
        written: list[str] = _without_default_fills(user, before, after, changed)

        if written != changed:
            decision = decide(grants, operation, before, after, trace, evaluation, classes, written)

    return decision


@as_manager_read_error
def unwritable_fields(user: CmdbUser, state: Mapping[str, Any], field_names: list[str],
                      operation: ScopeOperation = ScopeOperation.EDIT,
                      field_classes: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """
    Which of an object's fields the user may not write in a create or an edit - the required rule and the form ask it

    The object's Type held only conditionally is judged by the assignments matching the state; an object the user may
    not write at all leaves every field unwritable

    Args:
        user (CmdbUser): The user the request is made for
        state (Mapping[str, Any]): The object (as stored, or as it would be stored)
        field_names (list[str]): The fields asked about
        operation (ScopeOperation): CREATE or EDIT. Defaults to EDIT
        field_classes (Mapping[str, str] | None): The Type's classed fields when the caller holds the Type; None reads
            them (``type_field_classes``)

    Raises:
        BaseManagerGetError: When the grants, the Type's classes or a conditional assignment could not be read - the
            engine's read failure carried

    Returns:
        tuple[str, ...]: The unwritable names, in the order asked
    """
    grants: AccessGrants = load_grants(user)
    type_id: Any = state.get(CmdbObjectKey.TYPE_ID.value)
    # Conditional assignments matching the state count beside a full grant - they add up, never deny
    evaluation: ScopeEvaluation | None = load_scope_evaluation(user, grants) \
        if grants.conditional_entries(operation, type_id) else None
    matching: tuple[ConditionalGrant, ...] = evaluation.matching(operation, state) if evaluation is not None else ()

    if not _writes_any(grants, operation, type_id, matching):
        return tuple(field_names)

    return refused_fields(grants, operation, type_id, field_names, matching,
                          type_field_classes(user, type_id) if field_classes is None else field_classes)


def _writes_any(grants: AccessGrants, operation: ScopeOperation, type_id: Any,
                matching: tuple[ConditionalGrant, ...]) -> bool:
    """
    Whether a write reaches the object at all - its Type held, or a conditional assignment matching it; otherwise
    every field is unwritable and no field needs judging

    Args:
        grants (AccessGrants): The user's grants
        operation (ScopeOperation): CREATE or EDIT
        type_id (Any): The object's Type
        matching (tuple[ConditionalGrant, ...]): The conditional assignments matching the object for the operation

    Returns:
        bool: True when some assignment grants the write on the object
    """
    return grants.allows(operation, type_id) or bool(matching)


def _granting_assignment_ids(grants: AccessGrants, operation: ScopeOperation, type_ids: list[Any]
                             ) -> tuple[int, ...]:
    """
    The user's assignments granting the operation on any of the judged Types

    Args:
        grants (AccessGrants): The user's grants
        operation (ScopeOperation): The operation
        type_ids (list[Any]): The judged Types

    Returns:
        tuple[int, ...]: Their public_ids, ascending, each once
    """
    return tuple(sorted({assignment_id for type_id in type_ids
                         for assignment_id in grants.granting_assignment_ids(operation, type_id)}))


@as_manager_read_error
def object_field_access(user: CmdbUser, document: Mapping[str, Any],
                        type_fields: list[dict[str, Any]]) -> dict[str, str]:
    """
    What the user may do with each field of one object in an edit - the render's ``field_access``

    Args:
        user (CmdbUser): The user the request is made for
        document (Mapping[str, Any]): The object
        type_fields (list[dict[str, Any]]): Its Type's field definitions - their classes are read from them

    Raises:
        BaseManagerGetError: When the grants, the Type's classes or a conditional assignment could not be read - the
            engine's read failure carried

    Returns:
        dict[str, str]: ``write`` / ``read`` / ``system`` per field
    """
    grants: AccessGrants = load_grants(user)
    matching: dict[ScopeOperation, tuple[ConditionalGrant, ...]] = _matching_per_operation(
        user, grants, document, (ScopeOperation.EDIT,))

    return _field_access(grants, document, type_fields, matching[ScopeOperation.EDIT])


@as_manager_read_error
def object_render_access(user: CmdbUser, document: Mapping[str, Any],
                         type_fields: list[dict[str, Any]]) -> tuple[list[str], dict[str, str]]:
    """
    The render's ``allowed_operations`` and ``field_access`` of one object at once - the grants read once, the
    object's scope block computed once and each operation's conditions evaluated once

    View, edit and delete are judged on the object (its scope conditions included; an edit as keeping the object as
    it is - no field changes, so the scope decides), create on its Type ("on some objects"). Answers what ``can`` and
    ``object_field_access`` answer one by one

    Args:
        user (CmdbUser): The user the request is made for
        document (Mapping[str, Any]): The object (``type_id`` and ``fields`` read)
        type_fields (list[dict[str, Any]]): Its Type's field definitions - their classes are read from them

    Raises:
        BaseManagerGetError: When the grants or a conditional assignment's references could not be read

    Returns:
        tuple[list[str], dict[str, str]]: ``view`` / ``create`` / ``edit`` / ``delete`` as allowed, in that order;
            ``write`` / ``read`` / ``system`` per field
    """
    grants: AccessGrants = load_grants(user)
    type_id: Any = document.get(CmdbObjectKey.TYPE_ID.value)
    matching: dict[ScopeOperation, tuple[ConditionalGrant, ...]] = _matching_per_operation(
        user, grants, document, _OBJECT_JUDGED_OPERATIONS)
    allowed: list[str] = [
        operation.value for operation in ScopeOperation
        if (grants.may(operation, type_id) if operation is ScopeOperation.CREATE
            else grants.allows(operation, type_id) or matching[operation])]

    return allowed, _field_access(grants, document, type_fields, matching[ScopeOperation.EDIT])


def _matching_per_operation(user: CmdbUser, grants: AccessGrants, document: Mapping[str, Any],
                            operations: tuple[ScopeOperation, ...]
                            ) -> dict[ScopeOperation, tuple[ConditionalGrant, ...]]:
    """
    Per operation, the conditional assignments matching one object - its block computed once for all of them

    Args:
        user (CmdbUser): The user the request is made for
        grants (AccessGrants): Their grants
        document (Mapping[str, Any]): The object
        operations (tuple[ScopeOperation, ...]): The operations judged on it

    Raises:
        ScopeResolutionError: When the object's scope block could not be computed

    Returns:
        dict[ScopeOperation, tuple[ConditionalGrant, ...]]: The matching assignments per operation - none for an
            operation no conditional assignment grants on the object's Type
    """
    type_id: Any = document.get(CmdbObjectKey.TYPE_ID.value)
    evaluated: list[ScopeOperation] = [operation for operation in operations
                                       if grants.conditional_entries(operation, type_id)]
    matching: dict[ScopeOperation, tuple[ConditionalGrant, ...]] = {operation: () for operation in operations}

    if not evaluated:
        return matching

    evaluation: ScopeEvaluation = load_scope_evaluation(user, grants)

    granting: list[ConditionalGrant] = [grant for operation in evaluated
                                        for grant in evaluation.granting_on_state(operation, document)]

    if not granting:
        return matching

    prepared: dict[str, Any] = evaluation.with_block(document, granting)
    matching.update({operation: evaluation.matching_prepared(operation, prepared) for operation in evaluated})

    return matching


def _field_access(grants: AccessGrants, document: Mapping[str, Any], type_fields: list[dict[str, Any]],
                  matching: tuple[ConditionalGrant, ...]) -> dict[str, str]:
    """
    ``write`` / ``read`` / ``system`` per field of one object in an edit, from the edit's matching assignments

    Args:
        grants (AccessGrants): The user's grants
        document (Mapping[str, Any]): The object
        type_fields (list[dict[str, Any]]): Its Type's field definitions
        matching (tuple[ConditionalGrant, ...]): The conditional assignments matching it for an edit

    Returns:
        dict[str, str]: The access per field
    """
    classes: dict[str, str] = classes_of_fields(type_fields)
    field_names: list[str] = [field[FieldKey.NAME.value] for field in type_fields
                              if isinstance(field, dict) and isinstance(field.get(FieldKey.NAME.value), str)]
    type_id: Any = document.get(CmdbObjectKey.TYPE_ID.value)
    unwritable: set[str] = set(field_names) if not _writes_any(grants, ScopeOperation.EDIT, type_id, matching) \
        else set(refused_fields(grants, ScopeOperation.EDIT, type_id, field_names, matching, classes))

    return {name: FieldAccess.SYSTEM.value if classes.get(name) == SYSTEM_FIELD_CLASS
            else FieldAccess.READ.value if name in unwritable else FieldAccess.WRITE.value
            for name in field_names}
