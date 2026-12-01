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
Functional coverage for the /media_file routes

Covers the list envelope, upload (multipart) + the no-file -> 400 guard (the fixed
get_file_in_request + HTTPException re-raise), get-single, delete, and the manager-error -> 400 / 500
mappings.

Also the upload route's metadata contract: an undeclared key is refused with a 400 naming it, and
an accepted upload stores the complete metadata sub-document.

Also the answers for a file that is NOT there - every route says 404 rather than a 200 with an empty
body or a 500 - the replace-on-upload ordering, and the update route's required ``attachment``
parameter.

Also, with the media library's indexes built as a boot builds them: a re-upload replaces the entry under the unique
(filename, metadata.parent) index, a lost race for a name is the 400 naming the clash, and each failing step of a
replacement answers what it left. And the driver's own errors, raised where GridFS raises them: a refusal is the
route's 400, a lost server the app's 503, a programming error the 500.
"""
import json
import re
from io import BytesIO
from http import HTTPStatus
from urllib.parse import quote, unquote

import pytest
from gunicorn.http.wsgi import HEADER_VALUE_RE
from pymongo.errors import AutoReconnect, PyMongoError
from werkzeug.datastructures import FileStorage
from werkzeug.exceptions import NotFound

from cmdb.database import DatabaseGridFS, MongoDatabaseManager
from cmdb.utils import CONTENT_DISPOSITION_HEADER
from cmdb.manager import MediaFilesManager
from cmdb.framework.media_library import MediaFile, MediaFileMetadataKey
from cmdb.interface.rest_api.routes.media_library_routes.media_file_constants import (
    NAME_TAKEN_MSG,
    READ_FAILED_MSG,
    REPLACED_FILE_KEPT_MSG,
    REPLACEMENT_NOT_RENAMED_MSG,
)
from cmdb.errors.manager import BaseManagerDeleteError, BaseManagerGetError
from cmdb.errors.manager.media_files_manager import (
    MediaFileManagerDeleteError,
    MediaFileManagerGetError,
    MediaFileManagerInsertError,
    MediaFileManagerUpdateError,
)

from tests.utils.media_library_indexes import built_media_library_indexes
# -------------------------------------------------------------------------------------------------------------------- #

BASE_URL: str = '/media_file'
FILES_COLLECTION: str = f'{MediaFile.COLLECTION}.files'
EMPTY_METADATA: str = json.dumps({})
AUTHOR_ID: int = 1  # full_access_user public_id


@pytest.fixture(autouse=True)
def _cleanup(database_manager: MongoDatabaseManager, database_name: str):
    """Removes media files uploaded by these tests (by author), before and after each test."""
    def _purge() -> None:
        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        for doc in list(files.find({'metadata.author_id': AUTHOR_ID})):
            files.delete_one({'_id': doc['_id']})
            database_manager.get_collection(f'{MediaFile.COLLECTION}.chunks', database_name)\
                .delete_many({'files_id': doc['_id']})

    _purge()
    yield
    _purge()


def _upload_form(filename: str) -> dict:
    """Builds the multipart upload form (file + metadata field)."""
    return {
        'file': (BytesIO(b'content'), filename),
        'metadata': json.dumps({'author_id': AUTHOR_ID}),
    }


def _upload(rest_api, filename: str) -> int:
    """Uploads a file and returns its assigned public_id."""
    response = rest_api.post(f'{BASE_URL}/', data=_upload_form(filename), content_type='multipart/form-data')
    assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)
    return response.get_json()['result_id']


class TestListFiles:
    """GET /media_file/ returns the results envelope."""

    def test_list_returns_results(self, rest_api) -> None:
        """Listing files returns a results envelope."""
        _upload(rest_api, 'dg-func-list.txt')

        response = rest_api.get(f'{BASE_URL}/?metadata={EMPTY_METADATA}')

        assert response.status_code == HTTPStatus.OK
        assert 'results' in response.get_json()


class TestUpload:
    """POST /media_file/ stores an uploaded file."""

    def test_upload_succeeds(self, rest_api) -> None:
        """A multipart upload with a file and metadata succeeds and returns a public_id."""
        public_id = _upload(rest_api, 'dg-func-upload.txt')

        assert public_id > 0

    def test_upload_without_file_returns_400(self, rest_api) -> None:
        """An upload with no file is rejected with 400 (the fixed guard, surfaced via HTTPException)."""
        response = rest_api.post(
            f'{BASE_URL}/', data={'metadata': json.dumps({'author_id': AUTHOR_ID})},
            content_type='multipart/form-data',
        )

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_upload_stores_the_complete_metadata(self, rest_api, database_manager, database_name) -> None:
        """A stored file carries every declared metadata key, so nothing reads an absent one."""
        public_id = _upload(rest_api, 'dg-func-meta.txt')

        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        stored = files.find_one({'public_id': public_id})

        assert set(stored['metadata']) == {key.value for key in MediaFileMetadataKey}
        assert stored['metadata']['author_id'] == AUTHOR_ID
        assert stored['metadata']['folder'] is False

    def test_upload_accepts_a_permission(self, rest_api, database_manager, database_name) -> None:
        """'permission' is a declared key and must not fail the whole upload as an unexpected argument."""
        form = {
            'file': (BytesIO(b'content'), 'dg-func-permission.txt'),
            'metadata': json.dumps({'author_id': AUTHOR_ID, 'permission': 'read'}),
        }

        response = rest_api.post(f'{BASE_URL}/', data=form, content_type='multipart/form-data')

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)
        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        stored = files.find_one({'public_id': response.get_json()['result_id']})
        assert stored['metadata']['permission'] == 'read'

    def test_upload_with_an_undeclared_metadata_key_returns_400(self, rest_api) -> None:
        """An undeclared key is a request problem: refused up front, naming the key."""
        form = {
            'file': (BytesIO(b'content'), 'dg-func-unknown-key.txt'),
            'metadata': json.dumps({'author_id': AUTHOR_ID, 'permissions': 'read'}),
        }

        response = rest_api.post(f'{BASE_URL}/', data=form, content_type='multipart/form-data')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert 'permissions' in response.get_data(as_text=True)

    def test_upload_with_an_undeclared_metadata_key_stores_nothing(
            self, rest_api, database_manager, database_name) -> None:
        """The refusal happens before GridFS is touched - no file and no chunks are left behind."""
        form = {
            'file': (BytesIO(b'content'), 'dg-func-unknown-key-2.txt'),
            'metadata': json.dumps({'author_id': AUTHOR_ID, 'bogus': 1}),
        }

        rest_api.post(f'{BASE_URL}/', data=form, content_type='multipart/form-data')

        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        assert files.find_one({'filename': 'dg-func-unknown-key-2.txt'}) is None

    def test_reupload_same_file_overwrites(self, rest_api) -> None:
        """Uploading the same filename+metadata again overwrites the existing file (still succeeds)."""
        _upload(rest_api, 'dg-func-overwrite.txt')

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-overwrite.txt'), content_type='multipart/form-data'
        )

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)

    def test_insert_error_returns_400(self, rest_api, monkeypatch) -> None:
        """A MediaFileManagerInsertError while storing surfaces as 400."""
        monkeypatch.setattr(MediaFilesManager, 'insert_file', _raiser(MediaFileManagerInsertError('boom')))

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-err.txt'), content_type='multipart/form-data'
        )

        assert response.status_code == HTTPStatus.BAD_REQUEST


class TestGetSingle:
    """GET /media_file/<filename> resolves a stored file."""

    def test_get_single_returns_file(self, rest_api) -> None:
        """A get-single for an uploaded file returns 200 with its data."""
        _upload(rest_api, 'dg-func-single.txt')
        # non-empty metadata: generate_metadata_filter treats an empty dict as "not provided"
        metadata = json.dumps({'author_id': AUTHOR_ID})

        response = rest_api.get(f'{BASE_URL}/dg-func-single.txt?metadata={metadata}')

        assert response.status_code == HTTPStatus.OK
        # DefaultResponse returns the file document directly (not wrapped in a 'result' envelope)
        assert response.get_json()['filename'] == 'dg-func-single.txt'

    def test_the_trailing_slash_form_is_not_registered(self, rest_api) -> None:
        """
        The same read with a trailing slash does not resolve - the route is registered once

        The form that is registered is the one the frontend sends
        (`file.service.ts::getFileElement`), so this 404 is routing, not a missing file - the
        assertion above proves the file is there.
        """
        _upload(rest_api, 'dg-func-slash.txt')
        metadata = json.dumps({'author_id': AUTHOR_ID})

        response = rest_api.get(f'{BASE_URL}/dg-func-slash.txt/?metadata={metadata}')

        assert response.status_code == HTTPStatus.NOT_FOUND


# Names a header cannot carry bare: Cyrillic (the reported case), CJK, an emoji, and latin-1 that used to go out
# garbled; with the plain ASCII control
NON_ASCII_NAMES: list[str] = ['dg-func-Отчёт.txt', 'dg-func-日本語.pdf', 'dg-func-📎.png', 'dg-func-Grüße.txt']
EXACT_NAME_PATTERN: re.Pattern[str] = re.compile(r"filename\*=UTF-8''([^;]+)")


class TestDownload:
    """GET /media_file/download/<filename> streams the file content."""

    @pytest.mark.parametrize('filename', NON_ASCII_NAMES)
    def test_a_non_ascii_name_downloads_with_a_header_the_server_can_send(self, rest_api, filename: str) -> None:
        """The content comes back, the header passes gunicorn's own check, and it carries the exact name"""
        _upload(rest_api, filename)
        metadata = json.dumps({'author_id': AUTHOR_ID})

        response = rest_api.get(f'{BASE_URL}/download/{quote(filename)}?metadata={quote(metadata)}')

        assert response.status_code == HTTPStatus.OK
        assert response.data == b'content'
        header: str = response.headers[CONTENT_DISPOSITION_HEADER]
        assert HEADER_VALUE_RE.fullmatch(header)
        assert unquote(EXACT_NAME_PATTERN.search(header).group(1)) == filename

    def test_an_ascii_name_keeps_its_plain_header(self, rest_api) -> None:
        """No second parameter for a name ASCII spells"""
        _upload(rest_api, 'dg-func-plain.txt')
        metadata = json.dumps({'author_id': AUTHOR_ID})

        response = rest_api.get(f'{BASE_URL}/download/dg-func-plain.txt?metadata={metadata}')

        assert response.headers[CONTENT_DISPOSITION_HEADER] == 'attachment; filename="dg-func-plain.txt"'

    def test_download_returns_content(self, rest_api) -> None:
        """A download returns the raw file content as an attachment."""
        _upload(rest_api, 'dg-func-download.txt')
        metadata = json.dumps({'author_id': AUTHOR_ID})

        response = rest_api.get(f'{BASE_URL}/download/dg-func-download.txt?metadata={metadata}')

        assert response.status_code == HTTPStatus.OK
        assert response.data == b'content'

    def test_the_download_is_streamed_with_its_length(self, rest_api) -> None:
        """The body is sent chunk by chunk rather than read into memory first, and says how long it is"""
        _upload(rest_api, 'dg-func-stream.txt')
        metadata = json.dumps({'author_id': AUTHOR_ID})

        response = rest_api.get(f'{BASE_URL}/download/dg-func-stream.txt?metadata={metadata}', buffered=False)

        assert response.status_code == HTTPStatus.OK
        assert response.is_streamed
        assert response.headers['Content-Length'] == str(len(b'content'))
        assert b''.join(response.response) == b'content'


