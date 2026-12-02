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
Unit tests for cmdb.framework.object_stored_values - one call puts a date and an icon into their stored shape
"""
import base64
import io
from datetime import datetime
from typing import Any

from PIL import Image

from cmdb.framework.object_icon_values import is_stored_icon
from cmdb.framework.object_stored_values import store_entry_value
# -------------------------------------------------------------------------------------------------------------------- #


def _jpeg_upload() -> str:
    """An icon upload"""
    buffer = io.BytesIO()
    Image.new('RGB', (8, 8)).save(buffer, format='JPEG')

    return 'data:image/jpeg;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def test_a_date_and_an_icon_are_stored_and_a_text_is_kept() -> None:
    """By the entry's stamped type"""
    date: dict[str, Any] = {'name': 'd', 'type': 'date', 'value': '2026-12-02'}
    icon: dict[str, Any] = {'name': 'i', 'type': 'icon', 'value': _jpeg_upload()}
    text: dict[str, Any] = {'name': 't', 'type': 'text', 'value': '2026-12-02'}

    for entry in (date, icon, text):
        store_entry_value(entry)

    assert date['value'] == datetime(2026, 12, 2)
    assert is_stored_icon(icon['value'])
    assert text['value'] == '2026-12-02'
