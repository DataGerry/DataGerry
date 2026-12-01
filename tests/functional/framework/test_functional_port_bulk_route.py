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
Functional tests for the bulk port creation route

The other half of the creation assistant, and the half that writes. Three things are asserted here that
nothing else can:

* **what is created is exactly what the preview showed** - the same body through both routes produces
  the same names, because they run the same builders
* **a patch panel comes back paired**, with one INTERNAL connection per pair, built from the ports'
  public_ids rather than from their names
* **a batch with collisions is refused before a single row is written**, rather than failing on the
  twelfth port and leaving a half-built device behind

The rollback itself is exercised in the integration tier, where a failure can be forced mid-batch
against a real database
"""
from http import HTTPStatus
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.object_model import CmdbObject
from cmdb.models.extendable_option_model import CmdbExtendableOption, OptionType
from cmdb.models.port_model import CmdbPort, PortKey, PortSide
from cmdb.models.type_model import CmdbType, FieldType, SectionType
from cmdb.manager import ObjectsManager
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.manager.ports_manager import PortsManager
from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.ports_manager import PortsManagerGetError, PortsManagerInsertError
from cmdb.errors.security import AccessDeniedError
from cmdb.security.license.license_constants import LicenseFeature
from cmdb.models.port_connection_model import (
    CmdbPortConnection,
    ConnectionType,
    PortConnectionKey,
)
from cmdb.framework.port.bulk_create_constants import BulkCreateError, BulkCreateFailureReason, BulkCreateKey
from cmdb.errors.database import DocumentInsertDuplicateKeyError, DocumentLockTimeoutError, DocumentNetworkError
from cmdb.framework.port.name_syntax_constants import PortDeviceKind, PortPreviewKey
# -------------------------------------------------------------------------------------------------------------------- #

PORTS_URL: str = '/ports'

PORT_TYPE_ID: int = 9890
PLAIN_TYPE_ID: int = 9891
OWNER_OBJECT_ID: int = 9892
PLAIN_OBJECT_ID: int = 9893
MISSING_OBJECT_ID: int = 9894

EXISTING_PORT_ID: int = 9895

NAME_FIELD: str = 'dg-name'

ALL_TYPE_IDS: list[int] = [PORT_TYPE_ID, PLAIN_TYPE_ID]
ALL_OBJECT_IDS: list[int] = [OWNER_OBJECT_ID, PLAIN_OBJECT_ID]


@pytest.fixture(autouse=True)
def _ipam_licensed(monkeypatch: pytest.MonkeyPatch):
    """Licenses IPAM so the gated preview surface is reachable."""
    monkeypatch.setattr(LicenseService, 'has_feature', lambda _self, feature: feature == LicenseFeature.IPAM)


def _type_doc(public_id: int, uses_ports: bool) -> dict[str, Any]:
    """A CmdbType document, port-bearing or not."""
    return {
        'public_id': public_id,
        'name': f'preview-type-{public_id}',
        'label': f'Preview Type {public_id}',
        'author_id': 1,
        'active': True,
        'version': '1.0.0',
        'uses_ports': uses_ports,
        'selectable_as_parent': True,
        'global_template_ids': [],
        'fields': [{'type': FieldType.TEXT.value, 'name': NAME_FIELD, 'label': 'Name'}],
        'render_meta': {
            'icon': 'fa-cube',
            'externals': [],
            'sections': [{'type': SectionType.SECTION.value, 'name': 'main', 'label': 'Main',
                          'fields': [NAME_FIELD]}],
            'summary': {'fields': [NAME_FIELD]},
        },
        'acl': {'activated': False, 'groups': {'includes': None}},
    }


def _object_doc(public_id: int, type_id: int) -> dict[str, Any]:
    """A CmdbObject document of the given type."""
    return {
        'public_id': public_id,
        'type_id': type_id,
        'active': True,
        'author_id': 1,
        'version': '1.0.0',
        'fields': [{'name': NAME_FIELD, 'value': f'device-{public_id}', 'type': FieldType.TEXT.value}],
        'multi_data_sections': [],
    }


def _preview_body(
        device_kind: str = PortDeviceKind.STANDARD.value,
        syntax: str = 'Gi0/{n}',
        count: int = 3,
        **overrides: Any) -> dict[str, Any]:
    """A preview request body."""
    body: dict[str, Any] = {'device_kind': device_kind, 'syntax': syntax, 'count': count}
    body.update(overrides)

    return body


@pytest.fixture(name='ports', autouse=True)
def fixture_ports(database_manager: MongoDatabaseManager, database_name: str):
    """Seeds the two types and their objects; gives the port collection, cleared around each test."""
    types = database_manager.get_collection(CmdbType.COLLECTION, database_name)
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    ports = database_manager.get_collection(CmdbPort.COLLECTION, database_name)
    connections = database_manager.get_collection(CmdbPortConnection.COLLECTION, database_name)

    def _purge() -> None:
        # The connections go FIRST, and by the ports that own them: a panel creation leaves one
        # INTERNAL connection per pair, and they are unreachable once their ports are deleted
        doomed = [
            row[PortKey.PUBLIC_ID.value]
            for row in ports.find({PortKey.OBJECT_ID.value: {'$in': ALL_OBJECT_IDS}})
        ]
        connections.delete_many({PortConnectionKey.ENDPOINTS.value: {'$in': doomed}})

        types.delete_many({'public_id': {'$in': ALL_TYPE_IDS}})
        objects.delete_many({'public_id': {'$in': ALL_OBJECT_IDS}})
        ports.delete_many({PortKey.OBJECT_ID.value: {'$in': ALL_OBJECT_IDS}})

    _purge()

    types.insert_many([_type_doc(PORT_TYPE_ID, True), _type_doc(PLAIN_TYPE_ID, False)])
    objects.insert_many([
        _object_doc(OWNER_OBJECT_ID, PORT_TYPE_ID),
        _object_doc(PLAIN_OBJECT_ID, PLAIN_TYPE_ID),
    ])

    yield ports

    _purge()


def _seed_port(ports, name: str, side: str = PortSide.SINGLE.value) -> None:
    """Stores one existing port on the owner object."""
    ports.insert_one({
        PortKey.PUBLIC_ID.value: EXISTING_PORT_ID,
        PortKey.OBJECT_ID.value: OWNER_OBJECT_ID,
        PortKey.SIDE.value: side,
        PortKey.NAME.value: name,
        PortKey.AUTHOR_ID.value: 1,
    })


def _preview(rest_api, object_id: int = OWNER_OBJECT_ID, **kwargs: Any):
    """POSTs a preview request."""
    return rest_api.post(f'{PORTS_URL}/object/{object_id}/name_preview', json=_preview_body(**kwargs))


def _bulk(rest_api, object_id: int = OWNER_OBJECT_ID, **kwargs: Any):
    """POSTs a bulk-creation request - the same body the preview takes."""
    return rest_api.post(f'{PORTS_URL}/object/{object_id}/bulk', json=_preview_body(**kwargs))


# -------------------------------------------------------------------------------------------------------------------- #
#                                   the creation matches what the preview showed                                       #
# -------------------------------------------------------------------------------------------------------------------- #
class TestTheCreationMatchesThePreview:
    """
    The reason the two routes share their builders

    A creation that generated its own names would eventually disagree with the preview, and the
    customer would only find out afterwards - with 48 wrongly named ports already stored.
    """

    def test_the_created_names_are_the_previewed_names(self, rest_api) -> None:
        """The same body through both routes"""
        previewed = _preview(rest_api, count=4, start_index=7).get_json()
        created = _bulk(rest_api, count=4, start_index=7).get_json()

        assert [port[PortKey.NAME.value] for port in created[BulkCreateKey.PORTS.value]] == \
            previewed[PortPreviewKey.FACES.value][0][PortPreviewKey.NAMES.value]

    def test_a_panel_creates_both_previewed_faces(self, rest_api) -> None:
        """Front and rear, each from its own syntax"""
        previewed = _preview(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n:02}', rear_syntax='R{n:02}', count=2,
        ).get_json()
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n:02}', rear_syntax='R{n:02}', count=2,
        ).get_json()

        previewed_names = [
            name for face in previewed[PortPreviewKey.FACES.value]
            for name in face[PortPreviewKey.NAMES.value]
        ]

        assert [port[PortKey.NAME.value] for port in created[BulkCreateKey.PORTS.value]] == previewed_names


# -------------------------------------------------------------------------------------------------------------------- #
#                                                 a standard device                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
class TestStandardBulkCreate:
    """n plain ports, no connections."""

    def test_it_creates_the_ports(self, rest_api, ports) -> None:
        """The ordinary case"""
        response = _bulk(rest_api, count=3)

        assert response.status_code == HTTPStatus.OK
        assert response.get_json()[BulkCreateKey.TOTAL_PORTS.value] == 3
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 3

    def test_every_port_is_a_single_sided_one(self, rest_api) -> None:
        """A standard device has no faces - the kind decides that, not the user"""
        created = _bulk(rest_api, count=2).get_json()

        assert {port[PortKey.SIDE.value] for port in created[BulkCreateKey.PORTS.value]} == {
            PortSide.SINGLE.value,
        }

    def test_it_creates_no_connections(self, rest_api) -> None:
        """Its ports connect to nothing internally"""
        created = _bulk(rest_api, count=2).get_json()

        assert created[BulkCreateKey.CONNECTIONS.value] == []
        assert created[BulkCreateKey.TOTAL_CONNECTIONS.value] == 0

    def test_the_shared_field_values_reach_every_port(self, rest_api) -> None:
        """A customer creating 48 uplinks wants them all described the same way"""
        created = _bulk(rest_api, count=3, description='Access port').get_json()

        assert {port[PortKey.DESCRIPTION.value] for port in created[BulkCreateKey.PORTS.value]} == {
            'Access port',
        }

    def test_an_invalid_select_value_is_refused_before_anything_is_written(self, rest_api, ports) -> None:
        """The same guard the single create applies - a PORT_TYPE id in the speed field"""
        response = _bulk(rest_api, count=3, speed=999999)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_the_ports_are_returned_in_creation_order(self, rest_api) -> None:
        """
        Mongo answers an $in in index order, not in the order asked for

        A batch read back scrambled would be unreadable beside a panel's pairing.
        """
        created = _bulk(rest_api, count=4).get_json()

        assert [port[PortKey.NAME.value] for port in created[BulkCreateKey.PORTS.value]] == [
            'Gi0/1', 'Gi0/2', 'Gi0/3', 'Gi0/4',
        ]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  a patch panel                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
class TestTheDeviceReadsBackInItsOwnOrder:
    """
    A bulk-created device lists its ports in the order the preview showed

    The preview lists the ports in order and the writer writes them in that order, so the READ is what
    has to keep it. Without a stored `port_number`, `get_ports_of_object` would sort every port of the
    batch equal and fall back to the name as a STRING.
    """

    def test_the_ports_list_numerically_not_lexicographically(self, rest_api, ports) -> None:
        """
        The failing case, at the size it actually shows up

        Below ten ports the string order and the numeric order agree, so a small fixture could not
        tell them apart.
        """
        del ports
        _bulk(rest_api, count=12)

        listed = rest_api.get(f'{PORTS_URL}/object/{OWNER_OBJECT_ID}').get_json()

        assert [port[PortKey.NAME.value] for port in listed] == [f'Gi0/{n}' for n in range(1, 13)]

    def test_every_created_port_carries_its_number(self, rest_api, ports) -> None:
        """What the ordering rests on."""
        del ports
        _bulk(rest_api, count=4)

        listed = rest_api.get(f'{PORTS_URL}/object/{OWNER_OBJECT_ID}').get_json()

        assert [port[PortKey.PORT_NUMBER.value] for port in listed] == [1, 2, 3, 4]

    def test_a_second_batch_continues_the_numbering(self, rest_api, ports) -> None:
        """Two batches on one device stay in one sequence rather than interleaving."""
        del ports
        _bulk(rest_api, count=2)
        _bulk(rest_api, count=2, start_index=3)

        listed = rest_api.get(f'{PORTS_URL}/object/{OWNER_OBJECT_ID}').get_json()

        assert [port[PortKey.PORT_NUMBER.value] for port in listed] == [1, 2, 3, 4]
        assert [port[PortKey.NAME.value] for port in listed] == ['Gi0/1', 'Gi0/2', 'Gi0/3', 'Gi0/4']

    def test_the_bulk_and_the_single_create_agree(self, rest_api, ports) -> None:
        """
        A hand-made port and a bulk-made one sort into one sequence

        `POST /ports/` accepts `port_number`, so a bulk-made port has to carry one too or the two would
        sort differently - on the same object, in the same panel.
        """
        del ports
        _bulk(rest_api, count=2)
        rest_api.post(f'{PORTS_URL}/', json={
            PortKey.OBJECT_ID.value: OWNER_OBJECT_ID,
            PortKey.NAME.value: 'Gi0/3',
            PortKey.PORT_NUMBER.value: 3,
        })

        listed = rest_api.get(f'{PORTS_URL}/object/{OWNER_OBJECT_ID}').get_json()

        assert [port[PortKey.NAME.value] for port in listed] == ['Gi0/1', 'Gi0/2', 'Gi0/3']


class TestPanelBulkCreate:
    """Two faces, paired by an INTERNAL connection each."""

    def test_it_creates_both_faces_and_one_connection_per_pair(self, rest_api, ports) -> None:
        """24 pairs would be 48 ports and 24 connections; here 2 pairs"""
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n}', rear_syntax='R{n}', count=2,
        ).get_json()

        assert created[BulkCreateKey.TOTAL_PORTS.value] == 4
        assert created[BulkCreateKey.TOTAL_CONNECTIONS.value] == 2
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 4

    def test_the_faces_are_stored_as_front_and_rear(self, rest_api) -> None:
        """Panel-ness is derived from the side, so this is what makes it a panel at all"""
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n}', rear_syntax='R{n}', count=2,
        ).get_json()

        sides = [port[PortKey.SIDE.value] for port in created[BulkCreateKey.PORTS.value]]

        assert sides == [PortSide.FRONT.value] * 2 + [PortSide.REAR.value] * 2

    def test_each_connection_joins_a_front_port_to_its_rear_counterpart(self, rest_api) -> None:
        """
        The pairing IS the connection, built from public_ids

        Front i is joined to rear i; the names are never consulted.
        """
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n}', rear_syntax='R{n}', count=2,
        ).get_json()

        ports_by_name = {
            port[PortKey.NAME.value]: port[PortKey.PUBLIC_ID.value]
            for port in created[BulkCreateKey.PORTS.value]
        }
        endpoints = [
            connection[PortConnectionKey.ENDPOINTS.value]
            for connection in created[BulkCreateKey.CONNECTIONS.value]
        ]

        assert sorted(endpoints) == sorted([
            sorted([ports_by_name['F1'], ports_by_name['R1']]),
            sorted([ports_by_name['F2'], ports_by_name['R2']]),
        ])

    def test_the_pairing_works_with_faces_named_nothing_alike(self, rest_api) -> None:
        """
        The concept forbids deriving the pairing from the names, and this is why it can

        These two faces share no naming scheme at all and still pair correctly.
        """
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='front-{n:02}', rear_syntax='B{n}', count=2,
        ).get_json()

        assert created[BulkCreateKey.TOTAL_CONNECTIONS.value] == 2

    def test_every_connection_is_internal_and_carries_no_cable_info(self, rest_api) -> None:
        """A panel's pairing is not a cable, and cable fields are refused on an INTERNAL connection"""
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n}', rear_syntax='R{n}', count=1,
        ).get_json()

        connection = created[BulkCreateKey.CONNECTIONS.value][0]

        assert connection[PortConnectionKey.CONNECTION_TYPE.value] == ConnectionType.INTERNAL.value
        assert connection.get(PortConnectionKey.CABLE_NAME.value) is None
        assert PortConnectionKey.CABLE_CI_ID.value not in connection

    def test_a_panel_without_a_rear_syntax_is_refused(self, rest_api, ports) -> None:
        """Its two faces are named separately"""
        response = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value, syntax='F{n}', count=2,
        )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_the_request_cannot_express_unequal_faces(self, rest_api) -> None:
        """
        §41's equal-front/rear-count rule needs no validator

        One count drives both faces, so an unequal panel is not a request the API accepts and then
        refuses - it is one that cannot be written down. A second count key is simply ignored.
        """
        created = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n}', rear_syntax='R{n}', count=3, rear_count=1,
        ).get_json()

        sides = [port[PortKey.SIDE.value] for port in created[BulkCreateKey.PORTS.value]]

        assert sides.count(PortSide.FRONT.value) == sides.count(PortSide.REAR.value) == 3


