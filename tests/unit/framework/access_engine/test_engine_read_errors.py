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
Unit tests for cmdb.framework.access_engine.engine_read_errors

The wrapper: an engine read failure is re-raised as a BaseManagerGetError carrying it, any other exception passes as
it is, a result passes untouched. Its use: every public function of access_filters and can answer a failed read that
way, as does every reading function of access_decision - nested ones carry the original error, not a wrapper of a
wrapper - and the guards built on them answer the same error
"""
import inspect
from collections.abc import Callable
from typing import Any

import pytest

from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.access_assignments_manager import AccessAssignmentsManagerGetError
from cmdb.errors.manager.scope_roles_manager import ScopeRolesManagerGetError
from cmdb.errors.manager.types_manager import TypesManagerGetError
from cmdb.errors.scope_compiler import ScopeResolutionError
from cmdb.framework.access_engine import access_decision, access_filters, access_guards
from cmdb.framework.access_engine.engine_read_errors import as_manager_read_error
from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

ANSWER: list[int] = [3, 9]
TYPE_ID: int = 3
OBJECT_ID: int = 17
USER: CmdbUser = CmdbUser(public_id=51, user_name='engine-errors', active=True, group_ids=[21])
DOCUMENT: dict[str, Any] = {'public_id': OBJECT_ID, 'type_id': TYPE_ID, 'fields': []}
VIEW: ScopeOperation = ScopeOperation.VIEW
READ_ERRORS: list[Exception] = [AccessAssignmentsManagerGetError('down'), ScopeRolesManagerGetError('down'),
                                TypesManagerGetError('down'), ScopeResolutionError('down')]
READ_ERROR_IDS: list[str] = ['assignments', 'roles', 'types', 'scope references']

# Each public engine function with arguments it is called with
ENGINE_CALLS: dict[str, Callable[[], Any]] = {
    'denied_types': lambda: access_filters.denied_types(USER, VIEW),
    'denied_type_ids': lambda: access_filters.denied_type_ids(USER, VIEW),
    'unreachable_type_ids': lambda: access_filters.unreachable_type_ids(USER, VIEW),
    'scope_filter': lambda: access_filters.scope_filter(USER, VIEW),
    'scope_match_stages': lambda: access_filters.scope_match_stages(USER, VIEW),
    'record_scope_filter': lambda: access_filters.record_scope_filter(USER, VIEW),
    'object_record_scope_filter': lambda: access_filters.object_record_scope_filter(USER, VIEW, 'object_id'),
    'permitted_types_criteria': lambda: access_filters.permitted_types_criteria(USER, VIEW),
    'type_reachable': lambda: access_filters.type_reachable(USER, VIEW, TYPE_ID),
    'operations_on_types': lambda: access_filters.operations_on_types(USER, [TYPE_ID]),
    'allowed_operation_values': lambda: access_filters.allowed_operation_values(USER, [TYPE_ID]),
    'can': lambda: access_decision.can(USER, VIEW, DOCUMENT),
    'unwritable_fields': lambda: access_decision.unwritable_fields(USER, DOCUMENT, ['host'], field_classes={}),
    'object_field_access': lambda: access_decision.object_field_access(USER, DOCUMENT,
                                                                        [{'name': 'host', 'type': 'text'}]),
    'object_render_access': lambda: access_decision.object_render_access(USER, DOCUMENT,
                                                                          [{'name': 'host', 'type': 'text'}]),
}
# The access_decision functions that read - those taking the user - next to the filters
READING_DECISIONS: set[str] = {'can', 'unwritable_fields', 'object_field_access', 'object_render_access'}


def _public_filter_functions() -> list[str]:
    """The public functions access_filters defines itself"""
    return sorted(name for name, member in inspect.getmembers(access_filters, inspect.isfunction)
                  if not name.startswith('_') and member.__module__ == access_filters.__name__)


@pytest.fixture(name='failing_reads')
def fixture_failing_reads(monkeypatch: pytest.MonkeyPatch) -> Callable[[Exception], None]:
    """Makes every first read of the engine - the grants - fail with the given error"""
    def _fail(error: Exception) -> None:
        def down(*_args: object, **_kwargs: object) -> Any:
            raise error

        monkeypatch.setattr(access_filters, 'load_grants', down)
        monkeypatch.setattr(access_decision, 'load_grants', down)

    return _fail


class TestTheWrapper:
    """as_manager_read_error on its own"""

    @pytest.mark.parametrize('error', READ_ERRORS, ids=READ_ERROR_IDS)
    def test_an_engine_read_failure_is_a_manager_read_error(self, error: Exception) -> None:
        """Carrying the original as args[0] and as the cause"""
        @as_manager_read_error
        def failing() -> None:
            raise error

        with pytest.raises(BaseManagerGetError) as raised:
            failing()

        assert raised.value.__cause__ is error
        assert raised.value.args[0] is error

    def test_any_other_exception_passes(self) -> None:
        """Not an engine read - not ours to type"""
        @as_manager_read_error
        def failing() -> None:
            raise KeyError('bug')

        with pytest.raises(KeyError):
            failing()

    def test_a_result_passes_untouched(self) -> None:
        """The common case"""
        @as_manager_read_error
        def answering() -> list[int]:
            return ANSWER

        assert answering() is ANSWER


class TestThePublicFunctions:
    """Every public filter function and can answer a failed read as BaseManagerGetError"""

    def test_every_public_filter_function_is_wrapped(self) -> None:
        """A function added to access_filters later is covered too - and listed here"""
        unwrapped = [name for name in _public_filter_functions()
                     if not hasattr(getattr(access_filters, name), '__wrapped__')]

        assert unwrapped == []
        assert set(_public_filter_functions()) | READING_DECISIONS == set(ENGINE_CALLS)

    def test_every_reading_decision_function_is_wrapped(self) -> None:
        """Every public access_decision function taking the user reads - and is wrapped; a new one is listed here"""
        reading: set[str] = {name for name, member in inspect.getmembers(access_decision, inspect.isfunction)
                             if not name.startswith('_') and member.__module__ == access_decision.__name__
                             and next(iter(inspect.signature(member).parameters), None) == 'user'}

        assert reading == READING_DECISIONS
        assert all(hasattr(getattr(access_decision, name), '__wrapped__') for name in reading)

    @pytest.mark.parametrize('name', sorted(ENGINE_CALLS))
    @pytest.mark.parametrize('error', READ_ERRORS, ids=READ_ERROR_IDS)
    def test_a_failed_read_is_a_manager_read_error(self, failing_reads: Callable[[Exception], None], name: str,
                                                   error: Exception) -> None:
        """The original error itself is carried - also through a wrapped function calling another one"""
        failing_reads(error)

        with pytest.raises(BaseManagerGetError) as raised:
            ENGINE_CALLS[name]()

        assert raised.value.args[0] is error
        assert raised.value.__cause__ is error

    @pytest.mark.parametrize('name', sorted(ENGINE_CALLS))
    def test_any_other_exception_passes_as_it_is(self, failing_reads: Callable[[Exception], None],
                                                 name: str) -> None:
        """A programming error is not a read failure"""
        failing_reads(KeyError('bug'))

        with pytest.raises(KeyError):
            ENGINE_CALLS[name]()


def test_a_guard_answers_the_same_error(failing_reads: Callable[[Exception], None]) -> None:
    """verify_object_allowed asks can() - its callers get what they wrap, not an access refusal"""
    error = ScopeRolesManagerGetError('down')
    failing_reads(error)

    with pytest.raises(BaseManagerGetError) as raised:
        access_guards.verify_object_allowed(USER, VIEW, DOCUMENT)

    assert raised.value.args[0] is error
