"""Async LSP client over a QProcess running ``easy-math-lsp``.

The Qt event loop is never blocked: process output is parsed incrementally
(partial messages and several messages per read are handled by
:mod:`..protocol`), responses are matched to requests by id, and every
request has a timeout.  UI code talks to :class:`LspClient` only through
signals and the small ``*_async`` convenience wrappers.
"""

import itertools
import sys

from PySide6 import QtCore

from . import protocol
from .paths import resolve_lsp_command


class LspClient(QtCore.QObject):
    """JSON-RPC/LSP client speaking to an ``easy-math-lsp`` child process."""

    connected = QtCore.Signal()
    server_started = QtCore.Signal()
    disconnected = QtCore.Signal(int)          # exit code
    process_error = QtCore.Signal(str)         # human-readable problem
    protocol_error = QtCore.Signal(str)        # malformed inbound data
    notification_received = QtCore.Signal(str, dict)  # (method, params)
    diagnostics_received = QtCore.Signal(str, list, object)  # (uri, [diagnostics], version)
    response_received = QtCore.Signal(object, object, object)  # (id, result, error)

    def __init__(self, command, parent=None, default_timeout_ms=10000):
        super().__init__(parent)
        self._command = command
        self._default_timeout_ms = default_timeout_ms
        self._process = None
        self._framing = protocol.FramingBuffer()
        self._ids = itertools.count(1)
        self._pending = {}  # id -> (callback, QTimer)
        self._stop_timer = None  # watchdog started by _finish_stop
        self._state = 'stopped'  # stopped|starting|connected|stopping

    def _cancel_stop_timer(self):
        """Stop and release the exit watchdog, if it is still armed."""
        timer, self._stop_timer = self._stop_timer, None
        if timer is None:
            return
        try:
            timer.stop()
            timer.deleteLater()
        except RuntimeError:  # Qt object already deleted
            pass

    # ------------------------------------------------------------------
    # Process lifecycle
    # ------------------------------------------------------------------
    @property
    def state(self):
        """Current server lifecycle state (``stopped``/``starting``/``connected``/``stopping``)."""
        return self._state

    def is_connected(self):
        """True while the server is running and initialized."""
        return self._state == 'connected'

    def start(self):
        """Launch the server process without blocking.

        Returns False only when the launch itself cannot be attempted;
        startup failures surface asynchronously via ``process_error`` and
        the ``server_started`` signal (emitted on QProcess.started).
        """
        if self._state != 'stopped':
            # A previous start may have died (FailedToStart) while the
            # state stayed 'starting': allow retry when no live process
            # exists instead of deadlocking future restarts.
            if self._process is not None:
                try:
                    alive = self._process.state() != QtCore.QProcess.NotRunning
                except RuntimeError:  # Qt object already deleted
                    alive = False
                if alive:
                    return True
                try:
                    self._process.deleteLater()
                except RuntimeError:
                    pass
            self._process = None
            self._state = 'stopped'
        # A fresh server speaks fresh frames: drop any partial frame left
        # over from a dying server so its first frames parse cleanly.
        self._framing = protocol.FramingBuffer()
        try:
            process = QtCore.QProcess(self)
            process.readyReadStandardOutput.connect(self._on_ready_read)
            try:
                process.readyReadStandardError.connect(self._on_ready_read)
            except (AttributeError, RuntimeError):
                pass
            process.started.connect(self._on_started)
            process.finished.connect(self._on_finished)
            process.errorOccurred.connect(self._on_process_error)
            self._process = process
            self._state = 'starting'
            if not self._command:
                raise IndexError('empty LSP command')
            process.start(self._command[0], self._command[1:])
        except Exception as e:  # noqa: BLE001 - report, don't crash
            self._process = None
            self._state = 'stopped'
            self.process_error.emit(
                f'Could not start LSP server {" ".join(self._command)}: {e}')
            return False
        return True

    def stop(self):
        """Shut down with a proper handshake, never blocking the UI.

        Sends ``shutdown`` and, on its response (or timeout), ``exit``.
        A watchdog kills the process if it ignores ``exit``.  Completion
        is observable via the ``disconnected`` signal / ``state``.
        """
        process = self._process
        if process is None:
            self._state = 'stopped'
            return
        if self._state == 'stopping':
            return
        if self._state != 'connected':
            # Never initialized per LSP spec (initialize precedes
            # shutdown); kill immediately instead of a bogus handshake.
            self.abort()
            return
        self._state = 'stopping'
        self._fail_all_pending('client stopped')
        self.send_request('shutdown', None, self._finish_stop,
                          timeout_ms=3000)

    def _finish_stop(self, _result, _error):
        process = self._process
        self._process = None
        if process is not None:
            try:
                process.write(protocol.encode_message(
                    {'jsonrpc': '2.0', 'method': 'exit', 'params': None}))
            except Exception:  # noqa: BLE001 - already going away
                pass
            try:
                self._cancel_stop_timer()
                timer = QtCore.QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(lambda: self._ensure_reaped(process))
                timer.timeout.connect(timer.deleteLater)
                timer.start(2000)
                self._stop_timer = timer
            except RuntimeError:
                # Owner already deleted; reap synchronously.
                self._ensure_reaped(process)
        else:
            self._state = 'stopped'

    def _ensure_reaped(self, process):
        """Kill a process that ignored ``exit``; ``finished`` finalizes."""
        try:
            if process.state() != QtCore.QProcess.NotRunning:
                process.kill()
        except RuntimeError:  # Qt object already deleted
            pass

    def abort(self):
        """Kill the server process immediately (shutdown fallback).

        Marks the client stopped and emits ``disconnected`` so UI waiting
        on shutdown always terminates.
        """
        process, self._process = self._process, None
        self._cancel_stop_timer()
        self._fail_all_pending('client aborted')
        if process is not None:
            try:
                process.kill()
            except RuntimeError:  # Qt object already deleted
                pass
        self._state = 'stopped'
        self.disconnected.emit(-1)

    # ------------------------------------------------------------------
    # Low-level messaging (also used directly by tests)
    # ------------------------------------------------------------------
    def send_request(self, method, params, callback=None, timeout_ms=None):
        """Send a request; ``callback(result, error)`` runs on response."""
        request_id = next(self._ids)
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._on_timeout(request_id))
        if timeout_ms is None:
            timeout_ms = self._default_timeout_ms
        timer.start(timeout_ms)
        self._pending[request_id] = (callback, timer)
        if not self._send({'jsonrpc': '2.0', 'id': request_id,
                           'method': method, 'params': params}):
            self._pop_pending(request_id)
            if callback is not None:
                callback(None, {'message': 'LSP server is not running'})
        return request_id

    def send_notification(self, method, params):
        """Fire-and-forget notification (no response expected)."""
        if not self._send({'jsonrpc': '2.0', 'method': method, 'params': params}):
            self.process_error.emit(
                f'LSP notification {method!r} not sent (server not running)')

    def on_data_received(self, data):
        """Feed raw stdout bytes; dispatches complete messages."""
        messages, error = self._framing.feed_collect(data)
        for message in messages:
            self.dispatch_message(message)
        if error is not None:
            self.protocol_error.emit(f'Malformed LSP frame: {error}')

    def dispatch_message(self, message):
        """Route one decoded JSON-RPC message to the right handler.

        Responses (id, no method) are matched to pending requests;
        notifications (method, no id) are dispatched by method name;
        server->client requests get a MethodNotFound answer.
        """
        if not isinstance(message, dict):
            self.protocol_error.emit(
                f'Malformed LSP message (not an object): {message!r:.120}')
            return
        has_id = 'id' in message
        has_method = 'method' in message
        if has_id and not has_method:
            request_id = message.get('id')
            if not isinstance(request_id, (int, str)) or isinstance(request_id, bool):
                self.protocol_error.emit(
                    f'Malformed LSP response id: {request_id!r:.120}')
                return
            self._dispatch_response(message)
        elif has_method and not has_id:
            self._dispatch_notification(message)
        elif has_id and has_method:
            # Server-to-client request (e.g. window/workDoneProgress/create).
            # Surface it and answer MethodNotFound so the server never hangs.
            self._dispatch_notification(message)
            try:
                self._send({'jsonrpc': '2.0', 'id': message['id'],
                            'error': {'code': -32601, 'message': 'Method not found'}})
            except Exception:
                pass
        else:
            self.protocol_error.emit(f'LSP message is neither response '
                                     f'nor notification: {message!r:.120}')

    # ------------------------------------------------------------------
    # Convenience wrappers (all fire-and-forget except initialize)
    # ------------------------------------------------------------------
    def initialize(self, root_uri=None, callback=None):
        """Start the server handshake (``initialize`` then ``initialized``)."""

        def _done(result, error):
            if error is None:
                self.send_notification('initialized', {})
                self._state = 'connected'
                self.connected.emit()
            if callback is not None:
                callback(result, error)

        return self.send_request('initialize', {
            'processId': None,
            'capabilities': {},
            'rootUri': root_uri,
        }, _done)

    def did_open(self, uri, language_id, version, text):
        """Tell the server the document was opened (fire-and-forget)."""
        self.send_notification('textDocument/didOpen', {'textDocument': {
            'uri': uri, 'languageId': language_id,
            'version': version, 'text': text}})

    def did_change(self, uri, version, text):
        """Tell the server the document content changed (fire-and-forget)."""
        self.send_notification('textDocument/didChange', {
            'textDocument': {'uri': uri, 'version': version},
            'contentChanges': [{'text': text}]})

    def did_close(self, uri):
        """Tell the server the document was closed (fire-and-forget)."""
        self.send_notification('textDocument/didClose',
                               {'textDocument': {'uri': uri}})

    def request_completion(self, uri, line, character, callback):
        """Ask the server for completions at a position (async callback)."""
        return self.send_request('textDocument/completion', {
            'textDocument': {'uri': uri},
            'position': {'line': line, 'character': character},
        }, callback, timeout_ms=5000)

    def request_hover(self, uri, line, character, callback):
        """Ask the server for hover help at a position (async callback)."""
        return self.send_request('textDocument/hover', {
            'textDocument': {'uri': uri},
            'position': {'line': line, 'character': character},
        }, callback, timeout_ms=5000)

    def request_symbols(self, uri, callback):
        """Ask the server for document symbols (async callback)."""
        return self.send_request('textDocument/documentSymbol', {
            'textDocument': {'uri': uri},
        }, callback, timeout_ms=5000)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _send(self, payload):
        if self._process is None:
            return False
        if not self._command:
            return False
        data = protocol.encode_message(payload)
        # Non-blocking: QProcess buffers internally; never wait on the GUI
        # thread (waitForBytesWritten would freeze the UI on large docs).
        try:
            return self._process.write(data) != -1
        except Exception:  # noqa: BLE001 - broken pipe, report failure
            return False

    def _pop_pending(self, request_id):
        entry = self._pending.pop(request_id, None)
        if entry is not None:
            _, timer = entry
            timer.stop()
            timer.deleteLater()
        return entry

    def _on_timeout(self, request_id):
        entry = self._pop_pending(request_id)
        if entry is None:
            return
        callback, _ = entry
        self.process_error.emit(f'LSP request {request_id} timed out')
        if callback is not None:
            callback(None, {'message': 'LSP request timed out'})

    def _fail_all_pending(self, message):
        for request_id in list(self._pending):
            entry = self._pop_pending(request_id)
            if entry is not None and entry[0] is not None:
                entry[0](None, {'message': message})

    def _dispatch_response(self, message):
        request_id = message.get('id')
        if request_id is None:
            self.protocol_error.emit(
                f'LSP response without id: {message!r:.120}')
            return
        entry = self._pop_pending(request_id)
        if entry is None:
            self.protocol_error.emit(
                f'LSP response for unknown request {request_id!r}')
            return
        self.response_received.emit(request_id, message.get('result'),
                                    message.get('error'))
        if entry[0] is not None:
            try:
                entry[0](message.get('result'), message.get('error'))
            except Exception as e:  # noqa: BLE001 - never crash on callbacks
                self.process_error.emit(f'LSP callback failed: {e}')

    def _dispatch_notification(self, message):
        method = message.get('method', '')
        params = message.get('params') or {}
        if not isinstance(params, dict):
            params = {}
        if method == 'textDocument/publishDiagnostics':
            diags = params.get('diagnostics', [])
            if not isinstance(diags, list):
                diags = []
            self.diagnostics_received.emit(params.get('uri', ''),
                                           diags,
                                           params.get('version'))
        self.notification_received.emit(method, params)

    def _on_ready_read(self):
        if self._process is not None:
            try:
                self.on_data_received(bytes(self._process.readAllStandardOutput()))
            except Exception as e:  # noqa: BLE001 - never crash on I/O
                self.protocol_error.emit(f'LSP read failed: {e}')
            # Drain stderr so a chatty server cannot grow the buffer
            # unboundedly; surface it for debugging.
            try:
                err = bytes(self._process.readAllStandardError())
                if err:
                    try:
                        from .preview import COMPILE_LOCK
                    except ImportError:
                        COMPILE_LOCK = None
                    text = err.decode('utf-8', errors='replace')
                    try:
                        if COMPILE_LOCK is not None:
                            with COMPILE_LOCK:
                                sys.stderr.write(text)
                        else:
                            sys.stderr.write(text)
                    except Exception:
                        pass
            except Exception:
                pass

    def _on_started(self):
        self.server_started.emit()

    def _on_finished(self, exit_code, _status):
        self._cancel_stop_timer()
        if self._process is None and self._state == 'stopped':
            # Already aborted/reaped; avoid double disconnected + spurious error.
            return
        self._framing = protocol.FramingBuffer()
        self._fail_all_pending('LSP server terminated')
        if self._state != 'stopping':
            self.process_error.emit(
                f'LSP server terminated unexpectedly (code {exit_code})')
        process, self._process = self._process, None
        if process is not None:
            try:
                process.deleteLater()
            except RuntimeError:
                pass
        self._state = 'stopped'
        self.disconnected.emit(exit_code)

    def _on_process_error(self, error):
        names = {
            QtCore.QProcess.ProcessError.FailedToStart:
                'failed to start (executable missing?)',
            QtCore.QProcess.ProcessError.Crashed: 'crashed',
            QtCore.QProcess.ProcessError.Timedout: 'timed out',
            QtCore.QProcess.ProcessError.WriteError: 'write error',
            QtCore.QProcess.ProcessError.ReadError: 'read error',
            QtCore.QProcess.ProcessError.UnknownError: 'unknown error',
        }
        message = names.get(error, str(error))
        self.process_error.emit(f'LSP process error: {message}')
        try:
            from .preview import COMPILE_LOCK
        except ImportError:
            COMPILE_LOCK = None
        try:
            if COMPILE_LOCK is not None:
                with COMPILE_LOCK:
                    sys.stderr.write(f'[easy-math-editor] LSP process error: {message}\n')
            else:
                sys.stderr.write(f'[easy-math-editor] LSP process error: {message}\n')
        except Exception:
            pass


def default_server_command():
    """Command starting the language server (see :mod:`editor.paths`)."""
    return resolve_lsp_command()
