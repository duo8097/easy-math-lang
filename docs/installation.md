# Installation Guide

This guide will walk you through everything you need to install,
even if you have never set up a programming tool before.

<!-- toc -->
- [Option A — Windows installer (easiest)](#option-a--windows-installer-easiest)
- [Option A2 — macOS disk image (easiest)](#option-a2--macos-disk-image-easiest)
- [Option A3 — Linux packages (easiest)](#option-a3--linux-packages-easiest)
- [Option A4 — Arch package](#option-a4--arch-package)
- [Option B — Run from source (all platforms)](#option-b--run-from-source-all-platforms)
- [What you need to install](#what-you-need-to-install)
- [Step 1 — Install Python](#step-1--install-python)
  - [Windows](#windows)
  - [macOS](#macos)
  - [Linux](#linux)
- [Step 2 — Install uv](#step-2--install-uv)
- [Step 3 — Download easy-math-lang](#step-3--download-easy-math-lang)
- [Step 4 — Install the project dependencies](#step-4--install-the-project-dependencies)
- [You're ready!](#youre-ready)
- [Updating later](#updating-later)
- [Nightly builds](#nightly-builds)
- [Something went wrong?](#something-went-wrong)
<!-- /toc -->

> **On Windows?** The fastest way is the ready-made installer —
> see [Option A](#option-a--windows-installer-easiest) below.
> No Python needed (Windows 10 version 1809 / build 17763 or newer,
> 64-bit).
>
> **On macOS?** Download the `.dmg` from the latest stable
> release on the
> [Releases page](https://github.com/duo8097/easy-math-lang/releases) —
> see [Option A2](#option-a2--macos-disk-image-easiest) below.
> No Python needed (Apple Silicon only, M1 or newer, and requires
> macOS 14 (Sonoma) or newer; does not run on Intel Macs).
>
> **On Linux?** Download the `.deb` (Debian/Ubuntu) or `.rpm`
> (Fedora/RHEL/openSUSE) from the latest stable release on the
> [Releases page](https://github.com/duo8097/easy-math-lang/releases) —
> see [Option A3](#option-a3--linux-packages-easiest) below.
> No Python needed (x86_64, glibc 2.39 or newer — the packages are built
> on Ubuntu 24.04 and will not run on older distros).
>
> **Nightly builds** are pre-releases built from the `nightly` branch
> (see [Nightly builds](#nightly-builds)) — stable releases are
> recommended for normal use.

---

## Option A — Windows installer (easiest)

Requires **Windows 10 version 1809 (build 17763) or newer, 64-bit**
(the installer refuses to run on older systems).

1. Download `EasyMathLang-Windows-x64-Setup.exe` from the latest stable release on the
   [GitHub Releases page](https://github.com/duo8097/easy-math-lang/releases)
   (or a nightly pre-release from the Releases page).
2. Run it and follow the steps. Three options are offered:
   - *Create a desktop shortcut* (off by default).
   - *Add compiler/LSP to PATH* (off by default) — tick this only if you
     want to run `easy-math-lang` from a terminal. It appends to your
     **user** PATH (`HKCU\Environment`), so no extra permissions are needed
     for that step.
   - *Symbolic engine (SymPy)* (off by default) — adds symbolic
     evaluation (`diff`, `integrate`, `solve`, ...) to `ezmath repl`
     for about 17 MB on disk. Numeric evaluation works without it.
3. Launch **Easy Math Editor** from the Start Menu.

No further setup is needed: the editor finds its helper programs
(`easy-math-lsp`, `easy-math-lang`) next to itself automatically —
see [Desktop editor](editor.md#under-the-hood-helper-programs). The
editor and the helpers all install into one folder,
`C:\Program Files\EasyMathLang\bin\`, which also holds the single
shared library directory `_internal\` (installed as
`bin\_internal\`) and, when selected, the symbolic add-on
(`bin\symbolic\`). The executables load their runtime from
`bin\_internal\`; keep that folder next to the `.exe` files.

---

## Option A2 — macOS disk image (easiest)

Apple Silicon only (M1 or newer); requires macOS 14 (Sonoma) or newer;
does not run on Intel Macs or on macOS 13 (Ventura).

1. Download `EasyMathLang-macOS-arm64.dmg` from the latest stable release
   on the [GitHub Releases page](https://github.com/duo8097/easy-math-lang/releases)
   (or a nightly pre-release from the Releases page).
2. Open the `.dmg` and drag `easy-math-editor.app` to `Applications`
   (a shortcut to `Applications` is included in the image for this).
   The disk image contains:
   ```
   easy-math-editor.app   (helpers live inside the bundle:
                           Contents/MacOS/easy-math-lang, …)
   README.txt
   ```
3. Run the app from `Applications`.
   The app is ad-hoc signed, **not notarized**, so Gatekeeper will block
   a plain double-click on first launch. Either:
   - right-click `easy-math-editor.app` → **Open**, then **Open** again
     in the dialog; or
   - remove the quarantine flag yourself:
     `xattr -dr com.apple.quarantine /Applications/easy-math-editor.app`
   After the first launch it opens normally.
4. Optional terminal use — the helpers live inside the app bundle:
   ```
   BIN="/Applications/easy-math-editor.app/Contents/MacOS"
   "$BIN/easy-math-lang" doc.ezmath
   ```
   or add it to `PATH` (`export PATH="$BIN:$PATH"`), then
   `easy-math-lang doc.ezmath` (PDF) or
   `easy-math-lang doc.ezmath out.png --format png` (image).
   See [Export](export.md).

No further setup is needed: the editor finds the bundled helpers
automatically, even when nothing was added to `PATH`.

---

## Option A3 — Linux packages (easiest)

x86_64 only. glibc **2.39 or newer** is required (the packages are
built on Ubuntu 24.04); Ubuntu ≤ 22.04, Debian ≤ 11 or RHEL 8 will
not run them.

1. Download `EasyMathLang-Debian-amd64.deb` (Debian, Ubuntu, Mint and
   derivatives) or `EasyMathLang-Fedora-amd64.rpm` (Fedora, RHEL,
   openSUSE and derivatives) from the latest
   stable release on the
   [GitHub Releases page](https://github.com/duo8097/easy-math-lang/releases)
   (or a nightly pre-release from the Releases page).
2. Install it:
   ```
   sudo dpkg -i EasyMathLang-Debian-amd64.deb       # Debian/Ubuntu/Mint
   ```
   ```
   sudo rpm -i EasyMathLang-Fedora-amd64.rpm        # Fedora/RHEL/openSUSE
   ```
   (On Debian/Ubuntu, if `dpkg` complains about missing dependencies,
   run `sudo apt-get install -f` afterwards.)
3. Launch **Easy Math Editor** from your applications menu, or run
   `easy-math-lang doc.ezmath` in a terminal.

No further setup is needed: the programs install to the standard
locations (`/usr/bin`, `/usr/lib/easy-math-lang`), so the editor
finds its helper programs automatically.

---

## Option A4 — Arch package

x86_64 only, glibc 2.39 or newer (Arch is a rolling release and
satisfies this by default).

1. Download `easy-math-lang-git-<version>-<rel>-x86_64.pkg.tar.zst` from
   the latest stable release on the
   [GitHub Releases page](https://github.com/duo8097/easy-math-lang/releases)
   (or a nightly pre-release from the Releases page).
2. Install it:
   ```
   sudo pacman -U easy-math-lang-git-<version>-<rel>-x86_64.pkg.tar.zst
   ```
3. Launch **Easy Math Editor** from your applications menu, or run
   `easy-math-lang doc.ezmath` in a terminal.

The package installs the same layout as the Debian/Fedora packages
(`/usr/bin`, `/usr/lib/easy-math-lang`), so the editor finds its helper
programs automatically. See [Packaging and releases](packaging.md) for
how it is built.

---

## Option B — Run from source (all platforms)

## What you need to install

You need **Python 3.12+** and **uv** before you start:

| What | Version | Why you need it |
|---|---|---|
| **Python** | ≥ 3.12 (see `requires-python` in `pyproject.toml`) | Runs the compiler |
| **uv** | Latest | Manages Python packages (think of it like an app store for Python) |

The rest comes with `uv sync` — you do **not** install these separately:

| What | Version | Why you need it |
|---|---|---|
| **NumPy** | ≥ 2.5.3 | Geometry constraint solver |
| **Typst** | ≥ 0.15.0 (the `typst` PyPI package) | Turns the intermediate `.typ` file into PDF |
| **pygls** | ≥ 2.1.1 | Editor support (language server) |

The interactive calculator (`ezmath repl`) also works with the base
install. Its optional extras are only for symbolic evaluation and richer
line editing: `uv sync --extra symbolic --extra repl` (or
`pip install easy-math-lang[symbolic]` / `[repl]`). Prebuilt Windows
users tick **Symbolic engine (SymPy)** in the installer instead; frozen
and portable builds load a `symbolic/` add-on from
`EASYMATH_SYMBOLIC_PATH`, beside the executable, or from the platform
location. See [Interactive calculator](repl.md).

The desktop editor needs a supported system:

| System | Requirement |
|---|---|
| **Windows** | ≥ 10 version 1809 (build 17763), 64-bit — matches the installer's `MinVersion` |
| **macOS** | ≥ 14 (Sonoma), Apple Silicon — PySide6 6.12+ publishes no macOS 13 wheels |
| **Linux** | x86_64, glibc ≥ 2.34 for source installs (the prebuilt packages need 2.39) — the GUI uses PySide6/Qt |

---

## Step 1 — Install Python

You need **Python 3.12 or newer** (see `requires-python` in `pyproject.toml`).

### Windows

1. Go to [python.org/downloads](https://www.python.org/downloads/)
2. Click the big yellow **Download Python** button
3. Run the installer
4. ⚠️ On the first screen, check **"Add Python to PATH"** before clicking Install

### macOS

Requires macOS 14 (Sonoma) or newer (PySide6, the GUI toolkit, ships
no macOS 13 wheels since 6.12 — earlier releases work on macOS 13).

Open **Terminal** (press `Cmd + Space`, type "Terminal", press Enter) and run:

```
xcode-select --install
```

Then go to [python.org/downloads](https://www.python.org/downloads/) and download the Mac installer.

### Linux

Open a terminal and run:

```
sudo apt install python3 python3-pip
```

---

## Step 2 — Install uv

> **What is a terminal?**
> A terminal (also called "command prompt" on Windows) is a window where you type
> commands instead of clicking buttons. Don't worry — you only need a few simple ones.

**Windows** — Open **Command Prompt** (press `Win + R`, type `cmd`, press Enter):

```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

**macOS / Linux** — Open **Terminal** and run:

```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

After it finishes, close the terminal and open a new one (this is needed for the change to take effect).

Check it worked by typing:

```
uv --version
```

You should see something like `uv 0.x.x`. If you do, it worked!

---

---

## Step 3 — Download easy-math-lang

If you have Git installed:

```
git clone https://github.com/duo8097/easy-math-lang
cd easy-math-lang
```

Otherwise, go to the GitHub page, click the green **Code** button, then **Download ZIP**.
Unzip it, then open a terminal **inside that folder**.

> **How to open a terminal in a folder:**
> - **Windows:** Hold `Shift` and right-click the folder, then choose "Open PowerShell window here"
> - **macOS:** Right-click the folder in Finder, choose "New Terminal at Folder"

---

## Step 4 — Install the project dependencies

Inside the project folder, run:

```
uv sync
```

This installs everything the project needs — including Typst (the PDF
engine, via the `typst` PyPI package). You only have to do this once.

---

## You're ready!

To compile your first document, create a file called `my-doc.ezmath` inside the
project folder (any plain text editor works — even Notepad), write some content,
then run:

```
uv run easy-math-lang my-doc.ezmath
```

You will see your finished document appear:

- `my-doc.pdf` — open this!

(The intermediate `my-doc.typ` is removed on success; pass
`--save-build-artifacts` to keep it for debugging.)

> **Want to try immediately?** The `examples/` folder already contains finished
> documents, organized by level under `examples/01-beginner/`,
> `examples/02-intermediate/` and `examples/03-advanced/`. Run
> `uv run easy-math-lang examples/01-beginner/01-hello-math.ezmath` and open
> `examples/01-beginner/01-hello-math.pdf`.

> **Want autocompletion and error checking in your editor?** See the
> [Language server](lsp.md) guide.

---

## Updating later

Easy Math Lang checks [GitHub Releases](https://github.com/duo8097/easy-math-lang/releases)
for new versions — automatically about once a day, or on demand. Nothing is
ever installed without your explicit "Update now" confirmation, and the
download is always verified against `SHA256SUMS.txt` from the same release
before anything is changed.

- **Automatic check:** silent; if a newer release exists, a small dismissible
  banner appears in the editor. Turn it off any time with
  `View → Check for updates automatically`. See
  [Desktop editor](editor.md#keeping-the-editor-up-to-date) for details.
- **Check manually:** `Help → Check for Updates…` in the editor, or
  `easy-math-lang --check-update` / `--update` (asks first; `--yes` skips the
  prompt for scripts) on the command line.
- **One-click update** is offered when the install can actually be updated in
  place: the Windows installer (UAC prompt), the macOS app bundle in a writable
  Applications folder (the app restarts by itself), or the Debian/Fedora/Arch
  package when this binary belongs to it (polkit prompt). Everywhere else, the
  editor shows exactly what to download and the commands to run.
- **From source** (`git clone` + `uv sync`): update with `git pull && uv sync`;
  the tool never updates a source checkout for you.
- **If an update fails**, the old version stays runnable, the reason is logged
  to `~/.config/ezmath/update.log`, and the next start shows the error once
  with a manual-download button. See
  [Troubleshooting → Updates](troubleshooting.md#updates).

**Privacy & security:** update checks are GET requests to the GitHub Releases
API and the release assets — nothing about you or your documents is ever sent
(no tokens, no identifiers, no cookies; the client sends only a constant
`User-Agent`). Everything comes from GitHub over HTTPS and is verified SHA-256
against the `SHA256SUMS.txt` published with each release. The checksum proves
the download was not corrupted or swapped in transit — it does **not** prove
authenticity (anyone who can publish a release could also publish a matching
sum); code signing / notarization is future work. See
[SECURITY.md](../SECURITY.md#updating--verification).

## Nightly builds

Nightly builds are automatically built from every push to the
`nightly` branch and published as GitHub **pre-releases** on the
[Releases page](https://github.com/duo8097/easy-math-lang/releases)
(tags look like `nightly-20261217-abc1234-r42`).

- They contain the newest changes and **may break** — they are not
  tested as thoroughly as a release.
- Stable releases (tags like `v8.0.4`) are production-ready builds;
  use those for normal work.
- The update checker only follows stable releases, so a nightly install
  is not offered updates automatically; download a new nightly by hand
  if you want to follow it.

## Something went wrong?

| Problem | Solution |
|---|---|
| `uv: command not found` | Close and reopen the terminal after installing uv |
| `Python not found` | Re-install Python and check "Add to PATH" |
| PDF looks empty | Check your `.ezmath` file for typos |
| Editor installed from setup says `LSP: Disconnected` | Keep the installed folders together (`bin\` and `bin\_internal\` next to each other). Then use `Build → Restart Language Server`. If you moved the binaries, point `EASYMATH_LSP_EXE` / `EASYMATH_COMPILER_EXE` at the right files — see [Desktop editor](editor.md#under-the-hood-helper-programs). |

More problems and every compiler message explained:
[Troubleshooting and FAQ](troubleshooting.md).
