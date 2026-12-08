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
REST API routes for CmdbCategory CRUD

Blueprint ``categories_blueprint`` is mounted at ``/rest/categories`` (see
``init_rest_api.py``). Endpoints exposed:

    POST   /                  insert_cmdb_category
    GET    /                  get_cmdb_categories      (supports ``?view=tree``)
    GET    /<public_id>       get_cmdb_category
    PUT    /<public_id>       update_cmdb_category
    PATCH  /<public_id>       update_cmdb_category
    DELETE /<public_id>       delete_cmdb_category

All routes require authentication (JWT or ``x-api-key`` in cloud mode), ApiLevel.ADMIN,
and the per-route ``base.framework.category.*`` right. Manager-layer errors are translated
to HTTP 400 (business rules, failed writes, a malformed client query) or HTTP 500 (a failed read, unexpected)
following the codebase convention - 409 is not used here.
"""
from logging import Logger, getLogger
from typing import Any
from datetime import datetime, timezone

from flask import request, abort
from werkzeug import Response

from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager import CategoriesManager

from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_operations_helper import (
    tree_types,
    with_allowed_operations,
)
from cmdb.models.category_model import CategoryKey, CmdbCategory, CategoryTree
from cmdb.framework.results import IterationResult
from cmdb.class_schema.write_schema_helper import build_write_schema
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    abort_if_too_large,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.rest_api.responses import (
    DeleteSingleResponse,
    UpdateSingleResponse,
    InsertSingleResponse,
    GetMultiResponse,
    GetSingleResponse,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_categories.categories_constants import (
    CATEGORY_VIEW_PARAM,
    CategoryListView,
    CategoryRight,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_categories.categories_helper import (
    usable_category_types,
)

from cmdb.errors.manager.categories_manager import (
    CategoriesManagerInsertError,
    CategoriesManagerGetError,
    CategoriesManagerUpdateError,
    CategoriesManagerDeleteError,
    CategoriesManagerIterationError,
    CategoriesManagerTreeInitError,
)
from cmdb.interface.rest_api.routes.routes_helper import request_wants_body, pin_public_id
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

categories_blueprint = APIBlueprint('categories', __name__)

# ---------------------------------------------------- CRUD-CREATE --------------------------------------------------- #

@categories_blueprint.route('/', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@categories_blueprint.protect(auth=True, right=CategoryRight.ADD.value)
@categories_blueprint.validate(build_write_schema(CmdbCategory.SCHEMA))
@handle_route_errors("while inserting the Category into the database")
def insert_cmdb_category(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    POST ``/rest/categories/`` - insert a CmdbCategory

    Payload is validated against ``CmdbCategory.SCHEMA`` before this function runs. A
    ``creation_time`` (UTC now) is stamped on the dict if the caller did not supply one.
    A supplied ``parent`` must reference an existing CmdbCategory (400 otherwise) so a
    typo cannot create a category that silently never appears in the tree. Of the ``types``
    list, an id no CmdbType carries and a CmdbType another category holds are dropped. The persisted
    document is re-read from the database and returned so that any server-side defaults
    are reflected in the response.

    Required right: ``base.framework.category.add``. Required API level: ``ApiLevel.ADMIN``.

    Args:
        data (dict[str, Any]): Validated CmdbCategory payload (shape: ``CmdbCategory.SCHEMA``)
        request_user (CmdbUser): Authenticated requester, injected by ``@insert_request_user``

    Raises:
        HTTPException: 400 when the parent reference is invalid, when ``types`` holds a non-id or
            an id twice, when the manager rejects
            the insert (``CategoriesManagerInsertError``) or the post-insert read
            (``CategoriesManagerGetError``)
        HTTPException: 404 when the inserted CmdbCategory cannot be retrieved afterwards
        HTTPException: 500 on any unexpected error

    Returns:
        Response: ``InsertSingleResponse`` containing the persisted CmdbCategory dict and
            its assigned public_id
    """
    try:
        categories_manager: CategoriesManager = ManagerProvider.get_manager(
            ManagerType.CATEGORIES,
            request_user
        )

        data.setdefault(CategoryKey.CREATION_TIME, datetime.now(timezone.utc))

        rejection: str | None = categories_manager.validate_parent_assignment(
            None, data.get(CategoryKey.PARENT),
        )

        if rejection:
            abort(400, rejection)

        # Every type named once; unknown types and types of another category are dropped
        data[CategoryKey.TYPES] = usable_category_types(categories_manager, data.get(CategoryKey.TYPES), None)

        result_id: int = categories_manager.insert_category(data)

        created_category: dict[str, Any] | None = categories_manager.get_category(result_id)

        if not created_category:
            abort(404, "Could not retrieve the created Category from the database!")

        return InsertSingleResponse(created_category, result_id).make_response()
    except CategoriesManagerInsertError as err:
        abort_if_too_large(err)
        LOGGER.error("[insert_cmdb_category] %s", err, exc_info=True)
        abort(400, "Failed to insert the new Category in the database!")
    except CategoriesManagerGetError as err:
        LOGGER.error("[insert_cmdb_category] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the created Category from the database!")

