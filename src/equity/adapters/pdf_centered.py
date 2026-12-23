"""PDF tables whose cells are centred up and down on their row (a spreadsheet print).

In such a print a wrapped cell's lines stand evenly above and below the row's own baseline:
two lines at +5 and -5, three at +10, 0 and -10. Read top to bottom, a wrapped name's first
line comes before its row and may stand nearer to the row above, so neither reading order nor
the nearest row says whose name it is. The spacing does. This reader takes a page's rows from
an anchor column and splits the wrapped column's lines, in order, into one block per row, each
evenly spaced and centred on its row. It accepts a page only when exactly one split fits, and
raises otherwise, so a name is never guessed onto a bill.

Spec (a source config's `pdf_centered`):

  anchor   {x: [from, to], pattern}: the runs that start a row (one per row, on its baseline)
  wrapped  {name, center: [from, to], x: [from, to]}: the centred column whose lines are split;
           center is where the middle of its lines falls
  line_gap [from, to]: the distance between two lines of one cell
  tol      how far a block's middle may lie from its row's baseline (default 1.0)
  page     [bottom, top]: the table's height range on the page (headings and footers excluded)
  columns  {name: [from, to]}: columns read on the row's baseline, by where a run starts.
           A cell printed on more than one line is left blank, never read in part.
  fields   {column: regex}: keep a column's first group; a row that fails is read as blank
  require  columns every row must have; a row without one raises
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from functools import cache
from typing import Any

from equity.adapters.pdf_table import Text, page_texts

BASELINE = 1.0  # runs of one line may be set a fraction of a point apart
LINES_MAX = 8  # lines in one cell


class CenteredTableError(ValueError):
    """The page does not read one way only."""


def split_lines(
    lines: Sequence[float], rows: Sequence[float], gap: tuple[float, float], tol: float
) -> tuple[int, list[tuple[int, int]]]:
    """(how many ways fit, one of them) to give each row a run of lines, in order: evenly
    spaced by `gap`, middle within `tol` of the row's baseline. Both lists run top down."""

    @cache
    def go(i: int, j: int) -> tuple[int, tuple[tuple[int, int], ...]]:
        if j == len(rows):
            return (1, ()) if i == len(lines) else (0, ())
        ways = 0
        best: tuple[tuple[int, int], ...] = ()
        for end in range(i + 1, min(len(lines), i + LINES_MAX) + 1):
            if end - i > 1 and not gap[0] <= lines[end - 2] - lines[end - 1] <= gap[1]:
                break
            if abs(sum(lines[i:end]) / (end - i) - rows[j]) <= tol:
                n, rest = go(end, j + 1)
                if n:
                    ways, best = ways + n, ((i, end), *rest)
        return ways, best

    ways, best = go(0, 0)
    return ways, list(best)


def _cell_lines(runs: Sequence[Text], center: tuple[float, float]) -> list[tuple[float, str]]:
    """The centred column's lines, top down: touching runs joined, and a run that also carries
    the next cell (a long gap of spaces) cut at the gap."""

    def mid(a: float, b: float) -> bool:
        return center[0] <= (a + b) / 2 <= center[1]

    joined: list[tuple[float, float, float, str]] = []  # x, end, y, text
    for r in sorted(runs, key=lambda r: (-round(r.y, 1), r.x)):
        end = r.end if r.end is not None else r.x
        if joined:
            x0, e0, y0, t0 = joined[-1]
            if abs(y0 - r.y) < 0.3 and -1 <= r.x - e0 < 5 and not mid(x0, e0):
                joined[-1] = (x0, end, y0, t0 + (" " if r.x - e0 > 1.2 else "") + r.text)
                continue
        joined.append((r.x, end, r.y, r.text))
    kept: list[tuple[float, str]] = []
    for x, end, y, text in joined:
        if x < center[0] and re.search(r"\S\s{5,}", text):
            text = re.split(r"\s{4,}", text.strip())[0]
        elif not mid(x, end):
            continue
        if kept and kept[-1][0] - y < 2:
            kept[-1] = (kept[-1][0], f"{kept[-1][1]} {text.strip()}")
        else:
            kept.append((y, text.strip()))
    return kept


def _joined(runs: Sequence[Text]) -> str:
    """One line's runs, left to right: a space between them unless they touch ('2,092.' '11')."""
    out, last = "", None
    for r in runs:
        out += r.text if last is None or r.x - last < 1.5 else " " + r.text
        last = r.end if r.end is not None else r.x
    return out.strip()


def centered_rows(pdf: bytes, spec: Mapping[str, Any]) -> list[list[str]]:
    """A header row, then one row per anchor (see the module docstring)."""
    anchor, wrapped = spec["anchor"], spec["wrapped"]
    pattern = re.compile(str(anchor["pattern"]))
    low, high = (float(v) for v in spec["page"])
    gap = (float(spec["line_gap"][0]), float(spec["line_gap"][1]))
    center = (float(wrapped["center"][0]), float(wrapped["center"][1]))
    columns = {str(k): (float(v[0]), float(v[1])) for k, v in spec["columns"].items()}
    fields = {str(k): re.compile(str(v)) for k, v in (spec.get("fields") or {}).items()}
    names = [str(wrapped["name"]), *columns]
    pages: dict[int, list[Text]] = defaultdict(list)
    for t in page_texts(pdf, advance=True):
        if t.text.strip() and low < t.y < high:
            pages[t.page].append(t)
    out = [names]
    for number, runs in sorted(pages.items()):
        rows = sorted((r.y for r in runs if anchor["x"][0] <= r.x < anchor["x"][1]
                       and pattern.fullmatch(r.text.strip())), reverse=True)  # fmt: skip
        cell = [r for r in runs if wrapped["x"][0] <= r.x < wrapped["x"][1]]
        lines = _cell_lines(cell, center)
        if not rows and not lines:
            continue
        ways, blocks = split_lines([y for y, _ in lines], rows, gap, float(spec.get("tol", 1.0)))
        if ways != 1:
            raise CenteredTableError(
                f"page {number}: {len(lines)} lines fit {len(rows)} rows in {ways} ways"
            )
        for y, (first, last) in zip(rows, blocks, strict=True):
            row = {names[0]: " ".join(text for _, text in lines[first:last])}
            for name, (x0, x1) in columns.items():
                near = [r for r in runs if x0 <= r.x < x1 and abs(r.y - y) <= gap[1]]
                on = sorted((r for r in near if abs(r.y - y) <= BASELINE), key=lambda r: r.x)
                # a centred cell of three lines has one above and one below; a line on one
                # side only is another thing (a total printed under the last row)
                more = any(r.y - y > BASELINE for r in near) and any(
                    y - r.y > BASELINE for r in near
                )
                row[name] = "" if more else _joined(on)
            for name, rx in fields.items():
                m = rx.search(row[name])
                row[name] = m[1] if m else ""
            missing = [k for k in spec.get("require") or [] if not row[str(k)]]
            if missing:
                raise CenteredTableError(f"page {number}, row at {y:.0f}: no {missing}")
            out.append([re.sub(r"\s+", " ", row[n]).strip() for n in names])
    return out
