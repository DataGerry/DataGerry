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
Unit tests for cmdb.framework.field_rules.rule_values - pure

On save (``cast_rule_value``): a select / radio value must be one of the options as text - a list or a dict is refused
like a value no option names, never a crash; a relative date is refused (it names no day to write); the two tokens only
on the kinds they fit; a multi-value person field takes a list of ids; a link must be a safe address. On a write
(``resolve_rule_value``): a date literal and ``${now}`` on a date become naive midnight UTC - the way stored dates are
read back -, ``${now}`` on a text the ISO instant, ``${user.person}`` the person or nothing
"""
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from cmdb.framework.field_rules import RuleToken, resolve_rule_value
from cmdb.framework.field_rules.rule_values import RELATIVE_DATE_PROBLEM, cast_rule_value
from cmdb.framework.scope_compiler import MULTIPLE_PERSON_KIND, ScopeField
# -------------------------------------------------------------------------------------------------------------------- #

SELECT: ScopeField = ScopeField('select', frozenset({'on', 'off'}))
DATE: ScopeField = ScopeField('date')
TEXT: ScopeField = ScopeField('text')
PERSON: ScopeField = ScopeField('person', selectable=frozenset({'PERSON'}))
NOW: datetime = datetime(2026, 11, 26, 23, 30, tzinfo=timezone(timedelta(hours=-2)))
PERSON_ID: int = 501


class TestCastRuleValue:
    """What a rule may store"""

    @pytest.mark.parametrize('value', [['on'], {'on': 1}, 'maybe', 1], ids=['list', 'dict', 'unknown', 'number'])
    def test_a_choice_must_be_an_option_as_text(self, value: Any) -> None:
        """Refused with the field's message, never a TypeError"""
        with pytest.raises(ValueError, match='is no option'):
            cast_rule_value('state', SELECT, value)

    def test_an_option_is_kept(self) -> None:
        """As sent"""
        assert cast_rule_value('state', SELECT, 'on') == 'on'

    def test_a_relative_date_is_refused(self) -> None:
        """It names no day to write"""
        with pytest.raises(ValueError, match=RELATIVE_DATE_PROBLEM):
            cast_rule_value('seen', DATE, {'days_ago': 3})

    def test_a_date_literal_is_kept(self) -> None:
        """The day as text"""
        assert cast_rule_value('seen', DATE, '2026-01-02') == '2026-01-02'

    @pytest.mark.parametrize('field, token', [
        (DATE, RuleToken.NOW.value), (TEXT, RuleToken.NOW.value), (PERSON, RuleToken.USER_PERSON.value),
    ], ids=['now-on-date', 'now-on-text', 'person-on-person'])
    def test_a_token_on_a_kind_it_fits_is_kept(self, field: ScopeField, token: str) -> None:
        """Stored as the token"""
        assert cast_rule_value('f', field, token) == token

    @pytest.mark.parametrize('field, token', [
        (SELECT, RuleToken.NOW.value), (TEXT, RuleToken.USER_PERSON.value),
    ], ids=['now-on-select', 'person-on-text'])
    def test_a_token_on_another_kind_is_refused(self, field: ScopeField, token: str) -> None:
        """Named in the message"""
        with pytest.raises(ValueError, match='f'):
            cast_rule_value('f', field, token)

    def test_a_multi_person_field_takes_a_list(self) -> None:
        """Each id cast; a single id refused"""
        field: ScopeField = ScopeField(MULTIPLE_PERSON_KIND)

        assert cast_rule_value('team', field, [7, 8]) == [7, 8]

        with pytest.raises(ValueError):
            cast_rule_value('team', field, 7)

    def test_none_is_kept(self) -> None:
        """A rule may empty a field"""
        assert cast_rule_value('state', SELECT, None) is None


class TestResolveRuleValue:
    """What a stored value writes"""

    def test_a_date_literal_is_naive_midnight(self) -> None:
        """As stored dates are read back"""
        assert resolve_rule_value('2026-01-02', 'date', NOW, None) == datetime(2026, 1, 2)

    def test_now_on_a_date_is_the_utc_day(self) -> None:
        """23:30 at UTC-2 is the next day in UTC"""
        assert resolve_rule_value(RuleToken.NOW.value, 'date', NOW, None) == datetime(2026, 11, 27)

    def test_now_on_a_text_is_the_instant(self) -> None:
        """ISO, as given"""
        assert resolve_rule_value(RuleToken.NOW.value, 'text', NOW, None) == NOW.isoformat()

    @pytest.mark.parametrize('kind, person_id, expected', [
        ('person', PERSON_ID, PERSON_ID), ('person', None, None),
        (MULTIPLE_PERSON_KIND, PERSON_ID, [PERSON_ID]), (MULTIPLE_PERSON_KIND, None, []),
    ], ids=['single', 'single-none', 'multiple', 'multiple-none'])
    def test_the_user_s_person(self, kind: str, person_id: int | None, expected: Any) -> None:
        """Nothing when the writer has no person"""
        assert resolve_rule_value(RuleToken.USER_PERSON.value, kind, NOW, person_id) == expected
