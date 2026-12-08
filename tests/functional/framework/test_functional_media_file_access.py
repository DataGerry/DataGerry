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
Functional tests: a media file attached to objects is as readable as any of them

Seeds an open Type and a Type the caller (outside the administrator group) may not read, an object of each, and four files: attached to the hidden object only,
to both objects, to the open one, and to an object that no longer exists. Pinned over the real routes: the list leaves
out only the file attached to the hidden object alone (the total too); reading, downloading, updating and deleting it
answer 403, as does deleting the folder holding it; an update that leaves the hidden reference out keeps it; attaching a
file to the hidden object is a 403, to no object a 400
"""
import json
import re
from io import BytesIO
from http import HTTPStatus
from typing import Any, Iterator

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.object_model import CmdbObject
from cmdb.models.type_model import CmdbType
from cmdb.framework.media_library import MediaFile
from cmdb.framework.media_library.media_library_constants import (
    MEDIA_FILE_REFERENCE_HIDDEN_MSG,
    MEDIA_FILE_REFERENCE_UNKNOWN_MSG,
)
from tests.utils.ipam_doc_builders import make_type_doc
from tests.utils.access_caller import AccessCaller, act_as, remove_access_caller, seed_access_caller
from tests.utils.type_access_seed import remove_type_access, seed_type_access
# -------------------------------------------------------------------------------------------------------------------- #

BASE_URL: str = '/media_file/'
FILES_COLLECTION: str = f'{MediaFile.COLLECTION}.files'
CHUNKS_COLLECTION: str = f'{MediaFile.COLLECTION}.chunks'
NAME_PREFIX: str = 'dg-acc-'
OPEN_TYPE, HIDDEN_TYPE = 48901, 48902
OPEN_OBJECT, HIDDEN_OBJECT, GONE_OBJECT = 48911, 48912, 48919
HIDDEN_ONLY, SHARED, OPEN_ONLY, ORPHAN, IN_FOLDER = 'hidden.txt', 'shared.txt', 'open.txt', 'orphan.txt', 'inner.txt'
FOLDER: str = 'acc-folder'


def _upload(rest_api, name: str, metadata: dict[str, Any] | None = None):
    """Uploads a small text file under the module's name prefix"""
    form = {'file': (BytesIO(b'content'), f'{NAME_PREFIX}{name}'), 'metadata': json.dumps(metadata or {})}

    return rest_api.post(BASE_URL, data=form, content_type='multipart/form-data')


def _upload_id(rest_api, name: str, metadata: dict[str, Any] | None = None) -> int:
    """Uploads and answers the new entry's public_id"""
    response = _upload(rest_api, name, metadata)
    assert response.status_code == HTTPStatus.CREATED, response.get_json()

    return response.get_json()['result_id']


def _attached(reference: Any, parent: int | None = None) -> dict[str, Any]:
    """The metadata of a file attached to the given object(s)"""
    return {'reference': reference, 'reference_type': 'object', **({'parent': parent} if parent else {})}


