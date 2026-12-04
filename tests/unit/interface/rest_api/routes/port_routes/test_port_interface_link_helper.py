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
Unit tests for the port <-> interface link route helpers that judge what a caller may see

``drop_links_of_hidden_objects`` is the list counterpart of the owner check every single link read makes: it keeps a
link when the caller may view its interface object (the port's owner), and keeps a link whose object is gone. The
access read is replaced by a stub, so what is asserted is which ids are asked about and what is kept
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.models.access_model import ScopeOperation
from cmdb.models.port_interface_link_model import PortInterfaceLinkKey
from cmdb.interface.rest_api.routes.port_routes import port_interface_link_helper as link_helper_module
from cmdb.interface.rest_api.routes.port_routes.port_interface_link_helper import (
    drop_links_of_hidden_objects,
    read_interface_objects,
    read_visible_subnet_names,
)
from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS, hidden_types_from
from cmdb.models.special_type_model.ipam_constants import SubnetField
from cmdb.interface.rest_api.routes.port_routes.port_interface_link_constants import INTERFACE_OBJECT_PROJECTION
# -------------------------------------------------------------------------------------------------------------------- #

VIEWABLE_OBJECT_ID: int = 11
HIDDEN_OBJECT_ID: int = 12
GONE_OBJECT_ID: int = 13

VIEWABLE_LINK_ID: int = 101
HIDDEN_LINK_ID: int = 102
GONE_LINK_ID: int = 103
SECOND_VIEWABLE_LINK_ID: int = 104
UNADDRESSED_LINK_ID: int = 105

REQUEST_USER: object = object()


def _link(public_id: int, object_id: Any) -> dict[str, Any]:
    """A link reference naming one interface object."""
    return {PortInterfaceLinkKey.PUBLIC_ID.value: public_id, PortInterfaceLinkKey.INTERFACE_OBJECT_ID.value: object_id}


def _ids(links: list[dict[str, Any]]) -> list[int]:
    """The links' public_ids, in order."""
    return [link[PortInterfaceLinkKey.PUBLIC_ID.value] for link in links]


@pytest.fixture(name='admission_calls')
def fixture_admission_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, Any, set[int]]]:
    """Admits only VIEWABLE_OBJECT_ID and records every admission read."""
    calls: list[tuple[Any, Any, set[int]]] = []

    def _admitted(user: Any, operations: Any, object_ids: Any) -> frozenset[int]:
        asked: set[int] = set(object_ids)
        calls.append((user, operations, asked))

        return frozenset(asked & {VIEWABLE_OBJECT_ID})

    monkeypatch.setattr(link_helper_module, 'admitted_object_ids', _admitted)

    return calls


INTERFACE_OBJECTS: dict[int, dict[str, Any]] = {
    VIEWABLE_OBJECT_ID: {'public_id': VIEWABLE_OBJECT_ID},
    HIDDEN_OBJECT_ID: {'public_id': HIDDEN_OBJECT_ID},
}


class TestDropLinksOfHiddenObjects:
    """Which links survive, and what the one access read is asked"""

    def test_a_hidden_objects_link_is_dropped_and_a_viewable_ones_kept(self, admission_calls) -> None:
        """The core rule: a link is as visible as its object"""
        links = [_link(VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID), _link(HIDDEN_LINK_ID, HIDDEN_OBJECT_ID)]

        assert _ids(drop_links_of_hidden_objects(links, INTERFACE_OBJECTS, REQUEST_USER)) == [VIEWABLE_LINK_ID]

    def test_a_link_whose_object_is_gone_is_kept(self, admission_calls) -> None:
        """No object is left to judge it by, and an orphaned link is what the report is for"""
        links = [_link(GONE_LINK_ID, GONE_OBJECT_ID), _link(HIDDEN_LINK_ID, HIDDEN_OBJECT_ID)]

        assert _ids(drop_links_of_hidden_objects(links, INTERFACE_OBJECTS, REQUEST_USER)) == [GONE_LINK_ID]

    def test_a_link_without_a_usable_object_id_is_kept(self, admission_calls) -> None:
        """A malformed address names no object either - the report shows it like any other orphan"""
        links = [_link(UNADDRESSED_LINK_ID, None)]

        assert _ids(drop_links_of_hidden_objects(links, INTERFACE_OBJECTS, REQUEST_USER)) == [UNADDRESSED_LINK_ID]

    def test_the_order_is_kept(self, admission_calls) -> None:
        """The report answers in the order the scan met the links"""
        links = [
            _link(SECOND_VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID),
            _link(GONE_LINK_ID, GONE_OBJECT_ID),
            _link(VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID),
        ]

        assert _ids(drop_links_of_hidden_objects(links, INTERFACE_OBJECTS, REQUEST_USER)) == [
            SECOND_VIEWABLE_LINK_ID, GONE_LINK_ID, VIEWABLE_LINK_ID,
        ]

    def test_one_read_asks_about_the_existing_objects_only_for_view(self, admission_calls) -> None:
        """One admission read for the batch, for the caller, VIEW, and only objects that exist - each once"""
        links = [
            _link(VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID),
            _link(SECOND_VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID),
            _link(HIDDEN_LINK_ID, HIDDEN_OBJECT_ID),
            _link(GONE_LINK_ID, GONE_OBJECT_ID),
        ]

        drop_links_of_hidden_objects(links, INTERFACE_OBJECTS, REQUEST_USER)

        assert admission_calls == [(REQUEST_USER, ScopeOperation.VIEW, {VIEWABLE_OBJECT_ID, HIDDEN_OBJECT_ID})]

    def test_no_link_keeps_nothing(self, admission_calls) -> None:
        """An installation without dangling links answers an empty list"""
        assert not drop_links_of_hidden_objects([], INTERFACE_OBJECTS, REQUEST_USER)


