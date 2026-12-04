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
Unit tests for cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_access_helper

``read_object_or_abort`` reads an object through the caller's READ ACL: a denied object is a 403 with the caller's
message, a missing one is a 404 only when the caller asks for it, and a read failure is passed on.
``abort_unless_write_allowed`` asks the access engine for the write and answers its refusal as a 403.
``abort_access_denied`` answers a manager's refusal with its own text and logs it at INFO without a traceback
"""
import logging
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.framework.access_engine import AccessDecision, AccessDecisionStep, FIELDS_REFUSED_MESSAGE
from cmdb.framework.access_engine.access_engine_constants import ACCESS_DENIED_MESSAGE
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects import objects_access_helper
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_access_helper import (
    abort_access_denied,
    abort_unless_write_allowed,
    read_object_or_abort,
)
from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from cmdb.models.user_model import CmdbUser

from cmdb.errors.manager.objects_manager import ObjectsManagerGetError
from cmdb.errors.security import AccessDeniedError
# -------------------------------------------------------------------------------------------------------------------- #

OBJECT_ID: int = 42
STORED_OBJECT: dict[str, Any] = {'public_id': OBJECT_ID, 'type_id': 7}
DENIED_MESSAGE: str = 'denied-message'
MISSING_MESSAGE: str = 'missing-message'
ROUTE_NAME: str = 'get_cmdb_object'
DEACTIVATED_MESSAGE: str = 'Objects cannot be updated because type `server` is deactivated.'


def _reader() -> CmdbUser:
    """The caller"""
    return CmdbUser(public_id=5, user_name='reader', active=True, group_ids=[9])


def _objects_manager(found: Any = None, error: Exception | None = None) -> MagicMock:
    """An ObjectsManager stand-in answering ``found``, or raising ``error``"""
    manager = MagicMock()
    manager.get_object.return_value = found

    if error is not None:
        manager.get_object.side_effect = error

    return manager


class TestADeniedObject:
    """The caller's group may not read the object's type"""

    @pytest.mark.parametrize('missing_message', [None, MISSING_MESSAGE], ids=['no-404', 'with-404'])
    def test_is_a_403_with_the_callers_message(self, missing_message: str | None) -> None:
        """The message the caller passed, whether or not it asked for a 404"""
        with pytest.raises(HTTPException) as exc_info:
            read_object_or_abort(OBJECT_ID, _reader(), _objects_manager(error=AccessDeniedError('no')),
                                 DENIED_MESSAGE, missing_message)

        assert (exc_info.value.code, exc_info.value.description) == (403, DENIED_MESSAGE)


class TestAMissingObject:
    """No object with that id"""

    def test_answers_none_without_a_missing_message(self) -> None:
        """The logs' reading: a deleted object is no refusal"""
        assert read_object_or_abort(OBJECT_ID, _reader(), _objects_manager(), DENIED_MESSAGE) is None

    def test_is_a_404_with_a_missing_message(self) -> None:
        """The relation tabs' reading: no object, nothing to answer"""
        with pytest.raises(HTTPException) as exc_info:
            read_object_or_abort(OBJECT_ID, _reader(), _objects_manager(), DENIED_MESSAGE, MISSING_MESSAGE)

        assert (exc_info.value.code, exc_info.value.description) == (404, MISSING_MESSAGE)


class TestAReadableObject:
    """The caller may read it"""

    @pytest.mark.parametrize('missing_message', [None, MISSING_MESSAGE], ids=['no-404', 'with-404'])
    def test_answers_the_object_read_with_the_callers_acl(self, missing_message: str | None) -> None:
        """One read, as the caller, with READ"""
        reader = _reader()
        manager = _objects_manager(found=STORED_OBJECT)

        assert read_object_or_abort(OBJECT_ID, reader, manager, DENIED_MESSAGE, missing_message) == STORED_OBJECT
        manager.get_object.assert_called_once_with(OBJECT_ID, reader, AccessControlPermission.READ)


def test_a_failed_read_is_passed_on() -> None:
    """The caller decides what a failed read answers"""
    with pytest.raises(ObjectsManagerGetError):
        read_object_or_abort(OBJECT_ID, _reader(), _objects_manager(error=ObjectsManagerGetError('down')),
                             DENIED_MESSAGE)


class TestAbortUnlessWriteAllowed:
    """The engine's decision on an object write"""

    BEFORE: dict[str, Any] = {'public_id': OBJECT_ID, 'type_id': 7, 'fields': []}
    AFTER: dict[str, Any] = {'public_id': OBJECT_ID, 'type_id': 7, 'fields': [{'name': 'host', 'value': 'x'}]}

    def test_an_allowed_write_passes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The engine asked with the writer, the operation and both states"""
        asked: list[Any] = []
        user = MagicMock()
        monkeypatch.setattr(objects_access_helper, 'can', lambda *args, **_kwargs: asked.append(args) or AccessDecision(
            True, ScopeOperation.EDIT, AccessDecisionStep.SCOPE, 7))

        abort_unless_write_allowed(user, ScopeOperation.EDIT, self.BEFORE, self.AFTER)

        assert asked == [(user, ScopeOperation.EDIT, self.BEFORE, self.AFTER)]

    def test_a_refused_field_is_a_403_naming_it(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The refusal message as it comes"""
        monkeypatch.setattr(objects_access_helper, 'can', lambda *args, **_kwargs: AccessDecision(
            False, ScopeOperation.EDIT, AccessDecisionStep.FIELD_CLASS, 7, ('host',)))

        with pytest.raises(HTTPException) as raised:
            abort_unless_write_allowed(MagicMock(), ScopeOperation.EDIT, self.BEFORE, self.AFTER)

        assert (raised.value.code, raised.value.description) == (
            403, FIELDS_REFUSED_MESSAGE.format(names='host', type_id=7))


class TestAbortAccessDenied:
    """A manager's refusal answered with its own text - one wording for every object route"""

    @pytest.mark.parametrize('message', [ACCESS_DENIED_MESSAGE, DEACTIVATED_MESSAGE], ids=['access-rules', 'inactive'])
    def test_is_a_403_with_the_refusal_s_text(self, message: str) -> None:
        """The engine's text, or the deactivated Type's, reaches the client as it is"""
        with pytest.raises(HTTPException) as raised:
            abort_access_denied(ROUTE_NAME, AccessDeniedError(message))

        assert (raised.value.code, raised.value.description) == (HTTPStatus.FORBIDDEN, message)

    def test_is_logged_at_info_without_a_traceback(self, caplog: pytest.LogCaptureFixture) -> None:
        """An ordinary answer, not a fault - no ERROR line, no stack trace"""
        caplog.set_level(logging.DEBUG, logger=objects_access_helper.LOGGER.name)

        with pytest.raises(HTTPException):
            abort_access_denied(ROUTE_NAME, AccessDeniedError(ACCESS_DENIED_MESSAGE))

        [record] = [record for record in caplog.records if record.name == objects_access_helper.LOGGER.name]
        assert (record.levelno, record.exc_info) == (logging.INFO, None)
        assert ROUTE_NAME in record.getMessage() and ACCESS_DENIED_MESSAGE in record.getMessage()
