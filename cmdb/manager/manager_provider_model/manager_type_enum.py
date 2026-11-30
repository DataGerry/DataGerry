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
Enumeration of all available Managers which can be requested from the `ManagerProvider`

Every member's *value* is the exact class name of the manager it names. That is not cosmetic:
`ManagerProvider` keeps an explicit member -> class map, and the registry-integrity test asserts
`member.value == manager_class.__name__` for all of them, so a typo in either place fails the
suite instead of surfacing as a runtime error from a route
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

class ManagerType(BaseStrEnum):
    """
    Enum of the different Managers which are used by the API routes

    Membership here is one half of registering a manager; see the `ManagerProvider` module
    docstring for the full three-step registration
    """
    CATEGORIES = 'CategoriesManager'
    OBJECTS = 'ObjectsManager'
    LOGS = 'LogsManager'
    DOCAPI_TEMPLATES = 'DocapiTemplatesManager'
    USERS = 'UsersManager'
    USER_SETTINGS = 'UserSettingsManager'
    GROUPS = 'GroupsManager'
    MEDIA_FILES = 'MediaFilesManager'
    TYPES = 'TypesManager'
    LOCATIONS = 'LocationsManager'
    SECTION_TEMPLATES = 'SectionTemplatesManager'
    SETTINGS = 'SettingsManager'
    SECURITY = 'SecurityManager'
    REPORT_CATEGORIES = 'ReportCategoriesManager'
    REPORTS = 'ReportsManager'
    WEBHOOKS = 'WebhooksManager'
    WEBHOOKS_EVENT = 'WebhooksEventManager'
    RELATIONS = 'RelationsManager'
    OBJECT_RELATIONS = 'ObjectRelationsManager'
    RACK_MOUNTS = 'RackMountsManager'
    PORTS = 'PortsManager'
    PORT_CONNECTIONS = 'PortConnectionsManager'
    PORT_INTERFACE_LINKS = 'PortInterfaceLinksManager'
    OBJECT_RELATION_LOGS = 'ObjectRelationLogsManager'
    EXTENDABLE_OPTIONS = 'ExtendableOptionsManager'
    OBJECT_GROUP = 'ObjectGroupsManager'
    CI_EXPLORER_PROFILE = 'CiExplorerProfileManager'
    FIELD_CLASSES = 'FieldClassesManager'
    SCOPE_FILTERS = 'ScopeFiltersManager'
    FIELD_RULES = 'FieldRulesManager'
    ACCESS_HISTORY = 'AccessHistoryManager'
    SCOPE_ROLES = 'ScopeRolesManager'
    ACCESS_ASSIGNMENTS = 'AccessAssignmentsManager'

    #ISMS Managers
    RISK_CLASS = 'RiskClassManager'
    LIKELIHOOD = 'LikelihoodManager'
    IMPACT = 'ImpactManager'
    IMPACT_CATEGORY = 'ImpactCategoryManager'
    PROTECTION_GOAL = 'ProtectionGoalManager'
    RISK_MATRIX = 'RiskMatrixManager'
    THREAT = 'ThreatManager'
    VULNERABILITY = 'VulnerabilityManager'
    RISK = 'RiskManager'
    CONTROL_MEASURE = 'ControlMeasureManager'
    RISK_ASSESSMENT = 'RiskAssessmentManager'
    CONTROL_MEASURE_ASSIGNMENT = 'ControlMeasureAssignmentManager'

    # System Managers
    # NOTE there is deliberately no CACHED_USER entry: the cloud user cache never lives in a tenant
    # database (CachedUserManager ignores the database argument and always uses DG_CACHE_DB), and the
    # login path needs it BEFORE a request_user exists - which cloud-mode get_manager requires. It is
    # built by cmdb.interface.route_utils.get_cached_user_manager instead

    # License Managers
    LICENSE_ACTIVATION_REQUESTS = 'LicenseActivationRequestsManager'
    ACTIVE_LICENSE = 'ActiveLicenseManager'
    LICENSE_SERVICE = 'LicenseService'
