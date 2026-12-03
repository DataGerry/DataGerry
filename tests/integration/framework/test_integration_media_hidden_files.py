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
Integration tests: MediaFilesManager.get_many_visible_media_files against real file documents and objects

Four file documents (no content needed - the aggregation reads the documents): attached to a hidden object only, to it
and a visible one, to a visible one, and to an object that does not exist. The object filter admits the visible object
alone: only the first file is hidden - left out of the page and the total
"""
from datetime import datetime, timezone
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.manager.media_files_manager import MEDIA_FILES_COLLECTION, MediaFilesManager
from cmdb.models.object_model import CmdbObject
# -------------------------------------------------------------------------------------------------------------------- #

VISIBLE, HIDDEN, GONE = 48951, 48952, 48959
FILE_HIDDEN, FILE_SHARED, FILE_VISIBLE, FILE_ORPHAN = 48961, 48962, 48963, 48964
FILE_IDS: list[int] = [FILE_HIDDEN, FILE_SHARED, FILE_VISIBLE, FILE_ORPHAN]
ADMIT_VISIBLE: dict[str, Any] = {'public_id': VISIBLE}
CHUNK_SIZE: int = 261120


def _file(public_id: int, name: str, reference: Any) -> dict[str, Any]:
    """A file document as GridFS stores it, without content"""
    return {'public_id': public_id, 'filename': name, 'length': 0, 'chunkSize': CHUNK_SIZE,
            'uploadDate': datetime.now(timezone.utc), 'metadata': {'reference': reference}}


@pytest.fixture(autouse=True)
def _seed(database_manager: MongoDatabaseManager, database_name: str) -> Iterator[None]:
    """The two objects and the four file documents"""
    files = database_manager.get_collection(MEDIA_FILES_COLLECTION, database_name)
    objects = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    files.delete_many({'public_id': {'$in': FILE_IDS}})
    objects.delete_many({'public_id': {'$in': [VISIBLE, HIDDEN]}})
    objects.insert_many([{'public_id': VISIBLE, 'type_id': 1, 'fields': []},
                         {'public_id': HIDDEN, 'type_id': 2, 'fields': []}])
    files.insert_many([
        _file(FILE_HIDDEN, 'h', HIDDEN), _file(FILE_SHARED, 's', [HIDDEN, VISIBLE]), _file(FILE_VISIBLE, 'v', VISIBLE),
        _file(FILE_ORPHAN, 'o', GONE),
    ])

    yield

    files.delete_many({'public_id': {'$in': FILE_IDS}})
    objects.delete_many({'public_id': {'$in': [VISIBLE, HIDDEN]}})


@pytest.fixture(name='manager')
def fixture_manager(database_manager: MongoDatabaseManager) -> MediaFilesManager:
    """A real MediaFilesManager on the test database"""
    return MediaFilesManager(database_manager)


def _listed(manager: MediaFilesManager, criteria: dict[str, Any], object_filter: dict[str, Any],
            **page: Any) -> tuple[list[int], int]:
    """The listed files' ids and the total"""
    result = manager.get_many_visible_media_files(criteria, object_filter, sort=[('public_id', 1)], **page)

    return [file['public_id'] for file in result.results], result.total


def test_only_the_file_of_the_hidden_object_alone_is_hidden(manager: MediaFilesManager) -> None:
    """Shared with a visible object, visible, or attached to nothing that exists: listed"""
    assert _listed(manager, {'public_id': {'$in': FILE_IDS}}, ADMIT_VISIBLE) == (FILE_IDS[1:], len(FILE_IDS) - 1)


def test_the_list_criteria_narrow_the_read(manager: MediaFilesManager) -> None:
    """Files outside the list's own criteria are not listed"""
    assert _listed(manager, {'public_id': FILE_VISIBLE}, ADMIT_VISIBLE) == ([FILE_VISIBLE], 1)


def test_an_open_filter_hides_nothing(manager: MediaFilesManager) -> None:
    """Every object admitted"""
    assert _listed(manager, {'public_id': {'$in': FILE_IDS}}, {}) == (FILE_IDS, len(FILE_IDS))


def test_a_page_counts_every_visible_file(manager: MediaFilesManager) -> None:
    """A cut page: its files, the total of the visible ones"""
    assert _listed(manager, {'public_id': {'$in': FILE_IDS}}, ADMIT_VISIBLE, limit=1, skip=1) == (
        [FILE_IDS[2]], len(FILE_IDS) - 1)
