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
Functional tests: the subnet's 'unassign IPs' edits each owner as the owner's editor may - judged on the owner

A subnet and two carriers with an interface row in it. The network team views every carrier and edits only those
named ``allowed-*``. Pinned through ``POST /ipam/subnet/overview/<id>/unassign``: an owner outside the edit grant is
refused (403) and keeps its row - the 403 ``PATCH /objects/<id>`` answers too; an owner inside it is unassigned; a
caller whose groups may edit no carrier at all gets the 403 the route documents, not a 500. The scope blocks of every
unassigned owner are refreshed once for the whole request, and no longer name the subnet
"""
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Any, Iterator
from unittest.mock import patch

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager import ObjectsManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.models.access_model import CmdbAccessAssignment, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.object_model import CmdbObject, CmdbObjectMdsKey, CmdbObjectMdsRowKey, CmdbObjectScopeKey
from cmdb.models.object_model.object_scope_block import scope_path
from cmdb.models.special_type_model.ipam_constants import (
    InterfaceField,
    IpAddressFamily,
    IpamSection,
    SubnetField,
)
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
from cmdb.security.license.license_constants import LicenseFeature
from tests.utils.ipam_doc_builders import make_field, make_object_doc, make_type_doc

SUBNET_TYPE_ID, CARRIER_TYPE_ID = 96371, 96372
SUBNET_ID, ALLOWED_ID, BLOCKED_ID = 96373, 96374, 96375
NETWORK_TEAM, VIEWERS = 96376, 96377
NETWORK_USER, VIEWER = 96378, 96379
FIRST_ROLE_ID, FIRST_ASSIGNMENT_ID = 96380, 96390
OBJECT_IDS: list[int] = [SUBNET_ID, ALLOWED_ID, BLOCKED_ID]
SUBNET_RANGE: str = '10.92.0.0/16'
ALLOWED_IP, BLOCKED_IP = '10.92.0.5', '10.92.0.6'
UNASSIGN_URL: str = f'/ipam/subnet/overview/{SUBNET_ID}/unassign'
RIGHTS: list[str] = ['base.framework.object.*', 'base.framework.ipam.*']
NAME_FIELD: str = 'dg-name'


def _carrier(public_id: int, name: str, ip: str) -> dict[str, Any]:
    """A carrier with one interface row in the subnet"""
    return make_object_doc(public_id, CARRIER_TYPE_ID, [make_field(NAME_FIELD, name)], mds=[{
        CmdbObjectMdsKey.SECTION_ID.value: IpamSection.INTERFACE.value,
        CmdbObjectMdsKey.VALUES.value: [{CmdbObjectMdsRowKey.DATA.value: [
            make_field(InterfaceField.SUBNET, SUBNET_ID), make_field(InterfaceField.IP, ip),
            make_field(InterfaceField.TYPE, IpAddressFamily.IPV4)]}]}])


def _grants() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Both groups view the subnet; the network team views every carrier, edits the 'allowed-*' ones; the viewers only
    view"""
    grants: list[tuple[int, list[str], Any, int]] = [
        (NETWORK_TEAM, ['view'], '*', SUBNET_TYPE_ID),
        (VIEWERS, ['view'], '*', SUBNET_TYPE_ID),
        (NETWORK_TEAM, ['view'], '*', CARRIER_TYPE_ID),
        (NETWORK_TEAM, ['edit'], [{'field': NAME_FIELD, 'op': 'starts_with', 'value': 'allowed'}], CARRIER_TYPE_ID),
        (VIEWERS, ['view'], '*', CARRIER_TYPE_ID),
    ]
    roles: list[dict[str, Any]] = []
    assignments: list[dict[str, Any]] = []

    for index, (group_id, operations, scope, type_id) in enumerate(grants):
        roles.append({'public_id': FIRST_ROLE_ID + index, 'name': f'ipam-unassign-scope-{index}', 'description': '',
                      'types': [type_id], 'operations': operations, 'write_regular_fields': True,
                      'field_classes': []})
        assignments.append({'public_id': FIRST_ASSIGNMENT_ID + index, 'group_id': group_id,
                            'role_id': FIRST_ROLE_ID + index, 'scope': scope, 'description': ''})

    return roles, assignments


