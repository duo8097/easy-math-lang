"""Small data classes returned by analysis."""

# --- Diagnostics + definitions: data the LSP reports and finds ---
class Diag:
    """A diagnostic with 0-based line/character positions."""

    def __init__(self, line, start, end, severity, message):
        self.line = line
        self.start = start
        self.end = end
        self.severity = severity  # 'error' | 'warning'
        self.message = message

    def __repr__(self):
        return f'Diag({self.line}:{self.start}-{self.end} {self.severity} {self.message!r})'


class Definition:
    """A named declaration: define, variable or draw block."""

    def __init__(self, name, kind, line, start, end, value=None):
        self.name = name
        self.kind = kind  # 'define' | 'variable' | 'draw'
        self.line = line
        self.start = start
        self.end = end
        self.value = value

    def __repr__(self):
        return f'Definition({self.name!r} {self.kind} @{self.line})'


class Analysis:
    """Collects diagnostics, definitions and variable values for one file."""

    def __init__(self):
        """Start with no diagnostics, no definitions, no variable values."""
        self.diagnostics = []
        self.definitions = []
        self.values = {}  # name -> (kind, value, def_line)
