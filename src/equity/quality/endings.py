"""Which sources can prove a judgment was paid: endings per source, and an alarm on a drop.

    uv run python -m equity.quality.endings measure --lake data/lake SOURCE ... [--out FILE]
    uv run python -m equity.quality.endings compare BEFORE.json AFTER.json
    uv run python -m equity.quality.endings index --lake data/lake SOURCE ...
    uv run python -m equity.quality.endings since --lake data/lake SOURCE ... --out FILE

measure reads each source's stored rows from a lake folder (judgment, judgment_event,
judgment_lien_filing, clock_event, instrument, instrument_ref, docket_entry: whatever it has)
through equity.matching.claim_events, and counts, per source and per year a judgment was
entered (or recorded), the judgments and those with an ending, by reason: satisfied, vacated,
released (equity.matching.claim_events.ending_reasons), and also partly paid, assigned and
renewed. Counts only: no party table is read. A source with judgments and no ending in any year
is labelled `never prints endings` when it has MIN_JUDGMENTS judgments or more, and `too few
judgments to tell` below that: in neither is an open judgment evidence that it is owed.

Whether a source records payments, and from when (records_payments_since): the first entry
year from which endings are dense. A year is dense when, against the judgments entered in it,
both its judgments that ended and the endings dated in it (whatever the judgment's entry year)
are at least DENSE_ENDED and at least DENSE_SHARE: the first says its judgments get endings,
the second that the source was recording endings then (an ending paid before the source
recorded them would not show). Undated endings count for the first test only. The answer is
the earliest year Y such that Y and every later entry year are dense, passing over the
YOUNG_YEARS most recent years before as_of (still young: their judgments have had little time
to be paid) and years after as_of (typed wrong in the source). None when no year qualifies:
then the source as a whole is False (MIN_JUDGMENTS or more judgments and no ending) or None
(can't tell: too few, or only sparse endings), and one stray ending never makes it "yes".

reading(measure, status, entered_on, partly_paid, unread_disposition) is
equity.debt_status.payment_reading on it: an open judgment reads `unpaid` only when it was
entered in or after that year; one entered before, or with no date, reads `payoffs not checked`
(the words equity.matching.payoffs already writes); one with a recorded partial payment reads
`partly paid, balance not checked`, never plain `unpaid`; one whose court printed a disposition
the config does not map (claim_events reason disposition_not_read: Settled, Discontinued,
Released, Vacated, an undated Satisfied) reads `court disposition not read`; one whose court
marks its case closed, with no disposition on it (claim_events reason case_closed, CountySuite
courts), reads `case closed, payoff not stated`. Unknown is never "no". readings(lake, source)
applies it to every judgment of a source from its stored rows.

index profiles a recorder or clerk index (instrument, instrument_ref): its records and
judgments, the ending documents it prints (doc_type RELEASE, PARTIAL_RELEASE) by type, their
first and last dates, and how many carry a release reference to the record they end
(instrument_ref releases, satisfies_judgment, partial_release), how many of those cite a record
in the loaded rows, and how many cite a judgment. An ending with no reference can be tied to
its debt only by the parties' names, which equity.matching.claim_events does not do.

since writes the committed measure (config/payment_records.yaml) that
equity.matching.payoffs reads: per source, the entry year from which it records payments
(records_payments_since; null when no year qualifies), with the counts it was derived from and
the day it was measured. Counts only. Re-run it when a source's judgments are reloaded.

compare puts two measures of the same sources side by side (two loads) and raises an alarm
for a source whose ending rate fell sharply: over the entry years both measures hold, with at
least MIN_JUDGMENTS judgments in each, the rate is below (1 - DROP) of what it was and at least
MIN_POINTS lower; or the source had MIN_ENDED endings or more and now has none. Exit status 1
when there is an alarm. Exact rules, no AI.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import duckdb

from equity import debt_status
from equity.matching import claim_events

DROP = 0.5  # the rate fell by half or more
MIN_POINTS = 0.05  # and by five percentage points or more
MIN_JUDGMENTS = 100  # judgments in the years compared, in each measure
MIN_ENDED = 10  # endings before, for "now none" to count
DENSE_ENDED = 10  # a dense entry year: at least this many of its judgments ended
DENSE_SHARE = 0.05  # and at least this share of them
YOUNG_YEARS = 2  # the most recent entry years, passed over by the density rule
JUDGMENT_DOC_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT")
ENDING_DOC_TYPES = ("RELEASE", "PARTIAL_RELEASE")
RELEASE_REFS = ("releases", "satisfies_judgment", "partial_release")
OTHER = ("partly_paid", "assigned", "renewed")


@dataclass
class Year:
    judgments: int = 0
    ended: int = 0
    by_reason: dict[str, int] = field(default_factory=dict)  # ended, by what ended it
    partly_paid: int = 0
    assigned: int = 0
    renewed: int = 0
    ended_in: int = 0  # judgments (any entry year) whose ending is dated in this year
    disposition_not_read: int = 0  # open judgments whose court printed a disposition not mapped
    case_closed: int = 0  # open judgments, no disposition, whose case the court marks closed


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
        if self.ended:
            return "prints endings"
        return "never prints endings" if self.judgments >= MIN_JUDGMENTS else NOT_MEASURED


NOT_MEASURED = "too few judgments to tell"


def dense(v: Year) -> bool:
    """Both of the year's tests (module docstring): its judgments ended, and endings dated in
    it, each at least DENSE_ENDED and DENSE_SHARE of the judgments entered in it."""
    floor = max(DENSE_ENDED, DENSE_SHARE * v.judgments)
    return v.judgments > 0 and v.ended >= floor and v.ended_in >= floor


def records_payments_since(m: SourceEndings, as_of: dt.date | None = None) -> int | None:
    """The first entry year from which the source's endings are dense (module docstring)."""
    today = (as_of or dt.datetime.now(dt.UTC).date()).year
    counted = sorted((int(y), v) for y, v in m.years.items() if y.isdigit() and int(y) <= today)
    since = None
    for year, v in reversed(counted):
        if year > today - YOUNG_YEARS:
            continue  # still young: passed over
        if dense(v):
            since = year
        else:
            break
    return since


