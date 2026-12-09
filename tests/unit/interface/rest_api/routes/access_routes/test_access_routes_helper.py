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
Unit tests for the access rule routes' helpers

Past MagicMock managers, no database: a missing document is a 404 naming it; every problem of one write is one 400,
the rules that found nothing left out; a write a unique index refused - a lost race the pre-check could not see - is
the pre-check's own 400, and any other write failure is raised unchanged for the route's 500
"""
import json
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from flask import Flask
from werkzeug.exceptions import BadRequest, NotFound

from cmdb.errors.database import DocumentDuplicateKeyError
from cmdb.errors.manager.field_classes_manager import (
    FieldClassesManagerInsertError,
    FieldClassesManagerUpdateError,
)
from cmdb.models.access_model import CmdbFieldClass, HistoryKind
from cmdb.interface.rest_api.routes.access_routes import access_routes_helper
from cmdb.interface.rest_api.routes.access_routes.access_history_helper import ChangeContext
from cmdb.interface.rest_api.routes import routes_helper
from cmdb.interface.rest_api.routes.routes_helper import PROBLEM_SEPARATOR, abort_on_problems
from cmdb.interface.rest_api.routes.access_routes.access_routes_helper import (
    as_model_json,
    create_response,
    delete_or_404,
    delete_response,
    insert_or_400,
    load_or_404,
    update_or_400,
    update_response,
)
# -------------------------------------------------------------------------------------------------------------------- #

PUBLIC_ID: int = 11
TAKEN: str = 'taken!'
CLASS: dict[str, Any] = {'name': 'compliance', 'description': ''}
STORED_CLASS: dict[str, Any] = {'name': 'compliance', 'public_id': PUBLIC_ID}
CHANGE: ChangeContext = ChangeContext(MagicMock(), HistoryKind.FIELD_CLASS)
CASCADED_ID: int = 23
FOLLOW_UP_KEY: str = 'changed_fields'


@pytest.fixture(name='no_history')
def fixture_no_history(monkeypatch: pytest.MonkeyPatch) -> None:
    """No history read or written - the helpers' own behaviour is under test"""
    monkeypatch.setattr(access_routes_helper, 'concerned_groups', lambda *_args: set())
    monkeypatch.setattr(access_routes_helper, 'record_change', lambda *_args: None)


def _manager() -> MagicMock:
    """A field class manager stand-in carrying the real error map"""
    manager = MagicMock()
    manager.model = CmdbFieldClass
    manager.exceptions = {'insert': FieldClassesManagerInsertError, 'update': FieldClassesManagerUpdateError}

    return manager


def _duplicate(error: type[Exception]) -> Exception:
    """A manager error carrying the unique index's refusal, as the manager raises it"""
    cause = DocumentDuplicateKeyError('E11000')
    wrapped: Exception = error(cause)
    wrapped.__cause__ = cause

    return wrapped


class TestLoadOr404:
    """A stored document, or a 404 naming it."""

    def test_the_stored_document_through_its_model(self) -> None:
        """Read as a dict, answered as the model writes it: every key in the model's order, a missing one filled"""
        manager = _manager()
        manager.get_item.return_value = STORED_CLASS

        loaded: dict[str, Any] = load_or_404(manager, PUBLIC_ID, 'Field class')

        assert list(loaded) == ['public_id', 'name', 'description']
        assert loaded == {**STORED_CLASS, 'description': ''}
        manager.get_item.assert_called_once_with(PUBLIC_ID, as_dict=True)

    def test_several_documents_through_the_model(self) -> None:
        """Each one as the model writes it, in the order given"""
        second: dict[str, Any] = {**STORED_CLASS, 'public_id': PUBLIC_ID + 1}

        assert [item['public_id'] for item in as_model_json(CmdbFieldClass, [STORED_CLASS, second])] == [
            PUBLIC_ID, PUBLIC_ID + 1]

    def test_a_missing_document(self) -> None:
        """404 naming the label and the id"""
        manager = _manager()
        manager.get_item.return_value = None

        with pytest.raises(NotFound) as raised:
            load_or_404(manager, PUBLIC_ID, 'Field class')

        assert raised.value.description == f'Field class {PUBLIC_ID} does not exist!'


class TestAbortOnProblems:
    """Every problem in one 400."""

    @pytest.mark.parametrize('problems', [[], [None, None]], ids=['none', 'all-clear'])
    def test_nothing_found_goes_on(self, problems: list[str | None]) -> None:
        """No exception"""
        abort_on_problems(problems)

    def test_the_problems_found_are_joined(self) -> None:
        """The None entries left out"""
        with pytest.raises(BadRequest) as raised:
            abort_on_problems(['first', None, 'second'])

        assert raised.value.description == PROBLEM_SEPARATOR.join(['first', 'second'])


