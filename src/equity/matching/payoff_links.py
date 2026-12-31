"""Tie a county's payoff papers that cite nothing to the mortgages they pay (exact rules, no AI).

The pairing itself is equity.matching.release_links, the rule the weekly match already uses:
same parcel, the mortgage recorded on or before the payoff, a shared borrower, and a releasing
party that is the mortgage's lender, its assignee, or MERS on both. This module feeds it one
recorder source listed in config/payoff_links.yaml and adds what such an index needs:

  payoff papers only  the raw codes that pay a loan off (`payoff`). A code that frees part of the
                      land (`partial`, a Pennsylvania release of mortgage) pays nothing off.
  assignments         one that cites no mortgage counts for a mortgage on its parcel, recorded on
                      or before it, whose lender (or an earlier assignee) is its assignor.
  recent loans        a payoff recorded less than `min_days` after the mortgage (`mers_min_days`
                      when only MERS ties them) usually pays the loan that mortgage replaced, so
                      the pair is only a doubt.
  one-word lenders    count for a lender ('MERS', 'PSECU'); a borrower needs a key of two words.
  tangled parcels     a parcel with more than MAX_PAIRS possible pairs (a timeshare resort) is
                      not solved.

A date never picks between two mortgages. Statuses, one row per mortgage some payoff may pay:

  paid          every reading needs it paid, counting only the good payoffs and also counting
                the doubtful ones
  likely_paid   every reading needs it paid, but the releasing party is not shown to hold it
                (a servicer, a renamed bank, MERS on one side)
  recent_loan   the payoff came less than min_days after it, so it more likely pays an older loan
  one_of_n      a payoff pays one of `candidates` mortgages and the records do not say which
  too_many      its parcel is tangled

`release_uid` is set only when a single payoff fits. A mortgage with no row has no payoff that
could be its own in the loaded records. Only `paid` closes a mortgage; every other one still
counts as open, with its status saying why it may not be.

`apply_to_index` runs at the end of an index build and in a full compact, on the index only (the
lake is not touched). It stores the rows in `payoff_links` and, for each `paid` mortgage, a
'releases' row in `instrument_refs`, where every reader looks for a payoff. from_uid is NULL when
the mortgage is paid by one of several payoffs and which one is unknown. first_on and last_on
are the first and last day a payoff that could pay the mortgage was recorded (the payoff's own
day when it is known).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.matching import release_links

CONFIG = Path(__file__).resolve().parents[3] / "config" / "payoff_links.yaml"
MAX_PAIRS = 500  # possible payoff-mortgage pairs on one parcel, above which it is not solved
RECENT = 6  # this module's own: a payoff too soon after the mortgage
BASIS = {**release_links.BASIS, RECENT: "recent"}
STATUSES = ("paid", "likely_paid", "recent_loan", "one_of_n", "too_many")


def load_config(path: Path = CONFIG) -> dict[str, dict[str, Any]]:
    """{source_id: {payoff: [...], partial: [...], min_days: N}}"""
    out: dict[str, dict[str, Any]] = {}
    for sid, spec in ((yaml.safe_load(path.read_text()) or {}).get("sources") or {}).items():
        payoff, partial = spec.get("payoff"), spec.get("partial") or []
        days = spec.get("min_days", 0)
        if not payoff or not all(isinstance(t, str) for t in [*payoff, *partial]):
            raise ValueError(f"{sid}: payoff and partial list raw document codes")
        if set(payoff) & set(partial):
            raise ValueError(f"{sid}: a code is a payoff or a partial release, not both")
        mers = spec.get("mers_min_days", days)
        if any(not isinstance(n, int) or isinstance(n, bool) or n < 0 for n in (days, mers)):
            raise ValueError(f"{sid}: min_days and mers_min_days are whole numbers of days")
        out[str(sid)] = {"payoff": payoff, "partial": partial, "min_days": days,
                         "mers_min_days": mers}  # fmt: skip
    return out


# From pl_doc(uid, doc_type, doc_type_raw, recorded_on), pl_lot(uid, lot), pl_name(uid, role, k)
# and pl_cited(mortgage_uid, release_uid), the pairs the source's own citations settle.
INPUTS_SQL = """
CREATE OR REPLACE TEMP TABLE rl_docs AS
SELECT DISTINCT d.uid AS instrument_uid, l.lot AS lot_uid,
       CASE WHEN d.doc_type = 'RELEASE' THEN 'RELEASE' ELSE 'MORTGAGE' END AS doc_type,
       d.recorded_on
FROM pl_doc d JOIN pl_lot l USING (uid)
WHERE d.recorded_on IS NOT NULL
  AND (d.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')
       OR (d.doc_type = 'RELEASE' AND list_contains($payoff, d.doc_type_raw)));
