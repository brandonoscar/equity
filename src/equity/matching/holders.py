"""Each claim's assignments of record and its holder of record. Exact rules, no AI.

A claim's buyer deals with whoever holds it now, which after a sale is not the creditor that
won it. This module reads every stored statement that a claim was sold or transferred:

  claim_events (kind 'assigned')  docket entries, recorded assignment filings, instrument_ref
                                  'assigns' and citations (equity.matching.claim_events).
                                  Where the statement is a recorded document, that
                                  document's parties as the index names them: role assignor
                                  and role assignee (instrument_party).
  claim_holder                    a court source's holder rows whose `via` says the holder
                                  changed (recorded_assignment, court_assignment, succession,
                                  merger, receivership); `original` and `unknown` are not
                                  assignments.

    build(con, lake, sources, out)  temp table `out`, one row per statement:
        uid          the claim (judgment_uid, or a recorded lien's instrument_uid)
        assigned_on  the statement's date (NULL when the record gives none)
        basis        docket | recorded (claim_events), or the claim_holder row's `via`
        origin       the claim_events origin, or 'claim_holder'
        from_uid     the assigning document or order, when the record names one
        assignors    names the document gives as assignor, NULL when none
        assignees    names the document gives as assignee, or the claim_holder's holder

    chain(rows)            the statements in order, one per assignment (see `chain`)
    holder_of_record(rows) the assignees of the latest assignment, if it names them

    compute(con, lake, sources)  the run table claim_assignment (equity.matching.resolve):
        `build`'s rows for the run's claims (claims.claim_uid), plus case_uid, the court case
        of a judgment claim, so the search index's case-level rows (court_judgments) find
        them; the index loads it as m_claim_assignment for the collect grade's holder check

A claim with no statement loaded has no holder here: its creditor may have sold it in a
record that is not loaded, so the creditor of record is never reported as the holder.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import duckdb

from equity.matching import claim_events

V = "VARCHAR"
IP_COLS = {"instrument_uid": V, "party_id": V, "role": V}
PARTY_COLS = {"party_id": V, "raw_name": V}
HOLDER_COLS = {"claim_uid": V, "holder_party_id": V, "held_from": "DATE", "via": V,
               "via_uid": V}  # fmt: skip
# claim_holder.via values that mean the claim changed hands.
CHANGED_VIA = ("recorded_assignment", "court_assignment", "succession", "merger",
               "receivership")  # fmt: skip


def build(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    sources: list[str],
    out: str = "claim_assignment",
    config_dir: Path | None = None,
) -> None:
    """Create temp table `out` (module docstring) from the sources' stored rows. Temp views and
    tables it makes are prefixed `out`_."""
    from equity.matching.resolve import _view

    srcs = sorted(set(sources))
    p = out + "_"
    claim_events.build(con, lake, srcs, p + "ev", config_dir)
    _view(con, p + "ip", lake, srcs, "instrument_party", IP_COLS)
    _view(con, p + "party", lake, srcs, "party", PARTY_COLS)
    _view(con, p + "holder", lake, srcs, "claim_holder", HOLDER_COLS)
    via = ", ".join(f"'{v}'" for v in CHANGED_VIA)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE {out} AS
        WITH names AS (
            SELECT ip.instrument_uid, ip.role,
                   list(DISTINCT p.raw_name ORDER BY p.raw_name) AS names
            FROM {p}ip ip JOIN {p}party p ON p.party_id = ip.party_id
            WHERE ip.role IN ('assignor', 'assignee') AND p.raw_name IS NOT NULL
            GROUP BY ip.instrument_uid, ip.role
        )
        SELECT DISTINCT e.uid, e.event_on AS assigned_on, e.basis, e.origin, e.from_uid,
               a.names AS assignors, b.names AS assignees
        FROM {p}ev e
        LEFT JOIN names a ON a.instrument_uid = e.from_uid AND a.role = 'assignor'
        LEFT JOIN names b ON b.instrument_uid = e.from_uid AND b.role = 'assignee'
        WHERE e.kind = 'assigned'
        UNION ALL
        SELECT h.claim_uid, h.held_from, h.via, 'claim_holder', h.via_uid, NULL::VARCHAR[],
               list(DISTINCT p.raw_name ORDER BY p.raw_name)
        FROM {p}holder h JOIN {p}party p ON p.party_id = h.holder_party_id
        WHERE h.via IN ({via}) AND p.raw_name IS NOT NULL
        GROUP BY h.claim_uid, h.held_from, h.via, h.via_uid
    """)  # noqa: S608


