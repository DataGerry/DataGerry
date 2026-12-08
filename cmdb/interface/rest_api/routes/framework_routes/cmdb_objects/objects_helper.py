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
Helper functions behind the CmdbObject routes

Everything the object routes do beyond request parsing lives here, grouped by the write path it
serves. The routes stay thin: they validate the request, resolve managers and delegate.

* **Create / update** - ``apply_object_insert`` and ``apply_object_update`` are the two pipelines; both
  resolve the type, enforce the licence and the per-feature write invariants, persist, then run the
  side effects. DataGerry has no partial-update semantics on this path: the complete object is always
  sent, so the payload is authoritative. The update is two halves, ``write_object_update`` (up to and including
  the write) and ``finish_object_update`` (the consequences and events); the bulk PUT runs the first for every
  target before the second for any (``objects_bulk_update_helper``)
* **Partial update (PATCH)** - the one route that does take a subset. ``validate_object_patch_payload``
  guards the body, the ``*_patch_multi_data_rows`` helpers apply the row operations, and
  ``build_patched_object_data`` merges the result into a full payload that is then handed to the
  SHARED ``apply_object_update`` pipeline, so a patch gets identical invariants, versioning and events
* **Delete** - ``guard_object[s]_delete`` refuses what may not be deleted (IPAM licence + invariants,
  and a Cable CI a Port connection still uses) and is shared by the single AND the bulk route so a new
  rule lands on both; ``delete_one_cascade`` runs the consequences (locations, object groups, relations,
  ports, racks, webhooks, log, cloud config-item sync)
* **Side effects** - ``handle_notify_webhooks``, ``handle_create_object_log`` and
  ``emit_object_*_events`` are **best-effort**: each catches and logs its own failures so a webhook or
  logging problem never rolls back a stored object. The trade-off is that a successful write can leave
  no audit entry, with nothing surfaced to the caller; a lost change-log entry is logged under the
  ``OBJECT_LOG_LOST`` marker so an operator can alert on it
* **Listing search** - in ``objects_list_search`` (``build_object_list_search_stages``), the ``?search=`` of the
  object list and the object reference listing
* **Re-alignment** - in ``objects_alignment_helper`` (``align_objects_to_type`` and its HTTP wrappers), which
  repairs stored objects after their CmdbType changed

