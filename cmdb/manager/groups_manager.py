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
This module contains the implementation of the GroupsManager
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database import MongoDatabaseManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.generic_manager import GenericManager

from cmdb.models.right_model.all_rights import ALL_RIGHTS_FLAT, ALL_RIGHT_NAMES
from cmdb.models.right_model.base_right import BaseRight
from cmdb.models.group_model import CmdbUserGroup, protected_group_ids
from cmdb.framework.results import IterationResult

from cmdb.errors.manager import BaseManagerGetError, BaseManagerIterationError
from cmdb.errors.manager.groups_manager import (
    GROUPS_MANAGER_ERRORS,
    GroupsManagerInsertError,
    GroupsManagerGetError,
    GroupsManagerIterationError,
    GroupsManagerDeleteError,
)
from cmdb.errors.models.cmdb_user_group import CmdbUserGroupInitFromDataError, CmdbUserGroupToJsonError
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# Document field carrying the CmdbUserGroup identity (pinned on update so a payload can never rewrite it)
PUBLIC_ID_FIELD: str = 'public_id'

# -------------------------------------------------------------------------------------------------------------------- #
#                                                 GroupsManager - CLASS                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class GroupsManager(GenericManager):
    """
    Manages CmdbUserGroup documents on top of GenericManager

    Keeps the named public API (``insert_group`` / ``get_group`` / ``group_exists`` / ``iterate`` /
    ``update_group`` / ``delete_group``) used by the existing route + bootstrap call sites. Insert serialises a
    model with ``insert_mode=True`` (rights as name strings) and then takes the generic insert path; the reads
    (``get_group``, ``iterate``) and the write hydration build every model through ``_build_group``, which feeds
    the shared ``self.rights`` to ``CmdbUserGroup.from_data``; delete keeps the admin / user-group guard

    Extends: GenericManager
    """
    def __init__(self, dbm: MongoDatabaseManager | None = None, database: str | None = None) -> None:
        """
        Set the database connection for the GroupsManager and hold the flat right tree and its names

        Both are the catalogue flattened once at import (``ALL_RIGHTS_FLAT`` / ``ALL_RIGHT_NAMES``), shared
        rather than rebuilt: a GroupsManager is built on every protected request. ``right_names`` is the set
        of every name the right tree knows - what a group's ``rights`` may carry. Nothing here can fail

        Args:
            dbm (MongoDatabaseManager): Database interaction manager
            database (str): Name of the database to which the ``dbm`` should connect. Used whenever it is
                given, in every mode - pass one only in cloud mode (``ManagerProvider`` does)
        """
        super().__init__(dbm, CmdbUserGroup, GROUPS_MANAGER_ERRORS, database)

        self.rights: list[BaseRight] = ALL_RIGHTS_FLAT
        self.right_names: frozenset[str] = ALL_RIGHT_NAMES

