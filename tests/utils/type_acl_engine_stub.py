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
Lets a unit test's in-memory Types decide access through given access rules - the engine stubbed

A unit test of a caller (a filter, a refusal) that works on Types without a database calls
``decide_by_type_access(monkeypatch, {type_id: {group_id: [operations]}})``: the access engine's ``type_reachable``,
``denied_type_ids``, ``scope_filter``, ``scope_match_stages``, ``permitted_types_criteria`` and ``can`` (each state
judged by its Type), ``unreachable_type_ids`` and ``object_reach`` (no conditional assignment) - wherever a caller
reaches them - then answer from those rules: a Type given
is restricted, held by the union of the user's groups; a Type mapped to no group is granted nobody; a Type not given is
unrestricted. Only the caller is under test, not the engine.

``decide_without_assignments(monkeypatch)`` lets the engine's own reads - ``can()`` (the object write check) and
``allowed_operation_values`` (a Type answer's ``allowed_operations``) - run without a database: no assignment exists, so
every Type is unrestricted, every operation allowed and every field writable, and no Field Rule is stored. For unit
tests whose subject is not access (the write funnels, the importer, the render, the Type routes)

``no_field_rules(monkeypatch)`` stores no Field Rule and nothing else - for a write that runs the rules but whose test
stubs its access judgement itself
"""
import sys
from collections.abc import Callable, Iterable, Mapping
from types import SimpleNamespace
from typing import Any

import pytest

from cmdb.framework import access_engine
from cmdb.models.access_model import ScopeOperation
from cmdb.framework.access_engine import (
    AccessGrants,
    ObjectReach,
    access_decision,
    access_filters,
    access_grants_reads,
    access_reach,
    build_grants,
    operation_list,
    scope_evaluation,
)
from cmdb.framework.access_engine.access_denial import DeniedTypes
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.framework.field_rules import rule_reads
from cmdb.interface.rest_api.routes.access_routes import access_scope_guard, field_rule_guard
# -------------------------------------------------------------------------------------------------------------------- #

CMDB_PACKAGE: str = 'cmdb.'
ENGINE_PACKAGE: str = 'cmdb.framework.access_engine'
GUARDS_MODULE: str = 'cmdb.framework.access_engine.access_guards'
# The engine's read scope of records - asked by callers like the guards are, so it answers from the stand-ins too
RECORD_SCOPE_MODULE: str = 'cmdb.framework.access_engine.record_read_scope'


def decide_by_type_access(monkeypatch: pytest.MonkeyPatch,
                          access: Mapping[int, Mapping[int, Iterable[ScopeOperation]]]) -> None:
    """
    Makes the access engine answer from the given access rules for the rest of the test - per restricted Type, the
    operations each group holds on it; a Type mapped to no group is restricted and granted nobody, a Type not given is
    unrestricted

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
        access (Mapping[int, Mapping[int, Iterable[ScopeOperation]]]): Type id -> group id -> operations
    """
    held: dict[int, dict[int, frozenset[ScopeOperation]]] = {
        type_id: {group_id: frozenset(operations) for group_id, operations in groups.items()}
        for type_id, groups in access.items()}

    def type_allows(user: Any, operations: Any, type_id: Any) -> bool:
        """Open unless restricted; a restricted Type by the union of the user's groups"""
        if type_id not in held:
            return True

        granted: set[ScopeOperation] = {operation for group_id in user.group_ids
                                        for operation in held[type_id].get(group_id, frozenset())}

        return all(operation in granted for operation in operation_list(operations))

    _install(monkeypatch, type_allows, list(held))


def _install(monkeypatch: pytest.MonkeyPatch, type_allows: Callable[[Any, Any, Any], bool],
             type_ids: list[Any]) -> None:
    """
    Puts the engine's answers on one per-Type decision: denied ids, filters, the Type lists and can()

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
        type_allows (Callable[[Any, Any, Any], bool]): The decision for one Type
        type_ids (list[Any]): The Types the decision knows - the others are unrestricted
    """
    def denied_type_ids(user: Any, operations: Any) -> list[int]:
        """The registered Types denied"""
        return sorted(type_id for type_id in type_ids if not type_allows(user, operations, type_id))

    def scope_filter(user: Any, operations: Any, type_id: Any = None) -> dict[str, Any]:
        """An exclusion of the denied Types; for one Type none or one matching nothing"""
        if type_id is not None:
            return {} if type_allows(user, operations, type_id) else {CmdbObjectKey.TYPE_ID.value: {'$in': []}}

        denied: list[int] = denied_type_ids(user, operations)

        return {CmdbObjectKey.TYPE_ID.value: {'$nin': denied}} if denied else {}

    def permitted_types_criteria(user: Any, operations: Any) -> dict[str, Any]:
        """The same exclusion on the Types' own key"""
        denied: list[int] = denied_type_ids(user, operations)

        return {TypeSchemaKey.PUBLIC_ID.value: {'$nin': denied}} if denied else {}

    def can(user: Any, operation: Any, before: Any = None, after: Any = None) -> SimpleNamespace:
        """Every state's Type must allow the operation"""
        states: list[Any] = [state for state in (before, after) if state is not None]

        return SimpleNamespace(allowed=all(type_allows(user, operation, state.get(CmdbObjectKey.TYPE_ID.value))
                                           for state in states))

    def scope_match_stages(user: Any, operations: Any) -> list[dict[str, Any]]:
        """The exclusion as one $match stage, none when nothing is denied"""
        criteria: dict[str, Any] = scope_filter(user, operations)

        return [{'$match': criteria}] if criteria else []

    def object_reach(user: Any, operations: Any) -> ObjectReach:
        """No conditional assignment: the denied Types are reached on no object, every other in full"""
        denied: DeniedTypes = DeniedTypes(ids=frozenset(denied_type_ids(user, operations)))

        return ObjectReach(full=denied, unreachable=denied, conditional=False)

    stand_ins: dict[str, Any] = {
        'type_reachable': type_allows,
        'can': can,
        'denied_type_ids': denied_type_ids,
        'unreachable_type_ids': denied_type_ids,
        'object_reach': object_reach,
        'scope_filter': scope_filter,
        'scope_match_stages': scope_match_stages,
        'permitted_types_criteria': permitted_types_criteria,
        'warm_scope_blocks': lambda _user, _documents: None,
    }

    for name, stand_in in stand_ins.items():
        _replace_everywhere(monkeypatch, name, stand_in)

    no_conditional_assignments(monkeypatch)


def _replace_everywhere(monkeypatch: pytest.MonkeyPatch, name: str, stand_in: Any) -> None:
    """
    Replaces an access engine function wherever a caller reaches it: on the engine package (a manager's
    ``access_engine()``, a module importing the package), in every loaded ``cmdb`` module that imported the function by
    name, and inside the engine's guards (``access_guards`` asks ``type_reachable`` and ``can``) and its record read
    scope (``record_read_scope``). The
    engine's other modules keep their own - what the engine decides internally is not the caller under test

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
        name (str): The function's name
        stand_in (Any): What answers instead
    """
    original: Any = getattr(access_engine, name)

    for module_name, module in list(sys.modules.items()):
        internal: bool = module_name.startswith(ENGINE_PACKAGE) and module_name not in (GUARDS_MODULE,
                                                                                         RECORD_SCOPE_MODULE)
        reaches: bool = module_name.startswith(CMDB_PACKAGE) and getattr(module, name, None) is original

        if reaches and not internal:
            monkeypatch.setattr(module, name, stand_in)

    monkeypatch.setattr(access_engine, name, stand_in)


def decide_without_assignments(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Makes ``can()``, the operations answer and the reach by Type read grants without any assignment for the rest of the
    test - every Type unrestricted

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
    """
    no_assignments: AccessGrants = build_grants([], [], [])
    monkeypatch.setattr(access_decision, 'load_grants', lambda _user: no_assignments)
    # No Type read for field classes either - the stubbed Types carry none
    monkeypatch.setattr(access_decision, 'type_field_classes', lambda _user, _type_id: {})
    monkeypatch.setattr(access_filters, 'load_grants', lambda _user: no_assignments)
    # The reach by Type too - a render keeps only the Type definitions the user reaches
    monkeypatch.setattr(access_reach, 'load_grants', lambda _user: no_assignments)
    # The scope blocks a render warms ahead of judging its page - none, without a conditional assignment
    monkeypatch.setattr(scope_evaluation, 'load_grants', lambda _user: no_assignments)
    monkeypatch.setattr(access_grants_reads, 'load_access_rules', lambda _user: ([], []))
    # No Field Rule either - the write funnels and the importer run none
    no_field_rules(monkeypatch)
    no_conditional_assignments(monkeypatch)


def no_field_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Makes the Field Rules read no rule for the rest of the test - a write that runs them (an IPAM unassign, a placement)
    changes nothing through them and reads no database for them

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
    """
    monkeypatch.setattr(rule_reads, 'load_active_rules', lambda _user: [])


def no_conditional_assignments(monkeypatch: pytest.MonkeyPatch) -> None:
    """
    Makes the stale-scope guards (``access_scope_guard``) read no conditional assignment and the Field Rule guards
    (``field_rule_guard``) no rule - nothing to judge, nothing more read

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
    """
    monkeypatch.setattr(access_scope_guard, '_conditional_assignments', lambda _user: [])
    monkeypatch.setattr(field_rule_guard, '_stored_rules', lambda _user: [])