Field values are always stored as complete ``{name, value, type}`` triples;
``validate_and_fill_object_fields`` is what guarantees that, backfilling the ``type`` from the type
schema on every write path, so a caller (including PATCH) never has to supply it
"""
import copy
import json
from datetime import datetime, timezone
from logging import Logger, getLogger
from typing import Any

from bson import json_util
from flask import abort, current_app

from cmdb.database.json_codec import default, object_hook
from cmdb.framework.rendering.cmdb_multi_render import CmdbMultiRender
from cmdb.framework.write_ledger import WriteLedger
from cmdb.framework.rendering.render_list import RenderList
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager.objects_config_item_helper import config_item_criteria
from cmdb.manager import (
    LocationsManager,
    ObjectsManager,
    SectionTemplatesManager,
    TypesManager,
)

from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from cmdb.models.type_model.cmdb_type import CmdbType
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.models.user_model.cmdb_user import CmdbUser
from cmdb.models.object_model.cmdb_object import CmdbObject
from cmdb.models.object_model import (
    CmdbObjectKey,
    CmdbObjectFieldKey,
    CmdbObjectMdsKey,
    CmdbObjectMdsRowKey,
)
from cmdb.models.log_model.log_action_enum import LogAction
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_field_warnings import (
    record_field_warnings,
    required_exemptions,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_access_helper import (
    abort_unless_write_allowed,
    apply_object_field_rules,
)
from cmdb.framework.access_engine import classes_of_fields, unwritable_fields
from cmdb.framework.access_engine.field_class_lookup import system_field_names
from cmdb.models.webhook_model.webhook_event_type_enum import WebhookEventType
from cmdb.framework.section_templates import (
    PREDEFINED_SELECT_OPTION_REJECTED,
    resolve_predefined_select_fields,
)
from cmdb.framework.ipam.enforcement import (
    object_write_requires_ipam_license,
)
from cmdb.framework.object_invariants import enforce_object_write_invariants
from cmdb.framework.ipam.reference_disclosure import hidden_types_of
from cmdb.framework.object_edit import compute_object_version
from cmdb.framework.object_required_fields import (
    build_missing_required_errors,
    collect_missing_required_values,
    collect_required_field_names,
    mds_section_field_names,
    split_required_field_names,
)
from cmdb.framework.object_field_value_rules import build_field_value_rules, collect_object_value_errors
from cmdb.framework.object_field_defaults import fill_object_defaults
from cmdb.framework.object_stored_values import store_entry_value
from cmdb.framework.object_section_structure import declared_sections_of, guard_object_structure
from cmdb.interface.rest_api.routes.port_routes.port_object_hooks import (
    handle_object_deleted as handle_port_object_deleted,
    insert_object_with_cloned_ports,
    plan_object_port_clone,
)
from cmdb.interface.rest_api.routes.rack_routes.rack_location_target import RackLocationTarget
from cmdb.interface.rest_api.routes.rack_routes.rack_object_hooks import (
    guard_rack_location_change,
    reconcile_object_rack_membership,
    handle_object_deleted as handle_rack_object_deleted,
    handle_rack_object_updated,
)
from cmdb.interface.rest_api.routes.cmdb_license.license_guard import abort_if_feature_locked
from cmdb.interface.rest_api.routes.routes_helper import pin_public_id
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_person_selector_helper import (
    restore_hidden_person_ids,
    validate_person_selector_values,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_activation_helper import (
    guard_active_state_change,
    log_active_state_change,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper import (
    emit_object_update_events,
    handle_create_object_log,
    handle_delete_from_object_groups,
    handle_delete_invalid_object_relations,
    handle_delete_object_attachments,
    handle_notify_webhooks,
)
from cmdb.framework.config_item_sync import handle_sync_config_item_count
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_delete_cleanup import (
    run_delete_cleanup_step,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import (
    LOCATION_SCOPE_CACHE_KEY,
    DeleteCleanupStep,
    ObjectViewMode,
    ObjectPatchKey,
    REQUIRED_FIELD_ERROR_SEPARATOR,
    FIELD_VALUE_ERROR_SEPARATOR,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_read_scope import (
    LocationReadScope,
    read_location_scope,
)
from cmdb.framework.rendering.render_lookups import RenderLookups
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_update_read import (
    UpdateTarget,
    read_update_target,
    stored_after_update,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_helper import (
    extract_object_location_parent, placement_unchanged, validate_object_location_change, sync_object_location,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_write_context import (
    LocationChange,
    ObjectPayloadBuilder,
    ObjectWriteContext,
    WrittenObjectUpdate,
)
from cmdb.security.license.license_constants import LicenseFeature

# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #


def guard_object_write_license(
    types_manager: TypesManager,
    request_user: CmdbUser,
    candidate_object: dict[str, Any],
    previous_object: dict[str, Any] | None = None,
    object_type: CmdbType | None = None,
) -> None:
    """
    Blocks creating/editing an IPAM-gated object when the IPAM feature is not licensed

    A no-op unless the write touches IPAM-licensed surface (a special-type object, or an interface
    row that adds/changes a subnet link). For a gated write it aborts with HTTP 403 on-premise when
    IPAM is unlicensed; it is a no-op in cloud/local mode and when IPAM is licensed

    Args:
        types_manager (TypesManager): db interface for CmdbTypes
        request_user (CmdbUser): The user performing the object write
        candidate_object (dict[str, Any]): The about-to-be-saved CmdbObject document
        previous_object (dict[str, Any] | None): The pre-edit document on update; None on insert
        object_type (CmdbType | None): The candidate's type when the caller holds it already - then it is not read
    """
    if object_write_requires_ipam_license(types_manager, candidate_object, previous_object, object_type):
        abort_if_feature_locked(LicenseFeature.IPAM, request_user)


def build_field_value_map(fields: Any) -> dict[str, Any]:
    """
    Reshapes a stored ``fields`` list into a name-keyed value map

    The read-optimised half of ``ObjectViewMode.VALUES``: a consumer asking "what is 'hostname' worth"
    does a dict lookup instead of scanning the array. Only the value survives - each entry's ``type``
    is dropped, which is what makes the result unusable for a write (a stored entry must always be a
    complete {name, value, type} triple).

    Shared with the MDS reshaping, because an MDS row's ``data`` list stores the very same entry shape
    as the top-level ``fields`` list.

    Anything that is not a usable entry is skipped rather than raising: this runs on the read path, so
    a single malformed row must not cost the caller the whole response. A name that repeats resolves to
    the LAST entry, which cannot happen on a well-formed object (a field name is unique within its
    CmdbType) and is only reachable on corrupted data

    **A key is the field name verbatim** - nothing is escaped. A name may contain a dot or a non-ASCII letter (the
    type builder derives names from labels, ``ip.address`` is an ordinary one), so a consumer must not split a key
    on dots. A new name may not be blank, padded or bracketed (``type_identifier_rules``), so those keys only appear
    on a type stored before that rule

    Args:
        fields (Any): The stored ``fields`` list, or an MDS row's ``data`` list

    Returns:
        dict[str, Any]: Field name mapped to its stored value, empty when there is nothing usable
    """
    value_map: dict[str, Any] = {}

    if not isinstance(fields, list):
        return value_map

    for field in fields:
        if not isinstance(field, dict):
            continue

        name: Any = field.get(CmdbObjectFieldKey.NAME.value)

        # A non-string name cannot be a JSON key; an empty one is kept deliberately, so the map stays a
        # faithful picture of what is stored rather than silently losing a field
        if not isinstance(name, str):
            continue

        value_map[name] = field.get(CmdbObjectFieldKey.VALUE.value)

    return value_map


def build_mds_value_map(multi_data_sections: Any) -> dict[str, list[dict[str, Any]]]:
    """
    Reshapes a stored ``multi_data_sections`` list into a section-keyed map of row value maps

    Each section becomes one key - its ``section_id``, which is the section's name - holding its rows
    in stored order, and each row becomes a name-keyed value map built by ``build_field_value_map``.

    Two things are deliberately dropped, and both are why the result is read-only: the section's
    ``highest_id`` (the row-id counter) and every row's ``multi_data_id``. A row's identity IS its
    multi_data_id and never its position in the list, so the array index of a row in this map must not
    be mistaken for one.

    A section with no rows is kept as an empty list rather than omitted, so a consumer can tell "this
    section exists and is empty" from "this object has no such section"

    Args:
        multi_data_sections (Any): The stored ``multi_data_sections`` list

    Returns:
        dict[str, list[dict[str, Any]]]: Section name mapped to its rows as name-keyed value maps
    """
    value_map: dict[str, list[dict[str, Any]]] = {}

    if not isinstance(multi_data_sections, list):
        return value_map

    for section in multi_data_sections:
        if not isinstance(section, dict):
            continue

        section_id: Any = section.get(CmdbObjectMdsKey.SECTION_ID.value)

        if not isinstance(section_id, str):
            continue

        rows: Any = section.get(CmdbObjectMdsKey.VALUES.value)
        rows = rows if isinstance(rows, list) else []

        value_map[section_id] = [
            build_field_value_map(row.get(CmdbObjectMdsRowKey.DATA.value))
            for row in rows if isinstance(row, dict)
        ]

    return value_map


def build_object_value_view(object_data: dict[str, Any]) -> dict[str, Any]:
    """
    Serialises one stored CmdbObject document for ``ObjectViewMode.VALUES``

    Only ``fields`` and ``multi_data_sections`` change shape - both become name-keyed maps. Every other
    top-level key (``public_id``, ``type_id``, ``active``, the audit fields, ...) is passed through
    exactly as the native view returns it, so the two views differ in those two keys and nowhere else.

    The copy is SHALLOW on purpose: the two reshaped keys are replaced with freshly built objects, so
    nothing the caller receives aliases the stored document's field arrays, and the untouched values
    are shared rather than duplicated - this runs once per object on a list page, where a deep copy of
    every document would be the most expensive thing on the path

    Args:
        object_data (dict[str, Any]): The stored CmdbObject document

    Returns:
        dict[str, Any]: The document with its two field-carrying keys reshaped into name-keyed maps
    """
    value_view: dict[str, Any] = dict(object_data)

    value_view[CmdbObjectKey.FIELDS.value] = build_field_value_map(
        object_data.get(CmdbObjectKey.FIELDS.value),
    )
    value_view[CmdbObjectKey.MULTI_DATA_SECTIONS.value] = build_mds_value_map(
        object_data.get(CmdbObjectKey.MULTI_DATA_SECTIONS.value),
    )

    return value_view


def render_or_native(
        view: str,
        results: list[CmdbObject],
        request_user: CmdbUser,
    ) -> list[dict[str, Any]]:
    """
    Serialises a list of CmdbObjects according to the requested ``view`` mode

    Shared by the object list and the object reference routes so both apply the same
    native / values / render dispatch and the same 400 on an unknown view

    Args:
        view (str): The requested view mode (see ObjectViewMode); 'native' returns the stored
            documents, 'render' returns their rendered representation, 'values' returns the
            stored documents with their fields and multi_data_sections as name-keyed maps
        results (list[CmdbObject]): The CmdbObjects to serialise
        request_user (CmdbUser): The CmdbUser making the request (used by the renderer)

    Returns:
        list[dict[str, Any]]: One serialised entry per CmdbObject

    Raises:
        HTTPException: Aborts with 400 when ``view`` is not a known ObjectViewMode value
    """
    if view == ObjectViewMode.NATIVE:
        return [object_.__dict__ for object_ in results]

    if view == ObjectViewMode.VALUES:
        # Built from the native document, never from a render: the renderer's field entries are
        # whole type-field definitions, and this view wants the values alone
        return [build_object_value_view(object_.__dict__) for object_ in results]

    if view == ObjectViewMode.RENDER:
        return RenderList(results, request_user, True).render_result_list(raw=True)

    abort(400, "Invalid or unprovided 'view' parameter!")


def render_mds_reference(referenced_object: CmdbObject, request_user: CmdbUser) -> dict[str, Any]:
    """
    Builds the reference block another object's multi-data-section row shows for an object

    Rendered without reference expansion: the block is built from the object's own values and type,
    so loading what the object itself references would only cost queries

    Args:
        referenced_object (CmdbObject): The object the row references, already read under the caller's access rules
        request_user (CmdbUser): The CmdbUser the reference is built for

    Returns:
        dict[str, Any]: The serialised TypeReference of the object
    """
    return CmdbMultiRender([referenced_object], request_user).get_mds_reference(referenced_object.public_id)


def delete_one_cascade(
        request_user: CmdbUser,
        deleted_object: CmdbObject,
        objects_manager: ObjectsManager,
        log_action: LogAction,
        object_type: CmdbType | None = None,
    ) -> None:
    """
    Runs the follow-up cleanup after a single CmdbObject was deleted

    Removes the object from static object groups, deletes its now-invalid CmdbObjectRelations, detaches it from
    its media files (they stay in the library), removes its Rack state and its ports, emits a delete webhook event,
    writes a deletion log and (in cloud mode) syncs the ConfigItem count.

    **The object is gone by now, so every step is best-effort.** Groups, relations, attachments, Rack and ports run
    through `run_delete_cleanup_step` (a failure is logged under `DELETE_CLEANUP_INCOMPLETE_MARKER` and the next step
    still runs); the webhook and the log catch their own failures. A programming error is not caught. The cloud count
    can still fail the request

    Args:
        request_user (CmdbUser): The CmdbUser that performed the deletion
        deleted_object (CmdbObject): The CmdbObject that was deleted
        objects_manager (ObjectsManager): Manager used to recount objects in cloud mode
        log_action (LogAction): The log action to record for the deletion
        object_type (CmdbType | None): The deleted object's type when the caller resolved it - then the Rack
            clean-up and the deletion log's render read it no more
    """
    object_ids: list[int] = [deleted_object.get_public_id()]
    deleted_document: dict[str, Any] = CmdbObject.to_json(deleted_object)

    # Remove the object from all static object groups
    run_delete_cleanup_step(DeleteCleanupStep.OBJECT_GROUPS, object_ids,
                            lambda: handle_delete_from_object_groups(request_user, object_ids))

    # Remove invalid CmdbObjectRelations since the object no longer exists
    run_delete_cleanup_step(DeleteCleanupStep.RELATIONS, object_ids,
                            lambda: handle_delete_invalid_object_relations(request_user, object_ids))

    # Take the object's id out of its attachments; the files stay in the media library
    run_delete_cleanup_step(DeleteCleanupStep.ATTACHMENTS, object_ids,
                            lambda: handle_delete_object_attachments(request_user, object_ids))

    # Remove the Rack state the object leaves behind: a deleted Rack takes its whole layout and its
    # members' place in the tree with it, a deleted member loses just its own membership
    run_delete_cleanup_step(DeleteCleanupStep.RACK, object_ids, lambda: handle_rack_object_deleted(
        request_user, deleted_document, objects_manager, ManagerProvider.get_manager(ManagerType.TYPES, request_user),
        object_type=object_type,
    ))

    # A port is stored outside its owner's document, so nothing else removes it
    run_delete_cleanup_step(DeleteCleanupStep.PORTS, object_ids,
                            lambda: handle_port_object_deleted(request_user, deleted_document))

    # Send deletion event to all active webhooks
    handle_notify_webhooks(request_user, deleted_object, WebhookEventType.DELETE)

    # Create ObjectLog of the deletion - its render starts from the type the delete already read
    handle_create_object_log(
        request_user, deleted_object, log_action,
        RenderLookups(types={object_type.public_id: object_type}) if object_type is not None else None,
    )

    # The ConfigItem count, on a hosted cloud only - best-effort, so the delete already done is never answered as failed
    handle_sync_config_item_count(request_user)


def collect_unknown_select_values(
        object_fields: list[dict[str, Any]] | None,
        multi_data_sections: list[dict[str, Any]] | None,
        type_select_fields: dict[str, dict[str, Any]],
    ) -> dict[str, set[Any]]:
    """
    Collects the select values an object carries that its type does not list as an option yet

    Walks the object's regular fields and its multi-data-section rows, keeping only entries that are
    select fields of the type; an empty value and a value the type already offers are both ignored

    Args:
        object_fields (list[dict[str, Any]] | None): The object's flat ``fields`` list
        multi_data_sections (list[dict[str, Any]] | None): The object's ``multi_data_sections`` list
        type_select_fields (dict[str, dict[str, Any]]): {field name: field definition} of the type's
            select fields (see ``CmdbType.get_fields_with_type``)

    Returns:
        dict[str, set[Any]]: {select field name: values the type does not know}, empty when there are none
    """
    unknown_values: dict[str, set[Any]] = {}

    def process_field(field: dict[str, Any]) -> None:
        """Records a not-yet-known value of a single select field"""
        if field.get(FieldKey.TYPE) != FieldType.SELECT:
            return

        value = field.get(FieldKey.VALUE)

        if value in (None, "", [], {}):
            return

        field_name = field.get(FieldKey.NAME)

        if field_name not in type_select_fields:
            return

        options = type_select_fields[field_name].get(FieldKey.OPTIONS, [])
        existing_names = {option[FieldKey.NAME] for option in options}

        if value not in existing_names:
            unknown_values.setdefault(field_name, set()).add(value)

    for field in object_fields or []:
        process_field(field)

    for section in multi_data_sections or []:
        for row in section.get(CmdbObjectMdsKey.VALUES.value, []):
            for field in row.get(CmdbObjectMdsRowKey.DATA.value, []):
                process_field(field)

    return unknown_values


def guard_predefined_select_options(
        request_user: CmdbUser,
        object_fields: list[dict[str, Any]] | None,
        multi_data_sections: list[dict[str, Any]] | None,
        object_type: CmdbType,
    ) -> None:
    """
    Refuses an object write whose select value would extend a predefined section template's field

    An unknown select value normally becomes a new option on the type (see
    ``sync_select_field_options``), but a select field owned by a predefined CmdbSectionTemplate is
    immutable - the template cannot be edited through the API and any local edit of the type's copy is
    reverted the next time the template propagates. Such a value is therefore rejected before the
    object is written. A no-op for a type that uses no predefined template

    The section templates are only read when the object actually carries a value the type does not
    offer yet, so the ordinary write - every value picked from an existing option - pays no query

    Args:
        request_user (CmdbUser): The CmdbUser making the request
        object_fields (list[dict[str, Any]] | None): The about-to-be-saved object's ``fields`` list
        multi_data_sections (list[dict[str, Any]] | None): The object's ``multi_data_sections`` list
        object_type (CmdbType): The CmdbType the object belongs to

    Raises:
        HTTPException: 400 when a value would have to be added to a predefined template's select field
    """
    unknown_values: dict[str, set[Any]] = collect_unknown_select_values(
        object_fields,
        multi_data_sections,
        object_type.get_fields_with_type(FieldType.SELECT),
    )

    if not unknown_values:
        return

    section_templates_manager: SectionTemplatesManager = ManagerProvider.get_manager(
        ManagerType.SECTION_TEMPLATES,
        request_user,
    )

    protected_select_fields: dict[str, str] = resolve_predefined_select_fields(
        object_type,
        section_templates_manager,
    )

    if not protected_select_fields:
        return

    rejections: list[str] = [
        f"Field '{field_name}': "
        f"{PREDEFINED_SELECT_OPTION_REJECTED.format(value=value, template=protected_select_fields[field_name])}"
        for field_name, values in unknown_values.items()
        if field_name in protected_select_fields
        for value in sorted(values, key=str)
    ]

    if rejections:
        abort(400, " ".join(rejections))


def sync_select_field_options(
        request_user: CmdbUser,
        target_object: CmdbObject,
        object_type: CmdbType
    ) -> None:
    """
    Adds any new free-text select values entered on an object back into its CmdbType

    Walks the object's select fields (both the regular fields and the multi-data-section rows),
    collects values not yet present in the type's select options and appends them to the type so
    the option becomes selectable for every object of that type. The type is only persisted when
    at least one new option was added

    A select field owned by a predefined CmdbSectionTemplate is never extended - its definition is
    immutable. Such a value is rejected before the write by ``guard_predefined_select_options``; the
    filter here keeps the type safe even for a caller that skipped that guard

    Args:
        request_user (CmdbUser): The CmdbUser making the request
        target_object (CmdbObject): The CmdbObject whose select values are inspected
        object_type (CmdbType): The CmdbType to extend with newly seen select options
    """
    types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)

    new_options: dict[str, set[Any]] = collect_unknown_select_values(
        target_object.fields,
        target_object.multi_data_sections,
        object_type.get_fields_with_type(FieldType.SELECT),
    )

    if not new_options:
        return

    section_templates_manager: SectionTemplatesManager = ManagerProvider.get_manager(
        ManagerType.SECTION_TEMPLATES,
        request_user,
    )
    protected_select_fields: dict[str, str] = resolve_predefined_select_fields(
        object_type,
        section_templates_manager,
    )

    # apply updates to type
    updated = False

    for field in object_type.fields:
        fname = field[FieldKey.NAME]

        if fname not in new_options or fname in protected_select_fields:
            continue

        field.setdefault(FieldKey.OPTIONS.value, [])

        for value in new_options[fname]:
            field[FieldKey.OPTIONS].append({
                FieldKey.NAME.value: value,
                FieldKey.LABEL.value: value,
            })

            updated = True

    if updated:
        types_manager.update_type(object_type.public_id, object_type)


def build_count_criteria(only_active: bool, criteria: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    The filter of an object count: the given criteria, narrowed to active objects when the caller asked for them

    Args:
        only_active (bool): Whether only active CmdbObjects count (the active-only cookie)
        criteria (dict[str, Any] | None): Further conditions, e.g. the type. Defaults to none

    Returns:
        dict[str, Any]: A new dict - the criteria, plus ``active: true`` when ``only_active``
    """
    count_criteria: dict[str, Any] = dict(criteria or {})

    if only_active:
        count_criteria[CmdbObjectKey.ACTIVE.value] = True

    return count_criteria


