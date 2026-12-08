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
Unit tests for logs_snapshot_helper - a change log's snapshot masked for its reader

One snapshot shows a visible and a hidden referenced object, a reference section on each, a section of a Type the
reader may not view at all, and a person selector holding a visible and a hidden person. Pinned: which objects a
snapshot shows; what is taken out for the reader; an older (labelled) snapshot turned back into raw surfaces; and the
page flow - raw snapshots always get the reader's person pass, older ones only when something is hidden, an
unreadable one is withheld from a reader something is hidden from
"""
import json
from typing import Any
from unittest.mock import MagicMock

import pytest

from cmdb.framework.rendering.render_result import RenderResult
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs import logs_snapshot_helper as helper_module
from cmdb.interface.rest_api.routes.framework_routes.cmdb_logs.logs_snapshot_helper import (
    mask_log_snapshots,
    mask_snapshot_references,
    read_snapshot,
    snapshot_references,
    unlabel_older_snapshot,
)
# -------------------------------------------------------------------------------------------------------------------- #

SEEN: int = 31
UNSEEN: int = 32
SEEN_TYPE: int = 41
UNSEEN_TYPE: int = 42
CLOSED_TYPE: int = 43
ADA: int = 51
EVE: int = 52
OWNER: str = 'owner'
TYPE_LABEL: str = 'Thing'
LOGGED_ID: int = 7
PLACED_IN: int = 61


def _reference(object_id: int, type_id: Any = SEEN_TYPE) -> dict[str, Any]:
    """A rendered reference payload"""
    return {'object_id': object_id, 'type_id': type_id, 'type_label': 'R', 'line': 'line', 'summaries': [
        {'name': 's', 'type': 'text', 'value': 'shown'}]}


def _section(value: int, type_id: int, pulled: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """A rendered reference section's field"""
    return {'name': f'section-{value}-field', 'type': 'ref-section-field', 'value': value,
            'references': {'type_id': type_id, 'fields': pulled if pulled is not None else [
                {'name': 'host', 'type': 'text', 'value': 'h'},
                {'name': 'who', 'type': 'person', 'value': [ADA], 'persons': [{'object_id': ADA}]},
                {'name': 'link', 'type': 'ref', 'value': UNSEEN, 'reference': _reference(UNSEEN, UNSEEN_TYPE)},
            ]}}


def _fields() -> list[dict[str, Any]]:
    """Every kind of field a snapshot shows another object in"""
    return [
        {'name': 'seen', 'type': 'ref', 'value': SEEN, 'reference': _reference(SEEN)},
        {'name': 'unseen', 'type': 'ref', 'value': UNSEEN, 'reference': _reference(UNSEEN, UNSEEN_TYPE)},
        {'name': 'place', 'type': 'location', 'value': PLACED_IN, 'reference': _reference(PLACED_IN, '')},
        _section(SEEN, SEEN_TYPE),
        _section(UNSEEN, UNSEEN_TYPE),
        _section(SEEN, CLOSED_TYPE),
    ]


def _hidden() -> MagicMock:
    """The reader's view: the unseen object and the closed Type hidden"""
    hidden = MagicMock(name='hidden')
    hidden.hides_anything.return_value = True
    hidden.hides_type.side_effect = lambda type_id: type_id == CLOSED_TYPE
    hidden.hidden_ids.side_effect = lambda shown: frozenset(
        object_id for object_id, type_id in shown.items() if object_id == UNSEEN or type_id == CLOSED_TYPE)

    return hidden


class TestReadSnapshot:
    """read_snapshot - the stored JSON as a dict"""

    @pytest.mark.parametrize('render_state, expected', [
        (b'{"a": 1}', {'a': 1}),
        ('{"a": 1}', {'a': 1}),
        (b'not json', None),
        (b'[1]', None),
        (None, None),
    ])
    def test_only_a_json_object_is_a_snapshot(self, render_state: Any, expected: Any) -> None:
        """Bytes or text; anything else is None"""
        assert read_snapshot(render_state) == expected


