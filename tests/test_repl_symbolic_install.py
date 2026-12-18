"""Tests for the source-checkout SymPy auto-install in ``compiler.repl``.

Every test mocks the SymPy import and ``subprocess.run``; nothing is
installed and no network is touched.
"""

import os
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from compiler.repl import addon, symbolic


class FakeStream:
    """Minimal stdin/stdout stand-in with an ``isatty`` answer."""

    def __init__(self, tty):
        self.tty = tty

    def isatty(self):
        return self.tty


@pytest.fixture(autouse=True)
def fresh_cache():
    """Each test starts and ends with an empty import cache."""
    symbolic.reset_cache()
    yield
    symbolic.reset_cache()


def fake_runner(returncode=0, stdout='', stderr=''):
    """A ``subprocess.run`` replacement that records its calls."""
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(
            returncode=returncode, stdout=stdout, stderr=stderr)

    return run, calls


def never_run(command, **kwargs):  # pragma: no cover - assertion helper
    raise AssertionError(f'subprocess.run must not be called: {command}')


def failing_import(exc=None):
    """An ``_import_sympy`` replacement that always fails."""
    exc = exc or ImportError('No module named sympy')

    def do_import():
        raise exc

    return do_import


# ----------------------------------------------------------------------
# The prompt / environment decision
# ----------------------------------------------------------------------


def test_tty_prompts_by_default():
    assert symbolic.install_decision(
        environ={}, stdin=FakeStream(True), stdout=FakeStream(True)) == 'prompt'


def test_non_tty_skips():
    assert symbolic.install_decision(
        environ={}, stdin=FakeStream(False),
        stdout=FakeStream(True)) == 'skip'
    assert symbolic.install_decision(
        environ={}, stdin=FakeStream(True),
        stdout=FakeStream(False)) == 'skip'


def test_ci_skips_even_with_a_tty():
    assert symbolic.install_decision(
        environ={'CI': 'true'}, stdin=FakeStream(True),
        stdout=FakeStream(True)) == 'skip'


@pytest.mark.parametrize('value', ['1', 'true', 'YES', 'on'])
def test_env_var_on_installs_without_asking(value):
    assert symbolic.install_decision(
        environ={'EZMATH_AUTO_INSTALL': value},
        stdin=FakeStream(False), stdout=FakeStream(False)) == 'install'


@pytest.mark.parametrize('value', ['0', 'false', 'NO', 'off'])
def test_env_var_off_skips_even_with_a_tty(value):
    assert symbolic.install_decision(
        environ={'EZMATH_AUTO_INSTALL': value},
        stdin=FakeStream(True), stdout=FakeStream(True)) == 'skip'


def test_prompt_default_is_yes(monkeypatch):
    monkeypatch.setattr('builtins.input', lambda prompt='': '')
    assert symbolic._ask_install() is True
    monkeypatch.setattr('builtins.input', lambda prompt='': 'n')
    assert symbolic._ask_install() is False
    monkeypatch.setattr('builtins.input', lambda prompt='': 'yes')
    assert symbolic._ask_install() is True


# ----------------------------------------------------------------------
# The install command
# ----------------------------------------------------------------------


def test_install_command_prefers_pip(monkeypatch):
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)
    command = symbolic.install_command()
    assert command[:4] == [sys.executable, '-m', 'pip', 'install']
    assert command[4:] == list(symbolic.INSTALL_PINS)


def test_install_command_falls_back_to_uv(monkeypatch):
    monkeypatch.setattr(symbolic, '_has_pip', lambda: False)
    monkeypatch.setattr(
        symbolic.shutil, 'which', lambda name: 'C:/tools/uv.exe' if name == 'uv' else None)
    assert symbolic.install_command()[:3] == ['uv', 'pip', 'install']


def test_no_installer_still_prints_a_manual_pip_command(monkeypatch):
    monkeypatch.setattr(symbolic, '_has_pip', lambda: False)
    monkeypatch.setattr(symbolic.shutil, 'which', lambda name: None)
    assert symbolic.install_command() is None
    manual = symbolic.manual_install_command()
    assert '-m pip install' in manual
    assert 'sympy==1.14.0' in manual
    assert 'mpmath==1.3.0' in manual


def test_install_pins_match_the_addon_manifest_versions():
    """The source install must ship exactly what the add-on manifest does."""
    root = Path(__file__).resolve().parent.parent
    with open(root / 'uv.lock', 'rb') as handle:
        locked = {entry['name']: entry['version']
                  for entry in tomllib.load(handle)['package']}
    pins = dict(pin.split('==', 1) for pin in symbolic.INSTALL_PINS)
    assert pins['sympy'] == locked['sympy']
    assert pins['mpmath'] == locked['mpmath']


# ----------------------------------------------------------------------
# load_sympy behavior
# ----------------------------------------------------------------------


