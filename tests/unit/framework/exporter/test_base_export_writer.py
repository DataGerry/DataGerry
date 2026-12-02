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
Unit tests for cmdb.framework.exporter.writer.base_export_writer

`export()` and `from_database()` are exercised without a database: a fake export format captures what
it is handed, and ObjectsManager / RenderList / BuilderParameters are patched at the module path so the
fetch+render wiring can be asserted in isolation.
"""
import re
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from cmdb.database.database_constants import LONG_QUERY_TIME_LIMIT_MS
from cmdb.framework.exporter.format.base_exporter_format import BaseExporterFormat
from cmdb.framework.exporter.writer.base_export_writer import BaseExportWriter
from cmdb.errors.manager import BaseManagerGetError
from cmdb.errors.manager.locations_manager import LocationsManagerGetError
# -------------------------------------------------------------------------------------------------------------------- #

MODULE_PATH: str = 'cmdb.framework.exporter.writer.base_export_writer'
# <timestamp>_objects_<subject>[_readable].<ext>, quoted - see export_filename_helper
FILENAME_PATTERN: str = (
    r'^attachment; filename="\d{4}_\d{2}_\d{2}-\d{2}_\d{2}_\d{2}_objects_[a-z0-9.-]+\.json"$'
)
READABLE_FILENAME_PATTERN: str = (
    r'^attachment; filename="\d{4}_\d{2}_\d{2}-\d{2}_\d{2}_\d{2}_objects_[a-z0-9.-]+_readable\.json"$'
)


def _rendered(type_name: str) -> SimpleNamespace:
    """A rendered export row: the filename builder reads the type name, the location resolution `fields`."""
    return SimpleNamespace(type_information={'type_name': type_name}, fields=[])


class _FakeFormat(BaseExporterFormat):
    """A minimal export format honouring the human-readable flag, recording its export() args."""
    FILE_EXTENSION = 'json'
    MIME_TYPE = 'application/json'
    HUMAN_READABLE_SUPPORT = True

    def __init__(self) -> None:
        self.called_with = None

    def export(self, data, options):
        """Records (data, options) and returns fixed content."""
        self.called_with = (data, options)
        return 'EXPORTED_CONTENT'


class _FakeRawFormat(_FakeFormat):
    """A fake format writing the same file whether or not the human-readable flag is set."""
    HUMAN_READABLE_SUPPORT = False


class _FakeZipFormat(_FakeFormat):
    """A fake format declaring a different MIME_TYPE / extension (a binary format)."""
    FILE_EXTENSION = 'zip'
    MIME_TYPE = 'application/zip'


class TestExport:
    """export() wraps the format output in a timestamped download Response."""

    def test_builds_download_response(self) -> None:
        """The response carries the format content, its declared mimetype and a timestamped filename."""
        fmt = _FakeFormat()
        writer = BaseExportWriter(fmt, SimpleNamespace(options={'view': 'native'}))
        writer.data = ['row-1', 'row-2']

        response = writer.export()

        assert response.get_data(as_text=True) == 'EXPORTED_CONTENT'
        assert response.mimetype == 'application/json'
        assert re.match(FILENAME_PATTERN, response.headers['Content-Disposition'])
        # the format received the collected data + the config options
        assert fmt.called_with == (['row-1', 'row-2'], {'view': 'native'})

    def test_filename_names_the_exported_type(self) -> None:
        """The subject comes from the RENDERED objects - the export config only carries a raw filter."""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={}))
        writer.data = [_rendered('router'), _rendered('router')]

        disposition = writer.export().headers['Content-Disposition']

        assert disposition.endswith('_objects_router.json"')

    def test_filename_counts_a_multi_type_export(self) -> None:
        """A selection spanning several types is named by their count, not by a list."""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={}))
        writer.data = [_rendered('router'), _rendered('switch')]

        assert writer.export().headers['Content-Disposition'].endswith('_objects_2-types.json"')

    def test_filename_marks_a_human_readable_export(self) -> None:
        """The human_readable flag reaches the filename, since such a file is not re-importable."""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={'human_readable': 'true'}))
        writer._dbm = MagicMock()  # pylint: disable=protected-access
        writer.data = [_rendered('router')]

        with patch(f'{MODULE_PATH}.LocationsManager'):
            disposition = writer.export().headers['Content-Disposition']

        assert re.match(READABLE_FILENAME_PATTERN, disposition)

    def test_filename_is_not_marked_when_the_format_ignores_the_flag(self) -> None:
        """A format writing the same file either way is no presentation export, so the name says nothing."""
        writer = BaseExportWriter(_FakeRawFormat(), SimpleNamespace(options={'human_readable': 'true'}))
        writer.data = [_rendered('router')]

        response = writer.export()

        assert re.match(FILENAME_PATTERN, response.headers['Content-Disposition'])
        assert not re.match(READABLE_FILENAME_PATTERN, response.headers['Content-Disposition'])

    def test_uses_the_formats_declared_mime_type(self) -> None:
        """The response mimetype is exactly the export format's declared MIME_TYPE."""
        writer = BaseExportWriter(_FakeZipFormat(), SimpleNamespace(options={}))
        writer.data = []

        assert writer.export().mimetype == 'application/zip'


