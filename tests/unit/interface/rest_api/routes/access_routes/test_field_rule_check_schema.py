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
Unit tests for access_route_constants.FIELD_RULE_CHECK_SCHEMA - the body of ``POST /access/field_rules/check``

The check is the create's body without judging the name: an empty, missing, null or free-text name passes, while the
rest of the rule is validated exactly as a create validates it, and the create itself still requires a slug
"""
from typing import Any

import pytest
from cerberus import Validator  #type: ignore

from cmdb.interface.rest_api.routes.access_routes.access_route_constants import (
    FIELD_RULE_CHECK_SCHEMA,
    FIELD_RULE_CREATE_SCHEMA,
)
# -------------------------------------------------------------------------------------------------------------------- #

RULE: dict[str, Any] = {'name': 'review-stamp', 'types': [5], 'when': {'changed': ['host']},
                        'set': {'reviewed_at': '${now}'}}


def _valid(schema: dict[str, Any], body: dict[str, Any]) -> bool:
    """Validated the way the route's blueprint validates"""
    return Validator(schema, purge_unknown=True).validate(body)


@pytest.mark.parametrize('name', ['', None, 'Not A Slug', 'review-stamp'], ids=['empty', 'null', 'free-text', 'slug'])
def test_the_check_takes_any_name(name: str | None) -> None:
    """The dialog checks a rule before its name is typed"""
    assert _valid(FIELD_RULE_CHECK_SCHEMA, {**RULE, 'name': name})


def test_the_check_takes_no_name() -> None:
    """Left out entirely"""
    assert _valid(FIELD_RULE_CHECK_SCHEMA, {key: value for key, value in RULE.items() if key != 'name'})


def test_the_rest_of_the_rule_is_still_validated() -> None:
    """A malformed trigger fails the check as it fails a create"""
    assert not _valid(FIELD_RULE_CHECK_SCHEMA, {**RULE, 'name': '', 'when': []})


@pytest.mark.parametrize('name', ['', 'Not A Slug'], ids=['empty', 'free-text'])
def test_the_create_still_requires_a_slug(name: str) -> None:
    """Only the check is lenient"""
    assert not _valid(FIELD_RULE_CREATE_SCHEMA, {**RULE, 'name': name})
