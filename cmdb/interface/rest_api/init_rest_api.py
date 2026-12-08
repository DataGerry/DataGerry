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
Builds the REST API Flask application and wires all blueprints, error handlers, URL converters
and startup hooks into it

This module is the entry point used by the WSGI dispatcher (``cmdb.interface.dispatcher_middleware``)
to mount the ``/rest`` sub-application. ``create_rest_api`` is the single public factory; it
constructs a ``BaseCmdbApp``, applies the mode-specific Flask config (DEBUG / TESTING / production),
enables CORS, registers the regex URL converter, all blueprints and the HTTP error handlers, and -
outside TESTING - kicks off the appropriate startup routine for the current cloud / local / on-prem
mode (collection validation followed by pending database updates).

In cloud mode the routine walks every tenant database (``execute_update_checks``) and sets a failing
tenant aside instead of failing the process: the app records it in ``unavailable_tenants`` and answers its
requests 503 (``cmdb.interface.tenant_availability``) while every other tenant is served
"""
from logging import Logger, getLogger
from typing import Iterable
import sys

from flask import Blueprint
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from cmdb.database import MongoDatabaseManager
from cmdb.database.database_services import (
    get_db_names_from_service_portal,
    bring_database_up_to_date,
)

import cmdb
from cmdb.interface.cmdb_app import BaseCmdbApp
from cmdb.interface.config import app_config, config_name_for_mode
from cmdb.interface.custom_converters import RegexConverter
from cmdb.framework.person_sync.sync_hooks import register_sync_events_builder
from cmdb.interface.rest_api.routes.user_management_routes.person_sync_events_helper import build_sync_events
from cmdb.interface.rest_api.routes.cmdb_license.license_guard import gate_blueprint
from cmdb.interface.rest_api.responses.error_handlers import (
    database_connection_failed,
    database_locked,
    database_unavailable,
    http_exception,
)

from cmdb.manager.system_manager.system_config_reader import SystemConfigReader
from cmdb.utils import CONTENT_DISPOSITION_HEADER
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_field_warnings import FIELD_WARNINGS_HEADER
from cmdb.database.mongo_error_helper import is_database_outage
from cmdb.errors.database import DatabaseConnectionError, DocumentLockTimeoutError, DocumentNetworkError
from cmdb.errors.updater import TenantUpdatesFailedError
from cmdb.security.license.license_constants import LicenseFeature
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

#: Where DispatcherMiddleware mounts this app (see `cmdb.interface.gunicorn`). Flask reads
#: APPLICATION_ROOT for SERVER_NAME-based URL building and as the session-cookie path default
REST_APPLICATION_ROOT: str = '/rest/'

#: A blueprint and the URL prefix it is mounted at
BlueprintMount = tuple[Blueprint, str]

# -------------------------------------------------------------------------------------------------------------------- #


def create_rest_api(database_manager: MongoDatabaseManager) -> BaseCmdbApp:
    """
    Builds and returns the fully configured REST API Flask application

    Constructs a ``BaseCmdbApp`` bound to the given database manager, picks the Flask config
    profile based on ``cmdb.__MODE__`` (DEBUG, TESTING, or production), enables CORS, registers
    URL converters, blueprints and error handlers, and - unless running under TESTING - executes
    the mode-appropriate setup routine (on-prem setup, cloud update checks, or local-mode update
    checks). A failure inside that startup routine is logged and terminates the process via
    ``sys.exit(1)``; the supervising ``ProcessManager`` then shuts the whole application down rather
    than bring up an incompletely-initialised API.

    **In cloud mode one tenant cannot stop the others.** A tenant database that fails its validation
    or update is recorded in ``app.unavailable_tenants`` and answered 503 until the next start, while
    every other tenant is served (``execute_update_checks``). Startup still fails for everyone when
    the failure is not a tenant's: the database server is unreachable, the service portal cannot list
    the tenants, or every tenant failed

    **CORS is unrestricted.** Only ``expose_headers`` is configured - ``X-API-Version``,
    ``X-Total-Count`` and ``Content-Disposition``, the last so a cross-origin frontend can read the
    filename an export route sent - and flask-cors' defaults apply for everything else, so any origin
    may call the API with any of the standard methods. That is not a session-riding hole - DataGerry
    authenticates with a Bearer JWT in a header rather than a cookie, and ``supports_credentials``
    stays False, so a foreign origin has no token to ride - but it does mean an operator cannot
    restrict origins for a hardened deployment

    Args:
        database_manager (MongoDatabaseManager): Manager that owns the MongoDB connection
            used by every blueprint and by the startup routines

    Returns:
        BaseCmdbApp: The ready-to-serve Flask application

    Raises:
        SystemExit: When the startup routine fails outside TESTING mode
    """
    app = BaseCmdbApp(__name__, database_manager=database_manager, static_folder=None)
    app.url_map.strict_slashes = True

    # Import App Extensions
    # `Content-Disposition` carries the download filename every export route builds
    # (cmdb.framework.exporter.export_filename_helper). A browser can only read a response header that
    # is exposed, so without it a cross-origin frontend - which is exactly the `ng serve` setup the
    # Angular app is developed in - reads none and falls back to naming downloads itself.
    # `X-Field-Warnings` carries an object write's required-field warnings - the only place a create
    # (which answers its bare id) reports them
    CORS(app=app, expose_headers=['X-API-Version', 'X-Total-Count', CONTENT_DISPOSITION_HEADER,
                                  FIELD_WARNINGS_HEADER])

    app.config.from_object(app_config[config_name_for_mode(cmdb.__MODE__)])

    # Error bodies go through Flask's own JSON provider, which pretty-prints whenever DEBUG is on - and the
    # development and testing configs set it. Compact always, so an error answers in the same encoding as
    # every success body (DEFAULT_JSON_INDENT)
    app.json.compact = True

    # The mount point belongs to whoever knows it. DispatcherMiddleware mounts this app at /rest,
    # so it is set here rather than on the shared Config class - where it also reached the SPA host,
    # which is mounted at /
    app.config['APPLICATION_ROOT'] = REST_APPLICATION_ROOT

    with app.app_context():
        register_converters(app)
        register_error_pages(app)
        register_blueprints(app)

        # A user written outside the user management routes (an LDAP sign-in) is synced with the same change logs
        register_sync_events_builder(build_sync_events)

        if cmdb.__MODE__ != 'TESTING':
            try:
                LOGGER.info("Starting DataGerry Routine!")

                if not cmdb.__CLOUD_MODE__:
                    start_datagerry_setup(database_manager)
                elif not cmdb.__LOCAL_MODE__:
                    app.unavailable_tenants = execute_update_checks(database_manager)
                else:
                    app.unavailable_tenants = execute_update_checks(database_manager, local_mode=True)
            except Exception as err:
                LOGGER.error(
                    "Initialisation of DataGerry failed. Exception: %s. Type: %s", err, type(err), exc_info=True
                )
                sys.exit(1)

    return app


def register_converters(app: BaseCmdbApp) -> None:
    """
    Registers the ``regex`` URL converter on the Flask app's URL map

    The converter lets route patterns embed an arbitrary Python regex, e.g.
    ``/<regex("[a-z0-9]{8}"):token>``. It is consumed by blueprints that need parameter
    validation beyond what Werkzeug's built-in converters offer

    Args:
        app (BaseCmdbApp): The Flask app whose URL map is being extended
    """
    app.url_map.converters['regex'] = RegexConverter


def register_blueprints(app: BaseCmdbApp) -> None:
    """
    Mounts every feature-area blueprint on the Flask app with its URL prefix

    **Every mount point is declared in this file**, so it is the single source of truth for the URL map:
    one helper per domain, each importing the blueprints it mounts. The imports are local to keep module
    import time low and to break import cycles between the blueprints and the manager layer. The URL
    prefixes (``/objects``, ``/isms/risks``, ``/ipam/subnet``, ...) are the frontend's contract. Four
    blueprints also carry a ``url_prefix`` on their own ``APIBlueprint(...)`` constructor; the value
    passed here is identical and takes precedence, so the prefix is readable without opening the route
    module. ``connection_routes`` is the one blueprint mounted at the ``/rest`` root and takes no prefix.

    **A licensed group is listed once.** ``_register_gated`` gates each blueprint of a group behind its
    feature and then registers it, so a blueprint cannot be mounted without the gate its group carries -
    and the gate is always attached before the registration, which is the order Flask requires
    (``gate_blueprint`` adds a ``before_request`` hook, and Flask refuses - ``AssertionError`` - a setup
    method on a blueprint that is already registered). The licensed groups are ISMS (with the shared
    object-group / person / person-group entities), IPAM (with the rack and port surfaces) and OpenCelium
    Automations; the config-file routes and OpenCelium's own licence routes are mounted ungated, each
    route carrying the licence it needs. Each group's blueprints come from one function
    (``isms_licensed_mounts`` / ``ipam_licensed_mounts`` / ``automations_licensed_mounts``), and
    ``licensed_blueprint_groups`` answers all three by feature - the same tuples the registration uses, readable
    without building an app

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    _register_core(app)
    _register_framework(app)
    _register_documents_and_ai(app)
    _register_relations(app)
    _register_user_management(app)
    _register_access(app)
    _register_import_export(app)
    _register_reports_and_webhooks(app)
    _register_isms(app)
    _register_ipam_racks_and_ports(app)
    _register_open_celium(app)


