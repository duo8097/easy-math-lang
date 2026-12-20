"""Interactive calculator shell for ``ezmath repl``.

The shell owns the prompt loop, continuation handling, meta commands and
the optional line-editing integrations. Evaluation itself lives in
:mod:`compiler.repl.evaluator`; this module only decides what to read and
where to print.

Line editing is best-effort: prompt_toolkit when it is installed and the
terminal is interactive, otherwise the standard ``input()`` (which uses
readline on platforms that have it), otherwise plain stream reads.
"""

from __future__ import annotations

import contextlib
import os
import re
import sys

from ..diagnostics import bind_source, report, unbind_source
from . import catalog, symbolic
from .evaluator import EvalResult, ReplError, evaluate_text
from .state import ALL_MODES, ReplSession

PROMPT = '>>> '
CONTINUATION_PROMPT = '... '

# Characters we like to show but every terminal can display in ASCII.
_ASCII_FALLBACKS = {
    '≈': '~=',
    '→': '->',
    '…': '...',
    'π': 'pi',
}

_META_COMMANDS = tuple(':' + name for name in catalog.META_HELP)


class _Quit(Exception):
    """Internal signal: leave the REPL from a meta command."""


class _DiagnosticSource:
    """Minimal object the diagnostics module reads for context blocks."""

    def __init__(self, lines, name='<repl>'):
        self.source_lines = list(lines)
        self.source_name = name
        self.source_file = name


# ----------------------------------------------------------------------
# Input helpers
# ----------------------------------------------------------------------


def needs_continuation(text):
    """True while brackets are still open (the ``... `` prompt case)."""
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote is not None:
            if ch == '\\':
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in '"\'':
            quote = ch
        elif ch == '/' and i + 1 < len(text) and text[i + 1] == '/':
            newline = text.find('\n', i)
            if newline == -1:
                break
            i = newline
            continue
        elif ch in '([{':
            depth += 1
        elif ch in ')]}' and depth > 0:
            depth -= 1
        i += 1
    return depth > 0