def test_the_shown_objects_are_listed_nested_ones_too() -> None:
    """References and sections by their Type; a location placeholder without a Type is not listed"""
    assert snapshot_references(_fields()) == {SEEN: CLOSED_TYPE, UNSEEN: UNSEEN_TYPE}
    assert snapshot_references([_section(SEEN, SEEN_TYPE)]) == {SEEN: SEEN_TYPE, UNSEEN: UNSEEN_TYPE}


class TestMaskReferences:
    """mask_snapshot_references - what the reader may not view taken out"""

    @staticmethod
    def _masked() -> list[dict[str, Any]]:
        """The fields masked with the unseen object hidden"""
        return mask_snapshot_references(_fields(), frozenset({UNSEEN}), _hidden())

    def test_a_hidden_reference_is_the_empty_one_and_its_id_stays(self) -> None:
        """As a live render answers it"""
        unseen: dict[str, Any] = self._masked()[1]

        assert (unseen['value'], unseen['reference']['object_id'], unseen['reference']['summaries']) == (UNSEEN, 0, [])
        assert self._masked()[0]['reference'] == _reference(SEEN)

    def test_a_visible_section_masks_what_it_pulls_in(self) -> None:
        """The nested reference to the hidden object is emptied, the rest kept"""
        pulled: list[dict[str, Any]] = self._masked()[3]['references']['fields']

        assert (pulled[0]['value'], pulled[2]['reference']['object_id']) == ('h', 0)

    def test_a_section_on_a_hidden_object_holds_no_values(self) -> None:
        """Values null, no nested payloads, no persons"""
        pulled: list[dict[str, Any]] = self._masked()[4]['references']['fields']

        assert [entry['value'] for entry in pulled] == [None, None, None]
        assert pulled[1]['persons'] == [] and 'reference' not in pulled[2]

    def test_a_section_of_a_type_the_reader_may_not_view_is_left_out(self) -> None:
        """The location placeholder stays - it shows only its own id"""
        masked: list[dict[str, Any]] = self._masked()

        assert len(masked) == len(_fields()) - 1
        assert masked[2]['reference'] == _reference(PLACED_IN, '')


def test_an_older_snapshot_gets_its_person_ids_back() -> None:
    """Own person summaries from the own selector; a reference's person values withheld, its line with them"""
    result = RenderResult()
    reference: dict[str, Any] = {**_reference(SEEN), 'summaries': [{'name': 'who', 'type': 'person', 'value': 'Eve'},
                                                                     {'name': 's', 'type': 'text', 'value': 'x'}]}
    result.fields = [{'name': OWNER, 'type': 'person', 'value': [ADA, EVE]},
                     {'name': 'seen', 'type': 'ref', 'value': SEEN, 'reference': reference},
                     {'name': 'plain', 'type': 'ref', 'value': SEEN, 'reference': _reference(SEEN)}]
    result.summaries = [{'name': OWNER, 'type': 'person', 'value': 'Ada, Eve'}, {'name': 'n', 'type': 'text',
                                                                                 'value': 'n'}]

    unlabel_older_snapshot(result)

    assert [entry['value'] for entry in result.summaries] == [[ADA, EVE], 'n']
    assert [entry['value'] for entry in reference['summaries']] == [None, 'x'] and reference['line'] == ''
    assert result.fields[2]['reference']['line'] == 'line'