CREATE OR REPLACE TEMP TABLE rl_names AS
SELECT DISTINCT uid AS instrument_uid, role, k FROM pl_name
WHERE role IN ('borrower', 'lender') AND uid IN (SELECT instrument_uid FROM rl_docs);
CREATE OR REPLACE TEMP TABLE rl_cited AS SELECT DISTINCT mortgage_uid, release_uid FROM pl_cited;
CREATE OR REPLACE TEMP TABLE rl_assignee AS
WITH RECURSIVE a AS (
    SELECT DISTINCT l.lot, d.uid, d.recorded_on AS on_, f.k AS giver, t.k AS taker
    FROM pl_doc d JOIN pl_lot l USING (uid)
    JOIN pl_name f ON f.uid = d.uid AND f.role = 'assignor'
    JOIN pl_name t ON t.uid = d.uid AND t.role = 'assignee'
    WHERE d.doc_type = 'ASSIGNMENT'
), held AS (
    SELECT DISTINCT m.instrument_uid AS mortgage_uid, m.lot_uid, m.recorded_on AS since, n.k
    FROM rl_docs m JOIN rl_names n ON n.instrument_uid = m.instrument_uid AND n.role = 'lender'
    WHERE m.doc_type = 'MORTGAGE' AND m.lot_uid IN (SELECT lot FROM a)
    UNION
    SELECT h.mortgage_uid, h.lot_uid, a.on_, a.taker
    FROM held h JOIN a ON a.lot = h.lot_uid AND a.on_ >= h.since AND a.giver = h.k
)
SELECT DISTINCT mortgage_uid, k FROM held EXCEPT
SELECT instrument_uid, k FROM rl_names WHERE role = 'lender';
"""


def _needed(pairs: list[tuple[str, str, int]], upto: int) -> dict[str, str | None]:
    """{mortgage: the payoff, when only one fits} for the mortgages every reading pays, when only
    the pairs with ties up to `upto` exist and each counts as a good one."""
    got = release_links.resolve([(r, m, min(t, 3)) for r, m, t in pairs if t <= upto])
    return {row[0]: row[2] for row in got if row[1] == "released_parties"}


def solve(con: duckdb.DuckDBPyConnection, spec: Mapping[str, Any]) -> dict[str, int]:
    """Build pay_link(mortgage_uid, status, release_uid, basis, candidates, releases) from
    pl_doc, pl_lot, pl_name and pl_cited. Returns its rows by status."""
    for sql in INPUTS_SQL.split(";\n"):
        if sql.strip():
            con.execute(sql, {"payoff": list(spec["payoff"])} if "$payoff" in sql else None)
    con.execute(release_links.CANDIDATES_SQL)
    days = int(spec.get("min_days", 0))
    con.execute(f"""CREATE OR REPLACE TEMP TABLE _tangled AS
        SELECT m.lot_uid FROM rl_pair p JOIN rl_docs m ON m.instrument_uid = p.mortgage_uid
        GROUP BY 1 HAVING count(*) > {MAX_PAIRS}""")  # noqa: S608 - a fixed number
    con.execute("""CREATE OR REPLACE TEMP TABLE _many AS
        SELECT DISTINCT mortgage_uid FROM rl_pair p JOIN rl_docs m
          ON m.instrument_uid = p.mortgage_uid WHERE m.lot_uid IN (FROM _tangled)""")
    # a mortgage on a tangled parcel is out of every group, wherever else it is recorded
    pairs = con.execute(
        """SELECT p.release_uid, p.mortgage_uid,
                  max(CASE WHEN r.recorded_on - m.recorded_on
                                < CASE WHEN p.tie = 3 THEN ? ELSE ? END THEN ? ELSE p.tie END)
           FROM rl_pair p
           JOIN (SELECT DISTINCT instrument_uid, recorded_on FROM rl_docs) r
             ON r.instrument_uid = p.release_uid
           JOIN (SELECT DISTINCT instrument_uid, recorded_on FROM rl_docs) m
             ON m.instrument_uid = p.mortgage_uid
           WHERE p.mortgage_uid NOT IN (FROM _many)
             AND p.release_uid NOT IN (SELECT instrument_uid FROM rl_docs
                                       WHERE lot_uid IN (FROM _tangled))
           GROUP BY 1, 2 ORDER BY 1, 2""",
        [max(days, int(spec.get("mers_min_days", 0))), days, RECENT],
    ).fetchall()  # fmt: skip
    # Which mortgages must be paid counting only good payoffs, then with doubtful ones, then with
    # every one: a doubtful payoff may leave a mortgage uncertain, and never helps close one.
    good, doubtful, every = _needed(pairs, 3), _needed(pairs, 5), _needed(pairs, RECENT)
    best: dict[str, int] = {}  # each mortgage's strongest tie
    for _r, m, t in pairs:
        best[m] = min(t, best.get(m, t))
    rows = []
    for uid, _status, _release, _basis, candidates, releases in release_links.resolve(pairs, BASIS):
        if uid in good and uid in every:
            name, same = "paid", good
        elif uid in doubtful and uid in every:
            name, same = "likely_paid", doubtful
        elif uid in every and best[uid] == RECENT:
            name, same = "recent_loan", every
        else:
            name, same = "one_of_n", {}
        # the payoff is named only when both readings use the same one
        release = every[uid] if uid in same and same[uid] == every[uid] else None
        rows.append((uid, name, release, BASIS[best[uid]], candidates, releases))
    con.execute("""CREATE OR REPLACE TEMP TABLE pay_link (mortgage_uid VARCHAR, status VARCHAR,
                   release_uid VARCHAR, basis VARCHAR, candidates INTEGER, releases INTEGER)""")
    if rows:
        cols = list(zip(*rows, strict=True))
        con.execute("INSERT INTO pay_link SELECT unnest(?), unnest(?), unnest(?), unnest(?), "
                    "unnest(?), unnest(?)", [list(c) for c in cols])  # fmt: skip
    con.execute("INSERT INTO pay_link SELECT mortgage_uid, 'too_many', NULL, 'doubt', NULL, NULL "
                "FROM _many")  # fmt: skip
    # the first and the last day any payoff that could pay it was recorded
    con.execute("""CREATE OR REPLACE TEMP TABLE pay_dates AS
        SELECT p.mortgage_uid, min(r.recorded_on) AS first_on, max(r.recorded_on) AS last_on
        FROM rl_pair p JOIN rl_docs r ON r.instrument_uid = p.release_uid GROUP BY 1""")
    counts = dict(con.execute("SELECT status, count(*) FROM pay_link GROUP BY 1").fetchall())
    return {s: int(counts.get(s, 0)) for s in STATUSES}


INDEX_SQL = """
CREATE OR REPLACE TEMP TABLE pl_doc AS
SELECT instrument_uid AS uid, doc_type, doc_type_raw, recorded_on FROM instruments
WHERE source_id = $sid AND doc_type IN ('MORTGAGE', 'DEED_OF_TRUST', 'RELEASE', 'ASSIGNMENT');
CREATE OR REPLACE TEMP TABLE pl_lot AS
SELECT DISTINCT instrument_uid AS uid, parcel_uid AS lot FROM instrument_parcels
WHERE source_id = $sid AND parcel_uid IS NOT NULL AND instrument_uid IN (SELECT uid FROM pl_doc);
CREATE OR REPLACE TEMP TABLE pl_name AS
WITH side AS (
    SELECT instrument_uid AS uid, party_id, role FROM instrument_parties
    WHERE source_id = $sid AND role IN ('borrower', 'lender', 'assignor', 'assignee')
      AND instrument_uid IN (SELECT uid FROM pl_doc))
