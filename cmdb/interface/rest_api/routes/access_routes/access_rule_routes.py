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
The ``/access/rules`` routes: a whole access rule - a scope role and the assignment granting it to a user group - in
one call, for the Rule Wizard

``POST /access/rules`` stores the rule (SUPER_ADMIN, an assignment write right; a new role also needs
``base.access.scoperole.edit`` and ``base.access.assignment.edit``): an identical stored role is reused, a new one
stored with the assignment - all or nothing, with their history entries. ``POST /access/rules/check`` is its dry run
(ADMIN, ``base.access.view``, like the other dry runs): the save's 400s and the simulation, nothing written
"""
from typing import Any

from werkzeug import Response

from cmdb.models.user_model import CmdbUser
from cmdb.interface.blueprints import APIBlueprint
from cmdb.interface.route_utils import handle_route_errors, insert_request_user, verify_api_access
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.responses import GetSingleResponse, InsertSingleResponse
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import take_comment
from cmdb.interface.rest_api.routes.access_routes.access_rule_helper import check_rule, judge_rule, write_rule
from cmdb.interface.rest_api.routes.access_routes.assignment_routes import ASSIGNMENT_WRITE_RIGHTS
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    RULE_CREATE_SCHEMA,
    AccessRightName,
    AccessRuleAnswerKey,
)
# -------------------------------------------------------------------------------------------------------------------- #

access_rules_blueprint = APIBlueprint('access_rules', __name__)


@access_rules_blueprint.route('', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.SUPER_ADMIN)
@access_rules_blueprint.protect(auth=True, right=ASSIGNMENT_WRITE_RIGHTS)
@access_rules_blueprint.validate(RULE_CREATE_SCHEMA)
@handle_route_errors("while storing an access rule")
def create_access_rule(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route storing a whole access rule: the scope role (an identical stored one reused) and the assignment
    granting it to the user group, with their history entries - all or nothing

    Args:
        data (dict[str, Any]): ``{group_id, role: {name, description, types, operations, write_regular_fields,
            field_classes}, scope, description?, comment?}``
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 400 for a body failing the schema or the write rules of either half, a taken name or an
            assignment already held, or a Type locked or opened (unless ``?unrestrict=true``); 403 for a new role
            without ``base.access.scoperole.edit`` + ``base.access.assignment.edit``, a role beyond the caller's own
            access (its own group, or a delegate's); 500 when a failed write could not be undone

    Returns:
        InsertSingleResponse: 201 - ``{role_id, role_reused, assignment_id, result: {role, assignment}}``, the
            assignment's id as the result id
    """
    comment: str | None = take_comment(data)
    answer: dict[str, Any] = write_rule(request_user, judge_rule(request_user, data), comment)

    return InsertSingleResponse(answer, answer[AccessRuleAnswerKey.ASSIGNMENT_ID.value]).make_response()


@access_rules_blueprint.route('/check', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.ADMIN)
@access_rules_blueprint.protect(auth=True, right=AccessRightName.VIEW.value)
@access_rules_blueprint.validate(RULE_CREATE_SCHEMA)
@handle_route_errors("while checking an access rule")
def check_access_rule(data: dict[str, Any], request_user: CmdbUser) -> Response:
    """
    HTTP `POST` route judging a whole access rule without writing anything - the Rule Wizard's check step

    Args:
        data (dict[str, Any]): The body of ``POST /access/rules``
        request_user (CmdbUser): The caller

    Raises:
        HTTPException: 400 naming every problem the save would refuse; 503 past the query time budget

    Returns:
        GetSingleResponse: ``{role_reused, reused_role_id, simulation}`` - the simulation as
            ``POST /access/assignments/simulate`` answers it, for the role as it would be stored
    """
    take_comment(data)

    return GetSingleResponse(check_rule(request_user, data), body=True).make_response()
