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
Unit tests for cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper

Pure tests, no Mongo: every collaborator is a MagicMock resolved through a patched ManagerProvider.

The property these tests exist for is that **each side effect is best-effort**: a webhook that cannot
be sent, a log that cannot be written or a config-item sync that fails must never propagate, because
the object they describe has already been stored. Most tests here therefore assert that something does
NOT raise, and that the next side effect still ran.
"""
from datetime import datetime, timezone
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from werkzeug.exceptions import BadRequest, HTTPException

from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_constants import (
    OBJECT_LOG_LOST_MARKER,
    RELATION_CASCADE_MAX_ROUNDS,
)
from cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper import (
    handle_delete_object_attachments,
    build_object_log_data,
    build_object_write_emitter,
    log_object_change,
    report_lost_object_log,
    write_object_log,
    write_object_logs,
    RELATION_DELETE_LOG_PROJECTION,
    emit_object_state_change_events,
    emit_object_update_events,
    handle_create_object_log,
    handle_delete_invalid_object_relations,
    handle_delete_object_location,
    handle_notify_webhooks,
    render_single_object,
)
from cmdb.models.object_model import CmdbObject
from cmdb.framework.rendering.render_lookups import RenderLookups
from cmdb.models.webhook_model.webhook_event_type_enum import WebhookEventType
from cmdb.models.log_model.log_action_enum import LogAction
from cmdb.framework.rendering.render_result import RenderResult
from cmdb.framework.object_edit import ObjectWrite
from cmdb.manager.manager_provider_model import ManagerType
from cmdb.errors.manager.media_files_manager import MediaFileManagerUpdateError
from cmdb.errors.models.cmdb_object import CmdbObjectToJsonError
# -------------------------------------------------------------------------------------------------------------------- #

HELPER_PATH: str = 'cmdb.interface.rest_api.routes.framework_routes.cmdb_objects.objects_side_effects_helper'


def _make_object(fields: list[dict[str, Any]], special_type: Any = None, public_id: int = 1) -> CmdbObject:
    """Builds a minimal valid CmdbObject for the helper unit tests."""
    return CmdbObject(
        public_id=public_id,
        type_id=1,
        version='1.0.0',
        creation_time=datetime.now(timezone.utc),
        author_id=1,
        active=True,
        fields=fields,
        special_type=special_type,
    )


# The type the stand-in render result names - what a log entry built from it is stamped with
RENDERED_TYPE_ID: int = 31


def _rendered(object_id: int = 5, version: str = '1.0.1') -> RenderResult:
    """A RenderResult carrying the object_information a log entry reads."""
    rendered = RenderResult()
    rendered.object_information = {'object_id': object_id, 'version': version}
    rendered.type_information = {'type_id': RENDERED_TYPE_ID}

    return rendered


class TestEmitObjectUpdateEvents:
    """emit_object_update_events fires the webhook and writes the edit log, each best-effort."""

    @pytest.fixture(autouse=True)
    def _encodable_render(self):
        """The render stand-in is a mock; its JSON encoding is not what these tests are about."""
        with patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            yield

    def test_emits_webhook_and_log(self) -> None:
        """Both the update webhook and the edit log are produced on the happy path."""
        logs_manager = MagicMock()
        before = _make_object([{'name': 'a', 'value': 1}])
        after = _make_object([{'name': 'a', 'value': 2}])
        updated = _make_object([{'name': 'a', 'value': 2}])

        with patch(f'{HELPER_PATH}.send_webhook_event') as webhook, \
             patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered()):
            emit_object_update_events(MagicMock(), logs_manager, before, after, updated, {'new': []}, "note")

        webhook.assert_called_once()
        logs_manager.insert_log.assert_called_once()

    def test_the_edit_log_stores_the_rendered_object(self) -> None:
        """
        render_state is the RENDERED updated object, like every other log action

        The log view draws render_state with the object renderer; the stored document carries no type,
        section or summary information, so an edit entry built from it rendered empty.
        """
        logs_manager = MagicMock()
        after = _make_object([{'name': 'a', 'value': 2}])
        rendered = _rendered()

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.render_single_object', return_value=rendered) as render, \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{"rendered": true}') as dumps:
            emit_object_update_events(MagicMock(), logs_manager, after, after, after, {'new': []}, 'note')

        assert render.call_args.args[0] is after
        # A copy of the render, its writer's operations left out (none here)
        assert dumps.call_args.args[0]['object_information'] == rendered.object_information
        assert dumps.call_args.args[0]['type_information'] == rendered.type_information
        # Its person surfaces raw, for the reader's person pass
        assert dumps.call_args.args[0]['persons_raw'] is True
        kwargs = logs_manager.insert_log.call_args.kwargs
        assert kwargs['render_state'] == b'{"rendered": true}'
        assert kwargs['changes'] == {'new': []}
        assert kwargs['comment'] == 'note'
        assert kwargs['action'] == LogAction.EDIT

    def test_the_bumped_version_is_recorded(self) -> None:
        """The candidate's version, not whatever the render shows"""
        logs_manager = MagicMock()
        obj = _make_object([{'name': 'a', 'value': 1}])
        updated = MagicMock()
        updated.get_version.return_value = '2.0.0'

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered(version='1.0.0')):
            emit_object_update_events(MagicMock(), logs_manager, obj, obj, updated, {}, '')

        assert logs_manager.insert_log.call_args.kwargs['version'] == '2.0.0'

    def test_webhook_failure_does_not_block_log(self) -> None:
        """A payload that cannot be serialised skips the webhook, and the edit log is still written."""
        logs_manager = MagicMock()
        obj = _make_object([{'name': 'a', 'value': 1}])

        with patch(f'{HELPER_PATH}.send_webhook_event') as send, \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', side_effect=CmdbObjectToJsonError('boom')), \
             patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered()):
            emit_object_update_events(MagicMock(), logs_manager, obj, obj, obj, {'new': []}, "")

        send.assert_not_called()
        logs_manager.insert_log.assert_called_once()

    def test_log_failure_is_swallowed(self) -> None:
        """A logging error never propagates out of the helper."""
        logs_manager = MagicMock()
        logs_manager.insert_log.side_effect = RuntimeError("boom")
        obj = _make_object([{'name': 'a', 'value': 1}])

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered()):
            emit_object_update_events(MagicMock(), logs_manager, obj, obj, obj, {'new': []}, "")  # must not raise

    def test_an_unrenderable_object_is_reported_and_writes_no_log(self, caplog: pytest.LogCaptureFixture) -> None:
        """No entry with a raw document is written in its place - the loss is reported instead"""
        logs_manager = MagicMock()
        obj = _make_object([{'name': 'a', 'value': 1}])

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.render_single_object', return_value=None):
            emit_object_update_events(MagicMock(), logs_manager, obj, obj, obj, {}, '')

        logs_manager.insert_log.assert_not_called()
        assert OBJECT_LOG_LOST_MARKER in caplog.text