def is_special_type_changed(st_old: str | None, st_new: str | None) -> bool:
    """
    Reports whether an object's special_type would actually change between two values

    A real special_type is a non-empty string (SUPERNET / SUBNET / VLAN); every falsy value -
    ``""``, ``None`` or an omitted key - means "no special type". Those are normalised to ``None``
    before comparing, so a caller that omits ``special_type`` (``None``) is not falsely reported as
    changing a stored empty-string ``special_type`` (the update was otherwise rejected with a 400)

    Args:
        st_old (str | None): The object's current special_type
        st_new (str | None): The special_type supplied in the update payload

    Returns:
        bool: True only when the two values differ once falsy values are treated as equivalent
    """
    return (st_old or None) != (st_new or None)




def validate_and_fill_object_fields(
        objects_manager: ObjectsManager,
        object_data: dict[str, Any],
        object_type: CmdbType | None = None) -> None:
    """
    Validates an object's fields against its CmdbType and stamps each entry with its field's declared type

    Ensures every field carried by the object (in 'fields' and in every multi-data-section row)
    is declared by the object's type. **An entry's 'type' is the server's**: it is set from the type
    schema on every write, whatever the payload sent or left out - so a client cannot store a type the
    field does not have, and an entry a type change left behind is corrected by the next save (its value stored)

    Args:
        objects_manager (ObjectsManager): Manager used to resolve the CmdbType schema
        object_data (dict[str, Any]): The object payload to validate and complete in place
        object_type (CmdbType | None): The object's type when the caller holds it already - then it is not read

    Raises:
        HTTPException: 400 when type_id is missing, the type cannot be found, a field has no name,
            or a field is not declared by the type
    """
    type_id: int | None = object_data.get(CmdbObjectKey.TYPE_ID.value)
    if not type_id:
        abort(400, "Missing type_id in object data!")

    if object_type is not None and object_type.public_id == type_id:
        type_fields: list[dict[str, Any]] = object_type.get_fields()
    else:
        type_schema: dict[str, Any] | None = objects_manager.get_object_type(type_id, as_dict=True)

        if not type_schema:
            abort(400, f"Type with ID {type_id} of the Object was not found!")

        type_fields = type_schema[TypeSchemaKey.FIELDS.value]

    type_field_map = {field[FieldKey.NAME.value]: field[FieldKey.TYPE.value] for field in type_fields}

    def validate_field_list(fields: list[dict[str, Any]]) -> None:
        """Validates every field in a list against the type and stamps each with its declared type"""
        for field in fields:
            field_name: str | None = field.get(FieldKey.NAME)

            if not field_name:
                abort(400, "One of the fields is missing a 'name' property!")

            if field_name not in type_field_map:
                abort(400, f"Field '{field_name}' is not defined in type {type_id}!")

            field[FieldKey.TYPE.value] = type_field_map[field_name]
            store_entry_value(field)

    # Validate normal object fields
    validate_field_list(object_data.get(CmdbObjectKey.FIELDS.value, []))

    # Validate multi-data sections
    for section in object_data.get(CmdbObjectKey.MULTI_DATA_SECTIONS.value, []):
        for value in section.get(CmdbObjectMdsKey.VALUES.value, []):
            validate_field_list(value.get(CmdbObjectMdsRowKey.DATA.value, []))


