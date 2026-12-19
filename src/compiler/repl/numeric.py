"""NumPy helpers for numeric REPL evaluation.

NumPy is already a compiler dependency, but it is imported lazily here so
``ezmath repl`` starts quickly and a session that never evaluates
anything pays nothing.
"""

from __future__ import annotations

import math
from fractions import Fraction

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


# ----------------------------------------------------------------------
# Exact numbers (fractions)
# ----------------------------------------------------------------------


def as_fraction(value):
    """Exact rational form of a numeric literal, or None.

    Decimal literals are read through their shortest text form, so
    ``0.1`` becomes ``1/10`` instead of the binary float that is only
    close to it. Infinities and NaNs have no exact form.
    """
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        return Fraction(int(value))
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        return Fraction(str(value))
    return None


def exact_root(n, value):
    """Exact rational ``n``-th root of *value*, or None when irrational.

    ``sqrt(9)`` and ``sqrt(1/4)`` become ``3`` and ``1/2``; ``sqrt(2)``
    returns None so the caller can fall back to its float function.
    """
    if isinstance(n, Fraction):
        if n.denominator != 1:
            return None
        n = n.numerator
    elif isinstance(n, float) and n.is_integer():
        n = int(n)
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        return None
    fraction = as_fraction(value)
    if fraction is None:
        return None
    if fraction == 0:
        return Fraction(0)
    negative = fraction < 0
    if negative and n % 2 == 0:
        return None
    numerator = abs(fraction.numerator)
    denominator = fraction.denominator
    root_numerator = _integer_nth_root(numerator, n)
    root_denominator = _integer_nth_root(denominator, n)
    if root_numerator ** n != numerator:
        return None
    if root_denominator ** n != denominator:
        return None
    if negative:
        root_numerator = -root_numerator
    return Fraction(root_numerator, root_denominator)


def _integer_nth_root(value, n):
    """Largest integer ``r`` with ``r ** n <= value`` (value >= 0)."""
    if value < 2:
        return value
    if n >= value.bit_length():
        # 2 ** n already exceeds value; computing guess ** (n - 1)
        # with a huge index would allocate an enormous integer.
        return 1
    guess = 1 << ((value.bit_length() + n - 1) // n)
    while True:
        next_guess = ((n - 1) * guess + value // guess ** (n - 1)) // n
        if next_guess >= guess:
            break
        guess = next_guess
    while guess ** n > value:
        guess -= 1
    while (guess + 1) ** n <= value:
        guess += 1
    return guess


def fraction_decimal(value, digits=12):
    """Short decimal approximation of a Fraction, or None when useless."""
    try:
        number = float(value)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if number == 0 and value != 0:
        # Underflow would show a misleading "0".
        return None
    text = _format_float(number)
    if value != 0 and text in ('0', '-0'):
        # The float formatter snaps tiny values to zero; skip the hint.
        return None
    return text


def format_fraction(value, decimal_hint=False):
    """``a/b`` text for a Fraction, optionally with a decimal hint.

    ``Fraction`` already normalizes (lowest terms, positive denominator)
    and prints a whole number without ``/1``.
    """
    text = str(value)
    if not decimal_hint:
        return text
    approximation = fraction_decimal(value)
    if approximation is None or approximation == text:
        return text
    return f'{text}  ≈ {approximation}'


def format_value(value, decimal_hint=False):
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
    if isinstance(value, Fraction):
        return format_fraction(value, decimal_hint)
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
