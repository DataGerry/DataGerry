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
Unit tests for cmdb.framework.object_icon_values

An upload is read by Pillow from its bytes (never its media type), restricted to PNG, JPEG, GIF, WebP and ICO; an image
declaring too many pixels is refused from its header; the first frame is scaled down and written as PNG without
metadata, reduced to 256 colours when still too large, else refused. A stored icon is kept byte for byte; one carrying
any non-image chunk is converted again. The text forms: ``[icon]`` where only text goes, a payload copy without images
"""
import base64
import io
import zlib
import struct
from typing import Any

import pytest
from PIL import Image, PngImagePlugin

from cmdb.framework import object_icon_values
from cmdb.framework.object_icon_constants import ICON_TEXT_PLACEHOLDER, STORED_ICON_PREFIX, IconProblem
from cmdb.framework.object_icon_values import (
    icon_problem,
    icon_text_value,
    is_stored_icon,
    store_icon_defaults,
    store_icon_value,
    stored_icon,
    without_icon_data,
)
from cmdb.models.type_model import ICON_MAX_SIDE, ICON_MAX_SOURCE_PIXELS, ICON_MAX_UPLOAD_BYTES
# -------------------------------------------------------------------------------------------------------------------- #

RED: tuple[int, int, int] = (255, 0, 0)
GREEN: tuple[int, int, int] = (0, 255, 0)
SVG_WITH_SCRIPT: bytes = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"><rect width="9" height="9"/></svg>'
PIXEL: tuple[int, int] = (1, 1)


def _upload(raw: bytes, media_type: str = 'image/png') -> str:
    """A data URI as the client sends it"""
    return f'data:{media_type};base64,' + base64.b64encode(raw).decode('ascii')


def _image_bytes(image: Image.Image, image_format: str, **options: Any) -> bytes:
    """An image file"""
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **options)

    return buffer.getvalue()


def _stored_png(value: str) -> bytes:
    """The PNG behind a stored icon"""
    assert value.startswith(STORED_ICON_PREFIX)

    return base64.b64decode(value[len(STORED_ICON_PREFIX):])


def _opened(value: str) -> Image.Image:
    """The stored icon, opened"""
    return Image.open(io.BytesIO(_stored_png(value)))


def _chunk(chunk_type: bytes, data: bytes) -> bytes:
    """One PNG chunk"""
    return struct.pack('>I', len(data)) + chunk_type + data + struct.pack('>I', zlib.crc32(chunk_type + data))


class TestConversion:
    """What an upload becomes"""

    @pytest.mark.parametrize(('image_format', 'mode'), [
        ('PNG', 'RGBA'), ('JPEG', 'RGB'), ('GIF', 'P'), ('WEBP', 'RGBA'), ('ICO', 'RGBA'),
    ])
    def test_every_accepted_format_becomes_a_stored_png(self, image_format: str, mode: str) -> None:
        """Scaled down to the side limit, the aspect kept, PNG"""
        raw: bytes = _image_bytes(Image.new(mode, (256, 128)), image_format)
        value, problem = stored_icon(_upload(raw, 'image/anything'))

        assert problem is None and is_stored_icon(value)
        assert _opened(value).format == 'PNG'
        assert max(_opened(value).size) <= ICON_MAX_SIDE

    def test_a_large_image_is_scaled_down_not_refused(self) -> None:
        """The longest side becomes the limit"""
        value, _ = stored_icon(_upload(_image_bytes(Image.new('RGB', (1000, 500), RED), 'PNG')))

        assert _opened(value).size == (ICON_MAX_SIDE, ICON_MAX_SIDE // 2)

    def test_a_small_image_keeps_its_size(self) -> None:
        """Never scaled up"""
        value, _ = stored_icon(_upload(_image_bytes(Image.new('RGB', (16, 16), RED), 'PNG')))

        assert _opened(value).size == (16, 16)

    def test_the_metadata_is_dropped(self) -> None:
        """EXIF, a text chunk, a colour profile: none survives"""
        info = PngImagePlugin.PngInfo()
        info.add_text('Author', 'someone@example.com')
        raw: bytes = _image_bytes(Image.new('RGB', (32, 32), RED), 'PNG', pnginfo=info, exif=b'Exif\x00\x00GPS',
                                  icc_profile=b'profile')
        value, _ = stored_icon(_upload(raw))

        assert b'someone' not in _stored_png(value) and b'GPS' not in _stored_png(value)
        assert _opened(value).info == {}

    def test_an_animated_gif_keeps_its_first_frame(self) -> None:
        """The other frames are dropped"""
        frames = [Image.new('RGB', (32, 32), colour) for colour in (RED, GREEN)]
        raw: bytes = _image_bytes(frames[0], 'GIF', save_all=True, append_images=frames[1:])
        value, _ = stored_icon(_upload(raw, 'image/gif'))

        assert _opened(value).convert('RGB').getpixel(PIXEL) == RED
        assert getattr(_opened(value), 'n_frames', 1) == 1

    def test_transparency_is_kept(self) -> None:
        """Converted through RGBA"""
        value, _ = stored_icon(_upload(_image_bytes(Image.new('RGBA', (8, 8), (0, 0, 0, 0)), 'PNG')))

        assert _opened(value).convert('RGBA').getpixel(PIXEL)[3] == 0


class TestRefusal:
    """Why an upload makes no icon"""

    @pytest.mark.parametrize(('value', 'problem'), [
        (42, IconProblem.NOT_TEXT.value),
        (['data:image/png;base64,'], IconProblem.NOT_TEXT.value),
        ('https://example.com/logo.png', IconProblem.NOT_A_DATA_URI.value),
        ('data:text/html;base64,PGI+', IconProblem.NOT_A_DATA_URI.value),
        ('data:image/png;base64,not base64!', IconProblem.NOT_A_DATA_URI.value),
        ('data:image/png;base64,abc', IconProblem.NOT_A_DATA_URI.value),
    ], ids=['number', 'list', 'url', 'html-media-type', 'not-base64', 'bad-padding'])
    def test_a_value_that_is_no_data_uri(self, value: Any, problem: str) -> None:
        """Refused before anything is decoded"""
        assert stored_icon(value) == (value, problem)

    @pytest.mark.parametrize('raw', [SVG_WITH_SCRIPT, b'plain text', b'GIF89a broken', b'\x89PNG\r\n\x1a\nbroken'],
                             ids=['svg', 'text', 'broken-gif', 'broken-png'])
    def test_bytes_that_are_no_accepted_image(self, raw: bytes) -> None:
        """Whatever the media type says"""
        assert stored_icon(_upload(raw, 'image/png'))[1] == IconProblem.NOT_AN_IMAGE.value

    def test_a_format_pillow_reads_but_an_icon_may_not_be(self) -> None:
        """A BMP is an image, not an accepted one"""
        assert stored_icon(_upload(_image_bytes(Image.new('RGB', (8, 8)), 'BMP')))[1] == \
            IconProblem.NOT_AN_IMAGE.value

    def test_too_many_pixels_are_refused_from_the_header(self) -> None:
        """A tiny file declaring a huge image never reaches memory"""
        side: int = 4097
        raw: bytes = _image_bytes(Image.new('1', (side, side)), 'PNG')

        assert len(raw) < 100_000
        assert stored_icon(_upload(raw))[1] == IconProblem.TOO_MANY_PIXELS.value.format(
            width=side, height=side, max_pixels=ICON_MAX_SOURCE_PIXELS)

    def test_an_oversized_upload_is_refused_before_decoding(self) -> None:
        """Counted on the base64 text"""
        value: str = 'data:image/png;base64,' + 'A' * (ICON_MAX_UPLOAD_BYTES * 2)

        assert stored_icon(value)[1] == IconProblem.TOO_LARGE_UPLOAD.value.format(max_bytes=ICON_MAX_UPLOAD_BYTES)

    def test_an_upload_a_byte_over_the_limit_is_refused_after_decoding(self) -> None:
        """The text check lets a few bytes over through; the decoded size is checked again"""
        assert stored_icon(_upload(b'\x00' * (ICON_MAX_UPLOAD_BYTES + 1)))[1] == \
            IconProblem.TOO_LARGE_UPLOAD.value.format(max_bytes=ICON_MAX_UPLOAD_BYTES)

    def test_an_icon_still_too_large_after_reducing_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Reduced to 256 colours first - with a tiny byte limit even that is too much"""
        monkeypatch.setattr(object_icon_values, 'ICON_MAX_BYTES', 10)

        assert stored_icon(_upload(_image_bytes(Image.new('RGB', (64, 64), RED), 'PNG')))[1] == \
            IconProblem.TOO_LARGE_ICON.value.format(max_bytes=10, max_side=ICON_MAX_SIDE)

    def test_a_noisy_image_is_reduced_to_fit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Over the limit in full colour, under it in 256 colours"""
        noise: Image.Image = Image.effect_noise((ICON_MAX_SIDE, ICON_MAX_SIDE), 100).convert('RGB')
        full: bytes = _image_bytes(noise.convert('RGBA'), 'PNG', optimize=True)
        monkeypatch.setattr(object_icon_values, 'ICON_MAX_BYTES', len(full) - 1)

        info = PngImagePlugin.PngInfo()
        info.add_text('Comment', 'forces the conversion')
        value, problem = stored_icon(_upload(_image_bytes(noise, 'PNG', pnginfo=info)))

        assert problem is None
        assert _opened(value).mode == 'P'

    @pytest.mark.parametrize('value', [None, ''], ids=['none', 'empty'])
    def test_no_value_is_no_problem(self, value: Any) -> None:
        """Whether one is needed is the required rule's question"""
        assert stored_icon(value) == (value, None)


