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
The reads behind applying the Field Rules to an object write

The active rules are read once per request and tenant (the bulk writes and the import share them); the writing user's
person only when a rule that fires sets ``${user.person}``, and then once per request and user. Nothing is read for a
Type no rule covers beyond the one rule read
"""
from collections.abc import Collection
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any

from flask import abort

from cmdb.manager import FieldRulesManager, ObjectsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.type_model import CmdbType
from cmdb.models.object_model import CmdbObjectKey
from cmdb.models.user_model import CmdbUser
from cmdb.utils.request_scoped_cache import request_cache
from cmdb.framework.scope_compiler import ScopeReferences, ScopeResolver
from cmdb.framework.field_rules.rule_engine import RuleApplication, apply_rules, rules_on_type
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'apply_field_rules_or_refuse',
    'detach_field_entries',
    'load_active_rules',
    'run_field_rules',
    'user_person_id',
]

# The request attribute the active rules are kept under, per tenant database
RULES_CACHE_KEY: str = 'field_rules_cache'
# The request attribute the writing users' persons are kept under, per tenant database and user
USER_PERSON_CACHE_KEY: str = 'field_rules_user_person_cache'


def load_active_rules(user: CmdbUser) -> list[dict[str, Any]]:
    """
    The active Field Rules of the user's tenant, read once per request

    Args:
        user (CmdbUser): The writing user - names the tenant

    Raises:
        FieldRulesManagerGetError: When the read fails (a failed read is not kept)

    Returns:
        list[dict[str, Any]]: The rules, ascending by public_id
    """
    cache: dict[Any, Any] | None = request_cache(RULES_CACHE_KEY)
    key: str | None = ManagerProvider.tenant_database(user)

    if cache is not None and key in cache:
        return cache[key]

    manager: FieldRulesManager = ManagerProvider.get_manager(ManagerType.FIELD_RULES, user)
    rules: list[dict[str, Any]] = manager.active_rules()

    if cache is not None:
        cache[key] = rules

    return rules


def run_field_rules(user: CmdbUser, before: dict[str, Any] | None, after: dict[str, Any],
                    type_fields: list[dict[str, Any]], mds_names: Collection[str]) -> RuleApplication:
    """
    Applies the active rules to one object write - after the write check, before the validation of the final state

    Args:
        user (CmdbUser): The writing user
        before (dict[str, Any] | None): The stored object; None for a create
        after (dict[str, Any]): The object as it would be stored - the rules' values are written into it
        type_fields (list[dict[str, Any]]): The object's Type's field definitions
        mds_names (Collection[str]): Its fields in multi-data sections

    Raises:
        FieldRulesManagerGetError | ScopeResolutionError: When a read fails

    Returns:
        RuleApplication: What the rules changed, and the problems when a value would be invalid
    """
    covering: list[Any] = rules_on_type(load_active_rules(user), after.get(CmdbObjectKey.TYPE_ID.value))

    if not covering:
        return RuleApplication()

    return apply_rules(covering, before, after, type_fields, mds_names, datetime.now(timezone.utc),
                       lambda: user_person_id(user))


def user_person_id(user: CmdbUser) -> int | None:
    """
    The person the user sync links to the writing user - ``${user.person}`` - read once per request and user

    Args:
        user (CmdbUser): The writing user

    Raises:
        ScopeResolutionError: When the read fails (a failed read is not kept)

    Returns:
        int | None: The person's public_id; None when no person is linked
    """
    cache: dict[Any, Any] | None = request_cache(USER_PERSON_CACHE_KEY)
    key: tuple[str | None, int] = (ManagerProvider.tenant_database(user), user.public_id)

    if cache is not None and key in cache:
        return cache[key]

    objects: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, user)
    person_ids: tuple[int, ...] = ScopeResolver(objects).resolve(user, ScopeReferences(True, False)).person_ids
    person_id: int | None = person_ids[0] if person_ids else None

    if cache is not None:
        cache[key] = person_id

    return person_id


def detach_field_entries(state: dict[str, Any]) -> None:
    """
    Gives a state its own ``fields`` list and entries, so a rule value written into it reaches no other document

    A state built as a shallow copy of the stored object (the IPAM and placement writes build theirs that way) shares
    the stored field entries; the rules write into an entry in place, which would change the stored document too -
    and with it the diff and the change log's before

    Args:
        state (dict[str, Any]): The object as it would be stored (its ``fields`` replaced in place)
    """
    entries: Any = state.get(CmdbObjectKey.FIELDS.value)

    if isinstance(entries, list):
        state[CmdbObjectKey.FIELDS.value] = [dict(entry) if isinstance(entry, dict) else entry for entry in entries]


def apply_field_rules_or_refuse(user: CmdbUser, before: dict[str, Any] | None, after: dict[str, Any],
                                object_type: CmdbType) -> list[dict[str, Any]]:
    """
    Runs the active rules on an object write that passed its write check - their values written into the state - and
    refuses the write when a value a rule sets would be invalid

    Every user-initiated object write runs it: the object routes, the location moves, the Rack membership and the IPAM
    unassigns (the import refuses its row itself, through ``run_field_rules``)

    Args:
        user (CmdbUser): The writing user
        before (dict[str, Any] | None): The stored object; None for a create
        after (dict[str, Any]): The object as it would be stored (changed in place)
        object_type (CmdbType): The Type the object is stored as

    Raises:
        HTTPException: 400 naming the rule whose value the field would refuse
        FieldRulesManagerGetError | ScopeResolutionError: When a read fails

    Returns:
        list[dict[str, Any]]: What the rules changed - the object log records it; empty when nothing
    """
    detach_field_entries(after)
    application: RuleApplication = run_field_rules(user, before, after, object_type.get_fields() or [],
                                                   object_type.get_all_mds_fields())

    if application.problems:
        abort(HTTPStatus.BAD_REQUEST, ' '.join(application.problems))

    return application.changes
