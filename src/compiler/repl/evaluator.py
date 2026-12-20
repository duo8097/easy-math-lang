"""Expression evaluator for the interactive REPL.

There is exactly one syntax implementation in this project, and the REPL
reuses it:

- comments are stripped by :func:`compiler.comments.strip_comments`;
- expressions are normalized by :func:`compiler.safemath.preprocess_math_expr`
  (the same ``*sin(x)``, ``*pi``, ``^`` power and thousands-separator rules
  ``calc(...)`` uses);
- ``*command(...)`` calls are split with the compiler's argument splitter
  and expanded from the command registry (``commands.toml`` + user mods);
- the resulting expression is walked as the Python AST that ``calc``
  already evaluates - no second parser or dialect is introduced.

The evaluator adds two backends on top of that shared front end: NumPy
for numeric work and an optional, lazily imported SymPy backend for
symbolic work.
"""

from __future__ import annotations

import ast
import math
import re
from fractions import Fraction

from ..command_registry import DEFAULT_REGISTRY
from ..comments import strip_comments
from ..math_commands import normalize_friendly_calls, split_top_level_args
from ..safemath import bounded_power, power_is_too_large, preprocess_math_expr
from . import catalog, numeric, symbolic
from .normalize import (
    insert_implicit_multiplication,
    normalize_separators,
    tokenize,
)
from .sourcemap import SourcedString, SourceMap, slice_with_origin

# ----------------------------------------------------------------------
# Errors and results
# ----------------------------------------------------------------------


class ReplError(Exception):
    """A REPL diagnostic that is safe to show and never kills the session.

    ``kind`` is the Python-style error name (``SyntaxError``, ``NameError``,
    ...), ``hint`` is an optional friendly next step, and ``line``/``col``
    (1-based) point into the source block that was typed.
    """

    def __init__(self, message, *, kind='Error', hint='', line=None,
                 col=None, end_col=None):
        super().__init__(message)
        self.message = str(message)
        self.kind = kind or 'Error'
        self.hint = hint or ''
        self.line = line
        self.col = col
        self.end_col = end_col

    def display_message(self):
        return f'{self.kind}: {self.message}' if self.kind else self.message


class EvalResult:
    """One successful evaluation: the value plus the backend that made it."""

    __slots__ = ('value', 'mode', 'exact', 'decimal_hint')

    def __init__(self, value, mode, exact=False, decimal_hint=False):
        self.value = value
        self.mode = mode
        self.exact = exact
        self.decimal_hint = decimal_hint

    def format(self):
        """One-line display text for the value."""
        if (symbolic.is_symbolic_value(self.value)
                or isinstance(self.value, symbolic.SolutionSet)):
            return symbolic.format_expr(
                self.value, exact=self.exact,
                decimal_hint=self.decimal_hint)
        return numeric.format_value(self.value, decimal_hint=self.decimal_hint)

    def __repr__(self):  # pragma: no cover - debugging aid
        return f'EvalResult({self.format()!r}, mode={self.mode!r})'


# Commands/functions that always need the symbolic backend.
SYMBOLIC_FUNCTION_NAMES = frozenset({
    'diff', 'derivative', 'integrate', 'integral', 'int', 'solve',
    'simplify', 'expand', 'factor', 'limit', 'lim',
})

# Function names an ``eval`` template may reference. This is the union of
# the numeric/symbolic whitelists plus the REPL-only command helpers; user
# mods are checked against it before they are merged into a session.
EVAL_FUNCTION_NAMES = frozenset({
    'abs', 'sin', 'cos', 'tan', 'cot', 'sec', 'csc',
    'arcsin', 'arccos', 'arctan', 'sinh', 'cosh', 'tanh', 'coth',
    'sqrt', 'cbrt', 'log', 'ln', 'exp', 'root', 'binom',
    'factorial', 'floor', 'ceil', 'gcd', 'lcm', 'max', 'min',
    'transpose', 'norm', 'dot',
    'diff', 'derivative', 'integrate', 'integral', 'solve',
    'simplify', 'expand', 'factor', 'limit',
    'summation', 'product', 'vec', 'matrix', 'det', 'set_literal',
})

# Placeholders accepted in an ``eval`` template.
_PLACEHOLDER_RE = re.compile(r'^(?:\d+|\*|inner)$')

_MISSING = object()


# ----------------------------------------------------------------------
# Public entry point
# ----------------------------------------------------------------------


def evaluate_text(session, text, *, mode=None, local_env=None, origin=None,
                  _depth=0):
    """Evaluate one REPL input line (or a parenthesized block).

    Returns an :class:`EvalResult`, or ``None`` for an assignment,
    function definition or empty input. Raises :class:`ReplError` with
    source positions on failure. *origin* is the span of a nested
    fragment in the outer line, used to rebase its error positions.
    """
    try:
        return _evaluate_text(
            session, text, mode=mode, local_env=local_env, _depth=_depth)
    except ReplError as error:
        if origin is not None:
            _rebase_error(error, origin)
        raise


def _evaluate_text(session, text, *, mode=None, local_env=None, _depth=0):
    """The body of :func:`evaluate_text` (origin handling stays outside)."""
    if _depth > 50:
        raise ReplError('evaluation nested too deep', kind='RecursionError')
    cleaned = strip_comments(text)
    if not cleaned.strip():
        return None
    flat = ' '.join(cleaned.split())
    if _depth == 0 and _try_definition(session, flat):
        return None
    tree, _source, effective_mode, source_map = _parse(
        session, cleaned, mode=mode, local_env=local_env or {})
    try:
        runtime = _Runtime(session, effective_mode, local_env or {}, _depth,
                           source_map=source_map)
    except symbolic.SymbolicUnavailable as exc:
        raise ReplError(str(exc), kind='SymbolicError',
                        hint=exc.hint) from None
    value = runtime.eval_node(tree.body)
    result = EvalResult(
        value, effective_mode, exact=session.number_mode == 'exact',
        decimal_hint=session.decimal_hint)
    if _depth == 0:
        session.set_answer(value)
    return result


def _rebase_error(error, origin):
    """Offset a nested fragment error into the outer line's coordinates."""
    line, col, end_line, end_col = origin
    if error.line is None:
        error.line, error.col = line, col
    else:
        if error.line == 1:
            error.col = col + error.col - 1
        error.line = line + error.line - 1
    if error.line == end_line and error.col is not None:
        error.col = min(error.col, max(col, end_col - 1))
    if error.end_col is not None:
        if error.line == line:
            error.end_col += col - 1
        if error.line == end_line:
            error.end_col = min(error.end_col, end_col)


