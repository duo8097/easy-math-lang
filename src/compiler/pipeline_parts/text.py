"""Per-line text phases: raw segments, tables, plots, doc controls, draw.

These functions are pure with respect to module globals: they take the
compile context and text, and return transformed text. The Typst backend,
diagnostic counters, compile lock and CLI stay in ``compiler.pipeline``,
whose tests monkeypatch those globals.
"""

import os
import re

try:
    from typst_bundle import cetz_spec, vendored_packages_dir
except ImportError:  # embedded layout: sources imported as one package
    # This relative fallback only exists in the embedded layout.
    from ..typst_bundle import cetz_spec, vendored_packages_dir  # pyright: ignore[reportMissingImports]

from .. import plots as _plots
from .. import tables as _tables
from .. import text_commands as _textcmds
from ..calc import apply_calc_in_string
from ..comments import strip_comments
from ..diagnostics import (
    _call_pattern,
    last_unescaped_bs_col,
    report,
    report_with_context,
    source_col_for,
    warn_unknown_commands,
)
from ..escaping import (
    escape_typst_outside_math,
    index_replacer,
    mask_urls,
    merge_math,
    restore_urls,
)
from ..inline_math import find_unescaped, process_math_inner
from ..math_commands import (
    clean_inner_math,
    math_call_specs,
    normalize_friendly_calls,
    replace_align_calls,
    replace_cases_call,
    replace_det_calls,
    replace_diff_calls,
    replace_int_calls,
    replace_math_call,
    replace_set_calls,
    replace_vec_calls,
    split_top_level_args,
)
from ..source_links import link_prefix as _source_link_prefix
from ..source_map import SourcePosition, SourceSpan
from ..statements import _normalize_friendly_statement, process_assignment_or_define
from ..symbols import replace_symbol_shortcuts
from ..variables import check_undefined_vars, replace_defines, replace_vars


def _extract_p_segments(text):
    """Split text into (is_raw, content) segments for balanced *p(...).

    Finds every ``*p(`` with depth-aware paren matching. Unclosed
    ``*p(`` is left as normal text so later passes can warn.
    """
    segs = []
    pos = 0
    pat = re.compile(r'\*p\(')
    while True:
        m = pat.search(text, pos)
        if not m:
            segs.append((False, text[pos:]))
            break
        if m.start() > pos:
            segs.append((False, text[pos:m.start()]))
        start = m.end()
        depth = 1
        i = start
        while i < len(text) and depth > 0:
            if text[i] == '(':
                depth += 1
            elif text[i] == ')':
                depth -= 1
            i += 1
        if depth != 0:
            segs.append((False, text[m.start():]))
            break
        segs.append((True, text[start:i - 1]))
        pos = i
    return segs


def _first_unescaped_bs(text):
    """Index of first unescaped ``\\`` (``\\\\`` ignored), or None."""
    i, n = 0, len(text)
    while i < n:
        if text[i] == '\\':
            if i + 1 < n and text[i + 1] == '\\':
                i += 2
                continue
            return i
        i += 1
    return None


def _detection_text(raw):
    """Copy of *raw* with ``*p(...)`` raw spans blanked (length-preserved).

    Used only to locate math delimiters so a backslash inside ``*p()``
    never toggles math mode. Offsets match the original string.
    """
    chars = list(raw)
    pos = 0
    pat = re.compile(r'\*p\(')
    while True:
        m = pat.search(raw, pos)
        if not m:
            break
        depth = 1
        i = m.end()
        while i < len(raw) and depth > 0:
            if raw[i] == '(':
                depth += 1
            elif raw[i] == ')':
                depth -= 1
            i += 1
        if depth != 0:
            break
        for j in range(m.start(), i):
            chars[j] = ' '
        pos = i
    return ''.join(chars)


