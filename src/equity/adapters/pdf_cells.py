"""Text runs and table cells of a text-based PDF, glyph by glyph with pdfplumber (MIT): the
reader behind a source's `pdf_engine: pdfplumber`.

pdfplumber (on pdfminer.six) gives the box of every glyph on a page. Three readers use it,
each with fixed settings (no detection, no learning; the same file always reads the same):

- plumber_texts: the page's text as runs (pdf_table.Text), for the layouts that read runs
  (a header line's x positions, pdf_blocks, pdf_fields). A run is the glyphs of one baseline
  in drawing order less than X_TOLERANCE points apart (blanks kept, collapsed to one
  space), so a header such as 'Taxpayer Name' stays one run while columns a report writer
  drew as one string, placed by kerning, come apart at their gaps, and a string drawn over
  another (a cell overflowing into the next) stays apart from it. x is in the page's user
  space, as the built-in reader's (a page whose media box does not start at 0,0 keeps its
  configured cuts, which the pdfminer engine shifts).
- cell_lines: each text line cut into cells at configured x boundaries, glyph by glyph: a
  glyph goes to the column holding its centre, so a string that crosses a boundary is split
  where the boundary falls instead of going whole to the column where it starts. The cuts
  must then sit between columns: cuts placed by eye for run starts can fall inside a
  right-aligned value, so a source switches only after its rows are checked.
- ruled_lines: the rows of tables drawn with ruling lines (pdfplumber's `lines` strategy):
  a cell's wrapped lines are read as one cell and rows are the drawn rows.

Downloaded PDFs are untrusted: pdfplumber parses, nothing is executed, and a file it cannot
read yields nothing, as with the built-in reader.
"""

from __future__ import annotations

import bisect
import io
from collections.abc import Callable, Sequence
from typing import Any

from equity.adapters.pdf_table import Text

X_TOLERANCE = 3.0  # points: a wider gap between glyphs ends a run (pdfplumber's default)
SPACE = 0.25  # x the font size: a narrower gap with no blank glyph is no space
LINE_TOLERANCE = 2.0  # points: glyphs whose baselines differ by less are one line
# The lines strategy, spelled out: cells are bounded by drawn lines and rectangle edges only.
RULED = {
    "vertical_strategy": "lines",
    "horizontal_strategy": "lines",
    "snap_tolerance": 3,
    "join_tolerance": 3,
    "edge_min_length": 3,
    "intersection_tolerance": 3,
}

Glyph = dict[str, Any]


def _each_page[T](pdf: bytes, read: Callable[[int, Any], list[T]]) -> list[T]:
    """read(page index, pdfplumber page) for every page in document order, concatenated;
    nothing for a file pdfplumber cannot read (not a PDF, damaged, needs a password)."""
    import pdfplumber
    from pdfminer.pdfparser import PDFSyntaxError
    from pdfplumber.utils.exceptions import PdfminerException

    out: list[T] = []
    try:
        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            for i, page in enumerate(doc.pages):
                out += read(i, page)
    except (PdfminerException, PDFSyntaxError):
        return []
    return out


def _glyph_lines(page: Any, tolerance: float) -> list[list[Glyph]]:
    """The page's upright glyphs as lines, top to bottom, each in drawing order (the content
    stream's). A glyph drawn again at the same point to the nearest point (fake bold) is kept
    once; a glyph's baseline is its text matrix origin."""
    chars: list[Glyph] = []
    seen: set[tuple[str, int, int]] = set()
    for c in page.chars:
        key = (str(c["text"]), round(float(c["x0"])), round(float(c["matrix"][5])))
        if c.get("upright", True) and key not in seen:
            seen.add(key)
            chars.append(c)
    order = {id(c): n for n, c in enumerate(chars)}
    lines: list[list[Glyph]] = []
    top = 0.0  # baseline of the line being built
    for c in sorted(chars, key=lambda c: (-float(c["matrix"][5]), order[id(c)])):
        y = float(c["matrix"][5])
        if lines and top - y <= tolerance:
            lines[-1].append(c)
        else:
            lines.append([c])
            top = y
    return [sorted(ln, key=lambda c: order[id(c)]) for ln in lines]


