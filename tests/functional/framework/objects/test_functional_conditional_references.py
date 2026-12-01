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
Functional tests: references into, and from, a Type held only through a conditional assignment

Servers are granted where the site is fulda; devices in full. A device references the fulda server and the kassel
server; each server references the target device (one through a field, one through a multi-data row). Pinned over the
real routes: the rendered reference to the fulda server carries its summary, the one to the kassel server is the empty
reference (its stored id kept); the references listing of the target answers the fulda referrers only - its total
counting exactly the rows; the rendered JSON export fills the fulda reference and leaves the kassel one blank
"""
import json
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.interface.rest_api.routes.exporter_routes.exporter_constants import ExporterRight
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98400
SERVER, DEVICE = 98411, 98412
FULDA_SERVER, KASSEL_SERVER, HOLDER, TARGET = 98421, 98422, 98423, 98424
FULDA_ROW_SERVER, KASSEL_ROW_SERVER = 98425, 98426
TYPE_IDS: list[int] = [SERVER, DEVICE]
OBJECT_IDS: list[int] = [FULDA_SERVER, KASSEL_SERVER, HOLDER, TARGET, FULDA_ROW_SERVER, KASSEL_ROW_SERVER]
SITE, NAME, DEVICE_REF, ROWS, ROW_REF = 'site', 'name', 'device', 'rows', 'row-device'
FULDA_LINK, KASSEL_LINK = 'fulda-link', 'kassel-link'
FULDA_NAME, KASSEL_NAME = 'fulda-server', 'kassel-server'


def _type(public_id: int, fields: list[dict[str, Any]], sections: list[dict[str, Any]]) -> dict[str, Any]:
    """A Type summarised by its name"""
    return {'public_id': public_id, 'name': f'cond-ref-{public_id}', 'label': f'Cond {public_id}', 'author_id': 1,
            'creation_time': datetime.now(timezone.utc), 'active': True, 'version': '1.0.0', 'fields': fields,
            'render_meta': {'icon': 'fa-cube', 'sections': sections, 'summary': {'fields': [NAME]}}}


def _object(public_id: int, type_id: int, fields: list[dict[str, Any]],
            mds: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A stored object"""
    return {'public_id': public_id, 'type_id': type_id, 'author_id': 1, 'active': True, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'fields': fields, 'multi_data_sections': mds or []}


def _server(public_id: int, site: str, name: str, field_ref: int | None = None,
            row_ref: int | None = None) -> dict[str, Any]:
    """A server referencing the target through its field, or through a multi-data row"""
    fields: list[dict[str, Any]] = [{'name': NAME, 'value': name}, {'name': SITE, 'value': site},
                                    {'name': DEVICE_REF, 'value': field_ref}]
    mds: list[dict[str, Any]] = [] if row_ref is None else [
        {'section_id': ROWS, 'values': [{'multi_data_id': 0, 'data': [{'name': ROW_REF, 'value': row_ref}]}]}]

    return _object(public_id, SERVER, fields, mds)


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the objects and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    server_fields: list[dict[str, Any]] = [
        {'type': 'text', 'name': NAME, 'label': 'Name'}, {'type': 'text', 'name': SITE, 'label': 'Site'},
        {'type': 'ref', 'name': DEVICE_REF, 'label': 'Device', 'ref_types': [DEVICE]},
        {'type': 'ref', 'name': ROW_REF, 'label': 'Row device', 'ref_types': [DEVICE]}]
    device_fields: list[dict[str, Any]] = [
        {'type': 'text', 'name': NAME, 'label': 'Name'},
        {'type': 'ref', 'name': FULDA_LINK, 'label': 'Fulda link', 'ref_types': [SERVER]},
        {'type': 'ref', 'name': KASSEL_LINK, 'label': 'Kassel link', 'ref_types': [SERVER]}]
    database[CmdbType.COLLECTION].insert_many([
        _type(SERVER, server_fields, [
            {'type': 'section', 'name': 'main', 'label': 'Main', 'fields': [NAME, SITE, DEVICE_REF]},
            {'type': 'multi-data-section', 'name': ROWS, 'label': 'Rows', 'fields': [ROW_REF]}]),
        _type(DEVICE, device_fields, [{'type': 'section', 'name': 'main', 'label': 'Main',
                                       'fields': [NAME, FULDA_LINK, KASSEL_LINK]}]),
    ])
    database[CmdbObject.COLLECTION].insert_many([
        _server(FULDA_SERVER, 'fulda', FULDA_NAME, field_ref=TARGET),
        _server(KASSEL_SERVER, 'kassel', KASSEL_NAME, field_ref=TARGET),
        _server(FULDA_ROW_SERVER, 'fulda', 'fulda-row', row_ref=TARGET),
        _server(KASSEL_ROW_SERVER, 'kassel', 'kassel-row', row_ref=TARGET),
        _object(HOLDER, DEVICE, [{'name': NAME, 'value': 'holder'}, {'name': FULDA_LINK, 'value': FULDA_SERVER},
                                 {'name': KASSEL_LINK, 'value': KASSEL_SERVER}]),
        _object(TARGET, DEVICE, [{'name': NAME, 'value': 'target'}]),
    ])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SERVER,), SITE, 'fulda', full_type_ids=(DEVICE,),
        rights=('base.framework.*', ExporterRight.OBJECT.value)))

    yield access

    remove_conditional_access(database, access)
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


