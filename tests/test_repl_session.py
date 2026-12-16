"""Scripted-session tests for the interactive REPL shell."""

import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

from compiler.repl import ReplSession, ReplShell, evaluate_text


def run_session(text, session=None):
    out, err = io.StringIO(), io.StringIO()
    shell = ReplShell(
        session or ReplSession(), stdin=io.StringIO(text), stdout=out,
        stderr=err, use_prompt_toolkit=False)
    code = shell.run()
    return code, out.getvalue(), err.getvalue()


def test_scripted_session_outputs_results_and_prompts():
    code, out, err = run_session('1 + 2\n3 * 4\n:quit\n')
    assert code == 0
    assert out.count('>>> ') == 3
    assert '3' in out
    assert '12' in out
    assert err == ''


def test_continuation_prompt_waits_for_closing_bracket():
    code, out, err = run_session('(1 +\n2)\n:quit\n')
    assert code == 0
    assert '>>> ' in out
    assert '... ' in out
    assert '3' in out
    assert err == ''


def test_bad_line_does_not_kill_the_session():
    code, out, err = run_session('1 +\n2 + 2\n:quit\n')
    assert code == 0
    assert '[Error] Line 1' in err
    assert 'SyntaxError' in err
    assert 'File "<repl>", line 1' in err
    assert '4' in out


def test_error_context_has_source_line_and_caret():
    code, out, err = run_session('1 / 0\n:quit\n')
    assert code == 0
    assert '[Error] Line 1' in err
    assert 'ZeroDivisionError' in err
    assert '1 / 0' in err
    assert '^' in err


def test_meta_commands():
    code, out, err = run_session(
        ':help\n'
        ':vars\n'
        'a = 5\n'
        ':vars\n'
        ':mode numeric\n'
        ':mode\n'
        ':reset\n'
        ':mode\n'
        ':quit\n')
    assert code == 0
    assert 'Meta commands' in out
    assert 'No variables or functions yet.' in out
    assert 'a = 5' in out
    assert 'Mode: numeric' in out
    assert 'Session reset.' in out
    assert 'Mode: auto' in out
    assert err == ''


def test_help_lists_every_command_and_function():
    from compiler.repl import catalog

    code, out, err = run_session(':help\n:quit\n')
    assert code == 0
    assert 'Numeric' in out
    assert 'Symbolic' in out
    assert 'Meta commands' in out
    for name in catalog.function_names():
        assert name in out
    for spec in ReplSession().registry.commands.values():
        if spec.eval is not None:
            assert f'*{spec.name}' in out
    assert err == ''


def test_help_for_one_name():
    code, out, err = run_session(
        ':help diff\n:help *frac\n:help :mode\n:quit\n')
    assert code == 0
    assert 'diff(...) - ' in out
    assert 'diff(x^3, x)' in out
    assert '*frac - ' in out
    assert 'usage:' in out
    assert ':mode - ' in out
    assert err == ''


def test_help_suggests_a_close_topic():
    code, out, err = run_session(':help sqr\n:quit\n')
    assert code == 0
    assert 'Did you mean' in err
    assert 'sqrt' in err


def test_tex_meta_command_uses_the_compiler():
    code, out, err = run_session(':tex 1/2\n:tex *frac(1;2)\n:quit\n')
    assert code == 0
    assert '$1/2$' in out
    assert '$frac(1, 2)$' in out
    assert err == ''


def test_mode_command_controls_evaluation():
    from compiler.repl import symbolic

    session = ReplSession(mode='symbolic')
    code, out, err = run_session('sqrt(2)\n:mode numeric\nsqrt(2)\n:quit\n',
                                session)
    assert code == 0
    if symbolic.is_available():
        assert 'sqrt(2)' in out
    else:
        # SymPy is an optional extra; without it the symbolic line reports how
        # to install the backend instead of evaluating.
        assert 'SymPy backend' in err
    assert '1.41421356237' in out


def test_load_ezmath_file(tmp_path):
    path = tmp_path / 'defs.ezmath'
    path.write_text('a = 5\nf(x) = x + a\n', encoding='utf-8')
    code, out, err = run_session(f':load {path}\nf(1)\n:quit\n')
    assert code == 0
    assert 'Loaded 2 line(s)' in out
    assert '6' in out
    assert err == ''


def test_load_toml_mod(tmp_path):
    path = tmp_path / 'mods.toml'
    path.write_text(
        '[[commands]]\n'
        'name = "double"\n'
        'args = 1\n'
        'typst = "$2 ({0})$"\n'
        'eval = "2 * ({0})"\n',
        encoding='utf-8')
    code, out, err = run_session(f':load {path}\n*double(21)\n:quit\n')
    assert code == 0
    assert 'Loaded 1 command(s)' in out
    assert '42' in out
    assert err == ''


