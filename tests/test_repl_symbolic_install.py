"""Tests for the source-checkout SymPy auto-install in ``compiler.repl``.

Every test mocks the SymPy import and ``subprocess.run``; nothing is
installed and no network is touched.
"""

import io
import os
import sys
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from compiler.repl import addon, symbolic
from compiler.repl.shell import ReplShell
from compiler.repl.state import ReplSession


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


def make_shell():
    """A headless shell plus its captured stdout/stderr."""
    out, err = io.StringIO(), io.StringIO()
    shell = ReplShell(
        ReplSession(), stdin=io.StringIO(''), stdout=out, stderr=err,
        use_prompt_toolkit=False)
    return shell, out, err


def input_from(answers, prompts=None):
    """A ``builtins.input`` replacement that pops *answers* in order.

    An answer that is an exception instance is raised (to simulate
    Ctrl-C / Ctrl-D).
    """
    answers = list(answers)

    def fake_input(prompt=''):
        if prompts is not None:
            prompts.append(prompt)
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return fake_input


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


def test_prompt_answers_yes_no_and_default(monkeypatch):
    for answer, expected in (('', True), ('y', True), ('yes', True),
                             ('n', False), ('no', False)):
        monkeypatch.setattr('builtins.input', lambda prompt='', a=answer: a)
        assert symbolic._ask_install() is expected


def test_prompt_reasks_on_anything_else(monkeypatch):
    prompts = []
    monkeypatch.setattr(
        'builtins.input', input_from(['maybe', 'what?', 'y'], prompts))
    assert symbolic._ask_install() is True
    assert len(prompts) == 3


@pytest.mark.parametrize('interrupt', [KeyboardInterrupt(), EOFError()])
def test_prompt_cancel_raises_install_cancelled(monkeypatch, interrupt):
    monkeypatch.setattr('builtins.input', input_from([interrupt]))
    with pytest.raises(symbolic.InstallCancelled):
        symbolic._ask_install()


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
    command = symbolic.install_command()
    assert command[:5] == ['uv', 'pip', 'install', '--python', sys.executable]
    assert command[5:] == list(symbolic.INSTALL_PINS)


def test_manual_command_works_without_pip(monkeypatch):
    monkeypatch.setattr(symbolic, '_has_pip', lambda: False)
    monkeypatch.setattr(symbolic.shutil, 'which', lambda name: None)
    assert symbolic.install_command() is None
    manual = symbolic.manual_install_command()
    # uv targets this interpreter explicitly, and pip is the alternative.
    assert 'uv pip install --python' in manual
    assert sys.executable in manual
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

    # The failure is cached: the user is not asked again in this session,
    # and the next attempt explains how to ask again.
    with pytest.raises(symbolic.SymbolicUnavailable) as cached:
        symbolic.load_sympy()
    assert asked == [True]
    assert symbolic.DECLINED_HINT in cached.value.hint
    assert ':install-symbolic' in cached.value.hint


def test_cancelled_prompt_is_not_cached(monkeypatch):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'prompt')
    answers = [symbolic.InstallCancelled(), False]

    def ask():
        answer = answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(symbolic, '_ask_install', ask)
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)

    with pytest.raises(symbolic.InstallCancelled):
        symbolic.load_sympy()
    assert symbolic._failed is False
    assert symbolic._failure is None

    # The next attempt asks again; an explicit no is then cached.
    with pytest.raises(symbolic.SymbolicUnavailable):
        symbolic.load_sympy()
    assert symbolic._failed is True
    assert symbolic._declined is True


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
# Shell behavior: cancel vs decline
# ----------------------------------------------------------------------


@pytest.mark.parametrize('interrupt', [KeyboardInterrupt(), EOFError()])
def test_shell_cancel_prints_cancelled_and_does_not_cache(
        monkeypatch, interrupt):
    monkeypatch.setattr(symbolic, '_import_sympy', failing_import())
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'prompt')
    monkeypatch.setattr(symbolic.subprocess, 'run', never_run)
    prompts = []
    monkeypatch.setattr(
        'builtins.input', input_from([interrupt, 'n'], prompts))
    shell, out, err = make_shell()

    shell.handle_text('x + 1')
    assert 'Cancelled.' in out.getvalue()
    assert 'SymbolicError' not in err.getvalue()
    assert symbolic._failed is False

    # The next symbolic attempt asks again; an explicit no is cached.
    shell.handle_text('x + 1')
    assert len(prompts) == 2
    assert symbolic._declined is True


def test_install_symbolic_meta_command_clears_a_decline(monkeypatch):
    engine = SimpleNamespace(name='fake-sympy')
    results = [ImportError('No module named sympy'),
               ImportError('No module named sympy'), engine]

    def fake_import():
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(symbolic, '_import_sympy', fake_import)
    monkeypatch.setattr(symbolic, 'install_decision', lambda *a, **k: 'prompt')
    monkeypatch.setattr(symbolic, '_has_pip', lambda: True)
    runner, calls = fake_runner()
    monkeypatch.setattr(symbolic.subprocess, 'run', runner)
    prompts = []
    monkeypatch.setattr('builtins.input', input_from(['n', ''], prompts))
    shell, out, _err = make_shell()

    shell.handle_text('x + 1')
    assert symbolic._declined is True

    shell.handle_text(':install-symbolic')
    assert len(prompts) == 2
    assert len(calls) == 1
    assert 'SymPy is ready.' in out.getvalue()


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
