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
The caller's view denial as a route reads it - the Types whose objects the caller may not view, a failed read of the
caller's grants answered like any failed manager call of the route (``abort_on_manager_error``, the route's own message)

For the records a route masks or filters by the Type they are stamped with (relation logs, webhook events): the
denial is read once and every record judged against it, no Type or object read
"""
from cmdb.models.access_model import ScopeOperation
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import DeniedTypes, denied_types
from cmdb.interface.iteration_error_answer import abort_on_manager_error

from cmdb.errors.manager import BaseManagerGetError, BaseManagerInitError
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'view_denial_or_abort',
]


def view_denial_or_abort(request_user: CmdbUser, failed_message: str) -> DeniedTypes:
    """
    The caller's view denial - the input of every record read rule judged by the stamped Type

    Args:
        request_user (CmdbUser): The caller
        failed_message (str): The route's message when the caller's grants could not be read

    Raises:
        HTTPException: 500 (503 past the time budget) when the caller's grants could not be read, 400 when no manager
            could be built for them

    Returns:
        DeniedTypes: The denial
    """
    try:
        return denied_types(request_user, ScopeOperation.VIEW)
    except (BaseManagerGetError, BaseManagerInitError) as err:
        abort_on_manager_error(err, failed_message)
