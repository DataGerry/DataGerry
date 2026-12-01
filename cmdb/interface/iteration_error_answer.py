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
The one answer to a manager call that failed - the client's malformed query (400) told apart from a fault (500)

A route reads through a manager, and every failure of a read reaches the route as that manager's get or iteration error.
Three things can be behind it, answered differently:

- the query ran past its time budget - the 503 of ``abort_if_query_too_slow``
- MongoDB refused the read's own aggregation as malformed: a client's ``?filter=`` passes the stage and operator
  allow-list (``pipeline_guard``) but can still carry a value of the wrong kind - a ``DocumentAggregationError`` whose
  cause is an ``OperationFailure`` with one of ``CLIENT_QUERY_ERROR_CODES``: 400, the client's to fix
- anything else - the database unreachable, a failed read of the access rules, a broken stored document, any other
  code: 500, the server's

``abort_on_iteration_error`` answers a failed list read; ``abort_on_manager_error`` answers any manager failure a route
maps - a read by the rule above, a failed write (insert, update, delete) with the route's 400 as before. Each route
keeps its own message
"""
from http import HTTPStatus
from typing import NoReturn

from flask import abort
from pymongo.errors import OperationFailure

from cmdb.errors.database import DocumentAggregationError
from cmdb.interface.query_time_limit import abort_if_query_too_slow
from cmdb.interface.request_limits_constants import CLIENT_QUERY_ERROR_CODES
from cmdb.utils import find_cause
# -------------------------------------------------------------------------------------------------------------------- #

# The class-name endings of the manager errors that report a failed read - one get and one iteration error per manager
READ_ERROR_SUFFIXES: tuple[str, ...] = ('GetError', 'IterationError')


def is_client_query_error(err: BaseException) -> bool:
    """
    Whether a failed read is a query MongoDB refused as malformed - its aggregation's own refusal, not a read beside it

    Args:
        err (BaseException): The error the read raised

    Returns:
        bool: True when the first aggregation failure in the chain was caused by an ``OperationFailure`` carrying a
            client query error code
    """
    aggregation: DocumentAggregationError | None = find_cause(err, DocumentAggregationError)

    if aggregation is None:
        return False

    refusal: OperationFailure | None = find_cause(aggregation, OperationFailure)

    return refusal is not None and refusal.code in CLIENT_QUERY_ERROR_CODES


def abort_on_iteration_error(err: BaseException, message: str) -> NoReturn:
    """
    Answers a failed list read: 503 past the time budget, 400 for a malformed client query, 500 for anything else

    Args:
        err (BaseException): The manager's iteration error
        message (str): The route's own message

    Raises:
        werkzeug.exceptions.HTTPException: Always - 503, 400 or 500
    """
    abort_if_query_too_slow(err)
    abort(HTTPStatus.BAD_REQUEST if is_client_query_error(err) else HTTPStatus.INTERNAL_SERVER_ERROR, message)


def is_read_error(err: BaseException) -> bool:
    """
    Whether a manager error reports a failed read - its class, or a class it derives from, is a get or iteration error

    Args:
        err (BaseException): The error a manager call raised

    Returns:
        bool: True for a ``*GetError`` / ``*IterationError``
    """
    return any(error_class.__name__.endswith(READ_ERROR_SUFFIXES) for error_class in type(err).__mro__)


def abort_on_manager_error(err: BaseException, message: str) -> NoReturn:
    """
    Answers a manager call a route maps: a failed read like a failed list read (503 / 400 for a malformed client query
    / 500), any other failure - a write the manager could not do - with the route's 400

    Args:
        err (BaseException): The manager error
        message (str): The route's own message

    Raises:
        werkzeug.exceptions.HTTPException: Always - 503, 400 or 500
    """
    if is_read_error(err):
        abort_on_iteration_error(err, message)

    abort(HTTPStatus.BAD_REQUEST, message)