def _glyph_runs(glyphs: Sequence[Glyph], x_tolerance: float) -> list[list[Glyph]]:
    """Glyphs (drawing order) as runs, left to right: a run goes on while each glyph starts
    no more than x_tolerance right of the previous one's end and no more than a point left
    of it, so two strings drawn over each other (an overflowing cell) stay apart."""
    runs: list[list[Glyph]] = []
    for c in glyphs:
        if runs:
            last = runs[-1][-1]
            step = float(c["x0"]) - float(last["x1"])
            if -1.0 <= step <= x_tolerance:
                runs[-1].append(c)
                continue
        runs.append([c])
    return sorted(runs, key=lambda r: float(r[0]["x0"]))


def _joined(glyphs: Sequence[Glyph]) -> str:
    """One run's glyphs as text, blanks collapsed to one space: a space also where the gap
    between two non-blank glyphs is wider than SPACE x the font size and no blank was drawn."""
    parts: list[str] = []
    prev: Glyph | None = None
    for c in glyphs:
        text = str(c["text"])
        gap = float(c["x0"]) - float(prev["x1"]) if prev is not None else 0.0
        if prev is not None and text.strip() and str(prev["text"]).strip() \
                and gap > SPACE * max(float(prev["size"]), 1.0):  # fmt: skip
            parts.append(" ")
        parts.append(text)
        prev = c
    return " ".join("".join(parts).split())


def _runs(line: Sequence[Glyph], page: int, x_tolerance: float) -> list[Text]:
    """One line's glyphs as Text runs, left to right (blank runs dropped)."""
    out = []
    for run in _glyph_runs(line, x_tolerance):
        text = _joined(run)
        if text:
            first = run[0]
            out.append(Text(round(float(first["x0"]), 2), round(float(first["matrix"][5]), 2),
                            text, page, round(max(float(c["x1"]) for c in run), 2)))  # fmt: skip
    return out


def plumber_texts(pdf: bytes, x_tolerance: float = X_TOLERANCE) -> list[Text]:
    """Every text run on every page (see the module docstring), each with its end."""

    def read(i: int, page: Any) -> list[Text]:
        return [t for ln in _glyph_lines(page, LINE_TOLERANCE) for t in _runs(ln, i, x_tolerance)]

    return _each_page(pdf, read)


def cell_lines(
    pdf: bytes, cuts: Sequence[float], tolerance: float = LINE_TOLERANCE
) -> list[tuple[int, str, list[str]]]:
    """(page, first run's text, cells) for each text line, pages in order, top to bottom:
    len(cuts) + 1 cells, the glyphs of cell i being those whose centre lies at or right of
    cuts[i - 1] and left of cuts[i]; whitespace in a cell is collapsed."""
    edges = sorted(float(c) for c in cuts)

    def read(i: int, page: Any) -> list[tuple[int, str, list[str]]]:
        out: list[tuple[int, str, list[str]]] = []
        for line in _glyph_lines(page, tolerance):
            runs = _runs(line, i, X_TOLERANCE)
            if not runs:
                continue
            groups: list[list[Glyph]] = [[] for _ in range(len(edges) + 1)]
            for c in line:
                centre = (float(c["x0"]) + float(c["x1"])) / 2
                groups[bisect.bisect_right(edges, centre)].append(c)
            cells = [" ".join(_joined(r) for r in _glyph_runs(g, X_TOLERANCE)) for g in groups]
            out.append((i, runs[0].text, [" ".join(c.split()) for c in cells]))
        return out

    return _each_page(pdf, read)


def ruled_lines(pdf: bytes, width: int) -> list[tuple[int, str, list[str]]]:
    """(page, first cell, cells) for each drawn row of the tables on each page that have
    `width` columns (other tables, such as a title box, are skipped), pages in order, tables
    top to bottom; a cell's lines are joined with spaces and empty cells are ''."""

    def read(i: int, page: Any) -> list[tuple[int, str, list[str]]]:
        out: list[tuple[int, str, list[str]]] = []
        tables = sorted(page.find_tables(RULED), key=lambda t: (t.bbox[1], t.bbox[0]))
        for table in tables:
            for row in table.extract(x_tolerance=X_TOLERANCE, y_tolerance=LINE_TOLERANCE):
                cells = [" ".join(str(c or "").split()) for c in row]
                if len(cells) == width and any(cells):
                    out.append((i, cells[0], cells))
        return out

    return _each_page(pdf, read)
