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
Unit tests for cmdb.framework.person_selector.selector_write_rule

The managers are stubs over a small in-memory set of objects and types. Pinned:

  - a type without selectors reads nothing; a wrong shape is a 400 before any read
  - only the ids a write introduces are judged: unknown (400), then unreadable (403), then of a kind the selector does
    not select (400) - an id already stored passes, whatever it names now
  - an update keeps the stored ids the writer may not read: appended to a list, kept for a single selector sent empty;
    ``keep_hidden_selector_ids`` does it alone, ahead of the write check, and the check then leaves the value as it is
  - nothing is read when nothing is introduced and the writer is denied nothing
"""
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.person_selector.person_selector_constants import PersonSelectorWriteError
from cmdb.framework.person_selector.selector_write_rule import (
    SelectorRefusal,
    check_person_selector_values,
    keep_hidden_selector_ids,
)
from cmdb.framework.ipam.reference_disclosure import hidden_types_from
# -------------------------------------------------------------------------------------------------------------------- #

PERSON_TYPE: int = 31
GROUP_TYPE: int = 32
HIDDEN_PERSON_TYPE: int = 33
RACK_TYPE: int = 34
PERSON: int = 101
GROUP: int = 102
HIDDEN_PERSON: int = 103
RACK: int = 104
INACTIVE_PERSON: int = 105
HIDDEN_INACTIVE_PERSON: int = 106
OBJECTS: dict[int, int] = {PERSON: PERSON_TYPE, GROUP: GROUP_TYPE, HIDDEN_PERSON: HIDDEN_PERSON_TYPE, RACK: RACK_TYPE,
                           INACTIVE_PERSON: PERSON_TYPE, HIDDEN_INACTIVE_PERSON: HIDDEN_PERSON_TYPE}
INACTIVE: frozenset[int] = frozenset({INACTIVE_PERSON, HIDDEN_INACTIVE_PERSON})
MARKERS: dict[int, str] = {PERSON_TYPE: 'PERSON', GROUP_TYPE: 'PERSON_GROUP', HIDDEN_PERSON_TYPE: 'PERSON',
                           RACK_TYPE: 'RACK'}

ONE: str = 'owner'
SEVERAL: str = 'members'


def _managers() -> tuple[MagicMock, MagicMock]:
    """Stub managers answering the projected reads from OBJECTS and MARKERS"""
    objects, types = MagicMock(), MagicMock()
    objects.find.side_effect = lambda criteria, **_kwargs: [
        {'public_id': object_id, 'type_id': OBJECTS[object_id], 'active': object_id not in INACTIVE}
        for object_id in criteria['public_id']['$in'] if object_id in OBJECTS
    ]
    types.find.side_effect = lambda criteria, **_kwargs: [
        {'public_id': type_id, 'special_type': MARKERS[type_id]} for type_id in criteria['public_id']['$in']
    ]

    return objects, types


def _type(one_kinds: list[str] | None = None) -> Any:
    """A type with a single selector (persons by default) and a multiple one (persons and groups)"""
    return SimpleNamespace(fields=[
        {'type': 'person', 'name': ONE, 'selectable': one_kinds or ['PERSON'], 'multiple': False},
        {'type': 'person', 'name': SEVERAL, 'selectable': ['PERSON', 'PERSON_GROUP'], 'multiple': True},
    ])


def _object(one: Any = None, several: Any = None) -> dict[str, Any]:
    """A document holding both selectors"""
    return {'fields': [{'name': ONE, 'value': one}, {'name': SEVERAL, 'value': several}]}


def _check(candidate: dict[str, Any], previous: dict[str, Any] | None = None, hidden: frozenset[int] = frozenset(),
           object_type: Any = None) -> tuple[SelectorRefusal | None, MagicMock, MagicMock]:
    """Runs the rule with stub managers; the writer is denied the given types"""
    objects, types = _managers()
    refusal = check_person_selector_values(objects, types, hidden_types_from(hidden), candidate,
                                           (object_type or _type()).fields, previous)

    return refusal, objects, types


def test_a_type_without_selectors_reads_nothing() -> None:
    """And refuses nothing"""
    refusal, objects, _ = _check(_object('junk'), object_type=SimpleNamespace(fields=[{'type': 'text', 'name': 'x'}]))

    assert refusal is None
    objects.find.assert_not_called()


def test_a_wrong_shape_is_a_400_before_any_read() -> None:
    """Named"""
    refusal, objects, _ = _check(_object([PERSON], []))

    assert refusal == SelectorRefusal(HTTPStatus.BAD_REQUEST, PersonSelectorWriteError.SHAPE_SINGLE.format(name=ONE))
    objects.find.assert_not_called()


def test_sound_selections_pass() -> None:
    """A person in the single one, a person and a group in the multiple one"""
    assert _check(_object(PERSON, [PERSON, GROUP]))[0] is None


def test_an_unknown_id_is_a_400() -> None:
    """Naming the selector and the id"""
    assert _check(_object(None, [PERSON, 999]))[0] == SelectorRefusal(
        HTTPStatus.BAD_REQUEST, PersonSelectorWriteError.UNKNOWN.format(name=SEVERAL, ids=[999]))


def test_an_unreadable_object_is_a_403() -> None:
    """Before its kind is judged"""
    refusal, _, types = _check(_object(HIDDEN_PERSON, []), hidden=frozenset({HIDDEN_PERSON_TYPE}))

    assert refusal == SelectorRefusal(HTTPStatus.FORBIDDEN,
                                      PersonSelectorWriteError.NOT_READABLE.format(name=ONE, ids=[HIDDEN_PERSON]))
    types.find.assert_not_called()


@pytest.mark.parametrize('one, refused', [(GROUP, [GROUP]), (RACK, [RACK])], ids=['a-group', 'not-a-person-kind'])
def test_a_kind_the_selector_does_not_select_is_a_400(one: int, refused: list[int]) -> None:
    """The single selector selects persons only"""
    assert _check(_object(one, []))[0] == SelectorRefusal(
        HTTPStatus.BAD_REQUEST,
        PersonSelectorWriteError.NOT_SELECTABLE.format(name=ONE, kinds=['PERSON'], ids=refused))


def test_a_newly_selected_deactivated_object_is_a_400() -> None:
    """Never chosen anew - naming the selector and the id"""
    assert _check(_object(None, [PERSON, INACTIVE_PERSON]))[0] == SelectorRefusal(
        HTTPStatus.BAD_REQUEST, PersonSelectorWriteError.INACTIVE.format(name=SEVERAL, ids=[INACTIVE_PERSON]))


def test_a_deactivated_object_already_held_stays() -> None:
    """Deactivated after it was chosen - the holder stays editable"""
    stored = _object(INACTIVE_PERSON, [INACTIVE_PERSON])

    assert _check(_object(INACTIVE_PERSON, [INACTIVE_PERSON, PERSON]), previous=stored)[0] is None


def test_a_deactivated_object_the_writer_may_not_read_is_a_403() -> None:
    """Its state is not disclosed"""
    refusal, _, _ = _check(_object(HIDDEN_INACTIVE_PERSON, []), hidden=frozenset({HIDDEN_PERSON_TYPE}))

    assert refusal == SelectorRefusal(
        HTTPStatus.FORBIDDEN, PersonSelectorWriteError.NOT_READABLE.format(name=ONE, ids=[HIDDEN_INACTIVE_PERSON]))


def test_an_id_already_stored_is_not_judged_again() -> None:
    """Even one naming an object of a kind the selector no longer selects"""
    stored = _object(RACK, [])
    refusal, objects, _ = _check(_object(RACK, []), previous=stored)

    assert refusal is None
    objects.find.assert_not_called()


def test_an_update_keeps_the_stored_ids_the_writer_may_not_read() -> None:
    """Appended to the list it sent, kept in the single selector it sent empty"""
    stored = _object(HIDDEN_PERSON, [PERSON, HIDDEN_PERSON])
    candidate = _object(None, [GROUP])

    refusal, _, _ = _check(candidate, previous=stored, hidden=frozenset({HIDDEN_PERSON_TYPE}))

    assert refusal is None
    assert candidate['fields'][0]['value'] == HIDDEN_PERSON
    assert candidate['fields'][1]['value'] == [GROUP, HIDDEN_PERSON]


class TestKeepingHiddenIdsAhead:
    """keep_hidden_selector_ids - the restore alone, before anything judges what an update changes"""

    def test_the_hidden_ids_go_back_and_the_values_are_canonical(self) -> None:
        """As the full check restores them - so the write check reads the selector unchanged"""
        stored = _object(HIDDEN_PERSON, [PERSON, HIDDEN_PERSON])
        candidate = _object(None, [PERSON])
        objects, _ = _managers()

        keep_hidden_selector_ids(objects, hidden_types_from(frozenset({HIDDEN_PERSON_TYPE})), candidate,
                                 _type().fields, stored)

        assert candidate['fields'] == [{'name': ONE, 'value': HIDDEN_PERSON},
                                       {'name': SEVERAL, 'value': [PERSON, HIDDEN_PERSON]}]

    def test_the_visible_ids_sent_back_as_shown_restore_the_stored_list_as_it_was(self) -> None:
        """Stored [hidden, visible], sent [visible]: the stored order, not the hidden id appended - no change"""
        candidate = _object(None, [PERSON])
        objects, _ = _managers()

        keep_hidden_selector_ids(objects, hidden_types_from(frozenset({HIDDEN_PERSON_TYPE})), candidate,
                                 _type().fields, _object(None, [HIDDEN_PERSON, PERSON]))

        assert candidate['fields'][1]['value'] == [HIDDEN_PERSON, PERSON]

    def test_a_wrong_shape_is_left_for_the_check_to_refuse(self) -> None:
        """Nothing read, nothing changed"""
        candidate = _object('junk', None)
        objects, _ = _managers()

        keep_hidden_selector_ids(objects, hidden_types_from(frozenset({HIDDEN_PERSON_TYPE})), candidate,
                                 _type().fields, _object(HIDDEN_PERSON))

        assert candidate['fields'][0]['value'] == 'junk'
        objects.find.assert_not_called()

    def test_the_check_after_it_leaves_a_cleared_selector_cleared(self) -> None:
        """A Field Rule cleared the single selector as the server - the stored hidden id is not put back again"""
        candidate = _object(None, [])
        objects, types = _managers()

        refusal = check_person_selector_values(objects, types, hidden_types_from(frozenset({HIDDEN_PERSON_TYPE})),
                                               candidate, _type().fields, _object(HIDDEN_PERSON, [HIDDEN_PERSON]),
                                               keep_hidden=False)

        assert refusal is None
        assert candidate['fields'] == [{'name': ONE, 'value': None}, {'name': SEVERAL, 'value': []}]


def test_a_readable_stored_id_left_out_is_removed() -> None:
    """Only what the writer cannot see is kept"""
    candidate = _object(None, [])

    assert _check(candidate, previous=_object(PERSON, [PERSON]), hidden=frozenset({HIDDEN_PERSON_TYPE}))[0] is None
    assert candidate['fields'] == [{'name': ONE, 'value': None}, {'name': SEVERAL, 'value': []}]


class TestSelectorsTheServerWrote:
    """server_set - a selector a Field Rule wrote is the server's: no READ, no deactivated refusal; shape, existence and
    kind still judged"""

    @staticmethod
    def _check(candidate: dict[str, Any], server_set: set[str]) -> SelectorRefusal | None:
        """The writer may not read the hidden persons"""
        objects, types = _managers()

        return check_person_selector_values(objects, types, hidden_types_from(frozenset({HIDDEN_PERSON_TYPE})),
                                            candidate, _type().fields, None, server_set=server_set)

    def test_a_hidden_person_the_rule_wrote_passes(self) -> None:
        """The writer's READ is not asked"""
        assert self._check(_object(HIDDEN_PERSON), {ONE}) is None

    def test_a_deactivated_person_the_rule_wrote_passes(self) -> None:
        """The server chose it"""
        assert self._check(_object(HIDDEN_INACTIVE_PERSON), {ONE}) is None

    def test_the_writers_own_selection_is_still_judged(self) -> None:
        """The other selector: a hidden person the writer chose is the 403"""
        refusal = self._check(_object(PERSON, [HIDDEN_PERSON]), {ONE})

        assert refusal is not None and refusal.status == HTTPStatus.FORBIDDEN

    def test_an_unknown_id_is_refused_even_from_a_rule(self) -> None:
        """Existence is judged for every value"""
        refusal = self._check(_object(99999), {ONE})

        assert refusal is not None and refusal.status == HTTPStatus.BAD_REQUEST

    def test_a_kind_the_selector_does_not_select_is_refused_even_from_a_rule(self) -> None:
        """A group in a persons-only selector"""
        refusal = self._check(_object(GROUP), {ONE})

        assert refusal is not None and refusal.status == HTTPStatus.BAD_REQUEST