def records_payments(m: SourceEndings, as_of: dt.date | None = None) -> bool | None:
    """True when endings are dense from some entry year on (records_payments_since); False
    when the source holds MIN_JUDGMENTS judgments or more and ended none; None (can't tell)
    otherwise: too few judgments, or endings too sparse to rely on."""
    if records_payments_since(m, as_of) is not None:
        return True
    return False if not m.ended and m.judgments >= MIN_JUDGMENTS else None


def reading(m: SourceEndings | None, status: str, entered_on: dt.date | None = None,
            partly_paid: bool = False, as_of: dt.date | None = None,
            unread_disposition: bool = False, case_closed: bool = False,
            co_debtor_satisfied: bool = False,
            same_debtor_satisfied: bool = False,
            twin_debtor_unknown: bool = False) -> str:  # fmt: skip
    """What a judgment of this source, entered on entered_on, may say
    (equity.debt_status.payment_reading): `unpaid` only when the source records payments from
    a year on or before its entry, its court printed no disposition the config leaves unread,
    did not satisfy the same judgment for a co-debtor only (or on the same debtor's other
    line) and did not close its case. No
    measure, no entry date or one after as_of (typed wrong) is can't tell."""
    since = None if m is None else records_payments_since(m, as_of)
    today = as_of or dt.datetime.now(dt.UTC).date()
    covered = (since is not None and entered_on is not None
               and since <= entered_on.year and entered_on <= today)  # fmt: skip
    return debt_status.payment_reading(status, covered, partly_paid, unread_disposition,
                                       case_closed, co_debtor_satisfied,
                                       same_debtor_satisfied, twin_debtor_unknown)  # fmt: skip


# claim_events ended_by -> the status word it is shown as (equity.debt_status.STATUSES): a
# vacated, stricken or opened judgment reads 'vacated', never 'paid'.
ENDED_STATUS = {"satisfied": "paid", "vacated": "vacated", "released": "released",
                "dismissed": "dismissed", "written_off": "written_off"}  # fmt: skip