@pytest.fixture(autouse=True)
def _ipam_licensed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Licenses the IPAM feature so the gated /ipam routes are reachable"""
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, feature: feature == LicenseFeature.IPAM)


@pytest.fixture(name='db', autouse=True)
def fixture_db(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The subnet, the carriers, the groups and their grants; all removed after"""
    database = database_manager.connector.client[database_name]
    assert database[CmdbAccessAssignment.COLLECTION].count_documents({}) == 0, 'an access rule left by another test'
    roles, assignments = _grants()
    database[CmdbType.COLLECTION].insert_many([make_type_doc(SUBNET_TYPE_ID, 'unassign-scope-subnet',
                                                             SpecialType.SUBNET),
                                               make_type_doc(CARRIER_TYPE_ID, 'unassign-scope-carrier', None)])
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(SUBNET_ID, SUBNET_TYPE_ID, [make_field(SubnetField.NAME, 'scope-sub'),
                                                    make_field(SubnetField.TYPE, IpAddressFamily.IPV4),
                                                    make_field(SubnetField.NETWORK_RANGE, SUBNET_RANGE)]),
        _carrier(ALLOWED_ID, 'allowed-host', ALLOWED_IP), _carrier(BLOCKED_ID, 'blocked-host', BLOCKED_IP)])
    database[CmdbUserGroup.COLLECTION].insert_many([
        {'public_id': group_id, 'name': f'ipam-unassign-scope-{group_id}', 'label': 'G', 'rights': RIGHTS}
        for group_id in (NETWORK_TEAM, VIEWERS)])
    database[CmdbUser.COLLECTION].insert_many([
        {'public_id': user_id, 'user_name': f'ipam-unassign-scope-{user_id}', 'active': True,
         'group_ids': [group_id], 'registration_time': datetime.now(timezone.utc)}
        for user_id, group_id in ((NETWORK_USER, NETWORK_TEAM), (VIEWER, VIEWERS))])
    database[CmdbScopeRole.COLLECTION].insert_many(roles)
    database[CmdbAccessAssignment.COLLECTION].insert_many(assignments)

    yield database

    database[CmdbAccessAssignment.COLLECTION].delete_many({})
    database[CmdbScopeRole.COLLECTION].delete_many({'public_id': {'$in': [role['public_id'] for role in roles]}})
    database[CmdbUser.COLLECTION].delete_many({'public_id': {'$in': [NETWORK_USER, VIEWER]}})
    database[CmdbUserGroup.COLLECTION].delete_many({'public_id': {'$in': [NETWORK_TEAM, VIEWERS]}})
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': [SUBNET_TYPE_ID, CARRIER_TYPE_ID]}})
    database[CmdbMetaLog.COLLECTION].delete_many({'object_id': {'$in': OBJECT_IDS}})


def _as(user_id: int, group_id: int) -> dict[str, Any]:
    """The client keywords of a group's member"""
    return {'user': CmdbUser(public_id=user_id, user_name=f'ipam-unassign-scope-{user_id}', active=True,
                             group_ids=[group_id])}


def _subnet_of_row(db: Any, carrier_id: int) -> Any:
    """The subnet the carrier's interface row names"""
    row: list[dict[str, Any]] = db[CmdbObject.COLLECTION].find_one({'public_id': carrier_id})[
        'multi_data_sections'][0]['values'][0]['data']
    return next(entry['value'] for entry in row if entry['name'] == InterfaceField.SUBNET.value)


def test_an_owner_outside_the_edit_grant_is_refused_and_keeps_its_row(rest_api: Any, db: Any) -> None:
    """The network team may read the blocked carrier, not edit it"""
    response = rest_api.post(UNASSIGN_URL, json={'ips': [BLOCKED_IP]}, **_as(NETWORK_USER, NETWORK_TEAM))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert _subnet_of_row(db, BLOCKED_ID) == SUBNET_ID


def test_an_owner_inside_the_edit_grant_is_unassigned(rest_api: Any, db: Any) -> None:
    """The allowed carrier's row is detached"""
    response = rest_api.post(UNASSIGN_URL, json={'ips': [ALLOWED_IP]}, **_as(NETWORK_USER, NETWORK_TEAM))

    assert response.status_code == HTTPStatus.OK
    assert _subnet_of_row(db, ALLOWED_ID) is None


def test_a_caller_editing_no_carrier_gets_the_documented_403(rest_api: Any, db: Any) -> None:
    """The Type-level refusal is the route's 403, not the catch-all's 500"""
    response = rest_api.post(UNASSIGN_URL, json={'ips': [ALLOWED_IP]}, **_as(VIEWER, VIEWERS))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert _subnet_of_row(db, ALLOWED_ID) == SUBNET_ID


def test_every_unassigned_owner_s_block_is_refreshed_once_for_the_request(rest_api: Any, db: Any,
                                                                          database_manager: MongoDatabaseManager,
                                                                          database_name: str) -> None:
    """One refresh for both owners - not one per owner - and the blocks no longer name the subnet"""
    ObjectScopeBlocks(ObjectsManager(database_manager, database_name)).refresh([ALLOWED_ID, BLOCKED_ID])
    networks_path: str = scope_path(CmdbObjectScopeKey.NETWORKS)
    assert db[CmdbObject.COLLECTION].count_documents({'public_id': {'$in': [ALLOWED_ID, BLOCKED_ID]},
                                                      networks_path: SUBNET_ID}) == 2

    with patch.object(ObjectScopeBlocks, 'refresh_naming', autospec=True,
                      side_effect=ObjectScopeBlocks.refresh_naming) as refreshes:
        response = rest_api.post(UNASSIGN_URL, json={'ips': [ALLOWED_IP, BLOCKED_IP]})

    assert response.status_code == HTTPStatus.OK
    assert refreshes.call_count == 1
    assert sorted(refreshes.call_args.args[1]) == [ALLOWED_ID, BLOCKED_ID]
    assert db[CmdbObject.COLLECTION].count_documents({'public_id': {'$in': [ALLOWED_ID, BLOCKED_ID]},
                                                      networks_path: SUBNET_ID}) == 0
