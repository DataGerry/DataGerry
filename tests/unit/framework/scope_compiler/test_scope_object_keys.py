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
Unit tests for the scope conditions on the object's own keys and the date value ``'${now}'``

Pinned: the four reserved names resolve without a Type and ahead of a Type field of that name; the user keys take ids
and ``{user: me}`` (equals / in only), the time keys dates, relative dates and ``'${now}'`` (order only); each compiles
on the object's own path - day-granular for a day, exact for ``'${now}'``, a between mixing both covering both
bounds - and the in-memory matcher agrees on objects either side of each bound; staleness ignores the names; the
catalogue lists them with their labels
"""
from datetime import datetime, timezone
from typing import Any

import pytest

from cmdb.framework.scope_compiler import (
    EMPTY_VALUES,
    NOW_TOKEN,
    ScopeContext,
    ScopeField,
    ScopeMessage,
    cast_scope,
    compile_scope,
    document_matches,
    resolve_scope_fields,
    scope_shape_problems,
    type_change_problems,
)
from cmdb.framework.scope_compiler.scope_catalogue import scope_catalogue
from cmdb.framework.scope_compiler.scope_compiler_constants import DATETIME_KIND, USER_KIND
# -------------------------------------------------------------------------------------------------------------------- #

NOW: datetime = datetime(2026, 12, 7, 15, 30, tzinfo=timezone.utc)
NAIVE_NOW: datetime = datetime(2026, 12, 7, 15, 30)
ME: int = 12
OTHER: int = 13
CONTEXT: ScopeContext = ScopeContext(user_id=ME)
KEYS: list[str] = ['author_id', 'editor_id', 'creation_time', 'last_edit_time']


def _block(field: str, op: str, value: Any = None) -> dict[str, Any]:
    """One condition"""
    return {'field': field, 'op': op, **({} if value is None else {'value': value})}


def _cast(blocks: list[dict[str, Any]], types: list[dict[str, ScopeField]] | None = None
          ) -> tuple[list[dict[str, Any]], list[str], dict[str, ScopeField]]:
    """Shape-checked, resolved and cast - every problem"""
    assert not scope_shape_problems(blocks)
    fields, resolution = resolve_scope_fields([block['field'] for block in blocks], types or [])
    cast, casting = cast_scope(blocks, fields)

    return cast, resolution + casting, fields


def _filter(blocks: list[dict[str, Any]]) -> dict[str, Any]:
    """The compiled filter of a scope that casts"""
    cast, problems, fields = _cast(blocks)
    assert not problems

    return compile_scope(cast, fields, NOW, CONTEXT)


def _object(**keys: Any) -> dict[str, Any]:
    """An object carrying the given own keys"""
    return {'public_id': 1, 'type_id': 5, 'fields': [], **keys}


class TestResolution:
    """The reserved names"""

    @pytest.mark.parametrize('name, kind', [('author_id', USER_KIND), ('editor_id', USER_KIND),
                                            ('creation_time', DATETIME_KIND), ('last_edit_time', DATETIME_KIND)])
    def test_each_resolves_without_a_type(self, name: str, kind: str) -> None:
        """No carrier needed - a role on no Type carrying it, or on every Type"""
        fields, problems = resolve_scope_fields([name], [])

        assert not problems
        assert fields == {name: ScopeField(kind)}

    def test_a_type_field_of_that_name_is_not_compared(self) -> None:
        """The object's key wins - the Type field's kind plays no part"""
        fields, problems = resolve_scope_fields(['author_id'], [{'author_id': ScopeField('text')}])

        assert not problems and fields['author_id'] == ScopeField(USER_KIND)


class TestCasting:
    """What the keys take"""

    @pytest.mark.parametrize('block', [
        _block('author_id', 'equals', 5), _block('author_id', 'in', [5, '6']), _block('editor_id', 'not_in', [5]),
        _block('editor_id', 'is_empty'), _block('author_id', 'exists'), _block('author_id', 'equals', {'user': 'me'}),
        _block('editor_id', 'in', {'user': 'me'}), _block('creation_time', 'equals', '2026-12-01'),
        _block('creation_time', 'gte', {'days_ago': 7}), _block('last_edit_time', 'lt', NOW_TOKEN),
        _block('last_edit_time', 'between', ['2026-01-01', NOW_TOKEN]),
        _block('creation_time', 'between', [NOW_TOKEN, '2026-01-01']),
    ], ids=['author-id', 'author-in-with-text-id', 'editor-not-in', 'editor-empty', 'author-exists', 'author-me',
            'editor-in-me', 'created-on-a-day', 'created-in-the-last-week', 'edited-before-now',
            'edited-between-a-day-and-now', 'between-now-first'])
    def test_accepted(self, block: dict[str, Any]) -> None:
        """No problem; ids cast to whole numbers, tokens and dates kept"""
        cast, problems, _ = _cast([block])

        assert not problems
        if block['field'] == 'author_id' and block['op'] == 'in' and isinstance(block['value'], list):
            assert cast[0]['value'] == [5, 6]

    @pytest.mark.parametrize('block, expected', [
        (_block('creation_time', 'equals', NOW_TOKEN),
         ScopeMessage.NOW_NOT_FOR_OPERATOR.value.format(field='creation_time', token=NOW_TOKEN)),
        (_block('creation_time', 'not_equals', NOW_TOKEN),
         ScopeMessage.NOW_NOT_FOR_OPERATOR.value.format(field='creation_time', token=NOW_TOKEN)),
        (_block('author_id', 'contains', 5),
         ScopeMessage.OPERATOR_NOT_FOR_KIND.value.format(field='author_id', kind=USER_KIND, op='contains')),
        (_block('author_id', 'lt', 5),
         ScopeMessage.OPERATOR_NOT_FOR_KIND.value.format(field='author_id', kind=USER_KIND, op='lt')),
        (_block('creation_time', 'in', ['2026-01-01']),
         ScopeMessage.OPERATOR_NOT_FOR_KIND.value.format(field='creation_time', kind=DATETIME_KIND, op='in')),
        (_block('creation_time', 'equals', {'user': 'me'}), ScopeMessage.ME_NOT_FOR_FIELD.value.format(
            field='creation_time')),
        (_block('author_id', 'equals', {'user': 'person'}), ScopeMessage.TOKEN_NOT_FOR_FIELD.value.format(
            field='author_id', token='person', kind='PERSON')),
        (_block('author_id', 'equals', 'bob'), ScopeMessage.VALUE_MISFIT.value.format(
            value='"bob"', field='author_id', expected='a whole number (an id)')),
    ], ids=['now-equals', 'now-not-equals', 'contains', 'order-on-a-user', 'in-on-a-time', 'me-on-a-time',
            'person-token', 'a-name'])
    def test_refused(self, block: dict[str, Any], expected: str) -> None:
        """Named"""
        assert _cast([block])[1] == [expected]

    def test_me_stands_only_on_the_user_keys(self) -> None:
        """A person selector takes person / groups - never me"""
        person: dict[str, ScopeField] = {'owner': ScopeField('person', selectable=frozenset({'PERSON'}))}

        assert _cast([_block('owner', 'equals', {'user': 'me'})], [person])[1] == [
            ScopeMessage.ME_NOT_FOR_FIELD.value.format(field='owner')]

    def test_now_on_a_type_date_field(self) -> None:
        """Every date takes it - by order only"""
        dates: dict[str, ScopeField] = {'due': ScopeField('date')}

        assert not _cast([_block('due', 'lt', NOW_TOKEN)], [dates])[1]
        assert _cast([_block('due', 'equals', NOW_TOKEN)], [dates])[1] == [
            ScopeMessage.NOW_NOT_FOR_OPERATOR.value.format(field='due', token=NOW_TOKEN)]

    def test_now_on_a_text_field_is_plain_text(self) -> None:
        """Only a date reads it as the instant"""
        cast, problems, _ = _cast([_block('name', 'equals', NOW_TOKEN)], [{'name': ScopeField('text')}])

        assert not problems and cast[0]['value'] == NOW_TOKEN


class TestCompile:
    """On the object's own path"""

    @pytest.mark.parametrize('block, expected', [
        (_block('author_id', 'equals', 5), {'author_id': {'$eq': 5}}),
        (_block('author_id', 'in', [5, 6]), {'author_id': {'$in': [5, 6]}}),
        (_block('editor_id', 'not_equals', 5), {'editor_id': {'$nin': [5, *EMPTY_VALUES], '$type': 'number'}}),
        (_block('editor_id', 'not_in', [5]), {'editor_id': {'$nin': [5, *EMPTY_VALUES], '$type': 'number'}}),
        (_block('editor_id', 'is_empty'), {'editor_id': {'$in': EMPTY_VALUES}}),
        (_block('editor_id', 'exists'), {'editor_id': {'$nin': EMPTY_VALUES}}),
        (_block('author_id', 'equals', {'user': 'me'}), {'author_id': {'$in': [ME]}}),
        (_block('last_edit_time', 'lt', NOW_TOKEN), {'last_edit_time': {'$lt': NAIVE_NOW}}),
        (_block('last_edit_time', 'gte', NOW_TOKEN), {'last_edit_time': {'$gte': NAIVE_NOW}}),
        (_block('creation_time', 'gte', {'days_ago': 7}), {'creation_time': {'$gte': datetime(2026, 11, 30)}}),
        (_block('creation_time', 'equals', '2026-12-01'), {'creation_time': {
            '$gte': datetime(2026, 12, 1), '$lte': datetime(2026, 12, 1, 23, 59, 59, 999999)}}),
        (_block('creation_time', 'between', ['2026-12-01', NOW_TOKEN]), {'creation_time': {
            '$gte': datetime(2026, 12, 1), '$lte': NAIVE_NOW}}),
        (_block('creation_time', 'between', [NOW_TOKEN, '2026-12-07']), {'creation_time': {
            '$gte': datetime(2026, 12, 7), '$lte': datetime(2026, 12, 7, 23, 59, 59, 999999)}}),
    ], ids=['equals', 'in', 'not-equals', 'not-in', 'is-empty', 'exists', 'me', 'before-now', 'from-now',
            'last-week', 'on-a-day', 'between-a-day-and-now', 'between-now-and-today-covers-today'])
    def test_the_fragment(self, block: dict[str, Any], expected: dict[str, Any]) -> None:
        """One fragment, no field entry match"""
        assert _filter([block]) == {'$and': [expected]}

    def test_an_unresolved_me_matches_nobody(self) -> None:
        """No judged user - no id"""
        cast, _, fields = _cast([_block('author_id', 'equals', {'user': 'me'})])

        assert compile_scope(cast, fields, NOW, ScopeContext()) == {'$and': [{'author_id': {'$in': []}}]}

    def test_a_type_date_compares_now_on_its_entry(self) -> None:
        """Exact, inside the field entry"""
        fields: dict[str, ScopeField] = {'due': ScopeField('date')}

        assert compile_scope([_block('due', 'lt', NOW_TOKEN)], fields, NOW) == {'$and': [
            {'fields': {'$elemMatch': {'name': 'due', 'value': {'$lt': NAIVE_NOW}}}}]}


