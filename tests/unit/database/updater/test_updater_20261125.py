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
Unit tests for cmdb.database.updater.versions.updater_20261125

The migration translates the stored type ACLs into scope roles and assignments. Pinned here, on stood-in collections:
the frozen literals against the code's own; the run per report state - none and nothing to translate (nothing
written), none and a plan (the report written PENDING, then the documents, then COMPLETE), PENDING (the planned
documents stored, never planned again), COMPLETE (nothing written) - the version stamped every time; a translation
deciding otherwise raises before anything is written; the failure tail; the id reservation and the insert-only store.
The translation itself and the run against a real database are the engine's and the integration test's
"""
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.database.updater.versions import updater_20261125 as module
from cmdb.database.updater.versions.updater_20261125 import Update20261125
from cmdb.models.access_model import (
    MIGRATION_REPORT_COLLECTION,
    TYPE_ACL_MIGRATION_REPORT_ID,
    CmdbAccessAssignment,
    CmdbScopeRole,
    MigrationReportKey,
    MigrationReportStatus,
)
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.type_model import CmdbType
from cmdb.errors.updater import UpdaterException
# -------------------------------------------------------------------------------------------------------------------- #

VERSION: int = 20261125
ADMIN_GROUP_ID: int = 1
ROLES: list[dict[str, Any]] = [{'public_id': 31, 'name': 'r'}]
ASSIGNMENTS: list[dict[str, Any]] = [{'public_id': 41, 'group_id': 5, 'role_id': 31}]


def _report(status: str) -> dict[str, Any]:
    """A stored report in the given state, carrying the planned documents"""
    return {MigrationReportKey.STATUS.value: status, MigrationReportKey.ROLES.value: ROLES,
            MigrationReportKey.ASSIGNMENTS.value: ASSIGNMENTS}


@pytest.mark.parametrize('frozen, live', [
    (module.TYPES, CmdbType.COLLECTION),
    (module.GROUPS, CmdbUserGroup.COLLECTION),
    (module.ROLES, CmdbScopeRole.COLLECTION),
    (module.ASSIGNMENTS, CmdbAccessAssignment.COLLECTION),
    (module.ADMIN_GROUP_ID, ADMIN_GROUP_ID),
], ids=['types', 'groups', 'roles', 'assignments', 'admin-group'])
def test_the_frozen_literals_still_match_the_code(frozen: object, live: object) -> None:
    """The literals were frozen from the code's own"""
    assert frozen == live


def _update(stored: dict[str, Any] | None, planned: dict[str, Any] | None = None) -> Update20261125:
    """An update whose report read answers the stored report and whose plan the planned one; writes recorded"""
    update = Update20261125(MagicMock(), 'db')
    collections: dict[str, MagicMock] = {}
    update.collection = lambda name: collections.setdefault(name, MagicMock())
    update.collections = collections
    update.read_report = MagicMock(return_value=stored)
    update.plan = MagicMock(return_value=planned)
    update.store_planned = MagicMock()
    update.complete_report = MagicMock()
    update.increase_updater_version = MagicMock()

    return update


class TestTheRunPerReportState:
    """What each state of the report leads to - the version stamped every time"""

    def test_nothing_to_translate_writes_nothing(self) -> None:
        """No report, no plan: no report, no document"""
        update = _update(stored=None, planned=None)
        update.start_update()

        assert MIGRATION_REPORT_COLLECTION not in update.collections
        update.store_planned.assert_not_called()
        update.complete_report.assert_not_called()
        update.increase_updater_version.assert_called_once_with(VERSION)

    def test_a_plan_is_reported_pending_then_stored_then_completed(self) -> None:
        """The report under its fixed id first, then roles before assignments, then COMPLETE"""
        planned: dict[str, Any] = _report(MigrationReportStatus.PENDING.value)
        update = _update(stored=None, planned=planned)
        order: list[str] = []
        update.collection(MIGRATION_REPORT_COLLECTION).insert_one.side_effect = lambda _doc: order.append('report')
        update.store_planned.side_effect = lambda name, _docs: order.append(name)
        update.complete_report.side_effect = lambda: order.append('complete')

        update.start_update()

        update.collections[MIGRATION_REPORT_COLLECTION].insert_one.assert_called_once_with(
            {'_id': TYPE_ACL_MIGRATION_REPORT_ID, **planned})
        assert order == ['report', CmdbScopeRole.COLLECTION, CmdbAccessAssignment.COLLECTION, 'complete']
        update.increase_updater_version.assert_called_once_with(VERSION)

    def test_a_pending_report_stores_its_plan_and_never_plans_again(self) -> None:
        """A run stopped after the report: its documents, no second translation"""
        update = _update(stored=_report(MigrationReportStatus.PENDING.value))
        update.start_update()

        update.plan.assert_not_called()
        assert [call.args for call in update.store_planned.call_args_list] == [
            (CmdbScopeRole.COLLECTION, ROLES), (CmdbAccessAssignment.COLLECTION, ASSIGNMENTS)]
        update.complete_report.assert_called_once_with()
        update.increase_updater_version.assert_called_once_with(VERSION)

    def test_a_complete_report_writes_nothing(self) -> None:
        """The re-run of a finished migration"""
        update = _update(stored=_report(MigrationReportStatus.COMPLETE.value))
        update.start_update()

        update.plan.assert_not_called()
        update.store_planned.assert_not_called()
        update.complete_report.assert_not_called()
        update.increase_updater_version.assert_called_once_with(VERSION)


