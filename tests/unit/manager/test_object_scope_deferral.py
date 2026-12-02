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
Unit tests for cmdb.manager.object_scope_deferral

The written ids are collected while the block runs and refreshed once at its end; a failure refreshes nothing unless
asked to, and then best-effort; a deferral inside a running one leaves the refresh to the outer one
"""
from unittest.mock import MagicMock

import pytest

from cmdb.manager import object_scope_deferral
from cmdb.manager.object_scope_deferral import DEFERRED_NAMING_KEYS, scope_refresh_deferred
from cmdb.models.object_model import CmdbObjectScopeKey
# -------------------------------------------------------------------------------------------------------------------- #

FIRST_ID, SECOND_ID = 11, 12


class _Failure(Exception):
    """The error a block fails with"""


@pytest.fixture(name='blocks')
def fixture_blocks(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The scope blocks are recorded, not computed"""
    blocks = MagicMock()
    monkeypatch.setattr(object_scope_deferral, 'ObjectScopeBlocks', blocks)
    return blocks


def _manager() -> MagicMock:
    """An objects manager not deferring yet"""
    manager = MagicMock()
    manager.deferred_scope_ids = None

    return manager


def _write(manager: MagicMock, *object_ids: int) -> None:
    """What update_object does while deferring"""
    manager.deferred_scope_ids.extend(object_ids)


def test_the_networks_are_the_naming_keys() -> None:
    """What a single update refreshes besides the object itself"""
    assert DEFERRED_NAMING_KEYS == (CmdbObjectScopeKey.NETWORKS,)


def test_the_written_ids_are_refreshed_once_at_the_end(blocks: MagicMock) -> None:
    """Collected during the block, refreshed together after it, collecting stopped"""
    manager = _manager()

    with scope_refresh_deferred(manager):
        _write(manager, FIRST_ID)
        _write(manager, SECOND_ID)
        blocks.assert_not_called()

    blocks.assert_called_once_with(manager)
    blocks.return_value.refresh_naming.assert_called_once_with([FIRST_ID, SECOND_ID], DEFERRED_NAMING_KEYS)
    assert manager.deferred_scope_ids is None


def test_a_failure_refreshes_nothing_by_default(blocks: MagicMock) -> None:
    """The undone writes restored the stored blocks"""
    manager = _manager()

    with pytest.raises(_Failure), scope_refresh_deferred(manager):
        _write(manager, FIRST_ID)
        raise _Failure

    blocks.assert_not_called()
    assert manager.deferred_scope_ids is None


def test_a_failure_refreshes_the_kept_writes_best_effort_when_asked(blocks: MagicMock) -> None:
    """Writes that stay written get their blocks, never raised over the block's own error"""
    manager = _manager()

    with pytest.raises(_Failure), scope_refresh_deferred(manager, refresh_on_failure=True):
        _write(manager, FIRST_ID)
        raise _Failure

    blocks.return_value.try_refresh_naming.assert_called_once_with([FIRST_ID], DEFERRED_NAMING_KEYS)
    blocks.return_value.refresh_naming.assert_not_called()
    assert manager.deferred_scope_ids is None


def test_a_nested_deferral_leaves_the_refresh_to_the_outer_one(blocks: MagicMock) -> None:
    """The inner block neither resets the collection nor refreshes"""
    manager = _manager()

    with scope_refresh_deferred(manager):
        with scope_refresh_deferred(manager, refresh_on_failure=True):
            _write(manager, FIRST_ID)

        assert manager.deferred_scope_ids == [FIRST_ID]
        blocks.assert_not_called()
        _write(manager, SECOND_ID)

    blocks.return_value.refresh_naming.assert_called_once_with([FIRST_ID, SECOND_ID], DEFERRED_NAMING_KEYS)


def test_a_block_writing_nothing_refreshes_an_empty_selection(blocks: MagicMock) -> None:
    """refresh_naming answers an empty selection without a read"""
    manager = _manager()

    with scope_refresh_deferred(manager):
        pass

    blocks.return_value.refresh_naming.assert_called_once_with([], DEFERRED_NAMING_KEYS)
