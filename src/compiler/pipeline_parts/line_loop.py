"""Mutable state for the compile_ezmath per-line loop.

One direction only: ``compiler.pipeline`` imports this module; this module
never imports ``compiler.pipeline`` back. Text-phase helpers are imported
inside functions so the existing module-level
``compiler <-> compiler.pipeline <-> compiler.pipeline_parts.text`` cycle
does not widen.
"""

from dataclasses import dataclass, field

from ..escaping import escape_typst_outside_math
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
