"""Mutable state for the compile_ezmath per-line loop.

One direction only: ``compiler.pipeline`` imports this module; this module
never imports ``compiler.pipeline`` back. Text-phase helpers are imported
inside functions so the existing module-level
``compiler <-> compiler.pipeline <-> compiler.pipeline_parts.text`` cycle
does not widen.
"""

from dataclasses import dataclass, field

from ..escaping import escape_typst_outside_math
from ..inline_math import find_unescaped
from ..source_map import SourceSpan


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
