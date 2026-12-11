#!/usr/bin/env python3
"""Generate the golden Typst outputs used by the performance work.

The generated ``.typ`` source is the compiler's observable contract: a
performance change must never alter it. This script freezes one snapshot
per case from:

- every ``examples/**/*.ezmath`` and ``tests/data/**/*.ezmath`` file,
- every fenced code block in ``docs/*.md`` that compiles successfully,
- a small curated corpus that exercises syntax not covered above.

Run after an intentional compiler-output change::

    python3 scripts/gen_golden_typst.py

The snapshot is a single JSON manifest (source text + exact ``.typ``),
so later documentation edits do not silently change the reference.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import re
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / 'src'
OUT_DIR = ROOT / 'tests' / 'data' / 'golden_typst'
MANIFEST = OUT_DIR / 'manifest.json'
MANIFEST_VERSION = 1
MAX_DOC_SNIPPET_CHARS = 20_000

CURATED = r'''
*define(answer = calc(6 * 7))
*define(name = 100 000)
<total> = calc(<answer> + 1)
# Heading with <name> and <total>
Title: \frac{1}{2} + \alpha \ and calc(2 ^ 10)
*frac(3 ; 4) and *sqrt(x) and *sum(i = 1 ; n ; i)
*int(0 ; 1 ; x^2) and *diff(f ; x) and *lim(x -> 0 ; sin(x)/x)
*table(a | b; c | d) and *matrix(1 ; 2 | 3 ; 4)
*vec(1 ; 2 ; 3) and *cases(x ; x > 0 | -x ; x <= 0)
*det(a ; b | c ; d) and *align(x &= 1 ; y &= 2)
- list item with -> arrow
1. numbered item with <= and !=
`literal code with *stars* and <angle>`
Line with *p(raw $ text) and a URL https://example.com/a->b
*plot(sin(x) ; 0 ; 6.28)
*bold(bold text) *italic(italic) *underline(underline)
*image(picture.png)
*draw(
    *point(A = 0, 0)
    *point(B = 4, 0)
    *point(C = 2, 3)
    *triangle(A ; B ; C)
    *label(A ; "A")
)
*draw(*point(P = 1, 2) *point(Q = 3, 2) *line(P ; Q))
*(
<a> = 1
<b> = 2
)
*doc_title(Golden <name>)
*doc_font(DejaVu Sans, 11pt)
Text with \\ math \\ and ** and a_b and x_1_2.
'''.strip('\n')


def _safe_name(text):
    """Filesystem/manifest-safe slug for an origin label."""
    slug = re.sub(r'[^A-Za-z0-9._-]+', '-', text).strip('-')
    return slug or 'case'


def _doc_snippets():
    """Yield (name, source) for every fenced block in docs/*.md."""
    for path in sorted((ROOT / 'docs').glob('*.md')):
        text = path.read_text(encoding='utf-8')
        lines = text.split('\n')
        inside = False
        buf = []
        start = 0
        for number, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith('```'):
                if inside:
                    source = '\n'.join(buf)
                    if source.strip() and len(source) <= MAX_DOC_SNIPPET_CHARS:
                        yield (f'docs/{path.name}:{start}-{number}', source)
                    inside = False
                    buf = []
                else:
                    inside = True
                    start = number + 1
                    buf = []
                continue
            if inside:
                buf.append(line)


def _file_cases():
    """Yield (name, source) for every checked-in .ezmath example/test input."""
    roots = [ROOT / 'examples', ROOT / 'tests' / 'data']
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob('*.ezmath')):
            rel = path.relative_to(ROOT).as_posix()
            yield rel, path.read_text(encoding='utf-8-sig')


def _compile(source):
    """Compile *source* with a stubbed Typst backend; return .typ or None."""
    import compiler.pipeline as pipeline
    from compiler.pipeline import compile_ezmath

    stub = type(
        '_GoldenTypstStub', (),
        {'compile': staticmethod(lambda *a, **k: None)},
    )()
    old = pipeline.typst
    with tempfile.TemporaryDirectory(prefix='easy-math-golden-') as directory:
        src = Path(directory) / 'case.ezmath'
        out = Path(directory) / 'case.pdf'
        src.write_text(source, encoding='utf-8')
        pipeline.typst = stub
        try:
            with (contextlib.redirect_stdout(io.StringIO()),
                  contextlib.redirect_stderr(io.StringIO())):
                ok = compile_ezmath(str(src), str(out))
        except Exception:
            return None
        finally:
            pipeline.typst = old
        typ = src.with_suffix('.typ')
        if not typ.is_file():
            return None
        # Successful enough to be a stable contract snapshot.
        if not ok:
            return None
        # Diagnostics for missing *image files mention the temp directory;
        # normalize it (raw and Typst-escaped spellings) so the snapshot is
        # independent of where it ran.
        text = typ.read_text(encoding='utf-8')
        escaped = (directory.replace('\\', '\\\\')
                   .replace('/', r'\/').replace('_', r'\_'))
        return text.replace(directory, '<TMP>').replace(escaped, '<TMP>')


def build_manifest():
    """Compile every discovered case and return the manifest dict."""
    seen = set()
    cases = []
    sources = [('curated/features.ezmath', CURATED)]
    sources.extend(_file_cases())
    sources.extend(_doc_snippets())
    for origin, source in sources:
        digest = hashlib.sha256(source.encode('utf-8')).hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        typ = _compile(source)
        if typ is None:
            continue
        cases.append({
            'name': f'{_safe_name(origin)}-{digest[:12]}',
            'origin': origin,
            'source': source,
            'typ': typ,
        })
    cases.sort(key=lambda case: case['name'])
    return {
        'version': MANIFEST_VERSION,
        'generator': 'scripts/gen_golden_typst.py',
        'cases': cases,
    }


def main(argv=None):
    """Write ``tests/data/golden_typst/manifest.json``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--quiet', action='store_true',
                        help='do not print the case count')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(SRC_DIR))
    manifest = build_manifest()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + '\n',
        encoding='utf-8', newline='\n',
    )
    if not args.quiet:
        print(f'wrote {len(manifest["cases"])} golden cases to {MANIFEST}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
