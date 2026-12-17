"""Tests for the optional frozen symbolic add-on (discovery + manifest)."""

import importlib.util
import io
import json
import os
import sys
import tomllib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

from compiler.repl import addon, symbolic
from compiler.repl.evaluator import evaluate_text
from compiler.repl.shell import ReplShell
from compiler.repl.state import ReplSession


def good_manifest(**overrides):
    data = {
        'format': addon.ADDON_FORMAT_VERSION,
        'python': '3.12',
        'sympy': '1.14.0',
        'mpmath': '1.3.0',
        'ezmath': '8.0.4',
    }
    data.update(overrides)
    return data


def write_addon(path, manifest):
    path.mkdir(parents=True, exist_ok=True)
    (path / 'manifest.json').write_text(
        json.dumps(manifest), encoding='utf-8')
    return path


# ----------------------------------------------------------------------
# Discovery order
# ----------------------------------------------------------------------


def test_candidates_put_the_environment_variable_first(tmp_path):
    env = {'EASYMATH_SYMBOLIC_PATH': str(tmp_path / 'portable')}
    found = addon.candidates(
        executable=str(tmp_path / 'bin' / 'easy-math-lang.exe'),
        platform='win32', environ=env)
    assert found[0] == os.path.normpath(str(tmp_path / 'portable'))
    assert found[1] == os.path.normpath(
        str(tmp_path / 'bin' / 'symbolic'))


def test_candidates_include_platform_locations(tmp_path):
    executable = str(tmp_path / 'bin' / 'ezmath')
    linux = addon.candidates(executable=executable, platform='linux',
                             environ={})
    assert os.path.normpath('/usr/lib/easy-math-lang/symbolic') in linux

    windows = addon.candidates(
        executable=executable, platform='win32',
        environ={'PROGRAMFILES': r'C:\Program Files'})
    assert os.path.join(
        r'C:\Program Files', 'EasyMathLang', 'symbolic') in windows

    macos = addon.candidates(executable=executable, platform='darwin',
                            environ={})
    assert any('Application Support' in path for path in macos)


def test_find_uses_the_first_existing_directory(tmp_path):
    first = tmp_path / 'first'
    second = tmp_path / 'second'
    second.mkdir()
    assert addon.find([str(first), str(second)]) == str(second)
    first.mkdir()
    assert addon.find([str(first), str(second)]) == str(first)
    assert addon.find([str(tmp_path / 'missing')]) is None


# ----------------------------------------------------------------------
# Manifest validation
# ----------------------------------------------------------------------


def test_good_manifest_has_no_problems():
    assert addon.validate_manifest(
        good_manifest(), python_version='3.12',
        ezmath_version='8.0.4') == []


def test_wrong_python_minor_is_reported():
    problems = addon.validate_manifest(
        good_manifest(python='3.11'), python_version='3.12',
        ezmath_version='8.0.4')
    assert any('3.11' in item and '3.12' in item for item in problems)


def test_wrong_format_version_is_reported():
    problems = addon.validate_manifest(
        good_manifest(format=99), python_version='3.12',
        ezmath_version='8.0.4')
    assert any('format 99' in item for item in problems)
    assert any(str(addon.ADDON_FORMAT_VERSION) in item for item in problems)


def test_wrong_ezmath_version_is_reported():
    problems = addon.validate_manifest(
        good_manifest(ezmath='8.0.3'), python_version='3.12',
        ezmath_version='8.0.4')
    assert any('8.0.3' in item and '8.0.4' in item for item in problems)


def test_missing_manifest_is_reported(tmp_path):
    manifest, problems = addon.inspect(
        str(tmp_path), python_version='3.12', ezmath_version='8.0.4')
    assert manifest is None
    assert 'manifest.json is missing' in problems


def test_corrupt_manifest_is_reported(tmp_path):
    (tmp_path / 'manifest.json').write_text('{not json', encoding='utf-8')
    manifest, problems = addon.inspect(
        str(tmp_path), python_version='3.12', ezmath_version='8.0.4')
    assert manifest is None
    assert any('cannot be read' in item for item in problems)


def test_non_object_manifest_is_reported(tmp_path):
    (tmp_path / 'manifest.json').write_text('[]', encoding='utf-8')
    manifest, problems = addon.inspect(
        str(tmp_path), python_version='3.12', ezmath_version='8.0.4')
    assert manifest is None
    assert any('JSON object' in item for item in problems)


