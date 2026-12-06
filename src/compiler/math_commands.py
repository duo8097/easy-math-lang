"""Math commands (*frac, *pow, *root, *sum, *prod, *lim, ...).

This module is the stable public import path. The implementation lives in
:mod:`compiler.math`, split by responsibility:

- :mod:`compiler.math.common` — argument splitting, aliases, comma and
  identifier rewriting;
- :mod:`compiler.math.render` — the generic depth-aware ``*name(...)``
  replacement engine;
- :mod:`compiler.math.powers` — ``*pow`` formatting;
- :mod:`compiler.math.calculus` — ``*int``, ``*oint``, ``*diff``, ``*pdiff``;
- :mod:`compiler.math.structures` — ``*cases``, ``*det``, ``*set``,
  ``*align``, ``*vec``;
- :mod:`compiler.math.orchestrate` — the per-argument normalization chain
  and the registry-driven spec table.

Every public and private name is re-exported here, so existing imports such
as ``from compiler.math_commands import split_top_level_args`` keep working.

Adding a command? Prefer a spec entry in ``math_call_specs()`` (name,
min_args, formatter); the ``replace_*_calls`` functions for int/diff/cases/
det/set/align show the manual pattern. Register the name in
``diagnostics.KNOWN_COMMANDS`` (unknown names warn "did you mean") and
document it in ``rule.txt`` + ``docs/algebra.md``.
"""

from .math.common import (
    MATH_ALIASES,
    _CANONICAL_MATH_NAMES,
    _TYPST_MATH_KEEP,
    _alias_pattern,
    _call_pattern,
    _escape_math_number_commas,
    _has_top_level_semi,
    escape_number_commas,
    normalize_friendly_calls,
    space_out_bare_identifiers,
    split_top_level_args,
)
from .math.render import _replace_math_call, replace_math_call
from .math.powers import _format_pow, _outer_parens_balanced, group_power_base
from .math.calculus import (
    _format_diff,
    _format_int,
    _replace_single_diff,
    _replace_single_int,
    replace_diff_calls,
    replace_int_calls,
)
from .math.structures import (
    _det_matrix_arg_inner,
    _render_det_grid,
    _split_first_eq,
    replace_align_calls,
    replace_cases_call,
    replace_det_calls,
    replace_set_calls,
    replace_vec_calls,
)
from .math.orchestrate import (
    _clean_inner_math,
    clean_inner_math,
    math_call_specs,
)

__all__ = [
    'MATH_ALIASES',
    '_CANONICAL_MATH_NAMES',
    '_TYPST_MATH_KEEP',
    '_alias_pattern',
    '_call_pattern',
    '_clean_inner_math',
    '_det_matrix_arg_inner',
    '_escape_math_number_commas',
    '_format_diff',
    '_format_int',
    '_format_pow',
    '_has_top_level_semi',
    '_outer_parens_balanced',
    '_render_det_grid',
    '_replace_math_call',
    '_replace_single_diff',
    '_replace_single_int',
    '_split_first_eq',
    'clean_inner_math',
    'escape_number_commas',
    'group_power_base',
    'math_call_specs',
    'normalize_friendly_calls',
    'replace_align_calls',
    'replace_cases_call',
    'replace_det_calls',
    'replace_diff_calls',
    'replace_int_calls',
    'replace_math_call',
    'replace_set_calls',
    'replace_vec_calls',
    'space_out_bare_identifiers',
    'split_top_level_args',
]
