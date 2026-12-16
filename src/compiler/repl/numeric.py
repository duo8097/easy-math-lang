"""NumPy helpers for numeric REPL evaluation.

NumPy is already a compiler dependency, but it is imported lazily here so
``ezmath repl`` starts quickly and a session that never evaluates
anything pays nothing.
"""

from __future__ import annotations

import math

_numpy = None


def numpy():
    """Import and cache NumPy."""
    global _numpy
    if _numpy is None:
        import numpy
        _numpy = numpy
    return _numpy


def functions():
    """Name -> NumPy callable for the numeric backend."""
    np = numpy()
    from ..safemath import numpy_funcs

    table = dict(numpy_funcs())
    table.update({
        'root': _root,
        'binom': _binom,
        'factorial': _factorial,
        'floor': np.floor,
        'ceil': np.ceil,
        'gcd': np.gcd,
        'lcm': np.lcm,
        'max': np.maximum,
        'min': np.minimum,
        'transpose': np.transpose,
        'norm': np.linalg.norm,
        'dot': _dot,
    })
    return table


def _dot(left, right):
    """Dot product; column/row vectors are flattened first."""
    np = numpy()
    a = np.asarray(left)
    b = np.asarray(right)
    if a.ndim == 2 and 1 in a.shape and b.ndim == 2 and 1 in b.shape:
        return np.dot(a.ravel(), b.ravel())
    return np.dot(a, b)


def constants():
    """``{'pi': ..., 'e': ...}`` as NumPy floats."""
    from ..safemath import numpy_consts
    return numpy_consts()


def errstate():
    """Ignore NumPy floating-point warnings (nan/inf are shown instead)."""
    return numpy().errstate(all='ignore')


def _root(n, x):
    np = numpy()
    n_arr = np.asarray(n, dtype=float)
    x_arr = np.asarray(x, dtype=float)
    with np.errstate(invalid='ignore', divide='ignore'):
        magnitude = np.power(np.abs(x_arr), 1.0 / n_arr)
        result = np.sign(x_arr) * magnitude
        even = np.isclose(np.mod(n_arr, 2), 0)
        result = np.where((x_arr < 0) & even, np.nan, result)
    return _scalarize(result)


def _binom(n, k):
    np = numpy()
    try:
        return math.comb(int(n), int(k))
    except (TypeError, ValueError):
        n_arr = np.asarray(n, dtype=float)
        k_arr = np.asarray(k, dtype=float)
        return _scalarize(math.gamma(n_arr + 1)
                          / (math.gamma(k_arr + 1)
                             * math.gamma(n_arr - k_arr + 1)))


def _factorial(n):
    np = numpy()
    try:
        return math.factorial(int(n))
    except (TypeError, ValueError):
        return _scalarize(math.gamma(np.asarray(n, dtype=float) + 1))


def _scalarize(value):
    """Turn 0-d arrays and NumPy scalars into plain Python scalars."""
    np = numpy()
    if isinstance(value, np.ndarray) and value.ndim == 0:
        return value.item()
    if isinstance(value, np.generic):
        return value.item()
    return value


def format_value(value):
    """Human-readable text for a numeric result."""
    module = type(value).__module__ or ''
    if module.startswith('numpy'):
        np = numpy()
        if isinstance(value, np.ndarray):
            if value.ndim == 0:
                value = value.item()
            else:
                return np.array2string(
                    value, separator=', ',
                    formatter={
                        'float_kind': lambda item: _format_float(float(item)),
                        'complex_kind': lambda item: _format_complex(
                            complex(item)),
                    })
        elif isinstance(value, np.generic):
            value = value.item()
    if isinstance(value, bool):
        return 'True' if value else 'False'
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _format_float(value)
    if isinstance(value, complex):
        return _format_complex(value)
    if isinstance(value, str):
        return value
    return str(value)


def _format_complex(value):
    real = _format_float(value.real)
    imag = _format_float(abs(value.imag))
    sign = '+' if value.imag >= 0 else '-'
    return f'{real} {sign} {imag}j'


def _format_float(value):
    if math.isnan(value):
        return 'nan'
    if math.isinf(value):
        return 'inf' if value > 0 else '-inf'
    rounded = round(value)
    if value.is_integer() and abs(value) < 1e16:
        return str(int(value))
    if abs(value - rounded) <= 1e-12 * max(1.0, abs(value)):
        return str(int(rounded))
    # 12 significant digits hide binary noise such as 0.30000000000000004.
    return f'{value:.12g}'
