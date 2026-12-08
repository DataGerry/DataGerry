# DataGerry - OpenSource Enterprise CMDB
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
Unit tests for cmdb.database.updater.versions.updater_20261207

The frozen literals match the code; the label is unset on every class still carrying one, the predecessor index dropped,
the version stamped; a second run writes nothing new; a failure is the UpdaterException carrying the error
"""
from unittest.mock import MagicMock

import pytest

from cmdb.database.updater.versions import updater_20261207 as module
from cmdb.database.updater.versions.updater_20261207 import Update20261207
from cmdb.errors.updater import UpdaterException
from cmdb.models.access_model import (
    FIELD_CLASS_NAME_INDEX_NAME,
    RETIRED_FIELD_CLASS_LABEL_KEY,
    CmdbFieldClass,
    FieldClassKey,
)
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261207
DATABASE: str = 'db'


def test_the_frozen_literals_match_the_code() -> None:
    """The collection the code names today; the label is no key any more and the predecessor no declared index"""
    assert module.FIELD_CLASSES == CmdbFieldClass.COLLECTION
    assert module.LABEL == RETIRED_FIELD_CLASS_LABEL_KEY
    assert module.LABEL not in [key.value for key in FieldClassKey]
    assert module.REPLACED_INDEX != FIELD_CLASS_NAME_INDEX_NAME
    assert module.REPLACED_INDEX not in [index.document['name'] for index in CmdbFieldClass.get_index_keys()]


def _update(modified: int, dropped: bool) -> tuple[Update20261207, MagicMock]:
    """An update on a stood-in collection reporting ``modified`` classes and the drop's answer"""
    dbm = MagicMock()
    collection = dbm.get_collection.return_value
    collection.update_many.return_value.modified_count = modified
    dbm.drop_index.return_value = dropped
    update = Update20261207(dbm, DATABASE)
    update.increase_updater_version = MagicMock()

    return update, collection


def test_the_labels_are_unset_and_the_predecessor_dropped() -> None:
    """One write selecting the classes with a label; the binary name index dropped; the version stamped"""
    update, collection = _update(modified=3, dropped=True)

    update.start_update()

    update.dbm.get_collection.assert_called_once_with('access.fieldClasses', DATABASE)
    collection.update_many.assert_called_once_with({'label': {'$exists': True}}, {'$unset': {'label': ''}})
    update.dbm.drop_index.assert_called_once_with('access.fieldClasses', DATABASE, 'name')
    update.increase_updater_version.assert_called_once_with(VERSION)


def test_a_second_run_changes_nothing_and_still_stamps() -> None:
    """No class carries a label, the index is gone"""
    update, collection = _update(modified=0, dropped=False)

    update.start_update()

    collection.update_many.assert_called_once()
    update.increase_updater_version.assert_called_once_with(VERSION)


@pytest.mark.parametrize('failing', ['update_many', 'drop_index'])
def test_a_failure_is_the_updater_exception_carrying_the_error(failing: str) -> None:
    """The write or the drop fails: unstamped, the error itself carried"""
    update, collection = _update(modified=0, dropped=False)
    failure = RuntimeError('down')
    (collection.update_many if failing == 'update_many' else update.dbm.drop_index).side_effect = failure

    with pytest.raises(UpdaterException) as raised:
        update.start_update()

    assert raised.value.args[0] is failure
    update.increase_updater_version.assert_not_called()
