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
The Type documents the access rules judge against - as much of a Type as a scope condition or a Field Rule reads, every
Type or the listed ones, each read once
"""
from collections.abc import Callable, Iterable, Mapping
from typing import Any

from cmdb.manager.types_manager import TypesManager
from cmdb.models.access_model import ALL_TYPES, FieldRuleKey
from cmdb.models.type_model import TypeSchemaKey
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'TYPE_FIELDS_PROJECTION',
    'type_documents',
    'rule_type_documents',
]

# The parts of a Type a scope condition or a Field Rule reads
TYPE_FIELDS_PROJECTION: dict[str, int] = {'_id': 0, TypeSchemaKey.PUBLIC_ID.value: 1, TypeSchemaKey.FIELDS.value: 1,
                                          TypeSchemaKey.RENDER_META.value: 1}


def type_documents(types_manager: TypesManager, type_ids: Any) -> list[dict[str, Any]]:
    """
    Every Type, or the listed ones, as much of them as a scope condition or a Field Rule reads - nothing read for no id

    Args:
        types_manager (TypesManager): The Types of the request's database
        type_ids (Any): ``ALL_TYPES`` or Type ids

    Raises:
        TypesManagerGetError: When the read fails

    Returns:
        list[dict[str, Any]]: The Type documents (``public_id``, ``fields``, ``render_meta``)
    """
    if type_ids == ALL_TYPES:
        return types_manager.find(criteria={}, projection=TYPE_FIELDS_PROJECTION)

    if not type_ids:
        return []

    return types_manager.find(criteria={TypeSchemaKey.PUBLIC_ID.value: {'$in': sorted(set(type_ids))}},
                              projection=TYPE_FIELDS_PROJECTION)


def rule_type_documents(types_manager: TypesManager, rules: Iterable[Mapping[str, Any]]
                        ) -> Callable[[Mapping[str, Any]], list[dict[str, Any]]]:
    """
    The Types of several Field Rules read at once - every Type when one of them covers every Type

    Args:
        types_manager (TypesManager): The Types of the request's database
        rules (Iterable[Mapping[str, Any]]): The rules

    Raises:
        TypesManagerGetError: When the read fails

    Returns:
        Callable[[Mapping[str, Any]], list[dict[str, Any]]]: Per rule, its Types' documents (a listed Type that is
            gone is left out)
    """
    listed_types: list[Any] = [rule.get(FieldRuleKey.TYPES.value) for rule in rules]
    every_type: bool = any(types == ALL_TYPES for types in listed_types)
    named: set[int] = {type_id for types in listed_types if types != ALL_TYPES for type_id in types or []}
    documents: list[dict[str, Any]] = type_documents(types_manager, ALL_TYPES if every_type else named)
    by_id: dict[Any, dict[str, Any]] = {document[TypeSchemaKey.PUBLIC_ID.value]: document for document in documents}

    def documents_of(rule: Mapping[str, Any]) -> list[dict[str, Any]]:
        """One rule's Types, as listed"""
        types: Any = rule.get(FieldRuleKey.TYPES.value)

        return documents if types == ALL_TYPES else [by_id[type_id] for type_id in types or [] if type_id in by_id]

    return documents_of
