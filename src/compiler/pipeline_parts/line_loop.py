"""Mutable state for the compile_ezmath per-line loop.

One direction only: ``compiler.pipeline`` imports this module; this module
never imports ``compiler.pipeline`` back. Text-phase helpers are imported
inside functions so the existing module-level
``compiler <-> compiler.pipeline <-> compiler.pipeline_parts.text`` cycle
does not widen.
"""

from dataclasses import dataclass, field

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