# -------------------------------------------------------------------------------------------------------------------- #
#                                          refused before anything is written                                          #
# -------------------------------------------------------------------------------------------------------------------- #
class TestCollisionsAreRefused:
    """The preview already knows, so the batch never starts."""

    def test_a_name_that_already_exists_refuses_the_whole_batch(self, rest_api, ports) -> None:
        """
        Not 'create the ones that fit'

        Letting the batch start and fail on the twelfth would leave a half-built device behind for no
        benefit, since the preview knows before the first write.
        """
        _seed_port(ports, 'Gi0/2')

        response = _bulk(rest_api, count=3)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 1

    def test_a_syntax_repeating_itself_refuses_the_whole_batch(self, rest_api, ports) -> None:
        """The unique index would refuse the second port mid-batch"""
        response = _bulk(rest_api, syntax='uplink', count=3)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_panel_colliding_on_one_face_only_is_still_refused(self, rest_api, ports) -> None:
        """A panel is not creatable if either of its faces is blocked"""
        _seed_port(ports, 'R1', PortSide.REAR.value)

        response = _bulk(
            rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
            syntax='F{n}', rear_syntax='R{n}', count=2,
        )

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_a_second_batch_may_continue_past_the_first(self, rest_api, ports) -> None:
        """The documented way out of a collision, end to end"""
        assert _bulk(rest_api, count=2).status_code == HTTPStatus.OK

        response = _bulk(rest_api, count=2, start_index=3)

        assert response.status_code == HTTPStatus.OK
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 4