class TestMaskLogSnapshots:
    """mask_log_snapshots - the page flow"""

    @pytest.fixture(name='reader')
    def fixture_reader(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        """The reader's view and the person read, both recorded"""
        state: dict[str, Any] = {'hidden': _hidden(), 'asked': []}
        monkeypatch.setattr(helper_module, 'HiddenObjects', lambda _user: state['hidden'])
        monkeypatch.setattr(helper_module.ManagerProvider, 'get_manager',
                            staticmethod(lambda *_args: MagicMock(name='manager')))

        def resolve(_objects: Any, _types: Any, _hidden_objects: Any, ids: set[int]) -> dict[int, dict[str, Any]]:
            state['asked'].append(ids)
            return {ADA: {'object_id': ADA, 'label': 'Ada'}} if ADA in ids else {}

        monkeypatch.setattr(helper_module, 'resolve_person_selections', resolve)

        return state

    @staticmethod
    def _snapshot(persons_raw: bool) -> dict[str, Any]:
        """A snapshot with a person selector holding Ada and Eve, and both references"""
        result = RenderResult()
        result.object_information = {'object_id': LOGGED_ID}
        result.type_information = {'type_label': TYPE_LABEL}
        result.fields = [{'name': OWNER, 'type': 'person', 'multiple': True, 'value': [ADA, EVE]}] + _fields()[:2]
        result.summaries = [{'name': OWNER, 'type': 'person', 'value': [ADA, EVE] if persons_raw else 'Ada, Eve'}]
        snapshot: dict[str, Any] = {**result.to_json(), 'current_render_time': {'$date': 1}}

        return {**snapshot, 'persons_raw': True} if persons_raw else snapshot

    @staticmethod
    def _log(snapshot: Any) -> dict[str, Any]:
        """A serialised log"""
        return {'public_id': 1, 'render_state': json.dumps(snapshot).encode('UTF-8')
                if isinstance(snapshot, dict) else snapshot}

    def test_a_raw_snapshot_is_masked_and_labelled_for_the_reader(self, reader: dict[str, Any]) -> None:
        """The hidden person and the hidden reference out, the marker key gone, one read for the page"""
        logs: list[dict[str, Any]] = [self._log(self._snapshot(True)), self._log(self._snapshot(True))]

        mask_log_snapshots(logs, MagicMock(name='reader'))

        answered: dict[str, Any] = json.loads(logs[0]['render_state'])
        assert 'persons_raw' not in answered
        assert (answered['fields'][0]['value'], answered['fields'][0]['persons']) == ([ADA], [
            {'object_id': ADA, 'label': 'Ada'}])
        assert answered['summary_line'] == 'Ada'
        assert answered['fields'][2]['reference']['object_id'] == 0
        assert reader['asked'] == [{ADA, EVE}]

    def test_a_raw_snapshot_is_labelled_for_a_reader_nothing_is_hidden_from(self, reader: dict[str, Any]) -> None:
        """No reference judged; the person pass runs all the same"""
        reader['hidden'].hides_anything.return_value = False
        logs: list[dict[str, Any]] = [self._log(self._snapshot(True))]

        mask_log_snapshots(logs, MagicMock(name='reader'))

        answered: dict[str, Any] = json.loads(logs[0]['render_state'])
        assert answered['fields'][2]['reference']['object_id'] == UNSEEN
        assert 'persons' in answered['fields'][0]
        reader['hidden'].hidden_ids.assert_not_called()

    def test_an_older_snapshot_is_answered_as_stored_when_nothing_is_hidden(self, reader: dict[str, Any]) -> None:
        """Not even parsed back: the stored bytes"""
        reader['hidden'].hides_anything.return_value = False
        log: dict[str, Any] = self._log(self._snapshot(False))
        stored: bytes = log['render_state']

        mask_log_snapshots([log], MagicMock(name='reader'))

        assert log['render_state'] is stored and reader['asked'] == []

    def test_an_older_snapshot_is_masked_when_something_is_hidden(self, reader: dict[str, Any]) -> None:
        """Its own summary rebuilt from the selector, the hidden person out"""
        logs: list[dict[str, Any]] = [self._log(self._snapshot(False))]

        mask_log_snapshots(logs, MagicMock(name='reader'))

        answered: dict[str, Any] = json.loads(logs[0]['render_state'])
        assert answered['summaries'][0]['value'] == 'Ada'
        assert answered['fields'][2]['reference']['object_id'] == 0

    @pytest.mark.parametrize('hides, expected', [(True, None), (False, b'not json')])
    def test_an_unreadable_snapshot_is_withheld_only_when_something_is_hidden(self, reader: dict[str, Any],
                                                                              hides: bool, expected: Any) -> None:
        """It cannot be judged"""
        reader['hidden'].hides_anything.return_value = hides
        logs: list[dict[str, Any]] = [self._log(b'not json'), {'public_id': 2, 'render_state': None}]

        mask_log_snapshots(logs, MagicMock(name='reader'))

        assert [log['render_state'] for log in logs] == [expected, None]
