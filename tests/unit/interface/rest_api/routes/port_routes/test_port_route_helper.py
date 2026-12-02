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
Unit tests for the CmdbPort route guards

Pure tests: the managers are mocks and every helper is called inside a Flask request context, because
they abort. The guard that matters most is the owner-object ACL one - a port is stored outside its
owner's document, so nothing about it inherits the object's access control and each route has to ask
explicitly. That it goes through ``objects_manager.get_object`` (which runs verify_access) rather than
a bare read is asserted here
"""
from typing import Any
from unittest.mock import MagicMock

import pytest
from flask import Flask
from werkzeug.exceptions import HTTPException

from cmdb.models.extendable_option_model import OptionType
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
from cmdb.models.port_interface_link_model import PortInterfaceLinkKey
from cmdb.models.port_model import PortKey, PortSide
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS
from cmdb.models.access_model import AccessControlPermission
from cmdb.interface.rest_api.routes.port_routes import port_interface_link_helper as link_helper_module
from cmdb.interface.rest_api.routes.port_routes.port_route_constants import PortRequestKey
from cmdb.interface.rest_api.routes.port_routes.port_route_constants import PORT_CONNECTED_KEY
from cmdb.interface.rest_api.routes.port_routes.port_interface_link_constants import (
    INTERFACE_ROW_KEY,
    PORT_INTERFACE_LINKS_KEY,
)
from cmdb.interface.rest_api.routes.port_routes.port_bulk_helper import (
    abort_bulk_action,
    get_selection_or_abort,
    read_ports_by_id,
)
from cmdb.interface.rest_api.routes.port_routes.port_interface_link_helper import (
    enforce_interface_on_port_object,
    with_interface_links,
    read_assignable_candidate_objects,
    read_assignable_lookups,
    get_interface_row_or_abort,
)
from cmdb.framework.port.name_syntax_constants import PortDeviceKind
from cmdb.interface.rest_api.routes.port_routes.port_bulk_helper import (
    build_values_by_side,
    rear_select_payload,
)
from cmdb.interface.rest_api.routes.port_routes.port_route_helper import (
    current_port_kind,
    port_kind_blocker,
    port_kind_of_side,
    build_port_candidate,
    with_connected_flag,
    enforce_port_name_available,
    enforce_select_values,
    enforce_type_uses_ports,
    get_accessible_owner_or_abort,
    get_port_or_abort,
    get_requested_name_or_abort,
    get_requested_side_or_abort,
    refuse_owner_change,
    enforce_bulk_port_kind,
    enforce_port_kind,
    order_by_ids,
    PORT_READ_ERRORS,
    PORT_DELETE_ERRORS,
)
# -------------------------------------------------------------------------------------------------------------------- #
# Several tests take the 'ctx' fixture purely for its side effect - it opens the request context the
# helpers' abort() needs - and never touch what it yields
# pylint: disable=unused-argument
# -------------------------------------------------------------------------------------------------------------------- #

HTTP_BAD_REQUEST: int = 400
HTTP_NOT_FOUND: int = 404

OBJECT_ID: int = 6000
TYPE_ID: int = 6001
PORT_ID: int = 6002
OTHER_PORT_ID: int = 6003
PORT_NAME: str = 'Gi0/1'


@pytest.fixture(name='ctx')
def fixture_ctx():
    """A request context, so the helpers' abort() has somewhere to raise from."""
    app = Flask(__name__)

    with app.test_request_context('/ports/'):
        yield


def _port(**overrides: Any) -> dict[str, Any]:
    """A stored port document."""
    port: dict[str, Any] = {
        PortKey.PUBLIC_ID.value: PORT_ID,
        PortKey.OBJECT_ID.value: OBJECT_ID,
        PortKey.SIDE.value: PortSide.SINGLE.value,
        PortKey.NAME.value: PORT_NAME,
    }
    port.update(overrides)

    return port


def _ports_manager(port: dict[str, Any] | None = None, by_name: dict[str, Any] | None = None) -> MagicMock:
    """A PortsManager stand-in."""
    manager = MagicMock(name='ports_manager')
    manager.get_item.return_value = port
    manager.get_port_by_name.return_value = by_name

    return manager


def _objects_manager(owner: dict[str, Any] | None = None, error: Exception | None = None) -> MagicMock:
    """An ObjectsManager stand-in; `error` is what get_object raises (e.g. AccessDeniedError)."""
    manager = MagicMock(name='objects_manager')

    if error is not None:
        manager.get_object.side_effect = error
    else:
        manager.get_object.return_value = owner

    return manager


def _types_manager(type_doc: dict[str, Any] | None) -> MagicMock:
    """A TypesManager stand-in."""
    manager = MagicMock(name='types_manager')
    manager.get_type.return_value = type_doc

    return manager


def _options_manager(option: dict[str, Any] | None) -> MagicMock:
    """An ExtendableOptionsManager stand-in."""
    manager = MagicMock(name='extendable_options_manager')
    manager.get_one_by.return_value = option

    return manager


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  get_port_or_abort                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGetPortOrAbort:
    """The single-port lookup."""

    def test_returns_the_stored_port(self, ctx) -> None:
        """The ordinary case"""
        assert get_port_or_abort(_ports_manager(_port()), PORT_ID)[PortKey.NAME.value] == PORT_NAME

    def test_aborts_404_for_a_missing_port(self, ctx) -> None:
        """A port that does not exist is a 404, not an empty 200"""
        with pytest.raises(HTTPException) as exc_info:
            get_port_or_abort(_ports_manager(None), PORT_ID)

        assert exc_info.value.code == HTTP_NOT_FOUND


