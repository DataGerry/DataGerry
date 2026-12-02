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
Unit tests for cmdb.framework.access_engine.access_guards

A Type id that is no int (None, a string, a bool) is refused without asking the engine; an int id is asked with the
operations as given; a Type document is judged by its ``public_id``. The ``verify_*``
functions check nothing without a user or without operations, and raise ``AccessDeniedError`` with the shared message
on a refusal. One object is judged per operation in the state the operation reads: create the object as given, edit
both states, view and delete the stored object; every operation must be allowed, the first refusal ends the check
"""
from typing import Any

import pytest

from cmdb.errors.security import AccessDeniedError
from cmdb.framework.access_engine import access_guards
from cmdb.framework.access_engine.access_engine_constants import ACCESS_DENIED_MESSAGE
from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 10
OTHER_TYPE_ID: int = 11
NOT_AN_ID: str = '10'
USER: CmdbUser = CmdbUser(public_id=41, user_name='guarded', active=True, group_ids=[2])
DOCUMENT: dict[str, Any] = {'public_id': 5, 'type_id': TYPE_ID, 'fields': []}
NOT_IDS: list[Any] = [None, NOT_AN_ID, True]
NOT_ID_NAMES: list[str] = ['none', 'a string', 'a bool']
VIEW: ScopeOperation = ScopeOperation.VIEW
EDIT: ScopeOperation = ScopeOperation.EDIT


@pytest.fixture(name='engine')
def fixture_engine(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """
    The engine decisions the guards ask, recorded: ``reachable`` holds the Type ids type_reachable grants,
    ``refused`` the operations can() refuses
    """
    state: dict[str, Any] = {'reachable': {TYPE_ID}, 'refused': set(), 'asked': []}

    def type_reachable(user: CmdbUser, operations: Any, type_id: int) -> bool:
        state['asked'].append(('reachable', user, operations, type_id))
        return type_id in state['reachable']

    def can(user: CmdbUser, operation: ScopeOperation, before: Any = None, after: Any = None) -> Any:
        state['asked'].append(('can', user, operation, before, after))
        return type('Decision', (), {'allowed': operation not in state['refused']})()

    monkeypatch.setattr(access_guards, 'type_reachable', type_reachable)
    monkeypatch.setattr(access_guards, 'can', can)

    return state


class TestTypeChecks:
    """type_id_reachable / type_document_reachable"""

    @pytest.mark.parametrize('type_id', NOT_IDS, ids=NOT_ID_NAMES)
    def test_no_id_is_refused_unasked(self, engine: dict[str, Any], type_id: Any) -> None:
        """Fail closed: a Type read without its id never passes as an unrestricted one"""
        assert access_guards.type_id_reachable(USER, VIEW, type_id) is False
        assert engine['asked'] == []

    def test_an_id_is_asked_as_given(self, engine: dict[str, Any]) -> None:
        """The user, the operations and the id reach the engine unchanged"""
        assert access_guards.type_id_reachable(USER, [VIEW, EDIT], TYPE_ID) is True
        assert access_guards.type_id_reachable(USER, VIEW, OTHER_TYPE_ID) is False
        assert engine['asked'] == [('reachable', USER, [VIEW, EDIT], TYPE_ID),
                                   ('reachable', USER, VIEW, OTHER_TYPE_ID)]

    def test_a_document_is_judged_by_its_public_id(self, engine: dict[str, Any]) -> None:
        """Its public_id, not its name or anything else; one without is refused"""
        assert access_guards.type_document_reachable(USER, VIEW, {'public_id': TYPE_ID, 'name': 'server'}) is True
        assert access_guards.type_document_reachable(USER, VIEW, {'name': 'server'}) is False
        assert engine['asked'] == [('reachable', USER, VIEW, TYPE_ID)]

    def test_only_the_reach_is_offered(self) -> None:
        """No full-grant Type guard: a Type held on some objects is judged by its objects"""
        assert not {'type_id_allows', 'type_document_allows', 'verify_type_allowed'} & set(dir(access_guards))


class TestTypeVerifications:
    """verify_type_reachable"""

    @pytest.mark.parametrize(('user', 'operations'), [(None, VIEW), (USER, None), (USER, [])],
                             ids=['no user', 'no operation', 'empty operations'])
    def test_an_internal_caller_is_not_checked(self, engine: dict[str, Any], user: Any, operations: Any) -> None:
        """Nothing asked, nothing raised - even for a Type nobody may access"""
        access_guards.verify_type_reachable(user, operations, OTHER_TYPE_ID)

        assert engine['asked'] == []

    def test_a_refusal_raises_the_shared_message(self, engine: dict[str, Any]) -> None:
        """AccessDeniedError, the message every access check answers"""
        with pytest.raises(AccessDeniedError) as raised:
            access_guards.verify_type_reachable(USER, VIEW, OTHER_TYPE_ID)

        assert str(raised.value) == ACCESS_DENIED_MESSAGE
        assert len(engine['asked']) == 1

    def test_an_allowed_type_passes(self, engine: dict[str, Any]) -> None:
        """Returns None"""
        assert access_guards.verify_type_reachable(USER, VIEW, TYPE_ID) is None
        assert len(engine['asked']) == 1


class TestObjectChecks:
    """object_allows / verify_object_allowed"""

    @pytest.mark.parametrize(('operation', 'before', 'after'), [
        (ScopeOperation.CREATE, None, DOCUMENT),
        (ScopeOperation.EDIT, DOCUMENT, DOCUMENT),
        (ScopeOperation.VIEW, DOCUMENT, None),
        (ScopeOperation.DELETE, DOCUMENT, None),
    ], ids=['create', 'edit', 'view', 'delete'])
    def test_each_operation_is_judged_on_its_state(self, engine: dict[str, Any], operation: ScopeOperation,
                                                   before: Any, after: Any) -> None:
        """The state each operation reads, the object itself passed"""
        assert access_guards.object_allows(USER, operation, DOCUMENT) is True
        assert engine['asked'] == [('can', USER, operation, before, after)]

    def test_every_operation_must_be_allowed(self, engine: dict[str, Any]) -> None:
        """The first refusal ends it - later operations are not asked"""
        engine['refused'] = {VIEW}

        assert access_guards.object_allows(USER, [VIEW, EDIT], DOCUMENT) is False
        assert [entry[2] for entry in engine['asked']] == [VIEW]

    def test_several_allowed_operations_pass(self, engine: dict[str, Any]) -> None:
        """Each asked once, in order"""
        assert access_guards.object_allows(USER, [VIEW, EDIT, VIEW], DOCUMENT) is True
        assert [entry[2] for entry in engine['asked']] == [VIEW, EDIT]

    @pytest.mark.parametrize(('user', 'operations'), [(None, VIEW), (USER, None)], ids=['no user', 'no operation'])
    def test_an_internal_caller_is_not_judged(self, engine: dict[str, Any], user: Any, operations: Any) -> None:
        """Nothing asked, nothing raised"""
        engine['refused'] = {VIEW}

        access_guards.verify_object_allowed(user, operations, DOCUMENT)

        assert engine['asked'] == []

    def test_a_refused_object_raises_the_shared_message(self, engine: dict[str, Any]) -> None:
        """AccessDeniedError, the same message as a Type"""
        engine['refused'] = {EDIT}

        with pytest.raises(AccessDeniedError) as raised:
            access_guards.verify_object_allowed(USER, EDIT, DOCUMENT)

        assert str(raised.value) == ACCESS_DENIED_MESSAGE

    def test_an_allowed_object_passes(self, engine: dict[str, Any]) -> None:
        """Returns None"""
        assert access_guards.verify_object_allowed(USER, VIEW, DOCUMENT) is None
