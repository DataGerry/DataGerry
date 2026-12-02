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
This module contains the implementation of the ObjectRelationsManager
"""
from collections.abc import Collection
from typing import Any

from cmdb.database import MongoDatabaseManager

from cmdb.manager.generic_manager import GenericManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.utils import Builder

from cmdb.models.object_relation_model import (
    CmdbObjectRelation,
    ObjectRelationKey,
    ObjectRelationFieldValueKey,
    ObjectRelationRole,
    RelationTabKey,
)
from cmdb.models.relation_model import CmdbRelation, RelationKey, RelationDiffKey
from cmdb.models.object_model.cmdb_object import CmdbObject

from cmdb.framework.results import IterationResult

from cmdb.errors.manager import BaseManagerGetError, BaseManagerIterationError
from cmdb.errors.manager.object_relations_manager import (
    OBJECT_RELATIONS_MANAGER_ERRORS,
    ObjectRelationsManagerIterationError,
)
# -------------------------------------------------------------------------------------------------------------------- #

# The document keys, the roles and the relation-tab keys are shared with the routes and the
# ObjectRelationLogsManager, so they live with the model (ObjectRelationKey / ObjectRelationRole /
# RelationTabKey in cmdb.models.object_relation_model) instead of being declared per layer

# The keys of the ``changed_fields`` diff and the role-oriented display fields of a CmdbRelation
# definition (projected into a relation tab) belong to the relation document, so they come from
# RelationDiffKey / RelationKey in cmdb.models.relation_model instead of being repeated here

# Temporary field name for the joined relation definition inside the pipeline
_DEFINITION_FIELD: str = 'definition'

# The collection the endpoint joins read, and their temporary markers
OBJECTS_COLLECTION: str = CmdbObject.COLLECTION
READABLE_PARENT_MARKER: str = '_readable_parent'
READABLE_CHILD_MARKER: str = '_readable_child'
# The two facets of a joined relation tab page: its rows and its readable total
TAB_PAGE_FACET: str = 'page'
TAB_TOTAL_FACET: str = 'total'

# The keys a counterpart judgement reads of a relation
ENDPOINT_KEYS_PROJECTION: dict[str, int] = {
    '_id': 0,
    ObjectRelationKey.RELATION_PARENT_ID.value: 1,
    ObjectRelationKey.RELATION_PARENT_TYPE_ID.value: 1,
    ObjectRelationKey.RELATION_CHILD_ID.value: 1,
    ObjectRelationKey.RELATION_CHILD_TYPE_ID.value: 1,
}


def build_readable_endpoints_condition(denied_type_ids: list[int] | None,
                                       hidden_object_ids: Collection[int] = ()) -> dict[str, Any]:
    """
    Builds the condition keeping only the CmdbObjectRelations whose two objects the caller may read

    **A relation is as readable as the less readable of its two objects.** Both ends are judged by the type ids
    stamped on the relation (the Types the caller reaches no object of), so no object is read; and, for a Type held
    only through a conditional assignment, by the endpoint ids judged hidden beforehand. A relation with no type
    stamped on a side is not refused for it

    Args:
        denied_type_ids (list[int] | None): The Types the caller reaches no object of, or None/empty for none
        hidden_object_ids (Collection[int]): The endpoint objects judged hidden; empty for none

    Returns:
        dict[str, Any]: The condition, or an empty one when nothing is denied
    """
    condition: dict[str, Any] = {}

    if denied_type_ids:
        condition[ObjectRelationKey.RELATION_PARENT_TYPE_ID.value] = {'$nin': denied_type_ids}
        condition[ObjectRelationKey.RELATION_CHILD_TYPE_ID.value] = {'$nin': denied_type_ids}

    if hidden_object_ids:
        hidden: list[int] = sorted(hidden_object_ids)
        condition[ObjectRelationKey.RELATION_PARENT_ID.value] = {'$nin': hidden}
        condition[ObjectRelationKey.RELATION_CHILD_ID.value] = {'$nin': hidden}

    return condition


def readable_endpoint_join_stages(object_filter: dict[str, Any],
                                  endpoint_keys: Collection[str] = (ObjectRelationKey.RELATION_PARENT_ID.value,
                                                                    ObjectRelationKey.RELATION_CHILD_ID.value)
                                  ) -> list[dict[str, Any]]:
    """
    The stages keeping a listing of CmdbObjectRelations to those whose objects pass the caller's object filter -
    one join per endpoint, its filter inside, then the joined markers dropped

    For a listing where no small set of endpoints is known up front (the whole collection, a relation tab's page);
    added only when the caller holds a conditional assignment

    Args:
        object_filter (dict[str, Any]): The access engine's filter of the objects the caller may read
        endpoint_keys (Collection[str]): The endpoints to judge - both by default; a tab judges only the counterpart
            (its own object is judged by the route)

    Returns:
        list[dict[str, Any]]: The stages
    """
    stages: list[dict[str, Any]] = []
    markers: dict[str, str] = {marker: key for marker, key in (
        (READABLE_PARENT_MARKER, ObjectRelationKey.RELATION_PARENT_ID.value),
        (READABLE_CHILD_MARKER, ObjectRelationKey.RELATION_CHILD_ID.value),
    ) if key in endpoint_keys}

    for marker, endpoint_key in markers.items():
        stages.append(Builder.lookup_(from_collection=OBJECTS_COLLECTION, local_field=endpoint_key,
                                      foreign_field=ObjectRelationKey.PUBLIC_ID.value, as_field=marker,
                                      pipeline=[Builder.match_(object_filter), Builder.project_({'_id': 1})]))

    stages.append(Builder.match_({marker: {'$ne': []} for marker in markers}))
    stages.append(Builder.project_({marker: 0 for marker in markers}))

    return stages


def build_unreadable_endpoints_condition(denied_type_ids: list[int]) -> dict[str, Any]:
    """
    Builds the condition matching the CmdbObjectRelations with an object the caller may not read at either end

    The complement of ``build_readable_endpoints_condition``, for a check that has to FIND a hidden relation. It
    has no "nothing denied" form: an empty condition would match every relation, so the caller skips the read
    when nothing is denied

    Args:
        denied_type_ids (list[int]): public_ids of the CmdbTypes the caller may not read; not empty

    Returns:
        dict[str, Any]: The condition
    """
    return Builder.or_([
        Builder.in_(ObjectRelationKey.RELATION_PARENT_TYPE_ID.value, denied_type_ids),
        Builder.in_(ObjectRelationKey.RELATION_CHILD_TYPE_ID.value, denied_type_ids),
    ])


def build_relation_tabs_pipeline(object_id: int, denied_type_ids: list[int] | None = None,
                                 hidden_object_ids: Collection[int] = ()) -> list[dict[str, Any]]:
    """
    Builds the aggregation pipeline that summarises an object's relations into tab descriptors

    For the given object the pipeline matches every CmdbObjectRelation referencing it - leaving out every one
    whose other object the caller may not read (``build_readable_endpoints_condition``), so a tab's count is
    the number of rows the caller can open - derives the
    role(s) the object plays (parent and/or child - a self-relation counts for both), groups by
    (relation_id, role), counts the instances, joins the CmdbRelation definition and projects the
    role-oriented label / icon / color plus the count. Groups whose relation definition no longer
    exists are dropped (matching the frontend, which skips groups without a definition)

    Args:
        object_id (int): public_id of the CmdbObject whose relation tabs are summarised
        denied_type_ids (list[int] | None): The Types the caller reaches no object of, or None to count every relation.
            Defaults to None
        hidden_object_ids (Collection[int]): The counterpart objects judged hidden. Defaults to none

    Returns:
        list[dict[str, Any]]: The MongoDB aggregation pipeline
    """
    relation_id_key = RelationTabKey.RELATION_ID.value
    role_key = RelationTabKey.ROLE.value
    parent_id_field = ObjectRelationKey.RELATION_PARENT_ID.value
    child_id_field = ObjectRelationKey.RELATION_CHILD_ID.value

    role_ref = f'$_id.{role_key}'
    is_parent = {'$eq': [role_ref, ObjectRelationRole.PARENT.value]}
    definition_ref = f'${_DEFINITION_FIELD}'

    return [
        Builder.match_({
            **Builder.or_([
                {parent_id_field: object_id},
                {child_id_field: object_id},
            ]),
            **build_readable_endpoints_condition(denied_type_ids, hidden_object_ids),
        }),
        # An instance places the object on the parent side, the child side, or (self-relation) both
        Builder.add_fields_({'roles': {'$concatArrays': [
            {'$cond': [{'$eq': [f'${parent_id_field}', object_id]}, [ObjectRelationRole.PARENT.value], []]},
            {'$cond': [{'$eq': [f'${child_id_field}', object_id]}, [ObjectRelationRole.CHILD.value], []]},
        ]}}),
        Builder.unwind_('$roles'),
        Builder.group_(
            {relation_id_key: f'${ObjectRelationKey.RELATION_ID.value}', role_key: '$roles'},
            {RelationTabKey.COUNT.value: {'$sum': 1}},
        ),
        Builder.lookup_(
            from_collection=CmdbRelation.COLLECTION,
            local_field=f'_id.{relation_id_key}',
            foreign_field=ObjectRelationKey.PUBLIC_ID.value,
            as_field=_DEFINITION_FIELD,
        ),
        # drops groups whose relation definition no longer exists
        Builder.unwind_(definition_ref),
        Builder.project_({
            '_id': 0,
            relation_id_key: f'$_id.{relation_id_key}',
            role_key: role_ref,
            RelationTabKey.LABEL.value: {'$cond': [is_parent,
                                                   f'{definition_ref}.{RelationKey.RELATION_NAME_PARENT.value}',
                                                   f'{definition_ref}.{RelationKey.RELATION_NAME_CHILD.value}']},
            RelationTabKey.ICON.value: {'$cond': [is_parent,
                                                  f'{definition_ref}.{RelationKey.RELATION_ICON_PARENT.value}',
                                                  f'{definition_ref}.{RelationKey.RELATION_ICON_CHILD.value}']},
            RelationTabKey.COLOR.value: {'$cond': [is_parent,
                                                   f'{definition_ref}.{RelationKey.RELATION_COLOR_PARENT.value}',
                                                   f'{definition_ref}.{RelationKey.RELATION_COLOR_CHILD.value}']},
            RelationTabKey.COUNT.value: 1,
        }),
        # stable order: by relation, parent tab before child tab
        Builder.sort_({relation_id_key: 1, role_key: -1}),
    ]

# -------------------------------------------------------------------------------------------------------------------- #
#                                            ObjectRelationsManager - CLASS                                            #
# -------------------------------------------------------------------------------------------------------------------- #
class ObjectRelationsManager(GenericManager):
    """
    The ObjectRelationsManager handles the interaction between the CmdbObjectRelations-API and the database

    `Extends`: GenericManager
    """
    def __init__(self, dbm: MongoDatabaseManager, database: str | None = None) -> None:
        """
        Set the database connection for the ObjectRelationsManager

        Args:
            dbm (MongoDatabaseManager): Database interaction manager
            database (str | None): Name of the database to which the 'dbm' should connect.
                                   Only used in CLOUD_MODE. Defaults to None
        """
        super().__init__(dbm, CmdbObjectRelation, OBJECT_RELATIONS_MANAGER_ERRORS, database)

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

    def insert_object_relation(self, object_relation: dict[str, Any] | CmdbObjectRelation) -> int:
        """
        Insert a CmdbObjectRelation into the database

        Args:
            object_relation (dict[str, Any] | CmdbObjectRelation): Raw data or model instance of the
                                                                   CmdbObjectRelation

        Raises:
            ObjectRelationsManagerInsertError: When a CmdbObjectRelation could not be inserted into the database

        Returns:
            int: The public_id of the created CmdbObjectRelation
        """
        return self.insert_item(object_relation)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

    def get_object_relation(self, public_id: int) -> dict[str, Any] | None:
        """
        Retrieves a CmdbObjectRelation from the database

        Args:
            public_id (int): public_id of the CmdbObjectRelation

        Raises:
            ObjectRelationsManagerGetError: When a CmdbObjectRelation could not be retrieved

        Returns:
            dict[str, Any] | None: Dict representation of the CmdbObjectRelation if it exists else None
        """
        return self.get_item(public_id, as_dict=True)


    def iterate(
        self,
        builder_params: BuilderParameters,
        denied_type_ids: list[int] | None = None,
        endpoint_filter: dict[str, Any] | None = None,
    ) -> IterationResult[CmdbObjectRelation]:
        """
        Retrieves multiple CmdbObjectRelations

        Given the types the caller may not read, every relation with an object of such a type at either end is
        left out (``build_readable_endpoints_condition``), ahead of the caller's own filter and of the paging, so
        the total counts the same set as the rows

        Args:
            builder_params (BuilderParameters): Filter for which CmdbObjectRelations should be retrieved
            denied_type_ids (list[int] | None): The Types the caller reaches no object of, or None to read every
                relation. Defaults to None
            endpoint_filter (dict[str, Any] | None): The caller's object filter, when an endpoint has to be judged
                by its object (a conditional assignment) - joined per endpoint ahead of the caller's own stages
                (``readable_endpoint_join_stages``), so the rows and the total stay alike. Defaults to None

        Raises:
            ObjectRelationsManagerIterationError: When the iteration failed

        Returns:
            IterationResult[CmdbObjectRelation]: All CmdbObjectRelations matching the filter
        """
        readable_condition: dict[str, Any] = build_readable_endpoints_condition(denied_type_ids)

        if readable_condition:
            builder_params.add_criteria(readable_condition)

        if endpoint_filter:
            criteria: Any = builder_params.criteria
            client_stages: list[dict[str, Any]] = criteria if isinstance(criteria, list) else (
                [Builder.match_(criteria)] if criteria else [])
            builder_params.criteria = [*readable_endpoint_join_stages(endpoint_filter), *client_stages]

        return self.iterate_items(builder_params)


    def get_relation_tabs(self, object_id: int, denied_type_ids: list[int] | None = None,
                          hidden_object_ids: Collection[int] = ()) -> list[dict[str, Any]]:
        """
        Summarises the object's relations into tab descriptors without loading any instances

        Each descriptor is one (relation_id, role) group with the role-oriented label / icon / color
        and the instance count - enough to render the relation tabs. Computed in a single aggregation.
        A relation whose other object is of a type the caller may not read is not counted, so a group made
        only of such relations is no tab at all

        Args:
            object_id (int): public_id of the CmdbObject whose relation tabs are requested
            denied_type_ids (list[int] | None): The Types the caller reaches no object of, or None to count every
                relation. Defaults to None
            hidden_object_ids (Collection[int]): The counterpart objects judged hidden (``get_relation_endpoints``).
                Defaults to none

        Raises:
            ObjectRelationsManagerIterationError: When the aggregation fails

        Returns:
            list[dict[str, Any]]: One descriptor per (relation_id, role) group
        """
        try:
            return self.aggregate_all(build_relation_tabs_pipeline(object_id, denied_type_ids, hidden_object_ids))
        except BaseManagerIterationError as err:
            raise ObjectRelationsManagerIterationError(err) from err


    def get_relation_tab_instances(  # pylint: disable=too-many-arguments
        self,
        object_id: int,
        relation_id: int,
        role: str,
        limit: int = 0,
        skip: int = 0,
        sort: str = ObjectRelationKey.PUBLIC_ID.value,
        order: int = 1,
        *,
        denied_type_ids: list[int] | None = None,
        hidden_object_ids: Collection[int] = (),
        endpoint_filter: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """
        Retrieves one page of a relation tab's instances plus the group's total

        A tab is identified by (relation_id, role): role=parent selects instances where the object is
        the parent, role=child where it is the child. **An unknown role is refused** rather than read as
        one of the two - the sides are a two-way choice, so a typo would otherwise answer with the
        other tab's instances and look like a valid, merely surprising result.

        The total is the raw count of the group - it drives the tab badge and the pagination - and is a
        SEPARATE read from the page, so a write landing between the two makes them disagree by one.
        That is deliberate: the alternative is one `$facet` aggregation whose count is exact for the
        same instant, at the price of running the match twice per request for a number the UI shows as
        an approximation anyway.

        A relation whose other object is of a type the caller may not read is left out of the page AND the
        total (``build_readable_endpoints_condition``), so the pagination never counts a row it cannot show

        Args:
            object_id (int): public_id of the CmdbObject whose relations are listed
            relation_id (int): public_id of the CmdbRelation definition (the tab's relation)
            role (str): 'parent' or 'child' - the side the object plays in this tab
            limit (int): Page size (0 = no limit). Defaults to 0
            skip (int): Number of documents to skip. Defaults to 0
            sort (str): Field to sort by. Defaults to public_id
            order (int): Sort direction, 1 ascending / -1 descending. Defaults to 1
            denied_type_ids (list[int] | None): The Types the caller reaches no object of, or None to read every
                relation. Defaults to None
            hidden_object_ids (Collection[int]): The counterpart objects judged hidden. Defaults to none
            endpoint_filter (dict[str, Any] | None): The caller's object filter, when the counterparts are judged by
                their objects (a conditional assignment): the page and the total are then one aggregation joining
                each counterpart through the filter - only the tab's relations are read. Defaults to None

        Raises:
            ObjectRelationsManagerIterationError: When the role is not a valid ObjectRelationRole, or
                                                  when the query fails

        Returns:
            tuple[list[dict[str, Any]], int]: (the page's object-relation documents, total in group)
        """
        if not ObjectRelationRole.is_valid(role):
            raise ObjectRelationsManagerIterationError(
                f"'{role}' is not a valid relation role - expected one of "
                f"{[member.value for member in ObjectRelationRole]}!"
            )

        side_field = (ObjectRelationKey.RELATION_PARENT_ID.value if role == ObjectRelationRole.PARENT
                      else ObjectRelationKey.RELATION_CHILD_ID.value)
        criteria: dict[str, Any] = {
            ObjectRelationKey.RELATION_ID.value: relation_id,
            side_field: object_id,
            **build_readable_endpoints_condition(denied_type_ids, hidden_object_ids),
        }

        page: tuple[int, int, dict[str, Any]] = (limit, skip, Builder.sort_(sort, order))

        if endpoint_filter:
            counterpart: str = (ObjectRelationKey.RELATION_CHILD_ID.value if side_field
                                == ObjectRelationKey.RELATION_PARENT_ID.value
                                else ObjectRelationKey.RELATION_PARENT_ID.value)

            return self._joined_tab_page(criteria, readable_endpoint_join_stages(endpoint_filter, (counterpart,)),
                                         page)

        return self._tab_page(criteria, limit, skip, (sort, order))


    def _tab_page(self, criteria: dict[str, Any], limit: int, skip: int,
                  sort: tuple[str, int]) -> tuple[list[dict[str, Any]], int]:
        """
        One page of a relation tab and its total, as two reads - nothing judged by the objects

        Args:
            criteria (dict[str, Any]): The tab's relations (relation, side, stamped Types, hidden ids)
            limit (int): Page size (0 = no limit)
            skip (int): Documents to skip
            sort (tuple[str, int]): The sort field and its direction

        Raises:
            ObjectRelationsManagerIterationError: When a read fails

        Returns:
            tuple[list[dict[str, Any]], int]: (the page's object-relation documents, the group's total)
        """
        try:
            total: int = self.count_documents(criteria)
            instances: list[dict[str, Any]] = self.find(criteria=criteria, limit=limit, skip=skip, sort=[sort])
        except BaseManagerGetError as err:
            raise ObjectRelationsManagerIterationError(err) from err

        return instances, total


    def _joined_tab_page(self, criteria: dict[str, Any], join_stages: list[dict[str, Any]],
                         page: tuple[int, int, dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        """
        One page of a relation tab and its total in one aggregation, each counterpart joined through the caller's
        object filter

        Args:
            criteria (dict[str, Any]): The tab's relations (relation, side, stamped Types)
            join_stages (list[dict[str, Any]]): The counterpart join (``readable_endpoint_join_stages``)
            page (tuple[int, int, dict[str, Any]]): The page size (0 = no limit), the documents to skip and the
                ``$sort`` stage

        Raises:
            ObjectRelationsManagerIterationError: When the aggregation fails

        Returns:
            tuple[list[dict[str, Any]], int]: (the page's object-relation documents, the readable total)
        """
        limit, skip, sort_stage = page
        page_stages: list[dict[str, Any]] = [sort_stage, *([Builder.skip_(skip)] if skip else []),
                                             *([Builder.limit_(limit)] if limit else [])]
        pipeline: list[dict[str, Any]] = [Builder.match_(criteria), *join_stages, Builder.facet_({
            TAB_PAGE_FACET: page_stages, TAB_TOTAL_FACET: [Builder.count_(TAB_TOTAL_FACET)]})]

        try:
            answer: list[dict[str, Any]] = self.aggregate_all(pipeline)
        except BaseManagerIterationError as err:
            raise ObjectRelationsManagerIterationError(err) from err

        facets: dict[str, Any] = answer[0] if answer else {}
        totals: list[dict[str, Any]] = facets.get(TAB_TOTAL_FACET) or []

        return facets.get(TAB_PAGE_FACET) or [], totals[0][TAB_TOTAL_FACET] if totals else 0

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

    def get_counterpart_endpoints(self, object_id: int) -> list[dict[str, Any]]:
        """
        Retrieves the endpoints of every CmdbObjectRelation the CmdbObject takes part in, on either side - the input
        of judging the counterparts by their objects

        Args:
            object_id (int): public_id of the CmdbObject

        Raises:
            ObjectRelationsManagerIterationError: When the read fails

        Returns:
            list[dict[str, Any]]: The parent and child ids and type ids of each relation
        """
        criteria: dict[str, Any] = {'$or': [
            {ObjectRelationKey.RELATION_PARENT_ID.value: object_id},
            {ObjectRelationKey.RELATION_CHILD_ID.value: object_id},
        ]}

        try:
            return list(self.find(criteria=criteria, projection=ENDPOINT_KEYS_PROJECTION))
        except BaseManagerGetError as err:
            raise ObjectRelationsManagerIterationError(err) from err

    def update_object_relation(self, public_id: int, data: dict[str, Any] | CmdbObjectRelation) -> None:
        """
        Updates a CmdbObjectRelation in the database

        The document identity is pinned to ``public_id`` so a payload ``public_id`` can never rewrite
        the document's id.

        Args:
            public_id (int): public_id of the CmdbObjectRelation which should be updated
            data (dict[str, Any] | CmdbObjectRelation): The new values for the CmdbObjectRelation

        Raises:
            ObjectRelationsManagerUpdateError: When the update operation fails
        """
        if isinstance(data, CmdbObjectRelation):
            data = CmdbObjectRelation.to_json(data)

        # Pin the identity: a payload public_id can never rewrite the document's id
        data[ObjectRelationKey.PUBLIC_ID.value] = public_id

        self.update_item(public_id, data)

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

    def delete_object_relation(self, public_id: int) -> bool:
        """
        Deletes a CmdbObjectRelation from the database

        Args:
            public_id (int): public_id of the CmdbObjectRelation which should be deleted

        Raises:
            ObjectRelationsManagerDeleteError: When the delete operation fails

        Returns:
            bool: True if deletion was successful
        """
        return self.delete_item(public_id)

# -------------------------------------------------- HELPER METHODS -------------------------------------------------- #

    def get_relations_of_objects_query(self, public_ids: list[int]) -> dict[str, Any]:
        """
        Builds the query matching every CmdbObjectRelation that references any of the given CmdbObjects

        A relation matches when ANY of the ids is its parent object or its child object - one id per relation is
        enough, the other end can be any object. An empty list matches no relation (``$in: []``). The object
        delete builds its relation cascade from it, for one object as for a whole selection

        Args:
            public_ids (list[int]): public_ids of the CmdbObjects to match as parent or child

        Returns:
            dict[str, Any]: An ``$or`` of two ``$in`` clauses on the parent / child object id fields
        """
        return Builder.or_([
            Builder.in_(ObjectRelationKey.RELATION_PARENT_ID.value, public_ids),
            Builder.in_(ObjectRelationKey.RELATION_CHILD_ID.value, public_ids),
        ])


    def delete_invalidated_object_relations(
            self,
            relation_id: int,
            invalid_ids: list[int],
            is_parent_ids: bool,
            deleted: list[dict[str, Any]]) -> None:
        """
        Deletes the CmdbObjectRelations of a CmdbRelation whose parent or child CmdbType is no longer allowed

        The matching instances are read first (public_ids only), then each one is removed with an atomic
        read-and-delete that still carries the match, so the document collected is the one THIS call deleted - the
        caller writes the DELETE history from them. An instance another writer deleted or re-pointed in between is
        not collected. One round trip per instance instead of one ``delete_many``: what a history entry records has
        to be the deleted document, the same trade the bulk delete route makes

        Args:
            relation_id (int): The public_id of the CmdbRelation for which invalid
                               CmdbObjectRelations should be deleted
            invalid_ids (list[int]): A list of IDs (either parent or child) that should be invalidated
            is_parent_ids (bool): A flag indicating whether the invalid IDs belong to parent type relations
                                  (True) or child type relations (False)
            deleted (list[dict[str, Any]]): Receives every deleted document the moment it is gone, so a failure
                part-way leaves it holding exactly what was removed before it

        Raises:
            BaseManagerGetError: If the matching instances could not be read
            BaseManagerDeleteError: If a delete fails; the documents deleted before it are already in `deleted`
        """
        # Nothing to invalidate: a '$in' over an empty list matches nothing, so the round trip would
        # only ever report zero deletions
        if not invalid_ids:
            return

        criteria: dict[str, Any] = self._invalidated_criteria(relation_id, invalid_ids, is_parent_ids)
        public_id_key: str = ObjectRelationKey.PUBLIC_ID.value
        matching: list[dict[str, Any]] = self.find(criteria, projection={public_id_key: 1})

        for public_id in [document[public_id_key] for document in matching]:
            document: dict[str, Any] | None = self.find_one_and_delete(
                Builder.and_([criteria, {public_id_key: public_id}])
            )

            if document is not None:
                deleted.append(document)


    @staticmethod
    def _invalidated_criteria(relation_id: int, invalid_ids: list[int], is_parent_ids: bool) -> dict[str, Any]:
        """
        The instances of one CmdbRelation whose parent (or child) CmdbType is one of the given ids

        Args:
            relation_id (int): public_id of the CmdbRelation
            invalid_ids (list[int]): public_ids of the CmdbTypes no longer allowed on that side
            is_parent_ids (bool): True to match the parent type, False the child type

        Returns:
            dict[str, Any]: An ``$and`` of the relation id and an ``$in`` on the side's stamped type id
        """
        type_field: str = (ObjectRelationKey.RELATION_PARENT_TYPE_ID.value if is_parent_ids
                           else ObjectRelationKey.RELATION_CHILD_TYPE_ID.value)

        return Builder.and_([
            {ObjectRelationKey.RELATION_ID.value: relation_id},
            Builder.in_(type_field, invalid_ids),
        ])


    def relation_has_instances(self, relation_id: int) -> bool:
        """
        Whether any CmdbObjectRelation instantiates the given CmdbRelation

        A count that stops at the first match, so the answer costs one index lookup however many instances exist

        Args:
            relation_id (int): The public_id of the CmdbRelation

        Raises:
            BaseManagerGetError: If the instances could not be counted

        Returns:
            bool: True when at least one instance exists
        """
        return self.count_documents({ObjectRelationKey.RELATION_ID.value: relation_id}, limit=1) > 0


    def update_changed_fields(self, relation_id: int, changed_fields: dict[str, list[str]]) -> None:
        """
        Updates all CmdbObjectRelations that reference the given CmdbRelation

        - **Removes** any ``field_values`` whose name is in ``changed_fields['removed']``
        - **Adds** a ``field_values`` entry with a null value for each name in ``changed_fields['added']`` that the
          instance does not hold yet - an instance never ends up naming a field twice
        - **Resets** to null the value of each name in ``changed_fields['retyped']`` (optional): a field that keeps its
          name but changes its type holds a value entered for the old type, so it starts over like a new field

        A newly declared field starts null on the existing instances, also when the field declares a default: the
        default is what a new instance is offered, not a value the existing pairs ever had. Both edits are applied in
        a single server-side ``update_many`` aggregation pipeline, so no documents are loaded into Python and no
        per-document write loop is issued.

        Args:
            relation_id (int): The public_id of the CmdbRelation whose fields were changed
            changed_fields (dict[str, list[str]]): The diff:
                - "added" (list[str]): Field names that were newly introduced
                - "removed" (list[str]): Field names that should be removed
                - "retyped" (list[str], optional): Field names whose type changed
        """
        added: list[str] = changed_fields.get(RelationDiffKey.ADDED.value, [])
        removed: list[str] = changed_fields.get(RelationDiffKey.REMOVED.value, [])
        retyped: list[str] = changed_fields.get(RelationDiffKey.RETYPED.value, [])

        # Nothing changed: skip the write entirely so unrelated relation edits do not rewrite every
        # dependent CmdbObjectRelation
        if not added and not removed and not retyped:
            return

        self.update_many_raw({ObjectRelationKey.RELATION_ID.value: relation_id},
                             [Builder.set_({ObjectRelationKey.FIELD_VALUES.value: field_values_after(
                                 added, removed, retyped,
                             )})])


def field_values_after(added: list[str], removed: list[str], retyped: list[str] | None = None) -> dict[str, Any]:
    """
    The aggregation expression an instance's ``field_values`` becomes when its relation's declared fields change

    The stored entries whose name is not removed are kept - with a null value when their field was retyped, as they
    are otherwise; a null entry is appended for each added name the instance does not already hold, so a name it holds
    keeps its value and is never held twice. A missing or null ``field_values`` reads as an empty list

    Args:
        added (list[str]): The field names the relation newly declares
        removed (list[str]): The field names the relation no longer declares
        retyped (list[str] | None): The field names whose type changed - their values are reset. Defaults to None

    Returns:
        dict[str, Any]: A ``$concatArrays`` of the kept entries and the missing added ones
    """
    name_key: str = ObjectRelationFieldValueKey.NAME.value
    value_key: str = ObjectRelationFieldValueKey.VALUE.value
    stored: dict[str, Any] = {'$ifNull': [f'${ObjectRelationKey.FIELD_VALUES.value}', []]}
    added_entries: list[dict[str, Any]] = [{name_key: name, value_key: None} for name in added]
    kept: dict[str, Any] = {
        '$filter': {'input': stored, 'as': 'fv', 'cond': {'$not': [{'$in': [f'$$fv.{name_key}', removed]}]}},
    }

    if retyped:
        kept = {'$map': {'input': kept, 'as': 'kv', 'in': {'$cond': [
            {'$in': [f'$$kv.{name_key}', retyped]},
            {name_key: f'$$kv.{name_key}', value_key: None},
            '$$kv',
        ]}}}

    return {'$concatArrays': [
        kept,
        {'$filter': {
            'input': {'$literal': added_entries},
            'as': 'nf',
            'cond': {'$not': [{'$in': [f'$$nf.{name_key}', {'$map': {
                'input': stored, 'as': 'held', 'in': f'$$held.{name_key}',
            }}]}]},
        }},
    ]}
