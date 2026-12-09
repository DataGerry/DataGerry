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
Unit tests for conditional assignments in the access engine - pure: grants built from
documents, the evaluation built by ``build_scope_evaluation``

Pinned: a conditional assignment never counts in ``granted`` (Type-level answers stay fail closed), but counts in
``reachable`` / ``may``; a malformed scope grants nothing; ``decide`` allows a Type held only
conditionally on a state the condition matches - judging every state (an edit may neither leave nor enter the scope),
field writing per matching assignment (beside a full grant too - they add up) on every judged state, so an edit cannot
move an object into a wider scope to write what the stored state forbids, the trace naming it; an entry whose
fields no longer resolve grants nothing; a location or network condition judges each state by the scope block computed
for it, never by one it carries
"""
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.access_engine import (
    AccessDecisionStep,
    AccessGrants,
    ScopeEvaluation,
    build_grants,
    decide,
    grants_within_scope,
)
from cmdb.framework.access_engine import access_decision
from cmdb.framework.access_engine.access_denial import denied_for
from cmdb.framework.access_engine import scope_evaluation
from cmdb.framework.access_engine.scope_evaluation import (
    ConditionalGrant,
    build_scope_evaluation,
    reads_scope_block,
    type_field_views,
    warm_scope_blocks,
)
from cmdb.framework.scope_compiler import ScopeContext
from cmdb.models.access_model import ALL_TYPES, ScopeOperation
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectScopeKey

from cmdb.errors.manager import BaseManagerGetError, BaseManagerIterationError
from cmdb.errors.scope_compiler import ScopeResolutionError
# -------------------------------------------------------------------------------------------------------------------- #

SERVER: int = 11
ROUTER: int = 12
GROUP: int = 21
SITE: int = 41
SITE_NODE: int = 51
OTHER_NODE: int = 52
NOW: datetime = datetime(2026, 11, 25, tzinfo=timezone.utc)
VIEW, CREATE, EDIT, DELETE = ScopeOperation.VIEW, ScopeOperation.CREATE, ScopeOperation.EDIT, ScopeOperation.DELETE
WITHIN_OBJECT_ID: int = 7
SCOPE: list[dict[str, Any]] = [{'field': 'site', 'op': 'equals', 'value': 'fulda'}]
TYPE_DOCUMENTS: list[dict[str, Any]] = [{'public_id': SERVER, 'fields': [{'name': 'site', 'type': 'text'}],
                                         'render_meta': {'sections': []}}]


def _role(public_id: int, types: Any, operations: list[str], writes: bool = True) -> dict[str, Any]:
    """A stored scope role"""
    return {'public_id': public_id, 'types': types, 'operations': operations, 'write_regular_fields': writes}


def _assignment(public_id: int, role_id: int, scope: Any) -> dict[str, Any]:
    """A stored assignment of the user's group"""
    return {'public_id': public_id, 'group_id': GROUP, 'role_id': role_id, 'scope': scope}


def _grants(scope: Any = None, writes: bool = True) -> AccessGrants:
    """View / edit / create on servers where the site is fulda; full view on routers"""
    return build_grants([_assignment(1, 31, SCOPE if scope is None else scope), _assignment(2, 32, '*')],
                        [_role(31, [SERVER], ['view', 'edit', 'create'], writes), _role(32, [ROUTER], ['view'])],
                        [GROUP])


def _object(site: Any, type_id: int = SERVER, **extra: Any) -> dict[str, Any]:
    """A server in a site"""
    return {'public_id': 5, 'type_id': type_id, 'fields': [{'name': 'site', 'value': site}, *extra.get('more', [])]}


def _evaluation(grants: AccessGrants, documents: list[dict[str, Any]] | None = None) -> ScopeEvaluation:
    """The grants' conditional entries compiled"""
    entries = tuple(entry for entry in grants.entries if entry.conditional)

    return build_scope_evaluation(entries, TYPE_DOCUMENTS if documents is None else documents, ScopeContext(), NOW)