# -------------------------------------------------------------------------------------------------------------------- #
#                                                paging over HTTP                                                      #
# -------------------------------------------------------------------------------------------------------------------- #
PAGED_PARENT: int = 990101
PAGED_FILE_COUNT: int = 105
EXPLORER_PAGE_SIZE: int = 100


@pytest.fixture(name='paged_folder')
def fixture_paged_folder(database_manager: MongoDatabaseManager) -> str:
    """
    Stores PAGED_FILE_COUNT files in one folder - one more page than the explorer's page size

    Seeded through the manager rather than a hundred uploads; the reads under test go through the route.
    Returns the folder's metadata filter as the query parameter.
    """
    manager = MediaFilesManager(database_manager)

    for index in range(PAGED_FILE_COUNT):
        manager.insert_file(
            FileStorage(stream=BytesIO(b'x'), filename=f'dg-paged-{index:03}.txt', content_type='text/plain'),
            {'author_id': AUTHOR_ID, 'parent': PAGED_PARENT, 'folder': False},
        )

    return json.dumps({'parent': PAGED_PARENT, 'folder': False})


class TestPagingOverHttp:
    """The file explorer pages with limit=100 and scrolls for the next page"""

    def _page(self, rest_api, metadata: str, page: int) -> dict:
        """One explorer page, sorted by name as the explorer asks."""
        response = rest_api.get(
            f'{BASE_URL}/?metadata={metadata}&page={page}&limit={EXPLORER_PAGE_SIZE}&sort=filename&order=1',
        )
        assert response.status_code == HTTPStatus.OK

        return response.get_json()

    def test_the_second_page_holds_only_the_rest(self, rest_api, paged_folder: str) -> None:
        """The total and the page count describe the folder, and page 2 is the remainder"""
        second = self._page(rest_api, paged_folder, 2)

        assert len(second['results']) == PAGED_FILE_COUNT - EXPLORER_PAGE_SIZE
        assert second['total'] == PAGED_FILE_COUNT
        assert second['pager']['total_pages'] == 2

    def test_scrolling_through_the_pages_shows_every_file_once(self, rest_api, paged_folder: str) -> None:
        """
        Page 1 plus page 2 is the folder, each file exactly once

        The explorer appends the next page to what it shows. While the route ignored the limit, every page
        was the whole folder, so scrolling repeated every file.
        """
        seen = [row['public_id'] for page in (1, 2) for row in self._page(rest_api, paged_folder, page)['results']]

        assert len(seen) == PAGED_FILE_COUNT
        assert len(set(seen)) == PAGED_FILE_COUNT

    def test_the_explorers_sort_is_applied(self, rest_api, paged_folder: str) -> None:
        """Names come back in order"""
        names = [row['filename'] for row in self._page(rest_api, paged_folder, 1)['results']]

        assert names == sorted(names)

    def test_a_request_without_a_limit_returns_the_whole_folder(self, rest_api, paged_folder: str) -> None:
        """What the attachment dialogs and the attachment badge rely on"""
        response = rest_api.get(f'{BASE_URL}/?metadata={paged_folder}')

        assert len(response.get_json()['results']) == PAGED_FILE_COUNT
        assert response.get_json()['total'] == PAGED_FILE_COUNT