class TestLostLogsAreObservable:
    """Every lost entry is logged under one marker, with what was lost and why."""

    def test_the_report_carries_the_marker_action_and_object(self, caplog: pytest.LogCaptureFixture) -> None:
        """One search for the marker finds every lost entry"""
        report_lost_object_log(LogAction.EDIT, 42, 'because')

        assert f'{OBJECT_LOG_LOST_MARKER} action=EDIT object_id=42: because' in caplog.text

    def test_the_report_attaches_the_traceback_when_asked(self, caplog: pytest.LogCaptureFixture) -> None:
        """The exception being handled is not reduced to its message"""
        try:
            raise RuntimeError('disk full')
        except RuntimeError:
            report_lost_object_log(LogAction.CREATE, 1, 'the log entry could not be written', with_traceback=True)

        assert caplog.records[-1].exc_info is not None
        assert 'disk full' in caplog.text

    def test_the_marker_is_a_fixed_text(self) -> None:
        """Operators alert on it, so it may not drift"""
        assert OBJECT_LOG_LOST_MARKER == 'OBJECT_LOG_LOST'


class TestWriteObjectLog:
    """write_object_log - the one place an entry is inserted."""

    def test_a_written_entry_answers_true(self) -> None:
        """The entry goes to insert_log as a CmdbObjectLog"""
        logs_manager = MagicMock()

        assert write_object_log(logs_manager, LogAction.EDIT, {'object_id': 3}) is True
        logs_manager.insert_log.assert_called_once_with(action=LogAction.EDIT, log_type='CmdbObjectLog', object_id=3)

    def test_a_failing_insert_answers_false_and_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        """Never raised - the object write it follows is already done"""
        logs_manager = MagicMock()
        logs_manager.insert_log.side_effect = RuntimeError('logs collection down')

        assert write_object_log(logs_manager, LogAction.DELETE, {'object_id': 3}) is False
        assert f'{OBJECT_LOG_LOST_MARKER} action=DELETE object_id=3' in caplog.text
        assert caplog.records[-1].exc_info is not None


class TestWriteObjectLogs:
    """write_object_logs - several entries of one action, written or lost together."""

    def test_the_entries_go_to_one_insert(self) -> None:
        """One insert_logs call carries every entry as a CmdbObjectLog"""
        logs_manager = MagicMock()
        entries = [{'object_id': 3}, {'object_id': 4}]

        assert write_object_logs(logs_manager, LogAction.CREATE, entries) is True
        logs_manager.insert_logs.assert_called_once_with(LogAction.CREATE, 'CmdbObjectLog', entries)

    def test_a_failing_insert_reports_every_entry_lost(self, caplog: pytest.LogCaptureFixture) -> None:
        """Never raised; one marker line per entry, so the lost entries can be counted"""
        logs_manager = MagicMock()
        logs_manager.insert_logs.side_effect = RuntimeError('logs collection down')

        assert write_object_logs(logs_manager, LogAction.CREATE, [{'object_id': 3}, {'object_id': 4}]) is False
        assert f'{OBJECT_LOG_LOST_MARKER} action=CREATE object_id=3' in caplog.text
        assert f'{OBJECT_LOG_LOST_MARKER} action=CREATE object_id=4' in caplog.text


