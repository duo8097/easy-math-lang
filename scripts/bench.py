#!/usr/bin/env python3
"""Repeatable performance measurements for easy-math-lang.

Everything here is measured, not guessed. The script reports median and
minimum wall time over several runs, plus peak RSS for a large document.
Use it before and after a performance change; see ``docs/performance.md``.

Examples::

    uv run python scripts/bench.py
    uv run python scripts/bench.py --runs 9 --json perf.json
    uv run python scripts/bench.py --profile

The ``--profile`` flag also writes ``cProfile`` statistics for the
translation step to ``tempfile.gettempdir()/ezmath-bench.prof`` (printed
when profiling) and prints the top functions.
"""

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / 'src'
DRAW_EXAMPLE = (REPO_ROOT / 'examples' / '03-advanced'
                / '01-constrained-draw.ezmath')
PROFILE_PATH = Path(tempfile.gettempdir()) / 'ezmath-bench.prof'
IMPORT_TARGETS = {
    'cli': 'import compiler.pipeline',
    'lsp': 'import lsp.server',
    'editor': 'import editor.main_window',
}


def _env():
    """Subprocess environment: src/ on PYTHONPATH, Qt offscreen."""
    env = dict(os.environ)
    env['PYTHONPATH'] = str(SRC_DIR) + os.pathsep + env.get('PYTHONPATH', '')
    env['QT_QPA_PLATFORM'] = 'offscreen'
    return env


def _stats(samples):
    """Median/min/max in milliseconds for *samples* (seconds)."""
    return {
        'median_ms': round(statistics.median(samples) * 1000.0, 3),
        'min_ms': round(min(samples) * 1000.0, 3),
        'max_ms': round(max(samples) * 1000.0, 3),
        'runs': len(samples),
    }


def _timed(fn, runs, warmups=1):
    """Time *fn* over *runs* runs (after *warmups*) and summarize."""
    for _ in range(warmups):
        fn()
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return _stats(samples)


# ----------------------------------------------------------------------
# Corpora
# ----------------------------------------------------------------------

def _repeat_block(header, body, count):
    """*header* followed by *count* copies of *body* (``{i}`` = index)."""
    parts = [header]
    for index in range(count):
        parts.append(body.replace('{i}', str(index)))
    return '\n'.join(parts) + '\n'


SMALL = '''\\
*define(width = 12)
<area> = calc(<width> * <width>)
The area is <area> and the ratio is *frac(3 ; 4).
Inline \\\\alpha + *sqrt(x)\\\\ and a -> b.
'''

_CORPUS_HEADER = '*define(width = 12)\n<area> = calc(<width> * <width>)'
_CORPUS_BODY = ('Row {i}: value <area>, *frac(3 ; 4), *sqrt(x), a -> b, '
                '*alpha.\n'
                'Math: \\\\sum(i = 1 ; n ; i)\\\\ and *table(a | b; c | d).')

MEDIUM = _repeat_block(_CORPUS_HEADER, _CORPUS_BODY, 80)

LARGE = _repeat_block(_CORPUS_HEADER, _CORPUS_BODY, 600)


def _write_corpora(directory):
    """Write the small/medium/large corpora (plus *draw) into *directory*."""
    cases = {'small': SMALL, 'medium': MEDIUM, 'large': LARGE}
    paths = {}
    for name, source in cases.items():
        path = Path(directory) / f'{name}.ezmath'
        path.write_text(source, encoding='utf-8')
        paths[name] = path
    if DRAW_EXAMPLE.is_file():
        draw = Path(directory) / 'draw.ezmath'
        shutil.copyfile(DRAW_EXAMPLE, draw)
        paths['draw'] = draw
    return paths


# ----------------------------------------------------------------------
# In-process measurements
# ----------------------------------------------------------------------

def _stub_typst():
    """A no-op Typst backend for translation-only timings."""
    return type('_BenchStub', (),
                {'compile': staticmethod(lambda *a, **k: None)})()


@contextlib.contextmanager
def _quiet_output():
    """Suppress stdout/stderr (compiler progress chatter) in the block."""
    with (contextlib.redirect_stdout(io.StringIO()),
          contextlib.redirect_stderr(io.StringIO())):
        yield


