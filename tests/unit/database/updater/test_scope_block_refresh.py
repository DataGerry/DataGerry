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

# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Unit tests for cmdb.database.updater.scope_block_refresh

The pass the scope-block migrations share. Pinned here: the frozen literals against the code's own, the batching
(every id handed to one refresh per batch, the last partial one too), the count written. Its run against a real
database is the migrations' integration tests'
"""
from typing import Any
from unittest.mock import MagicMock, patch

from cmdb.database.updater import scope_block_refresh as module
from cmdb.database.updater.scope_block_refresh import refresh_every_scope_block
from cmdb.models.object_model import CmdbObject, CmdbObjectKey
# -------------------------------------------------------------------------------------------------------------------- #

STORED_OBJECTS: int = 2500
WRITTEN_PER_BATCH: int = 1


def test_the_frozen_literals_match_the_code() -> None:
    """The collection and the key it reads"""
    assert (module.OBJECTS, module.PUBLIC_ID) == (CmdbObject.COLLECTION, CmdbObjectKey.PUBLIC_ID.value)


def _run(documents: Any) -> tuple[int, MagicMock, MagicMock]:
    """The pass on a stood-in database manager, the refresh stood in"""
    dbm = MagicMock()
    dbm.find.return_value = documents
    refresh = MagicMock(return_value=WRITTEN_PER_BATCH)

    with patch.object(module.ObjectScopeBlocks, 'refresh', refresh):
        written: int = refresh_every_scope_block(dbm, 'db', MagicMock(), 'updater_x')

    return written, refresh, dbm


def test_every_object_is_refreshed_in_batches() -> None:
    """Two full batches and the rest; only the ids read"""
    written, refresh, dbm = _run([{'public_id': public_id} for public_id in range(1, STORED_OBJECTS + 1)])

    batches = [call.args[0] for call in refresh.call_args_list]
    assert [len(batch) for batch in batches] == [module.BATCH_SIZE, module.BATCH_SIZE,
                                                 STORED_OBJECTS - 2 * module.BATCH_SIZE]
    assert sum(batches, []) == list(range(1, STORED_OBJECTS + 1))
    assert written == len(batches) * WRITTEN_PER_BATCH
    assert dbm.find.call_args.kwargs['projection'] == {'_id': 0, 'public_id': 1}


def test_no_object_refreshes_nothing() -> None:
    """One empty refresh"""
    _written, refresh, _dbm = _run([])

    refresh.assert_called_once_with([])