class TestGrantsWithinScope:
    """grants_within_scope - what own reach and delegation measure an assignment's scope against"""

    def test_a_scope_carrying_the_condition_grants_in_full(self) -> None:
        """Inside it the condition always matches - granted, regular writing and the trace name the assignment"""
        within = grants_within_scope(_grants(), [*SCOPE, {'within': WITHIN_OBJECT_ID}])

        assert within.allows(EDIT, SERVER) and within.writes_regular_fields(EDIT, SERVER)
        assert within.granting_assignment_ids(EDIT, SERVER) == [1]
        assert not within.administrator

    @pytest.mark.parametrize('scope', [
        '*', [{'within': WITHIN_OBJECT_ID}], [{'field': 'site', 'op': 'equals', 'value': 'hanau'}],
    ], ids=['every-object', 'other-condition', 'other-value'])
    def test_any_other_scope_changes_nothing(self, scope: Any) -> None:
        """The very grants come back - a Type held only conditionally stays denied"""
        grants = _grants()

        assert grants_within_scope(grants, scope) is grants
        assert not grants.allows(EDIT, SERVER)

    def test_a_user_token_condition_is_never_held(self) -> None:
        """The token stands for whoever is judged"""
        mine: list[dict[str, Any]] = [{'field': 'owner', 'op': 'equals', 'value': {'user': 'person'}}]
        grants = _grants(scope=mine)

        assert not grants_within_scope(grants, mine).allows(VIEW, SERVER)


class TestGrants:
    """build_grants with a conditional assignment"""

    def test_it_grants_only_reachably(self) -> None:
        """Not in granted - every Type-level answer stays closed; in reachable / may"""
        grants = _grants()

        assert not grants.allows(VIEW, SERVER) and grants.may(VIEW, SERVER)
        assert not grants.may(DELETE, SERVER)
        assert denied_for(grants, VIEW).denies(SERVER) and not denied_for(grants, VIEW, reachable=True).denies(SERVER)
        assert [entry.assignment_id for entry in grants.conditional_entries(VIEW, SERVER)] == [1]
        assert grants.granting_assignment_ids(VIEW, SERVER) == []

    def test_a_malformed_scope_grants_nothing(self) -> None:
        """Neither in full nor conditionally"""
        grants = _grants(scope=[{'field': 'site'}])

        assert not grants.allows(VIEW, SERVER) and not grants.may(VIEW, SERVER)
        assert [entry.assignment_id for entry in grants.entries] == [2]