def _quiet_compile(compile_ezmath, pipeline, src, out):
    """Translate *src* to *out* with the Typst backend stubbed out."""
    old = pipeline.typst
    pipeline.typst = _stub_typst()
    try:
        with _quiet_output():
            compile_ezmath(str(src), str(out))
    finally:
        pipeline.typst = old


def measure_translation(paths, runs, profile=False):
    """ezmath -> Typst source only (Typst backend stubbed)."""
    from compiler import pipeline
    from compiler.pipeline import compile_ezmath

    results = {}
    for name, src in paths.items():
        tmp = Path(tempfile.mkdtemp(prefix=f'ezmath-bench-{name}-'))
        try:
            out = tmp / 'out.pdf'

            def run():
                _quiet_compile(compile_ezmath, pipeline, src, out)

            results[name] = _timed(run, runs)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    if profile:
        import cProfile
        import pstats

        src = paths['large']
        tmp = Path(tempfile.mkdtemp(prefix='ezmath-bench-prof-'))
        try:
            def run():
                _quiet_compile(compile_ezmath, pipeline, src, tmp / 'out.pdf')

            cProfile.runctx('run()', globals(), locals(), str(PROFILE_PATH))
            stats = pstats.Stats(str(PROFILE_PATH)).strip_dirs()
            stats.sort_stats('tottime').print_stats(25)
            print(f'profile written to {PROFILE_PATH}')
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return results


def _render_once(typ_file, output, fmt, ppi=None, package_path=None):
    """Render through the pipeline helper when present, else typst.compile."""
    from compiler import pipeline

    helper = getattr(pipeline, 'render_typst_file', None)
    if helper is not None:
        helper(str(typ_file), str(output), fmt=fmt, ppi=ppi,
               package_path=package_path)
        return
    import typst
    kwargs = {'format': fmt, 'ignore_system_fonts': True}
    if ppi is not None:
        kwargs['ppi'] = ppi
    if package_path:
        kwargs['package_path'] = package_path
    typst.compile(str(typ_file), str(output), **kwargs)


def measure_render(paths, runs):
    """Typst source -> PDF and SVG, measured separately from translation."""
    from compiler.pipeline import compile_ezmath
    from typst_bundle import vendored_packages_dir

    package_path = vendored_packages_dir()
    results = {}
    for name in ('medium', 'draw'):
        src = paths.get(name)
        if src is None:
            continue
        tmp = Path(tempfile.mkdtemp(prefix=f'ezmath-render-{name}-'))
        try:
            with _quiet_output():
                compile_ezmath(str(src), str(tmp / 'out.pdf'))
            # compile_ezmath writes <stem>.typ next to the source copy;
            # render the source we just generated.
            generated = tmp / f'{name}.typ'
            if not generated.is_file():
                generated = Path(str(src.with_suffix('.typ')))
            for fmt, suffix in (('pdf', 'pdf'), ('svg', 'svg')):
                out = tmp / f'render.{suffix}'
                if fmt == 'svg':
                    # Typst needs a page pattern for multi-page SVG.
                    out = tmp / 'render-{p}.svg'

                def run(out=out, fmt=fmt):
                    _render_once(generated, out, fmt,
                                 package_path=package_path)

                results[f'{name}_{fmt}'] = _timed(run, runs)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return results


def measure_end_to_end(runs):
    """A real compile (translation + Typst) of a medium document."""
    from compiler.pipeline import compile_ezmath

    tmp = Path(tempfile.mkdtemp(prefix='ezmath-e2e-'))
    try:
        src = tmp / 'medium.ezmath'
        src.write_text(MEDIUM, encoding='utf-8')
        index = [0]

        def run():
            # Unique source keeps the content cache from hiding render cost.
            index[0] += 1
            src.write_text(f'{MEDIUM}// run {index[0]}\n', encoding='utf-8')
            with _quiet_output():
                compile_ezmath(str(src), str(tmp / 'out.pdf'))

        return _timed(run, runs)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run_python(code, *extra_args, text=False):
    """Run *code* in a fresh interpreter; return the CompletedProcess."""
    return subprocess.run(
        [sys.executable, *extra_args, '-c', code],
        capture_output=True, text=text, cwd=REPO_ROOT, env=_env(),
        check=False,
    )


