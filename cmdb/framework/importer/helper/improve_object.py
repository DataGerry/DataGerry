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
Implementation of ImproveObject

Coerces raw imported values (from CSV/JSON) into the types the CMDB expects: booleans for the
``active`` property, ``datetime`` for date-typed fields, and ``str`` for text- and link-typed fields.
"""
import datetime
from logging import Logger, getLogger
from typing import Any

from cmdb.framework.object_date_values import stored_date

from cmdb.framework.importer.mapper.map_entry import MapEntry
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.field_type_enum import FieldType
# -------------------------------------------------------------------------------------------------------------------- #

LOGGER: Logger = getLogger(__name__)

# The field kinds whose imported values are stored as text - a number in a link column is judged as the text it reads
STRINGIFIED_KINDS: frozenset[str] = frozenset({FieldType.TEXT.value, FieldType.LINK.value})


# -------------------------------------------------------------------------------------------------------------------- #
#                                                 ImproveObject - CLASS                                                #
# -------------------------------------------------------------------------------------------------------------------- #
class ImproveObject:
    """
    Coerces the raw values of a single imported entry into the types expected by the CMDB
    """

    def __init__(
            self,
            entry: dict[int | str, Any],
            field_entries: list[MapEntry],
            possible_fields: list[dict[str, Any]],
        ) -> None:
        """
        Initializes the ImproveObject

        Args:
            entry (dict[int | str, Any]): The raw imported entry, keyed by CSV column index (int) or by
                source field name (str)
            field_entries (list[MapEntry]): Mappings for object fields
            possible_fields (list[dict[str, Any]]): The target type's field definitions (each with 'name'/'type')
        """
        self.entry = entry
        self.field_entries = field_entries
        self.possible_fields = possible_fields


    def improve_entry(self) -> dict[int | str, Any]:
        """
        Converts the entry's field values to their appropriate types

        Date-typed fields are parsed into ``datetime`` objects and text- and link-typed fields are stringified when
        not already strings - except an absent value, which stays absent rather than becoming the text
        'None'. Boolean coercion (for ``active`` and checkbox fields) is done by the import validator
        (``parse_import_bool``), not here.

        Returns:
            dict[int | str, Any]: The same entry, with improved values
        """
        for entry_field in self.field_entries:
            matching_field = next(
                (field for field in self.possible_fields
                 if field[FieldKey.NAME.value] == entry_field.get_name()),
                None,
            )

            if not matching_field:
                continue

            value = self.entry.get(entry_field.get_value())
            field_type = matching_field[FieldKey.TYPE.value]

            if field_type == FieldType.DATE.value:
                self.entry[entry_field.get_value()] = self.improve_date(value)
            elif field_type in STRINGIFIED_KINDS and value is not None and not isinstance(value, str):
                # An absent value stays absent: stringifying it would store the literal text 'None'
                self.entry[entry_field.get_value()] = str(value)

        return self.entry


    @staticmethod
    def improve_date(value: Any) -> datetime.datetime | Any:
        """
        Converts various date representations into a ``datetime`` object

        Accepts a Mongo extended-JSON dict (``{'$date': <epoch_millis>}``, interpreted as UTC) or a
        string in one of the supported formats. Any unrecognised value is returned unchanged.

        Args:
            value (Any): The date value to convert (a ``{'$date': ...}`` dict or a date string)

        Returns:
            datetime.datetime | Any: The parsed datetime if successful, otherwise the original value
        """
        # One rule for every write path: the import stores a date as the REST write does (``object_date_values``)
        return stored_date(value)
