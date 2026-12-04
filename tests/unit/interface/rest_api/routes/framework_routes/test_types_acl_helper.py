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
Unit tests for types_acl_helper.abort_if_acl_sent - a type write may carry no acl

Any value under the key is refused with the shared 400 - the old switched-off default, an activated block, null, an
empty document; a payload without the key passes untouched
"""
from typing import Any

import pytest
from werkzeug.exceptions import HTTPException

from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_acl_helper import abort_if_acl_sent
from cmdb.interface.rest_api.routes.framework_routes.cmdb_types.types_constants import (
    TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE,
)
# -------------------------------------------------------------------------------------------------------------------- #

NAME: str = 'server'
DEFAULT: dict[str, Any] = {'activated': False, 'groups': {'includes': {}}}
ACTIVATED: dict[str, Any] = {'activated': True, 'groups': {'includes': {'5': ['READ']}}}
SENT_VALUES: list[Any] = [DEFAULT, ACTIVATED, None, {}]
SENT_IDS: list[str] = ['the old default', 'activated', 'null', 'empty']


@pytest.mark.parametrize('acl', SENT_VALUES, ids=SENT_IDS)
def test_any_acl_is_refused(acl: Any) -> None:
    """The shared message - access is set under the access rules"""
    with pytest.raises(HTTPException) as caught:
        abort_if_acl_sent({'name': NAME, 'acl': acl})

    assert caught.value.code == 400
    assert caught.value.description == TYPE_ACL_MANAGED_ELSEWHERE_MESSAGE


def test_a_payload_without_acl_passes_untouched() -> None:
    """Nothing to judge"""
    payload: dict[str, Any] = {'name': NAME}

    assert abort_if_acl_sent(payload) is None
    assert payload == {'name': NAME}
