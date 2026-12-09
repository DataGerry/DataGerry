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
Unit tests for field_class_fields_helper - the fields a new field class gets in its create

No database: the managers, the right check and the reach judgement are stand-ins. Pinned: every problem of the picked
fields in one list, in their order (twice, unknown source / field, not global, template-owned, classed); the judge's
order (right 403 before any read, then the 400, then one 403 naming every field beyond reach); one read per source
kind and per template's Types; the writes set only the class, one per source plus a template's copies, each recorded
first, with one history entry per field and one concerned-groups read for all of them
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock, call

import pytest
from werkzeug.exceptions import Forbidden, HTTPException

from cmdb.models.access_model import HistoryAction, HistorySource
from cmdb.interface.rest_api.routes.access_routes import field_class_fields_helper
from cmdb.interface.rest_api.routes.access_routes.field_class_fields_helper import (
    ALREADY_CLASSED_MESSAGE,
    PICKED_TWICE_MESSAGE,
    REACH_SEPARATOR,
    SelectedField,
    classify_fields,
    judge_selected_fields,
    selected_field_problems,
)
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import (
    NOT_GLOBAL_MESSAGE,
    TEMPLATE_OWNED_MESSAGE,
    UNKNOWN_FIELD_MESSAGE,
    UNKNOWN_SOURCE_MESSAGE,
)
# -------------------------------------------------------------------------------------------------------------------- #

TYPE_ID: int = 7
OTHER_TYPE_ID: int = 8
TEMPLATE_ID: int = 3
TEMPLATE_NAME: str = 'dg-audit'
CLASS_NAME: str = 'finance'
COMMENT: str = 'why'
CONCERNED: set[int] = {5}
TYPE_DOC: dict[str, Any] = {
    'public_id': TYPE_ID, 'global_template_ids': [TEMPLATE_NAME],
    'fields': [{'name': 'host', 'type': 'text'}, {'name': 'budget', 'type': 'text', 'protection': 'audit'},
               {'name': 'note', 'type': 'text'}],
    'render_meta': {'sections': [{'name': 'main', 'fields': ['host', 'budget']},
                                 {'name': TEMPLATE_NAME, 'fields': ['note']}]}}
TEMPLATE_DOC: dict[str, Any] = {'public_id': TEMPLATE_ID, 'name': TEMPLATE_NAME, 'is_global': True,
                                'fields': [{'name': 'note', 'type': 'text', 'required': True}]}
LOCAL_TEMPLATE_DOC: dict[str, Any] = {'public_id': TEMPLATE_ID + 1, 'name': 'local', 'is_global': False,
                                      'fields': [{'name': 'x', 'type': 'text'}]}
SOURCES: dict[tuple[str, int], dict[str, Any]] = {('type', TYPE_ID): TYPE_DOC, ('template', TEMPLATE_ID): TEMPLATE_DOC,
                                                  ('template', TEMPLATE_ID + 1): LOCAL_TEMPLATE_DOC}


def _row(source: str, source_id: int, name: str) -> dict[str, Any]:
    """A picked field"""
    return {'source': source, 'source_id': source_id, 'name': name}


HOST: dict[str, Any] = _row('type', TYPE_ID, 'host')
NOTE: dict[str, Any] = _row('template', TEMPLATE_ID, 'note')


class TestTheProblems:
    """selected_field_problems - pure"""

    def test_regular_fields_where_they_are_defined_have_none(self) -> None:
        """A Type's own regular field and a global template's"""
        assert not selected_field_problems([HOST, NOTE], SOURCES)

    @pytest.mark.parametrize('row, expected', [
        (_row('type', 99, 'host'), UNKNOWN_SOURCE_MESSAGE.format(source='type', source_id=99)),
        (_row('template', 98, 'note'), UNKNOWN_SOURCE_MESSAGE.format(source='template', source_id=98)),
        (_row('type', TYPE_ID, 'gone'), UNKNOWN_FIELD_MESSAGE.format(source='type', source_id=TYPE_ID, field='gone')),
        (_row('template', TEMPLATE_ID + 1, 'x'), NOT_GLOBAL_MESSAGE.format(source_id=TEMPLATE_ID + 1)),
        (_row('type', TYPE_ID, 'note'), TEMPLATE_OWNED_MESSAGE.format(field='note', source_id=TYPE_ID)),
        (_row('type', TYPE_ID, 'budget'), ALREADY_CLASSED_MESSAGE.format(field='budget', source='type',
                                                                         source_id=TYPE_ID, field_class='audit')),
    ], ids=['unknown-type', 'unknown-template', 'unknown-field', 'not-global', 'template-owned', 'classed'])
    def test_each_kind(self, row: dict[str, Any], expected: str) -> None:
        """Named with the field and its source"""
        assert selected_field_problems([row], SOURCES) == [expected]

    def test_a_field_picked_twice_is_named_once(self) -> None:
        """The second pick is the problem; the first is judged as any"""
        assert selected_field_problems([HOST, dict(HOST)], SOURCES) == [
            PICKED_TWICE_MESSAGE.format(field='host', source='type', source_id=TYPE_ID)]

    def test_every_problem_is_collected_in_order(self) -> None:
        """One answer for all - the good fields left out"""
        problems = selected_field_problems([_row('type', TYPE_ID, 'gone'), HOST, _row('type', 99, 'a')], SOURCES)

        assert problems == [UNKNOWN_FIELD_MESSAGE.format(source='type', source_id=TYPE_ID, field='gone'),
                            UNKNOWN_SOURCE_MESSAGE.format(source='type', source_id=99)]


