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
The write rules of the access rules: what a field class, a scope role, a scope filter and an assignment must satisfy
before they are stored, beyond their schemas. Each rule answers its problem (or problems) as text; the route answers
them as one 400

The package also holds what the access routes build on: the role reader, the Field Protection rules and view, the
change history entries and exports, and the assignment simulation. Every public name is exported here - a consumer
outside the package imports from ``cmdb.framework.access_rules``, never from a module of it
"""
from .access_rule_constants import AccessRuleMessage, ReachPart
from .access_rule_reads import clashes
from .field_class_rules import field_class_name_change, field_class_name_taken
from .scope_filter_rules import scope_filter_name_taken, scope_filter_problems, canonical_scope_filter
from .scope_role_rules import (
    unknown_type_ids,
    unknown_field_classes,
    grants_field_writing,
    roles_left_without_field_choice,
    scope_role_field_choice_problem,
    scope_role_reference_problems,
    scope_role_name_taken,
)
from .assignment_rules import (
    canonical_scope,
    administrator_group_problems,
    assignment_reference_problems,
    assignment_taken,
    conditional_only,
)
from .escalation_rules import types_beyond, beyond_reach, own_reach_problem, delegation_problem, delegable_scopes
from .access_reference_rules import delete_group_assignments
from .assignment_scope_rules import role_type_documents, judge_scope
from .type_documents import TYPE_FIELDS_PROJECTION, rule_type_documents, type_documents
from .role_reader import RoleReader
from .field_protection_rules import (
    PROTECTION_KEYS,
    FIELD_PROTECTION_MANAGED_MESSAGE,
    protection_value,
    template_owned_field_names,
    protection_problems,
)
from .field_protection_view import (
    FieldSource,
    FieldProtectionKey,
    field_row,
    field_rows,
    group_field_access,
    writes_field,
)
from .access_history import (
    EXPORT_COLUMNS,
    HistoryChange,
    changed_keys,
    history_entry,
    assignment_groups,
    groups_writing_field,
    csv_lines,
    json_chunks,
    FORMULA_PREFIXES,
    FORMULA_ESCAPE,
)
from .assignment_simulation_constants import (
    SAMPLE_LIMIT,
    MAX_SIMULATED_MEMBERS,
    MAX_LISTED_MEMBERS,
    SimulationKey,
    SimulationFacet,
    SimulationWarning,
    SIMULATION_WARNING_MESSAGES,
    UNRESOLVED_TOKEN_COUNT_MESSAGE,
    STALE_PROBLEM_SEPARATOR,
    SUBSTRING_CONTAINS_KINDS,
)
from .assignment_simulation import (
    all_of,
    any_of,
    role_clause,
    simulation_pipeline,
    member_facet,
    facet_count,
    facet_by_type,
    facet_sample_ids,
    simulation_warning,
    condition_warnings,
    count_warnings,
    members_truncated_warnings,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'AccessRuleMessage',
    'ReachPart',
    'types_beyond',
    'beyond_reach',
    'own_reach_problem',
    'delegation_problem',
    'delegable_scopes',
    'clashes',
    'field_class_name_change',
    'field_class_name_taken',
    'unknown_type_ids',
    'unknown_field_classes',
    'grants_field_writing',
    'roles_left_without_field_choice',
    'scope_role_field_choice_problem',
    'scope_role_reference_problems',
    'scope_role_name_taken',
    'scope_filter_name_taken',
    'scope_filter_problems',
    'canonical_scope_filter',
    'canonical_scope',
    'administrator_group_problems',
    'assignment_reference_problems',
    'assignment_taken',
    'delete_group_assignments',
    'conditional_only',
    'role_type_documents',
    'type_documents',
    'rule_type_documents',
    'TYPE_FIELDS_PROJECTION',
    'judge_scope',
    'RoleReader',
    'PROTECTION_KEYS',
    'FIELD_PROTECTION_MANAGED_MESSAGE',
    'protection_value',
    'template_owned_field_names',
    'protection_problems',
    'FieldSource',
    'FieldProtectionKey',
    'field_row',
    'field_rows',
    'group_field_access',
    'writes_field',
    'EXPORT_COLUMNS',
    'HistoryChange',
    'changed_keys',
    'history_entry',
    'assignment_groups',
    'groups_writing_field',
    'csv_lines',
    'json_chunks',
    'FORMULA_PREFIXES',
    'FORMULA_ESCAPE',
    'SAMPLE_LIMIT',
    'MAX_SIMULATED_MEMBERS',
    'MAX_LISTED_MEMBERS',
    'SimulationKey',
    'SimulationFacet',
    'SimulationWarning',
    'SIMULATION_WARNING_MESSAGES',
    'UNRESOLVED_TOKEN_COUNT_MESSAGE',
    'STALE_PROBLEM_SEPARATOR',
    'SUBSTRING_CONTAINS_KINDS',
    'all_of',
    'any_of',
    'role_clause',
    'simulation_pipeline',
    'member_facet',
    'facet_count',
    'facet_by_type',
    'facet_sample_ids',
    'simulation_warning',
    'condition_warnings',
    'count_warnings',
    'members_truncated_warnings',
]
