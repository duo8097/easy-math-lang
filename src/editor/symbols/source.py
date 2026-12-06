"""Source generation and insertion math (Qt-free)."""

from __future__ import annotations

from .grid import _GRID_KEY_RE
from .model import Symbol, _CUSTOM_SYMBOLS
from .query import get_symbol
from .validation import validate_fields


def _v(values: dict, key: str) -> str:
    return (values or {}).get(key, '').strip()


def _generic_args(sym: Symbol, vals: dict) -> list[str]:
    """Field values in order, skipping empty optionals (already validated)."""
    args: list[str] = []
    for f in sym.fields:
        v = _v(vals, f.key)
        if v:
            args.append(v)
        elif f.required:
            # validate_fields guarantees this cannot happen, but keep the
            # generator total instead of emitting an empty argument.
            args.append(v)
    return args


def _build_grid_source(command: str, vals: dict) -> str:
    """Build ``*table``/``*matrix`` source for an arbitrary RxC grid.

    Shape is inferred from ``r{row}c{col}`` value keys (shared by table
    and matrix): ``;`` separates cells, ``|`` separates rows. Every cell
    in the rectangle must be present and non-empty (required-cell
    validation), matching the dialog's required fields.
    """
    cells: dict[tuple[int, int], str] = {}
    for key in (vals or {}):
        m = _GRID_KEY_RE.match(key)
        if m:
            cells[(int(m.group(1)), int(m.group(2)))] = _v(vals, key)
    if not cells:
        from .. import i18n
        raise ValueError(i18n.tr('validate.no_grid_cells', command=command))
    rows = max(r for r, _ in cells)
    cols = max(c for _, c in cells)
    from .. import i18n

    missing = [
        i18n.tr('validate.grid_cell', row=r, col=c)
        for r in range(1, rows + 1)
        for c in range(1, cols + 1)
        if not cells.get((r, c), '')
    ]
    if missing:
        raise ValueError('; '.join(missing))
    row_strs = [
        ' ; '.join(cells[(r, c)] for c in range(1, cols + 1))
        for r in range(1, rows + 1)
    ]
    return f"*{command}({' | '.join(row_strs)})"


def _generic_build(sym: Symbol, vals: dict) -> str:
    """Build ``*cmd(a ; b)`` (optionally ``*draw``-wrapped) from metadata.

    The command name and field order live on the Symbol; the canonical
    ``;`` separator matches the compiler's friendly splitter (commas
    also work, but ``;`` keeps ``100,000``-style numbers intact).
    """
    assert sym.command
    inner = f"*{sym.command}({' ; '.join(_generic_args(sym, vals))})"
    if sym.wrap_draw:
        return f"*draw({inner})"
    return inner


def cursor_offset_for_insert(symbol: Symbol | str, text: str) -> int:
    """Caret offset inside *text* (defaults to the end).

    Only the draw skeleton sets an explicit offset so follow-up typing
    stays inside the ``*draw(...)`` block; dialog results already carry
    their arguments, so ending at the end is the useful position.
    """
    sym = get_symbol(symbol) if isinstance(symbol, str) else symbol
    if sym.cursor_offset is None:
        return len(text or '')
    try:
        off = int(sym.cursor_offset)
    except (TypeError, ValueError):
        return len(text or '')
    return max(0, min(off, len(text or '')))


