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
The pass a migration runs to compute every stored object's scope block again - for an update that changes what a
block holds (``updater_20261128`` gave every object one, ``updater_20261129`` added its related objects)

It runs the live computation (``ObjectScopeBlocks.refresh``) on purpose: the block is derived data that must equal what
the writes compute. Re-run safe: ``refresh`` writes only a block that differs from the computed one, so a second run -
or a run after one stopped part-way - writes only the objects still missing theirs
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database import MongoDatabaseManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.manager.objects_manager import ObjectsManager
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

__all__: list[str] = [
    'refresh_every_scope_block',
]

# The literals of the pass are frozen: the migrations running it must keep meaning what they meant when they shipped
OBJECTS: str = 'framework.objects'
PUBLIC_ID: str = 'public_id'
MONGO_ID: str = '_id'
# Objects handed to one refresh
BATCH_SIZE: int = 1000


def refresh_every_scope_block(dbm: MongoDatabaseManager, db_name: str, objects_manager: ObjectsManager,
                              updater_name: str) -> int:
    """
    Refreshes the scope block of every stored object, batch by batch - the ids read once, without the documents

    Args:
        dbm (MongoDatabaseManager): The database manager of the migration
        db_name (str): The database migrated
        objects_manager (ObjectsManager): The migration's objects manager - the blocks are computed through it
        updater_name (str): The migration, named in the log line

    Raises:
        BaseManagerIterationError | BaseManagerUpdateError: When a read or a write fails

    Returns:
        int: The number of blocks written
    """
    blocks: ObjectScopeBlocks = ObjectScopeBlocks(objects_manager)
    cursor: Any = dbm.find(OBJECTS, db_name, {}, projection={MONGO_ID: 0, PUBLIC_ID: 1})
    batch: list[int] = []
    written: int = 0

    for document in cursor:
        batch.append(document[PUBLIC_ID])

        if len(batch) >= BATCH_SIZE:
            written += blocks.refresh(batch)
            batch = []

    written += blocks.refresh(batch)
    LOGGER.info("[%s] %d scope blocks written", updater_name, written)

    return written