class TestFromDatabase:
    """from_database() fetches objects under the ACL permission and renders them into self.data."""

    def test_fetches_filters_and_renders(self) -> None:
        """Objects are iterated with the configured filter/sort/order and rendered via RenderList."""
        dbm = MagicMock()
        user = MagicMock()
        permission = MagicMock()
        params = SimpleNamespace(filter={'type_id': 1}, sort='public_id', order=1)
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(parameters=params, options={}))

        with patch(f'{MODULE_PATH}.ObjectsManager') as objects_manager_cls, \
             patch(f'{MODULE_PATH}.BuilderParameters') as builder_params_cls, \
             patch(f'{MODULE_PATH}.RenderList') as render_list_cls:
            objects_manager_cls.return_value.iterate.return_value = SimpleNamespace(results=['obj-1', 'obj-2'])
            render_list_cls.return_value.render_result_list.return_value = ['rendered']

            writer.from_database(dbm, user, permission, db_name='cloud_db')

        objects_manager_cls.assert_called_once_with(dbm, 'cloud_db')
        builder_params_cls.assert_called_once_with(
            criteria={'type_id': 1}, sort='public_id', order=1, time_limit_ms=LONG_QUERY_TIME_LIMIT_MS,
        )
        objects_manager_cls.return_value.iterate.assert_called_once_with(
            builder_params_cls.return_value, user, permission
        )
        render_list_cls.assert_called_once_with(['obj-1', 'obj-2'], user, True)
        render_list_cls.return_value.render_result_list.assert_called_once_with(raw=False)
        assert writer.data == ['rendered']

    def test_default_db_name_is_none(self) -> None:
        """Without an explicit db_name the ObjectsManager is built against the default database (None)."""
        dbm = MagicMock()
        params = SimpleNamespace(filter={}, sort='public_id', order=1)
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(parameters=params, options={}))

        with patch(f'{MODULE_PATH}.ObjectsManager') as objects_manager_cls, \
             patch(f'{MODULE_PATH}.BuilderParameters'), \
             patch(f'{MODULE_PATH}.RenderList') as render_list_cls:
            objects_manager_cls.return_value.iterate.return_value = SimpleNamespace(results=[])
            render_list_cls.return_value.render_result_list.return_value = []

            writer.from_database(dbm, MagicMock(), MagicMock())

        objects_manager_cls.assert_called_once_with(dbm, None)