# ----------------------------------------------------------------------
# Context-specific errors
# ----------------------------------------------------------------------


def test_missing_addon_message_mentions_the_installer(tmp_path):
    with pytest.raises(addon.AddonProblem) as info:
        addon.activate([str(tmp_path / 'missing')],
                       python_version='3.12', ezmath_version='8.0.4')
    assert 'not installed' in str(info.value)
    assert 'Symbolic engine (SymPy)' in info.value.hint
    assert 'EASYMATH_SYMBOLIC_PATH' in info.value.hint


def test_incompatible_addon_message_shows_every_mismatch(tmp_path):
    path = write_addon(tmp_path / 'symbolic', good_manifest(
        format=2, python='3.11', ezmath='8.0.3'))
    with pytest.raises(addon.AddonProblem) as info:
        addon.activate([str(path)], python_version='3.12',
                       ezmath_version='8.0.4')
    assert 'incompatible' in str(info.value)
    hint = info.value.hint
    assert '3.11' in hint and '3.12' in hint
    assert 'format 2' in hint
    assert '8.0.3' in hint and '8.0.4' in hint
    assert 'Reinstall' in hint


def test_valid_addon_is_activated(tmp_path):
    path = write_addon(tmp_path / 'symbolic', good_manifest())
    assert addon.activate([str(path)], python_version='3.12',
                          ezmath_version='8.0.4') == str(path)


# ----------------------------------------------------------------------
# Runtime behavior
# ----------------------------------------------------------------------


def test_numeric_evaluation_does_not_touch_the_addon(monkeypatch, tmp_path):
    monkeypatch.setattr(addon, 'is_frozen', lambda: True)
    monkeypatch.setattr(
        addon, 'candidates', lambda *a, **k: [str(tmp_path / 'missing')])
    session = ReplSession(mode='numeric')
    assert evaluate_text(session, '1 + 2').format() == '3'


def test_frozen_symbolic_failure_keeps_the_session_alive(monkeypatch, tmp_path):
    monkeypatch.setattr(addon, 'is_frozen', lambda: True)
    monkeypatch.setattr(
        addon, 'candidates', lambda *a, **k: [str(tmp_path / 'missing')])
    symbolic.reset_cache()
    out, err = io.StringIO(), io.StringIO()
    session = ReplSession()
    shell = ReplShell(session, stdin=io.StringIO(''), stdout=out,
                      stderr=err, use_prompt_toolkit=False)
    try:
        shell.handle_text('diff(x^2, x)')
        shell.handle_text('1 + 1')
    finally:
        symbolic.reset_cache()
    assert 'Symbolic engine (SymPy)' in err.getvalue()
    assert '2' in out.getvalue()


# ----------------------------------------------------------------------
# The build script reads the single version source
# ----------------------------------------------------------------------


def _load_build_script():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    spec = importlib.util.spec_from_file_location(
        'build_symbolic_addon',
        os.path.join(root, 'scripts', 'build_symbolic_addon.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_manifest_uses_pyproject_and_lockfile():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    module = _load_build_script()
    data = module.manifest()
    with open(os.path.join(root, 'pyproject.toml'), 'rb') as handle:
        project_version = tomllib.load(handle)['project']['version']
    with open(os.path.join(root, 'uv.lock'), 'rb') as handle:
        locked = {entry['name']: entry['version']
                  for entry in tomllib.load(handle)['package']}
    assert data['ezmath'] == project_version
    assert data['sympy'] == locked['sympy']
    assert data['mpmath'] == locked['mpmath']
    with open(os.path.join(root, '.python-version'), encoding='utf-8') as handle:
        expected_python = '.'.join(handle.read().strip().split('.')[:2])
    assert data['python'] == expected_python
    assert data['format'] == addon.ADDON_FORMAT_VERSION


def test_build_strips_bytecode_caches(tmp_path):
    module = _load_build_script()
    package = tmp_path / 'sympy'
    cache = package / '__pycache__'
    cache.mkdir(parents=True)
    (cache / 'core.cpython-312.pyc').write_bytes(b'bytecode')
    (package / 'core.py').write_text('x = 1\n', encoding='utf-8')
    module._clean_caches(tmp_path)
    assert not cache.exists()
    assert (package / 'core.py').is_file()
