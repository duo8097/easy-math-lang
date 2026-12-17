"""Mutable state for the compile_ezmath per-line loop.

One direction only: ``compiler.pipeline`` imports this module; this module
never imports ``compiler.pipeline`` back. Text-phase helpers are imported
inside functions so the existing module-level
``compiler <-> compiler.pipeline <-> compiler.pipeline_parts.text`` cycle
does not widen.
"""

import re
from dataclasses import dataclass, field

from ..calc import apply_calc_in_string
from ..diagnostics import (
    _call_pattern,
    last_unescaped_bs_col,
    report,
    report_with_context,
    source_col_for,
)
from ..escaping import escape_typst_outside_math
from ..inline_math import find_unescaped
from ..source_map import SourceSpan
from ..statements import _normalize_friendly_statement, process_assignment_or_define
from ..tables import join_block_lines
from ..variables import replace_defines, replace_vars


class OutputCollector:
    """Rendered output lines with their parallel .eml source spans."""

    def __init__(self, source_id, raw_source_lines):
        from .text import _eml_line_span
        self._eml_line_span = _eml_line_span
        self.source_id = source_id
        self.raw_source_lines = raw_source_lines
        self.lines: list[str] = []
        self.spans: list[SourceSpan | None] = []

    def append(self, text, start_1, end_1):
        """Append one rendered line and its source span."""
        self.lines.append(text)
        try:
            self.spans.append(self._eml_line_span(
                self.source_id, start_1, end_1, self.raw_source_lines))
        except Exception:
            self.spans.append(None)


@dataclass
class LineLoopState:
    """All mutable state shared by the per-line loop and its handlers."""

    output: OutputCollector
    consumed_lines: frozenset = frozenset()
    line: str = ''
    line_no: int = 0
    in_fence: bool = False
    in_math: bool = False
    math_buf: list = field(default_factory=list)
    math_start: int = 0
    in_f_block: bool = False
    block_type: str | None = None
    block_content: list = field(default_factory=list)
    block_start_line: int = 0
    draw_failed: bool = False
    unclosed_block: bool = False


def _handle_use_line(state, ctx):
    """Skip lines consumed by the ``*use(...)`` pre-pass."""
    return state.line_no in state.consumed_lines


def _handle_code_fence(state, ctx):
    """Toggle ``` fences; pass lines inside a fence through literally."""
    stripped_fence = state.line.strip()
    if stripped_fence.startswith('```'):
        state.in_fence = not state.in_fence
        return True
    if state.in_fence:
        # Fenced code blocks are literal: no assignments, no math,
        # no Typst structure. Treat every character as literal text
        # (including '$' and anything that would otherwise look like
        # a math span) so special Typst characters are all escaped.
        fenced = state.line.rstrip('\n')
        placeholder = '\x00'
        state.output.append(
            escape_typst_outside_math(
                fenced.replace('$', placeholder)).replace(placeholder, r'\$'),
            state.line_no, state.line_no,
        )
        return True
    return False


def _handle_blank_line(state, ctx):
    """Strip the line; consume it when nothing is left."""
    state.line = state.line.strip()
    return not state.line


def _handle_multiline_math(state, ctx):
    """Buffer or close multiline math; control lines stay suspended."""
    if not state.in_math:
        return False
    from .text import (
        _detection_text,
        _first_unescaped_bs,
        _render_math_inner_multiline,
        _render_text_line,
    )
    det = _detection_text(state.line)
    closing = _first_unescaped_bs(det)
    if closing is None:
        state.math_buf.append(state.line)
        return True
    head, tail = state.line[:closing], state.line[closing + 1:]
    state.math_buf.append(head)
    full_raw = ' '.join(p for p in state.math_buf if p != '').strip()
    wrapped = _render_math_inner_multiline(ctx, full_raw, state.math_start)
    opened_at = state.math_start
    state.in_math = False
    state.math_buf = []
    rendered_tail = ''
    if tail.strip():
        # The tail is normal text that may hold further math pairs. An
        # odd delimiter count means its last opener is still unclosed:
        # buffer it for the following lines, exactly like the single-line
        # opener detection below, instead of reporting it as unclosed now.
        tail_positions = find_unescaped(_detection_text(tail))
        if len(tail_positions) % 2 == 1:
            opening = tail_positions[-1]
            tail_head, rest = tail[:opening], tail[opening + 1:]
            if tail_head.strip():
                rendered_tail = _render_text_line(
                    ctx, tail_head, state.line_no)
            state.math_buf = [rest]
            state.math_start = state.line_no
            state.in_math = True
        else:
            rendered_tail = _render_text_line(ctx, tail, state.line_no)
    # Wrapped is already $...$ — never re-run it through
    # _render_text_line (its dollars would be escaped to \$).
    if wrapped:
        combined = (wrapped + ' ' + rendered_tail).strip()
        if combined:
            state.output.append(combined, opened_at, state.line_no)
    elif rendered_tail:
        state.output.append(rendered_tail, state.line_no, state.line_no)
    return True


