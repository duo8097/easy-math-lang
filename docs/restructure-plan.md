# Repository restructure plan

Status: **approved and implemented on `refactor/restructure`.** This document
is kept as the design record of the Step 1 inventory and the Step 2 work. It
recorded the pre-restructure layout, the pain points, a complete path-reference
inventory, the target layout, the risks, and the PR split before any move.

Baseline commit: `d6e9ee7` (`perf: measured performance pass across compiler,
Typst, editor and LSP (#57)`). The pre-restructure commit is tagged
`pre-restructure` so the work can be reverted cleanly. `main` CI was green at
that commit (Tests, Build Installers on Windows and Linux, CodeQL, Pages).

## Golden rules used for this plan

1. **No behavior changes.** Generated Typst must stay byte-for-byte identical.
   Golden snapshots are not regenerated. Bugs found on the way are listed at the
   end, not fixed.
2. **No weakened, deleted, or skipped tests.** Test files may only move or have
   their imports updated. This is a hard constraint: many tests hard-code
   repository paths, so those paths are effectively frozen for this pass.
3. **`git mv` everywhere**, with moves and edits in separate commits whenever
   possible.
4. **One logical step per commit**, full suite green after every commit.
5. **Public surface stable.** CLI commands/flags, `ezmath`, entry points, file
   extensions, LSP entry point, `commands.toml`/mod format, and documented
   import paths stay available. If a public import path must move, the old path
   remains as a thin re-export shim with a deprecation note.
6. **Do not touch the performance work**: Typst compiler cache, compiler fast
   paths, LSP debounce/memoization, and the Windows NumPy preload ordering in
   `main()` before `start_io()`.

## How this inventory was produced

- `git ls-files`, `git grep`, `wc -l`.
- An AST import-graph script over `src/**/*.py` (absolute and relative imports,
  including `from . import x`).
- A Tarjan SCC pass over that graph to find import cycles.
- An AST duplicate-name pass and a repository-wide textual reference pass for
  top-level functions/classes (to distinguish live code from dead code).
- Manual reads of `.github/workflows/*.yml`, `pyproject.toml`,
  `scripts/build_binaries.py` (the PyInstaller flag source of truth),
  `installer/*`, `vercel.json`, `.lighthouserc.json`, docs, and tests.
- Searches for dynamic paths: `__file__`, `sys._MEIPASS`,
  `importlib.resources`, `importlib.import_module`, and string module names in
  config/TOML files.

---

## 1. Current layout

### 1.1 Top-level tree (2–3 levels)

```text
.
├── .github/                 CI workflows, issue/PR templates
│   └── workflows/           tests.yml, pages.yml, build-installers.yml
├── docs/                    user and maintainer Markdown (flat, 15 files)
├── examples/                runnable .ezmath samples and committed PDFs
├── icons/                   multi-size app icons used by packaging
├── installer/               Inno Setup, deb/rpm/Arch packaging scripts
├── scripts/                 build, release, docs, site, audit, bench tools
│   └── pyinstaller_hooks/   PyInstaller hook for matplotlib backends
├── site/                    GitHub Pages static site + generated docs/playground
│   ├── assets/              CSS, JS, images, data, playground wheel
│   ├── docs/                generated HTML from docs/*.md
│   └── i18n/                site translation catalogs
├── src/
│   ├── compiler/            .ezmath → Typst → PDF/PNG/SVG/HTML
│   ├── editor/              PySide6 desktop editor
│   ├── geometry/            *draw parser, solver, CeTZ codegen
│   ├── lsp/                 language server
│   └── typst_bundle/        vendored CeTZ/oxifmt locator (leaf package)
├── tests/                   pytest suite
│   └── data/                golden Typst manifest and baseline fixtures
├── vendor/                  vendored Typst packages (build/data critical)
├── build/, dist/, .build/   ignored build outputs (not tracked)
└── root files               packaging, docs entry points, language spec
```

### 1.2 Root files and their role

| Path | Purpose | Move? |
|---|---|---|
| `README.md` | User-facing landing page | No — pyproject `readme`, tests, installer docs |
| `CONTRIBUTING.md` | Contributor workflow, PR checklist | No — link checker and docs |
| `CHANGELOG.md` | Release history | No — `bump_version.py` and tests |
| `AGENTS.md` | Agent/contributor guide | No — repository convention |
| `CLAUDE.md` | One-line pointer to `AGENTS.md` | No — tool convention |
| `CODE_OF_CONDUCT.md`, `SECURITY.md`, `LICENSE` | GitHub/legal conventions | No |
| `THIRD_PARTY_LICENSES` | License bundle shipped by installers | No — packaging |
| `rule.txt` | Human-readable language specification | **No — hard-coded by `tests/test_aliases.py`, `tests/test_command_registry.py`, `tests/test_rule_sync.py`** |
| `pyproject.toml`, `uv.lock`, `.python-version` | Build, entry points, dependency lock | No — build-critical |
| `vercel.json`, `.lighthouserc.json` | Site deploy/Lighthouse config | No — build-critical |
| `icons/` | Multi-size `.ico`/`.icns`/PNG assets | No — `build_binaries.py`, installers, tests |
| `installer/` | Inno Setup, deb/rpm/Arch packaging | No — build-critical location |
| `vendor/` | Vendored Typst packages | No — package data, PyInstaller `--add-data` |
| `docs/`, `examples/`, `scripts/`, `tests/`, `site/`, `src/` | Code/data trees | Only internal changes proposed below |

The root is **not** actually cluttered: every tracked root file is a build,
GitHub, legal, or tooling convention. The only arguable clutter is
`CLAUDE.md`, and moving it would break the tool convention for no benefit.

### 1.3 `src/compiler/` modules

| Module | One-line purpose |
|---|---|
| `__init__.py` | Package marker and public re-exports |
| `__main__.py` | `python -m compiler input.ezmath` |
| `pipeline.py` | Line loop, per-line text phases, Typst generation, CLI |
| `state.py` | `CompileContext` per-run state |
| `comments.py` | `//` stripping with URL/math protection |
| `statements.py` | `*define(...)`, `<x> = ...`, friendly `let`/`var` normalization |
| `variables.py` | `<name>` substitution and undefined-variable errors |
| `calc.py` | Safe `calc(...)` AST evaluation |
| `safemath.py` | Shared function/constant whitelist for `calc` and `*plot` |
| `math_commands.py` | `*frac`, `*pow`, `*sum`, `*int`, `*cases`, `*det`, … |
| `inline_math.py` | `\ ... \` math mode → Typst `$...$` |
| `symbols.py` | ASCII/keyword → Unicode symbol tables |
| `tables.py` | `*table` / `*matrix` parsing and emission |
| `plots.py` | `*plot` → Matplotlib SVG → `#image(...)` |
| `text_commands.py` | Styling, page breaks, images |
| `escaping.py` | Typst escaping and math-block helpers |
| `diagnostics.py` | Diagnostics, context blocks, unknown-command hints |
| `source_map.py`, `source_links.py` | `.smap.json` sidecar and `eml-src://` PDF links |
| `typst_errors.py` | Map Typst failures back to `.ezmath` positions |
| `command_registry.py` | TOML command registry, built-in table, user mods |
| `commands.toml` | Default command table (package data) |
| `update.py` | `--check-update` release lookup |
| `updater.py` | Self-update download/verify/apply machinery |
| `README.md` | Package map and data-flow guide |

### 1.4 `src/geometry/` modules

