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
Unit tests for the object listing's ``?search=`` for the requesting user: the READ ACL of the referenced objects and
the location nodes whose name matches, both resolved only when there is a term
"""
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.models.access_model import ScopeOperation
from cmdb.manager.manager_provider_model import ManagerType
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects import objects_list_search
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_list_search import (
    build_object_list_search_stages,
    matching_location_ids,
)
# -------------------------------------------------------------------------------------------------------------------- #

MODULE_PATH: str = 'cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_list_search'
TERM: str = 'Raum 1'
ROOT_ID: int = 1
MATCHED_ID: int = 11
OTHER_MATCHED_ID: int = 12
ANCESTOR_ID: int = 10


def _node(public_id: int, name: Any) -> dict[str, Any]:
    """A canonical location document as the tree search answers it."""
    return {'public_id': public_id, 'name': name}


def _locations_manager(found: list[dict[str, Any]]) -> MagicMock:
    """A LocationsManager whose tree search answers the given nodes."""
    manager = MagicMock(name='locations_manager')
    manager.search_locations_with_ancestors.return_value = found

    return manager

# ------------------------------------------------ matching_location_ids --------------------------------------------- #


class TestMatchingLocationIds:
    """The visible nodes whose own name contains the term."""

    def test_the_tree_search_runs_with_the_readers_view(self) -> None:
        """The term and the reader's location scope go to the one search the location tree uses"""
        manager = _locations_manager([])
        user = MagicMock(name='request_user')

        with patch(f'{MODULE_PATH}.read_location_scope') as scope:
            assert matching_location_ids(TERM, manager, user) == []

        scope.assert_called_once_with(user)
        manager.search_locations_with_ancestors.assert_called_once_with(TERM, scope.return_value)

    def test_only_the_matches_are_kept_not_their_ancestors(self) -> None:
        """An ancestor the search answers for its path is no match unless its own name contains the term"""
        manager = _locations_manager([
            _node(ANCESTOR_ID, 'Building A'), _node(MATCHED_ID, 'raum 101'), _node(OTHER_MATCHED_ID, 'RAUM 1b'),
        ])

        with patch(f'{MODULE_PATH}.read_location_scope'):
            assert matching_location_ids(TERM, manager, MagicMock()) == [MATCHED_ID, OTHER_MATCHED_ID]

    def test_the_term_is_a_literal(self) -> None:
        """Regex metacharacters in the term match themselves"""
        manager = _locations_manager([_node(MATCHED_ID, 'Rack (A)'), _node(OTHER_MATCHED_ID, 'Rack A')])

        with patch(f'{MODULE_PATH}.read_location_scope'):
            assert matching_location_ids('(A)', manager, MagicMock()) == [MATCHED_ID]

    @pytest.mark.parametrize('name', [None, 42], ids=repr)
    def test_a_node_without_a_text_name_is_no_match(self, name: Any) -> None:
        """A damaged node without a name is skipped, not failed on"""
        manager = _locations_manager([_node(MATCHED_ID, name)])

        with patch(f'{MODULE_PATH}.read_location_scope'):
            assert matching_location_ids(TERM, manager, MagicMock()) == []

    def test_the_root_is_never_a_match(self) -> None:
        """The synthetic root stands for no object and is never found by its name"""
        manager = _locations_manager([_node(ROOT_ID, f'{TERM} root')])

        with patch(f'{MODULE_PATH}.read_location_scope'):
            assert matching_location_ids(TERM, manager, MagicMock()) == []

# --------------------------------------------- build_object_list_search_stages -------------------------------------- #


class TestBuildObjectListSearchStages:
    """The listing ``?search=`` for the requesting user."""

    @pytest.mark.parametrize('term', [None, '', '   '], ids=repr)
    def test_no_term_resolves_nothing_and_builds_nothing(self, term: str | None) -> None:
        """An unsearched listing runs no extra query - no ACL resolution, no location search"""
        with patch(f'{MODULE_PATH}.scope_match_stages') as acl, \
             patch(f'{MODULE_PATH}.matching_location_ids') as locations, \
             patch(f'{MODULE_PATH}.build_object_search_stages') as stages:
            assert not build_object_list_search_stages(term, MagicMock(name='objects_manager'), MagicMock())

        acl.assert_not_called()
        locations.assert_not_called()
        stages.assert_not_called()

    def test_a_term_gets_the_callers_read_acl_and_the_matching_locations(self) -> None:
        """The trimmed term, the caller's READ stages and the matched nodes go to the search builder as they are"""
        objects_manager = MagicMock(name='objects_manager')
        user = MagicMock(name='request_user')
        acl_stages: list[dict[str, Any]] = [{'$match': {'type_id': {'$nin': [3]}}}]
        built: list[dict[str, Any]] = [{'$match': {'built': True}}]

        with patch(f'{MODULE_PATH}.scope_match_stages', return_value=acl_stages) as acl, \
             patch(f'{MODULE_PATH}.ManagerProvider') as provider, \
             patch(f'{MODULE_PATH}.matching_location_ids', return_value=[MATCHED_ID]) as locations, \
             patch(f'{MODULE_PATH}.build_object_search_stages', return_value=built) as stages:
            result = build_object_list_search_stages(f'  {TERM} ', objects_manager, user)

        acl.assert_called_once_with(user, ScopeOperation.VIEW)
        provider.get_manager.assert_called_once_with(ManagerType.LOCATIONS, user)
        locations.assert_called_once_with(TERM, provider.get_manager.return_value, user)
        stages.assert_called_once_with(TERM, objects_manager, acl_stages, [MATCHED_ID])
        assert result is built


def test_the_module_exports_its_two_functions() -> None:
    """Consumers import from the module path"""
    assert set(objects_list_search.__all__) == {'build_object_list_search_stages', 'matching_location_ids'}
