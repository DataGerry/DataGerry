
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
"""
The names and numbers of the load-test harness: the tiers, the scratch database guard, the report location and the
budgets every scenario is judged by
"""
from dataclasses import dataclass

from cmdb.utils import BaseStrEnum

# ------------------------------------------------------ OPTIONS ----------------------------------------------------- #

RUN_LOAD_OPTION: str = '--run-load'
LOAD_TIER_OPTION: str = '--load-tier'
LOAD_MARKER: str = 'load'
LOAD_MARKER_HELP: str = f'{LOAD_MARKER}: a load test of the access checks - runs only with {RUN_LOAD_OPTION}'
SKIP_REASON: str = f'a load test - runs only with {RUN_LOAD_OPTION}'
LOAD_FOLDER: str = 'load'
UNIT_FOLDER: str = 'unit'


class LoadTierName(BaseStrEnum):
    """The sizes a load run generates"""
    SMOKE = 'smoke'
    STANDARD = 'standard'
    LARGE = 'large'


DEFAULT_TIER: LoadTierName = LoadTierName.STANDARD


@dataclass(frozen=True)
class LoadTier:
    """
    One size of the generated database

    Attributes:
        name (LoadTierName): The tier
        objects (int): How many objects are stored in all - locations, networks and persons included
        location_branching (int): Children per location node, five levels deep
        subnets (int): Subnets, spread over the supernets
        budget_factor (float): Every scenario's time budget is multiplied by it
        runs (int): Timed runs per scenario
        bulk_targets (int): Objects one bulk PATCH changes
        import_rows (int): Rows one object import writes
        history_entries (int): Change history entries seeded for the history list and export
    """
    name: LoadTierName
    objects: int
    location_branching: int
    subnets: int
    budget_factor: float
    runs: int = 5
    bulk_targets: int = 5_000
    import_rows: int = 10_000
    history_entries: int = 100_000


# The smoke tier is the quick regression check - about 1-2 min: fewer timed runs, the heavy writes and the history
# at a tenth of the full volumes. The standard and the large tier measure at the full volumes (bulk PATCH 5,000,
# import 10,000, history 100,000)
TIERS: dict[LoadTierName, LoadTier] = {
    LoadTierName.SMOKE: LoadTier(LoadTierName.SMOKE, 10_000, 2, 64, 1.0, runs=3, bulk_targets=500, import_rows=1_000,
                                 history_entries=10_000),
    LoadTierName.STANDARD: LoadTier(LoadTierName.STANDARD, 100_000, 4, 512, 4.0),
    LoadTierName.LARGE: LoadTier(LoadTierName.LARGE, 1_000_000, 6, 4096, 30.0),
}

# --------------------------------------------------- SCRATCH DATABASE ----------------------------------------------- #

LOAD_DATABASE_SUFFIX: str = '-load'
NOT_A_LOAD_DATABASE_MESSAGE: str = "Refusing to use '{name}' as the load database - its name must end in '-load'"
CLOUD_MODE_MESSAGE: str = "Refusing to run the load tests in cloud mode - the scratch database could be a tenant's"

# ------------------------------------------------------ REPORT ------------------------------------------------------ #

REPORT_DIRECTORY: str = 'target/load'
REPORT_JSON_NAME: str = 'load_report_{tier}.json'
REPORT_MARKDOWN_NAME: str = 'load_report_{tier}.md'

# ------------------------------------------------------ MEASURING --------------------------------------------------- #

RUNS_PER_SCENARIO: int = 5
P95_QUANTILE: float = 0.95
GENERATION_SEED: int = 1616
WRITE_BATCH_SIZE: int = 5_000
SCOPE_REFRESH_BATCH_SIZE: int = 1_000


class ScenarioStatus(BaseStrEnum):
    """How a scenario ended"""
    OK = 'ok'
    OVER_BUDGET = 'over budget'
    KNOWN_PROBLEM = 'known problem'
