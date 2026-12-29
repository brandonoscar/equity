"""Which sources can prove a judgment was paid: endings per source, and an alarm on a drop.

    uv run python -m equity.quality.endings measure --lake data/lake SOURCE ... [--out FILE]
    uv run python -m equity.quality.endings compare BEFORE.json AFTER.json

measure reads each source's stored rows from a lake folder (judgment, judgment_event,
judgment_lien_filing, clock_event, instrument, instrument_ref, docket_entry: whatever it has)
through equity.matching.claim_events, and counts, per source and per year a judgment was
entered (or recorded), the judgments and those with an ending, by reason: satisfied, vacated,
released (equity.matching.claim_events.ending_reasons), and also partly paid, assigned and
renewed. Counts only: no party table is read. A source with judgments and no ending in any year
is labelled `never prints endings`: there an open judgment is not evidence that it is owed.

compare puts two measures of the same sources side by side (two loads) and raises an alarm
for a source whose ending rate fell sharply: over the entry years both measures hold, with at
least MIN_JUDGMENTS judgments in each, the rate is below (1 - DROP) of what it was and at least
MIN_POINTS lower; or the source had MIN_ENDED endings or more and now has none. Exit status 1
when there is an alarm. Exact rules, no AI.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import duckdb

from equity.matching import claim_events

DROP = 0.5  # the rate fell by half or more
MIN_POINTS = 0.05  # and by five percentage points or more
MIN_JUDGMENTS = 100  # judgments in the years compared, in each measure
MIN_ENDED = 10  # endings before, for "now none" to count
JUDGMENT_DOC_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT")
OTHER = ("partly_paid", "assigned", "renewed")


@dataclass
class Year:
    judgments: int = 0
    ended: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)  # ended, by what ended it
    partly_paid: int = 0
    assigned: int = 0
    renewed: int = 0


@dataclass
class SourceEndings:
    source_id: str
    years: dict[str, Year]  # entry year ('unknown' when undated) -> counts

    @property
    def judgments(self) -> int:
        return sum(y.judgments for y in self.years.values())

    @property
    def ended(self) -> int:
        return sum(y.ended for y in self.years.values())

    @property
    def label(self) -> str:
        if not self.judgments:
            return "no judgments"
        return "never prints endings" if not self.ended else "prints endings"


def _files(lake: Path, source: str, table: str) -> list[str]:
    return sorted(p.as_posix() for p in (lake / source / table).glob("*.parquet"))


def _current(con: duckdb.DuckDBPyConnection, files: list[str]) -> str:
    """The rows of these files still current (no superseded_at, where the files have one).
    The paths are the lake's own file names, never user text."""
    src = f"read_parquet({files}, union_by_name = true)"
    describe = "DESCRIBE SELECT * FROM " + src  # noqa: S608
    cols = {str(r[0]) for r in con.execute(describe).fetchall()}
    where = " WHERE superseded_at IS NULL" if "superseded_at" in cols else ""
    return "(SELECT * FROM " + src + where + ")"  # noqa: S608


def _judgments_sql(con: duckdb.DuckDBPyConnection, lake: Path, source: str) -> str | None:
    """uid, entry year of the source's judgments: its judgment rows, else its judgment
    instruments (a lien list or a recorder index)."""
    j = _files(lake, source, "judgment")
    if j:
        return ("SELECT DISTINCT judgment_uid AS uid, year(TRY_CAST(entered_on AS DATE)) AS y "
                "FROM " + _current(con, j))  # fmt: skip
    i = _files(lake, source, "instrument")
    if i:
        kinds = ", ".join(f"'{k}'" for k in JUDGMENT_DOC_TYPES)
        cols = "DISTINCT instrument_uid AS uid, year(TRY_CAST(recorded_on AS DATE)) AS y"
        rows = _current(con, i) + " WHERE doc_type IN (" + kinds + ")"
        return "SELECT " + cols + " FROM " + rows  # noqa: S608
    return None


def measure(lake: Path, sources: Iterable[str]) -> list[SourceEndings]:
    out = []
    for source in sorted(set(sources)):
        con = duckdb.connect()
        sql = _judgments_sql(con, lake, source)
        years: dict[str, Year] = {}
        if sql is not None:
            claim_events.build(con, lake, [source])
            claim_events.endings(con)
            rows = con.execute(f"""
                WITH j AS ({sql})
                SELECT coalesce(CAST(j.y AS VARCHAR), 'unknown'), count(*),
                       count(*) FILTER (WHERE e.ended), e.ended_by,
                       count(*) FILTER (WHERE e.partial_payments > 0),
                       count(*) FILTER (WHERE list_has_any(e.reasons, ['assigned'])),
                       count(*) FILTER (WHERE list_has_any(e.reasons, ['renewed', 'revived']))
                FROM j LEFT JOIN (SELECT *, [s.reason FOR s IN statements] AS reasons
                                  FROM claim_event_ending) e ON e.uid = j.uid
                GROUP BY ALL""").fetchall()  # noqa: S608
            for y, n, ended, by, partly, assigned, renewed in rows:
                yr = years.setdefault(str(y), Year())
                yr.judgments += int(n)
                yr.ended += int(ended)
                if by is not None:
                    yr.by_reason[str(by)] = yr.by_reason.get(str(by), 0) + int(ended)
                yr.partly_paid += int(partly)
                yr.assigned += int(assigned)
                yr.renewed += int(renewed)
        con.close()
        out.append(SourceEndings(source, dict(sorted(years.items()))))
    return out


