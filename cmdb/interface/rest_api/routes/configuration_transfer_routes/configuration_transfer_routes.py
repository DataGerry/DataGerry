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
Implementation of the configuration transfer routes

    - ``POST /export/configuration``: the user-defined configuration as one JSON file - every type,
      category, user section template and relation with its public_id, each component's counter, stamped with the
      database's updater version (``cmdb.framework.configuration_transfer``). The body names the export (written to
      the file's ``information`` with the DataGerry release and the entries per component) and may choose the
      download's filename. Behind ``base.system.export``
    - ``POST /import/configuration``: writes an exported file into a reset system - every public_id and
      counter as exported, an ``acl`` an older file's types carry dropped, the importing user as author; the
      predefined section templates re-seeded and every type's copies of them reconciled, every user's settings
      cleared. A file of an older version is migrated with the real updaters first. Judged completely before
      anything is written (one 400 listing every problem), and all or nothing
    - ``POST /import/configuration/preview``: what the import would say about an uploaded file, writing
      nothing - the file's ``information`` (to show the user), the collections a reset would still have to clear,
      every problem the import would name, and whether it would run. An older file is migrated in a temporary
      database for it, as for the import
    - ``POST /configuration_transfer/reset``: clears a system for an import - every type, category, user section
      template and relation, and everything that depends on them (objects and their logs, relations, locations,
      ports, racks, object groups, reports, webhooks, CI-Explorer profiles, DocAPI templates, object attachments,
      ISMS risk assessments, every user's settings). Counters are set back, the start assistant may run again. What
      stays is listed in ``cmdb.framework.configuration_transfer.reset_scope``

The reset, the import and its preview ask for the master right ``base.*`` (``CONFIGURATION_TRANSFER_RIGHT``) - any
user whose group holds it, the admin group by default. On the cloud API-key channel they ask for the ``SUPER_ADMIN``
level, the export for ``ADMIN``. Only the reset asks for a typed confirmation in the body; the import and its preview
read the uploaded file alone. The reset cannot be undone; it is re-run safe instead - a reset that fails midway is
finished by running it again
"""
from logging import Logger, getLogger
from typing import Any

from flask import abort, request
from werkzeug import Response

from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager import FieldRulesManager, ScopeRolesManager, SettingsManager, TypesManager
from cmdb.models.access_model import HistorySource, ScopeRoleKey
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import pull_types_with_history
from cmdb.models.cmdb_dao import CmdbDAO
from cmdb.models.user_model import CmdbUser
from cmdb.framework.config_item_sync import handle_sync_config_item_count
from cmdb.framework.access_engine import forget_grants
from cmdb.framework.configuration_transfer import (
    activated_acl_count,
    export_configuration,
    read_database_version,
    run_reset,
)

from cmdb.interface.request_limits_constants import RequestSizeLimit
from cmdb.interface.route_utils import accepts_upload, handle_route_errors, insert_request_user, verify_api_access
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.rest_api.responses import DefaultResponse
from cmdb.interface.rest_api.routes.start_assistant_routes.start_assistant_constants import (
    START_ASSISTANT_SETTINGS_SECTION,
)
from cmdb.interface.rest_api.routes.configuration_transfer_routes.configuration_transfer_helper import (
    build_configuration_export_response,
    build_transfer_components,
    configuration_lock,
    read_uploaded_transfer_file,
)
from cmdb.interface.rest_api.routes.configuration_transfer_routes.configuration_import_runner import (
    import_transfer_document,
    preview_transfer_document,
)
from cmdb.interface.rest_api.routes.configuration_transfer_routes.configuration_transfer_route_constants import (
    CONFIGURATION_EXPORT_RIGHT,
    CONFIGURATION_TRANSFER_RIGHT,
    EXPORT_FAILED_MESSAGE,
    EXPORT_REQUEST_SCHEMA,
    ExportRequestKey,
    IMPORT_FAILED_MESSAGE,
    NO_DB_VERSION_MESSAGE,
    PREVIEW_FAILED_MESSAGE,
    ImportResponseKey,
    RESET_REQUEST_SCHEMA,
    RESET_FAILED_MESSAGE,
    ResetResponseKey,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# One blueprint per prefix: the export under /export/configuration, the import and its preview under
# /import/configuration, the reset - neither an import nor an export - under /configuration_transfer
configuration_export_blueprint = APIBlueprint('configuration_export', __name__)
configuration_import_blueprint = APIBlueprint('configuration_import', __name__)
configuration_transfer_blueprint = APIBlueprint('configuration_transfer', __name__)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@configuration_export_blueprint.route('', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@configuration_export_blueprint.protect(auth=True, right=CONFIGURATION_EXPORT_RIGHT)
@configuration_export_blueprint.validate(EXPORT_REQUEST_SCHEMA)
@handle_route_errors(EXPORT_FAILED_MESSAGE)
def export_configuration_file(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    Exports the user-defined configuration as a downloadable JSON file

    Every registered component writes its section - the documents as stored (without `_id`), in public_id order,
    and its counter. A CmdbType carries no ``acl``; one an older file carries is dropped by the import. The file is
    stamped with the database's updater version, read strictly: without a valid one no importable file can be
    produced. Its `information` carries the body's name and description, the DataGerry release and the entries per
    component; its `meta` is written empty, to be filled in by hand for a best-practice model. A POST although
    nothing is written: the export takes a body

    Args:
        data (dict[str, Any]): The validated body - `name` (non-blank), `description` ('' when absent), `filename`
                               (None when absent; cleaned, and the generated name when nothing usable is left)
        request_user (CmdbUser): The requesting user, whose tenant is exported

    Raises:
        HTTPException: 403 without ``base.system.export``, 400 for a body that does not fit the schema, 500 when the
                       database records no valid version or a component could not be read

    Returns:
        Response: The transfer file as a JSON attachment
    """
    settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, request_user)
    db_version: int | None = read_database_version(settings_manager)

    if db_version is None:
        abort(500, NO_DB_VERSION_MESSAGE)

    transfer_file: dict[str, Any] = export_configuration(build_transfer_components(request_user), db_version,
                                                         data[ExportRequestKey.NAME.value],
                                                         data[ExportRequestKey.DESCRIPTION.value])

    return build_configuration_export_response(transfer_file, db_version, data[ExportRequestKey.FILENAME.value])

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

