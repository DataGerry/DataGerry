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
The one shape an icon field's value is stored in: a small PNG the server produced, as a data URI

An icon reaches a write as ``data:image/<type>;base64,<data>`` - any image media type, which is not trusted. The
bytes are read by Pillow, restricted to PNG, JPEG, GIF, WebP and ICO (``ACCEPTED_ICON_FORMATS`` - never SVG, which
can carry script); an image declaring more than ``ICON_MAX_SOURCE_PIXELS`` is refused from its header, before it is
decoded. The first frame (of a GIF or WebP; the largest image of an ICO) is scaled down to ``ICON_MAX_SIDE`` and
written as PNG without any metadata - no EXIF, no colour profile, no text - and reduced to 256 colours when it is
still over ``ICON_MAX_BYTES``, else refused. The stored value is ``data:image/png;base64,<that PNG>``.

**A stored icon is kept as it is.** A value that already is one - a PNG holding only image chunks
(``STORED_ICON_CHUNKS``) within the limits - is not converted again, so a value sent back unchanged is the stored
value byte for byte. Every write path converts the same way: the REST create and update, the object import, a Type's
and a section template's default
"""
import base64
import binascii
import io
import re
import struct
from typing import Any

from PIL import Image

from cmdb.framework.object_icon_constants import (
    ACCEPTED_ICON_FORMATS,
    ICON_CONVERSION_MODE,
    ICON_TEXT_PLACEHOLDER,
    PNG_CHUNK_CRC_BYTES,
    PNG_CHUNK_LENGTH_BYTES,
    PNG_CHUNK_TYPE_BYTES,
    PNG_SIGNATURE,
    REDUCED_ICON_COLOURS,
    STORED_ICON_CHUNKS,
    STORED_ICON_PREFIX,
    UPLOAD_DATA_URI_PATTERN,
    IconProblem,
)
from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectFieldKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.type_model.field_type_enum import FieldType
from cmdb.models.type_model.type_constants import (
    ICON_MAX_BYTES,
    ICON_MAX_SIDE,
    ICON_MAX_SOURCE_PIXELS,
    ICON_MAX_UPLOAD_BYTES,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'icon_problem', 'icon_text_value', 'is_stored_icon', 'store_icon_defaults', 'store_icon_value', 'stored_icon',
    'without_icon_data',
]

# What Pillow raises for bytes it cannot read as an image of the accepted formats
_UNREADABLE: tuple[type[Exception], ...] = (OSError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError)

# The base64 characters per decoded byte, for the size check before decoding
_BASE64_CHARS_PER_BYTE: float = 4 / 3


def stored_icon(value: Any) -> tuple[Any, str | None]:
    """
    An icon field's value as it is stored - an upload converted, a stored icon kept

    Args:
        value (Any): The value sent

    Returns:
        tuple[Any, str | None]: The value to store and None; or the value unchanged and why it is no icon. A value
            holding nothing (None, ``''``) is kept with no problem - whether one is needed is the required rule's
    """
    if value is None or value == '' or is_stored_icon(value):
        return value, None

    png, problem = _upload_png(value)

    if png is None:
        return value, problem

    return STORED_ICON_PREFIX + base64.b64encode(png).decode('ascii'), None


def icon_problem(value: Any) -> str | None:
    """
    Why a value cannot be stored in an icon field as it is

    A convertible upload is still refused here (``NOT_CONVERTED``): every write path converts before the value rules
    judge, so one that reaches them unconverted came past the conversion

    Args:
        value (Any): The value a write would store

    Returns:
        str | None: The problem, worded to follow "Value of field 'x' ..."; None for a stored icon
    """
    if is_stored_icon(value):
        return None

    _, problem = _upload_png(value)

    return problem or IconProblem.NOT_CONVERTED.value


def store_icon_value(entry: dict[str, Any]) -> None:
    """
    Puts a field entry's value into its stored shape when the entry is an icon field's - in place, once its ``type``
    is the field's; a value that cannot be converted is left for the value rules to refuse

    Args:
        entry (dict[str, Any]): A field entry - top-level or of a multi-data row - its ``type`` stamped
    """
    if entry.get(CmdbObjectFieldKey.TYPE.value) == FieldType.ICON.value and CmdbObjectFieldKey.VALUE.value in entry:
        entry[CmdbObjectFieldKey.VALUE.value] = stored_icon(entry[CmdbObjectFieldKey.VALUE.value])[0]


def store_icon_defaults(fields: list[Any] | None) -> None:
    """
    Puts every icon field's declared default into its stored shape, in place - a Type's or a section template's
    fields, before their defaults are judged

    Args:
        fields (list[Any] | None): The field definitions; an entry that is no dictionary is skipped
    """
    for field in fields or []:
        if isinstance(field, dict) and field.get(FieldKey.TYPE.value) == FieldType.ICON.value \
                and FieldKey.VALUE.value in field:
            field[FieldKey.VALUE.value] = stored_icon(field[FieldKey.VALUE.value])[0]


def icon_text_value(entry: dict[str, Any]) -> Any:
    """
    A field entry's value where only text goes - an icon's as ``ICON_TEXT_PLACEHOLDER`` (empty when it holds none),
    every other value as it is

    Args:
        entry (dict[str, Any]): A field entry - top-level, rendered or of a multi-data row - carrying its ``type``

    Returns:
        Any: The value to write
    """
    value: Any = entry.get(CmdbObjectFieldKey.VALUE.value)

    if entry.get(CmdbObjectFieldKey.TYPE.value) != FieldType.ICON.value:
        return value

    return ICON_TEXT_PLACEHOLDER if value not in (None, '') else ''


def without_icon_data(document: Any) -> Any:
    """
    A copy of a document with every icon's image replaced by ``ICON_TEXT_PLACEHOLDER`` - for what leaves the
    installation as text (a webhook payload)

    An icon is any mapping whose ``type`` is ``FieldType.ICON`` and that holds a value: a field entry, a multi-data
    row entry, a change entry; an empty one stays empty. The rest is copied as it is

    Args:
        document (Any): An object, a diff, a payload - any nesting of mappings and lists

    Returns:
        Any: The copy; the document itself is not changed
    """
    if isinstance(document, list):
        return [without_icon_data(item) for item in document]

    if not isinstance(document, dict):
        return document

    copy: dict[Any, Any] = {key: without_icon_data(value) for key, value in document.items()}

    if copy.get(CmdbObjectFieldKey.TYPE.value) == FieldType.ICON.value \
            and copy.get(CmdbObjectFieldKey.VALUE.value) not in (None, ''):
        copy[CmdbObjectFieldKey.VALUE.value] = ICON_TEXT_PLACEHOLDER

    return copy


def is_stored_icon(value: Any) -> bool:
    """
    Whether a value is a stored icon: the PNG prefix, a PNG holding image chunks only, within the side and byte limits

    Args:
        value (Any): The value

    Returns:
        bool: True for a value the conversion produced (or one exactly like it)
    """
    if not isinstance(value, str) or not value.startswith(STORED_ICON_PREFIX):
        return False

    try:
        png: bytes = base64.b64decode(value[len(STORED_ICON_PREFIX):], validate=True)
    except binascii.Error:
        return False

    if len(png) > ICON_MAX_BYTES or not _holds_image_chunks_only(png):
        return False

    try:
        with Image.open(io.BytesIO(png), formats=('PNG',)) as image:
            width, height = image.size
            image.verify()
    except _UNREADABLE:
        return False

    return max(width, height) <= ICON_MAX_SIDE


def _holds_image_chunks_only(png: bytes) -> bool:
    """
    Whether a PNG's chunks are all image data - no text, EXIF, colour profile or any other

    Args:
        png (bytes): The file

    Returns:
        bool: True when it starts with the PNG signature and every chunk is one of ``STORED_ICON_CHUNKS``, the last
            ending the file
    """
    if not png.startswith(PNG_SIGNATURE):
        return False

    position: int = len(PNG_SIGNATURE)
    header_bytes: int = PNG_CHUNK_LENGTH_BYTES + PNG_CHUNK_TYPE_BYTES

    while position + header_bytes <= len(png):
        length: int = struct.unpack('>I', png[position:position + PNG_CHUNK_LENGTH_BYTES])[0]
        chunk_type: bytes = png[position + PNG_CHUNK_LENGTH_BYTES:position + header_bytes]

        if chunk_type not in STORED_ICON_CHUNKS:
            return False

        position += header_bytes + length + PNG_CHUNK_CRC_BYTES

    return position == len(png)


def _upload_png(value: Any) -> tuple[bytes | None, str | None]:
    """
    Reads an uploaded image and converts it to the stored PNG

    Args:
        value (Any): The value sent

    Returns:
        tuple[bytes | None, str | None]: The PNG and None, or None and why the value is no icon
    """
    if not isinstance(value, str):
        return None, IconProblem.NOT_TEXT.value

    match: re.Match[str] | None = re.fullmatch(UPLOAD_DATA_URI_PATTERN, value)

    if match is None:
        return None, IconProblem.NOT_A_DATA_URI.value

    if len(match.group(1)) > ICON_MAX_UPLOAD_BYTES * _BASE64_CHARS_PER_BYTE + PNG_CHUNK_LENGTH_BYTES:
        return None, IconProblem.TOO_LARGE_UPLOAD.value.format(max_bytes=ICON_MAX_UPLOAD_BYTES)

    try:
        raw: bytes = base64.b64decode(match.group(1), validate=True)
    except binascii.Error:
        return None, IconProblem.NOT_A_DATA_URI.value

    if len(raw) > ICON_MAX_UPLOAD_BYTES:
        return None, IconProblem.TOO_LARGE_UPLOAD.value.format(max_bytes=ICON_MAX_UPLOAD_BYTES)

    return _converted_png(raw)


def _converted_png(raw: bytes) -> tuple[bytes | None, str | None]:
    """
    Converts image bytes to the stored PNG: first frame, scaled down, no metadata, reduced when still too large

    Args:
        raw (bytes): The uploaded image

    Returns:
        tuple[bytes | None, str | None]: The PNG and None, or None and why the bytes make no icon
    """
    try:
        with Image.open(io.BytesIO(raw), formats=ACCEPTED_ICON_FORMATS) as image:
            width, height = image.size

            if width * height > ICON_MAX_SOURCE_PIXELS:
                return None, IconProblem.TOO_MANY_PIXELS.value.format(width=width, height=height,
                                                                      max_pixels=ICON_MAX_SOURCE_PIXELS)

            converted: Image.Image = image.convert(ICON_CONVERSION_MODE)
    except _UNREADABLE:
        return None, IconProblem.NOT_AN_IMAGE.value

    converted.thumbnail((ICON_MAX_SIDE, ICON_MAX_SIDE), Image.Resampling.LANCZOS)
    png: bytes = _png_bytes(converted)

    if len(png) > ICON_MAX_BYTES:
        png = _png_bytes(converted.quantize(colors=REDUCED_ICON_COLOURS, method=Image.Quantize.FASTOCTREE))

    if len(png) > ICON_MAX_BYTES:
        return None, IconProblem.TOO_LARGE_ICON.value.format(max_bytes=ICON_MAX_BYTES, max_side=ICON_MAX_SIDE)

    return png, None


def _png_bytes(image: Image.Image) -> bytes:
    """
    Writes an image as PNG without any of its metadata

    Args:
        image (Image.Image): The converted image

    Returns:
        bytes: The PNG file
    """
    image.info.clear()
    buffer: io.BytesIO = io.BytesIO()
    image.save(buffer, format='PNG', optimize=True)

    return buffer.getvalue()