| Module | One-line purpose |
|---|---|
| `__init__.py` | Package marker |
| `parsing.py` | Depth-aware `*draw(...)` parsing and orchestration |
| `commands.py` | Geometry command registration into the solver |
| `constructions.py` | Analytic point constructions (`midpoint`, `foot`, …) |
| `solver.py` | Constraint solver (deterministic gradient fit) |
| `codegen.py` | Typst/CeTZ code generation |
| `labels.py` | Automatic point-label placement |
| `vectors.py` | Vector and bounding-box helpers |
| `errors.py` | Geometry error/warning types |
| `README.md` | Package map and examples |

### 1.5 `src/lsp/` modules

| Module | One-line purpose |
|---|---|
| `__init__.py` | Package marker |
| `__main__.py` | `python -m lsp` stdio launcher |
| `server.py` | pygls JSON-RPC wiring; stdout is protocol-only |
| `analysis.py` | Document analysis, diagnostics, completion, hover, symbols |
| `builtins.py` | Completion/hover microcopy and cross-checks |
| `document.py` | In-memory URI → text + version store |
| `README.md` | Package map |

### 1.6 `src/editor/` modules

| Module | One-line purpose |
|---|---|
| `__init__.py` | Lazy Qt-free package entry points |
| `__main__.py` | `python -m editor` launcher |
| `app.py` | Qt application bootstrap |
| `main_window.py` | Menus, docks, file handling, LSP/preview wiring |
| `editor_widget.py` | Central text editor with line numbers |
| `syntax_highlighter.py` | Syntax highlighting |
| `theme.py` | Light/dark palette |
| `auto_pairs.py` | Bracket auto-closing rules |
| `command_palette.py` | Fuzzy command picker |
| `find_bar.py` | Find bar |
| `outline_panel.py`, `problems_panel.py` | Outline and diagnostics docks |
| `symbol_bar.py`, `symbol_dialog.py`, `symbol_registry.py` | Symbol palette and insertion math |
| `draw_catalog.py`, `draw_gallery.py`, `draw_template.py` | `*draw` gallery and template window |
| `preview.py`, `preview_panel.py`, `preview_links.py` | Headless preview, PDF panel, source links |
| `lsp_client.py`, `protocol.py`, `positions.py` | LSP process client, framing, UTF-16 positions |
| `paths.py` | Locate helper binaries across install types |
| `config.py`, `recent.py` | Settings and recent files |
| `i18n.py`, `qt_text.py`, `locales/*.json` | Translation catalog and Qt text translation |
| `icons.py`, `assets/icons/*.svg` | Icon registry and vendored Lucide icons |
| `help_dialogs.py`, `friendly_errors.py`, `update_ui.py` | Welcome/help, plain-language errors, update UI |
| `linux_ime.py` | fcitx5 IME support |
| `pdf_links.py` | PDF URI-link annotation parsing |
| `README.md` | Package map |

### 1.7 `src/typst_bundle/`

| Module | One-line purpose |
|---|---|
| `__init__.py` | Pinned package list, import line, source/frozen bundle locator |
| `README.md` | Offline `*draw` packaging notes |

### 1.8 Other trees

| Tree | Purpose |
|---|---|
| `tests/` | pytest suite; `conftest.py` adds `src/` to `sys.path`, provides offscreen Qt and isolated config |
| `tests/data/golden_typst/` | Golden Typst manifest and expected output |
| `scripts/` | Build, release, site, audit, benchmark, and fuzz tools |
| `docs/` | User and maintainer Markdown, rendered by `scripts/build_docs.py` |
| `examples/` | Runnable `.ezmath` documents and committed illustrative PDFs |
| `site/` | Static GitHub Pages site and generated docs/playground assets |
| `.github/workflows/` | `tests.yml`, `pages.yml`, `build-installers.yml` |
| `installer/` | Windows Inno Setup, Linux deb/rpm, Arch PKGBUILD, macOS shell helpers |
| `vendor/typst-packages/` | Byte-for-byte CeTZ 0.4.2 + oxifmt 1.0.0 sources |

---

## 2. Pain points

### 2.1 Oversized modules

Files at or above ~700 lines in `src/` (tests are listed for context only; they
are not restructure targets in this pass):

| Lines | File | Notes |
|---:|---|---|
| 2872 | `src/editor/main_window.py` | Qt hub class; section index at top |
| 2441 | `src/compiler/pipeline.py` | Line loop + phases + export + CLI; section index |
| 1620 | `src/compiler/updater.py` | Download/verify/install/apply; section index |
| 1318 | `src/lsp/analysis.py` | Masking + line loop + diagnostics + features; section index |
| 1260 | `src/compiler/math_commands.py` | Argument splitting + all math commands; section index |
| 968 | `src/editor/symbol_registry.py` | Data + source generation + validation |
| 790 | `src/compiler/command_registry.py` | TOML model + loader + validation |
| 767 | `src/editor/draw_catalog.py` | Gallery data + insertion math |
| 737 | `src/geometry/codegen.py` | CeTZ emission |
| 941 | `tests/test_geometry_features.py` | Test file (not a target) |
| 876 | `tests/test_update_helper.py` | Test file (not a target) |
| 814 | `tests/test_editor_gui.py` | Test file (not a target) |

Recommended split targets: `math_commands.py`, `lsp/analysis.py`,
`editor/symbol_registry.py`, and the pure helper sections of `pipeline.py`.
`updater.py` and `main_window.py` are **not** safe to split in this pass; see
§2.2 and §5.

### 2.2 Circular and tangled imports

Generated module graph (edges are imports from the named module to the listed
modules; relative imports are resolved):