class TestDecide:
    """Objects of a Type held only conditionally"""

    @pytest.mark.parametrize('operation, before, after, allowed', [
        (VIEW, _object('fulda'), None, True),
        (VIEW, _object('kassel'), None, False),
        (VIEW, _object(None), None, False),
        (CREATE, None, _object('fulda'), True),
        (CREATE, None, _object('kassel'), False),
        (EDIT, _object('fulda'), _object('fulda'), True),
        (EDIT, _object('fulda'), _object('kassel'), False),
        (EDIT, _object('kassel'), _object('fulda'), False),
        (DELETE, _object('fulda'), None, False),
    ], ids=['view-in', 'view-out', 'view-empty', 'create-in', 'create-out', 'edit-in', 'edit-out-of-scope',
            'edit-into-scope', 'delete-not-granted'])
    def test_every_judged_state_must_match(self, operation: ScopeOperation, before: Any, after: Any,
                                           allowed: bool) -> None:
        """Nobody moves an object out of their scope or into it from outside"""
        grants = _grants()

        assert decide(grants, operation, before, after, evaluation=_evaluation(grants)).allowed is allowed

    @pytest.mark.parametrize('operation, before, after, allowed', [
        (CREATE, None, {'public_id': 5, 'type_id': SERVER, 'placed_in': SITE_NODE}, True),
        (CREATE, None, {'public_id': 5, 'type_id': SERVER, 'placed_in': OTHER_NODE}, False),
        (EDIT, {'public_id': 5, 'type_id': SERVER, 'placed_in': SITE_NODE},
         {'public_id': 5, 'type_id': SERVER, 'placed_in': OTHER_NODE}, False),
        (EDIT, {'public_id': 5, 'type_id': SERVER, 'placed_in': SITE_NODE},
         {'public_id': 5, 'type_id': SERVER, 'placed_in': SITE_NODE}, True),
    ], ids=['create-inside', 'create-outside', 'edit-moving-out', 'edit-staying'])
    def test_a_within_condition_judges_each_states_own_block(self, operation: ScopeOperation, before: Any,
                                                              after: Any, allowed: bool) -> None:
        """
        The block is computed for the judged state - a stored block it carries is ignored: the create of a new
        object inside passes, an edit moving one out does not
        """
        grants = _grants(scope=[{'within': SITE}])
        entries = tuple(entry for entry in grants.entries if entry.conditional)
        blocks = MagicMock()
        blocks.block_of.side_effect = lambda state: {'locations': [SITE] if state['placed_in'] == SITE_NODE else [9]}
        stale = {'_scope': {'locations': [SITE]}}
        evaluation = build_scope_evaluation(entries, TYPE_DOCUMENTS, ScopeContext(), NOW, blocks)

        assert decide(grants, operation, before and {**before, **stale}, {**after, **stale},
                      evaluation=evaluation).allowed is allowed

    def test_a_block_that_cannot_be_read_is_the_resolution_error(self) -> None:
        """A 500 like a failed grants read"""
        grants = _grants(scope=[{'within': SITE}])
        blocks = MagicMock()
        blocks.block_of.side_effect = BaseManagerIterationError('down')
        evaluation = build_scope_evaluation(tuple(entry for entry in grants.entries if entry.conditional),
                                            TYPE_DOCUMENTS, ScopeContext(), NOW, blocks)

        with pytest.raises(ScopeResolutionError):
            evaluation.matching(VIEW, _object('fulda'))

    def test_no_location_or_network_condition_computes_no_block(self) -> None:
        """Nothing read for a field comparison"""
        assert not reads_scope_block(tuple(entry for entry in _grants().entries if entry.conditional))
        assert reads_scope_block(tuple(entry for entry in _grants(scope=[{'in_network': 3}]).entries
                                       if entry.conditional))

    def test_without_an_evaluation_a_conditional_type_is_refused(self) -> None:
        """Fail closed"""
        decision = decide(_grants(), VIEW, _object('fulda'))

        assert (decision.allowed, decision.step, decision.type_id) == (False, AccessDecisionStep.SCOPE, SERVER)

    def test_field_writing_is_judged_on_the_matching_assignment(self) -> None:
        """Its role writes no regular field - a changed field is refused"""
        grants = _grants(writes=False)
        decision = decide(grants, EDIT, _object('fulda'), _object('fulda', more=[{'name': 'x', 'value': 1}]),
                          evaluation=_evaluation(grants))

        assert (decision.allowed, decision.step, decision.refused_fields) == (
            False, AccessDecisionStep.FIELD_CLASS, ('x',))

    def test_a_trace_names_the_matching_assignment(self) -> None:
        """The conditional one"""
        grants = _grants()

        assert decide(grants, VIEW, _object('fulda'), trace=True, evaluation=_evaluation(grants)).assignment_ids == (1,)

    def test_a_full_grant_on_another_type_is_untouched(self) -> None:
        """Routers by the unconditional assignment"""
        grants = _grants()

        assert decide(grants, VIEW, _object(None, ROUTER), evaluation=_evaluation(grants)).allowed