# -------------------------------------------------------------------------------------------------------------------- #
#                                                   the refusals                                                       #
# -------------------------------------------------------------------------------------------------------------------- #
class TestRefusals:
    """The request contract, shared with the preview."""

    def test_no_upper_bound_on_the_batch_size(self, rest_api, ports) -> None:
        """
        Q28: the mockup's 1-96 is a hint, not a rule

        A 120-port chassis is a real device, and a cap would have to be lifted the first time somebody
        owned one.
        """
        assert _bulk(rest_api, count=120).status_code == HTTPStatus.OK
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 120

    @pytest.mark.parametrize('count', [0, -1, 'four'], ids=str)
    def test_an_unusable_count_is_refused(self, rest_api, count: Any) -> None:
        """A batch of nothing is not a batch"""
        assert _bulk(rest_api, count=count).status_code == HTTPStatus.BAD_REQUEST

    def test_an_unknown_token_is_refused(self, rest_api, ports) -> None:
        """The syntax validation is the preview's, shared"""
        assert _bulk(rest_api, syntax='Gi0/{slt}').status_code == HTTPStatus.BAD_REQUEST
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_missing_device_kind_is_refused(self, rest_api) -> None:
        """The assistant's first question, deliberately not defaulted"""
        assert _bulk(rest_api, device_kind=None).status_code == HTTPStatus.BAD_REQUEST

    def test_a_type_that_does_not_use_ports_is_refused(self, rest_api) -> None:
        """The same guard the single create applies"""
        response = _bulk(rest_api, object_id=PLAIN_OBJECT_ID)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'does not use ports' in response.get_json()['message']

    def test_a_missing_object_is_a_404(self, rest_api) -> None:
        """Nothing to create against"""
        assert _bulk(rest_api, object_id=MISSING_OBJECT_ID).status_code == HTTPStatus.NOT_FOUND


