"""The curated symbol catalog and its small constructors."""

from __future__ import annotations

try:
    from compiler.symbols import SYMBOL_REPLACEMENTS, WORD_REPLACEMENTS
    from lsp.builtins import GEOMETRY_DOCS, KEYWORD_DOCS, MATH_DOCS
except Exception:  # pragma: no cover - defensive, editor still loads
    SYMBOL_REPLACEMENTS = []
    WORD_REPLACEMENTS = []
    GEOMETRY_DOCS = {}
    KEYWORD_DOCS = {}
    MATH_DOCS = {}

from .grid import make_grid_fields
from .model import (
    CATEGORIES,
    IDENT_RE,
    POINT_NAME_RE,
    Symbol,
    _opt,
    _req,
)


# Lookup tables derived once from the compiler (single source of truth
# for glyphs; the curated lists below only choose *which* entries the
# palette exposes, never the glyph itself).
_WORD_GLYPH: dict[str, str] = dict(WORD_REPLACEMENTS)
_ASCII_GLYPH: dict[str, str] = dict(SYMBOL_REPLACEMENTS)


def _math_sig_desc(cmd: str) -> tuple[str, str]:
    sig, desc = MATH_DOCS.get(cmd, (f'*{cmd}(...)', ''))
    return sig, desc


def _geo_sig_desc(cmd: str) -> tuple[str, str]:
    sig, desc = GEOMETRY_DOCS.get(cmd, (f'*{cmd}(...)', ''))
    return sig, desc


# ----------------------------------------------------------------------
# Symbol table
# ----------------------------------------------------------------------

def _direct(name, display, insert, category, syntax, description,
            cursor_offset=None):
    return Symbol(name=name, display=display, syntax=syntax,
                  category=category, description=description,
                  requires_dialog=False, insert_text=insert, fields=[],
                  command=None, wrap_draw=False,
                  cursor_offset=cursor_offset)


def _dialog(name, display, syntax, category, description, fields,
            command=None, wrap_draw=False):
    return Symbol(name=name, display=display, syntax=syntax,
                  category=category, description=description,
                  requires_dialog=True, insert_text=None,
                  fields=list(fields), command=command,
                  wrap_draw=wrap_draw, cursor_offset=None)


def _direct_ascii(name, ascii_src, category, label):
    """Curated ASCII shortcut; glyph/display derived from the compiler."""
    glyph = _ASCII_GLYPH.get(ascii_src, ascii_src)
    return _direct(name, glyph, ascii_src, category, ascii_src,
                   f'{label} ({ascii_src} → {glyph})')


def _direct_word(name, word, category, label):
    """Curated *word shortcut; glyph/display derived from the compiler."""
    glyph = _WORD_GLYPH.get(word, word)
    insert = f'*{word}'
    return _direct(name, glyph, insert, category, insert,
                   f'{label} ({insert} → {glyph})')


def _math_dialog(name, display, cmd, fields):
    """Curated math command; syntax/docs derived from MATH_DOCS."""
    sig, desc = _math_sig_desc(cmd)
    return _dialog(name, display, sig, 'Math', desc or sig, fields,
                   command=cmd, wrap_draw=False)


def _geo_dialog(name, display, cmd, fields):
    """Curated geometry command; syntax/docs derived from GEOMETRY_DOCS."""
    sig, desc = _geo_sig_desc(cmd)
    return _dialog(name, display, sig, 'Geometry', desc or sig, fields,
                   command=cmd, wrap_draw=True)