class TestEveryStateDecidesTheFieldWrites:
    """A changed field must be writable under the grants of the stored state and of the new one"""

    @staticmethod
    def _closed_and_open() -> tuple[AccessGrants, ScopeEvaluation]:
        """Edit everywhere on servers; writing fields only where the status is open"""
        grants = build_grants(
            [_assignment(1, 31, [{'field': 'status', 'op': 'equals', 'value': 'closed'}]),
             _assignment(2, 32, [{'field': 'status', 'op': 'equals', 'value': 'open'}])],
            [_role(31, [SERVER], ['view', 'edit'], writes=False), _role(32, [SERVER], ['view', 'edit'])], [GROUP])
        documents = [{'public_id': SERVER, 'fields': [{'name': 'status', 'type': 'text'},
                                                      {'name': 'owner', 'type': 'text'}],
                      'render_meta': {'sections': []}}]

        return grants, _evaluation(grants, documents)

    @staticmethod
    def _server(status: str, owner: str) -> dict[str, Any]:
        """A server with a status and an owner"""
        return {'public_id': 5, 'type_id': SERVER,
                'fields': [{'name': 'status', 'value': status}, {'name': 'owner', 'value': owner}]}

    def test_reopening_an_object_does_not_unlock_its_fields(self) -> None:
        """Closed -> open with a new owner: the closed state writes no field, so both changes are refused"""
        grants, evaluation = self._closed_and_open()
        decision = decide(grants, EDIT, self._server('closed', 'a'), self._server('open', 'b'), evaluation=evaluation)

        assert not decision.allowed
        assert decision.step is AccessDecisionStep.FIELD_CLASS
        assert set(decision.refused_fields) == {'status', 'owner'}

    def test_an_open_object_is_written(self) -> None:
        """Open in both states"""
        grants, evaluation = self._closed_and_open()

        assert decide(grants, EDIT, self._server('open', 'a'), self._server('open', 'b'), evaluation=evaluation).allowed

    def test_a_closed_object_stays_unwritable(self) -> None:
        """Closed in both states"""
        grants, evaluation = self._closed_and_open()
        decision = decide(grants, EDIT, self._server('closed', 'a'), self._server('closed', 'b'),
                          evaluation=evaluation)

        assert decision.refused_fields == ('owner',)


def test_an_entry_whose_fields_no_longer_resolve_grants_nothing() -> None:
    """The role's Types carry no 'site' any more - the entry is left out"""
    grants = _grants()
    evaluation = _evaluation(grants, [{'public_id': SERVER, 'fields': [], 'render_meta': {'sections': []}}])

    assert not evaluation.grants
    assert not decide(grants, VIEW, _object('fulda'), evaluation=evaluation).allowed


def test_is_empty_on_a_role_over_types_without_the_field_grants_only_the_carriers() -> None:
    """Servers carry 'site', routers do not: an empty site opens the servers without one, never a router"""
    grants = build_grants([_assignment(1, 31, [{'field': 'site', 'op': 'is_empty'}])],
                          [_role(31, [SERVER, ROUTER], ['view'])], [GROUP])
    evaluation = _evaluation(grants, [*TYPE_DOCUMENTS, {'public_id': ROUTER, 'fields': [],
                                                        'render_meta': {'sections': []}}])

    assert decide(grants, VIEW, {'public_id': 5, 'type_id': SERVER, 'fields': []}, evaluation=evaluation).allowed
    assert not decide(grants, VIEW, {'public_id': 6, 'type_id': ROUTER, 'fields': []}, evaluation=evaluation).allowed


def test_the_evaluation_keeps_the_tokens_it_was_compiled_with() -> None:
    """An explanation marks the conditions with them instead of resolving the tokens again"""
    grants = _grants()
    context = ScopeContext(person_ids=(3,), group_ids=(4, 5))
    entries = tuple(entry for entry in grants.entries if entry.conditional)

    assert build_scope_evaluation(entries, TYPE_DOCUMENTS, context, NOW).context == context
    assert ScopeEvaluation().context == ScopeContext()


def test_given_views_are_compiled_against_instead_of_the_documents() -> None:
    """Views built once serve several compilations - the documents are not read again"""
    grants = _grants()
    entries = tuple(entry for entry in grants.entries if entry.conditional)

    with_views = build_scope_evaluation(entries, [], ScopeContext(), NOW, views=type_field_views(TYPE_DOCUMENTS))

    assert [grant.entry.assignment_id for grant in with_views.grants] == [1]
    assert not build_scope_evaluation(entries, [], ScopeContext(), NOW).grants


