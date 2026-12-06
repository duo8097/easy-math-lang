# Scripts index

The scripts in this directory are development and release tools. They are not
part of the installed package. Run them with `uv run python scripts/<name>.py`
unless a script says otherwise.

## Build and release

- `build_binaries.py` — the single source of truth for the PyInstaller
  `ENTRIES`, `EDITOR_HIDDEN`, `--add-data` list, and the generated spec
  location. CI and the installers call it.
- `build_local.ps1` — Windows helper around `build_binaries.py`.
- `build_macos.sh` — macOS bundle build.
- `package_macos.sh` — stage the `.app` bundle and build the DMG.
- `smoke_macos.sh` — run a sample document through the staged macOS binary.
- `check_tag_version.py` — verify a release tag matches the project version.
- `bump_version.py` — update the version in `pyproject.toml`, `update.py`,
  `installer/PKGBUILD`, `CHANGELOG.md`, and `README.md`.
- `fcitx5_qt_ref.txt` — pinned fcitx5-qt reference used by the Linux build.
- `pyinstaller_hooks/` — PyInstaller hook for matplotlib backends.

## Documentation and site

- `build_docs.py` — render `docs/*.md` into the flat site pages.
- `build_site_data.py` — generate search data and command tables for the site.
- `build_playground.py` — build the browser playground wheel.
- `build_og_and_favicons.py` — generate social images and favicons.
- `make_site_screenshots.py` — regenerate the editor screenshots.
- `check_site.py` — validate the generated `site/` tree.
- `check_links.py` — check local Markdown links and anchors.
- `gen_toc.py` — regenerate or check the `docs/` tables of contents.
- `audit_i18n.py` — compare translation catalogs with the allowlist.
- `audit_i18n_allowlist.json` — allowlist used by `audit_i18n.py`.

## Data and fixtures

- `gen_golden_typst.py` — regenerate the golden Typst snapshots from
  `examples/`.
- `build_draw_previews.py` — build the `*draw` preview SVGs and manifest.
- `vendor_typst_packages.py` — vendor the pinned Typst packages from
  `scripts/vendor_typst_packages.py` pins.

## Development and measurement

- `bench.py` — repeatable compiler, render, and editor measurements.
- `dev/fuzz_audit.py` — seeded manual fuzz audit for the parser and compiler.
  It is not wired into CI.
