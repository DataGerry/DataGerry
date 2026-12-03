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

# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""
Unit tests for cmdb.database.updater.versions.updater_20261129

The migration runs the shared pass (``scope_block_refresh.refresh_every_scope_block``, its own unit tests pin the
batching). Pinned here: the pass is run for this database under the migration's name, then the version stamp; the
failure tail. Its run against a real database - the blocks, a double run, a fresh database - is the integration test's
"""
from unittest.mock import MagicMock, patch

import pytest

from cmdb.database.updater.versions import updater_20261129 as module
from cmdb.database.updater.versions.updater_20261129 import Update20261129
from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261129


def _update() -> Update20261129:
    """An update on a stood-in database manager"""
    update = Update20261129(MagicMock(), 'db')
    update.increase_updater_version = MagicMock()

    return update


def test_the_pass_runs_then_the_version_is_stamped() -> None:
    """This database, its objects manager, the migration named"""
    update = _update()

    with patch.object(module, 'refresh_every_scope_block') as refresh:
        update.start_update()

    refresh.assert_called_once_with(update.dbm, 'db', update.objects_manager, 'updater_20261129')
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_failure_is_the_updater_exception_carrying_it() -> None:
    """The exception itself, not its text; no stamp"""
    cause = RuntimeError('down')
    update = _update()

    with patch.object(module, 'refresh_every_scope_block', side_effect=cause), \
            pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is cause
    update.increase_updater_version.assert_not_called()
