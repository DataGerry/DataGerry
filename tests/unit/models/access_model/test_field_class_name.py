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
Unit tests for cmdb.models.access_model.field_class_name

Pure tests: a field class name is free text - not blank, no surrounding whitespace, at most NAME_MAX_LENGTH; the
built-in class's name is reserved in any casing, the whole name only
"""
import pytest

from cmdb.models.access_model import (
    NAME_MAX_LENGTH,
    NOT_BLANK_MSG,
    SURROUNDING_WHITESPACE_MSG,
    TOO_LONG_MSG,
    field_class_name_problem,
    is_reserved_field_class,
)
# -------------------------------------------------------------------------------------------------------------------- #


class TestFieldClassNameProblem:
    """The shape of a name - one message per problem."""

    @pytest.mark.parametrize('name', ['compliance', 'Finance data', '1st class', 'Prüfung / Annex A', 'a',
                                      'x' * NAME_MAX_LENGTH, 'system'],
                             ids=['slug', 'words', 'leading-digit', 'umlaut-punctuation', 'one-character', 'longest',
                                  'reserved-is-no-shape-problem'])
    def test_a_well_formed_name(self, name: str) -> None:
        """What a user types; the reserved name is judged apart"""
        assert field_class_name_problem(name) is None

    @pytest.mark.parametrize('name, problem', [
        ('', NOT_BLANK_MSG),
        (' \t\n', NOT_BLANK_MSG),
        (' Finance', SURROUNDING_WHITESPACE_MSG),
        ('Finance ', SURROUNDING_WHITESPACE_MSG),
        ('Finance\n', SURROUNDING_WHITESPACE_MSG),
        ('x' * (NAME_MAX_LENGTH + 1), TOO_LONG_MSG.format(limit=NAME_MAX_LENGTH)),
    ], ids=['empty', 'blank', 'leading', 'trailing', 'trailing-newline', 'too-long'])
    def test_a_malformed_name(self, name: str, problem: str) -> None:
        """Blank before whitespace before length"""
        assert field_class_name_problem(name) == problem

    def test_inner_whitespace_is_kept(self) -> None:
        """Only the ends are judged"""
        assert field_class_name_problem('Finance  data') is None


class TestIsReservedFieldClass:
    """The built-in class's name in any casing, the whole name only."""

    @pytest.mark.parametrize('name', ['system', 'System', 'SYSTEM', 'sYsTeM'])
    def test_reserved(self, name: str) -> None:
        """Every casing"""
        assert is_reserved_field_class(name) is True

    @pytest.mark.parametrize('name', ['systems', 'System owner', 'sys', ''])
    def test_not_reserved(self, name: str) -> None:
        """A name merely containing it, or a prefix"""
        assert is_reserved_field_class(name) is False