def _stderr_tail(proc):
    """Last 2000 chars of *proc*'s stderr, decoded leniently."""
    return proc.stderr.decode('utf-8', 'replace')[-2000:]


def _importtime(target, key):
    """Run ``-X importtime`` and return the top cumulative imports."""
    proc = _run_python(target, '-X', 'importtime', text=True)
    rows = []
    for line in proc.stderr.splitlines():
        match = re.match(r'import time:\s+(\d+) \|\s+(\d+) \|\s*(\S+)', line)
        if match:
            rows.append((int(match.group(2)), match.group(3)))
    rows.sort(reverse=True)
    return key, rows[:15]


def measure_startup(runs, skip_editor=False):
    """Cold import time for CLI, LSP and editor (fresh subprocesses)."""
    results = {}
    for name, target in IMPORT_TARGETS.items():
        def run(target=target):
            proc = _run_python(target)
            if proc.returncode != 0:
                raise RuntimeError(_stderr_tail(proc))

        results[f'import_{name}'] = _timed(run, runs, warmups=0)

    if skip_editor:
        return results

    # Editor window construction (offscreen): import + build the UI.
    script = (
        'import json, time;'
        'from PySide6 import QtWidgets;'
        'app = QtWidgets.QApplication([]);'
        't = time.perf_counter();'
        'from editor.main_window import MainWindow;'
        'w = MainWindow(start_lsp=False, no_save_prompt=True);'
        'elapsed = (time.perf_counter() - t) * 1000;'
        'w.close(); app.processEvents();'
        'print(json.dumps({"construct_ms": elapsed}))'
    )

    def construct_run():
        proc = _run_python(script)
        if proc.returncode != 0:
            raise RuntimeError(_stderr_tail(proc))

    results['editor_construct'] = _timed(construct_run, runs, warmups=0)
    return results


def measure_editor_latency(runs):
    """Offscreen keystroke -> preview updated (includes the debounce)."""
    try:
        from PySide6 import QtCore, QtWidgets
    except Exception as exc:  # pragma: no cover - optional dependency
        return {'editor_preview': {'skipped': str(exc)}}
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from editor.main_window import MainWindow

    window = MainWindow(start_lsp=False, no_save_prompt=True)
    window.show()
    window._preview_dock.show()
    app.processEvents()
    samples = []
    try:
        for index in range(runs):
            source = f'{MEDIUM}// preview {index}\n'
            loop = QtCore.QEventLoop()
            state = {'done': False}

            def finished(version, result):
                if version == window._preview_version:
                    state['done'] = True
                    loop.quit()

            window._preview_worker.finished.connect(finished)
            # A real edit: textChanged -> _schedule_preview() starts the
            # debounce timer; the measurement ends when that version's
            # render finishes (no forced refresh).
            started = time.perf_counter()
            window.editor.setPlainText(source)
            timer = QtCore.QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(loop.quit)
            timer.start(60_000)
            poll = QtCore.QTimer()
            poll.timeout.connect(lambda: loop.quit() if state['done'] else None)
            poll.start(10)
            loop.exec()
            poll.stop()
            timer.stop()
            window._preview_worker.finished.disconnect(finished)
            samples.append(time.perf_counter() - started)
            app.processEvents()
    finally:
        window.close()
    return {'editor_preview': _stats(samples)}


