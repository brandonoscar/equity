"""Claim package for one judgment: what a buyer or counsel needs to understand the claim,
grouped by the guide's eight questions, every fact cited by ref, gaps named. Exact rules, no
AI, no opinion words: it gathers and labels what the loaded records show.

    uv run python -m equity.claim_package oh.testcounty.liens:i1
    uv run python -m equity.claim_package fl.citrus.civil:c1 --as-of 2024-03-01

The ref is a judgment_ref from the judgments table (recorded judgment liens:
source_id:instrument_uid; court money judgments: source_id:case_uid). The base is the
judgment's collectability sheet (equity.collect.judgment_sheet); this adds the parties of
record, recorded assignments and releases pointing at it, the court case and its docket, other
judgments against the same debtor record, and the debtor's business roles, then files it all
under the eight questions:

  1 owned           what the claim is: type, date, amount (as the source states it), case
  2 who_enforces    the creditor of record and each recorded assignment (assignor, assignee)
  3 against_whom    every obligor on the record, with the identity grade of the parcel match;
                    on a court judgment, the role and liability the court prints for each
                    (judgment_obligor) and the date a partial satisfaction released that one
  4 what_defeats    release or satisfaction, vacatur, the enforcement clock, bankruptcy,
                    homestead, transfers after the debt, mortgages the debtor granted between
                    two recordings of the judgment (no lapse inferred), death, the action gate
  5 evidence        every ref the package cites
  6 first_step      what the loaded records do not show: each is a record to pull or a
                    question to resolve before acting (not advice)
  7 net             parcel value (basis, tax year), senior debt, equity behind the lien, the
                    DRAFT collect grade
  8 alternatives    other judgments against the same debtor record, other parcels by the
                    debtor's name, business roles, and the asset roll-up: every obligor's
                    parcels by name (each counted once) and deeds out after the judgment with
                    the value and open mortgages on the transfer date

With --as-of the clock runs to that date and, as in the title report (docs/search.md "Title
report and claim package as of a date"), the lien stack of each parcel is cut to it
(7_net.stack_as_of, with the owners on the date) and assignments and releases of the judgment
recorded after it are listed apart, not counted. Without it the package is today's.

Every fact carries the date its source was last read (equity.freshness), with a warning when a
source of the debt itself is over 30 days old. The package also gives the chain of assignments
with its gaps named, service of process ("not checked" with no docket), the payoff (principal
and simple interest at the rate the court prints, less its recorded payments; else "not
calculated" and why: no state rate is approved), the statute behind each rule and
whether it is approved, and the documents to order.

Each of the eight questions is marked answered, partial or can't tell, with what it lacks
(`answers`): a question whose records are not loaded is never marked answered, and never "no".

Output: data/derived/claim_packages/<ref>.json, .md (with a file-note template), .html (one
printable page per claim) and _brief.html (the two-minute page: who owes, how much, on which
property, what is ahead, what is left, what could not be checked) (git-ignored: a package names
real parties).
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity import freshness
from equity.collect import judgment_sheet, land_reach
from equity.forensic import AS_OF_RULE, _same_name, priority_stack
from equity.forensic import value_on as _value_on
from equity.matching import payoffs
from equity.mortgage_search import EQUITY_LABEL, county_sql
from equity.payoff import owed
from equity.search import (
    _doc_table,
    _equity_rows,
    _has,
    _in,
    _rows,
    judgments_from,
    names_by_party,
    owners_as_of,
    show,
)
from equity.search_index import not_restricted
from equity.suppression import name_keys

OUT = Path("data/derived/claim_packages")
PACKAGE_VERSION = "1"
REF_TYPES = ("assigns", "releases", "satisfies_judgment")


def _today() -> date:
    return datetime.now(UTC).date()


def _parties(con: duckdb.DuckDBPyConnection, table: str, key: str, src: str,
             uid: str) -> list[dict[str, Any]]:  # fmt: skip
    rows = _rows(con, f"SELECT party_id, role FROM {table} "  # noqa: S608
                      f"WHERE source_id = ? AND {key} = ? ORDER BY role, party_id",
                 [src, uid])  # fmt: skip
    who = names_by_party(con, {(src, r["party_id"]) for r in rows})
    return [{"ref": f"{src}:{r['party_id']}", "role": r["role"],
             "name": who.get((src, r["party_id"]))} for r in rows]  # fmt: skip


def _pointing(con: duckdb.DuckDBPyConnection, src: str, uid: str) -> list[dict[str, Any]]:
    """Recorded documents that point at this one: assignments, releases, satisfactions."""
    docs = _rows(con, f"""
        SELECT r.ref_type, i.instrument_uid, i.doc_type, i.doc_type_raw, i.recorded_on
        FROM instrument_refs r JOIN instruments i
          ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
        WHERE r.source_id = ? AND r.to_uid = ? AND r.ref_type IN {REF_TYPES}
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [src, uid])  # noqa: S608  # fmt: skip
    for d in docs:
        d["ref"] = f"{src}:{d['instrument_uid']}"
        d["parties"] = _parties(con, _doc_table(con), "instrument_uid", src, d["instrument_uid"])
    return docs


def _case(con: duckdb.DuckDBPyConnection, src: str, case_uid: str) -> dict[str, Any] | None:
    rows = _rows(con, "SELECT * FROM cases WHERE source_id = ? AND case_uid = ?",
                 [src, case_uid])  # fmt: skip
    if not rows:
        return None
    c = rows[0]
    c["ref"] = f"{src}:{case_uid}"
    c["parties"] = _parties(con, "case_parties", "case_uid", src, case_uid)
    c["judgments"] = _rows(con, "SELECT entered_on, principal, judgment_type FROM judgments "
                                "WHERE source_id = ? AND case_uid = ? ORDER BY entered_on",
                           [src, case_uid])  # fmt: skip
    c["judgment_terms"] = (_rows(con, "SELECT judgment_uid, principal, interest, costs, rate, "
                                      "lien_instrument_uid FROM judgment_terms "
                                      "WHERE source_id = ? AND case_uid = ? "
                                      "ORDER BY judgment_uid", [src, case_uid])
                           if _has(con, "judgment_terms") else [])  # fmt: skip
    c["docket"] = (_rows(con, "SELECT entry_no, entry_date, text FROM docket_entries "
                              "WHERE source_id = ? AND case_uid = ? "
                              "ORDER BY entry_date NULLS LAST, entry_no", [src, case_uid])
                   if _has(con, "docket_entries") else [])  # fmt: skip
    return c


def _other_judgments(con: duckdb.DuckDBPyConnection, ref: str,
                     debtor_ref: str | None, cut: date | None = None
                     ) -> list[dict[str, Any]]:  # fmt: skip
    """The debtor record's other judgments; with `cut`, those dated on or before it."""
    if not debtor_ref:
        return []
    dated, by = ("", []) if cut is None else (" AND recorded_on <= ?", [cut])
    sql = f"""
        SELECT judgment_ref, debt_kind, recorded_on, max(amount) AS amount,
               any_value(creditors) AS creditors, list(DISTINCT parcel_uid) AS parcels
        FROM {judgments_from(con)} WHERE debtor_ref = ? AND judgment_ref <> ?{dated}
        GROUP BY ALL ORDER BY recorded_on NULLS LAST, judgment_ref"""  # noqa: S608
    return _rows(con, sql, [debtor_ref, ref, *by])


MORTGAGES = ("MORTGAGE", "DEED_OF_TRUST")


def _county_searched(con: duckdb.DuckDBPyConnection, fips: str, known: dict[str, bool]) -> bool:
    """Whether the county's mortgages can be found by parcel (equity.mortgage_search
    `searched`), asked once per county. Reads the tables, not v_mortgage_search: an index
    built before the view existed has none."""
    if fips not in known:
        docs = ("(SELECT * FROM instruments WHERE source_id IN (SELECT DISTINCT source_id "
                "FROM instrument_parcels WHERE left(parcel_uid, 5) = $1))")  # fmt: skip
        bad = "unjoined_recorders" if _has(con, "unjoined_recorders") else None
        rule = county_sql(docs, "instrument_parcels", "source_id, instrument_uid", bad)
        row = con.execute(f"SELECT status FROM ({rule}) WHERE fips = $1", [fips]).fetchone()  # noqa: S608
        known[fips] = row is not None and row[0] == "searched"
    return known[fips]


def _open_mortgages_on(con: duckdb.DuckDBPyConnection, uid: str, on: date,
                       searched: dict[str, bool]) -> dict[str, Any]:  # fmt: skip
    """Mortgages recorded against the parcel by a date with no release recorded by then;
    covered is False when not all of the county's mortgages can be found by parcel."""
    covered = _county_searched(con, uid[:5], searched)
    has = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'payoff_links'"
    ).fetchone()  # fmt: skip
    # paid by one of several payoffs, all recorded by then (its instrument_refs row names none)
    paid = """AND NOT EXISTS (SELECT 1 FROM payoff_links p WHERE p.source_id = i.source_id
              AND p.mortgage_uid = i.instrument_uid AND p.status = 'paid'
              AND p.last_on <= ?)""" if has and has[0] else ""  # fmt: skip
    # a company's loan on its leases (equity.matching.other_interest) is not the owner's; where
    # the lot's owner can't be told it is listed at no amount, so nothing is worked out from it
    has = con.execute(
        "SELECT count(*) FROM duckdb_tables() WHERE table_name = 'other_interest_lots'"
    ).fetchone()
    amount, lease, own = "i.amount", "", ""
    if has and has[0]:
        amount = "CASE WHEN oi.instrument_uid IS NULL THEN i.amount END AS amount"
        lease = """LEFT JOIN other_interest_lots oi ON oi.parcel_uid = x.parcel_uid
          AND oi.source_id = i.source_id AND oi.instrument_uid = i.instrument_uid"""
        own = "AND oi.holder_known IS NOT true"
    rows = _rows(con, f"""
        SELECT i.source_id || ':' || i.instrument_uid AS ref, i.recorded_on, {amount}
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid) {lease}
        WHERE x.parcel_uid = ? AND i.doc_type IN {_in(MORTGAGES)} AND i.recorded_on <= ?
          AND NOT EXISTS (
              SELECT 1 FROM instrument_refs r JOIN instruments ri
                ON ri.source_id = r.source_id AND ri.instrument_uid = r.from_uid
              WHERE r.source_id = i.source_id AND r.to_uid = i.instrument_uid
                AND r.ref_type = 'releases' AND ri.recorded_on <= ?) {paid} {own}
          AND NOT EXISTS (  -- the same loan recorded a second time (matching.recorded_again)
              SELECT 1 FROM instrument_refs a WHERE a.source_id = i.source_id
                AND a.from_uid = i.instrument_uid AND a.ref_type = 'recorded_again')
        ORDER BY i.recorded_on, ref""", [uid, on, on, *([on] if paid else [])])  # noqa: S608  # fmt: skip
    known = sum(float(r["amount"]) for r in rows if r["amount"] is not None)
    return {"covered": covered, "mortgages": rows, "principal_known": known,
            "without_amount": sum(r["amount"] is None for r in rows)}  # fmt: skip


