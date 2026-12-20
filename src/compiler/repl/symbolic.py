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

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from fractions import Fraction

from . import addon

INSTALL_HINT = (
    'Symbolic evaluation needs the optional SymPy backend.\n'
    'Install it with: pip install easy-math-lang[symbolic]'
)

#: Environment switch for the source-checkout auto-install:
#: ``1`` installs without asking, ``0`` never installs.
AUTO_INSTALL_ENV = 'EZMATH_AUTO_INSTALL'
#: Kept in lockstep with the add-on manifest built from uv.lock
#: (SymPy 1.14.0 + mpmath 1.3.0) so source installs behave like frozen
#: ones. Update these together with the installer add-on.
INSTALL_PINS = ('sympy==1.14.0', 'mpmath==1.3.0')
INSTALL_PROMPT = 'SymPy is needed for symbolic mode. Install it now? [Y/n] '
#: Shown on the next symbolic attempt after an explicit "n"/"no".
DECLINED_HINT = (
    'SymPy install was declined earlier. Restart the REPL, or run '
    '`:install-symbolic` to be asked again.')


class SymbolicUnavailable(Exception):
    """Raised when a symbolic operation cannot load its SymPy backend."""

    def __init__(self, message=None, hint=None):
        message = message or INSTALL_HINT
        super().__init__(message)
        self.hint = hint if hint is not None else INSTALL_HINT


class InstallCancelled(Exception):
    """The install prompt was cancelled with Ctrl-C or Ctrl-D.

    This only cancels the current command: nothing is cached, so the
    next symbolic attempt asks again.
    """


_sympy = None
_failed = False
_failure = None
_declined = False


# ----------------------------------------------------------------------
# Source-checkout auto-install (never used by frozen builds)
# ----------------------------------------------------------------------

def _import_sympy():
    """Import SymPy lazily (the one real import site; tests patch it)."""
    # Optional extra: pyright runs without the symbolic add-on installed.
    import sympy  # pyright: ignore[reportMissingImports]
    return sympy


def _is_tty(stream):
    """True when *stream* is an interactive terminal (never raises)."""
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def install_decision(environ=None, stdin=None, stdout=None):
    """Return ``'install'``, ``'prompt'`` or ``'skip'`` for a missing SymPy.

    ``EZMATH_AUTO_INSTALL=1`` installs without asking and ``=0`` never
    installs. Otherwise a real terminal gets one prompt; CI and
    redirected streams only get the manual command.
    """
    environ = os.environ if environ is None else environ
    value = environ.get(AUTO_INSTALL_ENV, '').strip().lower()
    if value in ('0', 'false', 'no', 'off'):
        return 'skip'
    if value in ('1', 'true', 'yes', 'on'):
        return 'install'
    if environ.get('CI'):
        return 'skip'
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    if not (_is_tty(stdin) and _is_tty(stdout)):
        return 'skip'
    return 'prompt'


def _has_pip():
    """True when this interpreter can run ``-m pip``."""
    try:
        return importlib.util.find_spec('pip') is not None
    except Exception:
        return False


def install_command():
    """The argv that installs the pinned SymPy, or None if no tool exists."""
    if _has_pip():
        return [sys.executable, '-m', 'pip', 'install', *INSTALL_PINS]
    if shutil.which('uv'):
        # --python: install into this venv even when VIRTUAL_ENV is unset.
        return ['uv', 'pip', 'install', '--python', sys.executable,
                *INSTALL_PINS]
    return None


def manual_install_command():
    """The exact copy-paste install commands for this machine.

    ``uv pip install --python <this interpreter>`` works in a venv
    without pip; the interpreter's own ``-m pip`` is the alternative.
    """
    uv_command = ['uv', 'pip', 'install', '--python', sys.executable,
                  *INSTALL_PINS]
    pip_command = [sys.executable, '-m', 'pip', 'install', *INSTALL_PINS]
    return (f'{subprocess.list2cmdline(uv_command)}\n'
            f'or: {subprocess.list2cmdline(pip_command)}')


def _manual(command):
    """Indent a multi-line manual command under an 'Install it with:' line."""
    return command.replace('\n', '\n  ')


def _ask_install():
    """Ask until the answer is yes or no.

    Empty means yes (the ``[Y/n]`` default); anything that is not
    y/yes/n/no is asked again. Ctrl-C and Ctrl-D raise
    :class:`InstallCancelled` without recording a decision.
    """
    while True:
        try:
            answer = input(INSTALL_PROMPT)
        except (EOFError, KeyboardInterrupt):
            raise InstallCancelled() from None
        value = answer.strip().lower()
        if value in ('', 'y', 'yes'):
            return True
        if value in ('n', 'no'):
            return False


def _run_install(command):
    """Run *command*; return ``(ok, output)`` and never raise."""
    try:
        result = subprocess.run(command, capture_output=True, text=True)
    except Exception as exc:
        return False, str(exc)
    parts = [part.strip() for part in (result.stdout, result.stderr)
             if part and part.strip()]
    return result.returncode == 0, '\n'.join(parts)


