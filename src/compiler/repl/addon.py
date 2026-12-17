"""Discovery of the optional symbolic add-on for frozen builds.

The add-on is a plain ``symbolic/`` directory holding SymPy, mpmath and a
small ``manifest.json``. It is never part of the PyInstaller bundle, so
the main binaries keep their size. Nothing here imports SymPy: the
manifest is validated first, and only then does the lazy import in
:mod:`compiler.repl.symbolic` add the directory to ``sys.path``.

Search order (frozen builds only):

1. ``EASYMATH_SYMBOLIC_PATH`` (portable installs and tests),
2. ``<dir of the executable>/symbolic`` (the Windows installer),
3. the platform's usual install location (see :func:`candidates`).

Source installs (pip/uv) never touch this module's discovery; they use
the ``[symbolic]`` extra as before.
"""

from __future__ import annotations

import json
import os
import sys

#: Manifest layout this build understands.
ADDON_FORMAT_VERSION = 1

MANIFEST_NAME = 'manifest.json'
ADDON_DIR_NAME = 'symbolic'
ENV_VAR = 'EASYMATH_SYMBOLIC_PATH'

INSTALL_COMPONENT = 'Symbolic engine (SymPy)'


class AddonProblem(Exception):
    """A missing or incompatible add-on, with an actionable hint."""

    def __init__(self, message, hint):
        super().__init__(message)
        self.hint = hint


def is_frozen():
    """True inside a PyInstaller build."""
    return bool(getattr(sys, 'frozen', False))


def python_minor():
    """The interpreter's ``major.minor`` (``3.12``)."""
    return f'{sys.version_info.major}.{sys.version_info.minor}'


def app_version():
    """The running Easy Math version, or ``unknown`` if it cannot be read."""
    try:
        from ..update import get_current_version
        return get_current_version()
    except Exception:  # pragma: no cover - defensive
        return 'unknown'


def candidates(executable=None, platform=None, environ=None):
    """Add-on directories to try, in priority order (deduplicated).

    *executable*, *platform* and *environ* are injectable for tests.
    """
    executable = executable or sys.executable
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    exe_dir = os.path.dirname(os.path.abspath(executable))
    paths = []
    from_env = environ.get(ENV_VAR)
    if from_env:
        paths.append(from_env)
    paths.append(os.path.join(exe_dir, ADDON_DIR_NAME))
    if platform.startswith('win'):
        program_files = (environ.get('PROGRAMFILES')
                         or environ.get('ProgramFiles'))
        if program_files:
            paths.append(os.path.join(
                program_files, 'EasyMathLang', ADDON_DIR_NAME))
    elif platform == 'darwin':
        paths.append(os.path.join(
            exe_dir, '..', 'Resources', ADDON_DIR_NAME))
        paths.append(os.path.expanduser(
            '~/Library/Application Support/easy-math-lang/symbolic'))
    else:
        paths.extend([
            '/usr/lib/easy-math-lang/symbolic',
            '/usr/local/lib/easy-math-lang/symbolic',
            '/opt/easy-math-lang/symbolic',
        ])
    seen = set()
    result = []
    for path in paths:
        normalized = os.path.normpath(os.path.expanduser(path))
        if normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result


def find(addon_candidates=None):
    """The first existing add-on directory, or ``None``."""
    if addon_candidates is None:
        addon_candidates = candidates()
    for path in addon_candidates:
        if os.path.isdir(path):
            return path
    return None


def read_manifest(addon_dir):
    """Return ``(manifest, problems)`` for *addon_dir*.

    *manifest* is a dict when the JSON file is readable and an object;
    *problems* is a list of plain-language issues (empty on success).
    """
    path = os.path.join(addon_dir, MANIFEST_NAME)
    try:
        with open(path, 'r', encoding='utf-8') as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return None, [f'{MANIFEST_NAME} is missing']
    except (OSError, ValueError) as exc:
        return None, [f'{MANIFEST_NAME} cannot be read: {exc}']
    if not isinstance(data, dict):
        return None, [f'{MANIFEST_NAME} must contain a JSON object']
    return data, []


def validate_manifest(manifest, *, python_version=None, ezmath_version=None):
    """List everything in *manifest* that does not match this build."""
    python_version = python_version or python_minor()
    ezmath_version = ezmath_version or app_version()
    problems = []

    fmt = manifest.get('format')
    if fmt is None:
        problems.append('the add-on format version is missing')
    elif fmt != ADDON_FORMAT_VERSION:
        problems.append(
            f'add-on format {fmt} is not supported '
            f'(this build supports {ADDON_FORMAT_VERSION})')

    addon_python = manifest.get('python')
    if not addon_python:
        problems.append('the add-on Python version is missing')
    elif str(addon_python) != python_version:
        problems.append(
            f'Python mismatch: the add-on was built for '
            f'{addon_python}, this app uses {python_version}')

    addon_ezmath = manifest.get('ezmath')
    if not addon_ezmath:
        problems.append('the add-on easy-math-lang version is missing')
    elif str(addon_ezmath) != ezmath_version:
        problems.append(
            f'version mismatch: the add-on was built for '
            f'easy-math-lang {addon_ezmath}, this app is {ezmath_version}')

    for key, label in (('sympy', 'SymPy'), ('mpmath', 'mpmath')):
        if not manifest.get(key):
            problems.append(f'the add-on {label} version is missing')
    return problems


def inspect(addon_dir, *, python_version=None, ezmath_version=None):
    """Return ``(manifest, problems)`` after validating *addon_dir*."""
    manifest, problems = read_manifest(addon_dir)
    if manifest is not None:
        problems.extend(validate_manifest(
            manifest, python_version=python_version,
            ezmath_version=ezmath_version))
    return manifest, problems


def activate(addon_candidates=None, *, python_version=None,
             ezmath_version=None):
    """Return a validated add-on directory to put on ``sys.path``.

    Raises :class:`AddonProblem` with a context-specific message when the
    add-on is missing or does not match this build.
    """
    path = find(addon_candidates)
    if path is None:
        raise AddonProblem(
            'the symbolic engine is not installed',
            f'Re-run the Easy Math installer and tick '
            f'"{INSTALL_COMPONENT}". Portable installs can set {ENV_VAR} '
            f'to the add-on directory.')
    _manifest, problems = inspect(
        path, python_version=python_version, ezmath_version=ezmath_version)
    if problems:
        details = '\n'.join(f'- {problem}' for problem in problems)
        raise AddonProblem(
            f'the symbolic engine at {path} is incompatible',
            f'{details}\nReinstall the "{INSTALL_COMPONENT}" component.')
    return path
