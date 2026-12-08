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
Unit tests for field_protection_helper.abort_unless_field_change_within_reach

The caller's grants are built from stored-shaped documents; only their read is patched. Pinned: an administrator reads
nothing; an unchanged class is allowed only when the caller edits the field under it on every reached Type; a class
change only when the caller edits it under both classes; a refusal names the field, the classes when they change and
exactly the Types beyond; ``system`` is beyond everyone but an administrator, refused with its own reason
"""
from http import HTTPStatus
from typing import Any
from unittest.mock import MagicMock

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.framework.access_engine import AccessGrants, build_grants
from cmdb.models.user_model import CmdbUser
from cmdb.interface.rest_api.routes.access_routes import field_protection_helper
from cmdb.interface.rest_api.routes.access_routes.field_protection_helper import (
    CLASS_BEYOND_REACH_MESSAGE,
    FIELD_BEYOND_REACH_MESSAGE,
    REGULAR_FIELD_LABEL,
    SYSTEM_FIELD_ADMIN_ONLY_MESSAGE,
    abort_unless_field_change_within_reach,
    field_change_beyond_reach,
)
# -------------------------------------------------------------------------------------------------------------------- #

GROUP_ID: int = 21
ADMIN_GROUP_ID: int = 1
HELD_TYPE: int = 5
OTHER_TYPE: int = 6
FIELD: str = 'budget'
FINANCE: str = 'finance'
AUDIT: str = 'audit'
SYSTEM: str = 'system'


def _user(group_id: int = GROUP_ID) -> CmdbUser:
    """A caller of one group"""
    return CmdbUser(public_id=41, user_name='protector', active=True, group_ids=[group_id])


def _grants(classes: list[str], regular: bool = True, types: list[int] | None = None) -> AccessGrants:
    """Edit on the Types, writing the regular fields or not, and the classes; the other Type restricted to nobody"""
    roles: list[dict[str, Any]] = [
        {'public_id': 31, 'types': types or [HELD_TYPE], 'operations': ['view', 'edit'],
         'write_regular_fields': regular, 'field_classes': classes},
        {'public_id': 32, 'types': [OTHER_TYPE], 'operations': ['view'], 'write_regular_fields': False,
         'field_classes': []},
    ]
    assignments: list[dict[str, Any]] = [{'public_id': 41, 'group_id': GROUP_ID, 'role_id': 31, 'scope': '*'},
                                         {'public_id': 42, 'group_id': 99, 'role_id': 32, 'scope': '*'}]

    return build_grants(assignments, roles, [GROUP_ID])


@pytest.fixture(name='load')
def fixture_load(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """The caller's grants read - answering a caller who edits regular fields and the finance class"""
    load = MagicMock(return_value=_grants([FINANCE]))
    monkeypatch.setattr(field_protection_helper, 'load_grants', load)

    return load


def _refused(type_ids: list[int], old: str | None, new: str | None, user: CmdbUser | None = None) -> HTTPException:
    """The 403 the change raises"""
    with pytest.raises(HTTPException) as raised:
        abort_unless_field_change_within_reach(user or _user(), type_ids, FIELD, old, new)

    assert raised.value.code == HTTPStatus.FORBIDDEN

    return raised.value


@pytest.mark.parametrize('field_class', [None, FINANCE], ids=['regular', 'class-held'])
def test_an_unchanged_field_the_caller_writes_passes(load: MagicMock, field_class: str | None) -> None:
    """The audit flag, required or the pattern changed on a field the caller writes on every reached Type"""
    abort_unless_field_change_within_reach(_user(), [HELD_TYPE], FIELD, field_class, field_class)

    load.assert_called_once()


@pytest.mark.parametrize('field_class', [None, AUDIT], ids=['regular', 'class-not-held'])
def test_an_unchanged_field_beyond_the_caller_is_a_403(load: MagicMock, field_class: str | None) -> None:
    """Its validation binds every writer - only those who write it may change it; named with exactly the Types beyond"""
    refusal = _refused([HELD_TYPE, OTHER_TYPE] if field_class is None else [HELD_TYPE], field_class, field_class)

    assert refusal.description == FIELD_BEYOND_REACH_MESSAGE.format(
        field=FIELD, type_ids=[OTHER_TYPE] if field_class is None else [HELD_TYPE])


