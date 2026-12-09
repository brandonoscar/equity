"""Fixed-width text records: one shared cutter for the layouts county and state files publish.

A layout is written the way its source document writes it, then turned into Columns
(name, 0-based start, end exclusive) once:

  inclusive(spec)  (name, first column, last column), 1-based, both ends included
                   (Texas appraisal district and tax-office layouts)
  lengths(spec)    (name, first column, length), 1-based (Hamilton County TN trustee)
  widths(spec)     (name, width), fields back to back from column 1

cut(line, cols) returns {name: text} with surrounding spaces stripped; a line shorter than
the layout gives '' for the fields it does not reach. rows(lines, cols) cuts every non-blank
line, dropping the line ending first.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from functools import cache

Columns = tuple[tuple[str, int, int], ...]


@cache
def inclusive(spec: tuple[tuple[str, int, int], ...]) -> Columns:
    return tuple((name, a - 1, b) for name, a, b in spec)


@cache
def lengths(spec: tuple[tuple[str, int, int], ...]) -> Columns:
    return tuple((name, a - 1, a - 1 + n) for name, a, n in spec)


def widths(spec: Iterable[tuple[str, int]]) -> Columns:
    out, pos = [], 0
    for name, width in spec:
        out.append((name, pos, pos + width))
        pos += width
    return tuple(out)


def cut(line: str, cols: Columns) -> dict[str, str]:
    return {name: line[a:b].strip() for name, a, b in cols}


def rows(lines: Iterable[str], cols: Columns) -> Iterator[dict[str, str]]:
    for line in lines:
        line = line.rstrip("\r\n")
        if line.strip():
            yield cut(line, cols)