def _handle_friendly_statement(state, ctx):
    """Consume friendly let/var and bare *define statements.

    The line is only replaced when the statement is consumed; on
    fall-through the original line continues, exactly as before.
    """
    norm_stmt = _normalize_friendly_statement(state.line)
    if norm_stmt != state.line and (
        norm_stmt.startswith('define(')
        or re.match(r'^<[^<>]+>\s*=', norm_stmt)
    ):
        process_assignment_or_define(ctx, norm_stmt, line_no=state.line_no)
        return True
    return False


def _handle_single_line_define(state, ctx):
    """Consume single-line ``*define(...)`` / ``define(...)``."""
    match = re.match(r'^(\*?define)\s*\((.*)\)\s*$', state.line)
    if match and match.group(2) is not None:
        inner_stmt = match.group(2)
        process_assignment_or_define(
            ctx, 'define(' + inner_stmt + ')', line_no=state.line_no)
        return True
    return False


def _handle_single_line_draw(state, ctx):
    """Consume single-line ``*draw(...)`` by parsing its inner block."""
    if not (state.line.startswith('*draw(') and state.line.endswith(')')):
        return False
    inner = state.line[6:-1]
    inner = replace_vars(ctx, inner)
    inner = replace_defines(ctx, inner)
    inner = apply_calc_in_string(ctx, inner, line_no=state.line_no)
    from .text import _is_draw_error_placeholder, _parse_draw_safe
    drawn = _parse_draw_safe(inner, line_no=state.line_no)
    state.output.append(drawn, state.line_no, state.line_no)
    if _is_draw_error_placeholder(drawn):
        state.draw_failed = True
    return True


def _silent_block_assignment(inner):
    """True when a silent-block inner text looks like an assignment/define."""
    inner_norm = _normalize_friendly_statement(inner)
    return (bool(re.match(r'^<[^<>]+>\s*=', inner))
            or inner.startswith('define(')
            or inner_norm != inner)


def _handle_f_block_line(state, ctx):
    """Consume single-line ``*f(...)`` assignments (frac/root stay math)."""
    if not (state.line.startswith('*f(') and state.line.endswith(')')):
        return False
    inner = state.line[3:-1].strip()
    if inner.startswith('frac(') or inner.startswith('root('):
        return False
    process_assignment_or_define(ctx, inner, line_no=state.line_no)
    return True


def _handle_silent_block_line(state, ctx):
    """Consume single-line silent blocks ``*(...)`` and ``f(...)``."""
    line = state.line
    if not ((line.startswith('*(') and line.endswith(')') and len(line) > 3)
            or (line.startswith('f(') and line.endswith(')')
                and len(line) > 3 and not line.startswith('frac('))):
        return False
    inner = line[2:-1].strip()
    if inner and not inner.startswith('*'):
        # Heuristic: only treat as a silent block when it looks
        # like an assignment/define, otherwise fall through to
        # normal text (e.g. math grouping). Friendly let/var
        # (let x = 5 -> <x> = 5) counts as an assignment so
        # single-line *(let x = 5) matches the LSP and the
        # multi-line block path (which normalizes inside
        # process_assignment_or_define).
        if _silent_block_assignment(inner):
            process_assignment_or_define(ctx, inner, line_no=state.line_no)
            return True
    return False


_BLOCK_OPENERS = ('*(', '*f(', 'f(', '*draw(', '*table(', '*matrix(', '*mat(',
                  '*cases(', '*align(', '*vec(')
