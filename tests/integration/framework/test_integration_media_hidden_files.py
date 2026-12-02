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
Integration tests: MediaFilesManager.hidden_file_ids against real file documents and objects

Four file documents (no content needed - the aggregation reads the documents): attached to a hidden object only, to it
and a visible one, to a visible one, and to an object that does not exist. The object filter admits the visible object
alone: only the first file is hidden
"""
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
        {'public_id': FILE_HIDDEN, 'filename': 'h', 'metadata': {'reference': HIDDEN}},
        {'public_id': FILE_SHARED, 'filename': 's', 'metadata': {'reference': [HIDDEN, VISIBLE]}},
        {'public_id': FILE_VISIBLE, 'filename': 'v', 'metadata': {'reference': VISIBLE}},
        {'public_id': FILE_ORPHAN, 'filename': 'o', 'metadata': {'reference': GONE}},
    ])

    yield

    files.delete_many({'public_id': {'$in': FILE_IDS}})
    objects.delete_many({'public_id': {'$in': [VISIBLE, HIDDEN]}})


@pytest.fixture(name='manager')
def fixture_manager(database_manager: MongoDatabaseManager) -> MediaFilesManager:
    """A real MediaFilesManager on the test database"""
    return MediaFilesManager(database_manager)


def test_only_the_file_of_the_hidden_object_alone_is_hidden(manager: MediaFilesManager) -> None:
    """Shared with a visible object, visible, or attached to nothing that exists: not hidden"""
    assert manager.hidden_file_ids({'public_id': {'$in': FILE_IDS}}, ADMIT_VISIBLE) == [FILE_HIDDEN]


def test_the_list_criteria_narrow_the_read(manager: MediaFilesManager) -> None:
    """Files outside the list's own criteria are not judged"""
    assert manager.hidden_file_ids({'public_id': FILE_VISIBLE}, ADMIT_VISIBLE) == []


def test_an_open_filter_hides_nothing(manager: MediaFilesManager) -> None:
    """Every object admitted"""
    assert manager.hidden_file_ids({'public_id': {'$in': FILE_IDS}}, {}) == []
