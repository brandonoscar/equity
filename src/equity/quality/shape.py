"""Whether a new county day looks like the days before it, checked before it is stored.

    uv run python -m equity.quality.shape learn <source_id>     # from its parts on this machine
    uv run python -m equity.quality.shape judge <source_id>     # its own parts against that
    uv run python -m equity.quality.shape accept <source_id> [measure ...]
    uv run python -m equity.quality.shape replay [--to FILE]    # every saved sample, damaged

A site that renames, swaps or drops a column still answers, and the loader still finds rows: only
the values are in the wrong place or gone. equity.quality.fill compares whole builds; a daily load
adds one day at a time, and no day was ever compared with the ones before it.

A day is described by counts only (`describe`), never by its values:

  text columns    blank, a number, a date, an amount, words, or a mix
  numbers and ids the pattern of the text: "2026-0012345" is 9-99
  doc_type        OTHER or a named type
  dates           inside, before or after the day asked for (the planned date); blank or not
  amounts         the power of ten
  parties         none, one or several on a document; the sides named; people or companies, by role
  records         with a row in each table; an answer that held records and loaded none

`learn` adds up a source's last days: how often each of those is seen, and how much that share moves
from one day to the next. `judge` flags a day whose share is one the source's days would almost
never give (chance under ALPHA, by the beta-binomial distribution) and is far off (MIN_SHIFT). It
is arithmetic on counts: nothing is fitted to an outcome and nothing is guessed.

`guard` is what a load calls. While the check is off it only notes what it would have refused. A
real change at a site (Falls County TX stopped giving book and page numbers on 2026-09-21) looks
the same as damage: `accept <source_id>` says it is real.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import cache
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb

from equity.lake_sync import STOPPED, write_whole
from equity.quality.fill import OWN, TABLES
from equity.quality.footers import spread
from equity.quality.stored import PLANNED_BY, window
from equity.schema.clock import system_clock

RECORDS = "source_record"
Rows = Mapping[str, Sequence[Mapping[str, Any]]]  # table -> rows
Day = dict[str, dict[str, int]]  # measure -> {category: values}

SHAPE = "_shape.json"  # {part: shape} of a source's last KEEP good days, beside its parts
KEEP = 100
ASIDE = "_aside"  # days refused: <part>.json (why) and <part>/<table>.parquet (the rows)
PAUSE_AFTER = 3  # refused days in a row before the source stops

ALPHA = 1e-6
MIN_SHIFT = 0.2  # a share must move at least this far
MIN_DAYS = 20  # days with a value before a measure is judged
MIN_VALUES = 100
MIN_SEEN = 5  # values a day must hold to be judged
USUAL_SHARE = 0.002  # a category seen less often than this is counted as OTHER
LEAST_SPREAD, MOST_SPREAD = 0.01, 0.6  # of the share from day to day (0: always the same)
ONE_DAY_SPREAD = 0.05  # assumed when a single sample is all there is
MOST_ROWS = 20_000  # rows of a table described
OTHER = "(not usual)"  # no value a loader stores

# Columns printed as numbers or codes, whose pattern is described. Never a name or an address.
PATTERNED = frozenset({
    "instrument_number", "book", "page", "book_type", "case_number", "docket_number",
    "certificate_no", "ticket", "parcel_number", "apn",
})  # fmt: skip
# The two sides a document can name; any other role ("other") says nothing about the side.
FIRST = frozenset({"grantor", "borrower", "debtor", "assignor", "defendant"})
SECOND = frozenset({"grantee", "lender", "creditor", "assignee", "plaintiff"})
# Columns with a short list of values, each counted by itself.
LISTED = frozenset({"role", "party_kind", "amount_source"})
PARTY_LINKS = {"instrument_party": ("instrument", "instrument_uid"),
               "case_party": ("court_case", "case_uid")}  # fmt: skip

_NUMBER = re.compile(r"\d+")
_DATE = re.compile(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}([ T].*)?")
_AMOUNT = re.compile(r"\$? ?-?[\d,]+\.\d{2}")


class WrongShape(RuntimeError):
    """A day that does not look like the source's days before it; its rows are set aside."""


