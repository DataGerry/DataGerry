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
Evaluates a user's conditional assignments - once per request

For the user's conditional grant entries: the Types their roles name that carry a compared field are read (fields and
sections only; no Type at all when the conditions compare no field), each entry's comparison fields resolved across
its role's Types (``resolve_scope_fields``),
its user tokens resolved for the user (``ScopeResolver``) and its scope compiled to one MongoDB filter. An entry whose
fields no longer resolve grants nothing (fail closed - the stale-scope guards keep that from happening). The result
answers the list filter's clauses (``filter_for``) and, through the in-memory matcher, which entries grant an
operation on one object state (``matching``). A location, network or related-object condition reads the object's
scope block: a list query the stored one, ``matching`` the block computed for the state it judges (only the lists the
conditions use) - a create's or an edit's new placement counts, not the stored one
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from cmdb.utils import is_strict_int, request_cache
from cmdb.manager import ObjectsManager, TypesManager
from cmdb.manager.object_scope_blocks import ObjectScopeBlocks
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import AccessAssignmentKey, ScopeOperation
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey, CmdbObjectScopeKey
from cmdb.models.type_model import TypeSchemaKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine.access_grants import AccessGrants, GrantEntry
from cmdb.framework.access_engine.access_grants_reads import GRANTS_CACHE_KEY, grants_cache_key, load_grants
from cmdb.framework.access_engine.engine_read_errors import as_manager_read_error
from cmdb.framework.scope_compiler import (
    ScopeBlockKind,
    ScopeContext,
    ScopeField,
    ScopeResolver,
    block_kind,
    compile_scope,
    document_matches,
    field_views_of_document,
    is_object_key,
    resolve_scope_fields,
    scope_field_names,
    scope_references,
)

from cmdb.errors.manager import BaseManagerGetError, BaseManagerIterationError
from cmdb.errors.scope_compiler import ScopeResolutionError
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'ConditionalGrant',
    'ScopeEvaluation',
    'build_scope_evaluation',
    'load_scope_evaluation',
    'scope_block_keys',
    'scope_blocks_for',
    'type_field_views',
    'warm_scope_blocks',
]

# The block list each block condition reads
_BLOCK_LISTS: dict[ScopeBlockKind, CmdbObjectScopeKey] = {
    ScopeBlockKind.WITHIN: CmdbObjectScopeKey.LOCATIONS,
    ScopeBlockKind.IN_NETWORK: CmdbObjectScopeKey.NETWORKS,
    ScopeBlockKind.RELATED_TO: CmdbObjectScopeKey.RELATED,
}
# The second part of the key a user's evaluation is kept under: tokens make it the user's own, not the groups'
EVALUATION_KEY: str = 'scope-evaluation'
# A Type's field names - the Types carrying a compared field are read
_FIELD_NAME_PATH: str = f'{TypeSchemaKey.FIELDS.value}.{FieldKey.NAME.value}'
_TYPE_FIELDS_PROJECTION: dict[str, int] = {'_id': 0, TypeSchemaKey.PUBLIC_ID.value: 1, TypeSchemaKey.FIELDS.value: 1,
                                           TypeSchemaKey.RENDER_META.value: 1}


@dataclass(frozen=True)
class ConditionalGrant:
    """
    One conditional assignment of the user, compiled

    Attributes:
        entry (GrantEntry): The grant entry
        criteria (dict[str, Any]): Its scope as a MongoDB filter, resolved for the user
        reads_block (bool): Whether its scope reads a judged state's scope block (``within`` / ``in_network`` /
            ``related_to``)
    """
    entry: GrantEntry
    criteria: dict[str, Any]
    reads_block: bool = False


