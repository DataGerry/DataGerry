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
Database update 20261202: every location field is named ``dg_location``

A CmdbType has at most one location field and it carries the reserved name ``dg_location``: the renderer, the CI
Explorer, DocAPI and the object import resolve a location value by that name, and every Type write refuses a Type that
breaks the rule. Older versions let the location field be given any name. Such a Type can no longer be saved at all -
not even unchanged - and its objects' locations are never resolved.

Per such Type the field is renamed, where the name is stored:

* the objects of the Type - the name of their location row;
* the reports of the Type - their selected fields, the fields their conditions compare and the stored query built
  from them (the field's ``'name': '<old>'`` match inside it);
* the Type itself, last - its field, the sections listing it, its summary and its external links.

A Type is **left as it is, with a warning naming it**, when the rename would have to guess: it declares more than one
location field, another field already carries the reserved name, another field shares the location field's name, one
of its objects stores a row under both the old and the reserved name, or a Field Rule's trigger names the old name. An
administrator resolves it by hand.

Re-run safe: the Type is renamed last, so a run interrupted before it finds the Type again and repeats the object and
report renames, which select only what still carries the old name. A completed run finds no such Type. A database
without one - a fresh one included - gets only the version stamp
"""
from logging import Logger, getLogger
from typing import Any

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
TYPES: str = 'framework.types'
OBJECTS: str = 'framework.objects'
REPORTS: str = 'framework.reports'
FIELD_RULES: str = 'access.fieldRules'
RESERVED_NAME: str = 'dg_location'
LOCATION_KIND: str = 'location'
PUBLIC_ID: str = 'public_id'
TYPE_ID: str = 'type_id'
FIELDS: str = 'fields'
NAME: str = 'name'
KIND: str = 'type'
RENDER_META: str = 'render_meta'
SECTIONS: str = 'sections'
SUMMARY: str = 'summary'
EXTERNALS: tuple[str, ...] = ('externals', 'external')
SELECTED_FIELDS: str = 'selected_fields'
CONDITIONS: str = 'conditions'
REPORT_QUERY: str = 'report_query'
QUERY_DATA: str = 'data'
RULES: str = 'rules'
CONDITION_FIELD: str = 'field'
RULE_TYPES: str = 'types'
ALL_TYPES: str = '*'
TRIGGERS: tuple[str, ...] = ('when', 'unless')
CHANGED: str = 'changed'
ELEMENT: str = 'row'

# A Type whose location field is not called by the reserved name
MISNAMED_LOCATION: dict[str, Any] = {FIELDS: {'$elemMatch': {KIND: LOCATION_KIND, NAME: {'$ne': RESERVED_NAME}}}}

SKIP_SEVERAL_LOCATIONS: str = 'it declares more than one location field'
SKIP_RESERVED_TAKEN: str = f"another field already carries the name '{RESERVED_NAME}'"
SKIP_NO_NAME: str = 'its location field has no usable name'
SKIP_NAME_SHARED: str = "another field carries the location field's name too"
SKIP_OBJECT_ROWS: str = f"an object of it stores a row under both names, the old one and '{RESERVED_NAME}'"
SKIP_FIELD_RULE: str = 'a Field Rule trigger names the location field'


def renamed(names: Any, old: str) -> Any:
    """
    A list of field names with the old name replaced by the reserved one; anything else as it was

    Args:
        names (Any): A stored list of field names
        old (str): The location field's old name

    Returns:
        Any: The list renamed, or the value unchanged when it is no list
    """
    if not isinstance(names, list):
        return names

    return [RESERVED_NAME if name == old else name for name in names]


def location_field_name(type_document: dict[str, Any]) -> tuple[str | None, str | None]:
    """
    The name of the Type's one location field - or why the Type is left as it is

    Args:
        type_document (dict[str, Any]): A stored Type

    Returns:
        tuple[str | None, str | None]: The old name and None, or None and the reason to skip the Type
    """
    fields: list[Any] = [field for field in type_document.get(FIELDS) or [] if isinstance(field, dict)]
    locations: list[dict[str, Any]] = [field for field in fields if field.get(KIND) == LOCATION_KIND]

    if len(locations) > 1:
        return None, SKIP_SEVERAL_LOCATIONS

    if any(field.get(NAME) == RESERVED_NAME for field in fields):
        return None, SKIP_RESERVED_TAKEN

    old: Any = locations[0].get(NAME) if locations else None

    if not isinstance(old, str) or not old:
        return None, SKIP_NO_NAME

    if sum(1 for field in fields if field.get(NAME) == old) > 1:
        return None, SKIP_NAME_SHARED

    return old, None


def renamed_type(type_document: dict[str, Any], old: str) -> dict[str, Any]:
    """
    The Type's fields and render_meta with the location field renamed - what the Type update writes

    Args:
        type_document (dict[str, Any]): The stored Type
        old (str): The location field's old name

    Returns:
        dict[str, Any]: The ``fields`` and the ``render_meta`` to store
    """
    fields: list[Any] = [
        {**field, NAME: RESERVED_NAME} if isinstance(field, dict) and field.get(NAME) == old else field
        for field in type_document.get(FIELDS) or []
    ]
    render_meta: dict[str, Any] = dict(type_document.get(RENDER_META) or {})

    if isinstance(render_meta.get(SECTIONS), list):
        render_meta[SECTIONS] = [
            {**section, FIELDS: renamed(section.get(FIELDS), old)} if isinstance(section, dict) else section
            for section in render_meta[SECTIONS]
        ]

    if isinstance(render_meta.get(SUMMARY), dict):
        render_meta[SUMMARY] = {**render_meta[SUMMARY], FIELDS: renamed(render_meta[SUMMARY].get(FIELDS), old)}

    for key in EXTERNALS:
        if isinstance(render_meta.get(key), list):
            render_meta[key] = [
                {**link, FIELDS: renamed(link.get(FIELDS), old)} if isinstance(link, dict) else link
                for link in render_meta[key]
            ]

    return {FIELDS: fields, RENDER_META: render_meta}


def renamed_conditions(node: Any, old: str) -> Any:
    """
    A report's condition tree with every rule comparing the old name comparing the reserved one

    Args:
        node (Any): A stored condition group or rule
        old (str): The location field's old name

    Returns:
        Any: The node renamed; anything that is no dict as it was
    """
    if not isinstance(node, dict):
        return node

    result: dict[str, Any] = dict(node)

    if result.get(CONDITION_FIELD) == old:
        result[CONDITION_FIELD] = RESERVED_NAME

    if isinstance(result.get(RULES), list):
        result[RULES] = [renamed_conditions(rule, old) for rule in result[RULES]]

    return result


def renamed_report_query(report_query: Any, old: str) -> Any:
    """
    A report's stored query with its match on the old field name matching the reserved one

    The query is stored as the text of a Mongo filter, each condition an ``$elemMatch`` on ``'name': '<field>'``; only
    that fragment is replaced, so a compared value that happens to equal the old name stays as it is

    Args:
        report_query (Any): The stored ``report_query`` - ``{'data': '<filter text>'}``
        old (str): The location field's old name

    Returns:
        Any: The query renamed; anything of another shape as it was
    """
    if not isinstance(report_query, dict) or not isinstance(report_query.get(QUERY_DATA), str):
        return report_query

    old_match: str = f'{NAME!r}: {old!r}'
    new_match: str = f'{NAME!r}: {RESERVED_NAME!r}'

    return {**report_query, QUERY_DATA: report_query[QUERY_DATA].replace(old_match, new_match)}


def renamed_report(report: dict[str, Any], old: str) -> dict[str, Any]:
    """
    What a report's rename changes - only the keys whose value differs, so a key the report does not store is not
    written

    Args:
        report (dict[str, Any]): A stored report of the Type
        old (str): The location field's old name

    Returns:
        dict[str, Any]: The changed keys and their new values; empty when the report does not name the field
    """
    candidates: dict[str, Any] = {
        SELECTED_FIELDS: renamed(report.get(SELECTED_FIELDS), old),
        CONDITIONS: renamed_conditions(report.get(CONDITIONS), old),
        REPORT_QUERY: renamed_report_query(report.get(REPORT_QUERY), old),
    }

    return {key: value for key, value in candidates.items() if value != report.get(key)}


def rule_names_field(rule: dict[str, Any], type_id: int, old: str) -> bool:
    """
    Whether a Field Rule applying to the Type names the old name in one of its triggers

    Args:
        rule (dict[str, Any]): A stored Field Rule
        type_id (int): The Type's public_id
        old (str): The location field's old name

    Returns:
        bool: True when renaming the field would leave the rule's trigger naming a field that is gone
    """
    types: Any = rule.get(RULE_TYPES)

    if types != ALL_TYPES and not (isinstance(types, list) and type_id in types):
        return False

    return any(
        isinstance(rule.get(trigger), dict) and isinstance(rule[trigger].get(CHANGED), list)
        and old in rule[trigger][CHANGED]
        for trigger in TRIGGERS
    )

# ---------------------------------------------- Update20261202 - CLASS ---------------------------------------------- #

class Update20261202(BaseDatabaseUpdate):
    """
    Renames every location field to ``dg_location`` - on the Type, its objects and its reports

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261202


    def description(self) -> str:
        return "Every location field is named dg_location"


    def start_update(self) -> None:
        """
        Renames the location field of every Type naming it otherwise, or warns why not, then bumps the version

        Raises:
            UpdaterException: If a read, a write or the version write fails
        """
        try:
            for type_document in list(self.dbm.get_collection(TYPES, self.db_name).find(MISNAMED_LOCATION)):
                type_id: Any = type_document.get(PUBLIC_ID)
                old, reason = location_field_name(type_document)
                reason = reason or self._conflict(type_id, old)

                if reason:
                    LOGGER.warning("[updater_20261202] The location field of Type ID:%s is not renamed to '%s': %s. "
                                   "The Type cannot be saved until it is fixed by hand", type_id, RESERVED_NAME, reason)
                    continue

                self._rename(type_document, old)

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err


    def _conflict(self, type_id: Any, old: str | None) -> str | None:
        """
        Why the rename would have to guess, read from the Type's objects and the Field Rules

        Args:
            type_id (Any): The Type's public_id
            old (str | None): The location field's old name; None when the Type is already skipped

        Returns:
            str | None: The reason to skip the Type, or None when it can be renamed
        """
        if old is None:
            return None

        objects: Any = self.dbm.get_collection(OBJECTS, self.db_name)

        # Both names on one object - one alone is an object the rename either has not reached or already renamed
        if objects.find_one({TYPE_ID: type_id, f'{FIELDS}.{NAME}': {'$all': [old, RESERVED_NAME]}}, {'_id': 1}):
            return SKIP_OBJECT_ROWS

        rules: Any = self.dbm.get_collection(FIELD_RULES, self.db_name).find({}, {'_id': 0})

        if any(rule_names_field(rule, type_id, old) for rule in rules):
            return SKIP_FIELD_RULE

        return None


    def _rename(self, type_document: dict[str, Any], old: str) -> None:
        """
        Renames the field on the Type's objects, its reports and - last - the Type

        Args:
            type_document (dict[str, Any]): The stored Type
            old (str): The location field's old name
        """
        type_id: Any = type_document.get(PUBLIC_ID)

        objects = self.dbm.get_collection(OBJECTS, self.db_name).update_many(
            {TYPE_ID: type_id, f'{FIELDS}.{NAME}': old},
            {'$set': {f'{FIELDS}.$[{ELEMENT}].{NAME}': RESERVED_NAME}},
            array_filters=[{f'{ELEMENT}.{NAME}': old}],
        )

        reports: Any = self.dbm.get_collection(REPORTS, self.db_name)
        renamed_reports: int = 0

        for report in list(reports.find({TYPE_ID: type_id})):
            changes: dict[str, Any] = renamed_report(report, old)

            if changes:
                reports.update_one({'_id': report['_id']}, {'$set': changes})
                renamed_reports += 1

        self.dbm.get_collection(TYPES, self.db_name).update_one(
            {PUBLIC_ID: type_id}, {'$set': renamed_type(type_document, old)},
        )

        LOGGER.info("[updater_20261202] The location field '%s' of Type ID:%s renamed to '%s' (%d object(s), "
                    "%d report(s))", old, type_id, RESERVED_NAME, objects.modified_count, renamed_reports)
