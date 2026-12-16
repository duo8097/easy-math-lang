#!/usr/bin/env python3
"""Build the Easy Math binaries with PyInstaller.

Single source of truth for the PyInstaller flags: the CI workflow
(``.github/workflows/build-installers.yml``) and every local build script
(``scripts/build_local.ps1``, ``scripts/build_macos.sh``,
``installer/build_linux.sh``, ``installer/PKGBUILD``) call this script,
so a flag change lands everywhere at once.

This implementation (Approach A) keeps 3 separate executables but ships
them from ONE shared library directory: the CLI and the language server
reuse the desktop editor's collected libraries instead of each carrying
their own copy (NumPy, Matplotlib, Typst, PySide6, …). The editor stays
the "owner" of the library set because it is the only target that needs
the GUI modules.

Usage (from the repo root)::

    uv run --frozen python scripts/build_binaries.py [--jobs N] [--full-pyside6]

Outputs (in ``dist/``):

========================  ====================================
``easy-math-lang/``         shared onedir bundle directory:
                            ``easy-math-lang`` (compiler CLI),
                            ``easy-math-lsp`` (language server),
                            ``easy-math-editor`` (desktop editor) and a
                            single ``_internal/`` with all heavy libraries
``easy-math-lang/ezmath``   short alias: symlink on POSIX, copy on Windows
========================  ====================================

The three executables live next to one ``_internal`` directory, which is
how PyInstaller's onedir layout shares libraries: the bootloader resolves
``sys._MEIPASS`` from the executable's own location, so every executable
in the same directory reuses the same library copy.

``--full-pyside6`` adds ``--collect-all PySide6`` to the editor build.
Use only for troubleshooting; macOS must not (the full PySide6 tree drags
in the nested Qt tool apps that break ``codesign``).

The vendored Typst packages (``vendor/typst-packages/``, see
``scripts/vendor_typst_packages.py``) are added to the editor build's
data files exactly once: its ``_internal/`` is the shared library
directory the CLI and the LSP reuse, so all three binaries resolve
``@preview/cetz`` offline from ``sys._MEIPASS/typst-packages``. The
build fails fast when the vendored directory is missing — never ship an
installer that silently lost offline ``*draw`` support.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
STAGING = ROOT / "build" / "dist-staging"

# Final shared bundle directory (contains the exes + one _internal).
SHARED_DIR = "easy-math-lang"

# PyInstaller --add-data separator and the fcitx5 plugin destination
# inside PySide6's plugin tree (shared by the CI/system plugin helpers).
ADD_DATA_SEP = ";" if os.name == "nt" else ":"
FCITX5_PLUGIN_DEST = "PySide6/Qt/plugins/platforminputcontexts"

# Vendored Typst packages (offline *draw): shipped exactly once, in the
# editor build — its _internal/ is the shared library directory every
# executable in the assembled bundle reuses (see _assemble()).
VENDOR_TYPST_PACKAGES = ROOT / "vendor" / "typst-packages"


# Windows executable icon (multi-size .ico): Explorer/taskbar icon for the
# .exe files themselves; the Qt window icon is the bundled 256px PNG
# (editor build only). Passed on Windows only: PyInstaller has no --icon
# use on Linux, and the macOS bundle icon is the separate .icns below.
WINDOWS_ICON = ROOT / "icons" / "ezmath.ico"

# macOS app bundle icon (multi-size .icns, already padded to the macOS
# icon grid): PyInstaller's BUNDLE step copies it into
# Contents/Resources/ and sets CFBundleIconFile in the generated
# Info.plist, so Finder/Dock show it. Passed on Darwin only, and only for
# the editor — the CLI/LSP console builds emit no .app bundle.
MACOS_ICON = ROOT / "icons" / "ezmath.icns"


# One frozen entry point per binary. All of them are assembled into the
# same shared onedir directory at the end of the build.
ENTRIES = {
    "easy-math-lang": "from compiler import main",
    "easy-math-lsp": "from lsp.server import main",
    "easy-math-editor": "from editor.app import main",
}

# Prefer normal package hooks to collect-all (which includes tests/backends).
# Geometry diagnostics need NumPy in the LSP but do not render PDFs/plots.
COMMON_EXCLUDES = [
    "pytest", "numpy.tests", "numpy.f2py", "matplotlib.tests",
    # Optional REPL backends: never bundle them into the frozen binaries.
    # Numeric sessions need neither; prompt_toolkit falls back to input().
    "sympy", "mpmath", "prompt_toolkit",
]
GUI_EXCLUDES = ["PySide6", "PyQt6", "PyQt5", "PySide2", "tkinter"]

# The editor drives its own modules through Qt, so they must be hidden
# imports; PySide6.QtPdf/QtPdfWidgets back the PDF preview and
# PySide6.QtSvg the *draw gallery/template thumbnails (both imported
# lazily).
EDITOR_HIDDEN = [
    "editor.app",
    "editor.editor_widget",
    "editor.lsp_client",
    "editor.main_window",
    "editor.draw_gallery",
    "editor.draw_template",
    "editor.help_dialogs",
    "editor.linux_ime",
]


def _system_fcitx5_enabled() -> bool:
    """True when system-fcitx5 bundling is enabled (env var or Arch)."""
    return (os.environ.get("EASYMATH_BUNDLE_SYSTEM_FCITX5") == "1"
            or Path("/etc/arch-release").exists())


def _system_fcitx5_plugin_adddata() -> list[str]:
    """``--add-data`` args for the SYSTEM fcitx5 plugin (rolling distros).

    Enabled on Arch Linux or with ``EASYMATH_BUNDLE_SYSTEM_FCITX5=1``.
    The system plugin is bundled ONLY when it exists and its Qt matches
    PySide6's bundled Qt exactly (major.minor.patch; Arch is rolling: a
    mismatch is skipped silently, never a build failure). On a mismatch
    the frozen editor falls back to the runtime path (ibus, or a matching
    install).
    """
    if not sys.platform.startswith("linux") or not _system_fcitx5_enabled():
        return []
    try:
        sys.path.insert(0, str(ROOT / "src"))
        from editor import linux_ime

        # Keep the build log quiet: any doubt means "don't bundle".
        linux_ime.logger.setLevel(logging.CRITICAL)
        plugin = linux_ime._find_system_plugin()
        system_version = linux_ime._get_system_qt_version()
        pyside6_version = linux_ime._get_pyside6_qt_version()
    except Exception:
        return []
    if not plugin or not system_version or not pyside6_version:
        return []
    if not linux_ime._check_version_match(system_version, pyside6_version):
        return []
    print(f"Bundling the matching system fcitx5 Qt plugin (Qt {system_version})")
    return ["--add-data",
            f"{plugin}{ADD_DATA_SEP}{FCITX5_PLUGIN_DEST}"]


def _executable(name: str) -> str:
    """Platform file name of a built binary (``foo`` or ``foo.exe``)."""
    return f"{name}.exe" if os.name == "nt" else name


def _ci_fcitx5_plugin_adddata() -> list[str]:
    """``--add-data`` args to bundle the CI-built fcitx5 Qt plugin.

    Linux frozen builds ship a plugin built from source in CI against
    exactly PySide6's Qt; CI passes its path in ``EASYMATH_FCITX5_PLUGIN``.
    A system/distro plugin is never bundled through this path: the distro
    package targets the distro's Qt, not PySide6's. (The Arch package
    passes the system plugin through ``_system_fcitx5_plugin_adddata``
    instead, only when its Qt matches PySide6's exactly.)

    Returns ``[]`` when the env var is unset or the file is missing —
    the build must not depend on the plugin being present.
    """
    if not sys.platform.startswith("linux"):
        return []
    plugin = os.environ.get("EASYMATH_FCITX5_PLUGIN", "").strip()
    if not plugin:
        return []
    plugin_path = Path(plugin)
    if not plugin_path.is_file():
        print(f"note: EASYMATH_FCITX5_PLUGIN={plugin} does not exist; "
              f"not bundling the fcitx5 plugin")
        return []
    print(f"Bundling CI-built fcitx5 Qt plugin into the editor bundle: "
          f"{plugin_path}")
    return ["--add-data",
            f"{plugin_path}{ADD_DATA_SEP}{FCITX5_PLUGIN_DEST}"]


def _run(cmd: list[str], cache_dir: Path) -> None:
    """Print and run *cmd* with an isolated PyInstaller cache directory."""
    print("$ " + " ".join(cmd), flush=True)
    # PyInstaller's binary cache is mutable; concurrent targets must not
    # rewrite the same cached DLL/shared library.
    env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(cache_dir))
    subprocess.run(cmd, cwd=ROOT, check=True, env=env)


def _build(name: str, import_line: str, full_pyside6: bool,
           strip_binaries: bool = False) -> None:
    """Freeze one binary with PyInstaller into its own staging bundle."""
    # Stable paths and unchanged shim mtimes let PyInstaller reuse Analysis/PYZ.
    generated = ROOT / "build" / "entrypoints" / name
    generated.mkdir(parents=True, exist_ok=True)
    shim = generated / f"{name.replace("-", "_")}_entry.py"
    source = f"{import_line}\nif __name__ == '__main__':\n    main()\n"
    if not shim.exists() or shim.read_text(encoding="utf-8") != source:
        shim.write_text(source, encoding="utf-8")

    cmd = [
        sys.executable, "-m", "PyInstaller", str(shim),
        "--name", name,
        "--noconfirm",
        "--distpath", str(STAGING),
        "--workpath", str(ROOT / "build"),
        # Generated files stay under the ignored build directory.
        "--specpath", str(generated),
        "--additional-hooks-dir", str(ROOT / "scripts" / "pyinstaller_hooks"),
    ]
    # Switch CLI and LSP from onefile to onedir to share heavy libraries
    # with the editor. The editor remains onedir for GUI functionality.
    # Each target freezes into its own staging bundle; _assemble() later
    # merges them into the shared dist bundle.
    if name == "easy-math-editor":
        cmd += ["--onedir", "--windowed"]
    elif name in ("easy-math-lang", "easy-math-lsp"):
        cmd += ["--onedir", "--console"]
    else:
        raise AssertionError(f"unknown entry point: {name}")
    if os.name == "nt":
        # The CLI/LSP/editor executables are separate .exe files that share
        # one _internal/, so give all three the same embedded icon. The
        # ezmath alias on Windows is a copy of easy-math-lang.exe and
        # inherits it automatically.
        if not WINDOWS_ICON.is_file():
            raise SystemExit(
                f"::error::{WINDOWS_ICON} is missing — the frozen Windows "
                f"executables cannot embed their icon. Expected the "
                f"multi-size icons/ezmath.ico asset at the repo root.")
        cmd += ["--icon", str(WINDOWS_ICON)]
    if sys.platform == "darwin" and name == "easy-math-editor":
        # Only the editor emits a .app bundle; the CLI/LSP console builds
        # have no bundle to attach the icon to, so they never receive the
        # flag. PyInstaller's BUNDLE step copies the .icns into
        # Contents/Resources/ and writes CFBundleIconFile in Info.plist.
        if not MACOS_ICON.is_file():
            raise SystemExit(
                f"::error::{MACOS_ICON} is missing — the macOS app bundle "
                f"cannot set its icon. Expected the multi-size "
                f"icons/ezmath.icns asset at the repo root.")
        cmd += ["--icon", str(MACOS_ICON)]
    if strip_binaries:
        # PyInstaller strips cached native libraries BEFORE packing them.
        # Never run strip on the finished onefile executable: its appended
        # payload would be lost. Windows/macOS keep their default behavior.
        cmd += ["--strip"]

    excludes = list(COMMON_EXCLUDES)
    if name != "easy-math-editor":
        excludes += GUI_EXCLUDES
    if name == "easy-math-lsp":
        excludes += ["typst", "matplotlib"]
    for module in excludes:
        cmd += ["--exclude-module", module]

    if name == "easy-math-editor":
        for module in EDITOR_HIDDEN:
            cmd += ["--hidden-import", module]
        if full_pyside6:
            cmd += ["--collect-all", "PySide6"]
        else:
            # Collect only the Qt PDF/SVG modules instead of
            # the whole PySide6 tree (see the module docstring).
            cmd += ["--hidden-import", "PySide6.QtPdf"]
            cmd += ["--hidden-import", "PySide6.QtPdfWidgets"]
            cmd += ["--hidden-import", "PySide6.QtSvg"]
        previews = ROOT / "src" / "editor" / "assets" / "draw_previews"
        if previews.is_dir():
            cmd += ["--add-data", f"{previews}{ADD_DATA_SEP}editor/assets/draw_previews"]
        # Translation catalogs (editor/locales/*.json): bundled as data
        # files under editor/locales/ so the frozen editor resolves
        # them via paths.resource_path('editor', 'locales') exactly
        # like the draw previews above. A missing directory fails the
        # build fast, like the vendored Typst packages.
        locales = ROOT / "src" / "editor" / "locales"
        if locales.is_dir():
            cmd += ["--add-data", f"{locales}{ADD_DATA_SEP}editor/locales"]
        else:
            raise SystemExit(
                f"::error::{locales} is missing — the frozen editor "
                f"cannot load its UI translations. Expected the "
                f"editor/locales/en.json + vi.json catalogs.")
        # UI icons (editor/assets/icons/*.svg, Lucide ISC/MIT).
        ui_icons = ROOT / "src" / "editor" / "assets" / "icons"
        if ui_icons.is_dir():
            cmd += ["--add-data", f"{ui_icons}{ADD_DATA_SEP}editor/assets/icons"]
        else:
            raise SystemExit(
                f"::error::{ui_icons} is missing — the frozen editor "
                f"cannot load its UI icons. Expected the vendored "
                f"editor/assets/icons/*.svg Lucide SVGs.")
        # Window/taskbar icon: only the single 256px PNG ships inside the
        # Python bundle (src/editor/assets/ezmath-256.png is a verbatim copy
        # of icons/ezmath-256.png kept inside the package so pip-installed
        # wheels find it too, via editor.paths.icon_path). The multi-size
        # .ico/.icns are bundle resources (not bundle data files) and never
        # go into the Python payload via --add-data.
        icon_png = ROOT / "src" / "editor" / "assets" / "ezmath-256.png"
        if not icon_png.is_file():
            raise SystemExit(
                f"::error::{icon_png} is missing — the frozen editor "
                f"cannot set its window icon. Copy icons/ezmath-256.png "
                f"there first.")
        cmd += ["--add-data", f"{icon_png}{ADD_DATA_SEP}editor/assets"]
        # Default math command table (commands.toml): shipped as package
        # data so the frozen compiler can load its command registry.
        commands_toml = ROOT / "src" / "compiler" / "commands.toml"
        if commands_toml.is_file():
            cmd += ["--add-data", f"{commands_toml}{ADD_DATA_SEP}compiler"]
        else:
            raise SystemExit(
                f"::error::{commands_toml} is missing — the frozen "
                f"compiler cannot load its command table.")
        # Vendored Typst packages: one copy under the shared _internal/,
        # reused by the CLI and the LSP (sys._MEIPASS/typst-packages).
        if VENDOR_TYPST_PACKAGES.is_dir():
            print(f"Bundling vendored Typst packages: {VENDOR_TYPST_PACKAGES}")
            cmd += ["--add-data", f"{VENDOR_TYPST_PACKAGES}{ADD_DATA_SEP}typst-packages"]
        else:
            raise SystemExit(
                f"::error::{VENDOR_TYPST_PACKAGES} is missing — the frozen "
                f"builds cannot stay offline-capable for *draw. "
                f"Run: uv run --frozen python scripts/vendor_typst_packages.py")
        # The CI-built plugin is preferred; otherwise (rolling distros)
        # the matching system plugin is bundled.
        cmd += _ci_fcitx5_plugin_adddata() or _system_fcitx5_plugin_adddata()

    _run(cmd, ROOT / "build" / ".pyinstaller-cache" / name)


def _assemble() -> None:
    """Merge the staged builds into one shared onedir bundle directory.

    The desktop editor build carries the full heavy library set (PySide6,
    NumPy, Matplotlib, Typst, …). The CLI and LSP builds carry smaller,
    more focused sets, so their executables are placed next to the editor's
    collected libraries: every executable in a directory reuses that
    directory as ``sys._MEIPASS``, which is exactly the PyInstaller onedir
    "shared library directory" behavior we want (one physical copy of each
    heavy library in the final install).
    """
    editor_bundle = STAGING / "easy-math-editor"
    # macOS: PyInstaller's BUNDLE emits the app at ``<distpath>/<name>.app``
    # (e.g. build/dist-staging/easy-math-editor.app); Linux/Windows get a plain
    # onedir executable + ``_internal`` inside the COLLECT directory.
    editor_app = STAGING / f"{_executable('easy-math-editor')}.app"
    if not editor_app.is_dir():
        editor_app = editor_bundle / f"{_executable('easy-math-editor')}.app"
    cli_exe = STAGING / "easy-math-lang" / _executable("easy-math-lang")
    lsp_exe = STAGING / "easy-math-lsp" / _executable("easy-math-lsp")
    for path in (cli_exe, lsp_exe):
        if not path.is_file():
            print(f"::error::missing build output: {path}", file=sys.stderr)
            raise SystemExit(1)

    shared = DIST / SHARED_DIR
    if shared.exists():
        shutil.rmtree(shared)
    shared.mkdir(parents=True)
    shutil.copy2(cli_exe, shared / _executable("easy-math-lang"))
    shutil.copy2(lsp_exe, shared / _executable("easy-math-lsp"))

    if editor_app.is_dir():
        # macOS: the editor ships as an .app bundle; its ``Contents/Frameworks``
        # directory is the shared library directory. Helper executables placed
        # in the bundle's ``Contents/MacOS`` (see scripts/package_macos.sh) share
        # it with the editor. The .app itself is emitted at ``dist/`` root so the
        # packaging/signing step can bundle the helpers into it.
        shutil.copytree(editor_app / "Contents" / "Frameworks",
                        shared / "_internal", dirs_exist_ok=True)
        app_dest = DIST / "easy-math-editor.app"
        if app_dest.exists():
            shutil.rmtree(app_dest)
        # symlinks=True: the .app bundle holds framework symlinks
        # (Versions/Current -> A) that codesign requires to stay symlinks.
        shutil.copytree(editor_app, app_dest, symlinks=True)
    else:
        editor_exe = editor_bundle / _executable("easy-math-editor")
        if not editor_exe.is_file():
            print(f"::error::missing build output: {editor_exe}",
                  file=sys.stderr)
            raise SystemExit(1)
        shutil.copy2(editor_exe, shared / _executable("easy-math-editor"))
        shutil.copytree(editor_bundle / "_internal", shared / "_internal",
                        dirs_exist_ok=True)

    # Short alias for the compiler: inside the shared bundle it reuses the
    # same _internal directory as the real executable.
    _alias()


def _alias() -> None:
    """Create the short compiler alias inside the shared bundle.

    The CLI is an onedir executable living in the shared bundle directory
    next to the single ``_internal`` library directory; the alias reuses
    that same library directory.
    """
    shared = DIST / SHARED_DIR
    alias = shared / _executable("ezmath")
    alias.unlink(missing_ok=True)
    if os.name == "nt":
        shutil.copy2(shared / _executable("easy-math-lang"), alias)
        alias.chmod(0o755)
    else:
        alias.symlink_to("easy-math-lang")


def main(argv: list[str]) -> int:
    """Parse arguments, build every binary and assemble the shared bundle."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--jobs", type=int,
        help="number of independent PyInstaller processes; overrides "
             "EASYMATH_BUILD_JOBS (default: up to 2 CPUs)")
    parser.add_argument(
        "--full-pyside6", action="store_true",
        help="collect the whole PySide6 package in the editor build "
             "(troubleshooting only; macOS must not use it)")
    parser.add_argument(
        "--strip", action=argparse.BooleanOptionalAction,
        default=sys.platform.startswith("linux"),
        help="strip native libraries before packing (default: Linux only); "
             "--no-strip retains native symbols for debugging")
    args = parser.parse_args(argv[1:])
    if args.jobs is None:
        try:
            args.jobs = int(os.environ.get(
                "EASYMATH_BUILD_JOBS", str(min(2, os.cpu_count() or 1))))
        except ValueError:
            parser.error("EASYMATH_BUILD_JOBS must be a positive integer")
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.strip and not shutil.which("strip"):
        parser.error("strip not found; install binutils or pass --no-strip")

    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("::error::PyInstaller is missing — run: uv sync --frozen",
              file=sys.stderr)
        return 1

    if not VENDOR_TYPST_PACKAGES.is_dir():
        print(f"::error::{VENDOR_TYPST_PACKAGES} is missing — the frozen "
              f"builds cannot stay offline-capable for *draw. "
              f"Run: uv run --frozen python scripts/vendor_typst_packages.py",
              file=sys.stderr)
        return 1

    DIST.mkdir(parents=True, exist_ok=True)
    STAGING.mkdir(parents=True, exist_ok=True)
    # Each target has its own named work directory and stable spec/shim.
    # Resolve every future before assembling: failed builds must fail CI.
    with ThreadPoolExecutor(max_workers=min(args.jobs, len(ENTRIES))) as pool:
        builds = [pool.submit(_build, name, import_line, args.full_pyside6,
                              args.strip)
                  for name, import_line in ENTRIES.items()]
        for build in builds:
            build.result()
    _assemble()
    _alias()

    print("\nBuild OK:")
    print(f"  {DIST / SHARED_DIR}/")  # shared onedir bundle (one _internal)
    print(f"  {DIST / SHARED_DIR / _executable('ezmath')} (alias)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