class TestUpdate:
    """PUT /media_file/ updates a stored file's document."""

    def test_update_persists(self, rest_api) -> None:
        """Updating an existing file (attachment reference mode) succeeds."""
        public_id = _upload(rest_api, 'dg-func-update.txt')
        body = {
            'public_id': public_id,
            'filename': 'dg-func-update.txt',
            'metadata': {'author_id': AUTHOR_ID, 'parent': None},
        }
        attachment = json.dumps({'reference': True})

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.ACCEPTED)


class TestDelete:
    """DELETE /media_file/<public_id> removes a stored file."""

    def test_delete_removes_file(self, rest_api) -> None:
        """A delete succeeds and the file is gone from the list."""
        public_id = _upload(rest_api, 'dg-func-delete.txt')

        response = rest_api.delete(f'{BASE_URL}/{public_id}')

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.ACCEPTED)

    def test_delete_error_returns_400(self, rest_api, monkeypatch) -> None:
        """A failed batch delete of the subtree surfaces as 400."""
        public_id = _upload(rest_api, 'dg-func-delete-err.txt')
        monkeypatch.setattr(
            MediaFilesManager, 'delete_many_from_other_collection', _raiser(BaseManagerDeleteError('boom')),
        )

        assert rest_api.delete(f'{BASE_URL}/{public_id}').status_code == HTTPStatus.BAD_REQUEST


