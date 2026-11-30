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
The load run's session: the tier, the scratch database generated once, a REST client bound to it, the report

Only reached with ``--run-load`` - without it every test here is skipped before a fixture runs. The database is
generated once per run; a scenario that writes undoes its writes, so the next one measures the same data.
The report is written to ``target/load/`` when the session ends, also after a failure
"""
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from cmdb.database import MongoDatabaseManager
from cmdb.interface.rest_api.init_rest_api import create_rest_api
from cmdb.manager.license_manager.license_service import LicenseService
from cmdb.models.group_model import ADMIN_GROUP_ID
from cmdb.models.user_model import CmdbUser

from tests.load.load_constants import GENERATION_SEED, LOAD_TIER_OPTION, REPORT_DIRECTORY, TIERS, LoadTierName
from tests.load.load_database import boot_load_database, drop_load_database, load_database_name
from tests.load.load_generator import write_dataset
from tests.load.load_probe import command_recorder
from tests.load.load_report import LoadReport
from tests.load.load_scenarios import LoadEnvironment
from tests.utils.flask_test_client import RestAPITestClient

ADMIN_USER_NAME: str = 'admin'


@pytest.fixture(scope='session', name='load_env')
def fixture_load_env(request: pytest.FixtureRequest, mongodb_parameters: tuple) -> Iterator[LoadEnvironment]:
    """
    Boots and fills the load database, builds a REST app on it, and writes the report at the end

    Every licensed feature is switched on for the run - the export, import and report routes are measured too

    Args:
        request (pytest.FixtureRequest): The session
        mongodb_parameters (tuple): Host, port and test database

    Yields:
        LoadEnvironment: The environment
    """
    host, port, test_database = mongodb_parameters
    tier = TIERS[LoadTierName(request.config.getoption(LOAD_TIER_OPTION))]
    name: str = load_database_name(test_database)
    recorder = command_recorder()
    recorder.database = name
    dbm = MongoDatabaseManager(host, port, name)
    report = LoadReport(tier.name.value)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(LicenseService, 'has_feature', lambda _self, _feature: True)

        try:
            boot_load_database(dbm, name)
            started: float = time.perf_counter()
            dataset = write_dataset(dbm, name, tier, GENERATION_SEED)
            report.generation_seconds = time.perf_counter() - started
            report.dataset = dataset.counts
            api = create_rest_api(dbm)
            api.test_client_class = RestAPITestClient
            client = api.test_client(database_manager=dbm, default_auth_user=CmdbUser(
                public_id=CmdbUser.ADMIN_PUBLIC_ID, user_name=ADMIN_USER_NAME, active=True,
                group_ids=[ADMIN_GROUP_ID]))

            yield LoadEnvironment(tier, dbm, name, dbm.connector.client[name], dataset, client, recorder, report)
        finally:
            report.write(Path(str(request.config.rootpath)) / REPORT_DIRECTORY)
            drop_load_database(dbm, name)
            dbm.close()
