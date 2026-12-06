"""LSP request handlers: completion, hover and document symbols."""

import re

from lsp import builtins

from .constants import WORD_AT
from .line_loop import analyze_text
from .masking import _balanced_range


def _in_p_span(line_text, character):
    """True when the cursor offset lies inside a balanced *p(...) span."""
    pat = re.compile(r'\*p\(')
    pos = 0
    while True:
        m = pat.search(line_text, pos)
        if not m:
            return False
        close = _balanced_range(line_text, m.end() - 1)
        if close is None:
            return False
        if m.start() <= character < close:
            return True
        pos = close


# --- LSP request handlers: complete / hover / document symbols ---
def complete(text, line, character, base_dir=None, uri=None):
    """Completion candidates at a cursor position (client filters by prefix)."""
    analysis = analyze_text(text, base_dir=base_dir, uri=uri)
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    cur = lines[line] if 0 <= line < len(lines) else ''
    # Inside *p(...) raw spans the compiler ignores variables; suppress
    # variable/define items there (keep symbol/function help).
    in_p = _in_p_span(cur, max(0, character))
    head = cur[:max(0, character)]
    star = bool(re.search(r'\*(?=[A-Za-z_][A-Za-z0-9_]*$)', head))

    items = []
    if not in_p:
        for name, (kind, value, _def_line) in sorted(analysis.values.items()):
            if kind == 'draw':
                # The *draw block's own symbol: KEYWORD_DOCS already
                # suggests 'draw' with its signature below — listing the
                # block twice (once as a bare "draw" constant) is noise.
                continue
            items.append({
                'label': name,
                'kind': 'variable' if kind == 'variable' else 'constant',
                'detail': f'= {value}' if value else kind,
            })
    math_docs = dict(builtins.MATH_DOCS)
    reg = getattr(analysis, 'registry', None)
    if reg is not None:
        for spec in reg.commands.values():
            if spec.name not in math_docs:
                math_docs[spec.name] = (spec.usage, spec.doc)
            for alias in spec.aliases:
                if alias not in math_docs:
                    alias_usage = spec.usage.replace(
                        '*' + spec.name, '*' + alias, 1)
                    math_docs[alias] = (
                        alias_usage, f'{spec.doc} (alias of *{spec.name})')
    for name in sorted(math_docs):
        sig, _desc = math_docs[name]
        items.append({'label': name, 'kind': 'function', 'detail': sig})
    for name in sorted(builtins.KEYWORD_DOCS):
        sig, _desc = builtins.KEYWORD_DOCS[name]
        items.append({'label': name, 'kind': 'keyword', 'detail': sig})
    for name in sorted(builtins.GEOMETRY_DOCS):
        sig, _desc = builtins.GEOMETRY_DOCS[name]
        items.append({'label': name, 'kind': 'function', 'detail': f'geometry: {sig}'})
    for name in sorted(builtins.GEOMETRY_CONSTRUCTION_DOCS):
        sig, _desc = builtins.GEOMETRY_CONSTRUCTION_DOCS[name]
        items.append({'label': name, 'kind': 'function',
                      'detail': f'geometry construction (in *point): {sig}'})
    if star:
        for word, glyph in builtins.symbol_entries():
            items.append({
                'label': f'*{word}', 'kind': 'keyword',
                'detail': f'symbol {glyph}',
            })
    return items


def hover(text, line, character, base_dir=None, uri=None):
    """Hover info for the identifier under the cursor, or None."""
    analysis = analyze_text(text, base_dir=base_dir, uri=uri)
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    if not (0 <= line < len(lines)):
        return None
    cur = lines[line]
    if _in_p_span(cur, character):
        # Raw passthrough: the compiler treats contents literally.
        return None
    token = None
    for m in WORD_AT.finditer(cur):
        if m.start() <= character <= m.end():
            token = m
            break
    if token is None:
        return None
    name = token.group(0)
    if name in analysis.values:
        kind, value, def_line = analysis.values[name]
        if kind != 'draw':
            shown_kind = 'Define' if kind == 'define' else 'Variable'
            body = f'**{name}**\n\n{shown_kind}'
            if value:
                body += f'\n\nValue: {value}'
            body += f'\n\nDefined at line {def_line + 1}'
            return {'value': body, 'start': token.start(), 'end': token.end()}
        # The *draw block's own symbol: fall through to KEYWORD_DOCS so
        # hovering *draw( shows the command's signature + description
        # (more useful than "Variable, defined at line N").
    reg = getattr(analysis, 'registry', None)
    spec = None
    if reg is not None:
        if name in reg.commands:
            spec = reg.commands[name]
        elif name in reg.aliases:
            spec = reg.commands.get(reg.aliases[name])
    if spec is not None:
        if name == spec.name:
            sig = spec.usage
        else:
            sig = spec.usage.replace('*' + spec.name, '*' + name, 1)
        desc = spec.doc
        try:
            from compiler.command_registry import is_user_mod_spec as _is_user
            user = _is_user(spec)
        except Exception:
            user = False
        extra = ''
        if user:
            if name in builtins.MATH_DOCS:
                extra = '\n\nOverrides the built-in definition.'
            else:
                extra = f'\n\nDefined in {spec.source}.'
        return {'value': f'**{name}**\n\nFunction\n\n{sig}\n\n{desc}{extra}',
                'start': token.start(), 'end': token.end()}
    if name in builtins.MATH_DOCS:
        sig, desc = builtins.MATH_DOCS[name]
        return {'value': f'**{name}**\n\nFunction\n\n{sig}\n\n{desc}',
                'start': token.start(), 'end': token.end()}
    if name in builtins.KEYWORD_DOCS:
        sig, desc = builtins.KEYWORD_DOCS[name]
        return {'value': f'**{name}**\n\nKeyword\n\n{sig}\n\n{desc}',
                'start': token.start(), 'end': token.end()}
    if name in builtins.GEOMETRY_DOCS:
        sig, desc = builtins.GEOMETRY_DOCS[name]
        return {'value': f'**{name}**\n\nGeometry command\n\n{sig}\n\n{desc}',
                'start': token.start(), 'end': token.end()}
    if name in builtins.GEOMETRY_CONSTRUCTION_DOCS:
        sig, desc = builtins.GEOMETRY_CONSTRUCTION_DOCS[name]
        return {'value': f'**{name}**\n\nGeometry construction '
                         f'(used inside *point)\n\n{sig}\n\n{desc}',
                'start': token.start(), 'end': token.end()}
    for word, glyph in builtins.symbol_entries():
        if name == word:
            return {'value': f'**{name}**\n\nSymbol\n\n`*{word}` → {glyph}',
                    'start': token.start(), 'end': token.end()}
    return None


def document_symbols(text):
    """Flat (name, kind, line, start, end) symbols for the document."""
    return [
        (d.name, d.kind, d.line, d.start, d.end)
        for d in analyze_text(text).definitions
    ]