class TestFailures:
    """The tail: the updater's own refusal raised as it is, any other failure wrapped - no stamp either way"""

    def test_a_refused_translation_is_raised_as_it_is(self) -> None:
        """Not wrapped a second time"""
        refusal = UpdaterException('differs')
        update = _update(stored=None)
        update.plan.side_effect = refusal

        with pytest.raises(UpdaterException) as raised:
            update.start_update()

        assert raised.value is refusal
        update.increase_updater_version.assert_not_called()

    def test_another_failure_is_the_updater_exception_carrying_it(self) -> None:
        """The exception itself, not its text"""
        cause = RuntimeError('down')
        update = _update(stored=None)
        update.read_report.side_effect = cause

        with pytest.raises(UpdaterException) as raised:
            update.start_update()

        assert raised.value.args[0] is cause
        update.increase_updater_version.assert_not_called()


class TestThePlan:
    """The plan reads nothing more without an activated ACL and refuses a translation deciding otherwise"""

    @staticmethod
    def _planning(types: list[dict[str, Any]]) -> Update20261125:
        """A real plan over stood-in collections: the Types, one group, no stored role"""
        update = Update20261125(MagicMock(), 'db')
        collections: dict[str, MagicMock] = {name: MagicMock() for name in (module.TYPES, module.GROUPS, module.ROLES)}
        collections[module.TYPES].find.return_value = types
        collections[module.GROUPS].find.return_value = [{'public_id': ADMIN_GROUP_ID}]
        collections[module.ROLES].find.return_value = []
        update.collection = collections.__getitem__
        update.collections = collections
        update.reserve = MagicMock(return_value=1)

        return update

    def test_no_activated_acl_plans_nothing(self) -> None:
        """None, and neither the groups nor the roles read, no id reserved"""
        update = self._planning([{'public_id': 3, 'acl': {'activated': False}}])

        assert update.plan() is None
        update.collections[module.GROUPS].find.assert_not_called()
        update.reserve.assert_not_called()

    def test_a_translation_deciding_otherwise_is_refused_naming_the_types(self) -> None:
        """Before any report is built"""
        update = self._planning([{'public_id': 3, 'acl': {'activated': True}}])

        with patch.object(module, 'acl_differences', return_value=[3]), \
                patch.object(module, 'pending_report') as report, pytest.raises(UpdaterException) as raised:
            update.plan()

        assert raised.value.args[0] == module.TRANSLATION_DIFFERS_MSG.format(type_ids=[3])
        report.assert_not_called()


class TestTheWrites:
    """Ids reserved in one draw; a planned document stored only where its public_id is free"""

    def test_nothing_to_reserve_draws_no_id(self) -> None:
        """The first id is then unused"""
        update = Update20261125(MagicMock(), 'db')

        assert update.reserve(module.ROLES, 0) == 1
        update.dbm.reserve_public_ids.assert_not_called()

    def test_the_first_reserved_id(self) -> None:
        """One draw for the amount"""
        update = Update20261125(MagicMock(), 'db')
        update.dbm.reserve_public_ids.return_value = [7, 8, 9]

        assert update.reserve(module.ROLES, 3) == 7
        update.dbm.reserve_public_ids.assert_called_once_with(module.ROLES, 'db', 3)

    def test_a_planned_document_is_inserted_only(self) -> None:
        """An upsert on its public_id setting it on insert only - a stored document is never overwritten"""
        update = Update20261125(MagicMock(), 'db')
        target = MagicMock()
        target.update_one.return_value = MagicMock(upserted_id=None)
        update.collection = lambda _name: target

        update.store_planned(module.ROLES, ROLES)

        target.update_one.assert_called_once_with({'public_id': 31}, {'$setOnInsert': ROLES[0]}, upsert=True)
