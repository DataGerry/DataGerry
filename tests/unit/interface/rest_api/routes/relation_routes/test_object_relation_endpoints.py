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
Unit tests for the CmdbObjectRelation write checks of relations_helper and object_relation_routes

Pure tests: the objects manager is a stub and the caller's denied types are handed in. Pinned:

  - ``resolve_object_relation_endpoints`` answers the endpoints' REAL type ids, reads both objects in one projected
    query, and refuses a missing, unreadable or wrong-typed endpoint per side - the parent judged by
    ``parent_type_ids``, the child by ``child_type_ids``, as the definition-update cascade judges them
  - an unreadable endpoint gets the same answer as a missing one
  - ``object_relation_field_values_blocker`` holds the values to the relation's declared fields, once each, and to
    their value rules (cap, link shape, pattern) - a value the stored instance already holds is not judged again
  - ``stamp_object_relation_references`` overwrites whatever type ids the body sent
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.framework.object_field_value_constants import FieldValueError
from cmdb.models.relation_model import RelationKey
from cmdb.interface.rest_api.routes.relation_routes.relation_constants import RELATION_FIELD_VALUE_ERROR_SEPARATOR
from cmdb.utils import UrlProblem
from cmdb.models.type_model import LINK_VALUE_MAX_LENGTH, TEXT_VALUE_MAX_LENGTH
from cmdb.framework.access_engine import record_read_scope
from cmdb.interface.rest_api.routes.relation_routes import object_relation_routes
from cmdb.interface.rest_api.routes.relation_routes.relations_helper import (
    RelationReadScope,
    ENDPOINT_PROJECTION,
    guard_object_relation_field_values,
    object_relation_field_values_blocker,
    resolve_object_relation_endpoints,
)
from cmdb.interface.rest_api.routes.relation_routes.object_relation_routes import stamp_object_relation_references
# -------------------------------------------------------------------------------------------------------------------- #

RELATION_ID: int = 5
PARENT_ID: int = 10
CHILD_ID: int = 20
PARENT_TYPE: int = 1
CHILD_TYPE: int = 2
OTHER_TYPE: int = 3
FORGED_TYPE: int = 99
REQUEST_USER = MagicMock(name='request_user')

RELATION: dict[str, Any] = {
    RelationKey.PUBLIC_ID.value: RELATION_ID,
    RelationKey.PARENT_TYPE_IDS.value: [PARENT_TYPE],
    RelationKey.CHILD_TYPE_IDS.value: [CHILD_TYPE],
    RelationKey.FIELDS.value: [{'name': 'cable', 'type': 'text'}, {'name': 'port', 'type': 'text'}],
}


def _objects(stored: dict[int, int]) -> MagicMock:
    """An objects manager whose find answers the given object -> type pairs the read's Type filter admits"""
    def _find(criteria: dict[str, Any], **_kwargs: Any) -> list[dict[str, Any]]:
        denied: list[int] = next((part['type_id']['$nin'] for part in criteria.get('$and', []) if 'type_id' in part),
                                 [])

        return [{'public_id': object_id, 'type_id': type_id} for object_id, type_id in stored.items()
                if type_id not in denied]

    manager = MagicMock()
    manager.find.side_effect = _find

    return manager


def _resolve(stored: dict[int, int], parent_id: Any = PARENT_ID, child_id: Any = CHILD_ID,
             denied: list[int] | None = None) -> tuple[int, int]:
    """Runs the resolver against the given stored objects, with nothing denied unless given"""
    return resolve_object_relation_endpoints(RELATION, parent_id, child_id, _objects(stored),
                                             RelationReadScope(denied or []))


