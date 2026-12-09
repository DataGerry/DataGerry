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
Tripwire: every place that splices the access engine's stages into a pipeline is a known one

An access rule goes FIRST in a pipeline a client shapes (``BaseQueryBuilder.build``, ``BuilderParameters.add_criteria``):
a client stage that drops or rewrites ``type_id`` must never decide what the rule sees. The other callers build every
stage before the access ones themselves (the searches - server-built ``$match`` stages only) or hand the stages to a
lookup restricting referenced objects. A new caller of ``scope_match_stages`` fails here until its placement is
reviewed and listed. Read with ``ast``, so every module is covered whether or not a test imports it
"""
import ast
from pathlib import Path

from tests.utils.source_tree import parse_source, python_files, source_of
# -------------------------------------------------------------------------------------------------------------------- #

CMDB_ROOT: Path = Path(__file__).resolve().parents[2] / 'cmdb'
ENGINE_DIR: Path = CMDB_ROOT / 'framework' / 'access_engine'
STAGES_CALL: str = 'scope_match_stages'

# The reviewed callers: module (relative to cmdb/) - where the stages go
KNOWN_CALLERS: frozenset[str] = frozenset({
    # first, ahead of the client's criteria, the sort and the page
    'manager/query_builder/base_query_builder.py',
    # first, then server-built stages only
    'manager/query_builder/quick_search_pipeline_builder.py',
    # after server-built $match stages only, before the caller's $facet
    'manager/query_builder/search_pipeline_builder.py',
    # handed to the search stages, restricting the referenced objects a term matches
    'interface/rest_api/routes/framework_routes/cmdb_objects/objects_list_search.py',
})


def _calls_stages(path: Path) -> bool:
    """Whether the module calls ``scope_match_stages`` - by name or as an attribute"""
    for node in ast.walk(parse_source(source_of(path))):
        if isinstance(node, ast.Call):
            func: ast.expr = node.func

            if (isinstance(func, ast.Name) and func.id == STAGES_CALL) or \
                    (isinstance(func, ast.Attribute) and func.attr == STAGES_CALL):
                return True

    return False


CALLERS: set[str] = {str(path.relative_to(CMDB_ROOT)) for path in python_files(CMDB_ROOT)
                     if not path.is_relative_to(ENGINE_DIR) and _calls_stages(path)}


def test_every_caller_is_a_reviewed_one() -> None:
    """A new placement of the access stages is reviewed - first ahead of anything a client shapes - and listed"""
    assert CALLERS <= KNOWN_CALLERS, sorted(CALLERS - KNOWN_CALLERS)


def test_every_listed_caller_still_calls() -> None:
    """A stale entry is dropped, so the list stays the census"""
    assert KNOWN_CALLERS <= CALLERS, sorted(KNOWN_CALLERS - CALLERS)
