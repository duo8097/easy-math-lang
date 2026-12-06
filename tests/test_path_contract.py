"""Path and packaging contract checks for the repository layout.

These tests are read-only. They assert that source and data paths referenced
by CI, the PyInstaller flag source, and ``pyproject.toml`` still exist, and
that every module the frozen build must include can be imported. A move that
forgets a workflow, the build script, or a bundled data path fails here before
the packaging jobs do.

The workflow check intentionally covers source paths only. Build outputs such
as ``dist/``, ``build/``, ``bundle/``, and ``release-files/`` are created by
CI and are not expected to exist in a checkout.
"""

from __future__ import annotations

import ast
import importlib
import os
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
WORKFLOWS = sorted((ROOT / '.github' / 'workflows').glob('*.yml'))
BUILD_SCRIPT = ROOT / 'scripts' / 'build_binaries.py'

SOURCE_ROOTS = (
    'src/',
    'scripts/',
    'tests/',
    'docs/',
    'examples/',
    'installer/',
    'icons/',
    'vendor/',
    'site/',
)

ROOT_FILE_NAMES = (
    'README.md',
    'CHANGELOG.md',
    'CONTRIBUTING.md',
    'AGENTS.md',
    'SECURITY.md',
    'CODE_OF_CONDUCT.md',
    'THIRD_PARTY_LICENSES',
    'pyproject.toml',
    'uv.lock',
    '.python-version',
    'rule.txt',
    'vercel.json',
)

# CI writes these paths; they are not source inputs.
IGNORED_WORKFLOW_PREFIXES = (
    'installer/Output/',
    'build/',
    'dist/',
    'bundle/',
    'release-files/',
    '.build/',
)

_PATH_TOKEN_RE = re.compile(
    r'(?<![\w./-])('
    r'(?:src|scripts|tests|docs|examples|installer|icons|vendor|site)/'
    r'[A-Za-z0-9_./<>{}*$-]+'
    r'|(?:README|CHANGELOG|CONTRIBUTING|AGENTS|SECURITY|CODE_OF_CONDUCT)\.md'
    r'|THIRD_PARTY_LICENSES|pyproject\.toml|uv\.lock|\.python-version|rule\.txt'
    r'|vercel\.json'
    r')'
)

# The frozen build's bundled data. Keep in sync with the --add-data calls in
# scripts/build_binaries.py.
BUNDLED_SOURCE_PATHS = (
    SRC / 'editor' / 'assets' / 'draw_previews',
    SRC / 'editor' / 'locales',
    SRC / 'editor' / 'assets' / 'icons',
    SRC / 'editor' / 'assets' / 'ezmath-256.png',
    SRC / 'compiler' / 'commands.toml',
    ROOT / 'vendor' / 'typst-packages',
    ROOT / 'scripts' / 'pyinstaller_hooks',
)


def _strip_token(token: str) -> str:
    """Drop prose punctuation that follows a path in workflow text."""
    return token.rstrip('.,;:)]')


def _workflow_source_paths() -> set[str]:
    """Return repo-relative source paths mentioned by workflow files."""
    paths: set[str] = set()
    for workflow in WORKFLOWS:
        text = workflow.read_text(encoding='utf-8')
        for match in _PATH_TOKEN_RE.finditer(text):
            token = _strip_token(match.group(1))
            if not token:
                continue
            # Globs and expression fragments are patterns, not files.
            if any(char in token for char in '*?{}<>$'):
                continue
            if token.startswith(IGNORED_WORKFLOW_PREFIXES):
                continue
            paths.add(token)
    return paths


def _assigned_literal(tree: ast.Module, name: str):
    """Return the literal value assigned to a top-level ``name``."""
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == name:
                return ast.literal_eval(node.value)
    raise AssertionError(f'{BUILD_SCRIPT}: no top-level assignment for {name}')