def validate_required_object_fields(object_data: dict[str, Any], object_type: CmdbType,
                                   request_user: CmdbUser | None = None,
                                   operation: ScopeOperation = ScopeOperation.EDIT) -> None:
    """
    Rejects an object write that leaves a field its CmdbType marks 'required' without a value

    The same rule the object form applies in the frontend and the object importer applies to an
    uploaded row (see cmdb.framework.object_required_fields), enforced here for every write that
    reaches the REST routes: a required field must be carried by the payload with a value that is
    neither None nor the empty string. DataGerry always sends the complete object, so a required
    field the payload does not carry at all is missing too.

    A required field of a multi-data section is checked in every row the object carries for that
    section; a section without rows requires nothing. A ``system`` field is required of no user, and a classed field
    only of a writer who may write its class - the others save without it and the answer warns

    Args:
        object_data (dict[str, Any]): The about-to-be-saved CmdbObject document
        object_type (CmdbType): The CmdbType of the object
        request_user (CmdbUser | None): The writer; None judges no class. Defaults to None
        operation (ScopeOperation): CREATE or EDIT. Defaults to EDIT

    Raises:
        HTTPException: 400 when a required field of the type holds no value
    """
    required: set[str] = collect_required_field_names(object_type.get_fields())
    exempt, warned = required_exemptions(request_user, object_data, object_type, required, operation)
    required_top_level, required_by_section = split_required_field_names(
        required - exempt, mds_section_field_names(object_type),
    )

    if warned:
        top_level, by_section = collect_missing_required_values(object_data, *split_required_field_names(
            set(warned), mds_section_field_names(object_type)))
        record_field_warnings(top_level.union(*by_section.values()), warned)

    if not required_top_level and not required_by_section:
        return

    errors: list[str] = build_missing_required_errors(
        *collect_missing_required_values(object_data, required_top_level, required_by_section)
    )

    if errors:
        abort(400, REQUIRED_FIELD_ERROR_SEPARATOR.join(errors))


