# DATAGERRY - OpenSource Enterprise CMDB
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
Unit tests for the field kinds a CmdbRelation may declare (``get_cmdb_relation_schema``)

Every ``FieldType`` but an icon: an icon's value is converted from an upload on the object writes only
"""
import pytest

from cmdb.class_schema.relation_model.cmdb_relation_schema import get_cmdb_relation_schema
from cmdb.models.type_model.field_type_enum import FieldType
# -------------------------------------------------------------------------------------------------------------------- #


def _allowed_kinds() -> list[str]:
    """The kinds a relation field's ``type`` may take"""
    return get_cmdb_relation_schema()['fields']['schema']['schema']['type']['allowed']


@pytest.mark.parametrize('kind', [kind for kind in FieldType if kind != FieldType.ICON], ids=lambda kind: kind.value)
def test_every_other_kind_is_allowed(kind: FieldType) -> None:
    """Derived from the enum"""
    assert kind.value in _allowed_kinds()


def test_an_icon_is_not_allowed() -> None:
    """No conversion path on the relation writes"""
    assert FieldType.ICON.value not in _allowed_kinds()
