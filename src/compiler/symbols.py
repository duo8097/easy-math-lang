"""ASCII / *keyword symbol shortcuts (->, =>, *alpha, ...).

Ordering rules (do not reorder carelessly):
- SYMBOL_REPLACEMENTS uses plain str.replace in list order, so any
  sequence containing another as a substring must come first
  ('!==' before '==', '<==' before '<=').
- WORD_REPLACEMENTS uses ``\\*word\\b`` regexes, so order does not matter,
  but every new word must be checked against existing ones (e.g. '*to'
  must not swallow '*theta' — the ``\\b`` boundary prevents that).
"""

import re

SYMBOL_REPLACEMENTS = [
    ('|->', '↦'),
    ('<->', '↔'),
    ('<=>', '⇔'),
    ('<==', '⇐'),
    ('==>', '⇒'),
    ('=>', '⇒'),
    ('!==', '≢'),
    ('===', '≡'),
    ('!=', '≠'),
    ('<=', '≤'),
    ('>=', '≥'),
    ('<<', '≪'),
    ('>>', '≫'),
    ('&&', '∧'),
    ('||', '∨'),
    ('|-', '⊢'),
    ('-|', '⊣'),
    ('+-', '±'),
    ('-+', '∓'),
    ('...', '…'),
    ('::', '∷'),
    ('~=~', '≅'),
    ('~=', '≈'),
    ('~~', '≈'),
    ('**', '⋅'),
    ('<-', '←'),
    ('->', '→'),
    # Friendly: programmers type == for equality; in math it is a single
    # '='. Must stay LAST: longer sequences containing '==' (===, !==,
    # <==, ==>) are replaced above first, otherwise '===' would corrupt
    # to '=='.
    ('==', '='),
]

WORD_REPLACEMENTS = [
    # Comparisons.
    ('leq', '≤'), ('le', '≤'), ('geq', '≥'), ('ge', '≥'),
    ('neq', '≠'), ('ne', '≠'), ('approx', '≈'), ('cong', '≅'),
    ('equiv', '≡'), ('sim', '∼'), ('simeq', '≃'), ('asymp', '≍'),
    ('doteq', '≐'),
    ('ll', '≪'), ('gg', '≫'),
    ('prec', '≺'), ('succ', '≻'), ('preceq', '⪯'), ('succeq', '⪰'),
    ('pm', '±'), ('mp', '∓'), ('prop', '∝'), ('propto', '∝'),
    ('mid', '∣'), ('ni', '∋'),
    # Arithmetic / set operators.
    ('xx', '×'), ('times', '×'), ('cdot', '⋅'), ('div', '÷'),
    ('oplus', '⊕'), ('otimes', '⊗'), ('circ', '∘'), ('bullet', '•'),
    ('star', '⋆'), ('dagger', '†'),
    ('cap', '∩'), ('cup', '∪'), ('setminus', '∖'),
    ('sqrt', '√'), ('surd', '√'), ('cbrt', '∛'),
    ('deg', '°'), ('degree', '°'),
    ('angle', '∠'), ('triangle', '△'), ('square', '□'), ('diamond', '◇'),
    ('parallel', '∥'), ('perp', '⊥'), ('top', '⊤'), ('bot', '⊥'),
    ('vdash', '⊢'), ('dashv', '⊣'), ('bowtie', '⋈'),
    ('prime', '′'),
    # Logic / sets.
    ('infty', '∞'), ('infinity', '∞'), ('forall', '∀'), ('exists', '∃'),
    ('notin', '∉'), ('isin', '∈'),
    ('subseteq', '⊆'), ('supseteq', '⊇'),
    ('superseteq', '⊇'), ('subset', '⊂'), ('supset', '⊃'), ('superset', '⊃'),
    ('union', '∪'), ('intersect', '∩'), ('intersection', '∩'),
    ('emptyset', '∅'), ('empty', '∅'),
    ('land', '∧'), ('lor', '∨'), ('lnot', '¬'),
    ('therefore', '∴'), ('because', '∵'),
    # Number sets (blackboard bold; short forms match classroom usage).
    ('reals', 'ℝ'), ('RR', 'ℝ'),
    ('naturals', 'ℕ'), ('NN', 'ℕ'),
    ('integers', 'ℤ'), ('ZZ', 'ℤ'),
    ('rationals', 'ℚ'), ('QQ', 'ℚ'),
    ('complex', 'ℂ'), ('CC', 'ℂ'),
    # Arrows.
    ('to', '→'), ('rightarrow', '→'), ('gets', '←'), ('leftarrow', '←'),
    ('implies', '⇒'), ('Rightarrow', '⇒'),
    ('impliedby', '⇐'), ('Leftarrow', '⇐'),
    ('leftrightarrow', '↔'), ('iff', '⇔'),
    ('uparrow', '↑'), ('downarrow', '↓'), ('updownarrow', '↕'),
    ('mapsto', '↦'),
    # Dots and ellipsis.
    ('ldots', '…'), ('cdots', '⋯'), ('vdots', '⋮'), ('ddots', '⋱'),
    # Spacing (Typst spacing functions; work in text and math, incl.
    # *cases/*matrix cells and inline \ ... \ math). *qquad is a double
    # quad (Typst has no bare qquad); *thin/*med verified to exist.
    ('quad', 'quad'), ('qquad', 'quad quad'),
    ('thin', 'thin'), ('med', 'med'),
    # Delimiters.
    ('langle', '⟨'), ('rangle', '⟩'),
    ('lfloor', '⌊'), ('rfloor', '⌋'),
    ('lceil', '⌈'), ('rceil', '⌉'),
    # Misc symbols.
    ('partial', '∂'), ('nabla', '∇'),
    ('aleph', 'ℵ'), ('hbar', 'ℏ'), ('ell', 'ℓ'),
    ('Re', 'ℜ'), ('Im', 'ℑ'), ('wp', '℘'),
    # Full lowercase Greek alphabet.
    ('alpha', 'α'), ('beta', 'β'), ('gamma', 'γ'), ('delta', 'δ'),
    ('epsilon', 'ε'), ('zeta', 'ζ'), ('eta', 'η'), ('theta', 'θ'),
    ('iota', 'ι'), ('kappa', 'κ'), ('lambda', 'λ'), ('mu', 'μ'),
    ('nu', 'ν'), ('xi', 'ξ'), ('omicron', 'ο'), ('pi', 'π'),
    ('rho', 'ρ'), ('sigma', 'σ'), ('tau', 'τ'), ('upsilon', 'υ'),
    ('phi', 'φ'), ('chi', 'χ'), ('psi', 'ψ'), ('omega', 'ω'),
    # Capital Greek letters that differ from Latin capitals.
    ('Gamma', 'Γ'), ('Delta', 'Δ'), ('Theta', 'Θ'), ('Lambda', 'Λ'),
    ('Xi', 'Ξ'), ('Pi', 'Π'), ('Sigma', 'Σ'), ('Upsilon', 'Υ'),
    ('Phi', 'Φ'), ('Psi', 'Ψ'), ('Omega', 'Ω'),
]


