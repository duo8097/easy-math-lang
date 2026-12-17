# Architecture (for contributors)

This page explains how easy-math-lang is put together, so you can find
your way around before touching code. End users should start with the
[Installation guide](installation.md) and [Writing math](algebra.md).

<!-- toc -->
- [The big picture](#the-big-picture)
- [The compiler (`src/compiler/`)](#the-compiler-srccompiler)
  - [Entry points](#entry-points)
  - [What one compile does](#what-one-compile-does)
  - [Module map](#module-map)
- [Geometry (`src/geometry/`)](#geometry-srcgeometry)
- [Language server (`src/lsp/`)](#language-server-srclsp)
- [Desktop editor (`src/editor/`)](#desktop-editor-srceditor)
- [Tests (`tests/`)](#tests-tests)
- [CI and releases (`.github/workflows/`)](#ci-and-releases-githubworkflows)
- [Where to change what](#where-to-change-what)
  - [The six packages in plain words](#the-six-packages-in-plain-words)
- [See also](#see-also)
<!-- /toc -->

New to the project? Read [Contributing](../CONTRIBUTING.md) first for
the setup steps — then come back here.

---

## The big picture

One `.ezmath` text file in, one PDF (or image/HTML/Typst file) out:

```
                      ┌──────────────────────────────────────────────┐
 doc.ezmath ─────────►│  compiler/pipeline.py                       │
                      │  strip comments → resolve <variables>       │
                      │  → expand *commands → escape → Typst text   │
                      │      ▲              ▲             ▲         │
                      │      │              │             │         │
                      │  geometry/       lsp/ reuses  symbols,      │
                      │  *draw blocks    the same     calc, tables… │
                      │  (solve + draw)  modules                    │
                      └──────────────┬───────────────────────────────┘
                                     │
                        doc.typ + doc.smap.json
                                     │
                               Typst (PyPI)
                                     │
                                     ▼
                     doc.pdf / .png / .svg / .html / .typ
```

Six packages under `src/` — all plain Python packages, imported as
`compiler.*`, `common.*`, `geometry.*`, `lsp.*`, `editor.*`,
`typst_bundle.*`:

| Package | What it does | Entry point |
|---|---|---|
| `src/compiler/` | `.ezmath` → Typst → PDF/images (the whole language) | `easy-math-lang` → `compiler.pipeline:main` |
| `src/geometry/` | `*draw` blocks: parse rules → solve positions → draw (CeTZ) | called by the compiler |
| `src/lsp/` | Language server: errors, completion, hover, outline | `easy-math-lsp` → `lsp.server:main` |
| `src/editor/` | Desktop editor (PySide6) | `easy-math-editor` → `editor.app:main` |
| `src/common/` | Qt-free helpers shared by the compiler, LSP and editor | imported as a library |
| `src/typst_bundle/` | Vendored Typst packages: pinned versions + `#import` line + bundle resolution | stdlib-only leaf; used by `geometry` and `compiler` |

The single most important rule: **there is exactly one parser.** The
language server and the editor's preview both drive the same compiler
modules — never fork the syntax into a second implementation.

---

## The compiler (`src/compiler/`)

### Entry points

- `main()` (`pipeline.py`) — the CLI: parses `--format/--ppi/-o/--strict/…`
  and calls:
- `compile_ezmath(input, output, …)` (`pipeline.py`) — the public API.
  The editor preview, the tests, and the CLI all call this. It is
  wrapped by `@_with_diag_count`, which counts `[Error]`/`[Warning]`
  writes (only at the start of a line, so echoed source lines in the
  new context blocks never count) and implements `--strict`.

### What one compile does

1. **Read + strip comments** — `comments.strip_comments` (protects
   URLs and `\ … \` math ranges from `//`).
2. **Line loop** (`compile_ezmath`) — every line is classified:
   fenced blocks, math-mode continuations, friendly statements
   (`let x = 5`), `*define(...)`, single-line and block `*draw(...)`,
   silent blocks `*( ...) `, assignments `<x> = ...`, `*doc_title` /
   `*doc_font` control lines, friendly blocks (`#` headings, lists) —
   and finally normal text.
3. **Per-line text pipeline** — `_render_text_line` runs a fixed
   sequence of phases on each ordinary line (each phase is one small
   module): `*p(...)` raw segments → `<variables>` → undefined check →
   defines → `calc()` → `\ … \` math pairs → `*det`/tables → `*plot` →
   styling/`*image` → math commands → unknown-command warnings
   → `*pi`/`*infinity` → merge math → subscripts → symbol shortcuts →
   multiplication symbol → escape to Typst.
4. **Typst generation** — adds `#set text/page/document`, joins lines,
   writes `doc.typ`, and records a **source map** (`doc.smap.json`) so
   the editor can jump from a PDF position back to your source line.
5. **Failure gates** — an unclosed block or a broken `*draw` stops the
   build before Typst runs (everything else only warns).
6. **Export** — `_run_typst_export()` passes the vendored Typst
   bundle as `package_path` (when present) and calls
   `typst.compile()` for
   PDF/PNG/SVG/HTML (or copies the `.typ` for `typ` exports), then
   intermediate files are cleaned up unless `--save-build-artifacts`.

### Module map

| Module | Responsibility |
|---|---|
| `pipeline.py` | The compile loop, per-line orchestration, Typst output, export and CLI. `compile_ezmath()` is the public entry point. |
| `pipeline_parts/text.py` | The pure per-line text phases (raw segments, tables, plots, doc controls, `*draw` expansion) split out of `pipeline.py`. Typst export and the CLI stay in `pipeline.py`. |
| `pipeline_parts/stages.py` | Compile stages split out of `compile_ezmath`: path/format resolution, `*use` mod loading, Typst document assembly, source-map writing and build-problem reporting. |
| `pipeline_parts/line_loop.py` | `LineLoopState` / `OutputCollector` plus the ordered per-line handlers (`LINE_HANDLERS`) of the `compile_ezmath` loop. Order is behavior. |
| `state.py` | `CompileContext` — per-run state (variables, defines, doc title/font, plot counters, original source lines for diagnostics) |
| `comments.py` | `//` stripping |
| `statements.py` | `*define(...)`, `<x> = ...`, `let x = 5` normalization |
| `variables.py` | `<name>` substitution + `undefined variable` errors |
| `calc.py` | Safe `calc(...)` evaluation (AST whitelist, no `eval`) |
| `safemath.py` | The shared function whitelist for `calc`/`*plot` |
| `math_commands.py` | Stable facade for `*frac`, `*pow`, `*sum`, `*int`, `*diff`, `*cases`, `*set`, `*align`, `*det`, … + argument splitting |
| `math/` | Math command families (`powers`, `calculus`, `structures`) plus shared rendering and orchestration helpers; `math_commands.py` re-exports them. |
| `inline_math.py` | `\ … \` math mode → Typst `$…$` |
| `symbols.py` | ASCII → Unicode tables (`->` → →, `*alpha` → α) |
| `tables.py` | `*table` / `*matrix` parsing and emission |
| `plots.py` | `*plot` → Matplotlib SVG → `#image(...)` |
| `text_commands.py` | `*bold/*italic/*underline`, `*newpage`, `*image` |
| `escaping.py` | Escaping text so it is safe in Typst |
| `diagnostics.py` | Unknown-command warnings, "did you mean …?", and the `report()` helper that prints every diagnostic with a Python-style context block (file/line/column, the real source line and a caret) |
| `source_map.py`, `source_links.py` | `.smap.json` sidecar + `eml-src://` PDF click-back links |
| `update.py` | `--check-update` GitHub release lookup |

`math_commands.py` and `pipeline.py` stay the public entry points and
re-export their implementations, so the two biggest modules no longer
hold all the code: `math/` groups command families and `pipeline_parts/`
holds the compile stages and pure per-line phases.

---

## Geometry (`src/geometry/`)

`*draw(...)` blocks go through three stages:

1. **Parse** — `parsing.parse_draw_block` splits the block into
   `(command, args, annotation)` triples.
2. **Solve** — `commands._process_command` turns each command into
   points/constraints on a `GeometrySolver`; `solver.solve()` is a
   hand-rolled gradient-descent fit (NumPy only, deterministic — same
   input always gives the same figure).
3. **Codegen** — `codegen.generate_typst` emits a CeTZ canvas
   (`#import "@preview/cetz:0.4.2"`, built from the pinned constant in
   `src/typst_bundle`), embedding errors as comments so
   the rest of the document still builds. CeTZ ships inside the repo
   and the packaged builds (`vendor/typst-packages/`, passed to Typst as
   `package_path`), so `*draw` works fully offline — see
   [packaging.md](packaging.md#vendored-typst-packages-offline-draw).

Failures print `[GeometryError] …` to stderr; a hard failure is
signalled back to the compiler by an `// [Error]` placeholder, which
fails the build before Typst runs.

---

## Language server (`src/lsp/`)

- `server.py` — pygls wiring over stdio (JSON-RPC on stdin/stdout;
  **logs must go to stderr** or editors disconnect).
- `analysis.py` — the stable public entry point: `analyze_text()` walks
  the document mirroring the compiler's line classification and **reuses**
  compiler modules (`comments`, `statements`, `variables`, `calc`,
  `diagnostics`, `tables`, `geometry.parsing`) instead of parsing a
  second time. Also `complete()`, `hover()`, `document_symbols()`. The
  implementation is split into `analysis_parts/` (masking, diagnostics,
  the line loop and the request features) and re-exported here.
- `builtins.py` — completion/hover microcopy; its `_CROSS_CHECK`
  asserts the LSP's command tables stay in sync with the compiler's
  (`diagnostics.KNOWN_COMMANDS`, geometry's command list) and logs a
  warning on drift.

If you add a command to the compiler, this is where completion text
goes too.

---

## Desktop editor (`src/editor/`)

`main_window.py` (≈1900 lines) is the hub; its section banners
(`# LSP lifecycle`, `# Navigation…`, `# Completion + hover`,
`# File operations`, `# Build…`, `# Wiring…`, `# Live preview…`) mark
the table of contents — a fuller map sits in its module docstring.

Three ways the editor talks to the rest of the system:

| Feature | How it runs |
|---|---|
| **Build → Compile** (Ctrl+B) | *Out of process*: `QProcess` runs `easy-math-lang` (found by `paths.resolve_compiler_command`) |
| **Live preview + Export As…** | *In process*: a worker `QThread` calls `compiler.pipeline.compile_ezmath()` directly — works for unsaved documents, no helper needed |
| **Errors / completion / outline** | *Out of process*: `lsp_client.LspClient` runs `easy-math-lsp` over JSON-RPC |

Supporting modules worth knowing:

| Module | Responsibility |
|---|---|
| `paths.py` | Finds the helper binaries in every install type (env var → next to exe → `PATH` → `python -m`). **Stdlib-only** so it bundles cheaply — keep it that way. |
| `preview.py` | Qt-free in-process compile for preview/export (serializes with a lock) |
| `preview_panel.py` | PDF viewer dock, zoom, Ctrl+Click source links |
| `lsp_client.py` | Async LSP client over `QProcess` (state machine + watchdogs) |
| `symbol_registry.py` | Stable facade for the symbol palette catalogue (with a `_cross_check` against compiler specs); the implementation lives in `symbols/`. The `draw-gallery` symbol opens the geometry gallery |
| `draw_catalog.py` | Qt-free gallery data: one entry per geometry command (group, title, syntax from `GEOMETRY_DOCS`, example), enclosing `*draw` block detection, insertion math, and the template palette helpers (`commands_in`, `symbol_for_command`) |
| `draw_gallery.py` | The non-modal `*draw` gallery dialog: cards, search + group filter, thumbnails rendered from `assets/draw_previews/<id>.svg` (`QSvgRenderer`, placeholder when missing). **Lazily imported** on first click — keep it out of editor startup |
| `draw_template.py` | The non-modal template window a gallery card's `Insert example…` opens: static SVG preview over the editable bare code to insert, plus a fuzzy palette of all geometry commands (in-code ones pinned bold first; parameter-dialog picks land in the code area). **Lazily imported** with the gallery |
| `theme.py`, `editor_widget.py`, `syntax_highlighter.py` | Colors, text area, highlighting |
| `problems_panel.py`, `outline_panel.py`, `command_palette.py`, `find_bar.py` | The panels and pickers |
| `protocol.py`, `pdf_links.py` | Qt-free helpers: LSP framing, PDF link parsing — all unit-testable without a GUI |
| `symbols/` | Symbol data, grid helpers, source generation and validation split out of `symbol_registry.py` |

Position conversion (UTF-16 ↔ code points) lives in `common/positions.py`;
`editor/positions.py` is a compatibility re-export.

---

## Tests (`tests/`)

- `tests/conftest.py` puts `src/` on `sys.path`, provides an offscreen
  `qapp` fixture (GUI tests skip/headless cleanly), and redirects the
  editor's config file to a temp dir so tests never touch your real
  settings.
- The common pattern for compiler tests: write a temp `.ezmath` file,
  **stub** the Typst backend (`monkeypatch.setattr(pipeline, "typst", stub)`),
  call `compile_ezmath()`, then assert on the generated `.typ` text and
  captured stderr. See `tests/test_compiler.py`'s `compile_text` helper
  for the canonical shape.
- Geometry tests call `geometry.parse_draw_block(...)` directly; LSP
  tests call `lsp.analysis.analyze_text(...)`.
- `tests/test_packaged_build.py` is **opt-in** (needs `dist/` binaries
  and `EASYMATH_RUN_BUILD_TESTS=1`).
- `tests/test_lazy_imports.py` guards startup cost: NumPy, Typst and
  PySide6 must stay lazily imported where they already are.

Run everything with `uv run pytest tests/ -v`.

> The committed PDFs in `examples/` are illustrative output for users —
> tests do **not** diff against them.

---

## CI and releases (`.github/workflows/`)

| Workflow | Trigger | What it does |
|---|---|---|
| `tests.yml` | every push + PR | `uv sync --frozen`, then the full test suite on **ubuntu + windows** (Python 3.12, `QT_QPA_PLATFORM=offscreen`) |
| `build-installers.yml` | push (all branches except `nightly`), PR, nightly cron, tags, `workflow_call` | builds DMG / deb+rpm / Windows Inno Setup / Arch packages, re-runs tests as a gate, and on a `v*` tag matching the `pyproject.toml` version publishes a stable release |
| `nightly.yml` | push to `nightly`, manual dispatch | calls `build-installers.yml` and publishes its installers as a `nightly-*` pre-release (never "latest"; keeps the 5 newest) |
| `pages.yml` | push to `stable` (site/docs paths), manual dispatch | builds and deploys the GitHub Pages site |

`scripts/check_tag_version.py` fails the release if the tag and
`pyproject.toml` version disagree. Details: [Packaging and releases](packaging.md).

---

## Where to change what

The code splits into six packages under `src/`. Each main package has its
own `README.md` with a file-by-file map and a plain-language data-flow
diagram. Start here:

| I want to… | Start here |
|---|---|
| Add/change a math command (`*foo`) | `compiler/math/` (add a spec in `math/orchestrate.py::math_call_specs` or a dedicated `replace_*_calls` in the matching family), register the name in `diagnostics.KNOWN_COMMANDS`, then add tests + docs (`rule.txt`, `docs/algebra.md`, `lsp/builtins.py`) |
| Add a symbol (`*foo` → glyph, or `->` → →) | `compiler/symbols.py` (`SYMBOL_REPLACEMENTS` / `WORD_REPLACEMENTS`) — completion picks it up from `symbol_registry.py` / `lsp/builtins.py` |
| Change how lines are processed | `compiler/pipeline_parts/line_loop.py` (handler order in `LINE_HANDLERS`) and `compiler/pipeline_parts/text.py` (`_render_text_line` phases — keep the order, it is documented in the docstring) |
| Add a geometry command | `geometry/commands.py` (+ `KNOWN_GEOMETRY_COMMANDS`), codegen in `geometry/codegen.py` |
| Add/change a `*draw` gallery card (example, group, wording) | `editor/draw_catalog.py` (`_EXAMPLES` + specs) and `lsp/builtins.py` (`GEOMETRY_DOCS`), then re-render the thumbnails: `uv run python scripts/build_draw_previews.py` — the manifest hash mismatch fails `tests/test_draw_catalog.py` until you do |
| Fix an error message / add a hint | `compiler/diagnostics.py` (and the matching row in `docs/troubleshooting.md`) |
| Improve completion/hover | `lsp/builtins.py` text; behavior in `lsp/analysis_parts/features.py` |
| Add an editor feature | `editor/main_window.py` (wire it in `_create_menus`), keep new logic in its own Qt-light module |
| Change position conversion | `common/positions.py` (`editor/positions.py` re-exports it) |
| Change the language itself | The human-readable spec is `rule.txt` (also consumed by `lsp/builtins.py` for its help text) |

### The six packages in plain words

| Package | What it does |
|---------|--------------|
| `compiler/` | Reads your `.ezmath` text and turns it into Typst, then PDF/PNG/SVG/HTML. One parser — the language server and editor preview both use it. |
| `geometry/` | Solves `*draw(...)` constraints (points, distances, angles) and emits Typst/CeTZ drawing code. |
| `lsp/` | Language server: gives any editor error checking, autocompletion, hover, and outline for `.ezmath` files. Reuses the compiler. |
| `editor/` | Desktop app (PySide6): text editor, build button, live preview, Export As…, settings. |
| `common/` | Small Qt-free helpers shared by the other packages, such as UTF-16 ↔ code-point position conversion. |
| `typst_bundle/` | Vendored Typst packages (CeTZ) so `*draw` works offline with no download. |

---

## See also

- [Contributing](../CONTRIBUTING.md) — setup, workflow, PR checklist
- [Packaging and releases](packaging.md) — building installers
- [Language server](lsp.md) — how the LSP is used
- [Glossary](glossary.md) — plain-language definitions
