"""Compatibility shim for :mod:`common.positions`.

The position helpers moved to :mod:`common.positions` so the compiler and
LSP can use them without importing the editor package. This module stays
as a thin re-export for existing imports such as
``from editor.positions import to_lsp_offset``; new code should import
from :mod:`common.positions` directly.
"""

from common.positions import (
    _coerce_int,
    format_diagnostic,
    line_col_to_offset,
    to_code_point_offset,
    to_lsp_offset,
    utf16_units,
)

__all__ = [
    '_coerce_int',
    'format_diagnostic',
    'line_col_to_offset',
    'to_code_point_offset',
    'to_lsp_offset',
    'utf16_units',
]
