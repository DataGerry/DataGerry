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
One scope-block refresh for a run of object updates, instead of one per update

``ObjectsManager.update_object`` refreshes the written object's block, and the blocks naming it as their network, after
every write - a handful of reads per object. A write of many objects (a bulk update, an IPAM unassign over its owners)
collects the written ids in the manager's ``deferred_scope_ids`` instead and refreshes them together when it is done
"""
from collections.abc import Iterator
from contextlib import contextmanager

from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.manager.objects_manager import ObjectsManager
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectScopeKey
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['scope_refresh_deferred']

# The block lists naming a written object that a single update refreshes too (a subnet's supernet may have changed)
DEFERRED_NAMING_KEYS: tuple[CmdbObjectScopeKey, ...] = (CmdbObjectScopeKey.NETWORKS,)


@contextmanager
def scope_refresh_deferred(objects_manager: ObjectsManager, refresh_on_failure: bool = False) -> Iterator[None]:
    """
    Defers the scope-block refresh of every update written through the manager inside the block to one refresh at its
    end - of the written objects and of the objects naming one of them as their network

    Inside a deferral already running, it adds nothing: the outer one refreshes everything written

    Args:
        objects_manager (ObjectsManager): The manager the updates are written through
        refresh_on_failure (bool): Whether a block left by an error still refreshes what was written - for writes that
            stay written (best-effort, never raised over the error); False for writes the failure undoes, which
            restores the stored blocks. Defaults to False

    Raises:
        BaseManagerGetError: When the objects naming the written ones could not be listed (after a clean block)
        BaseManagerIterationError: When an object, the location tree or a subnet could not be read (after a clean
            block)
        BaseManagerUpdateError: When a block could not be written (after a clean block)

    Yields:
        None: Inside the block, the updates are collected
    """
    if objects_manager.deferred_scope_ids is not None:
        yield
        return

    deferred: list[int] = []
    objects_manager.deferred_scope_ids = deferred
    succeeded: bool = False

    try:
        yield
        succeeded = True
    finally:
        objects_manager.deferred_scope_ids = None

        if not succeeded and refresh_on_failure:
            ObjectScopeBlocks(objects_manager).try_refresh_naming(deferred, DEFERRED_NAMING_KEYS)

    ObjectScopeBlocks(objects_manager).refresh_naming(deferred, DEFERRED_NAMING_KEYS)
