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
The declared default values of a Type's fields, read once per request

A field's default is stored on its definition under ``FieldKey.VALUE``. The edit check reads it only for a write that
fills an empty field: filling a field with its declared default is no change of the editor's (a form fills the default
into a field an API or import write left empty), so it needs no right to write that field
"""
from typing import Any

from cmdb.utils import is_strict_int, request_cache
from cmdb.manager import TypesManager
from cmdb.manager.manager_provider_model import ManagerProvider, ManagerType
from cmdb.models.type_model import TypeSchemaKey
from cmdb.models.type_model.field_key_enum import FieldKey
from cmdb.models.user_model import CmdbUser
from cmdb.framework.object_required_fields import is_value_missing
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'FIELD_DEFAULTS_CACHE_KEY',
    'defaults_of_fields',
    'type_field_defaults',
]

# The request cache the defaults of each Type are kept under
FIELD_DEFAULTS_CACHE_KEY: str = 'type-field-defaults'
_PROJECTION: dict[str, int] = {'_id': 0, f'{TypeSchemaKey.FIELDS.value}.{FieldKey.NAME.value}': 1,
                               f'{TypeSchemaKey.FIELDS.value}.{FieldKey.VALUE.value}': 1}


def defaults_of_fields(fields: Any) -> dict[str, Any]:
    """
    The declared defaults of a field definition list - pure

    Args:
        fields (Any): A Type's ``fields``

    Returns:
        dict[str, Any]: ``{field name: default}`` for every field declaring a default that is not empty
    """
    return {field[FieldKey.NAME.value]: field[FieldKey.VALUE.value] for field in fields or []
            if isinstance(field, dict) and isinstance(field.get(FieldKey.NAME.value), str)
            and not is_value_missing(field.get(FieldKey.VALUE.value))}


def type_field_defaults(user: CmdbUser, type_id: Any) -> dict[str, Any]:
    """
    The declared defaults of a Type's fields, once per request

    Args:
        user (CmdbUser): The user the request is made for - names the tenant
        type_id (Any): The Type; anything that is no id has none

    Raises:
        TypesManagerGetError | BaseManagerGetError: When the Type could not be read

    Returns:
        dict[str, Any]: ``{field name: default}``; empty for a Type without defaults, or none
    """
    if not is_strict_int(type_id):
        return {}

    cache: dict[Any, Any] | None = request_cache(FIELD_DEFAULTS_CACHE_KEY)
    key: tuple[Any, ...] = (ManagerProvider.tenant_database(user), type_id)

    if cache is not None and key in cache:
        return cache[key]

    types_manager: TypesManager = ManagerProvider.get_manager(ManagerType.TYPES, user)
    found: list[dict[str, Any]] = types_manager.find(criteria={TypeSchemaKey.PUBLIC_ID.value: type_id},
                                                     projection=_PROJECTION)
    defaults: dict[str, Any] = defaults_of_fields(found[0].get(TypeSchemaKey.FIELDS.value)) if found else {}

    if cache is not None:
        cache[key] = defaults

    return defaults