class TestHumanReadableLocationResolution:
    """A human_readable export resolves location field ids to names and injects them into the options."""
    # pylint: disable=protected-access

    def test_injects_resolved_location_names_into_options(self) -> None:
        """With the flag, export() resolves location names and passes them via the options."""
        fmt = _FakeFormat()
        writer = BaseExportWriter(fmt, SimpleNamespace(options={'human_readable': 'true'}))
        writer._dbm = MagicMock()
        writer._db_name = None
        writer.data = [SimpleNamespace(fields=[{'type': 'location', 'value': 42}])]

        with patch(f'{MODULE_PATH}.LocationsManager') as locations_manager_cls:
            locations_manager_cls.return_value.get_location_names.return_value = {42: 'Berlin/Room-1'}
            writer.export()

        _, options = fmt.called_with
        assert options['location_names'] == {42: 'Berlin/Room-1'}
        assert options['human_readable'] == 'true'  # the original options are preserved
        locations_manager_cls.return_value.get_location_names.assert_called_once_with([42])

    def test_without_flag_no_location_resolution(self) -> None:
        """Without the flag no LocationsManager is built and no location_names are injected."""
        fmt = _FakeFormat()
        writer = BaseExportWriter(fmt, SimpleNamespace(options={'view': 'native'}))
        writer.data = [SimpleNamespace(fields=[{'type': 'location', 'value': 42}])]

        with patch(f'{MODULE_PATH}.LocationsManager') as locations_manager_cls:
            writer.export()

        locations_manager_cls.assert_not_called()
        assert 'location_names' not in fmt.called_with[1]

    def test_a_format_ignoring_the_flag_resolves_no_location(self) -> None:
        """The flag set on a format that ignores it costs no location lookup."""
        fmt = _FakeRawFormat()
        writer = BaseExportWriter(fmt, SimpleNamespace(options={'human_readable': 'true'}))
        writer.data = [SimpleNamespace(fields=[{'type': 'location', 'value': 42}])]

        with patch(f'{MODULE_PATH}.LocationsManager') as locations_manager_cls:
            writer.export()

        locations_manager_cls.assert_not_called()
        assert 'location_names' not in fmt.called_with[1]

    def test_resolve_location_names_without_locations_returns_empty(self) -> None:
        """No location fields -> empty map and no database lookup."""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={}))
        writer.data = [SimpleNamespace(fields=[{'type': 'text', 'value': 'x'}])]

        with patch(f'{MODULE_PATH}.LocationsManager') as locations_manager_cls:
            assert writer._resolve_location_names() == {}

        locations_manager_cls.assert_not_called()

    def test_resolve_location_names_reads_only_what_the_exporter_may_see(self) -> None:
        """The names come from readable_location_names, for the exporting user - a hidden node gives no name"""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={}))
        writer._dbm = MagicMock()
        writer._db_name = None
        writer._user = MagicMock()
        writer.data = [SimpleNamespace(fields=[{'type': 'location', 'value': 42}])]

        with patch(f'{MODULE_PATH}.LocationsManager') as locations_manager_cls, \
             patch(f'{MODULE_PATH}.readable_location_names', return_value={}) as names:
            assert writer._resolve_location_names() == {}

        names.assert_called_once_with(locations_manager_cls.return_value, [42], writer._user)

    def test_resolve_location_names_access_read_error_degrades_to_empty(self) -> None:
        """A failed read of the access rules is closed too: no name, the export goes on"""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={}))
        writer._dbm = MagicMock()
        writer._db_name = None
        writer.data = [SimpleNamespace(fields=[{'type': 'location', 'value': 42}])]

        with patch(f'{MODULE_PATH}.LocationsManager'), \
             patch(f'{MODULE_PATH}.readable_location_names', side_effect=BaseManagerGetError('rules')):
            assert writer._resolve_location_names() == {}

    def test_resolve_location_names_lookup_error_degrades_to_empty(self) -> None:
        """A LocationsManagerGetError is logged and degrades to an empty map (never fails the export)."""
        writer = BaseExportWriter(_FakeFormat(), SimpleNamespace(options={}))
        writer._dbm = MagicMock()
        writer._db_name = None
        writer.data = [SimpleNamespace(fields=[{'type': 'location', 'value': 42}])]

        with patch(f'{MODULE_PATH}.LocationsManager') as locations_manager_cls:
            locations_manager_cls.return_value.get_location_names.side_effect = LocationsManagerGetError('boom')
            assert writer._resolve_location_names() == {}