def _expand_tables_and_matrices(ctx, text, line_no, depth):
    """Expand *table/*matrix/*mat calls to Typst, protected by placeholders.

    Runs AFTER vars/calc/inline-math (like math commands) so variables
    holding tables still expand; per-cell rendering re-applies the full
    pipeline (tables) or math cleaning (matrices) so variables inside
    cells work too. Returns (new_text, {placeholder: typst}).
    """
    placeholders = {}
    idx = 0
    pos = 0
    out = []
    table_seen = {}
    while True:
        found = _tables.find_next_call(text, pos)
        if not found:
            out.append(text[pos:])
            break
        if found[0] == 'unclosed':
            # Tagged union: 'unclosed' results carry a different arity.
            _, name, call_start, inner_start, _, _ = found  # pyright: ignore[reportAssignmentType]
            occurrence = table_seen.get(name, 0)
            table_seen[name] = occurrence + 1
            col, end_col = source_col_for(line_no, _call_pattern(name), occurrence)
            report(
                'Warning', line_no,
                f'unclosed *{name}(... — '
                f'missing closing parenthesis',
                col=col, end_col=end_col,
            )
            out.append(text[pos:inner_start])
            pos = inner_start
            continue
        name, call_start, _inner_start, call_end, inner_raw = found  # pyright: ignore[reportAssignmentType]
        table_seen[name] = table_seen.get(name, 0) + 1
        out.append(text[pos:call_start])
        if _tables.is_table_call(name):
            grid_raw = _tables.parse_grid(inner_raw)
            norm = _tables.normalize_grid(grid_raw, line_no, 'table')
            if norm is None:
                out.append(text[call_start:call_end])
                pos = call_end
                continue
            rendered = []
            for row in norm:
                r_out = []
                for cell_raw in row:
                    if not cell_raw.strip():
                        r_out.append('')
                        continue
                    # Full text pipeline per cell (nested tables OK).
                    r_out.append(
                        _render_text_line(
                            ctx, cell_raw, line_no, _table_depth=depth + 1
                        )
                    )
                rendered.append(r_out)
            typ = _tables.build_table_typst(rendered)
            ph = f'\x07{idx}\x07'
            idx += 1
            placeholders[ph] = typ
            out.append(ph)
            pos = call_end
        else:
            grid_raw = _tables.parse_grid(inner_raw)
            norm = _tables.normalize_grid(grid_raw, line_no, 'matrix')
            if norm is None:
                out.append(text[call_start:call_end])
                pos = call_end
                continue
            rendered = []
            for row in norm:
                r_out = []
                for cell_raw in row:
                    if not cell_raw.strip():
                        r_out.append('')
                        continue
                    if re.search(r'\*image\s*\(', cell_raw):
                        col, end_col = source_col_for(line_no, _call_pattern('image'), 0)
                        report(
                            'Warning', line_no,
                            f'*{name}(...) cell '
                            f'contains *image(...) — images are text mode; '
                            f'only math commands are supported inside '
                            f'matrices — leaving as-is',
                            col=col, end_col=end_col,
                        )
                    if re.search(
                        r'(?<![A-Za-z0-9_*\\])\*'
                        r'(newpage|pagebreak)(?![A-Za-z0-9_\-])', cell_raw
                    ):
                        col, end_col = source_col_for(
                            line_no,
                            r'(?<![A-Za-z0-9_*\\])\*(newpage|pagebreak)'
                            r'(?![A-Za-z0-9_\-])', 0)
                        report(
                            'Warning', line_no,
                            f'*{name}(...) cell '
                            f'contains a page break — page breaks are text '
                            f'mode; only math commands are supported '
                            f'inside matrices — leaving as-is',
                            col=col, end_col=end_col,
                        )
                    if re.search(r'\*(table|matrix|mat)\s*\(', cell_raw):
                        col, end_col = source_col_for(
                            line_no, r'\*(table|matrix|mat)\s*\(', 0)
                        report(
                            'Warning', line_no,
                            f'*{name}(...) cell '
                            f'contains a nested table/matrix — only math '
                            f'commands are supported inside matrices',
                            col=col, end_col=end_col,
                        )
                    r_out.append(clean_inner_math(ctx, cell_raw, line_no=line_no))
                rendered.append(r_out)
            typ = f'${_tables.build_matrix_math_inner(rendered)}$'
            ph = f'\x07{idx}\x07'
            idx += 1
            placeholders[ph] = typ
            out.append(ph)
            pos = call_end
    return ''.join(out), placeholders


