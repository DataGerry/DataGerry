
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
The opt-in switch of the load tests - a pytest plugin the root ``conftest`` lists, so its options exist whatever path
pytest is started with

``--run-load`` runs them, ``--load-tier`` picks the size. Every test collected from ``tests/load/`` is marked ``load``
and, without ``--run-load``, skipped: ``pytest.ini`` collects the whole ``tests`` tree, and a load test must never run
inside the normal suite (or its CI job). The harness's own unit tests live under ``tests/unit/`` and are not affected
"""
from pathlib import Path
from typing import Any

import pytest

from tests.load.load_constants import (
    DEFAULT_TIER,
    LOAD_FOLDER,
    LOAD_MARKER,
    LOAD_MARKER_HELP,
    LOAD_TIER_OPTION,
    RUN_LOAD_OPTION,
    SKIP_REASON,
    LoadTierName,
)

TESTS_FOLDER: str = 'tests'


def pytest_addoption(parser: pytest.Parser) -> None:
    """
    Adds ``--run-load`` and ``--load-tier``

    Args:
        parser (pytest.Parser): The pytest argument parser
    """
    parser.addoption(RUN_LOAD_OPTION, action='store_true', default=False,
                     help='Run the load tests of the access checks (tests/load)')
    parser.addoption(LOAD_TIER_OPTION, action='store', default=DEFAULT_TIER.value,
                     choices=[tier.value for tier in LoadTierName],
                     help='The size of the generated load database')


def pytest_configure(config: pytest.Config) -> None:
    """
    Registers the ``load`` marker

    Args:
        config (pytest.Config): The pytest configuration
    """
    config.addinivalue_line('markers', LOAD_MARKER_HELP)


def is_load_test_path(path: Path) -> bool:
    """
    Whether a collected test file lies in the load-test folder (``tests/load/``)

    Args:
        path (Path): The test file

    Returns:
        bool: True for a file below ``tests/load``
    """
    parts: tuple[str, ...] = path.parts

    return any(parts[index] == TESTS_FOLDER and parts[index + 1] == LOAD_FOLDER for index in range(len(parts) - 1))


def pytest_collection_modifyitems(config: pytest.Config, items: list[Any]) -> None:
    """
    Marks every test of ``tests/load/`` as a load test, and skips the load tests unless ``--run-load`` was given

    Args:
        config (pytest.Config): The pytest configuration
        items (list[Any]): The collected tests
    """
    run_load: bool = bool(config.getoption(RUN_LOAD_OPTION))
    skip = pytest.mark.skip(reason=SKIP_REASON)

    for item in items:
        if is_load_test_path(Path(str(item.path))):
            item.add_marker(LOAD_MARKER)

        if not run_load and item.get_closest_marker(LOAD_MARKER) is not None:
            item.add_marker(skip)