def _register_gated(app: BaseCmdbApp, feature: LicenseFeature, mounts: Iterable[BlueprintMount]) -> None:
    """
    Gates every blueprint of a licensed group behind its feature, then registers it

    One list drives both steps, so no blueprint of the group is served without its gate, and each gate is
    attached before its blueprint is registered (Flask raises ``AssertionError`` the other way round)

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
        feature (LicenseFeature): The licence feature every route of the group requires on premise
        mounts (Iterable[BlueprintMount]): The group's blueprints with the prefix each is mounted at
    """
    for blueprint, url_prefix in mounts:
        gate_blueprint(blueprint, feature)
        app.register_blueprint(blueprint, url_prefix=url_prefix)


def _register_core(app: BaseCmdbApp) -> None:
    """
    Mounts the platform routes: authentication, the /rest root probe, settings, licences and the cloud setup

    The ``/setup`` routes are registered in cloud mode ONLY, and the registration is the whole guard. They
    exist for the DataGerry Service Portal to tear down a tenant - drop its database, evict it from the user
    cache - and an on-premise installation has no portal, no subscriptions and nothing to tear down. They
    carry no ``insert_request_user`` and no ``.protect``; their only decorator is ``verify_api_access``,
    which returns immediately outside cloud mode, so registering them on premise would publish an
    UNAUTHENTICATED ``DELETE /rest/setup/subscriptions?database=<name>`` that drops any database on the
    cluster

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.auth_routes import auth_blueprint
    from cmdb.interface.rest_api.routes.setup_routes.setup_routes import setup_blueprint
    from cmdb.interface.rest_api.routes.connection import connection_routes
    from cmdb.interface.rest_api.routes.settings_routes.date_routes import date_blueprint
    from cmdb.interface.rest_api.routes.settings_routes.system_routes import system_blueprint
    from cmdb.interface.rest_api.routes.cmdb_license import license_activation_blueprint, license_blueprint

    app.register_blueprint(auth_blueprint, url_prefix='/auth')

    if cmdb.__CLOUD_MODE__:
        app.register_blueprint(setup_blueprint, url_prefix='/setup')

    # Mounted at the /rest root itself: '/' is the frontend's connection probe and '/frontend_init' its
    # runtime config, so this blueprint carries no prefix
    app.register_blueprint(connection_routes)
    app.register_blueprint(date_blueprint, url_prefix='/date')
    app.register_blueprint(system_blueprint, url_prefix='/settings/system')

    for license_routes in (license_activation_blueprint, license_blueprint):
        app.register_blueprint(license_routes, url_prefix='/license')


def _register_framework(app: BaseCmdbApp) -> None:
    """
    Mounts the CMDB core: objects, types, categories, locations, section templates, options, search and logs

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes import framework_routes
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_routes import objects_blueprint
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_person_groups_routes import (
        object_person_groups_blueprint,
    )
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_routes import types_blueprint
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.special_type_routes import special_types_blueprint
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_categories.categories_routes import categories_blueprint
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_routes import location_blueprint
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_section_templates.section_template_routes import (
        section_template_blueprint,
    )
    from cmdb.interface.rest_api.routes.framework_routes.search_routes import search_blueprint
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs import logs_blueprint

    app.register_blueprint(objects_blueprint, url_prefix='/objects')
    app.register_blueprint(object_person_groups_blueprint, url_prefix='/objects')
    app.register_blueprint(types_blueprint, url_prefix='/types')
    app.register_blueprint(special_types_blueprint, url_prefix='/special_types')
    app.register_blueprint(categories_blueprint, url_prefix='/categories')
    app.register_blueprint(location_blueprint, url_prefix='/locations')
    app.register_blueprint(section_template_blueprint, url_prefix='/section_templates')
    app.register_blueprint(framework_routes.extendable_option_blueprint, url_prefix='/extendable_options')
    app.register_blueprint(search_blueprint, url_prefix='/search')
    app.register_blueprint(logs_blueprint, url_prefix='/logs')