```text
compiler: compiler -> compiler.pipeline.main
compiler.calc -> compiler.diagnostics.report, compiler.safemath.*,
  compiler.variables.*
compiler.command_registry -> compiler.diagnostics, compiler.math_commands
compiler.comments -> compiler.inline_math.find_unescaped,
  compiler.statements._normalize_friendly_statement
compiler.diagnostics -> compiler.command_registry.DEFAULT_REGISTRY,
  compiler.symbols.WORD_REPLACEMENTS
compiler.inline_math -> compiler.diagnostics.*, compiler.math_commands.*,
  compiler.symbols.replace_symbol_shortcuts, compiler.tables,
  compiler.text_commands.*
compiler.math_commands -> compiler.calc.apply_calc_in_string,
  compiler.command_registry.*, compiler.diagnostics.report,
  compiler.symbols.replace_symbol_shortcuts, compiler.tables,
  compiler.text_commands.*, compiler.variables.*
compiler.pipeline -> compiler.calc, compiler.command_registry,
  compiler.comments, compiler.diagnostics, compiler.escaping,
  compiler.inline_math, compiler.math_commands, compiler.plots,
  compiler.source_links, compiler.source_map, compiler.state,
  compiler.statements, compiler.symbols, compiler.tables,
  compiler.text_commands, compiler.typst_errors, compiler.update,
  compiler.updater, compiler.variables, geometry, typst_bundle
compiler.plots -> compiler.calc.evaluate_calc, compiler.safemath.*
compiler.safemath -> compiler.variables.*
compiler.source_map -> editor.positions.*          # layering smell
compiler.state -> compiler.command_registry.DEFAULT_REGISTRY
compiler.statements -> compiler.calc, compiler.diagnostics,
  compiler.variables
compiler.tables -> compiler.diagnostics, compiler.escaping
compiler.text_commands -> compiler.calc, compiler.diagnostics,
  compiler.math_commands.split_top_level_args, compiler.variables.*
compiler.typst_errors -> compiler.diagnostics
compiler.update -> compiler.updater
compiler.updater -> compiler.update.*
compiler.variables -> compiler.diagnostics.*

editor: editor.__main__ -> editor.app.main
editor.app -> compiler.update, editor.linux_ime, editor.main_window,
  editor.paths
editor.command_palette -> editor.i18n, editor.icons
editor.draw_catalog -> compiler.comments, editor.symbol_registry,
  geometry.commands, lsp.builtins          # editor -> lsp smell
editor.draw_gallery -> editor.draw_catalog, editor.i18n, editor.icons,
  editor.paths, editor.qt_text, editor.symbol_registry
editor.draw_template -> editor.command_palette, editor.draw_catalog,
  editor.draw_gallery, editor.i18n, editor.icons, editor.positions,
  editor.qt_text
editor.editor_widget -> editor.auto_pairs, editor.i18n, editor.positions,
  editor.qt_text, editor.syntax_highlighter, editor.theme
editor.find_bar -> editor.i18n, editor.icons, editor.qt_text
editor.friendly_errors -> compiler.diagnostics, editor.i18n
editor.help_dialogs -> compiler.update, editor.i18n, editor.icons
editor.i18n -> editor.paths
editor.icons -> editor.paths
editor.lsp_client -> editor.paths, editor.preview, editor.protocol
editor.main_window -> compiler.source_map, compiler.update, compiler.updater,
  editor.* (most UI modules)
editor.outline_panel -> editor.i18n, editor.icons
editor.preview -> compiler.pipeline, compiler.source_map
editor.preview_links -> compiler.source_links
editor.preview_panel -> compiler.source_links, editor.i18n, editor.icons,
  editor.pdf_links, editor.preview, editor.preview_links
editor.problems_panel -> editor.friendly_errors, editor.i18n, editor.icons,
  editor.positions
editor.qt_text -> editor.i18n, editor.icons
editor.recent -> editor.config
editor.symbol_bar -> editor.i18n, editor.symbol_registry
editor.symbol_dialog -> editor.i18n, editor.icons, editor.qt_text,
  editor.symbol_bar, editor.symbol_registry
editor.symbol_registry -> compiler.diagnostics, compiler.math_commands,
  compiler.symbols, editor.i18n, geometry.commands, lsp.builtins
editor.syntax_highlighter -> editor.theme
editor.update_ui -> compiler.update, compiler.updater, editor.i18n,
  editor.icons

geometry: geometry.codegen -> geometry.commands, geometry.errors,
  geometry.labels, geometry.vectors, typst_bundle
geometry.commands -> geometry.constructions, geometry.errors,
  geometry.vectors
geometry.constructions -> geometry.commands, geometry.errors,
  geometry.parsing, geometry.vectors
geometry.labels -> geometry.commands, geometry.vectors
geometry.parsing -> geometry.codegen, geometry.commands, geometry.errors,
  geometry.solver, typst_bundle
geometry.solver -> geometry.commands, geometry.errors, geometry.vectors
geometry.vectors -> (leaf)

lsp: lsp.__main__ -> lsp.server.main
lsp.analysis -> compiler.calc, compiler.command_registry, compiler.comments,
  compiler.diagnostics, compiler.escaping, compiler.math_commands,
  compiler.pipeline (private helpers), compiler.plots, compiler.state,
  compiler.statements, compiler.symbols, compiler.tables,
  compiler.variables, geometry.parsing, lsp.builtins
lsp.builtins -> compiler.command_registry, compiler.diagnostics,
  compiler.symbols, geometry.commands
lsp.server -> compiler.update, lsp.analysis, lsp.document

typst_bundle: (leaf)
```

Generated strongly connected components (cycles):

```text
compiler.calc <-> compiler.command_registry <-> compiler.diagnostics
  <-> compiler.math_commands <-> compiler.safemath <-> compiler.tables
  <-> compiler.text_commands <-> compiler.variables
compiler.update <-> compiler.updater
geometry.codegen <-> geometry.commands <-> geometry.constructions
  <-> geometry.labels <-> geometry.parsing <-> geometry.solver
```

Layering smells worth recording even when not fixed in this pass:

- `compiler.source_map` imports `editor.positions`: the compiler depends on the
  GUI package for UTF-16/code-point conversion.
- `lsp.analysis` imports private `compiler.pipeline._valid_doc_font_family` and
  `_valid_doc_font_size`.
- `editor.draw_catalog` and `editor.symbol_registry` import `lsp.builtins`, so
  the editor depends on the language server for docs tables.
- `compiler.diagnostics` ↔ `compiler.command_registry` and
  `compiler.update` ↔ `compiler.updater` are real two-way cycles.
- `geometry.parsing` is an orchestrator that imports codegen, commands, and
  solver, so the package has no clean bottom-up layering.

### 2.3 Duplicated helpers

Top-level names that exist in more than one module (same name, not necessarily
the same body):

| Name | Locations | Assessment |
|---|---|---|
| `_call_pattern` | `compiler/diagnostics.py`, `compiler/math_commands.py` | Both compile `*name(` matchers. Consolidation candidate; verify caching/identity expectations first. |
| `_coerce_int` | `editor/positions.py`, `lsp/server.py` | Small conversion helper; different domains. Leave unless a shared module is introduced. |
| `_cross2d` | `geometry/constructions.py`, `geometry/vectors.py` | Identical vector helper; move to `geometry/vectors.py` and re-export. |
| `_format_size` | `editor/update_ui.py`, `compiler/updater.py` | Human-readable byte sizes; different formatting details. Leave. |
| `_suggest_command` | `editor/friendly_errors.py`, `compiler/diagnostics.py` | Similar suggestion logic; editor version is presentation-only. Leave. |
| `icon_path` | `editor/paths.py`, `editor/icons.py` | Different meanings (resource path vs icon lookup). Rename candidate, not a merge. |
| `main` | `compiler/pipeline.py`, `lsp/server.py`, `editor/app.py` | Entry points by design. Leave. |

### 2.4 Misplaced files at the repo root

- `rule.txt` is a language specification but must stay at the root because
  `tests/test_aliases.py`, `tests/test_command_registry.py`, and
  `tests/test_rule_sync.py` read `../rule.txt` directly, and test assertions
  may not be changed in this pass.
- `CLAUDE.md` is a one-line pointer to `AGENTS.md`; it is a tool convention, not
  clutter worth moving.
- `THIRD_PARTY_LICENSES`, `vercel.json`, `.lighthouserc.json`, `icons/`,
  `installer/`, and `vendor/` are build/packaging inputs and must not move.
- `build/`, `dist/`, and `.build/` are ignored outputs; they are not tracked.

Conclusion: **no root-level file should move in this pass.** The root looks
busy because packaging and legal files are intentionally top-level.

### 2.5 Unclear names

| Name | Problem | Proposal |
|---|---|---|
| `compiler/update.py` vs `compiler/updater.py` | One is the check-update client, the other the self-update engine; the names are easy to confuse. | Document the split; rename only behind re-export shims in a later pass. Not moving now because `tests/test_version_sync.py` and `scripts/bump_version.py` hard-code `src/compiler/update.py`. |
| `editor/preview.py` vs `preview_panel.py` vs `preview_links.py` | Three preview modules with overlapping names. | Keep; docstrings already distinguish headless logic, widget, and URL helpers. |
| `geometry/parsing.py` | Name suggests parsing, but it orchestrates parse → solve → codegen. | Keep for compatibility; document as the `*draw` entry point. |
| `compiler/pipeline.py` | Contains CLI, line loop, export, and cleanup. | Split pure sections into `compiler/pipeline_parts/`; keep the public module as the facade. |
| `editor/positions.py` | Shared by compiler and editor, but lives in the editor package. | Optional move to a neutral `common/` package with an `editor.positions` shim (PR 3). |

