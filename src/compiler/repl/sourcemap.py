"""Map positions in the REPL's normalized source back to the typed line.

Command expansion and the compiler's preprocess pass rewrite the text
before it is parsed. When a syntax or runtime error points into that
rewritten text, its column can land past the end of what the user typed.
A :class:`SourceMap` aligns the final text with the original one (using a
sequence diff) and translates positions back, so the caret underlines the
token the user actually wrote.
"""

from __future__ import annotations

import difflib


class SourcedString(str):
    """A string literal that remembers its span in the typed source.

    Command eval templates pass raw argument text as Python strings
    (``matrix('1; 2 | 3; 4')``). Keeping the origin on the string lets a
    later nested evaluation report errors against the original line.
    """

    origin: object

    def __new__(cls, value, origin=None):
        obj = super().__new__(cls, value)
        obj.origin = origin
        return obj


class SourceMap:
    """Position translation from a normalized source to the original text."""

    def __init__(self, original, final):
        self.original = original
        self.final = final
        matcher = difflib.SequenceMatcher(
            None, original, final, autojunk=False)
        self.blocks = [
            block for block in matcher.get_matching_blocks() if block.size]

    def map_offset(self, offset):
        """Original offset for a character at *offset* in the final text."""
        offset = max(0, min(offset, len(self.final)))
        for orig, final, size in self.blocks:
            if final <= offset < final + size:
                return orig + (offset - final)
        previous = None
        for orig, final, size in self.blocks:
            if final + size <= offset:
                previous = (orig, final, size)
            elif final >= offset:
                return orig
        if previous is not None:
            orig, final, size = previous
            return orig + size - 1
        return 0

    def map_end_offset(self, offset):
        """Original end offset (exclusive) for *offset* in the final text."""
        offset = max(0, min(offset, len(self.final)))
        for orig, final, size in self.blocks:
            if final <= offset < final + size:
                return orig + (offset - final)
        previous = None
        for orig, final, size in self.blocks:
            if final + size <= offset:
                previous = (orig, final, size)
            elif final >= offset:
                return orig
        if previous is not None:
            orig, final, size = previous
            return orig + size
        return len(self.original)

    def map_position(self, line, col):
        """``(line, col)`` in the original text for a final-text position."""
        offset = _to_offset(self.final, line, col)
        return _to_position(self.original, self.map_offset(offset))

    def map_span(self, line, col, end_line=None, end_col=None):
        """``((line, col), (end_line, end_col))`` for a final-text span."""
        start = _to_offset(self.final, line, col)
        if end_line is None or end_col is None:
            end = start + 1
        else:
            end = max(start + 1, _to_offset(self.final, end_line, end_col))
        mapped_start = self.map_offset(start)
        mapped_end = self.map_end_offset(end)
        if mapped_end <= mapped_start:
            mapped_end = mapped_start + 1
        mapped_start = max(0, min(mapped_start, len(self.original) - 1))
        mapped_end = max(mapped_start + 1,
                         min(mapped_end, len(self.original)))
        return (_to_position(self.original, mapped_start),
                _to_position(self.original, mapped_end))

    def map_node_span(self, node):
        """Map an AST node's span to the original text."""
        line = getattr(node, 'lineno', 1)
        col = getattr(node, 'col_offset', 0) + 1
        end_line = getattr(node, 'end_lineno', line) or line
        end_col = getattr(node, 'end_col_offset', None)
        end_col = (end_col + 1) if end_col is not None else col + 1
        return self.map_span(line, col, end_line, end_col)


def _to_offset(text, line, col):
    """Character offset of a 1-based (line, col) position in *text*."""
    lines = text.split('\n')
    line = max(1, min(line, len(lines)))
    prefix = sum(len(item) + 1 for item in lines[:line - 1])
    return max(0, min(len(text), prefix + max(0, col - 1)))


def _to_position(text, offset):
    """1-based ``(line, col)`` of a character offset in *text*."""
    offset = max(0, min(offset, len(text)))
    line = text.count('\n', 0, offset) + 1
    line_start = text.rfind('\n', 0, offset) + 1
    return line, offset - line_start + 1


def slice_with_origin(text, start, end):
    """Slice *text*, keeping a :class:`SourcedString` origin when present."""
    part = text[start:end]
    origin = getattr(text, 'origin', None)
    if origin is None:
        return part
    return SourcedString(part, _sub_origin(origin, text, start, end))


def _sub_origin(origin, text, start, end):
    """Narrow an origin span to the ``text[start:end]`` slice."""
    line, col, end_line, end_col = origin

    def position(offset):
        prefix = text[:offset]
        newlines = prefix.count('\n')
        if newlines == 0:
            return line, col + offset
        return line + newlines, offset - prefix.rfind('\n')

    start_pos = position(start)
    end_pos = position(end)
    if end_pos < start_pos:
        end_pos = start_pos
    if end_pos > (end_line, end_col):
        end_pos = (end_line, end_col)
    return start_pos + end_pos
