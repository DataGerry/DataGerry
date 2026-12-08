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
Database update 20261207: a field class has a name only, unique regardless of case

A field class carried a ``name`` (a lowercase identifier) and a ``label`` (what it was shown under). The label is gone:
the name is what a class is shown under, and two names differing only in case are one name. This update removes the
stored ``label`` from every field class and drops the predecessor of the unique name index, ``name`` (binary
comparison). Its successor ``name_case_insensitive`` is added by the startup index reconciliation, which only adds a
declared index whose name is missing; the stored names are lowercase identifiers, so no two of them clash under it.
The names themselves and every reference to them stay as they are.

Re-run safe: the removal selects only classes still carrying a label, and the drop is skipped when the index is gone.
A database without field classes - a fresh one included - gets only the version stamp
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
FIELD_CLASSES: str = 'access.fieldClasses'
LABEL: str = 'label'
REPLACED_INDEX: str = 'name'
WITH_LABEL: dict[str, Any] = {LABEL: {'$exists': True}}

# ---------------------------------------------- Update20261207 - CLASS ---------------------------------------------- #

class Update20261207(BaseDatabaseUpdate):
    """
    Removes the label of every field class and drops the case-sensitive unique name index

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261207


    def description(self) -> str:
        return "A field class has a name only, unique regardless of case"


    def start_update(self) -> None:
        """
        Removes the stored labels, drops the predecessor index, then bumps the version

        Raises:
            UpdaterException: If the write or the index drop fails, or the version cannot be written
        """
        try:
            result: Any = self.dbm.get_collection(FIELD_CLASSES, self.db_name).update_many(
                WITH_LABEL, {'$unset': {LABEL: ''}},
            )

            if result.modified_count:
                LOGGER.info("[updater_20261207] Removed the label of %d field class(es)", result.modified_count)

            if self.dbm.drop_index(FIELD_CLASSES, self.db_name, REPLACED_INDEX):
                LOGGER.info("[updater_20261207] Dropped the index '%s' of %s", REPLACED_INDEX, FIELD_CLASSES)

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
