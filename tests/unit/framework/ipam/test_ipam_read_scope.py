"""
Unit tests for the ACL scoping of the IPAM reads

An unscoped IPAM read is the trap: a group denied the SUBNET CmdbType through `/objects`
could still read a subnet's whole IP table - owner summaries and stored MACs included - through
`/ipam/subnet/overview/<id>`, and export the same data to CSV. An ACL lives on the CmdbType, so the
scoping is an exclusion of denied `type_id`s.

Three properties are pinned here, and the third is the one that is easy to get wrong:

* a **presentation** read is narrowed to the types the caller may see
* an **invariant** read is NOT - the validators check a candidate against every existing object,
  because an ACL-filtered check would report an overlapping CIDR as valid and the write would then
  accept it
* a row whose carrier is denied is **masked, not dropped** - dropping it would show the address as
  free, the user would try to assign it, and the unscoped write-time check would refuse an address
  they cannot see
"""
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from cmdb.framework.ipam.read_scope import UNSCOPED_READ, resolve_read_scope
from cmdb.framework.ipam.reference_disclosure import NO_HIDDEN_OBJECTS, hidden_types_from
from cmdb.models.access_model import ScopeOperation
from cmdb.framework.ipam.subnet_overview.assigned_rows import (
    AssignedField,
    load_assigned_rows_map,
)
from cmdb.models.object_model import CmdbObjectKey
# -------------------------------------------------------------------------------------------------------------------- #

SCOPE_PATH: str = 'cmdb.framework.ipam.read_scope'
# The object filter is the access engine's record read scope's
ENGINE_SCOPE_PATH: str = 'cmdb.framework.access_engine.record_read_scope'

ALLOWED_TYPE_ID: int = 11
DENIED_TYPE_ID: int = 22
# A reader's scope hiding the objects of DENIED_TYPE_ID - all the row mask asks of it
DENYING_SCOPE: Any = SimpleNamespace(hidden=hidden_types_from([DENIED_TYPE_ID]))


# -------------------------------------------------------------------------------------------------------------------- #
#                                                  resolve_read_scope                                                  #
# -------------------------------------------------------------------------------------------------------------------- #
class TestResolveReadScope:
    """Turning a request user into the read scope, once per request."""

    def test_no_user_is_an_unscoped_read(self) -> None:
        """What an invariant check passes, and what it must keep meaning."""
        assert resolve_read_scope(None) is UNSCOPED_READ
        assert UNSCOPED_READ.narrow({'a': 1}) == {'a': 1}
        assert UNSCOPED_READ.hidden is NO_HIDDEN_OBJECTS

    def test_a_user_narrows_through_the_engines_object_filter(self) -> None:
        """The scope is the engine's own answer for VIEW, not a second implementation of it."""
        user = MagicMock()

        with patch(f'{ENGINE_SCOPE_PATH}.scope_filter', return_value={'x': 1}) as scope:
            assert resolve_read_scope(user).narrow({'a': 1}) == {'$and': [{'a': 1}, {'x': 1}]}

        scope.assert_called_once_with(user, ScopeOperation.VIEW, None)

    def test_a_typed_read_asks_for_the_types_own_filter_once(self) -> None:
        """Narrowed to one Type, the filter may be that Type's; asked twice, worked out once"""
        read_scope = resolve_read_scope(MagicMock())

        with patch(f'{ENGINE_SCOPE_PATH}.scope_filter', return_value={'x': 1}) as scope:
            read_scope.narrow({'type_id': ALLOWED_TYPE_ID}, ALLOWED_TYPE_ID)
            read_scope.narrow({'type_id': ALLOWED_TYPE_ID}, ALLOWED_TYPE_ID)

        scope.assert_called_once()
        assert scope.call_args.args[2] == ALLOWED_TYPE_ID

    def test_nothing_denied_leaves_the_criteria_alone(self) -> None:
        """An empty filter adds nothing - the caller's own dict comes back"""
        criteria: dict[str, Any] = {CmdbObjectKey.TYPE_ID.value: ALLOWED_TYPE_ID}

        with patch(f'{ENGINE_SCOPE_PATH}.scope_filter', return_value={}):
            assert resolve_read_scope(MagicMock()).narrow(criteria) is criteria

    def test_the_hidden_objects_are_the_readers(self) -> None:
        """The mask and the person labels judge the reader's objects - through the scope itself, its reads shared"""
        read_scope = resolve_read_scope(MagicMock())

        with patch(f'{SCOPE_PATH}.HiddenObjects') as hidden:
            assert read_scope.hidden is hidden.return_value
            assert read_scope.hidden is hidden.return_value

        hidden.assert_called_once_with(scope=read_scope)


