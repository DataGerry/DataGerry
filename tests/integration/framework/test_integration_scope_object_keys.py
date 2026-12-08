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
Integration tests: the conditions on the object's own keys and on ``'${now}'`` against real documents in MongoDB

A scratch collection holds objects with an author, a last editor (or none, or a null one), creation and last edit
times around a fixed evaluation instant, and a date field. Each condition is asked which it matches in MongoDB, and the
in-memory matcher must answer the same for every document - the twin ``can()`` relies on
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.framework.scope_compiler import (
    NOW_TOKEN,
    ScopeContext,
    ScopeField,
    compile_scope,
    document_matches,
    resolve_scope_fields,
)
# -------------------------------------------------------------------------------------------------------------------- #

SCRATCH: str = 'scope-object-keys.objects'
NOW: datetime = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
ME: int = 12
OTHER: int = 13


def _object(public_id: int, due: datetime | None = None, **keys: Any) -> dict[str, Any]:
    """An object with the given own keys and a due date entry"""
    return {'public_id': public_id, 'fields': [{'name': 'due', 'value': due}], **keys}


OBJECTS: list[dict[str, Any]] = [
    _object(1, author_id=ME, editor_id=None, creation_time=datetime(2026, 12, 7, 11, 59),
            last_edit_time=None, due=datetime(2026, 12, 7, 11, 0)),
    _object(2, author_id=OTHER, editor_id=ME, creation_time=datetime(2026, 12, 1, 8, 0),
            last_edit_time=datetime(2026, 12, 7, 12, 30), due=datetime(2026, 12, 8)),
    _object(3, author_id=OTHER, editor_id=OTHER, creation_time=datetime(2026, 10, 1),
            last_edit_time=datetime(2026, 10, 2)),
    _object(4, author_id=ME, creation_time=datetime(2026, 12, 7, 12, 1)),
]


@pytest.fixture(name='objects', autouse=True)
def fixture_objects(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[Any]:
    """The scratch collection, dropped after"""
    collection = database_manager.connector.client[database_name][SCRATCH]
    collection.drop()
    collection.insert_many([dict(document) for document in OBJECTS])

    yield collection

    collection.drop()


@pytest.mark.parametrize('block, expected', [
    ({'field': 'author_id', 'op': 'equals', 'value': {'user': 'me'}}, [1, 4]),
    ({'field': 'author_id', 'op': 'not_equals', 'value': ME}, [2, 3]),
    ({'field': 'editor_id', 'op': 'in', 'value': {'user': 'me'}}, [2]),
    ({'field': 'editor_id', 'op': 'not_in', 'value': [ME]}, [3]),
    ({'field': 'editor_id', 'op': 'is_empty'}, [1, 4]),
    ({'field': 'editor_id', 'op': 'exists'}, [2, 3]),
    ({'field': 'creation_time', 'op': 'lt', 'value': NOW_TOKEN}, [1, 2, 3]),
    ({'field': 'creation_time', 'op': 'gt', 'value': NOW_TOKEN}, [4]),
    ({'field': 'creation_time', 'op': 'equals', 'value': '2026-12-07'}, [1, 4]),
    ({'field': 'creation_time', 'op': 'gte', 'value': {'days_ago': 7}}, [1, 2, 4]),
    ({'field': 'creation_time', 'op': 'not_equals', 'value': '2026-12-07'}, [2, 3]),
    ({'field': 'creation_time', 'op': 'between', 'value': ['2026-12-01', NOW_TOKEN]}, [1, 2]),
    ({'field': 'last_edit_time', 'op': 'lte', 'value': NOW_TOKEN}, [3]),
    ({'field': 'last_edit_time', 'op': 'is_empty'}, [1, 4]),
    ({'field': 'due', 'op': 'lt', 'value': NOW_TOKEN}, [1]),
    ({'field': 'due', 'op': 'gte', 'value': NOW_TOKEN}, [2]),
], ids=['author-me', 'author-not', 'editor-me', 'editor-not-in-skips-empty', 'editor-empty', 'editor-exists',
        'created-before-now', 'created-after-now', 'created-today', 'created-last-week', 'created-not-today',
        'created-between-day-and-now', 'edited-before-now', 'edited-never', 'overdue', 'due-from-now'])
def test_mongodb_and_the_matcher_agree(objects: Any, block: dict[str, Any], expected: list[int]) -> None:
    """The query's ids, and the matcher on each document"""
    fields, problems = resolve_scope_fields([block['field']], [{'due': ScopeField('date')}])
    assert not problems
    compiled: dict[str, Any] = compile_scope([block], fields, NOW, ScopeContext(user_id=ME))

    assert sorted(document['public_id'] for document in objects.find(compiled)) == expected
    assert sorted(document['public_id'] for document in OBJECTS if document_matches(document, compiled)) == expected
