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
Formats, PNG chunks and messages of the icon field values (``cmdb.framework.object_icon_values``)

The size limits are the CmdbType's (``cmdb.models.type_model.type_constants``: ``ICON_MAX_SIDE``, ``ICON_MAX_BYTES``,
``ICON_MAX_UPLOAD_BYTES``, ``ICON_MAX_SOURCE_PIXELS``)
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

# What stands for an icon's image where only text goes: a text export (CSV, XLSX, XML), a webhook payload. The JSON
# export carries the image itself, so it imports back
ICON_TEXT_PLACEHOLDER: str = '[icon]'

# The prefix of every stored icon: the value is a PNG the server produced, base64-encoded
STORED_ICON_PREFIX: str = 'data:image/png;base64,'

# An upload: ``data:<any image media type>;base64,<data>`` - the media type is not trusted, the bytes are read
UPLOAD_DATA_URI_PATTERN: str = r'data:image/[A-Za-z0-9.+-]+;base64,([A-Za-z0-9+/]*={0,2})'

# The image formats an upload may be in, as Pillow names them - SVG is none of them (it can carry script)
ACCEPTED_ICON_FORMATS: tuple[str, ...] = ('PNG', 'JPEG', 'GIF', 'WEBP', 'ICO')

# The colours a converted icon over the byte limit is reduced to before it is refused
REDUCED_ICON_COLOURS: int = 256

# The PNG file signature, and the length of a chunk's length, type and checksum fields
PNG_SIGNATURE: bytes = b'\x89PNG\r\n\x1a\n'
PNG_CHUNK_LENGTH_BYTES: int = 4
PNG_CHUNK_TYPE_BYTES: int = 4
PNG_CHUNK_CRC_BYTES: int = 4

# The chunks a stored icon may hold - image data only: no text, no EXIF, no colour profile, no timestamp
STORED_ICON_CHUNKS: frozenset[bytes] = frozenset({b'IHDR', b'PLTE', b'tRNS', b'IDAT', b'IEND'})

# The pixel mode an upload is converted through - colour plus transparency
ICON_CONVERSION_MODE: str = 'RGBA'


class IconProblem(BaseStrEnum):
    """
    Why a value is no icon, worded to follow "Value of field 'x' ..."
    """
    NOT_TEXT = 'must be an image sent as text (data:image/...;base64,...)'
    NOT_A_DATA_URI = 'must be an image sent as a data URI (data:image/...;base64,...)'
    TOO_LARGE_UPLOAD = 'is too large to upload as an icon (at most {max_bytes} bytes before conversion)'
    NOT_AN_IMAGE = 'is no readable image - PNG, JPEG, GIF, WebP or ICO (SVG is not accepted)'
    TOO_MANY_PIXELS = 'is too large an image ({width} x {height} pixels; at most {max_pixels} pixels)'
    TOO_LARGE_ICON = 'is still over {max_bytes} bytes after conversion to a {max_side} pixel PNG - use a simpler image'
    NOT_CONVERTED = 'is no icon the server converted - send the image to be converted'
