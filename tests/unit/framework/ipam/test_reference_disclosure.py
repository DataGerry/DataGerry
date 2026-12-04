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
Unit tests for cmdb.framework.ipam.reference_disclosure

What an IPAM refusal may say about the objects that caused it: the id description of a delete guard (readable ids,
then "and N more", then ", plus N object(s) you cannot see" - never reading as another id) and the caller's hidden
Types, read lazily and once. The module's names are pinned
"""
import inspect
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.models.access_model import ScopeOperation
from cmdb.framework.access_engine import DeniedTypes, ObjectReach
from cmdb.framework.ipam import reference_disclosure
from cmdb.framework.ipam.reference_disclosure import (
    describe_reference_ids,
    hidden_types_from,
    hidden_types_of,
    NO_HIDDEN_OBJECTS,
    HiddenObjects,
)
# -------------------------------------------------------------------------------------------------------------------- #

MODULE_PATH: str = 'cmdb.framework.ipam.reference_disclosure'
# The reader's judgement is the access engine's record read scope
SCOPE_PATH: str = 'cmdb.framework.access_engine.record_read_scope'
DENIED_TYPE_IDS: list[int] = [61, 62]


@pytest.mark.parametrize('listed, more, hidden, expected', [
    ([1, 2], 0, 0, '1, 2'),
    ([1, 2], 135, 0, '1, 2 and 135 more'),
    ([1], 0, 2, '1, plus 2 object(s) you cannot see'),
    ([1, 2], 135, 3, '1, 2 and 135 more, plus 3 object(s) you cannot see'),
    ([], 0, 3, '3 object(s) you cannot see'),
    ([], 0, 0, ''),
], ids=['listed', 'capped', 'listed-and-hidden', 'everything', 'hidden-only', 'nothing'])
def test_describe_reference_ids(listed: list[int], more: int, hidden: int, expected: str) -> None:
    """The hidden count never reads as another id"""
    assert describe_reference_ids(listed, more, hidden) == expected


def test_no_hidden_objects_hides_nothing() -> None:
    """A caller nothing is hidden from"""
    assert NO_HIDDEN_OBJECTS.hides_anything() is False


def _reach_with(full: DeniedTypes) -> ObjectReach:
    """A reach whose Types not held in full are the given ones"""
    return ObjectReach(full=full, unreachable=DeniedTypes(), conditional=False)


@pytest.mark.parametrize('full, expected', [
    (DeniedTypes(), False),
    (DeniedTypes(ids=frozenset(DENIED_TYPE_IDS)), True),
    (DeniedTypes(admitted=frozenset(DENIED_TYPE_IDS)), True),
], ids=['every-type-in-full', 'some-types-denied', 'every-type-restricted'])
def test_hides_anything_answers_from_the_grants_without_a_read(full: DeniedTypes, expected: bool) -> None:
    """The reach decides; no Type list and no object Type ids are read - 'every Type but some' counts as hiding"""
    with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach_with(full)) as reach, \
            patch(f'{SCOPE_PATH}.admitted_object_ids') as admission, \
            patch(f'{SCOPE_PATH}.scope_filter') as scope:
        assert hidden_types_of(MagicMock(name='user')).hides_anything() is expected

    reach.assert_called_once()
    admission.assert_not_called()
    scope.assert_not_called()


def test_the_hidden_objects_hand_out_no_type_list() -> None:
    """A Type-level list would judge a conditionally held Type's objects all hidden - only the probe and the
    per-object answers are offered"""
    assert not callable(NO_HIDDEN_OBJECTS)


def test_the_reach_is_read_lazily_and_once() -> None:
    """Nothing is read until asked; asked twice, read once; VIEW is the operation"""
    user = MagicMock(name='user')

    with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach_with(DeniedTypes())) as reach:
        hidden = hidden_types_of(user)
        reach.assert_not_called()

        hidden.hides_anything()
        hidden.hides_anything()

    reach.assert_called_once_with(user, ScopeOperation.VIEW)


@pytest.mark.parametrize('type_ids, expected', [
    (DENIED_TYPE_IDS, True),
    ([], False),
    (None, False),
])
def test_hidden_types_from_answers_the_ids_already_read(type_ids: list[int] | None, expected: bool) -> None:
    """Denied Types already in hand are answered as given, without a read; None hides nothing"""
    with patch(f'{SCOPE_PATH}.object_reach') as reach:
        assert hidden_types_from(type_ids).hides_anything() is expected

    reach.assert_not_called()


def test_each_request_gets_its_own_read() -> None:
    """The memo belongs to the object hidden_types_of answered, not to the module"""
    with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach_with(DeniedTypes())) as reach:
        hidden_types_of(MagicMock()).hides_anything()
        hidden_types_of(MagicMock()).hides_anything()

    assert reach.call_count == 2


def test_the_module_names_are_pinned() -> None:
    """A new public name is a deliberate change"""
    functions: set[str] = {
        name for name, member in inspect.getmembers(reference_disclosure, inspect.isfunction)
        if member.__module__ == reference_disclosure.__name__
    }

    assert functions == {'describe_reference_ids', 'hidden_types_from', 'hidden_types_of'}
    assert set(reference_disclosure.__all__) == functions | {'HiddenObjects', 'NO_HIDDEN_OBJECTS'}


# -------------------------------------------------------------------------------------------------------------------- #
#                                            the objects of a reader                                                   #
# -------------------------------------------------------------------------------------------------------------------- #
FULL_TYPE, CONDITIONAL_TYPE, UNREACHED_TYPE = 61, 62, 63
ADMITTED, NOT_ADMITTED, FULL_OBJECT, UNREACHED_OBJECT = 71, 72, 73, 74


def _reach() -> Any:
    """Full, conditional and unreached Types"""
    reach = MagicMock(name='reach')
    reach.hides_type.side_effect = lambda type_id: type_id == UNREACHED_TYPE
    reach.judges_objects.side_effect = lambda type_id: type_id == CONDITIONAL_TYPE

    return reach


class TestTheObjectsOfAReader:
    """HiddenObjects for a user: by Type first, the conditionally held objects read once"""

    @staticmethod
    def _hidden(admitted: frozenset[int] = frozenset({ADMITTED})) -> tuple[HiddenObjects, MagicMock]:
        """A reader's hidden objects, the reach and the admission stood in"""
        hidden = hidden_types_of(MagicMock(name='user'))
        admission = MagicMock(return_value=admitted)

        return hidden, admission

    def test_unreached_hidden_full_shown_conditional_judged(self) -> None:
        """One admission read for the conditional objects"""
        hidden, admission = self._hidden()

        with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach()), \
             patch(f'{SCOPE_PATH}.admitted_object_ids', admission):
            answered = hidden.hidden_ids({ADMITTED: CONDITIONAL_TYPE, NOT_ADMITTED: CONDITIONAL_TYPE,
                                          FULL_OBJECT: FULL_TYPE, UNREACHED_OBJECT: UNREACHED_TYPE})

        assert answered == {NOT_ADMITTED, UNREACHED_OBJECT}
        assert sorted(admission.call_args.args[2]) == [ADMITTED, NOT_ADMITTED]

    def test_an_object_is_admitted_once_per_request(self) -> None:
        """Asked again, the answer is kept"""
        hidden, admission = self._hidden()

        with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach()), \
             patch(f'{SCOPE_PATH}.admitted_object_ids', admission):
            hidden.hidden_ids({ADMITTED: CONDITIONAL_TYPE})
            assert hidden.hides(ADMITTED, CONDITIONAL_TYPE) is False

        admission.assert_called_once()

    def test_no_conditional_object_reads_nothing(self) -> None:
        """Full and unreached Types answer by themselves"""
        hidden, admission = self._hidden()

        with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach()), \
             patch(f'{SCOPE_PATH}.admitted_object_ids', admission):
            assert hidden.hidden_ids({FULL_OBJECT: FULL_TYPE, UNREACHED_OBJECT: UNREACHED_TYPE}) == {UNREACHED_OBJECT}

        admission.assert_not_called()

    def test_hides_type_is_the_unreached_answer(self) -> None:
        """A conditionally held Type is not hidden as a Type"""
        hidden, _ = self._hidden()

        with patch(f'{SCOPE_PATH}.object_reach', return_value=_reach()):
            assert (hidden.hides_type(UNREACHED_TYPE), hidden.hides_type(CONDITIONAL_TYPE)) == (True, False)

    def test_the_object_criteria_are_the_scope_filter(self) -> None:
        """The reader's VIEW filter"""
        user = MagicMock(name='user')

        with patch(f'{SCOPE_PATH}.scope_filter', return_value={'x': 1}) as scope:
            assert hidden_types_of(user).object_criteria() == {'x': 1}

        scope.assert_called_once_with(user, ScopeOperation.VIEW, None)


class TestAPreReadList:
    """HiddenObjects for denied Types already read: every object of them hidden, nothing read"""

    def test_by_type(self) -> None:
        """The listed Types' objects"""
        hidden = hidden_types_from([UNREACHED_TYPE])

        assert hidden.hidden_ids({FULL_OBJECT: FULL_TYPE, UNREACHED_OBJECT: UNREACHED_TYPE}) == {UNREACHED_OBJECT}
        assert (hidden.hides_type(UNREACHED_TYPE), hidden.hides(FULL_OBJECT, FULL_TYPE)) == (True, False)

    def test_the_criteria_exclude_the_listed_types(self) -> None:
        """A $nin - empty when nothing is listed"""
        assert hidden_types_from([63, 61]).object_criteria() == {'type_id': {'$nin': [61, 63]}}
        assert NO_HIDDEN_OBJECTS.object_criteria() == {}
