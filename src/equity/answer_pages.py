"""One page of a search tool's answer, whole records only, and what it shows of the total.

An answer is a list of records, or a sheet: fields, and lists of records under them. A page
keeps every field and as many whole records as fit in PAGE_CHARS, in the answer's own order, so
each page is JSON of the answer's own shape and the pages together are the whole answer. A
record is never cut: one that is larger than a page is sent alone and whole, and that is said.

Two forms:
    full   the answer as the tool gives it
    short  smaller pages; fields with nothing in them are left out, and a list inside a record
           keeps its first SHORT_ITEMS with `<field>_total` saying how many there are
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

# A client reads about 25,000 tokens of one result, and JSON with ids in it runs to about two
# characters a token at worst, so a full page and the texts beside it stay inside that.
PAGE_CHARS = {"full": 40_000, "short": 10_000}
SHORT_ITEMS = 3
Path = tuple[str, ...]  # the keys from the answer down to one of its lists; () is the answer


@dataclass(frozen=True)
class Page:
    text: str  # JSON
    showing: str


def dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), default=str)


def _lists(value: Any, path: Path = ()) -> Iterator[tuple[Path, list[Any]]]:
    """The lists of records of an answer, through its nested fields but not into a record."""
    if isinstance(value, list):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _lists(v, (*path, str(k)))


def _with(value: Any, keep: dict[Path, list[Any]], path: Path = ()) -> Any:
    """The answer with each of its lists replaced by the records kept of it."""
    if isinstance(value, list):
        return keep.get(path, [])
    if isinstance(value, dict):
        return {k: _with(v, keep, (*path, str(k))) for k, v in value.items()}
    return value


def _brief(record: Any) -> Any:
    if not isinstance(record, dict):
        return record
    out: dict[str, Any] = {}
    for k, v in record.items():
        if v is None or v in ("", [], {}):
            continue
        if isinstance(v, list):
            out[k] = [_brief(x) for x in v[:SHORT_ITEMS]]
            if len(v) > SHORT_ITEMS:
                out[f"{k}_total"] = len(v)
        else:
            out[k] = _brief(v)
    return out


def _short(answer: Any) -> Any:
    """The short form: each record brief, and the lists of records still whole."""
    whole = {path: [_brief(r) for r in rows] for path, rows in _lists(answer)}
    return _with(answer, whole)


def paged(answer: Any, form: str = "full", page: int = 1, more: str = "") -> Page:
    """Page `page` of the answer. `more` says that the tool's own limit left records out."""
    if form not in PAGE_CHARS:
        raise ValueError(f"form is {' or '.join(PAGE_CHARS)}, not {form!r}")
    if form == "short":
        answer = _short(answer)
    room = PAGE_CHARS[form] - len(dumps(_with(answer, {})))
    lists = dict(_lists(answer))
    pages: list[dict[Path, list[int]]] = [{}]
    used = 0
    for path, rows in lists.items():
        for i, r in enumerate(rows):
            size = len(dumps(r)) + 1
            if used and used + size > room:
                pages.append({})
                used = 0
            pages[-1].setdefault(path, []).append(i)
            used += size
    if not 1 <= page <= len(pages):
        raise ValueError(f"there is no page {page}: this answer has {len(pages)}")
    here = pages[page - 1]
    text = dumps(_with(answer, {p: [lists[p][i] for i in ids] for p, ids in here.items()}))
    said = [
        f"{'.'.join(path) or 'records'} "
        + (f"{here[path][0] + 1}-{here[path][-1] + 1}" if path in here else "none")
        + f" of {len(rows)}"
        for path, rows in lists.items()
        if rows
    ]
    out = f"Showing: page {page} of {len(pages)}" + (f": {'; '.join(said)}" if said else "") + "."
    if page < len(pages):
        out += f" Next: page={page + 1}"
        out += "." if form == "short" else ", or form=short for smaller pages."
    size = max((len(dumps(lists[p][i])) for p, ids in here.items() for i in ids), default=0)
    if size > room:
        out += f" One record is {size:,} characters, over a page, and is sent whole."
    return Page(text, f"{out} {more}".rstrip())