_CONTAINER_BLOCKS = ('*table(', '*matrix(', '*mat(', '*cases(', '*align(', '*vec(')


def _handle_block_delimiters(state, ctx):
    """Open a multiline block, or close the current one with ``)``."""
    line = state.line
    if line in _BLOCK_OPENERS:
        state.in_f_block = True
        state.block_type = line
        state.block_content = []
        state.block_start_line = state.line_no
        return True
    if line != ')' or not state.in_f_block:
        return False
    if state.block_type == '*draw(':
        from .text import _is_draw_error_placeholder, _parse_draw_safe
        # Multi-line *draw blocks report at the opening line.
        drawn = _parse_draw_safe('\n'.join(state.block_content),
                                 line_no=state.block_start_line)
        state.output.append(drawn, state.block_start_line, state.line_no)
        if _is_draw_error_placeholder(drawn):
            state.draw_failed = True
    elif state.block_type in _CONTAINER_BLOCKS:
        from .text import _render_text_line
        cmd_name = state.block_type[1:-1]
        if cmd_name == 'vec':
            # One component per line: newlines are the
            # separator (like *matrix rows), not "|".
            joined = join_block_lines(state.block_content, sep='; ')
        else:
            joined = join_block_lines(state.block_content)
        single = f'*{cmd_name}({joined})'
        state.output.append(
            _render_text_line(ctx, single, state.line_no),
            state.block_start_line, state.line_no,
        )
    else:
        for stmt in state.block_content:
            process_assignment_or_define(ctx, stmt, line_no=state.line_no)
    state.in_f_block = False
    return True


def _handle_block_body(state, ctx):
    """Accumulate lines while a multiline block is open."""
    if not state.in_f_block:
        return False
    state.block_content.append(state.line)
    return True


def _handle_assignment_line(state, ctx):
    """Consume ``<name> = ...`` assignment lines."""
    if re.match(r'^<[^<>]+>\s*=', state.line):
        process_assignment_or_define(ctx, state.line, line_no=state.line_no)
        return True
    return False


def _handle_doc_title(state, ctx):
    """Consume ``*doc_title(...)`` control lines.

    An unclosed title reports a warning and falls through to normal text
    so the user still sees the line instead of losing it silently.
    """
    from .text import _match_doc_title
    doc = _match_doc_title(state.line)
    if doc is None:
        return False
    if doc[0] == 'unclosed':
        col, end_col = source_col_for(
            state.line_no, _call_pattern(doc[1]), 0)
        report(
            'Warning', state.line_no,
            f'unclosed *{doc[1]}(... — missing closing parenthesis',
            col=col, end_col=end_col,
        )
        return False
    _, name, inner = doc
    if not inner.strip():
        col, end_col = source_col_for(
            state.line_no, _call_pattern(name), 0)
        report(
            'Warning', state.line_no,
            f'*{name}(...) is empty — using default title',
            col=col, end_col=end_col,
        )
        return True
    if ctx.doc_title_raw is not None:
        col, end_col = source_col_for(
            state.line_no, _call_pattern(name), 0)
        report(
            'Warning', state.line_no,
            f'multiple *doc_title(...) — using last one',
            col=col, end_col=end_col,
        )
    ctx.doc_title_raw = inner.strip()
    ctx.doc_title_line = state.line_no
    return True


