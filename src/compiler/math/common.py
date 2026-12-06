"""Shared helpers for math command parsing and formatting.

Leaf utilities used by every command family: the cached ``*name(``
matchers, the depth-aware argument splitter, the friendly alias table,
and the number/identifier rewriting helpers.
"""

import re
from functools import lru_cache

from ..command_registry import DEFAULT_REGISTRY


@lru_cache(maxsize=512)
def _call_pattern(name):
    """Compiled ``*name(`` matcher shared by every command pass."""
    return re.compile(r'\*' + re.escape(name) + r'\s*\(')


@lru_cache(maxsize=512)
def _alias_pattern(alias):
    """Compiled ``*alias(`` matcher for friendly-alias rewriting."""
    return re.compile(r'\*' + re.escape(alias) + r'\s*\(')


def _has_top_level_semi(s):
    """True when *s* has a depth-0 ``;`` (quote-aware for ``"..."``).

    Shared by the friendly ``;``-wins splitters: when ``;`` appears at
    depth 0 it separates alone (so ``100,000`` stays intact).
    """
    _dp = _db = _br = 0
    _q = False
    for _i, _ch in enumerate(s):
        if _ch == '"' and (_i == 0 or s[_i - 1] != '\\'):
            _q = not _q
            continue
        if _q:
            continue
        if _ch == '(':
            _dp += 1
        elif _ch == ')' and _dp > 0:
            _dp -= 1
        elif _ch == '{':
            _db += 1
        elif _ch == '}' and _db > 0:
            _db -= 1
        elif _ch == '[':
            _br += 1
        elif _ch == ']' and _br > 0:
            _br -= 1
        elif _ch == ';' and _dp == 0 and _db == 0 and _br == 0:
            return True
    return False


def split_top_level_args(args):
    """Split on ';' (or ',' friendly) at paren depth 0 (tracks (), {} and []).

    Friendly rule: when ';' appears at depth 0, split on ';' only
    (so ``*frac(100,000 ; 2)`` keeps ``100,000`` intact). Otherwise
    split on ',' so ``*frac(2,3)`` works like ``*frac(2 ; 3)``.
    Separators inside double-quoted strings are ignored so
    ``*frac("a;b" ; c)`` keeps ``"a;b"`` intact.
    """
    # Scan for a depth-0 ';' first to decide the separator set.
    # Quote-aware: separators inside "..." never count.
    has_semi = _has_top_level_semi(args)
    seps = (';',) if has_semi else (';', ',')
    parts = []
    current = []
    depth_paren = 0
    depth_brace = 0
    depth_bracket = 0
    in_quote = False
    idx = 0
    for char in args:
        if char == '"' and (idx == 0 or args[idx - 1] != '\\'):
            in_quote = not in_quote
            current.append(char)
            idx += 1
            continue
        if in_quote:
            current.append(char)
            idx += 1
            continue
        if char == '(':
            depth_paren += 1
        elif char == ')' and depth_paren > 0:
            depth_paren -= 1
        elif char == '{':
            depth_brace += 1
        elif char == '}' and depth_brace > 0:
            depth_brace -= 1
        elif char == '[':
            depth_bracket += 1
        elif char == ']' and depth_bracket > 0:
            depth_bracket -= 1
        if (char in seps and depth_paren == 0
                and depth_brace == 0 and depth_bracket == 0):
            parts.append(''.join(current).strip())
            current = []
        else:
            current.append(char)
        idx += 1
    parts.append(''.join(current).strip())
    return parts


# Friendly aliases: alias -> canonical math command. Derived from the
# default command registry (commands.toml) so adding an alias only
# touches the mod file. Bare (star-less) calls like frac(2 ; 3) are also
# accepted (see normalize_friendly_calls).
MATH_ALIASES = {}
for _spec in DEFAULT_REGISTRY.commands.values():
    for _alias in _spec.aliases:
        MATH_ALIASES[_alias] = _spec.name

_CANONICAL_MATH_NAMES = (
    'frac', 'abs', 'sin', 'cos', 'tan', 'sqrt', 'log', 'ln',
    'pow', 'root', 'sum', 'prod', 'lim', 'cbrt',
    'int', 'oint', 'cases', 'vec', 'binom',
    'cot', 'sec', 'csc', 'arcsin', 'arccos', 'arctan',
    'sinh', 'cosh', 'tanh', 'coth',
    'hat', 'bar', 'overline', 'tilde', 'dot',
)


def normalize_friendly_calls(text, registry=None):
    """Rewrite friendly math spellings to canonical ``*name(...)`` form.

    Only starred aliases (``*fraction(`` -> ``*frac(`` etc., see the
    registry's alias map). Bare ``frac(`` without ``*`` is deliberately
    NOT rewritten here. Idempotent and safe to call repeatedly.
    """
    if registry is None:
        try:
            from ..command_registry import DEFAULT_REGISTRY
            registry = DEFAULT_REGISTRY
        except Exception:  # pragma: no cover - defensive
            registry = None
    alias_map = getattr(registry, 'aliases', None)
    if alias_map is None:
        alias_map = MATH_ALIASES
    # Starred aliases: *fraction( -> *frac(. Hyphenated aliases need
    # re.escape (e.g. square-root). Skip identity (cbrt -> cbrt).
    # Most lines contain no '*' at all; skip the whole scan then.
    if '*' not in text:
        return text
    for alias, canon in alias_map.items():
        if alias == canon:
            continue
        # Cheap substring filter: only run the regex when this alias
        # can actually match. Preserves the original alias order.
        if '*' + alias not in text:
            continue
        text = _alias_pattern(alias).sub(f'*{canon}(', text)
    return text