def _build_symbols() -> list[Symbol]:
    symbols: list[Symbol] = [
        # -- Basic: curated ASCII + *word shortcuts; glyphs derived above --
        _direct_ascii('le', '<=', 'Basic', 'Less-or-equal'),
        _direct_ascii('ge', '>=', 'Basic', 'Greater-or-equal'),
        _direct_ascii('ne', '!=', 'Basic', 'Not equal'),
        _direct_ascii('approx', '~=', 'Basic', 'Approximately equal'),
        _direct_ascii('arrow-r', '->', 'Basic', 'Right arrow'),
        _direct_ascii('arrow-R', '=>', 'Basic', 'Implies'),
        _direct_ascii('arrow-lr', '<->', 'Basic', 'Left-right arrow'),
        _direct_ascii('pm', '+-', 'Basic', 'Plus-minus'),
        _direct_ascii('ellipsis', '...', 'Basic', 'Ellipsis'),
        _direct_word('times', 'times', 'Basic', 'Multiplication sign'),
        _direct_word('div', 'div', 'Basic', 'Division sign'),
        _direct_word('cdot', 'cdot', 'Basic', 'Centered dot'),
        _direct_word('pi-sym', 'pi', 'Basic', 'Pi'),
        _direct_word('infinity-sym', 'infinity', 'Basic', 'Infinity'),
        _direct_word('deg', 'deg', 'Basic', 'Degree'),
        _direct_word('alpha', 'alpha', 'Basic', 'Greek alpha'),
        _direct_word('beta', 'beta', 'Basic', 'Greek beta'),
        _direct_word('gamma', 'gamma', 'Basic', 'Greek gamma'),
        _direct_word('theta', 'theta', 'Basic', 'Greek theta'),
        _direct_word('lambda', 'lambda', 'Basic', 'Greek lambda'),
        _direct_word('omega', 'omega', 'Basic', 'Greek omega'),
        _direct_word('forall', 'forall', 'Basic', 'For all'),
        _direct_word('exists', 'exists', 'Basic', 'There exists'),
        _direct_word('isin', 'isin', 'Basic', 'Element of'),
        _direct_word('cup', 'cup', 'Basic', 'Union'),
        _direct_word('cap', 'cap', 'Basic', 'Intersection'),
        _direct_word('emptyset', 'emptyset', 'Basic', 'Empty set'),
        _direct_word('reals', 'RR', 'Basic', 'Reals'),
        _direct_word('naturals', 'NN', 'Basic', 'Naturals'),
        _direct_word('integers', 'ZZ', 'Basic', 'Integers'),
        _direct_word('rationals', 'QQ', 'Basic', 'Rationals'),
        _direct_word('complex-nums', 'CC', 'Basic', 'Complex numbers'),
        _direct_word('partial', 'partial', 'Basic', 'Partial'),
        _direct_word('quad-sym', 'quad', 'Basic', 'Quad space (1em, text and math)'),
        _direct_word('qquad-sym', 'qquad', 'Basic', 'Double quad space'),
        _direct_word('thin-sym', 'thin', 'Basic', 'Thin space'),
        _direct_word('med-sym', 'med', 'Basic', 'Medium space'),

        # -- Math / calculation (dialogs; syntax/docs derived from MATH_DOCS) --
        _dialog('calc', 'calc()', 'calc(expression)', 'Math',
                KEYWORD_DOCS.get('calc', ('', 'Evaluate a math expression.'))[1],
                [_req('expression', 'Expression', '2 + 3 * 4')]),
        _math_dialog('frac', 'a/b', 'frac',
                [_req('numerator', 'Numerator', '2'),
                 _req('denominator', 'Denominator', '3')]),
        _math_dialog('sqrt', '√', 'sqrt',
                [_req('expression', 'Expression', '16')]),
        _math_dialog('pow', 'xⁿ', 'pow',
                [_req('base', 'Base', 'x'),
                 _req('exponent', 'Exponent', '2')]),
        _math_dialog('root', 'ⁿ√', 'root',
                [_req('index', 'Index', '3'),
                 _req('radicand', 'Radicand', '27')]),
        _math_dialog('sum', '∑', 'sum',
                [_req('lower', 'Lower', 'i = 1'),
                 _req('upper', 'Upper', 'n'),
                 _req('expression', 'Expression', 'i')]),
        _math_dialog('prod', '∏', 'prod',
                [_req('lower', 'Lower', 'i = 1'),
                 _req('upper', 'Upper', 'n'),
                 _req('expression', 'Expression', 'i')]),
        _math_dialog('lim', 'lim', 'lim',
                [_req('condition', 'Condition', 'x -> 0'),
                 _req('expression', 'Expression', 'sin(x) / x')]),
        _math_dialog('sin', 'sin', 'sin',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('cos', 'cos', 'cos',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('tan', 'tan', 'tan',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('cot', 'cot', 'cot',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('sec', 'sec', 'sec',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('csc', 'csc', 'csc',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('arcsin', 'arcsin', 'arcsin',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('arccos', 'arccos', 'arccos',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('arctan', 'arctan', 'arctan',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('sinh', 'sinh', 'sinh',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('cosh', 'cosh', 'cosh',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('tanh', 'tanh', 'tanh',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('coth', 'coth', 'coth',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('int', '∫', 'int',
                [_opt('lower', 'Lower (optional, definite only)', '0'),
                 _opt('upper', 'Upper (optional, definite only)', '1'),
                 _req('expression', 'Expression', 'x^2'),
                 _opt('variable', 'Differential variable (optional)', 'x',
                      help='e.g. x in "dif x". Leave empty for no dif.')]),
        _math_dialog('oint', '∮', 'oint',
                [_opt('lower', 'Lower (optional)', 'C'),
                 _opt('upper', 'Upper (optional)', ''),
                 _req('expression', 'Expression', 'F'),
                 _opt('variable', 'Differential variable (optional)', 'l')]),
        _math_dialog('vec', '(⋮)', 'vec',
                [_req('x1', 'Component 1', '3'),
                 _req('x2', 'Component 2', '4')]),
        _math_dialog('binom', 'binom', 'binom',
                [_req('n', 'Upper (n)', 'n'),
                 _req('k', 'Lower (k)', 'k')]),
        _math_dialog('log', 'log', 'log',
                [_req('expression', 'Expression', '10')]),
        _math_dialog('ln', 'ln', 'ln',
                [_req('expression', 'Expression', '2.718')]),
        _math_dialog('abs', '|x|', 'abs',
                [_req('expression', 'Expression', 'x - 5')]),
        _math_dialog('cbrt', '∛', 'cbrt',
                [_req('expression', 'Expression', '27')]),
        _math_dialog('hat', 'hat', 'hat',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('bar', 'bar', 'bar',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('overline', 'overline', 'overline',
                [_req('expression', 'Expression', 'AB')]),
        _math_dialog('tilde', 'tilde', 'tilde',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('dot', 'dot', 'dot',
                [_req('expression', 'Expression', 'x')]),
        _math_dialog('diff', 'd/dx', 'diff',
                [_req('function', 'Function', 'x^2'),
                 _req('variable', 'Variable', 'x'),
                 _opt('order', 'Order (optional)', '2',
                      help='Leave empty for the first derivative.')]),
        _math_dialog('pdiff', '∂/∂x', 'pdiff',
                [_req('function', 'Function', 'x^2'),
                 _req('variable', 'Variable', 'x'),
                 _opt('order', 'Order (optional)', '2',
                      help='Leave empty for the first derivative.')]),
        _math_dialog('det', 'det', 'det',
                make_grid_fields('det', 2, 2)),
        _dialog('set', '{…}', _math_sig_desc('set')[0], 'Math',
                _math_sig_desc('set')[1] or '*set(x ; x > 0)',
                [_req('element', 'Element', 'x'),
                 _req('condition', 'Condition', 'x > 0')],
                command='set'),
        _math_dialog('plot', 'Plot', 'plot',
                [_req('expression', 'Expression', 'x^2',
                      help='Function of x (calc-style: x^2, sin(x)).'),
                 _req('xmin', 'X min', '-5',
                      help='Left bound (number or calc expression).'),
                 _req('xmax', 'X max', '5',
                      help='Right bound (must be greater than X min).')]),
        _math_dialog('table', 'Table', 'table',
                make_grid_fields('table', 2, 2)),
        _math_dialog('matrix', 'Matrix', 'matrix',
                make_grid_fields('matrix', 2, 2)),
        _dialog('cases', '{…', _math_sig_desc('cases')[0], 'Math',
                _math_sig_desc('cases')[1] or '*cases(row1 | row2)',
                [_req('row1', 'Row 1', 'x + y = 3'),
                 _req('row2', 'Row 2', 'x - y = 1'),
                 _opt('row3', 'Row 3 (optional)', '')],
                command='cases'),
        _dialog('align', '=…', _math_sig_desc('align')[0], 'Math',
                _math_sig_desc('align')[1] or '*align(x = 1 | y = 2)',
                [_req('row1', 'Row 1', 'x = 1'),
                 _req('row2', 'Row 2', 'y = 2'),
                 _opt('row3', 'Row 3 (optional)', '')],
                command='align'),

        # -- Variables / definitions --
        _dialog('var-def', '<x> =', '<name> = value', 'Variables',
                'Define a variable. Referenced later as <name>.',
                [_req('name', 'Name', 'x', pattern=IDENT_RE.pattern,
                      help='Letters, digits, _ — must start with a letter or _.'),
                 _req('value', 'Value', '5')]),
        _dialog('define', '*define', KEYWORD_DOCS.get('define', ('*define(name = value)', ''))[0], 'Variables',
                KEYWORD_DOCS.get('define', ('', 'Define a reusable value.'))[1],
                [_req('name', 'Name', 'pi2', pattern=IDENT_RE.pattern),
                 _req('value', 'Value', '3.14')]),

        # -- Geometry (all wrapped in *draw for validity) --
        # The *draw button opens the geometry gallery (special-cased in
        # MainWindow._on_symbol_activated before any insertion); its
        # insert_text is only a fallback and never used directly.
        _direct('draw-gallery', '*draw', '*draw(\n)',
                'Geometry', '*draw(...)',
                'Draw gallery — browse every geometry command with a '
                'preview; insert an example or a single command.'),
        # Cursor lands just inside the closing paren so follow-up
        # commands stay inside the draw block (no snippet engine).
        _direct('draw-skeleton', '*draw {}', '*draw(\n*point(A = 0, 0)\n*point(B = 3, 0)\n*line(A ; B)\n)',
                'Geometry', '*draw(...)',
                'Draw skeleton — a minimal valid draw block.',
                cursor_offset=len('*draw(\n*point(A = 0, 0)\n*point(B = 3, 0)\n*line(A ; B)\n)') - 1),
        _geo_dialog('geo-point', 'Point', 'point',
                [_req('name', 'Name', 'A', pattern=POINT_NAME_RE.pattern),
                 _opt('x', 'X (optional)', '0'),
                 _opt('y', 'Y (optional)', '0')]),
        _geo_dialog('geo-line', 'Line', 'line',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-ray', 'Ray', 'ray',
                [_req('a', 'Start A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Through B', 'B', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-circle', 'Circle', 'circle',
                [_req('center', 'Center', 'O', pattern=POINT_NAME_RE.pattern),
                 _req('radius', 'Radius or point', '3')]),
        _geo_dialog('geo-triangle', 'Triangle', 'triangle',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-right-angle', 'Right∠', 'right-angle',
                [_req('p1', 'Point 1', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('vertex', 'Vertex (middle)', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('p2', 'Point 2', 'C', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-angle', 'Angle', 'angle',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('vertex', 'Vertex B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern),
                 _opt('label', 'Label (optional)', '60°')]),
        _geo_dialog('geo-equal-angle', '=∠', 'equal-angle',
                [_req('a', 'Angle 1 — point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Angle 1 — vertex B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Angle 1 — point C', 'C', pattern=POINT_NAME_RE.pattern),
                 _req('d', 'Angle 2 — point D', 'D', pattern=POINT_NAME_RE.pattern),
                 _req('e', 'Angle 2 — vertex E', 'E', pattern=POINT_NAME_RE.pattern),
                 _req('f', 'Angle 2 — point F', 'F', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-arc', 'Arc', 'arc',
                [_req('center', 'Center', 'O', pattern=POINT_NAME_RE.pattern),
                 _req('start', 'Start', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('end', 'End', 'B', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-label', 'Label', 'label',
                [_req('point', 'Point', 'P', pattern=POINT_NAME_RE.pattern),
                 _req('text', 'Text', 'hello world')]),
        _geo_dialog('geo-length', 'Length', 'length',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _opt('value', 'Shown value (optional)', '5')]),
        _geo_dialog('geo-angle-value', 'Angle°', 'angle-value',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('vertex', 'Vertex B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern),
                 _opt('value', 'Shown value (optional)', '90')]),
        _geo_dialog('geo-distance', 'Dist', 'distance',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('d', 'Distance', '5')]),
        _geo_dialog('geo-midpoint', 'Mid', 'midpoint',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Midpoint C', 'C', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-parallel', 'Parallel', 'parallel',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern),
                 _req('d', 'Point D', 'D', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-perp', 'Perp', 'perp',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern),
                 _opt('d', 'Point D (optional, 4-arg form)', 'D',
                      pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-on-line', 'OnLine', 'on-line',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-on-circle', 'OnCircle', 'on-circle',
                [_req('center', 'Center O', 'O', pattern=POINT_NAME_RE.pattern),
                 _req('radius', 'Radius', '3'),
                 _req('point', 'Point A', 'A', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-equal-length', '=Len', 'equal-length',
                [_req('a', 'Point A', 'A', pattern=POINT_NAME_RE.pattern),
                 _req('b', 'Point B', 'B', pattern=POINT_NAME_RE.pattern),
                 _req('c', 'Point C', 'C', pattern=POINT_NAME_RE.pattern),
                 _req('d', 'Point D', 'D', pattern=POINT_NAME_RE.pattern)]),
        _geo_dialog('geo-intersection', 'Xsect', 'intersection',
                [_req('name', 'New point', 'X', pattern=POINT_NAME_RE.pattern),
                 _req('line1', 'Line 1', 'line(A ; B)'),
                 _req('line2', 'Line 2', 'line(C ; D)')]),

        # -- Text / formatting --
        _dialog('inline-math', '\\…\\', '\\ expression \\', 'Text',
                'Inline math (\\ ... \\)).',
                [_req('expression', 'Expression', 'x^2 + y^2')]),
        _dialog('heading', '# H', '# Title', 'Text',
                'Heading block.',
                [_req('title', 'Title', 'My heading')]),
        _dialog('doc-title', 'DocTitle', '*doc_title(title)', 'Text',
                KEYWORD_DOCS.get('doc_title', ('*doc_title(title)', 'Document title.'))[1],
                [_req('title', 'Title', 'My document')]),
        _dialog('doc-font', 'DocFont', '*doc_font(family [; size])', 'Text',
                KEYWORD_DOCS.get('doc_font', ('*doc_font(family)', 'Document font.'))[1],
                [_req('family', 'Family', 'DejaVu Sans'),
                 _opt('size', 'Size (optional)', '12pt')]),
        _dialog('list-item', '- item', '- item', 'Text',
                'Bullet list item.',
                [_req('text', 'Item text', 'First item')]),
        _dialog('raw-p', '*p', '*p(expression)', 'Text',
                KEYWORD_DOCS.get('p', ('*p(expression)', ''))[1] or 'Raw passthrough.',
                [_req('content', 'Content', 'raw typst')]),
        _dialog('bold', 'B', _math_sig_desc('bold')[0], 'Text',
                _math_sig_desc('bold')[1] or '*bold(text)',
                [_req('text', 'Text', 'important')],
                command='bold'),
        _dialog('italic', 'I', _math_sig_desc('italic')[0], 'Text',
                _math_sig_desc('italic')[1] or '*italic(text)',
                [_req('text', 'Text', 'emphasis')],
                command='italic'),
        _dialog('underline', 'U', _math_sig_desc('underline')[0], 'Text',
                _math_sig_desc('underline')[1] or '*underline(text)',
                [_req('text', 'Text', 'note')],
                command='underline'),
        _dialog('newpage', 'Page', _math_sig_desc('newpage')[0], 'Text',
                _math_sig_desc('newpage')[1] or '*newpage',
                [], command='newpage'),
        _dialog('image', 'Image', _math_sig_desc('image')[0], 'Text',
                _math_sig_desc('image')[1] or '*image(path [; width])',
                [_req('path', 'Path', 'pic.png',
                      help='Relative to the document folder.'),
                 _opt('width', 'Width (optional)', '50%',
                      help='Like 50% or 6cm; empty means natural size.')],
                command='image'),
    ]
    return symbols