def _possible_mortgages(
    con: duckdb.DuckDBPyConnection, uids: set[str]
) -> dict[str, list[dict[str, Any]]]:
    """Mortgages that name no parcel and could be on each parcel (equity.mortgage_search), asked
    once for all of them. {} on an index built before the view existed."""
    has = con.execute(
        "SELECT count(*) FROM duckdb_views() WHERE view_name = 'v_possible_mortgages'"
    ).fetchone()  # fmt: skip
    if not uids or not has or not has[0]:
        return {}
    out: dict[str, list[dict[str, Any]]] = {}
    for r in _rows(con, f"""
        SELECT parcel_uid, source_id || ':' || instrument_uid AS ref, any_value(recorded_on)
               AS recorded_on, list(reason ORDER BY reason) AS reasons
        FROM v_possible_mortgages WHERE parcel_uid IN {_in(uids)}
        GROUP BY ALL ORDER BY parcel_uid, recorded_on, ref""", []):  # noqa: S608  # fmt: skip
        out.setdefault(r.pop("parcel_uid"), []).append(r)
    return out


def asset_rollup(
    con: duckdb.DuckDBPyConnection,
    obligors: list[dict[str, Any]],
    state: str | None,
    debt_on: date | None,
) -> dict[str, Any]:
    """Every obligor's assets by name, each parcel counted once: parcels owned now by records
    with the obligor's exact name_key in the state, and deeds out by those records after the
    judgment's date with the value in force and the mortgages open on the transfer date. Name
    only: a lead, never a finding that the record is the obligor."""
    owned: dict[str, dict[str, Any]] = {}
    transfers: list[dict[str, Any]] = []
    searched: dict[str, bool] = {}
    skipped: list[str] = []
    for o in obligors:
        row = con.execute("SELECT name_key(?)", [o.get("name") or ""]).fetchone()
        key = str(row[0]) if row and row[0] else ""
        if not state or len(key.split()) < 2:
            skipped.append(o["ref"])
            continue
        records = set(_same_name(con, key, state, o.get("name")))
        ids = {p for _s, p in records}
        if not ids:
            continue
        own = _rows(con, f"SELECT source_id, party_id, parcel_uid FROM owners "  # noqa: S608
                         f"WHERE party_id IN {_in(ids)} ORDER BY parcel_uid", [])  # fmt: skip
        for r in own:
            if (r["source_id"], r["party_id"]) not in records:
                continue
            p = owned.setdefault(r["parcel_uid"], {"parcel_uid": r["parcel_uid"],
                                                   "obligors": [], "owner_refs": []})  # fmt: skip
            if o["ref"] not in p["obligors"]:
                p["obligors"].append(o["ref"])
            p["owner_refs"].append(f"{r['source_id']}:{r['party_id']}")
        if debt_on is None:
            continue
        deeds = _rows(con, f"""
            SELECT ip.source_id, ip.party_id, i.instrument_uid, i.recorded_on, i.consideration,
                   (SELECT list(DISTINCT x.parcel_uid ORDER BY x.parcel_uid)
                      FROM instrument_parcels x WHERE x.source_id = i.source_id
                       AND x.instrument_uid = i.instrument_uid) AS parcels
            FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
            WHERE ip.party_id IN {_in(ids)} AND ip.role = 'grantor' AND i.doc_type = 'DEED'
              AND i.recorded_on > ?
            ORDER BY i.recorded_on, i.instrument_uid""", [debt_on])  # noqa: S608  # fmt: skip
        for d in deeds:
            if (d["source_id"], d["party_id"]) not in records:
                continue
            for uid in d["parcels"] or [None]:
                v = _value_on(con, uid, d["recorded_on"]) if uid else None
                m = _open_mortgages_on(con, uid, d["recorded_on"], searched) if uid else None
                closed = v is None or m is None or not m["covered"] or m["without_amount"]
                equity = None if closed else v["value"] - m["principal_known"]  # type: ignore[index]
                transfers.append({
                    "obligor": o["ref"], "deed": f"{d['source_id']}:{d['instrument_uid']}",
                    "recorded_on": d["recorded_on"],
                    "days_after_judgment": (d["recorded_on"] - debt_on).days,
                    "consideration": d["consideration"], "parcel_uid": uid,
                    "value_at_transfer": v, "open_mortgages_at_transfer": m,
                    "equity_at_transfer": equity})  # fmt: skip
    maybe = _possible_mortgages(con, {t["parcel_uid"] for t in transfers if t["parcel_uid"]})
    for t in transfers:  # not found on the parcel, and not ruled out of it
        t["possible_mortgages_at_transfer"] = [
            m for m in maybe.get(t["parcel_uid"], []) if m["recorded_on"] <= t["recorded_on"]
        ]
    eq = _equity_rows(con, set(owned))
    reach: dict[str, str | None] = {}  # no equity where the land records reach no parcel
    for uid in sorted(eq):
        if uid[:5] not in reach:
            reach[uid[:5]] = land_reach(con, uid[:5])["why"]
    eq = {uid: e for uid, e in eq.items() if reach[uid[:5]] is None}
    today = date(9999, 12, 31)
    for uid, p in owned.items():
        e = eq.get(uid)
        v = _value_on(con, uid, today)
        p["value"] = v["value"] if v else None
        p["value_basis"] = v["basis"] if v else None
        p["tax_year"] = v["tax_year"] if v else None
        p["equity_est"] = e.get("equity_est") if e else None
        p["mortgage_check"] = e.get("mortgage_check") if e else None
        if e and e.get("equity_checked_est") is not None:  # never without its label
            p["equity_checked_est"] = e["equity_checked_est"]
            p["equity_label"] = e["equity_label"]
        p["owner_refs"] = sorted(set(p["owner_refs"]))
    parcels = sorted(owned.values(), key=lambda p: p["parcel_uid"])
    seen: set[tuple[str, str | None]] = set()
    once = []
    for t in transfers:  # one row per deed and parcel, whichever obligor it came through
        if (t["deed"], t["parcel_uid"]) not in seen:
            seen.add((t["deed"], t["parcel_uid"]))
            once.append(t)
    checked = [p for p in parcels if "equity_checked_est" in p]  # apart, never in the total
    return {
        "basis": "same name_key in the state as an obligor (lead, not identity)",
        "owned": parcels,
        "owned_count": len(parcels),
        "owned_value_known": sum(float(p["value"]) for p in parcels if p["value"] is not None),
        "owned_without_value": sum(p["value"] is None for p in parcels),
        "owned_equity_known": sum(
            float(p["equity_est"]) for p in parcels if p["equity_est"] is not None
        ),
        "owned_equity_unknown": sum(p["equity_est"] is None for p in parcels),
        **(
            {
                "owned_equity_checked_est": sum(float(p["equity_checked_est"]) for p in checked),
                "owned_equity_checked_parcels": len(checked),
                "equity_label": EQUITY_LABEL,
            }
            if checked
            else {}
        ),
        "transferred_after_judgment": once,
        "obligors_not_searched": skipped,
        "note": "each parcel and each deed is counted once across obligors; values are the "
        "latest loaded (appraised, else assessed), not adjusted",
    }


def _same_party(a: list[str], b: list[str]) -> bool:
    """Any name in a has the same sorted-word key as a name in b (equity.suppression keys)."""
    ka = {k for n in a for k in name_keys(n)}
    return bool(ka & {k for n in b for k in name_keys(n)})


def assignment_chain(creditors: list[str] | None, assignments: list[dict[str, Any]],
                     judgment_ref: str) -> dict[str, Any]:  # fmt: skip
    """The holder of the judgment from the creditor of record through each recorded
    assignment in date order, with every break named: a creditor not named, an assignment
    whose assignor is not the holder before it (an assignment between them is not loaded),
    an assignor or assignee not named, an undated assignment. Names are compared by their
    sorted-word key only; nothing is inferred."""
    holder = list(creditors or [])
    steps: list[dict[str, Any]] = [{"ref": judgment_ref, "recorded_on": None,
                                     "holder": holder, "how": "creditor of record"}]  # fmt: skip
    gaps: list[str] = []
    if not holder:
        gaps.append(f"`{judgment_ref}`: the creditor of record is not named")
    for a in sorted(
        assignments,
        key=lambda x: (x["recorded_on"] is None, x["recorded_on"] or date.min, x["ref"]),
    ):
        if a["recorded_on"] is None:
            gaps.append(f"`{a['ref']}`: the assignment has no recording date, so its place "
                        "in the chain is not known")  # fmt: skip
        if not a["assignors"]:
            gaps.append(f"`{a['ref']}`: the assignor is not named, so it cannot be tied to "
                        f"the holder before it ({', '.join(holder) or 'not named'})")  # fmt: skip
        elif holder and not _same_party(a["assignors"], holder):
            gaps.append(
                f"`{a['ref']}` {a['recorded_on']}: the assignor "
                f"({', '.join(a['assignors'])}) is not the holder before it "
                f"({', '.join(holder)}); an assignment between them is not loaded"
            )
        if not a["assignees"]:
            gaps.append(f"`{a['ref']}` {a['recorded_on']}: the assignee is not named; the "
                        "holder after it is not known")  # fmt: skip
        holder = list(a["assignees"])
        steps.append(
            {
                "ref": a["ref"],
                "recorded_on": a["recorded_on"],
                "holder": holder,
                "how": "assignment from " + (", ".join(a["assignors"]) or "not named"),
            }
        )
    return {"steps": steps, "holder_of_record": holder, "gaps": gaps,
            "complete": not gaps,
            "note": "recorded assignments in the loaded records only; an unrecorded "
                    "assignment would not appear"}  # fmt: skip


SERVICE = re.compile(r"\b(SERVED|SERVICE|SUMMONS|RETURN OF SERV)", re.IGNORECASE)


def service_of_process(case: dict[str, Any] | None) -> dict[str, Any]:
    """Docket entries that mention service or a summons, by their own words; "not checked"
    when there is no docket to read (a recorded lien with no case, or no docket loaded)."""
    if case is None or not case.get("docket"):
        return {"status": "not checked", "entries": [],
                "fact": "service of process: not checked (no docket loaded)"}  # fmt: skip
    hits = [
        {
            "ref": case["ref"],
            "entry_no": e.get("entry_no"),
            "entry_date": e.get("entry_date"),
            "text": e.get("text"),
        }
        for e in case["docket"]
        if SERVICE.search(e.get("text") or "")
    ]
    if not hits:
        return {"status": "not found", "entries": [],
                "fact": f"service of process: no docket entry of `{case['ref']}` mentions "
                        "service or a summons"}  # fmt: skip
    return {
        "status": "docket mentions",
        "entries": hits,
        "fact": f"service of process: {len(hits)} docket entries of `{case['ref']}` mention "
        "service or a summons (what was served, on whom, is in the entry text)",
    }