class TestResolveObjectRelationEndpoints:
    """Both endpoints read, judged per side, and their real types answered"""

    def test_answers_the_endpoints_real_types(self) -> None:
        """The types the route stores come from the objects"""
        assert _resolve({PARENT_ID: PARENT_TYPE, CHILD_ID: CHILD_TYPE}) == (PARENT_TYPE, CHILD_TYPE)

    def test_the_denied_types_are_not_read_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The route resolves them once and hands them in, so an update reads them once for both of its checks"""
        resolver = MagicMock()
        monkeypatch.setattr(record_read_scope, 'unreachable_type_ids', resolver)

        _resolve({PARENT_ID: PARENT_TYPE, CHILD_ID: CHILD_TYPE})

        resolver.assert_not_called()

    def test_both_objects_are_read_in_one_projected_query(self) -> None:
        """Existence and type, nothing more"""
        manager = _objects({PARENT_ID: PARENT_TYPE, CHILD_ID: CHILD_TYPE})

        resolve_object_relation_endpoints(RELATION, PARENT_ID, CHILD_ID, manager, RelationReadScope([]))

        manager.find.assert_called_once_with(
            criteria={'public_id': {'$in': [PARENT_ID, CHILD_ID]}}, projection=ENDPOINT_PROJECTION,
        )

    @pytest.mark.parametrize('stored, missing, role', [
        ({CHILD_ID: CHILD_TYPE}, PARENT_ID, 'parent'),
        ({PARENT_ID: PARENT_TYPE}, CHILD_ID, 'child'),
    ])
    def test_a_missing_endpoint_is_refused_and_named(self, stored: dict[int, int],
                                                      missing: int, role: str) -> None:
        """The message names the side and the id"""
        with pytest.raises(HTTPException) as caught:
            _resolve(stored)

        assert caught.value.code == HTTPStatus.BAD_REQUEST
        assert role in caught.value.description
        assert str(missing) in caught.value.description

    def test_an_unreadable_endpoint_is_answered_like_a_missing_one(self) -> None:
        """Nothing in the answer tells the caller the object exists"""
        with pytest.raises(HTTPException) as unreadable:
            _resolve({PARENT_ID: PARENT_TYPE, CHILD_ID: CHILD_TYPE}, denied=[CHILD_TYPE])
        with pytest.raises(HTTPException) as missing:
            _resolve({PARENT_ID: PARENT_TYPE})

        assert unreadable.value.description == missing.value.description

    def test_the_read_runs_through_the_caller_s_object_filter(self) -> None:
        """The denied Type is left out by the query itself"""
        manager = _objects({PARENT_ID: PARENT_TYPE, CHILD_ID: CHILD_TYPE})

        with pytest.raises(HTTPException):
            resolve_object_relation_endpoints(RELATION, PARENT_ID, CHILD_ID, manager, RelationReadScope([CHILD_TYPE]))

        assert manager.find.call_args.kwargs['criteria'] == {'$and': [
            {'public_id': {'$in': [PARENT_ID, CHILD_ID]}}, {'type_id': {'$nin': [CHILD_TYPE]}}]}

    @pytest.mark.parametrize('stored, type_id, role', [
        ({PARENT_ID: OTHER_TYPE, CHILD_ID: CHILD_TYPE}, OTHER_TYPE, 'parent'),
        ({PARENT_ID: PARENT_TYPE, CHILD_ID: OTHER_TYPE}, OTHER_TYPE, 'child'),
        ({PARENT_ID: CHILD_TYPE, CHILD_ID: PARENT_TYPE}, CHILD_TYPE, 'parent'),
    ], ids=['parent-not-allowed', 'child-not-allowed', 'sides-swapped'])
    def test_a_type_the_side_does_not_allow_is_refused(self, stored: dict[int, int],
                                                        type_id: int, role: str) -> None:
        """Per side: a parent type is not allowed as a child, and the other way round"""
        with pytest.raises(HTTPException) as caught:
            _resolve(stored)

        assert caught.value.code == HTTPStatus.BAD_REQUEST
        assert f'Type with ID:{type_id}' in caught.value.description
        assert role in caught.value.description

    @pytest.mark.parametrize('parent_id, child_id', [(None, CHILD_ID), (PARENT_ID, PARENT_ID)])
    def test_the_shape_rules_come_first(self, parent_id: Any, child_id: Any) -> None:
        """A missing id or the same object on both sides is refused before anything is read"""
        manager = _objects({})

        with pytest.raises(HTTPException):
            resolve_object_relation_endpoints(RELATION, parent_id, child_id, manager, RelationReadScope([]))

        manager.find.assert_not_called()


class TestFieldValues:
    """Every value names a declared field, once"""

    @pytest.mark.parametrize('field_values', [
        None, [], [{'name': 'cable', 'value': 'x'}], [{'name': 'cable', 'value': ''}, {'name': 'port', 'value': 1}],
    ], ids=['absent', 'empty', 'one', 'two'])
    def test_declared_names_pass(self, field_values: Any) -> None:
        """Including no values at all"""
        assert object_relation_field_values_blocker(RELATION, field_values) is None

    def test_an_undeclared_name_is_refused_and_named(self) -> None:
        """The relation's field cascade would never reach it"""
        blocker = object_relation_field_values_blocker(RELATION, [{'name': 'cable'}, {'name': 'colour'}])

        assert 'colour' in blocker
        assert str(RELATION_ID) in blocker

    def test_a_repeated_name_is_refused(self) -> None:
        """Two values for one field: which one is shown would depend on the order"""
        blocker = object_relation_field_values_blocker(RELATION, [{'name': 'cable'}, {'name': 'cable'}])

        assert 'cable' in blocker

    def test_a_relation_without_fields_takes_no_values(self) -> None:
        """Older relations may carry no field list"""
        assert object_relation_field_values_blocker({RelationKey.PUBLIC_ID.value: RELATION_ID}, [{'name': 'cable'}])

    def test_the_guard_answers_400(self) -> None:
        """The route-facing form"""
        with pytest.raises(HTTPException) as caught:
            guard_object_relation_field_values(RELATION, [{'name': 'colour'}])

        assert caught.value.code == HTTPStatus.BAD_REQUEST



