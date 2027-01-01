"""Plant the same seven cases in every match run's own sources and run the matcher with that
run's real settings (equity.matching.resolve STATES): its first debt list with its debt types
and debts-only trimming, its first owner list, parcel_on_lien and its parcel links.

The cases (pseudonyms only, street lines end in TEST ST):

  true_match   TESTOWNER ALPHA owes a debt at the address where TESTOWNER ALPHA owns a parcel
  namesake     TESTOWNER BRAVO owes at one address; a TESTOWNER BRAVO owns a parcel elsewhere,
               in another ZIP
  released     TESTOWNER CHARLIE's debt has a recorded release
  vacated      TESTOWNER DELTA's debt has a recorded vacation of the judgment
  parcel_on_lien  (runs with parcel_on_lien) TESTOWNER ECHO's debt names the parcel, and ECHO's
               mailing address differs from the debt's
  old_parcel   (runs with parcel_on_lien that read parcel links) TESTOWNER HOTEL's debt names
               the parcel's old number; a renumbering link leads to the current one
  joint        TESTOWNER FOXTROT and TESTOWNER GOLF own one parcel; GOLF owes, at the mailing
               address
  creditor     the debt's debtor is the creditor itself (CITY OF TESTVILLE), which owns a parcel
               at the same address

outcomes() reads what the run made of each case from its matches and debtor_summary.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

from equity.matching import resolve

CASES = ("true_match", "namesake", "released", "vacated", "parcel_on_lien", "old_parcel", "joint",
         "creditor")  # fmt: skip
DEBT_DOC_TYPES = ("JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "TAX_LIEN_STATE", "TAX_LIEN_FEDERAL",
                  "STATUTORY_LIEN", "LIS_PENDENS")  # fmt: skip


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json")
    tmp.write_text("\n".join(json.dumps(r) for r in rows))
    with duckdb.connect() as con:
        con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [str(tmp)])
        con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT PARQUET)")
    tmp.unlink()


def debt_list(run: str) -> tuple[str, str]:
    """The run's first own debt list (else the first national one, for runs with none) and a
    debt type it is read for."""
    spec = resolve.STATES[run]
    national = set(resolve.FEDERAL_DEBTS)
    debtors = [s for s in spec["debtors"] if s not in national] or list(resolve.FEDERAL_DEBTS)
    source = debtors[0]
    types = spec.get("debtor_doc_types")
    if isinstance(types, dict) and types.get(source):
        allowed = list(types[source])
    elif isinstance(types, list) and types:
        allowed = list(types)
    else:
        allowed = list(DEBT_DOC_TYPES)
    pick = next((t for t in DEBT_DOC_TYPES if t in allowed), allowed[0])
    return source, pick


def plant(run: str, lake: Path) -> dict[str, Any]:
    """Write the seven cases into the run's sources under `lake`; returns what was planted."""
    spec = resolve.STATES[run]
    debts, doc_type = debt_list(run)
    owners = spec["owners"][0]
    links = (spec.get("links") or [None])[0]
    fips = (resolve.state_fips(resolve.run_state(run)) or "99") + "999"
    pol = bool(spec.get("parcel_on_lien"))

    d_addr, o_addr, d_party, o_party, inst, ip, refs, lots, snap, parcels = ([] for _ in range(10))

    def debt(case: str, name: str, kind: str, line1: str, zip5: str, amount: float) -> str:
        uid = f"{case}-debt"
        d_addr.append(
            {
                "address_id": f"{case}-da",
                "line1": line1,
                "city": "TESTVILLE",
                "state": run[:2],
                "zip5": zip5,
            }
        )
        d_party.append(
            {
                "party_id": f"{case}-d",
                "raw_name": name,
                "party_kind": kind,
                "org_name_norm": name if kind == "org" else None,
                "address_id": f"{case}-da",
            }
        )
        inst.append(
            {
                "instrument_uid": uid,
                "source_id": debts,
                "doc_type": doc_type,
                "doc_type_raw": doc_type,
                "recorded_on": "2024-03-01",
                "principal_amount": amount,
                "jurisdiction": fips,
            }
        )
        ip.append({"instrument_uid": uid, "party_id": f"{case}-d", "role": "debtor"})
        ip.append({"instrument_uid": uid, "party_id": f"{case}-c", "role": "creditor"})
        d_party.append(
            {
                "party_id": f"{case}-c",
                "raw_name": "TESTCREDITOR BANK",
                "party_kind": "org",
                "org_name_norm": "TESTCREDITOR BANK",
                "address_id": None,
            }
        )
        return uid

    def owner(
        case: str, name: str, kind: str, line1: str, zip5: str, parcel: str, n: int = 0
    ) -> None:
        o_addr.append(
            {
                "address_id": f"{case}-oa{n}",
                "line1": line1,
                "city": "TESTVILLE",
                "state": run[:2],
                "zip5": zip5,
            }
        )
        o_party.append(
            {
                "party_id": f"{case}-o{n}",
                "raw_name": name,
                "party_kind": kind,
                "org_name_norm": name if kind == "org" else None,
                "address_id": f"{case}-oa{n}",
            }
        )
        snap.append({"parcel_uid": parcel, "party_id": f"{case}-o{n}"})
        if not any(p["parcel_uid"] == parcel for p in parcels):
            parcels.append({"parcel_uid": parcel, "situs_address_id": f"{case}-oa{n}"})

    def release(case: str, uid: str, raw: str) -> None:
        inst.append(
            {
                "instrument_uid": f"{case}-rel",
                "source_id": debts,
                "doc_type": "RELEASE",
                "doc_type_raw": raw,
                "recorded_on": "2025-01-15",
                "principal_amount": None,
                "jurisdiction": fips,
            }
        )
        refs.append({"from_uid": f"{case}-rel", "to_uid": uid, "ref_type": "releases"})

    debt("true_match", "TESTOWNER ALPHA", "person", "101 TEST ST", "00101", 5000.0)
    owner("true_match", "TESTOWNER ALPHA", "person", "101 TEST ST", "00101", f"{fips}-T101")
    debt("namesake", "TESTOWNER BRAVO", "person", "202 TEST ST", "00202", 6000.0)
    owner("namesake", "TESTOWNER BRAVO", "person", "909 TEST ST", "00909", f"{fips}-T202")
    uid = debt("released", "TESTOWNER CHARLIE", "person", "303 TEST ST", "00303", 7000.0)
    owner("released", "TESTOWNER CHARLIE", "person", "303 TEST ST", "00303", f"{fips}-T303")
    release("released", uid, "RELEASE OF JUDGMENT")
    uid = debt("vacated", "TESTOWNER DELTA", "person", "404 TEST ST", "00404", 8000.0)
    owner("vacated", "TESTOWNER DELTA", "person", "404 TEST ST", "00404", f"{fips}-T404")
    release("vacated", uid, "VACATION OF JUDGMENT")
    planted = {
        "run": run,
        "debts": debts,
        "doc_type": doc_type,
        "owners": owners,
        "links": links,
        "parcel_on_lien": pol,
        "cases": list(CASES),
    }
    if pol:
        uid = debt("parcel_on_lien", "TESTOWNER ECHO", "person", "505 TEST ST", "00505", 9000.0)
        owner("parcel_on_lien", "TESTOWNER ECHO", "person", "555 TEST ST", "00555", f"{fips}-T505")
        lots.append({"instrument_uid": uid, "parcel_uid": f"{fips}-T505"})
    if pol and links:
        uid = debt("old_parcel", "TESTOWNER HOTEL", "person", "808 TEST ST", "00808", 12000.0)
        owner("old_parcel", "TESTOWNER HOTEL", "person", "888 TEST ST", "00888", f"{fips}-T808")
        lots.append({"instrument_uid": uid, "parcel_uid": f"{fips}-T808OLD"})
        _write(
            lake / links / "parcel_link" / "0.parquet",
            [
                {
                    "from_parcel_uid": f"{fips}-T808OLD",
                    "to_parcel_uid": f"{fips}-T808",
                    "link_type": "renumbered_to",
                }
            ],
        )
    planted["cases"] = [
        c
        for c in CASES
        if (c != "parcel_on_lien" or pol) and (c != "old_parcel" or (pol and links))
    ]
    debt("joint", "TESTOWNER GOLF", "person", "606 TEST ST", "00606", 10000.0)
    owner("joint", "TESTOWNER FOXTROT", "person", "606 TEST ST", "00606", f"{fips}-T606", 0)
    owner("joint", "TESTOWNER GOLF", "person", "606 TEST ST", "00606", f"{fips}-T606", 1)
    debt("creditor", "CITY OF TESTVILLE", "org", "707 TEST ST", "00707", 11000.0)
    owner("creditor", "CITY OF TESTVILLE", "org", "707 TEST ST", "00707", f"{fips}-T707")

    d, o = lake / debts, lake / owners
    _write(d / "address" / "0.parquet", d_addr)
    _write(d / "party" / "0.parquet", d_party)
    _write(d / "instrument" / "0.parquet", inst)
    _write(d / "instrument_party" / "0.parquet", ip)
    _write(d / "instrument_ref" / "0.parquet", refs)
    if lots:
        _write(d / "instrument_parcel" / "0.parquet", lots)
    _write(o / "address" / "0.parquet", o_addr)
    _write(o / "party" / "0.parquet", o_party)
    _write(o / "owner_snapshot" / "0.parquet", snap)
    _write(o / "parcel" / "0.parquet", parcels)
    _write(
        o / "parcel_assessment" / "0.parquet",
        [
            {
                "parcel_uid": p["parcel_uid"],
                "tax_year": 2025,
                "appraised_total": 150000.0,
                "assessed_value": None,
            }
            for p in parcels
        ],
    )
    planted["fips"] = fips
    return planted