@pytest.fixture(name='managers')
def fixture_managers(monkeypatch: pytest.MonkeyPatch) -> dict[str, MagicMock]:
    """The Types and the templates - the template carried by two Types - and the right check passing"""
    types, templates = MagicMock(), MagicMock()
    # The sources read, then the ids of the Types using the template
    types.find.side_effect = lambda criteria, **_kwargs: [TYPE_DOC] if 'public_id' in criteria else [
        {'public_id': OTHER_TYPE_ID}, {'public_id': TYPE_ID}]
    templates.find.return_value = [TEMPLATE_DOC]
    by_kind: dict[str, MagicMock] = {'TYPES': types, 'SECTION_TEMPLATES': templates}
    monkeypatch.setattr(field_class_fields_helper.ManagerProvider, 'get_manager',
                        lambda kind, _user: by_kind[kind.name])
    right = MagicMock()
    monkeypatch.setattr(field_class_fields_helper, 'abort_unless_right', right)
    reach = MagicMock(return_value=None)
    monkeypatch.setattr(field_class_fields_helper, 'field_change_beyond_reach', reach)

    return {'types': types, 'templates': templates, 'right': right, 'reach': reach}


class TestTheJudge:
    """judge_selected_fields"""

    def test_nothing_picked_checks_and_reads_nothing(self, managers: dict[str, MagicMock]) -> None:
        """A create without fields is the create it always was"""
        assert judge_selected_fields(MagicMock(), []) == ([], {})

        managers['right'].assert_not_called()
        managers['types'].find.assert_not_called()

    def test_the_right_is_checked_before_any_read(self, managers: dict[str, MagicMock]) -> None:
        """403 first"""
        managers['right'].side_effect = Forbidden()

        with pytest.raises(Forbidden):
            judge_selected_fields(MagicMock(), [HOST])

        managers['types'].find.assert_not_called()

    def test_the_judged_fields_with_their_reach(self, managers: dict[str, MagicMock]) -> None:
        """A Type field reaches its Type; a template field every Type using it - read once per template"""
        selected, sources = judge_selected_fields(MagicMock(), [HOST, NOTE])

        assert selected == [SelectedField('type', TYPE_ID, 'host', TYPE_DOC['fields'][0], [TYPE_ID]),
                            SelectedField('template', TEMPLATE_ID, 'note', TEMPLATE_DOC['fields'][0],
                                          [TYPE_ID, OTHER_TYPE_ID])]
        assert sources == {('type', TYPE_ID): TYPE_DOC, ('template', TEMPLATE_ID): TEMPLATE_DOC}
        assert managers['types'].find.call_args_list == [
            call(criteria={'public_id': {'$in': [TYPE_ID]}}),
            call(criteria={'global_template_ids': TEMPLATE_NAME}, projection={'_id': 0, 'public_id': 1})]
        managers['templates'].find.assert_called_once_with(criteria={'public_id': {'$in': [TEMPLATE_ID]}})

    def test_the_reach_is_judged_on_the_regular_field(self, managers: dict[str, MagicMock]) -> None:
        """Old and new class None - the new class is granted by no role yet"""
        user = MagicMock()
        judge_selected_fields(user, [HOST])

        managers['reach'].assert_called_once_with(user, [TYPE_ID], 'host', None, None)

    def test_the_problems_are_one_400(self, managers: dict[str, MagicMock]) -> None:
        """Before the reach is judged"""
        with pytest.raises(HTTPException) as raised:
            judge_selected_fields(MagicMock(), [_row('type', TYPE_ID, 'gone'), _row('type', TYPE_ID, 'budget')])

        assert raised.value.code == HTTPStatus.BAD_REQUEST
        assert 'gone' in raised.value.description and 'budget' in raised.value.description
        managers['reach'].assert_not_called()

    def test_every_field_beyond_reach_is_one_403(self, managers: dict[str, MagicMock]) -> None:
        """Each refusal named, joined"""
        managers['reach'].side_effect = ['host beyond', 'note beyond']

        with pytest.raises(HTTPException) as raised:
            judge_selected_fields(MagicMock(), [HOST, NOTE])

        assert raised.value.code == HTTPStatus.FORBIDDEN
        assert raised.value.description == REACH_SEPARATOR.join(['host beyond', 'note beyond'])


