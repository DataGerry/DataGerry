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
Unit tests for AccessHistoryManager.insert_entries and apply_retention - no database

A real manager with its database calls replaced: the ids are reserved once, ``before_insert`` sees them before the
insert runs, and every failure - the reservation, the insert, the model - is raised as the manager's insert error
carrying the original. The retention creates the TTL index, changes its expiry in place, or drops it for 0; a failed
collection read or index command is the manager's update error carrying the original
"""
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock

import pytest
from pymongo.errors import OperationFailure

from cmdb.manager.access_history_manager import AccessHistoryManager
from cmdb.models.access_model import HISTORY_TTL_INDEX_NAME, SECONDS_PER_DAY, CmdbAccessHistory
from cmdb.errors.database import GetCollectionError
from cmdb.errors.manager import BaseManagerGetError, BaseManagerInsertError
from cmdb.errors.manager.access_history_manager import AccessHistoryManagerInsertError, AccessHistoryManagerUpdateError
# -------------------------------------------------------------------------------------------------------------------- #

NOW: datetime = datetime(2026, 11, 26, tzinfo=timezone.utc)
RESERVED: list[int] = [41, 42]


def _entry(document_id: int) -> dict[str, Any]:
    """One entry without its id"""
    return {'time': NOW, 'user_id': 1, 'user_name': 'admin', 'action': 'create', 'kind': 'scope_role',
            'document_id': document_id, 'before': None, 'after': {'name': 'r'}, 'changed': ['name'],
            'comment': None, 'group_ids': [], 'source': 'route'}


ENTRIES: list[dict[str, Any]] = [_entry(1), _entry(2)]


@pytest.fixture(name='calls')
def fixture_calls() -> list[Any]:
    """What the manager asked the database, in order"""
    return []


@pytest.fixture(name='history')
def fixture_history(calls: list[Any]) -> AccessHistoryManager:
    """A manager without a database: the reservation answers RESERVED, the insert answers the documents' ids"""
    manager: AccessHistoryManager = AccessHistoryManager.__new__(AccessHistoryManager)
    manager.model = CmdbAccessHistory

    def _reserve(count: int) -> list[int]:
        calls.append(('reserve', count))

        return RESERVED[:count]

    def _insert(documents: list[dict[str, Any]], skip_public: bool = False) -> list[int]:
        calls.append(('insert', [document['public_id'] for document in documents], skip_public))

        return [document['public_id'] for document in documents]

    manager.reserve_public_ids = _reserve
    manager.insert_many = _insert

    return manager


def test_the_reserved_ids_are_handed_over_before_the_insert(history: AccessHistoryManager, calls: list[Any]) -> None:
    """One reservation, the hook, one insert of exactly those ids"""
    answered: list[int] = history.insert_entries(ENTRIES, before_insert=lambda ids: calls.append(('hook', ids)))

    assert answered == RESERVED
    assert calls == [('reserve', len(ENTRIES)), ('hook', RESERVED), ('insert', RESERVED, True)]


def test_no_entries_reserve_nothing(history: AccessHistoryManager, calls: list[Any]) -> None:
    """Nothing asked, nothing read - the hook is not called either"""
    assert history.insert_entries([], before_insert=lambda ids: calls.append(('hook', ids))) == []
    assert not calls


@pytest.mark.parametrize('failing, error', [
    ('reserve_public_ids', BaseManagerGetError('counter down')),
    ('insert_many', BaseManagerInsertError('bulk write failed')),
], ids=['reservation', 'insert'])
def test_a_database_failure_is_the_managers_insert_error(history: AccessHistoryManager, failing: str,
                                                         error: Exception) -> None:
    """The original is the wrapper's argument, not a TypeError from the except clause"""
    def _fail(*_args: Any, **_kwargs: Any) -> Any:
        raise error

    setattr(history, failing, _fail)

    with pytest.raises(AccessHistoryManagerInsertError) as raised:
        history.insert_entries(ENTRIES)

    assert raised.value.args[0] is error