### 2.6 Dead code (verified by repository-wide reference search)

These top-level definitions had exactly one textual occurrence in the tracked
repository at the baseline: the definition itself. They were removed on
`refactor/restructure`, each in its own commit after a fresh `git grep`,
`getattr`/string-reference check, and full test run. Where removing one left a
private helper or constant unused (`_split_raw`, `MATRIX_NAMES`,
`PREVIEW_SMAP_NAME`), that orphan went with it in the same commit.

| Definition | Evidence |
|---|---|
| `editor/preview.py:preview_smap_path` | `git grep -n '\bpreview_smap_path\b'` → definition only |
| `editor/theme.py:available_themes` | definition only |
| `geometry/vectors.py:_bounding_box` | definition only |
| `compiler/comments.py:_math_ranges` | definition only |
| `compiler/inline_math.py:mask_escaped` | definition only |
| `compiler/inline_math.py:unmask_escaped` | definition only |
| `compiler/inline_math.py:split_first_pair` | definition only |
| `compiler/tables.py:is_matrix_call` | definition only |
| `compiler/updater.py:_writable_parent` | definition only |
| `compiler/updater.py:manual_commands_for` | definition only; not in `__all__`, docs, tests, or string/`getattr` lookups |

No dead **modules** were found: every module under `src/` is imported by at
least one other module, test, script, or documented entry point.

### 2.7 Stale scripts and generated artifacts

- `scripts/fuzz_audit.py` has **zero** references outside itself. It is a manual,
  seeded fuzz tool, not dead code, but it is not wired into CI or docs. Proposal:
  move to `scripts/dev/fuzz_audit.py` and mention it in a new `scripts/README.md`.
- `site/assets/playground/easy_math_lang-8.0.1-py3-none-any.whl` is a committed
  generated wheel while `pyproject.toml` is `8.0.2`. `scripts/build_playground.py`
  rebuilds it during Pages deployment, so this is a stale committed artifact,
  not a source of truth. Recorded as a smell; not changed here because it is a
  generated site asset and outside the restructure scope.
- All other scripts are referenced by a workflow, test, or doc and are alive.

---

## 3. Path-reference inventory

### 3.1 GitHub workflows

#### `.github/workflows/tests.yml`

- Trigger: every push and pull request.
- Environment: `QT_QPA_PLATFORM=offscreen`.
- Commands: `uv sync --frozen`; `uv run --frozen pytest tests/ --ignore=tests/test_packaged_build.py -q`.
- Paths: `tests/`, `tests/test_packaged_build.py`.
- No path filters, cache keys, or artifact paths.
- Implication: moving `tests/` or the ignored file requires updating this
  workflow; moving source modules is invisible to it as long as imports work.

#### `.github/workflows/pages.yml`

- Trigger paths: `site/**`, `docs/**`, `scripts/**`,
  `.github/workflows/pages.yml`.
- Commands and paths:
  - `scripts/build_playground.py`
  - `scripts/build_site_data.py`
  - `scripts/build_docs.py`
  - `scripts/build_og_and_favicons.py`
  - `scripts/check_site.py`
- Artifact path: `site`.
- Implication: moving any of those scripts or the `docs/` tree requires updating
  this workflow and the corresponding scripts.

#### `.github/workflows/build-installers.yml`

- Triggers: push, pull request, `workflow_dispatch`, nightly cron.
- Source paths referenced:
  - `scripts/check_tag_version.py`
  - `tests/`, `tests/test_packaged_build.py`, `tests/test_installer_script.py`
  - `scripts/build_binaries.py`
  - `scripts/package_macos.sh`, `scripts/smoke_macos.sh`
  - `scripts/fcitx5_qt_ref.txt`
  - `scripts/build_local.ps1`
  - `installer/build_linux.sh`, `installer/build_arch.sh`, `installer/setup.iss`
  - `examples/01-beginner/01-hello-math.ezmath` (smoke input copied to `/tmp/smoke/`)
  - `docs/troubleshooting.md` (error-message pointers)
  - `THIRD_PARTY_LICENSES` (RPM payload check)
  - `vendor/typst-packages/...` (inside the bundle; RPM payload check)
- Build/output paths (not source):
  - `dist/easy-math-lang/`, `dist/easy-math-lang/_internal/`
  - `dist/easy-math-lang/easy-math-lang`, `easy-math-lsp`, `easy-math-editor`
  - `dist/EasyMathLang-Debian-amd64.deb`, `dist/EasyMathLang-Fedora-amd64.rpm`
  - `installer/Output/EasyMathLang-Windows-x64-Setup.exe`
  - `linux-bundle-amd64.tar.zst`, `bundle/`, `release-files/`
  - `*.pkg.tar.zst`
- Cache keys: `uv.lock`; fcitx5-qt cache path under `${{ runner.temp }}`.
- Working directory: release-files for checksum/release steps.
- Implication: source paths in this list are frozen unless the workflow is
  updated in the same PR.

### 3.2 `pyproject.toml`

| Field | Value | Implication |
|---|---|---|
| `readme` | `README.md` | Root README path is public packaging surface |
| `[project.scripts]` | `easy-math-lang = compiler.pipeline:main`, `ezmath = compiler.pipeline:main`, `easy-math-lsp = lsp.server:main`, `easy-math-editor = editor.app:main` | These module paths are public entry points; keep them importable |
| `[tool.hatch.build.targets.wheel].packages` | `src/compiler`, `src/editor`, `src/geometry`, `src/lsp`, `src/typst_bundle` | New top-level packages must be added here |
| `[tool.hatch.build.targets.wheel.force-include]` | `vendor/typst-packages` → `typst_bundle/typst-packages` | Vendored data path is packaging-critical |
| `[tool.pytest.ini_options].addopts` | `-n auto --dist loadfile` | No path implications, but test parallelism is loadfile-based |
| `[dependency-groups].dev` | `pyinstaller`, `pytest`, `pytest-xdist` | No path implications |

No `ruff`, `mypy`, or other tool path configuration is present.

### 3.3 PyInstaller spec and hidden imports

There is **no tracked `.spec` file** and `.gitignore` ignores `*.spec`. The
spec is generated at build time by `scripts/build_binaries.py`:

- `--specpath build/entrypoints/<name>` (ignored build tree)
- Generated shims: `build/entrypoints/<name>/<name>_entry.py`
- `--workpath build`
- `--distpath build/dist-staging`
- `--additional-hooks-dir scripts/pyinstaller_hooks`
- Final assembly: `dist/easy-math-lang/`

Entry points (`ENTRIES`):

| Binary | Import line |
|---|---|
| `easy-math-lang` | `from compiler import main` |
| `easy-math-lsp` | `from lsp.server import main` |
| `easy-math-editor` | `from editor.app import main` |

Hidden imports (`EDITOR_HIDDEN`):

```text
editor.app
editor.editor_widget
editor.lsp_client
editor.main_window
editor.draw_gallery
editor.draw_template
editor.help_dialogs
editor.linux_ime
```

Additional hidden imports: `PySide6.QtPdf`, `PySide6.QtPdfWidgets`,
`PySide6.QtSvg` (unless `--full-pyside6`).

`--add-data` sources (build/data-critical):

