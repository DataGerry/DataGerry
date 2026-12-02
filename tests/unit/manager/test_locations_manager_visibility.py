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
Unit tests for the reader-scoped reads of cmdb.manager.locations_manager

Each read narrowed by ``denied_type_ids``: the children and the has-children grouping leave denied nodes out, the
search drops a match whose chain is hidden, the path's sibling levels leave denied nodes out, the flat list goes
through the ACL criteria, and ``get_location_chain`` answers the node then its ancestors
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.manager.locations_manager import LocationsManager, visible_criteria
from cmdb.errors.manager import BaseManagerIterationError
from cmdb.errors.manager.locations_manager import LocationsManagerGetError
from cmdb.models.location_model import TypeVisibility
# -------------------------------------------------------------------------------------------------------------------- #

DENIED_TYPE: int = 7
OTHER_TYPE: int = 8
PARENT_ID: int = 3
NODE_ID: int = 10
HIDDEN_ANCESTOR_ID: int = 5
VISIBLE_ID: int = 11
DENIAL: dict[str, Any] = {'type_id': {'$nin': [DENIED_TYPE]}}
DENYING: TypeVisibility = TypeVisibility([DENIED_TYPE])


def _manager() -> MagicMock:
    """A MagicMock standing in for a LocationsManager instance."""
    return MagicMock(spec=LocationsManager)


class TestVisibleCriteria:
    """visible_criteria"""

    def test_adds_the_denial(self) -> None:
        """Next to the given criteria"""
        assert visible_criteria({'parent': PARENT_ID}, [DENIED_TYPE]) == {'parent': PARENT_ID, **DENIAL}

    def test_no_denial_keeps_the_criteria(self) -> None:
        """The admin's read"""
        criteria = {'parent': PARENT_ID}

        assert visible_criteria(criteria, ()) is criteria


class TestScopedLevelReads:
    """get_child_location_documents, get_parents_with_children, get_locations_on_path_to"""

    def test_children_leave_denied_nodes_out(self) -> None:
        """In the query"""
        manager = _manager()
        manager.get_many.return_value = []

        LocationsManager.get_child_location_documents(manager, PARENT_ID, DENYING)

        manager.get_many.assert_called_once_with(criteria={'parent': PARENT_ID, **DENIAL})

    def test_a_hidden_child_does_not_count_as_a_child(self) -> None:
        """The grouping's match carries the denial"""
        manager = _manager()
        manager.aggregate_all.return_value = []

        LocationsManager.get_parents_with_children(manager, [PARENT_ID], DENYING)

        assert manager.aggregate_all.call_args.args[0][0] == {'$match': {'parent': {'$in': [PARENT_ID]}, **DENIAL}}

    def test_the_path_levels_leave_denied_siblings_out(self) -> None:
        """The sibling read carries the denial"""
        manager = _manager()
        manager.aggregate_all.return_value = [{'ancestors': [{'public_id': PARENT_ID}]}]
        manager.get_many.return_value = []

        LocationsManager.get_locations_on_path_to(manager, NODE_ID, DENYING)

        criteria: dict[str, Any] = manager.get_many.call_args.kwargs['criteria']
        assert criteria['type_id'] == {'$nin': [DENIED_TYPE]}


class TestScopedSearch:
    """search_locations_with_ancestors"""

    def test_a_match_below_a_hidden_node_is_dropped_with_its_chain(self) -> None:
        """Neither the hidden ancestor nor the readable match is found; another match is"""
        manager = _manager()
        hidden = {'public_id': HIDDEN_ANCESTOR_ID, 'name': 'hidden', 'parent': 1, 'type_id': DENIED_TYPE}
        manager.aggregate_within_time_limit.return_value = [
            {'public_id': NODE_ID, 'name': 'srv-a', 'parent': HIDDEN_ANCESTOR_ID, 'type_id': OTHER_TYPE,
             'ancestors': [hidden]},
            {'public_id': VISIBLE_ID, 'name': 'srv-b', 'parent': 1, 'type_id': OTHER_TYPE, 'ancestors': []},
        ]

        result = LocationsManager.search_locations_with_ancestors(manager, 'srv', DENYING)

        assert [location['public_id'] for location in result] == [VISIBLE_ID]

    def test_a_hidden_match_itself_is_dropped(self) -> None:
        """Not found by name"""
        manager = _manager()
        manager.aggregate_within_time_limit.return_value = [
            {'public_id': NODE_ID, 'name': 'secret', 'parent': 1, 'type_id': DENIED_TYPE, 'ancestors': []}]

        assert not LocationsManager.search_locations_with_ancestors(manager, 'secret', DENYING)


class TestGetLocationChain:
    """get_location_chain / get_location_chains"""

    def test_the_node_then_its_ancestors_projected(self) -> None:
        """One $graphLookup over the ids, three keys"""
        manager = _manager()
        manager.aggregate_all.return_value = [
            {'public_id': NODE_ID, 'type_id': OTHER_TYPE, 'ancestors': [{'public_id': 1, 'type_id': 0}]}]

        chains = LocationsManager.get_location_chains(manager, [NODE_ID])

        assert chains == {NODE_ID: [{'public_id': NODE_ID, 'type_id': OTHER_TYPE}, {'public_id': 1, 'type_id': 0}]}
        pipeline = manager.aggregate_all.call_args.args[0]
        assert pipeline[0] == {'$match': {'public_id': {'$in': [NODE_ID]}}}
        assert pipeline[-1]['$project'] == {'_id': 0, 'public_id': 1, 'object_id': 1, 'type_id': 1,
                                            'ancestors.public_id': 1, 'ancestors.object_id': 1,
                                            'ancestors.type_id': 1}

    def test_a_missing_node_is_absent(self) -> None:
        """Nothing to judge"""
        manager = _manager()
        manager.aggregate_all.return_value = []

        assert not LocationsManager.get_location_chains(manager, [NODE_ID])

    def test_no_id_reads_nothing(self) -> None:
        """An empty selection"""
        manager = _manager()

        assert not LocationsManager.get_location_chains(manager, [])
        manager.aggregate_all.assert_not_called()

    def test_the_single_chain_is_the_batch_of_one(self) -> None:
        """get_location_chain answers the one chain, or an empty one"""
        manager = _manager()
        manager.get_location_chains.return_value = {NODE_ID: [{'public_id': NODE_ID}]}

        assert LocationsManager.get_location_chain(manager, NODE_ID) == [{'public_id': NODE_ID}]
        manager.get_location_chains.assert_called_once_with([NODE_ID])

        manager.get_location_chains.return_value = {}
        assert not LocationsManager.get_location_chain(manager, NODE_ID)

    def test_a_failed_read_is_a_get_error_carrying_the_cause(self) -> None:
        """Wrapped with the exception itself"""
        error = BaseManagerIterationError('down')
        manager = _manager()
        manager.aggregate_all.side_effect = error

        with pytest.raises(LocationsManagerGetError) as exc_info:
            LocationsManager.get_location_chains(manager, [NODE_ID])

        assert exc_info.value.__cause__ is error
        assert exc_info.value.args[0] is error

    def test_a_programming_error_propagates_as_itself(self) -> None:
        """Not a failed read - it reaches the route as itself, which answers 500"""
        manager = _manager()
        manager.aggregate_all.side_effect = RuntimeError('bug')

        with pytest.raises(RuntimeError, match='bug'):
            LocationsManager.get_location_chains(manager, [NODE_ID])
