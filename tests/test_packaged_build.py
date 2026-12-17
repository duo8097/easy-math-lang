"""Tests against real PyInstaller binaries in ``dist/`` (opt-in, slow).

These tests catch exactly the class of bugs fixed in ``editor/paths.py``:
source runs work, but the frozen editor cannot start the frozen LSP and
cannot invoke the frozen compiler. They run against real onefile/onedir
builds, not mocks.

Prerequisites (Windows, from the repo root):

    powershell -ExecutionPolicy Bypass -File scripts/build_local.ps1
    $env:EASYMATH_RUN_BUILD_TESTS = '1'
    uv run pytest tests/test_packaged_build.py -v

Without the env var (or without ``dist/``) every test skips, so the normal
suite stays fast.
"""

import collections
import csv
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DIST = os.path.join(REPO_ROOT, 'dist')
EXE_SUFFIX = '.exe' if os.name == 'nt' else ''
# Shared PyInstaller onedir bundle (CLI + LSP + editor + one _internal).
SHARED_DIR = os.path.join(DIST, 'easy-math-lang')
LANG_EXE = os.path.join(SHARED_DIR, 'easy-math-lang' + EXE_SUFFIX)
LSP_EXE = os.path.join(SHARED_DIR, 'easy-math-lsp' + EXE_SUFFIX)
EDITOR_EXE = os.path.join(SHARED_DIR, 'easy-math-editor' + EXE_SUFFIX)
ALIAS_EXE = os.path.join(SHARED_DIR, 'ezmath' + EXE_SUFFIX)
EDITOR_INTERNAL = os.path.join(SHARED_DIR, '_internal')

RUN = os.environ.get('EASYMATH_RUN_BUILD_TESTS') == '1'

pytestmark = pytest.mark.skipif(
    not RUN, reason='set EASYMATH_RUN_BUILD_TESTS=1 to run packaged-binary tests')


def _require_dist():
    missing = [p for p in (LANG_EXE, LSP_EXE, EDITOR_EXE, ALIAS_EXE)
               if not os.path.isfile(p)]
    if missing:
        pytest.skip(
            f'missing build output (run scripts/build_binaries.py): {missing}')


# --------------------------------------------------------------------------
# Compiler binary
# --------------------------------------------------------------------------

def test_compiler_binary_compiles(tmp_path):
    _require_dist()
    probe = subprocess.run([LANG_EXE, '--help'], capture_output=True,
                           text=True, timeout=180)
    assert probe.returncode == 0, probe.stderr[-2000:]
    assert 'easy-math-lang' in probe.stdout.lower()

    src = tmp_path / 'doc.ezmath'
    src.write_text('<a> = 1\nSee <a>\n', encoding='utf-8')
    built = subprocess.run([LANG_EXE, str(src)], capture_output=True,
                           text=True, timeout=300, cwd=str(tmp_path))
    assert built.returncode == 0, built.stderr[-2000:]
    assert (tmp_path / 'doc.pdf').is_file()


def test_vendored_typst_packages_bundled():
    """The shared _internal/ must ship the vendored Typst packages."""
    _require_dist()
    sys.path.insert(0, os.path.join(REPO_ROOT, 'src'))
    from typst_bundle import TYPST_PACKAGES
    for name, version in TYPST_PACKAGES:
        package_dir = os.path.join(
            EDITOR_INTERNAL, 'typst-packages', 'preview', name, version)
        assert os.path.isdir(package_dir), (
            f'vendored package missing from the frozen bundle: {package_dir}')
        assert os.path.isfile(os.path.join(package_dir, 'typst.toml'))
        assert any(f.upper().startswith('LICENSE')
                   for f in os.listdir(package_dir)), package_dir