# -------------------------------------------------------------------------------------------------------------------- #
#                                          get_accessible_owner_or_abort                                               #
# -------------------------------------------------------------------------------------------------------------------- #
class TestGetAccessibleOwnerOrAbort:
    """The guard nothing else performs for a port."""

    def test_reads_the_owner_through_the_acl_aware_getter(self, ctx) -> None:
        """
        The ACL is applied by objects_manager.get_object, which runs verify_access

        A bare collection read would hand the ports of an invisible object over, so the helper must
        pass the user AND the permission - asserted here rather than assumed.
        """
        objects_manager = _objects_manager({'public_id': OBJECT_ID})
        user = MagicMock()

        owner = get_accessible_owner_or_abort(
            objects_manager, OBJECT_ID, user, AccessControlPermission.READ,
        )

        assert owner['public_id'] == OBJECT_ID
        objects_manager.get_object.assert_called_once_with(OBJECT_ID, user, AccessControlPermission.READ)

    def test_passes_the_requested_permission_through(self, ctx) -> None:
        """A write asks for UPDATE on the owner, a read for READ"""
        objects_manager = _objects_manager({'public_id': OBJECT_ID})

        get_accessible_owner_or_abort(objects_manager, OBJECT_ID, MagicMock(), AccessControlPermission.UPDATE)

        assert objects_manager.get_object.call_args.args[2] == AccessControlPermission.UPDATE

    def test_aborts_404_for_a_missing_owner(self, ctx) -> None:
        """A port cannot belong to an object that does not exist"""
        with pytest.raises(HTTPException) as exc_info:
            get_accessible_owner_or_abort(_objects_manager(None), OBJECT_ID, MagicMock(),
                                          AccessControlPermission.READ)

        assert exc_info.value.code == HTTP_NOT_FOUND

    @pytest.mark.parametrize('object_id', [None, 'x', 1.5], ids=['none', 'string', 'float'])
    def test_aborts_400_for_a_non_integer_owner_id(self, ctx, object_id: Any) -> None:
        """A body that names no usable owner is a bad request, and costs no query"""
        objects_manager = _objects_manager({'public_id': OBJECT_ID})

        with pytest.raises(HTTPException) as exc_info:
            get_accessible_owner_or_abort(objects_manager, object_id, MagicMock(),
                                          AccessControlPermission.READ)

        assert exc_info.value.code == HTTP_BAD_REQUEST
        objects_manager.get_object.assert_not_called()

    def test_lets_an_access_denied_error_propagate(self, ctx) -> None:
        """
        The routes map AccessDeniedError to 403; swallowing it here would turn it into a 404

        Those two answers say very different things about an object the caller may not see.
        """
        class _Denied(Exception):
            """Stands in for AccessDeniedError."""

        with pytest.raises(_Denied):
            get_accessible_owner_or_abort(_objects_manager(error=_Denied('nope')), OBJECT_ID,
                                          MagicMock(), AccessControlPermission.READ)


# -------------------------------------------------------------------------------------------------------------------- #
#                                             enforce_type_uses_ports                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
class TestEnforceTypeUsesPorts:
    """A Type's uses_ports flag decides whether its objects may carry ports."""

    def test_passes_for_a_port_bearing_type(self, ctx) -> None:
        """uses_ports true is the only value that allows a port"""
        enforce_type_uses_ports(_types_manager({TypeSchemaKey.USES_PORTS.value: True}),
                               {'public_id': OBJECT_ID, 'type_id': TYPE_ID})

    @pytest.mark.parametrize('flag', [False, None, 'true', 1], ids=['false', 'absent', 'string', 'int'])
    def test_aborts_400_unless_the_flag_is_really_true(self, ctx, flag: Any) -> None:
        """
        Compared with `is not True`, so a lenient spelling does not open the feature

        A stored `'true'` or `1` means the type was written by something that did not normalise the
        flag, and a port created on it would be invisible in the UI anyway.
        """
        type_doc = {} if flag is None else {TypeSchemaKey.USES_PORTS.value: flag}

        with pytest.raises(HTTPException) as exc_info:
            enforce_type_uses_ports(_types_manager(type_doc), {'public_id': OBJECT_ID, 'type_id': TYPE_ID})

        assert exc_info.value.code == HTTP_BAD_REQUEST

    def test_aborts_400_when_the_type_is_missing(self, ctx) -> None:
        """An object whose type vanished cannot be given ports"""
        with pytest.raises(HTTPException) as exc_info:
            enforce_type_uses_ports(_types_manager(None), {'public_id': OBJECT_ID, 'type_id': TYPE_ID})

        assert exc_info.value.code == HTTP_BAD_REQUEST

    def test_aborts_400_without_reading_a_non_integer_type_id(self, ctx) -> None:
        """A malformed object document costs no query"""
        types_manager = _types_manager({TypeSchemaKey.USES_PORTS.value: True})

        with pytest.raises(HTTPException):
            enforce_type_uses_ports(types_manager, {'public_id': OBJECT_ID, 'type_id': None})

        types_manager.get_type.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                           enforce_port_name_available                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class TestEnforcePortNameAvailable:
    """The readable half of the uniqueness rule."""

    def test_passes_when_the_name_is_free(self, ctx) -> None:
        """Nothing stored under that name on this face"""
        enforce_port_name_available(_ports_manager(by_name=None), OBJECT_ID, PortSide.SINGLE.value, PORT_NAME)

    def test_aborts_400_when_the_name_is_taken(self, ctx) -> None:
        """The ordinary duplicate, refused with a message naming the port and the side"""
        manager = _ports_manager(by_name=_port(**{PortKey.PUBLIC_ID.value: OTHER_PORT_ID}))

        with pytest.raises(HTTPException) as exc_info:
            enforce_port_name_available(manager, OBJECT_ID, PortSide.SINGLE.value, PORT_NAME)

        assert exc_info.value.code == HTTP_BAD_REQUEST
        assert PORT_NAME in exc_info.value.description

    def test_a_port_does_not_clash_with_itself(self, ctx) -> None:
        """An update that keeps the name has to be allowed"""
        manager = _ports_manager(by_name=_port())

        enforce_port_name_available(manager, OBJECT_ID, PortSide.SINGLE.value, PORT_NAME, exclude_id=PORT_ID)

    def test_looks_the_name_up_on_the_given_face(self, ctx) -> None:
        """
        The lookup is per side, which is what lets a panel have a front 1 and a rear 1

        A lookup that ignored the side would refuse the second face of every patch panel.
        """
        manager = _ports_manager(by_name=None)

        enforce_port_name_available(manager, OBJECT_ID, PortSide.FRONT.value, PORT_NAME)

        manager.get_port_by_name.assert_called_once_with(OBJECT_ID, PortSide.FRONT.value, PORT_NAME)


