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
The stored shape of a field entry's value, for every kind that has one: a date is a datetime
(``object_date_values``), an icon a PNG the server converted (``object_icon_values``); every other kind is stored as
sent
"""
from typing import Any

from cmdb.framework.object_date_values import store_date_value
from cmdb.framework.object_icon_values import store_icon_value
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['store_entry_value']


def store_entry_value(entry: dict[str, Any]) -> None:
    """
    Puts a field entry's value into its kind's stored shape, in place, once its ``type`` is the field's

    Args:
        entry (dict[str, Any]): A field entry - top-level or of a multi-data row - its ``type`` stamped
    """
    store_date_value(entry)
    store_icon_value(entry)