def _register_documents_and_ai(app: BaseCmdbApp) -> None:
    """
    Mounts the document generator (DocAPI templates and rendered documents, all under ``/docapi``), the media
    library, the start assistant and the AI text assistant

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.framework_routes.cmdb_docapi_templates.docapi_template_routes import (
        docapi_blueprint,
    )
    from cmdb.interface.rest_api.routes.media_library_routes.media_file_routes import media_file_blueprint
    from cmdb.interface.rest_api.routes.start_assistant_routes.start_assistant_routes import start_assistant_blueprint
    from cmdb.interface.rest_api.routes.ai_routes.chatgpt_routes import chatgpt_blueprint

    app.register_blueprint(docapi_blueprint, url_prefix='/docapi')
    app.register_blueprint(media_file_blueprint, url_prefix='/media_file')
    app.register_blueprint(start_assistant_blueprint, url_prefix='/start_assistant')
    app.register_blueprint(chatgpt_blueprint, url_prefix='/chatgpt')


def _register_relations(app: BaseCmdbApp) -> None:
    """
    Mounts the relation definitions, the object relations, their change log and the CI Explorer graph

    The object-relation LOG routes are imported from ``relation_routes``, the package of the entity they
    record - not from a log package of their own

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.relation_routes.relations_routes import relations_blueprint
    from cmdb.interface.rest_api.routes.relation_routes.object_relation_routes import object_relations_blueprint
    from cmdb.interface.rest_api.routes.relation_routes.object_relation_logs_routes import (
        object_relation_logs_blueprint,
    )
    from cmdb.interface.rest_api.routes.ci_explorer_routes.ci_explorer_routes import ci_explorer_blueprint

    app.register_blueprint(relations_blueprint, url_prefix='/relations')
    app.register_blueprint(object_relations_blueprint, url_prefix='/object_relations')
    app.register_blueprint(object_relation_logs_blueprint, url_prefix='/object_relation_logs')
    app.register_blueprint(ci_explorer_blueprint, url_prefix='/ci_explorer')


