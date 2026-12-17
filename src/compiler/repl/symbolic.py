"""Lazy SymPy backend for the REPL.

SymPy is an optional extra. It is imported only when a symbolic
operation actually runs, so numeric sessions - and the CLI, LSP and
editor startup paths - never pay its import cost. The frozen binaries do
not bundle it (see ``scripts/build_binaries.py``); they load the optional
add-on described in :mod:`compiler.repl.addon` instead.

When the import fails, callers get :class:`SymbolicUnavailable` whose
message depends on the install type: pip users are told to install
``easy-math-lang[symbolic]``, frozen users are told to re-run the
installer with the symbolic component (or fix a mismatched add-on).
"""

from __future__ import annotations

import re
import sys

from . import addon

INSTALL_HINT = (
    'Symbolic evaluation needs the optional SymPy backend.\n'
    'Install it with: pip install easy-math-lang[symbolic]'
)


class SymbolicUnavailable(Exception):
    """Raised when a symbolic operation cannot load its SymPy backend."""

    def __init__(self, message=None, hint=None):
        message = message or INSTALL_HINT
        super().__init__(message)
        self.hint = hint if hint is not None else INSTALL_HINT


_sympy = None
_failed = False
_failure = None


def load_sympy():
    """Import and return SymPy once; raise SymbolicUnavailable on failure."""
    global _sympy, _failed, _failure
    if _sympy is not None:
        return _sympy
    if _failed:
        if _failure is not None:
            raise SymbolicUnavailable(*_failure)
        raise SymbolicUnavailable()
    addon_path = None
    if addon.is_frozen():
        try:
            addon_path = addon.activate()
        except addon.AddonProblem as exc:
            _failed = True
            _failure = (str(exc), exc.hint)
            raise SymbolicUnavailable(*_failure) from None
        if addon_path not in sys.path:
            sys.path.insert(0, addon_path)
    try:
        import sympy  # noqa: F401 - imported lazily on purpose
    except Exception as exc:
        _failed = True
        if addon_path is not None:
            _failure = (
                'the symbolic engine could not be loaded',
                f'{addon_path}: {exc}\n'
                f'Reinstall the "{addon.INSTALL_COMPONENT}" component.')
        else:
            _failure = (INSTALL_HINT, INSTALL_HINT)
        raise SymbolicUnavailable(*_failure) from None
    _sympy = sympy
    return _sympy


def is_available():
    """True when SymPy can be imported (does not raise)."""
    try:
        load_sympy()
    except SymbolicUnavailable:
        return False
    return True


def reset_cache():
    """Forget the cached import result (tests only)."""
    global _sympy, _failed, _failure
    _sympy = None
    _failed = False
    _failure = None


def is_symbolic_value(value):
    """True for SymPy objects without importing SymPy."""
    module = type(value).__module__ or ''
    return module == 'sympy' or module.startswith('sympy.')


def symbol(name):
    """A plain SymPy symbol called *name*."""
    sp = load_sympy()
    return sp.Symbol(name)


def to_symbolic(value):
    """Convert a REPL value to a SymPy object."""
    sp = load_sympy()
    if is_symbolic_value(value):
        return value
    if isinstance(value, bool):
        return sp.true if value else sp.false
    if isinstance(value, (int, float, complex)):
        return sp.sympify(value)
    if isinstance(value, str):
        return sp.sympify(value)
    tolist = getattr(value, 'tolist', None)
    if callable(tolist):
        try:
            return sp.Matrix(tolist())
        except Exception:
            pass
    if isinstance(value, (list, tuple)):
        return sp.Matrix(list(value))
    if isinstance(value, (set, frozenset)):
        return sp.FiniteSet(*[to_symbolic(v) for v in value])
    return sp.sympify(value)


def functions():
    """Name -> SymPy callable for the symbolic backend."""
    sp = load_sympy()
    return {
        'sin': sp.sin,
        'cos': sp.cos,
        'tan': sp.tan,
        'cot': lambda x: 1 / sp.tan(x),
        'sec': lambda x: 1 / sp.cos(x),
        'csc': lambda x: 1 / sp.sin(x),
        'arcsin': sp.asin,
        'arccos': sp.acos,
        'arctan': sp.atan,
        'sinh': sp.sinh,
        'cosh': sp.cosh,
        'tanh': sp.tanh,
        'coth': lambda x: 1 / sp.tanh(x),
        'sqrt': sp.sqrt,
        'cbrt': lambda x: sp.real_root(x, 3),
        'log': lambda x: sp.log(x, 10),
        'ln': sp.log,
        'abs': sp.Abs,
        'exp': sp.exp,
        'root': _root,
        'binom': sp.binomial,
        'factorial': sp.factorial,
        'floor': sp.floor,
        'ceil': sp.ceiling,
        'gcd': sp.gcd,
        'lcm': sp.lcm,
        'max': sp.Max,
        'min': sp.Min,
        'transpose': sp.transpose,
        'norm': _norm,
        'dot': _dot,
        'diff': sp.diff,
        'derivative': sp.diff,
        'integrate': sp.integrate,
        'integral': sp.integrate,
        'solve': sp.solve,
        'simplify': sp.simplify,
        'expand': sp.expand,
        'factor': sp.factor,
        'limit': sp.limit,
    }