TABLES = ["claim_assignment"]
JUDGMENT_COLS = {"judgment_uid": V, "case_uid": V}


def compute(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str],
            config_dir: Path | None = None) -> None:  # fmt: skip
    """Temp table claim_assignment (module docstring) for the claims in temp table `claims`."""
    from equity.matching.resolve import _view

    build(con, lake, sources, "ca_all", config_dir)
    _view(con, "ca_judgment", lake, sorted(set(sources)), "judgment", JUDGMENT_COLS)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE claim_assignment AS
        SELECT a.*, j.case_uid
        FROM ca_all a
        LEFT JOIN (SELECT judgment_uid, min(case_uid) AS case_uid FROM ca_judgment
                   GROUP BY judgment_uid) j ON j.judgment_uid = a.uid
        WHERE a.uid IN (SELECT claim_uid FROM claims)
    """)


def by_claim(con: duckdb.DuckDBPyConnection, out: str = "claim_assignment"
             ) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The rows of `out`, grouped by claim."""
    cur = con.execute(f"SELECT * FROM {out}")  # noqa: S608
    names = [d[0] for d in cur.description]
    res: dict[str, list[dict[str, Any]]] = {}
    for r in cur.fetchall():
        row = dict(zip(names, r, strict=True))
        res.setdefault(row["uid"], []).append(row)
    return res


def _day(row: dict[str, Any]) -> dt.date:
    return row["assigned_on"] or dt.date.min  # an undated statement sorts first


def chain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per assignment, oldest first. Statements of the same assignment are merged:
    the same assigning document, or, for a statement naming no document, another statement
    on the same date that does name one (a docket entry and the recorded assignment)."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        if r["from_uid"]:
            k = r["from_uid"]
            have = docs.setdefault(k, {**r, "assignors": [], "assignees": []})
            have["assignors"] = sorted(set(have["assignors"]) | set(r["assignors"] or []))
            have["assignees"] = sorted(set(have["assignees"]) | set(r["assignees"] or []))
    days = {d["assigned_on"] for d in docs.values() if d["assigned_on"]}
    bare: dict[dt.date | None, dict[str, Any]] = {}
    for r in rows:
        if not r["from_uid"] and (r["assigned_on"] is None or r["assigned_on"] not in days):
            have = bare.setdefault(r["assigned_on"], {**r, "assignors": [], "assignees": []})
            have["assignors"] = sorted(set(have["assignors"]) | set(r["assignors"] or []))
            have["assignees"] = sorted(set(have["assignees"]) | set(r["assignees"] or []))
    out = list(docs.values()) + list(bare.values())
    return sorted(out, key=lambda r: (_day(r), str(r["from_uid"] or ""), str(r["origin"])))


def holder_of_record(rows: list[dict[str, Any]]) -> list[str]:
    """The assignees of the latest assignment (by date; undated ones sort first), merged over
    the assignments of that date. Empty when that assignment names no assignee: an earlier
    named assignee may have sold the claim since, so it is not reported."""
    links = chain(rows)
    if not links:
        return []
    last = _day(links[-1])
    return sorted({n for r in links if _day(r) == last for n in r["assignees"]})


def describe(link: dict[str, Any]) -> str:
    """One assignment as text: date, assignor to assignee, and where the record says so."""
    on = link["assigned_on"].isoformat() if link["assigned_on"] else "date not stated"
    frm = ", ".join(link["assignors"]) or "assignor not named"
    to = ", ".join(link["assignees"]) or "assignee not named"
    ref = link["from_uid"] or link["origin"]
    return f"{on} {frm} to {to} ({link['basis']}, {ref})"
