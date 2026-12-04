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
Implementation of the BaseManager for all Managers requiring a database connection
"""
from logging import Logger, getLogger
from typing import Any

from pymongo.results import DeleteResult, UpdateResult

from cmdb.database import MongoDatabaseManager
from cmdb.manager.query_builder import BaseQueryBuilder, BuilderParameters
from cmdb.manager.other_collection_access_mixin import OtherCollectionAccessMixin
from cmdb.manager.public_id_counter_access_mixin import PublicIdCounterAccessMixin

from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from cmdb.models.object_model.cmdb_object import CmdbObject
from cmdb.models.user_model import CmdbUser
from cmdb.manager.access_engine_reach import access_engine

from cmdb.database.database_constants import PUBLIC_ID_FIELD
from cmdb.manager.base_manager_constants import EMPTY_DELETE_FILTER_MSG
from cmdb.errors.database import (
    DocumentInsertError,
    DocumentGetError,
    DocumentUpdateError,
    DocumentDeleteError,
    DocumentAggregationError,
)
from cmdb.errors.manager import (
    BaseManagerInitError,
    BaseManagerInsertError,
    BaseManagerGetError,
    BaseManagerUpdateError,
    BaseManagerDeleteError,
    BaseManagerIterationError,
)

# The collection whose documents are CmdbObjects - their access judges scope conditions, every other one's its type_id
OBJECTS_COLLECTION: str = CmdbObject.COLLECTION
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# -------------------------------------------------------------------------------------------------------------------- #
#                                                  BaseManager - CLASS                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
class BaseManager(OtherCollectionAccessMixin, PublicIdCounterAccessMixin):
    """
    Base class for every manager that needs database access

    Holds the target collection, database name and a BaseQueryBuilder, and provides the low-level
    MongoDB CRUD and aggregation helpers that domain managers build on. Two parts are inherited, so every
    manager calls them on itself: the reads, counts and deletes in ANOTHER collection
    (`OtherCollectionAccessMixin`) and the public_id counters (`PublicIdCounterAccessMixin`). Database errors
    are wrapped in the BaseManager* exception hierarchy - only those: each method catches the specific
    Document* errors its call can raise, so a programming error inside one surfaces as itself (a 500 with
    its traceback) instead of being reported as a database failure the caller caused
    """

    def __init__(self, collection: str, dbm: MongoDatabaseManager, db_name: str | None) -> None:
        """
        Initialises the manager for a single MongoDB collection

        Args:
            collection (str): Name of the MongoDB collection this manager operates on
            dbm (MongoDatabaseManager): Database interaction manager
            db_name (str | None): Target database name; falls back to dbm.db_name when None
                (used to target a tenant database in cloud mode)
        """
        self.collection: str = collection
        self.query_builder: BaseQueryBuilder = BaseQueryBuilder()
        self.dbm: MongoDatabaseManager = dbm
        self.db_name: str = db_name if db_name else dbm.db_name

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

    def insert(self, data: dict[str, Any], skip_public: bool = False, id_from_counter: bool = False) -> int | None:
        """
        Inserts a single document into the manager's collection

        Args:
            data (dict[str, Any]): The document to insert
            skip_public (bool): If True, skip public_id generation and the counter increment; the
                document is inserted as-is and may carry no public_id (e.g. a collection keyed by a
                string id). Defaults to False
            id_from_counter (bool): The public_id was reserved from this collection's counter
                (``get_next_public_id(inc_id=True)``), so the counter is not raised to it again. Defaults to False

        Raises:
            BaseManagerInsertError: When the insertion failed

        Returns:
            int | None: The public_id of the inserted document, or None when skip_public is set and
                the document carries no public_id
        """
        try:
            return self.dbm.insert(self.collection, self.db_name, data, skip_public, id_from_counter)
        except DocumentInsertError as err:
            raise BaseManagerInsertError(err) from err


    def insert_many(
        self,
        data: list[dict[str, Any]],
        skip_public: bool = False,
    ) -> list[int]:
        """
        Inserts multiple documents into the manager's collection

        When skip_public is False, the documents without a public_id get theirs from ONE reserved block -
        a single counter write for the batch, not one per document - in the order they are listed; a
        document that already carries one keeps it. When True, the documents are inserted as-is. Either
        way the database layer is told the ids are settled, so it assigns none of its own

        Args:
            data (list[dict[str, Any]]): The documents to insert
            skip_public (bool): If True, skip public_id generation. Defaults to False

        Raises:
            BaseManagerInsertError: When the ids could not be reserved or the insertion failed. A
                transient database failure (lock timeout, lost connection) and a programming error are
                not wrapped: neither says anything about the documents

        Returns:
            list[int]: The public_ids of the inserted documents
        """
        try:
            if not skip_public:
                self._assign_public_ids(data)

            return self.dbm.insert_many(self.collection, self.db_name, data, skip_public=True)
        except (DocumentInsertError, DocumentGetError) as err:
            raise BaseManagerInsertError(err) from err


    def insert_many_reporting(self, data: list[dict[str, Any]]) -> dict[int, Exception]:
        """
        Inserts documents that already carry their public_ids, answering which ones were refused

        Unordered: every document the database accepts is written, and each refused one is answered by its index
        in ``data`` with its typed error (a duplicate key names its index). The ids are the caller's - reserved
        with ``reserve_public_ids`` - so nothing is assigned and no counter is touched

        Args:
            data (list[dict[str, Any]]): The documents, each with its public_id

        Raises:
            BaseManagerInsertError: When the insert failed as a whole; which documents were written before the
                failure is not known. A transient database failure (lock timeout, lost connection) is not wrapped

        Returns:
            dict[int, Exception]: The refused documents' errors by index in ``data``; empty when all were written
        """
        try:
            return self.dbm.insert_many_reporting(self.collection, self.db_name, data)
        except DocumentInsertError as err:
            raise BaseManagerInsertError(err) from err


    def _assign_public_ids(self, data: list[dict[str, Any]]) -> None:
        """
        Gives every document without a public_id one, from a single reserved block

        Args:
            data (list[dict[str, Any]]): The documents, modified in place

        Raises:
            DocumentGetError: If the block could not be reserved
        """
        missing: list[dict[str, Any]] = [item for item in data if PUBLIC_ID_FIELD not in item]

        if not missing:
            return

        reserved: list[int] = self.dbm.reserve_public_ids(self.collection, self.db_name, len(missing))

        for item, public_id in zip(missing, reserved):
            item[PUBLIC_ID_FIELD] = public_id

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

    def get_distinct(self, key: str, criteria: dict[str, Any]) -> list[Any]:
        """
        Returns the distinct values of a field across documents matching the criteria

        Args:
            key (str): The document field whose distinct values are returned
            criteria (dict[str, Any]): Filter selecting which documents to consider

        Raises:
            BaseManagerGetError: If the distinct query fails

        Returns:
            list[Any]: The distinct values found for the field
        """
        try:
            return self.dbm.get_distinct(self.collection, self.db_name, key, criteria)
        except DocumentGetError as err:
            raise BaseManagerGetError(err) from err


    def aggregate_query(
        self,
        builder_params: BuilderParameters,
        user: CmdbUser | None = None,
        permission: AccessControlPermission | None = None
    ) -> list[dict[str, Any]]:
        """
        Performs the data aggregation of a query WITHOUT the accompanying count aggregation

        The data half of ``iterate_query``, split out for callers that never read the total: a count
        is a second full aggregation over the same criteria, so a caller which only consumes the rows
        (e.g. running a CmdbReport) pays for it twice otherwise. Use this whenever no total is needed
        and ``iterate_query`` when it is - the two build the identical data pipeline

        The aggregation runs under the query's time budget (``builder_params.time_limit_ms``) and is read
        to the end before it returns

        Args:
            builder_params (BuilderParameters): Parameters to define the query
            user (CmdbUser | None): The user making the request. Defaults to None
            permission (AccessControlPermission | None): Permission to check. Defaults to None

        Raises:
            BaseManagerIterationError: If the aggregation fails - wrapping a DocumentQueryTimeLimitError when it
                ran past its time budget. Raised by ``aggregate_within_time_limit`` and passed on as it is

        Returns:
            list[dict[str, Any]]: The aggregation results
        """
        query: list[dict[str, Any]] = self.query_builder.build(builder_params, user, permission)

        return self.aggregate_within_time_limit(query, builder_params.time_limit_ms)


    @staticmethod
    def _apply_acl_to_builder_params(
        builder_params: BuilderParameters,
        user: CmdbUser | None = None,
        permission: AccessControlPermission | None = None,
        records: bool = False
    ) -> None:
        """
        Narrows a query's criteria to the CmdbTypes the user's groups may access

        **The criteria, not the pipeline**, and that is the whole point. A paginated read runs two
        aggregations - the rows and the count - and the count is built from the criteria alone, so an
        access rule appended as pipeline stages filters the rows and leaves the total beside them
        unfiltered. Putting it in the criteria makes one rule govern both.

        The criteria is the access engine's object filter (``scope_filter``) for CmdbObjects - their scope
        conditions judged - and the Type-only filter on ``type_id`` (``record_scope_filter``) for every other
        collection (logs, ...), which carries no object state to judge a condition on. It is skipped
        entirely when no user or no permission was given, which is how every internal caller reads. Nothing is added
        when the user is denied nothing, which is the common case

        Args:
            builder_params (BuilderParameters): The parameters to narrow, modified in place
            user (CmdbUser | None): The user making the request. Defaults to None
            permission (AccessControlPermission | None): Permission to check. Defaults to None
            records (bool): Whether the collection holds records rather than CmdbObjects. Defaults to False
        """
        if not user or not permission:
            return

        operations: list[ScopeOperation] = access_engine().permission_operations(permission)
        scope_criteria: dict[str, Any] = access_engine().record_scope_filter(user, operations) if records \
            else access_engine().scope_filter(user, operations)

        if scope_criteria:
            builder_params.add_criteria(scope_criteria)


    def iterate_query(
        self,
        builder_params: BuilderParameters,
        user: CmdbUser | None = None,
        permission: AccessControlPermission | None = None
    ) -> tuple[list[dict[str, Any]], int]:
        """
        Performs an aggregation on the database, plus a second one for the total document count

        Delegates the data half to ``aggregate_query``; only the count pipeline is run here. Callers
        that discard the total should call ``aggregate_query`` directly instead of ignoring the
        second element of the returned tuple.

        The access control is applied **here**, to the criteria both aggregations read, rather than
        handed down to ``aggregate_query`` - which would restrict the rows and not the total. The
        denied types are therefore resolved once for the pair, and ``aggregate_query`` is called
        without the user and the permission because the rule is already in the query it is given

        Args:
            builder_params (BuilderParameters): Parameters to define the query
            user (CmdbUser | None): The user making the request. Defaults to None
            permission (AccessControlPermission | None): Permission to check. Defaults to None

        Raises:
            BaseManagerIterationError: If either aggregation fails, or the denied types could not be read
                for the access control (the read's own error is wrapped, so a caller handles one error)

        Returns:
            tuple[list[dict[str, Any]], int]: The aggregation results and the total document count
        """
        try:
            self._apply_acl_to_builder_params(builder_params, user, permission,
                                              records=self.collection != OBJECTS_COLLECTION)
        except (BaseManagerGetError, BaseManagerInitError) as err:
            raise BaseManagerIterationError(err) from err

        aggregation_result: list[dict[str, Any]] = self.aggregate_query(builder_params)

        count_query: list[dict[str, Any]] = self.query_builder.count(builder_params.get_criteria())
        count_result: list[dict[str, Any]] = self.aggregate_within_time_limit(
            count_query, builder_params.time_limit_ms,
        )

        total = next(iter(count_result), {}).get('total', 0)

        return aggregation_result, total


    def get_one(self, *args: Any, **kwargs: Any) -> dict[str, Any] | None:
        """
        Retrieves a single document from MongoDB

        Args:
            *args: Positional arguments for the 'find_one' query
            **kwargs: Keyword arguments for the 'find_one' query

        Raises:
            BaseManagerGetError: If the document could not be retrieved

        Returns:
            dict | None: The found document or None if no document matches the query
        """
        try:
            return self.dbm.find_one(self.collection, self.db_name, *args, **kwargs)
        except DocumentGetError as err:
            raise BaseManagerGetError(err) from err


    def find_all(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        """
        Retrieves all documents that match the given criteria using the 'find' method

        Args:
            *args: Positional arguments for the 'find' query
            **kwargs: Keyword arguments for the 'find' query

        Raises:
            BaseManagerGetError: If an error occurs during the find operation

        Returns:
            list[dict[str, Any]]: A list of documents matching the search criteria
        """
        return self.find(*args, **kwargs)


    def find(self, criteria: dict[str, Any] | None = None, **kwargs: Any) -> list[dict[str, Any]]:
        """
        Retrieves documents from this manager's collection that match the given criteria

        Args:
            criteria (dict[str, Any] | None): The filter criteria for the find query. Defaults to None
            **kwargs: Additional keyword arguments for the 'find' operation (projection, sort, limit)

        Read through ``find_all``, which reads the cursor inside the database layer: MongoDB refuses a query (an
        unknown operator, say) only when the cursor is first read, so a cursor read here, outside it, let the driver's
        raw OperationFailure past this method

        Raises:
            BaseManagerGetError: If an error occurs while retrieving documents from the collection

        Returns:
            list[dict[str, Any]]: A list of dictionaries matching the criteria
        """
        try:
            if criteria is None:
                criteria = {}

            return self.dbm.find_all(
                self.collection,
                self.db_name,
                filter=criteria,
                **kwargs
            )
        except DocumentGetError as err:
            raise BaseManagerGetError(err) from err


    def get_one_by(
            self,
            criteria: dict[str, Any],
            collection: str | None = None,
            *,
            projection: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """
        Retrieves a single document defined by the given criteria

        Args:
            criteria (dict[str, Any]): The filter for the document to be retrieved
            collection (str | None): Collection to search; defaults to this manager's collection when None
            projection (dict[str, Any] | None): The keys to read; None reads the whole document. '_id' is left out
                unless the projection names it

        Raises:
            BaseManagerGetError: If an error occurs during the 'find_one_by' operation

        Returns:
            dict | None: The found document, or None if no document matches the criteria
        """
        try:
            target_collection: str = collection or self.collection

            if projection is None:
                return self.dbm.find_one_by(target_collection, self.db_name, criteria)

            return self.dbm.find_one_by(
                target_collection, self.db_name, criteria, projection={'_id': 0, **projection},
            )
        except DocumentGetError as err:
            raise BaseManagerGetError(err) from err


    def get_many(
        self,
        sort: str = 'public_id',
        direction: int = -1,
        limit: int=0,
        projection: dict[str, Any] | None = None,
        *,
        criteria: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Retrieves documents from the database matching the criteria

        Args:
            sort (str): The field to sort the results by. Default is 'public_id'
            direction (int): The sorting direction. 1 for ascending, -1 for descending. Default is -1
            limit (int): The maximum number of documents to retrieve. 0 means no limit (default is 0)
            projection (dict[str, Any] | None): The fields to return, as a MongoDB projection. When
                given it replaces the database layer's default (which only drops `_id`), so a caller
                reading a few keys of a large document does not pay for the rest - remember to
                exclude `_id` explicitly, since MongoDB returns it unless told otherwise
            criteria (dict[str, Any] | None): The MongoDB filter, as one dict - any key and any operator. None
                reads every document. Keyword-only, so a field named like an option (`sort`, `limit`, ...) is still
                a filter field

        Raises:
            BaseManagerGetError: If the retrieval of documents fails

        Returns:
            list[dict]: A list of documents that match the criteria
        """
        try:
            formatted_sort = [(sort, direction)]
            find_options: dict[str, Any] = {} if projection is None else {'projection': projection}

            return self.dbm.find_all(collection=self.collection,
                                     db_name=self.db_name,
                                     limit=limit,
                                     filter=criteria or {},
                                     sort=formatted_sort,
                                     **find_options)
        except DocumentGetError as err:
            raise BaseManagerGetError(err) from err


    def aggregate_all(
            self,
            pipeline: list[dict[str, Any]],
            collection: str | None = None,
            **kwargs: Any) -> list[dict[str, Any]]:
        """
        Runs an aggregation and reads every result inside the database layer

        No cursor is handed back: a failure on a later batch is a BaseManagerIterationError like one on the first,
        not a raw driver error escaping from the caller's loop

        Args:
            pipeline (list[dict[str, Any]]): The aggregation stages
            collection (str | None): The collection to aggregate; this manager's own when None
            **kwargs: Further aggregation options (e.g. ``allowDiskUse``)

        Raises:
            BaseManagerIterationError: If the aggregation failed

        Returns:
            list[dict[str, Any]]: Every result of the aggregation
        """
        try:
            return self.dbm.aggregate_all(collection or self.collection, self.db_name, pipeline, **kwargs)
        except DocumentAggregationError as err:
            raise BaseManagerIterationError(err) from err


    def aggregate_within_time_limit(
            self,
            pipeline: list[dict[str, Any]],
            time_limit_ms: int,
            *,
            collection: str | None = None,
            **kwargs: Any) -> list[dict[str, Any]]:
        """
        Runs an aggregation on the collection under a server-side time budget and reads every result

        For an aggregation a client shapes, and for a server-built one whose per-document work grows with the data:
        past the budget the server stops it - every batch of it, a later one included - instead of it running until
        the driver's socket timeout, which stops only the command in flight and leaves a later batch computing

        Args:
            pipeline (list[dict[str, Any]]): The aggregation stages
            time_limit_ms (int): The server-side time budget, in milliseconds
            collection (str | None): The collection to aggregate; this manager's own when None. Keyword only
            **kwargs: Further aggregation options (e.g. ``allowDiskUse``)

        Raises:
            BaseManagerIterationError: If the aggregation failed - wrapping a DocumentQueryTimeLimitError when
                it ran past its time budget

        Returns:
            list[dict[str, Any]]: Every result of the aggregation
        """
        try:
            return self.dbm.aggregate_within_time_limit(
                collection or self.collection, self.db_name, pipeline, time_limit_ms, **kwargs,
            )
        except DocumentAggregationError as err:
            raise BaseManagerIterationError(err) from err


    def count_documents(self, criteria: dict[str, Any] | None = None, limit: int | None = None) -> int:
        """
        Counts the number of documents in a collection based on the given filter

        Args:
            criteria (dict[str, Any] | None): Filter selecting documents to count. Defaults to None
            limit (int | None): Stop counting after this many matches; ``limit=1`` turns the count
                into an existence check the server can short-circuit. Defaults to None (count all)

        Raises:
            BaseManagerGetError: If an error occurs during the 'count' operation

        Returns:
            int: The number of documents that match the given criteria, capped at 'limit' when given
        """
        try:
            return self.dbm.count(self.collection, self.db_name, criteria, limit)
        except DocumentGetError as err:
            raise BaseManagerGetError(err) from err

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

    def update(
        self,
        criteria: dict[str, Any],
        data: dict[str, Any],
        *args: Any,
        collection: str | None = None,
        **kwargs: Any
    ) -> UpdateResult:
        """
        Updates the document(s) in the collection matching the given criteria

        Args:
            criteria (dict[str, Any]): The filter selecting the document(s) to update
            data (dict[str, Any]): Field values, wrapped in `$set`, or an update document of operators,
                sent as it is
            *args: Additional positional arguments passed to the update operation
            collection (str | None): Collection to update; defaults to this manager's collection when None
            **kwargs: Additional keyword arguments passed to the update operation

        Raises:
            BaseManagerUpdateError: If an error occurs during the update operation

        Returns:
            UpdateResult: The outcome of the update, including the matched and modified counts
        """
        try:
            target_collection = collection or self.collection

            return self.dbm.update(target_collection, self.db_name, criteria, data, *args, **kwargs)
        except DocumentUpdateError as err:
            raise BaseManagerUpdateError(err) from err


    def replace(self, public_id: int, document: dict[str, Any]) -> UpdateResult:
        """
        Replaces the document with this public_id entirely - see ``MongoDatabaseManager.replace``

        Args:
            public_id (int): public_id of the document to replace
            document (dict[str, Any]): The document to store in its place

        Raises:
            BaseManagerUpdateError: If the document could not be replaced

        Returns:
            UpdateResult: The outcome of the replace
        """
        try:
            return self.dbm.replace(self.collection, self.db_name, {PUBLIC_ID_FIELD: public_id}, document)
        except DocumentUpdateError as err:
            raise BaseManagerUpdateError(err) from err


    def upsert(
        self,
        criteria: dict[str, Any],
        data: dict[str, Any],
        collection: str | None = None,
    ) -> UpdateResult:
        """
        Inserts or updates a single document matched by arbitrary criteria

        Sets the matched document's fields from `data`; if nothing matches, inserts a new document
        carrying both the criteria keys and `data`. The match is by arbitrary criteria (not tied to
        `public_id`), so this supports `_id`-keyed singletons

        Args:
            criteria (dict[str, Any]): The filter selecting the document to upsert
            data (dict[str, Any]): The fields to set on the matched (or newly inserted) document
            collection (str | None): Collection to upsert into; defaults to this manager's
                collection when None

        Raises:
            BaseManagerUpdateError: If an error occurs during the upsert operation

        Returns:
            UpdateResult: The outcome of the upsert (matched / modified / upserted info)
        """
        try:
            target_collection = collection if collection else self.collection

            return self.dbm.upsert(target_collection, self.db_name, criteria, data)
        except DocumentUpdateError as err:
            raise BaseManagerUpdateError(err) from err


    def update_many(
            self,
            criteria: dict[str, Any],
            update: dict[str, Any],
            add_to_set: bool = False,
            *,
            collection: str | None = None,
    ) -> UpdateResult:
        """
        Sets fields - or adds array members - on every document of a collection matching the filter

        ``update`` holds field values, not operators. An update that brings its own operators, or is a
        pipeline, goes to ``update_many_raw``. ``collection`` names another collection of the manager's database
        (a cascade into the documents referencing this manager's entity); it defaults to the manager's own

        Args:
            criteria (dict[str, Any]): Filter selecting the documents to update
            update (dict[str, Any]): The field values to set, or the array members to add
            add_to_set (bool): If True, `update` is applied with `$addToSet` - each value is added to its
                array unless already there; if False, with `$set`. Defaults to False
            collection (str | None): The collection to update, None for the manager's own. Defaults to None

        Raises:
            BaseManagerUpdateError: If the update operation fails. A lost connection or a lock timeout passes
                unwrapped as the database layer's transient error

        Returns:
            UpdateResult: The result of the update operation, containing metadata about the operation's success
        """
        try:
            return self.dbm.update_many(collection or self.collection, self.db_name, criteria, update, add_to_set)
        except DocumentUpdateError as err:
            raise BaseManagerUpdateError(err) from err


    def update_many_pull(self, criteria: dict[str, Any], update: dict[str, Any]) -> UpdateResult:
        """
        Removes array elements from documents matching the filter using a `$pull` update

        A `$pull` built from `update` and sent through `update_many_raw`: `criteria={'types_filter': 5}` with
        `update={'types_filter': 5}` removes 5 from the `types_filter` array of every matching document

        Args:
            criteria (dict[str, Any]): Filter selecting the documents to update
            update (dict[str, Any]): The `$pull` specification of the elements to remove

        Raises:
            BaseManagerUpdateError: If the update operation fails

        Returns:
            UpdateResult: The outcome of the update, including the matched and modified counts
        """
        try:
            return self.dbm.update_many_raw(
                collection=self.collection, db_name=self.db_name, filter_query=criteria, update={'$pull': update},
            )
        except DocumentUpdateError as err:
            raise BaseManagerUpdateError(err) from err


    def update_many_raw(
        self,
        filter_query: dict[str, Any],
        update: dict[str, Any] | list[dict[str, Any]],
        array_filters: list[dict[str, Any]] | None = None,
        *,
        collection: str | None = None,
    ) -> UpdateResult:
        """
        Updates multiple documents of a collection using a raw update spec, with optional array filters

        The update is passed through unchanged: it carries its own operators, or is an aggregation pipeline
        (a list of stages); array_filters supply the identifiers for positional `$[<identifier>]` updates.
        ``collection`` names another collection of the manager's database; it defaults to the manager's own

        Args:
            filter_query (dict[str, Any]): Filter selecting the documents to update
            update (dict[str, Any] | list[dict[str, Any]]): The raw update document (its own operators), or a
                pipeline
            array_filters (list[dict[str, Any]] | None): Array filters for positional updates. Defaults to None
            collection (str | None): The collection to update, None for the manager's own. Defaults to None

        Raises:
            BaseManagerUpdateError: If the update operation fails. A lost connection or a lock timeout passes
                unwrapped as the database layer's transient error

        Returns:
            UpdateResult: The outcome of the update, including the matched and modified counts
        """
        try:
            return self.dbm.update_many_raw(
                collection=collection or self.collection,
                db_name=self.db_name,
                filter_query=filter_query,
                update=update,
                array_filters=array_filters,
            )
        except DocumentUpdateError as err:
            raise BaseManagerUpdateError(err) from err


    def bulk_write(self, operations: list[Any], *, collection: str | None = None) -> int:
        """
        Performs a bulk write on a collection of the manager's database

        ``collection`` names another collection of the manager's database (a follow-up rewrite of the documents
        referencing this manager's entity); it defaults to the manager's own

        Args:
            operations (list[Any]): The pymongo operations (``UpdateOne``, ``DeleteOne``, ...)
            collection (str | None): The collection to write, None for the manager's own. Defaults to None

        Raises:
            BaseManagerUpdateError: If the bulk write fails; the message names the collection written. A lost
                connection or a lock timeout passes unwrapped as the database layer's transient error

        Returns:
            int: How many documents the operations modified
        """
        target: str = collection or self.collection

        try:
            return self.dbm.bulk_write(target, self.db_name, operations)
        except DocumentInsertError as err:
            raise BaseManagerUpdateError(f"Bulk write failed in collection '{target}': {err}") from err

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

    def delete(self, criteria: dict[str, Any], collection: str | None = None) -> bool:
        """
        Deletes a document from the collection that matches the given criteria

        Args:
            criteria (dict[str, Any]): Filter selecting the document to delete
            collection (str | None): Collection to delete from; defaults to this manager's
                collection when None

        Raises:
            BaseManagerDeleteError: If the deletion operation fails

        Returns:
            bool: True if the deletion was acknowledged, otherwise False
        """
        try:
            target_collection = collection or self.collection

            result = self.dbm.delete(target_collection, self.db_name, criteria)

            return result.acknowledged and result.deleted_count > 0
        except DocumentDeleteError as err:
            raise BaseManagerDeleteError(err) from err


    def find_one_and_delete(self, criteria: dict[str, Any]) -> dict[str, Any] | None:
        """
        Deletes the first document of this manager's collection matching the criteria, answering it

        Atomic: the document answered is the one this call deleted, so a caller recording what it removed
        records nothing another writer removed in the meantime

        Args:
            criteria (dict[str, Any]): Filter selecting the document to delete

        Raises:
            BaseManagerDeleteError: If the deletion operation fails

        Returns:
            dict[str, Any] | None: The deleted document (without `_id`), or None when nothing matched
        """
        try:
            return self.dbm.find_one_and_delete(self.collection, self.db_name, criteria)
        except DocumentDeleteError as err:
            raise BaseManagerDeleteError(err) from err


    def delete_many(self, filter_query: dict[str, Any]) -> DeleteResult:
        """
        Deletes every document of the collection matching the filter

        The filter is handed to MongoDB as it is, so any key and any operator - a top-level ``$or`` included -
        works. **An empty filter is refused**: ``{}`` matches every document, so a filter that came out empty
        would delete the whole collection. A deliberate full delete names itself:
        ``delete_many_from_other_collection(self.collection, {}, delete_all=True)``

        Args:
            filter_query (dict[str, Any]): The MongoDB filter selecting the documents to delete

        Raises:
            BaseManagerDeleteError: If the filter is empty (nothing is deleted) or the deletion fails

        Returns:
            DeleteResult: The outcome of the delete, including the deleted document count
        """
        if not filter_query:
            raise BaseManagerDeleteError(EMPTY_DELETE_FILTER_MSG.format(collection=self.collection))

        try:
            return self.dbm.delete_many_raw(collection=self.collection, db_name=self.db_name, filter_query=filter_query)
        except DocumentDeleteError as err:
            raise BaseManagerDeleteError(err) from err
