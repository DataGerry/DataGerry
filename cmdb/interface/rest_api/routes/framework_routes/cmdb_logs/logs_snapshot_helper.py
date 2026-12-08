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
The stored snapshot of an object change log, masked for the one who reads it

A change log stores the object as rendered internally (``ObjectLogKey.RENDER_STATE``): every reference and every person
selection, whoever the reader is. Who may read an entry is judged on the logged object's Type; what the snapshot shows
of OTHER objects is judged here, on every read, so the reader sees what a live render would show them:

  - a reference to an object the reader may not view is the empty reference (the id stays the field's value)
  - a reference section whose object the reader may not view holds no values; one of a Type the reader may not view
    at all is left out
  - the person surfaces get the reader's person pass (``selector_surfaces``): selections the reader may not view are
    withheld, the others labelled. A snapshot stored raw (``LogSnapshotKey.PERSONS_RAW``) has every person id at hand;
    an older one was labelled when it was written - its own person summaries are rebuilt from its selectors, and the
    person values of its reference payloads (text, no ids left) are withheld, with a line they may be part of

The stored payloads stay as they were at log time; only who may see them is judged now. An object gone since is
judged by its Type: hidden unless the reader holds the Type in full. An older snapshot is answered as stored to a
reader nothing is hidden from. One judgement of the references and one person read serve a whole page
"""
import json
from logging import Logger, getLogger
from typing import Any, Iterator

from cmdb.database.json_codec import default
from cmdb.manager import ObjectsManager, TypesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.user_model import CmdbUser
from cmdb.models.type_model import TypeReference
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.type_reference_key_enum import TypeReferenceKey
from cmdb.models.log_model.object_log_constants import LogSnapshotKey, ObjectLogKey
from cmdb.framework.ipam.reference_disclosure import HiddenObjects
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.framework.rendering.render_constants import (
    RenderedFieldKey,
    RenderedReferenceSectionKey,
    RenderTypeInfoKey,
)
from cmdb.framework.person_selector.selector_render import resolve_person_selections
from cmdb.framework.person_selector.selector_surfaces import PersonSurfaces, collect_surfaces
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

__all__: list[str] = [
    'mask_log_snapshots',
    'mask_snapshot_references',
    'read_snapshot',
    'snapshot_references',
    'unlabel_older_snapshot',
]

SNAPSHOT_ENCODING: str = 'UTF-8'


def read_snapshot(render_state: Any) -> dict[str, Any] | None:
    """
    The stored snapshot as a dict

    Args:
        render_state (Any): The stored ``render_state`` - JSON as bytes or text

    Returns:
        dict[str, Any] | None: The snapshot; None when it is no JSON object
    """
    try:
        snapshot: Any = json.loads(render_state)
    except (TypeError, ValueError):
        return None

    return snapshot if isinstance(snapshot, dict) else None


def _walk_fields(fields: list[Any] | None) -> Iterator[dict[str, Any]]:
    """Every rendered field, the ones pulled into a reference section included, nested ones too"""
    for rendered_field in fields or []:
        if not isinstance(rendered_field, dict):
            continue

        yield rendered_field

        section: Any = rendered_field.get(RenderedFieldKey.REFERENCES.value)

        if isinstance(section, dict):
            yield from _walk_fields(section.get(RenderedReferenceSectionKey.FIELDS.value))


def snapshot_references(fields: list[Any] | None) -> dict[Any, Any]:
    """
    The objects a snapshot's fields show: every reference payload's and every reference section's

    A reference without a Type id (a location placeholder, which shows nothing but the id the field holds) is not
    listed

    Args:
        fields (list[Any] | None): The snapshot's rendered fields

    Returns:
        dict[Any, Any]: The Type id of each shown object, by its public_id
    """
    shown: dict[Any, Any] = {}

    for rendered_field in _walk_fields(fields):
        reference: Any = rendered_field.get(RenderedFieldKey.REFERENCE.value)

        if isinstance(reference, dict) and reference.get(TypeReferenceKey.OBJECT_ID.value) \
           and isinstance(reference.get(TypeReferenceKey.TYPE_ID.value), int):
            shown[reference[TypeReferenceKey.OBJECT_ID.value]] = reference[TypeReferenceKey.TYPE_ID.value]

        section: Any = rendered_field.get(RenderedFieldKey.REFERENCES.value)

        if isinstance(section, dict) and rendered_field.get(FieldKey.VALUE.value):
            shown[rendered_field[FieldKey.VALUE.value]] = section.get(RenderedReferenceSectionKey.TYPE_ID.value)

    return shown


def _empty_section(section: dict[str, Any]) -> None:
    """A reference section's pulled-in fields without values, as a section referencing nothing renders them"""
    for pulled in section.get(RenderedReferenceSectionKey.FIELDS.value) or []:
        if not isinstance(pulled, dict):
            continue

        pulled[FieldKey.VALUE.value] = None
        pulled.pop(RenderedFieldKey.REFERENCE.value, None)
        pulled.pop(RenderedFieldKey.REFERENCES.value, None)

        if RenderedFieldKey.PERSONS.value in pulled:
            pulled[RenderedFieldKey.PERSONS.value] = []


def mask_snapshot_references(fields: list[Any] | None, hidden_ids: frozenset[Any],
                             hidden: HiddenObjects) -> list[Any]:
    """
    A snapshot's fields with what the reader may not view of other objects taken out

    Args:
        fields (list[Any] | None): The snapshot's rendered fields (changed in place)
        hidden_ids (frozenset[Any]): The shown objects the reader may not view
        hidden (HiddenObjects): The reader's view, asked for the reference sections' Types

    Raises:
        BaseManagerGetError: When the reader's grants could not be read

    Returns:
        list[Any]: The fields - without a reference section of a Type the reader may not view
    """
    kept: list[Any] = []

    for rendered_field in fields or []:
        if not isinstance(rendered_field, dict):
            kept.append(rendered_field)
            continue

        reference: Any = rendered_field.get(RenderedFieldKey.REFERENCE.value)

        if isinstance(reference, dict) and reference.get(TypeReferenceKey.OBJECT_ID.value) in hidden_ids:
            rendered_field[RenderedFieldKey.REFERENCE.value] = TypeReference.to_json(TypeReference.empty())

        section: Any = rendered_field.get(RenderedFieldKey.REFERENCES.value)

        if isinstance(section, dict):
            if hidden.hides_type(section.get(RenderedReferenceSectionKey.TYPE_ID.value)):
                continue

            if rendered_field.get(FieldKey.VALUE.value) in hidden_ids:
                _empty_section(section)
            else:
                section[RenderedReferenceSectionKey.FIELDS.value] = mask_snapshot_references(
                    section.get(RenderedReferenceSectionKey.FIELDS.value), hidden_ids, hidden)

        kept.append(rendered_field)

    return kept


def _is_person_entry(entry: Any) -> bool:
    """Whether a rendered field or summary entry is of the person kind"""
    return isinstance(entry, dict) and entry.get(FieldKey.TYPE.value) == FieldType.PERSON.value


def unlabel_older_snapshot(result: RenderResult) -> None:
    """
    Turns the person surfaces of a snapshot labelled when it was written back into what the person pass reads

    Its own person summaries take the ids of its own selectors again. A reference payload's person values are text
    without their ids - they cannot be judged, so they are withheld, and a line they may be part of with them

    Args:
        result (RenderResult): The snapshot (changed in place)
    """
    own_values: dict[Any, Any] = {rendered_field.get(FieldKey.NAME.value): rendered_field.get(FieldKey.VALUE.value)
                                  for rendered_field in result.fields or [] if _is_person_entry(rendered_field)}

    for entry in result.summaries or []:
        if _is_person_entry(entry):
            entry[FieldKey.VALUE.value] = own_values.get(entry.get(FieldKey.NAME.value))

    for rendered_field in _walk_fields(result.fields):
        reference: Any = rendered_field.get(RenderedFieldKey.REFERENCE.value)
        summaries: list[Any] = reference.get(TypeReferenceKey.SUMMARIES.value) or [] \
            if isinstance(reference, dict) else []
        person_summaries: list[dict[str, Any]] = [entry for entry in summaries if _is_person_entry(entry)]

        for entry in person_summaries:
            entry[FieldKey.VALUE.value] = None

        if person_summaries:
            reference[TypeReferenceKey.LINE.value] = ''


def _mask_page_references(results: list[RenderResult], hidden: HiddenObjects) -> None:
    """The page's references judged at once, then masked in every snapshot"""
    shown: dict[Any, Any] = {}

    for result in results:
        shown.update(snapshot_references(result.fields))

    hidden_ids: frozenset[Any] = hidden.hidden_ids(shown) if shown else frozenset()

    for result in results:
        result.fields = mask_snapshot_references(result.fields, hidden_ids, hidden)


def _apply_person_pass(results: list[RenderResult], request_user: CmdbUser, hidden: HiddenObjects) -> None:
    """The reader's person pass over the page's snapshots - one read of the selected objects for all"""
    surfaces: list[PersonSurfaces] = [
        collect_surfaces(result, result.fields, (result.type_information or {}).get(RenderTypeInfoKey.TYPE_LABEL.value))
        for result in results
    ]
    selected: set[int] = {object_id for surface in surfaces for object_id in surface.ids()}
    visible: dict[int, dict[str, Any]] = {}

    if selected:
        objects_manager: ObjectsManager = ManagerProvider.get_manager(ManagerType.OBJECTS, request_user)
        types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        visible = resolve_person_selections(objects_manager, types_manager, hidden, selected)

    for surface in surfaces:
        surface.apply(visible)


def mask_log_snapshots(logs: list[dict[str, Any]], request_user: CmdbUser) -> None:
    """
    Masks the snapshot of every answered log for its reader

    A snapshot that is no JSON object cannot be judged: it is withheld (``None``) from a reader something is hidden
    from, answered as stored to anyone else

    Args:
        logs (list[dict[str, Any]]): The serialised logs about to be answered (their ``render_state`` replaced)
        request_user (CmdbUser): The reader

    Raises:
        BaseManagerGetError: When the reader's grants, a judged object or a selected person could not be read
    """
    hidden = HiddenObjects(request_user)
    hides: bool = hidden.hides_anything()
    pending: list[tuple[dict[str, Any], RenderResult]] = []

    for log in logs:
        render_state: Any = log.get(ObjectLogKey.RENDER_STATE.value)

        if not render_state:
            continue

        snapshot: dict[str, Any] | None = read_snapshot(render_state)

        if snapshot is None:
            if hides:
                LOGGER.warning("[mask_log_snapshots] The snapshot of Log ID:%s is no JSON object, withheld",
                               log.get(ObjectLogKey.PUBLIC_ID.value))
                log[ObjectLogKey.RENDER_STATE.value] = None
            continue

        persons_raw: bool = snapshot.pop(LogSnapshotKey.PERSONS_RAW.value, False) is True

        if not persons_raw and not hides:
            continue

        result: RenderResult = RenderResult.from_json(snapshot)

        if not persons_raw:
            unlabel_older_snapshot(result)

        pending.append((log, result))

    if not pending:
        return

    results: list[RenderResult] = [result for _, result in pending]

    if hides:
        _mask_page_references(results, hidden)

    _apply_person_pass(results, request_user, hidden)

    for log, result in pending:
        log[ObjectLogKey.RENDER_STATE.value] = json.dumps(result.to_json(), default=default).encode(SNAPSHOT_ENCODING)
