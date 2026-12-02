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
Unit tests for objects_person_selector_helper.validate_person_selector_values with the Field Rules' changes

Pinned: the selectors a rule wrote reach the rule as the server-written set; without changes the set is empty
"""
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects import objects_person_selector_helper as helper
# -------------------------------------------------------------------------------------------------------------------- #

CHANGES: list[dict[str, Any]] = [{'rule_id': 1, 'rule_name': 'stamp', 'field': 'owner', 'before': None, 'after': 7},
                                 {'rule_id': 2, 'rule_name': 'note', 'field': 'note', 'before': '', 'after': 'x'}]


@pytest.mark.parametrize('changes, expected', [(CHANGES, {'owner', 'note'}), (None, set())],
                         ids=['rule-changes', 'none'])
def test_the_rule_written_fields_are_the_server_set(changes: Any, expected: set[str]) -> None:
    """Passed to the rule as its last argument"""
    with patch.object(helper, 'check_person_selector_values', return_value=None) as check, \
         patch.object(helper, 'hidden_types_of'):
        helper.validate_person_selector_values(MagicMock(), MagicMock(), MagicMock(), {}, MagicMock(),
                                               rule_changes=changes)

    assert check.call_args.args[-1] == expected
