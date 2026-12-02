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
Messages, pattern anchors and time budgets of the CmdbObject field value rules

The rules themselves live in cmdb.framework.object_field_value_rules; the length caps they apply are
the CmdbType's (``cmdb.models.type_model.type_constants.FIELD_VALUE_MAX_LENGTHS``)
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

# The anchors the object form's pattern validator adds to a pattern that lacks them
PATTERN_START_ANCHOR: str = '^'
PATTERN_END_ANCHOR: str = '$'

# The longest one field pattern may run against one value, in seconds. A field's pattern is written by whoever may
# edit the type and run against values anyone with object rights supplies, so a catastrophically backtracking one
# must not hold a worker: an ordinary pattern answers in microseconds
PATTERN_MATCH_TIMEOUT_SECONDS: float = 0.1

# The longest all the pattern checks of ONE write may run together, in seconds - so a write over many patterned
# fields or multi-data rows cannot add its per-match timeouts up. Once spent, the remaining checks are not run
PATTERN_WRITE_BUDGET_SECONDS: float = 1.0

# Appended to a message about a value inside a multi-data-section row
MDS_SECTION_SUFFIX: str = " in multi-data section '{section_id}'"

# Joins the messages of a Type or section-template write refused for its field defaults
FIELD_DEFAULT_ERROR_SEPARATOR: str = ' | '


class FieldValueError(BaseStrEnum):
    """
    Why a field value is refused

    Attributes:
        TOO_LONG: The value holds more characters than its field kind allows
        NOT_A_LINK: The value of a link field is no safe web address - ``problem`` says why
        NOT_AN_ICON: The value of an icon field is no icon the server could convert - ``problem`` says why
        PATTERN_MISMATCH: The value does not match the pattern its field declares
        PATTERN_TIMEOUT: The pattern could not decide within its time budget - the value is refused, since it
            could not be shown to match, but it is not called wrong
    """
    TOO_LONG = "Value of field '{field}' is {length} characters long, at most {max_length} are allowed"
    NOT_A_LINK = "Value of field '{field}' {problem}"
    NOT_AN_ICON = "Value of field '{field}' {problem}"
    PATTERN_MISMATCH = "Value of field '{field}' does not match the field's pattern '{regex}'"
    PATTERN_TIMEOUT = "Value of field '{field}' could not be checked against the field's pattern '{regex}' in time"


class FieldDefaultError(BaseStrEnum):
    """
    Why a field's declared default value is refused

    The same rules as FieldValueError, stated about the default a CmdbType or section-template field
    declares - the value every new object of it starts from

    Attributes:
        TOO_LONG: The default holds more characters than its field kind allows
        NOT_A_LINK: The default of a link field is no safe web address - ``problem`` says why
        NOT_AN_ICON: The default of an icon field is no icon the server could convert - ``problem`` says why
        PATTERN_MISMATCH: The default does not match the pattern its own field declares
        PATTERN_TIMEOUT: The pattern could not decide about the default within its time budget
    """
    TOO_LONG = "Default value of field '{field}' is {length} characters long, at most {max_length} are allowed"
    NOT_A_LINK = "Default value of field '{field}' {problem}"
    NOT_AN_ICON = "Default value of field '{field}' {problem}"
    PATTERN_MISMATCH = "Default value of field '{field}' does not match the field's pattern '{regex}'"
    PATTERN_TIMEOUT = (
        "Default value of field '{field}' could not be checked against the field's pattern '{regex}' in time"
    )


class PatternVerdict(BaseStrEnum):
    """
    What testing a value against its field's pattern decided

    Attributes:
        MATCH: The value matches
        MISMATCH: The value does not match
        TIMED_OUT: The pattern ran out of time (its own timeout, or the write's spent budget) before deciding
    """
    MATCH = 'match'
    MISMATCH = 'mismatch'
    TIMED_OUT = 'timed-out'


class FieldPatternError(BaseStrEnum):
    """
    Why a field's declared ``regex`` is refused on the CmdbType, section-template and type-import writes

    A field pattern is enforced twice: by the object form in the browser (JavaScript ``RegExp``, no flags) and by the
    object write on the server (Python ``regex``). A pattern the two read differently, or one only one of them can
    read, would make them disagree about the same value - so it is refused when it is written
    """
    NOT_A_STRING = "The pattern of field '{field}' must be text, not {kind}"
    NOT_COMPILABLE = "The pattern of field '{field}' cannot be compiled by the server: {detail}"
    DIALECT = (
        "The pattern of field '{field}' uses '{construct}', which the browser and the server read differently "
        "(or only one of them accepts) - write it without that construct"
    )


# The constructs the scanner reports, spelled as the refusal names them
DIALECT_ESCAPES: frozenset[str] = frozenset('pPAZzck')
DIALECT_CODE_POINT_ESCAPE: str = '\\u{'
DIALECT_POSIX_CLASS: str = '[:'
DIALECT_EMPTY_CLASS: str = '[]'
DIALECT_EMPTY_NEGATED_CLASS: str = '[^]'
DIALECT_OPEN_LOWER_BOUND: str = '{,n}'
DIALECT_POSSESSIVE_SUFFIX: str = '+'
# The group openers after '(?' both dialects read the same: non-capturing, lookahead, lookbehind, named group
PORTABLE_GROUP_OPENERS: tuple[str, ...] = (':', '=', '!', '<=', '<!')