def validate_object_field_values(
        object_data: dict[str, Any],
        object_type: CmdbType,
        previous_object: dict[str, Any] | None = None) -> None:
    """
    Rejects an object write storing a value its field does not allow

    The shared value rules (see cmdb.framework.object_field_value_rules): a text or textarea value no
    longer than its field kind's cap, and a value matching the pattern its field declares. Checked in
    the top-level field list and in every multi-data-section row. A value the stored object already
    holds in the same place is not judged, so an update only answers for what it changes

    Args:
        object_data (dict[str, Any]): The about-to-be-saved CmdbObject document
        object_type (CmdbType): The CmdbType of the object
        previous_object (dict[str, Any] | None): The stored object an update replaces; None for a new
            object, whose every value is judged

    Raises:
        HTTPException: 400 naming each field whose value breaks its rule
    """
    errors: list[str] = collect_object_value_errors(
        object_data, build_field_value_rules(object_type.get_fields()), previous_object,
    )

    if errors:
        abort(400, FIELD_VALUE_ERROR_SEPARATOR.join(errors))


def with_decoded_values(object_data: dict[str, Any]) -> dict[str, Any]:
    """
    A payload with its extended-JSON values decoded - ``{"$date": ...}`` as the datetime it is stored as

    An update decodes its candidate before anything judges it, as a create does: the write check compares it with the
    stored object, whose dates come back as datetimes, so an undecoded date would read as changed

    Args:
        object_data (dict[str, Any]): The object payload

    Returns:
        dict[str, Any]: A decoded copy
    """
    return json.loads(json.dumps(object_data, default=default), object_hook=object_hook)


def to_normalized_cmdb_object(object_data: dict[str, Any]) -> CmdbObject:
    """
    Builds a CmdbObject from a payload dict, normalizing BSON types via a JSON round-trip

    The round-trip (``json.dumps(..., default=default)`` then ``json.loads(..., object_hook)``)
    coerces Python/BSON values (e.g. datetimes) into the canonical shape the model expects,
    matching how the object is stored and compared

    Args:
        object_data (dict[str, Any]): The object payload to convert

    Returns:
        CmdbObject: The constructed CmdbObject instance
    """
    return CmdbObject(**with_decoded_values(object_data))


def build_new_object_data(
        objects_manager: ObjectsManager,
        request_data: dict[str, Any],
        author_id: int,
    ) -> tuple[dict[str, Any], CmdbType]:
    """
    Normalises a raw insert payload into a ready-to-store CmdbObject document

    Applies the BSON object_hook, assigns a fresh public_id (or verifies a supplied one is unused),
    resolves and returns the target CmdbType, defaults the active flag, takes ``special_type`` from the type (a
    value the body sends is ignored), stamps the creator, creation_time, an empty edit stamp and the initial version
    whatever the body sends (a scope condition may compare them), and validates/backfills the field types

    Args:
        objects_manager (ObjectsManager): Manager used to resolve ids/types and check existence
        request_data (dict[str, Any]): The raw request body of the new CmdbObject
        author_id (int): public_id of the CmdbUser creating the object

    Returns:
        tuple[dict[str, Any], CmdbType]: The prepared object document and its resolved CmdbType

    Raises:
        HTTPException: 400 when the supplied public_id already exists, 404 when the type is unknown,
            400 when the field names or multi-data sections break the structure rule (``guard_object_structure``),
            or the 400s raised by validate_and_fill_object_fields
    """
    new_object_data: dict[str, Any] = json.loads(json.dumps(request_data), object_hook=json_util.object_hook)

    if "public_id" not in new_object_data:
        new_object_data[CmdbObjectKey.PUBLIC_ID.value] = objects_manager.get_new_object_public_id()
    elif objects_manager.get_object(new_object_data[CmdbObjectKey.PUBLIC_ID.value]):
        abort(400, f'Object with ID: {new_object_data[CmdbObjectKey.PUBLIC_ID.value]} already exists!')

    object_type: CmdbType | None = objects_manager.get_object_type(new_object_data[CmdbObjectKey.TYPE_ID.value])

    if not object_type:
        abort(404, f"Type with ID:{new_object_data[CmdbObjectKey.TYPE_ID.value]} of new Object not found!")

    if 'active' not in new_object_data:
        new_object_data[CmdbObjectKey.ACTIVE.value] = True

    # The marker is the type's, whatever the body sends: it never changes after the create (is_special_type_changed)
    new_object_data[CmdbObjectKey.SPECIAL_TYPE.value] = object_type.special_type or None
    new_object_data.update({CmdbObjectKey.AUTHOR_ID.value: author_id, CmdbObjectKey.EDITOR_ID.value: None,
                            CmdbObjectKey.CREATION_TIME.value: datetime.now(timezone.utc),
                            CmdbObjectKey.LAST_EDIT_TIME.value: None,
                            CmdbObjectKey.VERSION.value: CmdbObject.DEFAULT_VERSION})
    # Transient location name: never stored (the POST route reads it from the raw body for the sync)
    new_object_data.pop('location_name', None)

    # Field names once; every multi-data section declared, once, its rows identified - before anything reads them
    guard_object_structure(new_object_data, declared_sections_of(object_type), None)

    # Validate the fields against the type, and stamp each with the type its field declares
    validate_and_fill_object_fields(objects_manager, new_object_data, object_type)

    return new_object_data, object_type


def guard_config_item_limit(request_user: CmdbUser, objects_manager: ObjectsManager) -> None:
    """
    Refuses a new CmdbObject when the user's subscription has no ConfigItem budget left

    A no-op outside cloud mode, where no such limit exists. Only ConfigItems are counted
    (``config_item_criteria``): an object the user sync links to user management costs no budget. The count
    and the insert that follows it are two separate operations, so requests creating objects at the same
    moment can each pass the check and together go past the limit - by at most the number of requests in
    flight. That overshoot is accepted: the limit is a subscription budget, not an integrity constraint,
    and closing the window would need an atomic reservation on every create

    Args:
        request_user (CmdbUser): The CmdbUser the limit is checked for
        objects_manager (ObjectsManager): Manager used to count the stored CmdbObjects

    Raises:
        HTTPException: 400 when the ConfigItem limit is reached
    """
    if not current_app.cloud_mode:
        return

    if request_user.is_config_item_limit_reached(objects_manager.count_documents(config_item_criteria())):
        abort(400, "The maximum amount of ConfigItems is reached!")