| Source | Bundle destination |
|---|---|
| `src/editor/assets/draw_previews` | `editor/assets/draw_previews` |
| `src/editor/locales` | `editor/locales` |
| `src/editor/assets/icons` | `editor/assets/icons` |
| `src/editor/assets/ezmath-256.png` | `editor/assets` |
| `src/compiler/commands.toml` | `compiler` |
| `vendor/typst-packages` | `typst-packages` |
| CI/system fcitx5 plugin (optional) | `PySide6/Qt/plugins/platforminputcontexts` |

Icons: `icons/ezmath.ico` (Windows), `icons/ezmath.icns` (macOS editor).

Excluded modules: `pytest`, `numpy.tests`, `numpy.f2py`,
`matplotlib.tests`; GUI excludes `PySide6`, `PyQt6`, `PyQt5`, `PySide2`,
`tkinter` for CLI/LSP; LSP also excludes `typst` and `matplotlib`.

Implication: if a split introduces a module that PyInstaller cannot discover
from static imports (for example a module reached only through a string or a
lazy import table), it must be added to `EDITOR_HIDDEN` or imported statically.
The path-contract test will import every hidden import and every entry point.

### 3.4 Installer scripts

- `installer/build_linux.sh`:
  - reads `pyproject.toml` for the version;
  - expects `dist/easy-math-lang/{easy-math-lang,easy-math-lsp,easy-math-editor}`
    and `dist/easy-math-lang/_internal/`;
  - copies `installer/easy-math-editor.desktop`;
  - installs `icons/ezmath-<size>.png`;
  - installs `README.md` into `/usr/share/doc/easymath/`;
  - invokes `scripts/build_binaries.py`;
  - writes deb/rpm output under `dist/`.
- `installer/PKGBUILD`:
  - reads `pyproject.toml` version;
  - invokes `scripts/build_binaries.py`;
  - expects `dist/easy-math-lang/` and the three executables;
  - installs `installer/easy-math-editor.desktop`, `icons/ezmath-<size>.png`,
    `README.md`.
- `installer/build_arch.sh`: copies `installer/PKGBUILD` into a temp build tree
  and runs `makepkg`.
- `installer/setup.iss`: Windows Inno Setup; version injected from
  `pyproject.toml`; expects the shared `dist/easy-math-lang/` bundle and
  `icons/ezmath.ico`.
- `scripts/package_macos.sh`: stages `dist/easy-math-editor.app` and creates the
  DMG.
- `scripts/smoke_macos.sh`: runs `examples/01-beginner/01-hello-math.ezmath` through the staged
  binary and checks the vendored CeTZ package in the app bundle.

Implication: `installer/`, `icons/`, `vendor/`, `README.md`, and
`scripts/build_binaries.py` are build-critical and must not move in this pass.

### 3.5 Scripts and their path dependencies

| Script | Paths it reads/writes | Referenced by |
|---|---|---|
| `scripts/build_binaries.py` | `src/`, `vendor/typst-packages`, `icons/`, `build/`, `dist/`, `scripts/pyinstaller_hooks` | CI, installer scripts, tests |
| `scripts/build_local.ps1` | `scripts/build_binaries.py` | CI |
| `scripts/build_macos.sh` | `scripts/build_binaries.py`, `scripts/package_macos.sh` | docs |
| `scripts/package_macos.sh` | `dist/easy-math-editor.app` | CI, tests |
| `scripts/smoke_macos.sh` | `examples/01-beginner/01-hello-math.ezmath`, app bundle | CI, tests |
| `scripts/check_tag_version.py` | `pyproject.toml`, `src/`, `scripts/` | CI |
| `scripts/bump_version.py` | `pyproject.toml`, `src/compiler/update.py`, `installer/PKGBUILD`, `CHANGELOG.md` | docs, tests |
| `scripts/gen_toc.py` | `docs/` | tests, docs |
| `scripts/check_links.py` | `README.md`, `CONTRIBUTING.md`, `docs/*.md`, `src/*/README.md`, `scripts/gen_toc.py` | tests |
| `scripts/check_site.py` | `site/` | CI, tests |
| `scripts/build_docs.py` | `docs/*.md`, `site/docs`, `site/assets/data` | CI |
| `scripts/build_site_data.py` | `src/`, `site/assets/data` | CI |
| `scripts/build_playground.py` | `pyproject.toml`, `src/`, `.build/playground`, `site/assets/playground` | CI |
| `scripts/build_og_and_favicons.py` | `site/assets/img`, matplotlib fonts | CI |
| `scripts/make_site_screenshots.py` | `src/`, `examples/`, `icons/`, `site/assets/img` | docs |
| `scripts/build_draw_previews.py` | `src/editor/assets/draw_previews`, `src/` | `tests/conftest.py`, docs |
| `scripts/vendor_typst_packages.py` | `vendor/typst-packages`, `src/typst_bundle/__init__.py` | tests, docs |
| `scripts/gen_golden_typst.py` | `examples/`, `tests/data/`, `tests/data/golden_typst` | docs |
| `scripts/audit_i18n.py` | `src/editor/`, `scripts/audit_i18n_allowlist.json` | `tests/test_i18n.py`, docs |
| `scripts/bench.py` | `src/`, `examples/`, benchmark fixtures | docs |
| `scripts/dev/fuzz_audit.py` | `src/` | none |

### 3.6 Vercel, Lighthouse, and site

- `vercel.json`: `"outputDirectory": "site"`.
- `.lighthouserc.json`: `"staticDistDir": "site"`.
- `site/docs/*.html` and `site/assets/data/docs-search.json` are generated from
  `docs/*.md` by `scripts/build_docs.py`; they are committed and rebuilt in CI.
- `site/assets/playground/*.whl` and `wheel.json` are generated by
  `scripts/build_playground.py`.
- `site/assets/img/manifest.json` is generated by
  `scripts/make_site_screenshots.py` and checked by `scripts/check_site.py`.

Implication: moving `docs/` files changes generated site URLs unless
`build_docs.py` is updated to preserve the flat `<stem>.html` output. This plan
keeps docs flat.

### 3.7 Documentation references

Distinct repository paths referenced by `README.md`, `CONTRIBUTING.md`,
`AGENTS.md`, `SECURITY.md`, `docs/*.md`, `src/*/README.md`, and
`examples/README.md` (generated site HTML excluded):