# ---------------------------------------------------- CRUD - READ --------------------------------------------------- #

@categories_blueprint.route('/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@categories_blueprint.protect(auth=True, right=CategoryRight.VIEW.value)
@categories_blueprint.parse_collection_parameters(view=CategoryListView.LIST.value)
@handle_route_errors("while retrieving Categories from the database")
def get_cmdb_categories(params: CollectionParameters, request_user: CmdbUser) -> Response:
    """
    GET/HEAD ``/rest/categories/`` - list CmdbCategories (flat list or tree)

    When ``params.optional['view'] == CategoryListView.TREE`` the response is a
    ``CategoryTree`` built from every CmdbCategory + every CmdbType the caller's groups may view under
    their access rules (un-paginated); a hidden type is left out of its category. For
    any other view the standard paginated, filtered, sorted listing pipeline is used via
    ``CategoriesManager.iterate``.

    Required right: ``base.framework.category.view``. Required API level: ``ApiLevel.ADMIN``.

    Args:
        params (CollectionParameters): Filter, sort and pagination parameters parsed from the
            query string by ``@parse_collection_parameters(view='list')``
        request_user (CmdbUser): Authenticated requester, injected by ``@insert_request_user``

    Raises:
        HTTPException: 400 when the iteration pipeline fails
            (``CategoriesManagerIterationError``)
        HTTPException: 503 when either view's query ran past its time budget
        HTTPException: 500 when tree composition fails
            (``CategoriesManagerTreeInitError``) or on any unexpected error

    Returns:
        Response: ``GetMultiResponse`` - paginated for the flat list view, un-paginated for
            ``view=tree`` (the tree is returned as a whole)
    """
    try:
        categories_manager: CategoriesManager = ManagerProvider.get_manager(
            ManagerType.CATEGORIES,
            request_user
        )

        body: bool = request_wants_body()

        if params.optional[CATEGORY_VIEW_PARAM] == CategoryListView.TREE:
            tree: CategoryTree = categories_manager.get_tree(request_user)
            tree_json: list[dict[str, Any]] = CategoryTree.to_json(tree)
            tree_type_documents: list[dict[str, Any]] = tree_types(tree_json)
            with_allowed_operations(tree_type_documents, request_user)
            api_response = GetMultiResponse(
                tree_json,
                len(tree),
                params,
                request.url,
                body
            )

            return api_response.make_response(pagination=False)

        # if view is not 'tree'
        builder_params = BuilderParameters(**CollectionParameters.get_builder_params(params))

        iteration_result: IterationResult[CmdbCategory] = categories_manager.iterate(builder_params)
        category_list: list[dict[str, Any]] = [CmdbCategory.to_json(category) for category in iteration_result.results]

        api_response = GetMultiResponse(
            category_list,
            iteration_result.total,
            params,
            request.url,
            body
        )

        return api_response.make_response()
    except CategoriesManagerIterationError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_cmdb_categories] %s", err, exc_info=True)
        abort_on_iteration_error(err, "Could not retrieve Categories from database!")
    except CategoriesManagerTreeInitError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_cmdb_categories] %s", err, exc_info=True)
        abort(500, "Failed to place the Categories into a tree structure!")


