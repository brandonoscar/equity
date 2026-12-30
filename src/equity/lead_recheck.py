"""Pre-offer recheck of one lead: what the index holds now that is dated on or after the day
the lead was exported or first logged. Exact rules, no AI, no scores.

    uv run python -m equity.watch recheck <claim_uid | lead_id> [--since YYYY-MM-DD] [--json]

The lead is a claim of a match run (claims.parquet under data/derived/<run>/: its debtor
parties and auto-matched parcels, as equity.watch auto_entries reads them) or a lead_id of the
search index's leads table (its debtor records, owner records and parcels). `since` is the
earliest of: the first leads or intake export (data/derived/<run>/exports/*_<date>.csv) that
lists the claim, and the first contact-log line for it (data/derived/contact_log.jsonl);
`--since` overrides it, and a lead with neither needs it.

Every record of the lead's debtors and parcels dated on or after `since` is listed by group,
each with its ref:

  transfer      deeds (and transfer-on-death deeds, land contracts) naming a debtor or
                recorded against a parcel
  release       releases recorded since, and releases pointing at the claim or a debtor's
                document (instrument_refs)
  satisfaction  satisfactions pointing at them (satisfies_judgment), and docket entries a
                court's docket_events table reads as satisfied
  bankruptcy    bankruptcy petitions, discharges, dismissals, conversions and events of the
                debtors' own cases and of the cases the matcher name-matched to them
                (m_bankruptcy_flags: a name match, never a confirmed filing)
  judgment      judgments entered
  lien          mortgages, deeds of trust and debt documents (equity.search DEBT_TYPES, HOA
                liens, notices of default) recorded since
  ucc           UCC filings (config/watch.yaml)
  sale          forced-sale list rows and tax-sale stages (config/watch.yaml), notices of sale
  surplus       surplus-funds list rows
  value         a parcel value valid from on or after `since`, or a current value for a tax
                year from since's year on, with the value before it
  owner         an owner first observed on or after `since`, or an owner record superseded since
  tax           tax delinquency listings observed since
  case          cases filed or closed since; docket entries read as a motion or order to vacate
  docket        other classified docket entries
  other         every other document

Each line says what it does to the records already held (`effect`): "adds" a new record,
"changes" one we have, or "both" (a release is a new document that ends an older one).

Under the list comes one line per source behind the answer: "checked through DATE", or "not
checked since DATE" when the source was last read before `since` (equity.source_dates). When no
source has been read since then, the answer says that it cannot tell, never that nothing changed.

Only dates are compared: a record dated before `since` but loaded later is not listed (the
watch alerts report those as they arrive). Government payee records carry no payment date in
the index and are not listed. No deadline alerts: those wait on the owner's approved rules
(config/rules.yaml, config/sol.yaml).
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity import source_dates, watch
from equity.search import DEBT_TYPES, _in, _rows
from equity.search_index import DEFAULT_DB, connect, not_restricted_refs

GROUPS = ("transfer", "release", "satisfaction", "bankruptcy", "judgment", "lien", "ucc",
          "sale", "surplus", "value", "owner", "tax", "case", "docket", "other")  # fmt: skip
TRANSFERS = frozenset({"DEED", "TRANSFER_ON_DEATH_DEED", "LAND_CONTRACT"})
RELEASES = frozenset({"RELEASE", "PARTIAL_RELEASE", "LIEN_RELEASE_BOND"})
LIENS = frozenset({"MORTGAGE", "DEED_OF_TRUST", "HOA_LIEN", "NOTICE_OF_DEFAULT", *DEBT_TYPES})
SALES = frozenset({"NOTICE_OF_SALE", "TRUSTEE_REPORT"})
RELEASE_REFS = ("releases", "partial_release", "satisfies_judgment")
NO_DEADLINES = ("no deadline alerts: they wait on the owner's approved rules "
                "(config/rules.yaml, config/sol.yaml)")  # fmt: skip
# What a line does to what we hold. A document or a listing is a new record unless said otherwise.
ADDS, CHANGES, BOTH = "adds", "changes", "both"
NOTHING_NEW = "Nothing dated on or after that day in the sources checked since."
NOT_KNOWN = "Not known: no source behind this lead has been read since that day."
_DATED = re.compile(r"_(\d{4}-\d{2}-\d{2})")


def doc_group(doc_type: str | None, source_id: str, k: watch.Kinds) -> str:
    kind = k.of(source_id)
    if kind in ("sale", "surplus"):
        return kind
    t = doc_type or ""
    if t in k.ucc_doc_types:
        return "ucc"
    for group, types in (("transfer", TRANSFERS), ("release", RELEASES), ("lien", LIENS),
                         ("sale", SALES)):  # fmt: skip
        if t in types:
            return group
    return "other"


# -- the lead and its date ----------------------------------------------------------------------


def _claim_header(path: Path) -> str | None:
    """The column of a CSV export that holds the claim id: claim_uid (leads), or the intake
    template's header for that field."""
    with path.open(newline="") as f:
        head = next(csv.reader(f), [])
    if "claim_uid" in head:
        return "claim_uid"
    from equity.lead_export import load_template

    try:
        cols = load_template()
    except (OSError, ValueError):
        return None
    name = next((str(c["header"]) for c in cols if c.get("field") == "claim_uid"), None)
    return name if name in head else None


