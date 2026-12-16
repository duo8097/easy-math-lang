"""prompt_toolkit integration tests for the REPL prompt.

These would have caught the ``ValueError: Wrong color format 'word'``
crash: every fragment style must be a valid prompt_toolkit style string.
"""

import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

import pytest

pytest.importorskip('prompt_toolkit')

from prompt_toolkit import print_formatted_text  # noqa: E402
from prompt_toolkit.completion import WordCompleter  # noqa: E402
from prompt_toolkit.document import Document  # noqa: E402
from prompt_toolkit.formatted_text import FormattedText  # noqa: E402
from prompt_toolkit.input import create_pipe_input  # noqa: E402
from prompt_toolkit.output import DummyOutput  # noqa: E402
from prompt_toolkit.shortcuts import PromptSession  # noqa: E402
from prompt_toolkit.completion import CompleteEvent  # noqa: E402

from compiler.repl import ReplSession, ReplShell  # noqa: E402
from compiler.repl import shell as shell_module  # noqa: E402

WIDE_INPUTS = [
    '',
    '   ',
    '1 + 2',
    '3.14 * 2',
    '*frac(1; 2)',
    '*unknown(',
    '*vec(1; 2; 3)',
    ':mode numeric',
    ':quit',
    '"unclosed string',
    "'single quoted'",
    'x^2 + sin(pi)',
    'f(x) = x^2 + 1',
    'a = 5',
    '(1 +',
    '[1, 2',
    '{1, 2}',
    '1 // comment',
    '\\frac{1}{2}',
    'héllo → π',
    '@#$%^&',
    '1 + 2 // trailing comment',
    '---',
    '0.5e-3',
]


def all_fragments():
    fragments = []
    for text in WIDE_INPUTS:
        fragments.extend(shell_module._highlight(text))
    return fragments


def test_lexer_only_emits_declared_style_classes():
    for style, _text in all_fragments():
        if style == '':
            continue
        assert style.startswith('class:'), style
        assert style[len('class:'):] in shell_module.REPL_STYLE_CLASSES, style


def test_every_fragment_is_accepted_by_prompt_toolkit():
    style = shell_module.repl_style()
    fragments = all_fragments()
    # Direct style lookup: the exact call that raised before the fix.
    for style_str, _text in fragments:
        style.get_attrs_for_style_str(style_str)
    # And a real render pass into DummyOutput.
    print_formatted_text(
        FormattedText(fragments), output=DummyOutput(), style=style)


def test_no_color_disables_the_style(monkeypatch):
    monkeypatch.setenv('NO_COLOR', '1')
    style = shell_module.repl_style()
    for style_str, _text in all_fragments():
        style.get_attrs_for_style_str(style_str)


def test_lexer_keeps_text_intact_and_never_raises():
    lexer = shell_module._make_lexer()
    assert lexer is not None
    for text in WIDE_INPUTS:
        document = Document(text)
        get_line = lexer.lex_document(document)
        fragments = get_line(0)
        assert ''.join(fragment for _style, fragment in fragments) == text


def test_lexer_failure_falls_back_to_plain_text(monkeypatch):
    def broken(_text):
        raise ValueError("Wrong color format 'word'")

    monkeypatch.setattr(shell_module, '_highlight', broken)
    lexer = shell_module._make_lexer()
    fragments = lexer.lex_document(Document('1 + 2'))(0)
    assert fragments == [('', '1 + 2')]


def test_completer_failure_falls_back_to_no_suggestions(monkeypatch):
    completer = shell_module._make_completer(['frac', 'sqrt'])
    assert completer is not None

    def broken(self, document, complete_event):
        raise RuntimeError('completion exploded')
        yield  # pragma: no cover - keeps this a generator

    monkeypatch.setattr(WordCompleter, 'get_completions', broken)
    suggestions = list(completer.get_completions(
        Document('fr'), CompleteEvent()))
    assert suggestions == []


class _BrokenPromptSession:
    def __init__(self):
        self.calls = 0

    def prompt(self, *_args, **_kwargs):
        self.calls += 1
        raise ValueError("Wrong color format 'word'")


