"""Title report on one parcel from the search index: what the loaded records show, cited by
ref, with what they cannot show listed as gaps. Exact rules, no AI, no opinion words.

    uv run python -m equity.title_report 39049-010-1                 # as of today
    uv run python -m equity.title_report 39049-010-1 --as-of 2024-03-01   # e.g. a petition date

Sections (each from an existing deterministic query):
  parcel       each source's record: situs, latest value (appraised or assessed, tax year),
               homestead (equity.search.show_parcel)
  vesting      owners of record now, and on --as-of: the snapshot owners in force then and
               the grantees of the last deed recorded by then (search.owners_as_of); by each
               source's deed chain (equity.chain_of_title): the holders on --as-of, the
               holders with an open period, and the sole-owner windows
  chain        every DEED recorded against the parcel, oldest first, grantors and grantees
               as printed, the deed subtype its recorder's code table names; each grantee's
               holding runs from its deed to the next deed; and the chain facts (gap, repeat
               conveyance, co-owner change, owner unknown, no deed loaded)
  encumbrances the lien stack (equity.forensic.priority_stack): mortgages, debts and land
               contracts (vendor and vendee named) recorded against the parcel, whether a
               recorded release points at each, its assignments, and who the deed chain vests
               the parcel in on its recording date
  judgments    per holder in the chain (and owner of record): judgments against a record with
               the holder's exact name_key in the parcel's state, dated during, before or after
               the holding. Name only: a lead, never a finding that the holder is the debtor
  tax          tax delinquency listings
  gaps         what the loaded data cannot show for this parcel (no deed source, no value,
               documents past the last load, ...)

A document recorded outside the loaded sources and periods does not appear: the report is
of the index, not of the county's records. Output: data/derived/title_reports/<parcel>.json
and .md (git-ignored: a report names real owners).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from equity import chain_of_title
from equity.forensic import _judgments, _same_name, priority_stack
from equity.search import _doc_table, _in, _rows, names_by_party, owners_as_of, show_parcel
from equity.search_index import DEFAULT_DB, connect

OUT = Path("data/derived/title_reports")


def _today() -> date:
    return datetime.now(UTC).date()


def _chain(con: duckdb.DuckDBPyConnection, uid: str) -> list[dict[str, Any]]:
    deeds = _rows(con, """
        SELECT i.source_id, i.instrument_uid, i.doc_type_raw, i.recorded_on, i.consideration
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid = ? AND i.doc_type = 'DEED'
        ORDER BY i.recorded_on NULLS LAST, i.instrument_uid""", [uid])  # fmt: skip
    if not deeds:
        return []
    roles = _rows(con, f"""
        SELECT source_id, instrument_uid, party_id, role FROM {_doc_table(con)}
        WHERE role IN ('grantor', 'grantee')
          AND instrument_uid IN {_in(d["instrument_uid"] for d in deeds)}""", [])  # noqa: S608  # fmt: skip
    who = names_by_party(con, {(r["source_id"], r["party_id"]) for r in roles})
    for n, d in enumerate(deeds):
        key = (d["source_id"], d["instrument_uid"])
        for role in ("grantor", "grantee"):
            d[role + "s"] = sorted({who[(r["source_id"], r["party_id"])] for r in roles
                                    if (r["source_id"], r["instrument_uid"]) == key
                                    and r["role"] == role
                                    and (r["source_id"], r["party_id"]) in who})  # fmt: skip
        d["ref"] = f"{d['source_id']}:{d['instrument_uid']}"
        d["held_from"] = d["recorded_on"]
        d["held_to"] = deeds[n + 1]["recorded_on"] if n + 1 < len(deeds) else None
    return deeds


def _period(on: date, start: date | None, end: date | None) -> str:
    """Where a date falls against a holding: before, during, after; when the holding's start
    (or both ends) is not in the records, says so instead of guessing."""
    if start is None and end is None:
        return "holding dates unknown"
    if end is not None and on >= end:
        return "after"
    if start is None:
        return "before the holding ended (start unknown)"
    return "before" if on < start else "during"


def _holder_judgments(
    con: duckdb.DuckDBPyConnection, holders: list[dict[str, Any]], state: str | None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not state:
        return out
    for h in holders:
        row = con.execute("SELECT name_key(?)", [h["name"]]).fetchone()
        key = str(row[0]) if row and row[0] else ""
        if len(key.split()) < 2:  # a one-word name says nothing (matcher: surname only)
            continue
        for ref, on in _judgments(con, _same_name(con, key, state)):
            out.append({"holder": h["name"], "via": h["via"], "judgment_ref": ref,
                        "dated": on, "period": _period(on, h["from"], h["to"]),
                        "basis": "same name_key in the state (lead, not identity)"})  # fmt: skip
    return sorted(out, key=lambda r: (r["holder"], r["dated"], r["judgment_ref"]))


def report(
    con: duckdb.DuckDBPyConnection, parcel: str, as_of: date | None = None
) -> dict[str, Any] | None:
    """The title report of a parcel (module docstring), or None when the index has no such
    parcel."""
    records = show_parcel(con, parcel, as_of)
    if not records:
        return None
    uid = str(records[0]["parcel_uid"])
    st = con.execute("SELECT state FROM sources WHERE source_id = ?",
                     [records[0]["source_id"]]).fetchone()  # fmt: skip
    state = str(st[0]) if st and st[0] else None
    today = as_of or _today()
    chain = _chain(con, uid)
    periods = chain_of_title.periods(con, [uid])
    subtype = {p["opened_by"]: p["deed_subtype"] for p in periods or []}
    for d in chain:
        d["deed_subtype"] = subtype.get(d["instrument_uid"])
    owners = [o for r in records for o in r.get("owners", [])]
    holders = [{"name": n, "via": d["ref"], "from": d["held_from"], "to": d["held_to"]}
               for d in chain for n in d["grantees"]]  # fmt: skip
    # The first deed's grantors held until it (their own deed in is not loaded).
    if chain:
        holders += [{"name": n, "via": chain[0]["ref"], "from": None,
                     "to": chain[0]["recorded_on"]} for n in chain[0]["grantors"]]  # fmt: skip
    holders += [{"name": o["raw_name"], "via": o["ref"], "from": None, "to": None}
                for o in owners if o.get("raw_name")]  # fmt: skip
    summary = chain_of_title.summary(periods, chain_of_title.chain_facts(con, [uid]))
    stack = priority_stack(con, uid)
    for e in stack.get("encumbrances", []):
        on = e.get("recorded_on")
        # who the deed chain vests the parcel in on the lien's recording date (a deed recorded
        # the same day counts as in force: the index has no time of day)
        e["vesting_at_recording"] = (None if periods is None or on is None
                                     else chain_of_title.owners_on(periods, on))  # fmt: skip
    tax = [t for r in records for t in r.get("tax_delinquency", [])]
    gaps = []
    if periods is None:
        gaps.append("the index has no deed chain (ownership_periods, built by compact): "
                    "vesting by deed and the chain facts are not shown")  # fmt: skip
    elif chain and not periods:
        gaps.append("the loaded deeds name no grantee: the chain names no holder")
    if not chain:
        gaps.append("no deed recorded against this parcel is loaded: the chain is empty and "
                    "earlier owners are unknown")  # fmt: skip
    if not any(r.get("appraised_total") or r.get("assessed_value") for r in records):
        gaps.append("no parcel value is loaded")
    if not stack.get("encumbrances"):
        gaps.append("no mortgage or debt recorded against this parcel is loaded (a lien "
                    "indexed by name only, without a parcel id, is not tied to it)")  # fmt: skip
    if not state:
        gaps.append("the parcel's source has no state: judgments by name were not searched")
    gaps.append("documents recorded after each source's last load, and in sources not "
                "loaded, are not in this report")  # fmt: skip
    return {
        "parcel_uid": uid,
        "as_of": today.isoformat(),
        "parcel": [
            {
                k: r.get(k)
                for k in (
                    "source_id",
                    "parid_raw",
                    "situs_line1",
                    "situs_city",
                    "situs_zip",
                    "land_use_desc",
                    "tax_year",
                    "appraised_total",
                    "assessed_value",
                    "homestead",
                )
            }
            for r in records
        ],
        "vesting": {
            "owners_of_record": owners,
            "on_as_of": owners_as_of(con, {uid}, today).get(uid, {}),
            "chain_on_as_of": [] if periods is None else chain_of_title.owners_on(periods, today),
            "chain_open": summary["open"],
            "sole_owner_windows": summary["sole_owner_windows"],
        },
        "chain": chain,
        "chain_facts": summary["facts"],
        "encumbrances": stack.get("encumbrances", []),
        "judgments_by_holder": _holder_judgments(con, holders, state),
        "tax_delinquency": tax,
        "gaps": gaps,
    }


def _money(v: Any) -> str:
    return "" if v is None else f"${float(v):,.0f}"


def _held(h: dict[str, Any]) -> str:
    """One holding by the deed chain: name, dates, the opening deed and its subtype."""
    extra = ", ".join(x for x in (h.get("deed_subtype"), h.get("tenancy")) if x)
    return (
        f"{h['raw_name']} (`{h['ref']}`) from {h['valid_from']} to "
        f"{h['valid_to'] or 'no later deed loaded'}, by `{h['opened_by']}`"
        + (f" ({extra})" if extra else "")
    )


def markdown(r: dict[str, Any]) -> str:
    """The report as Markdown: one table per section, every row with its ref."""
    lines = [f"# Title report: {r['parcel_uid']}", "", f"As of {r['as_of']}. Records in the "
             "index only; see Gaps.", "", "## Parcel", "",
             "| Source | Situs | Value | Tax year | Homestead |",
             "|---|---|---|---|---|"]  # fmt: skip
    for p in r["parcel"]:
        basis = "appraised" if p.get("appraised_total") else "assessed"
        value = _money(p.get("appraised_total") or p.get("assessed_value"))
        lines.append(f"| {p['source_id']} | {p.get('situs_line1') or ''} "
                     f"{p.get('situs_city') or ''} | {value} {basis if value else ''} | "
                     f"{p.get('tax_year') or ''} | {p.get('homestead')} |")  # fmt: skip
    lines += ["", "## Vesting", ""]
    for o in r["vesting"]["owners_of_record"]:
        lines.append(f"- {o['raw_name']} (`{o['ref']}`, observed {o['observed_on']})")
    last = r["vesting"]["on_as_of"].get("last_deed")
    if last:
        lines.append(f"- Last deed by {r['as_of']}: `{last['instrument_uid']}` "
                     f"({last['recorded_on']}) to "
                     f"{', '.join(last.get('grantees') or [])}")  # fmt: skip
    for h in r["vesting"].get("chain_on_as_of", []):
        lines.append(f"- By the deed chain on {r['as_of']}: {_held(h)}")
    windows = r["vesting"].get("sole_owner_windows", [])
    if windows:
        lines += ["", "Sole-owner windows (one grantee name on the deed):", ""]
        lines += [f"- {_held(w)}" for w in windows]
    lines += ["", "## Chain of title", "",
              "| Recorded | Deed | Subtype | Grantors | Grantees | Price |",
              "|---|---|---|---|---|---|"]  # fmt: skip
    for d in r["chain"]:
        lines.append(f"| {d['recorded_on']} | `{d['ref']}` {d.get('doc_type_raw') or ''} | "
                     f"{d.get('deed_subtype') or ''} | {'; '.join(d['grantors'])} | "
                     f"{'; '.join(d['grantees'])} | "
                     f"{_money(d.get('consideration'))} |")  # fmt: skip
    if r.get("chain_facts"):
        lines += ["", "Chain facts (docs/definitions.md):", ""]
        for f in r["chain_facts"]:
            shown = next((f[k] for k in ("value_bool", "value_num", "value_text")
                          if f[k] is not None), None)  # fmt: skip
            cites = ", ".join(f"`{c}`" for c in f["citations"])
            lines.append(f"- {f['fact']}: {shown} ({cites})")
    lines += ["", "## Encumbrances", "", "| Recorded | Document | Type | Amount | Release | "
              "Assignments | Vested in (deed chain) |",
              "|---|---|---|---|---|---|---|"]  # fmt: skip
    for e in r["encumbrances"]:
        assigned = "; ".join(f"{a['instrument_uid']} to {', '.join(a['assignees']) or 'none'}"
                             for a in e.get("assignments", []))  # fmt: skip
        vested = e.get("vesting_at_recording")
        held = (
            "not shown"
            if vested is None
            else (
                "; ".join(f"{h['raw_name']} (`{h['opened_by']}`)" for h in vested)
                or "none in the loaded deeds"
            )
        )
        kind = e["doc_type"]
        if e.get("kind") == "land_contract":  # vendor and vendee as the index names them
            kind += (
                f" (vendor: {'; '.join(e.get('secured_party') or []) or 'not named'}; "
                f"vendee: {'; '.join(e.get('debtor_side') or []) or 'not named'})"
            )
        lines.append(f"| {e['recorded_on']} | `{e['source_id']}:{e['instrument_uid']}` | "
                     f"{kind} | {_money(e.get('amount'))} | "
                     f"{'found' if e['released'] else 'none found'} | {assigned} | "
                     f"{held} |")  # fmt: skip
    lines += ["", "## Judgments against holders' names (leads)", "",
              "| Holder | Judgment | Dated | Period of holding |", "|---|---|---|---|"]  # fmt: skip
    for j in r["judgments_by_holder"]:
        lines.append(f"| {j['holder']} | `{j['judgment_ref']}` | {j['dated']} | {j['period']} |")
    lines += ["", "## Tax delinquency", ""]
    lines += [f"- {t.get('source_id')}: {t.get('certificate_no') or ''} "
              f"{t.get('status_raw') or ''} (observed {t.get('observed_on')})"
              for t in r["tax_delinquency"]] or ["- none listed"]  # fmt: skip
    lines += ["", "## Gaps", ""] + [f"- {g}" for g in r["gaps"]]
    return "\n".join(lines) + "\n"


def write(r: dict[str, Any], out: Path = OUT) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    stem = r["parcel_uid"] + ("" if r["as_of"] == _today().isoformat() else f"_{r['as_of']}")
    (out / f"{stem}.json").write_text(json.dumps(r, indent=1, default=str))
    md = out / f"{stem}.md"
    md.write_text(markdown(r))
    return md


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("parcel")
    ap.add_argument("--as-of", type=date.fromisoformat, help="YYYY-MM-DD (default today)")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    r = report(connect(args.db, read_only=True), args.parcel, args.as_of)
    if r is None:
        print(f"{args.parcel}: not in the index", file=sys.stderr)
        return 1
    print(write(r, args.out))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
