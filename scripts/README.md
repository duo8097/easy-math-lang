# Scripts index

The scripts in this directory are development and release tools. They are not
part of the installed package. Run them with `uv run python scripts/<name>.py`
unless a script says otherwise. The Python and shell entry points carry a
shebang and the executable bit; the files under `pyinstaller_hooks/` are
loaded by PyInstaller, not run directly. Most scripts are standalone;
`check_links.py` and `check_tag_version.py` load a sibling script by file
path, because the tests likewise load several scripts that way instead of
importing them as a package.

## Build and release

- `build_binaries.py` — the single source of truth for the PyInstaller
  `ENTRIES`, `EDITOR_HIDDEN`, `--add-data` list, and the generated spec
  location. CI and the installers call it.
- `build_local.ps1` — Windows helper around `build_binaries.py`.
- `build_macos.sh` — macOS bundle build.
- `package_macos.sh` — bundle the helper binaries into the `.app`, prune
  the nested Qt tool apps and sign the bundle inside-out; with `--stage`
  it writes the `staging/` layout that CI packs into the DMG.
- `smoke_macos.sh` — run a sample document through the staged macOS app and
  check the bundled compiler (all export formats, offline `*draw`), LSP
  startup and headless editor launch.
- `check_tag_version.py` — verify a release tag matches the project
  version and every synced location agrees with `pyproject.toml`.
- `extract_changelog.py` — print one `CHANGELOG.md` section body (no
  heading) for GitHub release notes; exits 1 when the section is missing
  or empty.
- `bump_version.py` — update the version in `pyproject.toml`,
  `src/compiler/update.py`, `installer/PKGBUILD` and `CHANGELOG.md`, then
  refresh `uv.lock` with `uv lock`. `--check` verifies the changelog has
  a section for the current version without writing anything.
- `fcitx5_qt_ref.txt` — pinned fcitx5-qt reference used by the Linux build.
- `pyinstaller_hooks/` — PyInstaller hook for matplotlib backends.

## Documentation and site

- `build_docs.py` — render `docs/*.md` into the flat site pages.
- `build_site_data.py` — generate search data and command tables for the site.
- `build_playground.py` — build the browser playground wheel.
- `build_og_and_favicons.py` — generate social images and favicons.
- `make_site_screenshots.py` — regenerate the editor screenshots, the
  compiled-example SVGs and the scaled app icon.
- `check_site.py` — validate the generated `site/` tree.
- `check_links.py` — check local Markdown links and anchors.
- `gen_toc.py` — regenerate or check the `docs/` tables of contents.
- `audit_i18n.py` — audit editor UI strings that bypass the i18n catalog
  (AST scan plus registry catalog coverage); exceptions live in the
  allowlist below.
- `audit_i18n_allowlist.json` — allowlist used by `audit_i18n.py`.

## Data and fixtures

- `gen_golden_typst.py` — regenerate the golden Typst snapshots from
  `examples/`, `tests/data`, `docs/` snippets and the curated corpus.
- `build_draw_previews.py` — build the `*draw` preview SVGs and manifest.
- `vendor_typst_packages.py` — download, SHA-256-verify, extract and prune
  the pinned Typst packages into `vendor/typst-packages/` (`--check`
  verifies the tree offline).

## Development and measurement

- `bench.py` — repeatable compiler, render, and editor measurements.
- `dev/fuzz_audit.py` — seeded manual fuzz audit for the parser and compiler.
  It is not wired into CI.