def _eval_path_expression(node: ast.AST) -> str | None:
    """Constant-fold ``ROOT / 'src' / 'compiler'`` style expressions."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id == 'ROOT':
        return str(ROOT)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        left = _eval_path_expression(node.left)
        right = _eval_path_expression(node.right)
        if left is None or right is None:
            return None
        return os.path.join(left, right)
    return None


def _build_script_paths() -> dict[str, Path]:
    """Return the path-valued build constants from scripts/build_binaries.py."""
    tree = ast.parse(BUILD_SCRIPT.read_text(encoding='utf-8'), str(BUILD_SCRIPT))
    names = ('VENDOR_TYPST_PACKAGES', 'WINDOWS_ICON', 'MACOS_ICON', 'DIST', 'STAGING')
    found: dict[str, Path] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in names:
                value = _eval_path_expression(node.value)
                if value is not None:
                    found[target.id] = Path(value)
    missing = set(names) - set(found)
    assert not missing, f'{BUILD_SCRIPT}: cannot resolve {sorted(missing)}'
    return found


def _import_module(name: str):
    """Import *name* with the source tree on ``sys.path``."""
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))
    return importlib.import_module(name)


def test_workflow_source_paths_exist():
    """Every source path named by a workflow must exist in the checkout."""
    paths = _workflow_source_paths()
    assert paths, 'no source paths found in workflow files'
    missing = sorted(path for path in paths if not (ROOT / path).exists())
    assert not missing, f'workflow source paths missing: {missing}'


def test_pyproject_packaging_paths_exist():
    """Readme, wheel packages, and force-include sources must exist."""
    with open(ROOT / 'pyproject.toml', 'rb') as handle:
        data = tomllib.load(handle)

    readme = ROOT / data['project']['readme']
    assert readme.is_file(), f'project.readme is missing: {readme}'

    wheel = data['tool']['hatch']['build']['targets']['wheel']
    for package in wheel['packages']:
        assert (ROOT / package).is_dir(), f'wheel package is missing: {package}'

    for source in wheel.get('force-include', {}):
        assert (ROOT / source).exists(), f'force-include source is missing: {source}'


def test_pyproject_entry_points_are_importable():
    """Every console script must resolve to an importable module and attribute."""
    with open(ROOT / 'pyproject.toml', 'rb') as handle:
        data = tomllib.load(handle)

    scripts = data['project']['scripts']
    assert scripts, 'pyproject.toml declares no console scripts'
    for command, target in scripts.items():
        module_name, _, attribute = target.partition(':')
        assert attribute, f'{command}: expected module:attribute, got {target!r}'
        module = _import_module(module_name)
        assert hasattr(module, attribute), (
            f'{command}: {module_name} has no attribute {attribute!r}')


def test_build_script_entry_points_are_importable():
    """The PyInstaller entry points must resolve to importable modules."""
    tree = ast.parse(BUILD_SCRIPT.read_text(encoding='utf-8'), str(BUILD_SCRIPT))
    entries = _assigned_literal(tree, 'ENTRIES')
    assert entries, 'build_binaries.py declares no PyInstaller entries'
    for binary, import_line in entries.items():
        match = re.fullmatch(r'from\s+([\w.]+)\s+import\s+(\w+)', import_line.strip())
        assert match, f'{binary}: unexpected entry import line {import_line!r}'
        module_name, attribute = match.groups()
        module = _import_module(module_name)
        assert hasattr(module, attribute), (
            f'{binary}: {module_name} has no attribute {attribute!r}')


def test_build_script_hidden_imports_are_importable():
    """Every PyInstaller hidden import must be importable."""
    tree = ast.parse(BUILD_SCRIPT.read_text(encoding='utf-8'), str(BUILD_SCRIPT))
    hidden = _assigned_literal(tree, 'EDITOR_HIDDEN')
    assert hidden, 'build_binaries.py declares no hidden imports'
    for module_name in hidden:
        module = _import_module(module_name)
        assert module.__name__ == module_name


def test_lazy_editor_modules_are_hidden_imports():
    """Modules reached only through lazy imports must stay in EDITOR_HIDDEN."""
    tree = ast.parse(BUILD_SCRIPT.read_text(encoding='utf-8'), str(BUILD_SCRIPT))
    hidden = set(_assigned_literal(tree, 'EDITOR_HIDDEN'))

    # editor/__init__.py resolves these through module __getattr__.
    lazy_modules = {'editor.app', 'editor.editor_widget', 'editor.lsp_client',
                    'editor.main_window'}
    # main_window imports these only when the *draw gallery is opened.
    lazy_modules.update({'editor.draw_gallery', 'editor.draw_template'})

    missing = sorted(lazy_modules - hidden)
    assert not missing, f'lazy editor modules missing from EDITOR_HIDDEN: {missing}'


def test_build_script_source_paths_exist():
    """The bundled data and icon sources named by the build script must exist."""
    paths = _build_script_paths()
    for name, path in paths.items():
        if name in ('DIST', 'STAGING'):
            continue
        assert path.exists(), f'build script path {name} is missing: {path}'

    missing = [str(path) for path in BUNDLED_SOURCE_PATHS if not path.exists()]
    assert not missing, f'bundled source paths missing: {missing}'

    hooks = ROOT / 'scripts' / 'pyinstaller_hooks'
    assert hooks.is_dir(), f'PyInstaller hooks directory is missing: {hooks}'


def test_workflow_spec_location_is_still_generated_under_build():
    """The generated spec must stay in the ignored build tree, not the repo root."""
    tree = ast.parse(BUILD_SCRIPT.read_text(encoding='utf-8'), str(BUILD_SCRIPT))
    text = BUILD_SCRIPT.read_text(encoding='utf-8')
    assert '"--specpath"' in text or "'--specpath'" in text
    assert 'ROOT / "build" / "entrypoints"' in text or "ROOT / 'build' / 'entrypoints'" in text
    assert not list(ROOT.glob('*.spec')), 'tracked-style .spec files must stay out of the repo root'
    assert isinstance(tree, ast.Module)