def _judgment_facts(con: duckdb.DuckDBPyConnection, src: str, case_uid: str | None,
                    lien_uid: str | None) -> list[dict[str, Any]]:  # fmt: skip
    """The court judgments of a case, or the ones whose terms name a recorded lien, each with
    what equity.payoff.owed reads: entry date, amount, printed rate, and its events."""
    if not _has(con, "judgment_ids"):
        return []
    if case_uid is not None:
        where, value = "case_uid = ?", case_uid
    elif lien_uid is not None and _has(con, "judgment_terms"):
        where = ("judgment_uid IN (SELECT judgment_uid FROM judgment_terms "
                 "WHERE source_id = $1 AND lien_instrument_uid = $2)")  # fmt: skip
        value = lien_uid
        where = where.replace("$1", "judgment_ids.source_id").replace("$2", "?")
    else:
        return []
    out = _rows(con, "SELECT DISTINCT judgment_uid, case_uid, entered_on, principal "  # noqa: S608
                     f"FROM judgment_ids WHERE source_id = ? AND {where} ORDER BY judgment_uid",
                [src, value])  # fmt: skip
    for j in out:
        key = [src, j["judgment_uid"]]
        terms = (_rows(con, "SELECT DISTINCT principal, interest, costs, rate FROM "
                            "judgment_terms WHERE source_id = ? AND judgment_uid = ?", key)
                 if _has(con, "judgment_terms") else [])  # fmt: skip
        amounts = {t["principal"] for t in terms if t["principal"] is not None}
        amounts |= {j["principal"]} if j["principal"] is not None else set()
        j["amounts"] = sorted(amounts)
        j["principal"] = j["amounts"][0] if len(amounts) == 1 else None
        for k in ("interest", "costs", "rate"):
            found = {t[k] for t in terms if t[k] is not None}
            j[k] = found.pop() if len(found) == 1 else None
            if found:  # more than one printed: named, never chosen between
                j.setdefault("conflicts", []).append(k)
        j["events"] = (_rows(con, "SELECT event, event_date, amount FROM judgment_events "
                                  "WHERE source_id = ? AND judgment_uid = ? "
                                  "ORDER BY event_date", key)
                       if _has(con, "judgment_events") else [])  # fmt: skip
    return out


def payoff(
    con: duckdb.DuckDBPyConnection,
    row: dict[str, Any],
    case: dict[str, Any] | None,
    lien_uid: str | None,
    releases: list[dict[str, Any]],
    as_of: date,
    only: list[str] | None = None,
    court_ending: str | None = None,
) -> dict[str, Any]:
    """What is owed on the date (equity.payoff.owed) from the court's own record: the amount,
    the entry date and the rate the court prints, less the payments it records. "Not
    calculated", with the reason, when the record leaves any of them open; no state rate is
    approved (config/state_rules_proposed.yaml), so none is ever used. `only`: the judgments of
    the file that are this debtor's own (collect.own_judgments). `court_ending`: the reading
    the platform writes to claims.payoffs when the court printed a disposition the config does
    not map, or closed the case with no disposition (equity.matching.payoffs.court_ending), so
    the package refuses the figure the same way the exports do."""
    src = str(row["source_id"])

    def refuse(why: str) -> dict[str, Any]:
        return {"status": "not calculated", "amount": None, "reason": why,
                "fact": f"payoff: not calculated ({why})"}  # fmt: skip

    for d in releases:
        return refuse(f"a release or satisfaction is on record, {d['ref']} {d['recorded_on']}")
    if row.get("ending_note"):
        return refuse(str(row["ending_note"]))
    for key, word in (("satisfied_on", "satisfied"), ("vacated_on", "vacated")):
        if row.get(key) and row[key] <= as_of:
            return refuse(f"the court record shows the judgment {word} on {row[key]}")
    # The court printed a disposition the config does not map, or closed the case with no
    # disposition: its own record says something happened, so no figure (matches claims.payoffs).
    if court_ending:
        return refuse(court_ending)
    if case is not None and "writ:" in str(case["case_uid"]):
        return refuse("this is a sale notice: its date may be the writ's or the sale's, not the "
                      "judgment's, so interest cannot be started")  # fmt: skip
    facts = _judgment_facts(con, src, None if case is None else case["case_uid"], lien_uid)
    if only is not None:
        facts = [j for j in facts if j["judgment_uid"] in only]
        if not facts:
            return refuse("no judgment in the court file names this debtor")
    for j in facts if len(facts) == 1 else []:
        if len(j["amounts"]) > 1:
            both = " and ".join(f"${a:,.2f}" for a in j["amounts"])
            return refuse(f"the court record gives two amounts, {both}")
        if j.get("conflicts"):
            return refuse(f"the court record gives more than one {' and '.join(j['conflicts'])}")
    # Only a source that does record part payments can rule one out: full satisfactions alone
    # say nothing about them.
    known = _has(con, "judgment_events") and bool(_rows(
        con, "SELECT 1 AS x FROM judgment_events WHERE source_id = ? AND event = "
             "'partial_satisfaction' LIMIT 1", [src]))  # fmt: skip
    partial = row.get("partial_satisfied_on")
    seen = any(e["event"] == "partial_satisfaction" and e["event_date"]
               and e["event_date"] <= as_of for j in facts for e in j["events"])  # fmt: skip
    if partial and partial <= as_of and not seen:
        return refuse(f"a partial satisfaction of {partial} is on record without its amount")
    return owed(facts, as_of, known)


def statutes(clock: dict[str, Any], state_law: dict[str, Any]) -> list[dict[str, Any]]:
    """The statute behind each rule the package uses or shows, and whether it is approved:
    the enforcement clock (config/sol.yaml, approved when it has a statute and a confirmer),
    each drafted rule (config/state_rules_proposed.yaml, approved only with approved_by), and
    the proposed homestead exemption (config/exemptions_proposed.yaml, verified flag)."""
    out = [{"rule": "enforcement and lien clock", "file": clock.get("rule_file"),
            "statute": clock.get("statute"), "approved": bool(clock.get("confirmed")),
            "by": clock.get("confirmed_by"),
            "used": "yes: the clock dates in 4 come from it" if clock.get("confirmed")
            else "no: no confirmed rule, the clock is not run"}]  # fmt: skip
    for key, r in (state_law.get("rules") or {}).items():
        out.append({"rule": key.replace("_", " "), "file": state_law.get("rules_file"),
                    "statute": r.get("cite"), "approved": bool(r.get("approved_by")),
                    "by": r.get("approved_by"), "value": r.get("value"),
                    "confidence": r.get("confidence"),
                    "used": "no: draft, shown for review only"})  # fmt: skip
    h = state_law.get("homestead")
    if h:
        out.append({"rule": "homestead exemption", "file": state_law.get("homestead_file"),
                    "statute": h.get("statute"), "approved": bool(h.get("verified")),
                    "by": None, "value": h.get("cap_usd"),
                    "used": "no: flagged, never subtracted"})  # fmt: skip
    return out


def documents_to_order(q: dict[str, Any], recorded: bool) -> list[dict[str, str]]:
    """The records to pull before acting, each with the ref it is for and why (from the gaps
    in 6, the assignment chain and the service check). A fixed list, no advice."""
    ref = q["1_owned"]["judgment_ref"]
    case = q["1_owned"]["case"]
    out = [
        {
            "document": "certified copy of the judgment" + (" as recorded" if recorded else ""),
            "for": ref,
            "why": "the index holds the index entry, not the document",
        }
    ]
    if recorded:
        out.append(
            {
                "document": "abstract or transcript of judgment, if one was filed",
                "for": ref,
                "why": "the lien's reach and dates as the document gives them",
            }
        )
    for a in q["2_who_enforces"]["assignments"]:
        out.append({"document": "recorded assignment", "for": a["ref"],
                    "why": "the assignment's own terms and signatures"})  # fmt: skip
    if q["2_who_enforces"]["assignment_chain"]["gaps"]:
        out.append({"document": "any unrecorded assignment from the seller", "for": ref,
                    "why": "the chain of assignments has a gap (2)"})  # fmt: skip
    if case is None:
        out.append({"document": "the court case file behind the lien", "for": ref,
                    "why": "the case is not loaded"})  # fmt: skip
    else:
        out.append(
            {
                "document": "the full docket",
                "for": case["ref"],
                "why": "post-judgment events: writs, garnishments, satisfaction",
            }
        )
    if q["4_what_defeats"]["service_of_process"]["status"] != "docket mentions":
        out.append(
            {
                "document": "proof of service (return of service)",
                "for": (case or {}).get("ref") or ref,
                "why": "service of process is not checked",
            }
        )
    for x in q["4_what_defeats"]["releases_or_satisfactions"]:
        out.append({"document": f"recorded {x['ref_type'].replace('_', ' ')}", "for": x["ref"],
                    "why": "what it releases, and whether it is partial"})  # fmt: skip
    for p in q["7_net"]["property"]:
        out.append({"document": "title search or owner's report", "for": p["parcel_uid"],
                    "why": "liens and mortgages not in the index"})  # fmt: skip
    return out


