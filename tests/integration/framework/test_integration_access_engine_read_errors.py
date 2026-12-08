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
Integration tests for the access engine's read failures, against the test MongoDB

A failed read of the assignments collection runs the real chain - the database manager's DocumentGetError, the
BaseManager's BaseManagerGetError, the assignments manager's AccessAssignmentsManagerGetError - and reaches the
caller of an engine function as one BaseManagerGetError carrying the assignments manager's error, the same through a
guard built on them; a failed read is not kept, so the next call reads again and answers
"""
from collections.abc import Callable
from typing import Any

import pytest

from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.access_assignments_manager import AccessAssignmentsManagerGetError
from cmdb.framework import access_engine
from cmdb.models.access_model import CmdbAccessAssignment, ScopeOperation
from cmdb.models.user_model import CmdbUser
from tests.utils.collection_read_outage import fail_collection_reads
# -------------------------------------------------------------------------------------------------------------------- #

# The engine reads through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

GROUP_ID: int = 9721
TYPE_ID: int = 9741
OBJECT_ID: int = 9751
USER: CmdbUser = CmdbUser(public_id=9711, user_name='engine-read-errors', active=True, group_ids=[GROUP_ID])
DOCUMENT: dict[str, Any] = {'public_id': OBJECT_ID, 'type_id': TYPE_ID, 'fields': []}
VIEW: ScopeOperation = ScopeOperation.VIEW

ENGINE_CALLS: dict[str, Callable[[], Any]] = {
    'denied_type_ids': lambda: access_engine.denied_type_ids(USER, VIEW),
    'scope_filter': lambda: access_engine.scope_filter(USER, VIEW),
    'type_reachable': lambda: access_engine.type_reachable(USER, VIEW, TYPE_ID),
    'can': lambda: access_engine.can(USER, VIEW, DOCUMENT),
}
GUARD_CALLS: dict[str, Callable[[], Any]] = {
    'verify_type_reachable': lambda: access_engine.verify_type_reachable(USER, VIEW, TYPE_ID),
    'verify_object_allowed': lambda: access_engine.verify_object_allowed(USER, VIEW, DOCUMENT),
}


@pytest.fixture(name='assignments_down')
def fixture_assignments_down(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """Every read of the assignments collection fails as the database would; the answer ends the outage"""
    return fail_collection_reads(monkeypatch, CmdbAccessAssignment.COLLECTION)


@pytest.mark.usefixtures('assignments_down')
@pytest.mark.parametrize('name', sorted(ENGINE_CALLS))
def test_an_engine_function_answers_a_manager_read_error(name: str) -> None:
    """Carrying the assignments manager's error, which carries the BaseManager's"""
    with pytest.raises(BaseManagerGetError) as raised:
        ENGINE_CALLS[name]()

    assert isinstance(raised.value.args[0], AccessAssignmentsManagerGetError)


@pytest.mark.usefixtures('assignments_down')
@pytest.mark.parametrize('name', sorted(GUARD_CALLS))
def test_a_guard_answers_the_same_error(name: str) -> None:
    """Not an access refusal - its callers' wrapping still holds"""
    with pytest.raises(BaseManagerGetError) as raised:
        GUARD_CALLS[name]()

    assert isinstance(raised.value.args[0], AccessAssignmentsManagerGetError)


def test_a_failed_read_is_not_kept(assignments_down: Callable[[], None]) -> None:
    """After the outage the same call reads again and answers - no assignment, so denied by default"""
    with pytest.raises(BaseManagerGetError):
        access_engine.type_reachable(USER, VIEW, TYPE_ID)

    assignments_down()

    assert access_engine.type_reachable(USER, VIEW, TYPE_ID) is False