READINGS_SQL = """
WITH j AS ({judgments})
SELECT j.uid, any_value(j.y), any_value(e.ended_by) FILTER (WHERE e.ended),
       bool_or(coalesce(e.partial_payments, 0) > 0),
       bool_or(coalesce(e.unread_dispositions, 0) > 0 AND NOT coalesce(e.ended, false)),
       bool_or(coalesce(e.case_closed, false) AND NOT coalesce(e.ended, false)),
       bool_or(coalesce(e.co_debtor_satisfied, false) AND NOT coalesce(e.ended, false)),
       bool_or(coalesce(e.same_debtor_satisfied, false) AND NOT coalesce(e.ended, false)),
       bool_or(coalesce(e.twin_debtor_unknown, false) AND NOT coalesce(e.ended, false))
FROM j LEFT JOIN claim_event_ending e ON e.uid = j.uid GROUP BY 1 ORDER BY 1
"""


def readings(lake: Path, source: str, as_of: dt.date | None = None,
             m: SourceEndings | None = None) -> dict[str, str]:  # fmt: skip
    """{judgment uid: reading} for every judgment of the source, from its stored rows: its
    ending (claim_events), partial payments, unread dispositions, a co-debtor's satisfied line
    and closed case, against the
    source's own
    measure (measured here unless given)."""
    m = m if m is not None else measure(lake, [source])[0]
    con = duckdb.connect()
    sql = _judgments_sql(con, lake, source, dates=True)
    if sql is None:
        con.close()
        return {}
    claim_events.build(con, lake, [source])
    claim_events.endings(con)
    rows = con.execute(READINGS_SQL.format(judgments=sql)).fetchall()
    con.close()
    return {str(uid): reading(m, _status(by), on, bool(partly), as_of, bool(unread),
                              bool(closed), bool(co), bool(same), bool(unk))
            for uid, on, by, partly, unread, closed, co, same, unk in rows}  # fmt: skip


def _status(ended_by: str | None) -> str:
    """The status an ending is shown as: 'open' when none. An ending reason with no status word
    here is a bug, not a guess."""
    if ended_by is None:
        return "open"
    if ended_by not in ENDED_STATUS:
        raise ValueError(f"no status for ending {ended_by!r}")
    return ENDED_STATUS[ended_by]


RECORDS_HEADER = """\
# Which court sources record payments, and from which entry year (equity.matching.payoffs).
# Written by: uv run python -m equity.quality.endings since --lake LAKE SOURCE ... --out FILE
# from each source's stored endings (the density rule in equity.quality.endings). Counts only.
# since_year null: the source records no payments the rule can rely on. An open judgment of a
# source listed here reads "payoffs not checked" unless it was entered in or after since_year
# (and not after the day the run is made). A source not listed is not changed by this file.
"""


def since_table(measured: Iterable[SourceEndings],
                as_of: dt.date | None = None) -> dict[str, Any]:  # fmt: skip
    """The committed measure (module docstring): {measured_on, sources: {source: {...}}}."""
    day = as_of or dt.datetime.now(dt.UTC).date()
    out: dict[str, Any] = {}
    for m in measured:
        ys = sorted(y for y in m.years if y.isdigit())
        out[m.source_id] = {"since_year": records_payments_since(m, day), "label": m.label,
                            "judgments": m.judgments, "ended": m.ended,
                            "entry_years": f"{ys[0]}-{ys[-1]}" if ys else None}  # fmt: skip
    return {"measured_on": day.isoformat(), "sources": dict(sorted(out.items()))}


def write_since(table: Mapping[str, Any], out: Path) -> None:
    import yaml

    out.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(dict(table), sort_keys=False, default_flow_style=False)
    out.write_text(RECORDS_HEADER + body, encoding="utf-8")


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


