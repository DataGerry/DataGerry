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
Integration tests for access_engine.field_default_lookup, against the test MongoDB

A stored Type's declared defaults are read through the real Types manager: the defaults by field name, a field without
one or with an empty one left out; a Type that is not stored has none
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine.field_default_lookup import type_field_defaults
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

# The lookup reads through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID, MISSING_TYPE_ID = 94891, 94899
USER: CmdbUser = CmdbUser(public_id=94892, user_name='field-default-lookup', active=True, group_ids=[])
FIELDS: list[dict[str, Any]] = [{'type': 'text', 'name': 'kind', 'label': 'Kind', 'value': 'ipv4'},
                                {'type': 'number', 'name': 'count', 'label': 'Count', 'value': 0},
                                {'type': 'text', 'name': 'note', 'label': 'Note', 'value': ''},
                                {'type': 'text', 'name': 'host', 'label': 'Host'}]


@pytest.fixture(autouse=True)
def fixture_stored_type(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """One Type with two defaults, an empty one and a field without; removed after"""
    database = database_manager.connector.client[database_name]
    database[CmdbType.COLLECTION].insert_one({'public_id': TYPE_ID, 'name': 'field-default-lookup', 'label': 'L',
                                              'fields': FIELDS})

    yield

    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})


def test_the_stored_type_s_defaults() -> None:
    """0 is a default; an empty one and none are not"""
    assert type_field_defaults(USER, TYPE_ID) == {'kind': 'ipv4', 'count': 0}


def test_a_type_not_stored_has_none() -> None:
    """Nothing found, no default"""
    assert type_field_defaults(USER, MISSING_TYPE_ID) == {}
