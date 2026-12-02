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
Unit tests for readable_location_names: which location names an output may print for its reader

The access judgement is a stub (``hidden_types_of`` patched); what is asserted is which chains are read and which names
survive: none dropped without a reader or with nothing hidden, a node dropped when its own object or one above it is
hidden, the synthetic root never judged
"""
from typing import Any
from unittest.mock import MagicMock, patch

from cmdb.framework.location_names import readable_location_names
# -------------------------------------------------------------------------------------------------------------------- #

PATH: str = 'cmdb.framework.location_names'
ROOT: int = 1
NODE_A, NODE_B = 11, 12
OBJECT_A, OBJECT_B, OBJECT_PARENT = 21, 22, 23
TYPE_ID: int = 5
NAMES: dict[int, str] = {NODE_A: 'a', NODE_B: 'b'}


def _node(public_id: int, object_id: Any) -> dict[str, Any]:
    """A chain node"""
    return {'public_id': public_id, 'object_id': object_id, 'type_id': TYPE_ID}


def _manager() -> MagicMock:
    """A LocationsManager answering both names, A under the root, B under a parent node"""
    manager = MagicMock()
    manager.get_location_names.return_value = dict(NAMES)
    manager.get_location_chains.return_value = {
        NODE_A: [_node(NODE_A, OBJECT_A), _node(ROOT, None)],
        NODE_B: [_node(NODE_B, OBJECT_B), _node(99, OBJECT_PARENT), _node(ROOT, None)],
    }

    return manager


def _hiding(*object_ids: int, any_type_restricted: bool = True) -> MagicMock:
    """A HiddenObjects stand-in hiding the given objects"""
    hidden = MagicMock()
    hidden.hides_anything.return_value = any_type_restricted
    hidden.hidden_ids.side_effect = lambda type_ids: frozenset(i for i in type_ids if i in object_ids)

    return hidden


def test_an_internal_caller_gets_every_name_without_a_chain_read() -> None:
    """No reader, no judgement"""
    manager = _manager()

    assert readable_location_names(manager, [NODE_A, NODE_B], None) == NAMES
    manager.get_location_chains.assert_not_called()


def test_nothing_hidden_reads_no_chain() -> None:
    """Every Type held in full"""
    manager = _manager()

    with patch(f'{PATH}.hidden_types_of', return_value=_hiding(any_type_restricted=False)):
        assert readable_location_names(manager, [NODE_A, NODE_B], MagicMock()) == NAMES

    manager.get_location_chains.assert_not_called()


def test_a_hidden_object_above_drops_the_name() -> None:
    """B's parent is hidden - B is not named, A is"""
    manager = _manager()

    with patch(f'{PATH}.hidden_types_of', return_value=_hiding(OBJECT_PARENT)):
        assert readable_location_names(manager, [NODE_A, NODE_B], MagicMock()) == {NODE_A: 'a'}

    manager.get_location_chains.assert_called_once_with([NODE_A, NODE_B])


def test_a_hidden_node_drops_its_own_name() -> None:
    """A's own object is hidden"""
    with patch(f'{PATH}.hidden_types_of', return_value=_hiding(OBJECT_A)):
        assert readable_location_names(_manager(), [NODE_A, NODE_B], MagicMock()) == {NODE_B: 'b'}


def test_the_root_is_never_judged() -> None:
    """Its object id is never asked about"""
    hidden = _hiding()

    with patch(f'{PATH}.hidden_types_of', return_value=hidden):
        readable_location_names(_manager(), [NODE_A, NODE_B], MagicMock())

    assert None not in hidden.hidden_ids.call_args.args[0]


def test_no_name_reads_no_chain() -> None:
    """Nothing to print"""
    manager = _manager()
    manager.get_location_names.return_value = {}

    assert readable_location_names(manager, [NODE_A], MagicMock()) == {}
    manager.get_location_chains.assert_not_called()