class TestBuildObjectLogData:
    """The entry every object write path stores."""

    def test_builds_the_entry_from_the_render(self) -> None:
        """The user, the comment, the version, the JSON-encoded render and the type the render names"""
        user = MagicMock()
        user.get_public_id.return_value = 1
        user.get_display_name.return_value = 'admin'

        with patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            entry = build_object_log_data(user, 5, '1.0.1', 'note', _rendered(), {'old': 1, 'new': 2})

        assert entry == {
            'object_id': 5, 'version': '1.0.1', 'user_id': 1, 'user_name': 'admin', 'comment': 'note',
            'render_state': b'{}', 'type_id': RENDERED_TYPE_ID, 'changes': {'old': 1, 'new': 2},
        }

    def test_the_writers_allowed_operations_stay_out_of_the_snapshot(self) -> None:
        """The stored render is the object - the writer's operations are not; the caller's render is left as it is"""
        rendered = _rendered()
        rendered.type_information = {'type_id': RENDERED_TYPE_ID, 'allowed_operations': ['view', 'edit']}
        dumped: list = []

        with patch(f'{HELPER_PATH}.json.dumps', side_effect=lambda value, **_kwargs: dumped.append(value) or '{}'):
            build_object_log_data(MagicMock(), 5, '1.0.1', 'note', rendered)

        assert dumped[0]['type_information'] == {'type_id': RENDERED_TYPE_ID}
        assert rendered.type_information == {'type_id': RENDERED_TYPE_ID, 'allowed_operations': ['view', 'edit']}

    def test_an_action_without_changes_stores_no_changes_key(self) -> None:
        """Create, delete and import record no diff"""
        with patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            entry = build_object_log_data(MagicMock(), 5, '1.0.1', 'note', _rendered())

        assert 'changes' not in entry


class TestLogObjectChange:
    """log_object_change - render, build, write, and never raise."""

    def test_the_version_defaults_to_the_rendered_one(self) -> None:
        """Create and delete record the version the render shows"""
        logs_manager = MagicMock()
        target = MagicMock()
        target.get_public_id.return_value = 5

        with patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered(version='3.1.0')), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            assert log_object_change(MagicMock(), logs_manager, LogAction.CREATE, target, 'c') is True

        assert logs_manager.insert_log.call_args.kwargs['version'] == '3.1.0'

    def test_the_render_is_internal_and_the_actor_credited(self) -> None:
        """The actor may not view the object (a person sync, a create-only role): the entry is written all the same"""
        logs_manager = MagicMock()
        actor = MagicMock()
        actor.get_public_id.return_value = 42
        target = MagicMock()
        target.get_public_id.return_value = 5
        lookups = MagicMock()

        with patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered()) as render, \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            assert log_object_change(actor, logs_manager, LogAction.CREATE, target, 'c', shared_lookups=lookups)

        render.assert_called_once_with(target, actor, lookups, internal=True)
        assert logs_manager.insert_log.call_args.kwargs['user_id'] == 42

    def test_a_failing_render_is_reported_not_raised(self, caplog: pytest.LogCaptureFixture) -> None:
        """An exception while rendering costs the entry, never the write"""
        target = MagicMock()
        target.get_public_id.return_value = 5

        with patch(f'{HELPER_PATH}.render_single_object', side_effect=RuntimeError('render broke')):
            assert log_object_change(MagicMock(), MagicMock(), LogAction.EDIT, target, 'c') is False

        assert f'{OBJECT_LOG_LOST_MARKER} action=EDIT object_id=5: the log entry could not be built' in caplog.text


# -------------------------------------------------------------------------------------------------------------------- #
#                                              sync_select_field_options                                               #
# -------------------------------------------------------------------------------------------------------------------- #


class TestHandleDeleteObjectLocation:
    """handle_delete_object_location deletes the object's location, promoting its direct children."""

    def test_deletes_location_via_reparenting_helper(self) -> None:
        """The object's location is handed to the re-parenting delete helper."""
        location = {'public_id': 50, 'parent': 1}
        locations_manager = MagicMock()
        locations_manager.get_location_for_object.return_value = location

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=locations_manager), \
             patch(f'{HELPER_PATH}.delete_location_with_reparenting') as reparent:
            handle_delete_object_location(MagicMock(), 5)

        reparent.assert_called_once()
        assert reparent.call_args.args[0] == location

    def test_no_location_is_noop(self) -> None:
        """When the object has no location nothing is deleted."""
        locations_manager = MagicMock()
        locations_manager.get_location_for_object.return_value = None

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=locations_manager), \
             patch(f'{HELPER_PATH}.delete_location_with_reparenting') as reparent:
            handle_delete_object_location(MagicMock(), 5)

        reparent.assert_not_called()

    def test_passed_in_managers_skip_the_provider_lookup(self) -> None:
        """When both managers are supplied (e.g. a bulk loop) no ManagerProvider lookup happens."""
        location = {'public_id': 50, 'parent': 1}
        locations_manager = MagicMock()
        locations_manager.get_location_for_object.return_value = location
        objects_manager = MagicMock()

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager') as get_manager, \
             patch(f'{HELPER_PATH}.delete_location_with_reparenting') as reparent:
            handle_delete_object_location(MagicMock(), 5, locations_manager, objects_manager)

        get_manager.assert_not_called()
        reparent.assert_called_once_with(location, locations_manager, objects_manager)


# -------------------------------------------------------------------------------------------------------------------- #
#                                          validate_object_patch_payload                                              #
# -------------------------------------------------------------------------------------------------------------------- #


