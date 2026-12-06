# Performance benchmarks

This page explains how to measure easy-math-lang's speed before and after
a change. Every performance claim in a pull request should come from the
commands below, not from intuition.

## Quick start

```sh
uv run python scripts/bench.py
```

The script prints a table with **median**, **minimum** and **maximum**
wall time for each metric and can save the full results:

```sh
uv run python scripts/bench.py --runs 9 --json perf.json
```

`--profile` also runs `cProfile` on the large translation and prints the
25 hottest functions. `--skip-editor` skips all offscreen Qt measurements
(preview latency and window construction), which is useful on machines
without a Qt platform plugin; CI sets `QT_QPA_PLATFORM=offscreen`.

## What is measured

| Group | Metric | How |
|---|---|---|
| Translation | `translation.small/medium/large/draw` | `compile_ezmath()` with the Typst backend stubbed, so only `.ezmath` → `.typ` is timed |
| Render | `render.<case>_pdf`, `render.<case>_svg` | An already-generated `.typ` compiled by Typst, separately from translation |
| End to end | `end_to_end` | Real `compile_ezmath()` including Typst, using a unique source per run so a content cache cannot hide work |
| Startup | `import_cli`, `import_lsp`, `import_editor` | Fresh `python -c "import …"` subprocesses |
| Startup | `editor_construct` | Offscreen `QApplication` + `MainWindow` construction |
| Editor | `editor_preview` | Offscreen keystroke → live-preview render finished, including the debounce |
| Memory | `peak_rss_large_mb` | Peak RSS (Linux/macOS) or peak working set (Windows) of a fresh process translating the large document |

Peak RSS is sampled before the in-process measurements start: on Linux a
forked child inherits the parent's `ru_maxrss` high-water mark, so loading
Typst or Qt first would attribute that memory to the translation process.
The child normalizes each platform's unit itself: KiB on Linux, bytes on
macOS, and `GetProcessMemoryInfo`'s byte count on Windows.

Cold-import offenders are also collected with `python -X importtime` and
saved under the `importtime` key in the JSON output.

## Interpreting results

Use the **median** for the headline number and check **minimum** to see
the best case. Compare before/after runs on the same machine and the same
checkout state (no background builds, no other heavy processes). A change
under roughly 5% is noise-level for this script; do not claim it as a win
unless repeated runs agree.

## Guardrail: golden Typst output

`tests/test_golden_typst.py` compiles every example, every checked-in
`.ezmath` test input, every compilable documentation snippet, and a
curated syntax corpus, then compares the generated `.typ` byte-for-byte
with `tests/data/golden_typst/manifest.json`. Run it after every
performance change:

```sh
QT_QPA_PLATFORM=offscreen uv run --frozen pytest tests/test_golden_typst.py -q
```

Regenerate the manifest only after an intentional compiler-output change:

```sh
uv run python scripts/gen_golden_typst.py
```

The manifest stores the source text too, so later documentation edits do
not silently change the reference snapshots.

## Typst timings

The PyPI `typst` package does not expose Typst's CLI `--timings` output.
Use the script's separate render metrics, plus `cProfile` for the Python
side. If a native `typst` binary is installed, compare a generated `.typ`
with:

```sh
typst compile --timings out.typ out.pdf
```

## Full test suite

Performance work must keep the normal suite green:

```sh
QT_QPA_PLATFORM=offscreen uv run --frozen pytest tests/ --ignore=tests/test_packaged_build.py -q
```
