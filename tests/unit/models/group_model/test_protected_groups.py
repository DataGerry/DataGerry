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
Unit tests for protected_group_ids: the administrator group everywhere, the default user group in the cloud too
"""
from cmdb.models.group_model import (
    ADMIN_GROUP_ID,
    USER_GROUP_ID,
    CLOUD_PROTECTED_GROUP_IDS,
    ON_PREMISE_PROTECTED_GROUP_IDS,
    protected_group_ids,
)
# -------------------------------------------------------------------------------------------------------------------- #


def test_on_premise_only_the_administrator_group_is_protected() -> None:
    """The user group is deletable"""
    assert protected_group_ids(False) == ON_PREMISE_PROTECTED_GROUP_IDS == (ADMIN_GROUP_ID,)


def test_in_the_cloud_both_bootstrap_groups_are_protected() -> None:
    """Hosted and local cloud builds alike"""
    assert protected_group_ids(True) == CLOUD_PROTECTED_GROUP_IDS == (ADMIN_GROUP_ID, USER_GROUP_ID)
