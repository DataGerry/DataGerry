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
Database update 20261129: every object's scope block gains its ``related`` list

A scope's ``related_to`` condition reads it - the objects its object relations link it to, either direction, with the
relation of each link. The object relation writes keep it current from now on; this update computes
every block again, so the objects stored before get the list. It runs the shared pass
(``scope_block_refresh.refresh_every_scope_block``) - the live computation on purpose: the block is derived data that
must equal what the writes compute, and a later change of its shape ships its own update running it again.

Re-run safe: ``refresh`` writes only a block that differs from the computed one, so a second run - or a run after one
stopped part-way - writes only the objects still missing theirs. A database without objects gets only the version stamp
"""
from cmdb.database.updater.base_database_update import BaseDatabaseUpdate
from cmdb.database.updater.scope_block_refresh import refresh_every_scope_block

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #


# --------------------------------------------- Update20261129 - CLASS ---------------------------------------------- #

class Update20261129(BaseDatabaseUpdate):
    """
    Computes the scope block of every stored object again - with its related objects

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261129


    def description(self) -> str:
        return "Every object's scope block gains its related objects"


    def start_update(self) -> None:
        """
        Refreshes the block of every object, batch by batch, then bumps the version

        Raises:
            UpdaterException: If a read or a write fails
        """
        try:
            refresh_every_scope_block(self.dbm, self.db_name, self.objects_manager, 'updater_20261129')
            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