def _handle_doc_font(state, ctx):
    """Consume ``*doc_font(...)`` control lines.

    An unclosed font line reports a warning and falls through to normal
    text so the user still sees the line instead of losing it silently.
    """
    from .text import (
        DEFAULT_DOC_FONT_SIZE,
        _match_doc_font,
        _parse_doc_font,
        _valid_doc_font_family,
        _valid_doc_font_size,
    )
    font = _match_doc_font(state.line)
    if font is None:
        return False
    if font[0] == 'unclosed':
        col, end_col = source_col_for(
            state.line_no, _call_pattern(font[1]), 0)
        report(
            'Warning', state.line_no,
            f'unclosed *{font[1]}(... — missing closing parenthesis',
            col=col, end_col=end_col,
        )
        return False
    _, fname, finner = font
    if not finner.strip():
        col, end_col = source_col_for(
            state.line_no, _call_pattern(fname), 0)
        report(
            'Warning', state.line_no,
            f'*{fname}(...) is empty — using default font',
            col=col, end_col=end_col,
        )
        return True
    family_raw, size_raw = _parse_doc_font(finner)
    family = _valid_doc_font_family(family_raw)
    size = _valid_doc_font_size(size_raw) if size_raw else DEFAULT_DOC_FONT_SIZE
    if family is None or (size_raw and size is None):
        col, end_col = source_col_for(
            state.line_no, _call_pattern(fname), 0)
        report(
            'Warning', state.line_no,
            f'invalid *{fname}(...) — ignored: {state.line!r}',
            col=col, end_col=end_col,
        )
        return True
    if ctx.doc_font_family is not None:
        col, end_col = source_col_for(
            state.line_no, _call_pattern(fname), 0)
        report(
            'Warning', state.line_no,
            f'multiple *doc_font(...) — using last one',
            col=col, end_col=end_col,
        )
    ctx.doc_font_family = family
    ctx.doc_font_size = size
    return True


def _handle_friendly_block(state, ctx):
    """Consume # headings, - / + lists, 1. enums and = headings."""
    from .text import _try_friendly_block
    friendly = _try_friendly_block(ctx, state.line, state.line_no)
    if friendly is None:
        return False
    state.output.append(friendly, state.line_no, state.line_no)
    return True


def _handle_inline_math_opener(state, ctx):
    """Buffer an unclosed inline-math opener; render the head now."""
    from .text import _detection_text, _render_text_line
    positions = find_unescaped(_detection_text(state.line))
    if len(positions) % 2 == 0:
        return False
    # Unclosed opener: render head now, buffer the rest.
    # Only simple case (one opener, closer on a later line) is
    # buffered; multiple pairs plus a trailing opener still
    # buffers just the tail after the last opener for simplicity:
    # find last opener when odd count.
    opening = positions[-1]
    head, rest = state.line[:opening], state.line[opening + 1:]
    # Render any balanced pairs inside head normally.
    if head.strip():
        state.output.append(
            _render_text_line(ctx, head, state.line_no),
            state.line_no, state.line_no)
    state.math_buf = [rest]
    state.math_start = state.line_no
    state.in_math = True
    return True


def _handle_normal_text(state, ctx):
    """Render the line as ordinary text (always consumes)."""
    from .text import _render_text_line
    state.output.append(
        _render_text_line(ctx, state.line, state.line_no),
        state.line_no, state.line_no)
    return True


def _finish_line_loop(state, ctx):
    """Flush leftover math and report an unclosed block after the loop."""
    if state.in_math:
        from .text import _render_text_line
        col, end_col = last_unescaped_bs_col(state.math_start)
        report(
            'Error', state.math_start,
            'unclosed math delimiter '
            '\\ ... \\ — missing closing \\. Emitting buffered '
            'content as text.',
            col=col, end_col=end_col,
        )
        leftover = ' '.join(p for p in state.math_buf if p != '').strip()
        if leftover:
            state.output.append(
                _render_text_line(ctx, leftover, state.math_start),
                state.math_start, state.math_start)

    # Warn if a block was never closed.
    # An unclosed block silently swallows its buffered lines, so fail
    # the build loudly instead of reporting success with missing content.
    state.unclosed_block = state.in_f_block
    if state.in_f_block:
        report_with_context(
            'ERROR',
            "Unclosed block '(' detected — content inside was not emitted. "
            "Add the missing ')' to fix.",
            line_no=state.block_start_line,
        )


# Order is behavior: this mirrors the original if/elif chain exactly.
LINE_HANDLERS = (
    _handle_use_line,
    _handle_code_fence,
    _handle_blank_line,
    _handle_multiline_math,
    _handle_friendly_statement,
    _handle_single_line_define,
    _handle_single_line_draw,
    _handle_f_block_line,
    _handle_silent_block_line,
    _handle_block_delimiters,
    _handle_block_body,
    _handle_assignment_line,
    _handle_doc_title,
    _handle_doc_font,
    _handle_friendly_block,
    _handle_inline_math_opener,
    _handle_normal_text,
)