class Paused(WrongShape):
    """The last of PAUSE_AFTER such days in a row: the source is stopped until the owner looks."""


@cache
def _types() -> dict[str, dict[str, str]]:
    """{table: {column: type}} of today's schema, without the loader's and provenance columns."""
    from equity.schema.migrate import connect, migrate

    con = connect(":memory:")
    migrate(con, system_clock)
    out: dict[str, dict[str, str]] = defaultdict(dict)
    for t, c, k in con.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns"
    ).fetchall():
        if t in TABLES and c not in OWN:
            out[t][c] = k
    con.close()
    return dict(out)


def text_kind(value: Any) -> str:
    v = str(value).strip()
    if not v:
        return "blank"
    if _NUMBER.fullmatch(v):
        return "number"
    if _DATE.fullmatch(v):
        return "date"
    if _AMOUNT.fullmatch(v):
        return "amount"
    return "mix" if any(ch.isdigit() for ch in v) else "words"


def pattern(value: Any) -> str:
    """The value with letters as A and a run of digits as 9, or as 99 when it has five or more:
    a book that goes from 999 to 1000 keeps its pattern, a book holding a recording number does
    not. 24 characters at most."""
    v = re.sub(r"[^\W\d_]+", "A", str(value).strip()[:40])
    return re.sub(r"\d+", lambda m: "99" if len(m[0]) > 4 else "9", v)[:24] or "blank"


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _power(value: Any) -> str:
    try:
        n = float(value)
    except ValueError:
        return "not a number"
    if n < 0:
        return "negative"
    return "zero" if n == 0 else f"10^{math.floor(math.log10(n))}"


def describe(rows: Rows, asked: tuple[date, date] | None = None, given: int = 0) -> Day:
    """One day (or one sample) as counts. `asked`: the days its partition covers. `given`: the
    records in the site's answer, to tell a day with none from one whose records were all lost."""
    out: dict[str, Counter[str]] = defaultdict(Counter)
    planned = dict(PLANNED_BY)
    for table, types in _types().items():
        some = list(rows.get(table) or ())[:MOST_ROWS]
        for column, kind in types.items() if some else ():
            name = f"{table}.{column}"
            if column.endswith("_uid") or column.endswith("_id"):
                continue  # ours, made from the others
            for r in some:
                v = r.get(column)
                if v is None or v == "":
                    out[name]["blank"] += 1
                elif column in LISTED:
                    out[name][str(v)] += 1
                elif column == "doc_type":
                    out[name]["OTHER" if v == "OTHER" else "named"] += 1
                elif kind.startswith("DECIMAL"):
                    out[name][_power(v)] += 1
                elif kind == "DATE":
                    d = _as_date(v)
                    if asked is None or planned.get(table) != column or d is None:
                        out[name]["filled"] += 1
                    else:
                        out[name]["before" if d < asked[0] else
                                  "after" if d > asked[1] else "in"] += 1  # fmt: skip
                elif kind == "VARCHAR":
                    out[name][text_kind(v)] += 1
                    if column in PATTERNED:
                        out[f"{name} pattern"][pattern(v)] += 1
                else:
                    out[name]["filled"] += 1
    kinds = {r["party_id"]: str(r.get("party_kind")) for r in rows.get("party") or ()}
    for link, (table, uid) in PARTY_LINKS.items():
        if not (docs := rows.get(table)):
            continue
        on: dict[Any, set[Any]] = defaultdict(set)
        sides: dict[Any, set[str]] = defaultdict(set)
        for r in rows.get(link) or ():
            on[r[uid]].add(r["party_id"])
            role = str(r.get("role"))
            if side := "first" if role in FIRST else "second" if role in SECOND else "":
                sides[r[uid]].add(side)
                if r["party_id"] in kinds:
                    out[f"{link} {role}"][kinds[r["party_id"]]] += 1
        for doc in docs[:MOST_ROWS]:
            n = min(2, len(on[doc[uid]]))
            out[f"{table} parties"][("none", "one", "several")[n]] += 1
            if side := " and ".join(sorted(sides[doc[uid]])):
                out[f"{table} sides"][side] += 1
    if given:
        out["answer"]["loaded" if any(rows.get(t) for t in _types()) else "nothing loaded"] = given
    if records := rows.get(RECORDS):
        for table in _types():
            with_one = {r.get("source_record_id") for r in rows.get(table) or ()}
            hits = sum(r["source_record_id"] in with_one for r in records)
            out[f"records with {table}"] = Counter({"yes": hits, "no": len(records) - hits})
    return {m: dict(c) for m, c in out.items()}


