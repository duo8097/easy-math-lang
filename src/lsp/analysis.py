"""Document analysis for the LSP, built on the existing compiler.

There is intentionally no second parser here. Analysis mirrors the
compiler pipeline (`compiler/pipeline.py`) line classification and reuses:
  - `comments.strip_comments` for comment handling,
  - `CompileContext` + `statements.process_assignment_or_define` for the
    semantic state (definitions and their values),
  - `variables.replace_vars` / `replace_defines` for substitution,
  - `calc.apply_calc_in_string` for calc() validation,
  - `diagnostics.KNOWN_COMMANDS` (+ the same unknown-command rule) and
    `geometry.parse_draw_block` (geometry diagnostics) for diagnostics.

This module is the stable public import path. The implementation lives in
:mod:`lsp.analysis_parts`, split by responsibility:

- :mod:`lsp.analysis_parts.constants` — shared regexes and word sets;
- :mod:`lsp.analysis_parts.model` — ``Diag``, ``Definition``, ``Analysis``;
- :mod:`lsp.analysis_parts.masking` — offset-preserving masking helpers;
- :mod:`lsp.analysis_parts.diagnostics` — compiler-backed validators;
- :mod:`lsp.analysis_parts.line_loop` — the line classifier and
  ``analyze_text``;
- :mod:`lsp.analysis_parts.features` — completion, hover and outline.

Every public and private name is re-exported here, so existing imports such
as ``from lsp.analysis import analyze_text`` keep working.
"""

from .analysis_parts.constants import (
    CALC_OPEN,
    CMD_CALL,
    IDENT,
    P_LINE,
    VAR_TOKEN,
    WORD_AT,
    _SYMBOL_WORDS,
)
from .analysis_parts.model import Analysis, Definition, Diag
from .analysis_parts.masking import (
    _balanced_range,
    _geometry_warning,
    _mask_calc_spans,
    _mask_known_call_spans,
    _mask_matrix_spans,
    _mask_p_segments,
    _mask_ranges,
    _unescaped_bs_positions,
)
from .analysis_parts.diagnostics import (
    _IMAGE_CALLS,
    _PLOT_CALLS,
    _STYLE_CALLS,
    _analyze_draw,
    _find_call_anchor,
    _quiet,
    _quiet_calc,
    _record_new,
    _snapshot,
    _table_shape_message,
    _validate_plot_image_styling,
    _validate_table_block,
    _validate_table_calls,
)
from .analysis_parts.line_loop import (
    _analyze_math_body,
    _analyze_text_inner,
    _known_commands,
    _uri_to_path,
    analyze_text,
)
from .analysis_parts.features import (
    _in_p_span,
    complete,
    document_symbols,
    hover,
)

__all__ = [
    'Analysis',
    'CALC_OPEN',
    'CMD_CALL',
    'Definition',
    'Diag',
    'IDENT',
    'P_LINE',
    'VAR_TOKEN',
    'WORD_AT',
    '_IMAGE_CALLS',
    '_PLOT_CALLS',
    '_STYLE_CALLS',
    '_SYMBOL_WORDS',
    '_analyze_draw',
    '_analyze_math_body',
    '_analyze_text_inner',
    '_balanced_range',
    '_find_call_anchor',
    '_geometry_warning',
    '_in_p_span',
    '_known_commands',
    '_mask_calc_spans',
    '_mask_known_call_spans',
    '_mask_matrix_spans',
    '_mask_p_segments',
    '_mask_ranges',
    '_quiet',
    '_quiet_calc',
    '_record_new',
    '_snapshot',
    '_table_shape_message',
    '_unescaped_bs_positions',
    '_uri_to_path',
    '_validate_plot_image_styling',
    '_validate_table_block',
    '_validate_table_calls',
    'analyze_text',
    'complete',
    'document_symbols',
    'hover',
]
