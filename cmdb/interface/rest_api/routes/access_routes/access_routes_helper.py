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
What the access rule routes share: reading a document through its model or answering 404, the list read, and the
create / update / delete that turn a lost uniqueness race into the same 400 as the pre-check - each writing its access
history entry under the same write ledger as the change
"""
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from flask import abort, request
from werkzeug import Response

from cmdb.utils import request_cache
from cmdb.manager.generic_manager import GenericManager
from cmdb.manager.query_builder import BuilderParameters
from cmdb.models.cmdb_dao import CmdbDAO
from cmdb.framework.results import IterationResult
from cmdb.framework.access_engine import forget_grants
from cmdb.framework.write_ledger import WriteLedger
from cmdb.interface.rest_api.responses import (
    DeleteSingleResponse,
    GetMultiResponse,
    InsertSingleResponse,
    UpdateSingleResponse,
)
from cmdb.interface.rest_api.responses.response_parameters import CollectionParameters
from cmdb.interface.rest_api.routes.routes_helper import (
    undone_on_failure,
    abort_if_duplicate,
    build_searchable_builder_params,
    pin_public_id,
    request_wants_body,
)
from cmdb.models.access_model import HistoryAction
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import AccessRouteMessage
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import (
    ChangeContext,
    concerned_groups,
    record_change,
)
# -------------------------------------------------------------------------------------------------------------------- #

# The request attribute keeping what ``load_or_404`` read - the snapshot a later write of the same document undoes to
LOADED_DOCUMENTS_KEY: str = 'access_loaded_documents'
# What a failed write whose undo could not finish answers
HISTORY_UNDO_INCOMPLETE_MESSAGE: str = "The access change failed and could not be undone completely: {residue}"


def as_model_json(model: type[CmdbDAO], documents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Answers stored documents the way the model writes them - every key, in the model's order - as the list, create
    and update answers do

    Args:
        model (type[CmdbDAO]): The documents' model
        documents (list[dict[str, Any]]): The documents as stored

    Returns:
        list[dict[str, Any]]: The documents through the model
    """
    return [model.to_json(model.from_data(document)) for document in documents]


def load_or_404(manager: GenericManager, public_id: int, label: str) -> dict[str, Any]:
    """
    Reads a stored document through its model, answering 404 when there is none - the raw document is kept for the
    request, so an update or a delete of it (``update_response`` / ``delete_response``) takes it as its undo snapshot
    instead of reading it again

    Args:
        manager (GenericManager): The manager of the document's collection
        public_id (int): The document's public_id
        label (str): What the document is, for the message

    Raises:
        HTTPException: 404 when no document carries the id
        Exception: The manager's 'get' error when the read fails

    Returns:
        dict[str, Any]: The document as its model writes it
    """
    document: dict[str, Any] | None = manager.get_item(public_id, as_dict=True)

    if document is None:
        abort(404, AccessRouteMessage.NOT_FOUND.value.format(label=label, public_id=public_id))

    loaded: dict[Any, Any] | None = request_cache(LOADED_DOCUMENTS_KEY)

    if loaded is not None:
        loaded[(manager.collection, public_id)] = document

    return as_model_json(manager.model, [document])[0]


def list_response(manager: GenericManager, model: type[CmdbDAO], params: CollectionParameters,
                  searchable: tuple[str, ...], condition: dict[str, Any] | None = None,
                  extras: Mapping[int, Mapping[str, Any]] | None = None) -> Response:
    """
    Answers one page of a collection, through the client's filter, search, sort and paging

    Args:
        manager (GenericManager): The manager of the collection
        model (type[CmdbDAO]): Its model
        params (CollectionParameters): The request's collection parameters
        searchable (tuple[str, ...]): The columns ``?search=`` looks in
        condition (dict[str, Any] | None): A server-side condition put ahead of the client's filter, or None
        extras (Mapping[int, Mapping[str, Any]] | None): Keys answered beside a document, by its public_id - never
            stored. Defaults to None (the documents as stored)

    Raises:
        Exception: The manager's 'iterate' error when the read fails

    Returns:
        Response: The page, its total and the paging links
    """
    builder_params: BuilderParameters = build_searchable_builder_params(params, searchable)

    if condition is not None:
        builder_params.add_criteria(condition)

    result: IterationResult[CmdbDAO] = manager.iterate_items(builder_params)

    added: Mapping[int, Mapping[str, Any]] = extras or {}
    documents: list[dict[str, Any]] = [{**model.to_json(item), **added.get(item.get_public_id(), {})}
                                       for item in result.results]

    return GetMultiResponse(documents, result.total, params, request.url, request_wants_body()).make_response()


