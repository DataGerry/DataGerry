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
Shared constants for the CmdbRelation, CmdbObjectRelation and CmdbObjectRelationLog REST routes

Names the ACL rights guarding the routes - one enum per entity, the three of them together because
they are one family: a relation, the object relations that instantiate it, and the audit trail of
those - plus the request / response keys that belong to a route rather than to the document: the
relation-tab pagination parameters and the keys of the relation-tab instances body.

The document's own keys live with the model (``ObjectRelationKey``, ``ObjectRelationRole``,
``RelationTabKey`` in ``cmdb.models.object_relation_model``, ``ObjectRelationLogKey`` in
``cmdb.models.log_model``) because the managers read the very same keys.
"""
from cmdb.utils import BaseStrEnum
from cmdb.models.object_relation_model import ObjectRelationKey
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'RELATION_FIELD_VALUE_ERROR_SEPARATOR',
    'DEFAULT_TAB_PAGE_SIZE',
    'MAX_TAB_PAGE_SIZE',
    'SORT_DIRECTIONS',
    'TAB_SORT_KEYS',
    'TAB_SORT_KEY_INVALID_MESSAGE',
    'OBJECT_RELATION_TABS_ACCESS_DENIED_MESSAGE',
    'OBJECT_RELATION_TABS_OBJECT_NOT_FOUND_MESSAGE',
    'OBJECT_RELATION_TABS_OBJECT_LOOKUP_FAILED_MESSAGE',
    'OBJECT_RELATION_ACCESS_DENIED_MESSAGE',
    'OBJECT_RELATION_NOT_FOUND_MESSAGE',
    'OBJECT_RELATION_ACL_LOOKUP_FAILED_MESSAGE',
    'OBJECT_RELATION_LOG_ACCESS_DENIED_MESSAGE',
    'OBJECT_RELATION_LOG_NOT_FOUND_MESSAGE',
    'OBJECT_RELATION_RELATION_CHANGED_MESSAGE',
    'OBJECT_RELATION_BULK_SELECTION_LOOKUP_FAILED_MESSAGE',
    'RelationRight',
    'ObjectRelationRight',
    'ObjectRelationLogRight',
    'ObjectRelationTabParam',
    'TabInstancesKey',
    'BulkDeleteKey',
    'MAX_BULK_DELETE_OBJECT_RELATIONS',
    'RELATION_NAME_TAKEN_MESSAGE',
    'RELATION_NAME_SHAPE_MESSAGE',
]

# Page size used when the relation-tab instances route is called without an explicit 'limit'
DEFAULT_TAB_PAGE_SIZE: int = 10

# Upper bound for that route's 'limit'. A tab can hold thousands of instances and each row costs a
# rendered counterpart, so an unbounded page is refused instead of silently served
MAX_TAB_PAGE_SIZE: int = 1000

# Sort directions accepted by the relation-tab instances route, in MongoDB's own encoding
SORT_DIRECTIONS: tuple[int, ...] = (1, -1)

# Sort keys accepted by the relation-tab instances route. A tab is served by the compound
# (relation_id, side, public_id) index, so only public_id sorts a page without an in-memory sort
TAB_SORT_KEYS: tuple[str, ...] = (ObjectRelationKey.PUBLIC_ID.value,)

TAB_SORT_KEY_INVALID_MESSAGE: str = "'sort' must be one of: {allowed}!"

# Refusals of the relation-tab routes. The tabs of an object are as readable as the object itself:
# 403 when the caller may not read it, 404 when it does not exist, 400 when reading it failed
OBJECT_RELATION_TABS_ACCESS_DENIED_MESSAGE: str = (
    "You may not read the relations of the Object with ID:{object_id}!"
)
OBJECT_RELATION_TABS_OBJECT_NOT_FOUND_MESSAGE: str = "The Object with ID:{object_id} was not found!"
OBJECT_RELATION_TABS_OBJECT_LOOKUP_FAILED_MESSAGE: str = (
    "Failed to read the Object with ID:{object_id} whose relations are requested!"
)

# The 403 of a route addressing a stored CmdbObjectRelation - the read, the update, the delete and the bulk delete -
# when the caller may not read one of its two objects, and the 404 of one that does not exist
OBJECT_RELATION_ACCESS_DENIED_MESSAGE: str = "You may not read the ObjectRelation with ID:{public_id}!"
OBJECT_RELATION_NOT_FOUND_MESSAGE: str = "The ObjectRelation with ID:{public_id} was not found!"

# The 500 of an object-relation read when the types the caller may not read could not be resolved
OBJECT_RELATION_ACL_LOOKUP_FAILED_MESSAGE: str = "Failed to resolve which Objects you may read!"

# The 403 of a route addressing a stored CmdbObjectRelationLog - the read and the delete - when the caller may not
# read one of the logged relation's two objects, and the 404 of one that does not exist
OBJECT_RELATION_LOG_ACCESS_DENIED_MESSAGE: str = "You may not read the ObjectRelationLog with ID:{public_id}!"
OBJECT_RELATION_LOG_NOT_FOUND_MESSAGE: str = "The ObjectRelationLog with ID:{public_id} was not found!"


# Refusals (HTTP 400) for a CmdbRelation payload that is not internally consistent. A relation
# declares every field once in its flat `fields` list and its sections only REFERENCE those names, so
# three ways of writing one make the relation unusable without anything else noticing:
#
# * a section naming a field the relation does not declare renders nothing for that entry - and, unlike
#   a CmdbType, is offered nowhere: the update diff (`get_added_and_removed_fields`) compares the flat `fields`
#   list, so an instance never gains a value for it
# * two fields sharing one name make every read of that name ambiguous, and an ObjectRelation keys its
#   stored values by the name alone
# * two sections sharing one name collide wherever a section is addressed by it
#
# The SHAPE of both halves is `CmdbRelation.SCHEMA`'s job - a list of non-blank strings, and a known
# FieldType. These are the rules a Cerberus schema cannot express, because each spans two keys
RELATION_SECTION_FIELD_UNKNOWN_MESSAGE: str = (
    "A section can only show fields this Relation declares. Unknown in {section_name}: {unknown}. "
    "Add the fields to the Relation, or remove them from the section."
)

RELATION_DUPLICATE_FIELD_IDENTIFIER_MESSAGE: str = (
    "A field's name is its identifier and has to be unique within the Relation. Used more than once: "
    "{duplicates}."
)

RELATION_DUPLICATE_SECTION_IDENTIFIER_MESSAGE: str = (
    "A section's name is its identifier and has to be unique within the Relation. Used more than "
    "once: {duplicates}."
)

# Refusals (HTTP 400) of a CmdbObjectRelation write whose endpoints or field values do not fit its CmdbRelation.
# An endpoint the caller may not read is refused with the same message as one that does not exist, so the answer
# says nothing about objects the caller cannot see
OBJECT_RELATION_ENDPOINT_UNKNOWN_MESSAGE: str = "The {role} Object with ID:{public_id} does not exist!"
OBJECT_RELATION_TYPE_NOT_ALLOWED_MESSAGE: str = (
    "The Relation with ID:{relation_id} does not allow an Object of the Type with ID:{type_id} as its {role}!"
)
OBJECT_RELATION_FIELD_UNKNOWN_MESSAGE: str = (
    "The Relation with ID:{relation_id} declares no field(s) named: {names}!"
)
OBJECT_RELATION_FIELD_DUPLICATE_MESSAGE: str = "A field value is given more than once for: {names}!"
# Joins the messages of the link values (or link defaults) a relation write is refused for
RELATION_FIELD_VALUE_ERROR_SEPARATOR: str = ' | '

# The 400 of an update that names another CmdbRelation than the instance belongs to. An instance's field values are
# judged by its relation's declared fields, and its tab is its relation's, so it is never moved to another one
OBJECT_RELATION_RELATION_CHANGED_MESSAGE: str = (
    "The ObjectRelation with ID:{public_id} belongs to the Relation with ID:{stored_relation_id} and cannot be moved "
    "to the Relation with ID:{sent_relation_id}!"
)

# The 400 of a CmdbObjectRelation write when reading its endpoints failed
OBJECT_RELATION_ENDPOINT_LOOKUP_FAILED_MESSAGE: str = "Failed to read the Objects of the ObjectRelation!"

# The 400 of a CmdbObjectRelation write whose (relation, parent, child) another instance already holds - the same text
# whether the pre-check or the unique index `relation_pair` refused it
OBJECT_RELATION_PAIR_TAKEN_MESSAGE: str = (
    "The Relation {relation_id} already links the Object {parent_id} to the Object {child_id}!"
)


class RelationRight(BaseStrEnum):
    """
    ACL right identifiers guarding the CmdbRelation REST routes
    """
    ADD = 'base.framework.relation.add'
    VIEW = 'base.framework.relation.view'
    EDIT = 'base.framework.relation.edit'
    DELETE = 'base.framework.relation.delete'


class ObjectRelationRight(BaseStrEnum):
    """
    ACL right identifiers guarding the CmdbObjectRelation REST routes
    """
    ADD = 'base.framework.objectRelation.add'
    VIEW = 'base.framework.objectRelation.view'
    EDIT = 'base.framework.objectRelation.edit'
    DELETE = 'base.framework.objectRelation.delete'


class ObjectRelationLogRight(BaseStrEnum):
    """
    ACL right identifiers guarding the CmdbObjectRelationLog REST routes

    Two, not four: the logs are written internally by `ObjectRelationLogsManager` whenever an
    ObjectRelation changes, so there is no route to add or edit one
    """
    VIEW = 'base.framework.objectRelationLog.view'
    DELETE = 'base.framework.objectRelationLog.delete'


class ObjectRelationTabParam(BaseStrEnum):
    """Query parameters of the relation-tab instances route"""
    RELATION_ID = 'relation_id'
    ROLE = 'role'
    LIMIT = 'limit'
    PAGE = 'page'
    SORT = 'sort'
    ORDER = 'order'


class RelationUpdateResponseKey(BaseStrEnum):
    """
    Keys the CmdbRelation update answers next to the stored relation

    DELETED_OBJECT_RELATIONS: how many CmdbObjectRelations the update deleted because their parent or child
    CmdbType is no longer allowed - each of them has a DELETE history entry
    """
    DELETED_OBJECT_RELATIONS = 'deleted_object_relations'


class TabInstancesKey(BaseStrEnum):
    """Keys of the relation-tab instances response body and of a single row"""
    TOTAL = 'total'
    COUNT = 'count'
    RESULTS = 'results'
    COUNTERPART = 'counterpart'


# Upper bound of one bulk delete's selection. Each id is its own atomic read-and-delete and its own history
# entry, so the selection is bounded like the port bulk routes are; the frontend sends the rows a user ticked
MAX_BULK_DELETE_OBJECT_RELATIONS: int = 5000

# Refusals of the ObjectRelation bulk delete: a body that is no object, a selection that is missing, too large or
# matches nothing (HTTP 400), and a delete that failed part-way, saying how many were deleted before it did
OBJECT_RELATION_BULK_BODY_NOT_AN_OBJECT_MESSAGE: str = (
    "The body of a bulk delete must be a JSON object carrying '{key}'!"
)
OBJECT_RELATION_BULK_NO_IDS_MESSAGE: str = "No public_ids provided of ObjectRelations which should be deleted!"
OBJECT_RELATION_BULK_TOO_MANY_MESSAGE: str = (
    "At most {limit} ObjectRelations can be deleted at once, {count} were requested!"
)
OBJECT_RELATION_BULK_NONE_EXIST_MESSAGE: str = "No ObjectRelations exist with these IDs!"
# The 400 of a bulk delete when reading whether the selection holds a relation the caller may not read failed
OBJECT_RELATION_BULK_SELECTION_LOOKUP_FAILED_MESSAGE: str = "Failed to read the selected ObjectRelations!"
OBJECT_RELATION_BULK_DELETE_FAILED_MESSAGE: str = (
    "Failed to delete the ObjectRelations! {deleted} of them were deleted before the failure."
)


class BulkDeleteKey(BaseStrEnum):
    """Keys of a bulk-delete request body"""
    TARGET_IDS = 'target_ids'

# Refusals of a relation's technical name: another relation holds it, or it holds a character the rule refuses
RELATION_NAME_TAKEN_MESSAGE: str = "A Relation named '{name}' already exists!"
RELATION_NAME_SHAPE_MESSAGE: str = (
    "The Relation name '{name}' may only hold letters, digits, '_' and '-'!"
)

# Refusal (HTTP 400) of a CmdbRelation update that stops declaring some field names and declares others in the same
# payload while the relation has instances - the shape a rename takes on the wire. A field's name is its identifier:
# every CmdbObjectRelation stores its values under it, so the update would drop the removed fields' values and add the
# new ones empty. Filled with the sorted removed and added names
RELATION_FIELD_IDENTIFIER_IMMUTABLE_MESSAGE: str = (
    "A relation field's name is its identifier and can not be changed while ObjectRelations of this Relation exist - "
    "every ObjectRelation stores its values under that name and would lose them. "
    "Removed: {removed}. Added: {added}. "
    "If this is not a rename, remove and add the fields in separate updates."
)
# The 500 of that check when the relation's instances could not be counted - before anything is written
RELATION_INSTANCE_LOOKUP_FAILED_MESSAGE: str = "Failed to check whether ObjectRelations of the Relation exist!"
