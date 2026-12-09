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
The reads behind the Field Rule routes

A rule is judged as it would be stored (``judged_rule``): its Types must be stored, its ``set`` resolve and cast on
them, its triggers name carried fields and stored classes, no other active rule set one of its fields on an overlapping
Type set, no stored scope compare one of them - and the caller reach every field it sets, unless an administrator.
Every problem goes into one 400. An update or a delete judges the rule as stored the same way first
(``abort_unless_stored_rule_within_reach``): an editor cannot narrow or remove a rule beyond their own reach. The
check route answers the judged rule with its object count per Type; the list narrowed to a user group answers the rules
the group's own changes can trigger
"""
from collections.abc import Callable, Mapping
from typing import Any

from cmdb.manager import (
    AccessAssignmentsManager,
    FieldClassesManager,
    FieldRulesManager,
    ObjectsManager,
    ScopeRolesManager,
    TypesManager,
)
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import (
    ALL_TYPES,
    SYSTEM_FIELD_CLASS,
    AccessAssignmentKey,
    AccessControlPermission,
    FieldRuleKey,
    ScopeRoleKey,
)
from cmdb.models.group_model import in_administrator_group
from cmdb.models.object_model import CmdbObjectKey
from cmdb.models.type_model import TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.utils import keep_omitted_keys
from cmdb.framework.access_engine import AccessGrants, load_grants
from cmdb.framework.access_rules import rule_type_documents, type_documents
from cmdb.framework.scope_compiler import is_object_key, scope_field_names
from cmdb.framework.field_rules import (
    FieldRuleMessage,
    ScopeComparison,
    TriggerKey,
    group_may_trigger,
    judge_field_rule,
    reach_problems,
)
from cmdb.interface.rest_api.routes.routes_helper import abort_on_problems
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import FieldRuleCheckKey
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import group_grants
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'rule_create_payload',
    'rule_update_payload',
    'judged_rule',
    'abort_unless_stored_rule_within_reach',
    'rule_reach',
    'rules_of_group',
]

# The key of an object count group
_GROUP_ID: str = '_id'
_GROUP_COUNT: str = 'count'


def rule_create_payload(request_user: CmdbUser, data: dict[str, Any]) -> dict[str, Any]:
    """
    Judges a new rule: its name is free and the rule valid

    Args:
        request_user (CmdbUser): The caller
        data (dict[str, Any]): The validated body

    Raises:
        HTTPException: 400 naming every problem

    Returns:
        dict[str, Any]: The document to store, ``set`` cast
    """
    rules: FieldRulesManager = ManagerProvider.get_manager(ManagerType.FIELD_RULES, request_user)
    name: str = data[FieldRuleKey.NAME.value]
    abort_on_problems([FieldRuleMessage.NAME_TAKEN.value.format(name=name) if rules.name_taken(name) else None])

    return judged_rule(request_user, dict(data))


def rule_update_payload(request_user: CmdbUser, stored: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """
    Judges a rule update: the name stays, what the body leaves out is kept, the rule as it would be stored is valid

    Args:
        request_user (CmdbUser): The caller
        stored (dict[str, Any]): The rule as stored
        data (dict[str, Any]): The validated body

    Raises:
        HTTPException: 400 naming every problem

    Returns:
        dict[str, Any]: The document to store, ``set`` cast
    """
    stored_name: str = stored[FieldRuleKey.NAME.value]

    if data.get(FieldRuleKey.NAME.value, stored_name) != stored_name:
        abort_on_problems([FieldRuleMessage.NAME_FIXED.value.format(
            public_id=stored[FieldRuleKey.PUBLIC_ID.value], stored=stored_name)])

    abort_unless_stored_rule_within_reach(request_user, stored)
    written: dict[str, Any] = keep_omitted_keys(data, stored)

    return judged_rule(request_user, written, stored[FieldRuleKey.PUBLIC_ID.value])


def judged_rule(request_user: CmdbUser, rule: dict[str, Any], own_id: int | None = None) -> dict[str, Any]:
    """
    Judges a rule as it would be stored against the stored Types, classes, rules and scopes, and the caller's reach

    Args:
        request_user (CmdbUser): The caller
        rule (dict[str, Any]): The rule as it would be stored
        own_id (int | None): The rule's public_id on an update - left out of the overlap. Defaults to None

    Raises:
        HTTPException: 400 naming every problem
        BaseManagerGetError: When a read fails

    Returns:
        dict[str, Any]: The rule with its ``set`` cast
    """
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    documents: list[dict[str, Any]] = type_documents(types, rule.get(FieldRuleKey.TYPES.value))
    rule_types: Any = rule.get(FieldRuleKey.TYPES.value)

    if rule_types != ALL_TYPES:
        missing: list[int] = sorted(set(rule_types) - {doc[TypeSchemaKey.PUBLIC_ID.value] for doc in documents})
        abort_on_problems([FieldRuleMessage.UNKNOWN_TYPES.value.format(ids=missing) if missing else None])

    classes: FieldClassesManager = ManagerProvider.get_manager(ManagerType.FIELD_CLASSES, request_user)
    rules: FieldRulesManager = ManagerProvider.get_manager(ManagerType.FIELD_RULES, request_user)
    others: list[dict[str, Any]] = [other for other in rules.all_rules()
                                    if other[FieldRuleKey.PUBLIC_ID.value] != own_id]
    cast, problems = judge_field_rule(rule, documents, _class_names(classes, rule), others,
                                      _scope_comparisons(request_user))
    abort_on_problems(problems)

    judged: dict[str, Any] = {**rule, FieldRuleKey.SET.value: cast}

    if not in_administrator_group(request_user.group_ids):
        abort_on_problems(reach_problems(load_grants(request_user), judged, documents))

    return judged


def abort_unless_stored_rule_within_reach(request_user: CmdbUser, stored: dict[str, Any]) -> None:
    """
    Refuses a change or delete of a stored rule that sets a field the caller may not write - judged on the rule as
    stored, so a rule an administrator made can neither be narrowed nor removed by an editor below its reach. The
    administrators are exempt, as for a written rule

    Args:
        request_user (CmdbUser): The caller
        stored (dict[str, Any]): The rule as stored

    Raises:
        HTTPException: 400 naming every field beyond the caller's reach, per Type
        TypesManagerGetError: When the rule's Types could not be read
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When the caller's grants could not be read
    """
    if in_administrator_group(request_user.group_ids):
        return

    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    documents: list[dict[str, Any]] = type_documents(types, stored.get(FieldRuleKey.TYPES.value))
    abort_on_problems(reach_problems(load_grants(request_user), stored, documents,
                                     FieldRuleMessage.STORED_BEYOND_REACH))


def rule_reach(request_user: CmdbUser, rule: dict[str, Any]) -> dict[str, Any]:
    """
    What a judged rule reaches: per Type of the rule the count of the objects the caller may view, and the total

    Args:
        request_user (CmdbUser): The caller
        rule (dict[str, Any]): The judged rule

    Raises:
        TypesManagerGetError | ObjectsManagerIterationError: When a read fails

    Returns:
        dict[str, Any]: ``{rule, types: [{type_id, objects}], objects}``
    """
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    objects: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
    type_ids: list[int] = sorted(document[TypeSchemaKey.PUBLIC_ID.value] for document in type_documents(
        types, rule.get(FieldRuleKey.TYPES.value)))
    # Only what the caller may view - the assignment simulation counts the same way, and a count leaks nothing more
    counts: dict[Any, int] = {group[_GROUP_ID]: group[_GROUP_COUNT] for group in objects.count_objects_by_type(
        match={CmdbObjectKey.TYPE_ID.value: {'$in': type_ids}}, user=request_user,
        permission=AccessControlPermission.READ)}
    per_type: list[dict[str, Any]] = [{FieldRuleCheckKey.TYPE_ID.value: type_id,
                                       FieldRuleCheckKey.OBJECTS.value: counts.get(type_id, 0)} for type_id in type_ids]

    return {FieldRuleCheckKey.RULE.value: rule, FieldRuleCheckKey.TYPES.value: per_type,
            FieldRuleCheckKey.OBJECTS.value: sum(counts.get(type_id, 0) for type_id in type_ids)}


def rules_of_group(request_user: CmdbUser, group_id: int) -> list[int]:
    """
    The rules a user group's own changes can trigger

    Args:
        request_user (CmdbUser): The caller - names the tenant
        group_id (int): The group

    Raises:
        HTTPException: 404 when the group does not exist
        BaseManagerGetError: When a read fails

    Returns:
        list[int]: The public_ids of those rules, ascending
    """
    grants: AccessGrants = group_grants(request_user, group_id)
    rules: FieldRulesManager = ManagerProvider.get_manager(ManagerType.FIELD_RULES, request_user)
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    stored: list[dict[str, Any]] = rules.all_rules()
    documents_of: Callable[[Mapping[str, Any]], list[dict[str, Any]]] = rule_type_documents(types, stored)

    return [rule[FieldRuleKey.PUBLIC_ID.value] for rule in stored
            if group_may_trigger(grants, rule, documents_of(rule))]


def _class_names(classes: FieldClassesManager, rule: dict[str, Any]) -> set[str]:
    """
    The stored field class names among those the rule's triggers name, ``system`` always

    Args:
        classes (FieldClassesManager): The field classes of the request's database
        rule (dict[str, Any]): The rule

    Raises:
        FieldClassesManagerGetError: When the read fails

    Returns:
        set[str]: The names
    """
    any_of: list[Any] = [trigger.get(TriggerKey.CHANGED_ANY.value) for trigger in (
        rule.get(FieldRuleKey.WHEN.value), rule.get(FieldRuleKey.UNLESS.value)) if isinstance(trigger, dict)]
    named: list[str] = [entry[TriggerKey.CLASS.value] for entry in any_of
                        if isinstance(entry, dict) and isinstance(entry.get(TriggerKey.CLASS.value), str)]

    return (classes.find_existing_names(named) if named else set()) | {SYSTEM_FIELD_CLASS}


def _scope_comparisons(request_user: CmdbUser) -> list[ScopeComparison]:
    """
    What the stored conditional assignments compare, with their roles' Types - the Type fields only: the object's own
    keys are no field a rule sets

    Args:
        request_user (CmdbUser): The caller

    Raises:
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When a read fails

    Returns:
        list[ScopeComparison]: One per conditional assignment
    """
    assignments_manager: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS,
                                                                                request_user)
    assignments: list[dict[str, Any]] = assignments_manager.conditional_assignments()

    if not assignments:
        return []

    roles_manager: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)
    role_types: dict[int, Any] = {role[ScopeRoleKey.PUBLIC_ID.value]: role.get(ScopeRoleKey.TYPES.value)
                                  for role in roles_manager.roles_by_ids(
                                      sorted({a[AccessAssignmentKey.ROLE_ID.value] for a in assignments}))}

    return [ScopeComparison(assignment[AccessAssignmentKey.PUBLIC_ID.value],
                            role_types.get(assignment[AccessAssignmentKey.ROLE_ID.value], []),
                            frozenset(name for name in scope_field_names(assignment) if not is_object_key(name)))
            for assignment in assignments]
