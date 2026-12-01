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
Unit tests for the object-export routes

Covers the status-code mapping and branch selection of `GET /export/object/template/<type_id>`, the one
export route that reads no CmdbObject: the not-found, type-read and no-fields guards, the two manager-error arms,
and that a successful call goes through the CSV writer with the built header and never touches an
object. The handler is unwrapped past its decorators and driven in a Flask test_request_context with the
manager patched, so no Mongo and no blueprint registration run.
"""
from typing import Any, Callable
from unittest.mock import MagicMock, patch

import pytest

from cmdb.errors.manager import BaseManagerInitError
from flask import Flask
from werkzeug.exceptions import HTTPException

from werkzeug.exceptions import NotFound

from cmdb.interface.rest_api.routes.exporter_routes.exporter_object_routes import (
    export_object_import_template,
    export_objects,
)
from cmdb.errors.manager.types_manager import TypesManagerGetError
from cmdb.models.type_model import CmdbType
# -------------------------------------------------------------------------------------------------------------------- #

ROUTE_PATH: str = 'cmdb.interface.rest_api.routes.exporter_routes.exporter_object_routes'
TYPE_READABLE_PATH: str = 'cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_helper.is_type_readable'

HTTP_BAD_REQUEST: int = 400
HTTP_FORBIDDEN: int = 403
HTTP_NOT_FOUND: int = 404
HTTP_SERVER_ERROR: int = 500

TYPE_ID: int = 5
TEMPLATE_URL: str = '/template/5'
TENANT_DATABASE: str = 'tenant-db'

BUILT_HEADER: list[str] = ['Public ID [public_id]', 'Active [active]', 'Name [dg-name]']


def _unwrap(func: Callable[..., Any]) -> Callable[..., Any]:
    """Strips the decorator chain (route / protect / verify_api_access / insert_request_user)."""
    inner = func

    while hasattr(inner, '__wrapped__'):
        inner = inner.__wrapped__

    return inner


@pytest.fixture(name='flask_app')
def fixture_flask_app() -> Flask:
    """A minimal Flask app to host the test_request_context calls."""
    return Flask(__name__)


def _types_manager(**attributes: Any) -> MagicMock:
    """Builds a TypesManager stand-in with the given return values / side effects."""
    manager = MagicMock()

    for name, value in attributes.items():
        setattr(manager, name, value)

    return manager


def _drive(flask_app: Flask, manager: MagicMock) -> tuple[Any, MagicMock]:
    """Drives the unwrapped handler with the manager and the CSV format patched."""
    with patch(f'{ROUTE_PATH}.ManagerProvider.get_manager', return_value=manager), \
         patch(TYPE_READABLE_PATH, return_value=True), \
         patch(f'{ROUTE_PATH}.type_has_template_fields', return_value=True), \
         patch(f'{ROUTE_PATH}.build_object_template_header', return_value=BUILT_HEADER), \
         patch(f'{ROUTE_PATH}.CsvExportFormat') as csv_format, \
         flask_app.test_request_context(TEMPLATE_URL):
        response = _unwrap(export_object_import_template)(type_id=TYPE_ID, request_user=MagicMock())

    return response, csv_format


def _expect_status(flask_app: Flask, manager: MagicMock, expected_code: int, **patches: Any) -> HTTPException:
    """Asserts that driving the handler aborts with the expected status code, and answers the abort."""
    with patch(f'{ROUTE_PATH}.ManagerProvider.get_manager', return_value=manager), \
         patch(TYPE_READABLE_PATH, return_value=patches.get('readable', True)), \
         patch(f'{ROUTE_PATH}.type_has_template_fields', return_value=patches.get('has_fields', True)), \
         flask_app.test_request_context(TEMPLATE_URL):
        with pytest.raises(HTTPException) as exc_info:
            _unwrap(export_object_import_template)(type_id=TYPE_ID, request_user=MagicMock())

    assert exc_info.value.code == expected_code

    return exc_info.value


def test_template_is_written_through_the_csv_writer(flask_app: Flask) -> None:
    """The built header is handed to the CSV writer with NO data rows."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=MagicMock(label='Router')))

    _, csv_format = _drive(flask_app, manager)

    csv_format.return_value.csv_writer.assert_called_once_with(BUILT_HEADER, [])


def test_template_answers_a_csv_attachment(flask_app: Flask) -> None:
    """The response is a CSV download whose filename carries the template marker."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=MagicMock(label='Router')))

    response, _ = _drive(flask_app, manager)

    assert 'attachment;' in response.headers['Content-Disposition']
    assert '_template.' in response.headers['Content-Disposition']


def test_template_reads_the_type_only(flask_app: Flask) -> None:
    """Exactly one type lookup and nothing else - a template needs no object."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=MagicMock(label='Router')))

    _drive(flask_app, manager)

    manager.get_type_instance.assert_called_once_with(TYPE_ID)


