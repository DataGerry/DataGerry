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
Unit tests for cmdb.models.access_model.access_control_permission

The enum's values are the strings every other party uses - the routes' ``?acl=`` parameter, the frontend and the
frozen type ACL reading
"""
import pytest

from cmdb.models.access_model import AccessControlPermission
# -------------------------------------------------------------------------------------------------------------------- #


@pytest.mark.parametrize('permission, expected', [
    (AccessControlPermission.CREATE, 'CREATE'),
    (AccessControlPermission.READ, 'READ'),
    (AccessControlPermission.UPDATE, 'UPDATE'),
    (AccessControlPermission.DELETE, 'DELETE'),
])
def test_the_value_is_the_member_name(permission: AccessControlPermission, expected: str) -> None:
    """The frontend and the stored documents carry exactly these strings"""
    assert permission.value == expected
