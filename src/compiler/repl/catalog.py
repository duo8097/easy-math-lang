"""Names, aliases and help entries shared by the REPL and its shell.

The compiler registry is the source of truth for math commands. This
module only lists the extra spellings the interactive console accepts
(symbolic operations without a ``*command`` entry, short aliases) and the
short descriptions used by ``:help``.
"""

from __future__ import annotations

import difflib

#: Extra ``*name(...)`` spellings evaluated as plain function calls.
#: Registry commands (``*int``, ``*diff``, ``*lim``, ...) are not listed.
REPL_COMMAND_FUNCTIONS = {
    'solve': 'solve',
    'simplify': 'simplify',
    'expand': 'expand',
    'factor': 'factor',
    'integrate': 'integrate',
    'derivative': 'derivative',
}

#: Canonical symbolic function -> aliases accepted in plain calls.
SYMBOLIC_ALIASES = {
    'diff': ('derivative',),
    'integrate': ('integral', 'int'),
    'limit': ('lim',),
}

#: Constants the implicit-multiplication pass treats as values.
CONSTANT_NAMES = ('pi', 'e')

#: Commands that may need the symbolic backend (used to group :help).
SYMBOLIC_COMMANDS = frozenset({
    'int', 'oint', 'diff', 'pdiff', 'lim', 'sum', 'prod', 'set',
}) | frozenset(REPL_COMMAND_FUNCTIONS)

#: name -> (group, one-line description, example) for plain function calls.
FUNCTION_HELP = {
    # numeric
    'abs': ('numeric', 'absolute value', 'abs(-4)'),
    'sin': ('numeric', 'sine (radians)', 'sin(pi / 2)'),
    'cos': ('numeric', 'cosine (radians)', 'cos(0)'),
    'tan': ('numeric', 'tangent (radians)', 'tan(pi / 4)'),
    'cot': ('numeric', 'cotangent', 'cot(pi / 4)'),
    'sec': ('numeric', 'secant', 'sec(0)'),
    'csc': ('numeric', 'cosecant', 'csc(pi / 2)'),
    'arcsin': ('numeric', 'inverse sine', 'arcsin(1)'),
    'arccos': ('numeric', 'inverse cosine', 'arccos(1)'),
    'arctan': ('numeric', 'inverse tangent', 'arctan(1)'),
    'sinh': ('numeric', 'hyperbolic sine', 'sinh(0)'),
    'cosh': ('numeric', 'hyperbolic cosine', 'cosh(0)'),
    'tanh': ('numeric', 'hyperbolic tangent', 'tanh(0)'),
    'coth': ('numeric', 'hyperbolic cotangent', 'coth(1)'),
    'sqrt': ('numeric', 'square root', 'sqrt(16)'),
    'cbrt': ('numeric', 'cube root', 'cbrt(27)'),
    'log': ('numeric', 'logarithm base 10', 'log(1000)'),
    'ln': ('numeric', 'natural logarithm', 'ln(e)'),
    'exp': ('numeric', 'exponential', 'exp(1)'),
    'root': ('numeric', 'n-th root', 'root(3, 27)'),
    'binom': ('numeric', 'binomial coefficient', 'binom(5, 2)'),
    'factorial': ('numeric', 'factorial', 'factorial(5)'),
    'floor': ('numeric', 'round down', 'floor(1.7)'),
    'ceil': ('numeric', 'round up', 'ceil(1.2)'),
    'gcd': ('numeric', 'greatest common divisor', 'gcd(12, 18)'),
    'lcm': ('numeric', 'least common multiple', 'lcm(4, 6)'),
    'max': ('numeric', 'largest argument', 'max(1, 2)'),
    'min': ('numeric', 'smallest argument', 'min(1, 2)'),
    'transpose': ('numeric', 'matrix transpose', "transpose(matrix('1; 2'))"),
    'norm': ('numeric', 'vector or matrix norm', 'norm(vec(3, 4))'),
    'dot': ('numeric', 'dot product', 'dot(vec(1, 2), vec(3, 4))'),
    'vec': ('numeric', 'column vector', 'vec(1, 2, 3)'),
    'matrix': ('numeric', 'matrix from rows and cells',
               "matrix('1; 2 | 3; 4')"),
    'det': ('numeric', 'determinant', "det('1; 2 | 3; 4')"),
    # symbolic
    'diff': ('symbolic', 'differentiate an expression', 'diff(x^3, x)'),
    'integrate': ('symbolic', 'integrate an expression', 'integrate(x^2, x)'),
    'solve': ('symbolic', 'solve an equation', 'solve(x^2 = 4, x)'),
    'simplify': ('symbolic', 'simplify an expression',
                 'simplify((x^2 - 1)/(x - 1))'),
    'expand': ('symbolic', 'expand products and powers', 'expand((x + 1)^2)'),
    'factor': ('symbolic', 'factor an expression', 'factor(x^2 - 1)'),
    'limit': ('symbolic', 'limit of an expression', 'limit(sin(x)/x, x, 0)'),
    'summation': ('symbolic', 'sum a body over a range',
                  "summation('k=1', 5, 'k^2')"),
    'product': ('symbolic', 'multiply a body over a range',
                "product('k=1', 5, 'k')"),
    'set_literal': ('symbolic', 'finite set or set builder',
                    "set_literal('1; 2; 3')"),
}