def insert_or_400(manager: GenericManager, payload: dict[str, Any], duplicate_message: str) -> int:
    """
    Inserts a judged document - a unique index refusing it is the pre-check's 400. The write core every access
    document's create shares; what goes with it (history, the grants dropped) is the caller's

    Args:
        manager (GenericManager): The manager of the collection
        payload (dict[str, Any]): The judged document, without a public_id
        duplicate_message (str): What a lost uniqueness race says

    Raises:
        HTTPException: 400 when a unique index refused the document
        Exception: The manager's 'insert' error for any other failure

    Returns:
        int: The new public_id
    """
    try:
        return manager.insert_item(payload)
    except manager.exceptions['insert'] as err:
        abort_if_duplicate(err, duplicate_message)


def update_or_400(manager: GenericManager, public_id: int, document: Any, duplicate_message: str) -> None:
    """
    Writes a judged document whole - a unique index refusing it is the pre-check's 400, a document deleted since it
    was judged a 404. The write core every access document's update shares

    Args:
        manager (GenericManager): The manager of the collection
        public_id (int): The document the URL names
        document (Any): The judged document (or its model), its public_id pinned
        duplicate_message (str): What a lost uniqueness race says

    Raises:
        HTTPException: 400 when a unique index refused the document; 404 when no document carries the id any more
        Exception: The manager's 'update' error for any other failure
    """
    try:
        found: bool = manager.update_item(public_id, document)
    except manager.exceptions['update'] as err:
        abort_if_duplicate(err, duplicate_message)

    _abort_if_gone(found, public_id)


def delete_or_404(manager: GenericManager, public_id: int) -> None:
    """
    Deletes a judged document - one deleted since it was judged is a 404. The write core every access document's
    delete shares

    Args:
        manager (GenericManager): The manager of the collection
        public_id (int): The document the URL names

    Raises:
        HTTPException: 404 when no document carried the id any more
        Exception: The manager's 'delete' error when the delete fails
    """
    _abort_if_gone(manager.delete_item(public_id), public_id)


def create_response(manager: GenericManager, model: type[CmdbDAO], payload: dict[str, Any],
                    duplicate_message: str, change: ChangeContext,
                    follow_up: Callable[[WriteLedger], dict[str, Any]] | None = None) -> Response:
    """
    Stores a new document with its history entry and answers it as stored; a unique index refusing it is the
    pre-check's 400

    Args:
        manager (GenericManager): The manager of the collection
        model (type[CmdbDAO]): Its model
        payload (dict[str, Any]): The judged document, without a public_id
        duplicate_message (str): What a lost uniqueness race says
        change (ChangeContext): The writer, the kind and the comment - recorded in the history
        follow_up (Callable[[WriteLedger], dict[str, Any]] | None): What goes with the new document - run after it,
            in the create's ledger, answering what the response adds beside it; None when nothing goes with it

    Raises:
        HTTPException: 400 when a unique index refused the document; 404 when it was deleted since it was judged
        Exception: The manager's 'insert' error for any other failure; the history's when its entry could not be
            written, or the follow-up's own (the document and every follow-up write are undone)

    Returns:
        Response: 201 with the stored document and its new id
    """
    group_ids: set[int] = concerned_groups(change, None, payload)

    with undone_on_failure(HISTORY_UNDO_INCOMPLETE_MESSAGE) as ledger:
        public_id: int = insert_or_400(manager, payload, duplicate_message)
        ledger.inserted(manager, public_id)
        stored: dict[str, Any] = model.to_json(model.from_data({**payload, CmdbDAO.PUBLIC_ID_KEY: public_id}))
        record_change(change, HistoryAction.CREATE, public_id, None, stored, group_ids, ledger)
        extra: dict[str, Any] | None = follow_up(ledger) if follow_up is not None else None

    # The request's access grants are stale now
    forget_grants()

    return InsertSingleResponse(stored, public_id, extra=extra).make_response()


def _read_or_gone(manager: GenericManager, public_id: int) -> dict[str, Any]:
    """
    The raw document a write is about to change - the snapshot its undo restores: the one ``load_or_404`` read for
    the route, taken once, else read now - answering 404 when the read finds it deleted since the route judged it (a
    taken snapshot of a document deleted since is caught by the write finding nothing)

    Args:
        manager (GenericManager): The manager of the collection
        public_id (int): The judged document

    Raises:
        HTTPException: 404 when no document carries the id any more
        Exception: The manager's 'get' error when the read fails

    Returns:
        dict[str, Any]: The document as stored
    """
    loaded: dict[Any, Any] | None = request_cache(LOADED_DOCUMENTS_KEY)
    prior: dict[str, Any] | None = loaded.pop((manager.collection, public_id), None) if loaded is not None else None

    if prior is None:
        prior = manager.get_item(public_id, as_dict=True)
        _abort_if_gone(prior is not None, public_id)

    return prior