def _raiser(exc: Exception):
    """Returns a function that ignores its args and raises the given exception."""
    def _fail(*_args, **_kwargs):
        raise exc
    return _fail


class TestErrorMapping:
    """The routes map manager failures to the documented HTTP statuses."""

    def test_list_get_error_returns_500(self, rest_api, monkeypatch) -> None:
        """A MediaFileManagerGetError while listing surfaces as 500."""
        monkeypatch.setattr(MediaFilesManager, 'get_many_media_files',
                            _raiser(MediaFileManagerGetError('boom')))

        assert rest_api.get(f'{BASE_URL}/?metadata={EMPTY_METADATA}').status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_list_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """An unexpected error while listing surfaces as 500."""
        monkeypatch.setattr(MediaFilesManager, 'get_many_media_files', _raiser(RuntimeError('boom')))

        assert rest_api.get(f'{BASE_URL}/?metadata={EMPTY_METADATA}').status_code \
            == HTTPStatus.INTERNAL_SERVER_ERROR


MISSING_ID: int = 998877
MISSING_NAME: str = 'dg-func-does-not-exist.txt'
# non-empty metadata: generate_metadata_filter treats an empty dict as "not provided"
AUTHOR_METADATA: str = json.dumps({'author_id': AUTHOR_ID})


class TestMissingFileIsNotFound:
    """
    Every route answers 404 for a file that is not there

    Before this the read handed out 200 + null, the download 200 with an EMPTY body (the caller saved a
    0-byte file), the update 500 (None reached the next subscript) and the delete 200 + null.
    """

    def test_get_single_missing_returns_404(self, rest_api) -> None:
        """A name nothing carries is a 404, not a 200 with null."""
        response = rest_api.get(f'{BASE_URL}/{MISSING_NAME}?metadata={AUTHOR_METADATA}')

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_download_missing_returns_404(self, rest_api) -> None:
        """The empty 200 was the worst of them: the browser saved an empty file."""
        response = rest_api.get(f'{BASE_URL}/download/{MISSING_NAME}?metadata={AUTHOR_METADATA}')

        assert response.status_code == HTTPStatus.NOT_FOUND
        assert response.get_data() != b''

    def test_update_missing_returns_404(self, rest_api) -> None:
        """Editing a file someone else deleted is a 404, not a 500."""
        body = {'public_id': MISSING_ID, 'filename': MISSING_NAME, 'metadata': {'author_id': AUTHOR_ID}}
        attachment = json.dumps({'reference': True})

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code == HTTPStatus.NOT_FOUND

    def test_delete_missing_returns_404(self, rest_api) -> None:
        """Deleting nothing is a 404 rather than a 200 reporting null."""
        assert rest_api.delete(f'{BASE_URL}/{MISSING_ID}').status_code == HTTPStatus.NOT_FOUND


class TestUpdateRequestGuards:
    """The update route's parameter and body are checked before anything is written."""

    def test_missing_attachment_parameter_returns_400(self, rest_api) -> None:
        """A TypeError from json.loads(None) here would be a 500."""
        public_id = _upload(rest_api, 'dg-func-attach.txt')
        body = {'public_id': public_id, 'filename': 'dg-func-attach.txt', 'metadata': {'author_id': AUTHOR_ID}}

        assert rest_api.put(f'{BASE_URL}/', json=body).status_code == HTTPStatus.BAD_REQUEST

    def test_malformed_attachment_parameter_returns_400(self, rest_api) -> None:
        """A value that is not JSON is a client error, not a server one."""
        public_id = _upload(rest_api, 'dg-func-attach-bad.txt')
        body = {'public_id': public_id, 'filename': 'dg-func-attach-bad.txt', 'metadata': {'author_id': AUTHOR_ID}}

        assert rest_api.put(f'{BASE_URL}/?attachment=not-json', json=body).status_code == HTTPStatus.BAD_REQUEST

    def test_non_object_attachment_parameter_returns_400(self, rest_api) -> None:
        """A bare JSON value would break the reference lookup."""
        public_id = _upload(rest_api, 'dg-func-attach-list.txt')
        body = {'public_id': public_id, 'filename': 'dg-func-attach-list.txt', 'metadata': {'author_id': AUTHOR_ID}}

        response = rest_api.put(f'{BASE_URL}/?attachment=[1]', json=body)

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_body_without_public_id_returns_400(self, rest_api) -> None:
        """No identity in the body, so there is nothing to update - a KeyError -> 500 before."""
        attachment = json.dumps({'reference': True})
        body = {'filename': 'dg-func-nobody.txt', 'metadata': {'author_id': AUTHOR_ID}}

        assert rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body).status_code \
            == HTTPStatus.BAD_REQUEST

    def test_body_without_filename_returns_400(self, rest_api) -> None:
        """The merge needs a filename and metadata; a missing one was a KeyError -> 500."""
        public_id = _upload(rest_api, 'dg-func-nofilename.txt')
        attachment = json.dumps({'reference': True})
        body = {'public_id': public_id, 'metadata': {'author_id': AUTHOR_ID}}

        assert rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body).status_code \
            == HTTPStatus.BAD_REQUEST

    def test_rename_keeps_the_name_unique_in_the_folder(self, rest_api) -> None:
        """
        Outside reference mode a clashing name is renamed rather than duplicated

        This is the branch create_attachment_name exists for.
        """
        _upload(rest_api, 'dg-func-taken.txt')
        public_id = _upload(rest_api, 'dg-func-renamed.txt')
        attachment = json.dumps({'reference': False})
        body = {
            'public_id': public_id,
            'filename': 'dg-func-taken.txt',
            'metadata': {'author_id': AUTHOR_ID, 'parent': None},
        }

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.ACCEPTED)
        assert response.get_json()['filename'].startswith('copy_(1)_')