class TestReadInterfaceObjects:
    """read_interface_objects - one projected read for every linked object"""

    def test_one_query_for_every_object_projected(self) -> None:
        """Each object asked once, in one $in, read only as far as a row lookup goes"""
        objects_manager = MagicMock()
        objects_manager.find_objects.return_value = [{'public_id': VIEWABLE_OBJECT_ID}, {'public_id': HIDDEN_OBJECT_ID}]
        links = [_link(VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID), _link(SECOND_VIEWABLE_LINK_ID, VIEWABLE_OBJECT_ID),
                 _link(HIDDEN_LINK_ID, HIDDEN_OBJECT_ID), _link(UNADDRESSED_LINK_ID, None)]

        found = read_interface_objects(objects_manager, links)

        assert set(found) == {VIEWABLE_OBJECT_ID, HIDDEN_OBJECT_ID}
        objects_manager.find_objects.assert_called_once_with(
            {'public_id': {'$in': [VIEWABLE_OBJECT_ID, HIDDEN_OBJECT_ID]}}, as_dict=True,
            projection=INTERFACE_OBJECT_PROJECTION,
        )
        objects_manager.get_object.assert_not_called()

    def test_no_link_reads_nothing(self) -> None:
        """An installation without links"""
        objects_manager = MagicMock()

        assert not read_interface_objects(objects_manager, [])
        objects_manager.find_objects.assert_not_called()

    def test_the_projection_reads_no_field(self) -> None:
        """The id, the Type and the multi-data sections - never the object's fields"""
        assert set(INTERFACE_OBJECT_PROJECTION) == {'_id', 'public_id', 'type_id', 'multi_data_sections'}


SUBNET_ID: int = 31
HIDDEN_SUBNET_TYPE_ID: int = 41
SUBNET_NAME: str = 'Office LAN'
CANDIDATE_OBJECTS: list[dict[str, Any]] = [{'public_id': VIEWABLE_OBJECT_ID}]


class TestReadVisibleSubnetNames:
    """The subnet names of the picker's rows - read only for the subnets the caller may see"""

    @staticmethod
    def _objects_manager(monkeypatch: pytest.MonkeyPatch, subnet_ids: list[int]) -> MagicMock:
        """A manager answering one named subnet; the rows reference ``subnet_ids``"""
        monkeypatch.setattr(link_helper_module, 'referenced_subnet_ids', lambda _objects: subnet_ids)
        objects_manager: MagicMock = MagicMock()
        objects_manager.find_objects.return_value = [
            {'public_id': SUBNET_ID, 'fields': [{'name': SubnetField.NAME.value, 'value': SUBNET_NAME}]}]

        return objects_manager

    def test_nothing_hidden_reads_the_subnets_by_id(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Without a filter the read is the plain id lookup"""
        objects_manager: MagicMock = self._objects_manager(monkeypatch, [SUBNET_ID])

        names: dict[int, str] = read_visible_subnet_names(objects_manager, CANDIDATE_OBJECTS, NO_HIDDEN_OBJECTS)

        assert names == {SUBNET_ID: SUBNET_NAME}
        objects_manager.find_objects.assert_called_once_with({'public_id': {'$in': [SUBNET_ID]}}, as_dict=True)

    def test_hidden_objects_narrow_the_read(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The caller's filter is ANDed with the ids, so a hidden subnet is never read"""
        objects_manager: MagicMock = self._objects_manager(monkeypatch, [SUBNET_ID])

        read_visible_subnet_names(objects_manager, CANDIDATE_OBJECTS, hidden_types_from([HIDDEN_SUBNET_TYPE_ID]))

        objects_manager.find_objects.assert_called_once_with(
            {'$and': [{'public_id': {'$in': [SUBNET_ID]}}, {'type_id': {'$nin': [HIDDEN_SUBNET_TYPE_ID]}}]},
            as_dict=True)

    def test_no_referenced_subnet_reads_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """No row names a subnet: no query at all"""
        objects_manager: MagicMock = self._objects_manager(monkeypatch, [])

        assert not read_visible_subnet_names(objects_manager, CANDIDATE_OBJECTS, NO_HIDDEN_OBJECTS)
        objects_manager.find_objects.assert_not_called()