class TestEmitObjectStateChangeEvents:
    """emit_object_state_change_events emits the UPDATE webhook and writes the ACTIVE_CHANGE log."""

    def _objects(self) -> tuple[CmdbObject, CmdbObject]:
        """Builds a before/after CmdbObject pair for the state-change events."""
        before = _make_object([{'name': 'a', 'value': 1, 'type': 'text'}], public_id=5)
        after = _make_object([{'name': 'a', 'value': 1, 'type': 'text'}], public_id=5)
        return before, after

    def test_emits_webhook_and_writes_log(self) -> None:
        """The webhook fires and an ACTIVE_CHANGE log is inserted with the old/new change dict."""
        before, after = self._objects()
        logs_manager = MagicMock()

        with patch(f'{HELPER_PATH}.send_webhook_event') as webhook, \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            emit_object_state_change_events(MagicMock(), logs_manager, before, after, _rendered(), True)

        webhook.assert_called_once()
        logs_manager.insert_log.assert_called_once()
        assert logs_manager.insert_log.call_args.kwargs['changes'] == {'old': False, 'new': True}

    def test_webhook_failure_does_not_block_log(self) -> None:
        """A payload that cannot be serialised skips the webhook; the log is still written."""
        before, after = self._objects()
        logs_manager = MagicMock()
        to_json = CmdbObject.to_json

        def _failing_first(instance: Any) -> dict[str, Any]:
            if _failing_first.calls == 0:
                _failing_first.calls += 1
                raise CmdbObjectToJsonError('boom')
            return to_json(instance)
        _failing_first.calls = 0

        with patch(f'{HELPER_PATH}.send_webhook_event') as send, \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', side_effect=_failing_first), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            emit_object_state_change_events(MagicMock(), logs_manager, before, after, _rendered(), False)

        send.assert_not_called()
        logs_manager.insert_log.assert_called_once()


# -------------------------------------------------------------------------------------------------------------------- #
#                                            realign_objects_to_type                                                  #
# -------------------------------------------------------------------------------------------------------------------- #


class TestRenderSingleObject:
    """render_single_object collapses CmdbMultiRender's union down to RenderResult | None."""

    def test_returns_the_rendered_result(self) -> None:
        """A real RenderResult is handed straight back."""
        rendered = MagicMock(spec=RenderResult)

        with patch(f'{HELPER_PATH}.CmdbMultiRender') as multi_render:
            multi_render.return_value.result.return_value = rendered

            assert render_single_object(MagicMock(), MagicMock()) is rendered

    @pytest.mark.parametrize('produced', [None, [], ['not-a-render-result']])
    def test_anything_that_is_not_a_render_result_becomes_none(self, produced: Any) -> None:
        """None (type gone) and the list shape both collapse to None instead of leaking out."""
        with patch(f'{HELPER_PATH}.CmdbMultiRender') as multi_render:
            multi_render.return_value.result.return_value = produced

            assert render_single_object(MagicMock(), MagicMock()) is None


# -------------------------------------------------------------------------------------------------------------------- #
#                                              handle_notify_webhooks                                                  #
# -------------------------------------------------------------------------------------------------------------------- #


class TestHandleNotifyWebhooks:
    """handle_notify_webhooks emits the event and never lets a webhook failure escape."""

    @pytest.mark.parametrize('event_type, expected_kwarg', [
        (WebhookEventType.CREATE, 'object_after'),
        (WebhookEventType.DELETE, 'object_before'),
    ])
    def test_sends_the_event_under_the_right_keyword(self, event_type: Any, expected_kwarg: str) -> None:
        """A create reports the object as 'after', a delete as 'before'."""
        target = MagicMock()

        with patch(f'{HELPER_PATH}.send_webhook_event') as send, \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', return_value={'public_id': 5}):
            handle_notify_webhooks(MagicMock(), target, event_type)

        assert expected_kwarg in send.call_args.kwargs

    def test_a_payload_that_cannot_be_serialised_is_swallowed(self) -> None:
        """A webhook problem must never roll back or fail the surrounding object operation."""
        with patch(f'{HELPER_PATH}.send_webhook_event') as send, \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', side_effect=CmdbObjectToJsonError('bad document')):
            handle_notify_webhooks(MagicMock(), MagicMock(), WebhookEventType.CREATE)

        send.assert_not_called()

    def test_only_the_serialisation_error_is_caught_here(self) -> None:
        """send_webhook_event swallows its own failures - anything else reaching this layer is a bug and surfaces"""
        with patch(f'{HELPER_PATH}.send_webhook_event', side_effect=RuntimeError('a bug')), \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', return_value={}), \
             pytest.raises(RuntimeError):
            handle_notify_webhooks(MagicMock(), MagicMock(), WebhookEventType.CREATE)


# -------------------------------------------------------------------------------------------------------------------- #
#                                             handle_create_object_log                                                 #
# -------------------------------------------------------------------------------------------------------------------- #