@dataclass(frozen=True)
class ScopeEvaluation:
    """
    A user's conditional assignments, compiled for one request

    Attributes:
        grants (tuple[ConditionalGrant, ...]): The evaluable conditional assignments, ascending by assignment id
        blocks (ObjectScopeBlocks | None): Computes a judged state's scope block - None when no condition reads one
        context (ScopeContext): The user tokens the conditions were compiled with
    """
    grants: tuple[ConditionalGrant, ...] = ()
    blocks: ObjectScopeBlocks | None = None
    context: ScopeContext = field(default_factory=ScopeContext)

    def granting(self, operation: ScopeOperation, type_id: int | None = None) -> tuple[ConditionalGrant, ...]:
        """
        The conditional assignments granting an operation - on one Type, or on any

        Args:
            operation (ScopeOperation): The operation
            type_id (int | None): The Type, or None

        Returns:
            tuple[ConditionalGrant, ...]: Those assignments
        """
        return tuple(grant for grant in self.grants if operation in grant.entry.operations
                     and (type_id is None or grant.entry.types.contains(type_id)))


    def matching(self, operation: ScopeOperation, state: Mapping[str, Any]) -> tuple[ConditionalGrant, ...]:
        """
        The conditional assignments granting an operation on one object state - its Type covered, its condition met

        Args:
            operation (ScopeOperation): The operation
            state (Mapping[str, Any]): An object state (stored or as it would be stored)

        Raises:
            ScopeResolutionError: When the state's scope block could not be computed

        Returns:
            tuple[ConditionalGrant, ...]: The matching assignments
        """
        granting: tuple[ConditionalGrant, ...] = self.granting_on_state(operation, state)

        if not granting:
            return ()

        return self.matching_prepared(operation, self.with_block(state, granting))


    def granting_on_state(self, operation: ScopeOperation, state: Mapping[str, Any]) -> tuple[ConditionalGrant, ...]:
        """
        The conditional assignments granting an operation on the state's Type - none for a state without a valid one

        Args:
            operation (ScopeOperation): The operation
            state (Mapping[str, Any]): An object state

        Returns:
            tuple[ConditionalGrant, ...]: Those assignments
        """
        type_id: Any = state.get(CmdbObjectKey.TYPE_ID.value)

        return self.granting(operation, type_id) if is_strict_int(type_id) else ()


    def matching_prepared(self, operation: ScopeOperation, document: Mapping[str, Any]) -> tuple[ConditionalGrant, ...]:
        """
        ``matching`` on a state already carrying its computed block (``with_block``) - several operations judged on one
        object compute the block once

        Args:
            operation (ScopeOperation): The operation
            document (Mapping[str, Any]): The state as ``with_block`` answered it

        Returns:
            tuple[ConditionalGrant, ...]: The matching assignments
        """
        return tuple(grant for grant in self.granting_on_state(operation, document)
                     if document_matches(document, grant.criteria))


    def with_block(self, state: Mapping[str, Any], granting: Iterable[ConditionalGrant] | None = None
                   ) -> dict[str, Any]:
        """
        A state with the scope block computed for it - a block it carries is never trusted; computed only when one of
        the assignments it is judged by reads it

        Args:
            state (Mapping[str, Any]): An object state
            granting (Iterable[ConditionalGrant] | None): The assignments the state is judged by; None - any of the
                user's (the block is computed whenever a condition of the user reads one)

        Raises:
            ScopeResolutionError: When the location tree or a subnet could not be read

        Returns:
            dict[str, Any]: The state, with its block when a condition reads one
        """
        document: dict[str, Any] = dict(state)
        document.pop(CmdbObjectScopeKey.BLOCK.value, None)

        judging: Iterable[ConditionalGrant] = self.grants if granting is None else granting

        if self.blocks is None or not any(grant.reads_block for grant in judging):
            return document

        try:
            document[CmdbObjectScopeKey.BLOCK.value] = self.blocks.block_of(document)
        except BaseManagerIterationError as err:
            raise ScopeResolutionError(err) from err

        return document


def reads_scope_block(entries: tuple[GrantEntry, ...]) -> bool:
    """
    Whether a location, a network or a related-object condition occurs among the entries' scopes

    Args:
        entries (tuple[GrantEntry, ...]): The conditional entries

    Returns:
        bool: True when a judged state needs its scope block
    """
    return bool(scope_block_keys(entries))


