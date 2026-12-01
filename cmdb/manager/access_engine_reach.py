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
The managers' way to the access engine

The engine (``cmdb.framework.access_engine``) reads the assignments, the scope roles, the Types and the objects
through the managers, so a manager cannot import it at module level: the two packages would import each other while
``cmdb.manager`` is initialised. A manager that asks the engine calls ``access_engine()`` at the call instead - the
engine module, imported on the first call - and uses its names: ``access_engine().scope_filter(user, operation)``
"""
from types import ModuleType
# -------------------------------------------------------------------------------------------------------------------- #


def access_engine() -> ModuleType:
    """
    The access engine module, imported on the first call

    Returns:
        ModuleType: ``cmdb.framework.access_engine``
    """
    # The engine imports the managers; imported here, at the call, the two packages never import each other
    # pylint: disable=import-outside-toplevel
    from cmdb.framework import access_engine as engine

    return engine