def exported_on(derived: Path, target: str) -> list[tuple[date, str]]:
    """(date, file) of every export under data/derived/<run>/exports/ that lists the claim."""
    out = []
    for path in sorted(derived.glob("*/exports/*.csv")):
        m = _DATED.search(path.stem)
        col = _claim_header(path) if m else None
        if m is None or col is None:
            continue
        with path.open(newline="") as f:
            if any(r.get(col) == target for r in csv.DictReader(f)):
                out.append((date.fromisoformat(m.group(1)), path.as_posix()))
    return out


def since_for(derived: Path, contact_log: Path, target: str) -> tuple[date | None, list[str]]:
    """The earliest export or contact-log date of the target, and what it rests on."""
    from equity.lead_export import read_log

    seen = [(d, f"exported in {f}") for d, f in exported_on(derived, target)]
    seen += [(datetime.fromisoformat(r["at"]).date(), f"contact logged {r['at']} ({r['channel']})")
             for r in read_log(contact_log) if str(r.get("claim_uid")) == target]  # fmt: skip
    if not seen:
        return None, []
    first = min(d for d, _w in seen)
    return first, [w for d, w in sorted(seen) if d == first]


def subjects(con: duckdb.DuckDBPyConnection, target: str, derived: Path) -> dict[str, Any] | None:
    """The records and parcels to recheck: a claim of a match run first, else a lead id."""
    claim = watch.resolve_claims(derived, [target]).get(target)
    if claim is not None:
        refs = watch.party_refs(con, claim)
        return {"kind": "claim", "run": claim["run"], "debtor_refs": refs, "owner_refs": [],
                "parcels": claim["parcels"], "claim_uids": [target]}  # fmt: skip
    if not target.isdigit():
        return None
    hide = not_restricted_refs("debtor_refs")
    sql = f"SELECT debtor_refs, owner_refs, parcel_uids FROM leads WHERE lead_id = ?{hide}"  # noqa: S608
    rows = _rows(con, sql, [int(target)])
    if not rows:
        return None
    r = rows[0]
    return {"kind": "lead", "debtor_refs": list(r["debtor_refs"] or []),
            "owner_refs": list(r["owner_refs"] or []), "parcels": list(r["parcel_uids"] or []),
            "claim_uids": []}  # fmt: skip


# -- what changed --------------------------------------------------------------------------------


def _pairs(refs: Iterable[str]) -> set[tuple[str, str]]:
    return {(s, p) for s, _, p in (r.partition(":") for r in refs)}


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = ?",
                      [table]).fetchone()  # fmt: skip
    return bool(row and row[0])