def scope_block_keys(entries: Iterable[GrantEntry]) -> frozenset[CmdbObjectScopeKey]:
    """
    The block lists the entries' conditions read - a location's chain, the networks, the related objects

    Args:
        entries (Iterable[GrantEntry]): The conditional entries

    Returns:
        frozenset[CmdbObjectScopeKey]: The lists; empty when no condition reads the block
    """
    return frozenset(_BLOCK_LISTS[kind] for entry in entries for block in entry.scope or ()
                     if (kind := block_kind(block)) in _BLOCK_LISTS)


def scope_blocks_for(objects_manager: ObjectsManager, entries: Iterable[GrantEntry]) -> ObjectScopeBlocks | None:
    """
    The block reader judging the entries' conditions - reading only the lists they use

    Args:
        objects_manager (ObjectsManager): The objects of the request's database
        entries (Iterable[GrantEntry]): The conditional entries

    Returns:
        ObjectScopeBlocks | None: The reader; None when no condition reads the block
    """
    keys: frozenset[CmdbObjectScopeKey] = scope_block_keys(entries)

    return ObjectScopeBlocks(objects_manager, keys) if keys else None


def type_field_views(type_documents: Iterable[Mapping[str, Any]]) -> dict[int, dict[str, ScopeField]]:
    """
    Each Type's fields as a condition sees them - pure

    Args:
        type_documents (Iterable[Mapping[str, Any]]): Type documents (``public_id``, ``fields``, ``render_meta``)

    Returns:
        dict[int, dict[str, ScopeField]]: By Type id
    """
    return {document[TypeSchemaKey.PUBLIC_ID.value]: field_views_of_document(document) for document in type_documents}


def build_scope_evaluation(entries: tuple[GrantEntry, ...], type_documents: list[dict[str, Any]],
                           context: ScopeContext, now: datetime, blocks: ObjectScopeBlocks | None = None,
                           views: dict[int, dict[str, ScopeField]] | None = None) -> ScopeEvaluation:
    """
    Compiles conditional grant entries - pure

    Args:
        entries (tuple[GrantEntry, ...]): The conditional entries
        type_documents (list[dict[str, Any]]): The Types their roles name that carry a compared field
            (``_compared_field_carriers``)
        context (ScopeContext): The user's resolved references
        now (datetime): The evaluation instant
        blocks (ObjectScopeBlocks | None): Computes a judged state's scope block. Defaults to None (none computed)
        views (dict[int, dict[str, ScopeField]] | None): ``type_field_views`` of the Types, when the caller holds
            them already. Defaults to None (built from ``type_documents``)

    Returns:
        ScopeEvaluation: The evaluable entries - one whose fields no longer resolve is left out (grants nothing)
    """
    if views is None:
        views = type_field_views(type_documents)

    grants: list[ConditionalGrant] = []

    for entry in entries:
        role_types: dict[int, dict[str, ScopeField]] = {type_id: type_views for type_id, type_views in views.items()
                                                        if entry.types.contains(type_id)}
        conditions: list[dict[str, Any]] = list(entry.scope or ())
        fields, problems = resolve_scope_fields(_compared_names(entry), role_types)

        if not problems:
            grants.append(ConditionalGrant(entry, compile_scope(conditions, fields, now, context),
                                           reads_scope_block((entry,))))

    return ScopeEvaluation(tuple(grants), blocks, context)


