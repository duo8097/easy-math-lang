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
from ..source_links import link_prefix as _source_link_prefix
from ..source_map import (
    SourcePosition,
    SourceSpan,
    TypstSourceMap,
    default_map_path,
)
from ..plots import sanitized_stem as _sanitized_stem

# First line of every generated intermediate .typ: lets the compiler
# recognize its own artifacts so a pre-existing hand-written file is
# never overwritten silently (see _write_typst_file).
_BUILD_ARTIFACT_MARKER = '// easy-math-lang build artifact — do not edit; regenerated on every compile'


@dataclass(frozen=True)
class ResolvedOutput:
    """Destinations and export options resolved for one compile."""

    input_str: str
    output_path: str
    fmt: str
    ppi: int | None
    typst_file: str
    map_path: str | None
    plot_dir: str
    plot_stem: str


def _destinations_are_safe(input_str, output_path, fmt, typst_file, map_path,
                           paths_alias):
    """Report and return False when a destination would clobber another.

    An output alias must never destroy the user's input document, and the
    intermediate/source-map paths must stay distinct from each other.
    """
    for destination in (output_path, typst_file, map_path):
        if destination is not None and paths_alias(input_str, destination):
            report('Error', None,
                   f'Output would overwrite input file {input_str!r}')
            return False
    if ((fmt != 'typ' and paths_alias(output_path, typst_file))
            or (map_path is not None and (
                paths_alias(map_path, typst_file)
                or paths_alias(map_path, output_path)))):
        report('Error', None,
               'Output and intermediate/source-map paths must be distinct')
        return False
    return True