def apply_object_insert(
        payload: dict[str, Any],
        request_user: CmdbUser,
        objects_manager: ObjectsManager,
        types_manager: TypesManager,
        port_clone_source: int | None = None,
    ) -> int:
    """
    Inserts one CmdbObject and runs its side effects, the counterpart of `apply_object_update`

    The order matters and is the point of this function: everything that can refuse the request runs
    BEFORE the write (ConfigItem budget, payload normalisation, the empty fields filled from their
    type's defaults, the required and value rules, IPAM license, IPAM invariants, location placement),
    and everything that describes an object that now exists runs after it (the CmdbLocation mirror, the
    select-option sync, the CREATE webhook, the cloud item count and the create log)

    Args:
        payload (dict[str, Any]): The raw request body of the new CmdbObject
        request_user (CmdbUser): The CmdbUser making the request
        objects_manager (ObjectsManager): db interface for CmdbObjects
        types_manager (TypesManager): db interface for CmdbTypes (IPAM license checks)
        port_clone_source (int | None): public_id of the object whose ports the new object gets copies of -
            written with the object, all or nothing (`port_object_hooks.plan_object_port_clone`)

    Raises:
        HTTPException: 400 when the ConfigItem limit is reached, the payload is unusable or an IPAM
            invariant is violated, 403 when the IPAM license is missing or the access engine refuses the create
            (a filled field the writer may not write), 404 when the type is unknown,
            500 when the created object cannot be read back; a port clone adds its own refusals

    Returns:
        int: public_id of the created CmdbObject
    """
    guard_config_item_limit(request_user, objects_manager)

    # The custom CmdbLocation tree name (if any) travels in the object body; the parent itself is the
    # object's location field value. location_name is transient - build_new_object_data strips it
    location_name: str | None = (payload or {}).get(ObjectPatchKey.LOCATION_NAME.value)

    # An id the payload leaves out is reserved from the counter below - the insert then has nothing to raise
    id_from_counter: bool = CmdbObjectKey.PUBLIC_ID.value not in (payload or {})

    # Normalise the payload: assign/verify public_id, resolve the type, stamp the creator, defaults + version
    new_object_data, object_type = build_new_object_data(objects_manager, payload, request_user.public_id)

    # The defaults, the write check, then the server's writes - the final state is validated after
    rule_changes: list[dict[str, Any]] = _check_new_object(request_user, new_object_data, object_type)

    # A field the type marks required may not be saved without a value
    validate_required_object_fields(new_object_data, object_type, request_user, ScopeOperation.CREATE)

    # No value longer than its field kind allows, none breaking its field's pattern
    validate_object_field_values(new_object_data, object_type)

    # A person selector holds existing persons / groups of a selectable kind the writer may read
    validate_person_selector_values(request_user, objects_manager, types_manager, new_object_data, object_type,
                                    rule_changes=rule_changes)

    # Creating an IPAM special-type object (or linking a subnet on an interface) needs an IPAM license
    guard_object_write_license(types_manager, request_user, new_object_data)

    # Every feature's write invariants (IPAM, Rack, persons) - also canonicalises values on the candidate
    invariant_error: str | None = enforce_object_write_invariants(
        objects_manager,
        types_manager,
        new_object_data,
        previous_object=None,
        object_type=object_type,
        hidden_types=hidden_types_of(request_user),
    )

    if invariant_error:
        abort(400, invariant_error)

    # An unknown select value may not extend a predefined section template's field - reject before the write
    guard_predefined_select_options(
        request_user,
        new_object_data.get(CmdbObjectKey.FIELDS.value),
        new_object_data.get(CmdbObjectKey.MULTI_DATA_SECTIONS.value),
        object_type,
    )

    # The placement is validated before the object is written, as on an update. A location on a Rack's node makes
    # the new object a member of that Rack, so it needs READ + UPDATE on the Rack and the licence; a new object is
    # nobody's member yet, so it has no Rack to leave
    location_change: LocationChange | None = _prepare_location_change(
        new_object_data.get(CmdbObjectKey.PUBLIC_ID.value), new_object_data, request_user,
    )

    clone_plan = None if port_clone_source is None else plan_object_port_clone(
        request_user, port_clone_source, object_type, objects_manager,
    )

    new_object_id: int = insert_object_with_cloned_ports(
        objects_manager, new_object_data, request_user, clone_plan, id_from_counter,
    )

    # Mirror the placement into the CmdbLocation tree (best-effort, after the object is saved)
    if location_change:
        sync_object_location(
            new_object_id,
            location_change.parent,
            location_name,
            object_type,
            request_user,
            objects_manager,
            location_change.locations_manager,
        )
        # A location pointing at a Rack's node means membership of it, so the new object joins that Rack
        reconcile_object_rack_membership(
            request_user, new_object_id, location_change.parent, objects_manager, types_manager,
            location_change.locations_manager, target=location_change.rack_target,
        )

    created_object: dict[str, Any] | None = objects_manager.get_object(new_object_id)

    if not created_object:
        # The object IS stored at this point, so this is a read failure, not a missing object
        abort(500, "The created Object could not be read back from the database!")

    created_instance: CmdbObject = CmdbObject.from_data(created_object)

    if created_instance.has_fields_of_type(FieldType.SELECT):
        sync_select_field_options(request_user, created_instance, object_type)

    handle_notify_webhooks(request_user, created_instance, WebhookEventType.CREATE)
    handle_create_object_log(request_user, created_instance, LogAction.CREATE, rule_changes=rule_changes)

    # Recounted AFTER the insert, so the synced total includes the new object (the pre-insert count in
    # guard_config_item_limit only answers the limit question); hosted cloud only, best-effort, and last
    handle_sync_config_item_count(request_user)

    return new_object_id


def _check_new_object(request_user: CmdbUser, new_object_data: dict[str, Any],
                      object_type: CmdbType) -> list[dict[str, Any]]:
    """
    The part of a create the access engine judges: the empty fields the writer may write take their Type's defaults,
    the writer must be allowed to create the object with every field it fills, then the server writes - the defaults
    of the fields the writer may not write (``system`` among them: a Type's default is not the writer's write) and
    the Field Rules

    Args:
        request_user (CmdbUser): The writer
        new_object_data (dict[str, Any]): The candidate (changed in place)
        object_type (CmdbType): Its Type

    Raises:
        HTTPException: 403 when the access engine refuses the create; 400 when a rule's value is invalid

    Returns:
        list[dict[str, Any]]: What the Field Rules changed
    """
    fields: list[dict[str, Any]] = object_type.get_fields()
    system_fields: set[str] = system_field_names(fields)
    server_written: set[str] = system_fields | set(unwritable_fields(
        request_user, new_object_data, [field[FieldKey.NAME.value] for field in fields
                                        if field.get(FieldKey.NAME.value) not in system_fields],
        ScopeOperation.CREATE, classes_of_fields(fields)))
    fill_object_defaults(new_object_data, object_type, skipped=server_written)
    abort_unless_write_allowed(request_user, ScopeOperation.CREATE, None, new_object_data, object_type)

    if server_written:
        fill_object_defaults(new_object_data, object_type, names=server_written)

    return apply_object_field_rules(request_user, None, new_object_data, object_type)


def apply_object_update(
        obj_id: int,
        payload: dict[str, Any],
        active_state: bool | None,
        context: ObjectWriteContext,
    ) -> dict[str, Any]:
    """
    Applies a full-object update to a single CmdbObject and runs its side effects

    The payload is a complete object (the single PATCH's merge onto the stored one), so its fields are
    authoritative. The steps run in a fixed order, and the order is load-bearing:

    1. read the stored object (404) and refuse a special_type change (400); resolve its type
    2. build the candidate (``_build_update_candidate``): server-owned values stamped, the transient
       ``comment`` and ``location_name`` taken off; a candidate that changes the stored active state needs the
       activation right as well (``guard_active_state_change``, 403)
    3. validate it (``_validate_update_candidate``): fields, the write check, the Field Rules (as the server), then
       on the final state required values, value rules, the location
       placement, the IPAM licence and every feature's write invariants, the predefined select options -
       all before anything is written
    4. compute the version bump and write
    5. the consequences, measured against what is now stored: the location mirror, the Rack consequences,
       the Rack membership a location implies; then the re-read (404 when it vanished), the select-option
       sync and the update webhook + edit log, plus the ACTIVE_CHANGE log when the active state changed

    Steps 1-4 are ``write_object_update``, step 5 is ``finish_object_update``: a bulk update runs the first for
    every target before it runs the second for any (``objects_bulk_update_helper``)

    Args:
        obj_id (int): public_id of the CmdbObject to update
        payload (dict[str, Any]): The full-object payload (never mutated)
        active_state (bool | None): The active flag to apply, or None to keep the object's current
        context (ObjectWriteContext): The caller, the managers and the type cache

    Returns:
        dict[str, Any]: The persisted object document (one entry of the update response)

    Raises:
        HTTPException: 404 when the object is missing before/after the write, 400 on a special_type
            change, an invalid field, a refused location or an IPAM invariant violation, 500 when the
            object's type cannot be resolved
    """
    return finish_object_update(write_object_update(obj_id, payload, active_state, context), context)