# -------------------------------------------------------------------------------------------------------------------- #
#                                              enforce_select_values                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
class TestEnforceSelectValues:
    """Every select value has to be an option of its own list."""

    def test_passes_when_no_select_value_is_given(self, ctx) -> None:
        """All three selects are optional, so an empty body costs no query"""
        manager = _options_manager(None)

        enforce_select_values(manager, {})

        manager.get_one_by.assert_not_called()

    def test_passes_for_an_option_of_the_right_list(self, ctx) -> None:
        """The ordinary case"""
        enforce_select_values(_options_manager({'public_id': 11}),
                             {PortRequestKey.STATUS.value: 11})

    def test_queries_the_option_type_the_field_draws_from(self, ctx) -> None:
        """
        Which list each field uses is declared once, by the port model

        Without the option_type in the query a PORT_TYPE id would pass as a speed and then be rendered
        as one.
        """
        manager = _options_manager({'public_id': 12})

        enforce_select_values(manager, {PortRequestKey.SPEED.value: 12})

        criteria = manager.get_one_by.call_args.args[0]
        assert criteria['option_type'] == OptionType.PORT_SPEED.value

    def test_aborts_400_for_an_unknown_option(self, ctx) -> None:
        """An id nothing answers to is refused rather than stored"""
        with pytest.raises(HTTPException) as exc_info:
            enforce_select_values(_options_manager(None), {PortRequestKey.PORT_TYPE.value: 999})

        assert exc_info.value.code == HTTP_BAD_REQUEST

    @pytest.mark.parametrize('value', ['11', 1.5, [11]], ids=['string', 'float', 'list'])
    def test_aborts_400_for_a_non_integer_value(self, ctx, value: Any) -> None:
        """The field stores a public_id, so anything else is refused without a query"""
        manager = _options_manager({'public_id': 11})

        with pytest.raises(HTTPException):
            enforce_select_values(manager, {PortRequestKey.STATUS.value: value})

        manager.get_one_by.assert_not_called()

    def test_checks_every_select_field(self, ctx) -> None:
        """Three fields, three lists - a body setting all three pays three lookups"""
        manager = _options_manager({'public_id': 1})

        enforce_select_values(manager, {
            PortRequestKey.STATUS.value: 1,
            PortRequestKey.PORT_TYPE.value: 2,
            PortRequestKey.SPEED.value: 3,
        })

        assert manager.get_one_by.call_count == 3


# -------------------------------------------------------------------------------------------------------------------- #
#                                      name / side / immutability / candidate                                          #
# -------------------------------------------------------------------------------------------------------------------- #
class TestRequestedNameAndSide:
    """What a body may say about the two identifying fields."""

    def test_returns_the_name(self, ctx) -> None:
        """The ordinary case"""
        assert get_requested_name_or_abort({PortRequestKey.NAME.value: PORT_NAME}) == PORT_NAME

    @pytest.mark.parametrize('name', [None, '', '   ', 7], ids=['absent', 'empty', 'blank', 'int'])
    def test_aborts_400_without_a_usable_name(self, ctx, name: Any) -> None:
        """The name is the port's identifier within its face, so a blank one is not usable"""
        with pytest.raises(HTTPException) as exc_info:
            get_requested_name_or_abort({} if name is None else {PortRequestKey.NAME.value: name})

        assert exc_info.value.code == HTTP_BAD_REQUEST

    def test_an_absent_side_reads_as_single(self, ctx) -> None:
        """Every client except the patch-panel assistant sends no side at all"""
        assert get_requested_side_or_abort({}) == PortSide.SINGLE.value

    @pytest.mark.parametrize('side', [PortSide.FRONT.value, PortSide.REAR.value])
    def test_a_panel_side_is_accepted(self, ctx, side: str) -> None:
        """The creation assistant is what sets front/rear"""
        assert get_requested_side_or_abort({PortRequestKey.SIDE.value: side}) == side

    def test_aborts_400_for_an_unknown_side(self, ctx) -> None:
        """The unique index keys on the side, so a free-text value would be its own name space"""
        with pytest.raises(HTTPException) as exc_info:
            get_requested_side_or_abort({PortRequestKey.SIDE.value: 'middle'})

        assert exc_info.value.code == HTTP_BAD_REQUEST


class TestRefuseOwnerChange:
    """The two immutable fields."""

    def test_passes_when_the_payload_repeats_the_stored_values(self, ctx) -> None:
        """
        The routes take the whole port, so a client round-tripping a GET must not be punished

        Refusing an unchanged value would make the obvious client behaviour impossible.
        """
        refuse_owner_change(_port(), {
            PortRequestKey.OBJECT_ID.value: OBJECT_ID,
            PortRequestKey.SIDE.value: PortSide.SINGLE.value,
        })

    def test_passes_when_the_payload_omits_them(self, ctx) -> None:
        """A body that says nothing about them changes nothing"""
        refuse_owner_change(_port(), {})

    def test_aborts_400_on_a_different_owner(self, ctx) -> None:
        """Moving a port to another object would need that object's ACL and type flag checked"""
        with pytest.raises(HTTPException) as exc_info:
            refuse_owner_change(_port(), {PortRequestKey.OBJECT_ID.value: 9999})

        assert exc_info.value.code == HTTP_BAD_REQUEST

    def test_aborts_400_on_a_different_side(self, ctx) -> None:
        """
        Refused rather than ignored, so the caller learns the edit did nothing

        Moving the side moves the port into another face's name space, where its name may be taken -
        the unique index would then refuse the write with a duplicate-key error instead.
        """
        with pytest.raises(HTTPException) as exc_info:
            refuse_owner_change(_port(), {PortRequestKey.SIDE.value: PortSide.REAR.value})

        assert exc_info.value.code == HTTP_BAD_REQUEST


