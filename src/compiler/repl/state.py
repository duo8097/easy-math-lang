"""Mutable state for one interactive REPL session.

The session owns the variables, user functions, the previous answer
(``ans``), the evaluation mode and the command registry. Nothing here
imports NumPy or SymPy: values are stored as plain Python objects and the
backends decide how to interpret them.
"""

from __future__ import annotations

from ..command_registry import DEFAULT_REGISTRY
from ..state import CompileContext

#: Backend modes accepted by ``:mode`` and ``ReplSession.set_mode``.
MODES = ('auto', 'numeric', 'symbolic')
#: Number modes accepted by ``:mode`` and ``ReplSession.set_number_mode``.
NUMBER_MODES = ('exact', 'float')
#: Every value ``:mode`` accepts, in help order.
ALL_MODES = MODES + NUMBER_MODES


def value_to_source(value):
    """Best-effort source text for a stored value (for ``<name>`` syntax).

    The compiler's ``<name>`` variables expand textually before parsing, so
    the REPL mirrors every variable into a source string. Arrays and
    matrices become nested list literals (the evaluator turns those back
    into arrays), everything else uses its normal text form.
    """
    module = type(value).__module__ or ''
    if module.startswith('numpy'):
        item = getattr(value, 'item', None)
        if callable(item) and not hasattr(value, 'shape'):
            try:
                value = item()
            except Exception:
                pass
        elif callable(item) and getattr(value, 'ndim', None) == 0:
            value = item()
    if isinstance(value, (bool, int, float, complex, str)):
        return repr(value)
    if isinstance(value, (set, frozenset)):
        return repr(set(value))
    tolist = getattr(value, 'tolist', None)
    if callable(tolist):
        try:
            return repr(tolist())
        except Exception:
            pass
    try:
        return str(value)
    except Exception:
        return repr(value)


class UserFunction:
    """A user-defined function such as ``f(x) = x^2 + 1``."""

    __slots__ = ('name', 'params', 'body', 'line')

    def __init__(self, name, params, body, line=1):
        self.name = name
        self.params = tuple(params)
        self.body = body
        self.line = line

    def signature(self):
        return f'{self.name}({", ".join(self.params)})'

    def __repr__(self):  # pragma: no cover - debugging aid
        return f'UserFunction({self.signature()} = {self.body!r})'


class ReplSession:
    """Variables, functions, answer and modes for one REPL run."""

    def __init__(self, registry=None, mode='auto', number_mode='exact'):
        self.registry = registry or DEFAULT_REGISTRY
        self.mode = 'auto'
        self.number_mode = 'exact'
        self.decimal_hint = False
        self.set_mode(mode)
        self.set_number_mode(number_mode)
        self.variables = {}
        self.functions = {}
        self.ans = None
        self.ctx = CompileContext()
        self.ctx.registry = self.registry
        self.ctx.source_name = '<repl>'
        self.ctx.source_lines = []

    # -- state ---------------------------------------------------------

    def set_mode(self, mode):
        """Set the backend mode; raises ValueError on an unknown one."""
        text = str(mode or '').strip().lower()
        if text not in MODES:
            from .catalog import suggest
            closest = suggest(text, MODES)
            hint = f' - did you mean {closest!r}?' if closest else ''
            raise ValueError(
                f'unknown mode {mode!r}{hint} use one of: {", ".join(MODES)}')
        self.mode = text

    def set_number_mode(self, mode):
        """Set the number mode (``exact`` or ``float``)."""
        text = str(mode or '').strip().lower()
        if text not in NUMBER_MODES:
            from .catalog import suggest
            closest = suggest(text, NUMBER_MODES)
            hint = f' - did you mean {closest!r}?' if closest else ''
            raise ValueError(
                f'unknown number mode {mode!r}{hint} use one of: '
                f'{", ".join(NUMBER_MODES)}')
        self.number_mode = text

    def set_option(self, option):
        """Set a ``:mode`` value: a backend mode or a number mode."""
        text = str(option or '').strip().lower()
        if text in NUMBER_MODES:
            self.set_number_mode(text)
            return
        if text in MODES:
            self.set_mode(text)
            return
        from .catalog import suggest
        closest = suggest(text, ALL_MODES)
        hint = f' - did you mean {closest!r}?' if closest else ''
        raise ValueError(
            f'unknown mode {option!r}{hint} use one of: '
            f'{", ".join(ALL_MODES)}')

    def mode_summary(self):
        """One-line description of the backend and number modes."""
        return f'{self.mode} (numbers: {self.number_mode})'

    def toggle_decimal_hint(self):
        """Turn the decimal approximation after fractions on or off."""
        self.decimal_hint = not self.decimal_hint
        return self.decimal_hint

    def reset(self):
        """Forget variables, functions and ``ans``; go back to the defaults."""
        self.variables.clear()
        self.functions.clear()
        self.ans = None
        self.mode = 'auto'
        self.number_mode = 'exact'
        self.decimal_hint = False
        self.ctx.variables.clear()
        self.ctx.defines.clear()
        self.ctx._expansion_cache = {}

    def set_variable(self, name, value):
        """Store a variable and mirror it into the compile context."""
        self.variables[name] = value
        self.ctx.variables[name] = value_to_source(value)
        self.ctx._expansion_cache = {}

    def set_answer(self, value):
        """Remember the previous result as ``ans``."""
        self.ans = value
        self.set_variable('ans', value)

    def sync_context(self):
        """Refresh the textual ``<name>`` variables from the stored values."""
        self.ctx.variables.clear()
        for name, value in self.variables.items():
            self.ctx.variables[name] = value_to_source(value)
        self.ctx.registry = self.registry
        self.ctx._expansion_cache = {}

    def load_mod(self, path):
        """Merge a user mod file into this session's registry.

        Invalid ``eval`` templates are reported and dropped instead of
        poisoning the session; template/alias diagnostics come from the
        regular mod loader.
        """
        from ..command_registry import load_mod_file, merge_registries
        from .evaluator import validate_eval_template

        specs = load_mod_file(path, allow_builtin=False)
        if not specs:
            return []
        valid = []
        for spec in specs:
            if spec.eval is None:
                valid.append(spec)
                continue
            ok, message = validate_eval_template(spec.eval, spec.args)
            if ok:
                valid.append(spec)
                continue
            from ..diagnostics import report
            report('Error', None,
                   f'invalid eval template for command {spec.name!r} in '
                   f'{path}: {message}')
        if not valid:
            return []
        self.registry = merge_registries(self.registry, [(path, valid)])
        self.ctx.registry = self.registry
        return valid
