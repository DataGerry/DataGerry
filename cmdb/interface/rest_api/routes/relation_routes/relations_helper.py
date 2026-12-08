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
Helper functions for the CmdbRelation and CmdbObjectRelation routes

Helpers extracted from the route handlers so the orchestration in ``relations_routes`` /
``object_relation_routes`` stays readable and the comparison / validation logic stays
unit-testable. The validation helpers abort with the documented HTTP status on invalid input.

A CmdbObjectRelation write trusts nothing about its endpoints: ``resolve_object_relation_endpoints`` reads both
objects (existence, the caller's view of them, the relation's allowed type per side) and answers the type ids the
route stores, and ``guard_object_relation_field_values`` holds the values to the relation's declared fields.

A CmdbRelation update is split into ``apply_relation_update`` (everything that must happen for the
relation itself) and ``cascade_relation_update`` (everything that must then happen to its dependent
CmdbObjectRelations), so the route can report a failed cascade differently from a failed update: the
first leaves nothing written, the second leaves the relation already updated.

A CmdbObjectRelation is read under one rule: **it is as readable as the less readable of its two objects**,
judged by the type ids stamped on it. ``resolve_unreadable_type_ids_or_abort`` answers the types the caller may not
read, the manager narrows the lists and the relation tabs with them, and ``is_object_relation_readable`` judges a
single relation. The relation tabs of an object are moreover as readable as the object itself
(``read_tab_object_or_abort``). A CmdbObjectRelationLog carries its relation's two type ids under the same keys; the
history is judged in ``relation_log_access`` - by the engine's denial, since a log may name a Type that is gone.

A bulk delete is judged by ``read_bulk_delete_selection`` (an object body, a non-empty list of ids, at most
``MAX_BULK_DELETE_OBJECT_RELATIONS`` of them) and run by ``delete_object_relations``, one atomic read-and-delete per
id, so the documents it collects - and the history the route writes from them - are exactly the ones THIS request
removed.

