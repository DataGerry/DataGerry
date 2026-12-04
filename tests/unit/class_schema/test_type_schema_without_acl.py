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
Unit tests: a CmdbType's schema carries no ``acl``, and the type write schemas name it only to have it refused

The Type schema declares no ``acl`` key. The route write schemas (create and update) name it with a rule accepting any
value, so the validator - which purges unknown keys - keeps it for ``abort_if_acl_sent`` instead of dropping it unseen;
a schema built from the Type schema alone would drop it
"""
from typing import Any

import pytest
from cerberus import Validator

from cmdb.class_schema.write_schema_helper import build_write_schema
from cmdb.models.type_model import LEGACY_ACL_KEY, CmdbType
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import TYPE_ACL_REFUSED_RULE
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_routes import (
    TYPE_UPDATE_SCHEMA,
    TYPE_WRITE_SCHEMA,
)
# -------------------------------------------------------------------------------------------------------------------- #

SENT_VALUES: list[Any] = [{'activated': False, 'groups': {'includes': {}}}, {'activated': True}, None, 'on', []]
SENT_IDS: list[str] = ['the old default', 'activated', 'null', 'string', 'list']


def _kept(schema: dict[str, Any], acl: Any) -> tuple[bool, Any]:
    """Validates a payload carrying only ``acl``; answers whether the key survives and its errors"""
    validator = Validator(schema, purge_unknown=True)
    validator.validate({LEGACY_ACL_KEY: acl})

    return LEGACY_ACL_KEY in validator.document, validator.errors.get(LEGACY_ACL_KEY)


def test_the_type_schema_declares_no_acl() -> None:
    """No part of a CmdbType"""
    assert LEGACY_ACL_KEY not in CmdbType.SCHEMA


@pytest.mark.parametrize('schema', [TYPE_WRITE_SCHEMA, TYPE_UPDATE_SCHEMA], ids=['create', 'update'])
def test_the_write_schemas_name_it_with_the_refused_rule(schema: dict[str, Any]) -> None:
    """The one rule, on both writes"""
    assert schema[LEGACY_ACL_KEY] == TYPE_ACL_REFUSED_RULE


@pytest.mark.parametrize('acl', SENT_VALUES, ids=SENT_IDS)
@pytest.mark.parametrize('schema', [TYPE_WRITE_SCHEMA, TYPE_UPDATE_SCHEMA], ids=['create', 'update'])
def test_any_sent_value_survives_the_validator(schema: dict[str, Any], acl: Any) -> None:
    """Kept and not refused by the validator - the guard refuses it with the shared message"""
    assert _kept(schema, acl) == (True, None)


def test_a_schema_built_from_the_type_alone_would_drop_it() -> None:
    """Why the route names it: purged, the refusal could not happen"""
    assert _kept(build_write_schema(CmdbType.SCHEMA), {'activated': True})[0] is False
