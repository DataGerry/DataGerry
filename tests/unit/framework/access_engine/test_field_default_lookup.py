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
Unit tests for cmdb.framework.access_engine.field_default_lookup

Pure for ``defaults_of_fields``; ``type_field_defaults`` with the Type read and the request cache stood in. Pinned: only
a declared default that is not empty counts, under ``value``; one projected read per Type, tenant and request
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.access_engine import field_default_lookup as lookup
from cmdb.framework.access_engine.field_default_lookup import defaults_of_fields, type_field_defaults
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID, OTHER_TYPE_ID = 7, 8
TENANT, OTHER_TENANT = 'tenant-a', 'tenant-b'
FIELDS: list[Any] = [
    {'name': 'kind', 'value': 'ipv4'},
    {'name': 'count', 'value': 0},
    {'name': 'note', 'value': ''},
    {'name': 'tags', 'value': []},
    {'name': 'host'},
    {'name': 'stray', 'default': 'x'},
    {'value': 'nameless'},
    'kind',
]


class TestDefaultsOfFields:
    """The declared defaults that fill a field"""

    def test_only_a_value_that_is_not_empty(self) -> None:
        """0 is a value; '', [] and none are not; ``default`` is not where a default is read from; no name, no field"""
        assert defaults_of_fields(FIELDS) == {'kind': 'ipv4', 'count': 0}

    @pytest.mark.parametrize('fields', [None, [], 'kind'], ids=['none', 'empty', 'no-list'])
    def test_no_fields_no_defaults(self, fields: Any) -> None:
        """Nothing to read"""
        assert defaults_of_fields(fields) == {}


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
    monkeypatch.setattr(lookup, 'request_cache', lambda key: state['cache'] if key == lookup.FIELD_DEFAULTS_CACHE_KEY
                        else None)

    return state


class TestTypeFieldDefaults:
    """One projected read per Type, tenant and request"""

    def test_the_defaults_of_the_type(self, read: dict[str, Any]) -> None:
        """Read by id, the names and values projected only"""
        assert type_field_defaults(MagicMock(), TYPE_ID) == {'kind': 'ipv4', 'count': 0}

        kwargs: dict[str, Any] = read['types'].find.call_args.kwargs
        assert kwargs['criteria'] == {'public_id': TYPE_ID}
        assert kwargs['projection'] == {'_id': 0, 'fields.name': 1, 'fields.value': 1}

    @pytest.mark.parametrize('type_id', [None, '7', 7.0, True])
    def test_an_id_that_is_no_int_reads_nothing(self, read: dict[str, Any], type_id: Any) -> None:
        """A bool is no id either"""
        assert type_field_defaults(MagicMock(), type_id) == {}
        read['types'].find.assert_not_called()

    def test_a_second_call_is_served_from_the_request(self, read: dict[str, Any]) -> None:
        """One read for two calls"""
        first = type_field_defaults(MagicMock(), TYPE_ID)

        assert type_field_defaults(MagicMock(), TYPE_ID) == first
        assert read['types'].find.call_count == 1

    def test_the_cache_is_kept_per_tenant(self, read: dict[str, Any]) -> None:
        """The same Type id of another tenant database is read again"""
        type_field_defaults(MagicMock(), TYPE_ID)
        read['tenant'] = OTHER_TENANT
        type_field_defaults(MagicMock(), TYPE_ID)

        assert read['types'].find.call_count == 2
        assert set(read['cache']) == {(TENANT, TYPE_ID), (OTHER_TENANT, TYPE_ID)}

    def test_a_missing_type_has_no_defaults_and_is_kept(self, read: dict[str, Any]) -> None:
        """Nothing found - and not read again"""
        assert type_field_defaults(MagicMock(), OTHER_TYPE_ID) == {}
        assert type_field_defaults(MagicMock(), OTHER_TYPE_ID) == {}
        assert read['types'].find.call_count == 1

    def test_outside_a_request_every_call_reads(self, read: dict[str, Any]) -> None:
        """No cache to keep it in"""
        read['cache'] = None
        type_field_defaults(MagicMock(), TYPE_ID)
        type_field_defaults(MagicMock(), TYPE_ID)

        assert read['types'].find.call_count == 2