LINK_RELATION: dict[str, Any] = {**RELATION, RelationKey.FIELDS.value: [
    {'name': 'cable', 'type': 'text'}, {'name': 'docs', 'type': 'link'}, {'name': 'wiki', 'type': 'link'}]}


class TestLinkValues:
    """A link field's value is a safe web address within the link cap; every other kind is stored as sent"""

    @pytest.mark.parametrize('value', ['https://docs.test/cable', None, ''], ids=['address', 'none', 'empty'])
    def test_a_web_address_or_no_value_passes(self, value: Any) -> None:
        """Whether one is needed is not this rule's question"""
        assert object_relation_field_values_blocker(LINK_RELATION, [{'name': 'docs', 'value': value}]) is None

    def test_a_text_field_holding_a_url_is_free_text(self) -> None:
        """Only a link is held to the link shape"""
        assert object_relation_field_values_blocker(LINK_RELATION, [{'name': 'cable', 'value': 'javascript:x'}]) is None

    def test_every_refused_link_is_named(self) -> None:
        """Both fields, each with why"""
        blocker = object_relation_field_values_blocker(LINK_RELATION, [
            {'name': 'docs', 'value': 'javascript:alert(1)'}, {'name': 'wiki', 'value': 'wiki.test'}])

        assert blocker == RELATION_FIELD_VALUE_ERROR_SEPARATOR.join([
            FieldValueError.NOT_A_LINK.format(field='docs', problem=UrlProblem.SCHEME.value),
            FieldValueError.NOT_A_LINK.format(field='wiki', problem=UrlProblem.SCHEME.value)])

    def test_the_link_cap_holds(self) -> None:
        """One character over the cap"""
        value: str = 'https://docs.test/' + 'a' * LINK_VALUE_MAX_LENGTH

        assert object_relation_field_values_blocker(LINK_RELATION, [{'name': 'docs', 'value': value}]) == \
            FieldValueError.TOO_LONG.format(field='docs', length=len(value), max_length=LINK_VALUE_MAX_LENGTH)

    def test_the_guard_answers_400(self) -> None:
        """The route-facing form"""
        with pytest.raises(HTTPException) as caught:
            guard_object_relation_field_values(LINK_RELATION, [{'name': 'docs', 'value': 'data:text/html,x'}])

        assert caught.value.code == HTTPStatus.BAD_REQUEST



CODE_REGEX: str = r'[A-Z]{2}-\d+'
LENGTH_REGEX: str = r'\d+'
RULED_RELATION: dict[str, Any] = {**RELATION, RelationKey.FIELDS.value: [
    {'name': 'cable', 'type': 'text'}, {'name': 'code', 'type': 'text', 'regex': CODE_REGEX},
    {'name': 'note', 'type': 'textarea'}, {'name': 'length', 'type': 'number', 'regex': LENGTH_REGEX}]}
TOO_LONG_TEXT: str = 'x' * (TEXT_VALUE_MAX_LENGTH + 1)


