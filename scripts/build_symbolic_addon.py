#!/usr/bin/env python3
"""Build the optional symbolic add-on for frozen Easy Math builds.

The frozen CLI ships without SymPy. This script copies the pure-Python
``sympy`` and ``mpmath`` packages (the exact versions pinned in
``uv.lock``) into a self-contained directory together with a small
``manifest.json``. The Windows installer offers that directory as the
optional "Symbolic engine (SymPy)" component; the runtime validates the
manifest before adding it to ``sys.path`` (see
``compiler/repl/addon.py``).

Usage (from the repo root)::

    uv run --extra symbolic python scripts/build_symbolic_addon.py
    uv run --extra symbolic python scripts/build_symbolic_addon.py \
        --output dist/symbolic

The output defaults to ``dist/symbolic/``. Tests, documentation and
``__pycache__`` are stripped; the final size is printed.
"""

from __future__ import annotations

import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from compiler.repl.addon import ADDON_FORMAT_VERSION  # noqa: E402

PYPROJECT = ROOT / 'pyproject.toml'
LOCKFILE = ROOT / 'uv.lock'
PYTHON_VERSION_FILE = ROOT / '.python-version'
DEFAULT_OUTPUT = ROOT / 'dist' / 'symbolic'

# Snapshots of the add-on only need the importable packages.
IGNORE = shutil.ignore_patterns(
    '__pycache__', '*.pyc', '*.pyo', 'tests', 'testing', 'doc', 'docs',
    'benchmarks', '.mypy_cache', '.pytest_cache')

PACKAGES = ('sympy', 'mpmath')


def project_version():
    """The version declared in ``pyproject.toml`` (the single source)."""
    with open(PYPROJECT, 'rb') as handle:
        return tomllib.load(handle)['project']['version']


def locked_versions():
    """``{package: version}`` from ``uv.lock``."""
    with open(LOCKFILE, 'rb') as handle:
        data = tomllib.load(handle)
    return {entry['name']: entry['version']
            for entry in data.get('package', [])
            if 'name' in entry and 'version' in entry}


def python_minor():
    """The ``major.minor`` the add-on targets (``.python-version``)."""
    try:
        text = PYTHON_VERSION_FILE.read_text(encoding='utf-8').strip()
    except OSError:
        text = ''
    if text:
        parts = text.split('.')
        if len(parts) >= 2:
            return f'{parts[0]}.{parts[1]}'
    return f'{sys.version_info.major}.{sys.version_info.minor}'


def manifest():
    """The manifest this checkout would write (without building files)."""
    locked = locked_versions()
    missing = [name for name in PACKAGES if name not in locked]
    if missing:
        raise SystemExit(
            f'uv.lock has no version for: {", ".join(missing)} - '
            f'run "uv lock" first')
    return {
        'format': ADDON_FORMAT_VERSION,
        'python': python_minor(),
        'sympy': locked['sympy'],
        'mpmath': locked['mpmath'],
        'ezmath': project_version(),
    }


def _package_dir(name):
    """Import *name* and return its installed package directory."""
    module = importlib.import_module(name)
    return Path(module.__file__).resolve().parent, getattr(
        module, '__version__', '')


def _check_version(name, actual, expected):
    if actual != expected:
        raise SystemExit(
            f'{name} {actual or "?"} is installed, but uv.lock pins '
            f'{expected} - run "uv sync --extra symbolic" first')


def directory_size(path):
    """Total bytes and file count under *path*."""
    files = [item for item in Path(path).rglob('*') if item.is_file()]
    return sum(item.stat().st_size for item in files), len(files)


def _smoke_test(output):
    """Import the copied packages from *output* in a clean interpreter."""
    env = dict(os.environ)
    env['PYTHONPATH'] = str(output)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    script = ('import mpmath, sympy; '
              'print(sympy.__version__, mpmath.__version__)')
    result = subprocess.run(
        [sys.executable, '-S', '-c', script], cwd=str(output), env=env,
        capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise SystemExit(
            'the copied add-on cannot be imported:\n'
            + (result.stderr or result.stdout).strip())


def _clean_caches(path):
    """Remove bytecode caches the smoke import may have left behind."""
    root = Path(path)
    for cache in root.rglob('__pycache__'):
        shutil.rmtree(cache, ignore_errors=True)
    for bytecode in root.rglob('*.py[co]'):
        try:
            bytecode.unlink()
        except OSError:  # pragma: no cover - defensive
            pass


def build(output=DEFAULT_OUTPUT, *, quiet=False):
    """Create the add-on in *output*; return ``(bytes, files)``."""
    output = Path(output).resolve()
    expected = manifest()
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir(parents=True)
    for name in PACKAGES:
        source, actual = _package_dir(name)
        _check_version(name, actual, expected[name])
        shutil.copytree(source, output / name, ignore=IGNORE)
    with open(output / 'manifest.json', 'w', encoding='utf-8') as handle:
        json.dump(expected, handle, indent=2)
        handle.write('\n')
    _smoke_test(output)
    _clean_caches(output)
    size, count = directory_size(output)
    if not quiet:
        print(f'Built {output}')
        print(f'  sympy {expected["sympy"]}, mpmath {expected["mpmath"]}, '
              f'Python {expected["python"]}, '
              f'easy-math-lang {expected["ezmath"]}')
        print(f'  {count} files, {size} bytes ({size / (1024 * 1024):.2f} MiB)')
    return size, count


def main(argv=None):
    """Command-line entry point; returns an exit code."""
    parser = argparse.ArgumentParser(
        description='Build the optional symbolic add-on for frozen builds.')
    parser.add_argument(
        '--output', default=str(DEFAULT_OUTPUT),
        help='output directory (default: dist/symbolic)')
    parser.add_argument(
        '--quiet', action='store_true', help='only report failures')
    args = parser.parse_args(argv)
    build(args.output, quiet=args.quiet)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