@configuration_import_blueprint.route('', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@configuration_import_blueprint.protect(auth=True, right=CONFIGURATION_TRANSFER_RIGHT)
@accepts_upload(RequestSizeLimit.UPLOAD_MAX_CONTENT_LENGTH)
@handle_route_errors(IMPORT_FAILED_MESSAGE)
def import_configuration_file(request_user: CmdbUser) -> Response:
    """
    Imports an exported configuration into a reset system

    Behind the master right ``base.*``; the upload is decoded (400). Everything after it is ``import_transfer_document``
    - the pipeline a best-practice model of the start assistant runs through too, its docstring lists the order: the
    system must be reset, the file is judged completely and migrated when older, and every write runs on one ledger,
    so nothing is written before the last step and a failure undoes them all

    Args:
        request_user (CmdbUser): The importing user, whose tenant database the file is imported into and who becomes
                                 the author of every imported document

    Raises:
        HTTPException: 403 without ``base.*``, 400 for a missing or undecodable file (an unreadable extended-JSON
                       value included) or one nested deeper than ``MAX_JSON_UPLOAD_DEPTH``, a system that is not
                       reset, a file of a newer version or a file with problems, 500 when the database records no
                       version, the migration failed or a write failed (undone - or, when the undo could not finish,
                       naming what is left)

    Returns:
        Response: The number of documents imported per component, and how many of the file's Types carried an
            activated ``acl`` - every imported Type stores the default block, access is set under the access rules
    """
    transfer_file: Any = read_uploaded_transfer_file(request)
    imported: dict[str, int] = import_transfer_document(transfer_file, request_user)

    return DefaultResponse({ImportResponseKey.IMPORTED.value: imported,
                            ImportResponseKey.ACCESS_NOT_IMPORTED.value: activated_acl_count(transfer_file)}
                           ).make_response()

@configuration_import_blueprint.route('/preview', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@configuration_import_blueprint.protect(auth=True, right=CONFIGURATION_TRANSFER_RIGHT)
@accepts_upload(RequestSizeLimit.UPLOAD_MAX_CONTENT_LENGTH)
@handle_route_errors(PREVIEW_FAILED_MESSAGE)
def preview_configuration_file(request_user: CmdbUser) -> Response:
    """
    Answers what importing an uploaded transfer file would say, writing nothing to the system

    Same rights and upload as the import; the upload is decoded (400). Everything after it is
    ``preview_transfer_document``: the same judgement the import runs (``judge_transfer_document``) - an older file
    migrated in a temporary database included - but its refusals are answered instead of raised, the reset blockers
    and the file's problems together

    Args:
        request_user (CmdbUser): The importing user, whose tenant database the file is judged against

    Raises:
        HTTPException: 403 without ``base.*``, 400 for a missing or undecodable file (an unreadable extended-JSON
                       value included) or one nested deeper than ``MAX_JSON_UPLOAD_DEPTH``, 500 when the database
                       records no version or the migration failed

    Returns:
        Response: ``{information, reset_blockers, problems, importable}`` (``PreviewResponseKey``)
    """
    preview: dict[str, Any] = preview_transfer_document(read_uploaded_transfer_file(request), request_user)

    return DefaultResponse(preview).make_response()

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@configuration_transfer_blueprint.route('/reset', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@configuration_transfer_blueprint.protect(auth=True, right=CONFIGURATION_TRANSFER_RIGHT)
@configuration_transfer_blueprint.validate(RESET_REQUEST_SCHEMA)
@handle_route_errors(RESET_FAILED_MESSAGE)
def reset_configuration(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    Clears the configuration and everything depending on it, so an exported file can be imported

    Walks the reset list in order (dependents first, the type definitions last) - the default person Types a migration
    stored go with every Type and every person object, and are not stored again - then takes the gone Types' ids out
    of the scope roles (the access rules themselves stay, like the user groups), then removes the
    start assistant's decision - last, so a failed reset does not offer the assistant on a system that still has its
    types. Both run inside the configuration lock (``configuration_lock``), which every import takes too: a reset is
    refused (400) while an import or another reset of the same database runs, and an import while it runs. The reset
    deletes every CmdbObject, so the ConfigItem count is reported afterwards - also when a step failed, since what was
    already deleted stays deleted (hosted cloud only, best-effort: it never changes the answer)

    Args:
        data (dict[str, Any]): The validated body - `confirm` is the typed confirmation; its value is all the schema
                               asks for, so nothing else is read from it
        request_user (CmdbUser): The resetting user, whose tenant database is reset

    Raises:
        HTTPException: 403 without ``base.*``, 400 without the confirmation or while another import or reset holds
                       the configuration lock, 500 when a
                       step fails (the reset is then finished by running it again)

    Returns:
        Response: The number of documents deleted per collection
    """
    del data
    types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    settings_manager: SettingsManager = ManagerProvider.get_manager(ManagerType.SETTINGS, request_user)
    scope_roles_manager: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    field_rules_manager: FieldRulesManager = ManagerProvider.get_manager(ManagerType.FIELD_RULES, request_user)

    with configuration_lock(request_user):
        try:
            deleted: dict[str, int] = run_reset(types_manager)
            # The Types are gone past the Type delete: the scope roles keep only the ids still stored
            stored_type_ids: list[int] = types_manager.get_distinct(CmdbDAO.PUBLIC_ID_KEY, {})
            # So do the Field Rules - a rule left with no Type stays and runs nowhere; each change is recorded in the
            # access change history
            _pull_missing_types(request_user, stored_type_ids, scope_roles_manager, field_rules_manager)
            forget_grants()
            settings_manager.delete_section(START_ASSISTANT_SETTINGS_SECTION)
        finally:
            handle_sync_config_item_count(request_user)

    LOGGER.warning("[reset_configuration] The configuration was reset by user %s: %s",
                   request_user.public_id, deleted)

    return DefaultResponse({ResetResponseKey.DELETED.value: deleted}).make_response()


def _pull_missing_types(request_user: CmdbUser, stored_type_ids: list[int], scope_roles_manager: ScopeRolesManager,
                        field_rules_manager: FieldRulesManager) -> None:
    """
    Takes the Type ids no longer stored out of the scope roles and Field Rules, each change in the access history

    Args:
        request_user (CmdbUser): Who reset the configuration
        stored_type_ids (list[int]): The Types still stored
        scope_roles_manager (ScopeRolesManager): The scope roles
        field_rules_manager (FieldRulesManager): The Field Rules

    Raises:
        BaseManagerGetError | BaseManagerUpdateError: When a read or the pull fails
    """
    stored: set[int] = set(stored_type_ids)

    def stale(documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [document for document in documents if isinstance(document.get(ScopeRoleKey.TYPES.value), list)
                and set(document[ScopeRoleKey.TYPES.value]) - stored]

    pull_types_with_history(
        request_user, HistorySource.CONFIGURATION_RESET,
        lambda type_ids: [type_id for type_id in type_ids if type_id in stored],
        stale(scope_roles_manager.all_roles()), stale(field_rules_manager.all_rules()),
        lambda: (scope_roles_manager.pull_missing_types(stored_type_ids),
                 field_rules_manager.pull_missing_types(stored_type_ids)))
    # The request's access grants are stale now
    forget_grants()