```text
AGENTS.md, CHANGELOG.md, CONTRIBUTING.md, README.md, THIRD_PARTY_LICENSES,
pyproject.toml, rule.txt
docs/algebra.md, docs/architecture.md, docs/cheatsheet.md, docs/editor.md,
docs/export.md, docs/geometry.md, docs/getting-started.md, docs/glossary.md,
docs/installation.md, docs/lsp.md, docs/packaging.md,
docs/troubleshooting.md
examples/README.md, examples/01-beginner/01-hello-math.ezmath,
examples/03-advanced/01-constrained-draw.ezmath,
examples/03-advanced/02-construction-points.ezmath,
examples/03-advanced/04-proof-with-a-figure.ezmath
icons/ezmath.icns
installer/PKGBUILD, installer/build_arch.sh, installer/build_linux.sh,
installer/setup.iss
scripts/audit_i18n.py, scripts/audit_i18n_allowlist.json, scripts/bench.py,
scripts/build_binaries.py, scripts/build_draw_previews.py,
scripts/build_local.ps1, scripts/build_macos.sh, scripts/bump_version.py,
scripts/check_links.py, scripts/check_site.py, scripts/check_tag_version.py,
scripts/fcitx5_qt_ref.txt, scripts/gen_golden_typst.py, scripts/gen_toc.py,
scripts/make_site_screenshots.py, scripts/package_macos.sh,
scripts/vendor_typst_packages.py
site/assets/img/manifest.json, site/i18n/en.json, site/i18n/vi.json
src/compiler/{calc,comments,diagnostics,math_commands,pipeline,safemath,symbols,
update,updater}.py
src/editor/{config,editor_widget,help_dialogs,i18n,icons,lsp_client,
main_window,paths,preview_panel,symbol_registry,syntax_highlighter,update_ui}.py
src/editor/assets/draw_previews/*.svg, src/editor/assets/icons/,
src/editor/assets/icons/LICENSE, src/editor/locales/*.json
src/geometry/{codegen,commands,constructions,parsing,solver}.py
src/lsp/{analysis,builtins,document,server}.py
src/typst_bundle/__init__.py
tests/conftest.py, tests/data/golden_typst/manifest.json,
tests/test_compiler.py, tests/test_draw_catalog.py,
tests/test_editor_paths.py, tests/test_golden_typst.py, tests/test_i18n.py,
tests/test_install_detect.py, tests/test_installer_script.py,
tests/test_lazy_imports.py, tests/test_links.py,
tests/test_linux_build_script.py, tests/test_linux_ime_integration.py,
tests/test_linux_packaging.py, tests/test_lsp_analysis.py,
tests/test_lsp_server.py, tests/test_macos_packaging.py,
tests/test_packaged_build.py, tests/test_site.py, tests/test_typst_bundle.py
vendor/typst-packages/, vendor/typst-packages/preview/<name>/<version>/
```

### 3.8 Test-frozen paths (hard constraints)

These paths are read or asserted directly by tests that may not change their
assertions in this pass:

| Path | Test(s) |
|---|---|
| `rule.txt` | `test_aliases.py`, `test_command_registry.py`, `test_rule_sync.py` |
| `CHANGELOG.md`, `pyproject.toml` | `test_version_sync.py`, packaging tests |
| `docs/algebra.md`, `docs/cheatsheet.md` | `test_aliases.py` |
| `src/compiler/update.py` | `test_version_sync.py`, `test_bump_version.py` |
| `src/lsp/server.py`, `src/editor/app.py`, `src/editor/help_dialogs.py` | `test_version_sync.py` |
| `src/editor/assets/ezmath-256.png`, `icons/ezmath.*` | `test_app_icon.py` |
| `src/editor/assets/draw_previews/manifest.json` | `tests/conftest.py`, `test_draw_catalog.py` |
| `scripts/build_binaries.py` | `test_binary_builder.py`, `test_app_icon.py`, `test_icons.py`, packaging tests |
| `scripts/gen_toc.py` | `test_toc.py`, `test_links.py` |
| `scripts/check_links.py` | `test_links.py` |
| `scripts/check_site.py` | `test_site.py` |
| `scripts/audit_i18n.py` | `test_i18n.py` |
| `scripts/vendor_typst_packages.py` | `test_typst_bundle.py` |
| `scripts/build_draw_previews.py` | `tests/conftest.py` |
| `scripts/smoke_macos.sh`, `scripts/package_macos.sh` | `test_macos_packaging.py` |
| `installer/build_linux.sh`, `installer/PKGBUILD`, `installer/build_arch.sh`, `installer/setup.iss` | packaging tests |
| `examples/01-beginner/01-hello-math.ezmath` | `test_macos_packaging.py`, CI smoke steps |
| `tests/data/golden_typst/manifest.json` | `test_golden_typst.py` |

Implication: the safe restructure surface is **inside `src/`**, with old module
paths preserved as facades, plus new tests/docs. Root, docs, examples, scripts,
installer, icons, and vendor moves are largely blocked by test assertions and
build scripts.

### 3.9 Dynamic path and string-import resolution

| Mechanism | Location | Notes |
|---|---|---|
| `sys._MEIPASS` | `editor/paths.py`, `editor/linux_ime.py`, `compiler/command_registry.py`, `typst_bundle/__init__.py` | Frozen bundle layout; keep the `typst-packages`, `compiler/commands.toml`, and `editor/assets` destinations stable |
| `__file__` relative paths | `editor/paths.py`, `editor/i18n.py`, `editor/icons.py`, `editor/draw_gallery.py`, `typst_bundle/__init__.py`, `compiler/command_registry.py`, many scripts | Moving a module changes its `__file__` base; data lookups must be updated in the same commit |
| `importlib.resources.files` | `editor/paths.py` (`icon_path`) | Package-data lookup; new subpackages need their data included if they ship data |
| `importlib.import_module` | `editor/__init__.py` (`_LAZY` table) | Lazy Qt imports; keep names/attributes stable |
| String-based module names | `scripts/build_binaries.py` (`ENTRIES`, `EDITOR_HIDDEN`), `pyproject.toml` entry points | Any split must keep these importable or update the tables in the same commit |
| `sys.path` insertion | `tests/conftest.py`, many tests, scripts | Tests import from `src/`; keep package names stable |

---

## 4. Proposed target layout

### 4.1 Principles

1. **Keep every public import path working.** The original module stays as the
   facade (`math_commands.py`, `analysis.py`, `symbol_registry.py`,
   `pipeline.py`). Implementation moves into a new internal package.
2. **Split only modules whose tests do not monkeypatch module globals.** This
   rules out `updater.py` and `main_window.py` in this pass.
3. **Do not move build/data paths.** `installer/`, `icons/`, `vendor/`,
   `commands.toml`, `locales/`, `draw_previews/`, `scripts/build_binaries.py`,
   `scripts/pyinstaller_hooks/`, and the generated spec location stay put.
4. **Do not move test-frozen paths.** See §3.8.
5. **Prefer internal packages with explicit names** (`compiler/math/`,
   `lsp/analysis_parts/`, `editor/symbols/`, `compiler/pipeline_parts/`) over
   renaming public modules.

### 4.2 Target tree (changed parts only)

```text
src/
├── compiler/
│   ├── math_commands.py          # facade: re-exports the public names
│   ├── math/                     # NEW: split from math_commands.py
│   │   ├── __init__.py
│   │   ├── args.py               # split_top_level_args, comma handling
│   │   ├── core.py               # aliases, generic call engine, specs
│   │   ├── calculus.py           # *int, *oint, *diff, *pdiff
│   │   └── structures.py         # *cases, *det, *set, *align, *vec, *pow helpers
│   ├── pipeline.py               # facade: public API, typst handle, export
│   └── pipeline_parts/           # NEW: pure helpers split from pipeline.py
│       ├── __init__.py
│       ├── text.py               # *p segments, doc title/font, text helpers
│       └── blocks.py             # tables/plots/friendly blocks/draw parsing
├── lsp/
│   ├── analysis.py               # facade: re-exports the public names
│   └── analysis_parts/           # NEW: split from analysis.py
│       ├── __init__.py
│       ├── masking.py            # offset-preserving masking helpers
│       ├── diagnostics.py        # table/plot/draw diagnostics
│       ├── line_loop.py          # analyze_text line classification
│       └── features.py           # complete/hover/document_symbols
└── editor/
    ├── symbol_registry.py        # facade: re-exports the public names
    ├── symbols/                  # NEW: split from symbol_registry.py
    │   ├── __init__.py
    │   ├── model.py              # Symbol, SymbolField, categories
    │   ├── catalog.py            # curated symbol table
    │   ├── source.py             # build_source, insertion math
    │   └── validation.py         # validate_fields, grid helpers
    └── positions.py              # optional PR 3: re-export shim
```