#: Constant name -> (description, example).
CONSTANT_HELP = {
    'pi': ('circle constant', 'pi ≈ 3.14159265359'),
    'e': ("Euler's number", 'e ≈ 2.71828182846'),
}

#: Meta command -> (aliases, usage, description, example).
META_HELP = {
    'help': ((':h', ':?'), ':help [name]',
             'show the command list or details for one name', ':help diff'),
    'vars': ((), ':vars', 'list variables and functions', ':vars'),
    'clear': ((), ':clear', 'clear the screen', ':clear'),
    'reset': ((), ':reset', 'forget variables, functions and ans', ':reset'),
    'tex': ((), ':tex <expr>', 'show the generated Typst', ':tex 1/2'),
    'load': ((), ':load <file>',
             'run a .ezmath file or load a .toml mod', ':load notes.ezmath'),
    'mode': ((), ':mode [exact|float|numeric|symbolic|auto]',
             'show or change the evaluation mode', ':mode exact'),
    'frac': ((), ':frac',
             'toggle decimal hints after fraction results', ':frac'),
    'install-symbolic': ((), ':install-symbolic',
                         'ask again to install the symbolic engine',
                         ':install-symbolic'),
    'quit': ((':q', ':exit'), ':quit',
             'leave the console (Ctrl-D also works)', ':quit'),
}

#: A concrete invocation for each evaluable registry command.
COMMAND_EXAMPLES = {
    'frac': '*frac(1; 2)',
    'abs': '*abs(-4)',
    'sin': '*sin(pi / 2)',
    'cos': '*cos(0)',
    'tan': '*tan(pi / 4)',
    'sqrt': '*sqrt(81)',
    'cbrt': '*cbrt(27)',
    'log': '*log(1000)',
    'ln': '*ln(e)',
    'pow': '*pow(2; 8)',
    'root': '*root(3; 27)',
    'sum': '*sum(k=1; 5; k^2)',
    'prod': '*prod(k=1; 5; k)',
    'lim': '*lim(x -> 0; sin(x)/x)',
    'binom': '*binom(5; 2)',
    'cot': '*cot(pi / 4)',
    'sec': '*sec(0)',
    'csc': '*csc(pi / 2)',
    'arcsin': '*arcsin(1)',
    'arccos': '*arccos(1)',
    'arctan': '*arctan(1)',
    'sinh': '*sinh(0)',
    'cosh': '*cosh(0)',
    'tanh': '*tanh(0)',
    'coth': '*coth(1)',
    'int': '*int(x^2; x)',
    'oint': '*oint(x^2; x)',
    'diff': '*diff(x^3; x)',
    'pdiff': '*pdiff(x*y; x)',
    'det': '*det(1; 2 | 3; 4)',
    'set': '*set(1; 2; 3)',
    'vec': '*vec(1; 2; 3)',
    'matrix': '*matrix(1; 2 | 3; 4)',
    'mat': '*mat(1; 2 | 3; 4)',
    # REPL-only command spellings (no registry entry).
    'solve': '*solve(x^2 = 4; x)',
    'simplify': '*simplify((x^2 - 1)/(x - 1))',
    'expand': '*expand((x + 1)^2)',
    'factor': '*factor(x^2 - 1)',
    'integrate': '*integrate(x^2; x)',
    'derivative': '*derivative(x^3; x)',
}


def symbolic_function_names():
    """Every plain-call name of a symbolic operation (canonical + alias)."""
    names = set(SYMBOLIC_ALIASES)
    for aliases in SYMBOLIC_ALIASES.values():
        names.update(aliases)
    return names


def canonical_function(name):
    """The canonical function for *name* (an alias maps to its target)."""
    for canonical, aliases in SYMBOLIC_ALIASES.items():
        if name == canonical or name in aliases:
            return canonical
    return name if name in FUNCTION_HELP else ''


def function_aliases(name):
    """Aliases of the canonical function *name*."""
    return SYMBOLIC_ALIASES.get(name, ())


def function_names():
    """Every plain-call function name, aliases included."""
    names = set(FUNCTION_HELP)
    names |= symbolic_function_names()
    return names


def meta_names():
    """Every meta command name and alias, without the leading colon."""
    names = set(META_HELP)
    for aliases, _usage, _description, _example in META_HELP.values():
        names |= {alias.lstrip(':') for alias in aliases}
    return names


def suggest(name, candidates, cutoff=0.6):
    """The closest candidate to *name*, or '' when nothing is close."""
    options = sorted({str(item) for item in candidates if item})
    matches = difflib.get_close_matches(
        str(name), options, n=1, cutoff=cutoff)
    return matches[0] if matches else ''
