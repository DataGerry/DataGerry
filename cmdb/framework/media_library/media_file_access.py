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
Who may see a MediaFile: a file attached to objects is as readable as **any** of them

A file with a ``metadata.reference`` (one object id or a list of them) follows the access rules of the objects it is
attached to: readable when the reader may view at least one of them - judged per object, a conditional assignment
included. A file without references, or whose referenced objects no longer exist, is governed by the media rights
alone. Answers keep the referenced ids as they are (bare ids, nothing else told); a write that leaves a reference the
writer may not see out of the list keeps it (``merge_references``), and a write that attaches the file to an object the
writer may not see, or to one that does not exist, is refused.

Nothing is read for a reader every Type is held in full for. This module is not part of the package's exports: it
reads the managers, which themselves import the package
"""
from typing import Any

from flask import abort

from cmdb.manager import ObjectsManager
from cmdb.manager.media_files_manager import MediaFilesManager
from cmdb.models.access_model import ScopeOperation
from cmdb.models.object_model import CmdbObjectKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import admitted_object_ids, scope_filter
from cmdb.framework.ipam.reference_disclosure import hidden_types_of
from cmdb.framework.media_library.media_file_keys import MediaFileKey, MediaFileMetadataKey
from cmdb.framework.media_library.media_library_constants import (
    MEDIA_FILE_NOT_READABLE_MSG,
    MEDIA_FILE_REFERENCE_HIDDEN_MSG,
    MEDIA_FILE_REFERENCE_UNKNOWN_MSG,
)
from cmdb.utils import is_strict_int
from cmdb.framework.results import IterationResult
# -------------------------------------------------------------------------------------------------------------------- #


def reference_ids(metadata: dict[str, Any] | None) -> list[int]:
    """
    The object ids a file's metadata references - one id or a list, anything else none

    Args:
        metadata (dict[str, Any] | None): The file's metadata

    Returns:
        list[int]: The referenced ids, in their order, each once
    """
    raw: Any = (metadata or {}).get(MediaFileMetadataKey.REFERENCE.value)
    values: list[Any] = raw if isinstance(raw, list) else [raw]

    return list(dict.fromkeys(value for value in values if is_strict_int(value)))


def _restricted(request_user: CmdbUser | None) -> bool:
    """
    Whether anything can be hidden from the reader - a Type not held in full

    Args:
        request_user (CmdbUser | None): The reader; None is an internal caller

    Raises:
        BaseManagerGetError: When the reader's access rules could not be read

    Returns:
        bool: True when some Type is not held in full
    """
    return request_user is not None and hidden_types_of(request_user).hides_anything()


def _existing_ids(objects_manager: ObjectsManager, object_ids: list[int]) -> set[int]:
    """
    Which of the given objects exist - one projected read

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        object_ids (list[int]): The ids

    Raises:
        BaseManagerGetError: When the objects could not be read

    Returns:
        set[int]: The existing ids
    """
    if not object_ids:
        return set()

    return set(objects_manager.get_distinct(CmdbObjectKey.PUBLIC_ID.value,
                                            {CmdbObjectKey.PUBLIC_ID.value: {'$in': object_ids}}))


def list_visible_files(media_files_manager: MediaFilesManager, request_user: CmdbUser | None,
                       criteria: dict[str, Any], limit: int = 0, skip: int = 0,
                       sort: list[tuple[str, int]] | None = None) -> IterationResult[dict[str, Any]]:
    """
    A page of the files matching the criteria that the reader may see - the files attached only to objects the reader
    may not see are left out of the page and the total, in the one read of the page (no filter for a reader holding
    every Type in full)

    Args:
        media_files_manager (MediaFilesManager): db interface for MediaFiles
        request_user (CmdbUser | None): The reader; None reads every file
        criteria (dict[str, Any]): The list's own criteria
        limit (int): Maximum number of files; 0 for all. Defaults to 0
        skip (int): Number of matching files to skip. Defaults to 0
        sort (list[tuple[str, int]] | None): ``(key, direction)`` pairs; None keeps the storage order

    Raises:
        MediaFileManagerGetError: When the files could not be read
        BaseManagerGetError: When the reader's access rules could not be read

    Returns:
        IterationResult[dict[str, Any]]: The page and the number of visible matching files
    """
    if not _restricted(request_user):
        return media_files_manager.get_many_media_files(criteria, limit=limit, skip=skip, sort=sort)

    return media_files_manager.get_many_visible_media_files(criteria, scope_filter(request_user, ScopeOperation.VIEW),
                                                            limit=limit, skip=skip, sort=sort)


def file_is_hidden(objects_manager: ObjectsManager, request_user: CmdbUser | None,
                   file_document: dict[str, Any]) -> bool:
    """
    Whether one file is hidden from the reader: it references existing objects and the reader may see none of them

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser | None): The reader; None sees every file
        file_document (dict[str, Any]): The stored file document

    Raises:
        BaseManagerGetError: When the reader's access rules or the objects could not be read

    Returns:
        bool: True when hidden
    """
    references: list[int] = reference_ids(file_document.get(MediaFileKey.METADATA.value))

    if not references or not _restricted(request_user):
        return False

    existing: set[int] = _existing_ids(objects_manager, references)

    return bool(existing) and not admitted_object_ids(request_user, ScopeOperation.VIEW, existing)


def abort_if_file_hidden(objects_manager: ObjectsManager, request_user: CmdbUser | None,
                         file_document: dict[str, Any]) -> None:
    """
    Refuses a request on a file the reader may not see

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser | None): The reader
        file_document (dict[str, Any]): The stored file document

    Raises:
        HTTPException: 403 naming the file
        BaseManagerGetError: When the reader's access rules or the objects could not be read
    """
    if file_is_hidden(objects_manager, request_user, file_document):
        abort(403, MEDIA_FILE_NOT_READABLE_MSG.format(public_id=file_document.get(MediaFileKey.PUBLIC_ID.value)))


def merge_references(objects_manager: ObjectsManager, request_user: CmdbUser | None, stored: list[int],
                     sent_metadata: dict[str, Any]) -> None:
    """
    Judges the references a write sends against the stored ones, in place: every newly attached object must exist
    (400) and be visible to the writer (403); a stored reference the writer may not see and left out is kept

    The writer sends back what it saw - bare ids, hidden ones included when the answer carried them, but a client
    sending a shorter list never detaches a file from an object it cannot see

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser | None): The writer; None judges nothing
        stored (list[int]): The stored references (empty for a new file)
        sent_metadata (dict[str, Any]): The metadata about to be stored - its ``reference`` completed in place

    Raises:
        HTTPException: 400 for a reference to no object, 403 for one to an object the writer may not see
        BaseManagerGetError: When the access rules or the objects could not be read
    """
    if request_user is None:
        return

    sent: list[int] = reference_ids(sent_metadata)
    introduced: list[int] = [object_id for object_id in sent if object_id not in stored]
    existing: set[int] = _existing_ids(objects_manager, introduced)

    if unknown := [object_id for object_id in introduced if object_id not in existing]:
        abort(400, MEDIA_FILE_REFERENCE_UNKNOWN_MSG.format(ids=unknown))

    if not _restricted(request_user):
        return

    if introduced and set(introduced) - admitted_object_ids(request_user, ScopeOperation.VIEW, introduced):
        abort(403, MEDIA_FILE_REFERENCE_HIDDEN_MSG)

    left_out: list[int] = [object_id for object_id in stored if object_id not in sent]
    still_there: set[int] = _existing_ids(objects_manager, left_out)
    admitted: frozenset[int] = admitted_object_ids(request_user, ScopeOperation.VIEW, still_there)
    kept: list[int] = [object_id for object_id in left_out if object_id in still_there and object_id not in admitted]

    if kept:
        sent_metadata[MediaFileMetadataKey.REFERENCE.value] = [*sent, *kept]


def abort_if_subtree_holds_hidden(objects_manager: ObjectsManager, request_user: CmdbUser | None,
                                  levels: list[list[dict[str, Any]]]) -> None:
    """
    Refuses deleting a folder whose subtree holds a file the deleter may not see - judged for the whole subtree at
    once: one read of the referenced objects, one admission read

    Args:
        objects_manager (ObjectsManager): db interface for CmdbObjects
        request_user (CmdbUser | None): The deleter; None judges nothing
        levels (list[list[dict[str, Any]]]): The subtree, level by level (``MediaFilesManager.collect_subtree``)

    Raises:
        HTTPException: 403 naming the first hidden file
        BaseManagerGetError: When the access rules or the objects could not be read
    """
    if not _restricted(request_user):
        return

    documents: list[dict[str, Any]] = [document for level in levels for document in level]
    references: dict[Any, list[int]] = {
        document.get(MediaFileKey.PUBLIC_ID.value): reference_ids(document.get(MediaFileKey.METADATA.value))
        for document in documents
    }
    existing: set[int] = _existing_ids(objects_manager, sorted({ref for refs in references.values() for ref in refs}))
    admitted: frozenset[int] = admitted_object_ids(request_user, ScopeOperation.VIEW, existing)

    for public_id, refs in references.items():
        if existing.intersection(refs) and not admitted.intersection(refs):
            abort(403, MEDIA_FILE_NOT_READABLE_MSG.format(public_id=public_id))