Optional PR 3 neutral package (only if approved):

```text
src/
└── common/                       # NEW: Qt-free shared helpers
    ├── __init__.py
    └── positions.py              # moved from editor/positions.py
```

`editor/positions.py` would become a thin re-export shim, and
`compiler/source_map.py` would import `common.positions`. This removes the
compiler → editor dependency. It adds a top-level package, so
`pyproject.toml` must add `src/common` to the wheel packages.

### 4.3 Mapping table

| Old path | New path | Reason | PR |
|---|---|---|---|
| `src/compiler/math_commands.py` (implementation sections) | `src/compiler/math/{args,core,calculus,structures}.py`; `math_commands.py` stays as facade | 1260-line module; split by command family while keeping the import path | 2 |
| `src/lsp/analysis.py` (implementation sections) | `src/lsp/analysis_parts/{masking,diagnostics,line_loop,features}.py`; `analysis.py` stays as facade | 1318-line module; separate masking, diagnostics, line loop, features | 2 |
| `src/editor/symbol_registry.py` (implementation sections) | `src/editor/symbols/{model,catalog,source,validation}.py`; `symbol_registry.py` stays as facade | 968-line module; separate data from insertion/validation logic | 2 |
| `src/compiler/pipeline.py` (pure helper sections) | `src/compiler/pipeline_parts/{text,blocks}.py`; `pipeline.py` keeps `typst`, `_require_typst`, `compile_ezmath`, `_run_typst_export`, `main`, cleanup | 2441-line module; move only helpers that do not use patched globals | 2 |
| `scripts/fuzz_audit.py` | `scripts/dev/fuzz_audit.py` | Zero references; group manual dev tools | 1 |
| `src/editor/positions.py` | `src/common/positions.py` + `editor/positions.py` shim | Remove compiler → editor layering violation | 3 (optional) |
| Dead functions in §2.6 | removed | Provably unreferenced; each in its own commit | 3 (optional) |
| `docs/README.md` | new file | Curated docs index without changing public doc URLs | 1 |
| `scripts/README.md` | new file | Script index and grouping | 1 |
| `docs/restructure-plan.md` | this file | Step 1 audit record | 1 (this commit) |
| `tests/test_path_contract.py` | new file | CI safety net for paths and hidden imports | 1 |

### 4.4 Paths explicitly not moved (and why)

| Path | Why not |
|---|---|
| `rule.txt` | Test assertions read `../rule.txt`; cannot change tests |
| `README.md`, `CONTRIBUTING.md`, `CHANGELOG.md`, `AGENTS.md`, `CLAUDE.md` | Packaging, link checker, version sync, agent conventions |
| `docs/algebra.md`, `docs/cheatsheet.md` | `tests/test_aliases.py` reads them |
| Other `docs/*.md` | `build_docs.py` publishes flat `<stem>.html`; moving changes public URLs and requires link/TOC/build rewrites |
| `examples/*` | CI smoke tests and docs reference `examples/01-beginner/01-hello-math.ezmath`; `examples/README.md` is the index |
| `scripts/build_binaries.py` | PyInstaller flag source of truth; tests load it by path |
| `scripts/gen_toc.py`, `scripts/check_links.py`, `scripts/check_site.py`, `scripts/audit_i18n.py`, `scripts/vendor_typst_packages.py`, `scripts/build_draw_previews.py` | Tests load/run them by path |
| `scripts/smoke_macos.sh`, `scripts/package_macos.sh`, `scripts/build_local.ps1`, `scripts/build_macos.sh` | CI/installer entry points |
| `scripts/fcitx5_qt_ref.txt`, `scripts/pyinstaller_hooks/` | Build inputs |
| `installer/*` | Build-critical location; do not move |
| `icons/*` | Build inputs and tests |
| `vendor/typst-packages/*` | Vendored data, package data, PyInstaller `--add-data` |
| `src/compiler/commands.toml` | Package data and PyInstaller `--add-data` |
| `src/editor/assets/*`, `src/editor/locales/*` | Package data and PyInstaller `--add-data` |
| `src/compiler/update.py` | Test/version-bump path |
| `src/lsp/server.py`, `src/editor/app.py`, `src/editor/help_dialogs.py` | Version sync tests |
| `src/typst_bundle/__init__.py` | Leaf package with frozen bundle path logic |
| `tests/*` | Tests may only move or have imports updated; moving would break relative paths |

---

## 5. Risks per move

| Move | Packaging risk | PyInstaller risk | CI/docs risk | Mitigation |
|---|---|---|---|---|
| Split `math_commands.py` into `compiler/math/` | Low: same package, no new top-level package | Low: facade imports statically | Medium: many internal imports and tests import names from the facade | Keep facade re-exports; run golden + full suite; verify `MATH_ALIASES`, `math_call_specs`, `replace_vec_calls`, `space_out_bare_identifiers` imports |
| Split `lsp/analysis.py` into `lsp/analysis_parts/` | Low | Low | Medium: `server.py`, many tests import `lsp.analysis` | Facade re-exports; keep `analyze_text`, `complete`, `hover`, `document_symbols`, `_balanced_range` names |
| Split `editor/symbol_registry.py` into `editor/symbols/` | Low | Low: imported normally by editor modules | Medium: many tests import names from the facade | Facade re-exports; keep `build_source`, `get_symbol`, `list_symbols`, `validate_fields`, grid helpers |
| Split pure sections of `pipeline.py` | Low | Medium: `pipeline.typst` and `_typst_import_failed` are monkeypatched; keep them and their users in `pipeline.py` | High: golden output depends on phase order | Move only pure helpers; keep `compile_ezmath`, `_render_text_line` call chain, `_run_typst_export`, `main`; golden tests unchanged |
| Move `editor/positions.py` to `common/positions.py` | Medium: new wheel package | Low | Medium: public import path | Add `src/common` to pyproject packages; keep `editor/positions.py` shim; update `compiler/source_map.py` |
| Remove dead functions | Low | Low | Low | One commit each; include `git grep` proof; full suite |
| Move `scripts/fuzz_audit.py` | None | None | None | Update `scripts/README.md`; no references exist |
| Add `tests/test_path_contract.py` | None | None | Low | Test is read-only; must pass on untouched tree |
| Docs index / architecture updates | None | None | Medium: link/TOC checks | Run `check_links.py`, `gen_toc.py --check`, `pytest tests/test_links.py tests/test_toc.py` |

Special risk: **module-global monkeypatching**. Tests patch
`compiler.pipeline.typst`, `compiler.pipeline._typst_import_failed`,
`compiler.pipeline.vendored_packages_dir`, `compiler.update.get_latest_release`,
`compiler.updater.subprocess.Popen`, `compiler.updater.spawn_helper`,
`compiler.updater.stage_update_plan`, `compiler.updater.apply_update`,
`compiler.updater.run_self_update`, `editor.main_window.default_settings`, and
`editor.main_window.app_theme`. Any split that moves a function reading one of
these globals into another module would silently bypass the patch. This is why
`updater.py` and `main_window.py` are deferred.

---

## 6. Proposed PR split

The work is stacked: each PR targets the previous branch, not `main`, until the
previous one is reviewed and merged (or the branch is rebased). No PR is merged
by the agent.

### PR 1 — Safety net, docs index, and dev-script grouping (lowest risk)

Branch: `refactor/restructure` (this plan commit is the first commit).

Commits:

