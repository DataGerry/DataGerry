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
Constants for the CmdbObject REST routes

Holds the named values shared across the object routes and their helper so the routes never
compare against bare string literals. The CmdbObject document's own keys are NOT here - they belong to
the model (``CmdbObjectKey`` in ``cmdb.models.object_model``); what lives here is what belongs to the
REST surface: query parameters, response keys and the routes' own limits
"""
from typing import Any

from cmdb.utils import BaseStrEnum
from cmdb.class_schema.write_schema_helper import build_update_schema, build_write_schema
from cmdb.manager.objects_manager_constants import TYPE_GROUP_COUNT_KEY, TYPE_GROUP_ID_KEY
from cmdb.models.log_model.object_log_constants import OBJECT_LOG_LOST_MARKER
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'MAX_DASHBOARD_GROUPS',
    'MAX_BULK_UPDATE_OBJECTS',
    'BULK_UPDATE_TOO_MANY_MESSAGE',
    'BULK_UPDATE_RESIDUE_MESSAGE',
    'OBJECT_IDS_REQUIRED_MESSAGE',
    'BULK_PATCH_KEYS',
    'BULK_PATCH_NO_CHANGE_MESSAGE',
    'BULK_PATCH_ACTIVE_NOT_BOOLEAN_MESSAGE',
    'OBJECT_UPDATE_SERVER_OWNED_KEYS',
    'OBJECT_CREATE_SCHEMA',
    'OBJECT_COMMENT_RULE',
    'LOCATION_SCOPE_CACHE_KEY',
    'OBJECT_UPDATE_SCHEMA',
    'PUT_DROPS_STORED_FIELDS_MESSAGE',
    'PUT_PATH_ID_NOT_LISTED_MESSAGE',
    'PUT_CHANGES_TYPE_MESSAGE',
    'BULK_PUT_CHANGES_MDS_MESSAGE',
    'ACTIVATION_RIGHT_MISSING_MESSAGE',
    'OBJECT_LOG_LOST_MARKER',
    'DELETE_CLEANUP_INCOMPLETE_MARKER',
    'DeleteCleanupStep',
    'SINGLE_OBJECT_VIEW_MODES',
    'SINGLE_OBJECT_VIEW_INVALID_MESSAGE',
    'ObjectViewMode',
    'ObjectPatchKey',
    'ObjectQueryParam',
    'ObjectGroupKey',
    'BulkDeleteKey',
    'ObjectLogComment',
    'PersonGroupsChangeKey',
    'PERSON_GROUPS_CHANGE_SCHEMA',
    'PERSON_GROUPS_BOTH_MESSAGE',
    'PERSON_GROUPS_RESIDUE_MESSAGE',
]

# Maximum number of type groups returned for the dashboard chart by the group-by route. The chart shows
# the biggest groups only, so the route stops collecting once it has this many
MAX_DASHBOARD_GROUPS: int = 5

# The CmdbObject fields `GET /objects/group/<value>` may group by. Every group id is resolved as a CmdbType,
# so no other field could answer
GROUPABLE_OBJECT_FIELDS: frozenset[str] = frozenset({CmdbObjectKey.TYPE_ID.value})
OBJECT_GROUP_FIELD_REFUSED_MESSAGE: str = "Objects can only be grouped by 'type_id', not by '{field}'!"

# How often the relation cascade of an object delete reads again for relations created while it ran. Each round
# deletes and logs exactly the relations it read; a relation still appearing after this many rounds means something
# keeps relating the deleted objects, and is left - with a warning - rather than looped on forever
RELATION_CASCADE_MAX_ROUNDS: int = 5

# Joins the per-scope messages of a rejected write when several required fields are left without a
# value (one message for the top-level fields, one per multi-data section)
REQUIRED_FIELD_ERROR_SEPARATOR: str = ' | '

# Joins the messages of a write refused for its field values (a value too long for its field kind, or
# not matching its field's pattern), one message per field and place
FIELD_VALUE_ERROR_SEPARATOR: str = ' | '

# The most distinct objects one bulk update (`PUT /objects/<id>?objectIDs=`) may name. Every target runs the full
# update pipeline and is held in the request's write ledger until all are written, so the selection is bounded - the
# same bound as the other bulk selections
MAX_BULK_UPDATE_OBJECTS: int = 5000
BULK_UPDATE_TOO_MANY_MESSAGE: str = (
    "A bulk update may name at most {limit} distinct Objects in 'objectIDs', this one names {count}!"
)
# The 500 of a bulk update that failed part-way and whose undo could not put every written Object back
BULK_UPDATE_RESIDUE_MESSAGE: str = (
    "The bulk update failed and could not be fully undone - these Objects keep the new values: {residue}"
)
# The bulk PATCH (`PATCH /objects/?objectIDs=`) has no path id to fall back on
OBJECT_IDS_REQUIRED_MESSAGE: str = "A bulk change must name its Objects in 'objectIDs'!"
# The key of the caller's view of the location tree in ObjectWriteContext.read_scope_cache - worked out once per
# request
LOCATION_SCOPE_CACHE_KEY: str = 'location_scope'
# The keys a PUT or create body may carry but the server always takes from the stored object or stamps itself.
# Dropped from the update and the create schema, so the validator purges them; public_id stays (the PUT route pins it,
# a create may name an unused one)
OBJECT_UPDATE_SERVER_OWNED_KEYS: frozenset[str] = frozenset({
    CmdbObjectKey.AUTHOR_ID.value,
    CmdbObjectKey.CREATION_TIME.value,
    CmdbObjectKey.LAST_EDIT_TIME.value,
    CmdbObjectKey.VERSION.value,
})
# A full-object PUT that would silently drop fields the stored object carries is refused - the subset form is PATCH
PUT_DROPS_STORED_FIELDS_MESSAGE: str = (
    "An update replaces the whole Object and must carry every field it stores - Object {public_id} would lose "
    "{missing}. Use PATCH to change only some fields!"
)
# A bulk PUT names its path Object among its targets - the path never names an Object the update leaves alone
PUT_PATH_ID_NOT_LISTED_MESSAGE: str = (
    "The Object in the path ({public_id}) must be one of the Objects named in 'objectIDs'!"
)
# An Object keeps its type: its stored fields and type-bound data all belong to that type
PUT_CHANGES_TYPE_MESSAGE: str = (
    "An Object's type cannot be changed - Object {public_id} is of type {stored_type_id}, the update names "
    "{sent_type_id}!"
)
# One payload for many Objects would give each of them the same multi-data rows, replacing their own
BULK_PUT_CHANGES_MDS_MESSAGE: str = (
    "A bulk update writes one payload to every Object, so its multi-data sections must equal each Object's own - "
    "Object {public_id}'s differ. Change multi-data rows with PATCH /objects/<public_id>!"
)
# The 400 of a bulk PATCH that changes nothing, and of an 'active' value that is not a boolean
BULK_PATCH_NO_CHANGE_MESSAGE: str = "A bulk change must change at least one field or the active state!"
BULK_PATCH_ACTIVE_NOT_BOOLEAN_MESSAGE: str = "'active' must be true or false!"
# The 403 of an update that would change an Object's active state without the activation right - the right the state
# route asks for. An update that leaves the state as stored needs only the edit right
ACTIVATION_RIGHT_MISSING_MESSAGE: str = (
    "Changing the active state of Object {public_id} requires the right '{right}'!"
)




class ObjectLogComment(BaseStrEnum):
    """The comment the backend writes on a CmdbObjectLog entry it creates itself"""
    CREATED = 'Object created'
    DELETED = 'Object was deleted'
    ACTIVE_CHANGED = 'Active status has changed'
    IMPORTED = 'Object was imported'
    SUBNET_UNASSIGNED_FROM_SUPERNET = 'Subnet unassigned from its supernet'
    IPS_UNASSIGNED_FROM_SUBNET = 'Interface unassigned from a subnet'
    LOCATION_MOVED = 'Moved in the location tree'
    MOUNTED_INTO_RACK = 'Mounted into a rack'
    REMOVED_FROM_RACK = 'Removed from a rack'
    SYNCED_FROM_USER_MANAGEMENT = 'Synced from user management'
    UNLINKED_FROM_USER_MANAGEMENT = 'Unlinked from user management'


class ObjectViewMode(BaseStrEnum):
    """
    Accepted values of the ``view`` query parameter on the object list / reference / single routes

    Selects how each CmdbObject is serialised in the response: ``NATIVE`` returns the stored
    document as-is, ``RENDER`` returns the rendered (display) representation and ``VALUES``
    returns the stored document with its ``fields`` and ``multi_data_sections`` reshaped into
    name-keyed maps.

    ``VALUES`` is a **read-only** serialisation built for external consumers: it answers "what is
    this field worth" with a dict lookup instead of a scan over the stored arrays. It deliberately
    drops each field entry's ``type`` and every MDS row's ``multi_data_id``, so a payload read this
    way can NOT be written back - see ``build_object_value_view``. Every other top-level key of the
    document is passed through untouched
    """
    NATIVE = 'native'
    RENDER = 'render'
    VALUES = 'values'


class ObjectPatchKey(BaseStrEnum):
    """
    The only keys accepted in a partial-update (PATCH) object payload

    A PATCH body may carry a subset of regular ``FIELDS`` plus three symmetric MDS-row lists:
    ``CREATED_MDS_ROWS`` (the backend assigns each new row's multi_data_id and bumps the section
    counter), ``EDITED_MDS_ROWS`` and ``DELETED_MDS_ROWS``, an optional ``COMMENT`` for the edit
    log, and an optional ``LOCATION_NAME`` (the custom CmdbLocation tree name; the parent itself is
    patched through the location field in ``FIELDS``). Any other key (an immutable identifier or a
    server-managed field) is rejected so clients cannot silently attempt to change it
    """
    FIELDS = 'fields'
    CREATED_MDS_ROWS = 'created_mds_rows'
    EDITED_MDS_ROWS = 'edited_mds_rows'
    DELETED_MDS_ROWS = 'deleted_mds_rows'
    COMMENT = 'comment'
    LOCATION_NAME = 'location_name'


# The edit-log comment a write body may carry - by PATCH and by PUT alike. Never stored on the object: the update
# takes it off for the log, where a null one is the empty comment
OBJECT_COMMENT_RULE: dict[str, Any] = {'type': 'string', 'required': False, 'nullable': True, 'empty': True}

# The create body's schema: the document schema without the keys the server stamps on a new object (the creator is the
# request user, the edit stamp empty, the time and the version the server's), so the validator purges them - a create
# cannot claim another author or a fake edit time. public_id stays: a create may name an unused id
OBJECT_CREATE_SCHEMA: dict[str, Any] = build_write_schema(CmdbObject.SCHEMA, OBJECT_UPDATE_SERVER_OWNED_KEYS)

# The PUT body's schema: the document schema without the server-owned keys and without defaults, so a key the body
# leaves out stays out and keeps its stored value - plus the edit-log comment, which the document does not declare
# because it is never stored (the validator would purge it otherwise)
OBJECT_UPDATE_SCHEMA: dict[str, Any] = {
    **build_update_schema(CmdbObject.SCHEMA, OBJECT_UPDATE_SERVER_OWNED_KEYS),
    ObjectPatchKey.COMMENT.value: {**OBJECT_COMMENT_RULE},
}


class ObjectQueryParam(BaseStrEnum):
    """
    Query parameters the object routes read directly off the request

    ``OBJECT_IDS`` is read by the bulk update only, as REPEATED parameters (`objectIDs=1&objectIDs=2`, what
    Angular produces from an array of params). A comma-joined value (`objectIDs=1,2`) is one unusable id - a 400.

    ``CLONE_PORTS_FROM`` is read by the create route only: the public_id of the object whose ports the new
    object gets copies of.

    ``VIEW`` is read off the request by the SINGLE object route only. The list and reference routes
    receive the same parameter through ``parse_collection_parameters``, which puts it into
    ``params.optional`` instead - so those two read it from there, not here
    """
    OBJECT_IDS = 'objectIDs'
    VIEW = 'view'
    CLONE_PORTS_FROM = 'clone_ports_from'


class ObjectGroupKey(BaseStrEnum):
    """
    Keys of one group returned by the dashboard group-by route - exactly these four

    ``ID`` (the type_id) and ``COUNT`` come from the manager's per-type count; ``LABEL`` and ``TYPE_COLOR`` are
    added by the route from the group's CmdbType so the chart can render a group without resolving the type itself
    """
    ID = TYPE_GROUP_ID_KEY
    COUNT = TYPE_GROUP_COUNT_KEY
    LABEL = 'label'
    TYPE_COLOR = 'type_color'


class BulkDeleteKey(BaseStrEnum):
    """Keys of the bulk-delete response body"""
    SUCCESSFULLY = 'successfully'


# The fixed text a failed cleanup step after an object delete is logged under. The object is gone by then, so the step
# is best-effort and the delete still succeeds - this marker is how an operator finds what was left behind: alert on it,
# and the line names the step and the object ids
DELETE_CLEANUP_INCOMPLETE_MARKER: str = 'DELETE_CLEANUP_INCOMPLETE'


class DeleteCleanupStep(BaseStrEnum):
    """The cleanup steps after an object delete run through `run_delete_cleanup_step`, as its log line names them"""
    REFERENCES = 'references'
    OBJECT_GROUPS = 'object_groups'
    RELATIONS = 'relations'
    ATTACHMENTS = 'attachments'
    RACK = 'rack'
    PORTS = 'ports'
    PERSON_SELECTORS = 'person_selectors'
    ISMS_PERSON_REFERENCES = 'isms_person_references'


# Refusal (HTTP 400) when the single object route is asked for a view mode it does not serve. Names
# what was sent and what is allowed, because the omission of 'native' is otherwise surprising
SINGLE_OBJECT_VIEW_INVALID_MESSAGE: str = (
    "'{view}' is not a supported view for a single Object. Allowed: {allowed}. Use "
    "'/objects/native/<public_id>' for the stored document!"
)

# The view modes the SINGLE object route serves. RENDER is its default and keeps the route's
# historical behaviour; VALUES is the read-optimised map form. NATIVE is absent on purpose - the
# stored document has its own route (/objects/native/<public_id>), so accepting it here would give
# one shape two addresses. Declared below the enum because it is built from its members
SINGLE_OBJECT_VIEW_MODES: tuple[str, ...] = (
    ObjectViewMode.RENDER.value,
    ObjectViewMode.VALUES.value,
)

# What a bulk PATCH body may carry: the field subset and the edit-log comment of a PATCH, plus the active state. No
# multi-data rows (their ids belong to one object) and no location name (it renames one object's node)
BULK_PATCH_KEYS: frozenset[str] = frozenset({
    ObjectPatchKey.FIELDS.value, ObjectPatchKey.COMMENT.value, CmdbObjectKey.ACTIVE.value,
})


class PersonGroupsChangeKey(BaseStrEnum):
    """Keys of a `PATCH /objects/<public_id>/person_groups` body - the groups the person joins and leaves"""
    ADD = 'add'
    REMOVE = 'remove'


# The body of a person's membership change: two lists of group ids, each optional and bounded like a bulk update
PERSON_GROUPS_CHANGE_SCHEMA: dict[str, Any] = {
    key.value: {'type': 'list', 'required': False, 'maxlength': MAX_BULK_UPDATE_OBJECTS,
                'schema': {'type': 'integer'}}
    for key in PersonGroupsChangeKey
}
# Refusal (HTTP 400) of a membership change naming a group both to join and to leave
PERSON_GROUPS_BOTH_MESSAGE: str = "A PersonGroup may not be both added and removed: {ids}!"
# The 500 of a membership change that failed part-way and whose undo could not put every written object back - the
# changed groups, and the person when its own update was part of it
PERSON_GROUPS_RESIDUE_MESSAGE: str = (
    "The membership change failed and could not be fully undone - these Objects keep their new values: {residue}"
)
