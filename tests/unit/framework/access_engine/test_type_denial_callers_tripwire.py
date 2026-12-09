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
Tripwire: an object read is judged by the object, not by its Type

The Type-level answers of the access engine (``denied_type_ids``, ``denied_types``, ``type_id_allows``, the record
filter ``record_scope_filter``, the pre-read ``hidden_types_from`` and their kin) count a Type held only through a
conditional assignment as denied: a user who may see some of its objects sees none of them. That is right for what
carries no object to judge - the history records and the access-rule writes listed below - and wrong for a read of
objects, which narrows with ``scope_filter`` / ``object_reach`` / ``HiddenObjects`` or judges one object with
``object_allows`` / ``verify_object_allowed``.

So every call of a Type-level answer outside the engine is listed here with its reason; a new one fails until it is
either rewritten to judge the objects or added with a reason. A listed call that is gone fails too, so the list stays
the truth. Read with ``ast``, so every module is covered whether or not a test imports it.
"""
import ast
from functools import cache
from pathlib import Path

from tests.utils.source_tree import parse_source, python_files, source_of
# -------------------------------------------------------------------------------------------------------------------- #

CMDB_ROOT: Path = Path(__file__).resolve().parents[4] / 'cmdb'
ENGINE_PACKAGE: str = 'framework/access_engine'

# The smallest tree the scan must still cover, so a moved package cannot make it pass vacuously
MIN_SCANNED_MODULES: int = 1000

# The access engine's Type-level answers, the manager's wrapper of one, and the hidden objects built from a pre-read
# Type list
TYPE_LEVEL_CALLS: frozenset[str] = frozenset({
    'denied_type_ids',
    'record_scope_filter',
    'hidden_types_from',
    'denied_types',
    'denied_types_of',
    'denied_for',
    'type_allows',
    'type_id_allows',
    'type_document_allows',
    'verify_type_allowed',
    'get_denied_type_ids',
})

# (module relative to cmdb/, call) -> why the Type decides there
ALLOWED_CALLERS: dict[tuple[str, str], str] = {
    ('manager/base_manager.py', 'record_scope_filter'):
        'a record of another collection (logs, ...) carries no object state to judge a condition on',
    ('interface/rest_api/routes/relation_routes/relations_helper.py', 'hidden_types_from'):
        'only when no conditional assignment grants VIEW - the stamped Types then decide exactly',
    ('interface/rest_api/routes/framework_routes/cmdb_logs/logs_helper.py', 'denied_types'):
        'a single object log: its stamped Type held in full opens it at once - else the logged object decides',
    ('interface/view_denial_answer.py', 'denied_types'):
        'object-relation logs (history) and webhook delivery events (a ledger) are judged by their stamped Types',
    ('manager/types_manager.py', 'denied_type_ids'):
        "the TypesManager's wrapper (get_denied_type_ids), raising its own error",
    ('framework/access_rules/scope_role_rules.py', 'get_denied_type_ids'):
        'an access-rule write may name only the Types the caller reads in full - escalation stays strict',
}


def type_level_calls(source: str) -> set[str]:
    """
    The Type-level answers a module calls - a bare name or an attribute of anything

    Args:
        source (str): The module's source

    Returns:
        set[str]: The called names among ``TYPE_LEVEL_CALLS``
    """
    found: set[str] = set()

    for node in ast.walk(parse_source(source)):
        if not isinstance(node, ast.Call):
            continue

        name: str | None = (node.func.id if isinstance(node.func, ast.Name)
                            else node.func.attr if isinstance(node.func, ast.Attribute) else None)

        if name in TYPE_LEVEL_CALLS:
            found.add(name)

    return found


@cache
def _scan() -> tuple[set[tuple[str, str]], int]:
    """Every (module, call) outside the engine, and how many modules were read - scanned once, read only"""
    calls: set[tuple[str, str]] = set()
    modules: int = 0

    for path in python_files(CMDB_ROOT):
        relative: str = path.relative_to(CMDB_ROOT).as_posix()
        modules += 1

        if relative.startswith(ENGINE_PACKAGE):
            continue

        calls |= {(relative, name) for name in type_level_calls(source_of(path))}

    return calls, modules


def test_the_whole_tree_is_scanned() -> None:
    """Not vacuous"""
    assert _scan()[1] >= MIN_SCANNED_MODULES


def test_no_new_type_level_caller() -> None:
    """A read of objects narrows by the objects - see the module docstring"""
    unlisted: list[tuple[str, str]] = sorted(_scan()[0] - ALLOWED_CALLERS.keys())

    assert not unlisted, f"Type-level access answers called outside the engine, unlisted: {unlisted}"


def test_every_listed_caller_still_calls() -> None:
    """The list holds no stale entry"""
    stale: list[tuple[str, str]] = sorted(ALLOWED_CALLERS.keys() - _scan()[0])

    assert not stale, f"Listed Type-level callers that no longer call: {stale}"


def test_a_bare_name_and_an_attribute_are_both_caught() -> None:
    """``denied_type_ids(...)`` and ``access_engine.type_id_allows(...)``; a mere mention is not a call"""
    source: str = ('denied_type_ids(u, o)\naccess_engine.type_id_allows(u, o, 1)\nname = "denied_types"\n'
                   'x = scope_filter')

    assert type_level_calls(source) == {'denied_type_ids', 'type_id_allows'}