@pytest.mark.usefixtures('no_history')
class TestALostRace:
    """A unique index refusing the write is the pre-check's 400; anything else is raised."""

    def test_a_create(self) -> None:
        """Insert refused by the index"""
        manager = _manager()
        manager.insert_item.side_effect = _duplicate(FieldClassesManagerInsertError)

        with pytest.raises(BadRequest) as raised:
            create_response(manager, CmdbFieldClass, CLASS, TAKEN, CHANGE)

        assert raised.value.description == TAKEN

    def test_an_update(self) -> None:
        """Update refused by the index"""
        manager = _manager()
        manager.update_item.side_effect = _duplicate(FieldClassesManagerUpdateError)

        with pytest.raises(BadRequest) as raised:
            update_response(manager, CmdbFieldClass, PUBLIC_ID, dict(CLASS), TAKEN, CHANGE, dict(STORED_CLASS))

        assert raised.value.description == TAKEN

    def test_another_failure_is_raised_unchanged(self) -> None:
        """For the route's 500"""
        manager = _manager()
        failure = FieldClassesManagerInsertError('disk full')
        manager.insert_item.side_effect = failure

        with pytest.raises(FieldClassesManagerInsertError) as raised:
            create_response(manager, CmdbFieldClass, CLASS, TAKEN, CHANGE)

        assert raised.value is failure


@pytest.mark.usefixtures('no_history')
class TestADocumentGoneMeanwhile:
    """A document deleted between the route's judgement and the write answers 404 - no write, nothing recorded"""

    def test_an_update_whose_snapshot_read_finds_nothing(self) -> None:
        """Gone before the write: nothing is written"""
        manager = _manager()
        manager.get_item.return_value = None

        with pytest.raises(NotFound) as raised:
            update_response(manager, CmdbFieldClass, PUBLIC_ID, dict(CLASS), TAKEN, CHANGE, dict(STORED_CLASS))

        assert str(PUBLIC_ID) in raised.value.description
        manager.update_item.assert_not_called()

    def test_an_update_that_matched_nothing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Gone between the read and the write: 404, and no undo of an update that never happened"""
        manager = _manager()
        manager.get_item.return_value = dict(STORED_CLASS)
        manager.update_item.return_value = False
        undone: list[Any] = []
        monkeypatch.setattr(routes_helper, 'undo_or_abort', lambda ledger, _message: undone.append(ledger))

        with pytest.raises(NotFound):
            update_response(manager, CmdbFieldClass, PUBLIC_ID, dict(CLASS), TAKEN, CHANGE, dict(STORED_CLASS))

        assert not undone[0].entries
        manager.replace.assert_not_called()

    def test_a_delete_whose_snapshot_read_finds_nothing(self) -> None:
        """Gone before the write: no cascade, no delete"""
        manager = _manager()
        manager.get_item.return_value = None
        cascade = MagicMock()

        with pytest.raises(NotFound):
            delete_response(manager, dict(STORED_CLASS), CHANGE, cascade)

        cascade.assert_not_called()
        manager.delete_item.assert_not_called()

    def test_a_delete_that_matched_nothing_undoes_the_cascade(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Gone between the read and the delete: the cascade's writes are undone, the vanished one is not recorded"""
        manager = _manager()
        manager.get_item.return_value = dict(STORED_CLASS)
        manager.delete_item.return_value = False
        cascaded = MagicMock()
        undone: list[Any] = []
        monkeypatch.setattr(routes_helper, 'undo_or_abort', lambda ledger, _message: undone.append(ledger))

        def cascade(ledger: Any) -> dict[str, Any]:
            ledger.deleted(cascaded, CASCADED_ID, {'public_id': CASCADED_ID})
            return {}

        with pytest.raises(NotFound):
            delete_response(manager, dict(STORED_CLASS), CHANGE, cascade)

        assert [entry.manager for entry in undone[0].entries] == [cascaded]


