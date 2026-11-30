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
The report of a load run: one row per scenario, written as JSON and as a Markdown table to ``target/load/``

A row holds timings, counts and plan summaries only - never an object, a value or a name from the database,
so the report can be published as a CI artifact
"""
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from tests.load.load_constants import (
    REPORT_JSON_NAME,
    REPORT_MARKDOWN_NAME,
    ScenarioStatus,
)
from tests.load.load_probe import PlanSummary, Timing

MILLISECONDS: int = 1000
MARKDOWN_HEADER: str = (
    '| Area | Scenario | Median ms | p95 ms | Budget ms | Access reads | Plan | Counts | Status |\n'
    '|------|----------|-----------|--------|-----------|--------------|------|--------|--------|\n'
)
NO_VALUE: str = '-'


@dataclass
class ScenarioResult:
    """
    One measured scenario

    Attributes:
        area (str): What the scenario belongs to (``reads``, ``writes``, ``administration``)
        scenario (str): What was measured
        timing (Timing): The run times
        budget (float): The time budget in seconds - the p95 above it is a failure
        access_reads (int | None): Reads of the access collections in one request; None when not counted
        plan (PlanSummary | None): The object reads' plans; None when not explained
        counts (dict[str, int]): Sizes worth knowing (objects matched, documents written, ...)
        status (ScenarioStatus): How it ended
        note (str): A backlog entry or a remark
    """
    area: str
    scenario: str
    timing: Timing
    budget: float
    access_reads: int | None = None
    plan: PlanSummary | None = None
    counts: dict[str, int] = field(default_factory=dict)
    status: ScenarioStatus = ScenarioStatus.OK
    note: str = ''


    @property
    def over_budget(self) -> bool:
        """Whether the p95 run took longer than the budget"""
        return self.timing.p95 > self.budget


    def as_dict(self) -> dict[str, Any]:
        """
        The row as JSON takes it

        Returns:
            dict[str, Any]: The row
        """
        return {
            'area': self.area, 'scenario': self.scenario, 'runs_ms': [round(run * MILLISECONDS, 1)
                                                                       for run in self.timing.runs],
            'median_ms': round(self.timing.median * MILLISECONDS, 1),
            'p95_ms': round(self.timing.p95 * MILLISECONDS, 1), 'budget_ms': round(self.budget * MILLISECONDS),
            'access_reads': self.access_reads, 'plan': asdict(self.plan) if self.plan else None,
            'counts': self.counts, 'status': self.status.value, 'note': self.note,
        }


    def as_markdown(self) -> str:
        """
        The row as a Markdown table row

        Returns:
            str: The row, without a line break
        """
        plan: str = NO_VALUE

        if self.plan is not None:
            plan = ', '.join(self.plan.stages) + (f" ({', '.join(self.plan.indexes)})" if self.plan.indexes else '')

        counts: str = ', '.join(f'{key}={value}' for key, value in sorted(self.counts.items())) or NO_VALUE
        status: str = self.status.value + (f' ({self.note})' if self.note else '')
        reads: str = NO_VALUE if self.access_reads is None else str(self.access_reads)

        return (f'| {self.area} | {self.scenario} | {self.timing.median * MILLISECONDS:.1f} | '
                f'{self.timing.p95 * MILLISECONDS:.1f} | {self.budget * MILLISECONDS:.0f} | {reads} | {plan} | '
                f'{counts} | {status} |')


@dataclass
class LoadReport:
    """
    Every scenario of one run

    Attributes:
        tier (str): The tier
        dataset (dict[str, int]): Documents stored per collection
        generation_seconds (float): How long the dataset took to generate
        results (list[ScenarioResult]): The scenarios, in the order they ran
    """
    tier: str
    dataset: dict[str, int] = field(default_factory=dict)
    generation_seconds: float = 0.0
    results: list[ScenarioResult] = field(default_factory=list)


    def add(self, result: ScenarioResult) -> ScenarioResult:
        """
        Keeps a scenario's result

        Args:
            result (ScenarioResult): The result

        Returns:
            ScenarioResult: The same result
        """
        self.results.append(result)

        return result


    def as_dict(self) -> dict[str, Any]:
        """The report as JSON takes it"""
        return {'tier': self.tier, 'dataset': self.dataset, 'generation_seconds': round(self.generation_seconds, 1),
                'results': [result.as_dict() for result in self.results]}


    def as_markdown(self) -> str:
        """The report as a Markdown document"""
        dataset: str = ', '.join(f'{key}: {value}' for key, value in sorted(self.dataset.items()))
        rows: str = '\n'.join(result.as_markdown() for result in self.results)

        return (f'# Load report - tier {self.tier}\n\nDataset: {dataset}\n\n'
                f'Generated in {self.generation_seconds:.1f} s\n\n{MARKDOWN_HEADER}{rows}\n')


    def write(self, directory: Path) -> tuple[Path, Path]:
        """
        Writes the JSON and the Markdown file

        Args:
            directory (Path): Where to - created when missing

        Returns:
            tuple[Path, Path]: The JSON file, the Markdown file
        """
        directory.mkdir(parents=True, exist_ok=True)
        json_path: Path = directory / REPORT_JSON_NAME.format(tier=self.tier)
        markdown_path: Path = directory / REPORT_MARKDOWN_NAME.format(tier=self.tier)
        json_path.write_text(json.dumps(self.as_dict(), indent=2), encoding='utf-8')
        markdown_path.write_text(self.as_markdown(), encoding='utf-8')

        return json_path, markdown_path
