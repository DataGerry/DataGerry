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
Functional tests: the IPAM views of a user holding the SUBNET and the carrier Types only through a conditional
assignment (``site`` equals ``fulda``), the SUPERNET Type in full

One supernet, a fulda and a kassel subnet under it; in the fulda subnet a fulda and a kassel carrier. Pinned over the
real routes: the supernet's subtree answers the fulda subnet only; the kassel subnet is a 404, the fulda one opens; its
IP table names the fulda carrier and masks the kassel one (its address still occupied); the fulda subnet can be
detached from the supernet - the Type-level edit check passes a conditional grant, each subnet is judged itself; the
kassel subnet, assigned but hidden, is refused exactly like a subnet that does not exist, and nothing is written.
Unassigning IPs: a hidden subnet answers the 404 of a missing one; an IP of a carrier out of scope refuses the whole
request (403) before the carrier in scope is written. The VLAN Type is held conditionally too: the subnet overview and
the supernet overview's rows name the fulda VLAN of the fulda subnet, never the kassel one
"""
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.models.object_model import CmdbObject, CmdbObjectMdsKey, CmdbObjectMdsRowKey
from cmdb.models.special_type_model.ipam_constants import (
    InterfaceField,
    IpAddressFamily,
    IpamOverviewKey,
    IpamSection,
    SubnetField,
    SupernetField,
    VlanField,
)
from cmdb.models.special_type_model.special_type_enum import SpecialType
from cmdb.models.type_model import CmdbType
from cmdb.security.license.license_constants import LicenseFeature
from tests.utils.conditional_access_seed import (
    ConditionalAccess,
    ConditionalAccessSpec,
    remove_conditional_access,
    seed_conditional_access,
)
from tests.utils.ipam_doc_builders import make_field, make_object_doc, make_type_doc
from cmdb.framework.ipam.subnet_unassign_constants import SUBNET_NOT_FOUND_MSG
from cmdb.framework.ipam.references_constants import HIDDEN_SIBLING_OVERLAP_MSG
# -------------------------------------------------------------------------------------------------------------------- #

BASE_ID: int = 98500
SUPERNET_TYPE, SUBNET_TYPE, CARRIER_TYPE, VLAN_TYPE = 98511, 98512, 98513, 98514
SUPERNET_ID, FULDA_SUBNET, KASSEL_SUBNET, FULDA_CARRIER, KASSEL_CARRIER = 98521, 98522, 98523, 98524, 98525
FULDA_VLAN, KASSEL_VLAN = 98526, 98527
TYPE_IDS: list[int] = [SUPERNET_TYPE, SUBNET_TYPE, CARRIER_TYPE, VLAN_TYPE]
OBJECT_IDS: list[int] = [SUPERNET_ID, FULDA_SUBNET, KASSEL_SUBNET, FULDA_CARRIER, KASSEL_CARRIER, FULDA_VLAN,
                         KASSEL_VLAN]
SITE, NAME = 'site', 'dg-name'
FULDA_IP, KASSEL_IP = '10.93.0.5', '10.93.0.6'
RIGHTS: tuple[str, ...] = ('base.framework.object.*', 'base.framework.ipam.*')


def _text(name: str) -> dict[str, Any]:
    """A text field definition"""
    return {'type': 'text', 'name': name, 'label': name}


def _subnet(public_id: int, cidr: str, site: str) -> dict[str, Any]:
    """A subnet of the supernet"""
    return make_object_doc(public_id, SUBNET_TYPE, [
        make_field(SubnetField.NAME, f'cond-sub-{site}'), make_field(SubnetField.TYPE, IpAddressFamily.IPV4),
        make_field(SubnetField.NETWORK_RANGE, cidr), make_field(SubnetField.PARENT_SUPERNET, SUPERNET_ID),
        make_field(SITE, site)])


def _carrier(public_id: int, site: str, ip: str) -> dict[str, Any]:
    """A carrier with one interface row in the fulda subnet"""
    return make_object_doc(public_id, CARRIER_TYPE, [make_field(NAME, f'carrier-{site}'), make_field(SITE, site)],
                           mds=[{CmdbObjectMdsKey.SECTION_ID.value: IpamSection.INTERFACE.value,
                                 CmdbObjectMdsKey.VALUES.value: [{CmdbObjectMdsRowKey.DATA.value: [
                                     make_field(InterfaceField.SUBNET, FULDA_SUBNET), make_field(InterfaceField.IP, ip),
                                     make_field(InterfaceField.TYPE, IpAddressFamily.IPV4)]}]}])


def _vlan(public_id: int, site: str) -> dict[str, Any]:
    """A VLAN on the fulda subnet"""
    return make_object_doc(public_id, VLAN_TYPE, [
        make_field(VlanField.NAME, f'vlan-{site}'),
        make_field(VlanField.SUBNET_REF, FULDA_SUBNET),
        make_field(SITE, site),
    ])


@pytest.fixture(autouse=True)
def _ipam_licensed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Licenses the IPAM feature so the gated /ipam routes are reachable"""
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, feature: feature == LicenseFeature.IPAM)