def build_source(symbol: Symbol | str, values: dict | None = None) -> str:
    """Generate Easy Math Lang source for *symbol*.

    Raises ValueError when required fields are missing/invalid.
    Direct (dialog-free) symbols ignore *values* and return their
    ``insert_text`` verbatim.
    """
    sym = get_symbol(symbol) if isinstance(symbol, str) else symbol
    vals = dict(values or {})
    if not sym.requires_dialog:
        if sym.insert_text is None:
            raise ValueError(f'symbol {sym.name!r} has no insert text')
        return sym.insert_text
    errors = validate_fields(sym, vals)
    if errors:
        raise ValueError('; '.join(errors))
    n = sym.name
    # Bespoke shapes (kept explicit; everything else flows through the
    # generic ``*command`` builder above so compiler syntax is not
    # repeated per command).
    if n == 'calc':
        return f"calc({_v(vals, 'expression')})"
    if n == 'var-def':
        return f"<{_v(vals, 'name')}> = {_v(vals, 'value')}"
    if n == 'define':
        return f"*define({_v(vals, 'name')} = {_v(vals, 'value')})"
    if n == 'inline-math':
        return f"\\ {_v(vals, 'expression')} \\"
    if n == 'heading':
        return f"# {_v(vals, 'title')}"
    if n == 'doc-title':
        return f"*doc_title({_v(vals, 'title')})"
    if n == 'doc-font':
        _family, _size = _v(vals, 'family'), _v(vals, 'size')
        return f"*doc_font({_family} ; {_size})" if _size else f"*doc_font({_family})"
    if n == 'list-item':
        return f"- {_v(vals, 'text')}"
    if n == 'raw-p':
        return f"*p({_v(vals, 'content')})"
    if n == 'table':
        return _build_grid_source('table', vals)
    if n == 'matrix':
        return _build_grid_source('matrix', vals)
    if n == 'det':
        return _build_grid_source('det', vals)
    if n == 'cases':
        rows = [_v(vals, 'row1'), _v(vals, 'row2')]
        row3 = _v(vals, 'row3')
        if row3:
            rows.append(row3)
        # validate_fields already ensures row1/row2 non-empty.
        return f"*cases({' | '.join(rows)})"
    if n == 'align':
        rows = [_v(vals, 'row1'), _v(vals, 'row2')]
        row3 = _v(vals, 'row3')
        if row3:
            rows.append(row3)
        # validate_fields already ensures row1/row2 non-empty.
        return f"*align({' | '.join(rows)})"
    # -- geometry: always wrapped in *draw(...) --
    if n == 'geo-point':
        name = _v(vals, 'name')
        x = _v(vals, 'x')
        y = _v(vals, 'y')
        if x and y:
            return f"*draw(*point({name} = {x}, {y}))"
        return f"*draw(*point({name}))"
    if n == 'geo-length':
        base = f"*length({_v(vals, 'a')} ; {_v(vals, 'b')})"
        value = _v(vals, 'value')
        if value:
            return f"*draw({base} = {value})"
        return f"*draw({base})"
    if n == 'geo-angle-value':
        base = f"*angle-value({_v(vals, 'a')} ; {_v(vals, 'vertex')} ; {_v(vals, 'c')})"
        value = _v(vals, 'value')
        if value:
            return f"*draw({base} = {value})"
        return f"*draw({base})"
    if sym.command and n not in _CUSTOM_SYMBOLS:
        return _generic_build(sym, vals)
    raise ValueError(f'no generator for symbol {sym.name!r}')


def apply_insert(original: str, start: int, end: int, insert: str,
                 cursor_offset: int | None = None) -> tuple[str, int]:
    """Pure insertion math (Qt-free, unit-testable).

    Replace ``original[start:end]`` with *insert* (like QTextCursor
    does when a selection exists). Returns ``(new_text, new_cursor)``
    where ``new_cursor`` sits at ``start + cursor_offset`` (or right
    after the inserted text when *cursor_offset* is None).
    Indices are clamped; reversed ranges are normalized.
    """
    text = original or ''
    insert = insert or ''
    n = len(text)
    try:
        s = int(start)
    except (TypeError, ValueError):
        s = 0
    try:
        e = int(end)
    except (TypeError, ValueError):
        e = s
    s = max(0, min(s, n))
    e = max(0, min(e, n))
    if e < s:
        s, e = e, s
    new_text = text[:s] + insert + text[e:]
    if cursor_offset is None:
        return new_text, s + len(insert)
    try:
        off = int(cursor_offset)
    except (TypeError, ValueError):
        return new_text, s + len(insert)
    return new_text, s + max(0, min(off, len(insert)))