def _resolve_output_paths(input_file, output_pdf, output, explicit_format,
                          explicit_ppi, source_map, source_map_path, *,
                          resolve_export, paths_alias):
    """Resolve the input path, output format/ppi and intermediate/map paths.

    Handles the legacy ``output_pdf`` positional alias (explicit ``output``
    wins when both are given). ``resolve_export`` and ``paths_alias`` are
    the pipeline helpers of the same name, passed in so this module never
    imports back from ``compiler.pipeline``. Returns
    :class:`ResolvedOutput`, or ``None`` after reporting a diagnostic when
    a path is invalid or a destination would overwrite the input document.
    """
    # Backward compat: compile_ezmath(src, out.pdf) still works.
    if output is None:
        out_arg = output_pdf
    elif output_pdf is None:
        out_arg = output
    else:
        # Both given (CLI passes output=..., legacy passes output_pdf=...):
        # explicit `output=` wins.
        out_arg = output
    try:
        if out_arg is not None:
            out_arg = os.fspath(out_arg)
        input_str = os.fspath(input_file)
    except (TypeError, ValueError) as e:
        report('Error', None, f'Invalid input/output path: {e}')
        return None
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
    if not _destinations_are_safe(
            input_str, output_path, fmt, typst_file, map_path, paths_alias):
        return None
    return ResolvedOutput(
        input_str=input_str,
        output_path=output_path,
        fmt=fmt,
        ppi=ppi,
        typst_file=typst_file,
        map_path=map_path,
        plot_dir=os.path.dirname(os.path.abspath(typst_file)) or '.',
        plot_stem=_sanitized_stem(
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


@dataclass
class TypstWriteResult:
    """The intermediate .typ written for one compile, plus its line spans."""

    typst_file: str
    typst_content: list
    typ_span_for_line: list


def _eml_comment_for(span):
    """``// eml:file:line:col-line:col`` comment for *span*, or None."""
    if span is None:
        return None
    try:
        return (
            f"// eml:{span.source_file}:"
            f"{span.start.line + 1}:{span.start.column + 1}-"
            f"{span.end.line + 1}:{span.end.column + 1}"
        )
    except Exception:
        return None


def _refuse_unsafe_typst_target(typst_file, input_str):
    """Report and return True when writing *typst_file* would be unsafe."""
    if os.path.isfile(typst_file):
        try:
            with open(typst_file, 'r', encoding='utf-8') as _tf_check:
                # Read the whole tail instead of seeking: text-mode seek
                # cookies are not byte arithmetic, and Windows writes the
                # file with \r\n translation — cookie math would decode
                # mid-UTF-8-sequence and raise UnicodeDecodeError.
                _tail = _tf_check.read()[-(len(_BUILD_ARTIFACT_MARKER) + 64):]
        except OSError:
            _tail = ''
        if _BUILD_ARTIFACT_MARKER not in _tail:
            report(
                'ERROR', None,
                f"{typst_file!r} already exists and was not "
                f"generated by easy-math-lang — refusing to overwrite it. "
                f"Rename or remove it and retry.",
            )
            return True
    if os.path.abspath(typst_file) == os.path.abspath(input_str):
        # Input already ends with .typ: writing the intermediate back
        # would destroy the source. Fail loudly instead.
        report(
            'ERROR', None,
            f"Input file {input_str!r} would be overwritten by the "
            f"intermediate Typst output — rename it to .ezmath and retry.",
        )
        return True
    return False


def _typst_header_lines(ctx, src_id, raw_source_lines):
    """Return (header lines, parallel .eml spans) for the .typ document."""
    # Imported inside the function so this module's top-level import graph
    # stays one-directional (pipeline -> pipeline_parts); text is already
    # loaded by the time a compile reaches here.
    from .text import (
        DEFAULT_DOC_FONT_SIZE,
        _doc_title_plain,
        _eml_line_span,
        _escape_doc_title_brackets,
        _render_text_line,
    )
    if ctx.doc_font_family is not None:
        _font_rule = (f'#set text(font: ("{ctx.doc_font_family}",), '
                      f'size: {ctx.doc_font_size or DEFAULT_DOC_FONT_SIZE})')
    else:
        _font_rule = '#set text(size: 12pt)'
    typst_content: list[str] = [
        _font_rule,
        '#set page(paper: "a4", margin: 2cm)',
    ]
    # Parallel to typst_content: .eml span for mapped lines, None for
    # generated-only lines (headers without source, blank, separators,
    # source comments). Used to build the sidecar source map below.
    typ_span_for_line: list[SourceSpan | None] = [None, None]
    _title_span_meta: SourceSpan | None = None
    _title_span_head: SourceSpan | None = None
    if ctx.doc_title_raw is not None and ctx.doc_title_line:
        try:
            _title_span_meta = _eml_line_span(
                src_id, ctx.doc_title_line, ctx.doc_title_line,
                raw_source_lines,
            )
            _title_span_head = _eml_line_span(
                src_id, ctx.doc_title_line, ctx.doc_title_line,
                raw_source_lines,
            )
        except Exception:
            _title_span_meta = _title_span_head = None
    if ctx.doc_title_raw is not None:
        _rendered_title = _escape_doc_title_brackets(
            _render_text_line(
                ctx, ctx.doc_title_raw, ctx.doc_title_line or 1,
                _side_effects=False,
            )
        )
        _plain_title = _doc_title_plain(ctx, ctx.doc_title_raw)
        _escaped_meta = _plain_title.replace('\\', '\\\\').replace('"', '\\"')
        typst_content.append(f'#set document(title: "{_escaped_meta}")')
        typ_span_for_line.append(_title_span_meta)
        typst_content.append(f'#align(center)[= {_rendered_title}]')
        typ_span_for_line.append(_title_span_head)
    else:
        typst_content.append('#set document(title: "Easy Math Document")')
        typ_span_for_line.append(None)
        typst_content.append('#align(center)[= Easy Math Document]')
        typ_span_for_line.append(None)
    typst_content.append('')
    typ_span_for_line.append(None)
    return typst_content, typ_span_for_line


def _link_open_for(out_line, span, typst_line_index, embed_source_links):
    """The ``#link(...)`` prefix for one block, or '' when not applicable."""
    if (not embed_source_links or span is None
            or '#link(' in str(out_line)):
        return ''
    try:
        return _source_link_prefix(typst_line_index, 0)
    except Exception:
        return ''


def _typst_body_lines(output_lines, output_spans, start_index,
                      embed_source_comments, embed_source_links):
    """Return (body lines, parallel .eml spans) for rendered output lines.

    *start_index* is the number of header lines already emitted; source
    links pin their Typst position against that offset.
    """
    typst_content = []
    typ_span_for_line = []
    for index, out_line in enumerate(output_lines):
        span: SourceSpan | None = None
        try:
            span = output_spans[index] if index < len(output_spans) else None
        except Exception:
            span = None
        if embed_source_comments:
            comment = _eml_comment_for(span)
            if comment is not None:
                typst_content.append(comment)
                typ_span_for_line.append(None)
        sublines = str(out_line).split('\n')
        # Source-link wrapping (preview click navigation): pin the block to
        # its Typst start position. Inline only — no new lines, so the
        # sidecar map stays identical. Skipped for unmapped blocks and for
        # bodies that already contain a link (no nested #link).
        _link_open = _link_open_for(
            out_line, span, start_index + len(typst_content),
            embed_source_links)
        for si, sub in enumerate(sublines):
            if si == 0 and _link_open:
                sub = _link_open + sub
            if si < len(sublines) - 1:
                typst_content.append(sub)
            elif _link_open:
                # Close the link BEFORE the linebreak marker: `\]`
                # would parse as an escaped literal bracket and leave
                # the link body unclosed.
                typst_content.append(sub + '] \\')
            else:
                typst_content.append(sub + ' \\')
            typ_span_for_line.append(span)
        if index < len(output_lines) - 1:
            typst_content.append('#v(0.65em)')
            typ_span_for_line.append(None)
    return typst_content, typ_span_for_line


def _write_typst_file(ctx, input_str, src_id, raw_source_lines,
                      output_lines, output_spans,
                      embed_source_comments, embed_source_links):
    """Assemble and write the intermediate .typ file.

    Refuses to overwrite a pre-existing non-artifact file and an input that
    already ends in ``.typ`` (both report a diagnostic and return ``None``).
    Returns :class:`TypstWriteResult` with the written lines and the
    parallel per-line source spans used by the source-map stage. The
    artifact marker is appended LAST so source-map line indices do not
    shift.
    """
    # ------------------------------------------------------------------
    # Generate Typst file
    # ------------------------------------------------------------------
    base, _ = os.path.splitext(input_str)
    typst_file = base + '.typ'
    if _refuse_unsafe_typst_target(typst_file, input_str):
        return None
    typst_content, typ_span_for_line = _typst_header_lines(
        ctx, src_id, raw_source_lines)
    body, body_spans = _typst_body_lines(
        output_lines, output_spans, len(typst_content),
        embed_source_comments, embed_source_links)
    typst_content.extend(body)
    typ_span_for_line.extend(body_spans)

    # Marker line LAST: prepending it would shift every generated line
    # index the sidecar source map records. It marks the file as ours.
    typst_content.append(_BUILD_ARTIFACT_MARKER)
    try:
        with open(typst_file, 'w', encoding='utf-8', newline='\n') as tf:
            tf.write('\n'.join(typst_content) + '\n')
    except OSError as e:
        report('ERROR', None,
               f'Cannot write intermediate file {typst_file!r}: {e}')
        return None
    return TypstWriteResult(
        typst_file=typst_file,
        typst_content=typst_content,
        typ_span_for_line=typ_span_for_line,
    )


def _build_source_map(map_path, typst_file, src_id, typ_span_for_line,
                      typst_content):
    """Write the ``.smap.json`` sidecar and return the in-memory map.

    Returns ``None`` when the map is off, when an existing file was not
    written by easy-math-lang (reported and kept untouched), or when any
    step fails (a Warning is reported). This stage is additive: it never
    breaks the build. The returned map is what the Typst-failure path uses
    to render a context block for the ``.ezmath`` line.
    """
    try:
        if map_path and os.path.isfile(map_path):
            try:
                with open(map_path, 'r', encoding='utf-8') as mf:
                    import json
                    mdata = json.load(mf)
                ours = (isinstance(mdata, dict)
                        and isinstance(mdata.get('entries'), list)
                        and 'source_file' in mdata)
            except Exception:
                ours = False
            if not ours:
                report(
                    'ERROR', None,
                    f"Source map {map_path!r} already exists and "
                    f"was not written by easy-math-lang — keeping it and "
                    f"skipping the source map for this build.",
                )
                map_path = None
        if not map_path:
            return None
        smap = TypstSourceMap(
            source_file=src_id,
            typ_file=os.path.abspath(typst_file),
        )
        # Coalesce consecutive typ lines sharing the same span object
        # into one range entry (multi-line draw -> one .eml span).
        # Distinct output entries keep distinct entries even when spans
        # are equal by value (one .eml -> multiple typ regions, e.g.
        # the two title lines above stay separate).
        run_span = None
        run_start = 0
        for ti, sp in enumerate(typ_span_for_line):
            if sp is None:
                if run_span is not None:
                    end_line = ti - 1
                    smap.add(
                        SourcePosition(run_start, 0),
                        SourcePosition(
                            end_line, len(typst_content[end_line])),
                        run_span,
                    )
                    run_span = None
                continue
            if run_span is None:
                run_span = sp
                run_start = ti
            elif sp is not run_span:
                end_line = ti - 1
                smap.add(
                    SourcePosition(run_start, 0),
                    SourcePosition(
                        end_line, len(typst_content[end_line])),
                    run_span,
                )
                run_span = sp
                run_start = ti
            # else: same object -> extend run
        if run_span is not None:
            end_line = len(typ_span_for_line) - 1
            smap.add(
                SourcePosition(run_start, 0),
                SourcePosition(end_line, len(typst_content[end_line])),
                run_span,
            )
        smap.save(map_path)
        return smap
    except Exception as exc:  # additive only: log and continue
        report('Warning', None, f'could not write source map: {exc}')
        return None


def _report_build_problems(unclosed_block, draw_failed):
    """Report post-loop build blockers; True when the build must stop."""
    if unclosed_block:
        report(
            'ERROR', None,
            'Build failed: unclosed block — output PDF not attempted. '
            "Add the missing ')' and retry.",
        )
        return True
    if draw_failed:
        report(
            'ERROR', None,
            'Build failed: invalid *draw block — output PDF not attempted. '
            'Fix the geometry errors above and retry.',
        )
        return True
    return False