# -------------------------------------------------------------------------------------------------------------------- #
#                                   error mapping, and the two failure outcomes                                        #
# -------------------------------------------------------------------------------------------------------------------- #
def _raiser(error: Exception):
    """A replacement that always raises the given error."""
    def _raise(*_args: Any, **_kwargs: Any) -> None:
        raise error

    return _raise


class TestErrorMapping:
    """
    A failed batch has FOUR outcomes, and only one is the caller's to resolve

    A batch that lost a race for a name and was rolled back cleanly is a 400: the database is as it was
    and the caller may open the preview again and retry. A write that simply failed is a 500, rolled back
    or not - nothing about the request was wrong. A batch whose rollback could not finish is a 500 naming
    every id, because somebody has to go and remove them. A database outage is rolled back and then answered by the
    app's handlers (503 / 423) like every other outage. Conflating them is exactly what §37 forbids.
    """

    def test_a_denied_owner_is_403(self, rest_api, monkeypatch) -> None:
        """Creating ports changes what the owner object IS, so its ACL governs the batch"""
        monkeypatch.setattr(ObjectsManager, 'get_object', _raiser(AccessDeniedError('nope')))

        assert _bulk(rest_api).status_code == HTTPStatus.FORBIDDEN

    def test_a_manager_error_reading_the_existing_ports_is_500(self, rest_api, monkeypatch) -> None:
        """The collision pre-check reads them, and a failed read is a bad request, not a crash"""
        monkeypatch.setattr(
            PortsManager, 'get_ports_of_object', _raiser(PortsManagerGetError('boom')),
        )

        assert _bulk(rest_api).status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_an_unexpected_error_before_the_batch_is_500(self, rest_api, monkeypatch) -> None:
        """Not a 400: nothing is wrong with the request"""
        monkeypatch.setattr(PortsManager, 'get_ports_of_object', _raiser(RuntimeError('boom')))

        assert _bulk(rest_api).status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_a_lost_race_rolled_back_cleanly_is_400(self, rest_api, monkeypatch, ports) -> None:
        """
        A concurrent write took a previewed name: the database is as it was and the caller can retry

        The insert is refused AFTER the collision pre-check has passed, the way a real race lands, and
        the refusal is the typed duplicate the database layer raises, wrapped by the manager
        """
        refusal = DocumentInsertDuplicateKeyError('duplicate', key_pattern={PortKey.NAME.value: 1})
        failure = PortsManagerInsertError(refusal)
        failure.__cause__ = refusal
        monkeypatch.setattr(PortsManager, 'insert_many_items', _raiser(failure))

        response = _bulk(rest_api, count=3)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == BulkCreateError.ROLLED_BACK.format(
            reason=BulkCreateFailureReason.NAME_TAKEN.value,
        )
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_failed_write_rolled_back_cleanly_is_500(self, rest_api, monkeypatch, ports) -> None:
        """
        Nothing about the request was wrong, so it is not the caller's to fix - and the database's own
        text is not what the user reads
        """
        monkeypatch.setattr(PortsManager, 'insert_many_items', _raiser(RuntimeError("E11000 in 'framework.ports'")))

        response = _bulk(rest_api, count=3)

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert response.get_json()['message'] == BulkCreateError.ROLLED_BACK.format(
            reason=BulkCreateFailureReason.WRITE_FAILED.value,
        )
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_batch_whose_rollback_failed_is_500_naming_the_residue(
            self, rest_api, monkeypatch, ports) -> None:
        """
        The honest report §37 exists for

        The caller cannot fix this by editing anything, and the message has to name the ids so somebody
        can remove them by hand.
        """
        real_insert_many = PortsManager.insert_many_items

        def _store_two_then_fail(self, documents):
            # Two of the three reach the database, then the write reports a failure - as an unordered batch can
            real_insert_many(self, documents[:2])
            raise RuntimeError('write failed')

        monkeypatch.setattr(PortsManager, 'insert_many_items', _store_two_then_fail)
        monkeypatch.setattr(PortsManager, 'delete_many', _raiser(RuntimeError('cleanup failed')))

        response = _bulk(rest_api, count=3)

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
        assert 'left behind' in response.get_json()['message']
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 2

    @pytest.mark.parametrize('outage,status', [
        pytest.param(DocumentNetworkError('connection lost'), HTTPStatus.SERVICE_UNAVAILABLE, id='lost connection'),
        pytest.param(DocumentLockTimeoutError('locked'), HTTPStatus.LOCKED, id='lock timeout'),
    ])
    def test_an_outage_mid_batch_is_rolled_back_and_answered_by_the_app(
            self, rest_api, monkeypatch, ports, outage: Exception, status: HTTPStatus) -> None:
        """
        Not the batch's 500: the app's handlers answer an outage, so a client knows to retry

        The ports the write stored before the outage are rolled back first
        """
        real_insert_many = PortsManager.insert_many_items

        def _store_then_lose_the_database(self, documents):
            real_insert_many(self, documents)
            raise outage

        monkeypatch.setattr(PortsManager, 'insert_many_items', _store_then_lose_the_database)

        response = _bulk(rest_api, count=3)

        assert response.status_code == status
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0


