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
Unit tests for cmdb.framework.ci_explorer.access

Pure tests: no Mongo, no Flask. The module is the object-ACL filter the whole graph runs through,
so what is pinned here is exactly what may and may not reach the payload:

  - the decision is per object (the access engine's, answering here from in-memory access rules through
    ``decide_by_type_access``): the objects of a Type reached on no object are hidden, one batch for the graph
  - a hidden object is dropped, and nothing distinguishes it from an object that is not there
  - no user means no filtering, the convention every manager here follows for an internal caller
"""
from types import SimpleNamespace
from typing import Any

import pytest

from unittest.mock import MagicMock

from cmdb.framework import access_engine
from cmdb.framework.ci_explorer.access import (
    collect_hidden_object_ids,
    filter_accessible_objects,
    is_denied,
    load_unreachable_type_ids,
)
from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS, hidden_types_of
from cmdb.models.access_model import AccessControlPermission, ScopeOperation
from tests.utils.type_acl_engine_stub import decide_by_type_access
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 2
OTHER_GROUP_ID: int = 7

OPEN_TYPE_ID: int = 10
DENIED_TYPE_ID: int = 11
ORPHAN_TYPE_ID: int = 99


def _user(group_id: int = GROUP_ID) -> SimpleNamespace:
    """A CmdbUser stand-in carrying the two attributes the module reads."""
    return SimpleNamespace(group_ids=[group_id], public_id=1)


def _type_doc(public_id: int) -> dict[str, Any]:
    """A CmdbType document - its access is the stubbed rules'."""
    return {'public_id': public_id, 'name': f'type-{public_id}'}


def _object(public_id: int, type_id: int) -> dict[str, Any]:
    """A CmdbObject document reduced to what the filter reads."""
    return {'public_id': public_id, 'type_id': type_id}


def _decided(monkeypatch: pytest.MonkeyPatch, access: dict[int, dict[int, list[ScopeOperation]]]) -> None:
    """
    Lets the engine answer from the given access rules

    Args:
        monkeypatch (pytest.MonkeyPatch): The test's monkeypatch
        access (dict[int, dict[int, list[ScopeOperation]]]): Restricted Type id -> group id -> operations; a Type
            mapped to no group is locked, a Type not given unrestricted
    """
    decide_by_type_access(monkeypatch, access)


class TestCollectHiddenObjectIds:
    """The safety-net pass over the objects the graph loaded - one batch."""

    def test_the_objects_of_an_unreached_type_are_hidden(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The open object passes"""
        _decided(monkeypatch, {DENIED_TYPE_ID: {OTHER_GROUP_ID: [ScopeOperation.VIEW]}})
        documents = [_object(1, OPEN_TYPE_ID), _object(2, DENIED_TYPE_ID)]

        assert collect_hidden_object_ids(documents, hidden_types_of(_user())) == {2}

    def test_the_users_own_group_decides(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Granted to its group, nothing hidden"""
        _decided(monkeypatch, {DENIED_TYPE_ID: {GROUP_ID: [ScopeOperation.VIEW]}})

        assert collect_hidden_object_ids([_object(2, DENIED_TYPE_ID)], hidden_types_of(_user())) == frozenset()

    def test_nobody_hidden_from_hides_nothing(self) -> None:
        """No user - no reader - nothing to judge"""
        assert collect_hidden_object_ids([_object(2, DENIED_TYPE_ID)], NO_HIDDEN_OBJECTS) == frozenset()


class TestIsDenied:
    """Membership of the object in the hidden set."""

    @pytest.mark.parametrize('object_id, expected', [(2, True), (1, False)], ids=['hidden', 'shown'])
    def test_membership_decides(self, object_id: int, expected: bool) -> None:
        """By the object's id"""
        assert is_denied(_object(object_id, OPEN_TYPE_ID), {2}) is expected

    def test_an_object_without_an_id_passes(self) -> None:
        """Nothing to name it by"""
        assert is_denied({'type_id': DENIED_TYPE_ID}, {2}) is False


class TestFilterAccessibleObjects:
    """Drops the hidden objects, in order."""

    def test_hidden_objects_are_dropped_in_order(self) -> None:
        """The rest keep their order"""
        documents = [_object(3, OPEN_TYPE_ID), _object(2, DENIED_TYPE_ID), _object(1, OPEN_TYPE_ID)]

        assert [document['public_id'] for document in filter_accessible_objects(documents, {2})] == [3, 1]

    def test_nothing_hidden_returns_the_same_list(self) -> None:
        """No copy"""
        documents = [_object(1, OPEN_TYPE_ID)]

        assert filter_accessible_objects(documents, set()) is documents


class TestLoadUnreachableTypeIds:
    """The Types reached on no object, asked of the engine for VIEW."""

    def test_no_user_no_query(self) -> None:
        """An internal caller"""
        assert load_unreachable_type_ids(None) == frozenset()

    def test_the_engines_unreached_types(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Locked to another group"""
        _decided(monkeypatch, {DENIED_TYPE_ID: {OTHER_GROUP_ID: [ScopeOperation.VIEW]}})

        assert load_unreachable_type_ids(_user()) == {DENIED_TYPE_ID}
