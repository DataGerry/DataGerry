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
Unit tests for the location read scope (location_read_scope)

The reader's view: the Types it reaches no object of are excluded (asked with VIEW), conditional nodes are judged by
their object in one batch (``HiddenObjects``), the synthetic root never hidden; a read naming one node is refused (403)
when the node or a node above it is hidden, and costs nothing when nothing can be hidden, for the root, and for a node
without an id
"""
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations import location_read_scope
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_constants import (
    LOCATION_NOT_READABLE_MSG,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_locations.location_read_scope import (
    abort_unless_location_readable,
    read_location_scope,
)
from cmdb.models.location_model import EVERY_NODE_VISIBLE, TypeVisibility
from cmdb.models.location_model.location_constants import RootLocationDefault
from cmdb.models.access_model import ScopeOperation
# -------------------------------------------------------------------------------------------------------------------- #

NODE_ID: int = 40
FIRST_CHAIN_ID: int = 100
DENIED_TYPE: int = 7
OTHER_TYPE: int = 8
CONDITIONAL_TYPE: int = 9
ADMITTED_OBJECT, OTHER_OBJECT = 501, 502


def _manager(*chain_types: int) -> MagicMock:
    """A stub LocationsManager whose chain read answers nodes of the given types."""
    manager = MagicMock()
    manager.get_location_chain.return_value = [{'public_id': FIRST_CHAIN_ID + index, 'object_id': 900 + index,
                                                'type_id': type_id} for index, type_id in enumerate(chain_types)]
    return manager


def test_the_excluded_types_are_the_unreached_ones_read_with_view() -> None:
    """Asked once, for VIEW"""
    user = MagicMock()

    with patch.object(location_read_scope.access_engine, 'unreachable_type_ids', return_value=[DENIED_TYPE]) as reach:
        scope = read_location_scope(user)
        assert scope.excluded_type_ids == {DENIED_TYPE}
        assert scope.excluded_type_ids == {DENIED_TYPE}

    reach.assert_called_once_with(user, ScopeOperation.VIEW)


def test_nodes_are_judged_by_object_only_with_a_conditional_grant() -> None:
    """The flag is the engine's"""
    with patch.object(location_read_scope.access_engine, 'object_reach') as reach:
        reach.return_value.conditional = True
        assert read_location_scope(MagicMock()).judges_objects is True


def test_the_hidden_nodes_are_those_of_hidden_objects_root_never() -> None:
    """One batch of the nodes' objects; the synthetic root is not even asked about"""
    hidden_objects = MagicMock()
    hidden_objects.hidden_ids.return_value = frozenset({OTHER_OBJECT})
    nodes = [{'public_id': 11, 'object_id': ADMITTED_OBJECT, 'type_id': CONDITIONAL_TYPE},
             {'public_id': 12, 'object_id': OTHER_OBJECT, 'type_id': CONDITIONAL_TYPE},
             {'public_id': RootLocationDefault.PUBLIC_ID, 'object_id': None, 'type_id': None}]

    with patch.object(location_read_scope, 'hidden_types_of', return_value=hidden_objects):
        assert read_location_scope(MagicMock()).hidden_nodes(nodes) == {12}

    hidden_objects.hidden_ids.assert_called_once_with({ADMITTED_OBJECT: CONDITIONAL_TYPE,
                                                       OTHER_OBJECT: CONDITIONAL_TYPE})


def test_a_hidden_chain_is_a_403() -> None:
    """An ancestor of a denied type"""
    manager = _manager(OTHER_TYPE, DENIED_TYPE, OTHER_TYPE)

    with pytest.raises(HTTPException) as exc_info:
        abort_unless_location_readable(manager, NODE_ID, TypeVisibility([DENIED_TYPE]))

    assert exc_info.value.code == 403
    assert exc_info.value.description == LOCATION_NOT_READABLE_MSG.format(public_id=NODE_ID)
    manager.get_location_chain.assert_called_once_with(NODE_ID)


def test_a_readable_chain_passes() -> None:
    """Nothing denied on it"""
    abort_unless_location_readable(_manager(OTHER_TYPE, OTHER_TYPE), NODE_ID, TypeVisibility([DENIED_TYPE]))


def test_a_missing_node_passes() -> None:
    """The route answers that case as it always did"""
    abort_unless_location_readable(_manager(), NODE_ID, TypeVisibility([DENIED_TYPE]))


@pytest.mark.parametrize('public_id, visibility', [
    (NODE_ID, EVERY_NODE_VISIBLE), (RootLocationDefault.PUBLIC_ID, TypeVisibility([DENIED_TYPE])),
    (None, TypeVisibility([DENIED_TYPE])),
], ids=['nothing-hidden', 'root', 'no-id'])
def test_reads_nothing_when_nothing_can_be_hidden(public_id: int | None, visibility: TypeVisibility) -> None:
    """The admin's read costs no chain"""
    manager = _manager(DENIED_TYPE)

    abort_unless_location_readable(manager, public_id, visibility)

    manager.get_location_chain.assert_not_called()