def to_json(measured: Iterable[SourceEndings]) -> dict[str, Any]:
    return {m.source_id: {"label": m.label, "judgments": m.judgments, "ended": m.ended,
                          "years": {y: asdict(v) for y, v in m.years.items()}}
            for m in measured}  # fmt: skip


def from_json(data: Mapping[str, Any]) -> list[SourceEndings]:
    return [SourceEndings(sid, {y: Year(**v) for y, v in d["years"].items()})
            for sid, d in sorted(data.items())]  # fmt: skip


@dataclass(frozen=True)
class Alarm:
    source_id: str
    before: float
    after: float
    judgments_before: int
    judgments_after: int
    years: tuple[str, ...]
    why: str


def compare(before: Iterable[SourceEndings], after: Iterable[SourceEndings]) -> list[Alarm]:
    """Alarms for sources in both measures whose ending rate fell sharply (module docstring)."""
    old = {m.source_id: m for m in before}
    alarms = []
    for new in after:
        prev = old.get(new.source_id)
        if prev is None:
            continue
        years = tuple(sorted(set(prev.years) & set(new.years) - {"unknown"}))
        nb = sum(prev.years[y].judgments for y in years)
        na = sum(new.years[y].judgments for y in years)
        eb = sum(prev.years[y].ended for y in years)
        ea = sum(new.years[y].ended for y in years)
        if nb < MIN_JUDGMENTS or na < MIN_JUDGMENTS:
            continue
        rb, ra = eb / nb, ea / na
        why = ""
        if eb >= MIN_ENDED and ea == 0:
            why = f"had {eb:,} endings, now none"
        elif ra < rb * (1 - DROP) and rb - ra >= MIN_POINTS:
            why = f"ending rate fell from {rb:.1%} to {ra:.1%}"
        if why:
            alarms.append(Alarm(new.source_id, rb, ra, nb, na, years, why))
    return alarms


def render(measured: Iterable[SourceEndings]) -> str:
    rows = list(measured)
    reasons = sorted({r for m in rows for y in m.years.values() for r in y.by_reason})
    out = ["| Source | Label | Judgments | Ended | " + " | ".join(reasons)
           + " | Partly paid | Assigned | Renewed | Years |",
           "|---|---|---:|---:|" + "---:|" * (len(reasons) + 3) + "---|"]  # fmt: skip
    for m in rows:
        ys = [y for y in m.years if y != "unknown"]
        span = f"{ys[0]}-{ys[-1]}" if ys else ""

        def tot(f: str, m: SourceEndings = m) -> int:
            return sum(int(getattr(y, f)) for y in m.years.values())

        by = [sum(y.by_reason.get(r, 0) for y in m.years.values()) for r in reasons]
        out.append(f"| {m.source_id} | {m.label} | {m.judgments:,} | {m.ended:,} | "
                   + " | ".join(f"{n:,}" for n in by)
                   + f" | {tot('partly_paid'):,} | {tot('assigned'):,} | {tot('renewed'):,}"
                   f" | {span} |")  # fmt: skip
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.quality.endings")
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("measure")
    m.add_argument("sources", nargs="+")
    m.add_argument("--lake", default="data/lake")
    m.add_argument("--out", help="write the measure as JSON (for a later compare)")
    c = sub.add_parser("compare")
    c.add_argument("before")
    c.add_argument("after")
    args = ap.parse_args(argv)
    if args.cmd == "measure":
        measured = measure(Path(args.lake), args.sources)
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(json.dumps(to_json(measured), indent=1, sort_keys=True))
        print(render(measured))
        return 0
    before = from_json(json.loads(Path(args.before).read_text()))
    after = from_json(json.loads(Path(args.after).read_text()))
    alarms = compare(before, after)
    for a in alarms:
        print(f"ALARM {a.source_id}: {a.why} (entry years {a.years[0]}-{a.years[-1]}, "
              f"{a.judgments_before:,} then {a.judgments_after:,} judgments)")  # fmt: skip
    if not alarms:
        print("no source's ending rate fell sharply")
    return 1 if alarms else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