def test_frozen_compiler_draw_offline(tmp_path):
    """A *draw document must compile with no network access at all.

    The frozen CLI resolves @preview/cetz from the vendored bundle; the
    dead proxy turns any download attempt into a loud failure, and the
    redirected caches must stay empty afterwards.
    """
    _require_dist()
    src = tmp_path / 'draw.ezmath'
    src.write_text('*draw(\n'
                   '    *point(A = 0, 0)\n'
                   '    *point(B = 3, 4)\n'
                   '    *line(A ; B)\n'
                   ')\n', encoding='utf-8')
    out = tmp_path / 'draw.pdf'
    home = tmp_path / 'home'
    cache = tmp_path / 'cache'
    data = tmp_path / 'data'
    local = tmp_path / 'localappdata'
    roaming = tmp_path / 'appdata'
    for d in (home, cache, data, local, roaming):
        d.mkdir()
    env = dict(os.environ)
    env['HOME'] = str(home)
    env['USERPROFILE'] = str(home)
    env['XDG_CACHE_HOME'] = str(cache)
    env['XDG_DATA_HOME'] = str(data)
    env['LOCALAPPDATA'] = str(local)
    env['APPDATA'] = str(roaming)
    # typst downloads honor these proxy variables; a dead proxy makes any
    # network access fail loudly instead of silently succeeding.
    for var in ('http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY',
                'all_proxy', 'ALL_PROXY'):
        env[var] = 'http://127.0.0.1:9'
    result = subprocess.run([LANG_EXE, str(src), str(out)],
                            cwd=tmp_path, capture_output=True, text=True,
                            timeout=300, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert out.is_file() and out.stat().st_size > 0
    # Nothing may have been downloaded into the redirected caches.
    for base in (home, cache, data, local, roaming):
        assert not list(base.rglob('typst')), (
            f'typst cache/data appeared under {base} — the bundle was not used')


@pytest.mark.parametrize('fmt', ['pdf', 'png', 'svg'])
def test_frozen_alias_exports_plots(tmp_path, fmt):
    _require_dist()
    src = tmp_path / 'plots.ezmath'
    src.write_text('*plot(sin(x) ; -5 ; 5)\n*vec(3 ; 4)\n', encoding='utf-8')
    out = tmp_path / f'plots.{fmt}'
    result = subprocess.run(
        [ALIAS_EXE, str(src), str(out)],
        cwd=tmp_path, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stdout + result.stderr
    assert out.is_file() and out.stat().st_size > 0


@pytest.mark.parametrize('binary,excluded', [
    (LANG_EXE, ('PySide6', 'PyQt6', 'tkinter', 'sympy', 'mpmath')),
    (LSP_EXE, ('PySide6', 'PyQt6', 'tkinter', 'typst', 'matplotlib',
               'sympy', 'mpmath')),
])
def test_helpers_omit_unused_packages(binary, excluded):
    _require_dist()
    from PyInstaller.archive.readers import CArchiveReader
    archive = CArchiveReader(binary)
    modules = archive.open_embedded_archive('PYZ.pyz').toc
    for package in excluded:
        assert not any(m == package or m.startswith(package + '.') for m in modules)
        assert not any(m.replace('\\', '/').startswith(package + '/') for m in archive.toc)


@pytest.mark.skipif(os.name == 'nt', reason='POSIX process group cleanup')
def test_frozen_editor_starts(tmp_path):
    """The stripped Qt/PDF modules must still load when opening a document."""
    _require_dist()
    import signal
    src = tmp_path / 'preview-probe.ezmath'
    src.write_text('*plot(sin(x) ; -5 ; 5)\n*vec(3 ; 4)\n', encoding='utf-8')
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', TMPDIR=str(tmp_path),
               XDG_CONFIG_HOME=str(tmp_path / 'config'))
    # A file avoids PIPE buffers filling up while Qt/LSP diagnostics are emitted.
    with (tmp_path / 'editor.log').open('w+') as log:
        editor = subprocess.Popen(
            [EDITOR_EXE, '--no-save-prompt', str(src)], env=env,
            stdout=log, stderr=log, start_new_session=True)
        try:
            try:
                editor.wait(timeout=5)
            except subprocess.TimeoutExpired:
                return
            log.seek(0)
            pytest.fail('Frozen editor exited during startup: ' + log.read()[-4000:])
        finally:
            try:
                os.killpg(editor.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            editor.wait(timeout=15)


# --------------------------------------------------------------------------
# REPL symbolic add-on
# --------------------------------------------------------------------------

def _run_repl(text, env=None):
    """Feed lines to the frozen REPL and return the completed process."""
    _require_dist()
    run_env = dict(os.environ)
    run_env.pop('EASYMATH_SYMBOLIC_PATH', None)
    if env:
        run_env.update(env)
    return subprocess.run(
        [LANG_EXE, 'repl', '--no-prompt', '--no-history'],
        input=text, capture_output=True, text=True, timeout=300,
        env=run_env)


def test_frozen_repl_without_symbolic_addon():
    """Numeric stays available; symbolic explains how to install it."""
    beside = os.path.join(SHARED_DIR, 'symbolic')
    if os.path.isdir(beside):
        pytest.skip('a symbolic add-on is installed beside the frozen CLI')
    result = _run_repl('diff(x^2, x)\n1 + 1\n:quit\n')
    assert result.returncode == 0, result.stderr
    combined = result.stdout + result.stderr
    assert 'Symbolic engine (SymPy)' in combined
    assert 'EASYMATH_SYMBOLIC_PATH' in combined
    assert '2' in result.stdout


def test_frozen_repl_with_symbolic_addon():
    """diff/solve work when EASYMATH_SYMBOLIC_PATH points at the add-on."""
    addon_dir = os.path.join(DIST, 'symbolic')
    if not os.path.isfile(os.path.join(addon_dir, 'manifest.json')):
        pytest.skip('build the symbolic add-on first '
                    '(scripts/build_symbolic_addon.py)')
    result = _run_repl(
        'diff(x^2, x)\nsolve(x^2 = 4, x)\n:quit\n',
        env={'EASYMATH_SYMBOLIC_PATH': addon_dir})
    assert result.returncode == 0, result.stderr
    assert '2*x' in result.stdout
    assert 'x = -2, x = 2' in result.stdout


# --------------------------------------------------------------------------
# LSP binary (stdio handshake against the frozen server)
# --------------------------------------------------------------------------

class _FrozenClient:
    def __init__(self, argv):
        env = dict(os.environ)
        # The server only emits these when asked; they make a frozen
        # failure explain itself instead of showing a bare queue.Empty.
        env['EASYMATH_LSP_TRACE'] = '1'
        self.proc = subprocess.Popen(
            argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=REPO_ROOT, env=env)
        self._incoming = queue.Queue()
        # Large enough to keep the opt-in traces when faulthandler dumps
        # a stuck server's stacks several times.
        self._stderr = collections.deque(maxlen=2000)
        self._next_id = 0
        threading.Thread(target=self._read_loop, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()

    def _read_stderr(self):
        try:
            for raw in iter(self.proc.stderr.readline, b''):
                self._stderr.append(raw.decode('utf-8', 'replace').rstrip())
        except Exception:
            return

    def _stderr_tail(self):
        return '\n'.join(self._stderr) or '(server wrote nothing to stderr)'

    def _read_loop(self):
        try:
            while True:
                headers = {}
                while True:
                    line = self.proc.stdout.readline().decode('utf-8')
                    if not line:
                        return
                    line = line.strip()
                    if not line:
                        break
                    key, value = line.split(':', 1)
                    headers[key.strip().lower()] = value.strip()
                body = self.proc.stdout.read(int(headers['content-length']))
                self._incoming.put(json.loads(body.decode('utf-8')))
        except Exception:
            return

    def send(self, obj):
        body = json.dumps(obj).encode('utf-8')
        self.proc.stdin.write(
            f'Content-Length: {len(body)}\r\n\r\n'.encode('utf-8') + body)
        self.proc.stdin.flush()

    def request(self, method, params, timeout=180.0):
        self._next_id += 1
        rid = self._next_id
        self.send({'jsonrpc': '2.0', 'id': rid,
                   'method': method, 'params': params})
        return self.wait_for(lambda m: m.get('id') == rid,
                             f'{method} response', timeout)

    def notify(self, method, params):
        self.send({'jsonrpc': '2.0', 'method': method, 'params': params})

    def wait_for(self, predicate, what, timeout=180.0):
        deadline = time.time() + timeout
        stash = []
        try:
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    raise TimeoutError(
                        f'timed out waiting for {what}\n'
                        f'server stderr:\n{self._stderr_tail()}')
                try:
                    msg = self._incoming.get(timeout=remaining)
                except queue.Empty:
                    raise TimeoutError(
                        f'timed out waiting for {what}\n'
                        f'server stderr:\n{self._stderr_tail()}') from None
                if predicate(msg):
                    return msg
                stash.append(msg)
        finally:
            for msg in stash:
                self._incoming.put(msg)


def test_lsp_binary_full_session():
    """Frozen LSP must serve initialize/diagnostics/shutdown (bundled compiler)."""
    _require_dist()
    client = _FrozenClient([LSP_EXE])
    try:
        init = client.request('initialize', {
            'processId': None, 'capabilities': {}, 'rootUri': None})
        assert init['result'].get('serverInfo', {}).get('name') == 'easy-math-lsp'
        client.notify('initialized', {})

        uri = 'file:///frozen-probe.ezmath'
        client.notify('textDocument/didOpen', {'textDocument': {
            'uri': uri, 'languageId': 'easymath', 'version': 1,
            'text': 'See <oops>\n'}})
        diags = client.wait_for(
            lambda m: m.get('method') == 'textDocument/publishDiagnostics'
            and m.get('params', {}).get('uri') == uri,
            'diagnostics from frozen server')
        assert any('oops' in d['message']
                   for d in diags['params']['diagnostics'])

        client.notify('textDocument/didChange', {
            'textDocument': {'uri': uri, 'version': 2},
            'contentChanges': [{'text': '*draw(\n*point(A = 0, 0)\n'
                                '*point(B = 3, 4)\n*length(A ; B)\n)\n'}],
        })
        geometry = client.wait_for(
            lambda m: m.get('method') == 'textDocument/publishDiagnostics'
            and m.get('params', {}).get('uri') == uri, 'geometry diagnostics',
            timeout=60.0)
        assert geometry['params']['diagnostics'] == []

        resp = client.request('shutdown', None)
        assert resp.get('result') is None
        client.notify('exit', None)
        assert client.proc.wait(timeout=120) == 0
    finally:
        try:
            if client.proc.poll() is None:
                client.proc.kill()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Editor binary: must stay up and spawn the bundled LSP (the reported bug)
# --------------------------------------------------------------------------

def _lsp_pids():
    try:
        out = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq easy-math-lsp.exe',
             '/FO', 'CSV', '/NH'],
            capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return set()
    pids = set()
    for row in csv.reader(out.splitlines()):
        if len(row) >= 2 and row[0].lower() == 'easy-math-lsp.exe':
            try:
                pids.add(int(row[1]))
            except ValueError:
                pass
    return pids


@pytest.fixture()
def installer_layout():
    """Replicate the installer tree inside ``dist/``: ``bin/*.exe``.

    The frozen editor lives in the shared bundle dir (``dist/easy-math-lang``),
    so its sibling lookup probes the bundle dir and the installer-style
    ``dist/bin`` copy. Copying the small onedir tool exes plus the shared
    ``_internal`` there exercises exactly the installer-layout branch.
    Removed again on teardown.
    """
    _require_dist()
    bin_dir = os.path.join(DIST, 'bin')
    os.makedirs(bin_dir, exist_ok=True)
    for exe in (LANG_EXE, LSP_EXE):
        shutil.copy(exe, os.path.join(bin_dir, os.path.basename(exe)))
        shutil.copytree(EDITOR_INTERNAL, os.path.join(bin_dir, '_internal'),
                        dirs_exist_ok=True)
    yield {'bin_dir': bin_dir,
           'lsp': os.path.join(bin_dir, 'easy-math-lsp.exe')}
    shutil.rmtree(bin_dir, ignore_errors=True)


@pytest.mark.skipif(os.name != 'nt', reason='uses Windows tasklist/taskkill')
def test_frozen_editor_spawns_bundled_lsp(installer_layout, tmp_path):
    _require_dist()
    env = dict(os.environ)
    env['QT_QPA_PLATFORM'] = 'offscreen'
    env.pop('EASYMATH_LSP_EXE', None)
    env.pop('EASYMATH_COMPILER_EXE', None)

    before = _lsp_pids()
    editor = subprocess.Popen(
        [EDITOR_EXE], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        cwd=str(tmp_path), env=env)
    try:
        # 1. The frozen editor must not crash on startup (missing Qt
        #    plugins / modules used to kill it within seconds).
        time.sleep(20)
        assert editor.poll() is None, \
            f'frozen editor exited early with code {editor.poll()}'

        # 2. It must have spawned the bundled LSP next to itself.
        deadline = time.time() + 150
        spawned = set()
        while time.time() < deadline:
            spawned = _lsp_pids() - before
            if spawned:
                break
            assert editor.poll() is None, \
                f'frozen editor died (code {editor.poll()}) while starting LSP'
            time.sleep(5)
        assert spawned, \
            'frozen editor never spawned easy-math-lsp.exe (see editor/paths.py)'
    finally:
        try:
            if editor.poll() is None:
                editor.terminate()
                try:
                    editor.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    editor.kill()
        finally:
            for pid in _lsp_pids() - before:
                try:
                    subprocess.run(['taskkill', '/PID', str(pid), '/F'],
                                   capture_output=True, timeout=60)
                except Exception:
                    pass


@pytest.mark.skipif(not sys.platform.startswith('linux'),
                    reason='fcitx5 bundle assertion is Linux-only')
def test_fcitx5_plugin_bundled_and_resolvable():
    """The frozen Linux bundle ships the CI-built fcitx5 Qt plugin.

    Built from source against PySide6's Qt in CI (see build-installers.yml),
    and expected inside ``_internal/PySide6/Qt/plugins/platforminputcontexts``.
    ``ldd`` must resolve every library (the bundle ships the Qt libs; the
    xkbcommon/GL libs come from the OS).
    """
    _require_dist()
    plugin = os.path.join(EDITOR_INTERNAL, 'PySide6', 'Qt', 'plugins',
                          'platforminputcontexts',
                          'libfcitx5platforminputcontextplugin.so')
    assert os.path.isfile(plugin), (
        f'fcitx5 plugin missing from the frozen bundle: {plugin}\n'
        'Linux builds are expected to bundle it (EASYMATH_FCITX5_PLUGIN in CI, '
        'or a matching system plugin on Arch).')
    ldd = shutil.which('ldd')
    if ldd is None:
        pytest.skip('ldd not available')
    # The bundle's Qt libraries live in _internal, not in the system
    # linker path (Qt resolves them in-process when loading the plugin);
    # point LD_LIBRARY_PATH at them for the resolution check.
    qt_lib = os.path.join(EDITOR_INTERNAL, 'PySide6', 'Qt', 'lib')
    env = dict(os.environ)
    env['LD_LIBRARY_PATH'] = os.pathsep.join(
        p for p in (qt_lib, env.get('LD_LIBRARY_PATH', '')) if p)
    out = subprocess.run([ldd, plugin], capture_output=True, text=True,
                         timeout=60, env=env).stdout
    assert 'not found' not in out, f'unresolved libraries:\n{out}'