def write_object_update(
        obj_id: int,
        payload: dict[str, Any] | ObjectPayloadBuilder,
        active_state: bool | None,
        context: ObjectWriteContext,
        ledger: WriteLedger | None = None,
    ) -> WrittenObjectUpdate:
    """
    Steps 1-4 of an update (see ``apply_object_update``): read, refuse, build, validate, version and write

    Every refusal happens before the write. The target is read once (``read_update_target``: raw, its type from
    ``context.type_cache``, the read check on that type), and every later step that needs the type - field
    validation, licence, IPAM / Rack invariants, the write guard - is handed it instead of reading it. With a ledger,
    that raw document is recorded right before it is overwritten, so a later failure of the same request can put it
    back. A payload builder is called with the stored object and its type once both are read - each target of a bulk
    PATCH gets its own merged payload that way

    Args:
        obj_id (int): public_id of the CmdbObject to update
        payload (dict[str, Any] | ObjectPayloadBuilder): The validated full-object payload (never mutated), or the
            builder that makes it from the stored object and its type
        active_state (bool | None): The active flag to apply, or None to keep the object's current
        context (ObjectWriteContext): The caller, the managers and the type cache
        ledger (WriteLedger | None): The request's write ledger, None when nothing has to be undoable

    Raises:
        HTTPException: 404 when the object is missing, 400 on a refused candidate, 403 on a missing licence or on
            an active state change without the activation right, 500 when the object's type cannot be resolved

    Returns:
        WrittenObjectUpdate: What ``finish_object_update`` needs
    """
    target: UpdateTarget = read_update_target(obj_id, context)
    target_payload: dict[str, Any] = (
        payload(target.current_object, target.current_type) if callable(payload) else payload
    )

    if is_special_type_changed(
            target.current_object.special_type, target_payload.get(CmdbObjectKey.SPECIAL_TYPE.value)):
        abort(400, f"SpecialType of an Object is not changable. Occured for Object with ID: {obj_id}")

    new_data, update_comment, location_name = _build_update_candidate(
        obj_id, target_payload, active_state, target.current_object, context.request_user,
    )
    new_data = with_decoded_values(new_data)
    guard_active_state_change(obj_id, target.current_object.active, new_data[CmdbObjectKey.ACTIVE.value], context)
    previous_object: dict[str, Any] = CmdbObject.to_json(target.current_object)
    location_change, rule_changes = _validate_update_candidate(
        obj_id, new_data, target.current_type, previous_object, context, location_name,
    )

    update_object_instance: CmdbObject = to_normalized_cmdb_object(new_data)
    new_data[CmdbObjectKey.VERSION.value], changes = compute_object_version(
        target.current_object, update_object_instance,
    )

    if ledger is not None:
        # The raw stored document, not the model's JSON - the undo restores it and reads it back for equality
        ledger.updated(context.objects_manager, obj_id, target.stored_document)

    context.objects_manager.update_object(
        obj_id, new_data, context.request_user, AccessControlPermission.UPDATE, object_type=target.current_type,
    )

    return WrittenObjectUpdate(
        obj_id, new_data, previous_object, target.current_object, target.current_type, location_change, location_name,
        update_object_instance, changes, update_comment, rule_changes,
    )


def finish_object_update(written: WrittenObjectUpdate, context: ObjectWriteContext) -> dict[str, Any]:
    """
    Step 5 of an update (see ``apply_object_update``): the consequences, the re-read, the select sync, the events

    The re-read is raw (``stored_after_update``) and only made when a consequence may have changed the document; its
    read permission and type were settled before the write. The Rack consequence gets the type the
    write used

    Args:
        written (WrittenObjectUpdate): The written update
        context (ObjectWriteContext): The caller and the managers

    Raises:
        HTTPException: 404 when the object vanished after the write

    Returns:
        dict[str, Any]: The persisted object document (one entry of the update response)
    """
    _run_update_consequences(
        written.obj_id, written.new_data, written.previous_object, written.current_type, written.location_change,
        written.location_name, context,
    )

    # Raw and only when a consequence may have changed it: the read permission and the type were settled before
    object_after: dict[str, Any] | None = stored_after_update(written, context.objects_manager)

    if not object_after:
        abort(404, f"Updated Object with ID:{written.obj_id} not found in database!")

    after_instance: CmdbObject = CmdbObject.from_data(object_after)

    if after_instance.has_fields_of_type(FieldType.SELECT):
        sync_select_field_options(context.request_user, after_instance, written.current_type)

    emit_object_update_events(
        context.request_user, context.logs_manager, written.current_object, after_instance,
        written.update_object_instance, written.changes, written.update_comment,
        shared_lookups=context.render_lookups, rule_changes=written.rule_changes,
    )
    log_active_state_change(context, written.current_object, after_instance)

    return written.new_data


def _build_update_candidate(
        obj_id: int,
        payload: dict[str, Any],
        active_state: bool | None,
        current_object: CmdbObject,
        request_user: CmdbUser,
    ) -> tuple[dict[str, Any], str, str | None]:
    """
    Builds the document an update writes from the payload and the stored object

    The payload is copied, never changed - a bulk update applies one payload to every target. The id is pinned
    to the route's, the creation time and author stay the stored ones, the active flag is applied or kept, the
    edit time and editor are stamped, and the version starts from the stored one - never the payload's (the write
    computes the bump). A synced object keeps its stored ``system_ref``: the body cannot carry one (the schema does
    not declare it), and the PATCH payload built from the stored object brings the stored one anyway.
    ``comment`` (for the edit log; a null or absent one is the empty comment) and ``location_name`` (for the
    location mirror) are taken off: neither is ever stored

    Args:
        obj_id (int): public_id of the CmdbObject being updated
        payload (dict[str, Any]): The full-object payload
        active_state (bool | None): The active flag to apply, or None to keep the stored one
        current_object (CmdbObject): The stored object
        request_user (CmdbUser): The CmdbUser making the request, stamped as the editor

    Returns:
        tuple[dict[str, Any], str, str | None]: The candidate document, the update comment ('' when none) and
            the transient location name (None when none)
    """
    new_data: dict[str, Any] = copy.deepcopy(payload)

    pin_public_id(new_data, obj_id)
    new_data.update({
        CmdbObjectKey.CREATION_TIME.value: current_object.creation_time,
        CmdbObjectKey.AUTHOR_ID.value: current_object.author_id,
        CmdbObjectKey.ACTIVE.value: active_state if active_state in [True, False] else current_object.active,
        CmdbObjectKey.VERSION.value: current_object.version,
        CmdbObjectKey.LAST_EDIT_TIME.value: datetime.now(timezone.utc),
        CmdbObjectKey.EDITOR_ID.value: request_user.public_id,
        CmdbObjectKey.SYSTEM_REF.value: current_object.system_ref,
    })

    update_comment: str = new_data.pop(ObjectPatchKey.COMMENT.value, None) or ""
    location_name: str | None = new_data.pop(ObjectPatchKey.LOCATION_NAME.value, None)

    return new_data, update_comment, location_name


