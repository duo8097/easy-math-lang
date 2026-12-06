"""``*int``, ``*oint``, ``*diff`` and ``*pdiff`` families."""

from ..diagnostics import report

from .common import (
    _call_pattern,
    normalize_friendly_calls,
    split_top_level_args,
)
from .orchestrate import clean_inner_math



def _format_int(ctx, name, args):
    """Typst for *int/*oint (1-4 args, friendly ;/, separators).

    - 1 arg: indefinite ``*int(expr)`` -> ``$integral expr$``
    - 2 args: indefinite with differential ``*int(expr ; x)``
    - 3 args: definite ``*int(lo ; hi ; expr)``
    - 4 args: definite with differential ``*int(lo ; hi ; expr ; x)``
    ``*oint`` uses ``integral.cont`` (Typst has no bare ``oint``).
    """
    base = 'integral.cont' if name == 'oint' else 'integral'
    if len(args) == 1:
        return f"${base} {clean_inner_math(ctx, args[0])}$"
    if len(args) == 2:
        return (f"${base} {clean_inner_math(ctx, args[0])} "
                f"dif {clean_inner_math(ctx, args[1])}$")
    if len(args) == 3:
        return (f"${base}_({clean_inner_math(ctx, args[0])})^"
                f"({clean_inner_math(ctx, args[1])}) "
                f"{clean_inner_math(ctx, args[2])}$")
    # len == 4 (caller caps extras to 4)
    return (f"${base}_({clean_inner_math(ctx, args[0])})^"
            f"({clean_inner_math(ctx, args[1])}) "
            f"{clean_inner_math(ctx, args[2])} "
            f"dif {clean_inner_math(ctx, args[3])}$")


def _replace_single_int(text, ctx, name, _depth=0, line_no=None):
    """Replace one of *int/*oint (variable 1-4 arity)."""
    pattern = _call_pattern(name)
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
                f'unclosed *{name}(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        args = split_top_level_args(text[start:i - 1])
        if len(args) < 1 or any(a == '' for a in args[:1]):
            report(
                'Warning', line_no,
                f'*{name}(...) has empty argument(s) — leaving as-is')
            out.append(text[match.start():i])
        elif len(args) == 0:
            report(
                'Warning', line_no,
                f'*{name}(...) expects 1 argument(s), got 0 — leaving as-is')
            out.append(text[match.start():i])
        elif any(a == '' for a in args):
            report(
                'Warning', line_no,
                f'*{name}(...) has empty argument(s) — leaving as-is')
            out.append(text[match.start():i])
        else:
            if len(args) > 4:
                report(
                    'Warning', line_no,
                    f'*{name}(...) expects 4 argument(s), '
                    f'got {len(args)} — extra arguments ignored')
                args = args[:4]
            out.append(_format_int(ctx, name, args))
        pos = i
    return ''.join(out)


def replace_int_calls(text, ctx, _depth=0, line_no=None):
    """Expand *int/*oint (variable arity) for text/math/nested paths."""
    if _depth > 20:
        report('Warning', line_no,
               '*int(...) nested too deep — leaving as-is')
        return text
    # *integral( is normalized to *int( by normalize_friendly_calls, but
    # run it here too so direct calls without the outer pass still work.
    text = normalize_friendly_calls(text, ctx.registry if hasattr(ctx, 'registry') else None)
    if '*int' not in text and '*oint' not in text:
        return text
    for name in ('int', 'oint'):
        text = _replace_single_int(text, ctx, name, _depth,
                                    line_no=line_no)
    return text


def _format_diff(ctx, name, args):
    """Typst for *diff/*pdiff (2-3 args, friendly ;/, separators).

    - 2 args: ``*diff(f ; x)`` -> ``$frac(dif f, dif x)$`` (Leibniz
      notation with Typst's upright differential ``dif``).
    - 3 args: ``*diff(f ; x ; n)`` -> ``$frac(dif^n f, dif x^n)$``.
    ``*pdiff`` uses ``partial`` (Typst ``partial``, renders ∂) with
    the same 2-3 arguments.
    """
    base = 'partial' if name == 'pdiff' else 'dif'
    if len(args) == 2:
        return (f"$frac({base} {clean_inner_math(ctx, args[0])}, "
                f"{base} {clean_inner_math(ctx, args[1])})$")
    # len == 3 (caller caps extras to 3)
    order = clean_inner_math(ctx, args[2])
    return (f"$frac({base}^{order} {clean_inner_math(ctx, args[0])}, "
            f"{base} {clean_inner_math(ctx, args[1])}^{order})$")


def _replace_single_diff(text, ctx, name, _depth=0, line_no=None):
    """Replace one of *diff/*pdiff (variable 2-3 arity)."""
    pattern = _call_pattern(name)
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
                f'unclosed *{name}(... — missing closing parenthesis')
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        args = split_top_level_args(text[start:i - 1])
        if len(args) < 2 or any(a == '' for a in args[:2]):
            report(
                'Warning', line_no,
                f'*{name}(...) expects 2 argument(s), '
                f'got {len(args)} — leaving as-is')
            out.append(text[match.start():i])
        elif any(a == '' for a in args):
            report(
                'Warning', line_no,
                f'*{name}(...) has empty argument(s) — leaving as-is')
            out.append(text[match.start():i])
        else:
            if len(args) > 3:
                report(
                    'Warning', line_no,
                    f'*{name}(...) expects 3 argument(s), '
                    f'got {len(args)} — extra arguments ignored')
                args = args[:3]
            out.append(_format_diff(ctx, name, args))
        pos = i
    return ''.join(out)


def replace_diff_calls(text, ctx, _depth=0, line_no=None):
    """Expand *diff/*pdiff (variable arity) for text/math/nested paths."""
    if _depth > 20:
        report('Warning', line_no,
               '*diff(...) nested too deep — leaving as-is')
        return text
    if '*diff' not in text and '*pdiff' not in text:
        return text
    for name in ('diff', 'pdiff'):
        text = _replace_single_diff(text, ctx, name, _depth,
                                    line_no=line_no)
    return text