# --------------------------------------------------- CRUD - CREATE -------------------------------------------------- #

    def insert_group(self, group: CmdbUserGroup | dict[str, Any]) -> int:
        """
        Insert a single CmdbUserGroup into the database

        A model instance is serialised here with ``insert_mode=True`` - its rights as a list of name strings
        rather than full BaseRight dicts - and the document then takes the generic insert path
        (``insert_item``), so it is normalised like every other raw document a GenericManager writes

        Args:
            group (CmdbUserGroup | dict[str, Any]): Raw dict or model instance of the CmdbUserGroup to create

        Raises:
            GroupsManagerInsertError: When the CmdbUserGroup could not be serialised or inserted. The two
                TRANSIENT_DATABASE_ERRORS and any programming error propagate unwrapped

        Returns:
            int: The public_id of the inserted CmdbUserGroup
        """
        if isinstance(group, CmdbUserGroup):
            try:
                group = CmdbUserGroup.to_json(group, True)
            except CmdbUserGroupToJsonError as err:
                LOGGER.error("[insert_group] CmdbUserGroupToJsonError: %s", err)
                raise GroupsManagerInsertError(err) from err

        return self.insert_item(group)

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

    def _build_group(self, document: dict[str, Any]) -> CmdbUserGroup:
        """
        Builds a CmdbUserGroup from a stored document, its right names resolved through the cached right tree

        The one place a stored group becomes a model, so the single read, the list and the write hydration
        cannot resolve the rights differently

        Args:
            document (dict[str, Any]): A stored CmdbUserGroup document, or a validated payload

        Raises:
            CmdbUserGroupInitFromDataError: When the document cannot be read as a CmdbUserGroup

        Returns:
            CmdbUserGroup: The group, holding the rights of the tree its document names
        """
        return CmdbUserGroup.from_data(document, self.rights)


    def get_group(self, public_id: int) -> CmdbUserGroup | None:
        """
        Get a single CmdbUserGroup by its public_id

        Reuses the generic ``get_item`` for the raw fetch (and its error wrapping), then builds the model
        with ``_build_group``, which resolves the right names through the cached right tree

        Args:
            public_id (int): public_id of the CmdbUserGroup

        Raises:
            GroupsManagerGetError: When the requested CmdbUserGroup could not be retrieved, or its stored
                document cannot be read as a CmdbUserGroup

        Returns:
            CmdbUserGroup | None: The requested CmdbUserGroup, or None if no group has that id
        """
        requested_group = self.get_item(public_id, as_dict=True)

        if not requested_group:
            return None

        try:
            return self._build_group(requested_group)
        except CmdbUserGroupInitFromDataError as err:
            LOGGER.error("[get_group] CmdbUserGroupInitFromDataError: %s", err)
            raise GroupsManagerGetError(err) from err


    def get_groups(self, public_ids: list[int]) -> list[CmdbUserGroup]:
        """
        The CmdbUserGroups of the given public_ids - one ``$in`` read for all of them

        An id no group carries is left out; an empty selection reads nothing

        Args:
            public_ids (list[int]): public_ids of the CmdbUserGroups

        Raises:
            GroupsManagerGetError: When the groups could not be read, or a stored document cannot be read as a
                CmdbUserGroup

        Returns:
            list[CmdbUserGroup]: The groups found, ordered by public_id
        """
        if not public_ids:
            return []

        try:
            documents: list[dict[str, Any]] = self.find(
                criteria={CmdbUserGroup.PUBLIC_ID_KEY: {'$in': list(public_ids)}},
                sort=[(CmdbUserGroup.PUBLIC_ID_KEY, CmdbUserGroup.DAO_ASCENDING)],
            )

            return [self._build_group(document) for document in documents]
        except BaseManagerGetError as err:
            LOGGER.error("[get_groups] BaseManagerGetError: %s", err)
            raise GroupsManagerGetError(err) from err
        except CmdbUserGroupInitFromDataError as err:
            LOGGER.error("[get_groups] CmdbUserGroupInitFromDataError: %s", err)
            raise GroupsManagerGetError(err) from err


    def iterate(self, builder_params: BuilderParameters) -> IterationResult[CmdbUserGroup]:
        """
        Retrieve multiple CmdbUserGroups, each with its rights resolved like the single read

        Runs the generic query (``iterate_query``) and builds every row with ``_build_group``. The generic
        ``iterate_items`` cannot be used: it builds each model with the document alone, and a group read
        without the right tree holds no rights

        Args:
            builder_params (BuilderParameters): Filter, sort and pagination parameters

        Raises:
            GroupsManagerIterationError: When the query failed or a row could not be read as a CmdbUserGroup

        Returns:
            IterationResult[CmdbUserGroup]: The CmdbUserGroups matching the filter, with the total count
        """
        try:
            documents, total = self.iterate_query(builder_params)

            return IterationResult([self._build_group(document) for document in documents], total)
        except (BaseManagerIterationError, CmdbUserGroupInitFromDataError) as err:
            LOGGER.error("[iterate] %s: %s", type(err).__name__, err)
            raise GroupsManagerIterationError(err) from err

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

    def hydrate_group(self, data: dict[str, Any]) -> CmdbUserGroup:
        """
        Builds the CmdbUserGroup an update writes from a validated payload

        Resolves the submitted right names through the manager's cached right tree (``self.rights``), so the
        model holds each known right once, in tree order. ``update_group`` stores it with its rights as name
        strings - the form ``canonical_right_names`` produces for a create - and ``CmdbUserGroup.to_json``
        answers it with full right dicts, the shape every group read answers

        Args:
            data (dict[str, Any]): Raw CmdbUserGroup payload (e.g. a validated request body)

        Returns:
            CmdbUserGroup: The group the payload describes, its rights resolved through the tree
        """
        return self._build_group(data)


    def group_exists(self, public_id: int) -> bool:
        """
        Reports whether a CmdbUserGroup with the given public_id exists

        Reads only the id (``find_existing_public_ids``): a caller that needs no more than the answer does
        not load the document or resolve its rights through the right tree

        Args:
            public_id (int): public_id of the CmdbUserGroup

        Raises:
            GroupsManagerGetError: When the lookup failed

        Returns:
            bool: True if a group with that public_id exists
        """
        return public_id in self.find_existing_public_ids([public_id])


    def canonical_right_names(self, right_names: list[str]) -> list[str]:
        """
        The stored form of a ``rights`` list: each known name once, in the order of the right tree

        The same list an update stores (``hydrate_group`` builds the model, ``update_group`` stores its rights
        as these names), so both write routes store one form. A create needs it without building the model,
        which cannot exist before its public_id is drawn

        Args:
            right_names (list[str]): The submitted right names

        Returns:
            list[str]: The known names among them, each once, in tree order
        """
        submitted: set[str] = set(right_names)

        return [right.name for right in self.rights if right.name in submitted]


    def update_group(self, public_id: int, group: CmdbUserGroup | dict[str, Any]) -> None:
        """
        Update an existing CmdbUserGroup via the generic update path

        A model instance is serialized with ``insert_mode=True`` (rights stored as name strings,
        matching how groups are persisted on insert). The document identity is pinned to
        ``public_id`` so a payload ``public_id`` can never rewrite the stored id. Updating an id
        that does not exist is a no-op (the underlying update does not upsert)

        Args:
            public_id (int): public_id of the CmdbUserGroup which should be updated
            group (CmdbUserGroup | dict[str, Any]): New data for the CmdbUserGroup

        Raises:
            GroupsManagerUpdateError: When the update operation failed
        """
        if isinstance(group, CmdbUserGroup):
            group = CmdbUserGroup.to_json(group, True)

        # Pin the identity: a payload public_id can never rewrite the document's id
        group[PUBLIC_ID_FIELD] = public_id

        self.update_item(public_id, group)

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

    def is_protected_group(self, public_id: int, *, cloud_mode: bool) -> bool:
        """
        Check whether a CmdbUserGroup is a protected bootstrap group that must not be deleted

        The administrator group is protected everywhere, the default user group in every cloud build only (see
        ``protected_group_ids``). Call sites can use this to refuse a deletion *before* performing any side effects
        (e.g. redistributing the group's users), so a rejected delete leaves no partial mutation behind

        Args:
            public_id (int): public_id of the CmdbUserGroup to check
            cloud_mode (bool): Whether the application runs as a cloud build

        Returns:
            bool: True if the group is protected and may not be deleted
        """
        return public_id in protected_group_ids(cloud_mode)


    def delete_group(self, public_id: int, *, cloud_mode: bool) -> bool:
        """
        Delete an existing CmdbUserGroup by its public_id

        Refuses to delete a protected bootstrap group (see ``is_protected_group``); for any other id the deletion is
        delegated to the generic delete path

        Args:
            public_id (int): public_id of the CmdbUserGroup which should be deleted
            cloud_mode (bool): Whether the application runs as a cloud build

        Raises:
            GroupsManagerDeleteError: When the target id is protected, or the delete operation failed

        Returns:
            bool: True if a document was actually removed, False otherwise
        """
        if self.is_protected_group(public_id, cloud_mode=cloud_mode):
            raise GroupsManagerDeleteError(f'Deletion of Group with ID: {public_id} is not allowed!')

        return self.delete_item(public_id)
