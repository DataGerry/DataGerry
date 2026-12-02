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
Implementation of all API routes for the MediaFiles

The media library is a tree of files and folders kept in GridFS: a folder is a MediaFile whose metadata
says ``folder: true``, and every entry names its ``metadata.parent``. The pair (filename, parent) is what
has to stay unique, which is why the upload route replaces a file of the same name in the same folder and
the update route renames a clashing one to ``copy_(n)_<name>``

Six routes: list, upload, update, read one, download the bytes, delete a subtree. They borrow the
CmdbObject rights (see ``MediaFileRight``) - the library has no right family of its own - and a missing
file is a 404 on every one of them

A file attached to objects is as readable as **any** of them (``framework.media_library.media_file_access``): the
list leaves out a file attached only to objects the caller may not see, the read, the download, the update, a
replacing upload and the delete of it (or of a folder holding it) answer 403; a write attaching a file to an object
that does not exist is a 400, to one the caller may not see a 403, and a stored reference the caller may not see that
the write leaves out is kept
"""
import json
from typing import Any
from logging import Logger, getLogger
from bson import json_util
from flask import abort, request, Response
from werkzeug.wrappers.response import Response as Resp
from gridfs.grid_file import GridOut

from cmdb.utils import CONTENT_DISPOSITION_HEADER, attachment_disposition
from cmdb.framework.results import IterationResult
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager import MediaFilesManager, ObjectsManager

from cmdb.models.user_model import CmdbUser
from cmdb.interface.request_limits_constants import RequestSizeLimit
from cmdb.interface.query_time_limit import abort_if_query_too_slow
from cmdb.interface.route_utils import (
    abort_if_too_large,
    accepts_upload,
    handle_route_errors,
    insert_request_user,
    verify_api_access,
)
from cmdb.interface.rest_api.api_level_enum import ApiLevel
from cmdb.interface.rest_api.routes.media_library_routes.media_file_constants import (
    FILE_LIST_READ_FAILED_MSG,
    MediaFileKey,
    MediaFileMetadataKey,
    MediaFileRequestKey,
    MediaFileRight,
    DOWNLOAD_MIMETYPE,
    READ_FAILED_MSG,
    REPLACED_FILE_KEPT_MSG,
    REPLACEMENT_NOT_RENAMED_MSG,
    UNPAGED_LIMIT,
)
from cmdb.interface.rest_api.routes.media_library_routes.media_file_route_utils import (
    abort_if_name_taken,
    abort_unless_usable_parent,
    build_updated_file_data,
    build_upload_metadata,
    create_attachment_name,
    generate_collection_parameters,
    generate_metadata_filter,
    get_reference_attachment_or_abort,
    get_stored_file_or_abort,
    get_upload_from_request,
    stream_grid_file,
    validate_update_body,
)
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.blueprints import APIBlueprint
from cmdb.framework.media_library.media_file_access import (
    abort_if_file_hidden,
    abort_if_subtree_holds_hidden,
    merge_references,
    reference_ids,
    visible_files_criteria,
)
from cmdb.interface.iteration_error_answer import abort_on_manager_error
from cmdb.interface.rest_api.responses import (
    InsertSingleResponse,
    GetMultiResponse,
    DefaultResponse,
)

from cmdb.errors.manager.media_files_manager import (
    MediaFileManagerGetError,
    MediaFileManagerInsertError,
    MediaFileManagerUpdateError,
    MediaFileManagerDeleteError,
)
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

media_file_blueprint = APIBlueprint('media_file_blueprint', __name__, url_prefix='/media_file')

# -------------------------------------------------------------------------------------------------------------------- #

@media_file_blueprint.route('/', methods=['GET', 'HEAD'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@media_file_blueprint.protect(auth=True, right=MediaFileRight.VIEW.value)
@media_file_blueprint.parse_collection_parameters(limit=UNPAGED_LIMIT)
@handle_route_errors("while retrieving the FilesList")
def get_file_list(params: CollectionParameters, request_user: CmdbUser) -> Resp:
    """
    HTTP `GET`/`HEAD` route to list the MediaFiles of the library

    Requires the ``base.framework.object.view`` right. The listing is narrowed one of two ways, never both:

    - ``searchTerm`` searches filenames, reference types and mime types for the term **literally** (a ``.`` or
      ``(`` is that character, not a pattern); a term of digits also finds that public_id, reference and parent.
      Folders are not searched, and ``metadata`` is not read at all
    - otherwise the optional ``metadata`` - a JSON object of declared metadata keys with plain values - narrows it
      (e.g. ``{"parent": 5, "folder": false}``); a ``reference`` matches one id or any of a list. Without
      ``metadata`` (or with ``{}``) every file is listed

    The read runs under the query time budget (``QUERY_TIME_LIMIT_MS``)

    Paging and sorting are applied in the GridFS query, so a page reads only its own files and
    ``total`` is the number of matching files. **Without a ``limit`` the list is every match**, not the
    usual first page: the attachment dialogs and the object's attachment badge ask for the whole list,
    while the file explorer pages with ``limit=100`` and scrolls for the next page

    Args:
        params (CollectionParameters): Filter, sort and paging parameters
        request_user (CmdbUser): The authenticated user issuing the request

    Raises:
        HTTPException: 403 when the user lacks the right; 400 when ``metadata`` is no JSON object, names an
            undeclared key, holds an object instead of a plain value or a reference that is no id, or when the files
            could not be retrieved; 503 when the read ran past its time budget; 500 on an unexpected error

    Returns:
        GetMultiResponse: The MediaFiles matching the parameters
    """
    try:
        media_files_manager: MediaFilesManager = ManagerProvider.get_manager(ManagerType.MEDIA_FILES, request_user)

        # The files attached only to objects the caller may not see are left out - of the page and the total
        metadata = visible_files_criteria(
            media_files_manager, request_user, generate_collection_parameters(params=params),
        )
        response_query = {'limit': params.limit, 'skip': params.skip, 'sort': [(params.sort, params.order)]}
        output: IterationResult[dict[str, Any]] = media_files_manager.get_many_media_files(
            metadata, **response_query,
        )

        api_response = GetMultiResponse(output.results, total=output.total, params=params, url=request.url)

        return api_response.make_response()
    except MediaFileManagerGetError as err:
        abort_if_query_too_slow(err)
        LOGGER.error("[get_file_list] MediaFileManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, FILE_LIST_READ_FAILED_MSG)


@media_file_blueprint.route('/', methods=['POST'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@media_file_blueprint.protect(auth=True, right=MediaFileRight.EDIT.value)
@accepts_upload(RequestSizeLimit.UPLOAD_MAX_CONTENT_LENGTH)
@handle_route_errors("while adding the file")
def add_new_file(request_user: CmdbUser) -> Resp:
    """
    HTTP `POST` route to upload a MediaFile into the library

    Requires the ``base.framework.object.edit`` right. The file arrives as the ``file`` form part and its
    metadata as the ``metadata`` one; ``author_id`` and ``mime_type`` are server-owned. The metadata holds
    only declared keys, each of its declared type (``MEDIA_FILE_METADATA_SCHEMA``), the file's name follows
    the naming rule (``filename_problem``), and a ``parent`` names an existing folder

    Uploading over an entry of the same name in the same folder REPLACES it, in three steps
    (`MediaFilesManager.replace_file`): the new content is stored under a name of its own, the old entry is
    removed, and the new one takes the name. A refused or failing upload leaves the previous file intact; a
    failure of the last step leaves the new content in the folder under its ``replacing_(<ID>)_`` name. The
    replaced entry's reference and reference_type are carried over, because what points at the library entry
    must survive its content being replaced

    Args:
        request_user (CmdbUser): The authenticated user issuing the request

    Raises:
        HTTPException: 403 when the user lacks the right; 400 when the request carries no usable file or
            metadata, its parent is no folder, another upload took the name in the meantime, or a read or
            write fails; 500 on an unexpected error

    Returns:
        InsertSingleResponse: The stored MediaFile and its public_id
    """
    try:
        media_files_manager: MediaFilesManager = ManagerProvider.get_manager(ManagerType.MEDIA_FILES,
                                                                            request_user)

        upload, existing_filter, metadata = get_upload_from_request(request)
        abort_unless_usable_parent(media_files_manager, metadata.get(MediaFileMetadataKey.PARENT.value))

        replaced_file: dict[str, Any] | None = media_files_manager.get_file(existing_filter)
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)

        if replaced_file:
            abort_if_file_hidden(objects_manager, request_user, replaced_file)

        upload_metadata = build_upload_metadata(metadata, upload, request_user.public_id, replaced_file)
        merge_references(objects_manager, request_user,
                         reference_ids((replaced_file or {}).get(MediaFileKey.METADATA.value)), upload_metadata)

        if replaced_file:
            result = media_files_manager.replace_file(
                upload, upload_metadata, replaced_file[MediaFileKey.PUBLIC_ID.value],
            )
        else:
            result = media_files_manager.insert_file(data=upload, metadata=upload_metadata)

        return InsertSingleResponse(result, result[MediaFileKey.PUBLIC_ID.value]).make_response()
    except MediaFileManagerGetError as err:
        LOGGER.error("[add_new_file] MediaFileManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, "Failed to retrieve the File which would be replaced from the database!")
    except MediaFileManagerInsertError as err:
        abort_if_too_large(err)
        abort_if_name_taken(err)
        LOGGER.error("[add_new_file] MediaFileManagerInsertError: %s", err, exc_info=True)
        abort(400, "Failed to insert the File in the database!")
    except MediaFileManagerDeleteError as err:
        LOGGER.error("[add_new_file] MediaFileManagerDeleteError: %s", err, exc_info=True)
        abort(400, REPLACED_FILE_KEPT_MSG)
    except MediaFileManagerUpdateError as err:
        abort_if_too_large(err)
        LOGGER.error("[add_new_file] MediaFileManagerUpdateError: %s", err, exc_info=True)
        abort(400, REPLACEMENT_NOT_RENAMED_MSG)


@media_file_blueprint.route('/', methods=['PUT'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@media_file_blueprint.protect(auth=True, right=MediaFileRight.EDIT.value)
@accepts_upload(RequestSizeLimit.UPLOAD_MAX_CONTENT_LENGTH)
@handle_route_errors("while updating the file")
def update_file(request_user: CmdbUser) -> Resp:
    """
    HTTP `PUT` route to update a MediaFile's name, folder or metadata

    Requires the ``base.framework.object.edit`` right. The body is the whole MediaFile document, held to
    ``MEDIA_FILE_UPDATE_SCHEMA``: an integer public_id, a usable filename and a metadata sub-document of
    declared keys and types, stored whole as an upload's is. The identity comes from the stored file, so a
    payload public_id can not rewrite it; the author is stamped as the last modifier and the mime type stays
    the stored one. Whether the entry is a folder can not change, and a new ``parent`` has to be an existing
    folder outside the moved entry's own subtree

    The ``attachment`` query parameter is required. With ``{"reference": true}`` the write only re-points
    a reference and the filename is taken as given; otherwise the name has to stay unique inside its
    folder, so a clashing one is renamed to ``copy_(n)_<name>``. The unique index over (filename,
    metadata.parent) has the last word: a name another entry took in the meantime is a 400

    Args:
        request_user (CmdbUser): The authenticated user issuing the request

    Raises:
        HTTPException: 403 when the user lacks the right; 400 when the body or the ``attachment``
            parameter is unusable, the update would change the folder flag or move the entry under a
            parent that is no folder or lies inside it, the name is taken, or a read or the update fails;
            404 when no MediaFile carries the public_id; 500 on an unexpected error

    Returns:
        DefaultResponse: The updated MediaFile
    """
    try:
        media_files_manager: MediaFilesManager = ManagerProvider.get_manager(ManagerType.MEDIA_FILES,
                                                                            request_user)

        new_file_data = json.loads(json.dumps(request.json), object_hook=json_util.object_hook)
        reference_attachment = get_reference_attachment_or_abort()
        validate_update_body(new_file_data)

        stored_file = get_stored_file_or_abort(media_files_manager, new_file_data[MediaFileKey.PUBLIC_ID.value])
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        abort_if_file_hidden(objects_manager, request_user, stored_file)
        stored_parent = (stored_file.get(MediaFileKey.METADATA.value) or {}).get(MediaFileMetadataKey.PARENT.value)
        # Read before the merge below: it writes the new metadata into the stored document
        stored_references: list[int] = reference_ids(stored_file.get(MediaFileKey.METADATA.value))
        data = build_updated_file_data(stored_file, new_file_data, request_user.get_public_id())
        merge_references(objects_manager, request_user, stored_references, data[MediaFileKey.METADATA.value])

        # Only a move is judged: an entry that stays where it is keeps whatever parent it was stored with
        new_parent = data[MediaFileKey.METADATA.value][MediaFileMetadataKey.PARENT.value]
        if new_parent != stored_parent:
            abort_unless_usable_parent(media_files_manager, new_parent, data[MediaFileKey.PUBLIC_ID.value])

        # A file keeps its own name only where nothing else in the folder claims it - unless this write
        # merely re-points a reference, which leaves the name alone
        if not reference_attachment.get(MediaFileRequestKey.REFERENCE.value):
            data[MediaFileKey.FILENAME.value] = create_attachment_name(data, media_files_manager)

        media_files_manager.update_file(data)

        return DefaultResponse(data).make_response()
    except MediaFileManagerGetError as err:
        LOGGER.error("[update_file] MediaFileManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(err, READ_FAILED_MSG)
    except MediaFileManagerUpdateError as err:
        abort_if_too_large(err)
        abort_if_name_taken(err)
        LOGGER.error("[update_file] MediaFileManagerUpdateError: %s", err, exc_info=True)
        abort(400, "Failed to update the File in the database!")


@media_file_blueprint.route('/<string:filename>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@media_file_blueprint.protect(auth=True, right=MediaFileRight.VIEW.value)
@handle_route_errors("while retrieving the file: {filename}")
def get_file(filename: str, request_user: CmdbUser) -> Resp:
    """
    HTTP `GET` route to retrieve a single MediaFile by name

    Requires the ``base.framework.object.view`` right. The optional ``metadata`` query parameter narrows
    the lookup to one folder, which is what makes the name unambiguous - the same name may exist in
    several folders.

    Registered **once**, without a trailing slash, like every other item path on this blueprint. A
    trailing-slash twin would be two rules for one handler, so a change to one of them would
    silently not be a change to the other.

    Args:
        filename (str): Name of the MediaFile, unique within its folder
        request_user (CmdbUser): The authenticated user issuing the request

    Raises:
        HTTPException: 403 when the user lacks the right; 404 when no MediaFile of that name exists in
            the addressed folder; 500 on an unexpected error

    Returns:
        DefaultResponse: The requested MediaFile
    """
    media_files_manager: MediaFilesManager = ManagerProvider.get_manager(ManagerType.MEDIA_FILES,
                                                                        request_user)

    filter_metadata = generate_metadata_filter(MediaFileRequestKey.METADATA.value, request)
    filter_metadata.update({MediaFileKey.FILENAME.value: filename})

    result = media_files_manager.get_file(metadata=filter_metadata)

    if not result:
        abort(404, f"The File with the name: {filename} was not found!")

    abort_if_file_hidden(ManagerProvider.get_manager(ManagerType.OBJECTS, request_user), request_user, result)

    return DefaultResponse(result).make_response()


@media_file_blueprint.route('/download/<path:filename>', methods=['GET'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@media_file_blueprint.protect(auth=True, right=MediaFileRight.VIEW.value)
@handle_route_errors("while downloading the file: {filename}")
def download_file(filename: str, request_user: CmdbUser) -> Resp:
    """
    HTTP `GET` route to download a MediaFile's content

    Requires the ``base.framework.object.view`` right. The optional ``metadata`` query parameter narrows
    the lookup to one folder, as it does for the metadata read

    The ``Content-Disposition`` header comes from ``attachment_disposition``: an ASCII fallback, quoted so a
    quote or a semicolon cannot break the header, plus the exact name as ``filename*`` when it is not ASCII. A
    header must be latin-1: a name in Cyrillic, Greek or CJK written into it bare would make the server drop the
    connection without an answer. **The content is streamed** chunk by chunk (`stream_grid_file`), so a download
    costs one GridFS chunk of memory whatever the file's size, and ``Content-Length`` is the stored length

    Args:
        filename (str): Name of the MediaFile to download
        request_user (CmdbUser): The authenticated user issuing the request

    Raises:
        HTTPException: 403 when the user lacks the right; 404 when no MediaFile of that name exists in
            the addressed folder; 500 on an unexpected error

    Returns:
        Response: The file content as an attachment
    """
    media_files_manager: MediaFilesManager = ManagerProvider.get_manager(ManagerType.MEDIA_FILES,
                                                                        request_user)

    filter_metadata = generate_metadata_filter(MediaFileRequestKey.METADATA.value, request)
    filter_metadata.update({MediaFileKey.FILENAME.value: filename})
    grid_out: GridOut | None = media_files_manager.open_file(metadata=filter_metadata)

    if grid_out is None:
        # Without this the empty body would go out as a 200 and the caller would save a 0-byte file
        abort(404, f"The File with the name: {filename} was not found!")

    # GridOut exposes its file document only through ._file
    # pylint: disable-next=protected-access
    abort_if_file_hidden(ManagerProvider.get_manager(ManagerType.OBJECTS, request_user), request_user, grid_out._file)

    return Response(
        stream_grid_file(grid_out),
        mimetype=DOWNLOAD_MIMETYPE,
        headers={
            CONTENT_DISPOSITION_HEADER: attachment_disposition(filename),
            "Content-Length": str(grid_out.length),
        },
    )

# --------------------------------------------------- CRUD - DELETE -------------------------------------------------- #

@media_file_blueprint.route('/<int:public_id>', methods=['DELETE'])
@insert_request_user
@verify_api_access(required_api_level=ApiLevel.LOCKED)
@media_file_blueprint.protect(auth=True, right=MediaFileRight.EDIT.value)
@handle_route_errors("while deleting the file with ID: {public_id}")
def delete_file(public_id: int, request_user: CmdbUser) -> Resp:
    """
    HTTP `DELETE` route to delete a MediaFile or a whole folder

    Requires the ``base.framework.object.edit`` right. Deleting a folder deletes what it holds: the subtree is read
    one level per query (``MediaFilesManager.collect_subtree``) and removed level by level, deepest first, in
    batches (``delete_subtree``). A failure part-way leaves the levels above it stored and connected - the
    request can be repeated - and a folder stored inside its own subtree ends the walk instead of looping

    Args:
        public_id (int): public_id of the MediaFile to delete
        request_user (CmdbUser): The authenticated user issuing the request

    Raises:
        HTTPException: 403 when the user lacks the right; 404 when no MediaFile carries the public_id;
            500 when the subtree cannot be read, 400 when it cannot be deleted; 500 on an unexpected error

    Returns:
        DefaultResponse: The MediaFile which was deleted
    """
    try:
        media_files_manager: MediaFilesManager = ManagerProvider.get_manager(ManagerType.MEDIA_FILES,
                                                                            request_user)

        file_to_delete = get_stored_file_or_abort(media_files_manager, public_id)
        subtree: list[list[dict[str, Any]]] = media_files_manager.collect_subtree(file_to_delete)

        # The file itself, or anything in the folder, attached only to objects the caller may not see: nothing goes.
        # The walk's root entry carries no metadata - the stored document stands in for it
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        abort_if_subtree_holds_hidden(objects_manager, request_user, [[file_to_delete], *subtree[1:]])
        media_files_manager.delete_subtree(subtree)

        return DefaultResponse(file_to_delete).make_response()
    except MediaFileManagerGetError as err:
        LOGGER.error("[delete_file] MediaFileManagerGetError: %s", err, exc_info=True)
        abort_on_manager_error(
            err, f"Failed to read the File with ID: {public_id} and what it holds from the database!",
        )
    except MediaFileManagerDeleteError as err:
        LOGGER.error("[delete_file] MediaFileManagerDeleteError: %s", err, exc_info=True)
        abort(400, f"Failed to delete the File with ID: {public_id} in the database!")