def _validate_update_candidate(
        obj_id: int,
        new_data: dict[str, Any],
        current_type: CmdbType,
        previous_object: dict[str, Any],
        context: ObjectWriteContext,
        location_name: str | None = None,
    ) -> tuple[LocationChange | None, list[dict[str, Any]]]:
    """
    Runs every check an update must pass before anything is written

    In order: the field names and multi-data sections keep the structure rule (each row-id counter aligned,
    ``guard_object_structure``), each field has a type (backfilled from the type), the access engine allows the edit
    with every changed field (``abort_unless_write_allowed``), the Field Rules write their values as the server
    (``apply_object_field_rules``), then on that final state: every person selector holds what it may and gets back
    its hidden stored ids (``validate_person_selector_values``, before the required check), no required field is
    empty, no CHANGED value breaks its length or pattern, a changed placement is allowed (``_prepare_location_change``),
    the IPAM licence covers an IPAM object or interface change, every feature's write invariants hold (which
    also canonicalises values on the candidate), and no unknown select value extends a predefined section
    template's field

    Args:
        obj_id (int): public_id of the CmdbObject being updated
        new_data (dict[str, Any]): The candidate document; canonicalised in place by the invariants
        current_type (CmdbType): The object's type
        previous_object (dict[str, Any]): The stored object as a document
        context (ObjectWriteContext): The caller and the managers
        location_name (str | None): The node name the write carries; an unchanged placement without one is not judged

    Raises:
        HTTPException: 400 when a check refuses the candidate, 403 when the IPAM licence is missing or the access
            engine refuses the edit (a changed field the writer may not write)

    Returns:
        tuple[LocationChange | None, list[dict[str, Any]]]: The placement to mirror after the write (None without a
            location field), and what the Field Rules changed
    """
    guard_object_structure(
        new_data, declared_sections_of(current_type), previous_object.get(CmdbObjectKey.MULTI_DATA_SECTIONS.value),
    )
    validate_and_fill_object_fields(context.objects_manager, new_data, current_type)
    # The person ids withheld from the writer go back first, so an unchanged selector is not a change; the writer may
    # edit objects of the Type and write every field it changes; then the Field Rules write as the server, and the
    # final state is validated
    restore_hidden_person_ids(context.request_user, context.objects_manager, new_data, current_type, previous_object)
    abort_unless_write_allowed(context.request_user, ScopeOperation.EDIT, previous_object, new_data, current_type)
    rule_changes: list[dict[str, Any]] = apply_object_field_rules(context.request_user, previous_object, new_data,
                                                                  current_type)
    validate_person_selector_values(
        context.request_user, context.objects_manager, context.types_manager, new_data, current_type, previous_object,
        keep_hidden=False, rule_changes=rule_changes,
    )
    validate_required_object_fields(new_data, current_type, context.request_user)
    validate_object_field_values(new_data, current_type, previous_object)

    location_change: LocationChange | None = None if placement_unchanged(
        previous_object, new_data, location_name) else _prepare_location_change(
        obj_id, new_data, context.request_user, context.read_scope_cache)

    guard_object_write_license(
        context.types_manager, context.request_user, new_data, previous_object, object_type=current_type,
    )

    if invariant_error := enforce_object_write_invariants(
        context.objects_manager, context.types_manager, new_data, previous_object=previous_object,
        object_type=current_type, hidden_types=hidden_types_of(context.request_user),
    ):
        abort(400, invariant_error)

    guard_predefined_select_options(
        context.request_user,
        new_data.get(CmdbObjectKey.FIELDS.value),
        new_data.get(CmdbObjectKey.MULTI_DATA_SECTIONS.value),
        current_type,
    )

    return location_change, rule_changes


def _prepare_location_change(
        obj_id: int,
        new_data: dict[str, Any],
        request_user: CmdbUser,
        read_scope_cache: dict[str, list[int]] | None = None) -> LocationChange | None:
    """
    Validates where a write - an update or a create - places the object in the location tree, before the write

    Only a candidate with a location field moves anything. Its placement must be a valid one. Joining a Rack (its
    node as the parent) or leaving one needs READ and UPDATE on that Rack, as on /racks. A Rack owns where its
    PLACED members sit, so such a member may not be pointed elsewhere from the object form - it is unplaced in the
    Rack view first. An unassigned member may leave (its membership follows after the write), and a Rack may not be
    pointed into another Rack at all

    Args:
        obj_id (int): public_id of the CmdbObject being updated
        new_data (dict[str, Any]): The candidate document
        request_user (CmdbUser): The CmdbUser making the request
        read_scope_cache (dict[str, list[int]] | None): The request's cache of the caller's denied type ids
            (``ObjectWriteContext.read_scope_cache``), so a bulk update resolves them once; None reads them each time

    Raises:
        HTTPException: 403 when the caller may not change a Rack the object joins or leaves, or the licence does
            not allow joining one; 400 when the placement is refused

    Returns:
        LocationChange | None: The parent, the locations manager and the resolved Rack target, None without a
            location field
    """
    has_location_field, location_parent = extract_object_location_parent(new_data.get(CmdbObjectKey.FIELDS.value, []))

    if not has_location_field:
        return None

    locations_manager: LocationsManager = ManagerProvider.get_manager(ManagerType.LOCATIONS, request_user)
    validate_object_location_change(
        obj_id, location_parent, locations_manager, _location_scope(request_user, read_scope_cache),
    )
    rack_target: RackLocationTarget = guard_rack_location_change(
        request_user, obj_id, location_parent, locations_manager,
    )

    return LocationChange(location_parent, locations_manager, rack_target)


def _location_scope(request_user: CmdbUser,
                    read_scope_cache: dict[str, LocationReadScope] | None) -> LocationReadScope:
    """
    The caller's view of the location tree, worked out once per request when a cache is given

    Args:
        request_user (CmdbUser): The CmdbUser making the request
        read_scope_cache (dict[str, LocationReadScope] | None): The request's cache, extended in place; None: each time

    Returns:
        LocationReadScope: What the caller may see of the tree
    """
    if read_scope_cache is None:
        return read_location_scope(request_user)

    if LOCATION_SCOPE_CACHE_KEY not in read_scope_cache:
        read_scope_cache[LOCATION_SCOPE_CACHE_KEY] = read_location_scope(request_user)

    return read_scope_cache[LOCATION_SCOPE_CACHE_KEY]


def _run_update_consequences(
        obj_id: int,
        new_data: dict[str, Any],
        previous_object: dict[str, Any],
        current_type: CmdbType,
        location_change: LocationChange | None,
        location_name: str | None,
        context: ObjectWriteContext,
    ) -> None:
    """
    Runs what a written update implies for the location tree and the Rack layout

    After the write on purpose - each step measures against what is now stored, so a failed write changes
    nothing. The object's own location is mirrored first; then the Rack consequences (a lowered height unplaces
    the mounts that no longer fit, members follow their Rack in the tree); then the other direction - a
    location pointing at a Rack's node IS membership of that Rack, so the mount row is created, moved or
    removed to match

    Args:
        obj_id (int): public_id of the updated CmdbObject
        new_data (dict[str, Any]): The written document
        previous_object (dict[str, Any]): The object as it was stored before the write
        current_type (CmdbType): The object's type
        location_change (LocationChange | None): The placement validated before the write, None without one
        location_name (str | None): The transient display name for the location mirror
        context (ObjectWriteContext): The caller and the managers
    """
    locations_manager: LocationsManager | None = location_change.locations_manager if location_change else None

    if location_change:
        sync_object_location(obj_id, location_change.parent, location_name, current_type,
                             context.request_user, context.objects_manager, locations_manager)

    handle_rack_object_updated(
        context.request_user, obj_id, new_data, previous_object, context.objects_manager, context.types_manager,
        locations_manager, object_type=current_type,
    )

    if location_change:
        reconcile_object_rack_membership(
            context.request_user, obj_id, location_change.parent, context.objects_manager, context.types_manager,
            locations_manager, target=location_change.rack_target,
        )


# --------------------------------------------------- DELETE GUARD --------------------------------------------------- #