def _parse(session, text, *, mode, local_env):
    """Run the shared front end and return ``(tree, source, mode)``."""
    session.sync_context()
    source = normalize_friendly_calls(text, session.registry)
    source = expand_commands(session, source)
    _check_undefined_angle_vars(session, source)
    source = _normalize_single_equals(source)
    # The compiler's preprocess pass strips ``*sin(`` command spellings and
    # converts ``^`` to ``**``. Run it before inserting implicit ``*`` so a
    # product such as ``(x + 1)sin(x)`` is not mistaken for a command.
    source = preprocess_math_expr(session.ctx, source)
    source = insert_implicit_multiplication(
        source,
        is_variable=lambda name: (
            name in session.variables or name in local_env
            or name in catalog.CONSTANT_NAMES),
        is_function=lambda name: (
            name in session.functions
            or name in _builtin_function_names(session)),
    )
    # Run after the thousands-separator pass: ``max(1;234)`` must stay two
    # arguments instead of becoming the number 1234.
    source = normalize_separators(source)
    source_map = SourceMap(text, source)
    try:
        tree = ast.parse(source, mode='eval')
    except SyntaxError as exc:
        line = exc.lineno or 1
        col = exc.offset or 1
        end_line = getattr(exc, 'end_lineno', line) or line
        end_col = getattr(exc, 'end_offset', None)
        if end_col is not None and end_col <= col:
            end_col = None
        if end_col is not None:
            (line, col), (_end_line, end_col) = source_map.map_span(
                line, col, end_line, end_col)
        else:
            line, col = source_map.map_position(line, col)
        raw_message = exc.msg or ''
        if (raw_message.startswith(
                ('invalid syntax', 'invalid decimal literal',
                 'unexpected EOF'))
                or 'star expression' in raw_message.lower()):
            new_line, new_col = _step_back_from_closer(text, line, col)
            if (new_line, new_col) != (line, col):
                line, col, end_col = new_line, new_col, None
        message = _friendly_syntax_message(exc, text, line, col)
        if message.startswith('incomplete expression'):
            lines = text.split('\n')
            source_line = lines[line - 1] if 0 < line <= len(lines) else ''
            stripped = source_line.rstrip()
            if stripped:
                col = len(stripped)
        raise ReplError(
            message, kind='SyntaxError',
            line=line, col=col, end_col=end_col,
        ) from None
    requested = mode or session.mode
    if requested == 'auto':
        requested = _choose_mode(session, tree, local_env)
    return tree, source, requested, source_map


def _friendly_syntax_message(exc, original, line, col):
    """Rewrite a raw Python syntax message in ezmath terms when possible."""
    message = exc.msg or 'invalid syntax'
    lines = original.split('\n')
    source_line = lines[line - 1] if 0 < line <= len(lines) else ''
    if 'invalid decimal literal' in message:
        suggestion = _missing_operator_suggestion(source_line, col)
        return suggestion or (
            'invalid number - use a dot for decimals and ";" between '
            'arguments')
    if message.startswith('invalid syntax'):
        suggestion = _missing_operator_suggestion(source_line, col)
        if suggestion:
            return suggestion
        if source_line.rstrip().endswith(tuple('+-*/^=,;')):
            return 'incomplete expression - check the last operator'
        return message
    if 'unexpected EOF' in message or 'unexpected end of input' in message:
        return 'incomplete expression - check brackets and operators'
    if 'was never closed' in message:
        return "unclosed bracket - check that every '(' has a ')'"
    if 'star expression' in message.lower():
        return "unexpected '*' - check the expression around it"
    if message.startswith('invalid character'):
        char = source_line[col - 1:col] if col else ''
        replacement = {'π': 'pi', '×': '*', '÷': '/', '−': '-'}.get(char)
        if replacement:
            return (f'invalid character {char!r} - '
                    f'did you mean {replacement}?')
    return message


def _step_back_from_closer(text, line, col):
    """Move a caret off an inserted ``)``/``]``/``}`` to the token before."""
    lines = text.split('\n')
    source_line = lines[line - 1] if 0 < line <= len(lines) else ''
    index = col - 1
    while index < len(source_line) and source_line[index].isspace():
        index += 1
    if index >= len(source_line) or source_line[index] not in ')]}':
        return line, col
    probe = index - 1
    while probe >= 0 and source_line[probe].isspace():
        probe -= 1
    if probe < 0:
        return line, col
    return line, probe + 1


def _missing_operator_suggestion(line, col):
    """Point out two adjacent tokens that need an operator between them."""
    tokens = tokenize(line)
    if not tokens:
        return ''
    index = None
    for position, token in enumerate(tokens):
        if token.start <= col - 1 < token.end:
            index = position
            break
    if index is None:
        for position, token in enumerate(tokens):
            if token.start >= col - 1:
                index = position
                break
    if index is None or index == 0:
        return ''
    previous, current = tokens[index - 1], tokens[index]
    if previous.kind == 'op' and current.kind == 'op':
        if previous.text in '(,;' and current.text in '+-*/^':
            return f'missing expression after {previous.text!r}'
        if previous.text in '+-*/^' and current.text in '+-*/^':
            return (f'two operators in a row ({previous.text} '
                    f'{current.text}) - remove one')
        return ''
    if previous.kind in ('number', 'name') and current.kind in (
            'number', 'name'):
        if (previous.kind == current.kind == 'number'
                and previous.text.endswith('.')
                and current.text.startswith('.')):
            return (f'did you mean '
                    f'{previous.text[:-1]}{current.text}?')
        return (f'missing operator, did you mean '
                f'{previous.text}*{current.text}?')
    return ''


def _normalize_single_equals(text):
    """Turn a lone ``=`` (an equation) into ``==``, quote-aware.

    Assignments and function definitions are handled before this runs,
    so anything left is an equation such as ``solve(x^2 = 4, x)``.
    """
    out = []
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote is not None:
            out.append(ch)
            if ch == '\\' and i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in '"\'':
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == '=':
            prev = text[i - 1] if i else ''
            nxt = text[i + 1] if i + 1 < len(text) else ''
            if prev not in '<>=!:' and nxt != '=':
                out.append('==')
                i += 1
                continue
        out.append(ch)
        i += 1
    return ''.join(out)


def _choose_mode(session, tree, local_env):
    """Auto mode: numeric when possible, symbolic for symbols/commands."""
    if _uses_symbolic_call(tree):
        return 'symbolic'
    if _free_names(session, tree, local_env):
        return 'symbolic'
    if _fragment_free_names(session, tree, local_env):
        return 'symbolic'
    for name in _referenced_names(tree):
        value = _lookup(session, name, local_env)
        if value is not _MISSING and symbolic.is_symbolic_value(value):
            return 'symbolic'
    return 'numeric'


def _fragment_free_names(session, tree, local_env):
    """Free names hidden inside quoted math fragments.

    Templates such as ``matrix({inner!r})`` pass their arguments as
    strings, so the expanded AST only holds constants. Auto mode would
    then pick numeric even when a fragment mentions a free symbol, for
    example ``x`` in ``*matrix(x ; 1 | 2 ; 3)`` or the body of
    ``*sum(k = 1 ; 5 ; x*k)``.
    """
    names, bound = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            _collect_fragment_names(session, node.value, names, bound)
    bound |= set(local_env) | set(session.variables) | set(session.functions)
    bound |= {'pi', 'e'}
    return names - bound


