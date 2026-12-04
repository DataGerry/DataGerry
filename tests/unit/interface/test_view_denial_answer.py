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
Unit tests for cmdb.interface.view_denial_answer

Pinned: the denial is the engine's view denial of the caller, read once; a failed read of the grants is the route's
own message - 500 for a failed read, 400 when no manager could be built
"""
from http import HTTPStatus
from unittest.mock import MagicMock

import pytest
from flask import Flask
from werkzeug.exceptions import HTTPException

from cmdb.models.access_model import ScopeOperation
from cmdb.interface import view_denial_answer
from cmdb.interface.view_denial_answer import view_denial_or_abort

from cmdb.errors.manager import BaseManagerGetError, BaseManagerInitError
# -------------------------------------------------------------------------------------------------------------------- #

FAILED: str = 'Could not read what you may view!'


def test_the_denial_is_the_callers_for_view(monkeypatch: pytest.MonkeyPatch) -> None:
    """As the access engine holds it"""
    denial = MagicMock()
    resolve = MagicMock(return_value=denial)
    monkeypatch.setattr(view_denial_answer, 'denied_types', resolve)
    request_user = MagicMock()

    assert view_denial_or_abort(request_user, FAILED) is denial
    resolve.assert_called_once_with(request_user, ScopeOperation.VIEW)


@pytest.mark.parametrize('failure, status', [
    (BaseManagerGetError('down'), HTTPStatus.INTERNAL_SERVER_ERROR), (BaseManagerInitError('no db'),
                                                                       HTTPStatus.BAD_REQUEST),
], ids=['read', 'init'])
def test_an_unreadable_grant_is_the_routes_answer(monkeypatch: pytest.MonkeyPatch, failure: Exception,
                                                  status: HTTPStatus) -> None:
    """The route's own message"""
    monkeypatch.setattr(view_denial_answer, 'denied_types', MagicMock(side_effect=failure))

    with Flask(__name__).test_request_context(), pytest.raises(HTTPException) as caught:
        view_denial_or_abort(MagicMock(), FAILED)

    assert (caught.value.code, caught.value.description) == (status, FAILED)
