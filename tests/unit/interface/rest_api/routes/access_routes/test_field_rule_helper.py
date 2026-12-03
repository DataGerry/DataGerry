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
Unit tests for the stored-rule reach check of the Field Rule routes (``abort_unless_stored_rule_within_reach``)

An administrator is exempt and reads nothing; anyone else has the rule as stored judged against their grants on the
rule's Types, and a field beyond their reach is one 400 worded for the stored rule
"""
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import BadRequest

from cmdb.models.user_model import CmdbUser
from cmdb.framework.field_rules import FieldRuleMessage
from cmdb.interface.rest_api.routes.access_routes import field_rule_helper
from cmdb.interface.rest_api.routes.access_routes.field_rule_helper import abort_unless_stored_rule_within_reach
# -------------------------------------------------------------------------------------------------------------------- #

ADMIN_GROUP_ID: int = 1
EDITOR_GROUP_ID: int = 7
SERVER_TYPE_ID: int = 5
SERVER_DOCUMENT: dict[str, Any] = {'public_id': SERVER_TYPE_ID, 'fields': [{'name': 'code'}]}
STORED_RULE: dict[str, Any] = {'public_id': 3, 'types': [SERVER_TYPE_ID], 'set': {'code': 'ABC'}}
PROBLEM: str = 'beyond'
CALLER_ID: int = 42


def _user(group_id: int) -> CmdbUser:
    """A caller in one group"""
    return CmdbUser(public_id=CALLER_ID, user_name='rule-editor', active=True, group_ids=[group_id])


@pytest.fixture(name='calls')
def fixture_calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Stubs the Type read, the grants and the reach judgement; records what the judgement was asked"""
    calls: dict[str, Any] = {'problems': []}
    types: MagicMock = MagicMock()
    types.find.return_value = [SERVER_DOCUMENT]
    calls['types'] = types
    monkeypatch.setattr(field_rule_helper.ManagerProvider, 'get_manager', lambda *_args: types)
    monkeypatch.setattr(field_rule_helper, 'load_grants', lambda user: ('grants', user.public_id))

    def _reach(grants: Any, rule: Any, documents: Any, message: Any) -> list[str]:
        calls['asked'] = (grants, rule, documents, message)

        return calls['problems']

    monkeypatch.setattr(field_rule_helper, 'reach_problems', _reach)

    return calls


def test_an_administrator_reads_nothing(calls: dict[str, Any]) -> None:
    """Exempt, as for a written rule"""
    abort_unless_stored_rule_within_reach(_user(ADMIN_GROUP_ID), STORED_RULE)

    calls['types'].find.assert_not_called()
    assert 'asked' not in calls


def test_the_stored_rule_is_judged_with_its_own_wording(calls: dict[str, Any]) -> None:
    """The rule's Types read, the caller's grants, the stored message"""
    abort_unless_stored_rule_within_reach(_user(EDITOR_GROUP_ID), STORED_RULE)

    assert calls['asked'] == (('grants', CALLER_ID), STORED_RULE, [SERVER_DOCUMENT],
                              FieldRuleMessage.STORED_BEYOND_REACH)


def test_a_field_beyond_reach_is_a_400(calls: dict[str, Any]) -> None:
    """The problem is the answer's message"""
    calls['problems'] = [PROBLEM]

    with pytest.raises(BadRequest) as refused:
        abort_unless_stored_rule_within_reach(_user(EDITOR_GROUP_ID), STORED_RULE)

    assert PROBLEM in refused.value.description