def test_missing_type_maps_to_404(flask_app: Flask) -> None:
    """A type that does not exist has no template."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=None))

    _expect_status(flask_app, manager, HTTP_NOT_FOUND)


def _stored_type() -> MagicMock:
    """A CmdbType stand-in the type-read refusal recognises as a model."""
    return MagicMock(spec=CmdbType, label='Router', public_id=TYPE_ID)


def test_unreadable_type_maps_to_403(flask_app: Flask) -> None:
    """The header is the Type's field layout, so a caller who may not read the Type gets no template."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=_stored_type()))

    refusal: HTTPException = _expect_status(flask_app, manager, HTTP_FORBIDDEN, readable=False)

    assert str(TYPE_ID) in refusal.description


def test_unreadable_type_is_refused_before_the_field_check(flask_app: Flask) -> None:
    """A Type without fields that the caller may not read answers 403, so the 400 tells nothing about it."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=_stored_type()))

    _expect_status(flask_app, manager, HTTP_FORBIDDEN, readable=False, has_fields=False)


def test_type_without_fields_maps_to_400(flask_app: Flask) -> None:
    """A type with no field to fill in is refused rather than answered with identity columns only."""
    manager = _types_manager(get_type_instance=MagicMock(return_value=MagicMock(label='Router')))

    _expect_status(flask_app, manager, HTTP_BAD_REQUEST, has_fields=False)


def test_manager_get_error_maps_to_500(flask_app: Flask) -> None:
    """A TypesManagerGetError is translated to HTTP 500."""
    manager = _types_manager(get_type_instance=MagicMock(side_effect=TypesManagerGetError('x')))

    _expect_status(flask_app, manager, HTTP_SERVER_ERROR)


def test_unexpected_error_maps_to_500(flask_app: Flask) -> None:
    """Any other exception is translated to HTTP 500."""
    manager = _types_manager(get_type_instance=MagicMock(side_effect=RuntimeError('boom')))

    _expect_status(flask_app, manager, HTTP_SERVER_ERROR)


# -------------------------------------------------------------------------------------------------------------------- #
#                                                    export_objects                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
def _drive_export(flask_app: Flask, *, cloud_mode: bool = False, writer_side_effect: Any = None,
                  database: str | None = TENANT_DATABASE):
    """Drives the unwrapped export_objects handler with its collaborators patched."""
    request_user = MagicMock()
    request_user.database = database
    writer = MagicMock()

    if writer_side_effect is not None:
        writer.from_database.side_effect = writer_side_effect

    flask_app.cloud_mode = cloud_mode
    flask_app.database_manager = MagicMock()

    with patch(f'{ROUTE_PATH}.resolve_export_format', return_value='CsvExportFormat'), \
         patch(f'{ROUTE_PATH}.ExporterConfig'), \
         patch(f'{ROUTE_PATH}.load_class', return_value=MagicMock()), \
         patch(f'{ROUTE_PATH}.BaseExportWriter', return_value=writer), \
         flask_app.test_request_context('/'):
        response = _unwrap(export_objects)(params=MagicMock(optional={}), request_user=request_user)

    return response, writer


def test_export_passes_no_database_on_premise(flask_app: Flask) -> None:
    """On-premise there is one database, so the writer is told to use the process default."""
    _, writer = _drive_export(flask_app, cloud_mode=False)

    assert writer.from_database.call_args.args[-1] is None


def test_export_passes_the_users_database_in_cloud_mode(flask_app: Flask) -> None:
    """
    In cloud mode the export has to read the requesting user's tenant

    Passing None here would export from the process default database - another tenant's objects.
    """
    _, writer = _drive_export(flask_app, cloud_mode=True)

    assert writer.from_database.call_args.args[-1] == TENANT_DATABASE


def test_a_cloud_user_without_a_database_exports_nothing(flask_app: Flask) -> None:
    """
    The tenant comes from ManagerProvider.tenant_database, which refuses a cloud user naming no database

    The route used to pass the field straight through, so None would have exported the process-wide database. The
    refusal is a server-side data fault, so the route's error tail answers it as a 500.
    """
    with pytest.raises(HTTPException) as exc_info:
        _drive_export(flask_app, cloud_mode=True, database=None)

    assert exc_info.value.code == HTTP_SERVER_ERROR
    assert isinstance(exc_info.value.__context__, BaseManagerInitError)


def test_export_passes_an_http_exception_through(flask_app: Flask) -> None:
    """
    The HTTPException arm hands an abort through with its own status

    The writer reads objects through the ACL, so an abort raised below this route has to keep its
    own status instead of being reported as a 500 by the generic handler.
    """
    with pytest.raises(HTTPException) as exc_info:
        _drive_export(flask_app, writer_side_effect=NotFound('forced'))

    assert exc_info.value.code == HTTP_NOT_FOUND