def package(
    con: duckdb.DuckDBPyConnection,
    ref: str,
    as_of: date | None = None,
    config_dir: Path | None = None,
    lake: Path = freshness.LAKE,
    cache: Path = freshness.CACHE,
    debtor_ref: str | None = None,
) -> dict[str, Any] | None:
    """The claim package of a judgment_ref (module docstring), or None when the judgments
    table has no such judgment. Raises LookupError without the table. A court file that holds
    judgments against different people gives the package of one debtor's own judgment
    (collect.own_judgments): `debtor_ref`, else the first listed. lake and cache are
    where the sources' read dates are looked up (equity.freshness)."""
    cut = as_of  # an explicit date also cuts the lien stack and the recorded documents
    as_of = as_of or _today()
    sheet = judgment_sheet(con, ref, as_of, config_dir, debtor_ref)
    if sheet is None:
        return None
    r, flags, clock = sheet["record"], sheet["flags"], sheet["clock"]
    src = str(r["source_id"])
    uid = ref[len(src) + 1 :]
    recorded = bool(con.execute("SELECT 1 FROM instruments WHERE source_id = ? AND "
                                "instrument_uid = ? LIMIT 1", [src, uid]).fetchone())  # fmt: skip
    parties = _parties(con, _doc_table(con), "instrument_uid", src, uid) if recorded else []
    pointing = _pointing(con, src, uid) if recorded else []
    case = None if recorded else _case(con, src, uid)
    if case is not None:
        parties = case["parties"]
    debtor_ref = r.get("debtor_ref")
    file = r.get("file")
    entity = show(con, debtor_ref) if debtor_ref else None
    others = _other_judgments(con, ref, debtor_ref, cut)

    assignments = [{"ref": d["ref"], "recorded_on": d["recorded_on"],
                    "assignors": [p["name"] for p in d["parties"] if p["role"] == "assignor"],
                    "assignees": [p["name"] for p in d["parties"] if p["role"] == "assignee"]}
                   for d in pointing if d["ref_type"] == "assigns"]  # fmt: skip
    releases = [{"ref": d["ref"], "ref_type": d["ref_type"], "recorded_on": d["recorded_on"],
                 "doc_type_raw": d["doc_type_raw"]}
                for d in pointing if d["ref_type"] != "assigns"]  # fmt: skip
    later: dict[str, list[dict[str, Any]]] = {}
    if cut is not None:  # documents recorded after the date are listed apart, not counted
        for key, docs in (("assignments", assignments), ("releases", releases)):
            later[key] = [d for d in docs if d["recorded_on"] is None or d["recorded_on"] > cut]
        assignments = [d for d in assignments if d not in later["assignments"]]
        releases = [d for d in releases if d not in later["releases"]]
    creditor_roles = ("creditor", "plaintiff", "petitioner")
    obligors = [p for p in parties if p["role"] not in creditor_roles
                and (file is None or p["ref"] in file["debtor_refs"])]  # fmt: skip
    # what the court source prints about each (judgment_obligor: role, liability, and a
    # release of that one obligor by a partial satisfaction), on a court judgment's row
    printed = {o["ref"]: o for o in r.get("obligors") or [] if o.get("role")}
    for o in obligors:
        if o["ref"] in printed:
            o.update({k: printed[o["ref"]].get(k) for k in ("liability", "released_on")},
                     obligor_role=printed[o["ref"]]["role"])  # fmt: skip
    homestead = sheet["state_law"]["homestead"]
    property_ = sheet["property"]

    # mortgages the debtor granted on a parcel of the claim between two recordings of this
    # judgment (equity.forensic stack; no lapse inferred), for a recorded judgment only
    between = [{"parcel_uid": m["parcel_uid"], **x}
               for m in sheet["money"] if recorded and m.get("parcel_uid")
               for x in (priority_stack(con, m["parcel_uid"], uid, cut).get("position") or {})
               .get("mortgages_between_recordings", [])]  # fmt: skip
    named = obligors + [p for p in parties if p["role"] in creditor_roles]
    refs = {ref} | {p["ref"] for p in named} | {d["ref"] for d in pointing}
    refs |= {x["ref"] for x in between}
    refs |= {o["ref"] for p in property_ for o in p["owners"]}
    refs |= {f"{d['source_id']}:{d['instrument_uid']}" for p in property_
             for d in p["documents"]}  # fmt: skip
    refs |= {p["parcel_uid"] for p in property_}
    refs |= {s["ref"] for m in sheet["money"] for s in (m.get("senior_items") or [])}
    refs |= {o["judgment_ref"] for o in others}
    if case is not None:
        refs.add(case["ref"])
    if debtor_ref:
        refs.add(debtor_ref)

    first_step = list(sheet["unknown"])
    if recorded and not parties:
        first_step.append("the parties of the recorded judgment are not loaded")
    if not recorded and case is None:
        first_step.append("the court case behind this judgment is not loaded")
    if case is not None and not case["docket"]:
        first_step.append("the case docket is not loaded: post-judgment events (writs, "
                          "garnishments, satisfaction) are unknown")  # fmt: skip
    if not assignments:
        first_step.append("no recorded assignment is loaded: an unrecorded assignment of the "
                          "judgment would not appear")  # fmt: skip
    first_step.append("the documents themselves (images) are not in the index: pull the "
                      "judgment, any assignment and the abstract before acting")  # fmt: skip

    questions: dict[str, Any] = {
        "1_owned": {
            "judgment_ref": ref,
            "debt_kind": r["debt_kind"],
            "doc_type": r.get("doc_type"),
            "doc_type_raw": r.get("doc_type_raw"),
            "dated": r["recorded_on"],
            "age_days": r.get("age_days"),
            "amount": r["amount"],
            "amount_note": r["amount_note"],
            "case": None
            if case is None
            else {
                k: case.get(k)
                for k in (
                    "ref",
                    "court_id",
                    "case_number",
                    "case_type",
                    "nature_of_suit",
                    "filed_on",
                    "closed_on",
                    "status",
                )
            },
            "judgment_terms": [] if case is None else case["judgment_terms"],
        },
        "2_who_enforces": {
            "creditors_of_record": r.get("creditors"),
            "creditor_type": r.get("creditor_type"),
            "creditor_parties": [p for p in parties if p["role"] in creditor_roles],
            "attorneys": [p for p in parties if "attorney" in str(p["role"])],
            "assignments": assignments,
            "assignment_chain": assignment_chain(r.get("creditors"), assignments, ref),
            "note": "the holder of record in the loaded records; the last recorded assignee, "
            "if any, is the holder the record shows",
        },
        "3_against_whom": {
            "obligors": obligors,
            "debtor_ref": debtor_ref,
            "debtor_name": r.get("debtor_name"),
            "identity_grade": r.get("grade"),
            "identity_rule": r.get("grade_rule"),
            "name_records_in_state": r.get("name_records_in_state"),
            "owner_refs": r.get("owner_refs"),
        },
        "4_what_defeats": {
            "releases_or_satisfactions": releases,
            "satisfied_on": r.get("satisfied_on"),
            "partial_satisfied_on": r.get("partial_satisfied_on"),
            "partial_satisfaction_text": r.get("partial_satisfaction_text"),
            "vacated_on": r.get("vacated_on"),
            "clock": clock,
            "bankruptcy": {
                "matcher": flags.get("matcher_bankruptcy"),
                "same_name_bankruptcies": flags.get("same_name_bankruptcies"),
            },
            "homestead": {
                "on_parcel": flags.get("homestead"),
                "any_parcel": flags.get("homestead_any"),
                "owner_occupied_any": flags.get("owner_occupied_any"),
                "state_exemption_proposed": homestead,
            },
            "deeds_after_debt": flags.get("deeds_after_debt"),
            "last_deed_on": flags.get("last_deed_on"),
            "mortgages_between_recordings": between,
            "deceased_flag": flags.get("deceased_flag"),
            "gate_eligible": flags.get("gate_eligible"),
            "gate_blocks": flags.get("gate_blocks"),
            "service_of_process": service_of_process(case),
            "statutes": statutes(clock, sheet["state_law"]),
        },
        "5_evidence": sorted(refs),
        "6_first_step": first_step,
        "7_net": {
            "money": sheet["money"],
            "property": [
                {
                    k: p[k]
                    for k in (
                        "parcel_uid",
                        "county",
                        "situs",
                        "land_use",
                        "values",
                        "owners",
                        "tax_delinquency",
                    )
                }
                for p in property_
            ],
            "payoff": payoff(
                con,
                r,
                case,
                uid if recorded else None,
                releases,
                as_of,
                None if file is None else file["judgment_uids"],
                payoffs.court_ending(
                    lake,
                    src,
                    file["judgment_uids"] if file is not None else [] if recorded else [uid],
                    config_dir,
                ),
            ),
            "collect_grade": {
                **sheet["collect"],
                "label": "DRAFT search setting (config/collect_grade.yaml), not a score",
            },
        },
        "8_alternatives": {
            "other_judgments_same_debtor_record": others,
            "owned_parcels_by_name": flags.get("owned_parcels"),
            "business_roles": [] if entity is None else entity.businesses,
            "asset_rollup": asset_rollup(con, obligors, r.get("state"), r["recorded_on"]),
        },
    }
    if cut is not None:
        questions["2_who_enforces"]["assignments_after_as_of"] = later["assignments"]
        questions["4_what_defeats"]["releases_after_as_of"] = later["releases"]
        questions["7_net"]["stack_as_of"] = [
            {**priority_stack(con, m["parcel_uid"], uid if recorded else None, cut),
             "owners_on_as_of": owners_as_of(con, {m["parcel_uid"]}, cut).get(
                 m["parcel_uid"], {})}
            for m in sheet["money"] if m.get("parcel_uid")]  # fmt: skip
    questions["6_first_step"] = (
        first_step
        + [
            x
            for x in (questions["4_what_defeats"]["service_of_process"]["fact"],)
            if questions["4_what_defeats"]["service_of_process"]["status"] != "docket mentions"
        ]
        + [
            f"chain of assignments: {g}"
            for g in questions["2_who_enforces"]["assignment_chain"]["gaps"]
        ]
    )
    if file is not None:
        questions["1_owned"]["file"] = file
    untied = {str(m["parcel_uid"])[:5] for m in sheet["money"]
              if m.get("parcel_uid") and not m.get("mortgages_recorded")}  # fmt: skip
    if untied and r.get("name_key"):
        found = same_name_records(con, r["name_key"], untied, r["recorded_on"], cut)
        if found:
            questions["7_net"]["same_name_records"] = found
            refs |= {d["ref"] for d in found}
            questions["5_evidence"] = sorted(refs)
    maybe = {uid: [d for d in ds if d["recorded_on"] is None or (
                 (r["recorded_on"] is None or d["recorded_on"] <= r["recorded_on"])
                 and (cut is None or d["recorded_on"] <= cut))]
             for uid, ds in _possible_mortgages(
                 con, {m["parcel_uid"] for m in sheet["money"] if m.get("parcel_uid")}
             ).items()}  # fmt: skip
    if any(maybe.values()):  # a mortgage that names no parcel may be on this one, and ahead
        questions["7_net"]["possible_mortgages"] = {u: ds for u, ds in maybe.items() if ds}
        refs |= {d["ref"] for ds in maybe.values() for d in ds}
        questions["5_evidence"] = sorted(refs)
    joined = {str(m["parcel_uid"])[:5] for m in sheet["money"]
              if m.get("parcel_uid") and m.get("mortgages_recorded")}  # fmt: skip
    reach = {f: land_reach(con, f) for f in sorted(joined)}
    starts = {f: x["start"].isoformat() for f, x in reach.items() if x["start"]}
    if starts:
        questions["7_net"]["land_records_from"] = starts
    missed = {f: round(x["missed"], 3) for f, x in reach.items()
              if x["missed"] and x["missed"] >= MISSED_SHOWN}  # fmt: skip
    if missed:
        questions["7_net"]["land_records_off_roll"] = missed
    unread = {m["parcel_uid"]: m["land_why"] for m in sheet["money"] if m.get("land_why")}
    for st in questions["7_net"].get("stack_as_of") or []:
        if st["parcel_uid"] in unread:  # a rank or equity would only mean "none reached it"
            st["land_why"] = unread[st["parcel_uid"]]
            if st.get("position"):
                st["position"] = {**st["position"], "rank": None, "equity_behind_lien": None,
                                  "equity_behind": None, "equity_share_behind": None,
                                  "amount_ahead_known": None}  # fmt: skip
    if r.get("doc_type") == "COURT_JUDGMENT" and not _has(con, "judgment_events"):
        questions["4_what_defeats"]["court_events"] = EVENTS_NOT_LOADED
    if r.get("ending_note"):
        questions["4_what_defeats"]["ending_note"] = r["ending_note"]
    if r.get("parcel_debtors"):
        questions["3_against_whom"]["parcel_debtors"] = r["parcel_debtors"]
    # the date each cited source was last read (equity.freshness), and a warning when a
    # source of the debt itself (the judgment, its assignments and releases) is stale
    debt_sources = {src} | {s for d in pointing if (s := freshness.source_of(d["ref"]))}
    out = {"package_version": PACKAGE_VERSION, "as_of": as_of.isoformat(),
           "judgment_ref": ref, "questions": questions,
           "data_dates": freshness.ref_dates(refs, con, lake, cache),
           "freshness_warnings": freshness.warnings(debt_sources, as_of, con, lake, cache),
           "documents_to_order": documents_to_order(questions, recorded)}  # fmt: skip
    if cut is not None:
        out["as_of_rule"] = AS_OF_RULE
        if r["recorded_on"] is not None and r["recorded_on"] > cut:
            out["freshness_warnings"] = [
                f"the judgment is dated {r['recorded_on']}, after {cut}: it was not in force yet",
                *freshness.warnings(debt_sources, as_of, con, lake, cache)]  # fmt: skip
    return out


EVENTS_NOT_LOADED = ("the court's payment, satisfaction and vacatur records are not loaded in "
                     "this index")  # fmt: skip


def _money(v: Any) -> str:
    return "unknown" if v is None else f"${float(v):,.0f}"


def _checked_line(roll: dict[str, Any], ref: str) -> list[str]:
    """The parcels whose equity is only an estimate (equity.mortgage_search), and why."""
    if not roll.get("owned_equity_checked_parcels"):
        return []
    return [
        f"Of those, {roll['owned_equity_checked_parcels']} parcels worth "
        f"{_money(roll['owned_equity_checked_est'])}: {roll['equity_label']}, `{ref}`"
    ]