class TestBuildPortCandidate:
    """The document a write stores."""

    def test_carries_the_user_facing_fields(self, ctx) -> None:
        """Everything a request owns, and the owner and side the caller resolved"""
        candidate = build_port_candidate(OBJECT_ID, PortSide.FRONT.value, PORT_NAME, {
            PortRequestKey.PORT_NUMBER.value: 3,
            PortRequestKey.STATUS.value: 11,
            PortRequestKey.PORT_TYPE.value: 12,
            PortRequestKey.SPEED.value: 13,
            PortRequestKey.DESCRIPTION.value: 'uplink',
        })

        assert candidate == {
            PortKey.OBJECT_ID.value: OBJECT_ID,
            PortKey.SIDE.value: PortSide.FRONT.value,
            PortKey.NAME.value: PORT_NAME,
            PortKey.PORT_NUMBER.value: 3,
            PortKey.STATUS.value: 11,
            PortKey.PORT_TYPE.value: 12,
            PortKey.SPEED.value: 13,
            PortKey.DESCRIPTION.value: 'uplink',
        }

    def test_ignores_the_server_owned_keys_in_the_payload(self, ctx) -> None:
        """
        A payload public_id or audit stamp must never reach the document

        The caller fills those in from the URL, the stored port or the request user.
        """
        candidate = build_port_candidate(OBJECT_ID, PortSide.SINGLE.value, PORT_NAME, {
            PortKey.PUBLIC_ID.value: 4242,
            PortKey.AUTHOR_ID.value: 99,
            PortKey.CREATION_TIME.value: 'yesterday',
            PortKey.LAST_EDIT_TIME.value: 'tomorrow',
        })

        assert PortKey.PUBLIC_ID.value not in candidate
        assert PortKey.AUTHOR_ID.value not in candidate
        assert PortKey.CREATION_TIME.value not in candidate
        assert PortKey.LAST_EDIT_TIME.value not in candidate

    def test_optional_fields_default_to_none(self, ctx) -> None:
        """A minimal body still produces a complete document"""
        candidate = build_port_candidate(OBJECT_ID, PortSide.SINGLE.value, PORT_NAME, {})

        assert candidate[PortKey.PORT_NUMBER.value] is None
        assert candidate[PortKey.DESCRIPTION.value] is None


# -------------------------------------------------------------------------------------------------------------------- #
#                                             the derived connected flag                                               #
# -------------------------------------------------------------------------------------------------------------------- #
CONNECTED_PORT_ID: int = 6100
PEER_PORT_ID: int = 6101


def _connections_manager(connections: list[dict[str, Any]] | None = None) -> MagicMock:
    """A PortConnectionsManager stand-in answering with the given connections."""
    manager = MagicMock(name='port_connections_manager')
    manager.get_connections_of_ports.return_value = connections or []

    return manager


class TestWithConnectedFlag:
    """The read side of `connected` - derived per response, never stored."""

    def test_the_whole_page_is_resolved_in_one_query(self) -> None:
        """
        One batched $in, not one query per port

        A 48-port switch would otherwise cost 48 reads to answer a question a single indexed predicate
        answers - and the plain multikey index on `endpoints` exists for exactly this.
        """
        manager = _connections_manager()

        with_connected_flag(manager, [_port(), _port(**{PortKey.PUBLIC_ID.value: OTHER_PORT_ID})])

        manager.get_connections_of_ports.assert_called_once_with([PORT_ID, OTHER_PORT_ID])

    def test_a_connected_port_is_flagged(self) -> None:
        """The flag the ports panel renders as 'Connected'"""
        manager = _connections_manager([{'endpoints': [PORT_ID, PEER_PORT_ID]}])

        ports = with_connected_flag(manager, [_port()])

        assert ports[0][PORT_CONNECTED_KEY] is True

    def test_a_free_port_is_flagged_false(self) -> None:
        """'Free' is a normal state and gets an explicit false, never a missing key"""
        ports = with_connected_flag(_connections_manager(), [_port()])

        assert ports[0][PORT_CONNECTED_KEY] is False

    def test_an_empty_page_asks_for_nothing(self) -> None:
        """
        An object with no ports is the common case on every object view that does not use them

        The helper hands an empty id list down; `get_connections_of_ports` short-circuits it without
        touching the database (asserted in test_port_connections_manager), so the guard lives in one
        place rather than being restated here.
        """
        manager = _connections_manager()

        assert with_connected_flag(manager, []) == []
        manager.get_connections_of_ports.assert_called_once_with([])

    def test_a_port_without_a_usable_id_is_left_out_of_the_query(self) -> None:
        """A drifted row must not put a null into the $in"""
        manager = _connections_manager()

        with_connected_flag(manager, [_port(**{PortKey.PUBLIC_ID.value: None}), _port()])

        assert manager.get_connections_of_ports.call_args.args[0] == [PORT_ID]


# -------------------------------------------------------------------------------------------------------------------- #
#                                       the interface-link write guards                                                #
# -------------------------------------------------------------------------------------------------------------------- #
INTERFACE_OBJECT_ID: int = 6300
ROW_ID: int = 4


class TestGetInterfaceRowOrAbort:
    """Resolving the row a create names, before the link is written."""

    @pytest.mark.parametrize('object_id', [None, 'not-an-id', 1.5], ids=str)
    def test_a_non_integer_object_id_is_a_404_without_a_read(self, ctx, object_id: Any) -> None:
        """
        A body can carry anything, so the id is checked before it reaches the manager

        Reading with a non-integer would either raise or silently match nothing, and the caller would
        be told the row is missing rather than that their id is not an id.
        """
        objects_manager = MagicMock(name='objects_manager')

        with pytest.raises(HTTPException) as raised:
            get_interface_row_or_abort(objects_manager, object_id, 'dg-ipam-interface', ROW_ID)

        assert raised.value.code == HTTP_NOT_FOUND
        objects_manager.get_object.assert_not_called()

    def test_a_missing_object_is_a_404(self, ctx) -> None:
        """Nothing to link to"""
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = None

        with pytest.raises(HTTPException) as raised:
            get_interface_row_or_abort(objects_manager, INTERFACE_OBJECT_ID, 'dg-ipam-interface', ROW_ID)

        assert raised.value.code == HTTP_NOT_FOUND

    def test_a_missing_row_is_a_400(self, ctx) -> None:
        """
        Creating an already-dangling link is refused - unlike one that goes dangling later

        400 rather than 404 because the OBJECT is there; it is the request that names a row it does
        not hold.
        """
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = {'public_id': INTERFACE_OBJECT_ID}

        with pytest.raises(HTTPException) as raised:
            get_interface_row_or_abort(objects_manager, INTERFACE_OBJECT_ID, 'dg-ipam-interface', ROW_ID)

        assert raised.value.code == HTTP_BAD_REQUEST

    def test_an_existing_row_is_returned(self, ctx) -> None:
        """The ordinary case"""
        row = {'multi_data_id': ROW_ID, 'data': []}
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = {
            'public_id': INTERFACE_OBJECT_ID,
            'multi_data_sections': [{'section_id': 'dg-ipam-interface', 'values': [row]}],
        }

        assert get_interface_row_or_abort(
            objects_manager, INTERFACE_OBJECT_ID, 'dg-ipam-interface', ROW_ID,
        ) is row


