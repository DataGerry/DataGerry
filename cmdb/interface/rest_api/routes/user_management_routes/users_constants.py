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
Constants consumed by the CmdbUser routes

The rights the routes demand, and which fields of a user an update may change - and by whom. The
update route lets a user edit their OWN record without the edit right (the ``excepted`` carve-out),
so the fields are split by what they decide: a profile field describes the user, an administrative
field decides what the user may do, and a server-owned field is never set through the route at all
"""
from cmdb.utils import BaseStrEnum
from cmdb.models.user_model.cmdb_user_key_enum import CmdbUserKey
# -------------------------------------------------------------------------------------------------------------------- #


class UserAccessRight(BaseStrEnum):
    """The ``base.user-management.user.*`` rights enforced by the CmdbUser routes"""
    VIEW = 'base.user-management.user.view'
    ADD = 'base.user-management.user.add'
    EDIT = 'base.user-management.user.edit'
    DELETE = 'base.user-management.user.delete'


class UserRightsKey(BaseStrEnum):
    """The keys of ``GET /users/<public_id>/rights``: the user, the groups the rights come from, the rights"""
    PUBLIC_ID = 'public_id'
    GROUP_IDS = 'group_ids'
    RIGHTS = 'rights'


# The 500 of a rights read whose user's groups cannot be read - the server's fault
USER_GROUPS_NOT_READABLE_MESSAGE: str = "The user groups of the User with ID: {public_id} could not be read!"


# Fields a user may change on their own record without holding UserAccessRight.EDIT
PROFILE_FIELDS: frozenset[CmdbUserKey] = frozenset({
    CmdbUserKey.FIRST_NAME,
    CmdbUserKey.LAST_NAME,
    CmdbUserKey.EMAIL,
    CmdbUserKey.IMAGE,
})

# Fields that decide what a user may do: only a holder of UserAccessRight.EDIT may change them. On a
# self-edit without that right each one must equal the stored value
ADMINISTRATIVE_FIELDS: frozenset[CmdbUserKey] = frozenset({
    CmdbUserKey.GROUP_IDS,
    CmdbUserKey.ACTIVE,
    CmdbUserKey.AUTHENTICATOR,
    CmdbUserKey.API_LEVEL,
    CmdbUserKey.USER_NAME,
})

# Fields the update route never sets, whoever asks. The tenant database binds every manager in cloud
# mode, the ConfigItem limit comes from the subscription, and a password changes only through
# `PATCH /users/<id>/password`, which hashes it and refuses a directory-managed account
SERVER_OWNED_FIELDS: frozenset[CmdbUserKey] = frozenset({
    CmdbUserKey.DATABASE,
    CmdbUserKey.CONFIG_ITEMS_LIMIT,
    CmdbUserKey.PASSWORD,
})

# Fields the Service Portal owns in cloud mode: nobody changes them through the update route there, whatever their
# rights. A cloud login finds the tenant user by the portal's email, so a changed email would leave the portal account
# without its user and the next login would create a second one. An overlay on the sets above and below, not a part of
# their partition: on premise these fields follow their own set's rule
CLOUD_PORTAL_OWNED_FIELDS: frozenset[CmdbUserKey] = frozenset({
    CmdbUserKey.EMAIL,
    CmdbUserKey.USER_NAME,
})

# Fields the update route takes from elsewhere, whatever the body says: the public_id from the URL, the
# registration_time from the stored user, the sync_pending mark from the user -> person sync alone (no user write
# stores it). The write schemas drop all three from the body. Together with the three sets above they name every
# CmdbUserKey, so a new user field has to be placed in one of them
ROUTE_HANDLED_FIELDS: frozenset[CmdbUserKey] = frozenset({
    CmdbUserKey.PUBLIC_ID,
    CmdbUserKey.REGISTRATION_TIME,
    CmdbUserKey.SYNC_PENDING,
})

# The refusals of `guard_user_update`, formatted with the offending field's name
ADMINISTRATIVE_FIELD_REFUSED: str = (
    "The field '{field}' can only be changed by a user holding the right " + UserAccessRight.EDIT.value + "!"
)
SERVER_OWNED_FIELD_REFUSED: str = "The field '{field}' cannot be changed through this route!"
CLOUD_PORTAL_OWNED_FIELD_REFUSED: str = (
    "The field '{field}' is managed by the DataGerry Service Portal in the cloud edition and cannot be changed here!"
)
PASSWORD_FIELD_REFUSED: str = (
    "A password cannot be set through this route - use PATCH /users/<public_id>/password instead!"
)


# Refusal (HTTP 400) when another CmdbUser already carries the user_name - by the route's pre-check or, under
# a concurrent write, by the unique index on user_name. The name is compared exactly as sent, as the index does
USER_NAME_TAKEN_MESSAGE: str = "A User with the user_name '{user_name}' already exists!"

# Server error (HTTP 500) when the CmdbUser the insert just reported cannot be read back - the server losing
# sight of its own write, not a missing resource the caller asked for
USER_CREATED_NOT_READABLE_MESSAGE: str = "Could not retrieve the created User from the database!"

# The 404 of every route whose path names a user that does not exist - the user routes and the user-settings writes
USER_NOT_FOUND_MESSAGE: str = "The User with ID:{public_id} was not found!"

# The 500 of every route whose path names a user that cannot be read - the read failed, or the stored document is one
# the model refuses (`UsersManagerGetError`). A failed read is the route's 500 like on every other route; a missing user
# is USER_NOT_FOUND_MESSAGE's 404
USER_NOT_READABLE_MESSAGE: str = "Failed to retrieve the User with ID: {public_id}!"

# The 403 of a write on the administrator group by a caller outside it: only an administrator may assign the admin
# group, change an administrator's administrative fields or password, or delete an administrator. Formatted with
# what the caller tried
ADMINISTRATOR_ONLY_REFUSED: str = "Only an administrator may {action}!"
ASSIGN_ADMIN_GROUP_ACTION: str = "assign the administrator group"

# Putting users into user groups that hold more than the caller: the refusal, one part per group, the rights part
MEMBERSHIP_BEYOND_MSG: str = "You cannot put users into user groups holding more than you do: {details}"
MEMBERSHIP_GROUP_PART: str = "group {group_id} - {beyond}"
MEMBERSHIP_RIGHTS_PART: str = "rights {names}"
MEMBERSHIP_PART_SEPARATOR: str = ", "
MEMBERSHIP_GROUP_SEPARATOR: str = "; "
CHANGE_ADMINISTRATOR_ACTION: str = "change the field '{field}' of an administrator"
CHANGE_ADMINISTRATOR_PASSWORD_ACTION: str = "change the password of an administrator"
DELETE_ADMINISTRATOR_ACTION: str = "delete an administrator"

# The 400 of a write that would leave the administrator group without an active member - nobody could administrate
# DataGerry any more
LAST_ADMINISTRATOR_REFUSED: str = (
    "The User with ID: {public_id} is the last active administrator and cannot be {change}!"
)
LAST_ADMINISTRATOR_DEACTIVATED: str = "deactivated"
LAST_ADMINISTRATOR_DEMOTED: str = "moved out of the administrator group"
LAST_ADMINISTRATOR_DELETED: str = "deleted"

# The single group a user had before it was a member of several: a create or update still sending the key is refused
# (400) - every route drops an undeclared key silently, which would put the user into the default group without a word
RETIRED_GROUP_ID_KEY: str = 'group_id'
RETIRED_GROUP_ID_MSG: str = "no longer exists - send 'group_ids', a list of group ids"

# The 400 of a write that would take the bootstrap administrator out of the administrator group - with other
# administrators present too: that user is the one administrator an installation always has
BOOTSTRAP_ADMINISTRATOR_DEMOTION_REFUSED: str = (
    "The User with ID: {public_id} is the initial administrator and always stays in the administrator group "
    "(ID: {group_id})!"
)
