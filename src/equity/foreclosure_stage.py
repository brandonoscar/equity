"""How far along a foreclosure is, read from the recorded documents.

A foreclosure leaves a trail of recorded documents. This reads each one's type and places it on a
fixed ladder of stages, so a buyer can see at a glance where a matter stands:

    default_notice -> lawsuit -> sale_notice -> postponed -> sold -> deed        (and: cancelled)

The stage of a document is a fixed keyword rule over its recorded type (``doc_type_raw``, falling
back to the canonical ``doc_type``); no model, no score. A document that matches no rule is not a
foreclosure document and is ignored. ``cancelled`` is off the ladder: a release of lis pendens, a
rescission of a notice of default or a dismissal, which ends a matter without a sale.

Two "empty" answers are kept apart, because they mean different things to a buyer:

* ``not_covered`` — the state has no recorded-document source in the lake at all, so nothing can be
  said about a foreclosure there. (In the local lake, for example, TX, CA and NE have parcel data
  but no recorder/court instruments.)
* ``none_found`` — the state *is* covered, but this parcel or scope has no foreclosure document.

This makes **no legal claim about which liens survive** a foreclosure, or about redemption rights;
it only reports which documents were recorded and the stage each one marks. Reads the lake
directly; writes nothing to it. Output carries ids, dates, recorded type labels and counts — never
party names or addresses.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import duckdb

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

LAKE = Path("data/lake")

# The ladder, earliest to furthest. "cancelled" is terminal and off the ladder (rank 0).
LADDER = ("default_notice", "lawsuit", "sale_notice", "postponed", "sold", "deed")
RANK = {name: i + 1 for i, name in enumerate(LADDER)}
RANK["cancelled"] = 0

# Each stage's recorded-type patterns, matched against the upper-cased type. Checked furthest-first
# so a document maps to the furthest stage its wording supports (a trustee's deed is "deed", not the
# "sale_notice" that its "SALE" wording might otherwise suggest). A document matches at most one
# stage. These cover both non-judicial states (CA, TX: notice of default -> notice of trustee's sale
# -> trustee's deed) and judicial states (FL, NE, OH: lis pendens -> judgment/notice of sale ->
# confirmation of sale -> sheriff's deed), plus Ohio's tax forfeiture (affidavit of forfeiture).
_RULES: tuple[tuple[str, str], ...] = (
    (
        "cancelled",
        # a full release of lis pendens ends the matter; a PARTIAL release does not (the suit
        # continues for the other parcels), so it is excluded here and stays at the lawsuit stage.
        r"(RESCISS|RESCIND).*DEFAULT|(?<!PARTIAL )RELEASE (OF )?LIS ?PENDENS"
        r"|(WITHDRAWAL|CANCELLATION|DISMISS(AL)?) OF "
        r"(LIS ?PENDENS|FORECLOS|NOTICE OF (DEFAULT|SALE)|TRUSTEE'?S? SALE)"
        r"|NOTICE OF (RESCISSION|CANCELLATION OF (SALE|TRUSTEE))",
    ),
    (
        "deed",
        r"(TRUSTEE'?S?|SHERIFF'?S?|RECEIVER'?S?|COMMISSIONER'?S?|MARSHAL'?S?) DEED"
        r"|DEED (UNDER|OF|UPON|PURSUANT TO).*FORECLOS|DEED[ -]+FORECLOS|FORECLOSURE DEED"
        r"|DEED UPON SALE|CERTIFICATE OF TITLE",
    ),
    (
        "sold",
        r"(REPORT|CONFIRMATION|ORDER CONFIRMING|RETURN|RPT) OF SALE|CERTIFICATE OF SALE"
        r"|SALE APPROVAL|TRUSTEE'?S? (REPORT|RETURN|RPT) OF SALE",
    ),
    (
        "postponed",
        r"POSTPON|CONTINU(ANCE|ED|ATION) OF (TRUSTEE'?S? )?SALE"
        r"|SALE (POSTPONED|CONTINUED|RESCHEDULED)",
    ),
    (
        "sale_notice",
        r"NOTICE OF (TRUSTEE'?S? |FORECLOSURE |MORTGAGE |SHERIFF'?S? )?SALE|NOTICE OF SALE"
        r"|TRUSTEE'?S? SALE"
        r"|ORDER (OF|FOR) SALE|(FINAL )?(JUDGMENT|DECREE) OF FORECLOS|ORDER OF FORECLOSURE",
    ),
    (
        "lawsuit",
        r"LIS ?PENDENS|CIVIL FORECLOS|(COMPLAINT|PETITION|FILING) (FOR |OF )?FORECLOS"
        r"|NOTICE OF FORECLOSURE|FORECLOSURE (ACTION|CASE|COMPLAINT)"
        # catch-all: any remaining foreclosure document is at least a filed matter. More advanced
        # stages (deed, sold, sale_notice) are checked above, and cancelled first of all, so a
        # bare "FORECLOSURE" or the like lands here rather than over-claiming a later stage.
        r"|FORECLOS",
    ),
    (
        "default_notice",
        r"NOTICE OF DEFAULT|AFFIDAVIT OF FORFEITURE"
        r"|SUBSTITUT\w* (OF )?TRUS|SUBSTITUE TRUSTEE"  # incl. the common 'SUBSTITUE' misspelling
        r"|APPOINTMENT OF (SUBSTITUTE )?TRUSTEE",
    ),
)
_COMPILED = tuple((stage, re.compile(pat)) for stage, pat in _RULES)

# Fiduciary estate conveyances print "...TRUSTEE'S DEED" too, but they transfer from an estate or a
# family trust, not a foreclosure. Unless the type also says FORECLOS, they are not foreclosures.
_ESTATE = re.compile(r"EXECUTOR|ADMINISTRATOR|PERSONAL REP|GUARDIAN|CONSERVATOR")


def classify_doc(doc_type_raw: str | None, doc_type: str | None = None) -> str | None:
    """The foreclosure stage a recorded document marks, or ``None`` if it is not one."""
    text = (doc_type_raw or doc_type or "").upper()
    if not text:
        return None
    if _ESTATE.search(text) and "FORECLOS" not in text:
        return None
    for stage, pat in _COMPILED:
        if pat.search(text):
            return stage
    return None


@dataclass(frozen=True)
class Event:
    """One foreclosure document placed on the ladder."""

    ref: str  # source_id:instrument_uid
    source_id: str
    stage: str
    recorded_on: str | None
    doc_type_raw: str | None
    parcel_uid: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "ref": self.ref,
            "source_id": self.source_id,
            "stage": self.stage,
            "recorded_on": self.recorded_on,
            "doc_type_raw": self.doc_type_raw,
            "parcel_uid": self.parcel_uid,
        }


@dataclass
class ParcelStage:
    """The furthest stage reached on one parcel, with the documents behind it."""

    parcel_uid: str
    source_id: str
    stage: str  # the peak ladder stage, or "cancelled"
    events: list[Event] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "parcel_uid": self.parcel_uid,
            "source_id": self.source_id,
            "stage": self.stage,
            "events": [e.as_dict() for e in self.events],
        }


def peak_stage(events: Sequence[Event]) -> str:
    """The furthest stage a set of documents reaches. A cancellation dated on or after the furthest
    ladder document wins (the matter ended without a completed sale); otherwise the ladder peak."""
    ladder = [e for e in events if e.stage != "cancelled"]
    cancels = [e for e in events if e.stage == "cancelled"]
    if not ladder:
        return "cancelled" if cancels else "none_found"
    top = max(ladder, key=lambda e: (RANK[e.stage], e.recorded_on or ""))
    if cancels:
        latest_cancel = max(c.recorded_on or "" for c in cancels)
        if latest_cancel >= (top.recorded_on or ""):
            return "cancelled"
    return top.stage


def covered_states(lake: Path = LAKE) -> set[str]:
    """States with at least one recorded-document (instrument) source in the lake."""
    return {p.parent.name[:2] for p in lake.glob("*/instrument") if p.is_dir()}


def _instrument_glob(lake: Path, state: str) -> str:
    return str(lake / f"{state}.*" / "instrument" / "**" / "*.parquet")


def scan_events(lake: Path, state: str) -> list[Event]:
    """Every foreclosure document for one state, each placed on the ladder. Parcel ids are attached
    where the source links a document to a parcel (``instrument_parcel``); many foreclosure
    documents carry no parcel link and are reported on their own."""
    con = duckdb.connect()
    inst = _instrument_glob(lake, state)
    try:
        rows = con.execute(
            "SELECT source_id, instrument_uid, doc_type_raw, doc_type, "
            "CAST(recorded_on AS VARCHAR) FROM read_parquet(?, union_by_name = true) "
            "WHERE superseded_at IS NULL",
            [inst],
        ).fetchall()
    except duckdb.IOException:
        return []  # no instrument files for this state
    links = _parcel_links(con, lake, state)
    events: list[Event] = []
    for source_id, uid, raw, dt, recorded_on in rows:
        stage = classify_doc(raw, dt)
        if stage is None:
            continue
        ref = f"{source_id}:{uid}"
        events.append(Event(ref, source_id, stage, recorded_on, raw, links.get((source_id, uid))))
    return events


def _parcel_links(
    con: duckdb.DuckDBPyConnection, lake: Path, state: str
) -> dict[tuple[str, str], str]:
    glob = str(lake / f"{state}.*" / "instrument_parcel" / "**" / "*.parquet")
    try:
        rows = con.execute(
            "SELECT source_id, instrument_uid, any_value(parcel_uid) "
            "FROM read_parquet(?, union_by_name = true) WHERE parcel_uid IS NOT NULL "
            "GROUP BY source_id, instrument_uid",
            [glob],
        ).fetchall()
    except duckdb.IOException:
        return {}
    return {(r[0], r[1]): r[2] for r in rows}


def by_parcel(events: Iterable[Event]) -> list[ParcelStage]:
    """Roll the documents that carry a parcel id up to one peak stage per parcel."""
    groups: dict[tuple[str, str], list[Event]] = {}
    for e in events:
        if e.parcel_uid is not None:
            groups.setdefault((e.source_id, e.parcel_uid), []).append(e)
    out = [
        ParcelStage(
            parcel_uid, source_id, peak_stage(evs), sorted(evs, key=lambda e: e.recorded_on or "")
        )
        for (source_id, parcel_uid), evs in groups.items()
    ]
    return sorted(out, key=lambda p: (-RANK.get(p.stage, 0), p.parcel_uid))


def state_summary(lake: Path, state: str) -> dict[str, object]:
    """One state's coverage and stage counts. ``not_covered`` when the state has no instrument
    source; ``none_found`` when it is covered but no foreclosure document was found."""
    if state not in covered_states(lake):
        return {"state": state, "status": "not_covered", "events": 0, "by_stage": {}}
    events = scan_events(lake, state)
    if not events:
        return {"state": state, "status": "none_found", "events": 0, "by_stage": {}}
    by_stage: dict[str, int] = {}
    for e in events:
        by_stage[e.stage] = by_stage.get(e.stage, 0) + 1
    return {
        "state": state,
        "status": "covered",
        "events": len(events),
        "parcels_linked": sum(1 for e in events if e.parcel_uid is not None),
        "by_stage": {k: by_stage[k] for k in sorted(by_stage, key=lambda s: -RANK.get(s, 0))},
    }


def run(
    lake: Path = LAKE, states: Sequence[str] | None = None, limit: int = 60
) -> dict[str, object]:
    """Summarize each state and trace up to ``limit`` foreclosure events, furthest-stage first."""
    want = list(states) if states else sorted(covered_states(lake))
    summaries = [state_summary(lake, s) for s in want]
    trace: list[dict[str, object]] = []
    for s in want:
        if any(x["state"] == s and x["status"] == "covered" for x in summaries):
            events = sorted(
                scan_events(lake, s), key=lambda e: (-RANK[e.stage], e.recorded_on or "")
            )
            trace.extend(e.as_dict() for e in events[: max(0, limit - len(trace))])
            if len(trace) >= limit:
                break
    return {"states": summaries, "trace": trace, "trace_count": len(trace)}


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Report each property's foreclosure stage from the lake."
    )
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--states", nargs="*", help="2-letter states; default every covered state")
    ap.add_argument("--limit", type=int, default=60, help="how many events to trace")
    ap.add_argument("--report", type=Path, help="write the full JSON report here")
    args = ap.parse_args(argv)
    states = [s.lower() for s in args.states] if args.states else None
    result = run(args.lake, states, args.limit)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2, sort_keys=True))
    states_out = result["states"]
    assert isinstance(states_out, list)
    for s in states_out:
        assert isinstance(s, dict)
        tail = f" {s['by_stage']}" if s.get("by_stage") else ""
        print(f"  {s['state']}: {s['status']} ({s['events']} events){tail}")
    print(f"traced {result['trace_count']} foreclosure events (furthest stage first)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
