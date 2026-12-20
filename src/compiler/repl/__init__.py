"""Interactive calculator console for easy-math-lang.

``ezmath repl`` starts the console; :func:`compiler.repl.shell.main` is the
CLI entry point. The evaluator reuses the compiler's syntax front end and
adds NumPy (numeric) and optional SymPy (symbolic) backends.
"""

from .evaluator import EvalResult, ReplError, evaluate_text
from .shell import ReplShell, main, render_typst
from .state import ALL_MODES, MODES, NUMBER_MODES, ReplSession, UserFunction

__all__ = [
    'ALL_MODES',
    'MODES',
    'NUMBER_MODES',
    'EvalResult',
    'ReplError',
    'ReplSession',
    'ReplShell',
    'UserFunction',
    'evaluate_text',
    'main',
    'render_typst',
]
