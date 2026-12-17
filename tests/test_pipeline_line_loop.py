"""Characterization tests for the compile_ezmath per-line loop.

These pin the loop's current behavior (including odd corners) before it
is split into ordered handlers. They assert on observable outcomes only
(generated Typst, diagnostics, return value), so a behavior-preserving
refactor keeps them green.
"""

import os
import sys

import pytest

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), '..', 'src')
)

from compiler import compile_ezmath
from compiler import pipeline as _pipeline


def compile_case(tmp_path, monkeypatch, capsys, text, *, raw=None):
    """Compile one source; return (ok, typ_content, stderr).

    *raw* writes exact bytes (for line-ending tests); otherwise *text*
    is written as UTF-8 without newline translation.
    """
    src = tmp_path / 'case.ezmath'
    if raw is not None:
        src.write_bytes(raw)
    else:
        src.write_text(text, encoding='utf-8', newline='')
    stub = type(
        '_TypstStub', (), {'compile': staticmethod(lambda *a, **k: None)}
    )()
    monkeypatch.setattr(_pipeline, 'typst', stub)
    ok = compile_ezmath(str(src), str(tmp_path / 'case.pdf'))
    typ_path = tmp_path / 'case.typ'
    typ = typ_path.read_text(encoding='utf-8') if typ_path.exists() else ''
    return ok, typ, capsys.readouterr().err


def test_unclosed_code_fence_is_not_an_error(tmp_path, monkeypatch, capsys):
    # An unclosed ``` just keeps the rest of the document literal; the
    # loop does not report it at EOF.
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '```\n*a* and $x$\n')
    assert ok is True
    assert '\\*a\\*' in typ
    assert '\\$x\\$' in typ
    assert 'Unclosed' not in err


def test_blank_line_inside_fence_is_emitted(tmp_path, monkeypatch, capsys):
    # Inside a fence even a blank line goes through _append_output, so it
    # produces an empty rendered line (only the linebreak marker).
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '```\n\n```\nafter\n')
    assert ok is True
    lines = typ.splitlines()
    assert ' \\' in lines
    assert any('after' in line for line in lines)


def test_unclosed_math_at_eof_emits_leftover_text(tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, 'head \\ x + y\n')
    assert ok is True
    assert 'unclosed math delimiter' in err
    assert 'x + y' in typ


def test_control_lines_are_suspended_while_math_is_open(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        '\\ start\n*doc_title(NOT A TITLE)\nclose \\\n')
    assert ok is True
    assert '#set document(title: "Easy Math Document")' in typ
    assert '#set document(title: "NOT A TITLE")' not in typ


@pytest.mark.parametrize(
    'block', ['*(', '*f(', 'f(', '*draw(', '*table(', '*matrix(', '*vec('])
def test_unclosed_block_at_eof_fails_loudly(
        tmp_path, monkeypatch, capsys, block):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, block + '\n<a> = 1\n')
    assert ok is False
    assert 'Unclosed block' in err
    assert 'Build failed: unclosed block' in err


def test_closer_without_open_block_is_plain_text(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(tmp_path, monkeypatch, capsys, ')\n')
    assert ok is True
    assert ') \\' in typ


def test_failed_draw_fails_build(tmp_path, monkeypatch, capsys):
    import geometry

    def _boom(_text):
        raise RuntimeError('boom')

    monkeypatch.setattr(geometry, 'parse_draw_block', _boom)
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*draw(*point(A = 0, 0))\n')
    assert ok is False
    assert 'invalid *draw block' in err
    assert 'Build failed: invalid *draw block' in err


def test_failed_multiline_draw_fails_build(tmp_path, monkeypatch, capsys):
    import geometry

    def _boom(_text):
        raise RuntimeError('boom')

    monkeypatch.setattr(geometry, 'parse_draw_block', _boom)
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        '*draw(\n*point(A = 0, 0)\n)\n')
    assert ok is False
    assert 'Build failed: invalid *draw block' in err


def test_use_line_is_consumed(tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        'before\n*use("missing.toml")\nafter\n')
    assert ok is True
    assert 'cannot find mod file' in err
    assert '*use' not in typ
    assert 'before' in typ
    assert 'after' in typ


def test_friendly_statement_rewrites(tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        'let x = 5\n*define y = 7\n<x> and <y>\n')
    assert ok is True
    assert '5 and 7' in typ


