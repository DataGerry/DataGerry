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
The shape a stored URL must have to be safe to open with a click

A URL the API hands out is opened by whoever reads it - the web client, an export, a document template, a webhook
receiver - and not all of them filter it. A ``javascript:`` or ``data:`` URL opened with a click runs in the reader's
session, so only a web address is stored: ``url_problem`` answers why a value is not one.

The rule: a text with the scheme ``http`` or ``https`` (in any letter case) and a host, holding no control character.
A value without a scheme (``www.example.com``) is refused, never completed - the server does not guess. By default no
whitespace is allowed either (a space is written ``%20``); ``allow_inner_spaces`` lets a URL built from a template and
field values keep the spaces inside it - leading and trailing whitespace stays refused, since a browser strips it and
reads the scheme behind it
"""
import unicodedata
from typing import Any
from urllib.parse import SplitResult, urlsplit

from cmdb.utils.base_str_enum import BaseStrEnum
from cmdb.utils.name_shape import CONTROL_CHARACTER_CATEGORY
# -------------------------------------------------------------------------------------------------------------------- #

__all__ = ['SAFE_URL_SCHEMES', 'UrlProblem', 'url_problem']

# The schemes a stored URL may use - the web, nothing a click runs or reads locally
SAFE_URL_SCHEMES: frozenset[str] = frozenset({'http', 'https'})


class UrlProblem(BaseStrEnum):
    """
    Why a value is no safe URL, worded to follow "Value of field 'x' ..." or "The link ..."
    """
    NOT_TEXT = 'must be text'
    CONTROL_CHARACTER = 'must not contain a control character (a tab or a line break)'
    WHITESPACE = 'must not contain whitespace (write a space as %20)'
    PADDED = 'must not start or end with whitespace'
    SCHEME = 'must start with http:// or https://'
    NO_HOST = 'must name a host after the scheme'
    MALFORMED = 'is not a valid URL'


def url_problem(value: Any, allow_inner_spaces: bool = False) -> UrlProblem | None:
    """
    Judges whether a value is a safe URL: http or https, a host, no control character

    Args:
        value (Any): The value judged
        allow_inner_spaces (bool): Whether whitespace inside the URL is allowed - for a URL filled from field values.
            Defaults to False

    Returns:
        UrlProblem | None: Why the value is no safe URL; None when it is one
    """
    if not isinstance(value, str):
        return UrlProblem.NOT_TEXT

    if any(unicodedata.category(character) == CONTROL_CHARACTER_CATEGORY for character in value):
        return UrlProblem.CONTROL_CHARACTER

    if value != value.strip():
        return UrlProblem.PADDED

    if not allow_inner_spaces and any(character.isspace() for character in value):
        return UrlProblem.WHITESPACE

    return _parts_problem(value)


def _parts_problem(value: str) -> UrlProblem | None:
    """
    Judges a URL's scheme, host and port

    Args:
        value (str): A text holding no control character and no surrounding whitespace

    Returns:
        UrlProblem | None: Why the parts are not those of a web address; None when they are
    """
    try:
        parts: SplitResult = urlsplit(value)
        _ = parts.port
    except ValueError:
        return UrlProblem.MALFORMED

    if parts.scheme.lower() not in SAFE_URL_SCHEMES:
        return UrlProblem.SCHEME

    if not parts.hostname:
        return UrlProblem.NO_HOST

    return None