1. `docs: add restructure plan and repository inventory` (this document).
2. `test: add path contract for workflows, packaging, and hidden imports`
   - New `tests/test_path_contract.py`.
   - Asserts every source path in the curated workflow/spec/pyproject inventory
     exists.
   - Asserts every `ENTRIES` module and `EDITOR_HIDDEN` module can be imported.
   - Asserts data paths (`commands.toml`, locales, previews, icons, vendor)
     exist.
   - Runs on the untouched tree.
3. `docs: add docs and scripts indexes`
   - New `docs/README.md` (audience-grouped index; no file moves).
   - New `scripts/README.md` (build/release/site/dev grouping).
4. `chore: move manual fuzz script under scripts/dev`
   - `git mv scripts/fuzz_audit.py scripts/dev/fuzz_audit.py`.
   - Update `scripts/README.md`; no code references exist.
5. `docs: add internal changelog entry`

Checks: full suite, golden suite, `check_links.py`, `gen_toc.py --check`,
path-contract test. Push and wait for green CI (Tests, Build Installers,
CodeQL, Pages).

### PR 2 — Split oversized modules behind facades

Branch: `refactor/split-modules` off PR 1.

Commits (one module per commit, each with its own full-suite run):

1. `refactor(compiler): split math command families into compiler.math`
2. `refactor(lsp): split analysis helpers into lsp.analysis_parts`
3. `refactor(editor): split symbol registry data and insertion helpers`
4. `refactor(compiler): extract pure pipeline helpers into pipeline_parts`

Constraints:

- Original modules remain the import point and re-export every public name.
- Do not move `pipeline.typst`, `_typst_import_failed`, `_require_typst`,
  `_run_typst_export`, `compile_ezmath`, `_cleanup_build_artifacts`, or `main`.
- Do not touch `updater.py` or `main_window.py` in this PR.
- No golden snapshot regeneration.

Checks: full suite + golden + path contract after each commit; benchmark table
before/after; push and wait for green CI before PR 3.

### PR 3 — Optional layering move and dead-code removal

Branch: `refactor/layering-cleanup` off PR 2.

Commits:

1. `refactor(common): move positions to a shared Qt-free module` (only if
   approved; includes `editor/positions.py` shim and pyproject package update).
2. One commit per dead function from §2.6, each with `git grep` proof.
3. Optionally consolidate `_cross2d` into `geometry/vectors.py` and re-export.

Explicitly **not** in this PR:

- Moving `updater.py` or `main_window.py` (monkeypatch coupling).
- Broad `compiler/`, `geometry/`, or `editor/` package regrouping (high churn,
  low value, public import paths and tests).
- Moving docs/examples/scripts/installer/icons/vendor (test/build frozen).

Checks: full suite + golden + path contract; benchmark table; push and wait for
green CI.

### PR 4 — Docs, architecture, and housekeeping

Branch: `docs/architecture-refresh` off PR 3 (or off PR 2 if PR 3 is skipped).

- Update `docs/architecture.md` with the package map, data flow
  (`ezmath → compiler → Typst → render`), and "where to add a new command /
  symbol / draw primitive" using the new internal layout.
- Update `README.md`, `CONTRIBUTING.md`, `AGENTS.md`, and package READMEs for
  any new paths.
- Regenerate TOCs; run `check_links.py`.
- Add an `## [Unreleased]` CHANGELOG entry under "Changed (internal)".
- Include before/after benchmark table and CI links.

---

## 7. Baseline and verification plan (Step 2 onward)

Before any move:

1. Run the exact CI test command:
   `QT_QPA_PLATFORM=offscreen uv run --frozen pytest tests/ --ignore=tests/test_packaged_build.py -q`.
   Record pass/fail/skip counts and the known pre-existing fcitx5 ABI failure.
2. Run the golden suite explicitly (`tests/test_golden_typst.py`) and record it.
3. Run `python scripts/check_links.py` and
   `python scripts/gen_toc.py --check`.
4. Run `scripts/bench.py` and save the baseline table.
5. Add `tests/test_path_contract.py` and confirm it passes on the untouched
   tree.
6. Attempt the packaged smoke tests locally with
   `EASYMATH_RUN_BUILD_TESTS=1` if a frozen build can be produced; otherwise
   rely on CI's Build Installers jobs and record that locally it was skipped.

After every phase:

- Same full suite + golden + path contract.
- Update imports, docs links, PyInstaller `ENTRIES`/`EDITOR_HIDDEN`/`--add-data`
  references (not the spec location), pyproject package discovery, and CI path
  filters as needed.
- Push and wait for full CI green before stacking the next phase.

Final verification:

- Full suite and golden pass counts match the baseline.
- `scripts/bench.py` before/after shows no regression beyond noise; include the
  table in each PR.
- Packaged smoke tests green on Windows and Linux in CI.
- CLI, editor, and LSP start from a clean `uv run` and from the frozen build.

---

## 8. Bugs and smells noticed but intentionally not fixed

These are recorded for the PR descriptions. They are **not** fixed in this
restructure.

1. **(Addressed.)** `compiler/source_map.py` imported `editor.positions`, so the
   compiler depended on the GUI package. The helpers now live in
   `common/positions.py` and `editor/positions.py` is a compatibility shim.
2. `lsp/analysis.py` imports private `compiler.pipeline._valid_doc_font_family`
   and `_valid_doc_font_size`; private cross-package coupling.
3. `compiler.update` ↔ `compiler.updater` and
   `compiler.diagnostics` ↔ `compiler.command_registry` are import cycles.
   Splitting modules does not remove them; a dependency-inversion pass would.
4. `editor/draw_catalog.py` and `editor/symbol_registry.py` import
   `lsp.builtins`; editor depends on the language server for docs tables.
5. `scripts/dev/fuzz_audit.py` is unreferenced by CI/docs; it is a manual tool, not
   dead code.
6. `site/assets/playground/easy_math_lang-8.0.1-py3-none-any.whl` is stale
   relative to `pyproject.toml` `8.0.2`; it is regenerated during Pages builds.
7. `scripts/build_docs.py` only globs `docs/*.md`; a future docs subfolder
   layout would need recursive discovery while preserving flat site slugs.
8. `editor/main_window.py` and `compiler/updater.py` are too large, but their
   tests patch module globals; splitting them safely requires a test/refactor
   pass outside this no-behavior-change scope.

---

## 9. Approval checklist

Decisions recorded after approval: the work ships as **one PR** with the phases
below in ordered commits; `docs/` stays flat; `scripts/fuzz_audit.py` moved to
`scripts/dev/`; `compiler/updater.py` and `editor/main_window.py` stay intact;
the optional `common/positions.py` move is included; dead-function removals are
in scope.

- [x] Approve the PR split (PR 1 safety net/docs, PR 2 module splits, PR 3
      optional layering/dead code, PR 4 docs/housekeeping).
- [x] Approve keeping docs flat (add `docs/README.md` index only) to preserve
      public site URLs and test-frozen `docs/algebra.md` / `docs/cheatsheet.md`.
- [x] Approve keeping examples, scripts, installer, icons, and vendor paths
      unchanged, with only `scripts/fuzz_audit.py` moved under `scripts/dev/`.
- [x] Approve deferring `compiler/updater.py` and `editor/main_window.py` splits
      because of module-global monkeypatching in tests.
- [x] Decide whether PR 3 should include the optional `common/positions.py`
      move (new top-level package + `editor.positions` shim).
- [x] Decide whether dead-function removals are in scope for PR 3.