def _expand_plots(ctx, text, line_no, _allow=True):
    """Expand ``*plot(expression ; xmin ; xmax)`` to ``#image(...)``.

    Each plot is rendered to ``<stem>-plot-<n>.svg`` next to the
    intermediate ``.typ`` file (see ``ctx.plot_dir``/``ctx.plot_stem``)
    and referenced by basename so the Typst build stays relocatable.
    Failures never abort the build: a ``[Plot Error: ...]`` literal is
    emitted and reported on stderr, mirroring ``calc()`` error UX.
    Returns (new_text, {placeholder: typst}).
    """
    placeholders = {}
    idx = 0
    pos = 0
    out = []
    plot_seen = 0
    while True:
        found = _plots.find_next_plot_call(text, pos)
        if not _allow:
            # Codegen-time phases (document title) must not write files.
            if found is None:
                out.append(text[pos:])
                break
            if found[0] == 'unclosed':
                _, call_start = found[0], found[1]
                out.append(text[pos:call_start])
                col, end_col = source_col_for(line_no, _call_pattern('plot'), plot_seen)
                report(
                    'Error', line_no,
                    '*plot(...) is not allowed '
                    'in *doc_title — dropped',
                    col=col, end_col=end_col,
                )
                out.append('[Plot Error: *plot(...) is not allowed in *doc_title]')
                plot_seen += 1
                pos = len(text)
                continue
            call_start, call_end = found[0], found[2]
            out.append(text[pos:call_start])
            col, end_col = source_col_for(line_no, _call_pattern('plot'), plot_seen)
            report(
                'Error', line_no,
                '*plot(...) is not allowed '
                'in *doc_title — dropped',
                col=col, end_col=end_col,
            )
            out.append('[Plot Error: *plot(...) is not allowed in *doc_title]')
            plot_seen += 1
            pos = call_end
            continue
        if not found:
            out.append(text[pos:])
            break
        if found[0] == 'unclosed':
            # Tagged union: 'unclosed' results carry a different arity.
            _, call_start, inner_start, _, _ = found  # pyright: ignore[reportAssignmentType]
            col, end_col = source_col_for(line_no, _call_pattern('plot'), plot_seen)
            plot_seen += 1
            report(
                'Warning', line_no,
                'unclosed *plot(... — '
                'missing closing parenthesis',
                col=col, end_col=end_col,
            )
            out.append(text[pos:inner_start])
            pos = inner_start
            continue
        _call_start, _inner_start, call_end, inner_raw = found  # pyright: ignore[reportAssignmentType]
        col, end_col = source_col_for(line_no, _call_pattern('plot'), plot_seen)
        plot_seen += 1
        out.append(text[pos:_call_start])
        args = split_top_level_args(inner_raw)
        err = None
        if len(args) != 3:
            err = (f'*plot(...) needs 3 arguments: expression ; xmin ; xmax '
                   f'(got {len(args)})')
        elif not args[0].strip():
            err = '*plot(...) needs an expression to plot'
        elif not args[1].strip() or not args[2].strip():
            err = '*plot(...) needs xmin and xmax bounds'
        if err is None:
            try:
                xmin = _plots.evaluate_bound(ctx, args[1])
                xmax = _plots.evaluate_bound(ctx, args[2])
            except ValueError as e:
                err = f'*plot(...) invalid bounds: {e}'
                xmin = xmax = None
            else:
                if xmin >= xmax:
                    err = (f'*plot(...) needs xmin < xmax '
                           f'(got {xmin} >= {xmax})')
        if err is not None:
            report('Error', line_no, err, col=col, end_col=end_col)
            out.append(f'[Plot Error: {err}]')
            pos = call_end
            continue
        ctx.plot_index = int(getattr(ctx, 'plot_index', 0) or 0) + 1
        plot_dir = getattr(ctx, 'plot_dir', None) or os.getcwd()
        plot_stem = getattr(ctx, 'plot_stem', None) or 'doc'
        fname = _plots.plot_filename(plot_stem, ctx.plot_index)
        fpath = os.path.join(plot_dir, fname)
        try:
            _plots.render_plot_svg(ctx, args[0], xmin, xmax, fpath)
        except ValueError as e:
            report('Error', line_no, f'*plot(...) {e}', col=col, end_col=end_col)
            out.append(f'[Plot Error: {e}]')
            pos = call_end
            continue
        except Exception as e:
            report('Error', line_no, f'*plot(...) failed: {e}',
                   col=col, end_col=end_col)
            out.append(f'[Plot Error: {e}]')
            pos = call_end
            continue
        ph = f'\x06{idx}\x06'
        idx += 1
        placeholders[ph] = f'#image("{fname}", width: 80%)'
        out.append(ph)
        pos = call_end
    return ''.join(out), placeholders


