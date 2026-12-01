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
Unit tests for cmdb.interface.iteration_error_answer

A failed list read: past the time budget it is the 503; MongoDB refusing the iteration's own aggregation with a client
query error code is a 400; the same refusal with another code, a refusal of a read beside the aggregation, an outage
and anything else are a 500. The route's message is answered either way
"""
from http import HTTPStatus

import pytest
from pymongo.errors import AutoReconnect, OperationFailure
from werkzeug.exceptions import HTTPException

from cmdb.database.database_constants import QUERY_TIME_LIMIT_MS
from cmdb.errors.database import DocumentAggregationError, DocumentGetError, DocumentQueryTimeLimitError
from cmdb.errors.manager import BaseManagerGetError, BaseManagerIterationError, BaseManagerUpdateError
from cmdb.errors.manager.types_manager import TypesManagerGetError, TypesManagerUpdateError
from cmdb.interface.iteration_error_answer import (
    abort_on_iteration_error,
    abort_on_manager_error,
    is_client_query_error,
    is_read_error,
)
from cmdb.interface.request_limits_constants import CLIENT_QUERY_ERROR_CODES
# -------------------------------------------------------------------------------------------------------------------- #

MESSAGE: str = 'Failed to retrieve Things from the database!'
BAD_VALUE: int = 2
UNKNOWN_STAGE: int = 40324
NOT_A_CLIENT_CODE: int = 11600  # InterruptedAtShutdown


def _chained(*errors: BaseException) -> BaseException:
    """The outermost error of a chain, each raised ``from`` the next - as the layers wrap"""
    for outer, inner in zip(errors, errors[1:]):
        outer.__cause__ = inner

    return errors[0]


def _aggregation_refused(code: int) -> BaseException:
    """A manager's iteration error over the database's aggregation error over MongoDB's refusal"""
    refusal = OperationFailure('refused', code=code)

    return _chained(BaseManagerIterationError(refusal), DocumentAggregationError(refusal), refusal)


class TestIsClientQueryError:
    """Only the iteration's own aggregation, refused with a client query error code"""

    @pytest.mark.parametrize('code', sorted(CLIENT_QUERY_ERROR_CODES))
    def test_every_listed_code_is_the_clients(self, code: int) -> None:
        """A malformed filter the allow-list let through"""
        assert is_client_query_error(_aggregation_refused(code)) is True

    def test_another_code_is_the_servers(self) -> None:
        """A code not listed is a fault"""
        assert is_client_query_error(_aggregation_refused(NOT_A_CLIENT_CODE)) is False

    def test_a_refused_read_beside_the_aggregation_is_the_servers(self) -> None:
        """A read of the access rules failing - not an aggregation of the client's"""
        refusal = OperationFailure('refused', code=BAD_VALUE)
        err = _chained(BaseManagerIterationError(refusal), BaseManagerGetError(refusal), DocumentGetError(refusal),
                       refusal)

        assert is_client_query_error(err) is False

    def test_an_outage_is_the_servers(self) -> None:
        """The aggregation failed, but not because MongoDB refused the query"""
        lost = AutoReconnect('connection lost')

        assert is_client_query_error(_chained(BaseManagerIterationError(lost), DocumentAggregationError(lost),
                                              lost)) is False

    def test_an_error_without_a_database_cause_is_the_servers(self) -> None:
        """Nothing in the chain at all"""
        assert is_client_query_error(BaseManagerIterationError('boom')) is False


class TestAbortOnIterationError:
    """The answer, always with the route's message - the time budget first"""

    @pytest.mark.parametrize(('err', 'status'), [
        (_aggregation_refused(BAD_VALUE), HTTPStatus.BAD_REQUEST),
        (_aggregation_refused(UNKNOWN_STAGE), HTTPStatus.BAD_REQUEST),
        (_aggregation_refused(NOT_A_CLIENT_CODE), HTTPStatus.INTERNAL_SERVER_ERROR),
        (BaseManagerIterationError('boom'), HTTPStatus.INTERNAL_SERVER_ERROR),
    ], ids=['bad value', 'unknown stage', 'another code', 'no database cause'])
    def test_the_status_and_the_routes_message(self, err: BaseException, status: HTTPStatus) -> None:
        """400 for the client's malformed query, 500 for the rest"""
        with pytest.raises(HTTPException) as raised:
            abort_on_iteration_error(err, MESSAGE)

        assert (raised.value.code, raised.value.description) == (status, MESSAGE)

    def test_a_query_past_its_budget_is_the_503(self) -> None:
        """Before any other answer - not the route's message"""
        timeout = DocumentQueryTimeLimitError('too slow', QUERY_TIME_LIMIT_MS)
        err = _chained(BaseManagerIterationError(timeout), timeout)

        with pytest.raises(HTTPException) as raised:
            abort_on_iteration_error(err, MESSAGE)

        assert raised.value.code == HTTPStatus.SERVICE_UNAVAILABLE
        assert raised.value.description != MESSAGE


class TestIsReadError:
    """A get or iteration error - its own class or one it derives from"""

    @pytest.mark.parametrize('err', [BaseManagerGetError('x'), BaseManagerIterationError('x'), TypesManagerGetError('x')],
                             ids=['base get', 'base iteration', 'manager get'])
    def test_a_get_or_iteration_error_is_a_read(self, err: BaseException) -> None:
        """Every manager names its two read errors this way"""
        assert is_read_error(err) is True

    @pytest.mark.parametrize('err', [BaseManagerUpdateError('x'), TypesManagerUpdateError('x'), ValueError('x')],
                             ids=['base update', 'manager update', 'not a manager error'])
    def test_anything_else_is_not(self, err: BaseException) -> None:
        """A write the manager could not do, or no manager error at all"""
        assert is_read_error(err) is False


class TestAbortOnManagerError:
    """A failed read by the list-read rule, a failed write the route's 400 - always the route's message"""

    @pytest.mark.parametrize(('err', 'status'), [
        (TypesManagerGetError('lost'), HTTPStatus.INTERNAL_SERVER_ERROR),
        (BaseManagerIterationError('lost'), HTTPStatus.INTERNAL_SERVER_ERROR),
        (_chained(BaseManagerGetError('refused'), DocumentAggregationError('refused'),
                  OperationFailure('refused', code=BAD_VALUE)), HTTPStatus.BAD_REQUEST),
        (TypesManagerUpdateError('not written'), HTTPStatus.BAD_REQUEST),
    ], ids=['failed single read', 'failed list read', 'malformed client query', 'failed write'])
    def test_the_status_and_the_routes_message(self, err: BaseException, status: HTTPStatus) -> None:
        """A read is the server's unless MongoDB refused the client's query; a write keeps its 400"""
        with pytest.raises(HTTPException) as raised:
            abort_on_manager_error(err, MESSAGE)

        assert (raised.value.code, raised.value.description) == (status, MESSAGE)

    def test_a_read_past_its_budget_is_the_503(self) -> None:
        """The time budget first, as for a list read"""
        timeout = DocumentQueryTimeLimitError('too slow', QUERY_TIME_LIMIT_MS)

        with pytest.raises(HTTPException) as raised:
            abort_on_manager_error(_chained(BaseManagerGetError(timeout), timeout), MESSAGE)

        assert raised.value.code == HTTPStatus.SERVICE_UNAVAILABLE