class TestHandleCreateObjectLog:
    """handle_create_object_log writes the audit entry, best-effort."""

    def test_writes_the_log_entry(self) -> None:
        """The rendered object's id and version land on the persisted log document."""
        logs_manager = MagicMock()
        rendered = _rendered()

        target = MagicMock()
        target.get_public_id.return_value = 5

        with patch(f'{HELPER_PATH}.render_single_object', return_value=rendered), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'), \
             patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=logs_manager):
            handle_create_object_log(MagicMock(), target, LogAction.CREATE)

        assert logs_manager.insert_log.call_args.kwargs['object_id'] == 5
        assert logs_manager.insert_log.call_args.kwargs['version'] == '1.0.1'
        assert logs_manager.insert_log.call_args.kwargs['comment'] == 'Object created'

    def test_a_delete_is_labelled_as_one(self) -> None:
        """The DELETE action gets its own comment."""
        logs_manager = MagicMock()
        rendered = _rendered()

        with patch(f'{HELPER_PATH}.render_single_object', return_value=rendered), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'), \
             patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=logs_manager):
            handle_create_object_log(MagicMock(), MagicMock(), LogAction.DELETE)

        assert logs_manager.insert_log.call_args.kwargs['comment'] == 'Object was deleted'

    def test_an_unrenderable_object_writes_no_log(self, caplog: pytest.LogCaptureFixture) -> None:
        """A render that yields nothing is reported under the marker and skipped."""
        logs_manager = MagicMock()

        with patch(f'{HELPER_PATH}.render_single_object', return_value=None), \
             patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=logs_manager):
            handle_create_object_log(MagicMock(), MagicMock(), LogAction.CREATE)

        logs_manager.insert_log.assert_not_called()
        assert OBJECT_LOG_LOST_MARKER in caplog.text
        assert 'the object could not be rendered' in caplog.text

    def test_an_unresolvable_logs_manager_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        """Even the manager lookup is inside the best-effort boundary"""
        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', side_effect=RuntimeError('no db')):
            handle_create_object_log(MagicMock(), MagicMock(), LogAction.DELETE)

        assert f'{OBJECT_LOG_LOST_MARKER} action=DELETE' in caplog.text

    def test_a_failing_log_write_is_swallowed(self, caplog: pytest.LogCaptureFixture) -> None:
        """A logging problem must never fail the surrounding object operation - it is reported instead."""
        logs_manager = MagicMock()
        logs_manager.insert_log.side_effect = RuntimeError('logs collection down')
        rendered = _rendered()

        with patch(f'{HELPER_PATH}.render_single_object', return_value=rendered), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'), \
             patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=logs_manager):
            handle_create_object_log(MagicMock(), MagicMock(), LogAction.CREATE)

        assert OBJECT_LOG_LOST_MARKER in caplog.text


# -------------------------------------------------------------------------------------------------------------------- #
#                                       handle_delete_invalid_object_relations                                         #
# -------------------------------------------------------------------------------------------------------------------- #


DELETED_OBJECT_ID: int = 5
SECOND_DELETED_OBJECT_ID: int = 6
RELATION_QUERY: dict[str, Any] = {'$or': ['relations of the deleted objects']}


