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
What goes with a deleted user group: its assignments, inside the group delete's ledger
"""
from typing import Any

from cmdb.framework.write_ledger import WriteLedger
from cmdb.framework.access_engine import forget_grants
from cmdb.manager.access_assignments_manager import AccessAssignmentsManager
from cmdb.models.cmdb_dao import CmdbDAO
from cmdb.framework.access_rules.access_rule_constants import AccessRuleMessage
# -------------------------------------------------------------------------------------------------------------------- #


def _public_ids(documents: list[dict[str, Any]]) -> list[int]:
    """
    The public_ids of documents, in their order

    Args:
        documents (list[dict[str, Any]]): The documents

    Returns:
        list[int]: Their public_ids
    """
    return [document[CmdbDAO.PUBLIC_ID_KEY] for document in documents]


def delete_group_assignments(ledger: WriteLedger, assignments: AccessAssignmentsManager,
                             group_id: int) -> list[dict[str, Any]]:
    """
    Deletes a user group's assignments inside the group delete's ledger: recorded first, so a failure of this write
    or a later one puts back every assignment that went. One read, one write - the delete names the ids read, so an
    assignment written in between is not deleted without its record (it is left, as any write racing a delete). The
    assignments read are answered, so the caller's history names exactly the ones deleted

    Args:
        ledger (WriteLedger): The group delete's ledger
        assignments (AccessAssignmentsManager): The assignments of the request's database
        group_id (int): The user group being deleted

    Raises:
        AccessAssignmentsManagerGetError: When the read fails
        AccessAssignmentsManagerDeleteError: When the delete fails

    Returns:
        list[dict[str, Any]]: The assignments deleted, as stored
    """
    priors: list[dict[str, Any]] = assignments.assignments_of_group(group_id, with_mongo_id=True)

    if not priors:
        return []

    ledger.deleted_many(assignments, priors, AccessRuleMessage.GROUP_ASSIGNMENTS_DELETED.value.format(
        group_id=group_id))
    assignments.delete_assignments(_public_ids(priors))
    # The request's access grants are stale now
    forget_grants()

    return priors
