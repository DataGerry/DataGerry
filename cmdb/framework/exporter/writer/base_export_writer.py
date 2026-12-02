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
Implementation of BaseExportWriter
"""
from logging import Logger, getLogger
from flask import Response

from cmdb.utils import CONTENT_DISPOSITION_HEADER, attachment_disposition
from cmdb.database import MongoDatabaseManager
from cmdb.database.database_constants import LONG_QUERY_TIME_LIMIT_MS
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager import ObjectsManager
from cmdb.manager.locations_manager import LocationsManager

from cmdb.models.user_model import CmdbUser
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.framework.rendering.render_list import RenderList
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.models.access_model import AccessControlPermission
from cmdb.framework.exporter.config.exporter_config import ExporterConfig
from cmdb.framework.exporter.format.base_exporter_format import BaseExporterFormat, TYPE_INFO_NAME_KEY
from cmdb.framework.exporter.exporter_constants import ExporterOptionKey
from cmdb.framework.exporter.export_filename_helper import build_object_export_filename
from cmdb.framework.location_names import readable_location_names

from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.locations_manager import LocationsManagerGetError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                               BaseExportWriter - CLASS                                               #
# -------------------------------------------------------------------------------------------------------------------- #
class BaseExportWriter:
    """
    Drives an object export: fetches + renders the objects from the database, then serializes them
    through a chosen export format into a downloadable Flask Response
    """

    def __init__(self, export_format: BaseExporterFormat, export_config: ExporterConfig) -> None:
        """
        Initialises the BaseExportWriter

        Args:
            export_format (BaseExporterFormat): The format in which data will be exported (CSV, JSON, XLSX, XML)
            export_config (ExporterConfig): Configuration parameters such as filters or zip settings
        """
        self.export_format: BaseExporterFormat = export_format
        self.export_config: ExporterConfig = export_config
        self.data: list[RenderResult] = []  #Storage for exportable data
        # Kept from `from_database` so a human-readable export can resolve location names (the format
        # classes have no database access)
        self._dbm: MongoDatabaseManager | None = None
        self._db_name: str | None = None
        self._user: CmdbUser | None = None


    def from_database(
            self,
            dbm: MongoDatabaseManager,
            user: CmdbUser,
            permission: AccessControlPermission,
            db_name: str | None = None
        ) -> None:
        """
        Retrieves the objects matching the export filter and renders them for export

        The objects are fetched (honouring the configured filter / sort / order and the user's ACL
        permission) and rendered into `self.data` ready for the export format to serialize.

        Args:
            dbm (MongoDatabaseManager): The database manager instance
            user (CmdbUser): The user requesting the data
            permission (AccessControlPermission): The access permission enforced while fetching objects
            db_name (str | None): Target database name (cloud mode); None uses the default database
        """
        self._dbm = dbm
        self._db_name = db_name
        self._user = user

        objects_manager = ObjectsManager(dbm, db_name)
        export_params = self.export_config.parameters

        # An export reads every matching object: it runs under the long budget, not a list page's
        builder_params = BuilderParameters(
            criteria=export_params.filter,
            sort=export_params.sort,
            order=export_params.order,
            time_limit_ms=LONG_QUERY_TIME_LIMIT_MS,
        )

        # Fetch objects from the database
        objects: list[CmdbObject] = objects_manager.iterate(builder_params, user, permission).results

        # Process and store exportable data
        self.data = RenderList(objects, user, True).render_result_list(raw=False)


    def export(self) -> Response:
        """
        Exports the collected data in the specified format and returns a Flask Response

        Returns:
            Response: A Flask Response object containing the exported data
        """
        conf_option = self.export_config.options
        # Requested AND honoured: a format writing the same file either way is no presentation export
        human_readable: bool = self.export_format.honours_human_readable(conf_option)

        # A human-readable export needs location field values resolved to names; the format classes have
        # no database access, so resolve the {public_id: name} map here and pass it through the options
        if human_readable:
            conf_option = {**(conf_option or {}),
                           ExporterOptionKey.LOCATION_NAMES.value: self._resolve_location_names()}

        # Generate the export content
        export_content = self.export_format.export(self.data, conf_option)

        file_extension = self.export_format.__class__.FILE_EXTENSION
        mimetype = self.export_format.__class__.MIME_TYPE

        # The filename names what was exported, so it is derived from the RENDERED objects (the export
        # config only carries a raw filter, which says nothing about the types it matched)
        filename: str = build_object_export_filename(
            self._exported_type_names(), file_extension, human_readable,
        )

        return Response(
            export_content,
            mimetype=mimetype,
            headers={
                # Quoted: the name now carries a type name, and an unquoted header value cannot hold a
                # separator. sanitize_filename_part keeps the value ASCII, so no filename* is needed
                CONTENT_DISPOSITION_HEADER: attachment_disposition(filename)
            }
        )


    def _exported_type_names(self) -> list[str]:
        """
        Collects the distinct CmdbType names of the objects being exported

        Read off the rendered data rather than the export config: the config carries the raw object
        filter, which does not say which types it ended up matching. The order follows first appearance
        so a single-type export always yields that one name

        Returns:
            list[str]: The distinct type names, empty when the export matched no object
        """
        type_names: list[str] = []

        for render_result in self.data:
            # getattr, not attribute access: naming the file must never be able to fail an export whose
            # content is already serialised
            type_name = (getattr(render_result, 'type_information', None) or {}).get(TYPE_INFO_NAME_KEY)

            if type_name and type_name not in type_names:
                type_names.append(type_name)

        return type_names


    def _resolve_location_names(self) -> dict[int, str]:
        """
        Resolves the names of every location referenced by a location field across the export data

        Collects the location public_ids from all location-typed fields and looks up their
        ``CmdbLocation.name`` (the label shown in the location tree) in a single query - only of the nodes the
        exporting user may see (``readable_location_names``: a node whose object, or an object above it, is hidden is
        left out, its cell empty). A lookup failure is logged and degrades to an empty map so it never fails the
        export.

        Returns:
            dict[int, str]: A `{location public_id: location name}` map (empty when there are no locations)
        """
        location_ids = {
            field.get(FieldKey.VALUE.value)
            for obj in self.data
            for field in obj.fields
            if field.get(FieldKey.TYPE.value) == FieldType.LOCATION.value
            and field.get(FieldKey.VALUE.value) not in (None, '')
        }

        if not location_ids:
            return {}

        try:
            locations_manager = LocationsManager(self._dbm, self._db_name)

            # A node hidden from the exporting user (its object or one above it) is left out - its cell stays empty
            return readable_location_names(locations_manager, list(location_ids), self._user)
        except (LocationsManagerGetError, BaseManagerGetError) as err:
            # Closed either way: an unreadable name or access rule leaves the cells empty, never names a hidden node
            LOGGER.error("[_resolve_location_names] Could not resolve location names: %s", err)

            return {}
