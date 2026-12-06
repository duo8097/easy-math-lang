"""Regexes and word sets shared by the analysis parts."""

import re

from compiler.diagnostics import KNOWN_COMMANDS, KNOWN_GEOMETRY_COMMANDS
from compiler.symbols import WORD_REPLACEMENTS

IDENT = r'[A-Za-z_][A-Za-z0-9_]*'
VAR_TOKEN = re.compile(r'<([^<>]+)>')
CALC_OPEN = re.compile(r'(?<![A-Za-z0-9_])\*?calc\(')
CMD_CALL = re.compile(r'\*([^\W\d_][\w\-]*)\s*\(')
P_LINE = re.compile(r'^\*p\((.*)\)$')
WORD_AT = re.compile(IDENT)

# Bare *word keywords that render as glyphs (mirror compiler/diagnostics.py).
_SYMBOL_WORDS = frozenset(old for old, _new in WORD_REPLACEMENTS)