The log helpers are deliberately best-effort: a CmdbObjectRelation write must not fail because its
history entry could not be stored, so they swallow (and log) the logs manager's errors. Every one of
them is called AFTER the write it describes, so a failed write never leaves a log claiming a change
that did not happen.
"""
from http import HTTPStatus
from functools import cached_property
from logging import Logger, getLogger
from typing import Any

from flask import abort

from cmdb.manager import (
    ObjectRelationsManager,
    ObjectRelationLogsManager,
    RelationsManager,
    ObjectsManager,
    TypesManager,
)
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.manager.object_relations_manager import (
    build_readable_endpoints_condition,
    build_unreadable_endpoints_condition,
)

from cmdb.models.user_model import CmdbUser
from cmdb.models.log_model import LogInteraction
from cmdb.models.object_relation_model import ObjectRelationKey
from cmdb.models.object_relation_model.object_relation_constants import ObjectRelationFieldValueKey, ObjectRelationRole
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.relation_model import CmdbRelation, RelationKey, RelationDiffKey
from cmdb.framework.rendering.cmdb_multi_render import CmdbMultiRender
from cmdb.framework.access_engine import RecordReadScope
from cmdb.framework.object_field_value_rules import (
    FieldValueRule,
    PatternBudget,
    build_field_value_rules,
    find_value_errors,
)
from cmdb.models.access_model import AccessControlPermission
from cmdb.utils import Builder, find_cause
from cmdb.interface.rest_api.routes.routes_helper import (
    abort_if_taken,
    describe_identifier_swap,
    normalize_public_id_list,
    pin_public_id,
)
from cmdb.interface.rest_api.routes.relation_routes.relation_constants import (
    MAX_BULK_DELETE_OBJECT_RELATIONS,
    BulkDeleteKey,
    OBJECT_RELATION_BULK_BODY_NOT_AN_OBJECT_MESSAGE,
    OBJECT_RELATION_BULK_NO_IDS_MESSAGE,
    OBJECT_RELATION_BULK_TOO_MANY_MESSAGE,
    OBJECT_RELATION_ENDPOINT_UNKNOWN_MESSAGE,
    OBJECT_RELATION_FIELD_DUPLICATE_MESSAGE,
    OBJECT_RELATION_FIELD_UNKNOWN_MESSAGE,
    OBJECT_RELATION_PAIR_TAKEN_MESSAGE,
    OBJECT_RELATION_TYPE_NOT_ALLOWED_MESSAGE,
    OBJECT_RELATION_ACL_LOOKUP_FAILED_MESSAGE,
    OBJECT_RELATION_ACCESS_DENIED_MESSAGE,
    OBJECT_RELATION_NOT_FOUND_MESSAGE,
    OBJECT_RELATION_RELATION_CHANGED_MESSAGE,
    OBJECT_RELATION_TABS_ACCESS_DENIED_MESSAGE,
    OBJECT_RELATION_TABS_OBJECT_NOT_FOUND_MESSAGE,
    OBJECT_RELATION_TABS_OBJECT_LOOKUP_FAILED_MESSAGE,
    RELATION_FIELD_VALUE_ERROR_SEPARATOR,
    RELATION_FIELD_IDENTIFIER_IMMUTABLE_MESSAGE,
    RELATION_INSTANCE_LOOKUP_FAILED_MESSAGE,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_access_helper import read_object_or_abort
from cmdb.interface.rest_api.routes.relation_routes.relation_structure_helper import duplicated_names
from cmdb.interface.iteration_error_answer import abort_on_manager_error

from cmdb.errors.database import DocumentDuplicateKeyError

from cmdb.errors.manager import BaseManagerGetError, BaseManagerInitError
from cmdb.errors.manager.objects_manager import ObjectsManagerGetError
from cmdb.errors.manager.object_relation_logs_manager import (
    ObjectRelationLogsManagerBuildError,
    ObjectRelationLogsManagerInsertError,
)
from cmdb.framework.ipam.reference_disclosure import HiddenObjects, hidden_types_from
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# Only what the endpoint check needs of an object: that it exists, and its type
ENDPOINT_PROJECTION: dict[str, int] = {CmdbObjectKey.PUBLIC_ID.value: 1, CmdbObjectKey.TYPE_ID.value: 1, '_id': 0}

# Only what the bulk-delete check needs of a hidden relation: its id, to name it
OBJECT_RELATION_ID_PROJECTION: dict[str, int] = {ObjectRelationKey.PUBLIC_ID.value: 1, '_id': 0}
# The id and the two endpoints (ids and stamped types) of a relation - what judging its endpoints reads
ENDPOINTS_PROJECTION: dict[str, int] = {'_id': 0, **{key.value: 1 for key in (
    ObjectRelationKey.PUBLIC_ID, ObjectRelationKey.RELATION_PARENT_ID, ObjectRelationKey.RELATION_PARENT_TYPE_ID,
    ObjectRelationKey.RELATION_CHILD_ID, ObjectRelationKey.RELATION_CHILD_TYPE_ID)}}

# Keys of a counterpart summary returned for a relation-tab row
COUNTERPART_OBJECT_ID_KEY: str = 'object_id'
COUNTERPART_TYPE_LABEL_KEY: str = 'type_label'
COUNTERPART_ICON_KEY: str = 'icon'
COUNTERPART_SUMMARY_LINE_KEY: str = 'summary_line'


# The (object id, stamped type) keys of the two ends of a relation
ENDPOINT_KEY_PAIRS: tuple[tuple[ObjectRelationKey, ObjectRelationKey], ...] = (
    (ObjectRelationKey.RELATION_PARENT_ID, ObjectRelationKey.RELATION_PARENT_TYPE_ID),
    (ObjectRelationKey.RELATION_CHILD_ID, ObjectRelationKey.RELATION_CHILD_TYPE_ID),
)


class RelationReadScope:
    """
    What one caller may read of the object relations: a relation is as readable as the less readable of its two
    objects. The Types the caller reaches no object of are left out by the type ids stamped on the relation (no
    object read); the objects of the Types it holds only through conditional assignments are judged themselves - the
    endpoints of a batch of relations read once

    Attributes:
        denied_type_ids (list[int]): The Types the caller reaches no object of
        judges_objects (bool): Whether a conditional assignment grants the caller VIEW - only then is an endpoint
            judged by its object
    """

    def __init__(self, denied_type_ids: list[int], user: CmdbUser | None = None,
                 record_scope: RecordReadScope | None = None) -> None:
        """
        Args:
            denied_type_ids (list[int]): The Types the caller reaches no object of
            user (CmdbUser | None): The caller when a conditional assignment grants it VIEW - its endpoints are then
                judged by their objects; None judges by the stamped Types alone, without a read
            record_scope (RecordReadScope | None): The caller's read scope when already worked out; None builds one
                for ``user``
        """
        self.user: CmdbUser | None = user
        self.denied_type_ids: list[int] = denied_type_ids
        self.judges_objects: bool = user is not None
        self._record: RecordReadScope | None = (record_scope or RecordReadScope(user)) if user is not None else None
        self._listed: HiddenObjects = hidden_types_from(denied_type_ids)

    @cached_property
    def object_filter(self) -> dict[str, Any]:
        """
        The filter of the objects the caller may read - for the endpoint read of a write and for a join judging the
        endpoints of a whole listing. Without a conditional assignment it is the Type filter alone (the same objects,
        no engine read)

        Raises:
            BaseManagerGetError: When the grants or a condition's references could not be read

        Returns:
            dict[str, Any]: The CmdbObject filter; empty when nothing is denied
        """
        if self._record is not None:
            return self._record.object_filter()

        return {CmdbObjectKey.TYPE_ID.value: {'$nin': self.denied_type_ids}} if self.denied_type_ids else {}

    def hidden_endpoint_ids(self, object_relations: list[dict[str, Any]]) -> frozenset[int]:
        """
        The endpoints of the given relations the caller may not read - one batch for all of them

        Args:
            object_relations (list[dict[str, Any]]): Stored CmdbObjectRelations (endpoint ids and stamped types)

        Raises:
            BaseManagerGetError: When the grants, a condition's references or the objects could not be read

        Returns:
            frozenset[int]: The hidden endpoints' public_ids
        """
        endpoints: dict[Any, Any] = {relation.get(id_key.value): relation.get(type_key.value)
                                     for relation in object_relations for id_key, type_key in ENDPOINT_KEY_PAIRS}

        return self._record.hidden_ids(endpoints) if self._record is not None else self._listed.hidden_ids(endpoints)

    def readable(self, object_relation: dict[str, Any]) -> bool:
        """
        Whether the caller may read the objects at both ends of one relation

        Args:
            object_relation (dict[str, Any]): The stored CmdbObjectRelation

        Raises:
            BaseManagerGetError: When a read fails

        Returns:
            bool: True when neither endpoint is hidden
        """
        judge: RecordReadScope | HiddenObjects = self._record if self._record is not None else self._listed

        return not any(judge.hides(object_relation.get(id_key.value), object_relation.get(type_key.value))
                       for id_key, type_key in ENDPOINT_KEY_PAIRS)


def hidden_counterpart_ids(object_relations_manager: ObjectRelationsManager, object_id: int,
                           scope: RelationReadScope) -> frozenset[int]:
    """
    The objects across the relations of one CmdbObject the caller may not read - judged only when a conditional
    assignment grants VIEW, the relations' endpoints read once

    Args:
        object_relations_manager (ObjectRelationsManager): Manager reading the CmdbObjectRelations
        object_id (int): public_id of the CmdbObject whose relations are shown
        scope (RelationReadScope): The caller's scope

    Raises:
        ObjectRelationsManagerIterationError: When the relations could not be read
        BaseManagerGetError: When the grants or the objects could not be read

    Returns:
        frozenset[int]: The hidden counterparts' public_ids; empty when objects are not judged
    """
    if not scope.judges_objects:
        return frozenset()

    return scope.hidden_endpoint_ids(object_relations_manager.get_counterpart_endpoints(object_id))


def resolve_unreadable_type_ids_or_abort(request_user: CmdbUser) -> RelationReadScope:
    """
    Works out what the caller may read of the object relations, the input of every object-relation read rule

    Args:
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 500 when the grants or the types could not be read

    Returns:
        RelationReadScope: The caller's scope
    """
    try:
        record: RecordReadScope = RecordReadScope(request_user)

        return RelationReadScope(record.unreachable_type_ids, request_user if record.judges_objects else None,
                                 record)
    except (BaseManagerGetError, BaseManagerInitError) as err:
        LOGGER.error("[resolve_unreadable_type_ids_or_abort] %s", err, exc_info=True)
        abort_on_manager_error(err, OBJECT_RELATION_ACL_LOOKUP_FAILED_MESSAGE)


def is_object_relation_readable(object_relation: dict[str, Any], scope: RelationReadScope) -> bool:
    """
    Judges one CmdbObjectRelation by its two objects - by their stamped types, and themselves for a conditionally held
    Type

    Args:
        object_relation (dict[str, Any]): The stored CmdbObjectRelation
        scope (RelationReadScope): The caller's scope

    Returns:
        bool: True when the caller may read the objects at both ends
    """
    return scope.readable(object_relation)


def read_object_relation_or_abort(
        object_relations_manager: ObjectRelationsManager,
        public_id: int,
        scope: RelationReadScope) -> dict[str, Any]:
    """
    Reads a stored CmdbObjectRelation the caller addresses by id, refusing one it may not read

    The one entry of every route that addresses a stored relation - the read, the update and the delete - so a
    caller can change and remove exactly the relations it can see

    Args:
        object_relations_manager (ObjectRelationsManager): Manager reading the CmdbObjectRelation
        public_id (int): public_id of the CmdbObjectRelation
        scope (RelationReadScope): The caller's scope

    Raises:
        werkzeug.exceptions.NotFound: Aborts with 404 when no such CmdbObjectRelation exists
        werkzeug.exceptions.Forbidden: Aborts with 403 when the caller may not read one of its two objects
        ObjectRelationsManagerGetError: When the read fails

    Returns:
        dict[str, Any]: The stored CmdbObjectRelation
    """
    object_relation: dict[str, Any] | None = object_relations_manager.get_object_relation(public_id)

    if not object_relation:
        abort(HTTPStatus.NOT_FOUND, OBJECT_RELATION_NOT_FOUND_MESSAGE.format(public_id=public_id))

    if not is_object_relation_readable(object_relation, scope):
        abort(HTTPStatus.FORBIDDEN, OBJECT_RELATION_ACCESS_DENIED_MESSAGE.format(public_id=public_id))

    return object_relation


def abort_if_object_relation_moved(stored: dict[str, Any], data: dict[str, Any]) -> None:
    """
    Refuses an update that names another CmdbRelation than the stored instance belongs to

    Args:
        stored (dict[str, Any]): The stored CmdbObjectRelation
        data (dict[str, Any]): The validated update payload

    Raises:
        werkzeug.exceptions.BadRequest: Aborts with 400 when the payload's relation_id differs from the stored one
    """
    stored_relation_id: Any = stored.get(ObjectRelationKey.RELATION_ID.value)
    sent_relation_id: Any = data.get(ObjectRelationKey.RELATION_ID.value)

    if sent_relation_id != stored_relation_id:
        abort(HTTPStatus.BAD_REQUEST, OBJECT_RELATION_RELATION_CHANGED_MESSAGE.format(
            public_id=stored.get(ObjectRelationKey.PUBLIC_ID.value),
            stored_relation_id=stored_relation_id,
            sent_relation_id=sent_relation_id,
        ))


def build_readable_object_relation_criteria(public_id: int, scope: RelationReadScope,
                                            readable_endpoints: tuple[Any, Any] | None = None) -> dict[str, Any]:
    """
    Builds the filter matching one CmdbObjectRelation only while the caller may read both its objects

    A delete runs with it, so a relation re-pointed to a hidden object between the route's check and the delete is
    not removed: by Type (the Types reached on no object), and - for the endpoints the route judged readable - by the
    endpoints themselves (re-pointed elsewhere, it no longer matches). A CmdbObjectRelationLog stores the same keys,
    so the log delete runs with it too

    Args:
        public_id (int): public_id of the CmdbObjectRelation
        scope (RelationReadScope): The caller's scope
        readable_endpoints (tuple[Any, Any] | None): The (parent, child) ids the route judged readable, when objects
            are judged; None pins none

    Returns:
        dict[str, Any]: The filter
    """
    criteria: dict[str, Any] = {ObjectRelationKey.PUBLIC_ID.value: public_id,
                                **build_readable_endpoints_condition(scope.denied_type_ids)}

    if scope.judges_objects and readable_endpoints is not None:
        criteria[ObjectRelationKey.RELATION_PARENT_ID.value] = readable_endpoints[0]
        criteria[ObjectRelationKey.RELATION_CHILD_ID.value] = readable_endpoints[1]

    return criteria


def abort_if_selection_holds_hidden_relation(
        object_relations_manager: ObjectRelationsManager,
        public_ids: list[int],
        scope: RelationReadScope) -> dict[int, tuple[Any, Any]]:
    """
    Refuses a bulk delete whose selection holds a CmdbObjectRelation the caller may not read

    All-or-nothing: the selection is judged before anything is deleted - by Type in one projected read that stops at
    the first hidden relation, then, when objects are judged, the selection's endpoints in one batch. Nothing is read
    when nothing can be hidden

    Args:
        object_relations_manager (ObjectRelationsManager): Manager reading the CmdbObjectRelations
        public_ids (list[int]): The selection
        scope (RelationReadScope): The caller's scope

    Raises:
        werkzeug.exceptions.Forbidden: Aborts with 403 naming the first hidden CmdbObjectRelation found
        BaseManagerGetError: When the read fails

    Returns:
        dict[int, tuple[Any, Any]]: The (parent, child) ids judged readable per selected relation, the pins of the
            deletes (``build_readable_object_relation_criteria``); empty when objects are not judged
    """
    if scope.denied_type_ids:
        hidden: list[dict[str, Any]] = object_relations_manager.find(
            criteria=Builder.and_([
                Builder.in_(ObjectRelationKey.PUBLIC_ID.value, public_ids),
                build_unreadable_endpoints_condition(scope.denied_type_ids),
            ]),
            projection=OBJECT_RELATION_ID_PROJECTION,
            limit=1,
        )

        if hidden:
            abort(HTTPStatus.FORBIDDEN, OBJECT_RELATION_ACCESS_DENIED_MESSAGE.format(
                public_id=hidden[0][ObjectRelationKey.PUBLIC_ID.value],
            ))

    if not scope.judges_objects:
        return {}

    selection: list[dict[str, Any]] = object_relations_manager.find(
        criteria=Builder.in_(ObjectRelationKey.PUBLIC_ID.value, public_ids), projection=ENDPOINTS_PROJECTION,
        sort=[(ObjectRelationKey.PUBLIC_ID.value, 1)])
    hidden_ids: frozenset[int] = scope.hidden_endpoint_ids(selection)

    for relation in selection:
        if (relation.get(ObjectRelationKey.RELATION_PARENT_ID.value) in hidden_ids
                or relation.get(ObjectRelationKey.RELATION_CHILD_ID.value) in hidden_ids):
            abort(HTTPStatus.FORBIDDEN, OBJECT_RELATION_ACCESS_DENIED_MESSAGE.format(
                public_id=relation[ObjectRelationKey.PUBLIC_ID.value],
            ))

    return {relation[ObjectRelationKey.PUBLIC_ID.value]: (relation.get(ObjectRelationKey.RELATION_PARENT_ID.value),
                                                          relation.get(ObjectRelationKey.RELATION_CHILD_ID.value))
            for relation in selection}


def read_tab_object_or_abort(object_id: int, request_user: CmdbUser, objects_manager: ObjectsManager) -> None:
    """
    Refuses the relation tabs of an object the caller may not read, or that does not exist

    Answers like ``GET /objects/<id>``. A missing object is refused too: deleting an object deletes its
    relations, so it has no tabs to answer

    Args:
        object_id (int): public_id of the object whose relation tabs are requested
        request_user (CmdbUser): The caller
        objects_manager (ObjectsManager): Manager used to read the object through the caller's access rules

    Raises:
        HTTPException: 403 when the caller may not read the object, 404 when it does not exist, 400 when reading
            it failed
    """
    try:
        read_object_or_abort(
            object_id,
            request_user,
            objects_manager,
            OBJECT_RELATION_TABS_ACCESS_DENIED_MESSAGE.format(object_id=object_id),
            OBJECT_RELATION_TABS_OBJECT_NOT_FOUND_MESSAGE.format(object_id=object_id),
        )
    except ObjectsManagerGetError as err:
        LOGGER.error("[read_tab_object_or_abort] %s", err, exc_info=True)
        abort_on_manager_error(err, OBJECT_RELATION_TABS_OBJECT_LOOKUP_FAILED_MESSAGE.format(object_id=object_id))


def resolve_counterpart_summaries(
    counterpart_ids: list[int],
    request_user: CmdbUser,
    objects_manager: ObjectsManager,
) -> dict[int, dict[str, Any]]:
    """
    Renders the given counterpart objects into minimal relation-tab row summaries, scoped by the caller's access rules

    Only objects the requesting user may read are returned; ids that are missing, inactive or
    hidden from the caller are absent from the result, so the caller renders their row with a null counterpart

    Args:
        counterpart_ids (list[int]): public_ids of the counterpart objects to resolve
        request_user (CmdbUser): The user requesting the data (whose access rules scope the rendering)
        objects_manager (ObjectsManager): Manager used to fetch the counterpart objects

    Returns:
        dict[int, dict[str, Any]]: object_id -> {object_id, type_label, icon, summary_line}
    """
    unique_ids = list({cid for cid in counterpart_ids if cid is not None})

    if not unique_ids:
        return {}

    builder_params = BuilderParameters(criteria={'public_id': {'$in': unique_ids}})
    objects = objects_manager.iterate(builder_params, request_user, AccessControlPermission.READ).results

    summaries: dict[int, dict[str, Any]] = {}

    for render_result in CmdbMultiRender(objects, request_user).result():
        object_id = render_result.object_information.get('object_id')
        summaries[object_id] = {
            COUNTERPART_OBJECT_ID_KEY: object_id,
            COUNTERPART_TYPE_LABEL_KEY: render_result.type_information.get('type_label'),
            COUNTERPART_ICON_KEY: render_result.type_information.get('icon'),
            COUNTERPART_SUMMARY_LINE_KEY: render_result.summary_line,
        }

    return summaries


def get_existing_relation_or_abort(relations_manager: RelationsManager, relation_id: int | None) -> dict[str, Any]:
    """
    Returns the CmdbRelation for the given id or aborts with 400 if it no longer exists

    Shared by the CmdbObjectRelation create/update routes, which both require the referenced
    CmdbRelation to still exist before persisting.

    Args:
        relations_manager (RelationsManager): Manager used to look up the CmdbRelation
        relation_id (int | None): public_id of the referenced CmdbRelation

    Returns:
        dict[str, Any]: The existing CmdbRelation
    """
    target_relation: dict[str, Any] | None = relations_manager.get_relation(relation_id)

    if not target_relation:
        abort(400, f"The Relation with ID:{relation_id} does not exist anymore!")

    return target_relation


def log_object_relation_change(
    object_relation_logs_manager: ObjectRelationLogsManager,
    request_user: CmdbUser,
    action: LogInteraction,
    old_object_relation: dict[str, Any] | None,
    new_object_relation: dict[str, Any] | None,
) -> None:
    """
    Writes one CmdbObjectRelationLog, swallowing a logging failure

    The history of a CmdbObjectRelation must never decide whether its write succeeds, so a build /
    insert failure is logged and dropped instead of propagating to the route

    Args:
        object_relation_logs_manager (ObjectRelationLogsManager): Manager writing the log
        request_user (CmdbUser): The user whose change is recorded
        action (LogInteraction): The interaction to record (CREATE / EDIT / DELETE)
        old_object_relation (dict[str, Any] | None): State before the change (None for a CREATE)
        new_object_relation (dict[str, Any] | None): State after the change (None for a DELETE)
    """
    try:
        object_relation_logs_manager.build_object_relation_log(
            action,
            request_user,
            old_object_relation,
            new_object_relation,
        )
    except (ObjectRelationLogsManagerBuildError, ObjectRelationLogsManagerInsertError) as error:
        LOGGER.error("[log_object_relation_change] Failed to create an ObjectRelationLog: %s", error, exc_info=True)


def log_object_relation_update(
    object_relation_logs_manager: ObjectRelationLogsManager,
    request_user: CmdbUser,
    old_object_relation: dict[str, Any],
    new_object_relation: dict[str, Any],
) -> None:
    """
    Writes the history of an applied CmdbObjectRelation update

    An update that only changed field values is one EDIT entry. An update that moved the relation to
    another parent / child object is recorded as the DELETE of the old relation plus the CREATE of the
    new one, because the two endpoints define which relation this is - keeping it as a single EDIT
    would hide the move from both objects' histories

    Args:
        object_relation_logs_manager (ObjectRelationLogsManager): Manager writing the logs
        request_user (CmdbUser): The user who performed the update
        old_object_relation (dict[str, Any]): The CmdbObjectRelation before the update
        new_object_relation (dict[str, Any]): The CmdbObjectRelation as it was stored
    """
    endpoints_changed = object_relation_logs_manager.check_related_object_changed(
        old_object_relation,
        new_object_relation,
    )

    if not endpoints_changed:
        log_object_relation_change(
            object_relation_logs_manager, request_user, LogInteraction.EDIT,
            old_object_relation, new_object_relation,
        )

        return

    log_object_relation_change(
        object_relation_logs_manager, request_user, LogInteraction.DELETE, old_object_relation, None,
    )
    log_object_relation_change(
        object_relation_logs_manager, request_user, LogInteraction.CREATE, None, new_object_relation,
    )


def read_bulk_delete_selection(body: Any) -> list[int]:
    """
    Reads the selection of an ObjectRelation bulk delete from its request body

    The ids are normalised (numbers or digit strings) and de-duplicated in the order given, so an id named
    twice is deleted - and logged - once

    Args:
        body (Any): The parsed JSON body, expected to be an object carrying 'target_ids'

    Raises:
        HTTPException: 400 when the body is no object, the selection is missing, empty, not a list of
            positive ids, or names more than MAX_BULK_DELETE_OBJECT_RELATIONS distinct ids

    Returns:
        list[int]: The distinct public_ids to delete, in the order they were given
    """
    if not isinstance(body, dict):
        abort(400, OBJECT_RELATION_BULK_BODY_NOT_AN_OBJECT_MESSAGE.format(key=BulkDeleteKey.TARGET_IDS.value))

    target_ids: Any = body.get(BulkDeleteKey.TARGET_IDS.value)

    if not target_ids:
        abort(400, OBJECT_RELATION_BULK_NO_IDS_MESSAGE)

    selection: list[int] = list(dict.fromkeys(normalize_public_id_list(target_ids)))

    if len(selection) > MAX_BULK_DELETE_OBJECT_RELATIONS:
        abort(400, OBJECT_RELATION_BULK_TOO_MANY_MESSAGE.format(
            limit=MAX_BULK_DELETE_OBJECT_RELATIONS, count=len(selection),
        ))

    return selection


def delete_object_relations(
    object_relations_manager: ObjectRelationsManager,
    public_ids: list[int],
    deleted: list[dict[str, Any]],
    scope: RelationReadScope,
    readable_endpoints: dict[int, tuple[Any, Any]],
) -> None:
    """
    Deletes the CmdbObjectRelations one atomic read-and-delete at a time, collecting what was deleted

    Each document is appended to `deleted` the moment it is gone, so a failure part-way leaves `deleted` holding
    exactly what was removed before it - the caller still logs those. An id another writer deleted first (or
    that never existed) is simply not collected. Each delete only matches while the caller may read both objects
    (``build_readable_object_relation_criteria``): the route judged the selection first
    (``abort_if_selection_holds_hidden_relation``), and a relation re-pointed to a hidden object since is left alone

    Args:
        object_relations_manager (ObjectRelationsManager): Manager deleting the CmdbObjectRelations
        public_ids (list[int]): The public_ids to delete
        deleted (list[dict[str, Any]]): Receives every deleted document, in deletion order
        scope (RelationReadScope): The caller's scope
        readable_endpoints (dict[int, tuple[Any, Any]]): The endpoints judged readable per relation
            (``abort_if_selection_holds_hidden_relation``)

    Raises:
        BaseManagerDeleteError: When a delete fails; the documents deleted before it are already in `deleted`
    """
    for public_id in public_ids:
        document: dict[str, Any] | None = object_relations_manager.find_one_and_delete(
            build_readable_object_relation_criteria(public_id, scope, readable_endpoints.get(public_id))
        )

        if document is not None:
            deleted.append(document)


def log_object_relation_deletions(
    object_relation_logs_manager: ObjectRelationLogsManager,
    request_user: CmdbUser,
    deleted_object_relations: list[dict[str, Any]],
) -> None:
    """
    Writes one DELETE CmdbObjectRelationLog per deleted CmdbObjectRelation, in a single batch insert

    The public_ids are reserved in one call and stamped onto the documents, so a bulk delete of N
    relations costs one counter read and one insert instead of 2N round trips. A logging failure is
    swallowed for the same reason as in `log_object_relation_change`

    Args:
        object_relation_logs_manager (ObjectRelationLogsManager): Manager writing the logs
        request_user (CmdbUser): The user who performed the deletion
        deleted_object_relations (list[dict[str, Any]]): The CmdbObjectRelations that were deleted
    """
    if not deleted_object_relations:
        return

    try:
        logs_to_create: list[dict[str, Any]] = [
            object_relation_logs_manager.format_object_relation_log_data(
                LogInteraction.DELETE,
                request_user,
                object_relation,
                None,
            )
            for object_relation in deleted_object_relations
        ]

        reserved_log_ids: list[int] = object_relation_logs_manager.reserve_public_ids(len(logs_to_create))

        for log_doc, new_id in zip(logs_to_create, reserved_log_ids):
            log_doc[ObjectRelationKey.PUBLIC_ID.value] = new_id

        object_relation_logs_manager.insert_many(logs_to_create, skip_public=True)
    except Exception as error:
        LOGGER.error("[log_object_relation_deletions] Failed to create the deletion Logs: %s", error, exc_info=True)


def validate_object_relation_endpoints(parent_id: int | None, child_id: int | None) -> None:
    """
    Validates that a CmdbObjectRelation references a distinct parent and child CmdbObject

    Aborts with 400 if either endpoint is missing or if both endpoints are the same CmdbObject.

    Args:
        parent_id (int | None): public_id of the parent CmdbObject
        child_id (int | None): public_id of the child CmdbObject
    """
    if not parent_id or not child_id:
        abort(400, "Both 'relation_parent_id' and 'relation_child_id' must be provided!")

    if parent_id == child_id:
        abort(400, "Parent and child cannot be the same Object in an ObjectRelation!")


def resolve_object_relation_endpoints(
        relation: dict[str, Any],
        parent_id: int | None,
        child_id: int | None,
        objects_manager: ObjectsManager,
        scope: RelationReadScope) -> tuple[int, int]:
    """
    Reads both endpoints of a CmdbObjectRelation write and answers their types, refusing what the relation forbids

    The endpoints are the ONLY source of the stored ``relation_parent_type_id`` / ``relation_child_type_id`` -
    the definition-update cascade deletes instances by those ids, so a client-supplied one could make it delete a
    valid instance or keep an invalid one. Refused with 400, in this order:

    * a missing endpoint, or the same object on both sides (``validate_object_relation_endpoints``)
    * an endpoint that does not exist, or that the caller may not READ - one answer for both, so it says nothing
      about objects the caller cannot see
    * an endpoint whose type the relation does not allow on that side: the parent's in ``parent_type_ids``, the
      child's in ``child_type_ids`` - the same per-side lists the cascade judges by

    One projected read of both objects, through the caller's object filter. The caller's scope is worked out by the
    route (``resolve_unreadable_type_ids_or_abort``), so an update that also judges the stored relation reads it once

    Args:
        relation (dict[str, Any]): The referenced CmdbRelation, as stored
        parent_id (int | None): public_id of the parent CmdbObject, as sent
        child_id (int | None): public_id of the child CmdbObject, as sent
        objects_manager (ObjectsManager): Manager of the CmdbObjects
        scope (RelationReadScope): The caller's scope

    Raises:
        werkzeug.exceptions.BadRequest: Aborts with 400 on any of the refusals above
        BaseManagerGetError: When reading the objects fails

    Returns:
        tuple[int, int]: The parent's and the child's type public_id, to be stored
    """
    validate_object_relation_endpoints(parent_id, child_id)

    endpoints: dict[str, Any] = {CmdbObjectKey.PUBLIC_ID.value: {'$in': [parent_id, child_id]}}
    readable: dict[str, Any] = scope.object_filter
    type_by_object: dict[int, int] = {
        document[CmdbObjectKey.PUBLIC_ID.value]: document[CmdbObjectKey.TYPE_ID.value]
        for document in objects_manager.find(
            criteria={'$and': [endpoints, readable]} if readable else endpoints,
            projection=ENDPOINT_PROJECTION,
        )
    }

    sides: tuple[tuple[ObjectRelationRole, int, RelationKey], ...] = (
        (ObjectRelationRole.PARENT, parent_id, RelationKey.PARENT_TYPE_IDS),
        (ObjectRelationRole.CHILD, child_id, RelationKey.CHILD_TYPE_IDS),
    )

    for role, object_id, allowed_key in sides:
        type_id: int | None = type_by_object.get(object_id)

        if type_id is None:
            abort(HTTPStatus.BAD_REQUEST, OBJECT_RELATION_ENDPOINT_UNKNOWN_MESSAGE.format(
                role=role.value, public_id=object_id,
            ))

        if type_id not in (relation.get(allowed_key.value) or []):
            abort(HTTPStatus.BAD_REQUEST, OBJECT_RELATION_TYPE_NOT_ALLOWED_MESSAGE.format(
                relation_id=relation.get(RelationKey.PUBLIC_ID.value), type_id=type_id, role=role.value,
            ))

    return type_by_object[parent_id], type_by_object[child_id]


def object_relation_field_values_blocker(relation: dict[str, Any], field_values: list[Any] | None,
                                          stored_field_values: list[Any] | None = None) -> str | None:
    """
    Reports why a CmdbObjectRelation's field values do not fit its CmdbRelation, if they do not

    Every value has to name a field the relation DECLARES (its flat ``fields`` list), and each name may appear
    once. A value under any other name would be shown in the relation tab and never reached by the relation's
    field cascade, which only knows the declared names. Every value then meets its field's value rules
    (``object_relation_value_blocker``). The entry SHAPE (a dict with a non-blank ``name``) is the schema's job

    Args:
        relation (dict[str, Any]): The referenced CmdbRelation, as stored
        field_values (list[Any] | None): The ``field_values`` of the write; nothing to judge when absent
        stored_field_values (list[Any] | None): The stored instance's ``field_values`` on an update - a value it
            already holds for the same field is not judged again; None on a create

    Returns:
        str | None: The reason the values are refused, or None when they fit
    """
    names: list[str] = [
        entry.get(ObjectRelationFieldValueKey.NAME.value)
        for entry in (field_values or []) if isinstance(entry, dict)
    ]
    declared: set[str] = {
        field.get(FieldKey.NAME.value)
        for field in (relation.get(RelationKey.FIELDS.value) or []) if isinstance(field, dict)
    }

    undeclared: list[str] = [name for name in names if name not in declared]

    if undeclared:
        return OBJECT_RELATION_FIELD_UNKNOWN_MESSAGE.format(
            relation_id=relation.get(RelationKey.PUBLIC_ID.value), names=', '.join(map(str, undeclared)),
        )

    repeated: list[str] = duplicated_names(names)

    if repeated:
        return OBJECT_RELATION_FIELD_DUPLICATE_MESSAGE.format(names=', '.join(repeated))

    return object_relation_value_blocker(relation, field_values, stored_field_values)


def object_relation_value_blocker(relation: dict[str, Any], field_values: list[Any] | None,
                                  stored_field_values: list[Any] | None = None) -> str | None:
    """
    Reports the values of a CmdbObjectRelation write that their field's value rules refuse

    The rules of a CmdbObject value (``object_field_value_rules``): the length cap of a text, textarea or link, a link's
    shape and the field's pattern, all patterns of the write sharing one time budget. A value the stored instance
    already holds for the same field is not judged - an update only answers for what it changes, so an instance stored
    before the rules stays editable

    Args:
        relation (dict[str, Any]): The referenced CmdbRelation, as stored
        field_values (list[Any] | None): The ``field_values`` of the write
        stored_field_values (list[Any] | None): The stored instance's ``field_values`` on an update; None on a create

    Returns:
        str | None: Every refused value's message, joined; None when every value passes
    """
    rules: dict[str, FieldValueRule] = build_field_value_rules(
        [field for field in relation.get(RelationKey.FIELDS.value) or [] if isinstance(field, dict)])

    if not rules:
        return None

    stored: list[tuple[Any, Any]] = _value_pairs(stored_field_values)
    budget: PatternBudget = PatternBudget()
    errors: list[str] = []

    for name, value in _value_pairs(field_values):
        if name in rules and (name, value) not in stored:
            errors += find_value_errors(name, value, rules[name], budget)

    return RELATION_FIELD_VALUE_ERROR_SEPARATOR.join(errors) if errors else None


def _value_pairs(field_values: list[Any] | None) -> list[tuple[Any, Any]]:
    """
    The ``(name, value)`` pairs of an instance's field values - an entry that is no dictionary is dropped

    Args:
        field_values (list[Any] | None): The ``field_values`` list

    Returns:
        list[tuple[Any, Any]]: The pairs, in their order
    """
    return [(entry.get(ObjectRelationFieldValueKey.NAME.value), entry.get(ObjectRelationFieldValueKey.VALUE.value))
            for entry in field_values or [] if isinstance(entry, dict)]


def guard_object_relation_field_values(relation: dict[str, Any], field_values: list[Any] | None,
                                       stored_field_values: list[Any] | None = None) -> None:
    """
    Refuses a CmdbObjectRelation write whose field values do not fit its CmdbRelation

    Args:
        relation (dict[str, Any]): The referenced CmdbRelation, as stored
        field_values (list[Any] | None): The ``field_values`` of the write
        stored_field_values (list[Any] | None): The stored instance's ``field_values`` on an update; None on a create

    Raises:
        werkzeug.exceptions.BadRequest: Aborts with 400 naming the undeclared or repeated names, or every value its
            field's value rules refuse
    """
    blocker: str | None = object_relation_field_values_blocker(relation, field_values, stored_field_values)

    if blocker:
        abort(HTTPStatus.BAD_REQUEST, blocker)


def object_relation_pair(data: dict[str, Any]) -> dict[str, Any]:
    """
    The (relation, parent, child) a CmdbObjectRelation write would store - the key of the unique index `relation_pair`

    Args:
        data (dict[str, Any]): The validated write payload

    Returns:
        dict[str, Any]: The three keys and their values, usable as query criteria
    """
    return {
        ObjectRelationKey.RELATION_ID.value: data.get(ObjectRelationKey.RELATION_ID.value),
        ObjectRelationKey.RELATION_PARENT_ID.value: data.get(ObjectRelationKey.RELATION_PARENT_ID.value),
        ObjectRelationKey.RELATION_CHILD_ID.value: data.get(ObjectRelationKey.RELATION_CHILD_ID.value),
    }


def object_relation_pair_taken_message(data: dict[str, Any]) -> str:
    """
    The 400 of a write whose pair another CmdbObjectRelation already holds

    Args:
        data (dict[str, Any]): The validated write payload

    Returns:
        str: ``OBJECT_RELATION_PAIR_TAKEN_MESSAGE`` naming the relation and both objects
    """
    return OBJECT_RELATION_PAIR_TAKEN_MESSAGE.format(
        relation_id=data.get(ObjectRelationKey.RELATION_ID.value),
        parent_id=data.get(ObjectRelationKey.RELATION_PARENT_ID.value),
        child_id=data.get(ObjectRelationKey.RELATION_CHILD_ID.value),
    )


def abort_if_object_relation_pair_taken(
        object_relations_manager: ObjectRelationsManager,
        data: dict[str, Any],
        exclude_id: int | None = None) -> None:
    """
    Refuses a CmdbObjectRelation write whose (relation, parent, child) another instance already holds

    One relation links one ordered pair of objects once: the reverse pair (the child as parent) is another pair. An
    update may keep its own pair. The unique index `relation_pair` decides a race this read cannot see
    (``abort_if_object_relation_pair_duplicate``)

    Args:
        object_relations_manager (ObjectRelationsManager): Reads the instances
        data (dict[str, Any]): The validated write payload
        exclude_id (int | None): public_id of the instance being updated. Defaults to None (a create)

    Raises:
        werkzeug.exceptions.BadRequest: Aborts with 400 ``OBJECT_RELATION_PAIR_TAKEN_MESSAGE``
    """
    abort_if_taken(object_relations_manager, object_relation_pair(data), object_relation_pair_taken_message(data),
                   exclude_id=exclude_id)


def abort_if_object_relation_pair_duplicate(err: Exception, data: dict[str, Any]) -> None:
    """
    Answers a CmdbObjectRelation write the unique index `relation_pair` refused with the pre-check's 400

    A concurrent write took the pair between the pre-check and this write. Any other failure is left to the caller

    Args:
        err (Exception): The manager error the write raised
        data (dict[str, Any]): The validated write payload

    Raises:
        werkzeug.exceptions.BadRequest: Aborts with 400 ``OBJECT_RELATION_PAIR_TAKEN_MESSAGE`` when the index refused
            the write
    """
    if find_cause(err, DocumentDuplicateKeyError) is not None:
        abort(HTTPStatus.BAD_REQUEST, object_relation_pair_taken_message(data))


def get_deleted_type_ids(old_ids: list[int], new_ids: list[int]) -> list[int]:
    """
    Identifies the IDs that have been removed when comparing two lists

    Args:
        old_ids (list[int]): The previous list of IDs
        new_ids (list[int]): The updated list of IDs

    Returns:
        list[int]: The IDs present in 'old_ids' but no longer in 'new_ids'
    """
    return list(set(old_ids) - set(new_ids))


def handle_deleted_type_ids(relation_id: int,
                            old_relation: dict[str, Any],
                            new_relation: dict[str, Any],
                            object_relations_manager: ObjectRelationsManager,
                            deleted: list[dict[str, Any]]) -> None:
    """
    Deletes the ObjectRelations invalidated by removed parent/child CmdbTypes, collecting what was deleted

    Compares the allowed parent and child CmdbTypes of the old vs. new relation; for every type
    that is no longer allowed, the corresponding CmdbObjectRelations are deleted and appended to `deleted` -
    the caller writes their DELETE history from it.

    A stored relation that carries no type list at all (the lists are required on write, but older
    stored data may lack them) is read as an empty list, so the comparison reports nothing removed instead of
    failing the whole update with a KeyError.

    Args:
        relation_id (int): public_id of the CmdbRelation whose instances are reconciled
        old_relation (dict[str, Any]): The relation before the change
        new_relation (dict[str, Any]): The relation after the change
        object_relations_manager (ObjectRelationsManager): Manager for CmdbObjectRelations
        deleted (list[dict[str, Any]]): Receives every deleted CmdbObjectRelation, also when a later delete fails

    Raises:
        BaseManagerGetError: If the invalidated CmdbObjectRelations could not be read
        BaseManagerDeleteError: If deleting one fails; the ones deleted before it are already in `deleted`
    """
    deleted_parent_ids: list[int] = get_deleted_type_ids(
        old_relation.get(RelationKey.PARENT_TYPE_IDS.value) or [],
        new_relation.get(RelationKey.PARENT_TYPE_IDS.value) or [],
    )

    if deleted_parent_ids:
        object_relations_manager.delete_invalidated_object_relations(relation_id, deleted_parent_ids, True, deleted)

    deleted_child_ids: list[int] = get_deleted_type_ids(
        old_relation.get(RelationKey.CHILD_TYPE_IDS.value) or [],
        new_relation.get(RelationKey.CHILD_TYPE_IDS.value) or [],
    )

    if deleted_child_ids:
        object_relations_manager.delete_invalidated_object_relations(relation_id, deleted_child_ids, False, deleted)


def declared_field_names(relation: dict[str, Any]) -> set[str]:
    """
    The names of the fields a CmdbRelation declares in its flat ``fields`` list

    An entry that is not a field dict, or a field without a string name, declares nothing - the schema refuses both
    on write, but stored data may predate it

    Args:
        relation (dict[str, Any]): A CmdbRelation (stored or as sent)

    Returns:
        set[str]: The declared field names
    """
    return {
        field.get(FieldKey.NAME.value)
        for field in relation.get(RelationKey.FIELDS.value) or []
        if isinstance(field, dict) and isinstance(field.get(FieldKey.NAME.value), str)
    }


def get_added_and_removed_fields(old_relation: dict[str, Any],
                                 new_relation: dict[str, Any]) -> dict[str, list[str]]:
    """
    Compares the declared fields of two CmdbRelations to find which fields were added or removed

    The diff is taken on the flat ``fields`` list - what an instance's ``field_values`` may name - not on the
    sections: a section only shows a declared field, so moving a field into or out of a section changes nothing an
    instance holds, and a declared field no section shows is still the instance's to keep. Pure data work: it reads
    two dicts and needs no database, which is why it lives here and not on the RelationsManager

    Args:
        old_relation (dict[str, Any]): The CmdbRelation before the change (carries 'fields')
        new_relation (dict[str, Any]): The CmdbRelation after the change (carries 'fields')

    Returns:
        dict[str, list[str]]: A dict with keys 'added' and 'removed', each a sorted list of the field names the
            relation newly declares / no longer declares
    """
    old_fields: set[str] = declared_field_names(old_relation)
    new_fields: set[str] = declared_field_names(new_relation)

    return {
        RelationDiffKey.ADDED.value: sorted(new_fields - old_fields),
        RelationDiffKey.REMOVED.value: sorted(old_fields - new_fields),
    }


def declared_field_types(relation: dict[str, Any]) -> dict[str, Any]:
    """
    The declared fields of a CmdbRelation by name, each with its ``type``

    Read like ``declared_field_names``: an entry that is not a field dict, or a field without a string name,
    declares nothing

    Args:
        relation (dict[str, Any]): A CmdbRelation (stored or as sent)

    Returns:
        dict[str, Any]: Field name -> its declared ``type`` (None when it declares none)
    """
    return {
        field[FieldKey.NAME.value]: field.get(FieldKey.TYPE.value)
        for field in relation.get(RelationKey.FIELDS.value) or []
        if isinstance(field, dict) and isinstance(field.get(FieldKey.NAME.value), str)
    }


def get_retyped_fields(old_relation: dict[str, Any], new_relation: dict[str, Any]) -> list[str]:
    """
    The fields a CmdbRelation update keeps declaring under the same name but with another ``type``

    An instance's value of such a field was entered for the old type - a text under what is now a date - so the
    cascade resets it to null, as a newly declared field starts (``ObjectRelationsManager.update_changed_fields``)

    Args:
        old_relation (dict[str, Any]): The CmdbRelation before the change (carries 'fields')
        new_relation (dict[str, Any]): The CmdbRelation after the change (carries 'fields')

    Returns:
        list[str]: The retyped field names, sorted; empty when no kept field changes its type
    """
    old_types: dict[str, Any] = declared_field_types(old_relation)
    new_types: dict[str, Any] = declared_field_types(new_relation)

    return sorted(name for name in old_types.keys() & new_types.keys() if old_types[name] != new_types[name])


def relation_field_identifier_change_blocker(
        relation_id: int,
        old_relation: dict[str, Any],
        new_relation: dict[str, Any],
        object_relations_manager: ObjectRelationsManager) -> str | None:
    """
    Reports why a CmdbRelation update may not rename a field identifier, if it may not

    **A relation field's ``name`` is its identifier and is immutable once the relation has instances.** Every
    CmdbObjectRelation stores its values under that name, and the update cascade reads a rename as one removal plus
    one addition: the instance loses the value it held and gains an empty one. Nothing in the payload tells a rename
    from a deliberate remove-plus-add, so the shape itself is refused and the caller is asked for two updates - the
    CmdbType rule (``types_change_guard_helper.field_identifier_change_blocker``). A pure removal and a pure addition
    stay allowed, and so does any change while the relation has no instances. The instances are counted only when the
    payload has the shape

    Args:
        relation_id (int): public_id of the CmdbRelation being updated
        old_relation (dict[str, Any]): The stored CmdbRelation
        new_relation (dict[str, Any]): The CmdbRelation the update would persist
        object_relations_manager (ObjectRelationsManager): Manager counting the relation's instances

    Raises:
        BaseManagerGetError: If the instances could not be counted

    Returns:
        str | None: The reason the update is refused, or None when it is allowed
    """
    swap: tuple[list[str], list[str]] | None = describe_identifier_swap(
        declared_field_names(old_relation), declared_field_names(new_relation),
    )

    if swap is None or not object_relations_manager.relation_has_instances(relation_id):
        return None

    removed, added = swap

    return RELATION_FIELD_IDENTIFIER_IMMUTABLE_MESSAGE.format(removed=', '.join(removed), added=', '.join(added))


def guard_relation_field_identifier_change(
        relation_id: int,
        old_relation: dict[str, Any],
        new_relation: dict[str, Any],
        object_relations_manager: ObjectRelationsManager) -> None:
    """
    Aborts 400 when a CmdbRelation update would rename a field identifier while the relation has instances

    The route-level wrapper around ``relation_field_identifier_change_blocker``. A failed count is answered here with
    its own 400, before anything is written

    Args:
        relation_id (int): public_id of the CmdbRelation being updated
        old_relation (dict[str, Any]): The stored CmdbRelation
        new_relation (dict[str, Any]): The CmdbRelation the update would persist
        object_relations_manager (ObjectRelationsManager): Manager counting the relation's instances

    Raises:
        HTTPException: 400 when a field identifier would change, 500 when the instances could not be counted
    """
    try:
        blocker: str | None = relation_field_identifier_change_blocker(
            relation_id, old_relation, new_relation, object_relations_manager,
        )
    except BaseManagerGetError as err:
        LOGGER.error("[guard_relation_field_identifier_change] %s: %s", type(err).__name__, err, exc_info=True)
        abort_on_manager_error(err, RELATION_INSTANCE_LOOKUP_FAILED_MESSAGE)

    if blocker:
        abort(HTTPStatus.BAD_REQUEST, blocker)


def validate_relation_type_ids(types_manager: TypesManager, relation_data: dict[str, Any]) -> None:
    """
    Validates that a CmdbRelation only allows CmdbTypes that exist

    Both id lists are checked in a single existence query. A relation pointing at a CmdbType that
    was never created (or that a caller invented) would offer a parent / child side no object can
    ever fill, so the write is refused with 400 instead of storing the dangling ids.

    Args:
        types_manager (TypesManager): Manager used to check which of the referenced types exist
        relation_data (dict[str, Any]): The CmdbRelation payload to validate

    Raises:
        TypesManagerGetError: If the existence lookup fails
    """
    referenced_ids: list[int] = [
        *(relation_data.get(RelationKey.PARENT_TYPE_IDS.value) or []),
        *(relation_data.get(RelationKey.CHILD_TYPE_IDS.value) or []),
    ]

    if not referenced_ids:
        return

    existing_ids: set[int] = types_manager.get_existing_type_ids(referenced_ids)
    unknown_ids: list[int] = sorted({type_id for type_id in referenced_ids if type_id not in existing_ids})

    if unknown_ids:
        abort(400, f"The Relation references Types which do not exist: {unknown_ids}!")


def apply_relation_update(public_id: int,
                          data: dict[str, Any],
                          old_relation: dict[str, Any],
                          relations_manager: RelationsManager) -> tuple[CmdbRelation, dict[str, list[str]]]:
    """
    Persists the updated CmdbRelation and reports the declared-field diff of that update

    The identity is pinned to the route's public_id so a forged body public_id cannot rewrite the
    document, and the diff is computed from the in-memory old/new data BEFORE anything is written, so
    the caller still has it if the write fails. Only the relation itself is touched here - its
    dependent CmdbObjectRelations are reconciled afterwards by ``cascade_relation_update``

    Args:
        public_id (int): public_id of the CmdbRelation being updated (the URL's, not the body's)
        data (dict[str, Any]): The new CmdbRelation data (mutated: its public_id is pinned)
        old_relation (dict[str, Any]): The stored CmdbRelation as it was before this update
        relations_manager (RelationsManager): Manager performing the write

    Raises:
        CmdbRelationInitFromDataError: If the payload cannot be turned into a CmdbRelation
        RelationsManagerUpdateError: If the update itself fails

    Returns:
        tuple[CmdbRelation, dict[str, list[str]]]: The stored CmdbRelation and the
            ``{'added': [...], 'removed': [...], 'retyped': [...]}`` diff of its declared fields
    """
    pin_public_id(data, public_id)

    # Compute the diff from the in-memory old/new data before any persistence
    changed_fields: dict[str, list[str]] = {
        **get_added_and_removed_fields(old_relation, data),
        RelationDiffKey.RETYPED.value: get_retyped_fields(old_relation, data),
    }
    relation: CmdbRelation = CmdbRelation.from_data(data)

    relations_manager.update_relation(public_id, relation)

    return relation, changed_fields


def cascade_relation_update(relation_id: int,
                            old_relation: dict[str, Any],
                            new_relation: dict[str, Any],
                            changed_fields: dict[str, list[str]],
                            object_relations_manager: ObjectRelationsManager,
                            deleted: list[dict[str, Any]]) -> None:
    """
    Reconciles the CmdbObjectRelations that depend on an already-updated CmdbRelation

    Two things follow from a changed definition: instances whose parent / child CmdbType is no longer
    allowed are deleted, and the remaining instances gain / lose the field values the relation newly declares / no
    longer declares, a retyped field's value reset to null. Both are server-side operations.

    This runs AFTER the relation itself was persisted, so a failure here leaves the relation updated
    and its instances behind - the caller has to report that partial application rather than claim
    the update failed

    Args:
        relation_id (int): public_id of the updated CmdbRelation
        old_relation (dict[str, Any]): The CmdbRelation before the update
        new_relation (dict[str, Any]): The CmdbRelation data that was stored
        changed_fields (dict[str, list[str]]): The ``added`` / ``removed`` / ``retyped`` declared-field diff
        object_relations_manager (ObjectRelationsManager): Manager for the dependent instances
        deleted (list[dict[str, Any]]): Receives every CmdbObjectRelation the cascade deleted

    Raises:
        BaseManagerGetError: If the invalidated CmdbObjectRelations could not be read
        BaseManagerDeleteError: If deleting the invalidated CmdbObjectRelations fails
        BaseManagerUpdateError: If applying the field diff to the CmdbObjectRelations fails
    """
    handle_deleted_type_ids(relation_id, old_relation, new_relation, object_relations_manager, deleted)
    object_relations_manager.update_changed_fields(relation_id, changed_fields)


def reconcile_object_relations(relation_id: int,
                               old_relation: dict[str, Any],
                               new_relation: dict[str, Any],
                               changed_fields: dict[str, list[str]],
                               object_relations_manager: ObjectRelationsManager,
                               object_relation_logs_manager: ObjectRelationLogsManager,
                               request_user: CmdbUser) -> int:
    """
    Runs the cascade of an updated CmdbRelation and records a DELETE history entry per instance it deleted

    The history is written also when the cascade fails part-way: an instance deleted before the failure is gone
    all the same, so it is recorded like any other deletion (``log_object_relation_deletions``)

    Args:
        relation_id (int): public_id of the updated CmdbRelation
        old_relation (dict[str, Any]): The CmdbRelation before the update
        new_relation (dict[str, Any]): The CmdbRelation data that was stored
        changed_fields (dict[str, list[str]]): The ``added`` / ``removed`` / ``retyped`` declared-field diff
        object_relations_manager (ObjectRelationsManager): Manager for the dependent instances
        object_relation_logs_manager (ObjectRelationLogsManager): Manager writing the DELETE history
        request_user (CmdbUser): The user who updated the CmdbRelation, recorded as the deleting user

    Raises:
        BaseManagerGetError: If the invalidated CmdbObjectRelations could not be read
        BaseManagerDeleteError: If deleting the invalidated CmdbObjectRelations fails
        BaseManagerUpdateError: If applying the field diff to the CmdbObjectRelations fails

    Returns:
        int: How many CmdbObjectRelations the cascade deleted
    """
    deleted: list[dict[str, Any]] = []

    try:
        cascade_relation_update(relation_id, old_relation, new_relation, changed_fields, object_relations_manager,
                                deleted)
    finally:
        log_object_relation_deletions(object_relation_logs_manager, request_user, deleted)
        # Also after a failure part-way: the ends of what was deleted lost it from their related lists
        relation_scope_blocks(request_user).try_refresh_endpoints(deleted)

    return len(deleted)


def relation_scope_blocks(request_user: CmdbUser) -> ObjectScopeBlocks:
    """
    The scope blocks of the request's database - both ends of an object relation written or deleted are refreshed
    through it (their ``related`` lists)

    Args:
        request_user (CmdbUser): The user the request is made for

    Returns:
        ObjectScopeBlocks: Built on the request's objects manager
    """
    objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)

    return ObjectScopeBlocks(objects_manager)