class TestTheStoredIcon:
    """A stored icon is kept as it is - an image with anything else is converted again"""

    def test_a_stored_icon_is_kept_byte_for_byte(self) -> None:
        """Sent back unchanged, it is the stored value"""
        value, _ = stored_icon(_upload(_image_bytes(Image.new('RGBA', (300, 300), RED), 'PNG')))

        assert stored_icon(value) == (value, None)

    def test_a_png_with_a_text_chunk_is_no_stored_icon(self) -> None:
        """Sent with the stored prefix, but carrying a text chunk: converted, the chunk gone"""
        info = PngImagePlugin.PngInfo()
        info.add_text('Comment', 'hidden')
        sneaked: str = _upload(_image_bytes(Image.new('RGBA', (8, 8), RED), 'PNG', pnginfo=info))

        assert not is_stored_icon(sneaked)
        assert b'hidden' not in _stored_png(stored_icon(sneaked)[0])

    def test_a_png_over_the_side_limit_is_no_stored_icon(self) -> None:
        """Clean chunks, too large: converted"""
        large: str = _upload(_image_bytes(Image.new('RGBA', (ICON_MAX_SIDE + 1, 1), RED), 'PNG'))

        assert not is_stored_icon(large)
        assert _opened(stored_icon(large)[0]).size[0] == ICON_MAX_SIDE

    @pytest.mark.parametrize('value', [
        STORED_ICON_PREFIX + '!!', STORED_ICON_PREFIX + base64.b64encode(b'\x89PNG\r\n\x1a\n').decode(),
        STORED_ICON_PREFIX + base64.b64encode(b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', b'x')).decode(), None, 5,
    ], ids=['not-base64', 'signature-only', 'broken-header', 'none', 'number'])
    def test_what_is_no_stored_icon(self, value: Any) -> None:
        """Only a readable clean PNG"""
        assert not is_stored_icon(value)

    def test_a_chunk_running_past_the_end_is_no_stored_icon(self) -> None:
        """The chunk walk must end exactly at the file's end"""
        png: bytes = _stored_png(stored_icon(_upload(_image_bytes(Image.new('RGBA', (4, 4)), 'PNG')))[0])

        assert not is_stored_icon(STORED_ICON_PREFIX + base64.b64encode(png[:-2]).decode())


class TestTheValueRuleProblem:
    """icon_problem - what the value rules report"""

    def test_a_stored_icon_has_none(self) -> None:
        """The control"""
        assert icon_problem(stored_icon(_upload(_image_bytes(Image.new('RGB', (8, 8)), 'PNG')))[0]) is None

    def test_an_unconverted_upload_is_named(self) -> None:
        """Every write path converts first - one reaching the rules unconverted came past it"""
        assert icon_problem(_upload(_image_bytes(Image.new('RGB', (8, 8)), 'JPEG'), 'image/jpeg')) == \
            IconProblem.NOT_CONVERTED.value

    def test_an_svg_is_named(self) -> None:
        """The conversion's own reason"""
        assert icon_problem(_upload(SVG_WITH_SCRIPT, 'image/svg+xml')) == IconProblem.NOT_AN_IMAGE.value


class TestInPlace:
    """The entry and the defaults, converted in place"""

    def test_an_icon_entry_is_converted_others_untouched(self) -> None:
        """By its stamped type"""
        upload: str = _upload(_image_bytes(Image.new('RGB', (8, 8)), 'JPEG'), 'image/jpeg')
        icon: dict[str, Any] = {'name': 'logo', 'type': 'icon', 'value': upload}
        text: dict[str, Any] = {'name': 'note', 'type': 'text', 'value': upload}

        store_icon_value(icon)
        store_icon_value(text)

        assert is_stored_icon(icon['value']) and text['value'] == upload

    def test_an_unconvertible_entry_is_left_for_the_rules(self) -> None:
        """They name why"""
        entry: dict[str, Any] = {'name': 'logo', 'type': 'icon', 'value': 'nope'}
        store_icon_value(entry)

        assert entry['value'] == 'nope'

    def test_icon_defaults_are_converted(self) -> None:
        """A field without default, another kind and a non-dict entry are skipped"""
        upload: str = _upload(_image_bytes(Image.new('RGB', (8, 8)), 'GIF'), 'image/gif')
        fields: list[Any] = [{'name': 'logo', 'type': 'icon', 'value': upload}, {'name': 'empty', 'type': 'icon'},
                             {'name': 'note', 'type': 'text', 'value': upload}, 'junk']

        store_icon_defaults(fields)
        store_icon_defaults(None)

        assert is_stored_icon(fields[0]['value'])
        assert 'value' not in fields[1] and fields[2]['value'] == upload


class TestTextForms:
    """Where only text goes"""

    @pytest.mark.parametrize(('entry', 'text'), [
        ({'type': 'icon', 'value': 'data:image/png;base64,AAAA'}, ICON_TEXT_PLACEHOLDER),
        ({'type': 'icon', 'value': None}, ''),
        ({'type': 'icon', 'value': ''}, ''),
        ({'type': 'text', 'value': 'data:image/png;base64,AAAA'}, 'data:image/png;base64,AAAA'),
        ({'value': 7}, 7),
    ], ids=['icon', 'icon-none', 'icon-empty', 'text', 'no-type'])
    def test_icon_text_value(self, entry: dict[str, Any], text: Any) -> None:
        """An icon's image is never written as text"""
        assert icon_text_value(entry) == text

    def test_without_icon_data_masks_every_nesting_and_copies(self) -> None:
        """Fields, MDS rows, change entries; the document itself unchanged"""
        document: dict[str, Any] = {
            'fields': [{'name': 'logo', 'type': 'icon', 'value': 'data:x'},
                       {'name': 'n', 'type': 'text', 'value': 'v'}],
            'multi_data_sections': [{'values': [{'data': [{'name': 'r', 'type': 'icon', 'value': 'data:y'}]}]}],
            'changes': {'old': [{'name': 'logo', 'type': 'icon', 'value': None}]},
            'count': 3,
        }

        masked: dict[str, Any] = without_icon_data(document)

        assert masked['fields'][0]['value'] == ICON_TEXT_PLACEHOLDER and masked['fields'][1]['value'] == 'v'
        assert masked['multi_data_sections'][0]['values'][0]['data'][0]['value'] == ICON_TEXT_PLACEHOLDER
        assert masked['changes']['old'][0]['value'] is None and masked['count'] == 3
        assert document['fields'][0]['value'] == 'data:x'
        assert without_icon_data(None) is None