class TestTheRenderedReferences:
    """GET /objects/<id> of the holder"""

    def test_the_server_in_scope_is_summarised_the_other_is_empty(self, rest_api, access: ConditionalAccess) -> None:
        """The fulda summary is rendered, the kassel one nowhere - its stored id kept"""
        response = rest_api.get(f'/objects/{HOLDER}', **_as(access))

        assert response.status_code == HTTPStatus.OK
        body: str = response.get_data(as_text=True)
        assert FULDA_NAME in body and KASSEL_NAME not in body
        fields = {field['name']: field for field in response.get_json()['fields']}
        assert (fields[FULDA_LINK]['value'], fields[KASSEL_LINK]['value']) == (FULDA_SERVER, KASSEL_SERVER)


class TestTheReferencesListing:
    """GET /objects/references/<id> of the target"""

    def test_only_the_referrers_in_scope_are_listed_and_counted(self, rest_api, access: ConditionalAccess) -> None:
        """Through a field and through a row alike; the total is the rows"""
        response = rest_api.get(f'/objects/references/{TARGET}?limit=0&view=native', **_as(access))

        assert response.status_code == HTTPStatus.OK, response.get_json()
        body = response.get_json()
        assert sorted(row['public_id'] for row in body['results']) == [FULDA_SERVER, FULDA_ROW_SERVER]
        assert body['total'] == len(body['results'])

    def test_the_administrator_gets_every_referrer(self, rest_api, access: ConditionalAccess) -> None:
        """The control"""
        del access
        body = rest_api.get(f'/objects/references/{TARGET}?limit=0&view=native').get_json()

        assert sorted(row['public_id'] for row in body['results']) == [FULDA_SERVER, KASSEL_SERVER, FULDA_ROW_SERVER,
                                                                       KASSEL_ROW_SERVER]


class TestTheExport:
    """GET /export/object/ of the holder as JSON, rendered"""

    def test_the_reference_in_scope_is_filled(self, rest_api, access: ConditionalAccess) -> None:
        """The fulda server's summary line; the kassel one's nowhere"""
        response = rest_api.get(f'/export/object/?filter={json.dumps({"public_id": HOLDER})}'
                                f'&classname=JsonExportFormat&view=render', **_as(access))

        assert response.status_code == HTTPStatus.OK
        exported: str = response.get_data(as_text=True)
        assert FULDA_NAME in exported and KASSEL_NAME not in exported
