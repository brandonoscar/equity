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

Output: data/derived/claim_packages/<ref>.json and .md, the .md with a file-note template
(git-ignored: a package names real parties).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity.collect import judgment_sheet
from equity.forensic import AS_OF_RULE, _same_name, priority_stack
from equity.forensic import value_on as _value_on
from equity.mortgage_search import EQUITY_LABEL, county_sql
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
                     debtor_ref: str | None) -> list[dict[str, Any]]:  # fmt: skip
    if not debtor_ref:
        return []
    sql = f"""
        SELECT judgment_ref, debt_kind, recorded_on, max(amount) AS amount,
               any_value(creditors) AS creditors, list(DISTINCT parcel_uid) AS parcels
        FROM {judgments_from(con)} WHERE debtor_ref = ? AND judgment_ref <> ?
        GROUP BY ALL ORDER BY recorded_on NULLS LAST, judgment_ref"""  # noqa: S608
    return _rows(con, sql, [debtor_ref, ref])


MORTGAGES = ("MORTGAGE", "DEED_OF_TRUST")


def _county_searched(con: duckdb.DuckDBPyConnection, fips: str, known: dict[str, bool]) -> bool:
    """Whether the county's mortgages can be found by parcel (equity.mortgage_search
    `searched`), asked once per county. Reads the tables, not v_mortgage_search: an index
    built before the view existed has none."""
    if fips not in known:
        docs = ("(SELECT * FROM instruments WHERE source_id IN (SELECT DISTINCT source_id "
                "FROM instrument_parcels WHERE left(parcel_uid, 5) = $1))")  # fmt: skip
        rule = county_sql(docs, "instrument_parcels", "source_id, instrument_uid")
        row = con.execute(f"SELECT status FROM ({rule}) WHERE fips = $1", [fips]).fetchone()  # noqa: S608
        known[fips] = row is not None and row[0] == "searched"
    return known[fips]


def _open_mortgages_on(con: duckdb.DuckDBPyConnection, uid: str, on: date,
                       searched: dict[str, bool]) -> dict[str, Any]:  # fmt: skip
    """Mortgages recorded against the parcel by a date with no release recorded by then;
    covered is False when not all of the county's mortgages can be found by parcel."""
    covered = _county_searched(con, uid[:5], searched)
    rows = _rows(con, f"""
        SELECT i.source_id || ':' || i.instrument_uid AS ref, i.recorded_on, i.amount
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type IN {_in(MORTGAGES)} AND i.recorded_on <= ?
          AND NOT EXISTS (
              SELECT 1 FROM instrument_refs r JOIN instruments ri
                ON ri.source_id = r.source_id AND ri.instrument_uid = r.from_uid
              WHERE r.source_id = i.source_id AND r.to_uid = i.instrument_uid
                AND r.ref_type = 'releases' AND ri.recorded_on <= ?)
        ORDER BY i.recorded_on, ref""", [uid, on, on])  # noqa: S608  # fmt: skip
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
        records = set(_same_name(con, key, state))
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


def package(
    con: duckdb.DuckDBPyConnection,
    ref: str,
    as_of: date | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any] | None:
    """The claim package of a judgment_ref (module docstring), or None when the judgments
    table has no such judgment. Raises LookupError without the table."""
    cut = as_of  # an explicit date also cuts the lien stack and the recorded documents
    as_of = as_of or _today()
    sheet = judgment_sheet(con, ref, as_of, config_dir)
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
    entity = show(con, debtor_ref) if debtor_ref else None
    others = _other_judgments(con, ref, debtor_ref)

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
    obligors = [p for p in parties if p["role"] not in creditor_roles]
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
    refs = {ref} | {p["ref"] for p in parties} | {d["ref"] for d in pointing}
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
    out = {"package_version": PACKAGE_VERSION, "as_of": as_of.isoformat(),
           "judgment_ref": ref, "questions": questions}  # fmt: skip
    if cut is not None:
        out["as_of_rule"] = AS_OF_RULE
    return out


