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
What a field class name may be - pure, shared by the field class schema, a scope role's granted classes and a Field
Rule trigger naming a class

A name is free text: not blank, no leading or trailing whitespace, at most ``NAME_MAX_LENGTH`` characters. A reference
must match the stored name exactly, so a name carrying surrounding whitespace is refused rather than trimmed. The
built-in class's name is reserved in any casing - judged apart, because a Field Rule trigger may name it
"""
from cmdb.models.access_model.access_constants import (
    NAME_MAX_LENGTH,
    NOT_BLANK_MSG,
    SURROUNDING_WHITESPACE_MSG,
    SYSTEM_FIELD_CLASS,
    TOO_LONG_MSG,
)
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'field_class_name_problem',
    'is_reserved_field_class',
]


def field_class_name_problem(name: str) -> str | None:
    """
    Judges the shape of a field class name - the reserved name is ``is_reserved_field_class``'s

    Args:
        name (str): The name

    Returns:
        str | None: The problem, or None for a well-formed name
    """
    if not name.strip():
        return NOT_BLANK_MSG

    if name != name.strip():
        return SURROUNDING_WHITESPACE_MSG

    if len(name) > NAME_MAX_LENGTH:
        return TOO_LONG_MSG.format(limit=NAME_MAX_LENGTH)

    return None


def is_reserved_field_class(name: str) -> bool:
    """
    Whether a name is the built-in field class's, in any casing - no stored class or scope role may take it

    Args:
        name (str): The name

    Returns:
        bool: True for the reserved name
    """
    return name.casefold() == SYSTEM_FIELD_CLASS.casefold()