@dataclass(frozen=True)
class Share:
    """How often one category is seen: its share of values, and how much days differ."""

    p: float
    spread: float


@dataclass
class Normal:
    days: int = 0
    measures: dict[str, dict[str, Share]] = field(default_factory=dict)


def _spread(seen: Sequence[tuple[int, int]], p: float) -> float:
    """The between-day spread of a share, by the method of moments: 0 when days differ only by
    chance, 1 when every day is all or nothing."""
    big = [(k, n) for k, n in seen if n >= MIN_SEEN]
    if len(big) < 2 or p in (0, 1):
        return LEAST_SPREAD
    weight = sum(n for _, n in big)
    between = sum(n * (k / n - p) ** 2 for k, n in big) / weight
    chance = p * (1 - p) * len(big) / weight
    room = p * (1 - p) * (1 - len(big) / weight)
    raw = (between - chance) / room if room > 0 else 0.0
    return min(MOST_SPREAD, max(LEAST_SPREAD, raw))


def learn(days: Iterable[Day], min_days: int = MIN_DAYS, min_values: int = MIN_VALUES) -> Normal:
    """The normal shape of a source from days taken as good."""
    seen: dict[str, list[dict[str, int]]] = defaultdict(list)
    total = 0
    for day in days:
        total += 1
        for m, cats in day.items():
            seen[m].append(cats)
    out = Normal(total)
    for m, each in sorted(seen.items()):
        sizes = [sum(c.values()) for c in each]
        values = sum(sizes)
        if len(each) < min_days or values < min_values:
            continue
        whole = Counter[str]()
        for c in each:
            whole.update(c)
        usual = [c for c, n in whole.items() if n / values >= USUAL_SHARE]
        shares: dict[str, Share] = {}
        for cat in [*sorted(usual), OTHER]:
            got = [sum(n for k, n in c.items() if k not in usual) if cat == OTHER else c.get(cat, 0)
                   for c in each]  # fmt: skip
            # Half a value each way, so a share never seen to vary is not taken as certain.
            p = (sum(got) + 0.5) / (values + 1)
            spread = _spread(list(zip(got, sizes, strict=True)), p)
            shares[cat] = Share(p, ONE_DAY_SPREAD if len(each) < 2 else spread)
        out.measures[m] = shares
    return out


def chance(k: int, n: int, s: Share) -> float:
    """The chance that a normal day of n values holds as few as k of the category (or as many as
    k, when k is above its share): the tail of the beta-binomial distribution."""
    a, b = s.p * (1 - s.spread) / s.spread, (1 - s.p) * (1 - s.spread) / s.spread
    if k / n > s.p:  # as many as k of it is as few as n - k of the rest
        k, a, b = n - k, b, a
    lg = math.lgamma
    base = lg(n + 1) + lg(a + b) - lg(a) - lg(b) - lg(n + a + b)
    logs = [base - lg(i + 1) - lg(n - i + 1) + lg(i + a) + lg(n - i + b) for i in range(k + 1)]
    top = max(logs)
    return min(1.0, math.exp(top) * sum(math.exp(x - top) for x in logs))


@dataclass(frozen=True)
class Off:
    measure: str
    category: str
    usual: float
    share: float
    values: int

    def __str__(self) -> str:
        what = "something not seen before" if self.category == OTHER else self.category
        return (f"{self.measure}: {what} in {self.share:.0%} of {self.values:,}, "
                f"usually {self.usual:.0%}")  # fmt: skip