def test_use_line_loads_a_mod(tmp_path):
    path = tmp_path / 'mods.toml'
    path.write_text(
        '[[commands]]\n'
        'name = "inc"\n'
        'args = 1\n'
        'typst = "$({0} + 1)$"\n'
        'eval = "({0}) + 1"\n',
        encoding='utf-8')
    code, out, err = run_session(f'*use("{path}")\n*inc(4)\n:quit\n')
    assert code == 0
    assert '5' in out
    assert err == ''


class _InterruptingInput(io.StringIO):
    """StringIO whose first readline raises KeyboardInterrupt."""

    def __init__(self, text):
        super().__init__(text)
        self.interrupted = False

    def readline(self, *args, **kwargs):
        if not self.interrupted:
            self.interrupted = True
            raise KeyboardInterrupt
        return super().readline(*args, **kwargs)


def test_ctrl_c_cancels_a_line_and_keeps_the_session():
    out, err = io.StringIO(), io.StringIO()
    shell = ReplShell(
        ReplSession(), stdin=_InterruptingInput('1 + 1\n:quit\n'),
        stdout=out, stderr=err, use_prompt_toolkit=False)
    assert shell.run() == 0
    text = out.getvalue()
    assert '^C' in text
    assert '2' in text
    assert err.getvalue() == ''


def test_ctrl_c_during_evaluation_keeps_the_session(monkeypatch):
    from compiler.repl import shell as shell_module

    original = shell_module.evaluate_text
    calls = {'count': 0}

    def flaky(*args, **kwargs):
        if calls['count'] == 0:
            calls['count'] += 1
            raise KeyboardInterrupt
        return original(*args, **kwargs)

    monkeypatch.setattr(shell_module, 'evaluate_text', flaky)
    code, out, err = run_session('1 + 1\n2 + 2\n:quit\n')
    assert code == 0
    assert '^C interrupted' in out
    assert '4' in out
    assert err == ''


def test_ctrl_c_interrupts_a_real_long_computation():
    import _thread
    import threading

    pytest.importorskip('sympy')
    session = ReplSession(mode='symbolic')
    evaluate_text(session, 'a = 5')
    evaluate_text(session, 'f(t) = t + 1')
    evaluate_text(session, '2 + 3')
    assert session.ans == 5

    done = threading.Event()

    def interrupt():
        if not done.wait(0.1):
            _thread.interrupt_main()

    thread = threading.Thread(target=interrupt, daemon=True)
    thread.start()
    out, err = io.StringIO(), io.StringIO()
    shell = ReplShell(
        session, stdin=io.StringIO(''), stdout=out, stderr=err,
        use_prompt_toolkit=False)
    try:
        # This expansion takes seconds; the interrupt lands mid-computation.
        shell.handle_text('expand((x + y + z + w)^35)')
    finally:
        done.set()
        thread.join(timeout=1)

    assert '^C interrupted' in out.getvalue()
    assert session.variables['a'] == 5
    assert session.ans == 5
    assert 'f' in session.functions
    assert evaluate_text(session, 'a + 1').format() == '6'
    assert evaluate_text(session, 'f(1)').format() == '2'


def test_cli_help(capsys):
    from compiler.repl import shell

    assert shell.main(['--help']) == 0
    assert 'ezmath repl' in capsys.readouterr().out


def test_cli_scripted_stdin(monkeypatch, capsys):
    from compiler.repl import shell

    monkeypatch.setattr(sys, 'stdin', io.StringIO('1 + 2\n:quit\n'))
    assert shell.main(['--no-prompt', '--no-history']) == 0
    assert '3' in capsys.readouterr().out


def test_pipeline_dispatches_the_repl_subcommand(monkeypatch, capsys):
    from compiler import pipeline

    monkeypatch.setattr(sys, 'argv', ['ezmath', 'repl', '--help'])
    with pytest.raises(SystemExit) as info:
        pipeline.main()
    assert info.value.code == 0
    assert 'ezmath repl' in capsys.readouterr().out


@pytest.mark.parametrize('text,expected', [
    ('(1 +', True),
    ('(1 + 2)', False),
    ('*frac(1;\n2)', False),
    ('"(" + 1', False),
    ('1 // (comment', False),
    ('[1, 2', True),
])
def test_needs_continuation(text, expected):
    from compiler.repl.shell import needs_continuation

    assert needs_continuation(text) is expected


def test_highlight_tokens():
    from compiler.repl.shell import _highlight

    styles = {style for style, _text in _highlight('*frac(1; :mode)')}
    assert 'class:command' in styles
    assert 'class:meta' in styles
    assert 'class:number' in styles


def test_invalid_mode_is_reported():
    code, out, err = run_session(':mode nonsense\n:quit\n')
    assert code == 0
    assert 'MetaError' in err
    assert 'unknown mode' in err


def test_invalid_mode_suggests_a_close_name():
    code, out, err = run_session(':mode numerik\n:quit\n')
    assert code == 0
    assert 'MetaError' in err
    assert 'numeric' in err


def test_unknown_meta_command_suggests_a_close_name():
    code, out, err = run_session(':hep\n:quit\n')
    assert code == 0
    assert 'MetaError' in err
    assert 'Did you mean :help?' in err
