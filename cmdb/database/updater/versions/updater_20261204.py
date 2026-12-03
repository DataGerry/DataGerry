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
Database update 20261204: every stored date field value is a datetime

The object form sent a date as the text ``YYYY-MM-DD`` and the REST write stored it as it came, while the object
import, the Field Rules and an API client sending ``{"$date": ...}`` stored a datetime - one field, two shapes. Every
write now stores a datetime; this update converts the date texts stored before, so a value sent back unchanged is the
stored one. A text naming no date is left as it is.

Per object holding a date row with a text value - top level or in a multi-data row - one ``$set`` of its converted
lists, sent in unordered batches of ``BATCH_SIZE``.

Re-run safe: an object is selected only while a date row holds a text, and a converted value is a datetime; a text
naming no date stays a text and is converted to nothing again. A database without such an object - a fresh one
included - gets only the version stamp
"""
from datetime import datetime
from logging import Logger, getLogger
from typing import Any

from pymongo import UpdateOne

from cmdb.database.updater.base_database_update import BaseDatabaseUpdate

from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The literals of this migration are frozen: it must keep meaning what it meant when it shipped
OBJECTS: str = 'framework.objects'
# The converted objects written per round trip
BATCH_SIZE: int = 1000
FIELDS: str = 'fields'
SECTIONS: str = 'multi_data_sections'
ROWS: str = 'values'
DATA: str = 'data'
KIND: str = 'type'
VALUE: str = 'value'
DATE_KIND: str = 'date'
DATE_FORMATS: tuple[str, ...] = (
    '%Y/%m/%d', '%Y-%m-%d', '%Y.%m.%d', '%Y,%m,%d',
    '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d,%m,%Y',
    '%d.%m.%y %H:%M', '%d.%m.%y %H:%M:%S', '%y.%m.%d %H:%M', '%y.%m.%d %H:%M:%S',
    '%d.%m.%Y %H:%M', '%d.%m.%Y %H:%M:%S', '%Y.%m.%d %H:%M', '%Y.%m.%d %H:%M:%S',
    '%d-%m-%y %H:%M', '%d-%m-%y %H:%M:%S', '%y-%m-%d %H:%M', '%y-%m-%d %H:%M:%S',
    '%d-%m-%Y %H:%M', '%d-%m-%Y %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S',
)
TEXT_DATE_ROW: dict[str, Any] = {'$elemMatch': {KIND: DATE_KIND, VALUE: {'$type': 'string'}}}
HOLDING_TEXT_DATES: dict[str, Any] = {'$or': [{FIELDS: TEXT_DATE_ROW},
                                              {f'{SECTIONS}.{ROWS}.{DATA}': TEXT_DATE_ROW}]}


def date_of(text: str) -> datetime | None:
    """
    The datetime a date text names - the formats in order, then ISO 8601

    Args:
        text (str): The stored text

    Returns:
        datetime | None: The datetime; None for a text naming no date
    """
    stripped: str = text.strip()

    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(stripped, date_format)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(stripped) if stripped else None
    except ValueError:
        return None


def converted_entries(entries: Any) -> tuple[Any, bool]:
    """
    Field entries with every date text converted

    Args:
        entries (Any): A stored list of field entries

    Returns:
        tuple[Any, bool]: The entries, and whether any changed
    """
    if not isinstance(entries, list):
        return entries, False

    changed: bool = False
    result: list[Any] = []

    for entry in entries:
        if isinstance(entry, dict) and entry.get(KIND) == DATE_KIND and isinstance(entry.get(VALUE), str):
            parsed: datetime | None = date_of(entry[VALUE])

            if parsed is not None:
                entry = {**entry, VALUE: parsed}
                changed = True

        result.append(entry)

    return result, changed


def converted_object(document: dict[str, Any]) -> dict[str, Any]:
    """
    What one object's conversion writes - its field list and its multi-data sections, the ones that changed

    Args:
        document (dict[str, Any]): The stored object

    Returns:
        dict[str, Any]: The keys to set; empty when no date text converts
    """
    changes: dict[str, Any] = {}
    fields, fields_changed = converted_entries(document.get(FIELDS))

    if fields_changed:
        changes[FIELDS] = fields

    sections: Any = document.get(SECTIONS)

    if isinstance(sections, list):
        sections_changed: bool = False
        new_sections: list[Any] = []

        for section in sections:
            if isinstance(section, dict) and isinstance(section.get(ROWS), list):
                rows: list[Any] = []

                for row in section[ROWS]:
                    data, row_changed = converted_entries(row.get(DATA)) if isinstance(row, dict) else (None, False)
                    rows.append({**row, DATA: data} if row_changed else row)
                    sections_changed = sections_changed or row_changed

                section = {**section, ROWS: rows}

            new_sections.append(section)

        if sections_changed:
            changes[SECTIONS] = new_sections

    return changes

# ---------------------------------------------- Update20261204 - CLASS ---------------------------------------------- #

class Update20261204(BaseDatabaseUpdate):
    """
    Converts every stored date field text into the datetime it names

    Extends: BaseDatabaseUpdate
    """
    def creation_date(self) -> int:
        return 20261204


    def description(self) -> str:
        return "Every stored date field value is a datetime"


    def start_update(self) -> None:
        """
        Converts the date texts of every object holding one, then bumps the version

        Raises:
            UpdaterException: If a read or a write fails, or the version cannot be written
        """
        try:
            objects: Any = self.dbm.get_collection(OBJECTS, self.db_name)
            converted: int = 0
            batch: list[UpdateOne] = []

            for document in objects.find(HOLDING_TEXT_DATES, {FIELDS: 1, SECTIONS: 1}):
                changes: dict[str, Any] = converted_object(document)

                if changes:
                    batch.append(UpdateOne({'_id': document['_id']}, {'$set': changes}))
                    converted += 1

                if len(batch) == BATCH_SIZE:
                    objects.bulk_write(batch, ordered=False)
                    batch = []

            if batch:
                objects.bulk_write(batch, ordered=False)

            if converted:
                LOGGER.info("[updater_20261204] Converted the date texts of %d object(s)", converted)

            self.increase_updater_version(self.creation_date())
        except Exception as err:
            raise UpdaterException(err) from err