def measure_peak_memory(runs):
    """Peak RSS of a fresh process translating the large document."""
    script = '''
import contextlib, ctypes, io, json, os, sys, tempfile

def peak_mb():
    """Peak resident/working-set memory in megabytes."""
    if sys.platform == 'win32':
        # The resource module is Unix-only; GetProcessMemoryInfo gives
        # the same peak working-set figure without a third-party package.
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ('cb', wintypes.DWORD),
                ('PageFaultCount', wintypes.DWORD),
                ('PeakWorkingSetSize', ctypes.c_size_t),
                ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                ('PagefileUsage', ctypes.c_size_t),
                ('PeakPagefileUsage', ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL('kernel32')
        psapi = ctypes.WinDLL('psapi')
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if not psapi.GetProcessMemoryInfo(
                kernel32.GetCurrentProcess(), ctypes.byref(counters),
                counters.cb):
            raise OSError('GetProcessMemoryInfo failed')
        return counters.PeakWorkingSetSize / (1024.0 * 1024.0)
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # ru_maxrss is KiB on Linux and bytes on macOS.
    return rss / (1024.0 * 1024.0) if sys.platform == 'darwin' else rss / 1024.0

sys.path.insert(0, %r)
from compiler import pipeline
from compiler.pipeline import compile_ezmath
stub = type('S', (), {'compile': staticmethod(lambda *a, **k: None)})()
pipeline.typst = stub
source = %r
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, 'large.ezmath')
    open(path, 'w', encoding='utf-8').write(source)
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        compile_ezmath(path, os.path.join(d, 'out.pdf'))
print(json.dumps({'maxrss_mb': peak_mb()}))
''' % (str(SRC_DIR), LARGE)
    samples = []
    for _ in range(max(1, runs)):
        proc = _run_python(script)
        if proc.returncode != 0:
            return {'peak_rss_large': {'error': _stderr_tail(proc)}}
        samples.append(json.loads(proc.stdout)['maxrss_mb'])
    return {'peak_rss_large_mb': {
        'median': round(statistics.median(samples), 1),
        'min': round(min(samples), 1),
        'max': round(max(samples), 1),
        'runs': len(samples),
    }}


# ----------------------------------------------------------------------
# Report
# ----------------------------------------------------------------------

def _print_table(results):
    """Print one median/min/max row per measurement in *results*."""
    rows = []
    for group, values in results.items():
        if not isinstance(values, dict):
            continue
        if 'median_ms' in values:
            rows.append((group, values['median_ms'], values['min_ms'],
                         values.get('max_ms', '')))
        elif 'median' in values:
            rows.append((group, values['median'], values['min'], values['max']))
        else:
            for name, stats in values.items():
                if isinstance(stats, dict) and 'median_ms' in stats:
                    rows.append((f'{group}.{name}', stats['median_ms'],
                                 stats['min_ms'], stats['max_ms']))
    print(f'{"metric":34s} {"median":>10s} {"min":>10s} {"max":>10s}')
    print('-' * 68)
    for name, median, minimum, maximum in rows:
        print(f'{name:34s} {str(median):>10s} {str(minimum):>10s} '
              f'{str(maximum):>10s}')


def run(runs=5, profile=False, skip_editor=False):
    """Collect all measurements and return a JSON-friendly dict."""
    tmp = Path(tempfile.mkdtemp(prefix='ezmath-bench-'))
    try:
        paths = _write_corpora(tmp)
        # Memory goes first, on purpose: Linux copies the parent's
        # ru_maxrss high-water mark into a forked child, and exec does not
        # reset it. Once the in-process measurements below import Typst or
        # Qt (~100 MB), every later child would report at least that much.
        # Starting here keeps the number attributed to the translation
        # process itself.
        results = {
            'memory': measure_peak_memory(max(1, runs // 2)),
            'translation': measure_translation(paths, runs, profile=profile),
            'render': measure_render(paths, runs),
            'end_to_end': measure_end_to_end(runs),
            'startup': measure_startup(max(3, runs), skip_editor=skip_editor),
        }
        if not skip_editor:
            results.update(measure_editor_latency(max(3, runs)))
        results['importtime'] = dict(map(
            lambda item: _importtime(*item), IMPORT_TARGETS.items()))
        return results
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    """Parse arguments, run the benchmarks and print/save the results."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--runs', type=int, default=5,
                        help='timed runs per metric (default: 5)')
    parser.add_argument('--json', metavar='PATH',
                        help='write full results to PATH')
    parser.add_argument('--profile', action='store_true',
                        help='also profile the large translation')
    parser.add_argument('--skip-editor', action='store_true',
                        help='skip offscreen Qt measurements (preview and '
                             'window construction)')
    args = parser.parse_args(argv)
    sys.path.insert(0, str(SRC_DIR))
    results = run(args.runs, profile=args.profile,
                  skip_editor=args.skip_editor)
    _print_table(results)
    if args.json:
        Path(args.json).write_text(
            json.dumps(results, indent=2, sort_keys=True) + '\n',
            encoding='utf-8',
        )
        print(f'\nwrote {args.json}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