# -------------------------------------------------------------------------------------------------------------------- #
#                                            the picker's candidate reads                                              #
# -------------------------------------------------------------------------------------------------------------------- #
CAPABLE_TYPE_ID: int = 7701
OWNER_OBJECT_ID: int = 7801
FOREIGN_OBJECT_ID: int = 7802
GUARDED_PORT_ID: int = 7901


class TestReadAssignableCandidateObjects:
    """
    Which CmdbObjects the picker is allowed to offer rows from

    Exactly one, always: a port may only be linked to its own object's interfaces, so the earlier wide
    scope (every interface-bearing object, ACL-filtered by type) is gone rather than defaulted off.
    """

    def test_it_reads_only_the_ports_own_object(self) -> None:
        """One document read - the object whose ACL the caller already passed to reach the route"""
        owner = {'public_id': OWNER_OBJECT_ID}
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = owner

        candidates = read_assignable_candidate_objects(objects_manager, OWNER_OBJECT_ID)

        assert candidates == [owner]
        objects_manager.get_object.assert_called_once_with(OWNER_OBJECT_ID, as_dict=True)

    def test_it_never_queries_the_object_collection(self) -> None:
        """
        There is no candidate SET any more, so there is nothing to filter

        A find_objects call here would mean some other object could still be reached.
        """
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = {'public_id': OWNER_OBJECT_ID}

        read_assignable_candidate_objects(objects_manager, OWNER_OBJECT_ID)

        objects_manager.find_objects.assert_not_called()

    def test_a_missing_owner_offers_nothing(self) -> None:
        """A port whose object is gone has nothing to offer, which is not an error here"""
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = None

        assert read_assignable_candidate_objects(objects_manager, OWNER_OBJECT_ID) == []


class TestEnforceInterfaceOnPortObject:
    """
    A port may only be linked to its own object's interfaces

    The picker only ever offers that object, but the picker is a convenience - this is the rule, and
    it is what a hand-written POST meets.
    """

    @staticmethod
    def _port() -> dict:
        """The CmdbPort the link is being created on."""
        return {PortKey.PUBLIC_ID.value: GUARDED_PORT_ID, PortKey.OBJECT_ID.value: OWNER_OBJECT_ID}

    @staticmethod
    def _candidate(interface_object_id) -> dict:
        """The link document being built."""
        return {PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value: interface_object_id}

    def test_the_ports_own_object_passes(self, ctx) -> None:
        """The only shape the picker can produce."""
        del ctx

        assert enforce_interface_on_port_object(
            self._port(), self._candidate(OWNER_OBJECT_ID),
        ) is None

    def test_another_object_is_refused(self, ctx) -> None:
        """Refused for being a different device, whether or not the row exists on it."""
        del ctx

        with pytest.raises(HTTPException) as caught:
            enforce_interface_on_port_object(self._port(), self._candidate(FOREIGN_OBJECT_ID))

        assert caught.value.code == 400

    def test_the_refusal_names_both_objects(self, ctx) -> None:
        """A client has to see which object it should have asked for."""
        del ctx

        with pytest.raises(HTTPException) as caught:
            enforce_interface_on_port_object(self._port(), self._candidate(FOREIGN_OBJECT_ID))

        assert str(OWNER_OBJECT_ID) in caught.value.description
        assert str(FOREIGN_OBJECT_ID) in caught.value.description

    @pytest.mark.parametrize('interface_object_id', [None, 'not-an-id'])
    def test_an_unusable_object_id_is_refused(self, ctx, interface_object_id) -> None:
        """
        A missing or malformed id is not the port's object either

        It is refused here rather than reaching the row read, so the message says which object was
        expected instead of reporting a missing one.
        """
        del ctx

        with pytest.raises(HTTPException) as caught:
            enforce_interface_on_port_object(self._port(), self._candidate(interface_object_id))

        assert caught.value.code == 400


class TestReadAssignableLookups:
    """The two bulk lookups a page of rows displays."""

    def test_no_candidates_asks_nothing(self) -> None:
        """An empty page must not cost two queries"""
        objects_manager = MagicMock(name='objects_manager')
        types_manager = MagicMock(name='types_manager')

        assert read_assignable_lookups(objects_manager, types_manager, [], NO_HIDDEN_OBJECTS) == ({}, {})
        objects_manager.get_summary_lines_lookup.assert_not_called()
        types_manager.get_types_lookup.assert_not_called()

    def test_the_documents_in_hand_are_reused(self) -> None:
        """The summary lines are composed from the documents already read, not from a second load"""
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_summary_lines_lookup.return_value = {OWNER_OBJECT_ID: 'Switch / edge-01'}
        types_manager = MagicMock(name='types_manager')
        types_manager.get_types_lookup.return_value = {CAPABLE_TYPE_ID: MagicMock(label='Switch')}
        candidates = [{'public_id': OWNER_OBJECT_ID, 'type_id': CAPABLE_TYPE_ID}]

        type_labels, summary_lines = read_assignable_lookups(
            objects_manager, types_manager, candidates, NO_HIDDEN_OBJECTS,
        )

        assert (type_labels, summary_lines) == ({CAPABLE_TYPE_ID: 'Switch'},
                                                {OWNER_OBJECT_ID: 'Switch / edge-01'})
        assert objects_manager.get_summary_lines_lookup.call_args.kwargs['object_docs'] is candidates


# -------------------------------------------------------------------------------------------------------------------- #
#                                       the interface links of a port read                                            #
# -------------------------------------------------------------------------------------------------------------------- #
LINK_SECTION_ID: str = 'dg-ipam-interface'
LINK_ROW_ID: int = 7
OTHER_ROW_ID: int = 8