def _register_user_management(app: BaseCmdbApp) -> None:
    """
    Mounts the users, their settings, the user groups, the rights catalogue, the persons and person groups, and the
    user -> person sync with a user's person

    The persons and person groups are a layer over the objects of the person Types: not licence-gated, the object
    rights and the caller's access rules decide

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.user_management_routes.users_routes import users_blueprint
    from cmdb.interface.rest_api.routes.user_management_routes.user_settings_routes import user_settings_blueprint
    from cmdb.interface.rest_api.routes.user_management_routes.cmdb_groups.groups_routes import groups_blueprint
    from cmdb.interface.rest_api.routes.user_management_routes.rights_routes import rights_blueprint
    from cmdb.interface.rest_api.routes.user_management_routes.persons_routes import person_blueprint
    from cmdb.interface.rest_api.routes.user_management_routes.person_groups_routes import person_group_blueprint
    from cmdb.interface.rest_api.routes.user_management_routes.person_sync_routes import (
        person_sync_blueprint,
        user_person_blueprint,
    )

    app.register_blueprint(users_blueprint, url_prefix='/users')
    app.register_blueprint(user_settings_blueprint, url_prefix='/users/<int:user_id>/settings')
    app.register_blueprint(groups_blueprint, url_prefix='/groups')
    app.register_blueprint(rights_blueprint, url_prefix='/rights')
    app.register_blueprint(person_blueprint, url_prefix='/persons')
    app.register_blueprint(person_group_blueprint, url_prefix='/person_groups')
    app.register_blueprint(person_sync_blueprint, url_prefix='/person_sync')
    app.register_blueprint(user_person_blueprint, url_prefix='/users/<int:user_id>/person')


def _register_access(app: BaseCmdbApp) -> None:
    """
    Mounts the access rules: field classes, scope roles, assignments and saved scope filters under ``/access``, the
    assignments of one Type, the scope builder's catalogue, the field protection, the
    Field Rules, the explanations, the change history and the whole rules of the Rule Wizard

    Not licence-gated - every edition carries them

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.access_routes.field_class_routes import field_classes_blueprint
    from cmdb.interface.rest_api.routes.access_routes.scope_role_routes import scope_roles_blueprint
    from cmdb.interface.rest_api.routes.access_routes.assignment_routes import assignments_blueprint
    from cmdb.interface.rest_api.routes.access_routes.scope_filter_routes import scope_filters_blueprint
    from cmdb.interface.rest_api.routes.access_routes.type_assignment_routes import access_types_blueprint
    from cmdb.interface.rest_api.routes.access_routes.scope_catalogue_routes import scope_catalogue_blueprint
    from cmdb.interface.rest_api.routes.access_routes.field_protection_routes import field_protection_blueprint
    from cmdb.interface.rest_api.routes.access_routes.field_rule_routes import field_rules_blueprint
    from cmdb.interface.rest_api.routes.access_routes.explain_routes import explain_blueprint
    from cmdb.interface.rest_api.routes.access_routes.history_routes import access_history_blueprint
    from cmdb.interface.rest_api.routes.access_routes.access_rule_routes import access_rules_blueprint

    app.register_blueprint(field_classes_blueprint, url_prefix='/access/field_classes')
    app.register_blueprint(scope_roles_blueprint, url_prefix='/access/scope_roles')
    app.register_blueprint(assignments_blueprint, url_prefix='/access/assignments')
    app.register_blueprint(scope_filters_blueprint, url_prefix='/access/scope_filters')
    app.register_blueprint(access_types_blueprint, url_prefix='/access/types')
    app.register_blueprint(scope_catalogue_blueprint, url_prefix='/access/scope_catalogue')
    app.register_blueprint(field_protection_blueprint, url_prefix='/access/field_protection')
    app.register_blueprint(field_rules_blueprint, url_prefix='/access/field_rules')
    app.register_blueprint(explain_blueprint, url_prefix='/access')
    app.register_blueprint(access_history_blueprint, url_prefix='/access/history')
    app.register_blueprint(access_rules_blueprint, url_prefix='/access/rules')