def escape_number_commas(s):
    """Escape literal commas that belong to numbers for Typst math.

    A bare comma inside Typst math function args is an argument
    separator, so emitting ``$frac(100,000, 7)$`` fails with
    "unexpected argument" (no PDF). Verified: ``$frac(100\\,000, 7)$``
    compiles. Only a comma where there are at least 2 digits on either
    side is escaped — single-digit separators (e.g. ``frac(2,3)``) are
    left intact because the formatters always emit them with a trailing
    space.

    Commas emitted by the formatters as argument separators are always
    followed by a space (``frac(12, 34)``). Inside brackets those are
    left alone, otherwise nesting ``*frac(*frac(12,34); 2)`` would
    escape the inner separator and Typst would see one argument. A
    literal thousands comma has no space after the comma, so it is
    escaped at any depth.

    Already escaped commas (``\\,``) and quoted spans are opaque and
    left byte-for-byte alone, so repeated cleaning never doubles a
    backslash (a quoted ``100,000`` must stay as typed).
    """
    parts = re.split(r'("[^"]*")', s)
    for i in range(0, len(parts), 2):
        parts[i] = _escape_math_number_commas(parts[i])
    return ''.join(parts)


def _escape_math_number_commas(s):
    """Escape number commas in one non-quoted math fragment."""
    out = []
    depth = 0
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == '\\':
            # Copy an escape sequence verbatim so ``\,`` is never
            # escaped twice and ``\\(`` does not change the depth.
            out.append(ch)
            if i + 1 < n:
                out.append(s[i + 1])
                i += 2
            else:
                i += 1
            continue
        if ch in '([{':
            depth += 1
        elif ch in ')]}':
            if depth > 0:
                depth -= 1
        elif ch == ',':
            # Formatter separators always have a trailing space and sit
            # inside brackets. A thousands comma such as ``100,000``
            # has no trailing space and is escaped even when nested.
            followed_by_space = i + 1 < n and s[i + 1].isspace()
            if depth == 0 or not followed_by_space:
                j = i - 1
                digits_before = 0
                while j >= 0 and s[j].isdigit():
                    digits_before += 1
                    j -= 1
                k = i + 1
                digits_after = 0
                while k < n and s[k].isdigit():
                    digits_after += 1
                    k += 1
                if digits_before >= 2 or digits_after >= 2:
                    out.append('\\,')
                    i += 1
                    continue
        out.append(ch)
        i += 1
    return ''.join(out)


# Typst math identifiers that must survive space_out_bare_identifiers().
# Everything else that looks like a bare multi-letter word (MD, ABC, MBC)
# is an "unknown variable" in Typst and aborts the whole PDF build, so we
# split it into implicit products (M D, A B C) which always compile.
_TYPST_MATH_KEEP = frozenset({
    'frac', 'abs', 'sin', 'cos', 'tan', 'sqrt', 'cbrt', 'root',
    'sum', 'product', 'prod', 'lim', 'display',
    'integral', 'cont', 'dif', 'cases', 'arrow', 'vec', 'binom',
    'cot', 'sec', 'csc', 'arcsin', 'arccos', 'arctan',
    'sinh', 'cosh', 'tanh', 'coth',
    'hat', 'bar', 'overline', 'tilde', 'dot',
    'partial', 'det', 'delim',
    'quad', 'thin', 'med',
    'pi', 'infinity',
    'strong', 'emph', 'underline',
    'upright', 'bracket', 'lr', 'mid',
})


def space_out_bare_identifiers(s):
    """Split bare multi-letter words so Typst math compiles.

    ``$frac(MD, AD)$`` fails with "unknown variable: MD" because Typst
    reads ``MD`` as one variable name. ``$frac(M D, A D)$`` (implicit
    product) compiles and renders as math italic, which is the right
    look for segment/triangle names (MD, ABC, MBC, ...).

    Kept intact: quoted strings ("MD"), Typst functions/constants in
    _TYPST_MATH_KEEP, function calls (word followed by '('), and
    single letters/digits. Idempotent: already-spaced output is stable.

    Letters directly after a digit also split (4ac -> 4a c, 2xy -> 2x y)
    so the quadratic discriminant b^2 - 4ac does not abort Typst with
    "unknown variable: ac". The digit stays glued to the first letter
    (4a), which Typst reads as implicit product and compiles fine.
    """
    # Split out "..." quoted spans so we never touch string contents.
    parts = re.split(r'("[^"]*")', s)
    for idx in range(0, len(parts), 2):
        seg = parts[idx]

        def _repl(m, seg=seg):
            word = m.group(1)
            if len(word) < 2:
                return word
            if word in _TYPST_MATH_KEEP:
                return word
            # Function call: name directly followed by '(' stays whole.
            # Whitespace before '(' is NOT a call (e.g. 'AB (x)'): split
            # it so Typst doesn't abort on unknown variable 'AB'.
            after = seg[m.end():]
            if after.startswith('('):
                return word
            return ' '.join(word)

        parts[idx] = re.sub(
            r'(?<![A-Za-z_])([A-Za-z][A-Za-z0-9]*)(?![A-Za-z0-9_])',
            _repl,
            seg,
        )
    return ''.join(parts)
