"""Static regression tests for ``installer/setup.iss``.

Guards the bug where the optional ``addtopath`` task wrote PATH to
``HKA\\Environment`` (``HKLM\\Environment`` in admin installs): that key
is not a real environment location, and creating keys directly under
HKLM fails on some machines with
"Error creating registry key ... RegCreateKeyEx failed; code 87",
aborting the install. The PATH task must target the per-user
``HKCU\\Environment`` key instead, and the ``NeedsAddPath`` check must
read the same hive it writes.

Also guards the shared PyInstaller ``_internal`` directory: it must be
installed as ``{app}\\bin\\_internal`` (a directory holding the DLLs),
never flattened into ``{app}\\bin`` — the onedir bootloader resolves
``<exe dir>\\_internal\\python312.dll``, so flattening breaks every
installed executable with "Failed to load Python DLL ...
LoadLibrary: The specified module could not be found."
"""

import os
import re
import tomllib

import pytest

ISS = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'installer', 'setup.iss'))
WORKFLOW = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', '.github',
                 'workflows', 'build-installers.yml'))
README = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'README.md'))
INSTALL_DOC = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'docs', 'installation.md'))
PACKAGING_DOC = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'docs', 'packaging.md'))
PKGBUILD = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'installer', 'PKGBUILD'))
PYPROJECT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), '..', 'pyproject.toml'))


@pytest.fixture(scope='module')
def iss_text():
    with open(ISS, encoding='utf-8-sig') as handle:
        return handle.read()


