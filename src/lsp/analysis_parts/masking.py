"""Offset-preserving masking helpers.

These blank out regions the compiler has already consumed so later
checks never warn about text inside math, tables, plots or raw *p spans.
"""

import re

from compiler.diagnostics import KNOWN_COMMANDS, KNOWN_GEOMETRY_COMMANDS

from .constants import _SYMBOL_WORDS, CALC_OPEN, CMD_CALL


def _mask_ranges(code, spans):
    """Blank *spans* with spaces (offset-preserving)."""
    chars = list(code)
    for start, end in spans:
        for i in range(max(0, start), min(len(chars), end)):
            chars[i] = ' '
    return ''.join(chars)


def _mask_calc_spans(code):
    """Blank balanced calc(...)/ *calc(...) spans (offset-preserving).

    The compiler evaluates calc() away before warning about commands,
    so command-like text inside calc() (e.g. the ``*`` in ``2*3``)
    must not warn here either. Unclosed calc() is left intact so the
    unclosed-paren check below can still flag it.
    """
    spans = []
    for m in CALC_OPEN.finditer(code):
        close = _balanced_range(code, m.end() - 1)
        if close is None:
            continue
        spans.append((m.start(), close))
    return _mask_ranges(code, spans)


def _geometry_warning(cmd, parens=True):
    """Message for a geometry command used outside *draw(...).

    ``*draw`` itself gets the compiler's wording — the old message was
    self-referential ('*draw(...) is only valid inside *draw(...)').
    """
    if cmd == 'draw':
        return 'unclosed or malformed *draw(...) — treated as plain text'
    if parens:
        return f"*{cmd}(...) is only valid inside *draw(...) — treated as plain text"
    return f"*{cmd} is only valid inside *draw(...) — treated as plain text"


def _mask_matrix_spans(code):
    """Blank balanced ``*matrix(``/``*mat(`` spans (offset-preserving).

    Their cells go through the math cleaner, which never calls
    warn_unknown_commands — so unknown commands inside matrix cells are
    silent in the compiler and must be silent here too. The shape
    checker still sees the unmasked line.
    """
    spans = []
    for m in re.finditer(r'\*(matrix|mat)\s*\(', code):
        close = _balanced_range(code, m.end() - 1)
        if close is None:
            continue
        spans.append((m.start(), close))
    return _mask_ranges(code, spans)


def _mask_known_call_spans(code):
    """Blank balanced *known(...) spans (offset-preserving).

    The compiler expands known math commands before warning, so
    multiplication inside their arguments (``*frac(a*b ; c)``) never
    warns there — hide the same spans here for parity. Unknown calls
    stay visible so the unknown-command checks still flag them.
    ``*table``/``*matrix``/``*mat`` are NOT masked: their cells run
    through the full text pipeline, so bare unknowns inside them warn
    in the compiler too (nested known calls inside the cells are still
    masked by the same pass).
    """
    spans = []
    for m in CMD_CALL.finditer(code):
        cmd = m.group(1)
        if cmd in ('table', 'matrix', 'mat'):
            continue
        if (cmd in KNOWN_COMMANDS or cmd in _SYMBOL_WORDS
                or cmd == 'calc'
                or cmd in KNOWN_GEOMETRY_COMMANDS
                or cmd.replace('_', '-') in KNOWN_GEOMETRY_COMMANDS):
            close = _balanced_range(code, m.end() - 1)
            if close is None:
                continue
            spans.append((m.start(), close))
    return _mask_ranges(code, spans)


def _balanced_range(text, open_index):
    """End index (exclusive) of the ')' matching text[open_index] == '('.

    Returns None when unbalanced (syntax error).
    """
    depth = 0
    for i in range(open_index, len(text)):
        if text[i] == '(':
            depth += 1
        elif text[i] == ')':
            depth -= 1
            if depth == 0:
                return i + 1
    return None


def _mask_p_segments(code):
    """Replace balanced *p(...) spans with spaces (preserving offsets).

    Raw *p content bypasses all checks, like the compiler. Unclosed
    *p( is left intact so later checks can still flag it.
    """
    chars = list(code)
    pos = 0
    pat = re.compile(r'\*p\(')
    while True:
        m = pat.search(code, pos)
        if not m:
            break
        close = _balanced_range(code, m.end() - 1)
        if close is None:
            break
        for i in range(m.start(), close):
            chars[i] = ' '
        pos = close
    return ''.join(chars)


def _unescaped_bs_positions(s):
    """Offsets of unescaped ``\\`` in *s* (``\\\\`` ignored)."""
    out = []
    i, n = 0, len(s)
    while i < n:
        if s[i] == '\\':
            if i + 1 < n and s[i + 1] == '\\':
                i += 2
                continue
            out.append(i)
        i += 1
    return out


def _math_pair_spans(s):
    """``(opener, closer)`` offsets of unescaped ``\\...\\`` pairs, in order.

    One linear scan: callers that used to re-scan a shrinking string once
    per pair were quadratic on long lines full of backslashes.
    """
    positions = _unescaped_bs_positions(s)
    return [(positions[k], positions[k + 1])
            for k in range(0, len(positions) - 1, 2)]
