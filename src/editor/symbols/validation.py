"""Field validation and the one-time catalog cross-check."""

from __future__ import annotations

import logging
import re

try:  # Reuse compiler tables; fall back to empty on odd sys.path setups.
    from compiler.diagnostics import KNOWN_COMMANDS
    from compiler.symbols import SYMBOL_REPLACEMENTS, WORD_REPLACEMENTS
    from geometry.commands import KNOWN_GEOMETRY_COMMANDS as _GEO_KNOWN
except Exception:  # pragma: no cover - defensive, editor still loads
    KNOWN_COMMANDS = set()
    SYMBOL_REPLACEMENTS = []
    WORD_REPLACEMENTS = []
    _GEO_KNOWN = set()

try:
    from lsp.builtins import GEOMETRY_DOCS, KEYWORD_DOCS, MATH_DOCS
except Exception:  # pragma: no cover - defensive
    MATH_DOCS = {}
    KEYWORD_DOCS = {}
    GEOMETRY_DOCS = {}

from .model import Symbol, _CUSTOM_SYMBOLS
from .query import SYMBOLS

logger = logging.getLogger('easy-math-editor.symbols')


def validate_fields(symbol: Symbol, values: dict) -> list[str]:
    """Validate *values* for *symbol*; return a list of error messages."""
    errors: list[str] = []
    for f in symbol.fields:
        err = f.validate((values or {}).get(f.key, ''))
        if err:
            errors.append(err)
    # Cross-field rule: point coordinates come as a pair.
    if symbol.name == 'geo-point':
        x = (values or {}).get('x', '').strip()
        y = (values or {}).get('y', '').strip()
        if bool(x) != bool(y):
            from .. import i18n as _i18n
            errors.append(_i18n.tr('validate.xy_pair'))
    return errors


def _math_min_args() -> dict[str, int]:
    """Minimum arities from the compiler's own ``math_call_specs``.

    Reuses the compiler table (needs no context: only the name/count
    pair is read, formatters are never invoked). Empty on fallback
    setups so the editor still loads.
    """
    try:
        from compiler.math_commands import math_call_specs
        return {name: int(min_args) for name, min_args, _fmt in math_call_specs(None)}
    except Exception:
        return {}


def _cross_check() -> None:
    """Warn once when the palette drifts from compiler/LSP tables."""
    try:
        words = {w for w, _g in WORD_REPLACEMENTS}
        ascii_src = {old for old, _new in SYMBOL_REPLACEMENTS}
        for s in SYMBOLS:
            if s.requires_dialog:
                continue
            ins = s.insert_text or ''
            if ins.startswith('*'):
                word = ins[1:]
                if words and word not in words:
                    # Not every direct insert is a *word (e.g. multiline
                    # draw skeleton); only warn for single-token Inserts.
                    if re.fullmatch(r'\*[A-Za-z]+', ins):
                        logger.warning('symbol %r inserts %r not in WORD_REPLACEMENTS',
                                       s.name, ins)
            else:
                if ascii_src and ins not in ascii_src and '\n' not in ins:
                    logger.warning('symbol %r inserts %r not in SYMBOL_REPLACEMENTS',
                                   s.name, ins)
        # Curated commands must exist in the compiler tables; generic
        # math entries additionally match the compiler's min-arity so a
        # signature change (e.g. a new required arg) is noticed here
        # instead of silently generating invalid source.
        min_args = _math_min_args()
        for s in SYMBOLS:
            if not s.requires_dialog or not s.command:
                continue
            cmd = s.command
            if s.wrap_draw:
                if _GEO_KNOWN and cmd not in _GEO_KNOWN:
                    logger.warning('symbol %r command %r not in KNOWN_GEOMETRY_COMMANDS',
                                   s.name, cmd)
                if cmd in GEOMETRY_DOCS and GEOMETRY_DOCS[cmd][0] != s.syntax:
                    logger.warning('symbol %r syntax drifted from GEOMETRY_DOCS[%r]',
                                   s.name, cmd)
            else:
                if KNOWN_COMMANDS and cmd not in KNOWN_COMMANDS:
                    logger.warning('symbol %r command %r not in KNOWN_COMMANDS',
                                   s.name, cmd)
                if cmd in MATH_DOCS and MATH_DOCS[cmd][0] != s.syntax:
                    logger.warning('symbol %r syntax drifted from MATH_DOCS[%r]',
                                   s.name, cmd)
                if cmd in min_args and s.name not in _CUSTOM_SYMBOLS:
                    required = sum(1 for f in s.fields if f.required)
                    if required < min_args[cmd]:
                        logger.warning(
                            'symbol %r has %d required field(s) but compiler needs %d for *%s',
                            s.name, required, min_args[cmd], cmd)
        # Non-command dialogs (calc/define/blocks) keep working even if
        # the command tables change; only the define/raw-p keywords can
        # drift, so check those two explicitly.
        for s in SYMBOLS:
            if not s.requires_dialog or s.command:
                continue
            if s.name == 'define' and KNOWN_COMMANDS and 'define' not in KNOWN_COMMANDS:
                logger.warning('symbol %r keyword missing from KNOWN_COMMANDS', s.name)
            if s.name == 'raw-p' and KNOWN_COMMANDS and 'p' not in KNOWN_COMMANDS:
                logger.warning('symbol %r keyword missing from KNOWN_COMMANDS', s.name)
    except Exception:  # never break the editor on a metadata check
        pass


_cross_check()
