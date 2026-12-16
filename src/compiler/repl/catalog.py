"""Names and aliases shared by the REPL evaluator and shell.

The compiler registry is the source of truth for math commands. This
module only lists the extra spellings the interactive console accepts:
symbolic operations that have no ``*command`` entry in the registry, and
short aliases for their plain function form.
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


def symbolic_function_names():
    """Every plain-call name of a symbolic operation (canonical + alias)."""
    names = set(SYMBOLIC_ALIASES)
    for aliases in SYMBOLIC_ALIASES.values():
        names.update(aliases)
    return names


def suggest(name, candidates, cutoff=0.6):
    """The closest candidate to *name*, or '' when nothing is close."""
    options = sorted({str(item) for item in candidates if item})
    matches = difflib.get_close_matches(
        str(name), options, n=1, cutoff=cutoff)
    return matches[0] if matches else ''