def _judgments_sql(con: duckdb.DuckDBPyConnection, lake: Path, source: str,
                   dates: bool = False) -> str | None:  # fmt: skip
    """uid, entry year (the entry date with dates) of the source's judgments: its judgment
    rows, else its judgment instruments (a lien list or a recorder index)."""
    y = "%s" if dates else "year(%s)"
    j = _files(lake, source, "judgment")
    if j:
        cols = "DISTINCT judgment_uid AS uid, " + y % "TRY_CAST(entered_on AS DATE)" + " AS y"
        return "SELECT " + cols + " FROM " + _current(con, j)  # noqa: S608
    i = _files(lake, source, "instrument")
    if i:
        kinds = ", ".join(f"'{k}'" for k in JUDGMENT_DOC_TYPES)
        cols = "DISTINCT instrument_uid AS uid, " + y % "TRY_CAST(recorded_on AS DATE)" + " AS y"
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
                       count(*) FILTER (WHERE list_has_any(e.reasons, ['renewed', 'revived'])),
                       count(*) FILTER (WHERE e.unread_dispositions > 0 AND NOT e.ended),
                       count(*) FILTER (WHERE e.case_closed AND NOT e.ended
                                        AND e.unread_dispositions = 0)
                FROM j LEFT JOIN (SELECT *, [s.reason FOR s IN statements] AS reasons
                                  FROM claim_event_ending) e ON e.uid = j.uid
                GROUP BY ALL""").fetchall()  # noqa: S608
            for y, n, ended, by, partly, assigned, renewed, unread, closed in rows:
                yr = years.setdefault(str(y), Year())
                yr.judgments += int(n)
                yr.ended += int(ended)
                if by is not None:
                    yr.by_reason[str(by)] = yr.by_reason.get(str(by), 0) + int(ended)
                yr.partly_paid += int(partly)
                yr.assigned += int(assigned)
                yr.renewed += int(renewed)
                yr.disposition_not_read += int(unread)
                yr.case_closed += int(closed)
            dated = con.execute(f"""
                WITH j AS ({sql})
                SELECT CAST(year(e.ended_on) AS VARCHAR), count(*)
                FROM j JOIN claim_event_ending e ON e.uid = j.uid
                WHERE e.ended AND e.ended_on IS NOT NULL GROUP BY 1""").fetchall()  # noqa: S608
            for y, n in dated:
                years.setdefault(str(y), Year()).ended_in += int(n)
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


@dataclass
class IndexEndings:
    source_id: str
    records: int = 0
    judgments: int = 0
    first_on: str | None = None
    last_on: str | None = None
    endings: dict[str, int] = field(default_factory=dict)  # ending documents by doc_type
    endings_first_on: str | None = None
    endings_last_on: str | None = None
    has_refs: bool = False  # the source stores instrument_ref rows
    endings_with_ref: int = 0  # ending documents with a release reference
    refs_to_loaded: int = 0  # ... citing a record in the loaded rows
    refs_to_judgments: int = 0  # ... citing a judgment

    @property
    def ended_docs(self) -> int:
        return sum(self.endings.values())

    @property
    def linked(self) -> str:
        """How the source ties an ending to what it ends."""
        if not self.ended_docs:
            return "no endings"
        if self.endings_with_ref:
            return "by ref"
        return "by parties only" if not self.has_refs else "by parties only (refs stored)"


INDEX_SQL = """
SELECT count(DISTINCT instrument_uid),
       count(DISTINCT instrument_uid) FILTER (WHERE doc_type IN ({kinds})), min(d), max(d)
FROM i
"""
INDEX_ENDINGS_SQL = """
SELECT doc_type, count(DISTINCT instrument_uid), min(d), max(d)
FROM i WHERE doc_type IN ({ends}) GROUP BY 1 ORDER BY 1
"""
INDEX_REFS_SQL = """
WITH e AS (SELECT DISTINCT instrument_uid FROM i WHERE doc_type IN ({ends})),
     t AS (SELECT DISTINCT instrument_uid, doc_type FROM i)
SELECT count(DISTINCT e.instrument_uid),
       count(DISTINCT e.instrument_uid) FILTER (WHERE t.instrument_uid IS NOT NULL),
       count(DISTINCT e.instrument_uid) FILTER (WHERE t.doc_type IN ({kinds}))
