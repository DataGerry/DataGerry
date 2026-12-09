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
Tripwire: the type ACL is read only where it still has to be

Every access decision is taken by the access engine (``cmdb/framework/access_engine``), and a CmdbType carries no
``acl`` any more. What is left of the type ACL is its frozen reading, ``access_engine.legacy_type_acl`` - for the
migration (its self-check and the translation it stores) and the older updaters that rewrote stored blocks before it,
on a database upgraded from before the access rules. Nothing else in ``cmdb/`` may import it.

The package that held the block's model, ``cmdb.security.acl``, is gone, and no module may import it again; nor may the
modules that delegated to the engine under the old names (``builder``, ``helpers``) or the moved ones (``permission`` -
now ``models.access_model``, ``engine_read_errors`` - now in the engine) come back.

Read with ``ast``, so every module is covered whether or not a test imports it.
"""
import ast
from functools import cache
from pathlib import Path

import pytest

from tests.utils.source_tree import parse_source, source_of
# -------------------------------------------------------------------------------------------------------------------- #

CMDB_ROOT: Path = Path(__file__).resolve().parents[2] / 'cmdb'
ACL_PACKAGE_DIR: str = 'security/acl'
ACL_PACKAGE: str = 'cmdb.security.acl'
LEGACY_MODULE: str = 'cmdb.framework.access_engine.legacy_type_acl'

# The modules allowed the frozen reading (module relative to cmdb/)
ALLOWED_LEGACY_IMPORTERS: frozenset[str] = frozenset({
    'database/updater/versions/updater_20261001.py',
    'database/updater/versions/updater_20261003.py',
    'framework/access_engine/type_acl_migration.py',
    'framework/access_engine/type_acl_translation.py',
})


def _imported_modules(source: str) -> set[str]:
    """
    Every module one source imports, the names it takes from a module counted as submodules too

    Args:
        source (str): The module's source

    Returns:
        set[str]: Dotted module names - ``from a.b import c`` gives ``a.b`` and ``a.b.c``
    """
    imported: set[str] = set()

    for node in ast.walk(parse_source(source)):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
            imported.update(f'{node.module}.{alias.name}' for alias in node.names)

    return imported


def _imports(source: str, module: str) -> bool:
    """
    Whether a source imports a module or anything inside it

    Args:
        source (str): The module's source
        module (str): The dotted module name

    Returns:
        bool: True when it does
    """
    return any(name == module or name.startswith(f'{module}.') for name in _imported_modules(source))


@cache
def _importers(module: str) -> frozenset[str]:
    """
    The modules in cmdb/ importing a module

    Args:
        module (str): The dotted module name

    Returns:
        frozenset[str]: Their paths relative to cmdb/
    """
    return frozenset(path.relative_to(CMDB_ROOT).as_posix() for path in CMDB_ROOT.rglob('*.py')
                     if _imports(source_of(path), module))


def test_the_acl_package_is_gone() -> None:
    """The model of the acl block left with the block"""
    assert not (CMDB_ROOT / ACL_PACKAGE_DIR).exists()


def test_no_module_imports_the_acl_package() -> None:
    """A reader of the old block decides through the access engine instead"""
    assert sorted(_importers(ACL_PACKAGE)) == []


def test_only_the_migration_and_the_older_updaters_import_the_frozen_reading() -> None:
    """No access decision may use the type ACL's own reading"""
    assert _importers(LEGACY_MODULE) == ALLOWED_LEGACY_IMPORTERS


@pytest.mark.parametrize(('source', 'expected'), [
    ('import cmdb.security.acl.acl_groups', True),
    ('from cmdb.security.acl.acl_constants import AclKey', True),
    ('from cmdb.security.acl import acl_groups as groups', True),
    ('from cmdb.security import acl', True),
    ('from cmdb.security.aclx import thing', False),
    ('from cmdb.models.access_model import AccessControlPermission', False),
], ids=['import', 'from-import', 'aliased', 'the package', 'a lookalike', 'another package'])
def test_the_detector(source: str, expected: bool) -> None:
    """Every import spelling counts, a lookalike name does not"""
    assert _imports(source, ACL_PACKAGE) is expected
