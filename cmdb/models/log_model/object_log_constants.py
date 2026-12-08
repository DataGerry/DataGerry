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
Entry keys of a CmdbObjectLog - one change-log entry of a CmdbObject

The keys the object write paths hand to ``LogsManager.insert_log`` for a CmdbObjectLog, named once:
the create / delete, edit, active-change and import writers all build the same entry.

``RENDER_STATE`` holds the object **as rendered** (a ``RenderResult``, JSON-encoded), whatever the
action - the log view draws it with the object renderer, so a raw stored document there renders empty.

Its person surfaces are stored RAW - selections as ids, person summary values unlabelled, reference lines and links
carrying their markers - and ``LogSnapshotKey.PERSONS_RAW`` says so: whoever reads the entry later gets the labels
they may see. A snapshot without the key was labelled when it was written.

``TYPE_ID`` is the CmdbType of the logged object at log time. It is what the log reads are judged by: the
access stage matches on it, which is the only way to judge a log whose object no longer exists.

Members are the raw MongoDB keys; use ``.value`` wherever a key is needed as a dict key
"""
from cmdb.utils import BaseStrEnum
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = [
    'OBJECT_LOG_LOST_MARKER',
    'OBJECT_LOG_TYPE',
    'LogSnapshotKey',
    'ObjectLogKey',
]

# The fixed text every lost change-log entry is logged under. A log entry is best-effort - the object
# write never waits for it - so this marker is how an operator finds out that one went missing: alert on
# it, and the line carries the action, the object id and the traceback
OBJECT_LOG_LOST_MARKER: str = 'OBJECT_LOG_LOST'

# The `log_type` every CmdbObjectLog entry is stored with: the model's class name, which the write paths pass
# as `CmdbObjectLog.__name__`. Named here so the schema can declare it without importing the model
OBJECT_LOG_TYPE: str = 'CmdbObjectLog'


class ObjectLogKey(BaseStrEnum):
    """
    Keys of a CmdbObjectLog entry, as the object write paths build it and ``CmdbObjectLog.from_data`` / ``to_json``
    read and write it. PUBLIC_ID, LOG_TIME and LOG_TYPE are stamped by the log write; ACTION / ACTION_NAME are the
    LogAction's value and name
    """
    PUBLIC_ID = 'public_id'
    LOG_TIME = 'log_time'
    LOG_TYPE = 'log_type'
    ACTION = 'action'
    ACTION_NAME = 'action_name'
    OBJECT_ID = 'object_id'
    VERSION = 'version'
    USER_ID = 'user_id'
    USER_NAME = 'user_name'
    COMMENT = 'comment'
    CHANGES = 'changes'
    RULE_CHANGES = 'rule_changes'
    RENDER_STATE = 'render_state'
    TYPE_ID = 'type_id'


class LogSnapshotKey(BaseStrEnum):
    """
    Keys the stored snapshot (``ObjectLogKey.RENDER_STATE``) carries beside the RenderResult's own; removed on read

    PERSONS_RAW: True when the person surfaces were stored raw, for the reader's person pass
    """
    PERSONS_RAW = 'persons_raw'