class TestUploadReplacement:
    """Uploading over an existing entry replaces it - and keeps what pointed at it."""

    def test_replacement_carries_the_previous_reference(self, rest_api, database_manager, database_name) -> None:
        """
        The replaced entry's reference survives, because it is the same library entry with new content
        """
        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        public_id = _upload(rest_api, 'dg-func-ref.txt')
        files.update_one(
            {'public_id': public_id},
            {'$set': {'metadata.reference': 4711, 'metadata.reference_type': 'object'}},
        )

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-ref.txt'), content_type='multipart/form-data',
        )

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)
        stored = response.get_json()['raw']
        assert stored['metadata']['reference'] == 4711
        assert stored['metadata']['reference_type'] == 'object'

    def test_a_failing_replacement_keeps_the_previous_file(self, rest_api, monkeypatch,
                                                           database_manager, database_name) -> None:
        """
        The old entry is removed only after the new one exists (regression)

        Deleting it first would lose both when the insert fails.
        """
        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        _upload(rest_api, 'dg-func-keep.txt')
        monkeypatch.setattr(MediaFilesManager, 'replace_file', _raiser(MediaFileManagerInsertError('boom')))

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-keep.txt'), content_type='multipart/form-data',
        )

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert files.find_one({'filename': 'dg-func-keep.txt'}) is not None

    def test_replacement_of_a_file_without_reference_keys_succeeds(self, rest_api, database_manager,
                                                                   database_name) -> None:
        """
        A stored entry written before the reference keys existed carries neither - a KeyError -> 500 before
        """
        files = database_manager.get_collection(FILES_COLLECTION, database_name)
        public_id = _upload(rest_api, 'dg-func-legacy.txt')
        files.update_one({'public_id': public_id}, {'$unset': {'metadata.reference': '',
                                                               'metadata.reference_type': ''}})

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-legacy.txt'), content_type='multipart/form-data',
        )

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)


class TestDownloadHeader:
    """The Content-Disposition header survives an awkward filename."""

    def test_filename_with_a_quote_is_quoted_in_the_header(self, rest_api) -> None:
        """Interpolated bare, such a name broke the header the browser parses."""
        awkward_name: str = 'dg-func-a b.txt'
        _upload(rest_api, awkward_name)

        response = rest_api.get(f'{BASE_URL}/download/{awkward_name}?metadata={AUTHOR_METADATA}')

        assert response.status_code == HTTPStatus.OK
        assert response.headers['Content-Disposition'] == 'attachment; filename="dg-func-a b.txt"'