class TestTheWrites:
    """classify_fields - the follow-up run in the create's ledger"""

    @pytest.fixture(name='written')
    def fixture_written(self, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
        """The managers, the template's copies, the concerned groups and the history"""
        types, templates = MagicMock(), MagicMock()
        types.find.return_value = [{'public_id': OTHER_TYPE_ID}]
        by_kind: dict[str, MagicMock] = {'TYPES': types, 'SECTION_TEMPLATES': templates}
        monkeypatch.setattr(field_class_fields_helper.ManagerProvider, 'get_manager',
                            lambda kind, _user: by_kind[kind.name])
        concerned = MagicMock(side_effect=lambda _user, changes: [CONCERNED] * len(changes))
        monkeypatch.setattr(field_class_fields_helper, 'field_concerned_groups_each', concerned)
        history = MagicMock()
        monkeypatch.setattr(field_class_fields_helper, 'record_changes', history)

        return {'types': types, 'templates': templates, 'concerned': concerned, 'history': history}

    def _run(self, selected: list[SelectedField]) -> tuple[dict[str, Any], MagicMock]:
        """The follow-up run on a ledger stand-in"""
        ledger = MagicMock()

        return classify_fields(MagicMock(), selected, SOURCES, CLASS_NAME, COMMENT)(ledger), ledger

    def test_only_the_class_is_set_per_source_recorded_first(self, written: dict[str, Any]) -> None:
        """Two fields of one Type: one write, by name, on the class key only"""
        fields = [SelectedField('type', TYPE_ID, 'host', {'name': 'host'}, [TYPE_ID]),
                  SelectedField('type', TYPE_ID, 'note', {'name': 'note'}, [TYPE_ID])]
        answer, ledger = self._run(fields)

        ledger.updated.assert_called_once_with(written['types'], TYPE_ID, TYPE_DOC)
        written['types'].update.assert_called_once_with(
            {'public_id': TYPE_ID}, {'$set': {'fields.$[field].protection': CLASS_NAME}},
            array_filters=[{'field.name': {'$in': ['host', 'note']}}])
        assert answer == {'changed_fields': [{'source': 'type', 'source_id': TYPE_ID, 'name': 'host'},
                                             {'source': 'type', 'source_id': TYPE_ID, 'name': 'note'}]}

    def test_a_template_field_is_set_on_every_copy(self, written: dict[str, Any]) -> None:
        """The template, then each Type carrying it - each recorded first"""
        _answer, ledger = self._run([SelectedField('template', TEMPLATE_ID, 'note', {'name': 'note'},
                                                   [OTHER_TYPE_ID])])

        assert [call.args[:2] for call in ledger.updated.call_args_list] == [
            (written['templates'], TEMPLATE_ID), (written['types'], OTHER_TYPE_ID)]
        written['types'].find.assert_called_once_with(criteria={'global_template_ids': TEMPLATE_NAME})
        written['templates'].update.assert_called_once()
        assert written['types'].update.call_args.args[0] == {'public_id': OTHER_TYPE_ID}

    def test_one_history_entry_per_field_and_one_groups_read(self, written: dict[str, Any]) -> None:
        """Before regular, after the class; the create's comment; the source names the create"""
        stored: dict[str, Any] = {'name': 'host', 'type': 'text', 'required': True}
        self._run([SelectedField('type', TYPE_ID, 'host', stored, [TYPE_ID])])

        written['concerned'].assert_called_once()
        context, changes, _ledger = written['history'].call_args.args
        assert context.source == HistorySource.FIELD_CLASS_CREATE
        assert context.comment == COMMENT
        assert changes == [(HistoryAction.UPDATE, f'type:{TYPE_ID}:host', stored,
                            {**stored, 'protection': CLASS_NAME}, CONCERNED)]
