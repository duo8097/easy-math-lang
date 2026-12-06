"""``*pow`` formatting helpers."""

import re

from ..diagnostics import report

from .orchestrate import clean_inner_math



def group_power_base(ctx, s):
    """Prepare the base of a power expression for Typst.

    Wraps compound bases (``x + 1``, ``a / b``) in parentheses so
    ``*pow(x + 1, 2)`` renders as ``(x + 1)^2`` rather than
    ``x + 1^2``. Word-internal hyphens (``foo-bar``) are not treated as
    operators. Returns the possibly-wrapped base string.
    """
    s = clean_inner_math(ctx, s)
    # Wrap compound bases in parens. A word-internal hyphen (foo-bar)
    # is not an operator; require spacing or non-word context for '-',
    # while '+', '*', '/' anywhere indicate a compound expression.
    has_spaced_op = bool(re.search(r'\s[+\-*/]\s', s))
    has_plus_star_slash = bool(re.search(r'[+*/]', s))
    has_minus_op = bool(
        re.search(r'(?<![A-Za-z0-9_])-(?![A-Za-z0-9_])', s)
        or re.search(r'(?<=\d)-(?=\d)', s)
        or re.search(r'\s-\s', s)
    )
    if (has_spaced_op or has_plus_star_slash or has_minus_op) and not (
        s.startswith('(') and s.endswith(')') and _outer_parens_balanced(s)
    ):
        return f'({s})'
    return s


def _outer_parens_balanced(s):
    """True when the outer (...) wraps the whole string."""
    if not (s.startswith('(') and s.endswith(')')):
        return False
    depth = 0
    for i, ch in enumerate(s):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0 and i != len(s) - 1:
                return False
    return depth == 0


def _format_pow(ctx, args, line_no=None):
    base = group_power_base(ctx, args[0])
    exp = clean_inner_math(ctx, args[1], line_no=line_no)
    # *pow(A ; *degree) means A° per spec, not A^(°).
    if exp == '°':
        return f'${base}°$'
    if not exp.strip():
        report(
            'Warning', line_no,
            '*pow(...) has empty exponent — emitting base only')
        return f'${base}$'
    return f'${base}^({exp})$'