class TestHandleDeleteInvalidObjectRelations:
    """
    The relation half of the object-delete cascade: exactly the relations read are deleted and logged,
    round after round, until none are left
    """

    @staticmethod
    def _managers(*reads: list[dict[str, Any]]) -> tuple[MagicMock, MagicMock]:
        """Builds the relation + relation-log managers; each find answers the next read, then nothing."""
        relations_manager = MagicMock()
        relations_manager.find.side_effect = [*reads, []]
        relations_manager.get_relations_of_objects_query.return_value = RELATION_QUERY
        logs_manager = MagicMock()

        return relations_manager, logs_manager

    @staticmethod
    def _run(relations_manager: MagicMock, logs_manager: MagicMock,
             public_ids: list[int] | None = None) -> None:
        """
        Runs the cascade with the two managers handed out by the provider, and an objects manager for the scope blocks
        of the other ends - its reads find nothing, so nothing is written
        """
        objects_manager = MagicMock()
        objects_manager.aggregate_all.return_value = []
        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager',
                   side_effect=[relations_manager, logs_manager, objects_manager]):
            handle_delete_invalid_object_relations(MagicMock(), public_ids or [DELETED_OBJECT_ID])

    def test_no_objects_resolves_nothing(self) -> None:
        """An empty selection is a no-op before any manager is resolved"""
        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager') as get_manager:
            handle_delete_invalid_object_relations(MagicMock(), [])

        get_manager.assert_not_called()

    def test_no_relations_writes_nothing(self) -> None:
        """An object with no relations stops after the first read"""
        relations_manager, logs_manager = self._managers()

        self._run(relations_manager, logs_manager)

        relations_manager.delete_many.assert_not_called()
        logs_manager.insert_many.assert_not_called()

    def test_the_query_covers_every_deleted_object(self) -> None:
        """One query for the whole selection - the bulk delete pays one read, not one per object"""
        relations_manager, logs_manager = self._managers()

        self._run(relations_manager, logs_manager, [DELETED_OBJECT_ID, SECOND_DELETED_OBJECT_ID])

        relations_manager.get_relations_of_objects_query.assert_called_once_with(
            [DELETED_OBJECT_ID, SECOND_DELETED_OBJECT_ID],
        )
        assert relations_manager.find.call_args.kwargs['criteria'] is RELATION_QUERY

    def test_reads_back_only_the_keys_the_log_needs(self) -> None:
        """The relations are read with a projection - the full documents are never loaded"""
        relations_manager, logs_manager = self._managers([{'public_id': 1}])
        logs_manager.format_object_relation_log_data.side_effect = [{'a': 1}]
        logs_manager.reserve_public_ids.return_value = [10]

        self._run(relations_manager, logs_manager)

        assert relations_manager.find.call_args.kwargs['projection'] == RELATION_DELETE_LOG_PROJECTION

    def test_deletes_the_ids_it_read_not_the_query(self) -> None:
        """The delete names the relations that were read - one created after the read is not swept up unlogged"""
        relations_manager, logs_manager = self._managers([{'public_id': 1}, {'public_id': 2}])
        logs_manager.format_object_relation_log_data.side_effect = [{'a': 1}, {'b': 2}]
        logs_manager.reserve_public_ids.return_value = [10, 11]

        self._run(relations_manager, logs_manager)

        relations_manager.delete_many.assert_called_once_with({'public_id': {'$in': [1, 2]}})
        logs_manager.reserve_public_ids.assert_called_once_with(2)
        logs_manager.insert_many.assert_called_once_with(
            [{'a': 1, 'public_id': 10}, {'b': 2, 'public_id': 11}], skip_public=True,
        )

    def test_a_relation_created_during_the_cascade_is_deleted_and_logged_in_the_next_round(self) -> None:
        """The re-read finds it; it is deleted by its own id and gets its own log"""
        relations_manager, logs_manager = self._managers([{'public_id': 1}], [{'public_id': 2}])
        logs_manager.format_object_relation_log_data.side_effect = [{'a': 1}, {'b': 2}]
        logs_manager.reserve_public_ids.side_effect = [[10], [11]]

        self._run(relations_manager, logs_manager)

        assert [entry.args[0] for entry in relations_manager.delete_many.call_args_list] == [
            {'public_id': {'$in': [1]}}, {'public_id': {'$in': [2]}},
        ]
        assert [entry.args[0] for entry in logs_manager.insert_many.call_args_list] == [
            [{'a': 1, 'public_id': 10}], [{'b': 2, 'public_id': 11}],
        ]
        assert relations_manager.find.call_count == 3

    def test_relations_that_keep_appearing_stop_after_the_round_cap(self, caplog: pytest.LogCaptureFixture) -> None:
        """Each round still deletes and logs what it read; after the cap the rest is left with a warning"""
        relations_manager, logs_manager = MagicMock(), MagicMock()
        relations_manager.find.return_value = [{'public_id': 1}]
        logs_manager.format_object_relation_log_data.return_value = {'a': 1}
        logs_manager.reserve_public_ids.return_value = [10]

        self._run(relations_manager, logs_manager)

        assert relations_manager.delete_many.call_count == RELATION_CASCADE_MAX_ROUNDS
        assert logs_manager.insert_many.call_count == RELATION_CASCADE_MAX_ROUNDS
        assert 'kept appearing' in caplog.text

    def test_the_logs_are_prepared_before_the_delete(self) -> None:
        """A relation whose entry cannot be built is known before it is gone"""
        recorder = MagicMock()
        relations_manager, logs_manager = self._managers([{'public_id': 1}])
        recorder.attach_mock(logs_manager.format_object_relation_log_data, 'prepare')
        recorder.attach_mock(relations_manager.delete_many, 'delete')
        recorder.attach_mock(logs_manager.insert_many, 'insert')
        logs_manager.format_object_relation_log_data.return_value = {'a': 1}
        logs_manager.reserve_public_ids.return_value = [10]

        self._run(relations_manager, logs_manager)

        assert [name for name, _args, _kwargs in recorder.mock_calls] == ['prepare', 'delete', 'insert']

    def test_a_failing_log_prep_skips_only_that_relation(self) -> None:
        """One unformattable relation must not cost the others their log entry"""
        relations_manager, logs_manager = self._managers([{'public_id': 1}, {'public_id': 2}])
        logs_manager.format_object_relation_log_data.side_effect = [RuntimeError('bad relation'), {'b': 2}]
        logs_manager.reserve_public_ids.return_value = [11]

        self._run(relations_manager, logs_manager)

        logs_manager.insert_many.assert_called_once_with([{'b': 2, 'public_id': 11}], skip_public=True)

    def test_every_log_prep_failing_still_deletes_and_writes_no_logs(self) -> None:
        """The relations are still deleted - a relation left on a deleted object is worse - but nothing is inserted"""
        relations_manager, logs_manager = self._managers([{'public_id': 1}])
        logs_manager.format_object_relation_log_data.side_effect = RuntimeError('bad relation')

        self._run(relations_manager, logs_manager)

        relations_manager.delete_many.assert_called_once()
        logs_manager.reserve_public_ids.assert_not_called()
        logs_manager.insert_many.assert_not_called()

    def test_a_short_id_reservation_fails_loudly(self) -> None:
        """
        insert_many(skip_public=True) needs a public_id on EVERY document

        Without strict pairing the surplus logs would be inserted with the key missing, which the
        unique index answers with a duplicate-key error on the second null - so the mismatch has to
        surface here instead.
        """
        relations_manager, logs_manager = self._managers([{'public_id': 1}, {'public_id': 2}])
        logs_manager.format_object_relation_log_data.side_effect = [{'a': 1}, {'b': 2}]
        logs_manager.reserve_public_ids.return_value = [10]

        with pytest.raises(ValueError):
            self._run(relations_manager, logs_manager)

        logs_manager.insert_many.assert_not_called()


# -------------------------------------------------------------------------------------------------------------------- #
#                                              guard_config_item_limit                                                 #
# -------------------------------------------------------------------------------------------------------------------- #


