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
Enumeration of all available FieldTypes for CmdbTypes
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

class FieldType(BaseStrEnum):
    """
    Enumeration of field types in CmdbTypes

    PERSON is the person selector: its value is the public_id of an object whose type carries the PERSON or
    PERSON_GROUP marker - one id or None, or a list of ids, as the field's ``selectable`` / ``multiple`` settings say

    LINK is a web address the client shows as a clickable link: one http or https URL (``cmdb.utils.url_problem``)

    ICON is a small uploaded image, stored inline as a PNG data URI the server produced
    (``cmdb.framework.object_icon_values``)
    """
    TEXT = 'text'
    NUMBER = 'number'
    PASSWORD = 'password'
    TEXTAREA = 'textarea'
    CHECKBOX = 'checkbox'
    RADIO = 'radio'
    SELECT = 'select'
    DATE = 'date'
    REFERENCE = 'ref'
    LOCATION = 'location'
    REF_SECTION = 'ref-section-field'
    PERSON = 'person'
    LINK = 'link'
    ICON = 'icon'
