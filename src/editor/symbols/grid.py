"""Dynamic table/matrix grid helpers."""

import re

from .model import Symbol, SymbolField, _req


# ----------------------------------------------------------------------

#: Palette ids whose dialogs edit an NxM grid of ``r{row}c{col}`` cells.
GRID_SYMBOLS = frozenset({'table', 'matrix', 'det'})

#: Preserved 2x2 placeholders (Add row/cell must not change these).
TABLE_BASE_CELLS = {
    (1, 1): 'Name', (1, 2): 'Age',
    (2, 1): 'Alice', (2, 2): '20',
}
MATRIX_BASE_CELLS = {
    (1, 1): '1', (1, 2): '2',
    (2, 1): '3', (2, 2): '4',
}

_GRID_KEY_RE = re.compile(r'^r(\d+)c(\d+)$')


def is_grid_symbol(symbol: Symbol | str) -> bool:
    """True when *symbol* (or palette id) edits a table/matrix grid."""
    name = symbol.name if isinstance(symbol, Symbol) else symbol
    return name in GRID_SYMBOLS


def _grid_shape_of_keys(keys) -> tuple[int, int]:
    rows, cols = 0, 0
    for key in keys:
        m = _GRID_KEY_RE.match(key)
        if m:
            rows = max(rows, int(m.group(1)))
            cols = max(cols, int(m.group(2)))
    return rows, cols


def grid_shape_of_fields(fields) -> tuple[int, int]:
    """(rows, cols) inferred from ``r{row}c{col}`` field keys."""
    return _grid_shape_of_keys(f.key for f in fields)


def grid_shape_of_values(values: dict | None) -> tuple[int, int]:
    """(rows, cols) inferred from ``r{row}c{col}`` value keys."""
    return _grid_shape_of_keys((values or {}).keys())


def make_grid_fields(name: str, rows: int, cols: int) -> list[SymbolField]:
    """Field list for an RxC table/matrix grid (row-major order).

    The default 2x2 placeholders are preserved (Name/Age/Alice/20 for
    tables, 1/2/3/4 for matrices); extra table cells hint ``R{r}C{c}``,
    extra matrix cells continue numbering from 5. All fields required.
    """
    rows, cols = int(rows), int(cols)
    if rows < 1 or cols < 1:
        from . import i18n
        raise ValueError(i18n.tr('validate.grid_dims'))
    if name == 'table':
        base = TABLE_BASE_CELLS
    elif name in ('matrix', 'det'):
        base = MATRIX_BASE_CELLS
    else:
        raise ValueError(f'not a grid symbol: {name!r}')
    extra = sorted(
        (r, c)
        for r in range(1, rows + 1)
        for c in range(1, cols + 1)
        if (r, c) not in base
    )
    numbering = {pos: str(5 + i) for i, pos in enumerate(extra)}
    fields: list[SymbolField] = []
    for r in range(1, rows + 1):
        for c in range(1, cols + 1):
            if (r, c) in base:
                placeholder = base[(r, c)]
            elif name == 'table':
                placeholder = f'R{r}C{c}'
            else:
                placeholder = numbering[(r, c)]
            fields.append(_req(f'r{r}c{c}', f'Row {r} Col {c}', placeholder))
    return fields