class TestEveryFieldsValueRules:
    """Every declared field's value meets its rules - cap, pattern - as an object's does"""

    def test_valid_values_pass(self) -> None:
        """At the cap, matching the pattern, a number matching its pattern"""
        assert object_relation_field_values_blocker(RULED_RELATION, [
            {'name': 'cable', 'value': 'x' * TEXT_VALUE_MAX_LENGTH}, {'name': 'code', 'value': 'AB-1'},
            {'name': 'length', 'value': 12}]) is None

    def test_every_broken_rule_is_named(self) -> None:
        """The cap and the pattern, in the order of the values"""
        blocker = object_relation_field_values_blocker(RULED_RELATION, [
            {'name': 'cable', 'value': TOO_LONG_TEXT}, {'name': 'code', 'value': 'ab-1'},
            {'name': 'length', 'value': 'ten'}])

        assert blocker == RELATION_FIELD_VALUE_ERROR_SEPARATOR.join([
            FieldValueError.TOO_LONG.format(field='cable', length=len(TOO_LONG_TEXT),
                                            max_length=TEXT_VALUE_MAX_LENGTH),
            FieldValueError.PATTERN_MISMATCH.format(field='code', regex=CODE_REGEX),
            FieldValueError.PATTERN_MISMATCH.format(field='length', regex=LENGTH_REGEX)])

    @pytest.mark.parametrize('value', [None, ''], ids=['none', 'empty'])
    def test_no_value_is_not_judged(self, value: Any) -> None:
        """Whether one is needed is not this rule's question"""
        assert object_relation_field_values_blocker(RULED_RELATION, [{'name': 'code', 'value': value}]) is None

    def test_an_unchanged_stored_value_is_not_judged_again(self) -> None:
        """An instance stored before the rules stays editable; a changed value is judged"""
        stored: list[dict[str, Any]] = [{'name': 'cable', 'value': TOO_LONG_TEXT}, {'name': 'code', 'value': 'ab-1'}]

        assert object_relation_field_values_blocker(RULED_RELATION, [
            {'name': 'cable', 'value': TOO_LONG_TEXT}, {'name': 'code', 'value': 'ab-1'},
            {'name': 'note', 'value': 'new'}], stored) is None
        assert object_relation_field_values_blocker(RULED_RELATION, [
            {'name': 'cable', 'value': TOO_LONG_TEXT}, {'name': 'code', 'value': 'cd-2'}], stored) == \
            FieldValueError.PATTERN_MISMATCH.format(field='code', regex=CODE_REGEX)

    def test_a_stored_value_under_another_field_does_not_excuse_it(self) -> None:
        """Unchanged means the same field holds the same value"""
        stored: list[dict[str, Any]] = [{'name': 'cable', 'value': 'ab-1'}]

        assert object_relation_field_values_blocker(RULED_RELATION, [{'name': 'code', 'value': 'ab-1'}], stored) == \
            FieldValueError.PATTERN_MISMATCH.format(field='code', regex=CODE_REGEX)

    def test_a_relation_without_rules_judges_nothing(self) -> None:
        """No cap, no pattern: a number field"""
        relation: dict[str, Any] = {**RELATION, RelationKey.FIELDS.value: [{'name': 'cable', 'type': 'number'}]}

        assert object_relation_field_values_blocker(relation, [{'name': 'cable', 'value': 'anything'}]) is None

    def test_the_guard_hands_the_stored_values_on(self) -> None:
        """An update keeping a stored value passes the route-facing form"""
        stored: list[dict[str, Any]] = [{'name': 'cable', 'value': TOO_LONG_TEXT}]

        guard_object_relation_field_values(RULED_RELATION, stored, stored)

        with pytest.raises(HTTPException):
            guard_object_relation_field_values(RULED_RELATION, stored)


def test_the_route_stamps_the_real_types_over_the_body(monkeypatch: pytest.MonkeyPatch) -> None:
    """A forged type id in the body never reaches the document"""
    monkeypatch.setattr(object_relation_routes.ManagerProvider, 'get_manager',
                        lambda *_args: _objects({PARENT_ID: PARENT_TYPE, CHILD_ID: CHILD_TYPE}))
    data: dict[str, Any] = {
        'relation_parent_id': PARENT_ID, 'relation_parent_type_id': FORGED_TYPE,
        'relation_child_id': CHILD_ID, 'relation_child_type_id': FORGED_TYPE,
        'field_values': [{'name': 'cable', 'value': 'x'}],
    }

    stamp_object_relation_references(data, RELATION, REQUEST_USER, RelationReadScope([]))

    assert data['relation_parent_type_id'] == PARENT_TYPE
    assert data['relation_child_type_id'] == CHILD_TYPE
