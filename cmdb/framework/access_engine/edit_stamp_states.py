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
The edit stamp is the server's, not the editor's change: an edit's new state is judged with the stored last editor and
last edit time

Every edit writes the caller as the last editor and the moment as the last edit time. Judged on the new state, a scope
comparing them would decide by the stamp the edit is about to write - "last edited before a month ago" could never be
edited, "last editor is someone else" never by anyone. So the new state keeps the stored stamp; the callers differ in
whether they set it on the state they pass, the judgement does not
"""
from collections.abc import Mapping
from typing import Any

from cmdb.models.object_model.cmdb_object_key_enum import CmdbObjectKey
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'EDIT_STAMP_KEYS',
    'with_stored_edit_stamp',
]

# The keys every edit writes on its own
EDIT_STAMP_KEYS: tuple[str, ...] = (CmdbObjectKey.EDITOR_ID.value, CmdbObjectKey.LAST_EDIT_TIME.value)


def with_stored_edit_stamp(before: Mapping[str, Any] | None,
                           after: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """
    An edit's new state as it is judged: its edit stamp the stored one

    Args:
        before (Mapping[str, Any] | None): The stored object
        after (Mapping[str, Any] | None): The object as it would be stored

    Returns:
        Mapping[str, Any] | None: ``after`` itself when there is no stored object, it is the stored object (an edit
            judged as kept) or it carries the stored stamp already; else a copy carrying the stored stamp - a key the
            stored object lacks is left out
    """
    if before is None or after is None or after is before \
            or all(after.get(key) == before.get(key) for key in EDIT_STAMP_KEYS):
        return after

    judged: dict[str, Any] = {key: value for key, value in after.items() if key not in EDIT_STAMP_KEYS}
    judged.update({key: before[key] for key in EDIT_STAMP_KEYS if key in before})

    return judged