FROM e JOIN r ON r.from_uid = e.instrument_uid LEFT JOIN t ON t.instrument_uid = r.to_uid
"""


def _in(values: Iterable[str]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def index(lake: Path, sources: Iterable[str]) -> list[IndexEndings]:
    """Profile each source's instrument rows (module docstring). Counts only. The SQL holds
    only this module's constants and the lake's own file names."""
    out = []
    kinds, ends, refs = _in(JUDGMENT_DOC_TYPES), _in(ENDING_DOC_TYPES), _in(RELEASE_REFS)
    for source in sorted(set(sources)):
        res = IndexEndings(source)
        files = _files(lake, source, "instrument")
        if not files:
            out.append(res)
            continue
        con = duckdb.connect()
        view = "CREATE TEMP VIEW i AS SELECT instrument_uid, doc_type, TRY_CAST(recorded_on AS "
        con.execute(view + "DATE) AS d FROM " + _current(con, files))
        n, j, lo, hi = con.execute(INDEX_SQL.format(kinds=kinds)).fetchone() or (0, 0, None, None)
        res.records, res.judgments, res.first_on, res.last_on = int(n), int(j), _day(lo), _day(hi)
        rows = con.execute(INDEX_ENDINGS_SQL.format(ends=ends)).fetchall()
        res.endings = {str(t): int(c) for t, c, _, _ in rows}
        if rows:
            res.endings_first_on = _day(min(r[2] for r in rows if r[2] is not None))
            res.endings_last_on = _day(max(r[3] for r in rows if r[3] is not None))
        ref_files = _files(lake, source, "instrument_ref")
        res.has_refs = bool(ref_files)
        if ref_files:
            rv = "CREATE TEMP VIEW r AS SELECT from_uid, to_uid FROM " + _current(con, ref_files)  # noqa: S608
            con.execute(rv + " WHERE ref_type IN (" + refs + ")")
            got = con.execute(INDEX_REFS_SQL.format(ends=ends, kinds=kinds)).fetchone()
            w, loaded, judg = got or (0, 0, 0)
            res.endings_with_ref, res.refs_to_loaded, res.refs_to_judgments = (
                int(w), int(loaded), int(judg))  # fmt: skip
        con.close()
        out.append(res)
    return out


def _day(d: object) -> str | None:
    return None if d is None else str(d)


def render_index(profiled: Iterable[IndexEndings]) -> str:
    out = ["| Source | Records | Judgments | Dates | Endings by type | Ending dates | "
           "Endings with a ref | ref to a loaded record | ref to a judgment | Linked |",
           "|---|---:|---:|---|---|---|---:|---:|---:|---|"]  # fmt: skip
    for p in profiled:
        by = ", ".join(f"{t} {n:,}" for t, n in p.endings.items()) or "none"
        refs = (f"{p.endings_with_ref:,} | {p.refs_to_loaded:,} | {p.refs_to_judgments:,}"
                if p.has_refs else "no refs stored | - | -")  # fmt: skip
        out.append(f"| {p.source_id} | {p.records:,} | {p.judgments:,} | {p.first_on or ''} to "
                   f"{p.last_on or ''} | {by} | {p.endings_first_on or ''} to "
                   f"{p.endings_last_on or ''} | {refs} | {p.linked} |")  # fmt: skip
    return "\n".join(out)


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
    x = sub.add_parser("index")
    x.add_argument("sources", nargs="+")
    x.add_argument("--lake", default="data/lake")
    w = sub.add_parser("since")
    w.add_argument("sources", nargs="+")
    w.add_argument("--lake", default="data/lake")
    w.add_argument("--out", required=True, help="the YAML file to write")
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
    if args.cmd == "since":
        table = since_table(measure(Path(args.lake), args.sources))
        write_since(table, Path(args.out))
        for sid, d in table["sources"].items():
            print(f"{sid}: since {d['since_year']} ({d['judgments']:,} judgments, "
                  f"{d['ended']:,} ended)")  # fmt: skip
        return 0
    if args.cmd == "index":
        print(render_index(index(Path(args.lake), args.sources)))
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