DOC_TITLE_NAMES = ('doc_title', 'doc-title', 'doctitle', 'title')

_DOC_TITLE_OPEN_RE = re.compile(r'^\*(doc_title|doc-title|doctitle|title)\s*\(')


def _match_doc_title(line):
    """Match a top-level ``*doc_title(...)`` control line.

    Returns None when *line* is not a doc-title opener, otherwise
    ('ok', name, inner_raw) or ('unclosed', name). The whole line must
    be a single call (trailing whitespace allowed) so titles containing
    parentheses still parse via depth-aware matching.
    """
    m = _DOC_TITLE_OPEN_RE.match(line)
    if not m:
        return None
    name = m.group(1)
    open_paren = m.end() - 1
    depth = 0
    in_quote = False
    for i in range(open_paren, len(line)):
        ch = line[i]
        if ch == '"' and (i == 0 or line[i - 1] != '\\'):
            in_quote = not in_quote
            continue
        if in_quote:
            continue
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0:
                inner_raw = line[open_paren + 1:i]
                tail = line[i + 1:].strip()
                if tail:
                    return None
                return ('ok', name, inner_raw)
    return ('unclosed', name)


def _doc_title_plain(ctx, raw):
    """Plain-text title for ``#set document(title: ...)`` metadata.

    Expands variables/defines/calc and symbol shortcuts so the PDF
    properties show readable text (``*alpha`` -> ``α``), then strips
    Typst math wrappers. Falls back to the default title when empty.
    """
    from ..symbols import replace_symbol_shortcuts

    s = replace_vars(ctx, raw)
    _u_ph = {}
    if '://' in s:
        # Raw restore: this path builds an already-escaped metadata
        # string, not typst content.
        s, _u_ph = mask_urls(s, escape=False)
    s = replace_defines(ctx, s)
    s = apply_calc_in_string(ctx, s)
    s = replace_symbol_shortcuts(s)
    if _u_ph:
        s = restore_urls(s, _u_ph)
    s = s.replace('$', '').strip()
    s = re.sub(r'\s+', ' ', s)
    return s or 'Easy Math Document'


def _escape_doc_title_brackets(rendered):
    """Escape ``[``/``]`` outside ``$...$`` so a title stays inside ``[...]``.

    Generated markup spans (e.g. ``#strong[...]`` from a styled title)
    are left intact.
    """
    from ..escaping import escape_brackets_outside_math
    return escape_brackets_outside_math(rendered)


DOC_FONT_NAMES = ('doc_font', 'doc-font', 'docfont')

_DOC_FONT_OPEN_RE = re.compile(r'^\*(doc_font|doc-font|docfont)\s*\(')

_DOC_FONT_FAMILY_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _\-]*$')
_DOC_FONT_SIZE_RE = re.compile(r'^(\d+(?:\.\d+)?)\s*(pt|mm|cm|in|em)?$')

DEFAULT_DOC_FONT_SIZE = '12pt'


def _match_doc_font(line):
    """Match a top-level ``*doc_font(...)`` control line.

    Returns None when *line* is not a doc-font opener, otherwise
    ('ok', name, inner_raw) or ('unclosed', name). Same depth-aware
    matching as :func:`_match_doc_title`.
    """
    m = _DOC_FONT_OPEN_RE.match(line)
    if not m:
        return None
    name = m.group(1)
    open_paren = m.end() - 1
    depth = 0
    in_quote = False
    for i in range(open_paren, len(line)):
        ch = line[i]
        if ch == '"' and (i == 0 or line[i - 1] != '\\'):
            in_quote = not in_quote
            continue
        if in_quote:
            continue
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0:
                inner_raw = line[open_paren + 1:i]
                tail = line[i + 1:].strip()
                if tail:
                    return None
                return ('ok', name, inner_raw)
    return ('unclosed', name)


