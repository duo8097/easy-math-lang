"""pygls JSON-RPC wiring (stdio). Stdout is protocol-only; log to stderr."""

import logging
import os
import sys

from lsprotocol import types as lsp
from pygls.lsp.server import LanguageServer

from compiler.update import get_current_version

from . import analysis
from .document import DocumentStore

logger = logging.getLogger('easy-math-lsp')

#: Opt-in diagnostics for the frozen-server smoke test (and bug reports).
#: Off by default: stdout is the JSON-RPC channel, so traces go to stderr.
_TRACE = os.environ.get('EASYMATH_LSP_TRACE') == '1'


def _trace(message, *args):
    """Write one opt-in trace line to stderr (never stdout)."""
    if _TRACE:
        print('[lsp-trace] ' + (message % args if args else message),
              file=sys.stderr, flush=True)

SERVER_NAME = 'easy-math-lsp'
# Installed version; the single source of truth is pyproject.toml
# (compiler.update.get_current_version() reads it; frozen builds fall
# back to FALLBACK_VERSION).
SERVER_VERSION = get_current_version()

SUPPORTED_EXTENSIONS = ('.ezmath', '.eml')
SUPPORTED_LANGUAGE_IDS = {'easymath', 'easy-math-lang', 'ezmath', 'eml'}

_COMPLETION_KINDS = {
    'variable': lsp.CompletionItemKind.Variable,
    'constant': lsp.CompletionItemKind.Constant,
    'function': lsp.CompletionItemKind.Function,
    'keyword': lsp.CompletionItemKind.Keyword,
}

_SYMBOL_KINDS = {
    'define': lsp.SymbolKind.Constant,
    'variable': lsp.SymbolKind.Variable,
    'draw': lsp.SymbolKind.Function,
}

#: Recent published diagnostics, keyed by (uri, version, text).
_DIAG_CACHE_LIMIT = 8
#: Wait for a typing pause before analyzing (typing 10 chars should not
#: queue 10 full-document analyses). Must stay well below the editor's
#: 250 ms preview debounce so squiggles still feel immediate.
_DIAG_DEBOUNCE_S = 0.15


def is_supported(uri, language_id=None):
    """True when *uri* (or *language_id*) may be a supported .ezmath file."""
    if not isinstance(uri, str):
        return False
    low = uri.lower().split('?')[0].split('#')[0]
    if low.endswith(SUPPORTED_EXTENSIONS):
        return True
    if isinstance(language_id, str) and language_id.lower() in {
        s.lower() for s in SUPPORTED_LANGUAGE_IDS
    }:
        return True
    return False


