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
Unit tests for the object-level filters with conditional assignments - the grants
and the evaluation stood in

Pinned: ``scope_filter`` adds one clause per conditional assignment (its Types AND its compiled scope) beside the full
grants (deny by default: an ``$in`` of the Types granted in full), an ``$and`` for several operations, the clause alone
for one Type; nothing conditional is the Type-only filter; ``record_scope_filter`` never adds a condition (history and
other collections, fail closed); ``object_record_scope_filter`` opens the records of the objects a condition matches now,
by their ids, and reads nothing without a conditional grant; the Type list
(``permitted_types_criteria``), ``type_reachable`` and ``operations_on_types`` count a conditional grant, the
Type-level ``denied_types`` / ``denied_type_ids`` do not; ``object_render_access`` judges the object's operations
"""
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.framework.access_engine import access_filters
from cmdb.framework.access_engine import access_decision
from cmdb.framework.access_engine import (
    build_grants,
    denied_types,
    can,
    object_field_access,
    object_render_access,
    operations_on_types,
    object_record_scope_filter,
    permitted_types_criteria,
    record_scope_filter,
    scope_filter,
    type_reachable,
)
from cmdb.framework.access_engine.scope_evaluation import build_scope_evaluation
from cmdb.framework.scope_compiler import ScopeContext
from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

SERVER: int = 11
ROUTER: int = 12
GROUP: int = 21
USER: CmdbUser = CmdbUser(public_id=1, user_name='conditional', active=True, group_ids=[GROUP])
NOW: datetime = datetime(2026, 11, 25, tzinfo=timezone.utc)
VIEW, EDIT = ScopeOperation.VIEW, ScopeOperation.EDIT
SITE_IS_FULDA: dict[str, Any] = {'fields': {'$elemMatch': {'name': 'site', 'value': {'$eq': 'fulda'}}}}


@pytest.fixture(autouse=True)
def fixture_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    """View + edit on servers where the site is fulda; routers granted to another group only"""
    grants = build_grants(
        [{'public_id': 1, 'group_id': GROUP, 'role_id': 31,
          'scope': [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]}],
        [{'public_id': 31, 'types': [SERVER], 'operations': ['view', 'edit']},
         {'public_id': 32, 'types': [ROUTER], 'operations': ['view']}],
        [GROUP])
    evaluation = build_scope_evaluation(
        tuple(entry for entry in grants.entries if entry.conditional),
        [{'public_id': SERVER, 'fields': [{'name': 'site', 'type': 'text'}], 'render_meta': {'sections': []}}],
        ScopeContext(), NOW)

    for module in (access_filters, access_decision):
        monkeypatch.setattr(module, 'load_grants', lambda _user: grants)
        monkeypatch.setattr(module, 'load_scope_evaluation', lambda _user, _grants: evaluation)


class TestScopeFilter:
    """Lists of objects"""

    def test_the_full_grants_or_the_condition_on_its_types(self) -> None:
        """No Type granted in full, servers granted where the site is fulda"""
        assert scope_filter(USER, VIEW) == {'$or': [
            {'type_id': {'$in': []}},
            {'$and': [{'type_id': {'$in': [SERVER]}}, {'$and': [SITE_IS_FULDA]}]},
        ]}

    def test_one_type_is_the_condition_alone(self) -> None:
        """No type clause needed"""
        assert scope_filter(USER, VIEW, SERVER) == {'$or': [{'type_id': {'$in': []}}, {'$and': [SITE_IS_FULDA]}]}

    def test_several_operations_must_all_hold(self) -> None:
        """An $and of the per-operation filters"""
        assert scope_filter(USER, [VIEW, EDIT]) == {'$and': [scope_filter(USER, VIEW), scope_filter(USER, EDIT)]}

    def test_an_operation_no_condition_grants_is_type_only(self) -> None:
        """Delete: nothing conditional - as before"""
        assert scope_filter(USER, ScopeOperation.DELETE) == {'type_id': {'$in': []}}

    def test_records_never_take_a_condition(self) -> None:
        """History: a Type held only conditionally is denied"""
        assert record_scope_filter(USER, VIEW) == {'type_id': {'$in': []}}


@pytest.fixture(name='objects_manager')
def fixture_objects_manager(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The objects manager stood in: the conditionally granted objects' distinct ids"""
    objects_manager = MagicMock()
    objects_manager.get_distinct.return_value = [7, 3, '9', True, None]
    provider = MagicMock()
    provider.get_manager.return_value = objects_manager
    monkeypatch.setattr(access_filters, 'ManagerProvider', provider)

    return objects_manager


