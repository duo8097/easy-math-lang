"""Golden Typst output: the compiler's generated source must not change.

The manifest in ``tests/data/golden_typst/manifest.json`` is produced by
``scripts/gen_golden_typst.py`` from examples, documentation snippets,
checked-in test inputs and a curated syntax corpus. Performance work
must keep every generated ``.typ`` byte-for-byte identical.
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from compiler import pipeline as _pipeline  # noqa: E402
from compiler.pipeline import compile_ezmath  # noqa: E402

MANIFEST = os.path.join(
    os.path.dirname(__file__), 'data', 'golden_typst', 'manifest.json')


def _load_cases():
    with open(MANIFEST, encoding='utf-8') as handle:
        return json.load(handle)['cases']


def _compile(tmp_path, source):
    src = tmp_path / 'case.ezmath'
    src.write_text(source, encoding='utf-8')
    compile_ezmath(str(src), str(tmp_path / 'case.pdf'))
    text = (tmp_path / 'case.typ').read_text(encoding='utf-8')
    raw = str(tmp_path)
    escaped = raw.replace('\\', '\\\\').replace('/', r'\/').replace('_', r'\_')
    return text.replace(raw, '<TMP>').replace(escaped, '<TMP>')


@pytest.mark.parametrize('case', _load_cases(), ids=lambda case: case['name'])
def test_golden_typst_output(case, tmp_path, monkeypatch, capsys):
    """Generated Typst source for *case* matches the frozen snapshot."""
    stub = type('_GoldenTypstStub', (),
                {'compile': staticmethod(lambda *a, **k: None)})()
    monkeypatch.setattr(_pipeline, 'typst', stub)
    produced = _compile(tmp_path, case['source'])
    capsys.readouterr()
    assert produced == case['typ'], case['origin']
