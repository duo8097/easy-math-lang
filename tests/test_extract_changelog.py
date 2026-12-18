"""Tests for ``scripts/extract_changelog.py`` (pure stdlib, no repo writes)."""

import importlib.util
import io
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    'extract_changelog', REPO_ROOT / 'scripts' / 'extract_changelog.py')
extract_changelog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(extract_changelog)

SAMPLE = '''# Changelog

Intro text that is not a section.

## [Unreleased]

### Added
- Something new.

## [8.0.4] - 2026-12-13

### Fixed
- A bug.

### Changed
- A behavior.

## [8.0.3] - 2026-12-10

### Added
- An older feature.

[Unreleased]: https://example.com/compare/v8.0.4...HEAD
'''


# ----------------------------------------------------------------------
# Section parsing
# ----------------------------------------------------------------------


def test_extracts_a_released_section_without_the_heading():
    body = extract_changelog.extract_section(SAMPLE, '8.0.4')
    assert body == '### Fixed\n- A bug.\n\n### Changed\n- A behavior.'
    assert '## [8.0.4]' not in body


def test_extracts_unreleased_case_insensitively():
    assert extract_changelog.extract_section(SAMPLE, 'Unreleased') == (
        '### Added\n- Something new.')
    assert extract_changelog.extract_section(SAMPLE, 'unreleased') == (
        '### Added\n- Something new.')


def test_version_with_or_without_a_leading_v_is_the_same():
    plain = extract_changelog.extract_section(SAMPLE, '8.0.4')
    prefixed = extract_changelog.extract_section(SAMPLE, 'v8.0.4')
    bracketed = extract_changelog.extract_section(SAMPLE, '[8.0.4]')
    assert plain == prefixed == bracketed


def test_missing_version_raises_a_clear_error():
    with pytest.raises(extract_changelog.MissingSection) as info:
        extract_changelog.extract_section(SAMPLE, '9.9.9')
    assert '9.9.9' in str(info.value)


def test_empty_section_raises_a_clear_error():
    text = '''# Changelog

## [Unreleased]

## [1.0.0] - 2026-01-01

### Added
- Something.
'''
    with pytest.raises(extract_changelog.EmptySection) as info:
        extract_changelog.extract_section(text, 'Unreleased')
    assert 'Unreleased' in str(info.value)
    assert 'empty' in str(info.value)


def test_last_heading_wins_and_intro_is_ignored():
    text = '''# Changelog

## [1.0.0] - 2026-01-01

- old body

## [1.0.0] - 2026-01-02

- new body
'''
    assert extract_changelog.extract_section(text, '1.0.0') == '- new body'


# ----------------------------------------------------------------------
# Command line
# ----------------------------------------------------------------------


def _run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = extract_changelog.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def test_cli_prints_the_body(tmp_path):
    path = tmp_path / 'CHANGELOG.md'
    path.write_text(SAMPLE, encoding='utf-8')
    code, out, err = _run('v8.0.4', '--changelog', str(path))
    assert code == 0
    assert out.startswith('### Fixed')
    assert '## [8.0.4]' not in out
    assert err == ''


def test_cli_missing_version_exits_one(tmp_path):
    path = tmp_path / 'CHANGELOG.md'
    path.write_text(SAMPLE, encoding='utf-8')
    code, out, err = _run('9.9.9', '--changelog', str(path))
    assert code == 1
    assert out == ''
    assert 'no section' in err


def test_cli_empty_section_exits_one(tmp_path):
    path = tmp_path / 'CHANGELOG.md'
    path.write_text('## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n- x\n',
                    encoding='utf-8')
    code, out, err = _run('Unreleased', '--changelog', str(path))
    assert code == 1
    assert out == ''
    assert 'empty' in err


def test_cli_unreadable_file_exits_one(tmp_path):
    code, _out, err = _run(
        '1.0.0', '--changelog', str(tmp_path / 'missing.md'))
    assert code == 1
    assert 'cannot read' in err
