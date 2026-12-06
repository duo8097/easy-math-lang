"""Read-only lookups over the curated catalog."""

from .catalog import _build_symbols
from .model import CATEGORIES, Symbol


SYMBOLS: list[Symbol] = _build_symbols()
_BY_NAME: dict[str, Symbol] = {s.name: s for s in SYMBOLS}


def list_symbols() -> list[Symbol]:
    """All registered symbols in toolbar order."""
    return list(SYMBOLS)


def list_categories() -> list[str]:
    """Category names in a stable UI order (existing ones only)."""
    present = [c for c in CATEGORIES if any(s.category == c for s in SYMBOLS)]
    extra = sorted({s.category for s in SYMBOLS} - set(present))
    return present + extra


def symbols_in_category(category: str) -> list[Symbol]:
    """Return every symbol in *category* (``'All'`` returns all)."""
    if category in ('All', '', None):
        return list(SYMBOLS)
    return [s for s in SYMBOLS if s.category == category]


def get_symbol(name: str) -> Symbol:
    """Look up a symbol by its registry name, raising KeyError if unknown."""
    try:
        return _BY_NAME[name]
    except KeyError:
        raise KeyError(f'unknown symbol {name!r}') from None
