"""Context managers and validators for compiler-backed diagnostics."""

import contextlib
import io
import re

from compiler import tables as _tables
from geometry.parsing import parse_draw_block

from .constants import CMD_CALL
from .masking import _balanced_range, _mask_p_segments
from .model import Definition, Diag


@contextlib.contextmanager
def _quiet():
    """Suppress compiler stderr chatter; diagnostics are derived by us."""
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        yield buf


@contextlib.contextmanager
def _quiet_calc(analysis, line):
    """Suppress compiler noise but keep ``calc()`` failures as diagnostics.

    The compiler reports e.g. ``calc(1/0)`` only on stderr, which the LSP
    otherwise swallows — leaving the user with nothing. Convert exactly
    the calc-failure lines into diagnostics; everything else stays
    suppressed.
    """
    buf = io.StringIO()
    with contextlib.redirect_stderr(buf):
        yield buf
    for raw in buf.getvalue().split('\n'):
        s = raw.strip()
        if 'calc()' not in s:
            continue
        if s.startswith('[Error') or s.startswith('[Calc Error'):
            m = re.match(r'\[Error\]\s*(?:Line \d+:\s*)?(.*)', s, re.IGNORECASE)
            msg = (m.group(1) if m else s).strip() or s
            analysis.diagnostics.append(Diag(line, 0, 0, 'error', msg[:300]))


def _record_new(ctx, before, stmt_text, line_no, analysis):
    """Record names defined by one processed statement."""
    new_vars = set(ctx.variables) - before[0]
    new_defs = set(ctx.defines) - before[1]
    for name in sorted(new_vars | new_defs):
        kind = 'define' if name in ctx.defines else 'variable'
        value = ctx.variables.get(name)
        m = re.search(rf'<{re.escape(name)}>', stmt_text)
        if m is None:
            m = re.search(rf'\b{re.escape(name)}\b', stmt_text)
        start, end = (m.start(), m.end()) if m else (0, len(stmt_text))
        analysis.definitions.append(
            Definition(name, kind, line_no, start, end,
                       value=None if value is None else str(value))
        )


def _snapshot(ctx):
    return set(ctx.variables), set(ctx.defines)


def _find_call_anchor(code, name):
    """Offset of ``*name(`` in *code*, or 0 when absent.

    Matches inside a balanced ``*p(...)`` span don't count (the compiler
    treats them as raw text), replacing the old ``code.index`` that
    mis-anchored diagnostics.
    """
    masked = _mask_p_segments(code)
    m = re.search(r'\*' + re.escape(name) + r'\s*\(', masked)
    return m.start() if m is not None else 0


# --- Draw block handling (*draw(...) -> geometry checks) ---
def _analyze_draw(block_text, lines, start_line, end_line, analysis):
    """Geometry diagnostics for one draw block (compiler output reused)."""
    with _quiet() as cap:
        out = parse_draw_block(block_text)
    seen = set()
    anchor_end = len(lines[start_line]) if start_line < len(lines) else 0
    # Single-line anchor on the block opener (Diag is single-line);
    # the message names the failing command for precise location.
    for source in (cap.getvalue().split('\n'), out.split('\n')):
        for raw in source:
            m = re.match(r'(?://\s*)?\[(GeometryError|GeometryWarning)\]\s*(.*)', raw.strip())
            if not m:
                continue
            severity = 'error' if m.group(1) == 'GeometryError' else 'warning'
            message = m.group(2).strip() or m.group(1)
            # The compiler emits the same failure twice — to stderr with
            # the command echoed and to the canvas as a bare comment
            # ('*line(A; A): ...' vs '*line: ...'). Dedup on a
            # command-prefix-free message so one error = one diagnostic.
            norm = re.sub(r'^\*[A-Za-z][\w-]*(\([^)]*\))?:\s*', '', message)
            norm = re.sub(r'\s+', ' ', norm).strip()
            key = (severity, norm, start_line, end_line)
            if key in seen:
                continue
            seen.add(key)
            analysis.diagnostics.append(
                Diag(start_line, 0, anchor_end, severity, message)
            )


def _table_shape_message(inner, kind):
    """Return a warning string when a table/matrix grid is ragged/empty."""
    try:
        grid = _tables.parse_grid(inner)
    except Exception:
        return None
    kept = [r for r in grid if any(c.strip() for c in r)]
    if not kept:
        return f'*{kind}(...) is empty'
    widths = sorted({len(r) for r in kept})
    if len(widths) != 1:
        return (
            f'*{kind}(...) rows have different lengths '
            f'{sorted(len(r) for r in kept)} — short rows are padded'
        )
    return None


