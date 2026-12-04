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
Unit tests for cmdb.utils.safe_url

The rule a stored URL is held to: text, http or https, a host, no control character, no surrounding whitespace and -
unless a filled template allows it - no whitespace inside. Covers each problem, the order they are reported in, the
addresses a click would run or read locally, and the addresses the rule accepts
"""
from typing import Any

import pytest

from cmdb.utils import SAFE_URL_SCHEMES, UrlProblem, url_problem
# -------------------------------------------------------------------------------------------------------------------- #

SPACED_URL: str = 'https://example.com/a b'


def test_only_the_web_schemes_are_safe() -> None:
    """Nothing a click runs or reads locally"""
    assert SAFE_URL_SCHEMES == frozenset({'http', 'https'})


@pytest.mark.parametrize('value', [
    'https://example.com',
    'http://example.com/path?q=1#top',
    'HTTPS://EXAMPLE.COM',
    'https://user:secret@example.com:8443/a%20b',
    'https://müller.de/straße',
    'http://192.168.0.1/',
    'https://[2001:db8::1]/',
])
def test_a_web_address_passes(value: str) -> None:
    """Any letter case, credentials, a port, an IP, a non-ASCII host"""
    assert url_problem(value) is None


@pytest.mark.parametrize('value', [None, 42, ['https://example.com'], {'url': 'https://example.com'}],
                         ids=['none', 'number', 'list', 'dict'])
def test_a_value_that_is_no_text(value: Any) -> None:
    """Refused before anything is parsed"""
    assert url_problem(value) == UrlProblem.NOT_TEXT


@pytest.mark.parametrize('value', [
    'javascript:alert(1)',
    'JavaScript:alert(1)',
    'data:text/html;base64,PHNjcmlwdD4=',
    'vbscript:msgbox(1)',
    'file:///etc/passwd',
    'mailto:someone@example.com',
    'ftp://example.com',
    'www.example.com',
    'example.com:8080',
    '//example.com/path',
    '/relative/path',
])
def test_any_other_scheme_or_none_is_refused(value: str) -> None:
    """A scheme-less address is not completed - the server does not guess"""
    assert url_problem(value) == UrlProblem.SCHEME


@pytest.mark.parametrize('value', ['https://', 'https:example.com', 'https:\\\\example.com', 'http://user@'])
def test_a_web_scheme_without_a_host(value: str) -> None:
    """The scheme alone is no address"""
    assert url_problem(value) == UrlProblem.NO_HOST


@pytest.mark.parametrize('value', ['https://[::1/', 'https://example.com:99999/'], ids=['bracket', 'port'])
def test_a_malformed_address(value: str) -> None:
    """What the parser cannot read"""
    assert url_problem(value) == UrlProblem.MALFORMED


@pytest.mark.parametrize('value', ['java\tscript:alert(1)', 'https://example.com/\n', 'https://exa\x00mple.com'],
                         ids=['tab', 'line-break', 'nul'])
def test_a_control_character_is_refused(value: str) -> None:
    """A browser drops a tab or a line break and reads the scheme behind it"""
    assert url_problem(value) == UrlProblem.CONTROL_CHARACTER
    assert url_problem(value, allow_inner_spaces=True) == UrlProblem.CONTROL_CHARACTER


@pytest.mark.parametrize('value', [' https://example.com', 'https://example.com ', ' javascript:alert(1)'],
                         ids=['leading', 'trailing', 'no-break-space'])
def test_surrounding_whitespace_is_refused_even_in_a_template(value: str) -> None:
    """A browser strips it and reads the scheme behind it"""
    assert url_problem(value) == UrlProblem.PADDED
    assert url_problem(value, allow_inner_spaces=True) == UrlProblem.PADDED


def test_whitespace_inside_only_in_a_template() -> None:
    """A stored link writes a space as %20; a URL filled from field values may hold one"""
    assert url_problem(SPACED_URL) == UrlProblem.WHITESPACE
    assert url_problem(SPACED_URL, allow_inner_spaces=True) is None


def test_the_template_mode_still_judges_the_scheme() -> None:
    """Allowing spaces allows nothing else"""
    assert url_problem('javascript:alert(1) //', allow_inner_spaces=True) == UrlProblem.SCHEME
