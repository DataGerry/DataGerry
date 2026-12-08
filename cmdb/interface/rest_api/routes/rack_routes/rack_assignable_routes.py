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
Implementation of the API route listing the CmdbObjects free to be mounted into a Rack

The picker behind "add an object to this rack". Its own blueprint rather than a further route on the
mount routes: nothing here writes, and the listing is a projection of the objects collection rather than
of the mounts - the mounts only contribute an exclusion list and the rack hint.

Paginated the way every other listing in this codebase is - `?filter=`, `?limit=`, `?page=`, `?sort=`,
`?order=` parsed into CollectionParameters and answered with a GetMultiResponse - so the frontend's
existing table machinery works unchanged. The assignability rules are appended as extra pipeline
stages behind the caller's own filter, so no `?filter=` can widen the result past them

**The caller's access rules apply on top of the rack rights**, as on every rack route: the caller must be
allowed to view the Rack, and the picker lists only the candidates the caller may view
"""
from logging import Logger, getLogger
from typing import Any

from flask import request
from werkzeug import Response

from cmdb.manager import ObjectsManager, TypesManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.manager.rack_mounts_manager import RackMountsManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType

from cmdb.models.user_model import CmdbUser
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.special_type_model.special_type_enum import SpecialType

from cmdb.errors.manager.objects_manager import ObjectsManagerGetError, ObjectsManagerIterationError
from cmdb.errors.manager.types_manager import TypesManagerGetError
from cmdb.errors.manager.rack_mounts_manager import RackMountsManagerGetError

from cmdb.interface.blueprints import APIBlueprint
from cmdb.utils import Builder

from cmdb.interface.route_utils import (
    abort_if_query_too_slow,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses import GetMultiResponse
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.rest_api.routes.routes_helper import (
    append_criteria_to_filter,
    fetch_only_active_objects,
    read_boolean_query_param,
    request_wants_body,
)

from cmdb.framework.rack.assignable_objects import build_assignable_criteria

from cmdb.interface.rest_api.routes.rack_routes.rack_route_constants import (
    RackAssignableError,
    RackMountParam,
    RackRight,
)
from cmdb.interface.iteration_error_answer import abort_on_iteration_error, abort_on_manager_error
from cmdb.interface.rest_api.routes.rack_routes.rack_mount_helper import (
    get_rack_or_abort,
    shape_assignable_page,
)
from cmdb.framework.ipam.reference_disclosure import HiddenObjects, hidden_types_of
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

rack_assignable_blueprint = APIBlueprint('rack_assignable', __name__)

# -------------------------------------------------------------------------------------------------------------------- #

@rack_assignable_blueprint.route('/<int:rack_id>/assignable_objects/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@rack_assignable_blueprint.protect(auth=True, right=RackRight.VIEW.value)
@rack_assignable_blueprint.parse_collection_parameters()
@handle_route_errors("while listing the objects assignable to the Rack")
def get_assignable_objects(params: CollectionParameters, rack_id: int, request_user: CmdbUser) -> Response:
    """
    HTTP `GET`/`HEAD` route to list the CmdbObjects that can be mounted into a Rack

    Three rules decide it: the object's type must declare a location field (a member is mirrored into the
    location tree, and that field is what records it), an object of a RACK-marked type is never mountable
    (Racks do not nest), and an object already in THIS rack can not be added to it again. All are appended
    behind the caller's own `?filter=`, so a filter can narrow the candidates but never widen them past
    the rules

    An object held by a DIFFERENT rack is offered, with `assigned_rack_id` / `assigned_rack_name` naming
    that rack: mounting it moves it. `?only_unmounted=true` narrows the list to the objects in no rack

    Guarded by the Rack's view right: this is a question, not a change. The candidates are read through the
    caller's view - a picker offers only what the caller may open, like the IPAM picker and
    `GET /objects/` - and the page total follows. A holding rack the caller may not read keeps its id in the
    hint, so the frontend still warns that the mount moves the object, and loses its name

    Args:
        params (CollectionParameters): Filtering, sorting and pagination parameters
        rack_id (int): public_id of the Rack the objects would be mounted into
        request_user (CmdbUser): CmdbUser requesting this data

    Raises:
        HTTPException: 403 when the caller may not read the Rack (the caller's access rules on it),
                       400 when the object is not a Rack or one of the picker's reads fails (the Rack, the
                       candidates, their details, the mounts, the types - each names its own), 404 when the
                       Rack does not exist, 503 when the candidate read runs past its time budget, 500 on an
                       unexpected error

    Returns:
        GetMultiResponse: One picker row per assignable CmdbObject of the requested page
    """
    try:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        rack_mounts_manager: RackMountsManager = ManagerProvider.get_manager(
            ManagerType.RACK_MOUNTS, request_user)

        get_rack_or_abort(objects_manager, types_manager, rack_id, request_user)

        # Every mounted object when the caller asked for free ones only, otherwise just this rack's own
        # members - the objects in another rack stay in the list and are offered as a move
        only_unmounted: bool = read_boolean_query_param(RackMountParam.ONLY_UNMOUNTED.value, default=False)

        excluded_object_ids: list[int] = (
            rack_mounts_manager.get_mounted_object_ids() if only_unmounted
            else rack_mounts_manager.get_member_object_ids(rack_id)
        )

        criteria: dict[str, Any] = build_assignable_criteria(
            types_manager.get_type_ids_with_location_field(),
            types_manager.get_type_ids_of_special_type(SpecialType.RACK),
            excluded_object_ids,
        )

        params.filter = append_criteria_to_filter(params.filter, criteria)

        if fetch_only_active_objects():
            params.filter.append(Builder.match_({CmdbObjectKey.ACTIVE.value: {'$eq': True}}))

        builder_params = BuilderParameters(**CollectionParameters.get_builder_params(params))

        # The candidates the caller may read (rows and total alike); the same reader masks the holding racks' names
        hidden: HiddenObjects = hidden_types_of(request_user)

        # The raw aggregation documents, not hydrated CmdbObjects: a picker row is six keys, so building
        # a model instance per candidate only to project it away would be wasted work
        object_docs, total = objects_manager.iterate_documents(builder_params, hidden.object_criteria())

        return GetMultiResponse(
            shape_assignable_page(
                objects_manager, types_manager, rack_mounts_manager, object_docs, hidden,
            ),
            total=total,
            params=params,
            url=request.url,
            body=request_wants_body(),
        ).make_response()
    except ObjectsManagerIterationError as err:
        # The candidate read; a run past its time budget is the shared 503
        abort_if_query_too_slow(err)
        LOGGER.error("[get_assignable_objects] %s", err, exc_info=True)
        abort_on_iteration_error(err, RackAssignableError.CANDIDATES_FAILED.value)
    except ObjectsManagerGetError as err:
        # The Rack itself, the candidates' summary lines and the holding racks' names
        LOGGER.error("[get_assignable_objects] %s", err, exc_info=True)
        abort_on_manager_error(err, RackAssignableError.DETAILS_FAILED.value)
    except RackMountsManagerGetError as err:
        LOGGER.error("[get_assignable_objects] %s", err, exc_info=True)
        abort_on_manager_error(err, RackAssignableError.MOUNTS_FAILED.value)
    except TypesManagerGetError as err:
        LOGGER.error("[get_assignable_objects] %s", err, exc_info=True)
        abort_on_manager_error(err, RackAssignableError.TYPES_FAILED.value)