# -------------------------------------------------------------------------------------------------------------------- #
#                                        DEVICE KIND - the object is one thing                                         #
# -------------------------------------------------------------------------------------------------------------------- #
class TestAFailedReadBackIsNoFailedCreate:
    """
    The batch is written before the created rows are read back for the answer

    A read-back that fails must not answer as if the creation had failed: a client told so would send the batch
    again and be refused for names that now exist. The answer is a success without the rows; the totals still say
    what was created
    """

    @pytest.mark.parametrize('method', ['get_ports_by_ids', 'find'], ids=['manager-read', 'database-read'])
    def test_the_ports_are_created_and_the_answer_carries_no_rows(self, rest_api, ports, monkeypatch,
                                                                  method: str) -> None:
        """The manager's read error, or the database's under it - both leave a 200 with the totals"""
        failure: Exception = PortsManagerGetError('boom') if method == 'get_ports_by_ids' else BaseManagerGetError('x')
        original_find = PortsManager.find

        def _failing_read_back(self, *args: Any, **kwargs: Any) -> Any:
            # The preview's reads go through other methods; only the read-back asks by public_id
            criteria: Any = kwargs.get('criteria') or (args[0] if args else {})
            if method == 'get_ports_by_ids' or PortKey.PUBLIC_ID.value in (criteria or {}):
                raise failure
            return original_find(self, *args, **kwargs)

        monkeypatch.setattr(PortsManager, method, _failing_read_back)

        response = _bulk(rest_api, count=3)

        assert response.status_code == HTTPStatus.OK
        assert response.get_json()[BulkCreateKey.PORTS.value] == []
        assert response.get_json()[BulkCreateKey.CONNECTIONS.value] == []
        assert response.get_json()[BulkCreateKey.TOTAL_PORTS.value] == 3
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 3

    def test_a_bug_in_the_read_back_is_still_a_500(self, rest_api, monkeypatch) -> None:
        """Only a failed read is tolerated - a programming error is not turned into a success"""
        monkeypatch.setattr(PortsManager, 'get_ports_by_ids', _raiser(RuntimeError('a bug')))

        assert _bulk(rest_api, count=2).status_code == HTTPStatus.INTERNAL_SERVER_ERROR