SELECT DISTINCT s.uid, s.role, n.name_key AS k
FROM side s JOIN (SELECT party_id, name_key FROM names WHERE source_id = $sid) n USING (party_id)
WHERE n.name_key <> '' AND (s.role <> 'borrower' OR n.name_key LIKE '% %');
CREATE OR REPLACE TEMP TABLE pl_cited AS
SELECT to_uid AS mortgage_uid, from_uid AS release_uid FROM instrument_refs
WHERE source_id = $sid AND ref_type = 'releases' AND to_uid IS NOT NULL AND from_uid IS NOT NULL
"""


def apply_to_index(
    con: duckdb.DuckDBPyConnection, config: Mapping[str, Mapping[str, Any]] | None = None
) -> dict[str, dict[str, int]]:
    """Tie the payoffs of every configured source the index holds; returns {source: rows by
    status}. A second run takes out what the first wrote and writes it again."""
    done: dict[str, dict[str, int]] = {}
    todo: dict[str, Mapping[str, Any] | None] = dict(load_config() if config is None else config)
    for (sid,) in con.execute("SELECT DISTINCT source_id FROM payoff_links").fetchall():
        todo.setdefault(str(sid), None)  # taken out of the config: its rows go
    for sid, spec in todo.items():
        con.execute("BEGIN TRANSACTION")
        try:
            # the rows an earlier run added: a mortgage it called paid had no citation
            con.execute(
                """DELETE FROM instrument_refs WHERE source_id = $sid AND ref_type = 'releases'
                   AND EXISTS (SELECT 1 FROM payoff_links p WHERE p.source_id = $sid
                       AND p.status = 'paid' AND p.mortgage_uid = instrument_refs.to_uid
                       AND p.release_uid IS NOT DISTINCT FROM instrument_refs.from_uid)""",
                {"sid": sid})  # fmt: skip
            con.execute("DELETE FROM payoff_links WHERE source_id = ?", [sid])
            if spec is None:
                con.execute("COMMIT")
                continue
            for sql in INDEX_SQL.split(";\n"):
                con.execute(sql, {"sid": sid})
            counts = solve(con, spec)
            con.execute(
                """INSERT INTO payoff_links SELECT ?, mortgage_uid, status, release_uid,
                basis, candidates, releases, coalesce(paid.recorded_on, first_on),
                coalesce(paid.recorded_on, last_on)
                FROM pay_link LEFT JOIN pay_dates USING (mortgage_uid)
                LEFT JOIN pl_doc paid ON paid.uid = release_uid ORDER BY mortgage_uid""",
                [sid],
            )
            con.execute("""INSERT INTO instrument_refs (source_id, from_uid, to_uid, ref_type)
                SELECT ?, release_uid, mortgage_uid, 'releases' FROM pay_link
                WHERE status = 'paid' ORDER BY mortgage_uid""", [sid])  # fmt: skip
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        if any(counts.values()):
            done[sid] = counts
    return done