def _on(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def changes(
    con: duckdb.DuckDBPyConnection, subj: Mapping[str, Any], since: date,
    k: watch.Kinds | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """Every record of the lead dated on or after `since`: {group, on, text, ref}, in GROUPS
    order, then by date and ref."""
    k = k or watch.load_kinds()
    debtors = _pairs(subj["debtor_refs"])
    parcels = sorted({str(p) for p in subj["parcels"]} | {
        str(r[0]) for r in con.execute(
            f"SELECT DISTINCT parcel_uid FROM owners WHERE party_id IN "  # noqa: S608
            f"{_in(p for _s, p in _pairs(subj['owner_refs']))}").fetchall()})  # fmt: skip
    pids = {p for _s, p in debtors}
    out: dict[str, dict[str, Any]] = {}

    def add(
        group: str, on: Any, text: str, ref: str, key: str | None = None,
        shown: str | None = None, effect: str = ADDS,
    ) -> None:  # fmt: skip
        """Keep a record dated on or after `since` (`key` dedupes a document listed twice)."""
        d = _on(on)
        if d is not None and d >= since:
            out[key or f"{group}|{ref}|{text}"] = {
                "group": group,
                "on": shown or d.isoformat(),
                "text": text,
                "ref": ref,
                "effect": effect,
            }

    # documents naming a debtor or recorded against a parcel
    docs: dict[tuple[str, str], dict[str, Any]] = {}
    for r in _rows(con, f"""
        SELECT ip.source_id, ip.party_id, ip.role, i.instrument_uid, i.doc_type, i.doc_type_raw,
               i.recorded_on, i.amount
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(pids)}""", []):  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) in debtors:
            docs[(r["source_id"], r["instrument_uid"])] = {
                **r,
                "via": f"{r['role']}: {r['source_id']}:{r['party_id']}",
            }
    for r in _rows(con, f"""
        SELECT x.parcel_uid, i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw,
               i.recorded_on, i.amount
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid IN {_in(parcels)}""", []):  # noqa: S608  # fmt: skip
        docs.setdefault((r["source_id"], r["instrument_uid"]),
                        {**r, "via": f"against {r['parcel_uid']}"})  # fmt: skip
    for (src, uid), r in sorted(docs.items()):
        raw = r["doc_type_raw"] or r["doc_type"]
        kind = raw if raw == r["doc_type"] else f"{raw} ({r['doc_type']})"
        add(doc_group(r["doc_type"], src, k), r["recorded_on"],
            f"{k.label(src)}{kind} recorded "
            f"{r['recorded_on']}{watch._money(r['amount'])}, {r['via']}", f"{src}:{uid}",
            key=f"doc:{src}:{uid}")  # fmt: skip
    targets = {uid for _s, uid in docs} | set(subj["claim_uids"])
    for r in _rows(con, f"""
        SELECT r.source_id, r.from_uid, r.to_uid, r.ref_type, i.doc_type, i.recorded_on
        FROM instrument_refs r LEFT JOIN instruments i
          ON i.source_id = r.source_id AND i.instrument_uid = r.from_uid
        WHERE r.to_uid IN {_in(targets)} AND r.ref_type IN {_in(RELEASE_REFS)}""", []):  # noqa: S608  # fmt: skip
        group = "satisfaction" if r["ref_type"] == "satisfies_judgment" else "release"
        add(group, r["recorded_on"], f"{r['doc_type'] or 'document'} recorded {r['recorded_on']} "
            f"{r['ref_type']} {r['source_id']}:{r['to_uid']}", f"{r['source_id']}:{r['from_uid']}",
            key=f"doc:{r['source_id']}:{r['from_uid']}", effect=BOTH)  # fmt: skip

    # cases: the debtors' own, the claim's judgment's, and matcher bankruptcy name matches
    cases: dict[tuple[str, str], str] = {}
    for r in _rows(con, f"""
        SELECT source_id, party_id, case_uid, role FROM case_parties
        WHERE party_id IN {_in(pids)}""", []):  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) in debtors:
            cases[(r["source_id"], r["case_uid"])] = (
                f"{r['role']}: {r['source_id']}:{r['party_id']}")  # fmt: skip
    for src, case in con.execute(f"""
        SELECT source_id, case_uid FROM judgment_terms
        WHERE judgment_uid IN {_in(subj['claim_uids'])}""").fetchall():  # noqa: S608  # fmt: skip
        cases.setdefault((str(src), str(case)), "the claim's judgment")
    bk_cases: dict[str, str] = {}
    for case, court, decision in con.execute(f"""
        SELECT DISTINCT case_uid, court_id, decision FROM m_bankruptcy_flags
        WHERE debtor_party_id IN {_in(pids)}""").fetchall():  # noqa: S608  # fmt: skip
        bk_cases[str(case)] = f"matcher name match ({decision}, court {court})"
    uids = {c for _s, c in cases} | set(bk_cases)
    for r in _rows(con, f"""
        SELECT source_id, case_uid, case_number, filed_on, closed_on, status FROM cases
        WHERE case_uid IN {_in(uids)}""", []):  # noqa: S608  # fmt: skip
        how = cases.get((r["source_id"], r["case_uid"])) or bk_cases.get(r["case_uid"])
        if how is None:
            continue
        ref = f"{r['source_id']}:{r['case_uid']}"
        add("case", r["filed_on"], f"case {r['case_number']} filed {r['filed_on']} ({how})", ref)
        add("case", r["closed_on"], f"case {r['case_number']} closed {r['closed_on']}"
            + (f" ({r['status']})" if r["status"] else ""), ref, effect=CHANGES)  # fmt: skip
    for r in _rows(con, f"""
        SELECT source_id, case_uid, entered_on, principal, judgment_type FROM judgments
        WHERE case_uid IN {_in(c for _s, c in cases)}""", []):  # noqa: S608  # fmt: skip
        if (r["source_id"], r["case_uid"]) in cases:
            add("judgment", r["entered_on"], f"judgment entered {r['entered_on']}"
                + (f" ({r['judgment_type']})" if r["judgment_type"] else "")
                + watch._money(r["principal"]), f"{r['source_id']}:{r['case_uid']}",
                effect=CHANGES)  # fmt: skip
    for r in _rows(con, f"""
        SELECT source_id, case_uid, chapter, petition_on, discharge_on, dismissed_on, converted_on
        FROM bankruptcies WHERE case_uid IN {_in(uids)}""", []):  # noqa: S608  # fmt: skip
        how = cases.get((r["source_id"], r["case_uid"])) or bk_cases.get(r["case_uid"])
        if how is None:
            continue
        ref = f"{r['source_id']}:{r['case_uid']}"
        ch = f"chapter {r['chapter']} " if r["chapter"] else ""
        for what in ("petition", "discharge", "dismissed", "converted"):
            on = r[f"{what}_on"]
            add("bankruptcy", on, f"bankruptcy {ch}{what} {on} ({how})", ref,
                effect=ADDS if what == "petition" else CHANGES)  # fmt: skip
    for r in _rows(con, f"""
        SELECT source_id, case_uid, event, event_date, chapter_to FROM bankruptcy_events
        WHERE case_uid IN {_in(uids)}""", []):  # noqa: S608  # fmt: skip
        how = cases.get((r["source_id"], r["case_uid"])) or bk_cases.get(r["case_uid"])
        if how is not None:
            add("bankruptcy", r["event_date"], f"bankruptcy event {r['event']} {r['event_date']}"
                + (f" (to chapter {r['chapter_to']})" if r["chapter_to"] else "")
                + f" ({how})", f"{r['source_id']}:{r['case_uid']}", effect=CHANGES)  # fmt: skip
    if _has(con, "docket_events"):
        for r in _rows(con, f"""
            SELECT source_id, case_uid, entry_no, entry_date, family, event FROM docket_events
            WHERE case_uid IN {_in(c for _s, c in cases)}""", []):  # noqa: S608  # fmt: skip
            if (r["source_id"], r["case_uid"]) not in cases:
                continue
            group = ("satisfaction" if "satisf" in str(r["event"]) else
                     "case" if r["family"] == "vacate" else "docket")  # fmt: skip
            add(group, r["entry_date"], f"docket entry {r['entry_no']} {r['entry_date']}: "
                f"{r['family']} {r['event']}", f"{r['source_id']}:{r['case_uid']}",
                effect=ADDS if group == "docket" else BOTH)  # fmt: skip

    # parcels: owners, values, tax listings and tax-sale stages
    if parcels:
        _parcel_changes(con, parcels, add)
    order = {g: i for i, g in enumerate(GROUPS)}
    return sorted(out.values(), key=lambda c: (order[c["group"]], c["on"], c["ref"], c["text"]))