class TestHandleDeleteObjectLocationErrorArms:
    """The two ways the location cleanup can fail, which it maps rather than lets escape."""

    def test_a_failing_location_delete_becomes_500(self) -> None:
        """An unexpected locations failure is mapped onto a 500 instead of escaping raw."""
        locations_manager = MagicMock()
        locations_manager.get_location_for_object.side_effect = RuntimeError('locations down')

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=locations_manager):
            with pytest.raises(HTTPException) as exc_info:
                handle_delete_object_location(MagicMock(), 5)

        assert exc_info.value.code == 500

    def test_an_http_error_from_the_location_delete_propagates(self) -> None:
        """A 400 raised while re-parenting reaches the client instead of being masked as a 500."""
        locations_manager = MagicMock()
        locations_manager.get_location_for_object.return_value = {'public_id': 50}

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=locations_manager), \
             patch(f'{HELPER_PATH}.delete_location_with_reparenting', side_effect=BadRequest('nope')):
            with pytest.raises(HTTPException) as exc_info:
                handle_delete_object_location(MagicMock(), 5)

        assert exc_info.value.code == 400


class TestEmitObjectStateChangeEventsErrorArm:
    """The state-change events are best-effort like every other side effect."""

    def test_a_failing_state_change_log_is_swallowed(self) -> None:
        """A logging problem must not fail an activate / deactivate that already happened."""
        logs_manager = MagicMock()
        logs_manager.insert_log.side_effect = RuntimeError('logs collection down')
        before = MagicMock()
        before.get_public_id.return_value = 5

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', return_value={}), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            emit_object_state_change_events(MagicMock(), logs_manager, before, MagicMock(), _rendered(), True)

        logs_manager.insert_log.assert_called_once()

    def test_an_entry_that_cannot_be_built_is_reported(self, caplog: pytest.LogCaptureFixture) -> None:
        """An unencodable render costs the entry and is reported under the marker - nothing is written"""
        logs_manager = MagicMock()
        before = MagicMock()
        before.get_public_id.return_value = 5

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.CmdbObject.to_json', return_value={}), \
             patch(f'{HELPER_PATH}.json.dumps', side_effect=TypeError('not serialisable')):
            emit_object_state_change_events(MagicMock(), logs_manager, before, MagicMock(), {}, False)

        logs_manager.insert_log.assert_not_called()
        assert f'{OBJECT_LOG_LOST_MARKER} action=ACTIVE_CHANGE object_id=5: the log entry could not be built' \
            in caplog.text


# -------------------------------------------------------------------------------------------------------------------- #
#                                             build_object_write_emitter                                               #
# -------------------------------------------------------------------------------------------------------------------- #
EMITTER_COMMENT: str = 'Subnet unassigned from its supernet'


def _object_write() -> ObjectWrite:
    """A stored edit: version 1.0.0 before, 1.0.1 after."""
    before = _make_object([{'name': 'ref', 'value': 7}])
    after = _make_object([{'name': 'ref', 'value': None}])
    after.version = '1.0.1'

    return ObjectWrite(before, after, {'old': [{'name': 'ref', 'value': 7}], 'new': [{'name': 'ref', 'value': None}]})


class TestBuildObjectWriteEmitter:
    """The callback a framework write hands its stored edits to."""

    def test_building_the_emitter_resolves_no_manager(self) -> None:
        """A request refused before anything is written must not pay for a LogsManager."""
        with patch(f'{HELPER_PATH}.ManagerProvider') as provider:
            build_object_write_emitter(MagicMock(), EMITTER_COMMENT)

        provider.get_manager.assert_not_called()

    def test_each_write_emits_the_update_events_with_the_comment(self) -> None:
        """before / after / diff reach the webhook + edit log exactly as the REST update sends them."""
        request_user = MagicMock()
        write = _object_write()

        with patch(f'{HELPER_PATH}.ManagerProvider') as provider, \
             patch(f'{HELPER_PATH}.emit_object_update_events') as emit:
            build_object_write_emitter(request_user, EMITTER_COMMENT)(write)

        emit.assert_called_once_with(
            request_user, provider.get_manager.return_value, write.before, write.after, write.after, write.changes,
            EMITTER_COMMENT, shared_lookups=emit.call_args.kwargs['shared_lookups'], rule_changes=None,
        )
        assert isinstance(emit.call_args.kwargs['shared_lookups'], RenderLookups)

    def test_what_the_field_rules_changed_reaches_the_edit_log(self) -> None:
        """A write a Field Rule changed hands its rule changes on"""
        rule_changes = [{'rule_id': 1, 'rule_name': 'mark', 'field': 'ref', 'before': 7, 'after': None}]
        write = _object_write()._replace(rule_changes=rule_changes)

        with patch(f'{HELPER_PATH}.ManagerProvider'), \
             patch(f'{HELPER_PATH}.emit_object_update_events') as emit:
            build_object_write_emitter(MagicMock(), EMITTER_COMMENT)(write)

        assert emit.call_args.kwargs['rule_changes'] == rule_changes

    def test_every_write_of_the_emitter_shares_one_render_lookup(self) -> None:
        """An IPAM batch renders N edit logs; they read the type and the users once"""
        with patch(f'{HELPER_PATH}.ManagerProvider'), \
             patch(f'{HELPER_PATH}.emit_object_update_events') as emit:
            emitter = build_object_write_emitter(MagicMock(), EMITTER_COMMENT)
            emitter(_object_write())
            emitter(_object_write())

        first, second = (call.kwargs['shared_lookups'] for call in emit.call_args_list)
        assert first is second

    def test_the_logs_manager_is_resolved_once_for_every_write(self) -> None:
        """A batch of N writes resolves one LogsManager, not N."""
        with patch(f'{HELPER_PATH}.ManagerProvider') as provider, \
             patch(f'{HELPER_PATH}.emit_object_update_events') as emit:
            emitter = build_object_write_emitter(MagicMock(), EMITTER_COMMENT)
            emitter(_object_write())
            emitter(_object_write())

        provider.get_manager.assert_called_once()
        assert emit.call_count == 2

    def test_the_log_records_the_version_the_write_stored(self) -> None:
        """Unpatched below the helper: the entry carries the AFTER version and the edit comment."""
        logs_manager = MagicMock()
        rendered = _rendered(version='1.0.0')

        with patch(f'{HELPER_PATH}.ManagerProvider') as provider, \
             patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.render_single_object', return_value=rendered), \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            provider.get_manager.return_value = logs_manager
            build_object_write_emitter(MagicMock(), EMITTER_COMMENT)(_object_write())

        kwargs = logs_manager.insert_log.call_args.kwargs
        assert kwargs['action'] == LogAction.EDIT
        assert kwargs['version'] == '1.0.1'
        assert kwargs['comment'] == EMITTER_COMMENT


