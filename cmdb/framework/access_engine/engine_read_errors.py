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
The read failures of the access engine, answered as one manager read error

The engine reads the assignments, the scope roles and the Types through their own managers, and a conditional
assignment's references through the scope compiler. Its callers - the managers, the routes, the importer - wrap a
``BaseManagerGetError`` to keep an outage typed, so every public filter and decision function of the engine re-raises
one of those reads' failures as a ``BaseManagerGetError`` carrying it (``args[0]`` and the cause)
"""
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar

from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.access_assignments_manager import AccessAssignmentsManagerGetError
from cmdb.errors.manager.scope_roles_manager import ScopeRolesManagerGetError
from cmdb.errors.manager.types_manager import TypesManagerGetError
from cmdb.errors.scope_compiler import ScopeResolutionError
# -------------------------------------------------------------------------------------------------------------------- #

ENGINE_READ_ERRORS: tuple[type[Exception], ...] = (
    AccessAssignmentsManagerGetError,
    ScopeRolesManagerGetError,
    TypesManagerGetError,
    # A conditional assignment's Types or references could not be read - a failed read like the grants'
    ScopeResolutionError,
)

Result = TypeVar('Result')


def as_manager_read_error(function: Callable[..., Result]) -> Callable[..., Result]:
    """
    Re-raises an access engine read failure inside the function as a ``BaseManagerGetError`` carrying it

    Args:
        function (Callable[..., Result]): A public function of the engine

    Returns:
        Callable[..., Result]: The function, its engine read failures typed
    """
    @wraps(function)
    def wrapper(*args: Any, **kwargs: Any) -> Result:
        try:
            return function(*args, **kwargs)
        except ENGINE_READ_ERRORS as err:
            raise BaseManagerGetError(err) from err

    return wrapper