def _parcel_changes(con: duckdb.DuckDBPyConnection, parcels: list[str], add: Any) -> None:
    names: dict[tuple[str, str], str] = {}
    first: dict[tuple[str, str, str], date] = {}
    current: set[tuple[str, str, str]] = set()
    for src, pid, parcel, seen, gone in con.execute(f"""
        SELECT source_id, party_id, parcel_uid, observed_on, NULL::TIMESTAMPTZ FROM owners
        WHERE parcel_uid IN {_in(parcels)}
        UNION ALL
        SELECT source_id, party_id, parcel_uid, observed_on, superseded_at FROM owner_history
        WHERE parcel_uid IN {_in(parcels)}""").fetchall():  # noqa: S608  # fmt: skip
        key = (str(src), str(pid), str(parcel))
        if gone is None:
            current.add(key)
        if seen is not None:
            first[key] = min(first.get(key, seen), seen)
    pids = {k[1] for k in first} | {k[1] for k in current}
    for src, pid, raw in con.execute(
        f"SELECT source_id, party_id, raw_name FROM names WHERE party_id IN {_in(pids)}"  # noqa: S608
    ).fetchall():  # fmt: skip
        names[(str(src), str(pid))] = str(raw)
    for key, seen in sorted(first.items()):
        if key in current:
            add("owner", seen, f"{names.get(key[:2], key[1])} first observed as owner of "
                f"{key[2]} on {seen}", f"{key[0]}:{key[1]}")  # fmt: skip
    for src, pid, parcel, gone in con.execute(f"""
        SELECT source_id, party_id, parcel_uid, max(superseded_at) FROM owner_history
        WHERE parcel_uid IN {_in(parcels)} AND superseded_at IS NOT NULL
        GROUP BY ALL""").fetchall():  # noqa: S608  # fmt: skip
        key = (str(src), str(pid), str(parcel))
        if key not in current:
            add("owner", gone, f"{names.get(key[:2], key[1])} no longer listed as owner of "
                f"{parcel} (record superseded {_on(gone)})", f"{src}:{pid}",
                effect=CHANGES)  # fmt: skip

    def money(a: Any, b: Any) -> str:
        parts = [f"appraised ${float(a):,.0f}" if a is not None else "",
                 f"assessed ${float(b):,.0f}" if b is not None else ""]  # fmt: skip
        return " / ".join(x for x in parts if x) or "no value stated"

    hist: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in _rows(con, f"""
        SELECT source_id, parcel_uid, tax_year, appraised_total, assessed_value, valid_from
        FROM value_history WHERE parcel_uid IN {_in(parcels)}
        ORDER BY source_id, parcel_uid, valid_from NULLS FIRST, tax_year""", []):  # noqa: S608  # fmt: skip
        hist.setdefault((r["source_id"], r["parcel_uid"]), []).append(r)
    for (src, parcel), rows in sorted(hist.items()):
        for before, r in zip([None, *rows], rows, strict=False):
            was = (f"; before: tax year {before['tax_year']} "
                   f"{money(before['appraised_total'], before['assessed_value'])}"
                   if before else "")  # fmt: skip
            add("value", r["valid_from"], f"value of {parcel}, tax year {r['tax_year']}: "
                f"{money(r['appraised_total'], r['assessed_value'])} (valid from "
                f"{r['valid_from']}, later superseded){was}", f"{src}:{parcel}",
                effect=CHANGES if before else ADDS)  # fmt: skip
    for r in _rows(con, f"""
        SELECT source_id, parcel_uid, tax_year, appraised_total, assessed_value
        FROM parcel_values WHERE parcel_uid IN {_in(parcels)}""", []):  # noqa: S608  # fmt: skip
        prior = [h for h in hist.get((r["source_id"], r["parcel_uid"]), [])
                 if h["tax_year"] is not None and r["tax_year"] is not None
                 and h["tax_year"] < r["tax_year"]]  # fmt: skip
        was = (f"; before: tax year {prior[-1]['tax_year']} "
               f"{money(prior[-1]['appraised_total'], prior[-1]['assessed_value'])}"
               if prior else "; no earlier value in the index")  # fmt: skip
        if r["tax_year"] is not None:  # compared by year: the current row carries no date
            year = f"tax year {r['tax_year']}"
            add("value", date(int(r["tax_year"]), 12, 31),
                f"current value of {r['parcel_uid']}, {year}: "
                f"{money(r['appraised_total'], r['assessed_value'])}{was}",
                f"{r['source_id']}:{r['parcel_uid']}", shown=year,
                effect=CHANGES if prior else ADDS)  # fmt: skip
    for r in _rows(con, f"""
        SELECT source_id, parcel_uid, certificate_no, status_raw, observed_on
        FROM tax_delinquencies WHERE parcel_uid IN {_in(parcels)}""", []):  # noqa: S608  # fmt: skip
        add("tax", r["observed_on"], f"tax delinquency listing {r['status_raw']} on "
            f"{r['parcel_uid']} (observed {r['observed_on']})",
            f"{r['source_id']}:{r['certificate_no']}")  # fmt: skip
    for r in _rows(con, f"""
        SELECT source_id, parcel_uid, record_key, event, event_date, amount FROM tax_sale_events
        WHERE parcel_uid IN {_in(parcels)}""", []):  # noqa: S608  # fmt: skip
        add(
            "sale",
            r["event_date"],
            f"tax sale {r['event']} {r['event_date']} on "
            f"{r['parcel_uid']}{watch._money(r['amount'])}",
            f"{r['source_id']}:{r['record_key']}",
        )