@pytest.fixture(name='library')
def fixture_library(rest_api, database_manager: MongoDatabaseManager, database_name: str,
                    monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    """The Types, the objects and the files - uploaded by the administrator; then the caller, holding every operation
    on the open Type only, sends the test's requests"""
    database = database_manager.connector.client.get_database(database_name)
    files, chunks = database[FILES_COLLECTION], database[CHUNKS_COLLECTION]
    types, objects = database[CmdbType.COLLECTION], database[CmdbObject.COLLECTION]

    def _purge() -> None:
        for doc in list(files.find({'filename': {'$regex': f'^{re.escape(NAME_PREFIX)}'}})):
            chunks.delete_many({'files_id': doc['_id']})
            files.delete_one({'_id': doc['_id']})
        objects.delete_many({'public_id': {'$in': [OPEN_OBJECT, HIDDEN_OBJECT, GONE_OBJECT]}})
        types.delete_many({'public_id': {'$in': [OPEN_TYPE, HIDDEN_TYPE]}})

    _purge()
    types.insert_many([make_type_doc(OPEN_TYPE, 'media-acc-open', None),
                       make_type_doc(HIDDEN_TYPE, 'media-acc-hidden', None)])
    objects.insert_many([{'public_id': object_id, 'type_id': type_id, 'active': True, 'author_id': 1,
                          'version': '1.0.0', 'fields': []}
                         for object_id, type_id in ((OPEN_OBJECT, OPEN_TYPE), (HIDDEN_OBJECT, HIDDEN_TYPE),
                                                    (GONE_OBJECT, OPEN_TYPE))])
    folder_id: int = _upload_id(rest_api, FOLDER, {'folder': True})
    ids: dict[str, Any] = {
        HIDDEN_ONLY: _upload_id(rest_api, HIDDEN_ONLY, _attached(HIDDEN_OBJECT)),
        SHARED: _upload_id(rest_api, SHARED, _attached([HIDDEN_OBJECT, OPEN_OBJECT])),
        OPEN_ONLY: _upload_id(rest_api, OPEN_ONLY, _attached(OPEN_OBJECT)),
        ORPHAN: _upload_id(rest_api, ORPHAN, _attached(GONE_OBJECT)),
        IN_FOLDER: _upload_id(rest_api, IN_FOLDER, _attached(HIDDEN_OBJECT, folder_id)),
        FOLDER: folder_id, 'files': files,
    }
    objects.delete_many({'public_id': GONE_OBJECT})
    caller: AccessCaller = seed_access_caller(database)
    seeded = seed_type_access(database, caller.group_id, [OPEN_TYPE], list(ScopeOperation))
    act_as(monkeypatch, rest_api, caller.user)

    yield ids

    remove_type_access(database, seeded)
    remove_access_caller(database)
    _purge()


def _put(rest_api, library: dict[str, Any], name: str, reference: Any):
    """Re-points a file's references the way the attachment dialogs do"""
    stored = library['files'].find_one({'public_id': library[name]}, {'_id': 0, 'uploadDate': 0})
    stored['metadata'] = {**stored['metadata'], 'reference': reference}
    body = {**stored, 'size': 7, 'children': [], 'hasSubFolders': False, 'inProcess': False}

    return rest_api.put(f'{BASE_URL}?attachment={json.dumps({"reference": True})}', data=json.dumps(body),
                        content_type='application/json')


def test_the_list_leaves_out_only_the_file_of_the_hidden_object_alone(rest_api, library) -> None:
    """Shared, open and orphaned files are listed; the total counts what is listed"""
    body = rest_api.get(BASE_URL, query_string={'metadata': json.dumps({'folder': False})}).get_json()
    listed: set[int] = {entry['public_id'] for entry in body['results']}

    assert {library[SHARED], library[OPEN_ONLY], library[ORPHAN]} <= listed
    assert library[HIDDEN_ONLY] not in listed and library[IN_FOLDER] not in listed
    assert body['total'] == len(body['results'])


@pytest.mark.parametrize('name, status', [(HIDDEN_ONLY, HTTPStatus.FORBIDDEN), (SHARED, HTTPStatus.OK)],
                         ids=['hidden', 'shared'])
def test_reading_and_downloading(rest_api, library, name: str, status: HTTPStatus) -> None:
    """A file attached only to the hidden object is a 403; one shared with a visible object is answered"""
    del library
    in_root: dict[str, str] = {'metadata': json.dumps({'parent': None})}

    assert rest_api.get(f'{BASE_URL}{NAME_PREFIX}{name}', query_string=in_root).status_code == status
    assert rest_api.get(f'{BASE_URL}download/{NAME_PREFIX}{name}', query_string=in_root).status_code == status


def test_updating_the_hidden_file_is_a_403(rest_api, library) -> None:
    """Judged on the stored references"""
    assert _put(rest_api, library, HIDDEN_ONLY, [HIDDEN_OBJECT, OPEN_OBJECT]).status_code == HTTPStatus.FORBIDDEN


def test_leaving_the_hidden_reference_out_keeps_it(rest_api, library) -> None:
    """The shared file sent back with the visible object only: the hidden one stays attached"""
    response = _put(rest_api, library, SHARED, [OPEN_OBJECT])

    assert response.status_code == HTTPStatus.OK, response.get_json()
    stored = library['files'].find_one({'public_id': library[SHARED]})
    assert sorted(stored['metadata']['reference']) == sorted([OPEN_OBJECT, HIDDEN_OBJECT])


def test_attaching_to_the_hidden_object_is_a_403(rest_api, library) -> None:
    """A new reference to an object the writer may not see"""
    response = _put(rest_api, library, OPEN_ONLY, [OPEN_OBJECT, HIDDEN_OBJECT])

    assert (response.status_code, response.get_json()['message']) == (
        HTTPStatus.FORBIDDEN, MEDIA_FILE_REFERENCE_HIDDEN_MSG)


def test_attaching_to_no_object_is_a_400(rest_api, library) -> None:
    """An upload naming an object that does not exist"""
    del library
    response = _upload(rest_api, 'nowhere.txt', _attached(GONE_OBJECT))

    assert (response.status_code, response.get_json()['message']) == (
        HTTPStatus.BAD_REQUEST, MEDIA_FILE_REFERENCE_UNKNOWN_MSG.format(ids=[GONE_OBJECT]))


@pytest.mark.parametrize('name', [HIDDEN_ONLY, FOLDER], ids=['the-file', 'the-folder-holding-one'])
def test_deleting_is_a_403(rest_api, library, name: str) -> None:
    """Nothing is deleted - not the file, not the folder holding it"""
    response = rest_api.delete(f'{BASE_URL}{library[name]}')

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert library['files'].find_one({'public_id': library[name]}) is not None
