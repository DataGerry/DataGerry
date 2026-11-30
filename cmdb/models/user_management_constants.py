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
Basic user functions such as create, change and delete are implemented here.
In addition, the rights management, group administration and access rights are defined here.
"""
from typing import Any
from cmdb.manager import RightsManager

from cmdb.models.user_model import CmdbUser
from cmdb.models.group_model import CmdbUserGroup, ADMIN_GROUP_ID, USER_GROUP_ID, MASTER_RIGHT_NAME
from cmdb.models.settings_model import CmdbUserSetting
from cmdb.models.access_model import (
    CmdbAccessAssignment,
    CmdbAccessHistory,
    CmdbFieldClass,
    CmdbFieldRule,
    CmdbScopeFilter,
    CmdbScopeRole,
)
from cmdb.models.right_model.base_right import BaseRight
from cmdb.models.right_model.right_constants import ObjectRightName
# -------------------------------------------------------------------------------------------------------------------- #

rights_manager = RightsManager()

__COLLECTIONS__: list[Any] = [
    CmdbUser,
    CmdbUserSetting,
    CmdbUserGroup,
    CmdbFieldClass,
    CmdbScopeRole,
    CmdbScopeFilter,
    CmdbAccessAssignment,
    CmdbFieldRule,
    CmdbAccessHistory,
]

__ADMIN_GROUP_RIGHTS__: list[BaseRight] = [
    rights_manager.get_right(MASTER_RIGHT_NAME)
]

__USER_GROUP_RIGHTS__: list[BaseRight] = [
    rights_manager.get_right(ObjectRightName.ALL.value),
    rights_manager.get_right('base.framework.type.view'),
    rights_manager.get_right('base.framework.category.view'),
    rights_manager.get_right('base.framework.log.view'),
    rights_manager.get_right('base.framework.rack.view'),
    rights_manager.get_right('base.framework.relation.view'),
    rights_manager.get_right('base.framework.objectRelation.view'),
    rights_manager.get_right('base.user-management.user.view'),
    rights_manager.get_right('base.user-management.group.view'),
    rights_manager.get_right('base.docapi.template.view')
]

__FIXED_GROUPS__: list[CmdbUserGroup] = [
    CmdbUserGroup(public_id=ADMIN_GROUP_ID, name='admin', label='Administrator', rights=__ADMIN_GROUP_RIGHTS__),
    CmdbUserGroup(public_id=USER_GROUP_ID, name='user', label='User', rights=__USER_GROUP_RIGHTS__)
]
