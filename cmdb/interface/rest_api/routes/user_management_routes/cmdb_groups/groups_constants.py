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
Constants used by the CmdbUserGroup REST routes

Centralises the ACL right strings each endpoint guards on and the URL segments the blueprint
registers, so the route module carries no magic strings (matching the per-section folder convention
used by cmdb_categories / cmdb_section_templates / cmdb_license). The right values must match the
``base.user-management.group.*`` rights registered in the right tree
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

# Base prefix of the CmdbUserGroup ACL rights (as registered in the right tree)
GROUP_RIGHT_PREFIX: str = 'base.user-management.group'

# Per-endpoint ACL rights checked by the route ``protect`` decorators
GROUP_ADD_RIGHT: str = f'{GROUP_RIGHT_PREFIX}.add'
GROUP_VIEW_RIGHT: str = f'{GROUP_RIGHT_PREFIX}.view'
GROUP_EDIT_RIGHT: str = f'{GROUP_RIGHT_PREFIX}.edit'
GROUP_DELETE_RIGHT: str = f'{GROUP_RIGHT_PREFIX}.delete'

# URL segments registered by the groups blueprint
GROUPS_COLLECTION_ROUTE: str = '/'
GROUP_ITEM_ROUTE: str = '/<int:public_id>'

# A delete that names no action for a group that is still some member's only group: those members would be left with
# no group - authenticated, and refused every right. Members in other groups too only lose this one
GROUP_MEMBERS_NEED_ACTION_MSG: str = (
    "The UserGroup with ID:{public_id} is the only group of some of its members - choose action=MOVE (with a "
    "target group_id) or action=DELETE for them!"
)

# A MOVE whose target is the group being deleted moves the members into a group that is about to be gone
GROUP_MOVE_TARGET_IS_SOURCE_MSG: str = (
    "The users of the UserGroup with ID:{public_id} cannot be moved into the group that is being deleted!"
)

# Refusal (HTTP 400) of a group write whose ``rights`` names a right the right tree does not know; {names} lists each
# unknown name once, in the order sent
GROUP_UNKNOWN_RIGHTS_MSG: str = "The UserGroup names rights that do not exist: {names}!"

# Refusal (HTTP 400) when another CmdbUserGroup already carries the name - by the route's pre-check or, under a
# concurrent write, by the unique index on name. The name is compared exactly as sent, as the index does
GROUP_NAME_TAKEN_MSG: str = "A UserGroup with the name '{name}' already exists!"

# Refusal (HTTP 400) of a group create or update granting rights the caller does not hold - directly or through a
# wildcard - so nobody hands out more than they have. Rights the group already holds are not judged
GROUP_RIGHTS_NOT_HELD_MSG: str = "You cannot grant rights you do not hold yourself: {names}"

# Server error (HTTP 500) when the CmdbUserGroup the insert just reported cannot be read back - the server
# losing sight of its own write, not a missing resource the caller asked for
GROUP_CREATED_NOT_READABLE_MSG: str = "Could not retrieve the created UserGroup from the database!"

# Refusal (HTTP 400) of a DELETE-mode group delete whose members include the bootstrap admin user, who must never
# be deleted - checked before anything is written
GROUP_ADMIN_MEMBER_MSG: str = "This UserGroup cannot be deleted because the admin user is part of it!"

# The delete of a protected bootstrap group: the administrator group everywhere, the default user group in the cloud
GROUP_PROTECTED_MSG: str = "Deletion of the UserGroup with ID:{public_id} is not allowed!"
GROUP_CLOUD_DEFAULT_MSG: str = (
    "The UserGroup with ID:{public_id} is a default group of the cloud edition and cannot be deleted!"
)

# Server error (HTTP 500) when a failed group delete could not be fully undone, with the writes still in effect
GROUP_DELETE_UNDO_INCOMPLETE_MSG: str = (
    "The UserGroup delete failed and could not be fully undone - still in effect: {residue}"
)

# The key of the group delete's answer counting the access assignments that went with the group
ASSIGNMENTS_DELETED_KEY: str = 'assignments_deleted'

# What a CmdbUserGroup id is called when a write names one that does not exist
# (routes_helper.abort_on_unknown_references)
USER_GROUP_LABEL: str = 'UserGroup'

# The pre-check sibling of the delete: where the group is still used, and whether that blocks the delete
GROUP_USAGE_ROUTE: str = '/<int:public_id>/usage'

# Refusal (HTTP 400) of a group delete while something that is not a member still names the group; {holders} joins
# the GROUP_USE_* parts that apply. Members are the delete's own ``action`` business, not a holder here
GROUP_IN_USE_MSG: str = "The UserGroup with ID:{public_id} is still in use - {holders}!"
GROUP_USE_LDAP_DEFAULT: str = "it is the default group of the LDAP provider"
GROUP_USE_LDAP_MAPPING: str = "the LDAP group mapping(s) {group_dns} name it"
GROUP_USE_SEPARATOR: str = '; '


class GroupUsageKey(BaseStrEnum):
    """
    Keys of the ``GET /groups/<id>/usage`` answer - where a CmdbUserGroup is still used
    """
    MEMBERS = 'members'
    SOLE_MEMBERS = 'sole_members'
    LDAP_DEFAULT_GROUP = 'ldap_default_group'
    LDAP_GROUP_MAPPINGS = 'ldap_group_mappings'
    ASSIGNMENT_IDS = 'assignment_ids'
    BLOCKS_DELETE = 'blocks_delete'