def judge(normal: Normal, day: Day, alpha: float = ALPHA) -> list[Off]:
    """What is wrong with the day, furthest off first; empty for an ordinary one."""
    found = []
    for m, shares in normal.measures.items():
        cats = day.get(m)
        n = sum(cats.values()) if cats else 0
        if not cats or n < MIN_SEEN:
            continue
        for cat, s in shares.items():
            k = (sum(v for c, v in cats.items() if c not in shares) + cats.get(OTHER, 0)
                 if cat == OTHER else cats.get(cat, 0))  # fmt: skip
            if abs(k / n - s.p) >= MIN_SHIFT and chance(k, n, s) < alpha:
                found.append(Off(m, cat, s.p, k / n, n))
    return sorted(found, key=lambda o: (-abs(o.share - o.usual), o.measure, o.category))


# --- a load ---------------------------------------------------------------------------------


def rows_of(con: duckdb.DuckDBPyConnection, name: Callable[[str], str | None] = lambda t: t
            ) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The current rows `describe` needs. `name` gives what to read a table from (None: nothing)."""
    out: dict[str, list[dict[str, Any]]] = {}
    for table in [*_types(), RECORDS]:
        source = name(table)
        if source is None:
            continue
        current = "" if table in ("address", RECORDS) else " WHERE superseded_at IS NULL"
        cur = con.execute(f"SELECT * FROM {source}{current}")  # noqa: S608
        cols = [d[0] for d in cur.description or ()]
        if got := [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]:
            out[table] = got
    return out


def given(con: duckdb.DuckDBPyConnection, log: str = "fetch_log",
          root: Path = Path()) -> int:  # fmt: skip
    """The records in the raw answers a part was read from: its longest list of like records. 0
    when an answer is not JSON or its file is not here. Raw paths are as the build wrote them,
    relative to the folder that holds data/ (`root`)."""
    most = 0
    for (raw,) in con.execute(f"SELECT raw_path FROM {log}").fetchall():  # noqa: S608
        try:
            body = json.loads(gzip.decompress((root / raw).read_bytes()))
        except (OSError, ValueError):
            continue
        most = max([most, *map(len, record_lists(body))])
    return most


def in_a_row(out: Path, part: str) -> int:
    """How many parts up to and including this one were set aside, with none finished between."""
    n, i = 0, int(part)
    while i >= 0 and (out / ASIDE / f"{i:05d}.json").exists():
        n, i = n + 1, i - 1
    return n


def history(out: Path) -> dict[str, Day]:
    """{part: shape} of the source's last good days; empty before the first."""
    known = out / SHAPE
    found: dict[str, Day] = json.loads(known.read_text()) if known.exists() else {}
    return found


def _remember(out: Path, days: Mapping[str, Day]) -> None:
    write_whole(out / SHAPE, json.dumps(dict(sorted(days.items())[-KEEP:]), sort_keys=True))