@pytest.mark.usefixtures('no_history')
class TestACreateFollowUp:
    """What goes with a new document runs in its ledger after it - answered beside it, undone with it"""

    def test_its_answer_goes_next_to_the_document(self) -> None:
        """The follow-up gets the create's ledger, holding the new document; its keys join the 201"""
        manager = _manager()
        manager.insert_item.return_value = PUBLIC_ID
        seen: list[Any] = []

        def follow_up(ledger: Any) -> dict[str, Any]:
            seen.append([entry.manager for entry in ledger.entries])
            return {FOLLOW_UP_KEY: [CASCADED_ID]}

        response = create_response(manager, CmdbFieldClass, dict(CLASS), TAKEN, CHANGE, follow_up=follow_up)
        payload: dict[str, Any] = json.loads(response.get_data())

        assert response.status_code == HTTPStatus.CREATED
        assert payload[FOLLOW_UP_KEY] == [CASCADED_ID]
        assert payload['result_id'] == PUBLIC_ID
        assert seen == [[manager]]

    def test_without_one_the_answer_adds_nothing(self) -> None:
        """The create as it always was"""
        manager = _manager()
        manager.insert_item.return_value = PUBLIC_ID

        payload: dict[str, Any] = json.loads(create_response(manager, CmdbFieldClass, dict(CLASS), TAKEN,
                                                             CHANGE).get_data())

        assert FOLLOW_UP_KEY not in payload

    def test_a_failing_follow_up_undoes_the_document_and_its_own_writes(self,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
        """All or nothing: the new document and what the follow-up recorded before failing are undone"""
        manager = _manager()
        manager.insert_item.return_value = PUBLIC_ID
        cascaded = MagicMock()
        undone: list[Any] = []
        monkeypatch.setattr(routes_helper, 'undo_or_abort', lambda ledger, _message: undone.append(ledger))
        failure = RuntimeError('field write failed')

        def follow_up(ledger: Any) -> dict[str, Any]:
            ledger.updated(cascaded, CASCADED_ID, {'public_id': CASCADED_ID})
            raise failure

        with pytest.raises(RuntimeError) as raised:
            create_response(manager, CmdbFieldClass, dict(CLASS), TAKEN, CHANGE, follow_up=follow_up)

        assert raised.value is failure
        assert [entry.manager for entry in undone[0].entries] == [manager, cascaded]


@pytest.mark.usefixtures('no_history')
class TestTheLoadedDocumentIsTheSnapshot:
    """Within a request, the document load_or_404 read is the write's undo snapshot - not read again"""

    @pytest.mark.parametrize('write', ['update', 'delete'])
    def test_one_read_per_request(self, write: str) -> None:
        """load_or_404, then the write: one get_item"""
        manager = _manager()
        manager.collection = 'access.fieldClasses'
        manager.get_item.return_value = dict(STORED_CLASS)
        manager.update_item.return_value = manager.delete_item.return_value = True

        with Flask(__name__).test_request_context('/'):
            stored = load_or_404(manager, PUBLIC_ID, 'Field class')

            if write == 'update':
                update_response(manager, CmdbFieldClass, PUBLIC_ID, dict(CLASS), TAKEN, CHANGE, stored)
            else:
                delete_response(manager, stored, CHANGE)

        manager.get_item.assert_called_once_with(PUBLIC_ID, as_dict=True)

    def test_outside_a_request_the_write_reads_its_snapshot(self) -> None:
        """No request to keep it in - read again"""
        manager = _manager()
        manager.get_item.return_value = dict(STORED_CLASS)
        manager.update_item.return_value = True

        stored = load_or_404(manager, PUBLIC_ID, 'Field class')
        update_response(manager, CmdbFieldClass, PUBLIC_ID, dict(CLASS), TAKEN, CHANGE, stored)

        assert manager.get_item.call_count == 2


class TestTheWriteCores:
    """The plain writes every access document shares - a scope filter's routes, the Rule Wizard, the history ones"""

    def test_an_insert_answers_the_new_id_and_a_taken_name_is_the_400(self) -> None:
        """The id passed back; the index's refusal the route's message"""
        manager = _manager()
        manager.insert_item.return_value = PUBLIC_ID

        assert insert_or_400(manager, dict(CLASS), TAKEN) == PUBLIC_ID

        manager.insert_item.side_effect = _duplicate(FieldClassesManagerInsertError)

        with pytest.raises(BadRequest) as raised:
            insert_or_400(manager, dict(CLASS), TAKEN)

        assert raised.value.description == TAKEN

    @pytest.mark.parametrize('found, refused, expected', [
        (True, False, None), (False, False, NotFound), (True, True, BadRequest),
    ], ids=['written', 'gone', 'taken'])
    def test_an_update(self, found: bool, refused: bool, expected: type[Exception] | None) -> None:
        """Written, gone (404) or refused by the index (400)"""
        manager = _manager()
        manager.update_item.return_value = found

        if refused:
            manager.update_item.side_effect = _duplicate(FieldClassesManagerUpdateError)

        if expected is None:
            update_or_400(manager, PUBLIC_ID, dict(STORED_CLASS), TAKEN)
        else:
            with pytest.raises(expected):
                update_or_400(manager, PUBLIC_ID, dict(STORED_CLASS), TAKEN)

        manager.update_item.assert_called_once_with(PUBLIC_ID, STORED_CLASS)

    @pytest.mark.parametrize('found', [True, False], ids=['deleted', 'gone'])
    def test_a_delete(self, found: bool) -> None:
        """A delete finding nothing is the 404"""
        manager = _manager()
        manager.delete_item.return_value = found

        if found:
            delete_or_404(manager, PUBLIC_ID)
        else:
            with pytest.raises(NotFound):
                delete_or_404(manager, PUBLIC_ID)

        manager.delete_item.assert_called_once_with(PUBLIC_ID)


def test_an_update_with_known_groups_reads_them_not_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """The route's groups go into the entry; concerned_groups is not asked"""
    asked = MagicMock(return_value=set())
    entry = MagicMock()
    monkeypatch.setattr(access_routes_helper, 'concerned_groups', asked)
    monkeypatch.setattr(access_routes_helper, 'record_change', entry)
    manager = _manager()
    manager.get_item.return_value = dict(STORED_CLASS)

    with Flask(__name__).test_request_context('/'):
        update_response(manager, CmdbFieldClass, PUBLIC_ID, dict(CLASS), TAKEN, CHANGE, dict(STORED_CLASS), [4, 6])

    asked.assert_not_called()
    assert entry.call_args.args[5] == {4, 6}