# What a same-name record in the land index would mean for the claim, by its type and the side
# the name is on. A deed counts only when the debtor gave it after the judgment.
SAME_NAME = {
    ("MORTGAGE", "borrower"): "mortgage given",
    ("DEED_OF_TRUST", "borrower"): "mortgage given",
    ("TAX_LIEN_FEDERAL", "debtor"): "federal tax lien",
    ("TAX_LIEN_STATE", "debtor"): "state tax lien",
    ("RELEASE", "borrower"): "release of a mortgage",
    ("RELEASE", "debtor"): "release of a lien",
    ("DEED", "grantor"): "deed out after the judgment",
}
SAME_NAME_NOTE = "same name only: a lead to check, not proof it is this person or this property"


def same_name_records(
    con: duckdb.DuckDBPyConnection,
    name_key: str,
    counties: set[str],
    dated: date | None,
    cut: date | None = None,
) -> list[dict[str, Any]]:
    """The land records of these counties (FIPS) under the debtor's exact name key, for a county
    whose index prints names but no parcel: mortgages given, tax liens, releases, and deeds out
    after the judgment (`dated`), newest first. Never netted and never graded: the record does
    not say which property it is on, nor that it is the same person (SAME_NAME_NOTE)."""
    if not counties or not (_has(con, "names") and _has(con, "instruments")):
        return []
    who = _rows(con, "SELECT DISTINCT source_id, party_id FROM names "  # noqa: S608
                     f"WHERE name_key = ?{not_restricted('source_id')} "
                     f"AND jurisdiction IN ({', '.join('?' for _ in counties)}) LIMIT 2000",
                [name_key, *sorted(counties)])  # fmt: skip
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for src in sorted({w["source_id"] for w in who}):
        ids = [w["party_id"] for w in who if w["source_id"] == src]
        for d in _rows(con, f"""
                SELECT DISTINCT i.instrument_uid, i.doc_type, p.role, i.recorded_on, i.amount
                FROM instrument_parties p JOIN instruments i
                  ON i.source_id = p.source_id AND i.instrument_uid = p.instrument_uid
                WHERE p.source_id = ? AND p.party_id IN ({", ".join("?" for _ in ids)})
                """, [src, *ids]):  # noqa: S608  # fmt: skip
            what = SAME_NAME.get((d["doc_type"], d["role"]))
            on = d["recorded_on"]
            if what is None or (cut is not None and (on is None or on > cut)):
                continue
            if d["doc_type"] == "DEED" and (dated is None or on is None or on <= dated):
                continue
            ref = f"{src}:{d['instrument_uid']}"
            out[(ref, what)] = {"ref": ref, "what": what, "recorded_on": on,
                                "amount": d["amount"]}  # fmt: skip
    return sorted(out.values(), key=lambda d: (d["recorded_on"] or date.min, d["ref"]),
                  reverse=True)  # fmt: skip


def _same_name_lines(p: dict[str, Any], most: int | None = None) -> list[tuple[str, str]]:
    found = p["questions"]["7_net"].get("same_name_records") or []
    out = [(f"{d['what']}, {d['recorded_on'] or 'no date'}, "
            + ("amount not stated" if d["amount"] is None else _money(d["amount"])), d["ref"])
           for d in found[:most]]  # fmt: skip
    if most is not None and len(found) > most:
        out.append((f"and {len(found) - most} more, in the packet", p["judgment_ref"]))
    return out


def _amounts(f: dict[str, Any]) -> str:
    """The separate amounts behind one sum: one judgment may replace another."""
    each = f.get("amounts") or []
    if len(each) < 2 and (f["amount"] is not None or not each):
        return ""
    more = f" and {len(each) - 6} more" if len(each) > 6 else ""
    said = ", ".join(f"${a:,.2f}" for a in each[:6]) + more
    if f["amount"] is None:
        return f" ({said}: not added up, since not every one states a single amount)"
    return f" ({said}: added up, but one may replace another)"


def _summed(f: dict[str, Any]) -> str:
    if f["amount"] is None:
        return "not stated"
    return "the sum of the different amounts" if f.get("repeats") else "their sum"


def _file_line(p: dict[str, Any]) -> str | None:
    """What the reader must know when the court file holds other people's judgments too."""
    f = p["questions"]["1_owned"].get("file")
    if not f:
        return None
    n = len(f["judgment_uids"])
    return (f"the court file holds {f['judgments_in_file']} judgments against "
            f"{f['debtors_in_file']} parties; only "
            + (f"the {n} that name this debtor are counted" if n > 1 else
               "the one that names this debtor is counted" if n else
               "those that name this debtor would count, and none does")
            + _amounts(f)
            + (f"; {f['repeats']} of those {n} repeat an amount already counted and are not "
               "added: one debt may be listed twice" if f.get("repeats") else "")
            + (f"; {f['judgments_naming_nobody']} more in the file name nobody and could be this "
               "debtor's too" if f.get("judgments_naming_nobody") else ""))  # fmt: skip


def _part_of(p: dict[str, Any], ref: str | None) -> str:
    """What a co-debtor on only some of the counted judgments owes, else ''."""
    part = (p["questions"]["1_owned"].get("file") or {}).get("on_part") or {}
    if ref not in part:
        return ""
    return (", on some of these judgments only: " + ("amount not stated" if part[ref] is None
            else f"${part[ref]:,.2f}"))  # fmt: skip


def _check_fact(p: dict[str, Any], name: str) -> str:
    """One check of the collect grade as "<status>: <fact>"."""
    c = _checks(p).get(name)
    return "not run" if c is None else f"{c['status']}: {c['fact']}"


def _checks(p: dict[str, Any]) -> dict[str, dict[str, str]]:
    return {c["check"]: c for c in p["questions"]["7_net"]["collect_grade"]["checks"]}


def _approved(x: dict[str, Any]) -> str:
    if not x["approved"]:
        return "no"
    return f"yes, {x['by']}" if x.get("by") else "yes"