class TestAFullAndAConditionalGrantAddUp:
    """A full grant on the Type that writes no field, a conditional one on it that writes the regular fields"""

    @staticmethod
    def _grants() -> AccessGrants:
        """Full view / edit on servers without field rights; conditional view / edit where the site is fulda, with"""
        return build_grants([_assignment(1, 31, SCOPE), _assignment(3, 33, '*')],
                            [_role(31, [SERVER], ['view', 'edit'], writes=True),
                             _role(33, [SERVER], ['view', 'edit'], writes=False)],
                            [GROUP])

    @staticmethod
    def _edit(site: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """An edit of a server in the site that changes field x"""
        return _object(site), _object(site, more=[{'name': 'x', 'value': 1}])

    def test_the_matching_conditional_grant_writes_the_field(self) -> None:
        """The full grant does not hide it - assignments add up, never deny"""
        grants = self._grants()

        assert decide(grants, EDIT, *self._edit('fulda'), evaluation=_evaluation(grants)).allowed

    def test_where_the_condition_is_not_met_only_the_full_grant_counts(self) -> None:
        """Another site: the full grant allows the edit but writes no field"""
        grants = self._grants()
        decision = decide(grants, EDIT, *self._edit('berlin'), evaluation=_evaluation(grants))

        assert (decision.allowed, decision.step, decision.refused_fields) == (
            False, AccessDecisionStep.FIELD_CLASS, ('x',))

    def test_a_trace_names_both_assignments(self) -> None:
        """The matching conditional one beside the full one"""
        grants = self._grants()

        assert decide(grants, VIEW, _object('fulda'), trace=True,
                      evaluation=_evaluation(grants)).assignment_ids == (1, 3)

    def test_a_view_without_a_trace_evaluates_no_condition(self) -> None:
        """Nothing to collect them for - the full grant decides alone"""
        evaluation = MagicMock()

        assert decide(self._grants(), VIEW, _object('fulda'), evaluation=evaluation).allowed
        evaluation.matching.assert_not_called()

    @pytest.mark.parametrize('site, unwritable', [('fulda', ()), ('berlin', ('x',))])
    def test_unwritable_fields_counts_the_matching_grant_too(self, monkeypatch: pytest.MonkeyPatch, site: str,
                                                             unwritable: tuple[str, ...]) -> None:
        """The form and the required rule ask the same question as the write"""
        grants = self._grants()
        monkeypatch.setattr(access_decision, 'load_grants', lambda _user: grants)
        monkeypatch.setattr(access_decision, 'load_scope_evaluation', lambda _user, _grants: _evaluation(grants))

        assert access_decision.unwritable_fields(MagicMock(), _object(site), ['x'], EDIT, {}) == unwritable


class TestWarmScopeBlocks:
    """warm_scope_blocks: a page's blocks computed at once into the request's evaluation"""

    USER: Any = MagicMock(public_id=61)

    @staticmethod
    def _stub(monkeypatch: pytest.MonkeyPatch, grants: AccessGrants, blocks: Any,
              reads_block: bool = True) -> MagicMock:
        """The grants and the evaluation stood in - the conditional grant reading a block; answers the loader"""
        conditional = tuple(ConditionalGrant(entry, {}, reads_block) for entry in grants.entries if entry.conditional)
        loader = MagicMock(return_value=ScopeEvaluation(conditional, blocks))
        monkeypatch.setattr(scope_evaluation, 'load_grants', lambda _user: grants)
        monkeypatch.setattr(scope_evaluation, 'load_scope_evaluation', loader)

        return loader

    def test_the_page_is_computed_with_one_call(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Every document handed over together"""
        blocks = MagicMock()
        self._stub(monkeypatch, _grants(), blocks)
        documents: list[dict[str, Any]] = [_object('fulda'), _object('kassel')]

        warm_scope_blocks(self.USER, documents)

        blocks.blocks_of.assert_called_once_with(documents)

    def test_only_the_objects_a_block_reading_condition_judges(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A router - no condition on its Type - is given no block"""
        blocks = MagicMock()
        self._stub(monkeypatch, _grants(), blocks)
        server, router = _object('fulda'), _object('fulda', ROUTER)

        warm_scope_blocks(self.USER, [server, router])

        blocks.blocks_of.assert_called_once_with([server])

    def test_conditions_reading_no_block_warm_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The evaluation computes blocks for another condition, none of them reading one here"""
        blocks = MagicMock()
        self._stub(monkeypatch, _grants(), blocks, reads_block=False)

        warm_scope_blocks(self.USER, [_object('fulda')])

        blocks.blocks_of.assert_not_called()

    @pytest.mark.parametrize('documents, scope', [([], None), ([_object('fulda')], '*')],
                             ids=['no documents', 'no conditional assignment'])
    def test_nothing_is_read_without_a_page_or_a_condition(self, monkeypatch: pytest.MonkeyPatch,
                                                           documents: list[dict[str, Any]], scope: Any) -> None:
        """No evaluation loaded"""
        loader = self._stub(monkeypatch, _grants(scope), MagicMock())

        warm_scope_blocks(self.USER, documents)

        loader.assert_not_called()

    def test_conditions_reading_no_block_compute_none(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A field comparison needs no block"""
        loader = self._stub(monkeypatch, _grants(), None)

        warm_scope_blocks(self.USER, [_object('fulda')])

        loader.assert_called_once()

    def test_a_failed_block_read_is_the_engine_read_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Like every engine read"""
        blocks = MagicMock()
        blocks.blocks_of.side_effect = BaseManagerIterationError('down')
        self._stub(monkeypatch, _grants(), blocks)

        with pytest.raises(BaseManagerGetError):
            warm_scope_blocks(self.USER, [_object('fulda')])


class TestTheBlockIsComputedOnlyWhenRead:
    """A judged state gets its scope block only when an assignment judging it reads one"""

    def test_a_field_condition_beside_a_location_one_computes_no_block(self) -> None:
        """The server's condition compares a field; the block-reading condition is on another Type"""
        entries = {entry.assignment_id: entry for entry in _grants().entries}
        blocks = MagicMock()
        evaluation = ScopeEvaluation((ConditionalGrant(entries[1], {}, False),
                                      ConditionalGrant(entries[2], {}, True)), blocks)

        document = evaluation.with_block({**_object('fulda'), CmdbObjectScopeKey.BLOCK.value: 'stale'},
                                         evaluation.granting_on_state(ScopeOperation.VIEW, _object('fulda')))

        blocks.block_of.assert_not_called()
        assert CmdbObjectScopeKey.BLOCK.value not in document

    def test_a_block_reading_condition_computes_it(self) -> None:
        """Judged by a condition reading the block"""
        entries = {entry.assignment_id: entry for entry in _grants().entries}
        blocks = MagicMock()
        blocks.block_of.return_value = {'locations': [1]}
        evaluation = ScopeEvaluation((ConditionalGrant(entries[1], {}, True),), blocks)

        document = evaluation.with_block(_object('fulda'), evaluation.grants)

        assert document[CmdbObjectScopeKey.BLOCK.value] == {'locations': [1]}


class TestTheTypesRead:
    """The conditions' fields are resolved against the Types carrying a compared field - nothing else is read"""

    @staticmethod
    def _criteria(monkeypatch: pytest.MonkeyPatch, scope: Any, types: list[int]) -> list[dict[str, Any]]:
        """The criteria of every Type read for one conditional entry"""
        types_manager = MagicMock()
        types_manager.find.return_value = []
        monkeypatch.setattr(scope_evaluation.ManagerProvider, 'get_manager',
                            staticmethod(lambda *_args, **_kwargs: types_manager))
        grants = build_grants([_assignment(1, 31, scope)], [_role(31, types, ['view'])], [GROUP])
        entries = tuple(entry for entry in grants.entries if entry.conditional)

        # pylint: disable-next=protected-access
        scope_evaluation._compared_field_carriers(MagicMock(), entries)

        return [call.kwargs['criteria'] for call in types_manager.find.call_args_list]

    def test_a_role_on_every_type_reads_only_the_carriers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """No Type list - the field name narrows the read"""
        assert self._criteria(monkeypatch, SCOPE, ALL_TYPES) == [{'fields.name': {'$in': ['site']}}]

    def test_a_role_on_listed_types_reads_its_carriers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Its Types, those carrying the field"""
        assert self._criteria(monkeypatch, SCOPE, [SERVER]) == [{'fields.name': {'$in': ['site']},
                                                                 'public_id': {'$in': [SERVER]}}]

    def test_conditions_comparing_no_field_read_no_type(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A location condition alone"""
        assert not self._criteria(monkeypatch, [{'within': WITHIN_OBJECT_ID}], ALL_TYPES)


class TestTheEvaluationCache:
    """load_scope_evaluation: one compilation per request and set of conditional assignments"""

    @staticmethod
    def _stubbed(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
        """A request cache, no reads; the compilation counted"""
        compiled = MagicMock(side_effect=lambda *_args: ScopeEvaluation())
        cache: dict[Any, Any] = {}
        monkeypatch.setattr(scope_evaluation, 'request_cache', lambda _key: cache)
        monkeypatch.setattr(scope_evaluation, 'grants_cache_key', lambda _user: ('tenant',))
        monkeypatch.setattr(scope_evaluation, '_compared_field_carriers', lambda *_args: [])
        monkeypatch.setattr(scope_evaluation.ManagerProvider, 'get_manager', lambda *_args: MagicMock())
        monkeypatch.setattr(scope_evaluation, 'ScopeResolver',
                            lambda _manager: MagicMock(resolve=lambda *_args: ScopeContext()))
        monkeypatch.setattr(scope_evaluation, 'build_scope_evaluation', compiled)

        return compiled

    def test_the_same_grants_compile_once(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The second ask is the cached evaluation"""
        compiled = self._stubbed(monkeypatch)
        user: Any = MagicMock(public_id=61)

        first = scope_evaluation.load_scope_evaluation(user, _grants())

        assert scope_evaluation.load_scope_evaluation(user, _grants()) is first
        assert compiled.call_count == 1

    def test_other_grants_never_meet_the_cached_evaluation(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The same user with other conditional assignments: compiled anew"""
        compiled = self._stubbed(monkeypatch)
        user: Any = MagicMock(public_id=61)
        other: AccessGrants = build_grants([_assignment(9, 31, SCOPE)], [_role(31, [SERVER], ['view'], True)],
                                           [GROUP])

        scope_evaluation.load_scope_evaluation(user, _grants())
        scope_evaluation.load_scope_evaluation(user, other)

        assert compiled.call_count == 2


@pytest.mark.parametrize('scope, keys', [
    (SCOPE, frozenset()),
    ([{'within': 9}], frozenset({CmdbObjectScopeKey.LOCATIONS})),
    ([{'in_network': 9}, {'related_to': 4}], frozenset({CmdbObjectScopeKey.NETWORKS, CmdbObjectScopeKey.RELATED})),
], ids=['fields-only', 'within', 'network-and-related'])
def test_the_block_lists_a_scope_reads(scope: Any, keys: frozenset[CmdbObjectScopeKey]) -> None:
    """Only the lists the conditions use - none for field comparisons"""
    entries = tuple(entry for entry in _grants(scope).entries if entry.conditional)

    assert scope_evaluation.scope_block_keys(entries) == keys
    assert (scope_evaluation.scope_blocks_for(MagicMock(), entries) is None) is (not keys)
