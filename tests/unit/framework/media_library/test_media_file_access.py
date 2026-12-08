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
Unit tests for the media file access rule: a file attached to objects is as readable as any of them

The access judgement is stubbed (``hidden_types_of``, ``admitted_object_ids``, ``scope_filter`` patched) and the objects
manager is a mock answering which objects exist; what is asserted is which files are hidden, which references a write
keeps, refuses or adds
"""
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.framework.media_library import media_file_access
from cmdb.framework.media_library.media_file_access import (
    abort_if_subtree_holds_hidden,
    file_is_hidden,
    list_visible_files,
    merge_references,
    reference_ids,
)
# -------------------------------------------------------------------------------------------------------------------- #

PATH: str = 'cmdb.framework.media_library.media_file_access'
VISIBLE, HIDDEN, GONE = 1, 2, 3
LIMIT, SKIP = 100, 200
SORT: list[tuple[str, int]] = [('filename', 1)]
EXISTING: list[int] = [VISIBLE, HIDDEN]


@pytest.fixture(autouse=True)
def _rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """Something is restricted; only VISIBLE is admitted"""
    monkeypatch.setattr(media_file_access, 'hidden_types_of', lambda _user: _hidden(True))
    monkeypatch.setattr(media_file_access, 'admitted_object_ids',
                        lambda _user, _operation, ids: frozenset(i for i in ids if i == VISIBLE))


def _hidden(restricted: bool) -> MagicMock:
    """A reader's hidden objects, restricted or not"""
    hidden = MagicMock()
    hidden.hides_anything.return_value = restricted

    return hidden


def _objects() -> MagicMock:
    """An objects manager answering which of the asked ids exist"""
    manager = MagicMock()
    manager.get_distinct.side_effect = lambda _key, criteria: [
        i for i in criteria['public_id']['$in'] if i in EXISTING]

    return manager


def _file(reference: Any, public_id: int = 10) -> dict[str, Any]:
    """A stored file document"""
    return {'public_id': public_id, 'metadata': {'reference': reference}}


@pytest.mark.parametrize('raw, ids', [(None, []), (5, [5]), ([5, 5, 6], [5, 6]), (True, []), ('x', []),
                                       ([5, 'x', None], [5])])
def test_reference_ids(raw: Any, ids: list[int]) -> None:
    """One id or a list; anything else none; each once"""
    assert reference_ids({'reference': raw}) == ids


@pytest.mark.parametrize('reference, hidden', [
    (HIDDEN, True), ([HIDDEN, VISIBLE], False), (VISIBLE, False), (GONE, False), (None, False),
], ids=['hidden-only', 'shared', 'visible', 'gone', 'unattached'])
def test_a_file_is_hidden_when_none_of_its_existing_objects_is_visible(reference: Any, hidden: bool) -> None:
    """Any visible object makes it readable; objects that are gone do not count"""
    assert file_is_hidden(_objects(), MagicMock(), _file(reference)) is hidden


def test_nothing_is_hidden_from_a_reader_holding_every_type(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every Type held in full: no object read at all"""
    monkeypatch.setattr(media_file_access, 'hidden_types_of', lambda _user: _hidden(False))
    objects = _objects()

    assert file_is_hidden(objects, MagicMock(), _file(HIDDEN)) is False
    objects.get_distinct.assert_not_called()


def test_a_restricted_reader_lists_through_the_visible_files_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """One read of the page with the reader's object filter - no hidden id list, no second criteria"""
    monkeypatch.setattr(media_file_access, 'hidden_types_of', lambda _user: _hidden(True))
    files = MagicMock()

    with patch(f'{PATH}.scope_filter', return_value={'x': 1}):
        result = list_visible_files(files, MagicMock(), {'metadata.folder': False}, limit=LIMIT, skip=SKIP,
                                    sort=SORT)

    assert result is files.get_many_visible_media_files.return_value
    files.get_many_visible_media_files.assert_called_once_with({'metadata.folder': False}, {'x': 1}, limit=LIMIT,
                                                               skip=SKIP, sort=SORT)
    files.get_many_media_files.assert_not_called()


def test_a_reader_holding_every_type_lists_every_match(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing hidden - the plain read"""
    monkeypatch.setattr(media_file_access, 'hidden_types_of', lambda _user: _hidden(False))
    files = MagicMock()

    result = list_visible_files(files, MagicMock(), {'a': 1}, limit=LIMIT)

    assert result is files.get_many_media_files.return_value
    files.get_many_visible_media_files.assert_not_called()


def test_a_left_out_hidden_reference_is_kept() -> None:
    """The writer sends back the visible object only: the hidden one stays"""
    metadata: dict[str, Any] = {'reference': [VISIBLE]}

    merge_references(_objects(), MagicMock(), [VISIBLE, HIDDEN], metadata)

    assert metadata['reference'] == [VISIBLE, HIDDEN]


def test_a_left_out_visible_reference_is_dropped() -> None:
    """The writer may detach what it sees"""
    metadata: dict[str, Any] = {'reference': [HIDDEN]}

    merge_references(_objects(), MagicMock(), [VISIBLE, HIDDEN], metadata)

    assert metadata['reference'] == [HIDDEN]


def test_attaching_to_a_hidden_object_is_a_403() -> None:
    """A new reference the writer may not see"""
    with pytest.raises(HTTPException) as exc_info:
        merge_references(_objects(), MagicMock(), [VISIBLE], {'reference': [VISIBLE, HIDDEN]})

    assert exc_info.value.code == 403


def test_attaching_to_no_object_is_a_400() -> None:
    """A new reference naming nothing"""
    with pytest.raises(HTTPException) as exc_info:
        merge_references(_objects(), MagicMock(), [], {'reference': GONE})

    assert exc_info.value.code == 400
    assert str(GONE) in exc_info.value.description


def test_an_internal_writer_is_judged_by_nothing() -> None:
    """No user"""
    objects = _objects()

    merge_references(objects, None, [], {'reference': GONE})

    objects.get_distinct.assert_not_called()


def test_a_subtree_holding_a_hidden_file_is_a_403_naming_it() -> None:
    """One file of the folder is attached only to the hidden object"""
    levels = [[_file(None, 20)], [_file(VISIBLE, 21), _file(HIDDEN, 22)]]

    with pytest.raises(HTTPException) as exc_info:
        abort_if_subtree_holds_hidden(_objects(), MagicMock(), levels)

    assert exc_info.value.code == 403
    assert '22' in exc_info.value.description


def test_a_subtree_of_visible_files_passes() -> None:
    """Shared and visible files only"""
    abort_if_subtree_holds_hidden(_objects(), MagicMock(), [[_file([HIDDEN, VISIBLE], 30)], [_file(GONE, 31)]])