class TestTheMatcherAgrees:
    """The compiled filter judged in memory, as can() judges a state no query reaches"""

    @pytest.mark.parametrize('block, matching, other', [
        (_block('author_id', 'equals', {'user': 'me'}), _object(author_id=ME), _object(author_id=OTHER)),
        (_block('editor_id', 'is_empty'), _object(editor_id=None), _object(editor_id=OTHER)),
        (_block('editor_id', 'is_empty'), _object(), _object(editor_id=ME)),
        (_block('editor_id', 'not_equals', OTHER), _object(editor_id=ME), _object(editor_id=None)),
        (_block('last_edit_time', 'lt', NOW_TOKEN), _object(last_edit_time=datetime(2026, 12, 7, 15, 29)),
         _object(last_edit_time=datetime(2026, 12, 7, 15, 31))),
        (_block('creation_time', 'gte', {'days_ago': 7}), _object(creation_time=datetime(2026, 11, 30, 0, 0)),
         _object(creation_time=datetime(2026, 11, 29, 23, 59))),
        (_block('creation_time', 'equals', '2026-12-01'), _object(creation_time=datetime(2026, 12, 1, 23, 0)),
         _object(creation_time=datetime(2026, 12, 2, 0, 0))),
        (_block('creation_time', 'between', ['2026-12-01', NOW_TOKEN]),
         _object(creation_time=datetime(2026, 12, 7, 15, 30)), _object(creation_time=datetime(2026, 12, 7, 15, 31))),
        (_block('creation_time', 'lt', NOW_TOKEN), _object(creation_time=datetime(2026, 12, 7, 15, 29,
                                                                                  tzinfo=timezone.utc)),
         _object()),
    ], ids=['me', 'editor-null', 'editor-missing', 'negation-excludes-empty', 'before-now', 'last-week-start',
            'whole-day', 'between-ends-at-now', 'aware-stored-and-missing'])
    def test_either_side(self, block: dict[str, Any], matching: dict[str, Any], other: dict[str, Any]) -> None:
        """The matching object matches, the other does not"""
        compiled: dict[str, Any] = _filter([block])

        assert document_matches(matching, compiled)
        assert not document_matches(other, compiled)