def _parse_doc_font(inner_raw):
    """Split ``family [; size]`` into (family, size) or (None, error).

    Only a top-level ``;`` separates the arguments so commas inside
    family names (e.g. ``DejaVu Sans``) survive. Size defaults to
    :data:`DEFAULT_DOC_FONT_SIZE`; a bare number means points.
    """
    depth = 0
    in_quote = False
    for i, ch in enumerate(inner_raw):
        if ch == '"' and (i == 0 or inner_raw[i - 1] != '\\'):
            in_quote = not in_quote
        elif not in_quote:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth = max(0, depth - 1)
            elif ch == ';' and depth == 0:
                return inner_raw[:i].strip(), inner_raw[i + 1:].strip()
    return inner_raw.strip(), ''


def _valid_doc_font_family(family):
    """A Typst-safe font family name, or None when invalid."""
    text = (family or '').strip().strip('"')
    if _DOC_FONT_FAMILY_RE.match(text):
        return re.sub(r'\s+', ' ', text)
    return None


def _valid_doc_font_size(size):
    """A Typst length like ``12pt`` (bare numbers mean points), or None."""
    m = _DOC_FONT_SIZE_RE.match((size or '').strip())
    if not m:
        return None
    number, unit = m.group(1), m.group(2) or 'pt'
    try:
        if float(number) <= 0:
            return None
    except ValueError:
        return None
    return f'{number}{unit}'


def _eml_line_span(source_file, start_1based, end_1based, raw_lines):
    """Whole-line ``.eml`` span (0-based, code-point columns).

    Uses the original (pre-comment-strip) *raw_lines* for column widths
    so editor navigation lands on the visible line. Empty/missing lines
    map to a zero-width start-of-line span (still resolvable by line).
    """
    try:
        s = max(1, int(start_1based)) - 1
    except (TypeError, ValueError):
        s = 0
    try:
        e = max(1, int(end_1based)) - 1
    except (TypeError, ValueError):
        e = s
    if e < s:
        s, e = e, s
    def _width(idx):
        try:
            text = raw_lines[idx]
        except (IndexError, TypeError):
            return 0
        if not isinstance(text, str):
            return 0
        return len(text)
    return SourceSpan(
        source_file=source_file,
        start=SourcePosition(s, 0),
        end=SourcePosition(e, _width(e)),
    )