def recheck(
    con: duckdb.DuckDBPyConnection, target: str, derived: Path = watch.DERIVED,
    contact_log: Path = watch.CONTACT_LOG, since: date | None = None,
    today: date | None = None, kinds: watch.Kinds | None = None,
    read: source_dates.StateReader | None = None,
) -> dict[str, Any]:  # fmt: skip
    """The recheck of one claim or lead (module doc). Raises LookupError when the target is
    neither a run's claim nor a lead id, and ValueError when no date can be found for it."""
    subj = subjects(con, target, derived)
    if subj is None:
        raise LookupError(f"{target}: not a claim of any run under {derived} nor a lead_id")
    basis = ["--since"] if since is not None else []
    if since is None:
        since, basis = since_for(derived, contact_log, target)
    if since is None:
        raise ValueError(f"{target}: not in any export or the contact log; pass --since")
    found = changes(con, subj, since, kinds)
    sources, missing = source_dates.behind(
        con, [*subj["debtor_refs"], *subj["owner_refs"]], subj["parcels"])  # fmt: skip
    rows = source_dates.checked(con, sources, since, read or source_dates.reader())
    counts = {g: sum(c["group"] == g for c in found) for g in GROUPS}
    return {"target": target, **subj, "since": since.isoformat(), "since_basis": basis,
            "as_of": (today or datetime.now(UTC).date()).isoformat(),
            "counts": {g: n for g, n in counts.items() if n}, "changes": found,
            "checked": any(c.covers for c in rows),
            "sources": source_dates.summary(rows, missing, since),
            "notes": [NO_DEADLINES, "dates only: a record dated before since but loaded "
                      "later is not listed; government payee records carry no date"]}  # fmt: skip


