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
The one shape a date field's value is stored in: a datetime

A date reaches an object write as the extended-JSON wrapper ``{"$date": ...}`` (what an answer sends), as the text the
object form sends (``YYYY-MM-DD``), as another date text an import file carries, or already as a datetime. Every write
path - the REST create and update, the bulk update, the object import - stores it as a datetime, so a value sent back
unchanged is the stored value, whichever shape it travelled in. A text naming no date is left as it is - the value
rules judge it
"""
from datetime import datetime
from typing import Any

from cmdb.utils import coerce_mongo_datetime
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectFieldKey
from cmdb.models.type_model.field_type_enum import FieldType
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['DATE_FORMATS', 'store_date_value', 'stored_date']

# The date / datetime texts read, in this order, before ISO 8601
DATE_FORMATS: tuple[str, ...] = (
    '%Y/%m/%d', '%Y-%m-%d', '%Y.%m.%d', '%Y,%m,%d',
    '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d,%m,%Y',
    '%d.%m.%y %H:%M', '%d.%m.%y %H:%M:%S', '%y.%m.%d %H:%M', '%y.%m.%d %H:%M:%S',
    '%d.%m.%Y %H:%M', '%d.%m.%Y %H:%M:%S', '%Y.%m.%d %H:%M', '%Y.%m.%d %H:%M:%S',
    '%d-%m-%y %H:%M', '%d-%m-%y %H:%M:%S', '%y-%m-%d %H:%M', '%y-%m-%d %H:%M:%S',
    '%d-%m-%Y %H:%M', '%d-%m-%Y %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S',
)


def stored_date(value: Any) -> Any:
    """
    A date field's value as it is stored - a datetime where the value names a date, else the value as it is

    A naive datetime is UTC, as MongoDB stores it; ``YYYY-MM-DD`` is that day at midnight

    Args:
        value (Any): The value sent - a datetime, a ``{"$date": ...}`` wrapper or a date text

    Returns:
        Any: The datetime, or the value unchanged when it names no date (an empty value among them)
    """
    if isinstance(value, datetime):
        return value

    if isinstance(value, dict):
        coerced: datetime | None = coerce_mongo_datetime(value)

        return coerced if coerced is not None else value

    if not isinstance(value, str) or not value.strip():
        return value

    text: str = value.strip()

    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return value


def store_date_value(entry: dict[str, Any]) -> None:
    """
    Puts a field entry's value into its stored shape when the entry is a date field's - in place, once its ``type`` is
    the field's

    Args:
        entry (dict[str, Any]): A field entry - top-level or of a multi-data row - its ``type`` stamped
    """
    if entry.get(CmdbObjectFieldKey.TYPE.value) == FieldType.DATE.value and CmdbObjectFieldKey.VALUE.value in entry:
        entry[CmdbObjectFieldKey.VALUE.value] = stored_date(entry[CmdbObjectFieldKey.VALUE.value])
