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
Unit tests for the gunicorn options HTTPServer sets

The server runs gunicorn's Arbiter directly (``BaseApplication.run``), which never daemonises and never checks a
config: neither option is set, in any mode - ``daemon`` would only make a SIGWINCH stop every worker
"""
from unittest.mock import MagicMock

import pytest

from cmdb.interface import http_server
from cmdb.interface.http_server import HTTPServer
# -------------------------------------------------------------------------------------------------------------------- #

SERVER_OPTIONS: dict[str, object] = {'host': '127.0.0.1', 'port': 4000, 'workers': 1}
MODES: list[str] = ['DEBUG', 'TESTING', 'PRODUCTION']


@pytest.mark.parametrize('mode', MODES)
def test_neither_daemon_nor_check_config_is_set(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """Not in the options handed to gunicorn"""
    monkeypatch.setattr(http_server, '__MODE__', mode)

    server = HTTPServer(MagicMock(), dict(SERVER_OPTIONS))

    assert 'daemon' not in server.options
    assert 'check_config' not in server.options


@pytest.mark.parametrize('mode', MODES)
def test_gunicorn_runs_in_the_foreground(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """gunicorn's own defaults stand: not daemonised, no config check"""
    monkeypatch.setattr(http_server, '__MODE__', mode)

    server = HTTPServer(MagicMock(), dict(SERVER_OPTIONS))

    assert (server.cfg.daemon, server.cfg.check_config) == (False, False)


def test_debug_mode_still_reloads(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reload option the debug and test modes keep"""
    monkeypatch.setattr(http_server, '__MODE__', 'DEBUG')

    assert HTTPServer(MagicMock(), dict(SERVER_OPTIONS)).options['reload'] is True
