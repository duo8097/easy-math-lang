#!/usr/bin/env python3
"""Generate OG image and favicon set from the app icon glyph.

Usage:
    python3 scripts/build_og_and_favicons.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / 'site' / 'assets' / 'img'
MANIFEST = IMG / 'manifest.json'

GLYPH = '{ * \u03a3 }'
BG = (18, 20, 26)
FG = (254, 136, 8)

#: Files this script owns; their manifest entries are refreshed after
#: every run so the committed hashes never drift from the build output.
GENERATED = (
    'og-image.png',
    'favicon.svg',
    'favicon-32.png',
    'apple-touch-icon.png',
)


def _bundled_font(size: int):
    """Load DejaVuSansMono-Bold deterministically.

    matplotlib ships this font, so every environment that installs the
    project dependencies (including CI) renders the same glyphs. A
    system font lookup and Pillow's default font are fallbacks for
    standalone use.
    """
    try:
        import matplotlib
        path = (Path(matplotlib.get_data_path()) / 'fonts' / 'ttf'
                / 'DejaVuSansMono-Bold.ttf')
        if path.is_file():
            return ImageFont.truetype(str(path), size)
    except Exception:
        pass
    for cand in ('DejaVuSansMono-Bold.ttf', 'DejaVuSansMono.ttf'):
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _sha256(path: Path) -> str:
    """SHA-256 hex digest of *path*, read in chunks."""
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def update_manifest() -> None:
    """Refresh manifest entries for the files this script generates."""
    try:
        manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        manifest = {
            'generator': 'scripts/build_og_and_favicons.py',
            'images': [],
        }
    entries = manifest.setdefault('images', [])
    by_name = {
        entry.get('file'): entry
        for entry in entries
        if isinstance(entry, dict)
    }
    for name in GENERATED:
        path = IMG / name
        entry = by_name.get(name)
        if entry is None:
            entry = {'file': name}
            entries.append(entry)
            by_name[name] = entry
        entry['bytes'] = path.stat().st_size
        entry['sha256'] = _sha256(path)
        entry['produced_by'] = 'scripts/build_og_and_favicons.py'
    manifest['images'] = sorted(entries, key=lambda e: e.get('file', ''))
    MANIFEST.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + '\n',
        encoding='utf-8', newline='\n',
    )


def _draw_centered(draw, width: int, height: int, font) -> None:
    """Draw the glyph centred on a *width* x *height* canvas."""
    bbox = draw.textbbox((0, 0), GLYPH, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((width - tw) / 2 - bbox[0], (height - th) / 2 - bbox[1]),
              GLYPH, fill=FG, font=font)


def make_og() -> None:
    """Render the 1200x630 social-preview image."""
    width, height = 1200, 630
    img = Image.new('RGB', (width, height), BG)
    draw = ImageDraw.Draw(img)
    for x in range(0, width, 40):
        draw.line([(x, 0), (x, height)], fill=(28, 30, 38))
    for y in range(0, height, 40):
        draw.line([(0, y), (width, y)], fill=(28, 30, 38))
    _draw_centered(draw, width, height, _bundled_font(180))
    img.save(IMG / 'og-image.png')


def make_favicon_svg() -> None:
    """Write the vector favicon with the app glyph."""
    svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">
  <rect width="32" height="32" rx="6" fill="#12141a"/>
  <text x="16" y="22" font-family="monospace" font-size="14" font-weight="700" fill="#fe8808" text-anchor="middle">{ * \u03a3 }</text>
</svg>'''
    (IMG / 'favicon.svg').write_bytes(svg.encode('utf-8'))


def make_png(size: int, name: str) -> None:
    """Render the glyph as a square PNG of *size* pixels."""
    img = Image.new('RGBA', (size, size), BG + (255,))
    draw = ImageDraw.Draw(img)
    _draw_centered(draw, size, size, _bundled_font(max(8, size // 4)))
    img.save(IMG / name)


def main() -> int:
    """Generate every owned image and refresh the manifest."""
    IMG.mkdir(parents=True, exist_ok=True)
    make_og()
    make_favicon_svg()
    make_png(32, 'favicon-32.png')
    make_png(180, 'apple-touch-icon.png')
    update_manifest()
    print('done')
    return 0


if __name__ == '__main__':
    sys.exit(main())