def test_an_administrator_is_exempt_and_reads_nothing(load: MagicMock) -> None:
    """As everywhere the own reach is judged"""
    abort_unless_field_change_within_reach(_user(ADMIN_GROUP_ID), [OTHER_TYPE], FIELD, SYSTEM, None)

    load.assert_not_called()


@pytest.mark.parametrize('old, new', [(FINANCE, None), (None, FINANCE)], ids=['free-a-class', 'protect-a-field'])
def test_a_caller_writing_both_classes_changes_it(load: MagicMock, old: str | None, new: str | None) -> None:
    """Regular and finance written on the Type - either way round"""
    abort_unless_field_change_within_reach(_user(), [HELD_TYPE], FIELD, old, new)

    load.assert_called_once()


@pytest.mark.parametrize('old, new', [(AUDIT, None), (None, AUDIT), (AUDIT, FINANCE)],
                         ids=['free-a-class-not-held', 'protect-into-a-class-not-held', 'between-classes'])
def test_a_class_the_caller_does_not_write_is_a_403(load: MagicMock, old: str | None, new: str | None) -> None:
    """Freeing it would let the caller write it; protecting into it hands the field to that class's holders"""
    refusal = _refused([HELD_TYPE], old, new)

    assert refusal.description == CLASS_BEYOND_REACH_MESSAGE.format(
        field=FIELD, old=old or REGULAR_FIELD_LABEL, new=new or REGULAR_FIELD_LABEL, type_ids=[HELD_TYPE])


def test_a_caller_writing_no_regular_field_may_not_free_a_class(load: MagicMock) -> None:
    """finance written, regular fields not - finance to regular would grant the caller nothing it holds"""
    load.return_value = _grants([FINANCE], regular=False)

    _refused([HELD_TYPE], FINANCE, None)


@pytest.mark.parametrize('old, new', [(SYSTEM, None), (None, SYSTEM), (SYSTEM, SYSTEM), (SYSTEM, FINANCE)],
                         ids=['out-of-system', 'into-system', 'system-unchanged', 'system-to-class'])
def test_system_is_beyond_everyone_but_an_administrator(load: MagicMock, old: str | None, new: str | None) -> None:
    """Nobody writes a system field - refused with its own reason, before the caller's grants are read"""
    refusal = _refused([HELD_TYPE], old, new)

    assert refusal.description == SYSTEM_FIELD_ADMIN_ONLY_MESSAGE.format(field=FIELD)
    load.assert_not_called()


def test_only_the_types_beyond_are_named(load: MagicMock) -> None:
    """A template field reaching a held and a not-held Type"""
    refusal = _refused([OTHER_TYPE, HELD_TYPE], FINANCE, None)

    assert f'[{OTHER_TYPE}]' in refusal.description


class TestTheRefusalAsText:
    """field_change_beyond_reach - the same judgement, answered as text so several fields share one 403"""

    def test_a_field_within_reach_is_none(self, load: MagicMock) -> None:
        """Nothing to refuse"""
        assert field_change_beyond_reach(_user(), [HELD_TYPE], FIELD, None, None) is None
        load.assert_called_once()

    def test_a_field_beyond_reach_is_the_403_s_text(self, load: MagicMock) -> None:
        """Word for word what the abort says"""
        text = field_change_beyond_reach(_user(), [HELD_TYPE, OTHER_TYPE], FIELD, None, None)

        assert text == _refused([HELD_TYPE, OTHER_TYPE], None, None).description
        assert text == FIELD_BEYOND_REACH_MESSAGE.format(field=FIELD, type_ids=[OTHER_TYPE])

    def test_an_administrator_is_none_and_reads_nothing(self, load: MagicMock) -> None:
        """Exempt"""
        assert field_change_beyond_reach(_user(ADMIN_GROUP_ID), [OTHER_TYPE], FIELD, None, None) is None
        load.assert_not_called()