class TestBulkCreateRefusesTheOtherKind:
    """A batch may not make an object two kinds of device at once."""

    def test_a_panel_batch_is_refused_on_a_device(self, rest_api, ports) -> None:
        """Nothing is written - the refusal happens while the preview is being built"""
        ports.insert_one({'public_id': 7801, 'object_id': OWNER_OBJECT_ID, 'side': 'single', 'name': 'Gi0/1'})

        response = _bulk(rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
                         syntax='F{n}', rear_syntax='R{n}', count=2)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'patch panel' in response.get_json()['message']
        assert ports.count_documents({'object_id': OWNER_OBJECT_ID}) == 1

    def test_a_device_batch_is_refused_on_a_panel(self, rest_api, ports) -> None:
        """And the other way round"""
        ports.insert_one({'public_id': 7802, 'object_id': OWNER_OBJECT_ID, 'side': 'front', 'name': 'F1'})

        response = _bulk(rest_api, device_kind=PortDeviceKind.STANDARD.value, syntax='Gi0/{n}', count=2)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'ordinary device' in response.get_json()['message']

    def test_the_matching_kind_still_creates(self, rest_api, ports) -> None:
        """A second batch of the kind the object already is stays legal"""
        ports.insert_one({'public_id': 7803, 'object_id': OWNER_OBJECT_ID, 'side': 'single', 'name': 'Gi0/9'})

        response = _bulk(rest_api, device_kind=PortDeviceKind.STANDARD.value, syntax='Gi1/{n}', count=2)

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)


