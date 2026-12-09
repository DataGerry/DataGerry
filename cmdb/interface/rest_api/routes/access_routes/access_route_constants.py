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
Constants of the access rule routes: the rights they check, the request schemas, the searchable columns and the
messages
"""
from typing import Any

from cmdb.utils import BaseStrEnum
from cmdb.class_schema.write_schema_helper import build_update_schema, build_write_schema
from cmdb.class_schema.access_model.access_schema_helper import refuse_retired_field_class_label
from cmdb.framework.access_rules import FieldProtectionKey, FieldSource
from cmdb.models.access_model import (
    HISTORY_COMMENT_KEY,
    MAX_HISTORY_COMMENT_LENGTH,
    AccessAssignmentKey,
    AccessHistoryKey,
    HistorySettingsKey,
    MAX_RETENTION_DAYS,
    CmdbAccessAssignment,
    CmdbFieldClass,
    CmdbFieldRule,
    CmdbScopeFilter,
    CmdbScopeRole,
    FieldClassKey,
    FieldRuleKey,
    RETIRED_FIELD_CLASS_LABEL_KEY,
    ScopeFilterKey,
    ScopeRoleKey,
)
# -------------------------------------------------------------------------------------------------------------------- #


class AccessRightName(BaseStrEnum):
    """
    The rights the access rule routes check - every read asks VIEW, each kind's writes its own edit right; the
    assignment writes also admit ASSIGNMENT_DELEGATE (within the caller's own access)
    """
    VIEW = 'base.access.view'
    FIELD_CLASS_EDIT = 'base.access.fieldclass.edit'
    FIELD_EDIT = 'base.access.field.edit'
    FIELD_RULE_EDIT = 'base.access.fieldrule.edit'
    HISTORY_EXPORT = 'base.access.history.export'
    SCOPE_ROLE_EDIT = 'base.access.scoperole.edit'
    ASSIGNMENT_EDIT = 'base.access.assignment.edit'
    ASSIGNMENT_DELEGATE = 'base.access.assignment.delegate'


# The searchable columns of the access history, and its settings' update body
HISTORY_SEARCHABLE_FIELDS: tuple[str, ...] = (
    AccessHistoryKey.PUBLIC_ID.value, AccessHistoryKey.USER_NAME.value, AccessHistoryKey.COMMENT.value,
)
# The comment a write may leave in the access change history - never stored on the document
HISTORY_COMMENT_RULE: dict[str, dict[str, Any]] = {
    HISTORY_COMMENT_KEY: {'type': 'string', 'required': False, 'nullable': True,
                          'maxlength': MAX_HISTORY_COMMENT_LENGTH},
}
HISTORY_SETTINGS_SCHEMA: dict[str, Any] = {
    HistorySettingsKey.RETENTION_DAYS.value: {'type': 'integer', 'required': True, 'min': 0,
                                              'max': MAX_RETENTION_DAYS},
    **HISTORY_COMMENT_RULE,
}
# The request bodies: a create sends the whole document but its public_id, an update what it changes - the stored
# document fills what an update leaves out
# A field class's retired label is refused, not dropped - a client still sending one learns it is gone
RETIRED_FIELD_CLASS_LABEL_RULE: dict[str, Any] = {
    RETIRED_FIELD_CLASS_LABEL_KEY: {'check_with': refuse_retired_field_class_label},
}
# The regular fields a field class create puts into the new class right away - each a Field Protection row key; only
# their class is set. Never stored on the class itself
FIELD_CLASS_FIELDS_KEY: str = 'fields'
MAX_FIELD_CLASS_CREATE_FIELDS: int = 1000
SELECTED_FIELD_SCHEMA: dict[str, Any] = {
    FieldProtectionKey.SOURCE.value: {'type': 'string', 'required': True,
                                      'allowed': [source.value for source in FieldSource]},
    FieldProtectionKey.SOURCE_ID.value: {'type': 'integer', 'required': True, 'min': 1},
    FieldProtectionKey.NAME.value: {'type': 'string', 'required': True, 'empty': False},
}
FIELD_CLASS_CREATE_SCHEMA: dict[str, Any] = {
    **build_write_schema(CmdbFieldClass.SCHEMA),
    **RETIRED_FIELD_CLASS_LABEL_RULE,
    **HISTORY_COMMENT_RULE,
    FIELD_CLASS_FIELDS_KEY: {'type': 'list', 'required': False, 'maxlength': MAX_FIELD_CLASS_CREATE_FIELDS,
                             'schema': {'type': 'dict', 'schema': SELECTED_FIELD_SCHEMA}},
}
FIELD_CLASS_UPDATE_SCHEMA: dict[str, Any] = {
    **build_update_schema(CmdbFieldClass.SCHEMA, all_optional=True),
    **RETIRED_FIELD_CLASS_LABEL_RULE,
    **HISTORY_COMMENT_RULE,
}
SCOPE_ROLE_CREATE_SCHEMA: dict[str, Any] = {**build_write_schema(CmdbScopeRole.SCHEMA), **HISTORY_COMMENT_RULE}
SCOPE_ROLE_UPDATE_SCHEMA: dict[str, Any] = {
    **build_update_schema(CmdbScopeRole.SCHEMA, all_optional=True),
    **HISTORY_COMMENT_RULE,
}
ASSIGNMENT_CREATE_SCHEMA: dict[str, Any] = {**build_write_schema(CmdbAccessAssignment.SCHEMA), **HISTORY_COMMENT_RULE}
# The dry run of a scope (POST /access/assignments/check): the role and the scope, both required
ASSIGNMENT_CHECK_SCHEMA: dict[str, Any] = {key: ASSIGNMENT_CREATE_SCHEMA[key] for key in (
    AccessAssignmentKey.ROLE_ID.value, AccessAssignmentKey.SCOPE.value)}
ASSIGNMENT_UPDATE_SCHEMA: dict[str, Any] = {
    **build_update_schema(CmdbAccessAssignment.SCHEMA, all_optional=True),
    **HISTORY_COMMENT_RULE,
}
FIELD_RULE_CREATE_SCHEMA: dict[str, Any] = {**build_write_schema(CmdbFieldRule.SCHEMA), **HISTORY_COMMENT_RULE}
# A saved scope filter grants nothing, so its writes leave no history and take no comment
SCOPE_FILTER_CREATE_SCHEMA: dict[str, Any] = build_write_schema(CmdbScopeFilter.SCHEMA)
SCOPE_FILTER_UPDATE_SCHEMA: dict[str, Any] = build_update_schema(CmdbScopeFilter.SCHEMA, all_optional=True)
FIELD_RULE_UPDATE_SCHEMA: dict[str, Any] = {
    **build_update_schema(CmdbFieldRule.SCHEMA, all_optional=True),
    **HISTORY_COMMENT_RULE,
}
# The check of a rule before it is stored: the rule, and the stored rule an edit is checked as (left out of the
# overlap). The name is not judged - the dialog checks a rule before its name is typed
FIELD_RULE_CHECK_SCHEMA: dict[str, Any] = {
    **FIELD_RULE_CREATE_SCHEMA,
    FieldRuleKey.NAME.value: {'type': 'string', 'required': False, 'nullable': True},
    FieldRuleKey.PUBLIC_ID.value: {'type': 'integer', 'required': False, 'min': 1},
}
# The Field Rules list narrowed to the rules a user group's own changes can trigger
FIELD_RULE_QUERY_GROUP_ID: str = 'group_id'
# The explanation of one user's access to one object: its two query parameters
EXPLAIN_QUERY_USER_ID: str = 'user_id'
EXPLAIN_QUERY_OBJECT_ID: str = 'object_id'
# The Field Protection routes: the list's query parameters, the update and the pattern test bodies
FIELD_PROTECTION_QUERY_TYPE_ID: str = 'type_id'
FIELD_PROTECTION_QUERY_GROUP_ID: str = 'group_id'
MAX_PATTERN_SAMPLES: int = 50
MAX_PATTERN_SAMPLE_LENGTH: int = 1000


class PatternTestBodyKey(BaseStrEnum):
    """The keys of a pattern test body"""
    REGEX = 'regex'
    SAMPLES = 'samples'


FIELD_PROTECTION_UPDATE_SCHEMA: dict[str, Any] = {
    FieldProtectionKey.SOURCE.value: {'type': 'string', 'required': True,
                                      'allowed': [source.value for source in FieldSource]},
    FieldProtectionKey.SOURCE_ID.value: {'type': 'integer', 'required': True, 'min': 1},
    FieldProtectionKey.NAME.value: {'type': 'string', 'required': True, 'empty': False},
    FieldProtectionKey.PROTECTION.value: {'type': 'string', 'required': False, 'nullable': True, 'empty': False},
    FieldProtectionKey.AUDIT_RELEVANT.value: {'type': 'boolean', 'required': False},
    FieldProtectionKey.REQUIRED.value: {'type': 'boolean', 'required': False},
    FieldProtectionKey.REGEX.value: {'type': 'string', 'required': False, 'nullable': True},
    **HISTORY_COMMENT_RULE,
}
FIELD_PROTECTION_PATTERN_TEST_SCHEMA: dict[str, Any] = {
    PatternTestBodyKey.REGEX.value: {'type': 'string', 'required': True, 'empty': False},
    PatternTestBodyKey.SAMPLES.value: {'type': 'list', 'required': True, 'maxlength': MAX_PATTERN_SAMPLES,
                                       'schema': {'type': 'string', 'maxlength': MAX_PATTERN_SAMPLE_LENGTH}},
}
# The simulation of an assignment (POST /access/assignments/simulate): group, role and scope required, and
# the stored assignment a change is simulated against
SIMULATION_ASSIGNMENT_ID: str = 'assignment_id'
ASSIGNMENT_SIMULATE_SCHEMA: dict[str, Any] = {
    **{key: ASSIGNMENT_CREATE_SCHEMA[key] for key in (AccessAssignmentKey.GROUP_ID.value,
                                                      AccessAssignmentKey.ROLE_ID.value,
                                                      AccessAssignmentKey.SCOPE.value)},
    SIMULATION_ASSIGNMENT_ID: {**ASSIGNMENT_CREATE_SCHEMA[AccessAssignmentKey.GROUP_ID.value], 'required': False},
}

# A whole access rule in one write (POST /access/rules, POST /access/rules/check): the assignment's group, scope and
# description, and the scope role it grants - created, or an identical stored one reused
RULE_ROLE_KEY: str = 'role'
RULE_CREATE_SCHEMA: dict[str, Any] = {
    **{key: ASSIGNMENT_CREATE_SCHEMA[key] for key in (AccessAssignmentKey.GROUP_ID.value,
                                                      AccessAssignmentKey.SCOPE.value,
                                                      AccessAssignmentKey.DESCRIPTION.value)},
    RULE_ROLE_KEY: {'type': 'dict', 'required': True, 'schema': build_write_schema(CmdbScopeRole.SCHEMA)},
    **HISTORY_COMMENT_RULE,
}
# The id the role of a rule is judged under before it is stored - no stored document has it (ids start at 1)
PENDING_ROLE_ID: int = 0


class AccessRuleAnswerKey(BaseStrEnum):
    """What the rule routes answer"""
    ROLE_ID = 'role_id'
    ROLE_REUSED = 'role_reused'
    REUSED_ROLE_ID = 'reused_role_id'
    ASSIGNMENT_ID = 'assignment_id'
    RESULT = 'result'
    ROLE = 'role'
    ASSIGNMENT = 'assignment'
    SIMULATION = 'simulation'


# The columns each list's search box looks in
FIELD_CLASS_SEARCHABLE_FIELDS: tuple[str, ...] = (FieldClassKey.PUBLIC_ID.value, FieldClassKey.NAME.value)
FIELD_RULE_SEARCHABLE_FIELDS: tuple[str, ...] = (
    FieldRuleKey.PUBLIC_ID.value, FieldRuleKey.NAME.value, FieldRuleKey.DESCRIPTION.value,
)
SCOPE_ROLE_SEARCHABLE_FIELDS: tuple[str, ...] = (ScopeRoleKey.PUBLIC_ID.value, ScopeRoleKey.NAME.value)
SCOPE_FILTER_SEARCHABLE_FIELDS: tuple[str, ...] = (
    ScopeFilterKey.PUBLIC_ID.value, ScopeFilterKey.NAME.value, ScopeFilterKey.DESCRIPTION.value,
)
ASSIGNMENT_SEARCHABLE_FIELDS: tuple[str, ...] = (
    AccessAssignmentKey.PUBLIC_ID.value, AccessAssignmentKey.DESCRIPTION.value,
)


class FieldRuleCheckKey(BaseStrEnum):
    """
    The keys of a Field Rule check (``POST /access/field_rules/check``): the rule as it would be stored, and what it
    reaches - per Type its object count, and the total
    """
    RULE = 'rule'
    TYPES = 'types'
    TYPE_ID = 'type_id'
    OBJECTS = 'objects'


class AccessUsageKey(BaseStrEnum):
    """
    The keys of a usage answer: what holds the document and keeps it from being deleted
    """
    SCOPE_ROLES = 'scope_roles'
    FIELDS = 'fields'
    ASSIGNMENTS = 'assignments'


class TypeAssignmentsKey(BaseStrEnum):
    """
    The keys of ``GET /access/types/<id>/assignments``: the Type and the assignments whose role covers it, each with
    its role
    """
    TYPE_ID = 'type_id'
    ASSIGNMENTS = 'assignments'
    ROLE = 'role'


# What a Type is called in the 404 of the routes about one Type
TYPE_LABEL: str = 'Type'


# The scope role list's flag answering only the roles the caller may hand out
WITHIN_REACH_PARAM: str = 'within_reach'
# The key that flag answers beside each role: the smallest scopes the caller may hand it on with
DELEGABLE_SCOPES_KEY: str = 'delegable_scopes'


# The text a delete of the access rules is confirmed with: ``?confirm=`` carries the field class's or the scope role's
# name, or - an assignment has none - this word
CONFIRM_PARAM: str = 'confirm'
ASSIGNMENT_CONFIRM_WORD: str = 'DELETE'


class AccessCascadeKey(BaseStrEnum):
    """What a cascading delete answers beside the deleted document"""
    DELETED_ASSIGNMENT_IDS = 'deleted_assignment_ids'
    CHANGED_ROLE_IDS = 'changed_role_ids'
    CHANGED_FIELDS = 'changed_fields'


class AccessRouteMessage(BaseStrEnum):
    """
    The access rule routes' messages - format strings where they carry a placeholder
    """
    NOT_FOUND = "{label} {public_id} does not exist!"
    GONE = "Document {public_id} was deleted meanwhile - nothing was written!"
    NOT_CONFIRMED = "Deleting {label} {public_id} is not confirmed - send ?confirm= with {expected}!"
    CONFIRM_BY_NAME = "its name"
    CONFIRM_BY_WORD = "the word '{word}'"
    MISSING_RIGHT = "User has not the required right {right}"
    EXPLAIN_PARAMETERS = "An explanation needs the user_id and the object_id - both whole numbers from 1!"
    RULE_UNDO_INCOMPLETE = "Storing the access rule failed and could not be undone: {residue}"
