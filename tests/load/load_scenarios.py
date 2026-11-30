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
The load environment the scenarios run in, and ``measure`` - one scenario: a warm-up, one recorded request (access
reads, object read plans), five timed runs, one report row
"""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pymongo.database import Database
from werkzeug.test import TestResponse

from cmdb.database import MongoDatabaseManager
from cmdb.models.user_model import CmdbUser
from cmdb.security.token.generator import TokenGenerator
from cmdb.models.location_model.cmdb_location import CmdbLocation
from cmdb.models.log_model.cmdb_meta_log import CmdbMetaLog
from cmdb.models.log_model.cmdb_object_relation_log import CmdbObjectRelationLog
from cmdb.models.object_model import CmdbObject
from cmdb.models.object_relation_model.cmdb_object_relation import CmdbObjectRelation

from tests.load.load_constants import LoadTier, ScenarioStatus
from tests.load.load_generator import LoadDataset
from tests.load.load_probe import CommandRecorder, PlanSummary, access_reads, plan_summary, time_runs
from tests.load.load_report import LoadReport, ScenarioResult
from tests.utils.flask_test_client import AUTHORIZATION_ENVIRON_KEY, RestAPITestClient


SNAPSHOT_COLLECTIONS: tuple[str, ...] = (CmdbObject.COLLECTION, CmdbMetaLog.COLLECTION, CmdbObjectRelation.COLLECTION,
                                        CmdbObjectRelationLog.COLLECTION, CmdbLocation.COLLECTION)


@dataclass
class LoadEnvironment:
    """
    Everything a load scenario uses

    Attributes:
        tier (LoadTier): The tier
        dbm (MongoDatabaseManager): The load database's manager - its default database is the load database
        name (str): The load database
        database (Database): The load database, for direct reads and plans
        dataset (LoadDataset): What was generated
        client (RestAPITestClient): A REST client of an app bound to the load database, as the administrator
        recorder (CommandRecorder): The command recorder
        report (LoadReport): The run's report
        tokens (dict[int, str]): The signed Bearer header of every user a scenario sent a request as
    """
    tier: LoadTier
    dbm: MongoDatabaseManager
    name: str
    database: Database
    dataset: LoadDataset
    client: RestAPITestClient
    recorder: CommandRecorder
    report: LoadReport
    tokens: dict[int, str] = field(default_factory=dict)


    def as_user(self, user: CmdbUser | None) -> dict[str, Any]:
        """
        The client keywords that send a request as a user - its token signed once and kept, so a timed run never
        pays for the signature (the client's ``user=`` signs a new one per request); None is the administrator

        Args:
            user (CmdbUser | None): The user

        Returns:
            dict[str, Any]: The keywords
        """
        if user is None:
            return {}

        if user.public_id not in self.tokens:
            token: bytes = TokenGenerator(self.dbm).generate_token(payload={'user': {'public_id': user.public_id}})
            self.tokens[user.public_id] = f'Bearer {token.decode("UTF-8")}'

        return {'environ_overrides': {AUTHORIZATION_ENVIRON_KEY: self.tokens[user.public_id]}}


    def budget(self, smoke_seconds: float) -> float:
        """
        A scenario's budget at this tier

        Args:
            smoke_seconds (float): The budget at the smoke tier

        Returns:
            float: The budget, scaled by the tier
        """
        return smoke_seconds * self.tier.budget_factor


def measure(env: LoadEnvironment, area: str, scenario: str, action: Callable[[], Any], smoke_budget: float, *,
            explain: bool = True, counts: dict[str, int] | None = None, note: str = '', known: str = '',
            runs: int | None = None, warm_up: bool = True,
            reset: Callable[[], Any] | None = None) -> tuple[ScenarioResult, Any]:
    """
    Measures one scenario, adds its row to the report, and fails it when it ran over its budget

    The action runs once to warm up, once recorded (the access reads counted, the object reads explained when asked),
    then ``runs`` times timed. An action changing data must leave the data as it found it, so every run measures the
    same thing. A p95 over the budget fails the scenario - the budgets are generous, so only a clear regression fails -
    unless the cause is a known issue (``known``), which the row then names

    Args:
        env (LoadEnvironment): The load environment
        area (str): What the scenario belongs to (``reads``, ``writes``, ``administration``)
        scenario (str): What is measured
        action (Callable[[], Any]): The request (or call) - its answer is handed back
        smoke_budget (float): The p95 budget in seconds at the smoke tier
        explain (bool): Whether the object reads' plans are summed up
        counts (dict[str, int] | None): Sizes for the report
        note (str): A remark for the report
        known (str): The known issue a run over the budget is caused by
        runs (int | None): The timed runs; None takes the tier's (``LoadTier.runs``)
        warm_up (bool): Whether an untimed run goes first
        reset (Callable[[], Any] | None): Undoes one run of a writing action - after every run, never timed

    Raises:
        AssertionError: When the p95 ran over the budget and no known entry explains it

    Returns:
        tuple[ScenarioResult, Any]: The report row, the recorded run's answer
    """
    def _reset() -> None:
        if reset is not None:
            reset()

    if warm_up:
        action()
        _reset()

    with env.recorder.record() as commands:
        answer: Any = action()

    _reset()

    plan: PlanSummary | None = plan_summary(env.database, commands) if explain else None
    timing = time_runs(action, env.tier.runs if runs is None else runs, reset)
    result = ScenarioResult(area, scenario, timing, env.budget(smoke_budget), access_reads(commands), plan,
                            dict(counts or {}), ScenarioStatus.OK, note)

    if result.over_budget:
        result.status = ScenarioStatus.KNOWN_PROBLEM if known else ScenarioStatus.OVER_BUDGET
        result.note = ', '.join(part for part in (note, known) if part)

    env.report.add(result)

    assert result.status != ScenarioStatus.OVER_BUDGET, result.as_markdown()

    return result, answer


@dataclass
class Snapshot:
    """
    What a writing scenario undoes after each run: the named objects and their location nodes as they were stored,
    and everything a run created after the snapshot - objects, location nodes, edit logs, object relations, by their
    public_id

    Attributes:
        database (Database): The load database
        object_ids (list[int]): The objects a run changes or deletes
    """
    database: Database
    object_ids: list[int]
    saved: list[dict[str, Any]] = field(default_factory=list)
    saved_nodes: list[dict[str, Any]] = field(default_factory=list)
    marks: dict[str, int] = field(default_factory=dict)


    def take(self) -> 'Snapshot':
        """
        Reads the objects and the highest public_id of each collection a run may add to

        Returns:
            Snapshot: Itself
        """
        self.saved = list(self.database[CmdbObject.COLLECTION].find({'public_id': {'$in': self.object_ids}}))
        self.saved_nodes = list(self.database[CmdbLocation.COLLECTION].find({'object_id': {'$in': self.object_ids}}))

        for collection in SNAPSHOT_COLLECTIONS:
            highest: dict[str, Any] | None = self.database[collection].find_one(
                {}, {'public_id': 1}, sort=[('public_id', -1)])
            self.marks[collection] = highest['public_id'] if highest else 0

        return self


    def restore(self) -> None:
        """Puts the objects back as they were and removes what was added after the snapshot"""
        objects = self.database[CmdbObject.COLLECTION]
        objects.delete_many({'public_id': {'$in': self.object_ids}})

        if self.saved:
            objects.insert_many([dict(document) for document in self.saved])

        nodes = self.database[CmdbLocation.COLLECTION]
        nodes.delete_many({'object_id': {'$in': self.object_ids}})

        if self.saved_nodes:
            nodes.insert_many([dict(document) for document in self.saved_nodes])

        for collection, mark in self.marks.items():
            self.database[collection].delete_many({'public_id': {'$gt': mark}})


def json_of(response: TestResponse) -> Any:
    """
    The JSON body of a response that has to have succeeded

    Args:
        response (TestResponse): The answer

    Raises:
        AssertionError: For an answer that is no success

    Returns:
        Any: The body
    """
    assert response.status_code < 300, f'{response.status_code}: {response.get_data(as_text=True)[:500]}'

    return response.get_json()
