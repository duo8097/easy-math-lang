"""Compile stages extracted from ``compiler.pipeline.compile_ezmath``.

One direction only: ``compiler.pipeline`` imports this module; this module
never imports ``compiler.pipeline`` (that would close the existing
``compiler -> compiler.pipeline -> compiler.pipeline_parts`` cycle).
Pure helpers live here so ``compile_ezmath`` stays a readable orchestrator.
"""

import os
import re
from dataclasses import dataclass

from ..diagnostics import report
from ..source_map import default_map_path
from .. import plots as _plots


@dataclass(frozen=True)
class ResolvedOutput:
    """Destinations and export options resolved for one compile."""

    output_path: str
    fmt: str
    ppi: int | None
    typst_file: str
    map_path: str | None
    plot_dir: str
    plot_stem: str


def _resolve_output_paths(input_str, out_arg, explicit_format, explicit_ppi,
                          source_map, source_map_path, *,
                          resolve_export, paths_alias):
    """Resolve output format/ppi plus the intermediate and source-map paths.

    ``resolve_export`` and ``paths_alias`` are the pipeline helpers of the
    same name, passed in so this module never imports back from
    ``compiler.pipeline``. Returns :class:`ResolvedOutput`, or ``None``
    after reporting a diagnostic when a destination is invalid or would
    overwrite the input document.
    """
    typ_base, _ = os.path.splitext(input_str)
    typst_file = typ_base + '.typ'
    output_path, fmt, ppi = resolve_export(
        out_arg, explicit_format, explicit_ppi, input_str=input_str)
    if output_path is None:
        return None
    try:
        map_path = (os.fspath(source_map_path) if source_map_path is not None
                    else default_map_path(typst_file) if source_map else None)
    except (TypeError, ValueError) as exc:
        report('Error', None, f'Invalid source-map path: {exc}')
        return None
    # Validate before generating diagrams, intermediate source or the map:
    # an output alias must never destroy the user's input document.
    for destination in (output_path, typst_file, map_path):
        if destination is not None and paths_alias(input_str, destination):
            report('Error', None,
                   f'Output would overwrite input file {input_str!r}')
            return None
    if ((fmt != 'typ' and paths_alias(output_path, typst_file))
            or (map_path is not None and (
                paths_alias(map_path, typst_file)
                or paths_alias(map_path, output_path)))):
        report('Error', None,
               'Output and intermediate/source-map paths must be distinct')
        return None
    return ResolvedOutput(
        output_path=output_path,
        fmt=fmt,
        ppi=ppi,
        typst_file=typst_file,
        map_path=map_path,
        plot_dir=os.path.dirname(os.path.abspath(typst_file)) or '.',
        plot_stem=_plots.sanitized_stem(
            os.path.splitext(os.path.basename(typst_file))[0] or 'doc'),
    )


@dataclass(frozen=True)
class UserMods:
    """``*use(...)`` mod files loaded for one document."""

    loaded: tuple
    consumed_lines: frozenset


_USE_LINE_RE = re.compile(r'^\*use\s*\((.*)\)\s*$')


def _load_user_mods(lines, source_file):
    """Load document-level ``*use("file.toml")`` mods before the line loop.

    The pre-pass makes file order irrelevant; the ``*use`` lines themselves
    emit no output, so their line numbers are returned as
    :attr:`UserMods.consumed_lines` for the loop to skip. Relative paths
    resolve against *source_file*'s directory. Missing files are reported
    and skipped, exactly like the inline loop did.
    """
    use_lines = {}
    for line_no, raw in enumerate(lines, start=1):
        match = _USE_LINE_RE.match(raw.strip())
        if not match:
            continue
        inner = match.group(1).strip()
        if (len(inner) >= 2 and inner[0] in '\"\''
                and inner[-1] == inner[0]):
            path = inner[1:-1]
        else:
            path = inner
        use_lines[line_no] = path

    loaded = []
    for line_no, rel in use_lines.items():
        if os.path.isabs(rel):
            full = rel
        else:
            full = os.path.join(os.path.dirname(source_file), rel)
        if not os.path.isfile(full):
            report('Error', line_no,
                   f'cannot find mod file {rel!r}')
            continue
        from ..command_registry import load_mod_file
        specs = load_mod_file(full, allow_builtin=False,
                              line_no=line_no)
        loaded.append((rel, specs))
    return UserMods(loaded=tuple(loaded),
                    consumed_lines=frozenset(use_lines))