@pytest.fixture(name='access')
def fixture_access(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ConditionalAccess]:
    """The Types, the objects and the grants; removed after"""
    database = database_manager.connector.client[database_name]
    subnet_fields: list[dict[str, Any]] = [
        _text(SubnetField.NAME.value), _text(SubnetField.TYPE.value), _text(SubnetField.NETWORK_RANGE.value),
        {'type': 'ref', 'name': SubnetField.PARENT_SUPERNET.value, 'label': 'Supernet'}, _text(SITE)]
    database[CmdbType.COLLECTION].insert_many([
        make_type_doc(SUPERNET_TYPE, 'cond-ipam-supernet', SpecialType.SUPERNET),
        make_type_doc(SUBNET_TYPE, 'cond-ipam-subnet', SpecialType.SUBNET, subnet_fields),
        make_type_doc(CARRIER_TYPE, 'cond-ipam-carrier', None, [_text(NAME), _text(SITE)]),
        make_type_doc(VLAN_TYPE, 'cond-ipam-vlan', SpecialType.VLAN, [
            _text(VlanField.NAME.value), {'type': 'ref', 'name': VlanField.SUBNET_REF.value, 'label': 'Subnet'},
            _text(SITE)])])
    database[CmdbObject.COLLECTION].insert_many([
        make_object_doc(SUPERNET_ID, SUPERNET_TYPE, [
            make_field(SupernetField.NAME, 'cond-supernet'), make_field(SupernetField.TYPE, IpAddressFamily.IPV4),
            make_field(SupernetField.NETWORK_RANGE, '10.0.0.0/8')]),
        _subnet(FULDA_SUBNET, '10.93.0.0/24', 'fulda'), _subnet(KASSEL_SUBNET, '10.94.0.0/24', 'kassel'),
        _carrier(FULDA_CARRIER, 'fulda', FULDA_IP), _carrier(KASSEL_CARRIER, 'kassel', KASSEL_IP),
        _vlan(FULDA_VLAN, 'fulda'), _vlan(KASSEL_VLAN, 'kassel')])
    access = seed_conditional_access(database, ConditionalAccessSpec(
        BASE_ID, (SUBNET_TYPE, CARRIER_TYPE, VLAN_TYPE), SITE, 'fulda', full_type_ids=(SUPERNET_TYPE,),
        operations=('view', 'edit'), rights=RIGHTS))

    yield access

    remove_conditional_access(database, access)
    database[CmdbObject.COLLECTION].delete_many({'public_id': {'$in': OBJECT_IDS}})
    database[CmdbType.COLLECTION].delete_many({'public_id': {'$in': TYPE_IDS}})


def _as(access: ConditionalAccess) -> dict[str, Any]:
    """The request kwargs sending the conditionally granted user"""
    return {'user': access.user}


