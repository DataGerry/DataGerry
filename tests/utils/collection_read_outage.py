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
Makes the reads of one collection fail as the database would - an outage of one collection, the rest reading on

``fail_collection_reads(monkeypatch, collection)`` replaces ``MongoDatabaseManager.find_all`` for the test: a read of
that collection raises ``DocumentGetError``, every other read goes to the real method. It answers a function that ends
the outage, so a test can check that the next request reads again
"""
from collections.abc import Callable
from typing import Any

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.errors.database import DocumentGetError
# -------------------------------------------------------------------------------------------------------------------- #

OUTAGE_MESSAGE: str = 'connection lost'


def fail_collection_reads(monkeypatch: pytest.MonkeyPatch, collection: str) -> Callable[[], None]:
    """
    Makes every ``find_all`` on one collection raise ``DocumentGetError`` until the answered function is called

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch - the outage ends with the test at the latest
        collection (str): The collection whose reads fail

    Returns:
        Callable[[], None]: Ends the outage
    """
    real_find_all = MongoDatabaseManager.find_all
    state: dict[str, bool] = {'down': True}

    def find_all(self: MongoDatabaseManager, name: str, db_name: str, *args: Any, **kwargs: Any
                 ) -> list[dict[str, Any]]:
        if state['down'] and name == collection:
            raise DocumentGetError(f'{name}: {OUTAGE_MESSAGE}')

        return real_find_all(self, name, db_name, *args, **kwargs)

    monkeypatch.setattr(MongoDatabaseManager, 'find_all', find_all)

    def _recover() -> None:
        state['down'] = False

    return _recover