def guard(con: duckdb.DuckDBPyConnection, out: Path, part: str, params: Mapping[str, Any],
          on: bool = False) -> list[Off]:  # fmt: skip
    """Judge one day's scratch database before it is exported to `out`, against the source's last
    good days; fewer than MIN_DAYS of them, and it passes. Only parts that cover dates are judged.

    A day that is off is printed and noted in `_quality/<part>.shape.json`. With `on`, its rows go
    to `_aside/<part>/`, not to the source's tables, and WrongShape is raised: the build leaves the
    day unfinished and asks for it again next time. At PAUSE_AFTER such days in a row the source
    is marked stopped (lake_sync.STOPPED), as one whose site refused is, and Paused is raised."""
    asked = window(params)
    if asked is None:
        return []
    day = describe(rows_of(con), asked, given(con))
    known = history(out)
    off = judge(learn(d for p, d in known.items() if p != part), day)
    note, aside = out / "_quality" / f"{part}.shape.json", out / ASIDE
    if not off:
        note.unlink(missing_ok=True)
        (aside / f"{part}.json").unlink(missing_ok=True)
    if day and (not off or not on):
        _remember(out, {**known, part: day})
    if not off:
        return []
    why = {"params": dict(params), "why": [str(o) for o in off],
           "off": sorted({o.measure for o in off})}  # fmt: skip
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(json.dumps(why, indent=1))
    print(f"shape warning {out.name} {part}: {'; '.join(str(o) for o in off[:3])}", flush=True)
    if not on:
        return off
    (aside / part).mkdir(parents=True, exist_ok=True)
    for table in _types():
        if con.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchall():  # noqa: S608
            con.execute(f"COPY {table} TO '{(aside / part / table).as_posix()}.parquet' "
                        "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    (aside / f"{part}.json").write_text(json.dumps(why, indent=1))
    n = in_a_row(out, part)
    if n < PAUSE_AFTER:
        raise WrongShape(f"{out.name} {part}: {off[0]}")
    told = f"{n} days in a row do not look like the ones before: {off[0]}"
    write_whole(out / STOPPED, json.dumps(
        {"at": system_clock().isoformat(), "error": Paused.__name__, "message": told},
        sort_keys=True))  # fmt: skip
    raise Paused(f"{out.name} {part}: {told}")


def parts_here(src: Path) -> Iterator[tuple[str, dict[str, Any], Day]]:
    """(part, params, its shape) of each part of a source built on this machine."""
    con = duckdb.connect()
    for marker in sorted((src / "_parts").glob("*.json")):
        params = json.loads(marker.read_text()).get("params") or {}

        def files(table: str, part: str = marker.stem) -> str | None:
            found = [p for g in (f"{part}.parquet", f"{part}_*.parquet")
                     for p in (src / table).glob(g)]  # fmt: skip
            listed = ", ".join("'" + p.as_posix().replace("'", "''") + "'" for p in found)
            return f"read_parquet([{listed}])" if found else None

        log = files("fetch_log")
        n = given(con, log, src.resolve().parents[2]) if log else 0
        yield marker.stem, params, describe(rows_of(con, files), window(params), n)


# --- damage, for the replay --------------------------------------------------------------------

Record = dict[str, Any]


def record_lists(body: Any) -> list[list[Record]]:
    """The lists of like records in a saved answer: the ones a site's columns come in."""
    out: list[list[Record]] = []

    def walk(v: Any) -> None:
        if isinstance(v, list) and len(v) >= 2 and all(isinstance(x, dict) for x in v):
            if all(set(x) == {"attributes"} or "attributes" in x for x in v):
                out.append([x["attributes"] for x in v if isinstance(x["attributes"], dict)])
            else:
                out.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)

    walk(body)
    return out


def _columns(rows: Sequence[Record]) -> list[str]:
    return list(dict.fromkeys(k for r in rows for k in r))


def rename(rows: Sequence[Record], column: str) -> None:
    for r in rows:
        if column in r:
            r[column + "_new"] = r.pop(column)


def blank(rows: Sequence[Record], column: str) -> None:
    for r in rows:
        if column in r:
            r[column] = type(r[column])() if isinstance(r[column], (str, list, dict)) else None


def swap(rows: Sequence[Record], a: str, b: str) -> None:
    for r in rows:
        r[a], r[b] = r.get(b), r.get(a)


def shift(rows: Sequence[Record]) -> None:
    """Every value one column to the right, as when a site adds a column at the front."""
    cols = _columns(rows)
    for r in rows:
        old = [r.get(c) for c in cols]
        for c, v in zip(cols, [old[-1], *old[:-1]], strict=True):
            r[c] = v


Damage = Callable[[Sequence[Record]], None]


def damages(rows: Sequence[Record]) -> Iterator[tuple[str, str, Damage]]:
    """(kind, what, how) of each damage done to a sample's records: every column renamed and
    blanked, each pair of neighbours swapped, and the whole row shifted."""
    cols = [c for c in _columns(rows) if any(r.get(c) not in (None, "", [], {}) for r in rows)]
    for c in cols:
        yield "renamed", c, lambda rs, c=c: rename(rs, c)  # type: ignore[misc]
        yield "blanked", c, lambda rs, c=c: blank(rs, c)  # type: ignore[misc]
    for a, b in pairwise(cols):
        yield "swapped", f"{a} and {b}", lambda rs, a=a, b=b: swap(rs, a, b)  # type: ignore[misc]
    if len(cols) > 1:
        yield "shifted", "every column", shift