# -------------------------------------------------------------------------------------------------------------------- #
#                                        masking a denied carrier's assigned row                                       #
# -------------------------------------------------------------------------------------------------------------------- #
def _row(object_id: int, type_id: int, ip: str, mac: str) -> dict[str, Any]:
    """One aggregation row, shaped as the pipeline projects it."""
    return {
        AssignedField.OBJECT_ID: object_id,
        AssignedField.TYPE_ID: type_id,
        AssignedField.IP: ip,
        AssignedField.MAC: mac,
    }


@pytest.fixture(name='rows_manager')
def fixture_rows_manager() -> MagicMock:
    """An ObjectsManager whose aggregation yields one visible and one denied row."""
    manager = MagicMock()
    manager.aggregate_objects_within_time_limit.return_value = [
        _row(101, ALLOWED_TYPE_ID, '10.0.0.5', 'aa:bb:cc:dd:ee:01'),
        _row(202, DENIED_TYPE_ID, '10.0.0.6', 'aa:bb:cc:dd:ee:02'),
    ]

    return manager


def _network():
    """The /24 both rows sit inside."""
    from ipaddress import ip_network

    return ip_network('10.0.0.0/24')


class TestMaskingDeniedRows:
    """A row the caller may not read keeps its address and loses its identity."""

    def test_unscoped_reads_keep_every_identity(self, rows_manager: MagicMock) -> None:
        """The baseline - no user, nothing denied, nothing hidden."""
        assigned = load_assigned_rows_map(rows_manager, 1, _network())

        assert assigned['10.0.0.6'][AssignedField.OBJECT_ID] == 202
        assert assigned['10.0.0.6'][AssignedField.MAC] == 'aa:bb:cc:dd:ee:02'

    def test_the_denied_row_is_still_present(self, rows_manager: MagicMock) -> None:
        """
        Masked, NOT dropped - the whole point

        Dropping it would report 10.0.0.6 as free; the user would try to assign it and the write-time
        check, which is global and stays unscoped, would refuse an address they cannot see.
        """
        assigned = load_assigned_rows_map(rows_manager, 1, _network(), DENYING_SCOPE)

        assert '10.0.0.6' in assigned

    def test_the_denied_rows_identity_is_withheld(self, rows_manager: MagicMock) -> None:
        """Owner, its type and the MAC are what the caller may not have."""
        assigned = load_assigned_rows_map(rows_manager, 1, _network(), DENYING_SCOPE)
        denied = assigned['10.0.0.6']

        assert denied[AssignedField.OBJECT_ID] is None
        assert denied[AssignedField.TYPE_ID] is None
        assert denied[AssignedField.MAC] is None

    def test_the_allowed_row_is_untouched(self, rows_manager: MagicMock) -> None:
        """Scoping must narrow what is hidden, not what is shown."""
        assigned = load_assigned_rows_map(rows_manager, 1, _network(), DENYING_SCOPE)
        allowed = assigned['10.0.0.5']

        assert allowed[AssignedField.OBJECT_ID] == 101
        assert allowed[AssignedField.MAC] == 'aa:bb:cc:dd:ee:01'

    def test_the_masked_row_keeps_its_validity_flag(self, rows_manager: MagicMock) -> None:
        """The overview still counts it as occupied and in-range."""
        assigned = load_assigned_rows_map(rows_manager, 1, _network(), DENYING_SCOPE)

        assert assigned['10.0.0.6'][AssignedField.IS_VALID] is True


# -------------------------------------------------------------------------------------------------------------------- #
#                                        the invariant readers stay unscoped                                           #
# -------------------------------------------------------------------------------------------------------------------- #
class TestTheValidatorsStayUnscoped:
    """
    The rule that must survive every future "add the ACL here" change

    An overlap check evaluated over a per-user-visible subset would report an overlapping CIDR as
    valid, and the write - which runs the same validator - would accept it. The data would enter an
    invalid state through no fault of the user.
    """

    def test_the_subnet_validator_never_passes_a_user_to_the_manager(self) -> None:
        """Read off the source, so an added `user=` argument fails here."""
        from pathlib import Path

        source = Path('cmdb/framework/ipam/subnet_validator.py').read_text(encoding='utf-8')

        assert 'user=' not in source
        assert 'permission=' not in source

    def test_the_vlan_validator_never_passes_a_user_to_the_manager(self) -> None:
        """Same rule, same reason."""
        from pathlib import Path

        source = Path('cmdb/framework/ipam/vlan_validator.py').read_text(encoding='utf-8')

        assert 'user=' not in source
        assert 'permission=' not in source

    def test_enforcement_never_passes_a_user_to_the_manager(self) -> None:
        """The write-invariant dispatcher's IPAM half enforces the same global rule."""
        from pathlib import Path

        source = Path('cmdb/framework/ipam/enforcement.py').read_text(encoding='utf-8')

        assert 'permission=' not in source