def _coerce_int(value, default=0):
    """Best-effort int() for wire data; never raises."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_lsp_offset(line_text, code_point_offset):
    """Code-point offset -> LSP (UTF-16) offset for one line."""
    if not isinstance(line_text, str):
        return 0
    return len(line_text[:max(0, _coerce_int(code_point_offset))].encode('utf-16-le')) // 2


def _to_code_point_offset(line_text, utf16_offset):
    """LSP (UTF-16) offset -> code-point offset for one line."""
    if not isinstance(line_text, str):
        return 0
    target = max(0, _coerce_int(utf16_offset))
    index = units = 0
    while index < len(line_text) and units < target:
        units += 2 if ord(line_text[index]) > 0xFFFF else 1
        index += 1
    return index


def _line_at(lines, line):
    try:
        line = int(line)
    except (TypeError, ValueError):
        return ''
    return lines[line] if 0 <= line < len(lines) else ''


def _split_lines(text):
    return text.replace('\r\n', '\n').replace('\r', '\n').split('\n')


def _lsp_range(lines, line, start_cp, end_cp):
    line = _coerce_int(line, default=0)
    if line < 0:
        line = 0
    if lines and line >= len(lines):
        line = max(0, len(lines) - 1)
    text = _line_at(lines, line)
    return lsp.Range(
        start=lsp.Position(line=line, character=_to_lsp_offset(text, start_cp)),
        end=lsp.Position(line=line, character=_to_lsp_offset(text, end_cp)),
    )


def to_lsp_diagnostic(diag, lines):
    """Convert a raw diagnostic to a wire-protocol :class:`Diagnostic`.

    Maps the internal ``error``/``warning`` severity strings to the
    LSP enum; positions are converted from 0-based code points to
    UTF-16 code units.
    """
    severity = (
        lsp.DiagnosticSeverity.Error
        if diag.severity == 'error'
        else lsp.DiagnosticSeverity.Warning
    )
    return lsp.Diagnostic(
        range=_lsp_range(lines, diag.line, diag.start, diag.end),
        message=diag.message,
        severity=severity,
        source=SERVER_NAME,
    )


def _diagnostics_for(text, uri):
    """Wire diagnostics for *text* (may log and degrade on failure)."""
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    _trace('analyzing %s (%d chars)', uri, len(text))
    try:
        _base = analysis._uri_to_path(uri)
        _base_dir = os.path.dirname(_base) if _base else None
        result = [
            to_lsp_diagnostic(d, lines)
            for d in analysis.analyze_text(text, base_dir=_base_dir).diagnostics
        ]
        _trace('analysis finished for %s (%d diagnostic(s))',
               uri, len(result))
        return result
    except Exception:
        logger.exception('analyze_text failed for %s', uri)
        return [
            to_lsp_diagnostic(
                analysis.Diag(0, 0, len(lines[0]) if lines else 0,
                              'error',
                              'Analysis failed (see server log)'),
                lines,
            )
        ] if lines is not None else []


def analyze_and_publish(ls, store, uri, cache=None):
    """Analyze the stored document for *uri* and publish diagnostics.

    *cache* (an optional dict) memoizes the diagnostics for an exact
    ``(uri, version, text)`` triple. A duplicate notification — e.g. an
    out-of-order change the store rejected — then avoids re-running the
    whole analysis while still republishing the same result.
    """
    try:
        text, ver = store.snapshot(uri)
        if text is None:
            diags = []
            ver = None
        elif not isinstance(text, str):
            diags = []
        else:
            key = (uri, ver, text) if cache is not None else None
            if key is not None and cache is not None:
                diags = cache.get(key)
                if diags is None:
                    diags = cache[key] = _diagnostics_for(text, uri)
                    while len(cache) > _DIAG_CACHE_LIMIT:
                        cache.pop(next(iter(cache)))
            else:
                diags = _diagnostics_for(text, uri)
    except Exception:
        logger.exception('analyze_and_publish failed for %s', uri)
        try:
            ls.text_document_publish_diagnostics(
                lsp.PublishDiagnosticsParams(uri=uri, diagnostics=[])
            )
        except Exception:
            logger.exception('publish empty diagnostics failed for %s', uri)
        return
    try:
        if ver is None:
            params = lsp.PublishDiagnosticsParams(uri=uri, diagnostics=diags)
        else:
            params = lsp.PublishDiagnosticsParams(
                uri=uri, diagnostics=diags, version=ver
            )
        _trace('publishing %d diagnostic(s) for %s version %s',
               len(diags), uri, ver)
        ls.text_document_publish_diagnostics(params)
    except Exception:
        logger.exception('publish diagnostics failed for %s', uri)


def create_server():
    """Create the Easy Math Language server instance (for tests/stdio)."""
    server = LanguageServer(
        SERVER_NAME,
        SERVER_VERSION,
        text_document_sync_kind=lsp.TextDocumentSyncKind.Full,
    )
    store = DocumentStore()
    _support_cache = {}
    _diag_cache = {}
    _debounce = {}

    def _cancel_debounce(uri):
        handle = _debounce.pop(uri, None)
        if handle is not None:
            try:
                handle.cancel()
            except Exception:  # pragma: no cover - defensive
                pass

    def _schedule_analyze(ls, uri):
        """Analyze *uri* after a short pause (coalesces rapid edits)."""
        _cancel_debounce(uri)
        try:
            import asyncio
            loop = asyncio.get_running_loop()
        except RuntimeError:
            _trace('no running loop; analyzing %s immediately', uri)
            analyze_and_publish(ls, store, uri, _diag_cache)
            return

        def _fire():
            _debounce.pop(uri, None)
            _trace('debounce fired for %s', uri)
            try:
                analyze_and_publish(ls, store, uri, _diag_cache)
            except Exception:  # pragma: no cover - never kill the server
                logger.exception('debounced analysis failed for %s', uri)

        _trace('debounce scheduled for %s', uri)
        _debounce[uri] = loop.call_later(_DIAG_DEBOUNCE_S, _fire)

    def _cached_supported(uri):
        if uri in _support_cache:
            return _support_cache[uri]
        supported = is_supported(uri)
        _support_cache[uri] = supported
        return supported

    @server.feature(lsp.TEXT_DOCUMENT_DID_OPEN)
    def did_open(ls, params: lsp.DidOpenTextDocumentParams):
        """Handle open: store the document, then analyze if supported."""
        doc = params.text_document
        if not isinstance(doc.uri, str) or not isinstance(doc.text, str):
            logger.warning('didOpen with invalid uri/text; ignoring')
            return
        store.open(doc.uri, doc.text, doc.version)
        supported = is_supported(doc.uri, getattr(doc, 'language_id', None))
        _support_cache[doc.uri] = supported
        _cancel_debounce(doc.uri)
        if supported:
            analyze_and_publish(ls, store, doc.uri, _diag_cache)
        else:
            try:
                ls.text_document_publish_diagnostics(
                    lsp.PublishDiagnosticsParams(uri=doc.uri, diagnostics=[])
                )
            except Exception:
                logger.exception('publish empty diagnostics failed for %s', doc.uri)

    @server.feature(lsp.TEXT_DOCUMENT_DID_CHANGE)
    def did_change(ls, params: lsp.DidChangeTextDocumentParams):
        """Handle change: update the stored text, then republish diagnostics."""
        uri = params.text_document.uri
        if uri not in store:
            # Unknown URI (e.g. after restart): publish empty to avoid
            # stale squiggles on the client.
            try:
                ls.text_document_publish_diagnostics(
                    lsp.PublishDiagnosticsParams(uri=uri, diagnostics=[])
                )
            except Exception:
                logger.exception('publish empty diagnostics failed for %s', uri)
            return
        if params.content_changes:
            # Full-sync only: drop any incremental (range) edit instead
            # of replacing the whole document with a fragment, but still
            # republish so the client never waits on stale diagnostics.
            last = params.content_changes[-1]
            if getattr(last, 'range', None) is not None or getattr(
                last, 'rangeLength', None
            ) is not None:
                logger.warning('ignoring incremental edit for %s (full sync)', uri)
                supported = _support_cache.get(uri, is_supported(uri))
                _support_cache[uri] = supported
                if supported:
                    _schedule_analyze(ls, uri)
                return
            new_text = last.text
            if isinstance(new_text, str):
                store.update(uri, new_text,
                             params.text_document.version)
        supported = _support_cache.get(uri, is_supported(uri))
        _support_cache[uri] = supported
        if supported:
            _schedule_analyze(ls, uri)

    @server.feature(lsp.TEXT_DOCUMENT_DID_CLOSE)
    def did_close(ls, params: lsp.DidCloseTextDocumentParams):
        """Handle close: forget the document and clear its diagnostics."""
        uri = params.text_document.uri
        store.close(uri)
        _support_cache.pop(uri, None)
        _cancel_debounce(uri)
        for key in [k for k in _diag_cache if k[0] == uri]:
            _diag_cache.pop(key, None)
        try:
            ls.text_document_publish_diagnostics(
                lsp.PublishDiagnosticsParams(uri=uri, diagnostics=[])
            )
        except Exception:
            logger.exception('publish empty diagnostics failed for %s', uri)

    @server.feature(
        lsp.TEXT_DOCUMENT_COMPLETION,
        lsp.CompletionOptions(trigger_characters=['<', '*']),
    )
    def completion(ls, params: lsp.CompletionParams):
        """Handle completion requests for variables and commands."""
        try:
            uri = params.text_document.uri
            text = store.get(uri)
            if text is None or not _cached_supported(uri):
                return lsp.CompletionList(is_incomplete=False, items=[])
            pos = params.position
            try:
                line = int(pos.line)
                character_raw = int(pos.character)
            except (TypeError, ValueError):
                return lsp.CompletionList(is_incomplete=False, items=[])
            lines = _split_lines(text)
            character = _to_code_point_offset(_line_at(lines, line), character_raw)
            _base = analysis._uri_to_path(uri)
            _base_dir = os.path.dirname(_base) if _base else None
            items = [
                lsp.CompletionItem(
                    label=item['label'],
                    kind=_COMPLETION_KINDS.get(item['kind']),
                    detail=item.get('detail'),
                )
                for item in analysis.complete(text, line, character,
                                             base_dir=_base_dir)
            ]
            return lsp.CompletionList(is_incomplete=False, items=items)
        except Exception:
            logger.exception('completion failed')
            return lsp.CompletionList(is_incomplete=False, items=[])

    @server.feature(lsp.TEXT_DOCUMENT_HOVER)
    def hover(ls, params: lsp.HoverParams):
        """Handle hover requests: return help text for a position."""
        try:
            uri = params.text_document.uri
            text = store.get(uri)
            if text is None or not _cached_supported(uri):
                return None
            pos = params.position
            try:
                line = int(pos.line)
                character_raw = int(pos.character)
            except (TypeError, ValueError):
                return None
            lines = _split_lines(text)
            if line < 0 or (lines and line >= len(lines)):
                return None
            character = _to_code_point_offset(_line_at(lines, line), character_raw)
            _base = analysis._uri_to_path(uri)
            _base_dir = os.path.dirname(_base) if _base else None
            found = analysis.hover(text, line, character, base_dir=_base_dir)
            if found is None:
                return None
            return lsp.Hover(
                contents=lsp.MarkupContent(
                    kind=lsp.MarkupKind.Markdown, value=found['value']
                ),
                range=_lsp_range(lines, line, found['start'], found['end']),
            )
        except Exception:
            logger.exception('hover failed')
            return None

    @server.feature(lsp.TEXT_DOCUMENT_DOCUMENT_SYMBOL)
    def document_symbol(ls, params: lsp.DocumentSymbolParams):
        """Handle outline requests: return symbols for the document."""
        try:
            uri = params.text_document.uri
            text = store.get(uri)
            if text is None or not _cached_supported(uri):
                return []
            lines = _split_lines(text)
            return [
                lsp.SymbolInformation(
                    name=name,
                    kind=_SYMBOL_KINDS.get(kind, lsp.SymbolKind.Variable),
                    location=lsp.Location(
                        uri=uri,
                        range=_lsp_range(lines, line, start, end),
                    ),
                )
                for name, kind, line, start, end in analysis.document_symbols(text)
            ]
        except Exception:
            logger.exception('documentSymbol failed')
            return []

    return server


def _preload_windows_numpy():
    """Load NumPy on the startup thread before stdio is read.

    NumPy's first import initializes OpenBLAS from inside ``DllMain``.
    On Windows, doing that while another thread is blocked reading
    piped stdio can deadlock on the loader lock (numpy/numpy#24290),
    and a stdio language server always reads stdin on a worker thread.
    Loading NumPy here — before ``start_io()`` spawns that thread —
    keeps the later ``*draw`` analysis import a cache hit.
    """
    if sys.platform != 'win32':
        return
    try:
        import numpy  # noqa: F401
    except Exception:  # pragma: no cover - frozen builds include NumPy
        logger.exception('NumPy preload failed')


def main():
    """Run the language server over stdio (LSP process entry point)."""
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
    _preload_windows_numpy()
    if _TRACE:
        # A frozen server that stops answering should say where it is
        # stuck instead of leaving the smoke test with an empty stderr.
        import faulthandler
        faulthandler.dump_traceback_later(10, repeat=True)
    create_server().start_io()


if __name__ == '__main__':
    main()
