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
The repository's source, read and parsed once per test session

The tripwire and census tests each scan the whole ``cmdb/`` tree (some the ``tests/`` tree) and parse every module.
Parsing is the cost - about four seconds per scan of ``cmdb/`` - and every scan parses the same files, so they share
one read and one parse here:

* ``python_files(root)`` - the ``.py`` files under a folder, sorted (resolved paths for a repository folder)
* ``source_of(path)`` - a file's text
* ``parse_source(source)`` - the module tree of a source text, cached by the text, so a snippet a test passes is parsed
  like a file

The first two are cached for the repository and read anew outside it: a test's ``tmp_path`` files may change between
two scans. A cached tree is shared by every caller: read it, never change it. A scan of the ``tests/`` tree filters the
files by a word the finding must contain (``files_containing``) before parsing, so the much larger test tree is not
held parsed
"""
import ast
from functools import cache
from pathlib import Path
# -------------------------------------------------------------------------------------------------------------------- #

__all__: list[str] = ['REPO_ROOT', 'files_containing', 'parse_source', 'python_files', 'source_of']

REPO_ROOT: Path = Path(__file__).resolve().parents[2]

PYTHON_GLOB: str = '*.py'
SOURCE_ENCODING: str = 'utf-8'


@cache
def _repository_files(root: Path) -> tuple[Path, ...]:
    """
    The Python files under a repository folder, listed once

    Args:
        root (Path): An absolute folder inside the repository

    Returns:
        tuple[Path, ...]: Every ``.py`` file under it, sorted
    """
    return tuple(sorted(root.rglob(PYTHON_GLOB)))


def python_files(root: Path) -> tuple[Path, ...]:
    """
    The Python files under a folder, sorted - listed once for a repository folder, every time for any other

    Args:
        root (Path): The folder

    Returns:
        tuple[Path, ...]: Every ``.py`` file under it, at any depth
    """
    resolved: Path = root.resolve()

    if resolved.is_relative_to(REPO_ROOT):
        return _repository_files(resolved)

    return tuple(sorted(root.rglob(PYTHON_GLOB)))


@cache
def _repository_source(path: Path) -> str:
    """
    The text of a file inside the repository, read once

    Args:
        path (Path): An absolute path inside the repository

    Returns:
        str: Its text
    """
    return path.read_text(encoding=SOURCE_ENCODING)


def source_of(path: Path) -> str:
    """
    The text of a file - read once for a repository file, every time for any other

    Args:
        path (Path): The file

    Returns:
        str: Its text
    """
    resolved: Path = path.resolve()

    if resolved.is_relative_to(REPO_ROOT):
        return _repository_source(resolved)

    return path.read_text(encoding=SOURCE_ENCODING)


@cache
def parse_source(source: str) -> ast.Module:
    """
    The module tree of a source text, parsed once per text - shared by every caller, never to be changed

    Args:
        source (str): Python source

    Returns:
        ast.Module: Its tree
    """
    return ast.parse(source)


def files_containing(root: Path, word: str) -> list[Path]:
    """
    The Python files under a folder whose text contains a word - the cheap filter ahead of a parse

    Args:
        root (Path): The folder
        word (str): What a finding's source must contain

    Returns:
        list[Path]: The files that may hold a finding, sorted
    """
    return [path for path in python_files(root) if word in source_of(path)]
