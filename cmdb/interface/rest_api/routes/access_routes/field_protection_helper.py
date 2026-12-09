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
The reads and writes of the Field Protection routes

The list reads every Type and every global section template once and answers each field where it is defined
(``field_protection_view``). An update changes one field's class, audit flag, required and pattern at its source: a
Type's own field on the Type, a global template's field on the template and on every Type carrying it - all or nothing
by compensation - and only for a caller who writes the field on every Type it reaches, an administrator excepted.
The regex test runs a pattern against sample values on the write's time budget
"""
from collections.abc import Callable
from typing import Any

from flask import abort

from cmdb.utils import BaseStrEnum

from cmdb.manager import (
    AccessAssignmentsManager,
    FieldClassesManager,
    GroupsManager,
    ScopeRolesManager,
    SectionTemplatesManager,
    TypesManager,
)
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.manager.section_templates_manager import types_using_template_criteria
from cmdb.models.access_model import SYSTEM_FIELD_CLASS, HistoryAction, HistoryKind, HistorySource, ScopeOperation
from cmdb.models.group_model import in_administrator_group
from cmdb.models.section_template_model.section_template_constants import SectionTemplateKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.access_engine import AccessGrants, load_grants, refused_fields
from cmdb.framework.access_engine.access_grants_reads import read_grants
from cmdb.framework.access_rules import (
    PROTECTION_KEYS,
    FieldProtectionKey,
    FieldSource,
    field_row,
    field_rows,
    group_field_access,
    template_owned_field_names,
)
from cmdb.framework.field_pattern_rule import find_field_pattern_errors
from cmdb.framework.object_field_value_rules import (
    PatternBudget,
    build_field_value_rules,
    find_default_value_errors,
    match_field_pattern,
)
from cmdb.framework.write_ledger import WriteLedger
from cmdb.interface.rest_api.routes.routes_helper import abort_on_problems, undone_on_failure
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import (
    ChangeContext,
    field_concerned_groups,
    field_concerned_groups_each,
    record_change,
    record_changes,
    take_comment,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'FIELD_PROTECTION_UPDATE_KEYS',
    'field_protection_rows',
    'update_field_protection',
    'reached_type_ids',
    'template_type_ids',
    'fields_carrying_class',
    'strip_field_class',
    'abort_unless_class_fields_within_reach',
    'group_grants',
    'test_pattern',
    'field_change_beyond_reach',
    'write_template_copies_with',
]

# What an update may change on a field - its class and flag, and its validation
FIELD_PROTECTION_UPDATE_KEYS: tuple[str, ...] = (*PROTECTION_KEYS, FieldKey.REQUIRED.value, FieldKey.REGEX.value)
# The id a field's history entries carry
FIELD_DOCUMENT_ID: str = '{source}:{source_id}:{name}'
UNKNOWN_SOURCE_MESSAGE: str = "There is no {source} with the ID {source_id}!"
NOT_GLOBAL_MESSAGE: str = "Section template {source_id} is not global - its fields belong to the Types it was used in!"
UNKNOWN_FIELD_MESSAGE: str = "The {source} {source_id} declares no field '{field}'!"
TEMPLATE_OWNED_MESSAGE: str = (
    "The field '{field}' of Type {source_id} belongs to a global section template - set it there!"
)
UNKNOWN_CLASS_MESSAGE: str = "There is no field class '{field_class}'!"
UNKNOWN_GROUP_MESSAGE: str = "User group {group_id} does not exist!"
UNDO_INCOMPLETE_MESSAGE: str = "The field protection update failed and could not be undone completely"
# The array filter identifier naming the one field a protection write changes
FIELD_ELEMENT: str = 'field'
CLASS_BEYOND_REACH_MESSAGE: str = (
    "You may not move the field '{field}' from {old} to {new}: you may not write it under both on Type(s) {type_ids}!"
)
FIELD_BEYOND_REACH_MESSAGE: str = (
    "You may not change the field '{field}': you may not write it on Type(s) {type_ids}!"
)
SYSTEM_FIELD_ADMIN_ONLY_MESSAGE: str = (
    "Only an administrator changes the system field '{field}' or moves a field into or out of system!"
)
REGULAR_FIELD_LABEL: str = 'no field class'
SAMPLE_FIELD_NAME: str = 'sample'
_TYPE_PROJECTION: dict[str, int] = {'_id': 0, TypeSchemaKey.PUBLIC_ID.value: 1, TypeSchemaKey.NAME.value: 1,
                                    TypeSchemaKey.FIELDS.value: 1, TypeSchemaKey.GLOBAL_TEMPLATE_IDS.value: 1,
                                    TypeSchemaKey.RENDER_META.value: 1}
_TEMPLATE_PROJECTION: dict[str, int] = {'_id': 0, SectionTemplateKey.PUBLIC_ID.value: 1,
                                        SectionTemplateKey.NAME.value: 1, SectionTemplateKey.FIELDS.value: 1}
_GLOBAL: dict[str, bool] = {SectionTemplateKey.IS_GLOBAL.value: True}
# The keys naming where a field carrying a class is defined
_CARRYING_KEYS: tuple[str, ...] = (FieldProtectionKey.SOURCE.value, FieldProtectionKey.SOURCE_ID.value,
                                   FieldProtectionKey.NAME.value)
# Joins the refusals of several fields into one answer
REACH_PROBLEM_SEPARATOR: str = ' '
_REACH_PROJECTION: dict[str, int] = {'_id': 0, TypeSchemaKey.PUBLIC_ID.value: 1,
                                     TypeSchemaKey.GLOBAL_TEMPLATE_IDS.value: 1}
_TYPE_ID_PROJECTION: dict[str, int] = {'_id': 0, TypeSchemaKey.PUBLIC_ID.value: 1}


class PatternTestKey(BaseStrEnum):
    """The keys of one regex test result"""
    VALUE = 'value'
    VERDICT = 'verdict'


def field_protection_rows(request_user: CmdbUser, type_id: int | None = None,
                          group_id: int | None = None) -> list[dict[str, Any]]:
    """
    The Field Protection list - optionally the fields on one Type, optionally with a user group's view

    Args:
        request_user (CmdbUser): The caller
        type_id (int | None): Only the fields on this Type (its own and its templates'). Defaults to None (every field)
        group_id (int | None): Add per row what this user group may do. Defaults to None

    Raises:
        HTTPException: 404 for a user group that does not exist

    Returns:
        list[dict[str, Any]]: The rows
    """
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    templates: SectionTemplatesManager = ManagerProvider.get_manager(ManagerType.SECTION_TEMPLATES, request_user)

    if type_id is None:
        rows: list[dict[str, Any]] = field_rows(types.find(criteria={}, projection=_TYPE_PROJECTION),
                                                templates.find(criteria=_GLOBAL, projection=_TEMPLATE_PROJECTION))
    else:
        rows = _one_type_rows(types, templates, type_id)

    if group_id is not None:
        grants: AccessGrants = group_grants(request_user, group_id)

        for row in rows:
            row[FieldProtectionKey.GROUP.value] = group_field_access(grants, row)

    return rows


def _one_type_rows(types: TypesManager, templates: SectionTemplatesManager, type_id: int) -> list[dict[str, Any]]:
    """
    The Field Protection rows of one Type - its own fields and its global templates' - read for that Type alone: the
    Type, the global templates it names, and for their reach the public_ids of the Types naming them

    Args:
        types (TypesManager): The Types of the request's database
        templates (SectionTemplatesManager): The section templates of the request's database
        type_id (int): The Type

    Raises:
        TypesManagerGetError | SectionTemplatesManagerGetError: When a read failed

    Returns:
        list[dict[str, Any]]: The rows; none for a Type that does not exist
    """
    found: list[dict[str, Any]] = types.find(criteria={TypeSchemaKey.PUBLIC_ID.value: type_id},
                                             projection=_TYPE_PROJECTION)
    names: list[Any] = [name for document in found
                        for name in document.get(TypeSchemaKey.GLOBAL_TEMPLATE_IDS.value) or []]

    if not names:
        return field_rows(found, [])

    named: dict[str, Any] = {**_GLOBAL, SectionTemplateKey.NAME.value: {'$in': names}}
    using: dict[str, Any] = {TypeSchemaKey.GLOBAL_TEMPLATE_IDS.value: {'$in': names}}

    return field_rows(found, templates.find(criteria=named, projection=_TEMPLATE_PROJECTION),
                      types.find(criteria=using, projection=_REACH_PROJECTION))


def group_grants(request_user: CmdbUser, group_id: int) -> AccessGrants:
    """
    The grants a user group holds by itself

    Args:
        request_user (CmdbUser): The caller - names the tenant
        group_id (int): The group

    Raises:
        HTTPException: 404 when the group does not exist

    Returns:
        AccessGrants: Its grants
    """
    groups: GroupsManager = ManagerProvider.get_manager(ManagerType.GROUPS, request_user)

    if not groups.get_group(group_id):
        abort(404, UNKNOWN_GROUP_MESSAGE.format(group_id=group_id))

    assignments: AccessAssignmentsManager = ManagerProvider.get_manager(ManagerType.ACCESS_ASSIGNMENTS, request_user)
    roles: ScopeRolesManager = ManagerProvider.get_manager(ManagerType.SCOPE_ROLES, request_user)

    return read_grants(assignments, roles, [group_id])


def update_field_protection(request_user: CmdbUser, data: dict[str, Any]) -> dict[str, Any]:
    """
    Changes one field's class, audit flag, required and pattern where the field is defined

    Args:
        request_user (CmdbUser): The caller
        data (dict[str, Any]): ``{source, source_id, field, protection?, audit_relevant?, required?, regex?}``

    Raises:
        HTTPException: 404 for an unknown source or field; 400 for a template that is not global, a Type field a
            template owns, an unknown class, a pattern or default the rules refuse; 403 when the caller may not write
            the field on a Type it reaches (under both classes when the class changes)

    Returns:
        dict[str, Any]: The field's row as stored
    """
    change: ChangeContext = ChangeContext(request_user, HistoryKind.FIELD_PROTECTION, take_comment(data))
    source: str = data[FieldProtectionKey.SOURCE.value]
    source_id: int = data[FieldProtectionKey.SOURCE_ID.value]
    name: str = data[FieldProtectionKey.NAME.value]
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    templates: SectionTemplatesManager = ManagerProvider.get_manager(ManagerType.SECTION_TEMPLATES, request_user)
    manager: Any = types if source == FieldSource.TYPE.value else templates
    found: list[dict[str, Any]] = manager.find(criteria={TypeSchemaKey.PUBLIC_ID.value: source_id})

    if not found:
        abort(404, UNKNOWN_SOURCE_MESSAGE.format(source=source, source_id=source_id))

    document: dict[str, Any] = found[0]
    _abort_unless_editable(source, document, name)
    fields: list[dict[str, Any]] = document.get(TypeSchemaKey.FIELDS.value) or []
    stored: dict[str, Any] = next(field for field in fields if field.get(FieldKey.NAME.value) == name)
    changed: dict[str, Any] = _changed_field(request_user, stored, data)
    classes: list[str | None] = [stored.get(FieldKey.PROTECTION.value), changed.get(FieldKey.PROTECTION.value)]
    reach: list[int] = reached_type_ids(types, source, source_id, document)
    abort_unless_field_change_within_reach(request_user, reach, name, classes[0], classes[1])
    group_ids: set[int] = field_concerned_groups(request_user, classes, reach)

    with undone_on_failure(UNDO_INCOMPLETE_MESSAGE) as ledger:
        ledger.updated(manager, source_id, document)
        _set_field(manager, source_id, changed)

        if source == FieldSource.TEMPLATE.value:
            _write_template_copies(types, ledger, document[SectionTemplateKey.NAME.value], changed)

        record_change(change, HistoryAction.UPDATE, FIELD_DOCUMENT_ID.format(source=source, source_id=source_id,
                                                                             name=name),
                      stored, changed, group_ids, ledger)

    return field_row(FieldSource(source), source_id, document.get(TypeSchemaKey.NAME.value), changed, sorted(reach))


def reached_type_ids(types: TypesManager, source: str, source_id: int, document: dict[str, Any]) -> list[int]:
    """
    The Types a field's protection reaches - its own Type, or every Type using its global template

    Args:
        types (TypesManager): The Types of the request's database
        source (str): ``type`` or ``template``
        source_id (int): The source's public_id
        document (dict[str, Any]): The source, as stored

    Raises:
        BaseManagerGetError: When the Types using the template could not be read

    Returns:
        list[int]: Their public_ids, ascending
    """
    if source == FieldSource.TYPE.value:
        return [source_id]

    return template_type_ids(types, document[SectionTemplateKey.NAME.value])


def template_type_ids(types: TypesManager, template_name: str) -> list[int]:
    """
    The Types using a global template - only their ids read

    Args:
        types (TypesManager): The Types of the request's database
        template_name (str): The template's name

    Raises:
        BaseManagerGetError: When the read fails

    Returns:
        list[int]: Their public_ids, ascending
    """
    return sorted(document[TypeSchemaKey.PUBLIC_ID.value] for document in types.find(
        criteria=types_using_template_criteria(template_name), projection=_TYPE_ID_PROJECTION))


def abort_unless_field_change_within_reach(request_user: CmdbUser, type_ids: list[int], name: str,
                                           old_class: str | None, new_class: str | None) -> None:
    """
    Refuses a protection change of a field the caller could not make on its own objects - nobody changes who writes a
    field, or what a write of it must pass, beyond what they write themselves

    A changed class decides who writes the field from then on: freeing a class field to regular makes it writable to
    every role writing regular fields, a class names its holders. So the caller has to write the field - an edit,
    through its unconditional assignments - under the class it had and the class it gets, on every Type it reaches.
    With the class unchanged, the audit flag, ``required`` and the pattern still bind every writer of the field, so the
    caller has to write it under its class on every Type it reaches. ``system`` is written by nobody, so only an
    administrator changes a system field or moves a field into or out of it. An administrator (a member of the
    administrator group) is exempt, as everywhere the own reach is judged

    Args:
        request_user (CmdbUser): The caller
        type_ids (list[int]): The Types the field reaches
        name (str): The field's name
        old_class (str | None): Its class as stored; None for a regular field
        new_class (str | None): Its class as it would be stored

    Raises:
        HTTPException: 403 for a non-administrator touching ``system`` (before any read); else naming the field,
            the classes when they change, and the Types refused
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When the caller's grants could not be read
    """
    problem: str | None = field_change_beyond_reach(request_user, type_ids, name, old_class, new_class)

    if problem is not None:
        abort(403, problem)


def field_change_beyond_reach(request_user: CmdbUser, type_ids: list[int], name: str, old_class: str | None,
                              new_class: str | None) -> str | None:
    """
    What ``abort_unless_field_change_within_reach`` refuses, as text - so a write changing several fields names every
    refused one in one answer

    Args:
        request_user (CmdbUser): The caller
        type_ids (list[int]): The Types the field reaches
        name (str): The field's name
        old_class (str | None): Its class as stored; None for a regular field
        new_class (str | None): Its class as it would be stored

    Raises:
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When the caller's grants could not be read

    Returns:
        str | None: The refusal, or None when the caller may make the change
    """
    if in_administrator_group(request_user.group_ids):
        return None

    if SYSTEM_FIELD_CLASS in (old_class, new_class):
        return SYSTEM_FIELD_ADMIN_ONLY_MESSAGE.format(field=name)

    grants: AccessGrants = load_grants(request_user)
    judged_classes: tuple[str | None, ...] = (old_class,) if old_class == new_class else (old_class, new_class)
    beyond: list[int] = sorted(
        type_id for type_id in type_ids
        if any(refused_fields(grants, ScopeOperation.EDIT, type_id, [name], (), {name: field_class} if field_class
                              else {}) for field_class in judged_classes))

    if not beyond:
        return None

    if old_class == new_class:
        return FIELD_BEYOND_REACH_MESSAGE.format(field=name, type_ids=beyond)

    return CLASS_BEYOND_REACH_MESSAGE.format(field=name, old=old_class or REGULAR_FIELD_LABEL,
                                             new=new_class or REGULAR_FIELD_LABEL, type_ids=beyond)


def _abort_unless_editable(source: str, document: dict[str, Any], name: str) -> None:
    """
    Refuses a template that is not global, a field the source does not declare, and a Type field a template owns

    Args:
        source (str): ``type`` or ``template``
        document (dict[str, Any]): The source as stored
        name (str): The field

    Raises:
        HTTPException: 400 / 404 as named
    """
    source_id: Any = document.get(TypeSchemaKey.PUBLIC_ID.value)

    if source == FieldSource.TEMPLATE.value and document.get(SectionTemplateKey.IS_GLOBAL.value) is not True:
        abort(400, NOT_GLOBAL_MESSAGE.format(source_id=source_id))

    if not any(isinstance(field, dict) and field.get(FieldKey.NAME.value) == name
               for field in document.get(TypeSchemaKey.FIELDS.value) or []):
        abort(404, UNKNOWN_FIELD_MESSAGE.format(source=source, source_id=source_id, field=name))

    if source == FieldSource.TYPE.value and name in template_owned_field_names(document):
        abort(400, TEMPLATE_OWNED_MESSAGE.format(field=name, source_id=source_id))


def _changed_field(request_user: CmdbUser, stored: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """
    The field with the sent keys changed - judged: the class exists, the pattern and the default pass the rules

    Args:
        request_user (CmdbUser): The caller
        stored (dict[str, Any]): The field as stored
        data (dict[str, Any]): The update body

    Raises:
        HTTPException: 400 naming every problem

    Returns:
        dict[str, Any]: The new field definition
    """
    changed: dict[str, Any] = dict(stored)

    for key in FIELD_PROTECTION_UPDATE_KEYS:
        if key in data:
            changed[key] = data[key]

            if data[key] is None:
                changed.pop(key)

    problems: list[str] = find_field_pattern_errors([changed], [stored])
    problems += [message for messages in find_default_value_errors([changed]).values() for message in messages]
    field_class: Any = changed.get(FieldKey.PROTECTION.value)

    if field_class and field_class != SYSTEM_FIELD_CLASS:
        classes: FieldClassesManager = ManagerProvider.get_manager(ManagerType.FIELD_CLASSES, request_user)

        if not classes.find_existing_names([field_class]):
            problems.append(UNKNOWN_CLASS_MESSAGE.format(field_class=field_class))

    abort_on_problems(problems)

    return changed


def _set_field(manager: Any, source_id: int, changed: dict[str, Any]) -> None:
    """
    Writes one field's new definition into its source - only that field, by name: a field list written back whole
    would drop a field a concurrent Type write added, or bring back one it removed

    Args:
        manager (Any): The Types' or the section templates' manager
        source_id (int): The source's public_id
        changed (dict[str, Any]): The field's new definition
    """
    manager.update({TypeSchemaKey.PUBLIC_ID.value: source_id},
                   {'$set': {f'{TypeSchemaKey.FIELDS.value}.$[{FIELD_ELEMENT}]': changed}},
                   array_filters=[{f'{FIELD_ELEMENT}.{FieldKey.NAME.value}': changed[FieldKey.NAME.value]}])


def _unset_class(manager: Any, source_id: int, names: list[str]) -> None:
    """
    Takes the class off the named fields of a source - only theirs, by name

    Args:
        manager (Any): The Types' or the section templates' manager
        source_id (int): The source's public_id
        names (list[str]): The fields
    """
    manager.update({TypeSchemaKey.PUBLIC_ID.value: source_id},
                   {'$unset': {f'{TypeSchemaKey.FIELDS.value}.$[{FIELD_ELEMENT}].{FieldKey.PROTECTION.value}': ''}},
                   array_filters=[{f'{FIELD_ELEMENT}.{FieldKey.NAME.value}': {'$in': list(names)}}])


def _write_template_copies(types: TypesManager, ledger: Any, template_name: str, changed: dict[str, Any]) -> None:
    """
    Writes a template field's new definition into every Type carrying the template - each recorded first

    Args:
        types (TypesManager): The Types of the request's database
        ledger (Any): The write ledger of the update
        template_name (str): The template's name
        changed (dict[str, Any]): The field's new definition
    """
    write_template_copies_with(types, ledger, template_name, lambda type_id: _set_field(types, type_id, changed))


def write_template_copies_with(types: TypesManager, ledger: Any, template_name: str,
                                write: Callable[[int], None]) -> None:
    """
    Writes into every Type carrying a template - each recorded first

    Args:
        types (TypesManager): The Types of the request's database
        ledger (Any): The write ledger of the change
        template_name (str): The template's name
        write (Callable[[int], None]): The write, given a Type's public_id
    """
    for document in types.find(criteria=types_using_template_criteria(template_name)):
        ledger.updated(types, document[TypeSchemaKey.PUBLIC_ID.value], document)
        write(document[TypeSchemaKey.PUBLIC_ID.value])


def strip_field_class(request_user: CmdbUser, ledger: WriteLedger, class_name: str, rows: list[dict[str, Any]],
                      comment: str | None) -> list[dict[str, Any]]:
    """
    Takes a field class off every field carrying it - the cascade of the class's delete: the fields become regular
    fields. One write per source (a Type, or a global template and every Type carrying it), each recorded in the
    delete's ledger first, and one history entry per field - the groups each concerns worked out in one read of the
    access rules for all of them

    Args:
        request_user (CmdbUser): The caller
        ledger (WriteLedger): The class delete's ledger
        class_name (str): The class being deleted
        rows (list[dict[str, Any]]): The fields carrying it, with their reach (``fields_carrying_class`` with_reach)
        comment (str | None): The delete's comment, for the history entries

    Raises:
        BaseManagerGetError | BaseManagerUpdateError: When a read or a write fails - the ledger undoes the cascade
        AccessHistoryManagerInsertError: When the entries could not be written

    Returns:
        list[dict[str, Any]]: ``{source, source_id, name}`` per field changed
    """
    types: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, request_user)
    templates: SectionTemplatesManager = ManagerProvider.get_manager(ManagerType.SECTION_TEMPLATES, request_user)
    concerned: list[set[int]] = field_concerned_groups_each(
        request_user, [([class_name, None], row[FieldProtectionKey.REACH.value]) for row in rows])
    by_source: dict[tuple[str, int], dict[str, set[int]]] = {}

    for row, group_ids in zip(rows, concerned, strict=True):
        by_source.setdefault((row[FieldProtectionKey.SOURCE.value], row[FieldProtectionKey.SOURCE_ID.value]),
                             {})[row[FieldProtectionKey.NAME.value]] = group_ids

    changes: list[tuple[Any, ...]] = [
        change for (source, source_id), groups in by_source.items()
        for change in _strip_source(ledger, (types, templates), (source, source_id, groups))]
    record_changes(ChangeContext(request_user, HistoryKind.FIELD_PROTECTION, comment,
                                 HistorySource.FIELD_CLASS_DELETE), changes, ledger)

    return [{key: row[key] for key in _CARRYING_KEYS} for row in rows]


def _strip_source(ledger: WriteLedger, managers: tuple[TypesManager, SectionTemplatesManager],
                  target: tuple[str, int, dict[str, set[int]]]) -> list[tuple[Any, ...]]:
    """
    Takes a field class off some fields of one source in one write - a global template's copies on its Types too

    Args:
        ledger (WriteLedger): The class delete's ledger
        managers (tuple[TypesManager, SectionTemplatesManager]): The Types and the section templates
        target (tuple[str, int, dict[str, set[int]]]): The source kind, its id and, by the name of each of its fields
            carrying the class, the groups the change concerns

    Raises:
        BaseManagerGetError | BaseManagerUpdateError: When a read or a write fails

    Returns:
        list[tuple[Any, ...]]: The history changes of the fields - the entries are written by the caller
    """
    types, templates = managers
    source, source_id, groups = target
    names: list[str] = list(groups)
    manager: Any = types if source == FieldSource.TYPE.value else templates
    document: dict[str, Any] = manager.find(criteria={TypeSchemaKey.PUBLIC_ID.value: source_id})[0]
    fields: list[dict[str, Any]] = document.get(TypeSchemaKey.FIELDS.value) or []
    changes: list[tuple[Any, ...]] = [
        (HistoryAction.UPDATE, FIELD_DOCUMENT_ID.format(source=source, source_id=source_id, name=name), stored,
         _unclassed(stored), groups[name])
        for name in names for stored in fields if isinstance(stored, dict) and stored.get(FieldKey.NAME.value) == name]

    ledger.updated(manager, source_id, document)
    _unset_class(manager, source_id, names)

    if source == FieldSource.TEMPLATE.value:
        write_template_copies_with(types, ledger, document[SectionTemplateKey.NAME.value],
                                    lambda type_id: _unset_class(types, type_id, names))

    return changes


def _unclassed(field: dict[str, Any]) -> dict[str, Any]:
    """
    A field definition without its class

    Args:
        field (dict[str, Any]): The stored definition

    Returns:
        dict[str, Any]: A new definition, ``protection`` left out
    """
    return {key: value for key, value in field.items() if key != FieldKey.PROTECTION.value}


def fields_carrying_class(request_user: CmdbUser, field_class: str, with_reach: bool = False) -> list[dict[str, Any]]:
    """
    The fields carrying a field class, where they are defined - with the Types each reaches when asked

    Args:
        request_user (CmdbUser): The caller
        field_class (str): The class name
        with_reach (bool): Whether each row names the Types the field reaches (``reach``) - what the class delete
            judges and writes by. Defaults to False

    Returns:
        list[dict[str, Any]]: ``{source, source_id, name}`` per field, ``reach`` too when asked
    """
    keys: tuple[str, ...] = (*_CARRYING_KEYS, FieldProtectionKey.REACH.value) if with_reach else _CARRYING_KEYS

    return [{key: row[key] for key in keys}
            for row in field_protection_rows(request_user) if row[FieldProtectionKey.PROTECTION.value] == field_class]


def abort_unless_class_fields_within_reach(request_user: CmdbUser, class_name: str,
                                           rows: list[dict[str, Any]]) -> None:
    """
    Refuses a class delete freeing a field the caller could not free with a Field Protection update - the delete turns
    every field carrying the class into a regular field, so each is judged as that change: written under the class and
    as a regular field on every Type it reaches. An administrator is exempt

    Args:
        request_user (CmdbUser): The caller
        class_name (str): The class being deleted
        rows (list[dict[str, Any]]): The fields carrying it, with their reach (``fields_carrying_class``)

    Raises:
        HTTPException: 403 naming every field beyond the caller's reach
        AccessAssignmentsManagerGetError | ScopeRolesManagerGetError: When the caller's grants could not be read
    """
    beyond: list[str] = [problem for row in rows if (problem := field_change_beyond_reach(
        request_user, row[FieldProtectionKey.REACH.value], row[FieldProtectionKey.NAME.value], class_name, None))]

    if beyond:
        abort(403, REACH_PROBLEM_SEPARATOR.join(beyond))


def test_pattern(regex: str, samples: list[str]) -> list[dict[str, Any]]:
    """
    Runs a field pattern against sample values the way an object write does - anchored, on the write's time budget

    Args:
        regex (str): The pattern as a field would declare it
        samples (list[str]): The sample values

    Raises:
        HTTPException: 400 when the pattern breaks the field pattern rule

    Returns:
        list[dict[str, Any]]: ``{value, verdict}`` per sample - ``match`` / ``mismatch`` / ``timed-out``
            (``PatternVerdict``)
    """
    field: dict[str, Any] = {FieldKey.NAME.value: SAMPLE_FIELD_NAME, FieldKey.TYPE.value: FieldType.TEXT.value,
                             FieldKey.REGEX.value: regex}
    abort_on_problems(find_field_pattern_errors([field]))
    rule: Any = build_field_value_rules([field])[SAMPLE_FIELD_NAME]
    budget: PatternBudget = PatternBudget()

    return [{PatternTestKey.VALUE.value: sample,
             PatternTestKey.VERDICT.value: match_field_pattern(rule, sample, budget, SAMPLE_FIELD_NAME).value}
            for sample in samples]
