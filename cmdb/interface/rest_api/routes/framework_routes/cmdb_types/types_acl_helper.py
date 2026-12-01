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
A type write may carry no ``acl`` - access is managed through the access rules; and its fields' class and audit flag
only as stored - the Field Protection routes set them (``guard_field_protection``)

A CmdbType carries no ``acl``: the access engine decides on the scope roles and assignments, and no Type answer shows
a block. A write sending one is refused (400) - it would change nothing and say otherwise. The write schemas name the
key (``TYPE_ACL_REFUSED_RULE``) only so the validator keeps it for this refusal instead of dropping it unseen
"""
from typing import Any

from flask import abort

from cmdb.framework.access_rules.field_protection_rules import protection_problems, template_owned_field_names
from cmdb.models.type_model import LEGACY_ACL_KEY, CmdbType
from cmdb.models.type_model.type_schema_key_enum import TypeSchemaKey
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import (
    TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__ = ['abort_if_acl_sent', 'guard_field_protection']


def abort_if_acl_sent(data: dict[str, Any]) -> None:
    """
    Refuses a type write sending an ``acl`` - whatever its value, also the old switched-off default

    Args:
        data (dict[str, Any]): The type payload

    Raises:
        HTTPException: 400 when the payload carries the key
    """
    if LEGACY_ACL_KEY in data:
        abort(400, TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE)


def guard_field_protection(data: dict[str, Any], old_type: CmdbType | None = None) -> None:
    """
    Accepts the field classes and audit flags of a type write only as stored, then keeps the stored ones

    Args:
        data (dict[str, Any]): The type payload after the template reconciliation, changed in place
        old_type (CmdbType | None): The stored Type; None for a create

    Raises:
        HTTPException: 400 naming each field sending another class or flag than stored
    """
    problems: list[str] = protection_problems(data.get(TypeSchemaKey.FIELDS.value) or [],
                                              old_type.get_fields() if old_type is not None else [],
                                              template_owned_field_names(data))

    if problems:
        abort(400, ' '.join(problems))
