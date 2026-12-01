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
The access checks a caller asks with a Type id, a Type document or a stored object - and their refusals

Each answers on the engine's own decisions (``type_allows``, ``type_reachable``, ``can``) and adds what the callers
need around them:

- **A Type without an id is refused** (fail closed): a document read without its ``public_id`` must not pass as an
  unrestricted one - a value that is no int (a bool included) counts as no id
- **No user or no operation checks nothing**: an internal caller (an updater, a sync, a cascade) passes ``None`` -
  the ``verify_*`` functions return then
- **A refusal is an ``AccessDeniedError``** with ``ACCESS_DENIED_MESSAGE``
- **One object is judged in the state its operation reads**: create the object as given, edit and delete and view the
  stored object - an edit judges the stored object as it stays (an edit's new state is the write's own ``can()``)

A failed read is a ``BaseManagerGetError`` (the engine functions they call answer it so)
"""
from collections.abc import Iterable
from logging import Logger, getLogger
from typing import Any

from cmdb.errors.security import AccessDeniedError
from cmdb.models.access_model import ScopeOperation
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine.access_engine_constants import ACCESS_DENIED_MESSAGE
from cmdb.framework.access_engine.access_decision import can
from cmdb.framework.access_engine.access_denial import operation_list
from cmdb.framework.access_engine.access_filters import type_allows, type_reachable
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The operations whose judged object is the one given as it would be stored; every other reads the stored object
WRITTEN_STATE_OPERATIONS: tuple[ScopeOperation, ...] = (ScopeOperation.CREATE, ScopeOperation.EDIT)


def _type_id(value: Any) -> int | None:
    """
    A Type id as the checks accept it

    Args:
        value (Any): The value given as a Type's public_id

    Returns:
        int | None: The id; None for a value that is no int, a bool included
    """
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def type_id_allows(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation], type_id: Any) -> bool:
    """
    Whether the user holds the operations on every object of a Type - a Type without an id is refused

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        type_id (Any): The Type's public_id

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants could not be read

    Returns:
        bool: True when allowed
    """
    checked: int | None = _type_id(type_id)

    if checked is None:
        LOGGER.warning("[type_id_allows] A Type without a public_id was judged - refused (%s)",
                       [operation.value for operation in operation_list(operations)])
        return False

    return type_allows(user, operations, checked)


def type_document_allows(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation],
                         type_document: dict[str, Any]) -> bool:
    """
    ``type_id_allows`` for a raw CmdbType document, without building the model - one without its ``public_id`` is
    refused

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        type_document (dict[str, Any]): The CmdbType document

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants could not be read

    Returns:
        bool: True when allowed
    """
    return type_id_allows(user, operations, type_document.get(TypeSchemaKey.PUBLIC_ID.value))


def verify_type_allowed(user: CmdbUser | None, operations: ScopeOperation | Iterable[ScopeOperation] | None,
                        type_id: Any) -> None:
    """
    Refuses the operations on a Type the user may not access every object of - nothing is checked without a user or
    without operations (an internal caller)

    Args:
        user (CmdbUser | None): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation] | None): The operation, or every operation that must be
            held
        type_id (Any): The Type's public_id

    Raises:
        AccessDeniedError: When not allowed
        BaseManagerGetError: When the grants could not be read
    """
    if user and operations and not type_id_allows(user, operations, type_id):
        raise AccessDeniedError(ACCESS_DENIED_MESSAGE)


def type_id_reachable(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation], type_id: Any) -> bool:
    """
    Whether the user holds the operations on at least some objects of a Type - a conditional assignment counts; a
    Type without an id is refused

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        type_id (Any): The Type's public_id

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants could not be read

    Returns:
        bool: True when some objects of the Type may be accessed
    """
    checked: int | None = _type_id(type_id)

    return checked is not None and type_reachable(user, operations, checked)


def type_document_reachable(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation],
                            type_document: dict[str, Any]) -> bool:
    """
    ``type_id_reachable`` for a raw CmdbType document - the Type definition read of a user holding it conditionally

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        type_document (dict[str, Any]): The CmdbType document

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants could not be read

    Returns:
        bool: True when some objects of the Type may be accessed
    """
    return type_id_reachable(user, operations, type_document.get(TypeSchemaKey.PUBLIC_ID.value))


def verify_type_reachable(user: CmdbUser | None, operations: ScopeOperation | Iterable[ScopeOperation] | None,
                          type_id: Any) -> None:
    """
    Refuses the operations on a Type the user may not access any object of - the Type-level gate before ``can()``
    judges the object itself; nothing is checked without a user or without operations

    Args:
        user (CmdbUser | None): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation] | None): The operation, or every operation that must be
            held
        type_id (Any): The Type's public_id

    Raises:
        AccessDeniedError: When no object of the Type may be accessed
        BaseManagerGetError: When the grants could not be read
    """
    if user and operations and not type_id_reachable(user, operations, type_id):
        raise AccessDeniedError(ACCESS_DENIED_MESSAGE)


def object_allows(user: CmdbUser, operations: ScopeOperation | Iterable[ScopeOperation],
                  document: dict[str, Any]) -> bool:
    """
    Whether the user holds the operations on one object - its conditions judged on it, each operation on the state it
    reads: create and edit the object as given, the others the stored object

    Args:
        user (CmdbUser): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation]): The operation, or every operation that must be held
        document (dict[str, Any]): The CmdbObject document (``type_id`` and ``fields`` read)

    Raises:
        ValueError: When no operation is given
        BaseManagerGetError: When the grants or a condition's data could not be read

    Returns:
        bool: True when every operation is allowed
    """
    for operation in operation_list(operations):
        before: dict[str, Any] | None = None if operation is ScopeOperation.CREATE else document
        after: dict[str, Any] | None = document if operation in WRITTEN_STATE_OPERATIONS else None

        if not can(user, operation, before, after).allowed:
            return False

    return True


def verify_object_allowed(user: CmdbUser | None, operations: ScopeOperation | Iterable[ScopeOperation] | None,
                          document: dict[str, Any]) -> None:
    """
    Refuses the operations on one object - nothing is checked without a user or without operations (an internal
    caller)

    Args:
        user (CmdbUser | None): The user the request is made for
        operations (ScopeOperation | Iterable[ScopeOperation] | None): The operation, or every operation that must be
            held
        document (dict[str, Any]): The CmdbObject document

    Raises:
        AccessDeniedError: When not allowed
        BaseManagerGetError: When the grants or a condition's data could not be read
    """
    if user and operations and not object_allows(user, operations, document):
        raise AccessDeniedError(ACCESS_DENIED_MESSAGE)
