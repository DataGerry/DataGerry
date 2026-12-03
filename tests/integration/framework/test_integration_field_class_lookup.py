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
Integration tests for access_engine.field_class_lookup, against the test MongoDB

A stored Type's classed fields are read through the real Types manager: the classes by field name, an unclassed field
left out, the ``system`` ones picked out of the stored definition; a Type that is not stored has none
"""
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.access_engine.field_class_lookup import system_field_names, type_field_classes
from cmdb.models.access_model import SYSTEM_FIELD_CLASS
from cmdb.models.type_model import CmdbType
from cmdb.models.user_model import CmdbUser
# -------------------------------------------------------------------------------------------------------------------- #

# The lookup reads through ManagerProvider, which reads the REST app's context
pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID, MISSING_TYPE_ID = 9781, 9789
COMPLIANCE: str = 'compliance'
USER: CmdbUser = CmdbUser(public_id=9771, user_name='field-class-lookup', active=True, group_ids=[])
FIELDS: list[dict[str, Any]] = [{'type': 'text', 'name': 'host', 'label': 'Host', 'protection': COMPLIANCE},
                                {'type': 'text', 'name': 'serial', 'label': 'Serial', 'protection': SYSTEM_FIELD_CLASS},
                                {'type': 'text', 'name': 'note', 'label': 'Note'}]


@pytest.fixture(name='stored_type', autouse=True)
def fixture_stored_type(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[dict[str, Any]]:
    """One Type with a classed, a system and a regular field; removed after"""
    database = database_manager.connector.client[database_name]
    document: dict[str, Any] = {'public_id': TYPE_ID, 'name': 'field-class-lookup', 'label': 'L', 'fields': FIELDS}
    database[CmdbType.COLLECTION].insert_one(dict(document))

    yield document

    database[CmdbType.COLLECTION].delete_many({'public_id': TYPE_ID})


def test_the_stored_type_s_classes(stored_type: dict[str, Any]) -> None:
    """The classed fields by name; the system field among them"""
    classes: dict[str, str] = type_field_classes(USER, TYPE_ID)

    assert classes == {'host': COMPLIANCE, 'serial': SYSTEM_FIELD_CLASS}
    assert system_field_names(stored_type['fields']) == {'serial'}


def test_a_type_not_stored_has_none() -> None:
    """Nothing found, nothing classed"""
    assert type_field_classes(USER, MISSING_TYPE_ID) == {}