def _collect_fragment_names(session, text, names, bound, _depth=0):
    """Add names (and range bindings) found in one quoted fragment."""
    if _depth > 5:
        return
    text = text.strip()
    if not text:
        return
    if _COMMAND_CALL_RE.search(text):
        try:
            expanded = expand_commands(session, text)
        except ReplError:
            expanded = text
        if expanded != text:
            _collect_fragment_names(session, expanded, names, bound,
                                    _depth + 1)
            return
    tree = _parse_fragment(session, text)
    if tree is not None:
        called = {
            node.func.id for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                if node.id not in called:
                    names.add(node.id)
            elif (isinstance(node, ast.Compare)
                  and isinstance(node.left, ast.Name)
                  and any(isinstance(op, ast.Eq) for op in node.ops)):
                # A range such as ``k = 1`` binds ``k`` for the body.
                bound.add(node.left.id)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                _collect_fragment_names(session, node.value, names, bound,
                                        _depth + 1)
        return
    for separator in (';', '|', ','):
        parts = _split_top_level(text, separator)
        if len(parts) > 1:
            for part in parts:
                _collect_fragment_names(session, part, names, bound,
                                        _depth + 1)
            return


def _parse_fragment(session, text):
    """Parse a quoted fragment as a math expression, or return None."""
    try:
        source = _normalize_single_equals(text)
        source = preprocess_math_expr(session.ctx, source)
        return ast.parse(source, mode='eval')
    except Exception:
        # Fragments are arbitrary text: display words, file names and
        # half-expressions all live here. Only a real parse counts.
        return None


def _referenced_names(tree):
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}