def _registry_entries(iss_text):
    section = re.search(
        r'(?ms)^\[Registry\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert section, 'no [Registry] section found'
    return [line.strip() for line in section.group(1).splitlines()
            if line.strip() and not line.strip().startswith(';')]


def test_path_task_targets_user_hive(iss_text):
    entries = [e for e in _registry_entries(iss_text)
               if 'ValueName:' in e and '"Path"' in e]
    assert entries, 'no PATH registry entry found'
    for entry in entries:
        assert re.search(r'(?i)\bRoot:\s*HKCU\b', entry), \
            f'PATH entry must use per-user HKCU (got: {entry})'
        assert re.search(r'(?i)\bSubkey:\s*"Environment"', entry), \
            f'PATH entry must target the Environment subkey (got: {entry})'
        assert 'HKA' not in entry and 'HKLM' not in entry, \
            f'PATH entry must not touch machine hives (got: {entry})'


def test_path_task_broadcasts_environment_change(iss_text):
    setup = re.search(
        r'(?ms)^\[Setup\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert setup, 'no [Setup] section found'
    assert re.search(r'(?im)^ChangesEnvironment\s*=\s*yes\s*$',
                     setup.group(1)), \
        '[Setup] must set ChangesEnvironment=yes so the optional user-PATH ' \
        'change is broadcast (WM_SETTINGCHANGE) at the end of install'


def test_needs_add_path_reads_same_hive(iss_text):
    assert re.search(
        r"RegQueryStringValue\(\s*HKCU\s*,\s*'Environment'\s*,\s*'Path'",
        iss_text), 'NeedsAddPath must query HKCU\\Environment\\Path'
    code = iss_text[iss_text.index('NeedsAddPath'):]
    assert 'HKA' not in code.split('end;')[0], \
        'NeedsAddPath must not query HKA while the entry writes HKCU'


def test_no_hklm_environment_key_anywhere(iss_text):
    for lineno, line in enumerate(iss_text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(';'):
            continue
        assert not re.search(r'(?i)\bHKLM\\Environment\b', stripped), \
            f'line {lineno}: HKLM\\Environment is not a real env location'


def test_output_filename_agrees_everywhere(iss_text):
    """The Windows setup file name must agree across iss, CI, and docs."""
    match = re.search(r'(?im)^OutputBaseFilename\s*=\s*(\S+)\s*$', iss_text)
    assert match, 'no OutputBaseFilename found'
    assert match.group(1) == 'EasyMathLang-Windows-x64-Setup'
    filename = match.group(1) + '.exe'
    with open(WORKFLOW, encoding='utf-8') as handle:
        workflow_text = handle.read()
    assert filename in workflow_text, 'CI does not upload the named setup exe'
    for path in (README, INSTALL_DOC, PACKAGING_DOC):
        with open(path, encoding='utf-8') as handle:
            assert filename in handle.read(), f'{filename} missing from {path}'


# ----------------------------------------------------------------------
# AppVersion comes from pyproject.toml (never hard-coded)
# ----------------------------------------------------------------------

def test_app_version_is_not_hardcoded(iss_text):
    """AppVersion must be the {#AppVersion} preprocessor define, never a
    literal version: setup.iss drifted to 5.1.0 while pyproject.toml said
    5.2.0, and nothing failed until someone noticed the exe properties."""
    setup = re.search(r'(?ms)^\[Setup\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert setup, 'no [Setup] section found'
    match = re.search(r'(?im)^AppVersion\s*=\s*(\S+)\s*$', setup.group(1))
    assert match, 'no AppVersion found in [Setup]'
    assert match.group(1) == '{#AppVersion}', (
        f'AppVersion must use the preprocessor define (got: {match.group(1)})')
    # No literal numeric version anywhere (the 0.0.0 fallback default is
    # defined in the #ifndef guard, not in [Setup]).
    assert not re.search(r'(?im)^AppVersion\s*=\s*[\d.]', iss_text), \
        'AppVersion must not carry a hard-coded version number'


def test_app_version_has_fallback_default(iss_text):
    """A hand-run ISCC.exe (no /DAppVersion) must still compile: the
    #ifndef guard defines a 0.0.0 fallback."""
    assert re.search(r'(?m)^#ifndef AppVersion\s*$', iss_text), \
        'setup.iss must guard the AppVersion define with #ifndef'
    assert re.search(r'(?m)^#define AppVersion "0\.0\.0"\s*$', iss_text), \
        'the AppVersion fallback must be "0.0.0"'
    assert re.search(r'(?m)^#endif\s*$', iss_text), 'missing #endif'


def test_workflow_reads_version_and_passes_app_version():
    """CI must read the pyproject.toml version (tomllib, like
    scripts/check_tag_version.py) and inject it via /DAppVersion."""
    with open(WORKFLOW, encoding='utf-8') as handle:
        workflow_text = handle.read()
    assert '/DAppVersion=' in workflow_text, \
        'ISCC must be invoked with /DAppVersion=<version>'
    # The version is produced by tomllib reading pyproject.toml.
    assert re.search(r'import tomllib', workflow_text), \
        'the workflow must read the version with tomllib'
    assert re.search(r"pyproject\.toml", workflow_text), \
        'the workflow must read pyproject.toml'
    # ... and the ISCC invocation actually consumes that value.
    assert re.search(r'/DAppVersion=%APP_VERSION%', workflow_text), \
        'ISCC must receive the APP_VERSION read from pyproject.toml'


# ----------------------------------------------------------------------
# PKGBUILD pkgver placeholder (overridden by pkgver() at build time)
# ----------------------------------------------------------------------

def test_pkgbuild_pkgver_matches_pyproject():
    """The PKGBUILD ``pkgver=`` placeholder must track pyproject.toml.

    ``pkgver()`` derives the real version at build time (git describe, or
    the pyproject.toml version for the source tarball CI packs), but the
    placeholder is what ``makepkg --printsrcinfo`` / AUR helpers show
    before building — it sat at 5.1.0 while the project was 5.2.0.

    pacman's ``pkgver`` cannot contain ``-``, so a prerelease project
    version (``7.1.0-rc.1``) maps to the pacman-safe ``7.1.0rc1`` (the
    mapping is ``scripts/bump_version.py:pkgbuild_pkgver`` and shared by
    the release script and this test).
    """
    import importlib.util

    with open(PYPROJECT, 'rb') as handle:
        version = tomllib.load(handle)['project']['version']
    spec = importlib.util.spec_from_file_location(
        'bump_version',
        os.path.join(os.path.dirname(PKGBUILD), '..', 'scripts',
                     'bump_version.py'))
    bump_version = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bump_version)
    expected = bump_version.pkgbuild_pkgver(version)
    with open(PKGBUILD, encoding='utf-8') as handle:
        pkgbuild = handle.read()
    match = re.search(r'(?m)^pkgver=(\S+)\s*$', pkgbuild)
    assert match, 'PKGBUILD has no pkgver= line'
    assert match.group(1) == expected, (
        f'PKGBUILD pkgver placeholder ({match.group(1)}) does not match '
        f'the pacman-safe rendering ({expected}) of pyproject.toml '
        f'version ({version}) — bump it together'
    )
    # The placeholder is only a fallback: pkgver() must still override it.
    assert re.search(r'(?m)^pkgver\(\)\s*\{', pkgbuild), \
        'PKGBUILD must keep its pkgver() build-time override'


def test_setup_app_id_is_the_pre_7_appname_implicit_id(iss_text):
    """AppId must equal AppName exactly — the pre-7.0.0 implicit value.

    Releases up to 7.0.0 shipped without an explicit AppId, so Inno
    used AppName ("Easy Math Lang") as the implicit AppId and the
    uninstall key "Easy Math Lang_is1". Declaring any other AppId makes
    new installs invisible to old ones: two Add/Remove Programs entries
    and a mismatched uninstaller. This AppId intentionally carries no
    braces and equals AppName verbatim.
    """
    setup = re.search(r'(?ms)^\[Setup\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert setup, 'no [Setup] section found'

    def _value(key):
        match = re.search(r'(?im)^' + re.escape(key) +
                          r'\s*=\s*([^\r\n]+?)\s*$', setup.group(1))
        return match.group(1) if match else None

    appid = _value('AppId')
    appname = _value('AppName')
    assert appid, 'setup.iss must declare a stable AppId'
    assert appname, 'setup.iss must declare an AppName'
    assert appid == appname, (
        f'AppId ({appid}) must equal AppName ({appname}) '
        f'— that is the implicit AppId pre-7.0.0 installs registered under')
    assert '{' not in appid and '}' not in appid, \
        'AppId must carry no braces (the implicit value had none)'
    # Closing/restarting the app during install must keep working for
    # the /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS flags (interactive).
    assert re.search(r'(?im)^CloseApplications\s*=\s*yes\s*$', setup.group(1))
    assert re.search(r'(?im)^RestartApplications\s*=\s*yes\s*$',
                     setup.group(1))


def test_setup_relaunches_editor_only_on_update_runs(iss_text):
    """The post-update relaunch must be opt-in and non-elevated.

    The self-update flow passes /UPDATE=1; the [Run] entry must then
    fire and launch {app}\\bin\\easy-math-editor.exe as the original
    (pre-UAC) user, never as admin, and must not run for ordinary
    installs or other silent invocations.
    """
    run = re.search(r'(?ms)^\[Run\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert run, 'no [Run] section found — the editor would never relaunch'
    entry = None
    for line in run.group(1).splitlines():
        if 'easy-math-editor.exe' in line:
            entry = line
            break
    assert entry is not None, '[Run] must launch easy-math-editor.exe'
    assert '{app}\\bin\\easy-math-editor.exe' in entry
    assert re.search(r'(?i)\bnowait\b', entry)
    assert re.search(r'(?i)\brunasoriginaluser\b', entry), \
        'the relaunched editor must run with the original (non-admin) user'
    assert re.search(r'(?i)\bCheck\s*:\s*IsSilentUpdate\b', entry)
    code = iss_text[iss_text.index('[Code]'):]
    match = re.search(r'function IsSilentUpdate:\s*Boolean;\s*begin(.*?)end;',
                      code, re.S)
    assert match, 'IsSilentUpdate must gate the [Run] entry'
    assert re.search(r"\{param:UPDATE\|0\}", match.group(1)), \
        "IsSilentUpdate must read {param:UPDATE|0}"
    assert "'1'" in match.group(1)


def test_no_braces_app_id_anywhere_in_repo():
    """Nothing (docs, workflow, updater, tests) may assume a braced AppId."""
    import pathlib

    repo_root = os.path.dirname(os.path.dirname(ISS))
    skip_dirs = {'.git', '.venv', 'vendor', 'build', 'dist',
                 '__pycache__', '.pytest_cache', '.ruff_cache', 'node_modules'}
    # The test file itself carries the literal as a match target.
    this_file = os.path.relpath(os.path.abspath(__file__), repo_root)
    offenders = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = [d for d in dirnames if d not in skip_dirs]
        for name in filenames:
            if name.endswith(('.pyc', '.lock', '.png', '.jpg', '.ico',
                              '.zip', '.whl')):
                continue
            path = os.path.join(dirpath, name)
            if os.path.normpath(path) == os.path.normpath(
                    os.path.join(repo_root, this_file)):
                continue
            try:
                with open(path, encoding='utf-8', errors='ignore') as handle:
                    text = handle.read()
            except OSError:
                continue
            if '{{EasyMathLang}}' in text:
                offenders.append(os.path.relpath(path, repo_root))
    assert offenders == [], (
        f'braces AppId still referenced in: {offenders} '
        f'(AppId is now exactly the AppName)')


def test_setup_ships_third_party_licenses(iss_text):
    # MIT project, vendored CeTZ is LGPL-3.0-or-later: the notices file
    # must be installed alongside the binaries.
    assert "THIRD_PARTY_LICENSES" in iss_text


# ----------------------------------------------------------------------
# Optional symbolic engine component
# ----------------------------------------------------------------------

def _section(iss_text, name):
    match = re.search(
        rf'(?ms)^\[{re.escape(name)}\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert match, f'no [{name}] section found'
    return match.group(1)


def test_symbolic_component_is_optional_and_described(iss_text):
    entries = [line.strip() for line in _section(iss_text, 'Components')
               .splitlines()
               if line.strip() and not line.strip().startswith(';')]
    entry = next(e for e in entries if re.search(r'(?i)\bName:\s*"symbolic"', e))
    assert 'Symbolic engine (SymPy)' in entry
    assert 'MB' in entry, 'the component must mention its size cost'
    # "unchecked" is a [Tasks] flag, not a [Components] one (ISCC rejects it).
    # Without a Types entry the component is unchecked by default.
    assert not re.search(r'(?i)\bunchecked\b', entry)
    assert not re.search(r'(?i)\bTypes:', entry)


def test_setup_defines_a_custom_type_for_component_overrides(iss_text):
    # Inno ignores /COMPONENTS unless a custom type is defined.
    types = _section(iss_text, 'Types')
    assert re.search(
        r'(?im)^Name:\s*"custom".*Flags:\s*iscustom', types)


def test_symbolic_addon_installs_beside_the_cli(iss_text):
    entries = [e for e in _files_entries(iss_text)
               if re.search(r'(?i)dist[\\/]symbolic', e)]
    assert len(entries) == 1, entries
    entry = entries[0]
    assert _dest_dir(entry) == r'{app}\bin\symbolic'
    assert re.search(r'(?i)\bComponents:\s*symbolic\b', entry)


def test_symbolic_addon_is_cleaned_on_install_and_uninstall(iss_text):
    for section in ('InstallDelete', 'UninstallDelete'):
        text = _section(iss_text, section)
        assert re.search(
            r'(?i)Name:\s*"\{app\}\\bin\\symbolic"', text), \
            f'[{section}] must remove {app}\\bin\\symbolic'


# ----------------------------------------------------------------------
# Shared PyInstaller _internal directory (onedir layout)
# ----------------------------------------------------------------------

def _files_entries(iss_text):
    section = re.search(
        r'(?ms)^\[Files\]\s*\n(.*?)(?=^\[|\Z)', iss_text)
    assert section, 'no [Files] section found'
    return [line.strip() for line in section.group(1).splitlines()
            if line.strip() and not line.strip().startswith(';')]


def _internal_entries(iss_text):
    entries = [e for e in _files_entries(iss_text)
               if re.search(r'(?i)_internal\\\*', e)]
    assert entries, 'no [Files] entry copies the shared _internal directory'
    return entries


def _dest_dir(entry):
    match = re.search(r'(?i)\bDestDir:\s*"([^"]+)"', entry)
    assert match, f'[Files] entry has no DestDir: {entry}'
    # Inno Setup paths are case-insensitive; tolerate '/' and trailing
    # backslashes so a cosmetic rewrite does not slip past the guard.
    dest = match.group(1).replace('/', '\\').lower().rstrip('\\')
    return dest


def test_internal_dir_installs_as_bin_internal(iss_text):
    """``_internal\\*`` must install to ``{app}\\bin\\_internal``.

    The PyInstaller onedir bootloader loads the shared runtime from
    ``<exe dir>\\_internal``; anything else breaks every installed
    executable.
    """
    for entry in _internal_entries(iss_text):
        assert _dest_dir(entry) == r'{app}\bin\_internal', (
            f'_internal must install to {{app}}\\bin\\_internal '
            f'(got: {_dest_dir(entry)})')


def test_internal_dir_is_not_flattened_into_bin(iss_text):
    """No ``[Files]`` entry may send ``_internal\\*`` to plain ``{app}\\bin``.

    That was the v6.0.0/v7.0.0 layout bug: the contents of ``_internal\\*``
    landed directly in ``bin\\`` (python312.dll next to the exes), so
    every installed .exe failed with "Failed to load Python DLL ...
    LoadLibrary: The specified module could not be found."
    """
    for entry in _files_entries(iss_text):
        if not re.search(r'(?i)_internal\\\*', entry):
            continue
        assert _dest_dir(entry) != r'{app}\bin', (
            f'_internal\\* must not install to plain {{app}}\\bin: {entry}')