def test_the_subtree_answers_the_subnet_in_scope(rest_api, access: ConditionalAccess) -> None:
    """The fulda subnet, not the kassel one"""
    response = rest_api.get(f'/ipam/tree/supernets/{SUPERNET_ID}', **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    body: str = response.get_data(as_text=True)
    assert str(FULDA_SUBNET) in body and str(KASSEL_SUBNET) not in body


def test_the_subnet_out_of_scope_is_a_404_the_other_opens(rest_api, access: ConditionalAccess) -> None:
    """Judged on the object, by id"""
    assert rest_api.get(f'/ipam/subnet/overview/{KASSEL_SUBNET}', **_as(access)).status_code == HTTPStatus.NOT_FOUND
    assert rest_api.get(f'/ipam/subnet/overview/{FULDA_SUBNET}', **_as(access)).status_code == HTTPStatus.OK


def test_the_ip_table_names_the_carrier_in_scope_and_masks_the_other(rest_api, access: ConditionalAccess) -> None:
    """Both addresses occupied; only the fulda carrier named"""
    response = rest_api.get(f'/ipam/subnet/overview/{FULDA_SUBNET}?limit=0', **_as(access))
    body: str = response.get_data(as_text=True)

    assert FULDA_IP in body and KASSEL_IP in body
    assert str(FULDA_CARRIER) in body and str(KASSEL_CARRIER) not in body


def test_the_subnet_in_scope_can_be_detached(rest_api, access: ConditionalAccess, database_manager,
                                             database_name) -> None:
    """The Type-level edit check passes the conditional grant; the subnet is judged itself"""
    response = rest_api.post(f'/ipam/supernet/overview/{SUPERNET_ID}/subnets/unassign',
                             json={'subnet_ids': [FULDA_SUBNET]}, **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    stored = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one(
        {'public_id': FULDA_SUBNET})
    assert next(entry['value'] for entry in stored['fields']
                if entry['name'] == SubnetField.PARENT_SUPERNET.value) is None


MISSING_SUBNET: int = 98599


def _unassign(rest_api, access: ConditionalAccess, subnet_ids: list[int]):
    """Detaches the given subnets from the supernet as the conditionally granted user"""
    return rest_api.post(f'/ipam/supernet/overview/{SUPERNET_ID}/subnets/unassign',
                         json={'subnet_ids': subnet_ids}, **_as(access))


def _not_assigned_message(subnet_ids: list[int]) -> str:
    """The refusal naming subnets that are not SUBNETs assigned to the supernet"""
    return f"Cannot unassign subnets {subnet_ids} - they are not SUBNETs assigned to supernet {SUPERNET_ID}!"


def _parent_of(database_manager, database_name, subnet_id: int) -> Any:
    """The stored supernet reference of a subnet"""
    stored = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one({'public_id': subnet_id})

    return next(entry['value'] for entry in stored['fields'] if entry['name'] == SubnetField.PARENT_SUPERNET.value)


def test_a_hidden_subnet_is_refused_like_a_missing_one(rest_api, access: ConditionalAccess) -> None:
    """The kassel subnet is assigned but hidden: the answer is the one a subnet that does not exist gets"""
    hidden = _unassign(rest_api, access, [KASSEL_SUBNET])
    missing = _unassign(rest_api, access, [MISSING_SUBNET])

    assert (hidden.status_code, hidden.get_json()['message']) == (
        HTTPStatus.BAD_REQUEST, _not_assigned_message([KASSEL_SUBNET]))
    assert (missing.status_code, missing.get_json()['message']) == (
        HTTPStatus.BAD_REQUEST, _not_assigned_message([MISSING_SUBNET]))


def test_a_batch_with_a_hidden_subnet_writes_nothing(rest_api, access: ConditionalAccess, database_manager,
                                                    database_name) -> None:
    """Only the hidden one is named, and the visible one stays attached - all or nothing"""
    response = _unassign(rest_api, access, [FULDA_SUBNET, KASSEL_SUBNET])

    assert (response.status_code, response.get_json()['message']) == (
        HTTPStatus.BAD_REQUEST, _not_assigned_message([KASSEL_SUBNET]))
    assert _parent_of(database_manager, database_name, FULDA_SUBNET) == SUPERNET_ID
    assert _parent_of(database_manager, database_name, KASSEL_SUBNET) == SUPERNET_ID


def _unassign_ips(rest_api, access: ConditionalAccess, subnet_id: int, ips: list[str]):
    """Unassigns IPs of a subnet as the conditionally granted user"""
    return rest_api.post(f'/ipam/subnet/overview/{subnet_id}/unassign', json={'ips': ips}, **_as(access))


def _interface_subnet_of(database_manager, database_name, carrier_id: int) -> Any:
    """The subnet reference of a carrier's one interface row"""
    stored = database_manager.get_collection(CmdbObject.COLLECTION, database_name).find_one({'public_id': carrier_id})
    row: dict[str, Any] = stored['multi_data_sections'][0]['values'][0]

    return next(entry['value'] for entry in row['data'] if entry['name'] == InterfaceField.SUBNET.value)


def test_unassigning_ips_of_a_hidden_subnet_is_the_missing_subnets_404(rest_api, access: ConditionalAccess) -> None:
    """The kassel subnet is hidden: the same answer a subnet that does not exist gets, nothing about its IPs"""
    hidden = _unassign_ips(rest_api, access, KASSEL_SUBNET, ['10.94.0.5'])
    missing = _unassign_ips(rest_api, access, MISSING_SUBNET, ['10.94.0.5'])

    assert (hidden.status_code, hidden.get_json()['message']) == (
        HTTPStatus.NOT_FOUND, SUBNET_NOT_FOUND_MSG.format(subnet_id=KASSEL_SUBNET))
    assert (missing.status_code, missing.get_json()['message']) == (
        HTTPStatus.NOT_FOUND, SUBNET_NOT_FOUND_MSG.format(subnet_id=MISSING_SUBNET))


def test_an_ip_of_a_carrier_out_of_scope_writes_nothing(rest_api, access: ConditionalAccess, database_manager,
                                                        database_name) -> None:
    """The kassel carrier may not be edited: 403, and the fulda carrier keeps its subnet too - all or nothing"""
    response = _unassign_ips(rest_api, access, FULDA_SUBNET, [FULDA_IP, KASSEL_IP])

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert _interface_subnet_of(database_manager, database_name, FULDA_CARRIER) == FULDA_SUBNET
    assert _interface_subnet_of(database_manager, database_name, KASSEL_CARRIER) == FULDA_SUBNET


def test_the_ip_of_the_carrier_in_scope_is_unassigned(rest_api, access: ConditionalAccess, database_manager,
                                                      database_name) -> None:
    """The counterpart: the fulda IP alone is unassigned, so the refusal above is the kassel carrier's doing"""
    response = _unassign_ips(rest_api, access, FULDA_SUBNET, [FULDA_IP])

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert _interface_subnet_of(database_manager, database_name, FULDA_CARRIER) is None


def _named_vlans(payload: Any) -> set[int]:
    """Every VLAN id a response names in a ``vlans`` list, wherever it sits"""
    found: set[int] = set()

    if isinstance(payload, dict):
        for key, value in payload.items():
            if key == IpamOverviewKey.VLANS.value and isinstance(value, list):
                found |= {vlan['public_id'] for vlan in value}
            else:
                found |= _named_vlans(value)
    elif isinstance(payload, list):
        for item in payload:
            found |= _named_vlans(item)

    return found


@pytest.mark.parametrize('url', [f'/ipam/subnet/overview/{FULDA_SUBNET}', f'/ipam/supernet/overview/{SUPERNET_ID}'],
                         ids=['subnet-overview', 'supernet-rows'])
def test_the_overviews_name_only_the_vlan_in_scope(rest_api, access: ConditionalAccess, url: str) -> None:
    """Both VLANs reference the fulda subnet; the conditionally granted user is shown the fulda one only"""
    response = rest_api.get(url, **_as(access))

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert _named_vlans(response.get_json()) == {FULDA_VLAN}


def test_the_administrator_sees_both_vlans(rest_api, access: ConditionalAccess) -> None:
    """The counterpart: both VLANs are stored and named for a reader who may view them"""
    assert _named_vlans(rest_api.get(f'/ipam/subnet/overview/{FULDA_SUBNET}').get_json()) == {FULDA_VLAN, KASSEL_VLAN}


def test_detaching_from_a_hidden_object_is_the_missing_supernets_404(rest_api, access: ConditionalAccess) -> None:
    """The kassel subnet's id named as the supernet: the 404 a missing id gets, not "not a SUPERNET" """
    hidden = rest_api.post(f'/ipam/supernet/overview/{KASSEL_SUBNET}/subnets/unassign',
                           json={'subnet_ids': [FULDA_SUBNET]}, **_as(access))
    missing = rest_api.post(f'/ipam/supernet/overview/{MISSING_SUBNET}/subnets/unassign',
                            json={'subnet_ids': [FULDA_SUBNET]}, **_as(access))

    assert (hidden.status_code, missing.status_code) == (HTTPStatus.NOT_FOUND, HTTPStatus.NOT_FOUND)
    assert hidden.get_json()['message'] == missing.get_json()['message'].replace(str(MISSING_SUBNET),
                                                                                 str(KASSEL_SUBNET))


def _sector(rest_api, access: ConditionalAccess, subnet_id: int):
    """The IP-distribution sector holding the carriers' addresses (.4 - .7), as the conditionally granted user"""
    first: str = {FULDA_SUBNET: '10.93.0.4', KASSEL_SUBNET: '10.94.0.4'}[subnet_id]

    return rest_api.get(f'/ipam/subnet/overview/{subnet_id}/sector',
                        query_string={'sector_start': first, 'page_size': '500'}, **_as(access))


def test_the_sector_of_a_hidden_subnet_is_a_404(rest_api, access: ConditionalAccess) -> None:
    """The kassel subnet answers the sector drill-down like the overview: not found"""
    assert _sector(rest_api, access, KASSEL_SUBNET).status_code == HTTPStatus.NOT_FOUND


def test_the_sector_masks_the_carrier_out_of_scope(rest_api, access: ConditionalAccess) -> None:
    """Both addresses occupied; only the fulda carrier named - the sector rows read like the IP table"""
    response = _sector(rest_api, access, FULDA_SUBNET)
    body: str = response.get_data(as_text=True)

    assert response.status_code == HTTPStatus.OK, response.get_json()
    assert FULDA_IP in body and KASSEL_IP in body
    assert str(FULDA_CARRIER) in body and str(KASSEL_CARRIER) not in body


def _validate_subnet(rest_api, access: ConditionalAccess, network_range: str):
    """Validates a candidate subnet under the supernet, as the conditionally granted user"""
    return rest_api.post('/ipam/validate/subnet', json={
        'network_range': network_range, 'parent_supernet_id': SUPERNET_ID, 'subnet_type': 'ipv4',
    }, **_as(access))


def test_an_overlap_with_a_hidden_subnet_names_no_range(rest_api, access: ConditionalAccess) -> None:
    """The kassel subnet overlaps the candidate: refused, but its range is not told"""
    response = _validate_subnet(rest_api, access, '10.94.0.0/25')
    body: dict[str, Any] = response.get_json()

    assert response.status_code == HTTPStatus.OK, body
    assert body['valid'] is False
    assert [error['message'] for error in body['errors']] == [
        HIDDEN_SIBLING_OVERLAP_MSG.format(candidate='10.94.0.0/25')]


def test_an_overlap_with_a_visible_subnet_names_its_range(rest_api, access: ConditionalAccess) -> None:
    """The control: the fulda subnet is visible and named"""
    body: dict[str, Any] = _validate_subnet(rest_api, access, '10.93.0.0/25').get_json()

    assert body['valid'] is False
    assert any('10.93.0.0/24' in error['message'] for error in body['errors'])
