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
Unit tests for ObjectScopeBlocks.refresh - the compare-and-swap and its retries

The manager is a stand-in and the computation is patched. Pinned: each write filters on the block it read; a pass whose
writes all landed ends the batch; a missed write sends the objects round again, the instance's reads forgotten first;
after REFRESH_ATTEMPTS passes the blocks are left to their last writer
"""
from typing import Any
from unittest.mock import MagicMock, patch

from cmdb.manager import object_scope_blocks as module
from cmdb.manager.object_scope_blocks import REFRESH_ATTEMPTS, ObjectScopeBlocks
# -------------------------------------------------------------------------------------------------------------------- #

STORED: dict[str, list[Any]] = {'locations': [1], 'networks': [], 'ips': [], 'related': []}
COMPUTED: dict[str, list[Any]] = {'locations': [2], 'networks': [], 'ips': [], 'related': []}


def _blocks(written: list[int]) -> tuple[ObjectScopeBlocks, MagicMock]:
    """A refresh over one object whose stored block differs from the computed one; the writes answer ``written``"""
    manager = MagicMock()
    manager.aggregate_all.return_value = [{'public_id': 7, '_scope': STORED}]
    manager.bulk_write.side_effect = list(written)

    return ObjectScopeBlocks(manager), manager


def test_the_write_is_a_compare_and_swap_on_the_block_read() -> None:
    """The filter carries the stored block; one pass when it lands"""
    blocks, manager = _blocks([1])

    with patch.object(ObjectScopeBlocks, 'blocks_of', return_value=[COMPUTED]):
        assert blocks.refresh([7]) == 1

    operation = manager.bulk_write.call_args.args[0][0]
    assert operation._filter == {'public_id': 7, '_scope': STORED}
    assert operation._doc == {'$set': {'_scope': COMPUTED}}
    manager.aggregate_all.assert_called_once()


def test_a_missed_write_is_computed_again_from_fresh_reads() -> None:
    """The second pass lands; the reads were forgotten before it"""
    blocks, manager = _blocks([0, 1])
    blocks._chains[3] = [1]

    with patch.object(ObjectScopeBlocks, 'blocks_of', return_value=[COMPUTED]):
        assert blocks.refresh([7]) == 1

    assert manager.aggregate_all.call_count == 2
    assert not blocks._chains


def test_blocks_changing_under_every_pass_are_left_to_their_writer() -> None:
    """REFRESH_ATTEMPTS passes, then a warning - no endless loop"""
    blocks, manager = _blocks([0] * REFRESH_ATTEMPTS)

    with patch.object(ObjectScopeBlocks, 'blocks_of', return_value=[COMPUTED]), \
         patch.object(module.LOGGER, 'warning') as warning:
        assert blocks.refresh([7]) == 0

    assert manager.aggregate_all.call_count == REFRESH_ATTEMPTS
    warning.assert_called_once()


def test_an_unchanged_block_writes_nothing() -> None:
    """Nothing to swap"""
    blocks, manager = _blocks([])

    with patch.object(ObjectScopeBlocks, 'blocks_of', return_value=[STORED]):
        assert blocks.refresh([7]) == 0

    manager.bulk_write.assert_not_called()
