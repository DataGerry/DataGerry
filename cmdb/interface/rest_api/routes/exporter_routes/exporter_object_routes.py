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
Implementation of all API routes for CmdbObject exports

Exposes three endpoints under the `/export/object` mount: `GET /export/object/extensions` (the catalogue of
supported export formats), `GET /export/object/` (the actual object export) and
`GET /export/object/template/<type_id>` (a CmdbType's object-import template). The export format is resolved
and validated by `exporter_helper.resolve_export_format`, then dynamically loaded and driven by
`BaseExportWriter`, which streams the result back as a file download.

The template route is the one export that reads no CmdbObject at all: it answers a CSV holding only the
self-describing header row a user fills in (see `export_template_helper`), so its column layout comes
from the CmdbType rather than from exported data - and it is as readable as that CmdbType (403 otherwise).
"""
from logging import Logger, getLogger
from flask import abort, current_app
from werkzeug import Response

from cmdb.manager import TypesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.type_model.cmdb_type import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.framework.exporter.config.exporter_config import ExporterConfig
from cmdb.framework.exporter.export_filename_helper import build_object_template_filename
from cmdb.framework.exporter.export_template_helper import (
    build_object_template_header,
    type_has_template_fields,
)
from cmdb.framework.exporter.format.csv_export_format import CsvExportFormat
from cmdb.framework.exporter.writer.base_export_writer import BaseExportWriter
from cmdb.framework.exporter.writer.supported_exporter_extension import SupportedExporterExtension
from cmdb.framework.exporter.exporter_constants import EXPORT_FORMAT_MODULE_PREFIX
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses import DefaultResponse
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.rest_api.routes.exporter_routes.exporter_helper import resolve_export_format
from cmdb.interface.rest_api.routes.exporter_routes.exporter_constants import ExporterRight
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_helper import abort_unless_type_readable
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
from cmdb.utils import load_class, CONTENT_DISPOSITION_HEADER, attachment_disposition
from cmdb.models.access_model import AccessControlPermission

from cmdb.errors.security import AccessDeniedError
from cmdb.errors.exporter import ExporterError
from cmdb.errors.manager.objects_manager import ObjectsManagerIterationError
from cmdb.errors.manager.types_manager import TypesManagerGetError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

exporter_blueprint = APIBlueprint('exporter', __name__)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@exporter_blueprint.route('/extensions', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@exporter_blueprint.protect(auth=True, right=ExporterRight.OBJECT.value)
@handle_route_errors("while retrieving export file types")
def get_export_file_types(request_user: CmdbUser) -> Response:
    """
    Endpoint to retrieve the catalogue of the export formats a user can pick

    One entry per format, with the metadata the export menus draw it with (``ExporterExtensionKey``). Not in it:
    the view, which the user chooses per export (``?view=native|render`` on ``GET /export/object/``) and every format
    supports, and ZIP, which is a wrapper chosen with ``zip=true`` around a catalogue format - see
    ``SupportedExporterExtension``

    Returns:
        DefaultResponse: The catalogue - one metadata dict per pickable export format
    """
    return DefaultResponse(SupportedExporterExtension().convert_to()).make_response()


@exporter_blueprint.route('/', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@exporter_blueprint.protect(auth=True, right=ExporterRight.OBJECT.value)
@exporter_blueprint.parse_collection_parameters(view='native')
@handle_route_errors("while exporting Objects")
def export_objects(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    Export objects based on the provided parameters and the requesting user's permissions.

    This function handles the export of data objects in different formats (e.g., JSON, ZIP) based on the
    provided parameters. It first determines the export format class, loads it dynamically, and then processes
    the export according to the user's permissions and the current cloud mode setting. 

    Args:
        params (CollectionParameters): Parameters defining the export options and format
        request_user (CmdbUser): The user requesting the export, used for permission checks and database context

    Returns:
        Response: The export data in the chosen format (e.g., a JSON or ZIP file)

    Raises:
        400 Bad Request: If the requested export format is not supported, if the objects cannot be
            retrieved, or if the export cannot be produced as asked for - a CSV of a selection
            spanning several types, an unusable `metadata` override (an XML header entry that is no
            element name among them), a value an XML document cannot carry, or a Type whose field
            names would collide in a tabular column (every ExporterError)
        403 Forbidden: If the user is not permitted to read the objects being exported
        500 Internal Server Error: If the resolved export format module cannot be imported, or on any
            other unexpected error
    """
    # Resolves + validates the format (aborts 400 on an unsupported one) before any DB work
    export_format = resolve_export_format(params.optional)

    try:
        _config = ExporterConfig(parameters=params, options=params.optional)
        exporter_class = load_class(f'{EXPORT_FORMAT_MODULE_PREFIX}{export_format}')()

        # The caller's tenant in cloud mode (refused when it names none), the configured database otherwise
        db_name: str | None = ManagerProvider.tenant_database(request_user)

        exporter = BaseExportWriter(exporter_class, _config)

        exporter.from_database(current_app.database_manager, request_user, AccessControlPermission.READ, db_name)

        return exporter.export()
    except AccessDeniedError as err:
        LOGGER.error("[export_objects] AccessDeniedError: %s", err)
        abort(403, "No permission to export the Objects!")
    except ObjectsManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[export_objects] ObjectsManagerIterationError: %s", err, exc_info=True)
        abort_on_iteration_error(err, "Failed to retrieve the Objects to export!")
    except ExporterError as err:
        # The export cannot be produced as asked for (mixed types in a CSV, an unusable metadata
        # override, a value XML cannot carry, colliding column names)
        LOGGER.error("[export_objects] ExporterError: %s", err)
        abort(400, str(err))
    except ModuleNotFoundError as err:
        LOGGER.error("[export_objects] ModuleNotFoundError: %s", err, exc_info=True)
        abort(500, f"Module not found for export format: {export_format}!")


@exporter_blueprint.route('/template/<int:type_id>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@exporter_blueprint.protect(auth=True, right=ExporterRight.OBJECT.value)
@handle_route_errors("while creating the import template for Type with ID: {type_id}")
def export_object_import_template(type_id: int, request_user: CmdbUser) -> Response:
    """
    Returns the object-import template of a CmdbType as a CSV holding only its header row

    Each column is self-describing - `<Field label> [MDS-<Section label>] [<field name>]` - and the column
    order mirrors an object CSV export of the same type, so a filled-in template is the same document an
    export produces. No CmdbObject is read.

    Args:
        type_id (int): public_id of the CmdbType to build the template for
        request_user (CmdbUser): The user requesting the template

    Returns:
        Response: The template as a CSV file download

    Raises:
        HTTPException: 404 when the CmdbType does not exist, 403 when the caller may not read it, 400 when it
                       declares no field to fill in or could not be retrieved, 500 on an unexpected failure
    """
    try:
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)

        type_instance: CmdbType | None = types_manager.get_type_instance(type_id)

        if not type_instance:
            abort(404, f"The Type with ID:{type_id} was not found!")

        # The header is the Type's field layout, so it is as readable as the Type itself
        abort_unless_type_readable(type_instance, request_user)

        # A type may legitimately declare no field at all - a `uses_ports` Type whose whole content is
        # its ports is the known case - and then the template would hold nothing but the two identity
        # columns, which is not a document anyone can fill in. Refused rather than answered with it
        if not type_has_template_fields(type_instance):
            abort(400, f"The Type with ID: {type_id} declares no fields, so there is nothing an import "
                       f"template could ask for!")

        header: list[str] = build_object_template_header(type_instance)
        # Written through the CSV format itself, so a template and an export share one CSV writer
        template_content = CsvExportFormat().csv_writer(header, [])
        filename: str = build_object_template_filename(type_instance.label, CsvExportFormat.FILE_EXTENSION)

        return Response(
            template_content,
            mimetype=CsvExportFormat.MIME_TYPE,
            headers={
                # Quoted for the same reason as the object export: the name carries a type label, and an
                # unquoted header value cannot hold a separator
                CONTENT_DISPOSITION_HEADER: attachment_disposition(filename)
            }
        )
    except TypesManagerGetError as err:
        LOGGER.error("[export_object_import_template] TypesManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the Type with ID: {type_id} from the database!")
