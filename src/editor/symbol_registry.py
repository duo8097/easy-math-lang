"""Centralized Symbol Bar metadata for Easy Math Lang.

Qt-free: pure data + source generation + validation + insertion math,
so it can be unit-tested without a display and reused by the editor,
the symbol bar, and (indirectly) the LSP/completion docs.

This module is the stable public import path. The implementation lives in
:mod:`editor.symbols`, split by responsibility:

- :mod:`editor.symbols.model` — constants, ``SymbolField``, ``Symbol``;
- :mod:`editor.symbols.grid` — dynamic table/matrix grid helpers;
- :mod:`editor.symbols.catalog` — the curated symbol table;
- :mod:`editor.symbols.query` — read-only lookups over the catalog;
- :mod:`editor.symbols.source` — source generation and insertion math;
- :mod:`editor.symbols.validation` — field validation and the one-time
  catalog cross-check.

Every public and private name is re-exported here, so existing imports such
as ``from editor.symbol_registry import build_source`` keep working.

Architecture (incremental, palette stays curated)::

    Compiler metadata  (symbols / diagnostics / geometry tables,
                        ``math_call_specs`` arities, LSP ``*_DOCS`` signatures)
      │  syntax / signature / docs  (source of truth, never duplicated here)
      ↓
    Symbol Registry    (this module: curated selection + category,
                        display, dialog fields, insertion behavior)
      │  category / display / fields / command / wrap / cursor
      ↓
    Symbol Bar         (presentational only)

The palette never auto-adds every compiler command; editors curate
which commands deserve an entry. Command names, glyphs, signatures
and descriptions are *derived* from the compiler/LSP tables above so a
glyph or signature change flows through instead of drifting.
Geometry actions always generate a full ``*draw(...)`` wrapper because
bare ``*line(...)`` outside ``*draw`` is not valid geometry.
"""

from .symbols.model import (
    CATEGORIES,
    IDENT_RE,
    POINT_NAME_RE,
    Symbol,
    SymbolField,
    _CUSTOM_SYMBOLS,
    _opt,
    _req,
)
from .symbols.grid import (
    GRID_SYMBOLS,
    MATRIX_BASE_CELLS,
    TABLE_BASE_CELLS,
    _GRID_KEY_RE,
    _grid_shape_of_keys,
    grid_shape_of_fields,
    grid_shape_of_values,
    is_grid_symbol,
    make_grid_fields,
)
from .symbols.catalog import (
    _ASCII_GLYPH,
    _WORD_GLYPH,
    _build_symbols,
    _dialog,
    _direct,
    _direct_ascii,
    _direct_word,
    _geo_dialog,
    _geo_sig_desc,
    _math_dialog,
    _math_sig_desc,
)
from .symbols.query import (
    SYMBOLS,
    _BY_NAME,
    get_symbol,
    list_categories,
    list_symbols,
    symbols_in_category,
)
from .symbols.source import (
    _build_grid_source,
    _generic_args,
    _generic_build,
    _v,
    apply_insert,
    build_source,
    cursor_offset_for_insert,
)
from .symbols.validation import (
    _cross_check,
    _math_min_args,
    logger,
    validate_fields,
)

__all__ = [
    'CATEGORIES',
    'GRID_SYMBOLS',
    'IDENT_RE',
    'MATRIX_BASE_CELLS',
    'POINT_NAME_RE',
    'SYMBOLS',
    'Symbol',
    'SymbolField',
    'TABLE_BASE_CELLS',
    '_ASCII_GLYPH',
    '_BY_NAME',
    '_CUSTOM_SYMBOLS',
    '_GRID_KEY_RE',
    '_WORD_GLYPH',
    '_build_grid_source',
    '_build_symbols',
    '_cross_check',
    '_dialog',
    '_direct',
    '_direct_ascii',
    '_direct_word',
    '_geo_dialog',
    '_geo_sig_desc',
    '_generic_args',
    '_generic_build',
    '_grid_shape_of_keys',
    '_math_dialog',
    '_math_min_args',
    '_math_sig_desc',
    '_opt',
    '_req',
    '_v',
    'apply_insert',
    'build_source',
    'cursor_offset_for_insert',
    'get_symbol',
    'grid_shape_of_fields',
    'grid_shape_of_values',
    'is_grid_symbol',
    'list_categories',
    'list_symbols',
    'logger',
    'make_grid_fields',
    'symbols_in_category',
    'validate_fields',
]