def _abort_if_gone(found: bool, public_id: int) -> None:
    """
    Answers 404 when the judged document no longer exists - raised inside a ledger, it undoes what the block wrote

    Args:
        found (bool): Whether the read or the write found the document
        public_id (int): The judged document

    Raises:
        HTTPException: 404 when it was not found
    """
    if not found:
        abort(404, AccessRouteMessage.GONE.value.format(public_id=public_id))


def update_response(manager: GenericManager, model: type[CmdbDAO], public_id: int, payload: dict[str, Any],
                    duplicate_message: str, change: ChangeContext, before: dict[str, Any],
                    group_ids: Iterable[int] | None = None) -> Response:
    """
    Writes a judged update with its history entry and answers the document as stored; a unique index refusing it is
    the pre-check's 400

    Args:
        manager (GenericManager): The manager of the collection
        model (type[CmdbDAO]): Its model
        public_id (int): The document the URL names
        payload (dict[str, Any]): The judged document, completed from the stored one
        duplicate_message (str): What a lost uniqueness race says
        change (ChangeContext): The writer, the kind and the comment - recorded in the history
        before (dict[str, Any]): The document as stored (``load_or_404``)
        group_ids (Iterable[int] | None): The groups the change concerns when the caller already read them; None
            reads them (``concerned_groups``). Defaults to None

    Raises:
        HTTPException: 400 when a unique index refused the document
        Exception: The manager's 'update' error for any other failure; the history's when its entry could not be
            written (the update is undone)

    Returns:
        Response: 202 with the stored document
    """
    concerned: set[int] = set(group_ids) if group_ids is not None else concerned_groups(change, before, payload)
    prior: dict[str, Any] = _read_or_gone(manager, public_id)

    with undone_on_failure(HISTORY_UNDO_INCOMPLETE_MESSAGE) as ledger:
        updated: Any = model.from_data(pin_public_id(payload, public_id))

        update_or_400(manager, public_id, updated, duplicate_message)
        ledger.updated(manager, public_id, prior)
        stored: dict[str, Any] = model.to_json(updated)
        record_change(change, HistoryAction.UPDATE, public_id, before, stored, concerned, ledger)

    forget_grants()

    return UpdateSingleResponse(stored).make_response()


def delete_response(manager: GenericManager, stored: dict[str, Any], change: ChangeContext,
                    cascade: Callable[[WriteLedger], dict[str, Any]] | None = None,
                    group_ids: Iterable[int] | None = None) -> Response:
    """
    Deletes a document the caller read and judged, with its history entry, and answers it as it was stored

    Args:
        manager (GenericManager): The manager of the collection
        stored (dict[str, Any]): The document as stored (``load_or_404``)
        change (ChangeContext): The writer, the kind and the comment - recorded in the history
        cascade (Callable[[WriteLedger], dict[str, Any]] | None): What goes with the document - run first, in the
            delete's ledger, answering what the response adds beside it; None when nothing goes with it
        group_ids (Iterable[int] | None): The groups the delete concerns when the caller already read them; None
            reads them (``concerned_groups``). Defaults to None

    Raises:
        HTTPException: 404 when the document was deleted since it was judged - the cascade is undone
        Exception: The manager's 'delete' error when the delete fails; the history's when its entry could not be
            written; the cascade's own - every write of the cascade and the delete is undone then

    Returns:
        Response: 202 with the deleted document, and what the cascade answered
    """
    public_id: int = stored[CmdbDAO.PUBLIC_ID_KEY]
    concerned: set[int] = set(group_ids) if group_ids is not None else concerned_groups(change, stored, None)
    prior: dict[str, Any] = _read_or_gone(manager, public_id)

    extra: dict[str, Any] | None = None

    with undone_on_failure(HISTORY_UNDO_INCOMPLETE_MESSAGE) as ledger:
        if cascade is not None:
            extra = cascade(ledger)

        delete_or_404(manager, public_id)
        ledger.deleted(manager, public_id, prior)
        record_change(change, HistoryAction.DELETE, public_id, stored, None, concerned, ledger)

    forget_grants()

    return DeleteSingleResponse(stored, extra=extra).make_response()