def markdown(p: dict[str, Any]) -> str:
    """The package as a file note: the eight questions in order, every line with its ref."""
    q = p["questions"]
    own, who, whom, beat = (q["1_owned"], q["2_who_enforces"], q["3_against_whom"],
                            q["4_what_defeats"])  # fmt: skip
    c = beat["clock"]
    jref = p["judgment_ref"]
    dref = whom.get("debtor_ref") or jref
    lines = [f"# Claim package: {jref}", "",
             f"As of {p['as_of']}. Records in the index only; see 6 for what they do not show. "
             "Each line ends with the date its source was last read.", ""]  # fmt: skip
    lines += ["## The eight questions", ""]
    lines += [f"{i}. {QUESTIONS[k]}: **{a['status']}**"
              + (f" (missing: {'; '.join(a['missing'])})" if a["missing"] else "")
              for i, (k, a) in enumerate(answers(p).items(), 1)] + [""]  # fmt: skip
    lines += freshness.section(p.get("data_dates") or {}, p.get("freshness_warnings", []))
    if _file_line(p):
        lines += ["", f"**Read first:** {_file_line(p)}, `{jref}`"]
    lines += ["", "## 1. What is owned", "",
              f"- {own['doc_type_raw'] or own['doc_type']} ({own['debt_kind']}), dated "
              f"{own['dated']}, {_money(own['amount'])} ({own['amount_note']}), "
              f"`{jref}`"]  # fmt: skip
    if own["case"]:
        k = own["case"]
        lines.append(
            f"- Case `{k['ref']}` {k.get('case_number') or ''} "
            f"{k.get('case_type') or ''}, status {k.get('status') or 'unknown'}"
        )
    lines += ["", "## 2. Who enforces it", "",
              f"- Creditor of record: {', '.join(who['creditors_of_record'] or ['unknown'])} "
              f"({who['creditor_type'] or 'type unknown'}), `{jref}`"]  # fmt: skip
    lines += [
        f"- Assignment `{a['ref']}` {a['recorded_on']}: {', '.join(a['assignors'])} to "
        f"{', '.join(a['assignees']) or 'no assignee named'}"
        for a in who["assignments"]
    ]
    lines += [f"- Attorney: {a['name']} (`{a['ref']}`)" for a in who["attorneys"]]
    chain = who["assignment_chain"]
    lines += ["", "Chain of assignments ("
              + ("no gap found in the loaded records" if chain["complete"]
                 else f"{len(chain['gaps'])} gaps") + f"; {chain['note']}):"]  # fmt: skip
    lines += [f"{i}. `{st['ref']}` {st['recorded_on'] or ''} {st['how']}: holder "
              f"{', '.join(st['holder']) or 'not named'}"
              for i, st in enumerate(chain["steps"], 1)]  # fmt: skip
    lines += [f"- Gap: {g}" for g in chain["gaps"]]
    lines += ["", "## 3. Against whom", ""]
    lines += [f"- {o['name'] or '?'} ({o['role']}"
              + (f", owes as {o['obligor_role']}, liability {o.get('liability') or '?'}"
                 if o.get("obligor_role") else "")
              + (f", released {o['released_on']}" if o.get("released_on") else "")
              + f", `{o['ref']}`)" for o in whom["obligors"]]  # fmt: skip
    lines.append(f"- Identity grade {whom['identity_grade'] or 'none'} "
                 f"({whom['identity_rule'] or '-'}); {whom['name_records_in_state']} records "
                 f"with this name in the state, `{dref}`")  # fmt: skip
    lines += ["", "## 4. What could defeat it", ""]
    lines += [
        f"- {x['ref_type']} `{x['ref']}` {x['recorded_on']}"
        for x in beat["releases_or_satisfactions"]
    ] or [f"- No release or satisfaction recorded in the loaded records, `{jref}`"]
    if beat["satisfied_on"] or beat["vacated_on"]:
        lines.append(f"- Docket: satisfied {beat['satisfied_on']}, vacated {beat['vacated_on']}")
    lines.append(
        f"- Enforce until {c.get('enforce_until') or 'unknown'}, lien until "
        f"{c.get('lien_until') or 'unknown'} ({c.get('statute') or 'no confirmed rule'}), "
        f"`{jref}`"
    )
    b, h = beat["bankruptcy"], beat["homestead"]
    lines += [
        f"- Bankruptcy: matcher {b['matcher']}, same-name cases {b['same_name_bankruptcies']}; "
        + next(
            f"check {c['status']}: {c['fact']}"
            for c in q["7_net"]["collect_grade"]["checks"]
            if c["check"] == "bankruptcy"
        )
        + f", `{dref}`",
        f"- Homestead on the parcel {h['on_parcel']}, owner-occupied {h['owner_occupied_any']}"
        f", `{dref}`",
        f"- Deeds after the debt {beat['deeds_after_debt']} (last {beat['last_deed_on']});"
        f" deceased flag {beat['deceased_flag']}, `{dref}`",
        f"- Action gate: {_check_fact(p, 'licensing')}, `{dref}`",
    ]
    lines += [
        f"- Mortgage `{x['ref']}` {x['recorded_on']} on `{x['parcel_uid']}` by the "
        f"debtor, between recordings `{x['after_recording']}` ({x['after_recorded_on']}) and "
        f"`{x['before_recording']}` ({x['before_recorded_on']}); no lapse period applied"
        for x in beat.get("mortgages_between_recordings", [])
    ]
    sop = beat["service_of_process"]
    lines.append(f"- {sop['fact']}" + ("" if "`" in sop["fact"] else f", `{jref}`"))
    lines += [f"  - entry {e['entry_no']} {e['entry_date']}: {e['text']} (`{e['ref']}`)"
              for e in sop["entries"]]  # fmt: skip
    lines += ["", "Statutes behind the rules (approved means confirmed by the owner; nothing "
              "unapproved is applied):", "", "| Rule | Statute | Approved | Used | File |",
              "|---|---|---|---|---|"]  # fmt: skip
    shown = [x for x in beat["statutes"] if not x["used"].startswith("no: draft")]
    lines += [f"| {x['rule']} | {x['statute'] or 'none filed'} | {_approved(x)} | "
              f"{x['used']} | {x['file']} |" for x in shown]  # fmt: skip
    drafts = len(beat["statutes"]) - len(shown)
    if drafts:
        lines += ["", f"- {drafts} more drafted rules for the state, none approved or applied, "
                  "are listed with their citations in the package's JSON "
                  f"(4_what_defeats.statutes), `{jref}`"]  # fmt: skip
    lines += ["", "## 5. Evidence", ""] + [f"- `{x}`" for x in q["5_evidence"]]
    lines += ["", "## 6. First step: what the records do not show", ""]
    lines += [f"- {x}" for x in q["6_first_step"]]
    dates = p.get("data_dates") or {}
    lines += ["", "## 7. Net", "", "| Parcel | Value | Basis | Year | Senior | Equity behind "
              "lien | Recoverable | Data |", "|---|---|---|---|---|---|---|---|"]  # fmt: skip
    for m in q["7_net"]["money"]:
        read = (dates.get(m["parcel_uid"]) or {}).get("label", "source not known")
        lines.append(f"| {m['parcel_uid'] or '-'} | {_money(m['parcel_value'])} | "
                     f"{m['value_basis'] or ''} | {m['value_tax_year'] or ''} | "
                     f"{_senior(m)} | {_money(m['equity_behind_lien'])} | "
                     f"{_money(m['recoverable'])} | {read} |")  # fmt: skip
    for x in _land_notes(q["7_net"]):
        lines += ["", f"- Land records: {x}"]
    for uid, ds in (q["7_net"].get("possible_mortgages") or {}).items():
        lines += [
            "",
            f"- {uid}{_maybe_note(p, uid)[1:]}, not netted: "
            + ", ".join(f"`{d['ref']}` {d['recorded_on'] or 'no date'}" for d in ds),
        ]
    g = q["7_net"]["collect_grade"]
    lines += ["", f"- Collect grade {g['grade']} ({g['label']}), `{jref}`"]
    po = q["7_net"]["payoff"]
    lines.append(f"- {po['fact']}, `{jref}`")
    lines += [f"  {x}" for x in ["", "```", *po["schedule"], "```"]] if "schedule" in po else []
    if same := _same_name_lines(p):
        lines += ["", f"County land records under the debtor's exact name ({SAME_NAME_NOTE}):", ""]
        lines += [f"- {t}, `{r}`" for t, r in same]
    loaded = {m["parcel_uid"] for m in q["7_net"]["money"] if m["mortgages_recorded"]}
    for st in q["7_net"].get("stack_as_of", []):
        pos, m = st.get("position") or {}, st["mortgages_open"]
        rank = f"rank {pos['rank']}" if "rank" in pos else pos.get("error", "no lien position")
        if st.get("land_why"):
            lines += ["", f"Stack on {p['as_of']} (`{st['parcel_uid']}`): can't tell what is "
                      f"ahead: {st['land_why']}."]  # fmt: skip
            continue
        found = (f"{len(m['refs'])} mortgages open, {_money(m['principal_known'])} stated"
                 if m["refs"] or st["parcel_uid"] in loaded else
                 "the county's mortgages are not loaded")  # fmt: skip
        lines += ["", f"Stack on {p['as_of']} (`{st['parcel_uid']}`, rule below): "
                  f"value {_money(st['value'])} {st.get('value_basis') or ''} (tax year "
                  f"{st['value_tax_year'] or 'none loaded'}); "
                  f"{found}; "
                  f"{rank}, "
                  f"equity behind the lien {_money(pos.get('equity_behind_lien'))}."]  # fmt: skip
    later = [*who.get("assignments_after_as_of", []), *beat.get("releases_after_as_of", [])]
    if p.get("as_of_rule"):
        lines += ["", f"As-of rule: {p['as_of_rule']}."]
    lines += [f"- Recorded after {p['as_of']} (not counted): `{d['ref']}` {d['recorded_on']}"
              for d in later]  # fmt: skip
    alt = q["8_alternatives"]
    lines += ["", "## 8. Alternatives", ""]
    lines += [
        f"- Judgment `{o['judgment_ref']}` {o['recorded_on']} {_money(o['amount'])}"
        for o in alt["other_judgments_same_debtor_record"]
    ]
    lines.append(f"- Parcels owned by the debtor's name: {alt['owned_parcels_by_name']}, `{dref}`")
    lines += [
        f"- Business role: {x.get('name') or x.get('ref') or x}" for x in alt["business_roles"]
    ]
    roll = alt["asset_rollup"]
    lines += ["", f"Assets by obligor name ({roll['basis']}): {roll['owned_count']} parcels, "
              f"{_money(roll['owned_value_known'])} value known, "
              f"{_money(roll['owned_equity_known'])} equity known "
              f"({roll['owned_equity_unknown']} parcels equity unknown), `{dref}`"]  # fmt: skip
    lines += _checked_line(roll, dref)
    lines += [
        f"- Deed `{t['deed']}` {t['recorded_on']} ({t['days_after_judgment']} days after), "
        f"{t['parcel_uid'] or 'no parcel'}: equity at transfer "
        f"{_money(t['equity_at_transfer'])}"
        for t in roll["transferred_after_judgment"]
    ]
    lines += ["", "## Documents to order", ""]
    lines += [f"- [ ] {d['document']} for `{d['for']}`: {d['why']}"
              for d in p.get("documents_to_order", [])]  # fmt: skip
    lines = [freshness.annotate(x, dates) for x in lines]
    lines += ["", "## File note", "", "- Holder:", "- Obligors:", "- Collateral and priority:",
              "- Open explanations (from 6):", "- Next request:", ""]  # fmt: skip
    return "\n".join(lines)


ANSWERED, PARTIAL, CANT_TELL = "answered", "partial", "can't tell"
QUESTIONS = {
    "1_owned": "What is owned",
    "2_who_enforces": "Who enforces it",
    "3_against_whom": "Against whom",
    "4_what_defeats": "What could defeat it",
    "5_evidence": "The evidence",
    "6_first_step": "The first step",
    "7_net": "What is left",
    "8_alternatives": "The alternatives",
}
# The checks of the collect grade that speak to what could defeat the claim.
DEFEATS = {
    "standing": "whether it was paid, vacated or dismissed",
    "enforce_window": "whether it can still be enforced",
    "lien_recorded": "whether it is a lien on the property",
    "bankruptcy": "whether the debtor went bankrupt",
    "title": "whether a co-owner's rights protect it",
    "homestead": "whether it is a homestead",
    "transfers": "whether property was deeded away after the judgment",
    "deceased": "whether the debtor has died",
}


NAMES_ONLY = "the county's land index loaded here names people, not parcels"


def _mark(have: list[bool], missing: list[str]) -> dict[str, Any]:
    """answered when nothing is missing, can't tell when nothing is known, else partial."""
    status = ANSWERED if not missing else PARTIAL if any(have) else CANT_TELL
    return {"status": status, "missing": missing}


def _per_parcel(what: str, uids: list[str]) -> list[str]:
    """One line however many parcels lack it: "the value of X" or "the value of 7 parcels"."""
    uids = sorted(set(uids))
    if not uids:
        return []
    return [f"{what} on {uids[0] if len(uids) == 1 else f'{len(uids)} parcels'}"]


