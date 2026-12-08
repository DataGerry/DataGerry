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
Which bootstrap groups may not be deleted: the administrator group everywhere, the default user group in every cloud
build too - on premise it is an ordinary group once installed
"""
from cmdb.models.group_model.group_constants import CLOUD_PROTECTED_GROUP_IDS, ON_PREMISE_PROTECTED_GROUP_IDS
# -------------------------------------------------------------------------------------------------------------------- #


def protected_group_ids(cloud_mode: bool) -> tuple[int, ...]:
    """
    The public_ids of the groups a delete refuses

    Args:
        cloud_mode (bool): Whether the application runs as a cloud build (hosted or local)

    Returns:
        tuple[int, ...]: The protected ids
    """
    return CLOUD_PROTECTED_GROUP_IDS if cloud_mode else ON_PREMISE_PROTECTED_GROUP_IDS