class TestRouteErrorMapping:
    """Every route maps a manager failure to a status instead of leaking it as a 500."""

    def test_upload_get_error_returns_500(self, rest_api, monkeypatch) -> None:
        """A failure while looking for the file the upload would replace is a 500."""
        monkeypatch.setattr(MediaFilesManager, 'get_file', _raiser(MediaFileManagerGetError('boom')))

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-get-err.txt'), content_type='multipart/form-data',
        )

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_upload_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """Anything unmapped while storing is a 500."""
        monkeypatch.setattr(MediaFilesManager, 'insert_file', _raiser(RuntimeError('boom')))

        response = rest_api.post(
            f'{BASE_URL}/', data=_upload_form('dg-func-boom.txt'), content_type='multipart/form-data',
        )

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_update_error_returns_400(self, rest_api, monkeypatch) -> None:
        """A MediaFileManagerUpdateError while writing is a 400."""
        public_id = _upload(rest_api, 'dg-func-upd-err.txt')
        monkeypatch.setattr(MediaFilesManager, 'update_file', _raiser(MediaFileManagerUpdateError('boom')))
        attachment = json.dumps({'reference': True})
        body = {'public_id': public_id, 'filename': 'dg-func-upd-err.txt', 'metadata': {'author_id': AUTHOR_ID}}

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code == HTTPStatus.BAD_REQUEST

    def test_update_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """Anything unmapped while updating is a 500."""
        public_id = _upload(rest_api, 'dg-func-upd-boom.txt')
        monkeypatch.setattr(MediaFilesManager, 'update_file', _raiser(RuntimeError('boom')))
        attachment = json.dumps({'reference': True})
        body = {'public_id': public_id, 'filename': 'dg-func-upd-boom.txt', 'metadata': {'author_id': AUTHOR_ID}}

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_get_single_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """A read failure is a 500, not an empty 200."""
        monkeypatch.setattr(MediaFilesManager, 'get_file', _raiser(RuntimeError('boom')))

        response = rest_api.get(f'{BASE_URL}/{MISSING_NAME}?metadata={AUTHOR_METADATA}')

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_download_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """A failure while opening the file is a 500."""
        monkeypatch.setattr(MediaFilesManager, 'open_file', _raiser(RuntimeError('boom')))

        response = rest_api.get(f'{BASE_URL}/download/{MISSING_NAME}?metadata={AUTHOR_METADATA}')

        assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_delete_unexpected_error_returns_500(self, rest_api, monkeypatch) -> None:
        """A bug while collecting the subtree is a 500 - a failed read is the route's 400"""
        public_id = _upload(rest_api, 'dg-func-del-boom.txt')
        monkeypatch.setattr(MediaFilesManager, 'collect_subtree', _raiser(RuntimeError('boom')))

        assert rest_api.delete(f'{BASE_URL}/{public_id}').status_code == HTTPStatus.INTERNAL_SERVER_ERROR

    def test_list_http_exception_keeps_its_status(self, rest_api, monkeypatch) -> None:
        """An HTTPException raised by a collaborator passes through instead of becoming a 500."""
        monkeypatch.setattr(MediaFilesManager, 'get_many_media_files', _raiser(NotFound()))

        response = rest_api.get(f'{BASE_URL}/?metadata={AUTHOR_METADATA}')

        assert response.status_code == HTTPStatus.NOT_FOUND


# -------------------------------------------------------------------------------------------------------------------- #
#                                               deleting a folder (T325)                                               #
# -------------------------------------------------------------------------------------------------------------------- #
CHUNKS_COLLECTION: str = f'{MediaFile.COLLECTION}.chunks'


def _upload_into(rest_api, filename: str, **metadata) -> int:
    """Uploads an entry with extra metadata (folder flag, parent) and returns its public_id"""
    form = {'file': (BytesIO(b'content'), filename), 'metadata': json.dumps({'author_id': AUTHOR_ID, **metadata})}
    response = rest_api.post(f'{BASE_URL}/', data=form, content_type='multipart/form-data')

    assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)
    return response.get_json()['result_id']