def _root(n, x):
    sp = load_sympy()
    try:
        n = int(n)
    except Exception:
        return sp.Pow(x, 1 / n)
    if n < 0:
        return sp.Pow(x, 1 / n)
    return sp.real_root(x, n)


def _norm(value):
    sp = load_sympy()
    matrix = to_symbolic(value)
    if getattr(matrix, 'is_Matrix', False):
        return sp.sqrt(sum(v ** 2 for v in matrix))
    return sp.Abs(matrix)


def _dot(left, right):
    sp = load_sympy()
    a, b = to_symbolic(left), to_symbolic(right)
    if getattr(a, 'is_Matrix', False) and getattr(b, 'is_Matrix', False):
        return a.dot(b)
    return sp.expand(a * b)


def format_expr(expr, digits=12):
    """One-line text for a SymPy value, with a decimal approximation.

    Exact numbers that are not plain integers show both forms, e.g.
    ``sqrt(2) ≈ 1.41421356237`` or ``1/3 ≈ 0.333333333333``. Powers use
    the ezmath ``^`` spelling instead of Python's ``**``, floating-point
    noise is rounded to *digits* significant digits, and matrices are
    printed as aligned grids.
    """
    sp = load_sympy()
    if isinstance(expr, SolutionSet):
        symbol = getattr(expr, 'symbol', None)
        values = [format_expr(item, digits) for item in expr]
        if symbol is None:
            return '[' + ', '.join(values) + ']'
        if not values:
            return f'{symbol} = (no solution)'
        return ', '.join(f'{symbol} = {item}' for item in values)
    if isinstance(expr, sp.MatrixBase):
        return _format_matrix(expr, digits) + _unevaluated_note(expr, sp)
    if isinstance(expr, sp.FiniteSet) or isinstance(expr, set):
        items = list(expr)
        return '{' + ', '.join(format_expr(item, digits) for item in items) + '}'
    if isinstance(expr, (list, tuple)):
        items = list(expr)
        return '[' + ', '.join(format_expr(item, digits) for item in items) + ']'
    if isinstance(expr, dict):
        return '{' + ', '.join(
            f'{format_expr(k, digits)}: {format_expr(v, digits)}'
            for k, v in expr.items()) + '}'
    text = _render(sp.sstr(expr))
    note = _unevaluated_note(expr, sp)
    try:
        if (expr.is_number and expr.is_real
                and not expr.is_Integer and not expr.is_Float):
            approx = sp.N(expr, digits)
            approx_text = _render(sp.sstr(approx))
            if approx_text != text:
                return f'{text} ≈ {approx_text}{note}'
    except Exception:
        pass
    return text + note


def _format_matrix(expr, digits):
    """A matrix or column vector as an aligned ``[...]`` grid."""
    sp = load_sympy()
    rows = expr.tolist()
    if not rows:
        return '[]'
    if not isinstance(rows[0], (list, tuple)):
        rows = [[item] for item in rows]
    cells = [[format_expr(sp.sympify(item), digits) for item in row]
             for row in rows]
    widths = [max(len(row[column]) for row in cells)
              for column in range(len(cells[0]))]
    lines = []
    for row in cells:
        lines.append('[' + '  '.join(
            cell.rjust(widths[index]) for index, cell in enumerate(row)) + ']')
    return '\n'.join(lines)


class SolutionSet(list):
    """A ``solve`` result that remembers the symbol it solved for."""

    def __init__(self, symbol, values):
        super().__init__(values)
        self.symbol = symbol


_FLOAT_RE = re.compile(
    r'(?<![\w.])(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?(?![\w.])'
    r'|(?<![\w.])\d+[eE][+-]?\d+(?![\w.])')


def _render(text):
    """Use ezmath spellings and tidy floating-point noise in SymPy text."""
    return _tidy_numbers(text.replace('**', '^'))


def _tidy_numbers(text, digits=12):
    """Round float literals in *text* to *digits* significant digits."""
    def replace(match):
        token = match.group(0)
        try:
            value = float(token)
        except ValueError:  # pragma: no cover - the regex only matches floats
            return token
        if value.is_integer() and abs(value) < 1e16:
            return str(int(value))
        return f'{value:.{digits}g}'
    return _FLOAT_RE.sub(replace, text)


def _unevaluated_note(expr, sp):
    """A short note when the result still holds an unevaluated operation."""
    markers = [getattr(sp, name, None) for name in
               ('Integral', 'Limit', 'Sum', 'Product', 'Derivative')]
    markers = [marker for marker in markers if marker is not None]
    try:
        if markers and expr.has(*markers):
            return ' (no closed form found; returned unevaluated)'
    except Exception:
        pass
    return ''


def infer_symbol(expr):
    """The first free symbol of *expr*, or a fresh ``x``."""
    sp = load_sympy()
    expr = to_symbolic(expr)
    free = sorted(getattr(expr, 'free_symbols', set()), key=lambda s: s.name)
    return free[0] if free else sp.Symbol('x')