def test_staleness_ignores_the_object_keys() -> None:
    """A Type dropping its own field of a reserved name breaks no condition - the condition never compared it"""
    assignment: dict[str, Any] = {'public_id': 70, 'scope': [_block('author_id', 'equals', {'user': 'me'})]}

    assert not type_change_problems(5, {'author_id': ScopeField('text')}, {}, [assignment])


def test_the_catalogue_lists_the_keys_and_now() -> None:
    """Names, labels and kinds in order; the date token and its operators; me's operators"""
    catalogue: dict[str, Any] = scope_catalogue()

    assert catalogue['object_keys'] == [
        {'name': 'author_id', 'label': 'Author', 'kind': USER_KIND},
        {'name': 'editor_id', 'label': 'Last editor', 'kind': USER_KIND},
        {'name': 'creation_time', 'label': 'Created', 'kind': DATETIME_KIND},
        {'name': 'last_edit_time', 'label': 'Last edited', 'kind': DATETIME_KIND}]
    assert catalogue['date_tokens'] == [NOW_TOKEN]
    assert catalogue['now_operators'] == ['lt', 'lte', 'gt', 'gte', 'between']
    assert catalogue['me_operators'] == ['equals', 'in']
    assert catalogue['kind_operators'][USER_KIND] == ['equals', 'not_equals', 'in', 'not_in', 'exists', 'is_empty']
    assert [key['name'] for key in catalogue['object_keys']] == KEYS