# -------------------------------------------------------------------------------------------------------------------- #
#                                         handle_delete_object_attachments                                             #
# -------------------------------------------------------------------------------------------------------------------- #
DELETED_OBJECT_IDS: list[int] = [61, 62]


class TestHandleDeleteObjectAttachments:
    """Deleted objects leave their attachments' references; the step never fails the delete"""

    def test_the_ids_are_detached_through_the_media_files_manager(self) -> None:
        """One call with every id"""
        media_files_manager = MagicMock()
        request_user = MagicMock()

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=media_files_manager) as get_manager:
            handle_delete_object_attachments(request_user, DELETED_OBJECT_IDS)

        get_manager.assert_called_once_with(ManagerType.MEDIA_FILES, request_user)
        media_files_manager.detach_objects.assert_called_once_with(DELETED_OBJECT_IDS)

    def test_a_failed_detach_is_raised_for_the_cleanup_helper(self) -> None:
        """The delete routes make it best-effort (run_delete_cleanup_step); the step itself reports its failure"""
        media_files_manager = MagicMock()
        failure = MediaFileManagerUpdateError('db')
        media_files_manager.detach_objects.side_effect = failure

        with patch(f'{HELPER_PATH}.ManagerProvider.get_manager', return_value=media_files_manager):
            with pytest.raises(MediaFileManagerUpdateError) as caught:
                handle_delete_object_attachments(MagicMock(), DELETED_OBJECT_IDS)

        assert caught.value is failure


# -------------------------------------------------------------------------------------------------------------------- #
#                                        the render lookups reach the render                                           #
# -------------------------------------------------------------------------------------------------------------------- #
class TestSharedLookupsArePassedOn:
    """Every log path hands its caller's RenderLookups down to CmdbMultiRender"""

    def test_render_single_object_hands_them_to_the_render(self) -> None:
        """The shared types and users become the render's caches"""
        lookups = RenderLookups()

        with patch(f'{HELPER_PATH}.CmdbMultiRender') as multi_render:
            multi_render.return_value.result.return_value = MagicMock(spec=RenderResult)
            render_single_object(MagicMock(), MagicMock(), lookups)

        assert multi_render.call_args.kwargs['shared_lookups'] is lookups

    def test_log_object_change_hands_them_to_the_render(self) -> None:
        """The one path every single-object log entry takes"""
        lookups = RenderLookups()

        with patch(f'{HELPER_PATH}.render_single_object', return_value=_rendered()) as render, \
             patch(f'{HELPER_PATH}.json.dumps', return_value='{}'):
            log_object_change(MagicMock(), MagicMock(), LogAction.EDIT, _make_object([]), '', shared_lookups=lookups)

        assert render.call_args.args[2] is lookups

    def test_the_delete_log_hands_them_on(self) -> None:
        """A bulk delete's deletion logs share one"""
        lookups = RenderLookups()

        with patch(f'{HELPER_PATH}.ManagerProvider'), \
             patch(f'{HELPER_PATH}.log_object_change') as log:
            handle_create_object_log(MagicMock(), _make_object([]), LogAction.DELETE, lookups)

        assert log.call_args.kwargs['shared_lookups'] is lookups

    def test_the_update_events_hand_them_on(self) -> None:
        """The targets of a bulk update share one"""
        lookups = RenderLookups()
        obj = _make_object([{'name': 'a', 'value': 1}])

        with patch(f'{HELPER_PATH}.send_webhook_event'), \
             patch(f'{HELPER_PATH}.log_object_change') as log:
            emit_object_update_events(MagicMock(), MagicMock(), obj, obj, obj, {}, '', shared_lookups=lookups)

        assert log.call_args.kwargs['shared_lookups'] is lookups

    def test_without_lookups_each_log_renders_on_its_own(self) -> None:
        """The single create, the state toggle - nothing is shared"""
        with patch(f'{HELPER_PATH}.CmdbMultiRender') as multi_render:
            multi_render.return_value.result.return_value = MagicMock(spec=RenderResult)
            render_single_object(MagicMock(), MagicMock())

        assert multi_render.call_args.kwargs['shared_lookups'] is None