# -------------------------------------------------------------------------------------------------------------------- #
#                                   PER-FACE FIELD VALUES on a patch panel                                             #
# -------------------------------------------------------------------------------------------------------------------- #
PANEL_STATUS_OPTION_ID: int = 9860
PANEL_SPEED_OPTION_ID: int = 9861


@pytest.fixture(name='port_options')
def fixture_port_options(database_manager: MongoDatabaseManager, database_name: str):
    """Seeds one option of each list the port select fields draw from, and removes them after."""
    options = database_manager.get_collection(CmdbExtendableOption.COLLECTION, database_name)
    option_ids = [PANEL_STATUS_OPTION_ID, PANEL_SPEED_OPTION_ID]

    options.delete_many({'public_id': {'$in': option_ids}})
    options.insert_many([
        {'public_id': PANEL_STATUS_OPTION_ID, 'value': 'Up',
         'option_type': OptionType.PORT_STATUS.value, 'predefined': True},
        {'public_id': PANEL_SPEED_OPTION_ID, 'value': '1G',
         'option_type': OptionType.PORT_SPEED.value, 'predefined': True},
    ])

    yield

    options.delete_many({'public_id': {'$in': option_ids}})


class TestAPanelsFacesCarryTheirOwnValues:
    """A panel's rear ports are not the same equipment as its front ports.

    The four field values are settable per face: the unprefixed key is the value for BOTH faces, a
    `rear_*` key overrides it for the rear one - the shape `syntax` / `rear_syntax` already uses.
    """

    def _panel(self, rest_api, **values):
        """Creates a 2+2 panel with the given field values."""
        return _bulk(rest_api, device_kind=PortDeviceKind.PATCH_PANEL.value,
                     syntax='F{n}', rear_syntax='R{n}', count=2, **values)

    def _by_side(self, ports) -> dict:
        """The created ports grouped by face."""
        grouped: dict = {}
        for port in ports.find({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}):
            grouped.setdefault(port[PortKey.SIDE.value], []).append(port)

        return grouped

    def test_the_rear_face_takes_its_own_values(self, rest_api, ports) -> None:
        """Every rear port carries the rear values, every front port the unprefixed ones"""
        response = self._panel(rest_api, description='front side', rear_description='rear side')

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)

        grouped = self._by_side(ports)
        assert {port[PortKey.DESCRIPTION.value] for port in grouped['front']} == {'front side'}
        assert {port[PortKey.DESCRIPTION.value] for port in grouped['rear']} == {'rear side'}

    def test_an_unprefixed_value_applies_to_both_faces(self, rest_api, ports) -> None:
        """A panel described once still means the same on both sides"""
        self._panel(rest_api, description='both faces')

        grouped = self._by_side(ports)
        assert {port[PortKey.DESCRIPTION.value] for port in grouped['front']} == {'both faces'}
        assert {port[PortKey.DESCRIPTION.value] for port in grouped['rear']} == {'both faces'}

    def test_a_rear_key_overrides_only_the_field_it_names(self, rest_api, ports, port_options) -> None:
        """The rest of the rear face keeps the shared value rather than being emptied"""
        self._panel(rest_api, description='shared text', status=PANEL_STATUS_OPTION_ID,
                    rear_description='rear text')

        grouped = self._by_side(ports)
        rear = grouped['rear'][0]

        assert rear[PortKey.DESCRIPTION.value] == 'rear text'
        assert rear[PortKey.STATUS.value] == PANEL_STATUS_OPTION_ID

    def test_the_rear_select_values_are_validated_too(self, rest_api, ports, port_options) -> None:
        """A rear option id from the wrong list is refused, like an unprefixed one"""
        response = self._panel(rest_api, rear_status=PANEL_SPEED_OPTION_ID)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_standard_batch_ignores_the_rear_keys(self, rest_api, ports) -> None:
        """A device has one face, so a rear value has nothing to apply to"""
        response = _bulk(rest_api, device_kind=PortDeviceKind.STANDARD.value,
                         syntax='Gi0/{n}', count=2, description='device', rear_description='ignored')

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)
        assert {port[PortKey.DESCRIPTION.value]
                for port in ports.find({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID})} == {'device'}


