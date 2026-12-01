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
Unit tests for the write rules of a saved scope filter

The name rule driven past a MagicMock manager: the count it asks (its own filter left out on an update) and the
message; the problems of a whole filter - the grammar's shape problems and a taken name together, in that order; the
canonical form an assignment would store
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.access_rules import (
    AccessRuleMessage,
    canonical_scope_filter,
    scope_filter_name_taken,
    scope_filter_problems,
)
from cmdb.framework.access_rules.access_rule_reads import CLASH_COUNT_LIMIT
from cmdb.framework.scope_compiler import scope_shape_problems
# -------------------------------------------------------------------------------------------------------------------- #

FILTER_ID: int = 41
NAME: str = 'Fulda servers'
TAKEN: str = AccessRuleMessage.SCOPE_FILTER_NAME_TAKEN.value.format(name=NAME)
SENT_SCOPE: list[dict[str, Any]] = [{'value': ['b', 'a'], 'op': 'in', 'field': 'site'},
                                    {'field': 'host', 'op': 'starts_with', 'value': 'srv'}]
CANONICAL_SCOPE: list[dict[str, Any]] = [{'field': 'host', 'op': 'starts_with', 'value': 'srv'},
                                         {'field': 'site', 'op': 'in', 'value': ['a', 'b']}]
MALFORMED_SCOPE: list[dict[str, Any]] = [{'field': 'host', 'op': 'resembles', 'value': 'srv'}]


def _counting(count: int) -> MagicMock:
    """A manager whose count answers ``count``"""
    manager = MagicMock()
    manager.count_documents.return_value = count

    return manager


class TestTheName:
    """scope_filter_name_taken - one count"""

    def test_a_free_name_on_create(self) -> None:
        """The name alone is counted"""
        manager = _counting(0)

        assert scope_filter_name_taken(manager, NAME) is None
        manager.count_documents.assert_called_once_with({'name': NAME}, limit=CLASH_COUNT_LIMIT)

    def test_an_update_leaves_itself_out(self) -> None:
        """Its own public_id excluded"""
        manager = _counting(0)

        assert scope_filter_name_taken(manager, NAME, FILTER_ID) is None
        manager.count_documents.assert_called_once_with({'name': NAME, 'public_id': {'$ne': FILTER_ID}},
                                                        limit=CLASH_COUNT_LIMIT)

    def test_a_taken_name_names_itself(self) -> None:
        """The message carries the name"""
        assert scope_filter_name_taken(_counting(1), NAME) == TAKEN


class TestTheProblems:
    """scope_filter_problems - every problem of one filter"""

    def test_a_well_formed_filter_under_a_free_name(self) -> None:
        """Nothing"""
        assert not scope_filter_problems(_counting(0), {'name': NAME, 'scope': SENT_SCOPE})

    def test_a_malformed_condition_and_a_taken_name_together(self) -> None:
        """The grammar's problems first, the name after"""
        problems: list[str] = scope_filter_problems(_counting(1), {'name': NAME, 'scope': MALFORMED_SCOPE}, FILTER_ID)

        assert problems == [*scope_shape_problems(MALFORMED_SCOPE), TAKEN]
        assert len(problems) == 2

    @pytest.mark.parametrize('scope', ['everything', [], [{'op': 'exists'}]], ids=['no-list', 'empty', 'no-field'])
    def test_the_grammar_judges_the_shape(self, scope: Any) -> None:
        """Whatever the grammar refuses is refused"""
        assert scope_filter_problems(_counting(0), {'name': NAME, 'scope': scope}) == scope_shape_problems(scope)

    def test_the_own_id_reaches_the_name_count(self) -> None:
        """An update keeps its own name"""
        manager = _counting(0)
        scope_filter_problems(manager, {'name': NAME, 'scope': SENT_SCOPE}, FILTER_ID)

        assert manager.count_documents.call_args.args[0]['public_id'] == {'$ne': FILTER_ID}


class TestTheCanonicalForm:
    """canonical_scope_filter"""

    def test_the_conditions_in_the_assignment_spelling(self) -> None:
        """Conditions, keys and in values sorted; the other keys kept; the sent filter left alone"""
        sent: dict[str, Any] = {'public_id': FILTER_ID, 'name': NAME, 'description': 'd', 'scope': SENT_SCOPE}
        before: list[dict[str, Any]] = [dict(condition) for condition in SENT_SCOPE]

        assert canonical_scope_filter(sent) == {**sent, 'scope': CANONICAL_SCOPE}
        assert list(canonical_scope_filter(sent)['scope'][0]) == ['field', 'op', 'value']
        assert sent['scope'] == before