def _link(port_id: int, row_id: int, interface_object_id: int = OBJECT_ID, **overrides: Any) -> dict[str, Any]:
    """A stored port <-> interface link document."""
    link: dict[str, Any] = {
        PortInterfaceLinkKey.PUBLIC_ID.value: 900 + row_id,
        PortInterfaceLinkKey.PORT_ID.value: port_id,
        PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value: interface_object_id,
        PortInterfaceLinkKey.INTERFACE_SECTION_ID.value: LINK_SECTION_ID,
        PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID.value: row_id,
    }
    link.update(overrides)

    return link


def _owner_with_rows(*row_ids: int) -> dict[str, Any]:
    """The owner CmdbObject carrying the interface rows the links address."""
    return {
        CmdbObjectKey.PUBLIC_ID.value: OBJECT_ID,
        CmdbObjectKey.MULTI_DATA_SECTIONS.value: [{
            'section_id': LINK_SECTION_ID,
            'values': [
                {'multi_data_id': row_id, 'data': [{'name': 'dg-ipam-interface-ip', 'value': f'10.0.0.{row_id}'}]}
                for row_id in row_ids
            ],
        }],
    }


def _links_manager(links: list[dict[str, Any]]) -> MagicMock:
    """A PortInterfaceLinksManager stand-in."""
    manager = MagicMock(name='port_interface_links_manager')
    manager.get_links_of_ports.return_value = links

    return manager


class TestWithInterfaceLinks:
    """
    Both port reads answer with each port's interface links attached

    The ports panel shows a port's addresses next to the port, so the alternative is one follow-up
    request per port - 48 of them for a switch.
    """

    def test_each_port_gets_its_own_links(self) -> None:
        """Grouped by port_id, not handed to every port of the page"""
        links_manager = _links_manager([
            _link(PORT_ID, LINK_ROW_ID), _link(OTHER_PORT_ID, OTHER_ROW_ID),
        ])
        ports = [_port(), _port(**{PortKey.PUBLIC_ID.value: OTHER_PORT_ID})]

        with_interface_links(links_manager, MagicMock(), ports, _owner_with_rows(LINK_ROW_ID, OTHER_ROW_ID))

        assert [link[PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID.value]
                for link in ports[0][PORT_INTERFACE_LINKS_KEY]] == [LINK_ROW_ID]
        assert [link[PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID.value]
                for link in ports[1][PORT_INTERFACE_LINKS_KEY]] == [OTHER_ROW_ID]

    def test_a_port_with_several_links_keeps_them_all(self) -> None:
        """A bond member or a stack of VLAN sub-interfaces is the N:M case the feature exists for"""
        links_manager = _links_manager([_link(PORT_ID, LINK_ROW_ID), _link(PORT_ID, OTHER_ROW_ID)])
        ports = [_port()]

        with_interface_links(links_manager, MagicMock(), ports, _owner_with_rows(LINK_ROW_ID, OTHER_ROW_ID))

        assert len(ports[0][PORT_INTERFACE_LINKS_KEY]) == 2

    def test_a_port_without_links_carries_an_empty_list(self) -> None:
        """
        Never a missing key

        "Linked to nothing" is the common state, and a client must not have to tell it apart from
        "the server did not answer that question".
        """
        ports = [_port()]

        with_interface_links(_links_manager([]), MagicMock(), ports, _owner_with_rows())

        assert ports[0][PORT_INTERFACE_LINKS_KEY] == []

    def test_the_live_row_is_attached(self) -> None:
        """The panel shows the addresses, so the row travels with the link"""
        ports = [_port()]

        with_interface_links(_links_manager([_link(PORT_ID, LINK_ROW_ID)]), MagicMock(), ports,
                             _owner_with_rows(LINK_ROW_ID))

        row = ports[0][PORT_INTERFACE_LINKS_KEY][0][INTERFACE_ROW_KEY]

        assert row['multi_data_id'] == LINK_ROW_ID

    def test_a_dangling_link_is_listed_without_its_row(self) -> None:
        """
        Shown, never hidden

        The interface half of a link is soft: an MDS row id is not durable, so a link whose row is
        gone is tolerated and reported. Dropping it from the list would hide the only record of what
        the customer meant.
        """
        ports = [_port()]

        with_interface_links(_links_manager([_link(PORT_ID, LINK_ROW_ID)]), MagicMock(), ports,
                             _owner_with_rows(OTHER_ROW_ID))

        link = ports[0][PORT_INTERFACE_LINKS_KEY][0]

        assert INTERFACE_ROW_KEY not in link
        assert link[PortInterfaceLinkKey.INTERFACE_MULTI_DATA_ID.value] == LINK_ROW_ID

    def test_the_whole_page_costs_one_query(self) -> None:
        """One batched `$in` for every port on the page, the same shape the connected flag uses"""
        links_manager = _links_manager([])
        ports = [_port(), _port(**{PortKey.PUBLIC_ID.value: OTHER_PORT_ID})]

        with_interface_links(links_manager, MagicMock(), ports, _owner_with_rows())

        links_manager.get_links_of_ports.assert_called_once_with([PORT_ID, OTHER_PORT_ID])

    def test_the_owner_in_hand_costs_no_object_read(self) -> None:
        """
        The saving that makes this free

        An interface must live on the port's own object, and the route already read that object for
        the ACL check - so resolving the rows must not read it again.
        """
        objects_manager = MagicMock(name='objects_manager')

        with_interface_links(_links_manager([_link(PORT_ID, LINK_ROW_ID)]), objects_manager, [_port()],
                             _owner_with_rows(LINK_ROW_ID))

        objects_manager.get_object.assert_not_called()

    def test_without_the_owner_the_object_is_read_once(self) -> None:
        """The parameter is an optimisation, not a requirement: the helper still resolves without it"""
        objects_manager = MagicMock(name='objects_manager')
        objects_manager.get_object.return_value = _owner_with_rows(LINK_ROW_ID)

        ports = [_port()]
        with_interface_links(_links_manager([_link(PORT_ID, LINK_ROW_ID), _link(PORT_ID, OTHER_ROW_ID)]),
                             objects_manager, ports)

        objects_manager.get_object.assert_called_once_with(OBJECT_ID)
        assert INTERFACE_ROW_KEY in ports[0][PORT_INTERFACE_LINKS_KEY][0]

    def test_an_empty_page_asks_nothing_of_the_links(self) -> None:
        """An object with no ports is the common case on every object view that does not use them"""
        links_manager = _links_manager([])

        assert with_interface_links(links_manager, MagicMock(), [], _owner_with_rows()) == []
        links_manager.get_links_of_ports.assert_called_once_with([])