def test_broken_prompt_session_falls_back_to_plain_input():
    out, err = io.StringIO(), io.StringIO()
    broken = _BrokenPromptSession()
    shell = ReplShell(
        ReplSession(), stdin=io.StringIO('1 + 1\n2 + 2\n:quit\n'),
        stdout=out, stderr=err, use_prompt_toolkit=False,
        prompt_session=broken)
    assert shell.run() == 0
    text = out.getvalue()
    assert '2' in text
    assert '4' in text
    assert text.count('note: prompt_toolkit keeps failing') == 1
    assert broken.calls == 2
    assert err.getvalue() == ''


def test_pipe_input_end_to_end_session():
    out, err = io.StringIO(), io.StringIO()
    with create_pipe_input() as pipe:
        pipe.send_text('1 + 2\n')
        pipe.send_text('1 +\n')
        pipe.send_text('(1 +\n2)\n')
        pipe.send_text(':quit\n')
        prompt_session = PromptSession(
            input=pipe, output=DummyOutput(),
            style=shell_module.repl_style(),
            lexer=shell_module._make_lexer(),
            completer=shell_module._make_completer(['frac', 'sqrt']))
        shell = ReplShell(
            ReplSession(), stdin=io.StringIO(''), stdout=out,
            stderr=err, use_prompt_toolkit=False,
            prompt_session=prompt_session)
        assert shell.run() == 0
    assert '3' in out.getvalue()
    assert '[Error] Line 1' in err.getvalue()
    assert 'SyntaxError' in err.getvalue()


def test_pipe_input_history_and_completion_are_wired():
    from prompt_toolkit.completion import CompleteEvent
    from prompt_toolkit.document import Document
    from prompt_toolkit.history import InMemoryHistory

    history = InMemoryHistory()
    completer = shell_module._make_completer(['sqrt', 'frac'])
    suggestions = [item.text for item in completer.get_completions(
        Document('sq'), CompleteEvent())]
    assert suggestions == ['sqrt']

    out, err = io.StringIO(), io.StringIO()
    with create_pipe_input() as pipe:
        pipe.send_text('1 + 1\n')
        pipe.send_text(':quit\n')
        prompt_session = PromptSession(
            input=pipe, output=DummyOutput(),
            style=shell_module.repl_style(),
            lexer=shell_module._make_lexer(),
            completer=completer, history=history)
        shell = ReplShell(
            ReplSession(), stdin=io.StringIO(''), stdout=out,
            stderr=err, use_prompt_toolkit=False,
            prompt_session=prompt_session)
        assert shell.run() == 0
    assert '2' in out.getvalue()
    assert err.getvalue() == ''


def test_broken_highlighting_keeps_pipe_session_alive(monkeypatch):
    def broken(_text):
        raise ValueError("Wrong color format 'word'")

    monkeypatch.setattr(shell_module, '_highlight', broken)
    out, err = io.StringIO(), io.StringIO()
    with create_pipe_input() as pipe:
        pipe.send_text('1 + 1\n')
        pipe.send_text(':quit\n')
        prompt_session = PromptSession(
            input=pipe, output=DummyOutput(),
            style=shell_module.repl_style(),
            lexer=shell_module._make_lexer())
        shell = ReplShell(
            ReplSession(), stdin=io.StringIO(''), stdout=out,
            stderr=err, use_prompt_toolkit=False,
            prompt_session=prompt_session)
        assert shell.run() == 0
    assert '2' in out.getvalue()
    assert err.getvalue() == ''


def test_pipe_input_ctrl_c_and_ctrl_d():
    out, err = io.StringIO(), io.StringIO()
    with create_pipe_input() as pipe:
        pipe.send_text('\x03')      # Ctrl-C cancels the line
        pipe.send_text('2 + 2\n')
        pipe.send_text('\x04')      # Ctrl-D exits
        prompt_session = PromptSession(
            input=pipe, output=DummyOutput(),
            style=shell_module.repl_style(),
            lexer=shell_module._make_lexer())
        shell = ReplShell(
            ReplSession(), stdin=io.StringIO(''), stdout=out,
            stderr=err, use_prompt_toolkit=False,
            prompt_session=prompt_session)
        assert shell.run() == 0
    text = out.getvalue()
    assert '^C' in text
    assert '4' in text
    assert err.getvalue() == ''
