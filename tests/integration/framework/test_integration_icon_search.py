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
Integration tests: no search finds an object through the letters of its icon, run against a real MongoDB

The term is a piece of a real stored icon's base64. The global search's value condition, the list search's
expression and the quick count all run for real: the object holding the icon is not found by it, an object holding
the same letters in a text field is
"""
import base64
import io
import re
from datetime import datetime, timezone
from typing import Any

import pytest
from PIL import Image

from cmdb.database import MongoDatabaseManager
from cmdb.framework.object_icon_values import stored_icon
from cmdb.framework.search.object_list_search import build_own_values_expression, build_term_condition
from cmdb.framework.search.search_constants import SEARCH_REGEX_FLAGS
from cmdb.framework.search.searchable_values import searchable_value_condition
from cmdb.manager.query_builder.quick_search_pipeline_builder import QuickSearchPipelineBuilder
from cmdb.models.object_model import CmdbObject
# -------------------------------------------------------------------------------------------------------------------- #

pytestmark = pytest.mark.usefixtures('rest_api_app_context')

TYPE_ID: int = 89141
ICON_OBJECT_ID: int = 89142
TEXT_OBJECT_ID: int = 89143
TERM_LENGTH: int = 12


def _icon() -> str:
    """A real stored icon"""
    buffer = io.BytesIO()
    Image.effect_noise((64, 64), 80).save(buffer, format='PNG')

    return stored_icon('data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii'))[0]


ICON: str = _icon()
# A piece of the image's letters only - letters and digits, no '+' or '/', so it is the same term escaped or not
TERM: str = next(piece for piece in re.findall(r'[A-Za-z0-9]{%d}' % TERM_LENGTH, ICON.split(',', 1)[1]))


def _object(public_id: int, row: dict[str, Any]) -> dict[str, Any]:
    """A stored object with one row"""
    return {'public_id': public_id, 'type_id': TYPE_ID, 'active': True, 'author_id': 1, 'version': '1.0.0',
            'creation_time': datetime.now(timezone.utc), 'fields': [row]}


@pytest.fixture(name='objects')
def fixture_objects(database_manager: MongoDatabaseManager, database_name: str):
    """One object holding the icon, one holding its letters as text"""
    collection = database_manager.get_collection(CmdbObject.COLLECTION, database_name)
    collection.delete_many({'public_id': {'$in': [ICON_OBJECT_ID, TEXT_OBJECT_ID]}})
    collection.insert_many([_object(ICON_OBJECT_ID, {'name': 'logo', 'type': 'icon', 'value': ICON}),
                            _object(TEXT_OBJECT_ID, {'name': 'note', 'type': 'text', 'value': f'x{TERM}x'})])
    yield collection
    collection.delete_many({'public_id': {'$in': [ICON_OBJECT_ID, TEXT_OBJECT_ID]}})


def _found(collection: Any, condition: dict[str, Any]) -> set[int]:
    """The seeded objects a condition finds"""
    return {document['public_id'] for document in collection.find(
        {'$and': [condition, {'public_id': {'$in': [ICON_OBJECT_ID, TEXT_OBJECT_ID]}}]})}


def test_the_global_search_condition_skips_the_icon(objects: Any) -> None:
    """Same letters: the text is a hit, the icon is not"""
    assert _found(objects, searchable_value_condition(TERM, SEARCH_REGEX_FLAGS)) == {TEXT_OBJECT_ID}


def test_the_list_search_expression_skips_the_icon(objects: Any) -> None:
    """The ``$expr`` over the converted values"""
    assert _found(objects, build_term_condition(build_own_values_expression(), TERM)) == {TEXT_OBJECT_ID}


def test_the_quick_count_counts_only_the_text(objects: Any) -> None:
    """The whole count pipeline, run for real"""
    pipeline: list[dict[str, Any]] = [{'$match': {'public_id': {'$in': [ICON_OBJECT_ID, TEXT_OBJECT_ID]}}},
                                      *QuickSearchPipelineBuilder().build(search_term=TERM)]

    assert next(objects.aggregate(pipeline))['total'] == 1
