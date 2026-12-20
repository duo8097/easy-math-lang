# Contributing

Thanks for considering a contribution! This project is written for
teachers and students, but maintained in the open — fixes to docs,
tests, bugs and features are all welcome, and you do not need to be an
expert to help.

This page covers setup and workflow. For how the code is organized,
see [Architecture](docs/architecture.md).

AI coding agents: see [AGENTS.md](AGENTS.md).

---

## 1. Set up your machine

You need **Python 3.12+** and **[uv](https://docs.astral.sh/uv/)**
(the same two things as running from source — see the
[Installation guide](docs/installation.md#option-b--run-from-source-all-platforms)
for installers per OS).

```
git clone https://github.com/duo8097/easy-math-lang
cd easy-math-lang
uv sync
```

`uv sync` installs everything (compiler, editor, test runner — Typst
included). Sanity check:

```
uv run easy-math-lang examples/01-beginner/01-hello-math.ezmath    # writes the matching PDF beside it
uv run pytest tests/ -v                          # full test suite
uv run easy-math-editor                          # desktop editor (optional)
```

---

## Your first change

You do not need to understand the whole project to help. A one-line
documentation improvement is a good first pull request (PR). A PR is a
request for the project maintainers to review and merge your change.

1. On GitHub, open this repository and click **Fork**. This makes your own
   copy, so you can experiment safely.
2. Download your fork with `git clone`, then enter its folder with `cd`, as
   shown in the setup section above.
3. Create a branch with a short name, such as
   `git switch -c docs/clearer-install-step`. A branch is a separate line of
   work; it keeps your change apart from the long-lived `stable` and
   `nightly` branches.
4. Edit one sentence in a documentation file. For example, correct a typo in
   `docs/glossary.md`. Save the file, then run `uv run pytest tests/ -v` to
   check that the project still works.
5. Run `git add <file>`, `git commit -m "Docs: clarify install step"`, and
   `git push`. On your fork's GitHub page, click **Compare & pull request**,
   write a short description of what you changed, and click **Create pull
   request**. Maintainers can then review it and ask questions there.

---

## 2. Understand the ground rules

- **One parser.** The compiler (`src/compiler/`) is the single source
  of truth for the language. The language server and the editor's
  preview *reuse* it — never add a second place that interprets
  `.ezmath` syntax.
- **Failures stay friendly.** Builds prefer to warn and continue over
  crashing; a bad `*plot`, missing image, or broken `*draw` should
  never take down the whole document. Keep it that way, and make the
  message actionable (line number + what to do).
- **Keep startup cheap.** Heavy imports (NumPy, Typst, PySide6) are
  lazy on purpose; `tests/test_lazy_imports.py` enforces it. Modules
  marked *stdlib-only* (`common/positions.py` — re-exported by
  `editor/positions.py`, `editor/paths.py`, `editor/protocol.py`,
  `editor/pdf_links.py`) must not grow third-party imports — they bundle
  cheaply because of it.
- **The language spec is `rule.txt`.** It is the human-readable
  definition of the syntax (and `src/lsp/builtins.py` reads it for
  its help text). If you change the language, update it.

---

## 3. Make your change

Suggested flow:

```
git checkout -b fix/short-description
# ... edit, then:
uv run pytest tests/ -v
```

### Code style

There is no enforced formatter or linter — **match the file you are
in**. The house style is:

- Single quotes for strings, 4-space indent, `snake_case`.
- Every module opens with a one-line `"""docstring."""` saying what it
  does; big modules also carry a table-of-contents docstring (see
  `compiler/pipeline.py`, `compiler/pipeline_parts/text.py`,
  `editor/main_window.py`).
- Comment the **why**, not the what. Existing code is deliberately
  comment-heavy — rationale, gotchas, and "do not regress" notes are
  the norm.
- `# ─── Section name ───` banner comments separate areas of long
  files.
- If you add a command or symbol, register it everywhere it belongs:
  `compiler/diagnostics.py` (`KNOWN_COMMANDS`), the LSP tables
  (`src/lsp/builtins.py` cross-checks them), docs
  (`rule.txt`, `docs/algebra.md`), and ideally a row in
  `docs/cheatsheet.md`.

### Static checks

CI runs these in the fast `Quality` workflow (`.github/workflows/quality.yml`),
in parallel with the tests:

```
uv run ruff check .
uv run pyright
uv run bandit -c pyproject.toml -r src scripts -ll
```

`ruff format --check` is not enforced yet: most files predate the formatter,
so enabling it would mean one repo-wide reformat. Pyright currently checks
`src/` except the Qt editor (PySide6's stubs are incomplete for it), and
bandit blocks medium/high findings only. Coverage runs in the Linux test job:
`uv run pytest tests/ --cov=src` with a 77% branch-coverage ratchet from
`[tool.coverage.report]` in `pyproject.toml`.

### Tests

- Add tests next to the area you changed: `tests/test_<area>_<topic>.py`.
- Compiler tests usually stub the Typst backend and assert on the
  generated `.typ` text and stderr — copy the `compile_text` helper
  shape from `tests/test_compiler.py`.
- Keep GUI tests headless (the `qapp` fixture handles offscreen Qt);
  do not add tests that need a display.
- Packaged-binary tests are opt-in (`EASYMATH_RUN_BUILD_TESTS=1` plus
  a real `dist/` build) — you rarely need them.

### Docs

Docs live in `docs/` and are plain Markdown with a house style:
one `# H1` per file, `---` rules between sections, bare ``` fences
(no language tag), tables like `| a | b |` / `|---|---|`, and
`> **Tip:**` blockquotes for callouts. Match the neighboring text.

If your change affects users, update in the same PR:

| Change | Update |
|---|---|
| New/changed syntax | `rule.txt`, `docs/algebra.md`, `docs/cheatsheet.md` |
| New error message | `docs/troubleshooting.md` |
| New term | `docs/glossary.md` |
| Editor/LSP behavior | `docs/editor.md` / `docs/lsp.md` |
| Internal restructuring | `docs/architecture.md` |
| Anything user-visible | `CHANGELOG.md` (Unreleased section) |

Write changelog entries under `## [Unreleased]` in **every** PR that
changes user-visible behavior - not only in the release PR.
`scripts/bump_version.py` moves them into the dated release section at
release time.

- If your change edits headings in a long doc
  (`docs/algebra.md`, `docs/architecture.md`, `docs/cheatsheet.md`,
  `docs/editor.md`, `docs/geometry.md`, `docs/installation.md`,
  `docs/packaging.md`, `docs/troubleshooting.md`), regenerate its table
  of contents: after editing headings, run `python scripts/gen_toc.py`.
  CI runs `gen_toc.py --check` and fails when a table of contents is
  out of date.

Bug reports and feature requests use the templates in
`.github/ISSUE_TEMPLATE/` — they ask for exactly what maintainers need.

---

## 4. Before you open a PR

Checklist:

- [ ] `uv run pytest tests/ -v` passes (CI runs it on **ubuntu and
      windows**, Python 3.12, `tests/test_packaged_build.py` ignored).
- [ ] New behavior has tests; fixed bugs have a regression test.
- [ ] User-facing docs updated (table above).
- [ ] `CHANGELOG.md` updated: write entries under `## [Unreleased]`
      in every PR that changes user-visible behavior.
- [ ] No new runtime dependencies without prior discussion — this
      project is small on purpose (and frozen-binary size matters).
- [ ] Commit messages are short sentences describing the effect
      ("Fix subscript clash inside *matrix cells", not "update").

CI: `.github/workflows/tests.yml` runs the suite on every push and
pull request. Nightly installer pre-releases are published by
`nightly.yml`, which reuses `build-installers.yml` — see
[Packaging](docs/packaging.md).

---

## 5. Releasing

Releases are prepared on `nightly` and promoted to `stable` with one
script: `scripts/bump_version.py`.
It is the only supported way to bump the version — it keeps every copy
in sync (`pyproject.toml`, `uv.lock` via `uv lock`, the fallback
constants, the PKGBUILD placeholder, the bug-report template, and the
changelog files):

```
uv run python scripts/bump_version.py patch    # or major / minor / 7.1.0-rc.1
uv run python scripts/bump_version.py patch --dry-run   # preview the diff
```

The flow:

1. Add your changes to `CHANGELOG.md` under `## [Unreleased]` (and mirror
   nothing by hand — the script moves the section for you). Write
   changelog entries under `## [Unreleased]` in every PR, not just the
   release PR.
2. Run the bump command. Review the printed diff (`--dry-run` first if
   you like): it must touch exactly the release files it lists.
3. `bump_version.py --commit` makes one `chore(release): vX.Y.Z` commit
   with only the files it touched, or commit by hand.
4. Open the PR against `nightly`, get it reviewed and merged.
5. Open a PR `nightly` -> `stable` and merge it with **Create a merge
   commit** - never squash or rebase, which rewrite history and make the
   branches diverge.
6. On `stable`, tag the merge commit and push the tag:

   ```
   git tag -a vX.Y.Z -m "Easy Math Lang vX.Y.Z"
   git push origin vX.Y.Z
   ```

7. `build-installers.yml` publishes the GitHub Release from the tag
   (tag guard: `scripts/check_tag_version.py` fails the build when the
   tag and any synced location disagrees with `pyproject.toml`). The
   release body is the `CHANGELOG.md` section for the tag's version,
   extracted by `scripts/extract_changelog.py`; a missing or empty
   section fails the release job. Tags containing `-` (e.g.
   `v7.1.0-rc.1`) publish as prereleases.

After the release, if `nightly` is behind `stable`, back-merge `stable`
into `nightly` through a PR (merge commit) so the branches never diverge.
Check with `git log --oneline origin/nightly..origin/stable`.

The bump refuses a version that is not strictly greater than the
current one (pass `--force` to override, or when the changelog's
`[Unreleased]` is empty). It never pushes and never creates the tag —
those two steps are always yours. See `SECURITY.md` and
`docs/packaging.md` for how the release assets are published and how
the built-in update check finds them.

---

## 6. Reporting bugs

Open an issue on
[GitHub Issues](https://github.com/duo8097/easy-math-lang/issues)
with:

1. Your version: `easy-math-lang --version` (or `uv run easy-math-lang --version`).
2. Your OS.
3. The **smallest** `.ezmath` file that shows the problem.
4. The full message text (or screenshot) — including any
   `[Error]` / `[Warning]` lines.

Not sure whether it is a bug? Ask anyway — unclear errors are often
worth improving even when the behavior is "correct".

Security issues are **not** reported here — see the
[Security policy](SECURITY.md) for the private contact address.

By participating you agree to the [Code of Conduct](CODE_OF_CONDUCT.md).

---

## 7. Good first contributions

Never contributed to an open-source project before? These are sized
for a first PR:

- Fix a typo or unclear sentence in `docs/` (every doc has a
  "See also" section that links back — links are checkable by hand).
- Add a missing row to the [Cheat sheet](docs/cheatsheet.md) or
  [Glossary](docs/glossary.md) for something you had to look up.
- Add a `[Warning]`/`[Error]` example to
  [Troubleshooting](docs/troubleshooting.md) that you actually hit.
- Write a test for a command that has none (grep `tests/` for the
  command name first).
- Improve a "did you mean …?" hint in
  `compiler/diagnostics.py` — tiny change, very visible to users.

---

## See also

- [Architecture](docs/architecture.md) — how the pieces fit together
- [Packaging and releases](docs/packaging.md) — building installers
- [Language server](docs/lsp.md) — LSP development notes