def test_single_line_draw_and_silent_block(tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        '*draw(*point(A = 0, 0))\n*(<a> = 1)\nvalue <a>\n')
    assert ok is True
    assert 'cetz.canvas' in typ
    assert 'value 1' in typ


def test_crlf_input(tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, None,
        raw=b'first line\r\nsecond line\r\n')
    assert ok is True
    assert 'first line' in typ
    assert 'second line' in typ
    assert '\r' not in typ


def test_indented_and_trailing_whitespace_is_stripped(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '\t  indented text  \t\n')
    assert ok is True
    assert 'indented text \\' in typ


def test_indented_fence_opener_and_literal_content(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '  ```\n  keep leading\n  ```\n')
    assert ok is True
    assert '  keep leading' in typ


def test_multiline_math_tail_reopens_math(tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '\\ a\nb \\ tail \\ c\nd \\\n')
    assert ok is True
    assert '$a b$' in typ
    assert '$c d$' in typ


def test_assignment_and_doc_controls_consume_lines(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        '<a> = 3\n*doc_title(My Title)\n*doc_font(DejaVu Sans ; 10pt)\n<a>\n')
    assert ok is True
    assert '#set document(title: "My Title")' in typ
    assert 'DejaVu Sans' in typ
    assert '3' in typ


def test_multiline_math_even_tail_renders_as_text(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '\\ a\nb \\ tail\n')
    assert ok is True
    assert '$a b$' in typ
    assert 'tail' in typ


def test_multiline_math_reopens_with_empty_head(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '\\ a\nb \\ \\ c\nd \\\n')
    assert ok is True
    assert '$c d$' in typ


def test_multiline_math_tail_only_renders_when_math_is_empty(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '\\\n\\ tail\n')
    assert ok is True
    assert 'tail' in typ


def test_multiline_math_with_no_content_emits_nothing(
        tmp_path, monkeypatch, capsys):
    # wrapped and rendered_tail are both empty: the loop just continues.
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '\\\n\\\n')
    assert ok is True
    assert 'unclosed' not in err


def test_f_single_line_assignment_and_math_fallback(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*f(<a> = 1)\n<a>\n')
    assert ok is True
    assert '1' in typ
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*f(frac(1 ; 2))\n')
    assert ok is True
    # The frac/root guard makes *f(...) fall through as literal text.
    assert '\\*f(frac(1 ; 2))' in typ


def test_f_silent_block_and_non_assignment_fallthrough(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, 'f(<a> = 2)\n<a>\n')
    assert ok is True
    assert '2' in typ
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*(x + y)\n')
    assert ok is True
    assert 'x + y' in typ


def test_silent_block_with_star_inner_falls_through(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*(*frac(1 ; 2))\n')
    assert ok is True
    assert '$frac(1, 2)$' in typ


def test_doc_title_unclosed_empty_and_multiple(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*doc_title(Hello\n')
    assert 'unclosed *doc_title' in err
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*doc_title()\n')
    assert 'is empty' in err
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        '*doc_title(One)\n*doc_title(Two)\n')
    assert 'multiple *doc_title' in err
    assert '#set document(title: "Two")' in typ


def test_doc_font_unclosed_empty_and_invalid(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*doc_font(DejaVu Sans\n')
    assert 'unclosed *doc_font' in err
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*doc_font()\n')
    assert 'is empty' in err
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys, '*doc_font(Bad;Font!)\n')
    assert 'invalid *doc_font' in err


def test_unclosed_math_with_empty_buffer_emits_nothing(
        tmp_path, monkeypatch, capsys):
    ok, typ, err = compile_case(tmp_path, monkeypatch, capsys, '\\\n')
    assert ok is True
    assert 'unclosed math delimiter' in err


def test_use_mod_file_is_loaded(tmp_path, monkeypatch, capsys):
    (tmp_path / 'm.toml').write_text(
        '[[commands]]\n'
        'name = "avg"\n'
        'args = 2\n'
        'typst = "$frac({0} + {1}, 2)$"\n'
        'usage = "*avg(a ; b)"\n'
        'doc = "Average of two values."\n',
        encoding='utf-8',
    )
    ok, typ, err = compile_case(
        tmp_path, monkeypatch, capsys,
        'before\n*use("m.toml")\n*avg(1 ; 2)\n')
    assert ok is True
    assert '$frac(1 + 2, 2)$' in typ
