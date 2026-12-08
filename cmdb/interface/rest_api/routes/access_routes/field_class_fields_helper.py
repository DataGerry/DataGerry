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
The fields a new field class gets in its create: regular fields picked where they are defined (a Type's own field, a
global section template's field) receive the class - only the class; their audit flag, required and pattern stay as
stored and are changed later in Field Protection

Judged before anything is written, every problem named in one answer: the caller needs the field protection right
(403), each field must exist where it is named, be editable there and carry no class yet (400), and a non-administrator
must write each field as it is now on every Type it reaches (403) - the new class is granted by no role yet, so it only
narrows who writes. The writes run in the create's ledger - all or nothing with the class itself
"""
from collections.abc import Callable
from typing import Any, NamedTuple

from flask import abort

from cmdb.manager import SectionTemplatesManager, TypesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.access_model import HistoryAction, HistoryKind, HistorySource
from cmdb.models.section_template_model.section_template_constants import SectionTemplateKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_rules import FieldProtectionKey, FieldSource, template_owned_field_names
from cmdb.framework.write_ledger import WriteLedger
from cmdb.interface.rest_api.routes.routes_helper import abort_on_problems
from cmdb.interface.rest_api.routes.access_routes.access_delete_cascade import abort_unless_right
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import (
    ChangeContext,
    field_concerned_groups_each,
    record_changes,
)
from cmdb.interface.rest_api.routes.access_routes.access_route_constants import AccessCascadeKey, AccessRightName
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import (
    FIELD_DOCUMENT_ID,
    FIELD_ELEMENT,
    NOT_GLOBAL_MESSAGE,
    TEMPLATE_OWNED_MESSAGE,
    UNKNOWN_FIELD_MESSAGE,
    UNKNOWN_SOURCE_MESSAGE,
    field_change_beyond_reach,
    write_template_copies_with,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'SelectedField',
    'selected_field_problems',
    'judge_selected_fields',
    'classify_fields',
]

ALREADY_CLASSED_MESSAGE: str = (
    "The field '{field}' of {source} {source_id} carries the field class '{field_class}' already - only fields without "
    "a class can be picked!"
)
PICKED_TWICE_MESSAGE: str = "The field '{field}' of {source} {source_id} is picked more than once!"
# The reach refusals of several fields, answered as one
REACH_SEPARATOR: str = ' '


class SelectedField(NamedTuple):
    """
    A picked field, judged: where it is defined, its definition there and the Types it reaches

    Attributes:
        source (str): ``type`` or ``template``
        source_id (int): The source's public_id
        name (str): The field's name
        stored (dict[str, Any]): Its definition as stored
        reach (list[int]): The Types carrying it - its Type, or every Type using its template
    """
    source: str
    source_id: int
    name: str
    stored: dict[str, Any]
    reach: list[int]


def _row_key(row: dict[str, Any]) -> tuple[str, int, str]:
    """
    A picked field's identity

    Args:
        row (dict[str, Any]): ``{source, source_id, name}``

    Returns:
        tuple[str, int, str]: Source, source id, name
    """
    return (row[FieldProtectionKey.SOURCE.value], row[FieldProtectionKey.SOURCE_ID.value],
            row[FieldProtectionKey.NAME.value])


def _declared(document: dict[str, Any], name: str) -> dict[str, Any] | None:
    """
    A source's field definition by name

    Args:
        document (dict[str, Any]): The Type or the template
        name (str): The field

    Returns:
        dict[str, Any] | None: The definition; None when the source declares no such field
    """
    return next((field for field in document.get(TypeSchemaKey.FIELDS.value) or []
                 if isinstance(field, dict) and field.get(FieldKey.NAME.value) == name), None)


def _row_problem(source: str, source_id: int, name: str, document: dict[str, Any] | None) -> str | None:
    """
    What keeps one picked field from getting the class

    Args:
        source (str): ``type`` or ``template``
        source_id (int): The source's public_id
        name (str): The field
        document (dict[str, Any] | None): The source as stored; None when there is none

    Returns:
        str | None: The problem, or None when the field may get the class
    """
    if document is None:
        return UNKNOWN_SOURCE_MESSAGE.format(source=source, source_id=source_id)

    if source == FieldSource.TEMPLATE.value and document.get(SectionTemplateKey.IS_GLOBAL.value) is not True:
        return NOT_GLOBAL_MESSAGE.format(source_id=source_id)

    stored: dict[str, Any] | None = _declared(document, name)

    if stored is None:
        return UNKNOWN_FIELD_MESSAGE.format(source=source, source_id=source_id, field=name)

    if source == FieldSource.TYPE.value and name in template_owned_field_names(document):
        return TEMPLATE_OWNED_MESSAGE.format(field=name, source_id=source_id)

    if stored.get(FieldKey.PROTECTION.value):
        return ALREADY_CLASSED_MESSAGE.format(field=name, source=source, source_id=source_id,
                                              field_class=stored[FieldKey.PROTECTION.value])

    return None


def selected_field_problems(rows: list[dict[str, Any]], sources: dict[tuple[str, int], dict[str, Any]]) -> list[str]:
    """
    Every problem of the picked fields, in their order: picked twice, an unknown source or field, a template that is
    not global, a Type field a template owns, a field carrying a class already

    Args:
        rows (list[dict[str, Any]]): The picked fields, ``{source, source_id, name}`` each
        sources (dict[tuple[str, int], dict[str, Any]]): The stored sources by ``(source, source_id)``

    Returns:
        list[str]: The problems; empty when every field may get the class
    """
    problems: list[str] = []
    seen: set[tuple[str, int, str]] = set()

    for row in rows:
        source, source_id, name = _row_key(row)

        if (source, source_id, name) in seen:
            problems.append(PICKED_TWICE_MESSAGE.format(field=name, source=source, source_id=source_id))
            continue

        seen.add((source, source_id, name))
        problem: str | None = _row_problem(source, source_id, name, sources.get((source, source_id)))

        if problem is not None:
            problems.append(problem)

    return problems


def _read_sources(types: TypesManager, templates: SectionTemplatesManager,
                  rows: list[dict[str, Any]]) -> dict[tuple[str, int], dict[str, Any]]:
    """
    The sources the picked fields name - one read per kind

    Args:
        types (TypesManager): The Types
        templates (SectionTemplatesManager): The section templates
        rows (list[dict[str, Any]]): The picked fields

    Raises:
        BaseManagerGetError: When a read fails

    Returns:
        dict[tuple[str, int], dict[str, Any]]: The stored sources by ``(source, source_id)``
    """
    sources: dict[tuple[str, int], dict[str, Any]] = {}

    for kind, manager in ((FieldSource.TYPE.value, types), (FieldSource.TEMPLATE.value, templates)):
        ids: list[int] = sorted({row[FieldProtectionKey.SOURCE_ID.value] for row in rows
                                 if row[FieldProtectionKey.SOURCE.value] == kind})

        if ids:
            for document in manager.find(criteria={TypeSchemaKey.PUBLIC_ID.value: {'$in': ids}}):
                sources[(kind, document[TypeSchemaKey.PUBLIC_ID.value])] = document

    return sources


def judge_selected_fields(request_user: CmdbUser, rows: list[dict[str, Any]]
                          ) -> tuple[list[SelectedField], dict[tuple[str, int], dict[str, Any]]]:
    """
    Judges the fields a new class is to get, before anything is written: the field protection right, every field's
    problems in one 400, then every field beyond the caller's reach in one 403 - judged on the field as it is now (a
    regular field), the new class being granted by no role yet

    Args:
        request_user (CmdbUser): The caller
        rows (list[dict[str, Any]]): The picked fields

    Raises:
        HTTPException: 403 without ``base.access.field.edit`` or for fields beyond the caller's reach; 400 naming
            every problem of the picked fields
        BaseManagerGetError: When a read fails

    Returns:
        tuple[list[SelectedField], dict[tuple[str, int], dict[str, Any]]]: The judged fields, and their sources as
            read - the snapshots the writes' undo restores
    """
    if not rows:
        return [], {}

    abort_unless_right(request_user, AccessRightName.FIELD_EDIT)
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    templates: SectionTemplatesManager = ManagerProvider.get_manager(ManagerType.SECTION_TEMPLATES, request_user)
    sources: dict[tuple[str, int], dict[str, Any]] = _read_sources(types, templates, rows)
    abort_on_problems(selected_field_problems(rows, sources))

    reaches: dict[str, list[int]] = {}
    selected: list[SelectedField] = []

    for row in rows:
        source, source_id, name = _row_key(row)
        document: dict[str, Any] = sources[(source, source_id)]

        if source == FieldSource.TYPE.value:
            reach: list[int] = [source_id]
        else:
            template_name: str = document[SectionTemplateKey.NAME.value]

            if template_name not in reaches:
                reaches[template_name] = sorted(a_type.public_id for a_type in
                                                templates.get_types_using_template(template_name))

            reach = reaches[template_name]

        selected.append(SelectedField(source, source_id, name, _declared(document, name), reach))

    beyond: list[str] = [problem for field in selected
                         if (problem := field_change_beyond_reach(request_user, field.reach, field.name, None, None))]

    if beyond:
        abort(403, REACH_SEPARATOR.join(beyond))

    return selected, sources


def _set_class(manager: Any, source_id: int, names: list[str], class_name: str) -> None:
    """
    Gives the named fields of a source the class - only their class key, by name, so a concurrent change of their
    other keys is kept

    Args:
        manager (Any): The Types' or the section templates' manager
        source_id (int): The source's public_id
        names (list[str]): The fields
        class_name (str): The class
    """
    manager.update({TypeSchemaKey.PUBLIC_ID.value: source_id},
                   {'$set': {f'{TypeSchemaKey.FIELDS.value}.$[{FIELD_ELEMENT}].{FieldKey.PROTECTION.value}':
                             class_name}},
                   array_filters=[{f'{FIELD_ELEMENT}.{FieldKey.NAME.value}': {'$in': list(names)}}])


def classify_fields(request_user: CmdbUser, selected: list[SelectedField],
                    sources: dict[tuple[str, int], dict[str, Any]], class_name: str,
                    comment: str | None) -> Callable[[WriteLedger], dict[str, Any]]:
    """
    The writes giving the judged fields the new class - to run in the create's ledger after the class is stored: one
    write per source (a global template's copies on its Types too), each recorded first, and one history entry per
    field

    Args:
        request_user (CmdbUser): The caller
        selected (list[SelectedField]): The judged fields
        sources (dict[tuple[str, int], dict[str, Any]]): Their sources as read
        class_name (str): The new class
        comment (str | None): The create's comment, for the history entries

    Returns:
        Callable[[WriteLedger], dict[str, Any]]: The writes, answering ``changed_fields``
    """
    def _classify(ledger: WriteLedger) -> dict[str, Any]:
        types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
        templates: SectionTemplatesManager = ManagerProvider.get_manager(ManagerType.SECTION_TEMPLATES, request_user)
        by_source: dict[tuple[str, int], list[str]] = {}

        for field in selected:
            by_source.setdefault((field.source, field.source_id), []).append(field.name)

        for (source, source_id), names in by_source.items():
            manager: Any = types if source == FieldSource.TYPE.value else templates
            ledger.updated(manager, source_id, sources[(source, source_id)])
            _set_class(manager, source_id, names, class_name)

            if source == FieldSource.TEMPLATE.value:
                write_template_copies_with(types, ledger, sources[(source, source_id)][SectionTemplateKey.NAME.value],
                                           lambda type_id, names=names: _set_class(types, type_id, names, class_name))

        concerned: list[set[int]] = field_concerned_groups_each(
            request_user, [([None, class_name], field.reach) for field in selected])
        record_changes(ChangeContext(request_user, HistoryKind.FIELD_PROTECTION, comment,
                                     HistorySource.FIELD_CLASS_CREATE),
                       [(HistoryAction.UPDATE,
                         FIELD_DOCUMENT_ID.format(source=field.source, source_id=field.source_id, name=field.name),
                         field.stored, {**field.stored, FieldKey.PROTECTION.value: class_name}, group_ids)
                        for field, group_ids in zip(selected, concerned, strict=True)], ledger)

        return {AccessCascadeKey.CHANGED_FIELDS.value: [
            {FieldProtectionKey.SOURCE.value: field.source, FieldProtectionKey.SOURCE_ID.value: field.source_id,
             FieldProtectionKey.NAME.value: field.name} for field in selected]}

    return _classify