def _build_word_pattern():
    """One regex matching every ``*word`` shortcut (longest first)."""
    words = sorted((old for old, _new in WORD_REPLACEMENTS),
                   key=len, reverse=True)
    return re.compile(
        r'\*(' + '|'.join(re.escape(word) for word in words) + r')\b')


#: Combined word-shortcut matcher. A single pass is safe because every
#: replacement is a glyph or a plain word that never starts a new
#: ``*word`` match; ordering is therefore irrelevant (see module docstring).
_WORD_PATTERN = _build_word_pattern()
_WORD_LOOKUP = dict(WORD_REPLACEMENTS)

#: Characters that can start one of the punctuation shortcuts. Used as a
#: cheap pre-check so plain text skips 29 full-string replacements.
_PUNCT_TRIGGER = re.compile(
    '[' + re.escape(''.join(sorted({old[0] for old, _new in SYMBOL_REPLACEMENTS}))) + ']'
)


def replace_symbol_shortcuts(text):
    """Replace symbol shortcuts in plain text.

    Punctuation shortcuts (``==`` → `=`, ``->`` → `→`, ``*alpha`` → `α`,
    …) are swapped for their Unicode glyphs. Only runs outside math
    blocks are touched (callers split on ``$...$`` first). Returns the
    replaced text.
    """
    if not text:
        return text
    # Keep the punctuation order load-bearing: earlier entries win, even
    # at a later position (e.g. '<=' before '<<' in '<<='). The pre-check
    # only skips the whole group when no possible opener is present.
    if _PUNCT_TRIGGER.search(text):
        for old, new in SYMBOL_REPLACEMENTS:
            text = text.replace(old, new)
    # Word shortcuts need a '*'; most text lines have none. One combined
    # pass replaces what used to be ~100 regex passes per line.
    if '*' in text:
        text = _WORD_PATTERN.sub(
            lambda match: _WORD_LOOKUP[match.group(1)], text)
    return text