def _register_import_export(app: BaseCmdbApp) -> None:
    """
    Mounts the object and type exporters and importers, and the configuration transfer

    One layout: what is exported sits under ``/export/<what>``, what is imported under ``/import/<what>`` - object,
    type and configuration on both sides (the ISMS importer, ``/import/isms``, is mounted with the ISMS group behind its
    licence). The configuration reset, neither an import nor an export, stays at ``/configuration_transfer/reset``

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.exporter_routes.exporter_object_routes import exporter_blueprint
    from cmdb.interface.rest_api.routes.exporter_routes.exporter_type_routes import exporter_type_blueprint
    from cmdb.interface.rest_api.routes.importer_routes.importer_type_routes import importer_type_blueprint
    from cmdb.interface.rest_api.routes.importer_routes.importer_object_routes import importer_object_blueprint
    from cmdb.interface.rest_api.routes.configuration_transfer_routes.configuration_transfer_routes import (
        configuration_export_blueprint,
        configuration_import_blueprint,
        configuration_transfer_blueprint,
    )

    app.register_blueprint(exporter_blueprint, url_prefix='/export/object')
    app.register_blueprint(exporter_type_blueprint, url_prefix='/export/type')
    app.register_blueprint(configuration_export_blueprint, url_prefix='/export/configuration')
    app.register_blueprint(importer_type_blueprint, url_prefix='/import/type')
    app.register_blueprint(importer_object_blueprint, url_prefix='/import/object')
    app.register_blueprint(configuration_import_blueprint, url_prefix='/import/configuration')
    app.register_blueprint(configuration_transfer_blueprint, url_prefix='/configuration_transfer')


def _register_reports_and_webhooks(app: BaseCmdbApp) -> None:
    """
    Mounts the report categories, the reports, the webhooks and their delivery log

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes.report_routes.report_category_routes import report_categories_blueprint
    from cmdb.interface.rest_api.routes.report_routes.report_routes import reports_blueprint
    from cmdb.interface.rest_api.routes.webhook_routes.webhook_routes import webhook_blueprint
    from cmdb.interface.rest_api.routes.webhook_routes.webhook_event_routes import webhook_event_blueprint

    app.register_blueprint(report_categories_blueprint, url_prefix='/report_categories')
    app.register_blueprint(reports_blueprint, url_prefix='/reports')
    app.register_blueprint(webhook_blueprint, url_prefix='/webhooks')
    app.register_blueprint(webhook_event_blueprint, url_prefix='/webhook_events')