def _render_text_line(ctx, raw, line_no, _table_depth=0, _side_effects=True):
    """Run the text pipeline for one logical (single-line) text unit.

    Handles ``*p(...)`` raw segments and balanced ``\\ ... \\`` inline
    math pairs. Callers guarantee no cross-line unclosed math remains.
    A lone unescaped ``\\`` produces an unclosed-math diagnostic and is
    left for Typst escaping.
    """
    if _table_depth > 20:
        report(
            'Warning', line_no,
            'table/matrix nested too deep — '
            'leaving as-is',
        )
        return raw
    # --- 1. *p(...): raw passthrough segments (balanced parens, multiple
    # per line allowed). Raw parts bypass all later rules; surrounding
    # text flows through the normal pipeline. Bare p(...) is text.
    p_segs = _extract_p_segments(raw)
    for is_raw, content in p_segs:
        if not is_raw and '*p(' in content:
            col, end_col = source_col_for(line_no, r'\*\s*p\s*\(', 0)
            report(
                'Warning', line_no,
                'unclosed *p( — treated as plain text',
                col=col, end_col=end_col,
            )
            break
    if any(is_raw for is_raw, _ in p_segs):
        placeholders = {}
        text = ''
        for k, (is_raw, content) in enumerate(p_segs):
            if is_raw:
                # Digit-only placeholder: define names must match
                # [A-Za-z_][A-Za-z0-9_]* so replace_defines can never
                # rewrite it (old \x00P{k}\x00 collided with define(P1)).
                ph = f'\x01{k}\x01'
                placeholders[ph] = escape_typst_outside_math(content)
                text += ph
            else:
                text += content
    else:
        text = raw
        placeholders = {}

    # 1b. Mask bare URLs: symbol/subscript/undefined-var passes must not
    # rewrite what users paste verbatim. Restored (escaped) after the
    # escape step below.
    url_placeholders = {}
    if '://' in text:
        text, url_placeholders = mask_urls(text)

    # Protect literal user '$' so later $...$ splits only see generated
    # math. Without this, "cost $5 and $x" pairs into a fake math span
    # that skips escaping (injection/bypass). Digit-only placeholders
    # are immune to define substitution.
    dollar_placeholders = {}
    if '$' in text:
        parts = text.split('$')
        text = parts[0]
        for k, seg in enumerate(parts[1:], start=0):
            ph = f'\x05{k}\x05'
            dollar_placeholders[ph] = ph
            text += ph + seg
        # Note: split removed the '$' chars; each becomes a placeholder.

    # 2. Substitute variables <var>
    text = replace_vars(ctx, text)

    # 3. Check for undefined variables (hard error)
    text = check_undefined_vars(text, line_no, ctx)

    # 4. Substitute defines
    text = replace_defines(ctx, text)

    # 5. Evaluate calc()
    text = apply_calc_in_string(ctx, text, line_no=line_no)

    # 5b. Inline math \\ ... \\ (balanced pairs on this line).
    math_placeholders = {}
    m_idx = 0
    while True:
        opening = _first_unescaped_bs(text)
        if opening is None:
            break
        closing = _first_unescaped_bs(text[opening + 1:])
        if closing is None:
            col, end_col = last_unescaped_bs_col(line_no)
            report(
                'Error', line_no,
                'unclosed math delimiter '
                '\\ ... \\ — missing closing \\.',
                col=col, end_col=end_col,
            )
            break
        closing += opening + 1
        inner_raw = text[opening + 1:closing]
        tail = text[closing + 1:]
        wrapped = process_math_inner(ctx, inner_raw, line_no)
        # Digit-only placeholder (see *p() above): immune to
        # bare-word define substitution (old \x00M{i}\x00 matched \bM0\b).
        ph = f'\x00{m_idx}\x02'
        m_idx += 1
        math_placeholders[ph] = wrapped
        text = text[:opening] + ph + tail

    # 5c. Determinants (*det). Runs BEFORE tables/matrices so a
    # *matrix(...) argument is still source text (the tables pass
    # would expand it first, hiding it behind a placeholder).
    # Nested det (matrix cells, math args) is handled by the math
    # cleaners; the step-6 call below is a harmless idempotent cover.
    if _table_depth <= 20:
        text = replace_det_calls(text, ctx, line_no=line_no)

    # 5d. Tables and matrices (*table / *matrix / *mat). Runs after
    # vars/calc/inline-math (like math commands) so <vars> holding
    # tables still expand; cells re-render via the full pipeline.
    table_placeholders = {}
    if _table_depth <= 20:
        text, table_placeholders = _expand_tables_and_matrices(
            ctx, text, line_no, _table_depth
        )

    # 5e. Function plots (*plot). Same placeholder discipline as
    # tables: the SVGs are written next to the .typ file and only the
    # basename is embedded, so the Typst build stays relocatable.
    plot_placeholders = {}
    if _table_depth <= 20:
        text, plot_placeholders = _expand_plots(
            ctx, text, line_no, _allow=_side_effects)

    # 5f. Text commands (*bold/*italic/*underline, *newpage, *image).
    # Runs after vars/calc/plots (like math commands) so <vars>
    # holding styled text still expand; styling args re-render through
    # the full pipeline (nesting, variables, calc and math work
    # inside). Placeholders protect the #-markup through escaping.
    tc_placeholders = {}
    if _table_depth <= 20:
        text, tc_placeholders = _textcmds.expand_text_commands(
            ctx, text, line_no,
            lambda arg: _render_text_line(
                ctx, arg, line_no, _table_depth=_table_depth + 1,
                _side_effects=_side_effects),
            _table_depth,
            _allow_effects=_side_effects,
        )

    # 6. Math constructs (friendly aliases + bare calls first).
    text = normalize_friendly_calls(text, ctx.registry)
    for fn_name, fn_min, fn_fmt in math_call_specs(ctx):
        text = replace_math_call(text, fn_name, fn_min, fn_fmt, line_no=line_no)
    text = replace_int_calls(text, ctx, line_no=line_no)
    text = replace_diff_calls(text, ctx, line_no=line_no)
    text = replace_cases_call(text, ctx, line_no=line_no)
    text = replace_det_calls(text, ctx, line_no=line_no)
    text = replace_set_calls(text, ctx, line_no=line_no)
    text = replace_align_calls(text, ctx, line_no=line_no)
    text = replace_vec_calls(text, ctx, line_no)

    # 7. Warn about unknown *command(...)
    warn_unknown_commands(text, line_no, ctx.registry)

    # 8. *pi, *infinity
    text = re.sub(r'\*pi\b', '$pi$', text)
    text = re.sub(r'\*infinity\b', '$infinity$', text)

    # 9. Merge/clean adjacent math blocks
    text = merge_math(text)

    # 10. Subscript notation A_1 / a_ij (outside math blocks only)
    tokens_for_index = re.split(r'(\$.*?\$)', text)
    for i, tok in enumerate(tokens_for_index):
        if not (tok.startswith('$') and tok.endswith('$') and len(tok) >= 2):
            # Single-letter base only (A_1, x_n): avoids corrupting
            # snake_case words like my_file. Chained A_1_2 is one index.
            tokens_for_index[i] = re.sub(
                r'\b([A-Za-z])_([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*)\b', index_replacer, tok
            )
    text = ''.join(tokens_for_index)

    # 11. Symbol shortcuts (outside math blocks only)
    tokens_for_sym = re.split(r'(\$.*?\$)', text)
    for i, tok in enumerate(tokens_for_sym):
        if not (tok.startswith('$') and tok.endswith('$') and len(tok) >= 2):
            tokens_for_sym[i] = replace_symbol_shortcuts(tok)
    text = ''.join(tokens_for_sym)

    # 12. Apply multiplication symbol outside math blocks
    tokens = re.split(r'(\$.*?\$)', text)
    if ctx.mult_sym != '*':
        # Protect *command( spans (unknown/geometry outside draw) so their
        # leading '*' is not corrupted into the multiplication glyph.
        _cmd_prot = {}

        def _protect_cmd(m):
            ph = f'\x03{len(_cmd_prot)}\x04'
            _cmd_prot[ph] = m.group(0)
            return ph

        for i, token in enumerate(tokens):
            if not (token.startswith('$') and token.endswith('$') and len(token) >= 2):
                tokens[i] = re.sub(r'\*[A-Za-z][A-Za-z0-9_\-]*\s*\(', _protect_cmd, token)
        for i, token in enumerate(tokens):
            if not (token.startswith('$') and token.endswith('$') and len(token) >= 2):
                # Spaced replacement: 2*3 -> '2 . 3' (not '2.5'-style
                # corruption to '2.3'), 2 * 3 stays '2 . 3'.
                tokens[i] = re.sub(r'\s*\*\s*', f' {ctx.mult_sym} ', token)
        text = ''.join(tokens)
        for ph, orig in _cmd_prot.items():
            text = text.replace(ph, orig)
    else:
        text = ''.join(tokens)

    # 13. Escape special Typst syntax characters outside math blocks
    # (user '$' are placeholders here; generated $...$ are preserved).
    text = escape_typst_outside_math(text, escape_dollar=True)
    if url_placeholders:
        text = restore_urls(text, url_placeholders)
    # Restore tables/matrices first so inner $/math placeholders kept
    # inside them are still restored by the steps below.
    for ph, typ in table_placeholders.items():
        text = text.replace(ph, typ)
    for ph, typ in plot_placeholders.items():
        text = text.replace(ph, typ)
    for ph, typ in tc_placeholders.items():
        text = text.replace(ph, typ)
    # Restore literal dollars as escaped Typst dollars.
    for ph in dollar_placeholders:
        text = text.replace(ph, r'\$')

    for ph, raw_content in placeholders.items():
        text = text.replace(ph, raw_content)
    for ph, wrapped in math_placeholders.items():
        text = text.replace(ph, wrapped)

    return text