def _quote_aware_strip(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in '"\'':
        return text[1:-1]
    return text


def _debug_log(message):
    """Print a fallback trace only when EASYMATH_REPL_DEBUG=1."""
    if os.environ.get('EASYMATH_REPL_DEBUG') != '1':
        return
    import traceback
    print(f'[repl] {message}', file=sys.stderr)
    traceback.print_exc(file=sys.stderr)


def _prompt_message(prompt):
    """Style the prompt through the central Style when possible."""
    try:
        from prompt_toolkit.formatted_text import FormattedText
        return FormattedText([('class:prompt', prompt)])
    except Exception:
        return prompt


# ----------------------------------------------------------------------
# Shell
# ----------------------------------------------------------------------


class ReplShell:
    """Prompt loop, meta commands and output formatting for one session."""

    def __init__(self, session=None, *, stdin=None, stdout=None, stderr=None,
                 history_file=None, show_prompt=True, use_prompt_toolkit=True,
                 prompt_session=None):
        self.session = session or ReplSession()
        self.inp = stdin if stdin is not None else sys.stdin
        self.out = stdout if stdout is not None else sys.stdout
        self.err = stderr if stderr is not None else sys.stderr
        self.history_file = history_file
        self.show_prompt = show_prompt
        self._prompt_session = prompt_session
        self._pt_failures = 0
        self._pt_notice_shown = False
        self._readline = None
        if self._prompt_session is None and use_prompt_toolkit:
            self._prompt_session = self._make_prompt_session()
        self._setup_readline()

    # -- readers -------------------------------------------------------

    def _make_prompt_session(self):
        """Build a prompt_toolkit session, or None when unavailable."""
        if not self.show_prompt:
            return None
        if not (self.inp is sys.stdin and self.out is sys.stdout):
            return None
        try:
            if not self.inp.isatty():
                return None
        except Exception:
            return None
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
            from prompt_toolkit.history import FileHistory, InMemoryHistory
        except Exception:
            # prompt_toolkit is optional: plain input() is the fallback.
            return None
        try:
            history = InMemoryHistory()
            if self.history_file:
                try:
                    os.makedirs(os.path.dirname(self.history_file),
                                exist_ok=True)
                    history = FileHistory(self.history_file)
                except OSError:
                    history = InMemoryHistory()
            return PromptSession(
                history=history,
                completer=_make_completer(self._completion_words()),
                style=repl_style(),
                lexer=_make_lexer(),
                auto_suggest=AutoSuggestFromHistory())
        except Exception:
            _debug_log('prompt_toolkit session could not start')
            self._notice(
                'prompt_toolkit could not start; using the plain shell.')
            return None

    def _completion_words(self):
        words = list(_META_COMMANDS)
        try:
            names = sorted(self.session.registry.all_command_names())
        except Exception:  # pragma: no cover - defensive
            names = []
        words.extend(f'*{name}' for name in names)
        words.extend(sorted(catalog.function_names()))
        words.extend(sorted(catalog.CONSTANT_HELP))
        words.append('ans')
        return words

    def _setup_readline(self):
        try:
            import readline
        except Exception:
            return
        self._readline = readline
        if not self.history_file:
            return
        try:
            os.makedirs(os.path.dirname(self.history_file), exist_ok=True)
            readline.read_history_file(self.history_file)  # pyright: ignore[reportAttributeAccessIssue]  # platform readline backend
        except OSError:
            pass

    def _save_readline(self):
        if self._readline is None or not self.history_file:
            return
        try:
            self._readline.write_history_file(self.history_file)  # pyright: ignore[reportAttributeAccessIssue]  # platform readline backend
        except OSError:
            pass

    def _read_line(self, prompt):
        if self._prompt_session is not None:
            try:
                line = self._prompt_session.prompt(_prompt_message(prompt))
                self._pt_failures = 0
                return line
            except (KeyboardInterrupt, EOFError):
                raise
            except Exception:
                _debug_log('prompt_toolkit prompt failed')
                self._pt_failures += 1
                if self._pt_failures >= 2:
                    self._prompt_session = None
                    self._notice(
                        'prompt_toolkit keeps failing; using the plain shell.')
        return self._read_line_plain(prompt)

    def _read_line_plain(self, prompt):
        if self.show_prompt:
            self._write(prompt)
            self.out.flush()
        if self.inp is sys.stdin and self.out is sys.stdout:
            return input()
        line = self.inp.readline()
        if line == '':
            raise EOFError
        return line.rstrip('\n').rstrip('\r')

    def _notice(self, text):
        """Print one short fallback notice per session."""
        if self._pt_notice_shown:
            return
        self._pt_notice_shown = True
        self._write(f'note: {text}\n')
        self.out.flush()

    # -- main loop -----------------------------------------------------

    def run(self):
        """Read, evaluate and print until ``:quit`` or end of input."""
        buffer = []
        try:
            while True:
                prompt = CONTINUATION_PROMPT if buffer else PROMPT
                try:
                    line = self._read_line(prompt)
                except EOFError:
                    if buffer:
                        self.handle_text('\n'.join(buffer))
                    self.out.write('\n')
                    break
                except KeyboardInterrupt:
                    buffer = []
                    self.out.write('^C\n')
                    self.out.flush()
                    continue
                if not buffer and not line.strip():
                    continue
                buffer.append(line)
                text = '\n'.join(buffer)
                if needs_continuation(text):
                    continue
                buffer = []
                try:
                    self.handle_text(text)
                except _Quit:
                    break
                except KeyboardInterrupt:
                    self.out.write('^C\n')
                    self.out.flush()
                    continue
        finally:
            self._save_readline()
        return 0

    # -- one unit of input ---------------------------------------------

    def handle_text(self, text, echo=True):
        """Process one complete input (meta command, mod line or expression)."""
        if not text.strip():
            return
        source = _DiagnosticSource(text.splitlines() or [text])
        bind_source(source)
        try:
            with self._stderr_redirected():
                stripped = text.strip()
                if stripped.startswith(':'):
                    try:
                        self._handle_meta(stripped)
                    except symbolic.InstallCancelled:
                        self.out.write('Cancelled.\n')
                        self.out.flush()
                    return
                match = re.match(r'^\*use\s*\((.*)\)\s*$', stripped)
                if match:
                    self.load_path(_quote_aware_strip(match.group(1)),
                                   quiet=not echo)
                    return
                try:
                    result = evaluate_text(self.session, text)
                except ReplError as exc:
                    self._report_error(exc)
                    return
                except symbolic.InstallCancelled:
                    self.out.write('Cancelled.\n')
                    self.out.flush()
                    return
                except KeyboardInterrupt:
                    self.out.write('^C interrupted\n')
                    self.out.flush()
                    return
                except Exception as exc:  # never kill the session
                    self._report_error(ReplError(
                        str(exc), kind=type(exc).__name__))
                    return
                if result is not None and echo:
                    self._write(result.format() + '\n')
                    self.out.flush()
        finally:
            unbind_source()

    def _write(self, text):
        """Write text, downgrading characters the terminal cannot encode."""
        encoding = getattr(self.out, 'encoding', None) or 'utf-8'
        try:
            text.encode(encoding)
        except (UnicodeEncodeError, LookupError):
            for fancy, plain in _ASCII_FALLBACKS.items():
                text = text.replace(fancy, plain)
        self.out.write(text)

    def _stderr_redirected(self):
        if self.err is sys.stderr:
            return contextlib.nullcontext()
        return contextlib.redirect_stderr(self.err)

    def _report_error(self, error):
        report(
            'Error', error.line or 1, error.display_message(),
            col=error.col, end_col=error.end_col)
        if error.hint:
            hint = error.hint.replace('\n', '\n        ')
            self.err.write(f'  hint: {hint}\n')
            self.err.flush()

    # -- meta commands -------------------------------------------------

    def _handle_meta(self, text):
        match = re.match(r'^:([A-Za-z_][\w-]*)\s*(.*)$', text, re.S)
        if not match:
            self._report_error(ReplError(
                f'invalid meta command {text!r}', kind='MetaError',
                line=1, col=1))
            return
        name, rest = match.group(1).lower(), match.group(2).strip()
        if name in ('quit', 'q', 'exit'):
            raise _Quit
        if name in ('help', 'h', '?'):
            self._print_help(rest)
            return
        if name == 'vars':
            self._print_vars()
            return
        if name == 'clear':
            self._clear_screen()
            return
        if name == 'reset':
            self.session.reset()
            self.out.write('Session reset.\n')
            return
        if name == 'tex':
            self._show_typst(rest)
            return
        if name == 'load':
            if not rest:
                self._report_error(ReplError(
                    ':load needs a file path', kind='MetaError',
                    line=1, col=1,
                    hint=':load notes.ezmath or :load commands.toml'))
                return
            self.load_path(_quote_aware_strip(rest))
            return
        if name == 'mode':
            self._set_mode(rest)
            return
        if name == 'frac':
            enabled = self.session.toggle_decimal_hint()
            self.out.write(
                f'Decimal hints: {"on" if enabled else "off"}.\n')
            self.out.flush()
            return
        if name == 'install-symbolic':
            self._install_symbolic()
            return
        closest = catalog.suggest(
            name, [item.lstrip(':') for item in _META_COMMANDS])
        hint = f'Did you mean :{closest}? ' if closest else ''
        hint += ':help lists the meta commands.'
        self._report_error(ReplError(
            f'unknown meta command :{name}', kind='MetaError', line=1, col=1,
            hint=hint))

    def _print_help(self, rest=''):
        if rest.strip():
            try:
                text = _help_for(self.session, rest.strip())
            except ReplError as error:
                self._report_error(error)
                return
        else:
            text = _help_overview(self.session)
        self._write(text)
        self.out.flush()

    def _print_vars(self):
        if not self.session.variables and not self.session.functions:
            self.out.write('No variables or functions yet.\n')
            self.out.flush()
            return
        for name in sorted(self.session.variables):
            value = EvalResult(
                self.session.variables[name], self.session.mode,
                exact=self.session.number_mode == 'exact',
                decimal_hint=self.session.decimal_hint).format()
            self._write(f'{name} = {value}\n')
        for name in sorted(self.session.functions):
            fn = self.session.functions[name]
            self._write(f'{fn.signature()} = {fn.body}\n')
        self.out.flush()

    def _clear_screen(self):
        try:
            interactive = self.out.isatty()
        except Exception:
            interactive = False
        if interactive:
            self.out.write('\x1b[2J\x1b[H')
            self.out.flush()

    def _set_mode(self, rest):
        if not rest:
            self.out.write(f'Mode: {self.session.mode_summary()}\n')
            self.out.flush()
            return
        try:
            self.session.set_option(rest)
        except ValueError as exc:
            self._report_error(ReplError(
                str(exc), kind='MetaError', line=1, col=1))
            return
        self.out.write(f'Mode: {self.session.mode_summary()}\n')
        self.out.flush()

    def _install_symbolic(self):
        """Clear a cached decline and ask again (installing if accepted)."""
        symbolic.clear_failure()
        try:
            symbolic.load_sympy()
        except symbolic.SymbolicUnavailable as exc:
            self._report_error(ReplError(
                str(exc), kind='SymbolicError', hint=exc.hint))
            return
        self.out.write('SymPy is ready.\n')
        self.out.flush()

    def _show_typst(self, rest):
        if not rest:
            self._report_error(ReplError(
                ':tex needs an expression', kind='MetaError', line=1, col=1))
            return
        try:
            typst = render_typst(self.session, rest)
        except ReplError as exc:
            self._report_error(exc)
            return
        except Exception as exc:
            self._report_error(ReplError(
                str(exc), kind=type(exc).__name__, line=1, col=1))
            return
        self._write(typst.rstrip('\n') + '\n')
        self.out.flush()

    def load_path(self, path, quiet=False):
        if not path:
            return
        if path.lower().endswith('.toml'):
            try:
                specs = self.session.load_mod(path)
            except Exception as exc:
                self._report_error(ReplError(
                    f'cannot load mod file {path}: {exc}',
                    kind='ModError', line=1, col=1))
                return
            if not quiet:
                self.out.write(
                    f'Loaded {len(specs)} command(s) from {path}.\n')
                self.out.flush()
            return
        try:
            with open(path, encoding='utf-8') as handle:
                lines = handle.read().splitlines()
        except OSError as exc:
            self._report_error(ReplError(
                f'cannot read {path}: {exc}', kind='FileError',
                line=1, col=1))
            return
        buffer = []
        count = 0
        for line in lines:
            buffer.append(line)
            if needs_continuation('\n'.join(buffer)):
                continue
            block = '\n'.join(buffer)
            buffer = []
            if not block.strip():
                continue
            try:
                self.handle_text(block, echo=False)
            except _Quit:
                return
            count += 1
        if buffer:
            try:
                self.handle_text('\n'.join(buffer), echo=False)
            except _Quit:
                return
            count += 1
        if not quiet:
            self.out.write(f'Loaded {count} line(s) from {path}.\n')
            self.out.flush()


# ----------------------------------------------------------------------
# Typst preview (:tex)
# ----------------------------------------------------------------------


def render_typst(session, text):
    """Render *text* through the compiler's Typst codegen backend.

    The expression is treated as inline math (``\\ ... \\``) unless it
    already contains math delimiters, so ``:tex 1/2`` shows ``$1/2$``.
    """
    from ..pipeline_parts.text import _render_text_line
    from ..state import CompileContext

    session.sync_context()
    ctx = CompileContext()
    ctx.registry = session.registry
    ctx.mult_sym = session.ctx.mult_sym
    ctx.variables = dict(session.ctx.variables)
    ctx.source_name = '<repl>'
    ctx.source_lines = text.splitlines() or [text]
    source = text
    if '\\' not in source and '$' not in source:
        source = f'\\ {source} \\'
    return _render_text_line(ctx, source, 1)


# ----------------------------------------------------------------------
# prompt_toolkit styling and lexer
# ----------------------------------------------------------------------

# Every style class the REPL can emit. The lexer, prompt message and any
# future toolbar must use ``class:<name>`` with one of these names (or a
# valid inline style) - a bare word like "word" is parsed as a color and
# crashes prompt_toolkit on every redraw.
STYLE_SPECS = {
    'prompt': 'ansicyan bold',
    'command': 'ansiyellow bold',
    'number': 'ansimagenta',
    'variable': 'ansiwhite',
    'operator': 'ansibrightblack',
    'string': 'ansigreen',
    'meta': 'ansicyan bold',
    'error': 'ansired bold',
}

REPL_STYLE_CLASSES = frozenset(STYLE_SPECS)


def repl_style():
    """The one central Style for the REPL (ANSI names, Windows-friendly).

    ``NO_COLOR`` disables every class so terminals that cannot show color
    still get plain, valid text.
    """
    from prompt_toolkit.styles import Style

    if os.environ.get('NO_COLOR') is not None:
        return Style.from_dict({})
    return Style.from_dict(STYLE_SPECS)


def _highlight(text):
    """Tiny token list for prompt_toolkit's lexer (no parser involved)."""
    if not text:
        return [('', '')]
    tokens = []
    pattern = re.compile(
        r'(:\w[\w-]*)'          # meta command
        r'|(\*[A-Za-z_][\w-]*)'  # command
        r'|("(?:[^"\\]|\\.)*")'  # string
        r'|(\d+(?:\.\d+)?)'      # number
        r'|([+\-*/^%=<>()\[\]{},;|]+)'  # operator
        r'|(\s+)'               # whitespace
        r'|([^\s+\-*/^%=<>()\[\]{},;|"\d]+)'  # word / variable
    )
    classes = [
        'meta', 'command', 'string', 'number', 'operator', '', 'variable',
    ]
    pos = 0
    for match in pattern.finditer(text):
        if match.start() > pos:
            tokens.append(('', text[pos:match.start()]))
        group = next((i for i, value in enumerate(match.groups())
                      if value is not None), 6)
        style = classes[group]
        tokens.append((f'class:{style}' if style else '', match.group(0)))
        pos = match.end()
    if pos < len(text):
        tokens.append(('', text[pos:]))
    return tokens or [('', text)]


def _line_at(document, lineno):
    try:
        return document.lines[lineno]
    except (IndexError, TypeError):
        return ''


def _make_lexer():
    """A lexer whose highlighting can never break the prompt."""
    try:
        from prompt_toolkit.lexers import Lexer
    except Exception:
        return None

    class ReplLexer(Lexer):
        def lex_document(self, document):
            def get_line(lineno):
                text = _line_at(document, lineno)
                try:
                    return _highlight(text)
                except Exception:
                    _debug_log('highlighting failed; using plain text')
                    return [('', text)]
            return get_line

    return ReplLexer()


def _make_completer(words):
    """A completer that silently yields nothing when completion breaks."""
    try:
        from prompt_toolkit.completion import Completer, WordCompleter
    except Exception:
        return None

    inner = WordCompleter(words, ignore_case=True, match_middle=False)
    mode_inner = WordCompleter(ALL_MODES, ignore_case=True, match_middle=False)

    class SafeCompleter(Completer):
        def get_completions(self, document, complete_event):
            try:
                line = document.current_line_before_cursor.lstrip()
                is_mode = line == ':mode' or line.startswith(':mode ')
                completer = mode_inner if is_mode else inner
                yield from completer.get_completions(document, complete_event)
            except Exception:
                _debug_log('completion failed; returning no suggestions')
                return

    return SafeCompleter()


# ----------------------------------------------------------------------
# Help text
# ----------------------------------------------------------------------


def _help_row(signature, summary, example):
    return f'  {signature:<20} {summary:<38} e.g. {example}'


def _function_row(name):
    _group, summary, example = catalog.FUNCTION_HELP[name]
    aliases = catalog.function_aliases(name)
    if aliases:
        summary += f' (also {", ".join(aliases)})'
    return _help_row(f'{name}(...)', summary, example)


def _command_rows(session, symbolic):
    rows = []
    for spec in sorted(session.registry.commands.values(),
                       key=lambda item: item.name):
        if spec.eval is None:
            continue
        if (spec.name in catalog.SYMBOLIC_COMMANDS) != symbolic:
            continue
        summary = spec.doc or 'math command'
        if spec.aliases:
            summary += f' (aliases: {", ".join(spec.aliases)})'
        example = catalog.COMMAND_EXAMPLES.get(
            spec.name, f'*{spec.name}(...)')
        rows.append(_help_row(f'*{spec.name}(...)', summary, example))
    if symbolic:
        for name in catalog.REPL_COMMAND_FUNCTIONS:
            canonical = catalog.canonical_function(name) or name
            _group, summary, _example = catalog.FUNCTION_HELP[canonical]
            example = catalog.COMMAND_EXAMPLES.get(
                name, f'*{name}(...)')
            rows.append(_help_row(f'*{name}(...)', summary, example))
    return rows


def _help_overview(session):
    lines = [
        'easy-math-lang REPL',
        'Type :help <name> for details; :quit leaves.',
        '',
        'Numeric',
        '  constants',
    ]
    for name, (summary, example) in catalog.CONSTANT_HELP.items():
        lines.append(_help_row(name, summary, example))
    lines.append('  functions')
    for name, (group, _summary, _example) in sorted(
            catalog.FUNCTION_HELP.items()):
        if group == 'numeric':
            lines.append(_function_row(name))
    lines.append('  commands')
    lines.extend(_command_rows(session, symbolic=False))
    lines.extend([
        '',
        'Symbolic',
        '  functions',
    ])
    for name, (group, _summary, _example) in sorted(
            catalog.FUNCTION_HELP.items()):
        if group == 'symbolic':
            lines.append(_function_row(name))
    lines.append('  commands')
    lines.extend(_command_rows(session, symbolic=True))
    lines.extend(['', 'Meta commands'])
    for name, (aliases, usage, summary, example) in catalog.META_HELP.items():
        if aliases:
            summary += f' (aliases: {", ".join(aliases)})'
        lines.append(_help_row(usage if usage.startswith(':') else f':{name}',
                               summary, example))
    return '\n'.join(lines) + '\n'


def _help_candidates(session):
    names = set(catalog.function_names())
    names |= set(catalog.CONSTANT_HELP)
    names |= set(catalog.meta_names())
    names |= set(catalog.REPL_COMMAND_FUNCTIONS)
    try:
        names |= session.registry.all_command_names()
    except Exception:  # pragma: no cover - defensive
        pass
    return names


def _meta_entry(name):
    lowered = name.lower().lstrip(':')
    for key, entry in catalog.META_HELP.items():
        aliases, _usage, _summary, _example = entry
        if lowered == key or f':{lowered}' in aliases:
            return key, entry
    return None


def _command_help(spec, asked):
    lines = [f'*{spec.name} - {spec.doc or "math command"}']
    if asked != spec.name:
        lines.append(f'  alias:   *{asked} -> *{spec.name}')
    if spec.aliases:
        lines.append(f'  aliases: {", ".join(spec.aliases)}')
    lines.append(f'  usage:   {spec.usage or f"*{spec.name}(...)"}')
    example = catalog.COMMAND_EXAMPLES.get(
        spec.name, f'*{spec.name}(...)')
    lines.append(f'  example: {example}')
    if spec.eval is None:
        lines.append('  eval:    no (display only; :tex shows the Typst)')
    else:
        lines.append('  eval:    yes')
    return '\n'.join(lines) + '\n'


def _function_help(canonical, asked):
    group, summary, example = catalog.FUNCTION_HELP[canonical]
    lines = [f'{canonical}(...) - {summary}']
    if asked != canonical:
        lines.append(f'  alias:   {asked} -> {canonical}')
    aliases = catalog.function_aliases(canonical)
    if aliases:
        lines.append(f'  aliases: {", ".join(aliases)}')
    lines.append(f'  group:   {group}')
    lines.append(f'  example: {example}')
    return '\n'.join(lines) + '\n'


def _meta_help(key, entry):
    aliases, usage, summary, example = entry
    lines = [f':{key} - {summary}']
    if aliases:
        lines.append(f'  aliases: {", ".join(aliases)}')
    lines.append(f'  usage:   {usage}')
    lines.append(f'  example: {example}')
    return '\n'.join(lines) + '\n'


def _help_for(session, name):
    lookup = name.strip().lstrip(':*').strip()
    if not lookup:
        return _help_overview(session)
    registry = session.registry
    spec = registry.commands.get(lookup)
    if spec is None and lookup in registry.aliases:
        spec = registry.commands.get(registry.aliases[lookup])
    if spec is not None:
        text = _command_help(spec, lookup)
        canonical = catalog.canonical_function(lookup)
        if canonical:
            _group, summary, example = catalog.FUNCTION_HELP[canonical]
            text += (f'  also:    {canonical}(...) - {summary}; '
                     f'e.g. {example}\n')
        return text
    canonical = catalog.canonical_function(lookup)
    if canonical:
        return _function_help(canonical, lookup)
    if lookup in catalog.CONSTANT_HELP:
        summary, example = catalog.CONSTANT_HELP[lookup]
        return f'{lookup} - {summary}\n  example: {example}\n'
    meta = _meta_entry(lookup)
    if meta is not None:
        return _meta_help(*meta)
    closest = catalog.suggest(lookup, _help_candidates(session))
    hint = f'Did you mean {closest!r}? ' if closest else ''
    hint += 'Run :help to see everything this session knows.'
    raise ReplError(
        f'unknown help topic {name!r}', kind='MetaError', line=1, col=1,
        hint=hint)


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------


def _print_cli_help():
    print('Usage: ezmath repl [options] [file ...]')
    print('')
    print('Start the interactive calculator console.')
    print('Files are loaded before the prompt: .ezmath files run their')
    print('lines, .toml files add commands as mods.')
    print('')
    print('Options:')
    print('  -h, --help        Show this help and exit')
    print('  --mode MODE       Start in auto (default), numeric, symbolic,')
    print('                    exact or float')
    print('  --no-prompt       Do not print the >>> / ... prompts')
    print('  --no-history      Do not read or write the history file')


def main(argv=None):
    """Entry point for ``ezmath repl``; returns an exit code."""
    argv = list(sys.argv[1:] if argv is None else argv)
    mode = 'auto'
    show_prompt = True
    use_history = True
    files = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ('-h', '--help'):
            _print_cli_help()
            return 0
        if arg == '--mode':
            if index + 1 >= len(argv):
                print('error: --mode needs a value', file=sys.stderr)
                return 2
            mode = argv[index + 1]
            index += 2
            continue
        if arg.startswith('--mode='):
            mode = arg.split('=', 1)[1]
            index += 1
            continue
        if arg == '--no-prompt':
            show_prompt = False
            index += 1
            continue
        if arg == '--no-history':
            use_history = False
            index += 1
            continue
        if arg == '--':
            files.extend(argv[index + 1:])
            break
        if arg.startswith('-'):
            print(f'error: unknown option {arg}', file=sys.stderr)
            _print_cli_help()
            return 2
        files.append(arg)
        index += 1
    try:
        session = ReplSession()
        session.set_option(mode)
    except ValueError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2
    history_file = None
    if use_history:
        history_file = os.path.join(
            os.path.expanduser('~'), '.config', 'ezmath', 'repl_history')
    shell = ReplShell(session, history_file=history_file,
                      show_prompt=show_prompt)
    for path in files:
        shell.load_path(path)
    return shell.run()
