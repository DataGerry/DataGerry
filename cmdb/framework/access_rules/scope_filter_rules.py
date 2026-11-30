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
The write rules of a saved scope filter: its name is unique and its conditions are well formed. No Type or field is
checked - a filter names no scope role, so the assignment it is copied into judges the conditions against its role
"""
from typing import Any

from cmdb.manager.scope_filters_manager import ScopeFiltersManager
from cmdb.models.access_model import ScopeFilterKey
from cmdb.framework.access_rules.access_rule_constants import AccessRuleMessage
from cmdb.framework.access_rules.access_rule_reads import clashes
from cmdb.framework.scope_compiler import canonical_blocks, scope_shape_problems
# -------------------------------------------------------------------------------------------------------------------- #


def scope_filter_name_taken(manager: ScopeFiltersManager, name: str, own_id: int | None = None) -> str | None:
    """
    Refuses a scope filter under a name another one carries - one count

    Args:
        manager (ScopeFiltersManager): The scope filters of the request's database
        name (str): The name the filter would carry
        own_id (int | None): The filter being updated; None for a create

    Raises:
        BaseManagerGetError: When the count fails

    Returns:
        str | None: The problem, or None when the name is free
    """
    if clashes(manager, {ScopeFilterKey.NAME.value: name}, own_id):
        return AccessRuleMessage.SCOPE_FILTER_NAME_TAKEN.value.format(name=name)

    return None


def scope_filter_problems(manager: ScopeFiltersManager, scope_filter: dict[str, Any],
                          own_id: int | None = None) -> list[str]:
    """
    Judges a scope filter as it would be stored: every shape problem of its conditions, and a taken name

    Args:
        manager (ScopeFiltersManager): The scope filters of the request's database
        scope_filter (dict[str, Any]): The filter as it would be stored - an update already completed
        own_id (int | None): The filter being updated; None for a create

    Raises:
        BaseManagerGetError: When the name count fails

    Returns:
        list[str]: The problems, empty when the filter may be stored
    """
    problems: list[str] = list(scope_shape_problems(scope_filter[ScopeFilterKey.SCOPE.value]))
    taken: str | None = scope_filter_name_taken(manager, scope_filter[ScopeFilterKey.NAME.value], own_id)

    if taken:
        problems.append(taken)

    return problems


def canonical_scope_filter(scope_filter: dict[str, Any]) -> dict[str, Any]:
    """
    The filter with its conditions in the spelling an assignment stores them in - so copying it into an assignment
    changes nothing

    Args:
        scope_filter (dict[str, Any]): A filter whose conditions passed ``scope_shape_problems``

    Returns:
        dict[str, Any]: A new document, the conditions canonical
    """
    return {**scope_filter,
            ScopeFilterKey.SCOPE.value: canonical_blocks(scope_filter[ScopeFilterKey.SCOPE.value])}