def _register_isms(app: BaseCmdbApp) -> None:
    """
    Mounts the ISMS group (``isms_licensed_mounts``), every blueprint gated behind the ISMS licence

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    _register_gated(app, LicenseFeature.ISMS, isms_licensed_mounts())


def isms_licensed_mounts() -> tuple[BlueprintMount, ...]:
    """
    The ISMS module and the shared entities it depends on, all gated behind the ISMS licence

    The whole ISMS module is a licensed feature, so every route - all methods, reads included - is gated
    on premise. Object groups are a shared entity ISMS depends on (the object group is the risk scope),
    so their routes are gated behind ISMS too (persons and person groups are objects now and are not gated).
    They keep their own top-level prefixes rather than moving under ``/isms/``, so the frontend contract is
    unchanged. The object-delete cascade (``objects_side_effects_helper.handle_delete_from_object_groups``)
    calls ``ObjectGroupsManager`` directly rather than these routes, so the gate does not reach it

    Returns:
        tuple[BlueprintMount, ...]: The group's blueprints with their prefixes, in registration order
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes import framework_routes, isms_routes as isms
    from cmdb.interface.rest_api.routes.importer_routes.importer_isms_routes import isms_importer_blueprint

    return (
        (framework_routes.object_group_blueprint, '/object_groups'),
        (isms.isms_config_blueprint, '/isms/config'),
        (isms.risk_class_blueprint, '/isms/risk_classes'),
        (isms.likelihood_blueprint, '/isms/likelihoods'),
        (isms.impact_blueprint, '/isms/impacts'),
        (isms.impact_category_blueprint, '/isms/impact_categories'),
        (isms.protection_goal_blueprint, '/isms/protection_goals'),
        (isms.risk_matrix_blueprint, '/isms/risk_matrix'),
        (isms.threat_blueprint, '/isms/threats'),
        (isms.vulnerability_blueprint, '/isms/vulnerabilities'),
        (isms.risk_blueprint, '/isms/risks'),
        (isms.control_measure_blueprint, '/isms/control_measures'),
        (isms.risk_assessment_blueprint, '/isms/risk_assessments'),
        (isms.control_measure_assignment_blueprint, '/isms/control_measure_assignments'),
        (isms_importer_blueprint, '/import/isms'),
        (isms.isms_report_blueprint, '/isms/reports'),
    )


def _register_ipam_racks_and_ports(app: BaseCmdbApp) -> None:
    """
    Mounts the IPAM group (``ipam_licensed_mounts``), every blueprint gated behind the IPAM licence

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    _register_gated(app, LicenseFeature.IPAM, ipam_licensed_mounts())


def ipam_licensed_mounts() -> tuple[BlueprintMount, ...]:
    """
    The IPAM, rack and port surfaces, all gated behind the IPAM licence

    The ``/ipam`` surface (overviews, network tree, validation, assignable lookups) belongs to the feature
    outright. The ``/racks`` surface is Rack View, which the IPAM licence covers as well - a Rack is NOT an
    IPAM type, it is licensed with it (``SpecialType.get_license_gated_types``). The
    ``/ports`` and ``/port_connections`` surfaces belong to Port Connectivity, gated behind IPAM:
    a type cannot declare ``uses_ports`` without that licence either, so an installation
    without it has no ports to read and nothing to connect. The data itself stays readable through the
    generic ``/objects`` and ``/types`` routes (guarded separately at write time); only these dedicated
    surfaces are locked

    Returns:
        tuple[BlueprintMount, ...]: The group's blueprints with their prefixes, in registration order
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes import port_routes
    from cmdb.interface.rest_api.routes.port_connection_routes import port_connection_blueprint
    from cmdb.interface.rest_api.routes.rack_routes.rack_mount_routes import rack_mounts_blueprint
    from cmdb.interface.rest_api.routes.rack_routes.rack_assignable_routes import rack_assignable_blueprint
    from cmdb.interface.rest_api.routes.ipam_routes.ipam_validation_routes import ipam_validation_blueprint
    from cmdb.interface.rest_api.routes.ipam_routes.ipam_supernet_routes import ipam_supernet_blueprint
    from cmdb.interface.rest_api.routes.ipam_routes.ipam_subnet_routes import ipam_subnet_blueprint
    from cmdb.interface.rest_api.routes.ipam_routes.ipam_assignable_routes import ipam_assignable_blueprint
    from cmdb.interface.rest_api.routes.ipam_routes.ipam_tree_routes import ipam_tree_blueprint

    return (
        *((rack_routes, '/racks') for rack_routes in (rack_mounts_blueprint, rack_assignable_blueprint)),
        *((ports, '/ports') for ports in (
            port_routes.port_blueprint,
            port_routes.port_interface_link_blueprint,
            port_routes.port_preview_blueprint,
            port_routes.port_bulk_blueprint,
        )),
        (port_connection_blueprint, '/port_connections'),
        (ipam_validation_blueprint, '/ipam/validate'),
        (ipam_supernet_blueprint, '/ipam/supernet'),
        (ipam_subnet_blueprint, '/ipam/subnet'),
        (ipam_assignable_blueprint, '/ipam/assignable-objects'),
        (ipam_tree_blueprint, '/ipam/tree'),
    )