def answers(p: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each of the eight questions: answered, partial or can't tell, and what it lacks. Only
    what the package holds counts: a thing not looked for is missing, never a "no"."""
    q = p["questions"]
    own, who, whom, net, alt = (q["1_owned"], q["2_who_enforces"], q["3_against_whom"],
                                q["7_net"], q["8_alternatives"])  # fmt: skip
    checks = _checks(p)
    out: dict[str, dict[str, Any]] = {}

    case = own["case"] or {}
    facts = {"amount": own["amount"] is not None, "date": own["dated"] is not None,
             "case number": bool(case.get("case_number")) or not own["case"]}  # fmt: skip
    lacks = [k for k, v in facts.items() if not v]
    held = re.search(r"the case holds (\d+) judgments", net["payoff"]["reason"] or "")
    if held:  # one amount for several: their sum for one debtor's own, else court_judgments'
        lacks.append(f"whether the file's {held[1]} judgments add up or one replaces another: "
                     "the amount is " + (_summed(own["file"]) if own.get("file") else
                                         "the largest of them"))  # fmt: skip
    out["1_owned"] = _mark(list(facts.values()), lacks)

    named = bool(who["creditors_of_record"])
    lacks = [] if named else ["the creditor of record is not named"]
    lacks += [f"chain of assignments: {g}" for g in who["assignment_chain"]["gaps"]]
    holder = checks.get("holder")
    if holder is None or holder["status"] != "pass":
        lacks.append("who holds it now: " + (holder["fact"] if holder else "not checked"))
    out["2_who_enforces"] = _mark([named], lacks)

    grade = whom["identity_grade"]
    lacks = [] if whom["obligors"] else ["no debtor of record is loaded"]
    graded = whom.get("parcel_debtors") or {
        None: {"grade": grade, "grade_rule": whom["identity_rule"]}}  # fmt: skip
    for uid, g in graded.items():
        if g["grade"] != "A":
            lacks.append(f"that the debtor owns {uid or 'the parcel'}: grade "
                         f"{g['grade'] or 'none'} ({g['grade_rule'] or 'no rule'})")  # fmt: skip
    out["3_against_whom"] = _mark([bool(whom["obligors"])], lacks)

    known = [checks[k]["status"] != "unknown" for k in DEFEATS if k in checks]
    facts4 = {k: checks[k]["fact"] for k in DEFEATS if k in checks}
    if net.get("same_name_records") and "are not loaded" in facts4.get("transfers", ""):
        facts4["transfers"] = NAMES_ONLY
    lacks = [f"{DEFEATS[k]}: {f}" for k, f in facts4.items() if checks[k]["status"] == "unknown"]
    if q["4_what_defeats"].get("court_events"):
        lacks.append(q["4_what_defeats"]["court_events"])
    served = q["4_what_defeats"]["service_of_process"]
    if served["status"] != "docket mentions":
        lacks.append(served["fact"])
    out["4_what_defeats"] = _mark(known, lacks)

    dates = p.get("data_dates") or {}
    undated = [r for r in q["5_evidence"] if (dates.get(r) or {}).get("read_on") is None]
    lacks = [f"the date {len(undated)} of {len(q['5_evidence'])} records were last read"
             ] if undated else []  # fmt: skip
    lacks += [f"the documents themselves (images): {len(p['documents_to_order'])} to order"
              ] if p.get("documents_to_order") else []  # fmt: skip
    out["5_evidence"] = _mark([bool(q["5_evidence"])], lacks)

    out["6_first_step"] = _mark([True], [] if q["6_first_step"] else ["no step is named"])

    money = [m for m in net["money"] if m.get("parcel_uid")]
    lacks = [] if money else ["no parcel is tied to the judgment"]
    lacks += _per_parcel("the value", [m["parcel_uid"] for m in money
                                       if m["parcel_value"] is None])  # fmt: skip
    why = checks.get("senior_debt", {}).get("fact", "not checked")
    if checks.get("senior_debt", {}).get("status") != "unknown":
        why = "not all known"  # the check speaks of the best parcel, not of these
    elif net.get("same_name_records") and not any(m.get("land_why") for m in money):
        why = NAMES_ONLY
    lacks += [
        f"{x}: {why}"
        for x in _per_parcel(
            "the debts ahead", [m["parcel_uid"] for m in money if m["equity_behind_lien"] is None]
        )
    ]
    lacks += [
        f"whether {len(ds)} mortgages under the owner's name or lot, which name no parcel, "
        f"are on {uid}"
        for uid, ds in (net.get("possible_mortgages") or {}).items()
    ]
    lacks += [f"{100 * n:.0f}% of the parcel numbers on county {f}'s mortgages, which are not on "
              "its roll: one of those could be on this parcel"
              for f, n in (net.get("land_records_off_roll") or {}).items()]  # fmt: skip
    lacks += [f"a mortgage recorded before {d}: the land records loaded for county {f} start then"
              for f, d in (net.get("land_records_from") or {}).items()]  # fmt: skip
    if net["payoff"]["amount"] is None:
        lacks.append(f"what is owed today: {net['payoff']['reason']}")
    out["7_net"] = _mark([m["parcel_value"] is not None for m in money], lacks)

    found = [bool(alt["other_judgments_same_debtor_record"]), bool(alt["owned_parcels_by_name"]),
             bool(alt["business_roles"])]  # fmt: skip
    out["8_alternatives"] = _mark(found, [] if all(found) else [
        x for ok, x in zip(found, ("no other judgment is tied to this debtor record",
                                   "no other parcel is counted under the name",
                                   "no company role is loaded for the debtor"), strict=True)
        if not ok])  # fmt: skip
    return out


PAGE_CSS = """
@page { size: letter; margin: 0.6in; }
body { font: 9.5pt/1.25 Georgia, "Times New Roman", serif; color: #111; max-width: 7.3in;
       margin: 0 auto; }
h1 { font-size: 15pt; margin: 0 0 2pt; }
h2 { font-size: 10.5pt; margin: 8pt 0 2pt; border-bottom: 1px solid #999; }
.sub { color: #444; margin: 0 0 8pt; }
.warn { border: 1.5px solid #000; padding: 4pt 6pt; margin: 6pt 0; font-weight: bold; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; }
td, th { border-top: 1px solid #ccc; padding: 1pt 4pt; vertical-align: top; text-align: left; }
th { width: 22%; font-weight: normal; color: #333; }
code { font: 8.5pt Menlo, Consolas, monospace; }
.d { color: #555; font-size: 8.5pt; white-space: nowrap; }
ul { margin: 2pt 0 0 14pt; padding: 0; }
.box { font-family: monospace; }
footer { margin-top: 12pt; font-size: 8.5pt; color: #444; }
@media print { a { color: inherit; text-decoration: none; } }
"""


def _yn(v: Any) -> str:
    return "not known" if v is None else "yes" if v is True else "no" if v is False else str(v)


def _cite(ref: str | None, dates: dict[str, dict[str, Any]] | None) -> str:
    if not ref:
        return ""
    if dates is None:  # the ref alone (its date is given above)
        return f" <code>{html.escape(ref)}</code>"
    label = (dates.get(ref) or {}).get("label", "source not known")
    return f' <code>{html.escape(ref)}</code> <span class="d">{html.escape(label)}</span>'


MISSED_SHOWN = 0.05  # say so when this share of the mortgages' parcel numbers is off the roll


def _land_notes(net: dict[str, Any]) -> list[str]:
    """What the money table does not show of the land records: why they can't be read for a
    parcel, how many miss the roll, and when they start."""
    out = sorted({m["land_why"] for m in net["money"] if m.get("land_why")})
    out += [f"{100 * n:.0f}% of the parcel numbers on county {f}'s mortgages are not on its roll"
            for f, n in (net.get("land_records_off_roll") or {}).items()]  # fmt: skip
    return out + [f"loaded from {d} for county {f}; an older mortgage would not show"
                  for f, d in (net.get("land_records_from") or {}).items()]  # fmt: skip


def _senior(m: dict[str, Any]) -> str:
    """The debts found ahead, added up; $0 only where the county's mortgages were looked at."""
    return _money(m["senior_known"] if m["mortgages_recorded"] or m["senior_known"] else None)


def _maybe_note(p: dict[str, Any], uid: str | None) -> str:
    n = len((p["questions"]["7_net"].get("possible_mortgages") or {}).get(str(uid), []))
    return f"; {n} mortgages that name no parcel could also be ahead" if n else ""


def page(p: dict[str, Any]) -> str:
    """One printable page per claim (HTML, letter size): what it is, who holds it, against
    whom, what could defeat it, the net, the rules and their approval, and the documents to
    order. Every fact with its ref and the date its source was last read; no advice."""
    q, dates = p["questions"], p.get("data_dates") or {}
    own, who, whom, beat = (q["1_owned"], q["2_who_enforces"], q["3_against_whom"],
                            q["4_what_defeats"])  # fmt: skip
    jref, dref = p["judgment_ref"], whom.get("debtor_ref") or p["judgment_ref"]
    e = html.escape
    chain = who["assignment_chain"]
    c = beat["clock"]
    rows: list[tuple[str, str, str | None]] = [
        ("Claim", f"{own['doc_type_raw'] or own['doc_type']}, dated {own['dated']}, "
                  f"{_money(own['amount'])} ({own['amount_note']})", jref),
        ("Case", (own["case"] or {}).get("case_number") or "no court case loaded",
         (own["case"] or {}).get("ref") or jref),
        *([("Court file", str(_file_line(p)), jref)] if _file_line(p) else []),
        ("Creditor of record", ", ".join(who["creditors_of_record"] or ["not named"]), jref),
        ("Holder the record shows", ", ".join(chain["holder_of_record"]) or "not named",
         chain["steps"][-1]["ref"]),
        ("Chain of assignments", "no gap in the loaded records" if chain["complete"]
         else f"{len(chain['gaps'])} gaps: " + "; ".join(chain["gaps"]), jref),
        ("Against", "; ".join(f"{o['name'] or '?'} ({o['role']})" for o in whom["obligors"])
         or "no obligor loaded", dref),
        ("Identity grade", f"{whom['identity_grade'] or 'none'} "
                           f"({whom['identity_rule'] or 'no rule'})", dref),
        ("Release or satisfaction", "; ".join(f"{x['ref_type']} {x['ref']} {x['recorded_on']}"
                                              for x in beat["releases_or_satisfactions"])
         or "none recorded in the loaded records", jref),
        ("Enforce until", f"{c.get('enforce_until') or 'not known'}; lien until "
                          f"{c.get('lien_until') or 'not known'}", jref),
        ("Service of process", beat["service_of_process"]["fact"].split(": ", 1)[-1], jref),
        ("Payoff today", q["7_net"]["payoff"]["fact"].split(": ", 1)[-1], jref),
    ]  # fmt: skip
    for m in q["7_net"]["money"]:
        rows.append((f"Parcel {m['parcel_uid'] or '-'}",
                     f"value {_money(m['parcel_value'])} {m['value_basis'] or ''} "
                     f"(tax year {m['value_tax_year'] or 'none'}), senior "
                     f"{_senior(m)}, equity behind the lien "
                     f"{_money(m['equity_behind_lien'])}"
                     + _maybe_note(p, m["parcel_uid"]), m["parcel_uid"]))  # fmt: skip
    rows += [("Land records", x, jref) for x in _land_notes(q["7_net"])]
    rows.append(
        (
            "Flags",
            f"homestead {_yn(beat['homestead']['on_parcel'])}; deeds after the debt "
            f"{_yn(beat['deeds_after_debt'])}; deceased {_yn(beat['deceased_flag'])}; "
            f"bankruptcy by the matcher {_yn(beat['bankruptcy']['matcher'])}",
            dref,
        )
    )
    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           f"<title>Claim {e(jref)}</title><style>{PAGE_CSS}</style></head><body>",
           f"<h1>Claim {e(jref)}</h1>",
           f'<p class="sub">As of {e(p["as_of"])}. From the loaded public records only; '
           "each fact gives its ref and the date its source was last read.</p>"]  # fmt: skip
    out += [f'<div class="warn">{e(w)}</div>' for w in p.get("freshness_warnings", [])]
    out.append("<table>")
    out += [f"<tr><th>{e(k)}</th><td>{e(v.replace('`', ''))}{_cite(r, dates)}</td></tr>"
            for k, v, r in rows]  # fmt: skip
    out += ["</table>", "<h2>Rules applied and their approval</h2><table>"]
    for x in beat["statutes"]:
        if x["used"].startswith("no: draft"):
            continue
        out.append(f"<tr><th>{e(x['rule'])}</th><td>{e(x['statute'] or 'none filed')}; "
                   f"approved: {e(_approved(x))}; {e(x['used'])}</td></tr>")  # fmt: skip
    drafts = sum(1 for x in beat["statutes"] if x["used"].startswith("no: draft"))
    out.append(f"</table><p class=\"d\">{drafts} drafted rules for the state are not approved "
               "and not applied (listed in the full package).</p>")  # fmt: skip
    out += ["<h2>Documents to order</h2><ul>"]
    out += [f'<li><span class="box">[ ]</span> {e(d["document"])}{_cite(d["for"], None)}: '
            f"{e(d['why'])}</li>" for d in p.get("documents_to_order", [])]  # fmt: skip
    out += ["</ul><h2>Not shown by the records</h2><ul>"]
    out += [f"<li>{e(x.replace('`', ''))}</li>" for x in q["6_first_step"]]
    out += ["</ul>", f"<footer>Package version {e(p['package_version'])}. Facts, not advice; "
            "identity grades are rules on names and addresses, not proof. The full package "
            "(.md, .json) lists every ref.</footer>", "</body></html>"]  # fmt: skip
    return "\n".join(out) + "\n"


def _then(p: dict[str, Any], m: dict[str, Any]) -> dict[str, Any]:
    """One parcel of the claim as the page needs it: on a past date, with the debts open on that
    date from its stack (7_net.stack_as_of), whose order against the judgment is not worked out."""
    st = next((s for s in p["questions"]["7_net"].get("stack_as_of") or []
               if s["parcel_uid"] == m["parcel_uid"]), None)  # fmt: skip
    if st is None or "ahead_unknown" not in m:
        return m
    dated = p["questions"]["1_owned"]["dated"]
    items = [
        {
            "kind": d["kind"],
            "recorded_on": d["recorded_on"],
            "amount": d["amount"],
            "ref": f"{d['source_id']}:{d['instrument_uid']}",
        }
        for d in st["encumbrances"]
        if not d["released"]
        and f"{d['source_id']}:{d['instrument_uid']}" != p["judgment_ref"]
        and (dated is None or d["recorded_on"] is None or d["recorded_on"] <= dated)
    ]
    items += [{"kind": "tax listed unpaid", "observed_on": t["observed_on"], "amount": None,
               "ref": m["parcel_uid"]} for t in st["tax_delinquencies"][:1]]  # fmt: skip
    return {**m, "senior_items": items, "stack_read": True}


def _ahead(m: dict[str, Any], maybe: list[dict[str, Any]],
           start: str | None = None) -> list[tuple[str, str | None]]:  # fmt: skip
    """What the loaded records put ahead of the judgment on one parcel, each with its ref.
    `maybe`: mortgages that name no parcel and could be on this one."""
    items = m.get("senior_items") or []
    out: list[tuple[str, str | None]] = [
        (f"{str(i.get('kind') or 'debt').replace('_', ' ')}, "
         f"{i.get('recorded_on') or i.get('observed_on') or 'no date'}, "
         f"{'amount not stated' if i.get('amount') is None else _money(i['amount'])}",
         i.get("ref")) for i in items]  # fmt: skip
    if m.get("land_why"):
        out.append((f"can't tell what mortgages are ahead: {m['land_why']}", m["parcel_uid"]))
    elif not m.get("mortgages_recorded"):
        out.append(("can't tell what mortgages are ahead: none of the county's are tied to "
                    "parcels in the data", m["parcel_uid"]))  # fmt: skip
    elif m.get("ahead_unknown") and not m.get("stack_read"):
        out.append((f"can't tell: {m['ahead_unknown']}", m["parcel_uid"]))
    elif maybe:
        out.append((f"can't tell: {len(maybe)} mortgages under the owner's name or lot name no "
                    "parcel and could be on this one", m["parcel_uid"]))  # fmt: skip
        out += [(f"possible mortgage, {d['recorded_on'] or 'no date'}", d["ref"])
                for d in maybe[:BRIEF_RECORDS]]  # fmt: skip
    elif not items:
        since = (
            f", which start {start}: an older mortgage would not show"
            if start
            else "; when they start is not known, and an older mortgage would not show"
        )
        out.append((f"nothing found ahead in the loaded records{since}", m["parcel_uid"]))
    return out


def _parts(prop: dict[str, Any]) -> str:
    """A parcel with no total value: the land and building values the roll prints, never added."""
    v = next(
        (
            v
            for v in prop.get("values") or []
            if v.get("appraised_land") is not None or v.get("appraised_bldg") is not None
        ),
        None,
    )
    if v is None:
        return "can't tell its value"
    return (f"the roll gives no total value; land {_money(v.get('appraised_land'))}, building "
            f"{_money(v.get('appraised_bldg'))}, tax year {v['tax_year']}")  # fmt: skip


def _left(m: dict[str, Any], maybe: list[dict[str, Any]]) -> str:
    """What is left on one parcel after the debts found ahead, or why it can't be told."""
    if m["parcel_value"] is None:
        return "can't tell: its value is not known"
    behind = m["equity_behind_lien"]
    if behind is None or maybe:
        return "can't tell: a debt ahead is not known"
    if behind < 0:
        return f"nothing: the debts found ahead pass its value by {_money(-behind)}"
    return f"{_money(behind)} behind the debts found ahead, before this judgment"


BRIEF_RECORDS = 6  # same-name land records on the page, newest first
BRIEF_PARCELS = 5  # the most valuable ones; the packet lists every parcel


def _brief_property(p: dict[str, Any], dref: str) -> list[tuple[str, list[tuple[str, str | None]]]]:
    """The page's three property rows: which parcels, what is ahead on each, what is left."""
    q, jref = p["questions"], p["judgment_ref"]
    whom, net = q["3_against_whom"], q["7_net"]
    at = {x["parcel_uid"]: x for x in net["property"]}
    money = {m["parcel_uid"]: m for m in net["money"] if m.get("parcel_uid")}
    if not money:
        return [("On which property", [("can't tell: no parcel is tied to it", jref)])]
    money = {uid: _then(p, m) for uid, m in money.items()}
    unsure = net.get("possible_mortgages") or {}
    starts = net.get("land_records_from") or {}
    top = sorted(money.values(), key=lambda m: (-(m["parcel_value"] or 0), m["parcel_uid"]))
    where: list[tuple[str, str | None]] = []
    ahead: list[tuple[str, str | None]] = []
    left: list[tuple[str, str | None]] = []
    shown = top[:BRIEF_PARCELS]
    for m in shown:
        uid = m["parcel_uid"]
        spot = (at.get(uid) or {}).get("situs") or f"parcel {uid}, address not given"
        worth = (_parts(at.get(uid) or {}) if m["parcel_value"] is None else
                 f"{_money(m['parcel_value'])} {m['value_basis'] or 'basis not stated'}, tax year "
                 f"{m['value_tax_year'] or 'not stated'}")  # fmt: skip
        where.append((f"{spot}; {worth}", uid))
        where += [(f"owner of record {o['name'] or 'not named'}", o["ref"])
                  for o in (at.get(uid) or {}).get("owners") or []]  # fmt: skip
        g = (whom.get("parcel_debtors") or {}).get(uid) or {
            "debtor_ref": dref, "debtor_name": whom.get("debtor_name"),
            "grade": whom["identity_grade"], "grade_rule": whom["identity_rule"]}  # fmt: skip
        where.append((f"matched to {g['debtor_name'] or 'the debtor'} at grade "
                      f"{g['grade'] or 'none'} ({g['grade_rule'] or 'no rule'})"
                      + _part_of(p, g["debtor_ref"]), g["debtor_ref"]))  # fmt: skip
        of = "" if len(shown) == 1 else f"{spot}: "
        ahead += [(of + t, r) for t, r in _ahead(m, unsure.get(uid, []), starts.get(uid[:5]))]
        left.append((of + _left(m, unsure.get(uid, [])), uid))
    if len(top) > len(shown):
        where.append((f"and {len(top) - len(shown)} more parcels, in the packet", jref))
    if not any(m.get("mortgages_recorded") for m in top) and not any(
        m.get("senior_items") or unsure.get(m["parcel_uid"]) for m in top
    ):  # said once, not once per parcel
        ahead = [
            (
                "can't tell: "
                + (
                    next((m["land_why"] for m in top if m.get("land_why")), None)
                    or "the county's mortgages are not tied to parcels in the data"
                ),
                jref,
            )
        ]
        left = [("can't tell: the debts ahead are not known", jref)]
    return [("On which property", where), ("What is ahead", ahead), ("What is left", left)]


def brief(p: dict[str, Any]) -> str:
    """The two-minute page for one lead (HTML, letter size): who owes, how much, on which
    property, what is ahead, what is left, what could not be checked. Every line is numbered to
    its record and the date that was last read (Sources), so each can be re-derived. What is not in
    the records reads "can't tell", never "no"."""
    q, dates, jref = p["questions"], p.get("data_dates") or {}, p["judgment_ref"]
    own, who, whom, net = (q["1_owned"], q["2_who_enforces"], q["3_against_whom"], q["7_net"])
    dref, e = whom.get("debtor_ref") or jref, html.escape
    case = own["case"] or {}
    Line = tuple[str, str | None]
    owes: list[Line] = [
        (f"{o['name'] or 'name not given'}" + (f" ({o['obligor_role']})"
         if o.get("obligor_role") not in (None, "principal") else "")
         + (f", released {o['released_on']}" if o.get("released_on") else "")
         + _part_of(p, o["ref"]), o["ref"])
        for o in whom["obligors"]]  # fmt: skip
    owes = owes or [("can't tell: no debtor of record is loaded", jref)]
    owed: list[Line] = [
        (f"{'amount not stated' if own['amount'] is None else f"${float(own['amount']):,.2f}"} "
         f"judgment of {own['dated'] or 'no date'}"
         + (f", case {case['case_number']}" if case.get("case_number") else "")
         + f", to {', '.join(who['creditors_of_record'] or ['a creditor not named'])}", jref),
        ("today: " + net["payoff"]["fact"].split(": ", 1)[-1], jref)]  # fmt: skip
    blocks: list[tuple[str, list[Line]]] = [("Who owes", owes), ("How much", owed)]
    if _file_line(p):
        owed.append((str(_file_line(p)), jref))
    blocks += _brief_property(p, dref)
    failed = [(f"{c['check'].replace('_', ' ')}: {c['fact']}", jref)
              for c in _checks(p).values() if c["status"] == "fail"]  # fmt: skip
    if failed:
        blocks.append(("Stops it now", failed))
    same = _same_name_lines(p, BRIEF_RECORDS)
    if same:
        blocks.append(("County land records under the same name",
                       [(SAME_NAME_NOTE, jref), *same]))  # fmt: skip
    cited: list[str] = []  # each record once, numbered as it is first cited

    def mark(ref: str | None) -> str:
        ref = ref or jref
        if ref not in cited:
            cited.append(ref)
        return f" <sup>[{cited.index(ref) + 1}]</sup>"

    out = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           f"<title>Lead {e(jref)}</title><style>{PAGE_CSS}</style></head><body>",
           f"<h1>{e(whom.get('debtor_name') or (owes[0][0]))}</h1>",
           f'<p class="sub">As of {e(p["as_of"])}. Loaded public records only. Private: names '
           "real people.</p>"]  # fmt: skip
    out += [f'<div class="warn">{e(w)}</div>' for w in p.get("freshness_warnings", [])]
    out.append("<table>")
    for head, lines in blocks:
        cell = "<br>".join(e(t.replace("`", "")) + mark(r) for t, r in lines)
        out.append(f"<tr><th>{e(head)}</th><td>{cell}</td></tr>")
    out.append("</table><h2>What we couldn't check</h2><ul>")
    out += [f"<li>{e(x.replace('`', ''))}</li>" for k, a in answers(p).items()
            if k not in ("5_evidence", "8_alternatives") for x in a["missing"]]  # fmt: skip
    marks = "; ".join(f"{i} {QUESTIONS[k].lower()}: {a['status']}"
                      for i, (k, a) in enumerate(answers(p).items(), 1))  # fmt: skip
    out += ["</ul><h2>Sources</h2>", '<ol class="d" style="white-space: normal">']
    out += [f"<li>{_cite(r, dates)}</li>" for r in cited]
    out += ["</ol>", f"<footer>The eight questions: {e(marks)}. Facts, not advice. Not for "
            "credit, insurance, employment or housing decisions.</footer>",
            "</body></html>"]  # fmt: skip
    return "\n".join(out) + "\n"


def write(p: dict[str, Any], out: Path = OUT) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", p["judgment_ref"])
    if p["questions"]["1_owned"].get("file"):  # one packet per debtor of a shared court file
        who = str(p["questions"]["3_against_whom"]["debtor_ref"] or "").rsplit(":", 1)[-1]
        stem += f"_{re.sub(r'[^A-Za-z0-9._-]+', '_', who)}"
    if p["as_of"] != _today().isoformat():
        stem += f"_{p['as_of']}"
    (out / f"{stem}.json").write_text(
        json.dumps({**p, "answers": answers(p)}, indent=1, default=str))  # fmt: skip
    md = out / f"{stem}.md"
    md.write_text(markdown(p))
    (out / f"{stem}.html").write_text(page(p))  # the one printable page
    (out / f"{stem}_brief.html").write_text(brief(p))  # the two-minute page
    return md


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    from equity.search_index import DEFAULT_DB, connect

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ref", help="a judgment_ref from the judgments table")
    ap.add_argument("--as-of", type=date.fromisoformat, help="YYYY-MM-DD (default today)")
    ap.add_argument("--debtor", metavar="REF", help="which debtor (source_id:party_id), when "
                    "the court file holds judgments against different people")  # fmt: skip
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    p = package(connect(args.db, read_only=True), args.ref, args.as_of, debtor_ref=args.debtor)
    if p is None:
        print(f"{args.ref}: no such judgment in the index", file=sys.stderr)
        return 1
    print(write(p, args.out))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
