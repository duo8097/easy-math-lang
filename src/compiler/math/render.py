"""Generic depth-aware ``*name(...)`` replacement engine."""

from ..diagnostics import report

from .common import _call_pattern, split_top_level_args


def replace_math_call(text, name, min_args, formatter, _depth=0,
                      line_no=None):
    """Replace *name(...) calls using depth-aware paren matching."""
    if _depth > 20:
        report('Warning', line_no,
               f'*{name}(...) nested too deep — leaving as-is')
        return text
    try:
        return _replace_math_call(text, name, min_args, formatter, _depth,
                                  line_no=line_no)
    except RecursionError:
        report('Warning', line_no,
               f'*{name}(...) nested too deep — leaving as-is')
        return text


def _replace_math_call(text, name, min_args, formatter, _depth=0,
                       line_no=None):
    # Most lines use only one or two commands: skip the scan entirely
    # when this command name is not present at all.
    if '*' + name not in text:
        return text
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
            # Emit the opener literally and continue scanning so later
            # valid calls on the same line are still processed.
            out.append(text[match.start():match.end()])
            pos = match.end()
            continue
        args = split_top_level_args(text[start:i - 1])
        if len(args) < min_args:
            report(
                'Warning', line_no,
                f'*{name}(...) expects {min_args} argument(s), '
                f'got {len(args)} — leaving as-is')
            out.append(text[match.start():i])
        elif any(a == '' for a in args[:min_args]):
            report(
                'Warning', line_no,
                f'*{name}(...) has empty argument(s) — leaving as-is')
            out.append(text[match.start():i])
        else:
            if len(args) > min_args:
                report(
                    'Warning', line_no,
                    f'*{name}(...) expects {min_args} argument(s), '
                    f'got {len(args)} — extra arguments ignored')
                args = args[:min_args]
            out.append(formatter(args))
        pos = i
    return ''.join(out)