def _free_names(session, tree, local_env):
    """Names not bound by a variable, parameter, constant or known call."""
    names = _referenced_names(tree)
    called = {
        node.func.id for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    bound = set(local_env) | set(session.variables) | set(session.functions)
    bound |= {'pi', 'e'}
    return names - called - bound


def _check_undefined_angle_vars(session, text):
    """Report ``<name>`` tokens that have no definition, like the compiler."""
    for match in re.finditer(r'<\s*([A-Za-z_][A-Za-z0-9_]*)\s*>', text):
        start, end = match.span()
        name = match.group(1)
        before = text[start - 1] if start > 0 else ''
        after = text[end] if end < len(text) else ''
        if before == '<' or after == '>':
            continue
        if before and after and (before.isalnum() or before == '_') and (
                after.isalnum() or after == '_'):
            # 0<x>1 reads as a comparison, not a variable.
            continue
        if name in session.variables:
            continue
        line = text.count('\n', 0, start) + 1
        line_start = text.rfind('\n', 0, start) + 1
        col = start - line_start + 1
        raise ReplError(
            f'undefined variable <{name}>', kind='NameError', line=line,
            col=col, end_col=col + (end - start),
            hint='Define it first, for example: ' + name + ' = 5')


def _uses_symbolic_call(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in SYMBOLIC_FUNCTION_NAMES:
                return True
    return False


def _lookup(session, name, local_env):
    if name in local_env:
        return local_env[name]
    if name in session.variables:
        return session.variables[name]
    return _MISSING


# ----------------------------------------------------------------------
# Definitions: variables and functions
# ----------------------------------------------------------------------

_FUNC_DEF_RE = re.compile(
    r'^([A-Za-z_]\w*)\s*\(([^()]*)\)\s*=(?!=)\s*(.+)$', re.S)
_ANGLE_ASSIGN_RE = re.compile(
    r'^<\s*([A-Za-z_]\w*)\s*>\s*=(?!=)\s*(.+)$', re.S)
_PLAIN_ASSIGN_RE = re.compile(
    r'^(?:let\s+|var\s+)?([A-Za-z_]\w*)\s*=(?!=)\s*(.+)$', re.S)
_DEFINE_RE = re.compile(
    r'^\*?define\s*\(\s*([A-Za-z_]\w*)\s*=(?!=)\s*(.+?)\)\s*$', re.S)


def _try_definition(session, flat):
    """Handle assignments/definitions; True when *flat* was one."""
    match = _FUNC_DEF_RE.match(flat)
    if match:
        name, params_text, body = match.groups()
        params = [p.strip() for p in params_text.split(',') if p.strip()]
        if not params:
            raise ReplError(
                f'function {name!r} needs at least one parameter',
                kind='SyntaxError')
        for param in params:
            if not re.fullmatch(r'[A-Za-z_]\w*', param):
                raise ReplError(
                    f'invalid parameter name {param!r}', kind='SyntaxError')
        if len(set(params)) != len(params):
            raise ReplError('duplicate parameter name', kind='SyntaxError')
        if name in _builtin_function_names(session):
            raise ReplError(
                f'cannot redefine built-in {name!r}', kind='NameError',
                hint='Pick another function name.')
        from .state import UserFunction
        session.functions[name] = UserFunction(name, params, body.strip())
        return True
    match = _DEFINE_RE.match(flat)
    if match:
        name, value_text = match.groups()
        _assign(session, name, value_text.strip())
        return True
    match = _ANGLE_ASSIGN_RE.match(flat) or _PLAIN_ASSIGN_RE.match(flat)
    if match:
        name, value_text = match.groups()
        _assign(session, name, value_text.strip())
        return True
    return False


def _assign(session, name, value_text):
    result = evaluate_text(session, value_text, _depth=1)
    if result is None:
        raise ReplError(
            f'assignment to {name!r} has no value', kind='SyntaxError')
    session.set_variable(name, result.value)


def _builtin_function_names(session):
    """Names a user function may not shadow (registry commands + keywords)."""
    names = set(EVAL_FUNCTION_NAMES)
    try:
        names |= session.registry.all_command_names()
    except Exception:  # pragma: no cover - defensive
        pass
    return names


# ----------------------------------------------------------------------
# Command expansion from the registry
# ----------------------------------------------------------------------

_COMMAND_CALL_RE = re.compile(r'(?<![\w*])\*([A-Za-z_][\w-]*)\s*\(')


def _find_command_call(text, start):
    """Find the next ``*command(`` outside a quoted string.

    Rendered eval templates quote raw argument text (``det('1; 2')``),
    so a command-looking sequence inside a string literal is data, not
    a call to expand.
    """
    quote = None
    escaped = False
    index = start
    while index < len(text):
        char = text[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in '"\'':
            quote = char
            index += 1
            continue
        match = _COMMAND_CALL_RE.match(text, index)
        if match:
            return match
        index += 1
    return None


def expand_commands(session, text, _depth=0):
    """Replace ``*command(...)`` calls with their registry ``eval`` text.

    Commands without an ``eval`` rule raise a friendly "not evaluable"
    error instead of crashing. The command's name, aliases and argument
    count all come from the registry, so mod files change the REPL too.
    """
    if _depth > 20:
        raise ReplError('command expansion nested too deep',
                        kind='CommandError')
    out = []
    pos = 0
    while True:
        match = _find_command_call(text, pos)
        if not match:
            out.append(text[pos:])
            break
        out.append(text[pos:match.start()])
        name = match.group(1)
        start = match.end()
        end = _matching_paren(text, start, match.start())
        inner = text[start:end - 1]
        spec = _find_spec(session, name)
        if spec is None:
            function = catalog.REPL_COMMAND_FUNCTIONS.get(name)
            if function is not None:
                # REPL-only spelling such as *solve(...): drop the star and
                # keep scanning so nested commands inside it still expand.
                out.append(text[pos:match.start()])
                out.append(f'{function}(')
                pos = start
                continue
            known = set(catalog.REPL_COMMAND_FUNCTIONS)
            try:
                known |= session.registry.all_command_names()
            except Exception:  # pragma: no cover - defensive
                pass
            closest = catalog.suggest(name, known)
            hint = (f'Did you mean *{closest}(...)? ' if closest else '')
            hint += 'Run :help to see the commands this session knows.'
            raise ReplError(
                f'unknown command *{name}(...)', kind='CommandError',
                line=1, col=match.start() + 1, hint=hint)
        args = split_top_level_args(expand_commands(session, inner, _depth + 1))
        filled = [arg for arg in args if arg.strip()]
        if len(filled) < spec.args:
            raise ReplError(
                f'*{spec.name}(...) expects at least {spec.args} '
                f'argument(s), got {len(filled)}', kind='CommandError',
                line=1, col=match.start() + 1,
                hint=spec.usage or '')
        if spec.eval is None:
            hint = 'This command is for display only.'
            if spec.usage:
                hint += f' Usage: {spec.usage}.'
            hint += f' Try :tex *{spec.name}(...) to see its Typst output.'
            raise ReplError(
                f'*{spec.name}(...) is not evaluable', kind='CommandError',
                line=1, col=match.start() + 1, hint=hint)
        rendered = render_eval_template(spec.eval, args, inner)
        out.append(expand_commands(session, rendered, _depth + 1))
        pos = end
    return ''.join(out)


def _find_spec(session, name):
    registry = session.registry or DEFAULT_REGISTRY
    spec = registry.commands.get(name)
    if spec is not None:
        return spec
    canonical = registry.aliases.get(name)
    if canonical:
        return registry.commands.get(canonical)
    return None


def _matching_paren(text, start, call_start):
    """Index just past the ``)`` matching the ``(`` at ``start - 1``."""
    depth = 1
    quote = None
    i = start
    while i < len(text) and depth > 0:
        ch = text[i]
        if quote is not None:
            if ch == quote and (i == 0 or text[i - 1] != '\\'):
                quote = None
        elif ch in '"\'':
            quote = ch
        elif ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        i += 1
    if depth != 0:
        raise ReplError(
            'unclosed parenthesis in command call', kind='CommandError',
            line=1, col=call_start + 1)
    return i


def render_eval_template(template, args, inner):
    """Render an ``eval`` template with ``{N}``, ``{*}`` and ``{inner}``.

    A trailing ``!r`` (``{0!r}``, ``{inner!r}``) passes the value as a
    Python string literal, which is how commands that need raw text
    (``matrix``, ``sum`` ranges) receive it.
    """
    out = []
    i = 0
    while i < len(template):
        ch = template[i]
        if ch == '{':
            if template.startswith('{{', i):
                out.append('{')
                i += 2
                continue
            end = template.find('}', i)
            if end == -1:
                raise ReplError(
                    'unclosed "{" in eval template', kind='CommandError')
            token = template[i + 1:end]
            convert = ''
            if token.endswith('!r'):
                token = token[:-2]
                convert = 'r'
            if token == '*':
                value = ', '.join(args)
            elif token == 'inner':
                value = inner
            elif token.isdigit():
                index = int(token)
                value = args[index] if index < len(args) else ''
            else:
                raise ReplError(
                    f'invalid placeholder {{{token}}} in eval template',
                    kind='CommandError')
            out.append(repr(value) if convert == 'r' else value)
            i = end + 1
        elif ch == '}':
            if template.startswith('}}', i):
                out.append('}')
                i += 2
                continue
            raise ReplError(
                'unescaped "}" in eval template', kind='CommandError')
        else:
            out.append(ch)
            i += 1
    return ''.join(out)


def validate_eval_template(template, args):
    """Check an ``eval`` template; return ``(ok, message)``.

    Used when mods are loaded so a bad template is reported before it can
    surprise anyone mid-calculation. Only the shared placeholder grammar
    and safe AST nodes are accepted.
    """
    try:
        rendered = render_eval_template(template, ['1'] * max(args, 1), '1')
    except ReplError as exc:
        return False, exc.message
    for token in re.findall(r'\{([^{}]*)\}', template):
        name = token[:-2] if token.endswith('!r') else token
        if name.isdigit() and int(name) >= args:
            return False, (
                f'placeholder {{{name}}} needs at least {int(name) + 1} '
                f'argument(s), but the command declares {args}')
        if not _PLACEHOLDER_RE.match(name):
            return False, f'invalid placeholder {{{token}}}'
    try:
        tree = ast.parse(rendered, mode='eval')
    except SyntaxError as exc:
        return False, f'invalid expression {rendered!r}: {exc.msg}'
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                return False, 'only plain function calls are allowed'
            if node.func.id not in EVAL_FUNCTION_NAMES:
                return False, f'unknown evaluation function {node.func.id!r}'
        elif isinstance(node, (ast.Attribute, ast.Lambda, ast.ListComp,
                               ast.SetComp, ast.DictComp, ast.GeneratorExp,
                               ast.Import, ast.ImportFrom, ast.NamedExpr)):
            return False, f'{type(node).__name__} is not allowed'
        elif isinstance(node, ast.Name) and node.id not in EVAL_FUNCTION_NAMES:
            # Bare names would be free symbols; templates should only
            # introduce function calls.
            return False, f'unknown name {node.id!r}'
    return True, ''


# ----------------------------------------------------------------------
# Runtime: AST walking with one backend
# ----------------------------------------------------------------------


class _Runtime:
    """Evaluates one parsed expression with a fixed backend."""

    def __init__(self, session, mode, local_env, depth=0, source_map=None):
        self.session = session
        self.mode = mode
        self.numeric = mode == 'numeric'
        self.exact = session.number_mode == 'exact'
        self.local_env = dict(local_env or {})
        self.depth = depth
        self.source_map = source_map
        self.functions = {}
        self._build_functions()

    # -- function table ------------------------------------------------

    def _build_functions(self):
        if self.numeric:
            table = numeric.functions()
        else:
            table = symbolic.functions()
        table.update(self._repl_functions())
        self.functions = table

    def _repl_functions(self):
        return {
            'calc': self._calc,
            'summation': self._summation,
            'product': self._product,
            'limit': self._limit,
            'lim': self._limit,
            'integral': self._integral,
            'integrate': self._integral,
            'int': self._integral,
            'derivative': self._derivative,
            'diff': self._derivative,
            'solve': self._solve,
            'simplify': self._simplify,
            'expand': self._expand,
            'factor': self._factor,
            'vec': self._vec,
            'matrix': self._matrix,
            'det': self._det,
            'set_literal': self._set_literal,
        }

    # -- AST -----------------------------------------------------------

    def eval_node(self, node):
        try:
            return self._eval_node(node)
        except ReplError as err:
            if err.line is None:
                err.line, err.col, err.end_col = self._node_position(node)
            raise
        except symbolic.InstallCancelled:
            raise
        except Exception as exc:
            line, col, end_col = self._node_position(node)
            raise ReplError(
                str(exc), kind=type(exc).__name__, line=line, col=col,
                end_col=end_col) from None

    def _node_position(self, node):
        """Mapped ``(line, col, end_col)`` for an AST node, in typed text."""
        if self.source_map is not None:
            try:
                start, end = self.source_map.map_node_span(node)
                return start[0], start[1], end[1]
            except Exception:  # pragma: no cover - defensive
                pass
        line = getattr(node, 'lineno', 1)
        col = getattr(node, 'col_offset', 0) + 1
        return line, col, col + _node_width(node)

    def _eval_node(self, node):
        if isinstance(node, ast.Expression):
            return self.eval_node(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, str):
                origin = None
                if self.source_map is not None:
                    try:
                        start, end = self.source_map.map_node_span(node)
                        origin = start + end
                    except Exception:  # pragma: no cover - defensive
                        origin = None
                return SourcedString(node.value, origin)
            if isinstance(node.value, (bool, int, float, complex)):
                if self.exact and isinstance(node.value, float):
                    exact = numeric.as_fraction(node.value)
                    if exact is not None:
                        return exact
                return node.value
            raise ReplError(
                f'unsupported literal {node.value!r}', kind='SyntaxError')
        if isinstance(node, ast.Name):
            return self._resolve_name(node.id)
        if isinstance(node, ast.BinOp):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            try:
                return self._binop(node.op, left, right)
            except ReplError as error:
                if error.line is None:
                    error.line, error.col, error.end_col = (
                        self._node_position(node.right))
                raise
        if isinstance(node, ast.UnaryOp):
            return self._unaryop(node.op, self.eval_node(node.operand))
        if isinstance(node, ast.Call):
            return self._call_node(node)
        if isinstance(node, ast.Compare):
            return self._compare(node)
        if isinstance(node, (ast.List, ast.Tuple)):
            values = [self.eval_node(item) for item in node.elts]
            return self._sequence(node, values)
        if isinstance(node, ast.Set):
            values = [self.eval_node(item) for item in node.elts]
            return self._set_value(values)
        if isinstance(node, ast.Subscript):
            value = self.eval_node(node.value)
            index = self.eval_node(node.slice)
            try:
                return value[index]
            except Exception as exc:
                raise ReplError(str(exc), kind=type(exc).__name__) from None
        if isinstance(node, ast.IfExp):
            condition = self.eval_node(node.test)
            try:
                truth = bool(condition)
            except Exception:
                raise ReplError(
                    'cannot decide a symbolic condition', kind='TypeError',
                    hint='Use :mode symbolic and simplify the condition first.')
            return self.eval_node(node.body if truth else node.orelse)
        raise ReplError(
            f'unsupported syntax: {type(node).__name__}', kind='SyntaxError')

    # -- names and constants -------------------------------------------

    def _resolve_name(self, name):
        if name in self.local_env:
            return self._adapt_value(self.local_env[name])
        if name in self.session.variables:
            return self._adapt_value(self.session.variables[name])
        if name == 'pi':
            return numeric.constants()['pi'] if self.numeric else symbolic.load_sympy().pi
        if name == 'e':
            return numeric.constants()['e'] if self.numeric else symbolic.load_sympy().E
        if name in self.functions:
            raise ReplError(
                f'{name!r} is a function - call it with arguments',
                kind='TypeError')
        if self.numeric:
            hint = ''
            if symbolic.is_available():
                hint = 'Use :mode auto (or symbolic) to treat it as a symbol.'
            raise ReplError(
                f"name '{name}' is not defined", kind='NameError', hint=hint)
        return symbolic.symbol(name)

    def _adapt_value(self, value):
        """In numeric mode, turn exact symbolic numbers into numbers."""
        if (self.numeric and not self.exact
                and isinstance(value, Fraction)):
            # A value stored while exact mode was active becomes a plain
            # float after :mode float, like any other numeric input.
            return float(value)
        if not self.numeric or not symbolic.is_symbolic_value(value):
            return value
        sp = symbolic.load_sympy()
        if getattr(value, 'free_symbols', None):
            raise ReplError(
                f'{sp.sstr(value)} is symbolic; switch to :mode auto or '
                f'symbolic', kind='SymbolicError',
                hint='The numeric backend cannot evaluate free symbols.')
        if self.exact and getattr(value, 'is_Rational', False):
            return Fraction(int(value.p), int(value.q))
        number = complex(sp.N(value))
        return number.real if number.imag == 0 else number

    # -- operators -----------------------------------------------------

    def _binop(self, op, left, right):
        if self.numeric:
            if self.exact:
                return _exact_binop(op, left, right)
            return _numeric_binop(op, left, right)
        return _symbolic_binop(op, left, right)

    def _unaryop(self, op, value):
        if isinstance(op, ast.UAdd):
            return +value
        if isinstance(op, ast.USub):
            if self.numeric:
                return -value
            return -symbolic.to_symbolic(value)
        if isinstance(op, ast.Not):
            return not value
        if isinstance(op, ast.Invert):
            return ~value
        raise ReplError(
            f'unsupported unary operator {type(op).__name__}',
            kind='SyntaxError')

    def _compare(self, node):
        left = self.eval_node(node.left)
        result = True
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = self.eval_node(comparator)
            current = self._compare_pair(op, left, right)
            if self.numeric:
                result = result and current
            else:
                result = current if result is True else result & current
            left = right
        return result

    def _compare_pair(self, op, left, right):
        if self.numeric:
            return _python_compare(op, left, right)
        sp = symbolic.load_sympy()
        a, b = symbolic.to_symbolic(left), symbolic.to_symbolic(right)
        table = {
            ast.Eq: sp.Eq, ast.NotEq: sp.Ne,
            ast.Lt: sp.Lt, ast.LtE: sp.Le,
            ast.Gt: sp.Gt, ast.GtE: sp.Ge,
        }
        fn = table.get(type(op))
        if fn is None:
            raise ReplError(
                f'unsupported comparison {type(op).__name__}',
                kind='SyntaxError')
        return fn(a, b)

    # -- calls ---------------------------------------------------------

    def _call_node(self, node):
        if not isinstance(node.func, ast.Name):
            raise ReplError(
                'only plain function names can be called',
                kind='SyntaxError',
                hint='Methods such as a.sort() are not part of the language.')
        if node.keywords:
            raise ReplError(
                'keyword arguments are not supported', kind='SyntaxError')
        name = node.func.id
        args = [self.eval_node(arg) for arg in node.args]
        return self._call(name, args)

    def _call(self, name, args):
        fn = self.functions.get(name)
        if fn is not None:
            try:
                if self.numeric:
                    with numeric.errstate():
                        if self.exact:
                            return self._exact_call(name, fn, args)
                        return fn(*args)
                return fn(*args)
            except ReplError:
                raise
            except symbolic.SymbolicUnavailable as exc:
                raise ReplError(
                    str(exc), kind='SymbolicError', hint=exc.hint) from None
            except ZeroDivisionError:
                raise ReplError('division by zero',
                                kind='ZeroDivisionError') from None
            except (KeyboardInterrupt, symbolic.InstallCancelled):
                raise
            except Exception as exc:
                raise ReplError(str(exc), kind=type(exc).__name__) from None
        user = self.session.functions.get(name)
        if user is not None:
            return self._call_user(user, args)
        closest = catalog.suggest(
            name, set(self.functions) | set(self.session.functions))
        hint = (f'Did you mean {closest}(...)? ' if closest else '')
        hint += 'Run :help for the functions this session provides.'
        raise ReplError(
            f"name '{name}' is not defined", kind='NameError', hint=hint)

    def _exact_call(self, name, fn, args):
        """Numeric call in exact mode: rational where possible, else float."""
        if name in ('sqrt', 'cbrt') and len(args) == 1:
            index = 2 if name == 'sqrt' else 3
            exact = numeric.exact_root(index, args[0])
            if exact is not None:
                return exact
        elif name == 'root' and len(args) == 2:
            exact = numeric.exact_root(args[0], args[1])
            if exact is not None:
                return exact
        elif name in ('abs', 'floor', 'ceil') and len(args) == 1:
            value = args[0]
            if _is_exact_scalar(value):
                if name == 'abs':
                    return abs(value)
                if name == 'floor':
                    return math.floor(value)
                return math.ceil(value)
        elif name in ('gcd', 'lcm') and len(args) == 2:
            if all(_is_integral_scalar(item) for item in args):
                first, second = (int(item) for item in args)
                if name == 'gcd':
                    return math.gcd(first, second)
                return math.lcm(first, second)
        elif name == 'factorial' and len(args) == 1:
            if _is_integral_scalar(args[0]):
                return math.factorial(int(args[0]))
        elif name == 'binom' and len(args) == 2:
            if all(_is_integral_scalar(item) for item in args):
                return math.comb(int(args[0]), int(args[1]))
        elif name in ('max', 'min') and args and all(
                _is_exact_scalar(item) for item in args):
            return max(args) if name == 'max' else min(args)
        return fn(*[_coerce_fraction(arg) for arg in args])

    def _call_user(self, user, args):
        if len(args) != len(user.params):
            raise ReplError(
                f'{user.signature()} takes {len(user.params)} argument(s), '
                f'got {len(args)}', kind='TypeError')
        if self.depth > 40:
            raise ReplError(
                f'function {user.name!r} recursed too deep',
                kind='RecursionError')
        local = dict(self.local_env)
        local.update(zip(user.params, args, strict=True))
        result = evaluate_text(
            self.session, user.body, mode=self.mode, local_env=local,
            _depth=self.depth + 1)
        if result is None:
            raise ReplError(
                f'function {user.name!r} has no value', kind='ValueError')
        return result.value

    # -- collections ---------------------------------------------------

    def _array(self, values):
        """A NumPy array, made numeric when exact cells force object dtype."""
        np = numeric.numpy()
        array = np.array(values)
        if self.exact and array.dtype == object:
            try:
                array = array.astype(float)
            except (TypeError, ValueError):
                pass
        return array

    def _sequence(self, node, values):
        if self.numeric:
            if isinstance(node, ast.List):
                return self._array(values)
            return tuple(values)
        sp = symbolic.load_sympy()
        converted = [symbolic.to_symbolic(value) for value in values]
        if isinstance(node, ast.List):
            return sp.Matrix(converted) if converted else sp.Matrix([])
        return sp.Tuple(*converted)

    def _set_value(self, values):
        if self.numeric:
            try:
                return set(values)
            except TypeError as exc:
                raise ReplError(str(exc), kind='TypeError') from None
        return symbolic.load_sympy().FiniteSet(
            *[symbolic.to_symbolic(value) for value in values])

    # -- nested evaluation ---------------------------------------------

    def eval_text(self, text, local_env=None):
        """Evaluate a fragment with the same mode and extra locals."""
        merged = dict(self.local_env)
        merged.update(local_env or {})
        result = evaluate_text(
            self.session, str(text), mode=self.mode, local_env=merged,
            origin=getattr(text, 'origin', None), _depth=self.depth + 1)
        if result is None:
            raise ReplError('empty expression', kind='ValueError')
        return result.value

    def _eval_arg(self, value):
        """Evaluate strings as expressions; pass already-evaluated values."""
        if isinstance(value, str):
            return self.eval_text(value)
        return value

    def _require_symbolic(self, name):
        if self.numeric:
            raise ReplError(
                f'*{name} is a symbolic command', kind='SymbolicError',
                hint='Use :mode auto or :mode symbolic to evaluate it.')

    def _calc(self, *args):
        if len(args) != 1:
            raise ReplError(
                'calc() takes exactly one expression', kind='TypeError')
        return args[0]

    # -- REPL command helpers ------------------------------------------

    def _summation(self, lower, upper, body):
        variable, start_text = _parse_range(lower)
        if not self.numeric:
            sp = symbolic.load_sympy()
            start = symbolic.to_symbolic(self.eval_text(start_text))
            stop = symbolic.to_symbolic(self._eval_arg(upper))
            sym = sp.Symbol(variable)
            expr = symbolic.to_symbolic(
                self.eval_text(body, {variable: sym}))
            return sp.summation(expr, (sym, start, stop))
        start = _as_int(self.eval_text(start_text))
        stop = _as_int(self._eval_arg(upper))
        if stop - start > 100000:
            raise ReplError('sum range is too large', kind='ValueError')
        total = self._zero()
        for value in range(start, stop + 1):
            total = self._add(total, self.eval_text(body, {variable: value}))
        return total

    def _product(self, lower, upper, body):
        variable, start_text = _parse_range(lower)
        if not self.numeric:
            sp = symbolic.load_sympy()
            start = symbolic.to_symbolic(self.eval_text(start_text))
            stop = symbolic.to_symbolic(self._eval_arg(upper))
            sym = sp.Symbol(variable)
            expr = symbolic.to_symbolic(
                self.eval_text(body, {variable: sym}))
            return sp.product(expr, (sym, start, stop))
        start = _as_int(self.eval_text(start_text))
        stop = _as_int(self._eval_arg(upper))
        if stop - start > 100000:
            raise ReplError('product range is too large', kind='ValueError')
        total = self._one()
        for value in range(start, stop + 1):
            total = self._mul(total, self.eval_text(body, {variable: value}))
        return total

    def _zero(self):
        if self.numeric:
            return 0
        return symbolic.load_sympy().Integer(0)

    def _one(self):
        if self.numeric:
            return 1
        return symbolic.load_sympy().Integer(1)

    def _add(self, left, right):
        if self.numeric:
            return left + right
        return symbolic.to_symbolic(left) + symbolic.to_symbolic(right)

    def _mul(self, left, right):
        if self.numeric:
            return left * right
        return symbolic.to_symbolic(left) * symbolic.to_symbolic(right)

    def _limit(self, *args):
        self._require_symbolic('lim')
        sp = symbolic.load_sympy()
        if len(args) == 2 and isinstance(args[0], str) and _ARROW_RE.search(args[0]):
            match = _ARROW_RE.match(args[0])
            if not match:
                raise ReplError(
                    'expected a constraint like x -> 0', kind='ValueError')
            variable, target_text = match.group(1), match.group(2)
            target = self.eval_text(target_text)
            expr = self._eval_arg(args[1])
            return sp.limit(expr, sp.Symbol(variable),
                            symbolic.to_symbolic(target))
        if len(args) == 3:
            expr, variable, target = args
            return sp.limit(symbolic.to_symbolic(expr), _as_symbol(variable),
                            symbolic.to_symbolic(target))
        raise ReplError(
            'limit(expr, x, value) or limit(x -> value, expr)',
            kind='TypeError')

    def _integral(self, *args):
        self._require_symbolic('int')
        sp = symbolic.load_sympy()
        if len(args) == 1:
            expr = symbolic.to_symbolic(args[0])
            return sp.integrate(expr, symbolic.infer_symbol(expr))
        if len(args) == 2:
            expr = symbolic.to_symbolic(args[0])
            return sp.integrate(expr, _as_symbol(args[1]))
        if len(args) == 3:
            lower, upper, expr = args
            expr = symbolic.to_symbolic(expr)
            variable = symbolic.infer_symbol(expr)
            return sp.integrate(
                expr, (variable, symbolic.to_symbolic(lower),
                       symbolic.to_symbolic(upper)))
        if len(args) == 4:
            lower, upper, expr, variable = args
            return sp.integrate(
                symbolic.to_symbolic(expr),
                (_as_symbol(variable), symbolic.to_symbolic(lower),
                 symbolic.to_symbolic(upper)))
        raise ReplError(
            'int(expr), int(expr, x), int(a, b, expr) or int(a, b, expr, x)',
            kind='TypeError')

    def _derivative(self, *args):
        self._require_symbolic('diff')
        sp = symbolic.load_sympy()
        if len(args) == 2:
            return sp.diff(symbolic.to_symbolic(args[0]), _as_symbol(args[1]))
        if len(args) == 3:
            return sp.diff(
                symbolic.to_symbolic(args[0]), _as_symbol(args[1]),
                _as_int(args[2]))
        raise ReplError('diff(expr, x) or diff(expr, x, n)', kind='TypeError')

    def _solve(self, equation, *symbols):
        self._require_symbolic('solve')
        sp = symbolic.load_sympy()
        expr = symbolic.to_symbolic(equation)
        vars_ = [_as_symbol(item) for item in symbols]
        if not vars_:
            vars_ = sorted(expr.free_symbols, key=lambda item: item.name)
        if vars_:
            values = sp.solve(expr, *vars_)
            if len(vars_) == 1 and isinstance(values, list):
                return symbolic.SolutionSet(str(vars_[0]), values)
            return values
        return sp.solve(expr)

    def _simplify(self, expr, *rest):
        self._require_symbolic('simplify')
        return symbolic.load_sympy().simplify(symbolic.to_symbolic(expr))

    def _expand(self, expr, *rest):
        self._require_symbolic('expand')
        return symbolic.load_sympy().expand(symbolic.to_symbolic(expr))

    def _factor(self, expr, *rest):
        self._require_symbolic('factor')
        return symbolic.load_sympy().factor(symbolic.to_symbolic(expr))

    def _vec(self, *components):
        if self.numeric:
            value = self._array(components)
            if value.ndim == 1:
                value = value.reshape(-1, 1)
            return value
        sp = symbolic.load_sympy()
        return sp.Matrix([symbolic.to_symbolic(item) for item in components])

    def _matrix(self, inner):
        if isinstance(inner, str) and _COMMAND_CALL_RE.search(inner):
            # A nested command such as *matrix(*vec(1; 2)): evaluate it
            # instead of splitting its source text into cells.
            return self.eval_text(inner)
        return self._matrix_value(inner)

    def _matrix_value(self, inner):
        text = inner if isinstance(inner, SourcedString) else str(inner)
        rows = []
        for row_text in _split_top_level(text, '|'):
            if not row_text.strip():
                continue
            cells = [cell for cell in split_top_level_args(row_text)
                     if cell.strip()]
            cursor = 0
            row = []
            for cell in cells:
                found = row_text.find(cell, cursor)
                if found < 0:
                    found = cursor
                cell_text = slice_with_origin(
                    row_text, found, found + len(cell))
                cursor = found + len(cell)
                row.append(self.eval_text(cell_text))
            rows.append(row)
        if not rows:
            raise ReplError('matrix is empty', kind='ValueError')
        width = len(rows[0])
        if any(len(row) != width for row in rows):
            raise ReplError(
                'matrix rows have different lengths', kind='ValueError')
        if self.numeric:
            return self._array(rows)
        sp = symbolic.load_sympy()
        return sp.Matrix([[symbolic.to_symbolic(cell) for cell in row]
                          for row in rows])

    def _det(self, inner):
        value = self._matrix(inner)
        if self.numeric:
            np = numeric.numpy()
            try:
                return np.linalg.det(value)
            except np.linalg.LinAlgError as exc:
                raise ReplError(str(exc), kind='ValueError') from None
        # Non-numeric matrices are SymPy objects (the optional extra).
        return value.det()  # pyright: ignore[reportAttributeAccessIssue]

    def _set_literal(self, inner):
        text = inner if isinstance(inner, SourcedString) else str(inner)
        parts = [part for part in _split_top_level(text, ';') if part.strip()]
        if len(parts) == 2:
            return self._set_builder(parts[0], parts[1])
        values = []
        cursor = 0
        for part in split_top_level_args(text):
            if not part.strip():
                continue
            found = text.find(part, cursor)
            if found < 0:
                found = cursor
            values.append(self.eval_text(
                slice_with_origin(text, found, found + len(part))))
            cursor = found + len(part)
        return self._set_value(values)

    def _set_builder(self, element_text, condition_text):
        """Evaluate ``{x | condition}`` as a SymPy ConditionSet."""
        if self.numeric:
            raise ReplError(
                'set-builder notation is symbolic', kind='SymbolicError',
                hint='Use :mode symbolic to evaluate it, or *set(a, b) '
                     'for a finite set of elements.')
        sp = symbolic.load_sympy()
        element = symbolic.to_symbolic(self.eval_text(element_text))
        if not getattr(element, 'is_Symbol', False):
            raise ReplError(
                'set-builder needs a variable before ";"', kind='ValueError',
                hint='For a finite set use commas or 3+ parts: *set(1; 2; 3).')
        condition = symbolic.to_symbolic(
            self.eval_text(condition_text, {str(element): element}))
        return sp.ConditionSet(element, condition)


# ----------------------------------------------------------------------
# Operator helpers
# ----------------------------------------------------------------------


def _is_exact_scalar(value):
    """True for the scalar types exact arithmetic understands."""
    return isinstance(value, (int, float, complex, Fraction))


def _is_integral_scalar(value):
    """True when *value* is a whole number (int, Fraction or float)."""
    if isinstance(value, bool):
        return True
    if isinstance(value, int):
        return True
    if isinstance(value, Fraction):
        return value.denominator == 1
    if isinstance(value, float):
        return math.isfinite(value) and value.is_integer()
    return False


def _coerce_fraction(value):
    """Turn a Fraction into a float for the NumPy/float fallback path."""
    if isinstance(value, Fraction):
        return float(value)
    return value


def _exact_binop(op, left, right):
    """Numeric operator that keeps rational values exact where it can."""
    if not (_is_exact_scalar(left) and _is_exact_scalar(right)):
        return _numeric_binop(
            op, _coerce_fraction(left), _coerce_fraction(right))
    if isinstance(op, ast.Pow):
        return _exact_power(left, right)
    try:
        if isinstance(op, ast.Add):
            return left + right
        if isinstance(op, ast.Sub):
            return left - right
        if isinstance(op, ast.Mult):
            return left * right
        if isinstance(op, ast.Div):
            if _is_zero(right):
                raise ZeroDivisionError('division by zero')
            if isinstance(left, int) and isinstance(right, int):
                return Fraction(left, right)
            return left / right
        if isinstance(op, ast.FloorDiv):
            if _is_zero(right):
                raise ZeroDivisionError('division by zero')
            return left // right
        if isinstance(op, ast.Mod):
            if _is_zero(right):
                raise ZeroDivisionError('division by zero')
            return left % right
        if isinstance(op, ast.BitOr):
            return left | right
        if isinstance(op, ast.BitAnd):
            return left & right
    except ZeroDivisionError:
        raise ReplError('division by zero',
                        kind='ZeroDivisionError') from None
    except ReplError:
        raise
    except Exception as exc:
        raise ReplError(str(exc), kind=type(exc).__name__) from None
    raise ReplError(
        f'unsupported operator {type(op).__name__}', kind='SyntaxError')


def _exact_power(base, exponent):
    """Power with a guard against enormous exact results."""
    if isinstance(exponent, Fraction) and exponent.denominator == 1:
        exponent = exponent.numerator
    if isinstance(exponent, int) and not isinstance(exponent, bool):
        if power_is_too_large(base, exponent):
            raise ReplError(
                'exponent too large', kind='ValueError',
                hint='The exact result would be too large to display.')
        if exponent < 0 and isinstance(base, int):
            base = Fraction(base)
    try:
        return base ** exponent
    except ZeroDivisionError:
        raise ReplError('division by zero',
                        kind='ZeroDivisionError') from None
    except OverflowError as exc:
        raise ReplError(str(exc), kind='OverflowError') from None
    except ReplError:
        raise
    except Exception as exc:
        raise ReplError(str(exc), kind=type(exc).__name__) from None


def _numeric_binop(op, left, right):
    np = numeric.numpy()
    with np.errstate(all='ignore'):
        try:
            if isinstance(op, ast.Add):
                return left + right
            if isinstance(op, ast.Sub):
                return left - right
            if isinstance(op, ast.Mult):
                return left * right
            if isinstance(op, ast.Div):
                if _is_zero(right):
                    raise ZeroDivisionError('division by zero')
                return left / right
            if isinstance(op, ast.FloorDiv):
                if _is_zero(right):
                    raise ZeroDivisionError('division by zero')
                return left // right
            if isinstance(op, ast.Mod):
                if _is_zero(right):
                    raise ZeroDivisionError('division by zero')
                return left % right
            if isinstance(op, ast.Pow):
                if isinstance(left, (int, float)) and isinstance(right, (int, float)):
                    return bounded_power(left, right)
                return np.power(left, right)
            if isinstance(op, ast.MatMult):
                return np.matmul(left, right)
            if isinstance(op, ast.BitOr):
                return left | right
            if isinstance(op, ast.BitAnd):
                return left & right
        except ZeroDivisionError:
            raise ReplError('division by zero',
                            kind='ZeroDivisionError') from None
        except ReplError:
            raise
        except Exception as exc:
            raise ReplError(str(exc), kind=type(exc).__name__) from None
    raise ReplError(
        f'unsupported operator {type(op).__name__}', kind='SyntaxError')


def _symbolic_binop(op, left, right):
    sp = symbolic.load_sympy()
    a = symbolic.to_symbolic(left)
    b = symbolic.to_symbolic(right)
    if isinstance(op, ast.Pow):
        if getattr(b, 'is_number', False):
            try:
                if abs(complex(b)) > 1000:
                    raise ReplError('exponent too large', kind='ValueError')
            except (TypeError, ValueError):
                pass
        return a ** b
    if isinstance(op, ast.Add):
        return a + b
    if isinstance(op, ast.Sub):
        return a - b
    if isinstance(op, ast.Mult):
        return a * b
    if isinstance(op, ast.Div):
        if b == 0:
            raise ReplError('division by zero', kind='ZeroDivisionError')
        return a / b
    if isinstance(op, ast.FloorDiv):
        return sp.floor(a / b)
    if isinstance(op, ast.Mod):
        return sp.Mod(a, b)
    if isinstance(op, ast.MatMult):
        return a * b
    if isinstance(op, ast.BitOr):
        return sp.Union(a, b)
    if isinstance(op, ast.BitAnd):
        return sp.Intersection(a, b)
    raise ReplError(
        f'unsupported operator {type(op).__name__}', kind='SyntaxError')


def _python_compare(op, left, right):
    if isinstance(op, ast.Eq):
        return left == right
    if isinstance(op, ast.NotEq):
        return left != right
    if isinstance(op, ast.Lt):
        return left < right
    if isinstance(op, ast.LtE):
        return left <= right
    if isinstance(op, ast.Gt):
        return left > right
    if isinstance(op, ast.GtE):
        return left >= right
    raise ReplError(
        f'unsupported comparison {type(op).__name__}', kind='SyntaxError')


def _is_zero(value):
    try:
        return bool(value == 0)
    except Exception:
        return False


def _node_width(node):
    if isinstance(node, ast.Name):
        return max(1, len(node.id))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return max(1, len(node.func.id))
    if isinstance(node, ast.Constant):
        return max(1, len(str(node.value)))
    return 1


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------

_ARROW_RE = re.compile(r'^\s*([A-Za-z_]\w*)\s*(?:->|→|=>|to|=)\s*(.+)$', re.S)


def _parse_range(text):
    match = re.match(r'^\s*([A-Za-z_]\w*)\s*=(?!=)\s*(.+)$', str(text), re.S)
    if not match:
        raise ReplError(
            'expected a range like k=1', kind='ValueError',
            hint='Example: *sum(k=1 ; 5 ; k^2)')
    return match.group(1), match.group(2)


def _as_int(value):
    if symbolic.is_symbolic_value(value):
        sp = symbolic.load_sympy()
        if getattr(value, 'free_symbols', None):
            raise ReplError(
                f'expected a number, got {sp.sstr(value)}', kind='ValueError',
                hint='Use :mode symbolic for symbolic bounds.')
        value = complex(sp.N(value))
    item = getattr(value, 'item', None)
    if callable(item):
        try:
            value = item()
        except Exception:
            pass
    if isinstance(value, complex) and value.imag == 0:
        value = value.real
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, int):
        return value
    raise ReplError(f'expected an integer, got {value!r}', kind='ValueError')


def _as_symbol(value):
    sp = symbolic.load_sympy()
    if symbolic.is_symbolic_value(value):
        if getattr(value, 'is_Symbol', False):
            return value
        return sp.Symbol(str(value))
    if isinstance(value, str):
        return sp.Symbol(value)
    raise ReplError(
        f'expected a variable name, got {value!r}', kind='ValueError')


def _split_top_level(text, separator):
    """Split *text* on *separator* outside (), {} and [] and quotes."""
    parts = []
    depth = 0
    in_quote = False
    start = 0
    for index, char in enumerate(text):
        if char == '"' and (index == 0 or text[index - 1] != '\\'):
            in_quote = not in_quote
        elif not in_quote:
            if char in '([{':
                depth += 1
            elif char in ')]}' and depth > 0:
                depth -= 1
        if char == separator and depth == 0 and not in_quote:
            parts.append(slice_with_origin(text, start, index))
            start = index + 1
    parts.append(slice_with_origin(text, start, len(text)))
    return parts