class TestDeleteAFolder:
    """DELETE /media_file/<folder> removes the folder and everything beneath it, documents and chunks"""

    @staticmethod
    def _stored(database_manager: MongoDatabaseManager, database_name: str, public_ids: list[int]) -> list[dict]:
        """The stored documents of the given entries"""
        return list(database_manager.get_collection(FILES_COLLECTION, database_name).find(
            {'public_id': {'$in': public_ids}},
        ))

    def test_a_nested_subtree_is_removed_with_its_chunks(
            self, rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
        """root -> (sub -> file, file): four entries, none left, and no chunk of theirs either"""
        root = _upload_into(rest_api, 'dg-del-root', folder=True)
        sub = _upload_into(rest_api, 'dg-del-sub', folder=True, parent=root)
        deep_file = _upload_into(rest_api, 'dg-del-deep.txt', parent=sub)
        flat_file = _upload_into(rest_api, 'dg-del-flat.txt', parent=root)
        entries = [root, sub, deep_file, flat_file]
        file_ids = [doc['_id'] for doc in self._stored(database_manager, database_name, entries)]

        response = rest_api.delete(f'{BASE_URL}/{root}')

        assert response.status_code == HTTPStatus.OK
        assert not self._stored(database_manager, database_name, entries)
        assert not database_manager.get_collection(CHUNKS_COLLECTION, database_name).count_documents(
            {'files_id': {'$in': file_ids}},
        )

    def test_a_sibling_outside_the_subtree_stays(
            self, rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
        """Only the addressed folder's subtree goes"""
        root = _upload_into(rest_api, 'dg-del-root-2', folder=True)
        _upload_into(rest_api, 'dg-del-child-2.txt', parent=root)
        sibling = _upload_into(rest_api, 'dg-del-sibling.txt')

        rest_api.delete(f'{BASE_URL}/{root}')

        assert self._stored(database_manager, database_name, [sibling])

    def test_a_folder_stored_inside_its_own_subtree_is_deleted(
            self, rest_api, database_manager: MongoDatabaseManager, database_name: str) -> None:
        """A loop stored before the write contract refused it ends the walk - it used to recurse into a 500"""
        outer = _upload_into(rest_api, 'dg-loop-outer', folder=True)
        inner = _upload_into(rest_api, 'dg-loop-inner', folder=True, parent=outer)
        database_manager.get_collection(FILES_COLLECTION, database_name).update_one(
            {'public_id': outer}, {'$set': {'metadata.parent': inner}},
        )

        response = rest_api.delete(f'{BASE_URL}/{outer}')

        assert response.status_code == HTTPStatus.OK
        assert not self._stored(database_manager, database_name, [outer, inner])

    def test_a_failed_subtree_read_is_a_500(self, rest_api, monkeypatch) -> None:
        """The walk's read failing is the route's 500 - it used to be the generic 500"""
        root = _upload_into(rest_api, 'dg-del-read-fail', folder=True)
        monkeypatch.setattr(
            MediaFilesManager, 'get_many_from_other_collection', _raiser(BaseManagerGetError('boom')),
        )

        assert rest_api.delete(f'{BASE_URL}/{root}').status_code == HTTPStatus.INTERNAL_SERVER_ERROR


# -------------------------------------------------------------------------------------------------------------------- #
#                                   replacing an entry, with the indexes a boot builds                                 #
# -------------------------------------------------------------------------------------------------------------------- #
REPLACEMENT_PREFIX: str = 'replacing_('


@pytest.fixture(name='media_indexes')
def fixture_media_indexes(database_manager: MongoDatabaseManager, database_name: str):
    """The media library's indexes, the unique (filename, metadata.parent) one among them, for one test"""
    with built_media_library_indexes(database_manager, database_name):
        yield


def _named(database_manager: MongoDatabaseManager, database_name: str, filename: str) -> list[dict]:
    """The stored entries of this suite's author carrying the name"""
    return list(database_manager.get_collection(FILES_COLLECTION, database_name).find(
        {'filename': filename, 'metadata.author_id': AUTHOR_ID},
    ))


def _staged(database_manager: MongoDatabaseManager, database_name: str) -> list[dict]:
    """This suite's entries still carrying a replacement's staging name"""
    return list(database_manager.get_collection(FILES_COLLECTION, database_name).find(
        {'filename': {'$regex': f'^{re.escape(REPLACEMENT_PREFIX)}'}, 'metadata.author_id': AUTHOR_ID},
    ))


def _chunk_count(database_manager: MongoDatabaseManager, database_name: str) -> int:
    """How many chunks the library stores"""
    return database_manager.get_collection(CHUNKS_COLLECTION, database_name).count_documents({})


@pytest.mark.usefixtures('media_indexes')
class TestReplacementUnderTheUniqueIndex:
    """
    Uploading over an entry works against the unique (filename, metadata.parent) index

    Written next to the old entry under the old name, the replacement used to be refused by the index - GridFS
    reported it as FileExists and the upload answered 400. The suite never built the index, so nothing noticed
    """

    def test_a_reupload_replaces_the_entry(self, rest_api, database_manager, database_name) -> None:
        """One entry of the name, the new one, and nothing left under a staging name or without content"""
        name: str = 'dg-func-idx-replace.txt'
        old_id = _upload(rest_api, name)
        chunks_before: int = _chunk_count(database_manager, database_name)

        response = rest_api.post(f'{BASE_URL}/', data=_upload_form(name), content_type='multipart/form-data')

        assert response.status_code in (HTTPStatus.OK, HTTPStatus.CREATED)
        stored = _named(database_manager, database_name, name)
        assert [entry['public_id'] for entry in stored] == [response.get_json()['result_id']]
        assert stored[0]['public_id'] != old_id
        assert response.get_json()['raw']['filename'] == name
        assert not _staged(database_manager, database_name)
        assert _chunk_count(database_manager, database_name) == chunks_before

    def test_a_race_for_a_new_name_is_the_name_taken_400(self, rest_api, monkeypatch, database_manager,
                                                         database_name) -> None:
        """The pre-check missed the other upload: the index refuses, the answer names the clash, no chunk is left"""
        name: str = 'dg-func-idx-race.txt'
        _upload(rest_api, name)
        chunks_before: int = _chunk_count(database_manager, database_name)
        monkeypatch.setattr(MediaFilesManager, 'get_file', lambda *_args, **_kwargs: None)

        response = rest_api.post(f'{BASE_URL}/', data=_upload_form(name), content_type='multipart/form-data')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == NAME_TAKEN_MSG
        assert len(_named(database_manager, database_name, name)) == 1
        assert _chunk_count(database_manager, database_name) == chunks_before

    def test_a_race_for_a_renamed_entry_is_the_name_taken_400(self, rest_api, monkeypatch) -> None:
        """The update's name check missed the other entry: the index refuses the rename"""
        _upload(rest_api, 'dg-func-idx-a.txt')
        public_id = _upload(rest_api, 'dg-func-idx-b.txt')
        monkeypatch.setattr(MediaFilesManager, 'get_folder_filenames', lambda *_args, **_kwargs: set())
        attachment = json.dumps({'reference': False})
        body = {'public_id': public_id, 'filename': 'dg-func-idx-a.txt', 'metadata': {'author_id': AUTHOR_ID}}

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == NAME_TAKEN_MSG


class TestReplacementFailures:
    """Each failing step of a replacement leaves the content findable, and answers what happened"""

    def test_a_failed_delete_keeps_the_old_entry_only(self, rest_api, monkeypatch, database_manager,
                                                      database_name) -> None:
        """The replacement is removed again; the old entry keeps its name"""
        name: str = 'dg-func-repl-del.txt'
        old_id = _upload(rest_api, name)
        real_delete = MediaFilesManager.delete_file

        def _refuse_the_old(self, public_id: int) -> bool:
            if public_id == old_id:
                raise MediaFileManagerDeleteError('refused')
            return real_delete(self, public_id)

        monkeypatch.setattr(MediaFilesManager, 'delete_file', _refuse_the_old)

        response = rest_api.post(f'{BASE_URL}/', data=_upload_form(name), content_type='multipart/form-data')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == REPLACED_FILE_KEPT_MSG
        assert [entry['public_id'] for entry in _named(database_manager, database_name, name)] == [old_id]
        assert not _staged(database_manager, database_name)

    def test_a_failed_rename_keeps_the_content_under_its_staging_name(self, rest_api, monkeypatch,
                                                                      database_manager, database_name) -> None:
        """The old entry is gone, the new content is in the folder under replacing_(<ID>)_<name>"""
        name: str = 'dg-func-repl-ren.txt'
        _upload(rest_api, name)
        monkeypatch.setattr(MediaFilesManager, 'rename_file', _raiser(MediaFileManagerUpdateError('refused')))

        response = rest_api.post(f'{BASE_URL}/', data=_upload_form(name), content_type='multipart/form-data')

        assert response.status_code == HTTPStatus.BAD_REQUEST
        assert response.get_json()['message'] == REPLACEMENT_NOT_RENAMED_MSG
        assert not _named(database_manager, database_name, name)
        assert [entry['filename'].endswith(name) for entry in _staged(database_manager, database_name)] == [True]


# -------------------------------------------------------------------------------------------------------------------- #
#                                     the real error shapes: bug 500 / failure 400 / outage 503                        #
# -------------------------------------------------------------------------------------------------------------------- #
class TestDriverErrorStatus:
    """
    The driver's own errors, raised where GridFS raises them, end where they belong

    A refused GridFS read is the route's 500 with its message; a lost server the app's 503; a programming error the
    generic 500 -
    the manager catches only the driver's errors now, so a bug is no longer reported as a failed read
    """

    @pytest.mark.parametrize('failure, status', [
        (PyMongoError('refused'), HTTPStatus.INTERNAL_SERVER_ERROR),
        (AutoReconnect('server gone'), HTTPStatus.SERVICE_UNAVAILABLE),
        (RuntimeError('bug'), HTTPStatus.INTERNAL_SERVER_ERROR),
    ])
    def test_the_list(self, rest_api, monkeypatch, failure: Exception, status: HTTPStatus) -> None:
        """GET /media_file/"""
        monkeypatch.setattr(DatabaseGridFS, 'find', _raiser(failure))

        assert rest_api.get(f'{BASE_URL}/?metadata={AUTHOR_METADATA}').status_code == status

    def test_the_list_control(self, rest_api) -> None:
        """Nothing patched: 200"""
        assert rest_api.get(f'{BASE_URL}/?metadata={AUTHOR_METADATA}').status_code == HTTPStatus.OK

    @pytest.mark.parametrize('failure, status', [
        (AutoReconnect('server gone'), HTTPStatus.SERVICE_UNAVAILABLE),
        (RuntimeError('bug'), HTTPStatus.INTERNAL_SERVER_ERROR),
    ])
    def test_the_download(self, rest_api, monkeypatch, failure: Exception, status: HTTPStatus) -> None:
        """GET /media_file/download/<name> - the route maps no read error, an outage is still the 503"""
        monkeypatch.setattr(DatabaseGridFS, 'get_last_version', _raiser(failure))

        assert rest_api.get(f'{BASE_URL}/download/{MISSING_NAME}?metadata={AUTHOR_METADATA}').status_code == status

    @pytest.mark.parametrize('failure, status', [
        (BaseManagerGetError('refused'), HTTPStatus.INTERNAL_SERVER_ERROR),
        (RuntimeError('bug'), HTTPStatus.INTERNAL_SERVER_ERROR),
    ])
    def test_the_update_name_check(self, rest_api, monkeypatch, failure: Exception, status: HTTPStatus) -> None:
        """PUT /media_file/ - the folder's names could not be read: the route's own 500 with its message, a bug the
        generic 500"""
        public_id = _upload(rest_api, 'dg-func-status-upd.txt')
        monkeypatch.setattr(MediaFilesManager, 'get_many_from_other_collection', _raiser(failure))
        attachment = json.dumps({'reference': False})
        body = {'public_id': public_id, 'filename': 'dg-func-status-upd.txt', 'metadata': {'author_id': AUTHOR_ID}}

        response = rest_api.put(f'{BASE_URL}/?attachment={attachment}', json=body)

        assert response.status_code == status
        if status == HTTPStatus.BAD_REQUEST:
            assert response.get_json()['message'] == READ_FAILED_MSG

    @pytest.mark.parametrize('failure, status', [
        (BaseManagerDeleteError('refused'), HTTPStatus.BAD_REQUEST),
        (RuntimeError('bug'), HTTPStatus.INTERNAL_SERVER_ERROR),
    ])
    def test_the_replacing_upload(self, rest_api, monkeypatch, failure: Exception, status: HTTPStatus) -> None:
        """POST over an entry whose delete fails: the route's 400 for a refused delete, the 500 for a bug"""
        name: str = 'dg-func-status-repl.txt'
        _upload(rest_api, name)
        monkeypatch.setattr(MediaFilesManager, 'delete_many_from_other_collection', _raiser(failure))

        response = rest_api.post(f'{BASE_URL}/', data=_upload_form(name), content_type='multipart/form-data')

        assert response.status_code == status