def test_a_model_failure_is_the_managers_insert_error(history: AccessHistoryManager,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    """An entry the model cannot take - its declared error, wrapped"""
    error: Exception = CmdbAccessHistory.INIT_FROM_DATA_ERROR('broken entry')

    def _fail(_data: Any) -> Any:
        raise error

    monkeypatch.setattr(CmdbAccessHistory, 'from_data', _fail)

    with pytest.raises(AccessHistoryManagerInsertError) as raised:
        history.insert_entries(ENTRIES)

    assert raised.value.args[0] is error


def test_a_failing_hook_inserts_nothing(history: AccessHistoryManager, calls: list[Any]) -> None:
    """The hook runs before the insert - its error stops the write"""
    def _hook(_ids: list[int]) -> None:
        raise RuntimeError('ledger full')

    with pytest.raises(RuntimeError):
        history.insert_entries(ENTRIES, before_insert=_hook)

    assert [call[0] for call in calls] == ['reserve']


RETENTION_DAYS: int = 30


def _retention_manager(collection: MagicMock) -> AccessHistoryManager:
    """A manager whose database manager answers the given collection"""
    manager: AccessHistoryManager = AccessHistoryManager.__new__(AccessHistoryManager)
    manager.dbm = MagicMock()
    manager.dbm.get_collection.return_value = collection
    manager.collection = CmdbAccessHistory.COLLECTION
    manager.db_name = 'db'

    return manager


def _collection(with_index: bool) -> MagicMock:
    """A collection with or without the TTL index"""
    collection = MagicMock()
    collection.index_information.return_value = {HISTORY_TTL_INDEX_NAME: {}} if with_index else {}

    return collection


class TestApplyRetention:
    """The TTL index on the entries' time, in every state it may be found in"""

    def test_days_create_the_index(self) -> None:
        """No index yet: created on the time, ascending, with the expiry in seconds"""
        collection = _collection(with_index=False)
        _retention_manager(collection).apply_retention(RETENTION_DAYS)

        collection.create_index.assert_called_once_with([('time', 1)], name=HISTORY_TTL_INDEX_NAME,
                                                        expireAfterSeconds=RETENTION_DAYS * SECONDS_PER_DAY)
        collection.database.command.assert_not_called()

    def test_days_change_an_existing_index_in_place(self) -> None:
        """collMod, not a drop and a create"""
        collection = _collection(with_index=True)
        _retention_manager(collection).apply_retention(RETENTION_DAYS)

        collection.database.command.assert_called_once_with('collMod', CmdbAccessHistory.COLLECTION, index={
            'name': HISTORY_TTL_INDEX_NAME, 'expireAfterSeconds': RETENTION_DAYS * SECONDS_PER_DAY})
        collection.create_index.assert_not_called()

    @pytest.mark.parametrize('with_index', [True, False])
    def test_zero_keeps_every_entry(self, with_index: bool) -> None:
        """The index dropped when there is one; nothing created"""
        collection = _collection(with_index)
        _retention_manager(collection).apply_retention(0)

        assert collection.drop_index.call_count == int(with_index)
        collection.create_index.assert_not_called()
        collection.database.command.assert_not_called()

    def test_a_failed_index_command_is_the_managers_update_error(self) -> None:
        """Carrying the database's error"""
        collection = _collection(with_index=False)
        cause = OperationFailure('refused')
        collection.create_index.side_effect = cause

        with pytest.raises(AccessHistoryManagerUpdateError) as raised:
            _retention_manager(collection).apply_retention(RETENTION_DAYS)

        assert raised.value.args[0] is cause

    def test_an_unreadable_collection_is_the_managers_update_error(self) -> None:
        """The collection read failing, before any index is touched"""
        cause = GetCollectionError('down')
        manager: AccessHistoryManager = _retention_manager(_collection(with_index=False))
        manager.dbm.get_collection.side_effect = cause

        with pytest.raises(AccessHistoryManagerUpdateError) as raised:
            manager.apply_retention(RETENTION_DAYS)

        assert raised.value.args[0] is cause
