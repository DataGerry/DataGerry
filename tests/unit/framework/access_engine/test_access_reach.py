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
Unit tests for ``access_engine.access_reach`` - the reach by Type and the object judgement of records

The grants and the evaluation are stood in (servers granted where the site is fulda, routers granted to another
group only, switches granted in full, printers named by no role - denied by default); the objects manager is a
stand-in answering the existing Types, the Type ids the objects carry and the admitted ids.
Pinned: the split (full / conditional / unreached) per Type and operation, with no conditional assignment nothing is
judged; ``unreachable_type_ids`` lists only the unreached Types; ``admitted_object_ids`` reads nothing without
candidates or without a restricting filter, and otherwise one distinct of the candidates through ``scope_filter``;
``RecordReadScope`` admits full Types, hides unreached ones and reads only the conditional Types' objects
"""
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.access_engine import access_filters, access_reach
from cmdb.framework.access_engine import (
    administrator_grants,
    admitted_object_ids,
    build_grants,
    reach_of,
    unreachable_type_ids,
    RecordReadScope,
)
from cmdb.framework.access_engine.access_denial import DeniedTypes
from cmdb.framework.access_engine.scope_evaluation import build_scope_evaluation
from cmdb.framework.scope_compiler import ScopeContext
from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

SERVER, ROUTER, SWITCH, PRINTER = 11, 12, 13, 14
GROUP, OTHER_GROUP = 21, 22
USER: CmdbUser = CmdbUser(public_id=1, user_name='reach', active=True, group_ids=[GROUP])
NOW: datetime = datetime(2026, 11, 30, tzinfo=timezone.utc)
VIEW, EDIT, DELETE = ScopeOperation.VIEW, ScopeOperation.EDIT, ScopeOperation.DELETE
ADMITTED_SERVER, OTHER_SERVER, SWITCH_OBJECT, ROUTER_OBJECT, PRINTER_OBJECT = 101, 102, 103, 104, 105

GRANTS = build_grants(
    [{'public_id': 1, 'group_id': GROUP, 'role_id': 31, 'scope': [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]},
     {'public_id': 2, 'group_id': GROUP, 'role_id': 33, 'scope': '*'},
     {'public_id': 3, 'group_id': OTHER_GROUP, 'role_id': 32, 'scope': '*'}],
    [{'public_id': 31, 'types': [SERVER], 'operations': ['view', 'edit']},
     {'public_id': 32, 'types': [ROUTER], 'operations': ['view']},
     {'public_id': 33, 'types': [SWITCH], 'operations': ['view', 'edit', 'delete']}],
    [GROUP])


@pytest.fixture(name='objects_manager', autouse=True)
def fixture_engine(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The stood-in grants and evaluation, and an objects manager admitting ADMITTED_SERVER"""
    evaluation = build_scope_evaluation(
        tuple(entry for entry in GRANTS.entries if entry.conditional),
        [{'public_id': SERVER, 'fields': [{'name': 'site', 'type': 'text'}], 'render_meta': {'sections': []}}],
        ScopeContext(), NOW)

    for module in (access_filters, access_reach):
        monkeypatch.setattr(module, 'load_grants', lambda _user: GRANTS)
    monkeypatch.setattr(access_filters, 'load_scope_evaluation', lambda _user, _grants: evaluation)

    manager = MagicMock(name='objects_manager')
    manager.get_distinct.side_effect = lambda key, _criteria: (
        [SERVER, ROUTER, SWITCH, PRINTER] if key == 'type_id' else [ADMITTED_SERVER])
    manager.get_all_type_ids.return_value = [SERVER, ROUTER, SWITCH, PRINTER]
    monkeypatch.setattr(access_reach.ManagerProvider, 'get_manager', lambda *_args: manager)

    return manager


class TestTheSplit:
    """reach_of: full, conditional, unreached"""

    @pytest.mark.parametrize('type_id, admits, judges, hides', [
        (SWITCH, True, False, False),
        (PRINTER, False, False, True),
        (SERVER, False, True, False),
        (ROUTER, False, False, True),
    ], ids=['granted-in-full', 'named-by-no-role', 'conditional', 'another-groups'])
    def test_each_type_falls_into_one_class(self, type_id: int, admits: bool, judges: bool, hides: bool) -> None:
        """Exactly one of the three answers per Type"""
        reach = reach_of(GRANTS, VIEW)

        assert (reach.admits_type(type_id), reach.judges_objects(type_id), reach.hides_type(type_id)) == (
            admits, judges, hides)

    def test_an_operation_no_condition_grants_judges_nothing(self) -> None:
        """Delete: servers are simply denied"""
        reach = reach_of(GRANTS, DELETE)

        assert (reach.conditional, reach.judges_objects(SERVER), reach.hides_type(SERVER)) == (False, False, True)

    def test_several_operations_must_all_be_reached(self) -> None:
        """View + delete on servers: delete reaches no server"""
        assert reach_of(GRANTS, [VIEW, DELETE]).hides_type(SERVER)

    def test_an_administrator_reaches_every_type_in_full(self) -> None:
        """No Type judged, none hidden"""
        reach = reach_of(administrator_grants(), [VIEW, DELETE])

        assert not reach.conditional
        assert all((reach.admits_type(type_id), reach.hides_type(type_id)) == (True, False)
                   for type_id in (SERVER, ROUTER, SWITCH, PRINTER))

    def test_without_a_conditional_entry_nothing_is_judged_even_if_the_denials_differ(self) -> None:
        """The flag guards the judgement"""
        reach = access_reach.ObjectReach(DeniedTypes(ids=frozenset({SERVER})), DeniedTypes(), conditional=False)

        assert reach.judges_objects(SERVER) is False


