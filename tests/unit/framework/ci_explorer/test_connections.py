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
Unit tests for cmdb.framework.ci_explorer.connections - the physical layer as CI edges

Pure tests: no Mongo, no Flask. The managers are served by a small in-memory fake rather than by
per-call mocks, because the source asks three questions in sequence - the focal object's ports, their
connections, and the owners of the ports at the far ends - and each answer decides the next.

**Every object a cable reaches is a node, a patch panel included.** What is pinned here:

  - one cable is one edge, to the owner of the port at the other end
  - a patch panel is an ordinary neighbour: expanding a switch shows the panel, expanding the panel
    shows both switches
  - an INTERNAL pairing draws nothing - it joins two ports of one object
  - a half-patched or never-paired face still draws its cable, because the cable is real
  - one connection is one edge, no self-loops
  - the cable blocks of all drawn edges are resolved in ONE call, each paired with its own edge; a neighbour the type
    scope or the item_limit drops is not resolved, and a call without a drawn edge resolves nothing
"""
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.framework.port.cable_hops import collect_cable_hops, other_endpoint
from cmdb.framework.ci_explorer.connections import (
    ConnectionSourceManagers,
    UNKNOWN_CONNECTION_ID,
    collect_connection_neighbours,
    connection_order,
    index_ports_by_id,
    load_far_port_owners,
)
from cmdb.models.port_connection_model.port_connection_constants import ConnectionType
from cmdb.models.port_model.port_constants import PortSide
from cmdb.framework.ci_explorer.type_scope import NeighbourTypeScope
from cmdb.framework.ipam.reference_disclosure import hidden_types_from
# -------------------------------------------------------------------------------------------------------------------- #

MODULE_PATH: str = 'cmdb.framework.ci_explorer.connections'
# The caller's denied types as the graph's scope holds them
DENIED_CABLE_TYPES: frozenset[int] = frozenset({77, 78})

# Objects
SERVER_A: int = 100
SWITCH_B: int = 101
PANEL_P: int = 200
PANEL_P2: int = 201

TYPE_SERVER: int = 10
TYPE_PANEL: int = 11


def _port(public_id: int, object_id: int, side: str = PortSide.SINGLE.value) -> dict[str, Any]:
    """Builds a CmdbPort document reduced to what the source reads."""
    return {
        'public_id': public_id,
        'object_id': object_id,
        'side': side,
        'name': f'port-{public_id}',
    }


def _connection(public_id: int, port_a: int, port_b: int, connection_type: str) -> dict[str, Any]:
    """Builds a CmdbPortConnection document; endpoints are stored sorted, as the model does."""
    return {
        'public_id': public_id,
        'endpoints': sorted([port_a, port_b]),
        'connection_type': connection_type,
    }


def _cable(public_id: int, port_a: int, port_b: int) -> dict[str, Any]:
    """A CABLE connection between two ports."""
    return _connection(public_id, port_a, port_b, ConnectionType.CABLE.value)


def _internal(public_id: int, port_a: int, port_b: int) -> dict[str, Any]:
    """An INTERNAL connection pairing the two faces of one patch panel."""
    return _connection(public_id, port_a, port_b, ConnectionType.INTERNAL.value)


def _managers(
    ports: list[dict[str, Any]],
    connections: list[dict[str, Any]],
    objects: list[dict[str, Any]] | None = None,
) -> ConnectionSourceManagers:
    """
    Builds a manager bundle backed by an in-memory store

    ``get_ports_of_object`` and ``get_ports_by_ids`` answer the two port reads the source makes, and
    ``get_connections_of_ports`` answers by endpoint membership, which is what the real partial index
    serves. Anything else would be a query the module does not make.
    """
    ports_manager, connections_manager = MagicMock(), MagicMock()
    objects_manager, extendable_options_manager = MagicMock(), MagicMock()

    def _ports_by_ids(port_ids: list[int]) -> list[dict[str, Any]]:
        # .get rather than [] throughout: a real Mongo query simply does not match a document that
        # lacks the field, and some of these tests feed exactly such a document in on purpose
        wanted = set(port_ids)

        return [port for port in ports if port.get('public_id') in wanted]

    def _connections_of_ports(port_ids: list[int]) -> list[dict[str, Any]]:
        wanted = set(port_ids)

        return [
            connection for connection in connections
            if wanted.intersection(connection['endpoints'])
        ]

    def _find_objects(criteria: dict[str, Any], **_kwargs: Any) -> list[dict[str, Any]]:
        wanted = set(criteria['public_id']['$in'])
        found = [obj for obj in (objects or []) if obj.get('public_id') in wanted]

        type_clause: dict[str, Any] = criteria.get('type_id', {})

        if '$in' in type_clause:
            found = [obj for obj in found if obj['type_id'] in set(type_clause['$in'])]

        if '$nin' in type_clause:
            found = [obj for obj in found if obj['type_id'] not in set(type_clause['$nin'])]

        return found

    ports_manager.get_ports_of_object.side_effect = lambda object_id: [
        port for port in ports if port.get('object_id') == object_id
    ]
    ports_manager.get_ports_by_ids.side_effect = _ports_by_ids
    connections_manager.get_connections_of_ports.side_effect = _connections_of_ports
    objects_manager.find.side_effect = _find_objects

    return ConnectionSourceManagers(
        ports=ports_manager,
        connections=connections_manager,
        objects=objects_manager,
        extendable_options=extendable_options_manager,
    )


def _object(public_id: int, type_id: int = TYPE_SERVER) -> dict[str, Any]:
    """A CmdbObject document reduced to what the source reads."""
    return {'public_id': public_id, 'type_id': type_id, 'fields': []}


def _collect(managers: ConnectionSourceManagers, target_id: int = SERVER_A, **overrides: Any):
    """Runs the collector with the cable-view resolution stubbed out (it has its own tests)."""
    options: dict[str, Any] = {
        'type_scope': NeighbourTypeScope(),
        'remaining': 0,
        'item_limit_active': False,
    }
    options.update(overrides)

    with patch(f'{MODULE_PATH}.attach_cable_views', side_effect=lambda hops, *_args, **_kwargs: hops):
        return collect_connection_neighbours(target_id=target_id, managers=managers, **options)


def _neighbour_ids(neighbours) -> list[int]:
    """The objects the collected edges point at."""
    return sorted(neighbour.neighbour_object_id for neighbour in neighbours)


# -------------------------------------------------------------------------------------------------------------------- #
#                                            A DIRECT CABLE BETWEEN TWO CIs                                            #
# -------------------------------------------------------------------------------------------------------------------- #
class TestADirectCable:
    """The ordinary case: two devices cabled to each other."""

    def test_the_far_side_ci_becomes_one_neighbour(self) -> None:
        """One cable, one edge, to the owner of the port at the other end"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, SWITCH_B)],
            connections=[_cable(10, 1, 2)],
            objects=[_object(SWITCH_B)],
        )

        neighbours, objects = _collect(managers)

        assert _neighbour_ids(neighbours) == [SWITCH_B]
        assert set(objects) == {SWITCH_B}

    def test_the_path_carries_the_cable(self) -> None:
        """One entry, because an edge is exactly one cable - it is what names it on the wire"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, SWITCH_B)],
            connections=[_cable(10, 1, 2)],
            objects=[_object(SWITCH_B)],
        )

        neighbours, _objects = _collect(managers)

        assert [hop['public_id'] for hop in neighbours[0].path] == [10]

    def test_an_uncabled_port_reaches_nothing(self) -> None:
        """A port with no connection at all"""
        managers = _managers(ports=[_port(1, SERVER_A)], connections=[], objects=[])

        assert _collect(managers) == ([], {})

    def test_an_object_without_ports_costs_one_read(self) -> None:
        """The common case on every object view that does not use ports"""
        managers = _managers(ports=[], connections=[], objects=[])

        assert _collect(managers) == ([], {})
        managers.connections.get_connections_of_ports.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                               A PANEL IS AN ORDINARY NODE                                            #
# -------------------------------------------------------------------------------------------------------------------- #
class TestAPanelIsANode:
    """A patch panel is a CmdbObject, so the graph draws it like any other."""

    @staticmethod
    def _patched_through() -> ConnectionSourceManagers:
        """A --cable-- P.F01 --internal-- P.R01 --cable-- B."""
        return _managers(
            ports=[
                _port(1, SERVER_A),
                _port(2, PANEL_P, PortSide.FRONT.value),
                _port(3, PANEL_P, PortSide.REAR.value),
                _port(4, SWITCH_B),
            ],
            connections=[_cable(10, 1, 2), _internal(11, 2, 3), _cable(12, 3, 4)],
            objects=[_object(SERVER_A), _object(SWITCH_B), _object(PANEL_P, TYPE_PANEL)],
        )

    def test_the_switch_sees_the_panel_and_not_what_is_behind_it(self) -> None:
        """The reported scenario: expanding the switch shows the panel it is cabled to"""
        neighbours, _objects = _collect(self._patched_through(), target_id=SERVER_A)

        assert _neighbour_ids(neighbours) == [PANEL_P]

    def test_the_panel_sees_both_sides(self) -> None:
        """Expanding the panel shows the objects at both ends of its patched pair"""
        neighbours, _objects = _collect(self._patched_through(), target_id=PANEL_P)

        assert _neighbour_ids(neighbours) == [SERVER_A, SWITCH_B]

    def test_the_far_switch_sees_the_panel_too(self) -> None:
        """The graph is symmetric: every object's view of a cable is the same cable"""
        neighbours, _objects = _collect(self._patched_through(), target_id=SWITCH_B)

        assert _neighbour_ids(neighbours) == [PANEL_P]

    def test_an_internal_pairing_draws_nothing(self) -> None:
        """It joins two ports of ONE object, so it is a self-loop - which face is patched to which is
        port-level detail the ports panel answers"""
        managers = _managers(
            ports=[_port(2, PANEL_P, PortSide.FRONT.value), _port(3, PANEL_P, PortSide.REAR.value)],
            connections=[_internal(11, 2, 3)],
            objects=[_object(PANEL_P, TYPE_PANEL)],
        )

        assert _collect(managers, target_id=PANEL_P) == ([], {})

    def test_a_cable_into_a_never_paired_face_is_still_drawn(self) -> None:
        """The cable is real, so the edge is real - what stops at the panel is the path, not the edge"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, PANEL_P, PortSide.FRONT.value)],
            connections=[_cable(10, 1, 2)],
            objects=[_object(PANEL_P, TYPE_PANEL)],
        )

        neighbours, _objects = _collect(managers, target_id=SERVER_A)

        assert _neighbour_ids(neighbours) == [PANEL_P]

    def test_a_half_patched_pair_is_still_drawn(self) -> None:
        """Paired inside the panel but not cabled onward - visible, where collapsing hid it entirely"""
        managers = _managers(
            ports=[
                _port(1, SERVER_A),
                _port(2, PANEL_P, PortSide.FRONT.value),
                _port(3, PANEL_P, PortSide.REAR.value),
            ],
            connections=[_cable(10, 1, 2), _internal(11, 2, 3)],
            objects=[_object(PANEL_P, TYPE_PANEL)],
        )

        neighbours, _objects = _collect(managers, target_id=SERVER_A)

        assert _neighbour_ids(neighbours) == [PANEL_P]

    def test_chained_panels_are_each_their_own_node(self) -> None:
        """A -- P1 -- P2 -- B: expanding A shows P1, and expanding P1 shows A and P2"""
        managers = _managers(
            ports=[
                _port(1, SERVER_A),
                _port(2, PANEL_P, PortSide.FRONT.value),
                _port(3, PANEL_P, PortSide.REAR.value),
                _port(4, PANEL_P2, PortSide.FRONT.value),
                _port(5, PANEL_P2, PortSide.REAR.value),
                _port(6, SWITCH_B),
            ],
            connections=[
                _cable(10, 1, 2), _internal(11, 2, 3), _cable(12, 3, 4),
                _internal(13, 4, 5), _cable(14, 5, 6),
            ],
            objects=[
                _object(SERVER_A), _object(SWITCH_B),
                _object(PANEL_P, TYPE_PANEL), _object(PANEL_P2, TYPE_PANEL),
            ],
        )

        from_a, _objects = _collect(managers, target_id=SERVER_A)
        from_p1, _objects = _collect(managers, target_id=PANEL_P)

        assert _neighbour_ids(from_a) == [PANEL_P]
        assert _neighbour_ids(from_p1) == [SERVER_A, PANEL_P2]


# -------------------------------------------------------------------------------------------------------------------- #
#                                                    THE EDGE RULES                                                    #
# -------------------------------------------------------------------------------------------------------------------- #
class TestTheEdgeRules:
    """What is drawn once, what is not drawn at all, and what the caller's budget does."""

    def test_q36_two_cables_between_the_same_pair_are_two_neighbours(self) -> None:
        """One connection is one edge; the frontend decides whether to bundle them"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, SERVER_A), _port(3, SWITCH_B), _port(4, SWITCH_B)],
            connections=[_cable(10, 1, 3), _cable(11, 2, 4)],
            objects=[_object(SWITCH_B)],
        )

        neighbours, _objects = _collect(managers)

        assert _neighbour_ids(neighbours) == [SWITCH_B, SWITCH_B]

    def test_q39_a_cable_between_two_ports_of_one_object_is_skipped(self) -> None:
        """A real cable, but not an edge anyone can draw"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, SERVER_A)],
            connections=[_cable(10, 1, 2)],
            objects=[_object(SERVER_A)],
        )

        assert _collect(managers) == ([], {})

    def test_the_types_filter_applies_to_the_far_side_ci(self) -> None:
        """A panel filtered out of the graph drops its edge with it"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, PANEL_P, PortSide.FRONT.value)],
            connections=[_cable(10, 1, 2)],
            objects=[_object(PANEL_P, TYPE_PANEL)],
        )

        neighbours, objects = _collect(managers, type_scope=NeighbourTypeScope(allowed=frozenset({TYPE_SERVER})))

        assert neighbours == []
        assert objects == {}

    def test_a_far_side_ci_the_caller_may_not_read_is_kept_out_of_the_read(self) -> None:
        """In the query - so it spends no slot of the cap"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, PANEL_P, PortSide.FRONT.value),
                   _port(3, SERVER_A), _port(4, SWITCH_B)],
            connections=[_cable(10, 1, 2), _cable(11, 3, 4)],
            objects=[_object(PANEL_P, TYPE_PANEL), _object(SWITCH_B)],
        )

        neighbours, objects = _collect(managers, type_scope=NeighbourTypeScope(denied=frozenset({TYPE_PANEL})),
                                       remaining=1, item_limit_active=True)

        assert managers.objects.find.call_args.kwargs['criteria']['type_id'] == {'$nin': [TYPE_PANEL]}
        # the one slot goes to the readable switch, not to the panel the caller may not see
        assert [neighbour.neighbour_object_id for neighbour in neighbours] == [SWITCH_B]
        assert list(objects) == [SWITCH_B]

    def test_the_item_limit_caps_the_neighbours(self) -> None:
        """The cap is the caller's remaining budget, not a property of the walk"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, SERVER_A), _port(3, SWITCH_B), _port(4, PANEL_P)],
            connections=[_cable(10, 1, 3), _cable(11, 2, 4)],
            objects=[_object(SWITCH_B), _object(PANEL_P, TYPE_PANEL)],
        )

        neighbours, _objects = _collect(managers, remaining=1, item_limit_active=True)

        assert len(neighbours) == 1

    def test_an_exhausted_budget_reads_nothing_at_all(self) -> None:
        """Not one query: the source is skipped before it starts"""
        managers = _managers(ports=[_port(1, SERVER_A)], connections=[], objects=[])

        assert _collect(managers, remaining=0, item_limit_active=True) == ([], {})
        managers.ports.get_ports_of_object.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                        THE ITEM_LIMIT CUT IS ONE SLOT PER NEIGHBOUR                                  #
# -------------------------------------------------------------------------------------------------------------------- #
NEIGHBOUR_LOW: int = 501
NEIGHBOUR_MID: int = 502
NEIGHBOUR_HIGH: int = 503


def _three_neighbours(connections: list[dict[str, Any]]) -> ConnectionSourceManagers:
    """SERVER_A with ports 1-4, cabled to three neighbours (ports 11, 12, 13 and a second port 14 on the lowest)"""
    return _managers(
        ports=[_port(1, SERVER_A), _port(2, SERVER_A), _port(3, SERVER_A), _port(4, SERVER_A),
               _port(11, NEIGHBOUR_LOW), _port(12, NEIGHBOUR_MID), _port(13, NEIGHBOUR_HIGH), _port(14, NEIGHBOUR_LOW)],
        connections=connections,
        objects=[_object(NEIGHBOUR_LOW), _object(NEIGHBOUR_MID), _object(NEIGHBOUR_HIGH)],
    )


class TestTheCutIsDeterministicAndPerNeighbour:
    """Sorted by (neighbour, connection id) before the cut; a slot is a neighbour, not a cable"""

    def test_the_lowest_neighbours_are_kept_whatever_the_read_order(self) -> None:
        """The connection read answers in natural order - here the highest neighbour first"""
        managers = _three_neighbours([_cable(23, 3, 13), _cable(22, 2, 12), _cable(21, 1, 11)])

        neighbours, objects = _collect(managers, remaining=2, item_limit_active=True)

        assert [neighbour.neighbour_object_id for neighbour in neighbours] == [NEIGHBOUR_LOW, NEIGHBOUR_MID]
        assert list(objects) == [NEIGHBOUR_LOW, NEIGHBOUR_MID]

    def test_two_cables_to_one_neighbour_cost_one_slot_and_are_both_drawn(self) -> None:
        """Doubled cabling: one node, two edges"""
        managers = _three_neighbours([_cable(22, 2, 12), _cable(24, 4, 14), _cable(21, 1, 11)])

        neighbours, objects = _collect(managers, remaining=1, item_limit_active=True)

        assert [neighbour.path[0]['public_id'] for neighbour in neighbours] == [21, 24]
        assert {neighbour.neighbour_object_id for neighbour in neighbours} == {NEIGHBOUR_LOW}
        assert list(objects) == [NEIGHBOUR_LOW]

    def test_the_cables_of_one_neighbour_follow_their_connection_id(self) -> None:
        """Without a cap too"""
        managers = _three_neighbours([_cable(24, 4, 14), _cable(21, 1, 11)])

        neighbours, _objects = _collect(managers)

        assert [neighbour.path[0]['public_id'] for neighbour in neighbours] == [21, 24]

    def test_the_cut_is_logged_once(self, caplog: pytest.LogCaptureFixture) -> None:
        """The payload cannot say it was capped"""
        managers = _three_neighbours([_cable(21, 1, 11), _cable(22, 2, 12), _cable(23, 3, 13)])

        _collect(managers, remaining=1, item_limit_active=True)

        assert caplog.text.count('the item_limit cut its port connections') == 1

    def test_no_cut_no_log(self, caplog: pytest.LogCaptureFixture) -> None:
        """Enough slots for every neighbour"""
        managers = _three_neighbours([_cable(21, 1, 11), _cable(24, 4, 14)])

        _collect(managers, remaining=1, item_limit_active=True)

        assert 'truncated' not in caplog.text

    def test_only_drawn_neighbours_are_answered(self) -> None:
        """A neighbour the cap cut off is not typed and rendered for nothing"""
        managers = _three_neighbours([_cable(21, 1, 11), _cable(22, 2, 12), _cable(23, 3, 13)])

        _neighbours, objects = _collect(managers, remaining=1, item_limit_active=True)

        assert list(objects) == [NEIGHBOUR_LOW]

    def test_a_connection_without_an_id_sorts_first_among_its_neighbours(self) -> None:
        """Its neighbour still keeps its place"""
        no_id = _cable(0, 4, 14)
        del no_id['public_id']

        assert connection_order((no_id, NEIGHBOUR_LOW)) == (NEIGHBOUR_LOW, UNKNOWN_CONNECTION_ID)
        assert connection_order((_cable(21, 1, 11), NEIGHBOUR_LOW)) == (NEIGHBOUR_LOW, 21)


# -------------------------------------------------------------------------------------------------------------------- #
#                                                    THE PURE HELPERS                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
class TestThePureHelpers:
    """Each answers one question, without a manager."""

    def test_the_far_endpoint_is_found_by_membership(self) -> None:
        """`endpoints` is stored sorted, so a fixed position means nothing"""
        connection = _cable(10, 7, 3)

        assert other_endpoint(connection, 3) == 7
        assert other_endpoint(connection, 7) == 3

    def test_a_self_connection_leads_nowhere(self) -> None:
        """Both endpoints equal names no other port"""
        assert other_endpoint({'endpoints': [5, 5]}, 5) is None

    def test_ports_are_indexed_by_public_id(self) -> None:
        """A port without a usable public_id could never match a connection endpoint"""
        indexed = index_ports_by_id([_port(1, SERVER_A), {'object_id': SERVER_A}])

        assert set(indexed) == {1}

    def test_only_cables_become_hops(self) -> None:
        """An INTERNAL pairing is skipped before the far-side read, not filtered out after it"""
        hops = collect_cable_hops([_cable(10, 1, 2), _internal(11, 1, 3)], focal_port_ids={1})

        assert [(connection['public_id'], far) for connection, far in hops] == [(10, 2)]

    def test_a_cable_that_ends_on_the_focal_object_is_not_a_hop(self) -> None:
        """No self-loops, applied where it costs nothing"""
        assert collect_cable_hops([_cable(10, 1, 2)], focal_port_ids={1, 2}) == []

    def test_a_cable_naming_no_focal_port_is_not_a_hop(self) -> None:
        """Defensive: the read is by endpoint membership, so this cannot normally happen"""
        assert collect_cable_hops([_cable(10, 8, 9)], focal_port_ids={1}) == []

    def test_the_far_owners_are_read_in_one_query(self) -> None:
        """One '$in' for the whole page of cables"""
        managers = _managers(ports=[_port(2, PANEL_P), _port(3, SWITCH_B)], connections=[])

        assert load_far_port_owners([2, 3], managers) == {2: PANEL_P, 3: SWITCH_B}
        managers.ports.get_ports_by_ids.assert_called_once_with([2, 3])

    def test_nothing_to_resolve_costs_no_query(self) -> None:
        """An object whose every cable was skipped"""
        managers = _managers(ports=[], connections=[])

        assert load_far_port_owners([], managers) == {}
        managers.ports.get_ports_by_ids.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  THE DEFENSIVE PATHS                                                 #
# -------------------------------------------------------------------------------------------------------------------- #
class TestTheDefensivePaths:
    """Documents that should not exist, which the source must not raise on."""

    def test_a_port_at_the_far_end_that_no_longer_exists_drops_its_edge(self) -> None:
        """A dangling endpoint names no object, and inventing one would be worse than nothing"""
        managers = _managers(
            ports=[_port(1, SERVER_A)],
            connections=[_cable(10, 1, 999)],
            objects=[_object(SWITCH_B)],
        )

        assert _collect(managers) == ([], {})

    def test_a_far_port_without_an_owner_drops_its_edge(self) -> None:
        """`object_id` is server-owned, so a port without one is a broken document"""
        managers = _managers(
            ports=[_port(1, SERVER_A), {'public_id': 2, 'side': PortSide.SINGLE.value}],
            connections=[_cable(10, 1, 2)],
            objects=[_object(SWITCH_B)],
        )

        assert _collect(managers) == ([], {})

    def test_a_far_object_that_no_longer_exists_drops_its_edge(self) -> None:
        """The port resolves, its object does not"""
        managers = _managers(
            ports=[_port(1, SERVER_A), _port(2, SWITCH_B)],
            connections=[_cable(10, 1, 2)],
            objects=[],
        )

        neighbours, objects = _collect(managers)

        assert neighbours == []
        assert objects == {}

    @pytest.mark.parametrize('endpoints', [[1], [1, 2, 3], []], ids=repr)
    def test_a_connection_naming_the_wrong_number_of_ports_is_skipped(self, endpoints: list[int]) -> None:
        """`endpoints` holds exactly two, which only the write path enforces"""
        connection = {'public_id': 10, 'endpoints': endpoints,
                      'connection_type': ConnectionType.CABLE.value}

        assert collect_cable_hops([connection], focal_port_ids={1}) == []


# -------------------------------------------------------------------------------------------------------------------- #
#                                   one cable resolution for every drawn edge                                         #
# -------------------------------------------------------------------------------------------------------------------- #
FAN_OUT: int = 4
FAN_PORT_BASE: int = 300
FAN_FAR_PORT_BASE: int = 400
FAN_OBJECT_BASE: int = 500
FAN_CABLE_BASE: int = 600


def _fan_out(count: int = FAN_OUT, far_type: int = TYPE_SERVER) -> ConnectionSourceManagers:
    """SERVER_A cabled from `count` ports to `count` objects, cable i reaching object i"""
    ports = [_port(FAN_PORT_BASE + i, SERVER_A) for i in range(count)]
    ports += [_port(FAN_FAR_PORT_BASE + i, FAN_OBJECT_BASE + i) for i in range(count)]
    cables = [_cable(FAN_CABLE_BASE + i, FAN_PORT_BASE + i, FAN_FAR_PORT_BASE + i) for i in range(count)]
    objects = [_object(SERVER_A)] + [_object(FAN_OBJECT_BASE + i, far_type) for i in range(count)]

    return _managers(ports, cables, objects)


def _resolving(calls: list[list[dict[str, Any]]]):
    """Stands in for attach_cable_views: records each call and marks every connection with its own cable"""
    def _attach(connections: list[dict[str, Any]], *_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        calls.append(list(connections))
        return [{**connection, 'cable': {'name': f"cable-{connection['public_id']}"}} for connection in connections]

    return _attach


def _collect_resolving(managers: ConnectionSourceManagers, calls: list, **overrides: Any):
    """Runs the collector with the recording cable resolution"""
    options: dict[str, Any] = {'type_scope': NeighbourTypeScope(), 'remaining': 0, 'item_limit_active': False}
    options.update(overrides)

    with patch(f'{MODULE_PATH}.attach_cable_views', side_effect=_resolving(calls)):
        return collect_connection_neighbours(target_id=SERVER_A, managers=managers, **options)


class TestOneCableResolution:
    """The cable block of every drawn edge comes from one attach_cable_views call."""

    def test_the_graphs_denied_types_are_handed_in_not_read_again(self) -> None:
        """The scope already holds the caller's hidden objects; the cable resolution withholds by them"""
        scope = NeighbourTypeScope(denied=DENIED_CABLE_TYPES, hidden=hidden_types_from(DENIED_CABLE_TYPES))

        with patch(f'{MODULE_PATH}.attach_cable_views', side_effect=lambda hops, *_a, **_k: hops) as attach:
            collect_connection_neighbours(
                target_id=SERVER_A, managers=_fan_out(), type_scope=scope, remaining=0, item_limit_active=False,
            )

        assert attach.call_args.kwargs['user'] is None
        assert attach.call_args.kwargs['hidden'] is scope.hidden

    def test_every_drawn_cable_is_resolved_in_one_call(self) -> None:
        """Four edges, one call carrying the four cables in cable order"""
        calls: list = []

        neighbours, _objects = _collect_resolving(_fan_out(), calls)

        assert len(neighbours) == FAN_OUT
        assert [[connection['public_id'] for connection in call] for call in calls] == [
            [FAN_CABLE_BASE + i for i in range(FAN_OUT)]]

    def test_each_edge_carries_its_own_cable(self) -> None:
        """Object i is reached through cable i - paired by position, never shifted"""
        calls: list = []

        neighbours, _objects = _collect_resolving(_fan_out(), calls)

        assert {neighbour.neighbour_object_id: neighbour.path[0]['cable']['name'] for neighbour in neighbours} == {
            FAN_OBJECT_BASE + i: f'cable-{FAN_CABLE_BASE + i}' for i in range(FAN_OUT)}
        assert all(len(neighbour.path) == 1 for neighbour in neighbours)

    def test_a_cable_past_the_item_limit_is_not_resolved(self) -> None:
        """The cap is applied before the resolution, so it bounds the cable reads too"""
        calls: list = []

        neighbours, _objects = _collect_resolving(_fan_out(), calls, remaining=2, item_limit_active=True)

        assert [neighbour.neighbour_object_id for neighbour in neighbours] == [FAN_OBJECT_BASE, FAN_OBJECT_BASE + 1]
        assert [connection['public_id'] for connection in calls[0]] == [FAN_CABLE_BASE, FAN_CABLE_BASE + 1]

    def test_a_cable_to_an_object_outside_the_type_scope_is_not_resolved(self) -> None:
        """No far object, no edge - and no cable read for it"""
        calls: list = []

        neighbours, _objects = _collect_resolving(_fan_out(far_type=TYPE_PANEL), calls,
                                                  type_scope=NeighbourTypeScope(allowed=frozenset({TYPE_SERVER})))

        assert neighbours == []
        assert all(call == [] for call in calls)