def render(r: Mapping[str, Any]) -> str:
    lines = [f"# Recheck {r['kind']} {r['target']} as of {r['as_of']}", "",
             f"since {r['since']} ({'; '.join(r['since_basis'])})",
             f"debtor records: {', '.join(r['debtor_refs']) or 'none'}",
             f"parcels: {', '.join(r['parcels']) or 'none'}", ""]  # fmt: skip
    if not r["changes"]:
        lines += [NOTHING_NEW if r["checked"] else NOT_KNOWN, ""]
    for g in GROUPS:
        rows = [c for c in r["changes"] if c["group"] == g]
        if rows:
            lines.append(f"## {g} ({len(rows)})")
            lines += [
                f"- {c['on']} {c['text']} [{c['ref']}] ({watch.EFFECT_TEXT[c['effect']]})"
                for c in rows
            ]
            lines.append("")
    lines += ["## sources behind this answer", *(f"- {s}" for s in r["sources"]), ""]
    lines += [f"note: {n}" for n in r["notes"]]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(prog="equity.watch recheck",
                                 description="what changed on one lead since it was exported "
                                 "or first logged")  # fmt: skip
    ap.add_argument("target", help="a claim_uid of a match run, or a lead_id")
    ap.add_argument("--since", type=date.fromisoformat, help="YYYY-MM-DD (default: the first "
                    "export or contact-log date)")  # fmt: skip
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--derived", type=Path, default=watch.DERIVED)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    con = connect(args.db, read_only=True)
    try:
        out = recheck(con, args.target, args.derived, args.derived / "contact_log.jsonl",
                      args.since, read=source_dates.stored_reader())  # fmt: skip
    except (LookupError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        con.close()
    print(json.dumps(out, indent=1, default=str) if args.json else render(out))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
