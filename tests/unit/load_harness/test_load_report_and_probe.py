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
Unit tests of the load harness's report writer, the probe's pure helpers, the opt-in switch and the database guard
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.load.load_constants import ScenarioStatus
from tests.load.load_database import guard_load_database, load_database_name
from tests.load.load_options import is_load_test_path
from tests.load.load_probe import (
    CommandRecorder,
    PlanSummary,
    RecordedCommand,
    Timing,
    access_reads,
    explainable,
    nearest_rank,
    object_reads,
    plan_stages,
)
from tests.load.load_report import LoadReport, ScenarioResult

DATABASE: str = 'cmdb-test-load'
FIVE_RUNS: list[float] = [0.5, 0.1, 0.3, 0.2, 0.4]


def _command(name: str, collection: str | None, **body: object) -> RecordedCommand:
    """A recorded command"""
    return RecordedCommand(name, collection, {name: collection, 'lsid': {'id': 1}, '$db': DATABASE, **body})


class TestProbe:
    """Counting, explaining, timing"""

    def test_access_reads_count_reads_of_the_access_collections_only(self) -> None:
        """Writes and other collections do not count"""
        commands = [_command('find', 'access.assignments'), _command('aggregate', 'access.scopeRoles'),
                    _command('find', 'management.users'), _command('update', 'access.assignments'),
                    _command('find', 'framework.objects')]

        assert access_reads(commands) == 3

    def test_object_reads_and_what_an_explain_takes(self) -> None:
        """The session keys left out; an aggregate gets an empty cursor"""
        commands = [_command('aggregate', 'framework.objects', pipeline=[{'$match': {}}], cursor={'batchSize': 5}),
                    _command('insert', 'framework.objects'), _command('find', 'framework.types')]

        reads = object_reads(commands)

        assert len(reads) == 1
        assert explainable(reads[0]) == {'aggregate': 'framework.objects', 'pipeline': [{'$match': {}}],
                                         'cursor': {}}

    def test_plan_stages_are_found_at_any_depth(self) -> None:
        """Both the stage names and the index names"""
        plan = {'stages': [{'$cursor': {'queryPlanner': {'winningPlan': {
            'stage': 'FETCH', 'inputStage': {'stage': 'IXSCAN', 'indexName': 'type_id'}}}}},
            {'$lookup': {}}], 'queryPlanner': {'winningPlan': {'stage': 'COLLSCAN'}}}

        assert plan_stages(plan) == ({'FETCH', 'IXSCAN', 'COLLSCAN'}, {'type_id'})

    def test_a_collection_scan_is_flagged(self) -> None:
        """By its stage name"""
        assert PlanSummary(1, ['COLLSCAN'], []).collection_scan
        assert not PlanSummary(1, ['FETCH', 'IXSCAN'], ['type_id']).collection_scan

    def test_the_p95_of_five_runs_is_the_slowest(self) -> None:
        """Nearest rank"""
        assert nearest_rank(FIVE_RUNS, 0.95) == 0.5
        assert nearest_rank(FIVE_RUNS, 0.5) == 0.3
        assert Timing(FIVE_RUNS).median == 0.3

    def test_the_recorder_keeps_only_the_watched_database_while_recording(self) -> None:
        """Another database, or outside a block, is passed over"""
        recorder = CommandRecorder()
        recorder.database = DATABASE

        def _event(database: str) -> SimpleNamespace:
            return SimpleNamespace(database_name=database, command_name='find',
                                   command={'find': 'framework.objects'})

        recorder.started(_event(DATABASE))

        with recorder.record() as commands:
            recorder.started(_event(DATABASE))
            recorder.started(_event('cmdb-test'))

        recorder.started(_event(DATABASE))

        assert [command.collection for command in commands] == ['framework.objects']


class TestReport:
    """Rows, budget, files"""

    def _result(self, budget: float = 1.0) -> ScenarioResult:
        """A row"""
        return ScenarioResult('reads', 'list, field', Timing(FIVE_RUNS), budget, 3,
                              PlanSummary(1, ['FETCH', 'IXSCAN'], ['type_id']), {'matched': 42})

    def test_a_row_is_over_budget_by_its_p95(self) -> None:
        """0.5 s against 0.4 s"""
        assert self._result(0.4).over_budget
        assert not self._result(0.5).over_budget

    def test_the_markdown_row(self) -> None:
        """Milliseconds, the plan with its indexes, the counts"""
        assert self._result().as_markdown() == (
            '| reads | list, field | 300.0 | 500.0 | 1000 | 3 | FETCH, IXSCAN (type_id) | matched=42 | ok |')

    def test_the_files_are_written(self, tmp_path: Path) -> None:
        """JSON and Markdown, named by the tier"""
        report = LoadReport('smoke', {'framework.objects': 10})
        report.add(self._result())
        report.results[0].status = ScenarioStatus.KNOWN_PROBLEM
        report.results[0].note = 'slow render'

        json_path, markdown_path = report.write(tmp_path / 'load')
        stored = json.loads(json_path.read_text(encoding='utf-8'))

        assert stored['results'][0]['p95_ms'] == 500.0
        assert stored['results'][0]['status'] == 'known problem'
        assert 'known problem (slow render)' in markdown_path.read_text(encoding='utf-8')


class TestSwitchAndGuard:
    """The opt-in switch and the scratch database guard"""

    @pytest.mark.parametrize('path, expected', [
        ('/repo/tests/load/test_load_reads.py', True),
        ('/repo/tests/load/sub/test_x.py', True),
        ('/repo/tests/unit/load_harness/test_load_generator.py', False),
        ('/repo/tests/functional/load/test_x.py', False),
    ])
    def test_only_files_below_tests_load_are_load_tests(self, path: str, expected: bool) -> None:
        """The harness's unit tests are not"""
        assert is_load_test_path(Path(path)) is expected

    def test_the_load_database_is_named_after_the_test_database(self) -> None:
        """Suffixed"""
        assert load_database_name('cmdb-test') == DATABASE

    def test_the_guard(self) -> None:
        """Refuses another name, and every name in cloud mode"""
        guard_load_database(DATABASE, False)

        with pytest.raises(RuntimeError, match='-load'):
            guard_load_database('cmdb-test', False)

        with pytest.raises(RuntimeError, match='cloud mode'):
            guard_load_database(DATABASE, True)