def _try_friendly_block(ctx, line, line_no):
    """Render markdown-friendly block syntax to Typst, or None.

    - ``# Title`` / ``## Sub`` / ``### Subsub`` -> ``= Title`` etc.
    - ``= Title`` / ``== Sub`` (Typst headings) stay headings.
    - ``- item`` / ``+ item`` -> Typst lists (not escaped literals).
    - ``1. item`` -> Typst enumeration.
    Inner text flows through the normal text pipeline so variables,
    calc, math and symbols keep working inside headings/lists.
    Returns the Typst line or None when *line* is not a friendly block.
    """
    m = re.match(r'^(#{1,3})\s+(.*\S)\s*$', line)
    if m:
        level = len(m.group(1))
        inner = _render_text_line(ctx, m.group(2), line_no)
        return f"{'=' * level} {inner}"
    m = re.match(r'^(=+)\s+(.*\S)\s*$', line)
    if m:
        inner = _render_text_line(ctx, m.group(2), line_no)
        return f"{m.group(1)} {inner}"
    m = re.match(r'^([-+])\s+(.*\S)\s*$', line)
    if m:
        inner = _render_text_line(ctx, m.group(2), line_no)
        return f"{m.group(1)} {inner}"
    m = re.match(r'^(\d+)\.\s+(.*\S)\s*$', line)
    if m:
        inner = _render_text_line(ctx, m.group(2), line_no)
        # Preserve the original number for readability; Typst auto-numbers.
        return f"{m.group(1)}. {inner}"
    return None