def _table_rows(adapter: Any, content: bytes, uri: str) -> dict[str, list[Mapping[str, Any]]]:
    from equity.adapters.base import Fetched

    at = datetime(2026, 12, 31, tzinfo=UTC)  # after every sample was saved
    out: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for item in adapter.normalize(
        Fetched(adapter.source_id, uri, at, 200, content, "application/octet-stream")
    ):
        out[item.table].append(item.row)
    return out


def replay_sample(
    source_id: str, name: str, content: bytes, normal: Normal | None = None,
    asked: tuple[date, date] | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """Each damage done to one saved answer and what became of it, against the source's `normal`
    or, without one, against the undamaged sample itself:

    stopped     the loader itself refused the answer
    caught      the shape check flags the day
    no change   the loaded rows are the same: the column is not one the loader reads
    small       fewer than MIN_SEEN rows of a table changed, too few for a check on one day
    missed      the loaded rows changed and nothing noticed
    """
    from equity.adapters.registry import by_source_id

    adapter = by_source_id(source_id)()
    try:
        body = json.loads(content)
    except ValueError:
        return []
    good = _table_rows(adapter, content, name)
    if normal is None:
        normal = learn([describe(good, asked, _longest(body))], min_days=1, min_values=MIN_SEEN)
    facts = {t: _facts(t, rows) for t, rows in good.items() if t in TABLES}
    out = []
    for i, original in enumerate(record_lists(body)):
        for kind, what, how in list(damages(original)):
            copy = json.loads(content)
            how(record_lists(copy)[i])
            try:
                bad = _table_rows(adapter, json.dumps(copy).encode(), name)
            except Exception:  # any error: the loader stops, and says so
                result = "stopped"
            else:
                result = _outcome(facts, bad, normal, asked, _longest(copy))
            out.append({"source_id": source_id, "sample": name, "damage": kind, "what": what,
                        "rows": len(original), "result": result})  # fmt: skip
    return out


def _longest(body: Any) -> int:
    return max(map(len, record_lists(body)), default=0)


def _outcome(facts: Mapping[str, Counter[str]], bad: Rows, normal: Normal,
             asked: tuple[date, date] | None, held: int) -> str:  # fmt: skip
    changed = 0
    for t in {*facts, *(t for t in bad if t in TABLES)}:
        now, was = _facts(t, bad.get(t, ())), facts.get(t, Counter())
        changed = max(changed, (was - now).total(), (now - was).total())
    if not changed:
        return "no change"
    if judge(normal, describe(bad, asked, held)):
        return "caught"
    return "small" if changed < MIN_SEEN else "missed"


def _facts(table: str, rows: Iterable[Mapping[str, Any]]) -> Counter[str]:
    """The rows as text, without the loader's own columns, to tell whether damage changed any."""
    known = _types()[table]
    return Counter(
        json.dumps({k: v for k, v in r.items() if k in known and v not in (None, "")},
                   sort_keys=True, default=str) for r in rows)  # fmt: skip


def built_days(src: Path, n: int, learned: int) -> tuple[Normal, list[tuple[str, bytes, Any]]]:
    """The normal shape of the first `learned` days with records of a source built here, and `n`
    later ones, evenly spread, as (day, raw answer, days asked)."""
    held = [(p, q, d) for p, q, d in parts_here(src) if d]
    normal = learn(d for _, _, d in held[:learned])
    out = []
    names = {p: q for p, q, d in held[learned:]}
    for part in spread(sorted(names), n):
        log = (src / "fetch_log" / f"{part}.parquet").as_posix()
        for (raw,) in duckdb.execute(f"SELECT raw_path FROM '{log}'").fetchall():  # noqa: S608
            # raw_path is as the build wrote it: relative to the folder that holds data/lake
            content = gzip.decompress((src.resolve().parents[2] / raw).read_bytes())
            out.append((str(names[part]), content, window(names[part])))
    return normal, out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.shape")
    ap.add_argument("--lake", type=Path, default=Path("data") / "lake")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, what in (("learn", "take the last days of a source built here as its normal shape"),
                       ("judge", "check a source's own parts against it")):  # fmt: skip
        p = sub.add_parser(name, help=what)
        p.add_argument("source_id")
    ac = sub.add_parser("accept", help="a real change at the source: learn a measure again")
    ac.add_argument("source_id")
    ac.add_argument("measures", nargs="*", help="default: all that its set-aside days name")
    rp = sub.add_parser("replay", help="damage every saved sample and count what is caught")
    rp.add_argument("--samples", type=Path, default=Path("tests") / "fixtures" / "adapters")
    rp.add_argument("--only", nargs="*", default=[])
    rp.add_argument(
        "--built",
        action="store_true",
        help="damage real days of the --only sources built here instead",
    )
    rp.add_argument("--jobs", type=int, default=1)
    rp.add_argument("--to", type=Path)
    args = ap.parse_args(argv)
    if args.cmd == "replay":
        built = args.lake if args.built else None
        return _replay(args.samples, built, args.only, args.jobs, args.to)
    src = args.lake / args.source_id
    if args.cmd == "learn":
        _remember(src, {p: day for p, _, day in parts_here(src) if day})
        normal = learn(history(src).values())
        print(f"{args.source_id}: {normal.days:,} days, {len(normal.measures)} measures")
        return 0
    known = history(src)
    if args.cmd == "accept":
        named = {m for f in (src / ASIDE).glob("*.json") for m in json.loads(f.read_text())["off"]}
        drop = set(args.measures) or named
        have = {m for d in known.values() for m in d}
        if not drop or not drop <= have:
            print(f"no such measure; one of {sorted(have)}", file=sys.stderr)
            return 1
        _remember(src, {p: {m: c for m, c in d.items() if m not in drop} for p, d in known.items()})
        stop = src / STOPPED
        if stop.exists() and json.loads(stop.read_text())["error"] == Paused.__name__:
            stop.unlink()
        print(f"{args.source_id}: learning again: {', '.join(sorted(drop))}")
        return 0
    normal, bad = learn(known.values()), 0
    for part, params, day in parts_here(src):
        if off := judge(normal, day):
            bad += 1
            print(f"{part} {params}: {'; '.join(str(o) for o in off[:3])}")
    print(f"{bad:,} parts are off")
    return 0


def _replay_dir(folder: Path) -> list[dict[str, Any]]:
    files = [p for p in sorted(folder.iterdir()) if p.is_file()]
    return [r for p in files for r in replay_sample(folder.name, p.name, p.read_bytes())]


def _replay_built(src: Path) -> list[dict[str, Any]]:
    normal, days = built_days(src, n=20, learned=250)
    return [r for day, raw, asked in days
            for r in replay_sample(src.name, day, raw, normal, asked)]  # fmt: skip


def _replay(samples: Path, built: Path | None, only: list[str], jobs: int, to: Path | None) -> int:
    from concurrent.futures import ProcessPoolExecutor

    todo = [d for d in sorted((built or samples).iterdir())
            if d.is_dir() and (not only or d.name in only)]  # fmt: skip
    results: list[dict[str, Any]] = []
    with ProcessPoolExecutor(jobs) as pool:
        for got in pool.map(_replay_built if built else _replay_dir, todo):
            results += got
    if to is not None:
        to.write_text("".join(json.dumps(r) + "\n" for r in results))
    count = Counter((r["damage"], r["result"]) for r in results)
    names = ("stopped", "caught", "missed", "small", "no change")
    print(f"{len(todo):,} sources; damage: " + ", ".join(names))
    for kind in ("renamed", "blanked", "swapped", "shifted"):
        print(f"{kind}: " + ", ".join(f"{count[kind, n]:,}" for n in names))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
