"""Symbol data classes and shared constants."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


POINT_NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]*$')
IDENT_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')

CATEGORIES = ('Basic', 'Math', 'Variables', 'Geometry', 'Text')


@dataclass
class SymbolField:
    """One dialog input."""

    key: str
    label: str
    placeholder: str = ''
    default: str = ''
    required: bool = True
    pattern: str | None = None
    help: str = ''

    def validate(self, value: str) -> str | None:
        """Return an error message, or None when *value* is acceptable."""
        from .. import i18n

        text = (value or '').strip()
        if not text:
            if self.required:
                label = i18n.current_translator().label(self.label)
                return i18n.tr('validate.required', label=label)
            return None
        if self.pattern:
            if not re.match(self.pattern, text):
                label = i18n.current_translator().label(self.label)
                return i18n.tr('validate.invalid', label=label, value=value)
        return None


@dataclass
class Symbol:
    """One toolbar action.

    ``command`` is the compiler command name (``frac``, ``line``, ...)
    or None for non-command constructs (variables, headings, skeleton).
    ``wrap_draw`` wraps the generated ``*cmd(...)`` in ``*draw(...)``.
    ``cursor_offset`` is the caret offset inside the inserted text
    (None means "at the end").
    """

    name: str
    display: str
    syntax: str
    category: str
    description: str
    requires_dialog: bool
    insert_text: str | None = None
    fields: list[SymbolField] = field(default_factory=list)
    command: str | None = None
    wrap_draw: bool = False
    cursor_offset: int | None = None

    @property
    def tooltip(self) -> str:
        """Plain-text tooltip: syntax + description, plus a hint line."""
        base = self.syntax if not self.description else f'{self.syntax} — {self.description}'
        hint = 'Opens dialog' if self.requires_dialog else 'Inserts directly'
        return f'{base}\n{self.category} • {hint}'

    @property
    def example(self) -> str:
        """One-line usage example for the symbol bar tooltip.

        Direct symbols: the text they insert. Dialog symbols: the
        source generated from each field's placeholder value.
        Falls back to the syntax, then to an empty string.
        """
        if not self.requires_dialog:
            text = (self.insert_text or '').strip().replace('\n', ' ')
            return text or self.syntax
        values = {}
        for f in self.fields:
            values[f.key] = f.placeholder or f.default or 'x'
        try:
            from .source import build_source
            text = build_source(self, values).strip().replace('\n', ' ')
        except Exception:
            return self.syntax
        return text or self.syntax


def _req(key, label, placeholder='', pattern=None, help=''):
    return SymbolField(key=key, label=label, placeholder=placeholder,
                       required=True, pattern=pattern, help=help)


def _opt(key, label, placeholder='', pattern=None, help=''):
    return SymbolField(key=key, label=label, placeholder=placeholder,
                       required=False, pattern=pattern, help=help)


_CUSTOM_SYMBOLS = frozenset({
    'calc', 'var-def', 'define', 'inline-math', 'heading', 'doc-title',
    'doc-font', 'list-item',
    'raw-p', 'geo-point', 'geo-length', 'geo-angle-value',
    'table', 'matrix', 'det', 'cases', 'align',
})
