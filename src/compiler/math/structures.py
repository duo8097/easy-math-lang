"""``*cases``, ``*det``, ``*set``, ``*align`` and ``*vec`` families."""

import re

from ..diagnostics import report

from .common import _call_pattern, _has_top_level_semi, split_top_level_args
from .orchestrate import clean_inner_math



def replace_cases_call(text, ctx, _depth=0, line_no=None):
    """Expand *cases(row1 | row2 | ...) to Typst cases(...).

    Rows split on top-level ``|`` with the same quote/nesting rules as
    *matrix rows (via tables.split_rows_top_level). Inside a row, a
    depth-0 ``;`` (same rules as *matrix cells, via
    tables.split_cells_top_level, friendly ``,`` when no ``;``) splits
    value/condition cells, emitted with Typst ``&`` alignment
    (``$cases(x & x > 0, 0 & x <= 0)$``). Single-cell rows emit as-is,
    so the existing ``|``-only and block forms are unchanged. Empty
    rows are dropped (like tables); empty cells or fully-empty calls
    warn and stay as-is.
    """
    from .. import tables as _tables
    if _depth > 20:
        report('Warning', line_no,
               '*cases(...) nested too deep — leaving as-is')
        return text
    if '*cases' not in text:
        return text
    pattern = _call_pattern('cases')
    pos = 0
    out = []
    while True:
        match = pattern.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        start = match.end()
        depth = 1
        i = start
        in_quote = False
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == '"' and (i == 0 or text[i - 1] != '\\'):
                in_quote = not in_quote
            elif not in_quote:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
            i += 1
        if depth != 0:
            report(
                'Warning', line_no,
                'unclosed *cases(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        inner_raw = text[start:i - 1]
        rows_raw = _tables.split_rows_top_level(inner_raw)
        rows = [r.strip() for r in rows_raw if r.strip() != '']
        if not rows:
            report(
                'Warning', line_no,
                '*cases(...) is empty — leaving as-is')
            out.append(text[match.start():i])
            pos = i
            continue
        if any(r == '' for r in rows):
            report(
                'Warning', line_no,
                '*cases(...) has empty argument(s) — leaving as-is')
            out.append(text[match.start():i])
            pos = i
            continue
        rendered = []
        broken = False
        for r in rows:
            cells = _tables.split_cells_top_level(r)
            if any(c == '' for c in cells):
                report(
                    'Warning', line_no,
                    '*cases(...) has empty cell(s) — leaving as-is')
                out.append(text[match.start():i])
                broken = True
                break
            cleaned_cells = [clean_inner_math(ctx, c, line_no=line_no)
                             for c in cells]
            rendered.append(' & '.join(cleaned_cells))
        if broken:
            pos = i
            continue
        out.append(f"$cases({', '.join(rendered)})$")
        pos = i
    return ''.join(out)


def _render_det_grid(ctx, grid_raw, line_no=None):
    """Render a raw det grid to Typst ``mat(delim: "|", ...)`` (no $).

    Returns None when the grid is empty (caller leaves input as-is).
    Ragged rows are padded with 0 (warning), like *matrix. Nested
    tables warn like matrix cells do.
    """
    kept = [r for r in grid_raw if any(c.strip() for c in r)]
    if not kept:
        report(
            'Warning', line_no,
            '*det(...) is empty — leaving as-is')
        return None
    widths = [len(r) for r in kept]
    ncols = max(widths)
    if len(set(widths)) != 1:
        report(
            'Warning', line_no,
            f'*det(...) rows have different lengths {widths} — '
            f'padding to {ncols} column(s)')
        kept = [r + [''] * (ncols - len(r)) for r in kept]
    rendered = []
    for row in kept:
        r_out = []
        for cell_raw in row:
            if not cell_raw.strip():
                r_out.append('')
                continue
            if re.search(r'\*(table|matrix|mat)\s*\(', cell_raw):
                report(
                    'Warning', line_no,
                    '*det(...) cell contains a nested '
                    'table/matrix — only math commands are supported '
                    'inside determinants')
            r_out.append(clean_inner_math(ctx, cell_raw, line_no=line_no))
        rendered.append(r_out)
    inner = '; '.join(
        ', '.join(c if c.strip() else '0' for c in row) for row in rendered
    )
    # Empty matrix cells have no sensible math value; '0' keeps Typst
    # compiling instead of aborting the whole PDF (same as *matrix).
    return f'mat(delim: "|", {inner})'


def _det_matrix_arg_inner(inner_raw):
    """Inner grid text when *inner_raw* is one matrix, else None.

    Accepts both the source form ``*matrix(...)``/``*mat(...)`` (seen
    on the nested clean_inner_math path) and the already-expanded
    Typst form ``$mat(...)$`` (the text pipeline expands tables
    before math commands run).
    """
    stripped = inner_raw.strip()
    if stripped.startswith('$') and stripped.endswith('$') and len(stripped) >= 2:
        # Accept the already-expanded Typst form ``$mat(...)$`` (the
        # text pipeline expands tables before math commands run).
        # Depth-aware, not greedy: ``*det($mat(a)$ $mat(b)$)`` must not
        # swallow across spans.
        inner = stripped[1:-1]
        mm = re.match(r'mat\s*\(', inner)
        if mm:
            depth = 1
            j = mm.end()
            in_q = False
            while j < len(inner) and depth:
                ch = inner[j]
                if ch == '"' and (j == 0 or inner[j - 1] != '\\'):
                    in_q = not in_q
                elif not in_q:
                    if ch == '(':
                        depth += 1
                    elif ch == ')':
                        depth -= 1
                j += 1
            if depth == 0 and j == len(inner):
                return ('typst', inner)
    m = re.match(r'\*(matrix|mat)\s*\(', stripped)
    if not m:
        return None
    depth = 1
    i = m.end()
    in_quote = False
    while i < len(stripped) and depth > 0:
        ch = stripped[i]
        if ch == '"' and (i == 0 or stripped[i - 1] != '\\'):
            in_quote = not in_quote
        elif not in_quote:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
        i += 1
    if depth != 0 or stripped[i:].strip():
        return None
    return ('ezmath', stripped[m.end():i - 1])


def replace_det_calls(text, ctx, _depth=0, line_no=None):
    """Expand *det(...) to a vertical-bar determinant.

    Emits Typst ``$mat(delim: "|", ...)$`` (real vertical bars, not a
    ``det`` word). Accepts either a single ``*matrix(...)`` argument
    or the same row/cell syntax as *matrix (``|`` rows, ``;`` or
    friendly ``,`` cells). Ragged rows pad with 0 (warning); empty
    calls warn and stay as-is. Warnings carry the *line_no* of the
    line being rendered when one is known.
    """
    from .. import tables as _tables
    if _depth > 20:
        report('Warning', line_no,
               '*det(...) nested too deep — leaving as-is')
        return text
    if '*det' not in text:
        return text
    pattern = _call_pattern('det')
    pos = 0
    out = []
    while True:
        match = pattern.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        start = match.end()
        depth = 1
        i = start
        in_quote = False
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == '"' and (i == 0 or text[i - 1] != '\\'):
                in_quote = not in_quote
            elif not in_quote:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
            i += 1
        if depth != 0:
            report(
                'Warning', line_no,
                'unclosed *det(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        inner_raw = text[start:i - 1]
        mat_arg = _det_matrix_arg_inner(inner_raw)
        if mat_arg is not None:
            kind, mat_inner = mat_arg
            if kind == 'typst':
                # Already-expanded $mat(...)$: splice in the "|"
                # delimiter (cells are rendered Typst already).
                out.append(f'$mat(delim: "|", {mat_inner[4:]})$')
                pos = i
                continue
            grid_raw = _tables.parse_grid(mat_inner)
        else:
            grid_raw = _tables.parse_grid(inner_raw)
        rendered = _render_det_grid(ctx, grid_raw, line_no=line_no)
        if rendered is None:
            out.append(text[match.start():i])
            pos = i
            continue
        out.append(f'${rendered}$')
        pos = i
    return ''.join(out)


def replace_set_calls(text, ctx, _depth=0, line_no=None):
    """Expand *set(...) to ``{x | condition}`` or ``{a, b, c}``.

    The rule is by separator (documented in docs/algebra.md): when
    ``;`` separates at depth 0, two arguments mean set-builder
    ``*set(x ; condition)`` -> ``$ {x | condition} $``; any other
    count is a listing (one argument is a singleton). Without ``;``,
    comma-separated arguments are always a listing — so two-element
    listings are written ``*set(a, b)`` while ``*set(a ; b)`` stays
    set-builder. Conditions containing ``;`` can be quoted
    (``*set(x ; "a;b")``).
    """
    if _depth > 20:
        report('Warning', line_no,
               '*set(...) nested too deep — leaving as-is')
        return text
    if '*set' not in text:
        return text
    pattern = _call_pattern('set')
    pos = 0
    out = []
    while True:
        match = pattern.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        start = match.end()
        depth = 1
        i = start
        in_quote = False
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == '"' and (i == 0 or text[i - 1] != '\\'):
                in_quote = not in_quote
            elif not in_quote:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
            i += 1
        if depth != 0:
            report(
                'Warning', line_no,
                'unclosed *set(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        inner_raw = text[start:i - 1]
        args = split_top_level_args(inner_raw)
        if not args or any(a == '' for a in args):
            report(
                'Warning', line_no,
                '*set(...) has empty argument(s) — leaving as-is')
            out.append(text[match.start():i])
            pos = i
            continue
        if len(args) == 2 and _has_top_level_semi(inner_raw):
            elem = clean_inner_math(ctx, args[0], line_no=line_no)
            cond = clean_inner_math(ctx, args[1], line_no=line_no)
            out.append(f'$ {{{elem} | {cond}}} $')
        else:
            cells = [clean_inner_math(ctx, a, line_no=line_no) for a in args]
            out.append(f"$ {{{', '.join(cells)}}} $")
        pos = i
    return ''.join(out)


def _split_first_eq(s):
    """Split *s* at the first depth-0 ``=`` (quote-aware).

    Returns (left, right), or (s, None) when there is no top-level
    ``=``. Depth tracks ()/ {}/[] so ``*sum(i = 1 ; n ; i) = x``
    aligns at the outer ``=`` only.
    """
    dp = db = br = 0
    in_quote = False
    for idx, ch in enumerate(s):
        if ch == '"' and (idx == 0 or s[idx - 1] != '\\'):
            in_quote = not in_quote
            continue
        if in_quote:
            continue
        if ch == '(':
            dp += 1
        elif ch == ')' and dp > 0:
            dp -= 1
        elif ch == '{':
            db += 1
        elif ch == '}' and db > 0:
            db -= 1
        elif ch == '[':
            br += 1
        elif ch == ']' and br > 0:
            br -= 1
        elif ch == '=' and dp == 0 and db == 0 and br == 0:
            return s[:idx], s[idx + 1:]
    return s, None


def replace_align_calls(text, ctx, _depth=0, line_no=None):
    """Expand *align(...) to equations aligned at ``=``.

    Rows split on top-level ``|`` with the same quote/nesting rules
    as *matrix rows, and the multiline block form works exactly like
    *cases (lines joined with ``|``). Each row is cleaned first (so
    ``==`` becomes ``=``), then split at its first depth-0 ``=`` and
    emitted with the Typst ``&=`` alignment marker and single-``\\``
    row breaks (``$ x &= 1 \\ y &= 2 $``). Rows without ``=`` are
    emitted as-is and never crash the build; only the first ``=``
    aligns, the rest stay literal.
    """
    from .. import tables as _tables
    if _depth > 20:
        report('Warning', line_no,
               '*align(...) nested too deep — leaving as-is')
        return text
    if '*align' not in text:
        return text
    pattern = _call_pattern('align')
    pos = 0
    out = []
    while True:
        match = pattern.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        start = match.end()
        depth = 1
        i = start
        in_quote = False
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == '"' and (i == 0 or text[i - 1] != '\\'):
                in_quote = not in_quote
            elif not in_quote:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
            i += 1
        if depth != 0:
            report(
                'Warning', line_no,
                'unclosed *align(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        inner_raw = text[start:i - 1]
        rows_raw = _tables.split_rows_top_level(inner_raw)
        rows = [r.strip() for r in rows_raw if r.strip() != '']
        if not rows:
            report(
                'Warning', line_no,
                '*align(...) is empty — leaving as-is')
            out.append(text[match.start():i])
            pos = i
            continue
        rendered = []
        for r in rows:
            cleaned = clean_inner_math(ctx, r, line_no=line_no)
            left, right = _split_first_eq(cleaned)
            if right is None:
                rendered.append(cleaned)
            else:
                rendered.append(f'{left.strip()} &= {right.strip()}')
        out.append(f"$ {' \\ '.join(rendered)} $")
        pos = i
    return ''.join(out)


def replace_vec_calls(text, ctx, line_no=None, _depth=0):
    """Expand *vec(...) to a Typst math column vector.

    Components split with the same friendly rule as *matrix cells: a
    depth-0 ";" separates them ("," works when no ";" is present, so
    ``*vec(100,000 ; 2)`` keeps ``100,000`` intact). At least 2
    components are required — ``*vec(x1 ; x2 [; x3 ...])`` emits
    ``$vec(x1, x2, ...)$`` (Typst column vector, any height >= 2).
    Variables, calc() and nested math commands work inside components
    (via clean_inner_math), so *vec nests inside \\ ... \\ math,
    *matrix/*det cells and other math commands like the rest.
    Empty calls, empty components or a single component warn (with
    *line_no* when known) and stay as-is.
    """
    if _depth > 20:
        report('Warning', line_no,
               '*vec(...) nested too deep — leaving as-is')
        return text
    if '*vec' not in text:
        return text
    pattern = _call_pattern('vec')
    pos = 0
    out = []
    while True:
        match = pattern.search(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        start = match.end()
        depth = 1
        i = start
        in_quote = False
        while i < len(text) and depth > 0:
            ch = text[i]
            if ch == '"' and (i == 0 or text[i - 1] != '\\'):
                in_quote = not in_quote
            elif not in_quote:
                if ch == '(':
                    depth += 1
                elif ch == ')':
                    depth -= 1
            i += 1
        if depth != 0:
            report(
                'Warning', line_no,
                'unclosed *vec(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        inner_raw = text[start:i - 1]
        args = split_top_level_args(inner_raw)
        if len(args) < 2:
            report(
                'Warning', line_no,
                f'*vec(...) expects at least 2 components, '
                f'got {len(args)} — leaving as-is')
            out.append(text[match.start():i])
            pos = i
            continue
        if any(a == '' for a in args):
            report(
                'Warning', line_no,
                f'*vec(...) has empty component(s) — '
                f'leaving as-is')
            out.append(text[match.start():i])
            pos = i
            continue
        rendered = [clean_inner_math(ctx, a, line_no=line_no)
                     for a in args]
        out.append(f"$vec({', '.join(rendered)})$")
        pos = i
    return ''.join(out)