def load_scope_evaluation(user: CmdbUser, grants: AccessGrants) -> ScopeEvaluation:
    """
    The user's conditional assignments compiled, once per request and set of assignments - nothing read when there is
    none

    Args:
        user (CmdbUser): The user the request is made for
        grants (AccessGrants): The user's grants

    Raises:
        ScopeResolutionError: When the Types or the user tokens could not be read

    Returns:
        ScopeEvaluation: The evaluation
    """
    entries: tuple[GrantEntry, ...] = tuple(entry for entry in grants.entries if entry.conditional)

    if not entries:
        return ScopeEvaluation()

    cache: dict[Any, Any] | None = request_cache(GRANTS_CACHE_KEY)
    # Keyed by the assignments compiled too: grants other than the user's own never meet a cached evaluation
    key: tuple[Any, ...] = (*grants_cache_key(user), EVALUATION_KEY, user.public_id,
                            tuple(entry.assignment_id for entry in entries))

    if cache is not None and key in cache:
        return cache[key]

    type_documents: list[dict[str, Any]] = _compared_field_carriers(user, entries)

    objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, user)
    context: ScopeContext = ScopeResolver(objects_manager).resolve(
        user, scope_references(list(entry.scope or ()) for entry in entries))
    evaluation: ScopeEvaluation = build_scope_evaluation(
        entries, type_documents, context, datetime.now(timezone.utc), scope_blocks_for(objects_manager, entries))

    if cache is not None:
        cache[key] = evaluation

    return evaluation


def _compared_names(entry: GrantEntry) -> list[str]:
    """
    The field names one conditional entry's scope compares

    Args:
        entry (GrantEntry): The entry

    Returns:
        list[str]: The names, each once, in order
    """
    return scope_field_names({AccessAssignmentKey.SCOPE.value: list(entry.scope or ())})


def _compared_field_carriers(user: CmdbUser, entries: tuple[GrantEntry, ...]) -> list[dict[str, Any]]:
    """
    The Types the conditions' fields are resolved against: those of the roles carrying a compared field - a Type
    without one adds nothing to the resolution, and conditions comparing no field (only blocks, or only the object's
    own keys) read no Type at all

    Args:
        user (CmdbUser): The user the request is made for
        entries (tuple[GrantEntry, ...]): The conditional entries

    Raises:
        ScopeResolutionError: When the Types could not be read

    Returns:
        list[dict[str, Any]]: The Types' public_id, fields and render meta
    """
    names: list[str] = sorted({name for entry in entries for name in _compared_names(entry) if not is_object_key(name)})

    if not names:
        return []

    criteria: dict[str, Any] = {_FIELD_NAME_PATH: {'$in': names}}

    if not any(entry.types.every_type for entry in entries):
        criteria[TypeSchemaKey.PUBLIC_ID.value] = {'$in': sorted({type_id for entry in entries
                                                                  for type_id in entry.types.ids})}

    types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, user)

    try:
        return types_manager.find(criteria=criteria, projection=_TYPE_FIELDS_PROJECTION)
    except BaseManagerGetError as err:
        raise ScopeResolutionError(err) from err


@as_manager_read_error
def warm_scope_blocks(user: CmdbUser, documents: list[Mapping[str, Any]]) -> None:
    """
    Computes the scope blocks of a page of objects at once, ahead of judging each of them - the request's evaluation
    keeps what it read (location chains, placements, supernets, relations), so each object's ``can()`` reads nothing
    more. Nothing is read when no conditional assignment of the user reads a scope block

    Args:
        user (CmdbUser): The user the request is made for
        documents (list[Mapping[str, Any]]): The objects about to be judged

    Raises:
        BaseManagerGetError: When the grants, a condition's references or a block's sources could not be read
    """
    grants: AccessGrants = load_grants(user)

    if not documents or not any(grants.conditional_entries(operation) for operation in ScopeOperation):
        return

    evaluation: ScopeEvaluation = load_scope_evaluation(user, grants)

    reading: list[ConditionalGrant] = [grant for grant in evaluation.grants if grant.reads_block]
    # Only the objects a block-reading condition judges - an object of another Type is never given a block
    judged: list[Mapping[str, Any]] = [document for document in documents
                                       if any(grant.entry.types.contains(document.get(CmdbObjectKey.TYPE_ID.value))
                                              for grant in reading)]

    if evaluation.blocks is None or not judged:
        return

    try:
        evaluation.blocks.blocks_of(judged)
    except BaseManagerIterationError as err:
        raise ScopeResolutionError(err) from err