class TestUnreachableTypeIds:
    """The no-grant list"""

    def test_only_the_unreached_types(self) -> None:
        """Routers and printers - not the conditionally held servers"""
        assert unreachable_type_ids(USER, VIEW) == [ROUTER, PRINTER]

    def test_with_an_operation_no_condition_grants_the_conditional_types_join(self) -> None:
        """Delete reaches no server, router or printer"""
        assert unreachable_type_ids(USER, DELETE) == [SERVER, ROUTER, PRINTER]


class TestAdmittedObjectIds:
    """One read of the candidates through scope_filter"""

    def test_no_candidate_reads_nothing(self, objects_manager: MagicMock) -> None:
        """Nothing to ask"""
        assert admitted_object_ids(USER, VIEW, []) == frozenset()
        objects_manager.get_distinct.assert_not_called()

    def test_a_filter_restricting_nothing_admits_every_candidate(self, objects_manager: MagicMock,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
        """Nothing is denied: no read"""
        monkeypatch.setattr(access_reach, 'scope_filter', lambda *_args: {})

        assert admitted_object_ids(USER, VIEW, [OTHER_SERVER, ADMITTED_SERVER]) == {OTHER_SERVER, ADMITTED_SERVER}
        objects_manager.get_distinct.assert_not_called()

    def test_the_candidates_are_read_through_the_scope_filter(self, objects_manager: MagicMock) -> None:
        """One distinct of public_id: the candidates, ascending and once each, AND the filter"""
        answered = admitted_object_ids(USER, VIEW, [OTHER_SERVER, ADMITTED_SERVER, OTHER_SERVER])

        assert answered == {ADMITTED_SERVER}
        key, criteria = objects_manager.get_distinct.call_args.args
        assert key == 'public_id'
        assert criteria == {'$and': [{'public_id': {'$in': [ADMITTED_SERVER, OTHER_SERVER]}},
                                     access_filters.scope_filter(USER, VIEW)]}

    @pytest.mark.parametrize('candidate', [None, 'x', True, 1.5], ids=['none', 'string', 'bool', 'float'])
    def test_anything_but_an_int_is_never_a_candidate(self, objects_manager: MagicMock, candidate: Any) -> None:
        """A drifted id is not asked about, and not admitted"""
        assert admitted_object_ids(USER, VIEW, [candidate]) == frozenset()
        objects_manager.get_distinct.assert_not_called()


class TestRecordReadScope:
    """The engine's record read scope: by Type first, the conditional objects read once and remembered"""

    @staticmethod
    def _hidden(records: list[tuple[Any, Any]]) -> frozenset[Any]:
        """The hidden objects of a batch of (Type, object) records"""
        return RecordReadScope(USER).hidden_ids({object_id: type_id for type_id, object_id in records})

    def test_full_types_admitted_unreached_hidden_conditional_read(self, objects_manager: MagicMock) -> None:
        """Only the servers' objects are read; the one not admitted, the router and the printer are hidden"""
        records = [(SERVER, ADMITTED_SERVER), (SERVER, OTHER_SERVER), (SWITCH, SWITCH_OBJECT),
                   (ROUTER, ROUTER_OBJECT), (PRINTER, PRINTER_OBJECT)]

        assert self._hidden(records) == {OTHER_SERVER, ROUTER_OBJECT, PRINTER_OBJECT}
        _, criteria = objects_manager.get_distinct.call_args.args
        assert criteria['$and'][0] == {'public_id': {'$in': [ADMITTED_SERVER, OTHER_SERVER]}}

    def test_no_conditional_record_reads_nothing(self, objects_manager: MagicMock) -> None:
        """Switches and routers only"""
        assert self._hidden([(SWITCH, SWITCH_OBJECT), (ROUTER, ROUTER_OBJECT)]) == {ROUTER_OBJECT}
        objects_manager.get_distinct.assert_not_called()

    def test_an_object_judged_once_is_remembered(self, objects_manager: MagicMock) -> None:
        """A later batch asks only for the objects not judged yet"""
        scope = RecordReadScope(USER)
        scope.hidden_ids({ADMITTED_SERVER: SERVER})
        scope.hidden_ids({ADMITTED_SERVER: SERVER, OTHER_SERVER: SERVER})

        asked = [call.args[1]['$and'][0]['public_id']['$in'] for call in objects_manager.get_distinct.call_args_list]
        assert asked == [[ADMITTED_SERVER], [OTHER_SERVER]]

    def test_the_four_answers(self) -> None:
        """Unreached Types, conditional judging, the filter and narrowing"""
        scope = RecordReadScope(USER)

        assert scope.unreachable_type_ids == access_filters.unreachable_type_ids(USER, VIEW)
        assert scope.judges_objects is True
        assert scope.object_filter() == access_filters.scope_filter(USER, VIEW)
        assert scope.narrow({'a': 1}) == {'$and': [{'a': 1}, access_filters.scope_filter(USER, VIEW)]}
        assert scope.hides_type(ROUTER) and not scope.hides_type(SWITCH)
        assert scope.hides_anything()

    def test_unscoped_reads_nothing_and_hides_nothing(self, objects_manager: MagicMock) -> None:
        """An internal caller"""
        scope = RecordReadScope(None)

        assert (scope.unreachable_type_ids, scope.judges_objects, scope.object_filter()) == ([], False, {})
        assert scope.narrow({'a': 1}) == {'a': 1}
        assert scope.hidden_ids({OTHER_SERVER: SERVER}) == frozenset()
        assert not scope.hides_anything()
        objects_manager.get_distinct.assert_not_called()
