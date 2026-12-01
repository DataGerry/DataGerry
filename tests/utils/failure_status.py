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
The status a REST read answers when its own manager call fails - for the tests that inject that failure

A failed read - a get or an iteration error - is a fault (500) unless MongoDB refused the query as malformed, and an
injected failure never carries such a refusal; the hand-written arms and the shared decorator
(``route_utils.handle_manager_errors``) answer it alike. Any other manager error keeps the route's 400
"""
from http import HTTPStatus
# -------------------------------------------------------------------------------------------------------------------- #

READ_ERROR_SUFFIXES: tuple[str, ...] = ('GetError', 'IterationError')


def status_of_a_failure(typed: type[Exception]) -> HTTPStatus:
    """
    What a route answers its call's own injected failure

    Args:
        typed (type[Exception]): The manager error the call raises

    Returns:
        HTTPStatus: 500 for a failed read (a get or iteration error), else 400
    """
    if typed.__name__.endswith(READ_ERROR_SUFFIXES):
        return HTTPStatus.INTERNAL_SERVER_ERROR

    return HTTPStatus.BAD_REQUEST