# -------------------------------------------------------------------------------------------------------------------- #
#                                        the bulk ACTION helpers (§30-35)                                              #
# -------------------------------------------------------------------------------------------------------------------- #
class TestBulkActionHelpers:
    """The request-shaped half of the bulk actions: the ones that abort, and the one read."""

    def test_a_usable_selection_is_read(self, ctx) -> None:
        """The ordinary case"""
        del ctx

        assert get_selection_or_abort({'port_ids': [PORT_ID, OTHER_PORT_ID]}, 'port_ids') == [
            PORT_ID, OTHER_PORT_ID,
        ]

    @pytest.mark.parametrize('body', [{}, {'port_ids': []}, {'port_ids': 'all'}], ids=str)
    def test_an_unusable_selection_aborts_400(self, ctx, body: dict[str, Any]) -> None:
        """A bulk action over nothing, or over something that is not a list of ids, is a client bug"""
        del ctx

        with pytest.raises(HTTPException) as raised:
            get_selection_or_abort(body, 'port_ids')

        assert raised.value.code == 400

    def test_no_blockers_is_a_no_op(self, ctx) -> None:
        """The happy path of every bulk action goes through here"""
        del ctx

        assert abort_bulk_action([]) is None

    def test_every_blocker_reaches_the_message(self, ctx) -> None:
        """
        One refusal, every reason - and it says nothing was changed

        That sentence is the part a caller relies on: a bulk action is validated as a whole, so a
        refusal means the selection is untouched rather than partially applied.
        """
        del ctx

        with pytest.raises(HTTPException) as raised:
            abort_bulk_action(['first reason', 'second reason'])

        assert raised.value.code == 400
        assert 'first reason' in raised.value.description
        assert 'second reason' in raised.value.description
        assert 'nothing was changed' in raised.value.description

    def test_the_selected_ports_are_read_in_one_query(self) -> None:
        """One batched `$in` for the whole selection"""
        manager = MagicMock(name='ports_manager')
        manager.get_ports_by_ids.return_value = [_port(), _port(**{PortKey.PUBLIC_ID.value: OTHER_PORT_ID})]

        ports = read_ports_by_id(manager, [PORT_ID, OTHER_PORT_ID])

        assert set(ports) == {PORT_ID, OTHER_PORT_ID}
        manager.get_ports_by_ids.assert_called_once_with([PORT_ID, OTHER_PORT_ID])

    def test_an_empty_selection_costs_no_query(self) -> None:
        """Unreachable from the routes, which refuse an empty selection - but the helper is reusable"""
        manager = MagicMock(name='ports_manager')
        manager.get_ports_by_ids.return_value = []

        assert read_ports_by_id(manager, []) == {}
        manager.get_ports_by_ids.assert_called_once_with([])


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  the device kind                                                     #
# -------------------------------------------------------------------------------------------------------------------- #
class TestPortKind:
    """An object is an ordinary device or a patch panel, and its ports are what say which."""

    @pytest.mark.parametrize('side, expected', [
        (PortSide.SINGLE.value, PortDeviceKind.STANDARD.value),
        (PortSide.FRONT.value, PortDeviceKind.PATCH_PANEL.value),
        (PortSide.REAR.value, PortDeviceKind.PATCH_PANEL.value),
        (None, PortDeviceKind.STANDARD.value),
        ('nonsense', PortDeviceKind.STANDARD.value),
    ])
    def test_the_kind_follows_the_side(self, side, expected: str) -> None:
        """Panel-ness is derived from the side and from nothing else, missing values read as SINGLE"""
        assert port_kind_of_side(side) == expected

    def test_an_object_without_ports_has_no_kind_yet(self) -> None:
        """Which is what leaves it free to become either"""
        assert current_port_kind([]) is None

    def test_the_kind_comes_from_the_ports_it_holds(self) -> None:
        """One port is enough to decide it - they cannot disagree, that is the whole rule"""
        assert current_port_kind([{'side': PortSide.REAR.value}]) == PortDeviceKind.PATCH_PANEL.value

    def test_a_free_object_accepts_any_side(self) -> None:
        """Nothing to conflict with"""
        assert port_kind_blocker([], PortSide.FRONT.value) is None

    @pytest.mark.parametrize('stored, requested', [
        (PortSide.SINGLE.value, PortSide.SINGLE.value),
        (PortSide.FRONT.value, PortSide.REAR.value),
        (PortSide.REAR.value, PortSide.FRONT.value),
    ])
    def test_the_same_kind_is_allowed(self, stored: str, requested: str) -> None:
        """FRONT and REAR are one kind - a panel needs both faces"""
        existing = [{'object_id': 7, 'side': stored}]

        assert port_kind_blocker(existing, requested) is None

    @pytest.mark.parametrize('stored, requested', [
        (PortSide.SINGLE.value, PortSide.FRONT.value),
        (PortSide.SINGLE.value, PortSide.REAR.value),
        (PortSide.FRONT.value, PortSide.SINGLE.value),
        (PortSide.REAR.value, PortSide.SINGLE.value),
    ])
    def test_the_other_kind_is_refused(self, stored: str, requested: str) -> None:
        """Both directions, both panel faces"""
        existing = [{'object_id': 7, 'side': stored}]

        assert port_kind_blocker(existing, requested) is not None

    def test_the_refusal_names_the_object_and_the_way_out(self) -> None:
        """A caller has to learn which object, what it is, and that deleting is the only switch"""
        blocker = port_kind_blocker([{'object_id': 8802, 'side': PortSide.FRONT.value}], PortSide.SINGLE.value)

        assert '8802' in blocker
        assert 'patch panel' in blocker
        assert 'Delete all of its existing ports first' in blocker


