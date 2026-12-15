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
  3 against_whom    every obligor on the record, with the identity grade of the parcel match
  4 what_defeats    release or satisfaction, vacatur, the enforcement clock, bankruptcy,
                    homestead, transfers after the debt, death, the action gate
  5 evidence        every ref the package cites
  6 first_step      what the loaded records do not show: each is a record to pull or a
                    question to resolve before acting (not advice)
  7 net             parcel value (basis, tax year), senior debt, equity behind the lien, the
                    DRAFT collect grade
  8 alternatives    other judgments against the same debtor record, other parcels by the
                    debtor's name, business roles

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
from equity.search import _doc_table, _has, _rows, judgments_from, names_by_party, show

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


def package(
    con: duckdb.DuckDBPyConnection,
    ref: str,
    as_of: date | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any] | None:
    """The claim package of a judgment_ref (module docstring), or None when the judgments
    table has no such judgment. Raises LookupError without the table."""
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
    creditor_roles = ("creditor", "plaintiff", "petitioner")
    obligors = [p for p in parties if p["role"] not in creditor_roles]
    homestead = sheet["state_law"]["homestead"]
    property_ = sheet["property"]

    refs = {ref} | {p["ref"] for p in parties} | {d["ref"] for d in pointing}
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

    questions = {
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
        },
    }
    return {"package_version": PACKAGE_VERSION, "as_of": as_of.isoformat(),
            "judgment_ref": ref, "questions": questions}  # fmt: skip


def _money(v: Any) -> str:
    return "unknown" if v is None else f"${float(v):,.0f}"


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
    lines += [f"- {o['name'] or '?'} ({o['role']}, `{o['ref']}`)" for o in whom["obligors"]]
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
        f"- Bankruptcy: matcher {b['matcher']}, same-name cases {b['same_name_bankruptcies']}",
        f"- Homestead on the parcel {h['on_parcel']}, owner-occupied {h['owner_occupied_any']}",
        f"- Deeds after the debt {beat['deeds_after_debt']} (last {beat['last_deed_on']});"
        f" deceased flag {beat['deceased_flag']}; action gate {beat['gate_eligible']}",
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
