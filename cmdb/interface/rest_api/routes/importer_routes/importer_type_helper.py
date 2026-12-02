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
Helper functions for the CmdbType import REST routes

Holds the upload parsing shared by the create and update routes, the batch runner that turns their
per-entry outcomes into the same partial report the object import answers with
(`run_type_import_batch`), plus the two per-entry steps that orchestrate everything else. Each step
handles exactly one uploaded entry and reports its outcome as a message string instead of aborting, so
a single bad entry never kills the rest of the batch. A database outage is not an entry's fault: every step lets it
through unchanged, so it stops the batch and the app's handlers answer it (503 / 423) - the entries imported before
it stay imported

The work an entry goes through, and where it lives:

    1. (update only) the stored Type is read - it decides whether there is anything to update at all,
       and both the guards and the side effects need that pre-update state
    2. the rules that judge the upload  -> `importer_type_rules`
    3. the repairs that fix it silently -> `importer_type_repairs` - among them the global-template
       reconcile, whose one refusal (a foreign field inside a template's section) ends the entry here
    4. `repaired_structure_error` re-checks what the repairs completed - a global section template
       can contribute field definitions that no rule ever saw
    5. (update only) the rules that need the stored Type -> `stored_type_update_blocker`
    6. the write itself, here
    7. the persistence side effects, here (delegating to the normal Type routes' own helpers)

Both managers the steps need are resolved ONCE per request by the route and passed down, in the same
order everywhere: `types_manager` then `section_templates_manager`, preceded by `request_user` where
a route helper needs it. (`apply_type_update_side_effects` resolves the managers it needs
through the ManagerProvider itself - it belongs to the normal Type routes and is shared as-is.)

The user ids in an upload belong to the system the type was exported from, so authorship is always
re-derived here. A create is fresh authorship by the importer (`stamp_import_authorship`); an update
records the importer as the editor (`stamp_import_edit`) and leaves the stored author, creation time
and version alone, since those describe how the type came to exist on this system - they are simply
kept out of the update payload (IMPORT_UPDATE_PRESERVED_FIELDS), which a `$set` leaves untouched

Writing the type is not the end of the work: an import owes the stored data the same follow-up the
normal type routes perform, so `apply_import_create_side_effects` /
`apply_import_update_side_effects` run afterwards (SpecialType wiring, object / MDS / location
reconciliation, dropped-section-template cleanup). They delegate to the very helpers
`types_routes` uses, so the two write paths cannot drift apart
"""
from typing import Any
from copy import deepcopy
from collections.abc import Callable
from logging import Logger, getLogger
from datetime import datetime, timezone
from bson import json_util
from flask import abort
from werkzeug.wrappers import Request

from cmdb.utils import MAX_JSON_UPLOAD_DEPTH, load_json_upload
from cmdb.manager import TypesManager, SectionTemplatesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType

from cmdb.models.user_model import CmdbUser
from cmdb.models.type_model import CmdbType, TypeSchemaKey
from cmdb.models.type_model.type_structure_repairs import drop_unresolvable_references
from cmdb.framework.importer.importer_constants import ImportNoun
from cmdb.framework.importer.responses.import_report_response import build_import_summary_message
from cmdb.framework.access_engine import acl_is_activated
from cmdb.framework.ipam.special_type_wiring import handle_special_types
from cmdb.security.license.license_constants import LicenseFeature
from cmdb.interface.rest_api.routes.access_routes.access_scope_guard import scope_type_create_blocker
from cmdb.interface.rest_api.routes.access_routes.field_rule_guard import rule_type_create_blocker
from cmdb.interface.rest_api.routes.cmdb_license.license_guard import feature_locked
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_helper import (
    compute_removed_global_templates,
    apply_type_update_side_effects,
    is_type_readable,
    refused_type_identity,
    strip_removed_global_templates,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_update_helper import keep_omitted_type_flags
from cmdb.interface.rest_api.routes.importer_routes.importer_type_rules import (
    validate_create_entry,
    validate_update_entry,
    validate_type_structure,
    stored_type_update_blocker,
    as_public_id,
    unknown_field_class_error,
)
from cmdb.framework.section_templates.global_template_reconcile import resolve_global_templates
from cmdb.interface.rest_api.routes.importer_routes.importer_type_repairs import (
    strip_uploaded_public_id,
    normalize_imported_type,
)
from cmdb.interface.rest_api.routes.importer_routes.importer_type_messages import (
    TypeImportFailedMessage,
    TypeImportReportResponse,
)
from cmdb.interface.rest_api.routes.importer_routes.importer_type_constants import (
    ACCESS_NOT_IMPORTED_NOTE,
    IMPORT_UPDATE_PRESERVED_FIELDS,
    TypeImporterFormField,
    TypeImportError,
)
from cmdb.errors.database import APP_HANDLED_DATABASE_ERRORS
from cmdb.errors.manager.types_manager import TypesManagerAlignmentError
from cmdb.errors.utils import JsonUploadDecodeError, JsonUploadTooDeepError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# One uploaded entry in, an error message (or None on success) out - the shape of create_type_from_entry
# and update_type_from_entry, and the only thing the two import routes do differently
TypeImportEntryStep = Callable[
    [Any, TypesManager, SectionTemplatesManager, CmdbUser, bool], str | None,
]

# -------------------------------------------------------------------------------------------------------------------- #

def parse_uploaded_types(source_request: Request) -> list[Any]:
    """
    Reads the uploaded type payload from the multipart request and decodes it from JSON

    The payload is decoded with the BSON object hook so exported extended-JSON values (dates in
    particular) are restored to their Python equivalents - through `load_json_upload`, so a value the hook cannot
    read (a malformed `$oid`, `$date`, `$numberDecimal`) is refused like text that is not JSON, and a payload nested
    deeper than `MAX_JSON_UPLOAD_DEPTH` is refused before any later step walks it recursively. A top-level JSON list
    is required: iterating
    a single uploaded type (a dict) would silently walk its keys instead of its types, so that case is
    rejected with a clear message rather than reported as a batch of unusable entries

    Args:
        source_request (Request): The incoming request carrying the upload form field

    Raises:
        HTTPException: 400 if the upload form field is missing, empty, not valid JSON (an unreadable
                       extended-JSON value included), nested deeper than `MAX_JSON_UPLOAD_DEPTH`, or does not
                       decode to a list

    Returns:
        list[Any]: The decoded payload, normally a list of type dictionaries
    """
    upload = source_request.form.get(TypeImporterFormField.UPLOAD_FILE.value)

    if not upload:
        abort(400, TypeImportError.NO_UPLOAD_FILE.value)

    try:
        decoded_upload = load_json_upload(upload, object_hook=json_util.object_hook)
    except JsonUploadDecodeError as err:
        # An unparsable upload is a bad request, not a server fault - without this it would reach the
        # route's catch-all and be reported as a 500
        abort(400, TypeImportError.MALFORMED_JSON.format(detail=err))
    except JsonUploadTooDeepError:
        abort(400, TypeImportError.NESTED_TOO_DEEP.format(limit=MAX_JSON_UPLOAD_DEPTH))

    if not isinstance(decoded_upload, list):
        abort(400, TypeImportError.INVALID_UPLOAD_PAYLOAD.value)

    return decoded_upload


def stamp_import_authorship(type_entry: dict[str, Any], author_id: int) -> None:
    """
    Rewrites a newly imported type's authorship onto the importing user, in place

    The author_id / editor_id in an exported type refer to users of the system it came from, which
    generally do not exist here. Creating a type by import is therefore treated as fresh authorship on
    this system: the importing user becomes the author, and the foreign edit history is dropped rather
    than carried over as ids that resolve to nobody

    Args:
        type_entry (dict[str, Any]): A single uploaded type entry, modified in place
        author_id (int): public_id of the CmdbUser performing the import

    Raises:
        TypeError: If the entry is not a dictionary (a malformed upload entry)
    """
    type_entry[TypeSchemaKey.AUTHOR_ID.value] = author_id
    type_entry[TypeSchemaKey.EDITOR_ID.value] = None
    type_entry[TypeSchemaKey.LAST_EDIT_TIME.value] = None


def stamp_import_edit(type_entry: dict[str, Any], editor_id: int) -> None:
    """
    Records the importing user as the editor of a type being replaced by import, in place

    The counterpart of `stamp_import_authorship` for the update path: replacing an existing type is an
    edit, not an authorship event, so only the edit fields are written. The stored author, creation
    time and version are preserved separately, by keeping them out of the update payload entirely
    (see IMPORT_UPDATE_PRESERVED_FIELDS)

    Args:
        type_entry (dict[str, Any]): A single uploaded type entry, modified in place
        editor_id (int): public_id of the CmdbUser performing the import

    Raises:
        TypeError: If the entry is not a dictionary (a malformed upload entry)
    """
    type_entry[TypeSchemaKey.EDITOR_ID.value] = editor_id
    type_entry[TypeSchemaKey.LAST_EDIT_TIME.value] = datetime.now(timezone.utc)


def build_import_update_payload(update_type: CmdbType) -> dict[str, Any]:
    """
    Serializes a validated CmdbType into the document an import update writes

    Every field the uploaded type carries is written except IMPORT_UPDATE_PRESERVED_FIELDS. Since the
    manager applies the payload with `$set`, an omitted field is simply not touched, so the stored
    author, creation time, version and special_type survive without this step having to read them.
    That is also what makes special_type immutable: an update cannot change it, whatever the upload
    says - and the update path refuses an upload that tries (`stored_type_update_blocker`)

    Args:
        update_type (CmdbType): The validated type built from the uploaded entry

    Raises:
        CmdbTypeToJsonError: If the CmdbType could not be serialized

    Returns:
        dict[str, Any]: The update payload, without the preserved fields
    """
    update_payload: dict[str, Any] = CmdbType.to_json(update_type)

    for preserved_field in IMPORT_UPDATE_PRESERVED_FIELDS:
        update_payload.pop(preserved_field, None)

    return update_payload


def apply_import_create_side_effects(
    types_manager: TypesManager,
    section_templates_manager: SectionTemplatesManager,
    type_entry: dict[str, Any],
) -> None:
    """
    Runs the persistence side effects that follow creating a CmdbType by import

    Mirrors what `types_routes.insert_cmdb_type` does after its insert. Only a SpecialType has any:
    `handle_special_types` cross-wires the IPAM types' `ref_types` and refreshes the
    'dg-ipam-interface' section template, so an imported SUPERNET / SUBNET / VLAN is wired up the
    same way a hand-created one is. Without it the imported type exists but no other type can
    reference it until somebody re-saves it in the UI

    Args:
        types_manager (TypesManager): db interface for CmdbTypes
        section_templates_manager (SectionTemplatesManager): db interface for the section templates
        type_entry (dict[str, Any]): The imported type entry, carrying its assigned public_id

    Raises:
        Exception: Whatever the wiring raises - the caller reports it, the type is already created
    """
    special_type = type_entry.get(TypeSchemaKey.SPECIAL_TYPE.value)

    if not special_type:
        return

    handle_special_types(
        types_manager,
        special_type,
        section_templates_manager,
        type_entry[TypeSchemaKey.PUBLIC_ID.value],
    )


def apply_import_update_side_effects(
    request_user: CmdbUser,
    types_manager: TypesManager,
    old_type: CmdbType,
) -> None:
    """
    Brings everything that follows a CmdbType in line with it after an import replaced the type

    An import update replaces the fields and sections wholesale, exactly like the normal update route, so it owes
    the stored data the same follow-up work, through the same steps (``apply_type_update_side_effects``): the
    SpecialType wiring, the type's CmdbLocations, the MDS rows and flat fields of its CmdbObjects and its reports.
    The dropped global section templates were already taken out of the written document, and the write set
    ``alignment_pending``, which the last step clears - so an import whose follow-up failed is finished by importing
    or saving the type again

    The re-read is deliberate: the update payload omits IMPORT_UPDATE_PRESERVED_FIELDS, so only the stored document
    says what the type now really is - `special_type` in particular is NOT what the upload carried

    Args:
        request_user (CmdbUser): The user performing the import
        types_manager (TypesManager): db interface for CmdbTypes
        old_type (CmdbType): The state of the CmdbType before the update

    Raises:
        TypesManagerAlignmentError: When a step failed - the type is written, its marker still set
    """
    updated_type: CmdbType | None = types_manager.get_type_instance(old_type.public_id)

    if not updated_type:
        # Deleted between the update and this read - there is nothing left to reconcile
        return

    apply_type_update_side_effects(request_user, types_manager, old_type, updated_type)


def _templates_the_update_still_claims(
    section_templates_manager: SectionTemplatesManager,
    old_type: CmdbType,
    type_entry: dict[str, Any],
) -> set[str]:
    """
    Works out which global section templates the update leaves the CmdbType claiming

    Not simply the uploaded `global_template_ids`: `reconcile_global_templates` has already dropped
    the claims naming a template that does not exist here, and the cleanup this feeds treats a
    disappeared claim as "the user removed the section" - it would delete the inlined section, its
    field definitions AND the stored values from every object of the type. A claim the repair dropped
    is therefore counted as still claimed, so only a template the user really took off the type is
    cleaned up. The distinction costs one query, and only when a claim actually disappeared

    Args:
        section_templates_manager (SectionTemplatesManager): db interface for the section templates
        old_type (CmdbType): The state of the CmdbType before the update
        type_entry (dict[str, Any]): The uploaded entry, after the repairs

    Raises:
        BaseManagerGetError: If the template lookup fails

    Returns:
        set[str]: The template names to treat as still claimed by the CmdbType
    """
    uploaded_claims: set[str] = set(type_entry.get(TypeSchemaKey.GLOBAL_TEMPLATE_IDS.value) or [])
    disappeared: set[str] = set(old_type.global_template_ids or []) - uploaded_claims

    if not disappeared:
        return uploaded_claims

    resolvable = set(resolve_global_templates(section_templates_manager, sorted(disappeared)))

    return uploaded_claims | (disappeared - resolvable)


def repaired_structure_error(type_entry: dict[str, Any]) -> str | None:
    """
    Re-checks the structure of an entry the repairs have completed

    The rules judge what the upload carried; `reconcile_global_templates` then copies field
    definitions out of a stored global section template into it. Those definitions are never
    validated on the way in, so a template written before a rule existed (a field with no label, an
    unknown field type, a choice field without options, a second location field) would slip past
    every rule the same field would have been rejected for in the upload itself

    Only the structural rules are re-run: nothing a repair does can change the type name, its
    uniqueness or its special_type

    Args:
        type_entry (dict[str, Any]): The uploaded entry, after the repairs

    Returns:
        str | None: The findings, worded as a repair failure, or None when the entry is still sound
    """
    structure_error = validate_type_structure(type_entry)

    if not structure_error:
        return None

    return TypeImportError.REPAIRED_TYPE_INVALID.format(detail=structure_error)


def prepare_create_entry(
    type_entry: dict[str, Any],
    types_manager: TypesManager,
    section_templates_manager: SectionTemplatesManager,
    ipam_locked: bool,
) -> str | None:
    """
    Runs everything a CREATE entry goes through before it is written

    Args:
        type_entry (dict[str, Any]): A single entry of the uploaded payload, modified in place
        types_manager (TypesManager): Manager used by the rules and the repairs
        section_templates_manager (SectionTemplatesManager): Manager used by the template repair
        ipam_locked (bool): Whether the IPAM feature is blocked for this request

    Returns:
        str | None: The first finding, or None when the entry is ready to be inserted
    """
    # Before the rules: a stale name in an export is no fault of the upload
    drop_unresolvable_references(type_entry)

    return (
        validate_create_entry(type_entry, types_manager, ipam_locked)
        or _repair_entry(type_entry, types_manager, section_templates_manager)
    )


def prepare_update_entry(
    type_entry: dict[str, Any],
    types_manager: TypesManager,
    section_templates_manager: SectionTemplatesManager,
    ipam_locked: bool,
) -> str | None:
    """
    Runs everything an UPDATE entry goes through before it is written

    The same shape as the create path with the update's own rule set; the rules that need the stored
    type are separate (`stored_type_update_blocker`), because they also need the CmdbType built from
    this entry

    Args:
        type_entry (dict[str, Any]): A single entry of the uploaded payload, modified in place
        types_manager (TypesManager): Manager used by the rules and the repairs
        section_templates_manager (SectionTemplatesManager): Manager used by the template repair
        ipam_locked (bool): Whether the IPAM feature is blocked for this request

    Returns:
        str | None: The first finding, or None when the entry is ready to be written
    """
    # Before the rules: a stale name in an export is no fault of the upload
    drop_unresolvable_references(type_entry)

    return (
        validate_update_entry(type_entry, types_manager, ipam_locked)
        or _repair_entry(type_entry, types_manager, section_templates_manager)
    )


def _repair_entry(
    type_entry: dict[str, Any],
    types_manager: TypesManager,
    section_templates_manager: SectionTemplatesManager,
) -> str | None:
    """
    Applies the repairs to an entry the rules accepted, then re-checks what they completed

    Args:
        type_entry (dict[str, Any]): A single entry of the uploaded payload, modified in place
        types_manager (TypesManager): Manager used by the reference repair
        section_templates_manager (SectionTemplatesManager): Manager used by the template repair

    Returns:
        str | None: A repair failure, the refusal of a foreign field inside a global template's section, or a
            finding on the completed entry, else None
    """
    try:
        repair_refusal: str | None = normalize_imported_type(type_entry, types_manager, section_templates_manager)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[_repair_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.NORMALIZATION_FAILED.format(detail=err)

    return repair_refusal or repaired_structure_error(type_entry)


def read_type_to_update(
    type_entry: dict[str, Any],
    types_manager: TypesManager,
    request_user: CmdbUser,
) -> tuple[CmdbType | None, str | None]:
    """
    Reads the stored CmdbType an update entry addresses, if the importer may touch it

    Runs before the rules and the repairs: an entry naming a Type that does not exist here has
    nothing to be judged against and no reason to cost the queries the rules and repairs
    otherwise spend. The result is also what the guards and the side effects diff against later

    A stored Type the importer's groups may not view is refused here too - judged by the access rules, never by
    the upload, whose ``acl`` is not imported

    Args:
        type_entry (dict[str, Any]): A single entry of the uploaded payload
        types_manager (TypesManager): Manager used to read the stored CmdbType
        request_user (CmdbUser): The user performing the import

    Returns:
        tuple[CmdbType | None, str | None]: The stored CmdbType, or None plus the message to report
    """
    public_id = as_public_id(type_entry.get(TypeSchemaKey.PUBLIC_ID.value))

    try:
        old_type: CmdbType | None = types_manager.get_type_instance(public_id) if public_id else None
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[read_type_to_update] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return None, TypeImportError.UPDATE_FAILED.format(detail=err)

    if not old_type:
        return None, TypeImportError.TYPE_NOT_FOUND.format(
            public_id=type_entry.get(TypeSchemaKey.PUBLIC_ID.value),
        )

    if not is_type_readable(old_type, request_user):
        return None, TypeImportError.TYPE_ACCESS_DENIED.format(public_id=old_type.public_id)

    return old_type, None


def run_type_import_batch(
    type_entries: list[Any],
    import_entry: Callable[[Any], str | None],
) -> TypeImportReportResponse:
    """
    Imports every uploaded entry on its own and collects the outcomes into one partial report

    This is the shape the object import answers with: a summary line, the NUMBER of imported entries
    and one message per rejected entry (`{failed_type, errors}`, where the object import reports
    `{failed_object, errors}`). An imported type needs no explaining, so it only adds to the count; a
    rejected one is reported with the data the user provided - snapshotted before the import, which
    normalizes and repairs the entry in place - so the caller sees what it uploaded rather than what the
    import made of it.

    An error the per-entry step did not anticipate fails THIS entry only: without that net it would
    escape to the route and discard the whole batch, including the types already written. A database outage is the
    exception - it would fail every remaining entry the same way, so it stops the batch instead

    Args:
        type_entries (list[Any]): The decoded upload, normally a list of type dictionaries
        import_entry (Callable[[Any], str | None]): Imports one entry (create or update), returning an
                                                    error message on failure and None on success

    Raises:
        DocumentNetworkError | DocumentLockTimeoutError | DatabaseConnectionError: A database outage, unchanged - the
            route's tail lets it through to the app's handlers (503 / 423)

    Returns:
        TypeImportReportResponse: The summary line, the imported count, the failure messages of the batch and how
            many imported entries carried an activated ``acl`` that was not imported
    """
    success_count: int = 0
    access_not_imported: int = 0
    failed_imports: list[TypeImportFailedMessage] = []

    for type_entry in type_entries:
        provided = deepcopy(type_entry)

        try:
            import_error = import_entry(type_entry)
        except APP_HANDLED_DATABASE_ERRORS:
            raise
        except Exception as err:
            LOGGER.error("[run_type_import_batch] Exception: %s. Type: %s.", err, type(err), exc_info=True)
            import_error = TypeImportError.UNEXPECTED_IMPORT_ERROR.format(detail=err)

        if import_error:
            failed_imports.append(TypeImportFailedMessage(failed_type=provided, errors=[import_error]))
        else:
            success_count += 1
            access_not_imported += int(isinstance(provided, dict) and acl_is_activated(provided))

    message: str = build_import_summary_message(success_count, len(failed_imports), ImportNoun.TYPE)

    if access_not_imported:
        message += ACCESS_NOT_IMPORTED_NOTE.format(count=access_not_imported)

    return TypeImportReportResponse(
        message=message,
        success_imports=success_count,
        failed_imports=failed_imports,
        access_not_imported=access_not_imported,
    )


def run_type_import_request(
    source_request: Request,
    request_user: CmdbUser,
    import_entry: TypeImportEntryStep,
) -> TypeImportReportResponse:
    """
    Performs the request-level work both type-import routes do, around the per-entry step that differs

    Create and update differ in exactly one thing - what happens to a single entry - so everything
    around it is shared: the managers are resolved ONCE per request, the upload is parsed once, and the
    licence state is resolved once for the whole batch rather than per entry, since it belongs to the
    request and cannot change inside it.

    The routes keep their own try/except: the 500 message names which import failed, and that is the
    one thing a caller can act on when the failure happened before any entry ran

    Args:
        source_request (Request): The incoming request carrying the upload form field
        request_user (CmdbUser): The CmdbUser performing the import, recorded as author or editor
        import_entry (TypeImportEntryStep): Imports one entry - create_type_from_entry or
                                            update_type_from_entry

    Raises:
        HTTPException: 400 if the upload is missing or unusable (raised by parse_uploaded_types)

    Returns:
        TypeImportReportResponse: The summary line, the imported count, the failures of the batch and the count of
            ACLs not imported
    """
    types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    section_templates_manager: SectionTemplatesManager = ManagerProvider.get_manager(
        ManagerType.SECTION_TEMPLATES, request_user,
    )

    type_entries: list[Any] = parse_uploaded_types(source_request)
    ipam_locked: bool = feature_locked(LicenseFeature.IPAM, request_user)

    return run_type_import_batch(
        type_entries,
        lambda type_entry: import_entry(
            type_entry, types_manager, section_templates_manager, request_user, ipam_locked,
        ),
    )


def insert_refusal_message(err: Exception, type_entry: dict[str, Any]) -> str:
    """
    The import's message for an entry whose insert failed

    The entry's reads passed, so a refusal by the unique ``name`` index or the partial unique ``special_type`` index
    is a concurrent write that took the name or the SpecialType first: it is reported with the message those reads
    give. Anything else is reported as the failed import it is, with the error's text

    Args:
        err (Exception): What the insert raised
        type_entry (dict[str, Any]): The entry that was being inserted

    Returns:
        str: TYPE_NAME_EXISTS, SPECIAL_TYPE_EXISTS or IMPORT_FAILED, filled in
    """
    refused_key: TypeSchemaKey | None = refused_type_identity(err)

    if refused_key == TypeSchemaKey.NAME:
        return TypeImportError.TYPE_NAME_EXISTS.format(name=type_entry.get(TypeSchemaKey.NAME.value))

    if refused_key == TypeSchemaKey.SPECIAL_TYPE:
        return TypeImportError.SPECIAL_TYPE_EXISTS.format(special_type=type_entry.get(TypeSchemaKey.SPECIAL_TYPE.value))

    return TypeImportError.IMPORT_FAILED.format(detail=err)


def create_type_from_entry(
    type_entry: Any,
    types_manager: TypesManager,
    section_templates_manager: SectionTemplatesManager,
    request_user: CmdbUser,
    ipam_locked: bool = False,
) -> str | None:
    """
    Creates a single CmdbType from one uploaded entry

    A fresh public_id and creation timestamp are assigned server side, so any public_id present in
    the upload is dropped up front, and the authorship is rewritten onto the importing user. Failures
    are reported rather than raised so the remaining entries of the batch are still processed

    The entry is validated first (special_type, structure, flags, name), then normalized
    (`normalize_imported_type`), then written, and finally wired up
    (`apply_import_create_side_effects`) exactly as the normal create route does

    Args:
        type_entry (Any): A single entry of the uploaded payload, expected to be a type dictionary
        types_manager (TypesManager): Manager used to assign the public_id and insert the CmdbType
        section_templates_manager (SectionTemplatesManager): Manager used by the repairs and the
                                                             SpecialType wiring
        request_user (CmdbUser): The user performing the import (its public_id becomes the author)
        ipam_locked (bool): Whether the IPAM feature is blocked, rejecting special-type entries

    Returns:
        str | None: An error message if the entry could not be imported, None on success
    """
    if not isinstance(type_entry, dict):
        # Everything below reads the entry as a Type document; without this an unusable entry would
        # reach the public_id assignment, burn a value off the counter and be reported as an
        # assignment failure instead of as what it is
        return TypeImportError.NOT_A_TYPE_ENTRY.value

    # The public_id is server-owned on this path, so the uploaded one goes before anything reads it
    strip_uploaded_public_id(type_entry)

    # Judged before anything is assigned, so a rejected entry does not consume a public_id
    # A role or a Field Rule on every Type covers the new one, as on POST /types/
    entry_error = unknown_field_class_error(type_entry, request_user) or prepare_create_entry(
        type_entry, types_manager, section_templates_manager, ipam_locked) \
        or scope_type_create_blocker(request_user, type_entry) or rule_type_create_blocker(request_user, type_entry)

    if entry_error:
        return entry_error

    try:
        type_entry[TypeSchemaKey.PUBLIC_ID.value] = types_manager.get_new_type_public_id()
        type_entry[TypeSchemaKey.CREATION_TIME.value] = datetime.now(timezone.utc)
        stamp_import_authorship(type_entry, request_user.public_id)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[create_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.PUBLIC_ID_ASSIGNMENT_FAILED.format(detail=err)

    # The alignment and system markers are server-owned: an uploaded one (an export of a type mid-save, or of a
    # system type) is not taken over
    type_entry[TypeSchemaKey.ALIGNMENT_PENDING.value] = False
    type_entry[TypeSchemaKey.SYSTEM_TYPE.value] = False

    try:
        new_type = CmdbType.from_data(type_entry)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[create_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.INVALID_TYPE_DATA.format(detail=err)

    try:
        # The id was reserved from the counter above - nothing to raise after the insert
        types_manager.insert_type(new_type, id_from_counter=True)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[create_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return insert_refusal_message(err, type_entry)

    try:
        apply_import_create_side_effects(types_manager, section_templates_manager, type_entry)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        # The Type itself is already stored, so this is reported as a follow-up failure, not as a
        # failed import - re-importing it would only create a duplicate
        LOGGER.error("[create_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.CREATE_SIDE_EFFECTS_FAILED.format(detail=err)

    return None


def update_type_from_entry(
    type_entry: Any,
    types_manager: TypesManager,
    section_templates_manager: SectionTemplatesManager,
    request_user: CmdbUser,
    ipam_locked: bool = False,
) -> str | None:
    """
    Updates a single existing CmdbType from one uploaded entry

    Replacing a type by import is an edit, not an authorship event: the importing user is recorded as
    the editor, while the stored author and creation time are preserved by keeping them out of the
    update payload. Everything else the upload carries replaces the stored value; ``active`` and
    ``selectable_as_parent`` keep the stored value when the entry leaves them out (``keep_omitted_type_flags``)

    The same rules and repairs as on the create path apply - an update replaces the fields and
    sections wholesale, so the replacement has to be as sound as a new type - plus the rules that
    need the stored type (`stored_type_update_blocker`), checked once it has been read

    A stored Type the caller's groups may not view is refused like every other bad entry - judged by the access
    rules; the upload's ``acl`` is not imported, the stored block stays

    The type is read before it is written: `apply_import_update_side_effects` needs the pre-update
    state to work out what changed, and that read doubles as the existence check (the update does not
    upsert, so an unknown public_id would otherwise match nothing and look like a success).
    Failures are reported rather than raised so the remaining entries of the batch are still processed

    Args:
        type_entry (Any): A single entry of the uploaded payload, expected to be a type dictionary
        types_manager (TypesManager): Manager used to write the update
        section_templates_manager (SectionTemplatesManager): Manager used by the repairs
        request_user (CmdbUser): The user performing the import (recorded as the editor)
        ipam_locked (bool): Whether the IPAM feature is blocked, rejecting special-type entries

    Returns:
        str | None: An error message if the entry could not be updated, None on success
    """
    if not isinstance(type_entry, dict):
        # Everything below reads the entry as a Type document; without this an unusable entry would
        # raise out of the batch loop instead of being reported like any other bad entry
        return TypeImportError.NOT_A_TYPE_ENTRY.value

    # Read first: the type has to exist before anything is judged or repaired, and both the guards
    # and the side effects need this pre-update state anyway
    old_type, read_error = read_type_to_update(type_entry, types_manager, request_user)

    if read_error:
        return read_error

    # Before the defaults of the create rules: a flag the entry leaves out keeps the stored value
    keep_omitted_type_flags(type_entry, old_type)

    entry_error = unknown_field_class_error(type_entry, request_user) or prepare_update_entry(
        type_entry, types_manager, section_templates_manager, ipam_locked)

    if entry_error:
        return entry_error

    try:
        stamp_import_edit(type_entry, request_user.public_id)
        update_type_instance = CmdbType.from_data(type_entry)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[update_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.INVALID_TYPE_DATA.format(detail=err)

    blocker = stored_type_update_blocker(request_user, old_type, update_type_instance, ipam_locked)

    if blocker:
        return blocker

    try:
        # The dropped global templates go out of the document before it is written, and the write sets the
        # alignment marker the follow-up clears
        removed_templates = compute_removed_global_templates(
            old_type, _templates_the_update_still_claims(section_templates_manager, old_type, type_entry),
        )
        update_payload = strip_removed_global_templates(
            build_import_update_payload(update_type_instance), removed_templates,
        )
        update_payload[TypeSchemaKey.ALIGNMENT_PENDING.value] = True
        update_result = types_manager.update_type(old_type.public_id, update_payload)

        if update_result.matched_count == 0:
            # Deleted between the read and the write
            return TypeImportError.TYPE_NOT_FOUND.format(public_id=old_type.public_id)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[update_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.UPDATE_FAILED.format(detail=err)

    try:
        apply_import_update_side_effects(request_user, types_manager, old_type)
    except TypesManagerAlignmentError as err:
        # The Type itself is written and carries alignment_pending: importing or saving it again finishes it
        return TypeImportError.UPDATE_SIDE_EFFECTS_FAILED.format(step=err.step, detail=err)
    except APP_HANDLED_DATABASE_ERRORS:
        raise
    except Exception as err:
        LOGGER.error("[update_type_from_entry] Exception: %s. Type: %s.", err, type(err), exc_info=True)
        return TypeImportError.UPDATE_SIDE_EFFECTS_FAILED.format(step=TypeImportError.UNKNOWN_STEP.value, detail=err)

    return None