def _register_open_celium(app: BaseCmdbApp) -> None:
    """
    Mounts the OpenCelium integration (the licensed Automations feature) and the config-file status routes

    Every OpenCelium route is gated behind Automations on premise, except OpenCelium's OWN licence routes,
    which stay ungated. The config-file blueprint is not gated as a whole either: it is the home of every
    config-file status route, and each route carries the licence of the section it reports on (the
    OpenCelium one: ``requires_feature(AUTOMATIONS)``)

    Args:
        app (BaseCmdbApp): Flask app the blueprints are mounted on
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes import open_celium_routes as oc
    from cmdb.interface.rest_api.routes.config_routes.config_file_routes import config_file_blueprint

    app.register_blueprint(config_file_blueprint, url_prefix='/config_file')
    _register_gated(app, LicenseFeature.AUTOMATIONS, automations_licensed_mounts())
    app.register_blueprint(oc.oc_licenses_blueprint, url_prefix='/open_celium')


def automations_licensed_mounts() -> tuple[BlueprintMount, ...]:
    """
    The OpenCelium Automations blueprints, all gated behind the Automations licence

    OpenCelium's own licence routes are not in the group - they stay ungated (``_register_open_celium``)

    Returns:
        tuple[BlueprintMount, ...]: The group's blueprints with their prefixes, in registration order
    """
    # pylint: disable=import-outside-toplevel
    from cmdb.interface.rest_api.routes import open_celium_routes as oc

    return tuple(
        (automations, '/open_celium') for automations in (
            oc.oc_connectors_blueprint,
            oc.oc_invokers_blueprint,
            oc.oc_templates_blueprint,
            oc.oc_connections_blueprint,
            oc.oc_schedulers_blueprint,
            oc.oc_connection_log_blueprint,
        )
    )


def licensed_blueprint_groups() -> dict[LicenseFeature, tuple[BlueprintMount, ...]]:
    """
    Every licensed group: the feature and the blueprints gated behind it, as ``register_blueprints`` mounts them

    The one answer to "which feature gates this blueprint" that does not need an app to be built. Each group is
    the same tuple its ``_register_*`` helper registers, so the two cannot disagree

    Returns:
        dict[LicenseFeature, tuple[BlueprintMount, ...]]: The licensed groups, by feature
    """
    return {
        LicenseFeature.ISMS: isms_licensed_mounts(),
        LicenseFeature.IPAM: ipam_licensed_mounts(),
        LicenseFeature.AUTOMATIONS: automations_licensed_mounts(),
    }


def register_error_pages(app: BaseCmdbApp) -> None:
    """
    Wires the REST API's single error handler, for every HTTP status there is

    ``http_exception`` is registered for the ``HTTPException`` **class**, so it answers the
    structured JSON body the frontend parses (``{description, message, response, status}``) for any
    status - the ones the route layer aborts, the ones Werkzeug raises while parsing a request, and
    the ones a future route invents. Flask routes an unhandled non-HTTP exception here too, having
    converted it to an ``InternalServerError`` first

    **A whitelist of codes would not be enough.** Werkzeug raises some statuses before any route
    runs - 415 among them - so a status no ``abort()`` in ``cmdb/`` names can still reach a client,
    and under a whitelist it would fall through to Flask's HTML page and break the envelope for a
    client that reads ``message`` off it. Handling the exception CLASS covers every status without
    anyone having to enumerate them

    The envelope replaces the body only: the headers the exception carries for its status - ``Allow`` on a 405,
    ``Retry-After``, ``WWW-Authenticate`` - reach the client, ``Content-Type`` being the JSON body's own

    The two transient database errors get handlers of their own - a lost connection answers **503**, a lock
    timeout **423**, both in the same envelope - so every route says "try again" for them rather than 500. The
    connector's own ``DatabaseConnectionError`` answers **503** when a lost connection is in its cause chain and
    **500** otherwise (``database_connection_failed``): the admin operations raise it for any failure

    Args:
        app (BaseCmdbApp): Flask app the error handlers are attached to
    """
    app.register_error_handler(HTTPException, http_exception)
    app.register_error_handler(DocumentNetworkError, database_unavailable)
    app.register_error_handler(DocumentLockTimeoutError, database_locked)
    app.register_error_handler(DatabaseConnectionError, database_connection_failed)


# -------------------------------------------------------------------------------------------------------------------- #


def start_datagerry_setup(dbm: MongoDatabaseManager) -> None:
    """
    Runs the on-prem startup routine against the single configured database

    Reads the database name from ``etc/cmdb.conf`` via ``SystemConfigReader`` and hands it to
    ``bring_database_up_to_date``, which validates the collections and then stamps a database without a stamp and
    without data at the current version, or migrates one that holds data or carries an older stamp. Invoked by
    ``create_rest_api`` when DataGerry runs in on-prem mode (i.e. ``cmdb.__CLOUD_MODE__`` is False)

    Args:
        dbm (MongoDatabaseManager): Manager owning the MongoDB connection used for both
            validation and updates
    """
    db_name = SystemConfigReader().get_value('database_name', 'Database')

    bring_database_up_to_date(dbm, db_name, on_premise=True)


def execute_update_checks(dbm: MongoDatabaseManager, local_mode: bool = False) -> frozenset[str]:
    """
    Brings every tenant database up to date and returns the ones that failed

    Fetches the tenant database names from the service portal (``get_db_names_from_service_portal``) and
    runs ``bring_database_up_to_date`` on each: validated, then stamped at the current version when it carries no
    stamp and no data, migrated when it holds data or carries an older stamp. Invoked by ``create_rest_api`` for the
    cloud product, hosted and ``--cloud --local``; ``local_mode`` - the app's meaning, the developer machine - only
    picks which list the portal lookup returns. Every tenant is validated as the cloud product's (no ``on_premise``).

    **A failing tenant is set aside, not fatal.** Its failure is logged with its name and traceback, the
    remaining tenants are still updated, and its name is returned so the app can answer its requests 503
    (``cmdb.interface.tenant_availability``). The next start retries it. Three failures still stop
    startup for everyone, because none of them is a tenant's own:

    - the portal cannot list the tenants - without the list nothing is known to be up to date
    - the database server is unreachable (``DATABASE_OUTAGE_ERRORS`` anywhere in the cause chain) - it
      would fail every tenant in turn, each only after the server-selection timeout
    - every tenant failed (``TenantUpdatesFailedError``) - nothing could be served

    Args:
        dbm (MongoDatabaseManager): Manager owning the MongoDB connection reused for every tenant database
        local_mode (bool): Forwarded to ``get_db_names_from_service_portal`` to pick the local-mode database
            list instead of the cloud one. Defaults to False (cloud)

    Raises:
        TenantUpdatesFailedError: When every listed tenant failed
        Exception: Whatever the portal lookup raised, or the outage error a tenant's update raised

    Returns:
        frozenset[str]: The tenant databases that failed; empty when all are up to date
    """
    db_names: list[str] = get_db_names_from_service_portal(local_mode)

    failed: list[str] = [db_name for db_name in db_names if not update_tenant_database(dbm, db_name)]

    if db_names and len(failed) == len(db_names):
        raise TenantUpdatesFailedError(f"Every tenant database failed its startup update: {', '.join(failed)}")

    return frozenset(failed)


def update_tenant_database(dbm: MongoDatabaseManager, db_name: str) -> bool:
    """
    Brings one tenant database up to date, reporting a tenant failure instead of raising it

    Args:
        dbm (MongoDatabaseManager): Manager owning the MongoDB connection
        db_name (str): The tenant database to validate and migrate

    Raises:
        Exception: The error itself when it is a database outage (``is_database_outage``) - logged with the
            tenant it struck, then re-raised so startup stops

    Returns:
        bool: True when the tenant is up to date, False when its validation or update failed (logged)
    """
    try:
        bring_database_up_to_date(dbm, db_name)
    except Exception as err:
        if is_database_outage(err):
            LOGGER.error("The database server failed while updating tenant database '%s': %s", db_name, err)
            raise

        LOGGER.error(
            "Tenant database '%s' failed its startup update and is unavailable until the next start: %s",
            db_name, err, exc_info=True,
        )

        return False

    return True