# -------------------------------------------------------------------------------------------------------------------- #
#                                   per-face field values of a bulk create                                             #
# -------------------------------------------------------------------------------------------------------------------- #
class TestPerFacePortValues:
    """The unprefixed keys are both faces' values; a `rear_*` key overrides one for the rear."""

    def test_without_rear_keys_every_face_gets_the_same(self) -> None:
        """A panel described once still means the same on both sides"""
        resolved = build_values_by_side({'description': 'both faces'})

        assert resolved[PortSide.FRONT.value] == resolved[PortSide.REAR.value]
        assert resolved[PortSide.SINGLE.value] == {'description': 'both faces'}

    def test_a_rear_key_replaces_only_that_field(self) -> None:
        """The rest of the rear face keeps the shared value rather than being emptied"""
        resolved = build_values_by_side({
            'status': 3, 'description': 'shared', 'rear_description': 'rear only',
        })

        assert resolved[PortSide.REAR.value] == {'status': 3, 'description': 'rear only'}
        assert resolved[PortSide.FRONT.value] == {'status': 3, 'description': 'shared'}

    def test_the_front_face_never_sees_a_rear_value(self) -> None:
        """`rear_*` means the rear face, not "the other value" """
        resolved = build_values_by_side({'speed': 11, 'rear_speed': 12})

        assert resolved[PortSide.FRONT.value] == {'speed': 11}
        assert resolved[PortSide.REAR.value] == {'speed': 12}

    def test_an_omitted_key_is_left_out_rather_than_nulled(self) -> None:
        """So the model's own defaults still apply, the same rule the shared values follow"""
        resolved = build_values_by_side({'rear_description': 'only this'})

        assert resolved[PortSide.FRONT.value] == {}
        assert resolved[PortSide.REAR.value] == {'description': 'only this'}

    def test_the_rear_select_values_are_projected_for_the_validator(self) -> None:
        """Under the unprefixed names, so `enforce_select_values` judges them by the same rule"""
        projected = rear_select_payload({'rear_status': 4, 'rear_speed': 12, 'rear_description': 'x'})

        assert projected == {'status': 4, 'speed': 12, 'description': 'x'}

    def test_nothing_is_projected_when_no_rear_value_is_set(self) -> None:
        """An unprefixed-only body asks the validator nothing extra"""
        assert rear_select_payload({'status': 3}) == {}


# -------------------------------------------------------------------------------------------------------------------- #
#                                         the kind guards read only what they need                                     #
# -------------------------------------------------------------------------------------------------------------------- #
def _kind_rows(*sides: str, object_id: int = OBJECT_ID) -> list[dict[str, Any]]:
    """The projected rows get_port_kinds_of_object answers: id, owner and side"""
    return [{PortKey.PUBLIC_ID.value: PORT_ID + index, PortKey.OBJECT_ID.value: object_id, PortKey.SIDE.value: side}
            for index, side in enumerate(sides)]


class TestKindGuards:
    """Both guards judge the object by the projected read, never by whole port documents."""

    def test_the_single_guard_reads_the_projected_rows(self) -> None:
        """One projected read per write"""
        manager = MagicMock(name='ports_manager')
        manager.get_port_kinds_of_object.return_value = _kind_rows(PortSide.SINGLE.value)

        enforce_port_kind(manager, OBJECT_ID, PortSide.SINGLE.value)

        manager.get_port_kinds_of_object.assert_called_once_with(OBJECT_ID)
        manager.get_ports_of_object.assert_not_called()

    def test_the_single_guard_refuses_the_other_kind(self) -> None:
        """A panel face on an ordinary device"""
        manager = MagicMock(name='ports_manager')
        manager.get_port_kinds_of_object.return_value = _kind_rows(PortSide.SINGLE.value)

        with pytest.raises(HTTPException) as refused:
            enforce_port_kind(manager, OBJECT_ID, PortSide.FRONT.value)

        assert refused.value.code == 400

    def test_the_port_being_updated_is_left_out(self) -> None:
        """An object's only port may change its side - it is not measured against itself"""
        manager = MagicMock(name='ports_manager')
        manager.get_port_kinds_of_object.return_value = _kind_rows(PortSide.SINGLE.value)

        enforce_port_kind(manager, OBJECT_ID, PortSide.FRONT.value, exclude_id=PORT_ID)

    def test_the_bulk_guard_reads_the_projected_rows_and_refuses_the_other_kind(self) -> None:
        """A panel batch on an ordinary device"""
        manager = MagicMock(name='ports_manager')
        manager.get_port_kinds_of_object.return_value = _kind_rows(PortSide.SINGLE.value)

        with pytest.raises(HTTPException) as refused:
            enforce_bulk_port_kind(manager, OBJECT_ID, PortDeviceKind.PATCH_PANEL.value)

        assert refused.value.code == 400
        manager.get_ports_of_object.assert_not_called()

    def test_the_bulk_guard_lets_the_same_kind_through(self) -> None:
        """More of what the object already is"""
        manager = MagicMock(name='ports_manager')
        manager.get_port_kinds_of_object.return_value = _kind_rows(PortSide.FRONT.value, PortSide.REAR.value)

        enforce_bulk_port_kind(manager, OBJECT_ID, PortDeviceKind.PATCH_PANEL.value)


class TestOrderByIds:
    """Rows back in the order their ids were asked for."""

    def test_the_rows_follow_the_requested_order(self) -> None:
        """Mongo answers an $in in index order; the panel pairing must not come back scrambled"""
        rows = [{PortKey.PUBLIC_ID.value: 1}, {PortKey.PUBLIC_ID.value: 2}, {PortKey.PUBLIC_ID.value: 3}]

        assert [row[PortKey.PUBLIC_ID.value] for row in order_by_ids(rows, PortKey.PUBLIC_ID.value, [3, 1, 2])] == [
            3, 1, 2,
        ]

    def test_a_missing_row_and_a_row_without_the_key_are_skipped(self) -> None:
        """An id nothing answered for is left out rather than answered as None"""
        rows = [{PortKey.PUBLIC_ID.value: 1}, {PortKey.NAME.value: 'no id'}]

        assert order_by_ids(rows, PortKey.PUBLIC_ID.value, [2, 1]) == [{PortKey.PUBLIC_ID.value: 1}]


def test_the_delete_errors_include_every_read_error() -> None:
    """A delete route answers a failed read of its cascade like a failed delete"""
    assert set(PORT_READ_ERRORS) <= set(PORT_DELETE_ERRORS)
    assert len(PORT_DELETE_ERRORS) == len(PORT_READ_ERRORS) + 3