@categories_blueprint.route('/<int:public_id>', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@categories_blueprint.protect(auth=True, right=CategoryRight.VIEW.value)
@handle_route_errors("while retrieving the Category with ID:{public_id}")
def get_cmdb_category(public_id: int, request_user: CmdbUser) -> Response:
    """
    GET/HEAD ``/rest/categories/<public_id>`` - retrieve a single CmdbCategory

    Returns the raw category document (not the model instance). HEAD requests share the
    same handler and answer without a payload: ``request_wants_body()`` is False for them, so
    ``GetSingleResponse`` sends the status and the headers only (and builds no payload at all).

    Required right: ``base.framework.category.view``. Required API level: ``ApiLevel.ADMIN``.

    Args:
        public_id (int): public_id of the CmdbCategory to retrieve
        request_user (CmdbUser): Authenticated requester, injected by ``@insert_request_user``

    Raises:
        HTTPException: 404 when no CmdbCategory with that public_id exists
        HTTPException: 400 when the read fails (``CategoriesManagerGetError``)
        HTTPException: 500 on any unexpected error

    Returns:
        Response: ``GetSingleResponse`` containing the CmdbCategory document
    """
    try:
        categories_manager: CategoriesManager = ManagerProvider.get_manager(
            ManagerType.CATEGORIES,
            request_user
        )

        requested_category: dict[str, Any] | None = categories_manager.get_category(public_id)

        if not requested_category:
            abort(404, f"The Category with ID:{public_id} was not found!")

        body: bool = request_wants_body()

        return GetSingleResponse(requested_category, body=body).make_response()
    except CategoriesManagerGetError as err:
        LOGGER.error("[get_cmdb_category] %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the requested Category with ID:{public_id} from the database!")

# --------------------------------------------------- CRUD - UPDATE -------------------------------------------------- #

@categories_blueprint.route('/<int:public_id>', methods=['PUT', 'PATCH'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@categories_blueprint.protect(auth=True, right=CategoryRight.EDIT.value)
@categories_blueprint.validate(build_write_schema(CmdbCategory.SCHEMA))
@handle_route_errors("while updating the Category with ID:{public_id}")
def update_cmdb_category(public_id: int, data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    PUT/PATCH ``/rest/categories/<public_id>`` - update a CmdbCategory

    The target is first read to confirm existence (404 otherwise), then the payload is
    handed to ``update_category``. Payload is validated against ``CmdbCategory.SCHEMA``
    by the blueprint decorator before this function runs. Two server-side guards run
    before the write:

    - The payload's ``public_id`` is pinned to the URL's public_id - a body carrying a
      different id can therefore never rewrite the document's identity.
    - A supplied ``parent`` must reference an existing CmdbCategory, must not be the
      category itself, and must not close an ancestor cycle (A -> B -> A); any violation
      aborts 400 before the database is touched. A stored self-parent / cycle would
      otherwise corrupt the tree view.

    Of the ``types`` list, an id no CmdbType carries and a CmdbType another category holds are
    dropped, not refused, so a category still naming a deleted type can be saved again.

    Required right: ``base.framework.category.edit``. Required API level: ``ApiLevel.ADMIN``.

    Args:
        public_id (int): public_id of the CmdbCategory which should be updated
        data (dict[str, Any]): Validated CmdbCategory payload (shape: ``CmdbCategory.SCHEMA``)
        request_user (CmdbUser): Authenticated requester, injected by ``@insert_request_user``

    Raises:
        HTTPException: 404 when no CmdbCategory with that public_id exists
        HTTPException: 400 when the parent assignment is invalid (missing parent,
            self-parent, ancestor cycle), when ``types`` holds a non-id or an id twice, when the
            pre-read fails
            (``CategoriesManagerGetError``) or the write fails
            (``CategoriesManagerUpdateError``)
        HTTPException: 500 on any unexpected error

    Returns:
        Response: ``UpdateSingleResponse`` containing the re-read CmdbCategory document so
            any server-side normalization is reflected in the response
    """
    try:
        categories_manager: CategoriesManager = ManagerProvider.get_manager(
            ManagerType.CATEGORIES,
            request_user
        )

        to_update_category: dict[str, Any] | None = categories_manager.get_category(public_id)

        if not to_update_category:
            abort(404, f"The Category with ID:{public_id} was not found!")
        pin_public_id(data, public_id)

        rejection: str | None = categories_manager.validate_parent_assignment(
            public_id, data.get(CategoryKey.PARENT),
        )

        if rejection:
            abort(400, rejection)

        # Every type named once; unknown types and types of another category are dropped (its own are kept)
        data[CategoryKey.TYPES] = usable_category_types(categories_manager, data.get(CategoryKey.TYPES), public_id)

        categories_manager.update_category(public_id, data)

        updated_category: dict[str, Any] | None = categories_manager.get_category(public_id)

        return UpdateSingleResponse(updated_category).make_response()
    except CategoriesManagerGetError as err:
        LOGGER.error("[update_cmdb_category] %s", err, exc_info=True)
        abort_on_manager_error(err, f"Failed to retrieve the requested Category with ID:{public_id} from the database!")
    except CategoriesManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[update_cmdb_category] %s", err, exc_info=True)
        abort(400, f"Failed to update the Category with ID:{public_id}!")

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@categories_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@categories_blueprint.protect(auth=True, right=CategoryRight.DELETE.value)
@handle_route_errors("while deleting the Category with ID: {public_id}")
def delete_cmdb_category(public_id: int, request_user: CmdbUser) -> Response:
    """
    DELETE ``/rest/categories/<public_id>`` - detach children, then delete the CmdbCategory

    Two-step operation, executed in order:

    1. ``remove_category_as_parent(public_id)`` nulls the ``parent`` field on every
       CmdbCategory that referenced this one as a parent.
    2. ``delete_category(public_id)`` removes the CmdbCategory document.

    The two steps are NOT transactional, but the order is chosen so that any failure in
    step 1 leaves the database untouched; only a failure in step 2 after step 1 succeeded
    can leave the database in a partial state (children detached, parent still present).

    Required right: ``base.framework.category.delete``. Required API level: ``ApiLevel.ADMIN``.

    Args:
        public_id (int): public_id of the CmdbCategory which should be deleted
        request_user (CmdbUser): Authenticated requester, injected by ``@insert_request_user``

    Raises:
        HTTPException: 404 when no CmdbCategory with that public_id exists
        HTTPException: 400 when the pre-read fails (``CategoriesManagerGetError``) or when
            step 1 fails (``CategoriesManagerUpdateError``); no DB change has happened yet
        HTTPException: 500 when step 2 fails (``CategoriesManagerDeleteError``) after step
            1 succeeded - children are already detached but the parent still exists - or
            on any other unexpected error

    Returns:
        Response: ``DeleteSingleResponse`` containing the pre-delete CmdbCategory document
    """
    try:
        categories_manager: CategoriesManager = ManagerProvider.get_manager(
            ManagerType.CATEGORIES,
            request_user
        )

        to_delete_category: dict[str, Any] | None = categories_manager.get_category(public_id)

        if not to_delete_category:
            abort(404, f"The Category with ID:{public_id} was not found!")

        # Detach children first so a failure here leaves the parent intact
        categories_manager.remove_category_as_parent(public_id)

        categories_manager.delete_category(public_id)

        return DeleteSingleResponse(raw=to_delete_category).make_response()
    except CategoriesManagerGetError as err:
        LOGGER.error("[delete_cmdb_category] %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve a Category from the database!")
    except CategoriesManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[delete_cmdb_category] %s", err, exc_info=True)
        abort(400, f"Failed to detach child Categories of the Category with ID:{public_id}!")
    except CategoriesManagerDeleteError as err:
        LOGGER.error("[delete_cmdb_category] %s", err, exc_info=True)
        abort(500, f"Child Categories were detached but deleting the Category with ID:{public_id} failed!")