class TestObjectRecordScopeFilter:
    """Records naming an object: the stamped Type in full, else the object as it is stored now"""

    def test_the_conditionally_granted_objects_open_their_records(self, objects_manager: MagicMock) -> None:
        """The ids read once (whole numbers only, ascending), beside the Type filter"""
        assert object_record_scope_filter(USER, VIEW, 'object_id') == {'$or': [
            {'type_id': {'$in': []}}, {'object_id': {'$in': [3, 7]}}]}

        key, criteria = objects_manager.get_distinct.call_args.args
        assert key == 'public_id'
        assert criteria == {'$and': [{'$nor': [{'type_id': {'$in': []}}]}, scope_filter(USER, [VIEW])]}

    def test_no_matching_object_is_the_type_filter(self, objects_manager: MagicMock) -> None:
        """Nothing to open"""
        objects_manager.get_distinct.return_value = []

        assert object_record_scope_filter(USER, VIEW, 'object_id') == record_scope_filter(USER, VIEW)

    def test_an_operation_no_condition_grants_reads_no_object(self, objects_manager: MagicMock) -> None:
        """Delete: the Type filter alone"""
        assert object_record_scope_filter(USER, ScopeOperation.DELETE, 'object_id') == {'type_id': {'$in': []}}
        objects_manager.get_distinct.assert_not_called()

    def test_nothing_denied_reads_no_object(self, objects_manager: MagicMock) -> None:
        """Every Type held - no filter"""
        with patch.object(access_filters, 'record_scope_filter', return_value={}):
            assert object_record_scope_filter(USER, VIEW, 'object_id') == {}

        objects_manager.get_distinct.assert_not_called()

    def test_the_key_names_where_the_record_holds_the_object(self, objects_manager: MagicMock) -> None:
        """Any collection's key"""
        assert object_record_scope_filter(USER, VIEW, 'ref')['$or'][1] == {'ref': {'$in': [3, 7]}}


class TestTypeAnswers:
    """Some objects versus every object"""

    def test_the_reachable_answers_count_the_condition(self) -> None:
        """Type list, single Type, operations"""
        assert permitted_types_criteria(USER, VIEW) == {'public_id': {'$in': [SERVER]}}
        assert type_reachable(USER, VIEW, SERVER) and not type_reachable(USER, VIEW, ROUTER)
        assert operations_on_types(USER, [SERVER])[SERVER] == [VIEW, EDIT]

    def test_the_type_level_gates_stay_closed(self) -> None:
        """Fail closed"""
        assert denied_types(USER, VIEW).denies(SERVER)


@pytest.mark.parametrize('site, expected', [('fulda', ['view', 'edit']), ('kassel', [])],
                         ids=['in-scope', 'out-of-scope'])
def test_the_render_s_operations_judge_the_object(site: str, expected: list[str]) -> None:
    """Create counts only when reachable - not granted here"""
    document = {'public_id': 5, 'type_id': SERVER, 'fields': [{'name': 'site', 'value': site}]}

    assert object_render_access(USER, document, [])[0] == expected


SITE_FIELDS: list[dict[str, Any]] = [{'name': 'site', 'type': 'text'}, {'name': 'host', 'type': 'text'}]


@pytest.mark.parametrize('site', ['fulda', 'kassel'])
def test_the_render_access_answers_what_each_check_answers(site: str) -> None:
    """The combined answer is the per-operation can() and object_field_access, object by object"""
    document = {'public_id': 5, 'type_id': SERVER, 'fields': [{'name': 'site', 'value': site}]}

    operations, field_access = object_render_access(USER, document, SITE_FIELDS)

    assert operations == [operation.value for operation in ScopeOperation if operation is not ScopeOperation.CREATE
                          and can(USER, operation, document, document if operation is EDIT else None).allowed]
    assert field_access == object_field_access(USER, document, SITE_FIELDS)


def test_the_render_access_computes_the_object_block_once() -> None:
    """View and edit both conditional: the object is prepared once, not per operation and per field check"""
    document = {'public_id': 5, 'type_id': SERVER, 'fields': [{'name': 'site', 'value': 'fulda'}]}
    evaluation = access_decision.load_scope_evaluation(USER, None)

    with patch.object(type(evaluation), 'with_block', autospec=True,
                      side_effect=lambda _self, state, *_granting: dict(state)) as with_block:
        object_render_access(USER, document, SITE_FIELDS)

    with_block.assert_called_once()
