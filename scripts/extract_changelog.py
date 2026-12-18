#!/usr/bin/env python3
"""Print one CHANGELOG.md section body, for GitHub release notes.

Releases used to get auto-generated notes from commits. This script makes
``CHANGELOG.md`` the single source instead: the stable release workflow
extracts the section for the pushed tag, and ``nightly.yml`` extracts
``[Unreleased]``. The heading line itself is never printed.

Usage (from anywhere in the repo)::

    uv run python scripts/extract_changelog.py 8.0.4
    uv run python scripts/extract_changelog.py v8.0.4
    uv run python scripts/extract_changelog.py Unreleased

The version may be written with or without a leading ``v`` (and with or
without the square brackets used in the heading). Exit code 0 means a
non-empty section was printed; exit code 1 means the section is missing
or empty, with a clear message on stderr.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CHANGELOG = ROOT / 'CHANGELOG.md'

#: ``## [1.2.3] - 2026-01-01`` or ``## [Unreleased]``. Brackets and the
#: date are optional so a plain ``## 1.2.3`` heading still parses.
HEADING_RE = re.compile(
    r'^##\s+(?:\[(?P<bracketed>[^\]]+)\]|(?P<plain>\S.*?))'
    r'(?:\s+-\s+.*)?\s*$')


class ChangelogError(Exception):
    """Base class for a section that cannot be printed."""


class MissingSection(ChangelogError):
    """CHANGELOG.md has no heading for the requested version."""


class EmptySection(ChangelogError):
    """The heading exists but its body has no text."""


def normalize_version(value):
    """Map ``v1.2.3``, ``[1.2.3]`` and ``unreleased`` to heading spelling."""
    value = value.strip()
    if value.startswith('[') and value.endswith(']'):
        value = value[1:-1].strip()
    if value.lower() == 'unreleased':
        return 'Unreleased'
    if value[:1] in ('v', 'V') and value[1:2].isdigit():
        return value[1:]
    return value


def sections(text):
    """``{version: [body lines]}`` for every ``##`` heading in *text*.

    A later duplicate heading wins, matching how a reader would see the
    document. Lines before the first heading (the file intro) are ignored.
    """
    result = {}
    current = None
    body = []
    for line in text.splitlines():
        match = HEADING_RE.match(line)
        if match:
            if current is not None:
                result[current] = body
            current = normalize_version(
                match.group('bracketed') or match.group('plain'))
            body = []
        elif current is not None:
            body.append(line)
    if current is not None:
        result[current] = body
    return result


def _trimmed(lines):
    """Drop blank lines at both edges, keeping the body's inner layout."""
    body = list(lines)
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    return body


def extract_section(text, version):
    """Return the trimmed body of *version* as text.

    Raises :class:`MissingSection` or :class:`EmptySection` otherwise.
    """
    wanted = normalize_version(version)
    found = sections(text)
    if wanted not in found:
        # [Unreleased] is the only case-insensitive heading we accept.
        if wanted == 'Unreleased':
            matching = [key for key in found if key.lower() == 'unreleased']
            if matching:
                wanted = matching[0]
        if wanted not in found:
            raise MissingSection(
                f'CHANGELOG.md has no section for {normalize_version(version)!r}')
    body = _trimmed(found[wanted])
    if not body:
        raise EmptySection(
            f'CHANGELOG.md section for {wanted!r} is empty')
    return '\n'.join(body)


def main(argv=None, *, changelog=DEFAULT_CHANGELOG, out=None, err=None):
    """Extract one section; return the process exit code (0 or 1)."""
    out = out or sys.stdout
    err = err or sys.stderr
    parser = argparse.ArgumentParser(
        prog='extract_changelog.py',
        description='Print one CHANGELOG.md section body (no heading).')
    parser.add_argument(
        'version',
        help='version to print, e.g. 8.0.4, v8.0.4 or Unreleased')
    parser.add_argument(
        '--changelog', default=str(changelog), metavar='PATH',
        help='changelog file to read (default: the repo CHANGELOG.md)')
    args = parser.parse_args(argv)

    path = Path(args.changelog)
    try:
        text = path.read_text(encoding='utf-8')
    except OSError as exc:
        print(f'error: cannot read {path}: {exc}', file=err)
        return 1
    try:
        body = extract_section(text, args.version)
    except ChangelogError as exc:
        print(f'error: {exc}', file=err)
        return 1
    out.write(body + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
