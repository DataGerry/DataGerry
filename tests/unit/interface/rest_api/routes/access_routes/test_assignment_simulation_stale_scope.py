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
Unit tests for the stored assignment's reach in the assignment simulation, when its scope no longer resolves

The managers are stand-ins. Pinned: a stored scope naming a field the role's Types lost reaches nothing and answers its
problems - nothing is compiled, so nothing raises; a resolving scope answers no problems; the warning names them
"""
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

from cmdb.framework.access_rules.assignment_simulation import any_of, simulation_warning
from cmdb.framework.access_rules.assignment_simulation_constants import SimulationWarning
from cmdb.interface.rest_api.routes.access_routes import assignment_simulation_helper as helper
# -------------------------------------------------------------------------------------------------------------------- #

NOW: datetime = datetime(2026, 12, 1, tzinfo=timezone.utc)
ROLE: dict[str, Any] = {'public_id': 31, 'types': [5], 'operations': ['view']}
TYPE_DOCUMENT: dict[str, Any] = {'public_id': 5, 'fields': [{'name': 'size', 'type': 'number'}],
                                 'render_meta': {'sections': []}}


def _stored_reach(scope: Any) -> tuple[Any, ...]:
    """The stored assignment's reach with stand-in managers answering the role and its one Type"""
    roles = MagicMock()
    roles.get_item.return_value = ROLE

    with patch.object(helper.ManagerProvider, 'get_manager', return_value=roles), \
         patch.object(helper, 'role_type_documents', return_value=[TYPE_DOCUMENT]), \
         patch.object(helper, '_reach') as reach:
        answered = helper._stored_reach(MagicMock(), {'role_id': 31, 'scope': scope}, [], NOW)

    return (*answered, reach)


def test_a_scope_naming_a_lost_field_reaches_nothing_and_says_why() -> None:
    """Nothing compiled - the KeyError of before cannot happen"""
    role, reach, problems, compiled = _stored_reach([{'field': 'gone', 'op': 'exists'}])

    assert (role, reach) == (ROLE, any_of([]))
    assert problems and 'gone' in problems[0]
    compiled.assert_not_called()


def test_a_resolving_scope_is_compiled_and_answers_no_problems() -> None:
    """The ordinary case"""
    role, reach, problems, compiled = _stored_reach([{'field': 'size', 'op': 'gte', 'value': 4}])

    assert (role, problems) == (ROLE, [])
    assert reach is compiled.return_value.union


def test_the_warning_names_the_problems() -> None:
    """What the answer carries"""
    warning = simulation_warning(SimulationWarning.STORED_SCOPE_STALE, problems='a; b')

    assert warning['code'] == 'stored_scope_stale' and '(a; b)' in warning['message']
