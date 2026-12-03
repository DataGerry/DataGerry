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
Unit tests for access_engine.field_class_lookup - the fields' classes of a Type

Pure for ``system_field_names``; ``type_field_classes`` with the Type read and the request cache stood in. Pinned:
only ``system`` fields are the server's; a Type id that is no int reads nothing; one projected read per Type and
request, kept per tenant database; a missing Type has no classes; outside a request every call reads
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.access_engine import field_class_lookup as lookup
from cmdb.framework.access_engine.field_class_lookup import system_field_names, type_field_classes
from cmdb.models.access_model import SYSTEM_FIELD_CLASS
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID, OTHER_TYPE_ID = 7, 8
TENANT, OTHER_TENANT = 'tenant-a', 'tenant-b'
FIELDS: list[dict[str, Any]] = [{'name': 'host', 'protection': 'compliance'},
                                {'name': 'serial', 'protection': SYSTEM_FIELD_CLASS},
                                {'name': 'note'}]


class TestSystemFieldNames:
    """The fields only the server writes"""

    def test_only_the_system_class(self) -> None:
        """Another class and an unclassed field are not the server's"""
        assert system_field_names(FIELDS) == {'serial'}

    @pytest.mark.parametrize('fields', [None, [], [{'name': 'host', 'protection': ''}], ['serial', 3]])
    def test_nothing_classed_is_no_system_field(self, fields: Any) -> None:
        """No list, an empty one, an empty class, entries that are no field"""
        assert system_field_names(fields) == set()


@pytest.fixture(name='read')
def fixture_read(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The Types manager and the tenant stood in; the request cache a dict the test may swap for None"""
    types_manager = MagicMock()
    types_manager.find.side_effect = lambda criteria, projection: (
        [{'fields': FIELDS}] if criteria == {'public_id': TYPE_ID} else [])
    state: dict[str, Any] = {'cache': {}, 'tenant': TENANT, 'types': types_manager}
    provider = MagicMock()
    provider.get_manager.return_value = types_manager
    provider.tenant_database.side_effect = lambda _user: state['tenant']
    monkeypatch.setattr(lookup, 'ManagerProvider', provider)
    monkeypatch.setattr(lookup, 'request_cache', lambda key: state['cache'] if key == lookup.FIELD_CLASSES_CACHE_KEY
                        else None)

    return state


class TestTypeFieldClasses:
    """One projected read per Type, tenant and request"""

    def test_the_classed_fields_of_the_type(self, read: dict[str, Any]) -> None:
        """Read by id, the names and classes projected only"""
        assert type_field_classes(MagicMock(), TYPE_ID) == {'host': 'compliance', 'serial': SYSTEM_FIELD_CLASS}

        kwargs: dict[str, Any] = read['types'].find.call_args.kwargs
        assert kwargs['criteria'] == {'public_id': TYPE_ID}
        assert kwargs['projection'] == {'_id': 0, 'fields.name': 1, 'fields.protection': 1}

    @pytest.mark.parametrize('type_id', [None, '7', 7.0, True])
    def test_an_id_that_is_no_int_reads_nothing(self, read: dict[str, Any], type_id: Any) -> None:
        """A bool is no id either"""
        assert type_field_classes(MagicMock(), type_id) == {}
        read['types'].find.assert_not_called()

    def test_a_second_call_is_served_from_the_request(self, read: dict[str, Any]) -> None:
        """One read for two calls"""
        first = type_field_classes(MagicMock(), TYPE_ID)

        assert type_field_classes(MagicMock(), TYPE_ID) == first
        assert read['types'].find.call_count == 1

    def test_the_cache_is_kept_per_tenant(self, read: dict[str, Any]) -> None:
        """The same Type id of another tenant database is read again"""
        type_field_classes(MagicMock(), TYPE_ID)
        read['tenant'] = OTHER_TENANT
        type_field_classes(MagicMock(), TYPE_ID)

        assert read['types'].find.call_count == 2
        assert set(read['cache']) == {(TENANT, TYPE_ID), (OTHER_TENANT, TYPE_ID)}

    def test_a_missing_type_has_no_classes_and_is_kept(self, read: dict[str, Any]) -> None:
        """Nothing found - and not read again"""
        assert type_field_classes(MagicMock(), OTHER_TYPE_ID) == {}
        assert type_field_classes(MagicMock(), OTHER_TYPE_ID) == {}
        assert read['types'].find.call_count == 1

    def test_outside_a_request_every_call_reads(self, read: dict[str, Any]) -> None:
        """No cache to keep it in"""
        read['cache'] = None
        type_field_classes(MagicMock(), TYPE_ID)
        type_field_classes(MagicMock(), TYPE_ID)

        assert read['types'].find.call_count == 2
