"""Export what the search index holds on a party or a lead as FollowTheMoney entities (FtM:
https://followthemoney.tech, the MIT-licensed data model of OpenAleph, OpenSanctions and
OCCRP's tools), one JSON object per line, so the evidence can be loaded into OpenAleph or any
FtM tool and cross-referenced there. Deterministic: it relabels index rows, it adds nothing.

    uv run python -m equity.ftm --ref <source_id:party_id> [--out data/derived/ftm/x.ftm.json]
    uv run python -m equity.ftm --lead <lead_id>

Mapping (FtM schema: our rows):
  Person / Company / LegalEntity  a party (party_kind person / org / unknown); Company also for
                                  a registered business
  Address                         the party's address and each parcel's situs
  RealEstate                      a parcel (registrationNumber = parcel_uid, amount = latest
                                  value, its tax year in the description)
  Ownership                       owner record -> parcel (date = the snapshot's observed_on)
  Debt                            a debt document (debtor, creditor parties, amount, date =
                                  recording date, recordId = instrument_uid)
  CourtCase / CourtCaseParty      a case and the party's role in it
  Directorship                    a business role (director -> organization, role = title)
Every entity carries `publisher` = the source_id it came from. Ids are deterministic
("eq-" + a hash of the record's key; a party's from its ref alone), so two exports of one
record merge in FtM tools.

The library itself is not a dependency (it pulls in an LGPL package): entities are plain
{"id", "schema", "properties": {name: [values]}} objects, the format FtM tools read.

Exports name people: files go under data/derived/ftm/ (git-ignored), suppressed names
(equity.suppression) are refused, restricted debt kinds are never exported (search.show
leaves them out), and each file is recorded in the action log (counts only).

Creditors on a debt (--creditors) need a scan of instrument_parties by document, which the
index keeps sorted by party: seconds when the file is cached, minutes cold on the national
index. Off by default; a Debt then names its debtor only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import duckdb

from equity.search import (
    DEBT_TYPES,
    _in,
    _rows,
    show,
    show_parcel,
    suppressed,
    suppression_keys,
)
from equity.search_index import DEFAULT_DB, connect, not_restricted_refs, restricted_ref

OUT = Path("data") / "derived" / "ftm"
KIND_SCHEMA = {"person": "Person", "org": "Company", "business": "Company"}


def eid(*key: object) -> str:
    """A deterministic FtM entity id for a record key."""
    return "eq-" + hashlib.sha1("|".join(str(k) for k in key).encode()).hexdigest()[:20]  # noqa: S324


class Builder:
    """Collects entities by id (the same record from two paths is one entity)."""

    def __init__(self) -> None:
        self.entities: dict[str, dict[str, Any]] = {}

    def add(self, schema: str, key: tuple[object, ...], id_key: tuple[object, ...] | None = None,
            **props: object) -> str:  # fmt: skip
        i = eid(*(id_key or (schema, *key)))
        e = self.entities.setdefault(i, {"id": i, "schema": schema, "properties": {}})
        for name, value in props.items():
            values = value if isinstance(value, list | tuple) else [value]
            have = e["properties"].setdefault(name, [])
            for v in values:
                if v is not None and v != "" and str(v) not in have:
                    have.append(str(v))
            if not have:
                del e["properties"][name]
        return i

    def address(self, text: str | None, publisher: str) -> str | None:
        if not text:
            return None
        return self.add("Address", (text,), full=text, publisher=publisher)


def _party(b: Builder, ref: str, name: str, kind: str | None, address: str | None) -> str:
    src = ref.partition(":")[0]
    addr = b.address(address, src)
    return b.add(KIND_SCHEMA.get(kind or "", "LegalEntity"), (ref,), id_key=("party", ref),
                 name=name, notes=f"equity ref {ref}",
                 publisher=src, address=address, addressEntity=addr)  # fmt: skip


def _creditors(con: duckdb.DuckDBPyConnection, src: str, uids: Iterable[str]
               ) -> dict[str, list[dict[str, Any]]]:  # fmt: skip
    """The other parties on these documents (creditor, plaintiff...), by instrument_uid. Two
    keyed lookups: a join against names would hash all of it (search.show_parcel)."""
    uids = sorted(set(uids))
    if not uids:
        return {}
    rows = _rows(con, f"""
        SELECT instrument_uid, party_id, role FROM instrument_parties
        WHERE source_id = ? AND instrument_uid IN {_in(uids)}
          AND role NOT IN ('debtor', 'borrower', 'grantor')""", [src])  # noqa: S608  # fmt: skip
    pids = {r["party_id"] for r in rows}
    names = {r["party_id"]: r for r in _rows(con, f"""
        SELECT party_id, raw_name, party_kind FROM names
        WHERE party_id IN {_in(pids)} AND source_id = ?""", [src])} if pids else {}  # noqa: S608  # fmt: skip
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        n = names.get(r["party_id"])
        if n is not None:
            out.setdefault(r["instrument_uid"], []).append({**r, **n})
    return out


def party_entities(b: Builder, con: duckdb.DuckDBPyConnection, ref: str,
                   creditors: bool = False) -> str | None:  # fmt: skip
    """One party and everything the index links to it (search.show). The party's entity id,
    or None when there is no such party (or it is a restricted record)."""
    e = show(con, ref)
    if e is None:
        return None
    src = ref.partition(":")[0]
    me = _party(b, ref, e.raw_name, e.party_kind, e.address)
    for p in e.parcels:
        _parcel(b, p["parcel_uid"], src, p)
        b.add("Ownership", (ref, p["parcel_uid"], src), owner=me,
              asset=eid("RealEstate", p["parcel_uid"]), date=p.get("observed_on"),
              role="owner of record", publisher=src)  # fmt: skip
    debts = [d for d in e.documents if d["doc_type"] in DEBT_TYPES]
    others = _creditors(con, src, (d["instrument_uid"] for d in debts)) if creditors else {}
    for d in debts:
        holders = [_party(b, f"{src}:{c['party_id']}", c["raw_name"], c["party_kind"], None)
                   for c in others.get(d["instrument_uid"], [])
                   if c["role"] in ("creditor", "plaintiff", "grantee", "lender")]  # fmt: skip
        b.add("Debt", (src, d["instrument_uid"]), debtor=me, creditor=holders,
              amount=d["amount"], currency="USD" if d["amount"] is not None else None,
              date=d["recorded_on"], recordId=d["instrument_uid"], publisher=src,
              summary=d["doc_type_raw"] or d["doc_type"],
              description=f"{d['doc_type']}; recorded against "
                          + (", ".join(d["parcels"]) if d["parcels"] else "no parcel"))  # fmt: skip
    for c in e.cases:
        case = b.add("CourtCase", (src, c["case_uid"]), name=c["case_number"],
                     caseNumber=c["case_number"], court=c["court_id"], fileDate=c["filed_on"],
                     closeDate=c["closed_on"], status=c["status"], category=c["nature_of_suit"],
                     publisher=src)  # fmt: skip
        b.add("CourtCaseParty", (ref, src, c["case_uid"]), party=me, case=case, role=c["role"],
              publisher=src)  # fmt: skip
        if c.get("judgment_on"):
            b.add("Debt", (src, c["case_uid"], "judgment"), debtor=me,
                  amount=c.get("judgment_principal"),
                  currency="USD" if c.get("judgment_principal") is not None else None,
                  date=c["judgment_on"], recordId=c["case_uid"], publisher=src,
                  summary="court judgment", proof=case)  # fmt: skip
    for r in e.businesses:
        org = b.add("Company", (src, "business", r["sos_id"]), name=r["name"],
                    registrationNumber=r["sos_id"], legalForm=r["org_form"], status=r["status"],
                    publisher=src)  # fmt: skip
        b.add("Directorship", (ref, src, r["sos_id"], r["role"]), director=me, organization=org,
              role=r["title"] or r["role"], publisher=src)  # fmt: skip
    return me


def _parcel(b: Builder, uid: str, src: str, rec: dict[str, Any]) -> str:
    situs = ", ".join(str(x) for x in (rec.get("situs_line1"), rec.get("situs_city"),
                                         rec.get("situs_zip")) if x)  # fmt: skip
    value = rec.get("appraised_total") or rec.get("assessed_value")
    basis = "appraised" if rec.get("appraised_total") else "assessed" if value else None
    return b.add("RealEstate", (uid,), name=situs or uid, registrationNumber=uid, amount=value,
                 currency="USD" if value is not None else None, address=situs,
                 addressEntity=b.address(situs, src), landType=rec.get("land_use_desc"),
                 description=f"{basis} value, tax year {rec.get('tax_year')}" if basis else None,
                 publisher=src)  # fmt: skip


def lead_entities(b: Builder, con: duckdb.DuckDBPyConnection, lead_id: int,
                  creditors: bool = False) -> list[str]:  # fmt: skip
    """Every debtor and owner record of a lead (leads table), and each owned parcel with the
    documents recorded against it. The party entity ids."""
    hide = not_restricted_refs("debtor_refs")
    rows = _rows(con, f"SELECT * FROM leads WHERE lead_id = ?{hide}", [lead_id])  # noqa: S608
    if not rows:
        return []
    lead = rows[0]
    ids = [i for r in [*lead["debtor_refs"], *lead["owner_refs"]]
           if (i := party_entities(b, con, r, creditors)) is not None]  # fmt: skip
    for uid in lead["parcel_uids"] or []:
        for rec in show_parcel(con, uid):
            _parcel(b, uid, rec["source_id"], rec)
    return ids


def write(entities: dict[str, dict[str, Any]], out: Path, subject: str,
          suppression_dir: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """Write the entities as FtM JSON lines unless a person or company in them is on a
    suppression list; record the export in the action log."""
    from equity.security import log_action

    keys = suppression_keys(suppression_dir)
    named = [n for e in entities.values() if e["schema"] in ("Person", "Company", "LegalEntity")
             for n in e["properties"].get("name", [])]  # fmt: skip
    listed = sum(suppressed(n, keys) for n in named)
    if listed:
        log_action("ftm_export", out, 0, listed, True, "internal_review")
        return {"written": 0, "suppressed": listed, "file": None}
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as fh:
        for e in sorted(entities.values(), key=lambda e: (e["schema"], e["id"])):
            fh.write(json.dumps(e, sort_keys=True) + "\n")
    log_action("ftm_export", out, len(entities), 0, keys is not None, "internal_review")
    return {"written": len(entities), "suppressed": 0, "file": str(out), "subject": subject}


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--ref", help="source_id:party_id")
    g.add_argument("--lead", type=int, help="lead_id from the leads table")
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--creditors", action="store_true", help="name each debt's creditor (slow)")
    args = ap.parse_args(argv)
    con = connect(args.db, read_only=True)
    b = Builder()
    if args.ref:
        if restricted_ref(args.ref) or party_entities(b, con, args.ref, args.creditors) is None:
            print(f"no party {args.ref}", file=sys.stderr)
            return 1
        subject = args.ref
    else:
        if not lead_entities(b, con, args.lead, args.creditors):
            print(f"no lead {args.lead}", file=sys.stderr)
            return 1
        subject = f"lead {args.lead}"
    name = (args.ref or f"lead-{args.lead}").replace(":", "_").replace("/", "_")
    print(json.dumps(write(b.entities, args.out or OUT / f"{name}.ftm.json", subject)))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