def _money(v: Any) -> str:
    return "unknown" if v is None else f"${float(v):,.0f}"


def _checked_line(roll: dict[str, Any]) -> list[str]:
    """The parcels whose equity is only an estimate (equity.mortgage_search), and why."""
    if not roll.get("owned_equity_checked_parcels"):
        return []
    return [
        f"Of those, {roll['owned_equity_checked_parcels']} parcels worth "
        f"{_money(roll['owned_equity_checked_est'])}: {roll['equity_label']}."
    ]


def markdown(p: dict[str, Any]) -> str:
    """The package as a file note: the eight questions in order, every line with its ref."""
    q = p["questions"]
    own, who, whom, beat = (q["1_owned"], q["2_who_enforces"], q["3_against_whom"],
                            q["4_what_defeats"])  # fmt: skip
    c = beat["clock"]
    lines = [f"# Claim package: {p['judgment_ref']}", "",
             f"As of {p['as_of']}. Records in the index only; see 6 for what they do not show.",
             "", "## 1. What is owned", "",
             f"- {own['doc_type_raw'] or own['doc_type']} ({own['debt_kind']}), dated "
             f"{own['dated']}, {_money(own['amount'])} ({own['amount_note']})"]  # fmt: skip
    if own["case"]:
        k = own["case"]
        lines.append(
            f"- Case `{k['ref']}` {k.get('case_number') or ''} "
            f"{k.get('case_type') or ''}, status {k.get('status') or 'unknown'}"
        )
    lines += ["", "## 2. Who enforces it", "",
              f"- Creditor of record: {', '.join(who['creditors_of_record'] or ['unknown'])} "
              f"({who['creditor_type'] or 'type unknown'})"]  # fmt: skip
    lines += [
        f"- Assignment `{a['ref']}` {a['recorded_on']}: {', '.join(a['assignors'])} to "
        f"{', '.join(a['assignees']) or 'no assignee named'}"
        for a in who["assignments"]
    ]
    lines += [f"- Attorney: {a['name']} (`{a['ref']}`)" for a in who["attorneys"]]
    lines += ["", "## 3. Against whom", ""]
    lines += [f"- {o['name'] or '?'} ({o['role']}"
              + (f", owes as {o['obligor_role']}, liability {o.get('liability') or '?'}"
                 if o.get("obligor_role") else "")
              + (f", released {o['released_on']}" if o.get("released_on") else "")
              + f", `{o['ref']}`)" for o in whom["obligors"]]  # fmt: skip
    lines.append(f"- Identity grade {whom['identity_grade'] or 'none'} "
                 f"({whom['identity_rule'] or '-'}); {whom['name_records_in_state']} records "
                 "with this name in the state")  # fmt: skip
    lines += ["", "## 4. What could defeat it", ""]
    lines += [
        f"- {x['ref_type']} `{x['ref']}` {x['recorded_on']}"
        for x in beat["releases_or_satisfactions"]
    ] or ["- No release or satisfaction recorded in the loaded records"]
    if beat["satisfied_on"] or beat["vacated_on"]:
        lines.append(f"- Docket: satisfied {beat['satisfied_on']}, vacated {beat['vacated_on']}")
    lines.append(
        f"- Enforce until {c.get('enforce_until') or 'unknown'}, lien until "
        f"{c.get('lien_until') or 'unknown'} ({c.get('statute') or 'no confirmed rule'})"
    )
    b, h = beat["bankruptcy"], beat["homestead"]
    lines += [
        f"- Bankruptcy: matcher {b['matcher']}, same-name cases {b['same_name_bankruptcies']}; "
        + next(
            f"check {c['status']}: {c['fact']}"
            for c in q["7_net"]["collect_grade"]["checks"]
            if c["check"] == "bankruptcy"
        ),
        f"- Homestead on the parcel {h['on_parcel']}, owner-occupied {h['owner_occupied_any']}",
        f"- Deeds after the debt {beat['deeds_after_debt']} (last {beat['last_deed_on']});"
        f" deceased flag {beat['deceased_flag']}; action gate {beat['gate_eligible']}",
    ]
    lines += [
        f"- Mortgage `{x['ref']}` {x['recorded_on']} on `{x['parcel_uid']}` by the "
        f"debtor, between recordings `{x['after_recording']}` ({x['after_recorded_on']}) and "
        f"`{x['before_recording']}` ({x['before_recorded_on']}); no lapse period applied"
        for x in beat.get("mortgages_between_recordings", [])
    ]
    lines += ["", "## 5. Evidence", ""] + [f"- `{x}`" for x in q["5_evidence"]]
    lines += ["", "## 6. First step: what the records do not show", ""]
    lines += [f"- {x}" for x in q["6_first_step"]]
    lines += ["", "## 7. Net", "", "| Parcel | Value | Basis | Year | Senior | Equity behind "
              "lien | Recoverable |", "|---|---|---|---|---|---|---|"]  # fmt: skip
    for m in q["7_net"]["money"]:
        lines.append(f"| {m['parcel_uid'] or '-'} | {_money(m['parcel_value'])} | "
                     f"{m['value_basis'] or ''} | {m['value_tax_year'] or ''} | "
                     f"{_money(m['senior_known'])} | {_money(m['equity_behind_lien'])} | "
                     f"{_money(m['recoverable'])} |")  # fmt: skip
    g = q["7_net"]["collect_grade"]
    lines += ["", f"Collect grade {g['grade']} ({g['label']})."]
    for st in q["7_net"].get("stack_as_of", []):
        pos, m = st.get("position") or {}, st["mortgages_open"]
        rank = f"rank {pos['rank']}" if "rank" in pos else pos.get("error", "no lien position")
        lines += ["", f"Stack on {p['as_of']} (`{st['parcel_uid']}`, rule below): "
                  f"value {_money(st['value'])} {st.get('value_basis') or ''} (tax year "
                  f"{st['value_tax_year'] or 'none loaded'}); "
                  f"{len(m['refs'])} mortgages open, {_money(m['principal_known'])} stated; "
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
    lines.append(f"- Parcels owned by the debtor's name: {alt['owned_parcels_by_name']}")
    lines += [
        f"- Business role: {x.get('name') or x.get('ref') or x}" for x in alt["business_roles"]
    ]
    roll = alt["asset_rollup"]
    lines += ["", f"Assets by obligor name ({roll['basis']}): {roll['owned_count']} parcels, "
              f"{_money(roll['owned_value_known'])} value known, "
              f"{_money(roll['owned_equity_known'])} equity known "
              f"({roll['owned_equity_unknown']} parcels equity unknown)."]  # fmt: skip
    lines += _checked_line(roll)
    lines += [
        f"- Deed `{t['deed']}` {t['recorded_on']} ({t['days_after_judgment']} days after), "
        f"{t['parcel_uid'] or 'no parcel'}: equity at transfer "
        f"{_money(t['equity_at_transfer'])}"
        for t in roll["transferred_after_judgment"]
    ]
    lines += ["", "## File note", "", "- Holder:", "- Obligors:", "- Collateral and priority:",
              "- Open explanations (from 6):", "- Next request:", ""]  # fmt: skip
    return "\n".join(lines)


def write(p: dict[str, Any], out: Path = OUT) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", p["judgment_ref"])
    if p["as_of"] != _today().isoformat():
        stem += f"_{p['as_of']}"
    (out / f"{stem}.json").write_text(json.dumps(p, indent=1, default=str))
    md = out / f"{stem}.md"
    md.write_text(markdown(p))
    return md


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    from equity.search_index import DEFAULT_DB, connect

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("ref", help="a judgment_ref from the judgments table")
    ap.add_argument("--as-of", type=date.fromisoformat, help="YYYY-MM-DD (default today)")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    p = package(connect(args.db, read_only=True), args.ref, args.as_of)
    if p is None:
        print(f"{args.ref}: no such judgment in the index", file=sys.stderr)
        return 1
    print(write(p, args.out))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
