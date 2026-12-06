"""Per-argument math normalization and the one-line command table.

This module is the orchestration layer: it applies every family in the
same order the old single-file module used, and builds the registry-driven
spec table consumed by the generic replacement engine.
"""

import re

from ..calc import apply_calc_in_string
from ..command_registry import DEFAULT_REGISTRY, render_spec
from ..diagnostics import report
from ..symbols import replace_symbol_shortcuts
from ..variables import replace_defines, replace_vars

from .common import (
    escape_number_commas,
    normalize_friendly_calls,
    space_out_bare_identifiers,
)
from . import render


def clean_inner_math(ctx, s, _depth=0, line_no=None):
    """Normalize a math argument: vars, defines, calc, nested math calls."""
    if _depth > 20:
        report('Warning', line_no,
               'math nesting too deep — leaving as-is')
        return s
    try:
        return _clean_inner_math(ctx, s, _depth, line_no=line_no)
    except RecursionError:
        report('Warning', line_no,
               'math nesting too deep — leaving as-is')
        return s


# The command families import ``clean_inner_math`` from this module, so they
# can only be imported after it is defined. Module references (not ``from``
# imports) keep this safe even when a family is imported first.
from . import calculus, powers, structures  # noqa: E402


def _clean_inner_math(ctx, s, _depth=0, line_no=None):
    from ..text_commands import normalize_text_aliases, replace_styling_calls
    s = normalize_friendly_calls(s.strip(), ctx.registry if hasattr(ctx, 'registry') else None)
    s = normalize_text_aliases(s)
    s = replace_styling_calls(
        s, ctx, line_no,
        lambda arg: clean_inner_math(ctx, arg, _depth + 1, line_no=line_no),
        _depth,
    )
    s = replace_vars(ctx, s.strip())
    s = replace_defines(ctx, s)
    s = apply_calc_in_string(ctx, s, line_no=line_no)
    # Unify *pi/*infinity with the text/math paths: text renders $pi$,
    # inline math renders pi inside $...$, so normalize to bare words
    # here before symbol shortcuts (which map *pi -> π).
    s = re.sub(r'\*pi\b', 'pi', s)
    s = re.sub(r'\*infinity\b', 'infinity', s)
    # Strip only temporary $ wrappers (e.g. from nested math calls),
    # not every literal '$': a literal dollar in args is preserved for
    # the final unwrap below.
    s = replace_symbol_shortcuts(s)
    s = normalize_friendly_calls(s, ctx.registry if hasattr(ctx, 'registry') else None)
    for fn_name, fn_min, fn_fmt in math_call_specs(ctx):
        s = render.replace_math_call(s, fn_name, fn_min, fn_fmt, line_no=line_no)
    s = calculus.replace_int_calls(s, ctx, _depth, line_no=line_no)
    s = calculus.replace_diff_calls(s, ctx, _depth, line_no=line_no)
    s = structures.replace_cases_call(s, ctx, _depth, line_no=line_no)
    s = structures.replace_det_calls(s, ctx, _depth, line_no=line_no)
    s = structures.replace_set_calls(s, ctx, _depth, line_no=line_no)
    s = structures.replace_align_calls(s, ctx, _depth, line_no=line_no)
    s = structures.replace_vec_calls(s, ctx, line_no=line_no, _depth=_depth)
    s = re.sub(r'\$([^$]+)\$', r'\1', s)
    # Escape thousands commas (100,000 -> 100\,000) so Typst does not
    # read them as argument separators. See escape_number_commas.
    s = escape_number_commas(s)
    # Split bare multi-letter identifiers (MD -> M D) so Typst does not
    # abort with "unknown variable: MD". See space_out_bare_identifiers.
    s = space_out_bare_identifiers(s)
    if ctx.mult_sym != '*':
        # Protect quoted strings and *command( (unknown commands left as
        # text) so '"a*b"' survives; space the operator: 2*3 -> '2 . 3'.
        _prot = {}

        def _pm(m):
            ph = f'\x03{len(_prot)}\x04'
            _prot[ph] = m.group(0)
            return ph

        s = re.sub(r'"[^"]*"', _pm, s)
        s = re.sub(r'\*[A-Za-z][A-Za-z0-9_\-]*\s*\(', _pm, s)
        s = re.sub(r'\s*\*\s*', f' {ctx.mult_sym} ', s)
        for ph, orig in _prot.items():
            s = s.replace(ph, orig)
    return s


def math_call_specs(ctx):
    """List of ``(name, min_args, renderer)`` for every math command.

    Each renderer receives the already-cleaned argument strings and
    returns Typst math markup. Commands not in this list are handled by
    dedicated ``replace_*_calls`` functions (det, set, align, vec,
    int, diff, cases, matrix, table).
    """
    reg = getattr(ctx, 'registry', None)
    if reg is None:
        reg = DEFAULT_REGISTRY
    # The spec table is derived from the (immutable) registry and this
    # context, and every text line asks for it. Build it once per
    # (context, registry) pair; a user mod creates a new registry, which
    # invalidates the cache naturally.
    cached = getattr(ctx, '_math_call_specs_cache', None)
    if cached is not None and cached[0] is reg:
        return cached[1]
    specs = []
    for cmd_spec in reg.template_specs():
        spec = cmd_spec

        def formatter(args, spec=spec):
            return render_spec(spec, ctx, args)

        specs.append((spec.name, spec.args, formatter))
    # pow keeps its Python formatting helper.
    specs.append(('pow', 2, lambda args: powers._format_pow(ctx, args)))
    if ctx is not None:
        ctx._math_call_specs_cache = (reg, specs)
    return specs