def run_match(run: str, lake: Path, out: Path) -> dict[str, object]:
    """The matcher as `python -m equity.matching.resolve --state RUN` calls it."""
    from equity.matching.debts_only import trimmed_lake

    spec = resolve.STATES[run]
    with trimmed_lake(lake, resolve.debts_only(run), out) as lk:
        return resolve.run(
            lk, out, [*spec["debtors"], *resolve.FEDERAL_DEBTS], spec["owners"],
            spec.get("mortgages"), spec.get("links"), bool(spec.get("street_town")),
            bool(spec.get("parcel_on_lien")), spec.get("courts"), spec.get("writs"),
            [*(spec.get("registries") or []), *resolve.optional_registries(run)],
            spec.get("debtor_doc_types"), resolve.bankruptcy_sources(run), spec.get("deeds"),
            [*(spec.get("deeds") or []), *(spec.get("record_owners") or []),
             *(spec.get("mortgages") or [])],
            resolve.state_fips(resolve.run_state(run)), None)  # fmt: skip


def outcomes(out: Path, planted: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Per case: the decision and rule of its best match (auto before review), the parcel, and
    the debtor's open amount."""
    con = duckdb.connect()
    m = (out / "matches.parquet").as_posix()
    s = (out / "debtor_summary.parquet").as_posix()
    got: dict[str, dict[str, Any]] = {}
    for case in planted["cases"]:
        debtor = f"{case}-d"
        rows = con.execute(
            f"SELECT decision, rule_id, parcel_uid, owner_party_id FROM '{m}' "
            "WHERE debtor_party_id = ? ORDER BY decision = 'auto' DESC, rule_id",
            [debtor],
        ).fetchall()
        open_amount = con.execute(
            f"SELECT open_amount FROM '{s}' WHERE debtor_party_id = ?",
            [debtor],
        ).fetchall()
        best = rows[0] if rows else (None, None, None, None)
        got[case] = {
            "decision": best[0],
            "rule": best[1],
            "parcel": best[2].split("-", 1)[1] if best[2] else None,
            "owner": best[3],
            "open_amount": open_amount[0][0] if open_amount else None,
        }
    return got
