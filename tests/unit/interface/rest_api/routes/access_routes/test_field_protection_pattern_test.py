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
Unit tests for field_protection_helper.test_pattern - the verdicts as the response spells them

The matcher is stood in for, so each verdict is answered on demand. Pinned: every sample answered once, in order, with
the verdict's wire value - ``match``, ``mismatch`` and ``timed-out`` (a hyphen, the clients read it literally)

The helper is reached through its module: imported by name, pytest would collect it as a test
"""
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.object_field_value_constants import PatternVerdict
from cmdb.interface.rest_api.routes.access_routes import field_protection_helper
# -------------------------------------------------------------------------------------------------------------------- #

PATTERN: str = '^[A-Z]+$'
SAMPLES: list[str] = ['ABC', 'abc', 'slow']
VERDICTS: dict[str, PatternVerdict] = {
    'ABC': PatternVerdict.MATCH, 'abc': PatternVerdict.MISMATCH, 'slow': PatternVerdict.TIMED_OUT,
}


def test_each_sample_is_answered_with_its_verdicts_wire_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """In the order sent; a timeout is spelled with a hyphen"""
    matcher = MagicMock(side_effect=lambda _rule, sample, _budget, _name: VERDICTS[sample])
    monkeypatch.setattr(field_protection_helper, 'match_field_pattern', matcher)

    answered: list[dict[str, Any]] = field_protection_helper.test_pattern(PATTERN, SAMPLES)

    assert answered == [{'value': 'ABC', 'verdict': 'match'}, {'value': 'abc', 'verdict': 'mismatch'},
                        {'value': 'slow', 'verdict': 'timed-out'}]
    assert matcher.call_count == len(SAMPLES)