def _parse_draw_safe(block_text, line_no=None):
    """Parse a draw block without ever crashing the build.

    Returns Typst output; on hard failure emits a comment placeholder
    and reports [Error] so compile_ezmath returns False upstream.
    """
    try:
        import geometry
    except ImportError:
        try:
            from .. import geometry  # pyright: ignore[reportAttributeAccessIssue]  # embedded layout only
        except ImportError as e:
            report('Error', line_no or None,
                   f'geometry support missing ({e}) — draw skipped')
            return '// [Error] draw skipped: geometry support missing'
    try:
        return geometry.parse_draw_block(block_text)
    except Exception as e:
        report('Error', line_no or None, f'invalid *draw block ({e})')
        return f'// [Error] invalid draw block: {e}'


def _is_draw_error_placeholder(out_line):
    return out_line.startswith('// [Error]')


def _render_math_inner_multiline(ctx, full_raw, line_no):
    """Substitute vars/defines/calc then convert a multiline math body."""
    # Protect *p(...) raw spans so they bypass math processing, mirroring
    # the single-line path.
    p_segs = _extract_p_segments(full_raw)
    if any(is_raw for is_raw, _ in p_segs):
        out_parts = []
        for is_raw, content in p_segs:
            if is_raw:
                out_parts.append(escape_typst_outside_math(content))
            elif not content.strip():
                out_parts.append(content)
            else:
                _u_sub, _u_ph = mask_urls(content) if '://' in content else (content, {})
                sub = replace_vars(ctx, _u_sub)
                sub = check_undefined_vars(sub, line_no, ctx)
                sub = replace_defines(ctx, sub)
                sub = apply_calc_in_string(ctx, sub, line_no=line_no)
                if _u_ph:
                    sub = restore_urls(sub, _u_ph)
                out_parts.append(process_math_inner(ctx, sub, line_no))
        return ' '.join(p for p in out_parts if p != '').strip()
    _u_raw, _u_ph = mask_urls(full_raw) if '://' in full_raw else (full_raw, {})
    sub = replace_vars(ctx, _u_raw)
    sub = check_undefined_vars(sub, line_no, ctx)
    sub = replace_defines(ctx, sub)
    sub = apply_calc_in_string(ctx, sub, line_no=line_no)
    if _u_ph:
        sub = restore_urls(sub, _u_ph)
    return process_math_inner(ctx, sub, line_no)
