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
Integration tests: the ScopeFiltersManager against a booted database

On a scratch database carrying the production indexes (the session database has none): a filter is stored under a
new public_id, replaced whole and removed, each answering what it did; the unique name index refuses a second filter
under a stored name and a rename onto one, and the managers' errors carry the duplicate key cause - so the route's
``abort_if_duplicate`` answers the readable 400, not a 500
"""
from typing import Any, Iterator

import pytest
from werkzeug.exceptions import BadRequest

from cmdb.database import MongoDatabaseManager
from cmdb.database.database_services.collection_validator import CollectionValidator
from cmdb.errors.database import DocumentDuplicateKeyError
from cmdb.errors.manager.scope_filters_manager import ScopeFiltersManagerInsertError, ScopeFiltersManagerUpdateError
from cmdb.interface.rest_api.routes.routes_helper import abort_if_duplicate
from cmdb.manager import ScopeFiltersManager
from cmdb.utils.error_chain import find_cause
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH_SUFFIX: str = '-scope-filters'
TAKEN: str = 'taken!'
SCOPE: list[dict[str, Any]] = [{'field': 'host', 'op': 'starts_with', 'value': 'srv'}]
MISSING_ID: int = 99


def _filter(name: str, description: str = '') -> dict[str, Any]:
    """A filter body"""
    return {'name': name, 'description': description, 'scope': SCOPE}


@pytest.fixture(name='manager')
def fixture_manager(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[ScopeFiltersManager]:
    """The manager of a scratch database booted once - the unique name index exists"""
    scratch: str = f'{database_name}{SCRATCH_SUFFIX}'
    client = database_manager.connector.client
    client.drop_database(scratch)
    CollectionValidator(scratch, database_manager).init_management_collections()

    yield ScopeFiltersManager(database_manager, scratch)

    client.drop_database(scratch)


def test_stored_replaced_and_removed(manager: ScopeFiltersManager) -> None:
    """Each write answers what it did; the stored document follows"""
    first: int = manager.store_filter(_filter('first'))
    second: int = manager.store_filter(_filter('second'))

    assert second == first + 1
    assert manager.replace_filter(first, {'public_id': first, **_filter('first', 'changed')}) is True
    assert manager.get_item(first, as_dict=True)['description'] == 'changed'
    assert manager.remove_filter(first) is True
    assert manager.get_item(first, as_dict=True) is None
    assert manager.get_item(second, as_dict=True)['name'] == 'second'


def test_a_missing_filter_is_neither_replaced_nor_removed(manager: ScopeFiltersManager) -> None:
    """False, nothing created"""
    assert manager.replace_filter(MISSING_ID, {'public_id': MISSING_ID, **_filter('x')}) is False
    assert manager.remove_filter(MISSING_ID) is False
    assert manager.count_documents({}) == 0


def test_a_second_filter_under_a_stored_name_is_the_readable_400(manager: ScopeFiltersManager) -> None:
    """The insert error carries the duplicate key; one filter stored"""
    manager.store_filter(_filter('first'))

    with pytest.raises(ScopeFiltersManagerInsertError) as raised:
        manager.store_filter(_filter('first'))

    assert find_cause(raised.value, DocumentDuplicateKeyError) is not None
    assert manager.count_documents({}) == 1

    with pytest.raises(BadRequest) as answered:
        abort_if_duplicate(raised.value, TAKEN)

    assert answered.value.description == TAKEN


def test_a_rename_onto_a_stored_name_is_the_readable_400(manager: ScopeFiltersManager) -> None:
    """The update error carries the duplicate key; the filter keeps its name"""
    manager.store_filter(_filter('first'))
    second: int = manager.store_filter(_filter('second'))

    with pytest.raises(ScopeFiltersManagerUpdateError) as raised:
        manager.replace_filter(second, {'public_id': second, **_filter('first')})

    assert find_cause(raised.value, DocumentDuplicateKeyError) is not None
    assert manager.get_item(second, as_dict=True)['name'] == 'second'

    with pytest.raises(BadRequest):
        abort_if_duplicate(raised.value, TAKEN)
