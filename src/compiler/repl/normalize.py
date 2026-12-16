"""Token-based input conveniences for the REPL.

The REPL keeps the compiler's single syntax implementation, but a person
typing at a prompt expects a couple of things a document parser does not
accept on its own:

- implicit multiplication: ``2x``, ``3(x + 1)``, ``(a + b)(c + d)``;
- ``;`` between plain function arguments: ``solve(eq; x)``,
  ``limit(sin(x)/x; x; 0)``.

Both passes work on tokens, never on raw text with regular expressions, so
quoted text - including command arguments that eval templates pass as
strings, such as ``matrix('1; 2 | 3; 4')`` - is never rewritten.
"""

from __future__ import annotations

import re

_NUMBER_RE = re.compile(
    r'(?:\d[\d_]*(?:\.[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d[\d_]*)?')
_NAME_RE = re.compile(r'[A-Za-z_]\w*')


class Token:
    """One lexical unit: a name, number, string or single operator char."""

    __slots__ = ('kind', 'text', 'start', 'end')

    def __init__(self, kind, text, start, end):
        self.kind = kind
        self.text = text
        self.start = start
        self.end = end

    def __repr__(self):  # pragma: no cover - debugging aid
        return f'Token({self.kind!r}, {self.text!r})'


def tokenize(text):
    """Split *text* into tokens, dropping whitespace but keeping positions."""
    tokens = []
    index = 0
    while index < len(text):
        char = text[index]
        if char.isspace():
            index += 1
            continue
        if char in '"\'':
            end = _string_end(text, index)
            tokens.append(Token('string', text[index:end], index, end))
            index = end
            continue
        match = _NUMBER_RE.match(text, index)
        if match:
            tokens.append(Token('number', match.group(0), index, match.end()))
            index = match.end()
            continue
        match = _NAME_RE.match(text, index)
        if match:
            tokens.append(Token('name', match.group(0), index, match.end()))
            index = match.end()
            continue
        tokens.append(Token('op', char, index, index + 1))
        index += 1
    return tokens


def _string_end(text, start):
    """Index just past the string literal that opens at *start*."""
    quote = text[start]
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == '\\':
            index += 2
            continue
        if char == quote:
            return index + 1
        index += 1
    return len(text)


# ----------------------------------------------------------------------
# Implicit multiplication
# ----------------------------------------------------------------------


def insert_implicit_multiplication(text, is_variable, is_function):
    """Insert ``*`` between adjacent factors (``2x`` -> ``2*x``).

    The exact rules:

    - a number before a name or ``(`` multiplies: ``2x``, ``2pi``,
      ``2sin(x)``, ``3(x + 1)``;
    - ``)`` before a name, a number or ``(`` multiplies:
      ``(a + b)(c + d)``, ``(x + 1)2``, ``(x + 1)sin(x)``;
    - a name before ``(`` is a call when ``is_function(name)`` is true
      (known functions, commands and user functions), multiplication
      when ``is_variable(name)`` is true, and otherwise stays a call so
      an unknown ``foo(3)`` still raises ``NameError``.

    Two numbers or two names side by side (``2 3``, ``x y``) are not
    joined. Multi-letter names are single tokens and are never split
    (``xy`` stays ``xy``, ``sinx`` is not ``sin*x``).
    """
    tokens = tokenize(text)
    if not tokens:
        return text
    pieces = []
    position = 0
    previous = None
    for token in tokens:
        if previous is not None and _needs_operator(
                previous, token, is_variable, is_function):
            pieces.append(text[position:token.start])
            pieces.append('*')
            position = token.start
        previous = token
    pieces.append(text[position:])
    return ''.join(pieces)


def _needs_operator(previous, token, is_variable, is_function):
    """True when an implicit ``*`` belongs between these two tokens."""
    if previous.kind == 'number':
        if token.kind == 'name':
            return True
        return token.kind == 'op' and token.text == '('
    if previous.kind == 'op' and previous.text == ')':
        if token.kind in ('name', 'number'):
            return True
        return token.kind == 'op' and token.text == '('
    if previous.kind == 'name' and token.kind == 'op' and token.text == '(':
        if is_function(previous.text):
            return False
        return is_variable(previous.text)
    return False


# ----------------------------------------------------------------------
# Separators in plain calls
# ----------------------------------------------------------------------


def normalize_separators(text):
    """Turn ``;`` into ``,`` inside plain call parentheses.

    Runs after command expansion. Arguments that a command's eval rule asks
    for as raw text are already quoted string literals at this point (for
    example ``mat('1; 2 | 3; 4')``), so their ``;`` keeps its meaning and is
    never rewritten. Strings are single tokens, so the pass skips them.
    """
    pieces = []
    position = 0
    depth = 0
    for token in tokenize(text):
        if token.kind != 'op':
            continue
        if token.text == '(':
            depth += 1
        elif token.text == ')' and depth > 0:
            depth -= 1
        elif token.text == ';' and depth > 0:
            pieces.append(text[position:token.start])
            pieces.append(',')
            position = token.end
    pieces.append(text[position:])
    return ''.join(pieces)