# -------------------------------------------------------------------------------------------------------------------- #
#                                  the text cap and the batch size of the name preview                                 #
# -------------------------------------------------------------------------------------------------------------------- #
TEXT_CAP: int = 255
COUNT_CAP: int = 5000


class TestTheTextCapAndTheBatchSize:
    """The preview and the creation refuse the same inputs, and the creation writes nothing then."""

    @pytest.mark.parametrize('key', ['syntax', 'prefix', 'slot'])
    def test_an_input_over_the_cap_is_a_400_naming_it(self, rest_api, ports, key: str) -> None:
        """Each text input of the preview, one character over the cap"""
        value: str = 'Gi{n}' + 'x' * (TEXT_CAP - 4) if key == 'syntax' else 'x' * (TEXT_CAP + 1)

        for response in (_preview(rest_api, **{key: value}), _bulk(rest_api, **{key: value})):
            assert response.status_code == HTTPStatus.BAD_REQUEST
            assert f"'{key}'" in response.get_json()['message']

        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_prefix_that_is_not_text_is_a_400(self, rest_api) -> None:
        """It used to be str()-ed into every generated name"""
        response = _preview(rest_api, syntax='{prefix}-{n}', prefix={'a': 1})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert "'prefix' must be text" in response.get_json()['message']

    def test_a_generated_name_over_the_cap_is_a_400(self, rest_api, ports) -> None:
        """Every input fits, the name built from them does not - the preview refuses it, so does the creation"""
        body: dict[str, Any] = {'syntax': '{prefix}{n}', 'prefix': 'p' * 250, 'start_index': 1000000}

        for response in (_preview(rest_api, **body), _bulk(rest_api, **body)):
            assert response.status_code == HTTPStatus.BAD_REQUEST
            assert 'generated port names are longer than 255' in response.get_json()['message']

        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    def test_a_count_at_the_cap_is_accepted(self, rest_api) -> None:
        """5000 names preview fine"""
        response = _preview(rest_api, count=COUNT_CAP)

        assert response.status_code == HTTPStatus.OK

    def test_a_count_over_the_cap_is_a_400(self, rest_api, ports) -> None:
        """One more is refused before a single name is built - by the preview and by the creation"""
        for response in (_preview(rest_api, count=COUNT_CAP + 1), _bulk(rest_api, count=COUNT_CAP + 1)):
            assert response.status_code == HTTPStatus.BAD_REQUEST
            assert f'At most {COUNT_CAP} ports' in response.get_json()['message']

        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0

    @pytest.mark.parametrize('key', ['description', 'rear_description'])
    def test_a_description_over_the_cap_writes_nothing(self, rest_api, ports, key: str) -> None:
        """The creation's own text values, capped like a single port's"""
        response = _bulk(rest_api, **{key: 'd' * (TEXT_CAP + 1)})

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert f"'{key}'" in response.get_json()['message']
        assert ports.count_documents({PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}) == 0
