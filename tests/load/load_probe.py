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
What a load scenario observes: the database commands a request sends, the query plans of its object reads, and its
run times

``CommandRecorder`` is a pymongo command listener, registered process-wide before the load database's client is built
(pymongo hands a listener only to the clients created after it) and recording only while a scenario asks it to, and
only the commands sent to the load database. From what it recorded, ``access_reads`` counts the reads of the access
collections (the "constant access reads per request" check) and ``plan_summary`` explains an object read again with
its own filter or pipeline and lists the plan's stages and indexes (the "no COLLSCAN" check)
"""
import math
import statistics
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import cache
from dataclasses import dataclass, field
from typing import Any

from pymongo import monitoring
from pymongo.database import Database

from cmdb.models.access_model import CmdbAccessAssignment, CmdbFieldClass, CmdbFieldRule, CmdbScopeRole
from cmdb.models.group_model import CmdbUserGroup
from cmdb.models.object_model import CmdbObject
from cmdb.models.user_model import CmdbUser

from tests.load.load_constants import P95_QUANTILE, RUNS_PER_SCENARIO

ACCESS_COLLECTIONS: frozenset[str] = frozenset({
    CmdbAccessAssignment.COLLECTION, CmdbScopeRole.COLLECTION, CmdbFieldClass.COLLECTION, CmdbFieldRule.COLLECTION,
    CmdbUserGroup.COLLECTION, CmdbUser.COLLECTION,
})
READ_COMMANDS: frozenset[str] = frozenset({'find', 'aggregate', 'count', 'distinct'})
EXPLAINABLE_COMMANDS: dict[str, tuple[str, ...]] = {
    'find': ('filter', 'sort', 'projection', 'limit', 'skip', 'hint', 'collation'),
    'aggregate': ('pipeline', 'cursor', 'hint', 'collation', 'allowDiskUse'),
    'count': ('query', 'limit', 'skip', 'hint', 'collation'),
    'distinct': ('key', 'query', 'hint', 'collation'),
}
COLLECTION_SCAN: str = 'COLLSCAN'
INDEX_SCAN: str = 'IXSCAN'
STAGE_KEY: str = 'stage'
INDEX_NAME_KEY: str = 'indexName'
EXPLAIN_VERBOSITY: str = 'queryPlanner'


@dataclass(frozen=True)
class RecordedCommand:
    """
    One command sent to the load database

    Attributes:
        name (str): The command name (``find``, ``aggregate``, ...)
        collection (str | None): The collection it addressed; None for a command naming none
        body (dict[str, Any]): The command as sent
    """
    name: str
    collection: str | None
    body: dict[str, Any]


class CommandRecorder(monitoring.CommandListener):
    """
    Records the commands sent to one database while recording is switched on
    """
    def __init__(self) -> None:
        self.database: str | None = None
        self.recording: bool = False
        self.commands: list[RecordedCommand] = []


    def started(self, event: monitoring.CommandStartedEvent) -> None:
        """
        Keeps a command sent to the watched database while recording

        Args:
            event (monitoring.CommandStartedEvent): The command
        """
        if not self.recording or event.database_name != self.database:
            return

        target: Any = event.command.get(event.command_name)
        self.commands.append(RecordedCommand(event.command_name, target if isinstance(target, str) else None,
                                             dict(event.command)))


    def succeeded(self, event: monitoring.CommandSucceededEvent) -> None:
        """Not needed"""


    def failed(self, event: monitoring.CommandFailedEvent) -> None:
        """Not needed"""


    @contextmanager
    def record(self) -> Iterator[list[RecordedCommand]]:
        """
        Records the commands sent inside the block

        Yields:
            list[RecordedCommand]: The commands - filled while the block runs
        """
        self.commands = []
        self.recording = True

        try:
            yield self.commands
        finally:
            self.recording = False


@cache
def command_recorder() -> CommandRecorder:
    """
    The process's one recorder, registered with pymongo on first use - before the load database's client is built

    Returns:
        CommandRecorder: The recorder
    """
    recorder = CommandRecorder()
    monitoring.register(recorder)

    return recorder


def access_reads(commands: list[RecordedCommand]) -> int:
    """
    How many of the commands read an access collection (assignments, scope roles, field classes, Field Rules, user
    groups, users)

    Args:
        commands (list[RecordedCommand]): The recorded commands

    Returns:
        int: The reads
    """
    return sum(1 for command in commands if command.name in READ_COMMANDS and command.collection in ACCESS_COLLECTIONS)


def object_reads(commands: list[RecordedCommand]) -> list[RecordedCommand]:
    """
    The reads of the object collection that a plan can be asked for

    Args:
        commands (list[RecordedCommand]): The recorded commands

    Returns:
        list[RecordedCommand]: The object reads
    """
    return [command for command in commands
            if command.collection == CmdbObject.COLLECTION and command.name in EXPLAINABLE_COMMANDS]


def explainable(command: RecordedCommand) -> dict[str, Any]:
    """
    The command as an ``explain`` takes it - its own name and query keys only (no session, cluster time or cursor id)

    Args:
        command (RecordedCommand): A read

    Returns:
        dict[str, Any]: The command to explain
    """
    kept: dict[str, Any] = {command.name: command.collection}

    for key in EXPLAINABLE_COMMANDS[command.name]:
        if key in command.body:
            kept[key] = command.body[key]

    if command.name == 'aggregate':
        kept['cursor'] = {}

    return kept


def plan_stages(plan: Any) -> tuple[set[str], set[str]]:
    """
    Every stage name and index name found anywhere in an explain output - the nesting differs between server versions
    and between find and aggregate, so the whole document is searched

    Args:
        plan (Any): An explain output, or a part of one

    Returns:
        tuple[set[str], set[str]]: The stage names, the index names
    """
    stages: set[str] = set()
    indexes: set[str] = set()
    pending: list[Any] = [plan]

    while pending:
        current: Any = pending.pop()

        if isinstance(current, dict):
            if isinstance(current.get(STAGE_KEY), str):
                stages.add(current[STAGE_KEY])

            if isinstance(current.get(INDEX_NAME_KEY), str):
                indexes.add(current[INDEX_NAME_KEY])

            pending.extend(current.values())
        elif isinstance(current, list):
            pending.extend(current)

    return stages, indexes


@dataclass
class PlanSummary:
    """
    The plans of the object reads of one request

    Attributes:
        reads (int): The object reads explained
        stages (list[str]): Every stage seen, sorted
        indexes (list[str]): Every index used, sorted
    """
    reads: int = 0
    stages: list[str] = field(default_factory=list)
    indexes: list[str] = field(default_factory=list)


    @property
    def collection_scan(self) -> bool:
        """Whether a read scanned the whole collection"""
        return COLLECTION_SCAN in self.stages


def plan_summary(database: Database, commands: list[RecordedCommand]) -> PlanSummary:
    """
    Explains every object read again and sums up the stages and indexes

    Args:
        database (Database): The load database
        commands (list[RecordedCommand]): The recorded commands of one request

    Returns:
        PlanSummary: The summary
    """
    stages: set[str] = set()
    indexes: set[str] = set()
    reads: list[RecordedCommand] = object_reads(commands)

    for command in reads:
        found_stages, found_indexes = plan_stages(
            database.command({'explain': explainable(command), 'verbosity': EXPLAIN_VERBOSITY}))
        stages |= found_stages
        indexes |= found_indexes

    return PlanSummary(len(reads), sorted(stages), sorted(indexes))


def nearest_rank(values: list[float], quantile: float) -> float:
    """
    The nearest-rank quantile of the values - for five runs the p95 is the slowest

    Args:
        values (list[float]): The values; not empty
        quantile (float): Between 0 and 1

    Returns:
        float: The quantile
    """
    ordered: list[float] = sorted(values)

    return ordered[max(math.ceil(quantile * len(ordered)), 1) - 1]


@dataclass(frozen=True)
class Timing:
    """
    The run times of one scenario, in seconds

    Attributes:
        runs (list[float]): Every run
    """
    runs: list[float]


    @property
    def median(self) -> float:
        """The median run"""
        return statistics.median(self.runs)


    @property
    def p95(self) -> float:
        """The nearest-rank 95th percentile"""
        return nearest_rank(self.runs, P95_QUANTILE)


def time_runs(action: Callable[[], Any], runs: int = RUNS_PER_SCENARIO,
              reset: Callable[[], Any] | None = None) -> Timing:
    """
    Runs an action several times and keeps each run time - the reset after each run is not timed

    Args:
        action (Callable[[], Any]): The action
        runs (int): How often
        reset (Callable[[], Any] | None): Undoes what one run changed

    Returns:
        Timing: The run times
    """
    times: list[float] = []

    for _ in range(runs):
        start: float = time.perf_counter()
        action()
        times.append(time.perf_counter() - start)

        if reset is not None:
            reset()

    return Timing(times)