_PLOT_CALLS = frozenset({'plot'})
_STYLE_CALLS = frozenset({'bold', 'italic', 'underline'})
_IMAGE_CALLS = frozenset({'image'})


def _validate_plot_image_styling(masked_code, idx, analysis, ctx):
    """Shape checks for *plot/*image and styling calls (text mode)."""
    try:
        from compiler import plots as _plots
        from compiler.math_commands import split_top_level_args
    except Exception:
        return

    for m in CMD_CALL.finditer(masked_code):
        cmd = m.group(1)
        if cmd not in _PLOT_CALLS and cmd not in _IMAGE_CALLS and cmd not in _STYLE_CALLS:
            continue
        close = _balanced_range(masked_code, m.end() - 1)
        if close is None:
            analysis.diagnostics.append(Diag(
                idx, m.start(), len(masked_code), 'error',
                f'Unclosed *{cmd}(... — missing closing parenthesis',
            ))
            continue
        if cmd in _STYLE_CALLS:
            continue
        inner_raw = masked_code[m.end():close - 1]
        try:
            args = split_top_level_args(inner_raw)
        except Exception:
            continue
        if cmd == 'plot':
            if not args[0].strip():
                analysis.diagnostics.append(Diag(
                    idx, m.start(), close, 'error',
                    '*plot(...) needs an expression to plot',
                ))
                continue
            if len(args) != 3:
                analysis.diagnostics.append(Diag(
                    idx, m.start(), close, 'error',
                    f'*plot(...) needs 3 arguments: expression ; xmin ; xmax '
                    f'(got {len(args)})',
                ))
                continue
            try:
                xmin = _plots.evaluate_bound(ctx, args[1])
                xmax = _plots.evaluate_bound(ctx, args[2])
            except ValueError as e:
                analysis.diagnostics.append(Diag(
                    idx, m.start(), close, 'error',
                    f'*plot(...) invalid bounds: {e}',
                ))
                continue
            if xmin >= xmax:
                analysis.diagnostics.append(Diag(
                    idx, m.start(), close, 'error',
                    f'*plot(...) needs xmin < xmax (got {xmin} >= {xmax})',
                ))
        elif cmd == 'image':
            if len(args) not in (1, 2):
                analysis.diagnostics.append(Diag(
                    idx, m.start(), close, 'error',
                    f'*image(...) needs 1 or 2 arguments: path [; width] '
                    f'(got {len(args)})',
                ))
            elif not args[0].strip():
                analysis.diagnostics.append(Diag(
                    idx, m.start(), close, 'error',
                    '*image(...) needs a file path',
                ))


def _validate_table_calls(line_text, idx, analysis, *, in_math_pairs):
    """Emit shape warnings for single-line *table/*matrix calls."""
    pos = 0
    while True:
        try:
            found = _tables.find_next_call(line_text, pos)
        except Exception:
            return
        if not found:
            return
        if found[0] == 'unclosed':
            # Tagged union: 'unclosed' results carry a different arity.
            _, name, call_start, inner_start, _, _ = found  # pyright: ignore[reportAssignmentType]
            if not in_math_pairs:
                # The raw-line pass already reported it; the math-only
                # pass would duplicate the same warning.
                analysis.diagnostics.append(Diag(
                    idx, call_start, inner_start, 'warning',
                    f'Unclosed *{name}(... — missing closing parenthesis',
                ))
            pos = inner_start
            continue
        name, call_start, _s, call_end, inner_raw = found  # pyright: ignore[reportAssignmentType]
        if in_math_pairs:
            # Shape was already checked on the raw line; this pass only
            # adds the text-mode warning for tables inside \...\ math.
            if name == 'table':
                analysis.diagnostics.append(Diag(
                    idx, call_start, call_end, 'warning',
                    '*table(...) cannot be used inside math \\ ... \\',
                ))
            pos = call_end
            continue
        msg = _table_shape_message(inner_raw, name)
        if msg:
            analysis.diagnostics.append(Diag(
                idx, call_start, call_end, 'warning', msg,
            ))
        pos = call_end


def _validate_table_block(block_type, block_content, lines,
                           start_line, end_line, analysis):
    """Shape diagnostics for a multiline *table/*matrix/*mat block."""
    kind = block_type[1:-1]
    joined = _tables.join_block_lines(
        [stmt for _, stmt in block_content]
    )
    msg = _table_shape_message(joined, kind)
    anchor_end = len(lines[start_line]) if start_line < len(lines) else 0
    if msg:
        analysis.diagnostics.append(
            Diag(start_line, 0, anchor_end, 'warning', msg)
        )
