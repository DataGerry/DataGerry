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
Database update 20261203: an assignment's uniqueness is judged on its scope as one canonical text

``access.assignments`` stored one group, role and scope once through the unique index ``group_role_scope`` =
``(group_id, role_id, scope)``. A conditional scope is a list of conditions, so that index is multikey and MongoDB holds
its uniqueness per condition: two assignments of one group and role whose scopes share a single condition clashed,
although their scopes differ - the alternatives the scope grammar puts into separate assignments could not be stored.

The successor ``group_role_scope_key`` reads the stored-only ``scope_key`` - the scope as canonical text - and is added
by the startup index reconciliation, which only adds a declared index whose name is missing. It is partial (only
documents carrying the key), so it can be built before this update runs. This update stamps ``scope_key`` on every
assignment that lacks it, then drops the predecessor.

Re-run safe: the stamp selects only assignments without the key, and the drop is skipped when the index is gone. A
database without assignments - a fresh one included - gets only the version stamp
"""
import json
from logging import Logger, getLogger
from typing import Any

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
ASSIGNMENTS: str = 'access.assignments'
SCOPE: str = 'scope'
SCOPE_KEY: str = 'scope_key'
UNCONDITIONAL_SCOPE: str = '*'
REPLACED_INDEX: str = 'group_role_scope'
WITHOUT_KEY: dict[str, Any] = {SCOPE_KEY: {'$exists': False}}


def scope_text(scope: Any) -> str:
    """
    A scope as the canonical text the unique index compares - ``*`` itself, a condition list its JSON, keys sorted

    Args:
        scope (Any): The stored scope

    Returns:
        str: The canonical text
    """
    if scope == UNCONDITIONAL_SCOPE:
        return UNCONDITIONAL_SCOPE

    return json.dumps(scope, sort_keys=True, separators=(',', ':'), default=str)

# ---------------------------------------------- Update20261203 - CLASS ---------------------------------------------- #

class Update20261203(BaseDatabaseUpdate):
    """
    Stamps every assignment with its scope's canonical text and drops the multikey unique index it replaces

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261203


    def description(self) -> str:
        return "An assignment's uniqueness is judged on its scope as one canonical text"


    def start_update(self) -> None:
        """
        Stamps the assignments without a scope key, drops ``group_role_scope`` when present, then bumps the version

        Raises:
            UpdaterException: If a read or a write fails - a unique index refusing a stamped key among them (two
                assignments whose scopes are one canonical text) - or the version cannot be written
        """
        try:
            assignments: Any = self.dbm.get_collection(ASSIGNMENTS, self.db_name)
            stamped: int = 0

            for document in list(assignments.find(WITHOUT_KEY, {'_id': 1, SCOPE: 1})):
                assignments.update_one({'_id': document['_id']},
                                       {'$set': {SCOPE_KEY: scope_text(document.get(SCOPE))}})
                stamped += 1

            if stamped:
                LOGGER.info("[updater_20261203] Stamped the scope key on %d assignment(s)", stamped)

            if self.dbm.drop_index(ASSIGNMENTS, self.db_name, REPLACED_INDEX):
                LOGGER.info("[updater_20261203] Dropped the '%s' index of %s", REPLACED_INDEX, ASSIGNMENTS)

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
