# easy-math-lang

**Write math like text. Get a clean PDF.**

easy-math-lang is a tiny language for teachers and students: type a
`.ezmath` file, run one command, and get a PDF with real fractions,
symbols, and diagrams.

## See it in action ✨

1. Save this as `hello.ezmath`:

   ```ezmath
   // Area of a rectangle

   <width>  = 5
   <height> = 3
   <area>   = calc(<width> * <height>)

   The rectangle is <width> cm wide and <height> cm tall.
   Its area is: <width> . <height> = <area> cm²
   ```

2. Open it in **Easy Math Editor**, or run `easy-math-lang hello.ezmath`.

   The editor finds its bundled compiler automatically. The terminal
   command is on your `PATH` only if the installer added it: on Windows,
   tick *Add compiler/LSP to PATH*; on macOS, run
   `/Applications/easy-math-editor.app/Contents/MacOS/easy-math-lang`.
   From source, use `uv run easy-math-lang hello.ezmath`.

3. Open `hello.pdf` next to your file. It says:

   > The rectangle is 5 cm wide and 3 cm tall.
   > Its area is: 5 . 3 = 15 cm²

That is the whole loop: one text file, one command, one PDF.

## Install

The installers need no Python. Download them from
[Releases](https://github.com/duo8097/easy-math-lang/releases).

**Windows 10+ (64-bit).** Download `EasyMathLang-Windows-x64-Setup.exe`
and run it.

**macOS 14+ (Apple Silicon, experimental).** Download
`EasyMathLang-macOS-arm64.dmg`, drag it to Applications, then right-click
→ Open on first launch. The app is ad-hoc signed, not notarized.

**Linux (x86_64).** Download `EasyMathLang-Debian-amd64.deb`,
`EasyMathLang-Fedora-amd64.rpm`, or the Arch
`easy-math-lang-git-*.pkg.tar.zst` package. The prebuilt packages need
glibc 2.39 or newer.

For fcitx5 input methods on Linux (Vietnamese, CJK), install `fcitx5-qt`
on Arch or `fcitx5-frontend-qt6` on Debian/Ubuntu when running from
source; the installers bundle a compatible plugin. See
[Desktop editor](docs/editor.md#linux-input-methods-vietnamese-etc).

To run from source you need Python 3.12+ and
[uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/duo8097/easy-math-lang
cd easy-math-lang
uv sync
uv run easy-math-lang hello.ezmath
```

Full per-OS steps: [Installation guide](docs/installation.md).

## Where next 🧭

- [Getting started](docs/getting-started.md) — your first document in five minutes.
- [Cheat sheet](docs/cheatsheet.md) — the commands you will use most.
- [Writing math](docs/algebra.md) — variables, formulas, symbols, and shortcuts.
- [Drawing geometry](docs/geometry.md) — triangles, circles, angles, and proofs.
- [Export](docs/export.md) — PDF, PNG, SVG, HTML, or Typst.
- [Interactive calculator](docs/repl.md) — `ezmath repl`, numeric and symbolic.
- [Desktop editor](docs/editor.md) — the graphical editor and its shortcuts.
- [Language server](docs/lsp.md) — autocompletion and error checking in your editor.
- [Troubleshooting and FAQ](docs/troubleshooting.md) — what each message means.
- [All documentation](docs/README.md) — the full map, including contributing and release notes.

## License

MIT. See [LICENSE](LICENSE) for the full text.

UI icons are from [Lucide](https://github.com/lucide-icons/lucide) (ISC, with
MIT for Feather-derived icons). See
[src/editor/assets/icons/LICENSE](src/editor/assets/icons/LICENSE) and
[THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES) for attribution.