def _install_and_retry():
    """Install SymPy from source and import it; None when that fails.

    On failure the module-level ``_failure`` is set to a readable
    message plus an actionable hint, so callers raise
    :class:`SymbolicUnavailable` instead of a raw traceback. A cancelled
    prompt raises :class:`InstallCancelled` and records nothing.
    """
    global _failed, _failure, _declined
    command = manual_install_command()
    decision = install_decision()

    if decision == 'skip':
        reason = ('Automatic install is disabled (non-interactive terminal '
                  f'or {AUTO_INSTALL_ENV}=0).')
    else:
        accepted = True
        if decision == 'prompt':
            accepted = _ask_install()
        if not accepted:
            _declined = True
            reason = 'Installation was declined.'
        else:
            argv = install_command()
            if argv is None:
                reason = ('pip is not available in this interpreter and uv '
                          'is not on PATH.')
            else:
                ok, output = _run_install(argv)
                if not ok:
                    detail = output or 'the installer exited with an error.'
                    message = (
                        'Symbolic mode could not install SymPy automatically.\n'
                        f'{detail}\n'
                        f'Install it by hand with:\n  {_manual(command)}')
                    _failed = True
                    _failure = (message,
                                f'Install it by hand with:\n  {_manual(command)}')
                    return None
                try:
                    return _import_sympy()
                except Exception as exc:
                    message = (
                        'SymPy was installed but still cannot be imported.\n'
                        f'{exc}\n'
                        f'Try installing it by hand with:\n  {_manual(command)}')
                    _failed = True
                    _failure = (message,
                                f'Install it by hand with:\n  {_manual(command)}')
                    return None

    message = (
        'Symbolic evaluation needs the optional SymPy backend.\n'
        f'{reason}\n'
        f'Install it with:\n  {_manual(command)}')
    _failed = True
    _failure = (message, f'Install it with:\n  {_manual(command)}')
    return None


def load_sympy():
    """Import and return SymPy once; raise SymbolicUnavailable on failure.

    Frozen builds load the optional add-on and never install anything.
    Source checkouts offer a one-time pinned install when SymPy is
    missing (see :func:`install_decision`), then retry the import.
    """
    global _sympy, _failed, _failure
    if _sympy is not None:
        return _sympy
    if _failed:
        if _declined:
            raise SymbolicUnavailable(
                'Symbolic evaluation needs the optional SymPy backend.\n'
                'Installation was declined earlier.',
                DECLINED_HINT)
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
        sympy = _import_sympy()
    except Exception as exc:
        if addon_path is not None:
            # Frozen build: never pip install. Point at the installer.
            _failed = True
            _failure = (
                'the symbolic engine could not be loaded',
                f'{addon_path}: {exc}\n'
                f'Reinstall the "{addon.INSTALL_COMPONENT}" component.')
            raise SymbolicUnavailable(*_failure) from None
        if isinstance(exc, ImportError):
            sympy = _install_and_retry()
            if sympy is not None:
                _sympy = sympy
                return _sympy
            raise SymbolicUnavailable(
                *(_failure or (INSTALL_HINT, INSTALL_HINT))) from None
        _failed = True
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


def clear_failure():
    """Forget a cached failure/decline so the next attempt asks again."""
    global _failed, _failure, _declined
    _failed = False
    _failure = None
    _declined = False


def reset_cache():
    """Forget the cached import result (tests only)."""
    global _sympy
    _sympy = None
    clear_failure()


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
    if isinstance(value, Fraction):
        return sp.Rational(value.numerator, value.denominator)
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


def format_expr(expr, digits=12, exact=False, decimal_hint=False):
    """One-line text for a SymPy value, with a decimal approximation.

    Exact numbers that are not plain integers show both forms, e.g.
    ``sqrt(2) ≈ 1.41421356237`` or ``1/3 ≈ 0.333333333333``. In *exact*
    number mode a rational result is shown alone (``1/3``) unless
    *decimal_hint* asks for the approximation; irrational results keep
    their symbolic form plus the approximation. Powers use the ezmath
    ``^`` spelling instead of Python's ``**``, floating-point noise is
    rounded to *digits* significant digits, and matrices are printed as
    aligned grids.
    """
    sp = load_sympy()
    if isinstance(expr, SolutionSet):
        symbol = getattr(expr, 'symbol', None)
        values = [format_expr(item, digits, exact, decimal_hint)
                  for item in expr]
        if symbol is None:
            return '[' + ', '.join(values) + ']'
        if not values:
            return f'{symbol} = (no solution)'
        return ', '.join(f'{symbol} = {item}' for item in values)
    if isinstance(expr, sp.MatrixBase):
        return (_format_matrix(expr, digits, exact, decimal_hint)
                + _unevaluated_note(expr, sp))
    if isinstance(expr, sp.FiniteSet) or isinstance(expr, set):
        items = list(expr)
        return '{' + ', '.join(
            format_expr(item, digits, exact, decimal_hint)
            for item in items) + '}'
    if isinstance(expr, (list, tuple)):
        items = list(expr)
        return '[' + ', '.join(
            format_expr(item, digits, exact, decimal_hint)
            for item in items) + ']'
    if isinstance(expr, dict):
        return '{' + ', '.join(
            f'{format_expr(k, digits, exact, decimal_hint)}: '
            f'{format_expr(v, digits, exact, decimal_hint)}'
            for k, v in expr.items()) + '}'
    text = _render(sp.sstr(expr))
    note = _unevaluated_note(expr, sp)
    try:
        if (expr.is_number and expr.is_real
                and not expr.is_Integer and not expr.is_Float):
            if exact and not decimal_hint and expr.is_Rational:
                return text + note
            approx = sp.N(expr, digits)
            approx_text = _render(sp.sstr(approx))
            if approx_text != text:
                return f'{text} ≈ {approx_text}{note}'
    except Exception:
        pass
    return text + note


def _format_matrix(expr, digits, exact=False, decimal_hint=False):
    """A matrix or column vector as an aligned ``[...]`` grid."""
    sp = load_sympy()
    rows = expr.tolist()
    if not rows:
        return '[]'
    if not isinstance(rows[0], (list, tuple)):
        rows = [[item] for item in rows]
    cells = [[format_expr(sp.sympify(item), digits, exact, decimal_hint)
              for item in row] for row in rows]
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