def test_prompt_yes_installs_then_imports_without_restart(monkeypatch):
    engine = SimpleNamespace(name='fake-sympy')
    results = [ImportError('No module named sympy'), engine]

    def fake_import():
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(symbolic, '_import_sympy', fake_import)
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'prompt')
    asked = []
    monkeypatch.setattr(
        symbolic, '_ask_install', lambda: asked.append(True) or True)
    runner, calls = fake_runner()
    monkeypatch.setattr(symbolic.subprocess, 'run', runner)
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)

    assert symbolic.load_sympy() is engine
    assert asked == [True]
    assert len(calls) == 1
    assert calls[0][0][-2:] == list(symbolic.INSTALL_PINS)
    # The result is cached: a second call neither imports nor installs.
    assert symbolic.load_sympy() is engine
    assert len(calls) == 1


def test_prompt_no_does_not_install_and_is_asked_only_once(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'prompt')
    asked = []
    monkeypatch.setattr(
        symbolic, '_ask_install', lambda: asked.append(True) or False)
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert 'sympy==1.14.0' in str(info.value)
    assert 'mpmath==1.3.0' in info.value.hint
    assert asked == [True]

    # The failure is cached: the user is not asked again in this session.
    with pytest.raises(symbolic.SymbolicUnavailable):
        symbolic.load_sympy()
    assert asked == [True]


def test_non_tty_skips_without_prompting_or_installing(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'skip')
    monkeypatch.setattr(
        symbolic, '_ask_install',
        lambda: pytest.fail('must not prompt without a TTY'))
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert 'sympy==1.14.0' in str(info.value)


def test_env_var_on_installs_without_asking(monkeypatch):
    engine = SimpleNamespace(name='fake-sympy')
    results = [ImportError('No module named sympy'), engine]

    def fake_import():
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(symbolic, '_import_sympy', fake_import)
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'install')
    monkeypatch.setattr(
        symbolic, '_ask_install',
        lambda: pytest.fail('must not ask when EZMATH_AUTO_INSTALL=1'))
    runner, calls = fake_runner()
    monkeypatch.setattr(symbolic.subprocess, 'run', runner)
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)

    assert symbolic.load_sympy() is engine
    assert len(calls) == 1


def test_env_var_off_skips_without_installing(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'skip')
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert 'sympy==1.14.0' in str(info.value)


def test_install_failure_is_readable_and_shows_the_manual_command(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'install')
    runner, _calls = fake_runner(
        returncode=1, stderr='ERROR: Could not find a version that satisfies')
    monkeypatch.setattr(symbolic.subprocess, 'run', runner)
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    message = str(info.value)
    assert 'could not install SymPy' in message
    assert 'Could not find a version' in message
    assert '-m pip install' in message
    assert 'sympy==1.14.0' in info.value.hint
    # The failure is a normal exception, never a raw subprocess traceback.
    assert info.value.__cause__ is None


def test_installer_crash_is_readable(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'install')

    def broken(command, **kwargs):
        raise OSError('uv is missing')

    monkeypatch.setattr(symbolic.subprocess, 'run', broken)
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert 'uv is missing' in str(info.value)
    assert 'sympy==1.14.0' in str(info.value)


def test_successful_install_but_failed_import_is_readable(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import(
        ImportError('cannot import name core')))
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'install')
    runner, _calls = fake_runner()
    monkeypatch.setattr(symbolic.subprocess, 'run', runner)
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert 'still cannot be imported' in str(info.value)
    assert 'cannot import name core' in str(info.value)


# ----------------------------------------------------------------------
# Frozen builds never install
# ----------------------------------------------------------------------


def test_frozen_missing_addon_points_at_the_installer(monkeypatch):
    monkeypatch.setattr(addon, 'is_frozen', lambda: True)

    def no_addon(*args, **kwargs):
        raise addon.AddonProblem(
            'the symbolic engine is not installed',
            f'Re-run the Easy Math installer and tick '
            f'"{addon.INSTALL_COMPONENT}".')

    monkeypatch.setattr(addon, 'activate', no_addon)
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert addon.INSTALL_COMPONENT in info.value.hint
    assert 'installer' in info.value.hint.lower()


def test_frozen_broken_addon_never_pip_installs(monkeypatch, tmp_path):
    monkeypatch.setattr(addon, 'is_frozen', lambda: True)
    monkeypatch.setattr(
        addon, 'activate', lambda *a, **k: str(tmp_path / 'symbolic'))
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)

    with pytest.raises(symbolic.SymbolicUnavailable) as info:
        symbolic.load_sympy()
    assert 'could not be loaded' in str(info.value)
    assert 'Reinstall' in info.value.hint
    assert addon.INSTALL_COMPONENT in info.value.hint
