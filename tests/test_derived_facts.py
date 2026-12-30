"""Derived facts of a match run (equity.matching.derived_facts) and the saved searches over
them (equity.rules.searches), on a tiny synthetic lake with exact expected rows."""

from __future__ import annotations

import datetime as dt
import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import owner_dates
from equity.matching import derived_facts
from equity.matching.resolve import run
from equity.rules import searches

from .test_resolve import _addr, _write

AS_OF = date(2021, 6, 30)  # the latest record date in the lake below (deed k4)
MAIN = "12 MAIN ST"


def _days(a: str, b: str | date) -> float:
    """Days from a to b."""
    end = b if isinstance(b, date) else date.fromisoformat(b)
    return float((end - date.fromisoformat(a)).days)


def _party(pid: str, name: str, kind: str = "person", org: str | None = None,
           addr: str | None = None) -> dict[str, Any]:  # fmt: skip
    return {"party_id": pid, "raw_name": name, "party_kind": kind, "org_name_norm": org,
            "address_id": addr}  # fmt: skip


def _inst(uid: str, source: str, doc_type: str, on: str, *, amount: float | None = None,
          price: float | None = None, county: str = "36061",
          maturity: str | None = None) -> dict[str, Any]:  # fmt: skip
    return {"instrument_uid": uid, "source_id": source, "doc_type": doc_type, "recorded_on": on,
            "principal_amount": amount, "consideration": price, "jurisdiction": county,
            "maturity_date": maturity}  # fmt: skip


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    """JOHN A SMITH owes a state tax lien (i1) and a federal court judgment (j1, case c1),
    owns three parcels on the roll at his mailing address, conveys 36061-2 to a company he
    manages (k1) and bought it in 2015 (k0). ACME owes a released lien (i2). MARY JONES owes
    i3 in 36047, matches no owner and conveys 36047-9 to PETER JONES (k2)."""
    lk = tmp_path / "lake"
    d = lk / "zz.debts"
    _write(d / "address" / "0.parquet", [_addr("a1", MAIN, "10001"),
                                         _addr("a3", "1 FAR RD", "10002")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        _party("d1", "JOHN A SMITH", addr="a1"),
        _party("d2", "ACME HOLDINGS LLC", "org", "ACME HOLDINGS", "a3"),
        _party("d3", "MARY JONES", addr=None),
        _party("c9", "OLD BANK", "org", "OLD BANK")])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2, 3)]
        + [{"instrument_uid": "i1", "party_id": "c9", "role": "creditor"}],
    )
    _write(d / "instrument" / "0.parquet", [
        _inst("i1", "zz.debts", "TAX_LIEN_STATE", "2020-01-01", amount=1000.0),
        _inst("i2", "zz.debts", "TAX_LIEN_STATE", "2019-06-01", amount=500.0),
        _inst("i3", "zz.debts", "TAX_LIEN_STATE", "2020-01-01", amount=700.0, county="36047"),
        _inst("r2", "zz.debts", "RELEASE", "2021-03-01")])  # fmt: skip
    _write(d / "instrument_ref" / "0.parquet",
           [{"from_uid": "r2", "to_uid": "i2", "ref_type": "releases"}])  # fmt: skip

    c = lk / "zz.court"
    _write(c / "address" / "0.parquet", [_addr("ca1", MAIN, "10001")])
    _write(c / "party" / "0.parquet", [
        _party("cp1", "JOHN A SMITH", addr="ca1"),
        _party("cp2", "BIG LENDER INC", "org", "BIG LENDER")])  # fmt: skip
    _write(
        c / "court_case" / "0.parquet",
        [
            {
                "case_uid": "c1",
                "source_id": "zz.court",
                "court_id": "nysd",
                "case_number_norm": "1:19-cv-1",
                "filed_on": "2019-01-15",
                "jurisdiction": "36061",
            }
        ],
    )
    _write(c / "case_party" / "0.parquet", [
        {"case_uid": "c1", "party_id": "cp1", "role": "defendant"},
        {"case_uid": "c1", "party_id": "cp2", "role": "plaintiff"}])  # fmt: skip
    _write(c / "judgment" / "0.parquet", [
        {"judgment_uid": "j1", "case_uid": "c1", "source_id": "zz.court",
         "entered_on": "2020-06-01", "principal": 5000.0, "jurisdiction": "36061",
         "judgment_type": "default"}])  # fmt: skip
    _write(
        c / "judgment_event" / "0.parquet",
        [
            {"judgment_uid": "j1", "event": "satisfied", "event_date": "2021-03-15"},
            {"judgment_uid": "j1", "event": "assigned", "event_date": "2020-09-01"},
        ],
    )
    # j1 is recorded in New York County's land records (36061) only; the court loads no
    # filings for Kings (36047).
    _write(c / "judgment_lien_filing" / "0.parquet", [
        {"judgment_uid": "j1", "county_fips": "36061", "venue": "land_records",
         "filing_kind": "certified_copy", "filed_on": "2020-06-10",
         "source_id": "zz.court"}])  # fmt: skip

    o = lk / "zz.parcels"
    _write(o / "address" / "0.parquet", [_addr("m1", MAIN, "10001"),
                                         _addr("m4", "1 FAR RD", "10002")])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        _party("o1", "SMITH JOHN A", addr="m1"), _party("o1b", "SMITH JOHN A", addr="m1"),
        _party("o1c", "SMITH JOHN A & JANE B H/W", addr="m1"),
        _party("o4", "ACME HOLDINGS L.L.C.", "org", "ACME HOLDINGS", "m4"),
        _party("o5", "SMITH HOLDINGS LLC", "org", "SMITH HOLDINGS")])  # fmt: skip
    lots = [("36061-1", "o1", "210"), ("36061-2", "o1b", "210"), ("36047-3", "o1c", "411"),
            ("36061-4", "o4", "464"), ("36061-5", "o5", "220")]  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [
        {"parcel_uid": p, "party_id": who, "source_id": "zz.parcels",
         "observed_on": "2026-11-25"} for p, who, _ in lots])  # fmt: skip
    # SMITH HOLDINGS' 36061-5 sits at JOHN A SMITH's own address; so does his own 36061-1,
    # and ACME's 36061-4 sits at MAIN while its owner's mail goes to 1 FAR RD.
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": p, "situs_address_id": "m1" if p in ("36061-5", "36061-1", "36061-4")
         else None,
         "source_id": "zz.parcels", "land_use_code": code} for p, _, code in lots])  # fmt: skip
    _write(o / "parcel_assessment" / "0.parquet", [
        {"parcel_uid": "36061-1", "tax_year": 2024, "appraised_total": 1.0, "homestead": False},
        {"parcel_uid": "36061-1", "tax_year": 2025, "appraised_total": 1.0, "homestead": True},
        {"parcel_uid": "36061-1", "tax_year": 2026, "appraised_total": 1.0, "homestead": None},
        {"parcel_uid": "36061-2", "tax_year": 2025, "appraised_total": 1.0, "homestead": False},
        {"parcel_uid": "36061-5", "tax_year": 2025, "appraised_total": 1.0, "homestead": False},
    ])  # fmt: skip
    # A second owner layer: the same owner of 36061-1, a different one of 36061-2.
    o2 = lk / "zz.parcels2"
    _write(o2 / "party" / "0.parquet", [_party("q1", "JOHN A SMITH"),
                                        _party("q2", "DOE JANE")])  # fmt: skip
    _write(
        o2 / "owner_snapshot" / "0.parquet",
        [
            {
                "parcel_uid": p,
                "party_id": who,
                "source_id": "zz.parcels2",
                "observed_on": "2026-11-20",
            }
            for p, who in (("36061-1", "q1"), ("36061-2", "q2"))
        ],
    )
    _write(o2 / "parcel" / "0.parquet", [
        {"parcel_uid": p, "situs_address_id": None, "source_id": "zz.parcels2",
         "land_use_code": "999"} for p in ("36061-1", "36061-2")])  # fmt: skip

    k = lk / "zz.deeds"
    deeds = [
        ("k0", "2015-03-01", 250000.0, "36061-2"),
        ("k1", "2020-09-01", 10.0, "36061-2"),
        ("k2", "2021-02-01", None, "36047-9"),
        ("k4", "2021-06-30", 1.0, "99999-1"),
        # SMITH HOLDINGS resells 36061-2, 273 days after k1.
        ("k5", "2021-06-01", 300000.0, "36061-2"),
    ]
    _write(
        k / "instrument" / "0.parquet",
        [_inst(u, "zz.deeds", "DEED", on, price=p, county=lot[:5]) for u, on, p, lot in deeds],
    )
    _write(k / "instrument_parcel" / "0.parquet",
           [{"instrument_uid": u, "parcel_uid": lot} for u, *_, lot in deeds])  # fmt: skip
    _write(k / "address" / "0.parquet", [_addr("ga1", MAIN, "10001"),
                                         _addr("ga2", "12 Main Street", "10001")])  # fmt: skip
    _write(
        k / "party" / "0.parquet",
        [
            _party("g1", "SMITH JOHN A", addr="ga1"),
            _party("g2", "SMITH HOLDINGS LLC", "org", "SMITH HOLDINGS", "ga2"),
            _party("g3", "ROE RICHARD"),
            _party("g5", "JONES, MARY"),
            _party("g6", "JONES PETER"),
            _party("g7", "BROWN ANN"),
        ],
    )
    _write(k / "instrument_party" / "0.parquet", [
        {"instrument_uid": u, "party_id": p, "role": r} for u, p, r in (
            ("k0", "g3", "grantor"), ("k0", "g1", "grantee"),
            ("k1", "g1", "grantor"), ("k1", "g2", "grantee"),
            ("k2", "g5", "grantor"), ("k2", "g6", "grantee"),
            ("k4", "g1", "grantor"), ("k4", "g3", "grantee"),
            ("k5", "g2", "grantor"), ("k5", "g7", "grantee"))])  # fmt: skip

    s = lk / "zz.sos"
    _write(s / "business" / "0.parquet", [
        {"sos_id": "B9", "name": "Smith Holdings, LLC", "status": "Active",
         "formed_on": "2020-08-01"},
        # M0's lender, out of business (as an FDIC institution would be listed).
        {"sos_id": "FDIC:1", "name": "Old Bank", "status": "Inactive",
         "formed_on": "1950-01-01"},
        # ACME HOLDINGS (debtor d2, i2 2019-06-01) is run by PAUL KING; he runs ACME TWO (A2,
        # formed after i2) at the same address, and KING VENTURES (A3) at another one. An
        # agent shared with A4 does not count.
        {"sos_id": "A1", "name": "Acme Holdings, LLC", "status": "Active",
         "formed_on": "2010-01-01"},
        {"sos_id": "A2", "name": "Acme Two LLC", "status": "Active", "formed_on": "2019-09-01"},
        {"sos_id": "A3", "name": "King Ventures LLC", "status": "Active",
         "formed_on": "2019-10-01"},
        {"sos_id": "A4", "name": "Agent Client LLC", "status": "Active",
         "formed_on": "2019-11-01"}])  # fmt: skip
    _write(s / "address" / "0.parquet", [_addr("ha9", MAIN, "10001"),
                                         _addr("hk1", "5 OAK ST", "10003"),
                                         _addr("hk2", "9 ELM ST", "10004")])  # fmt: skip
    _write(s / "party" / "0.parquet", [
        _party("h9", "JOHN A SMITH", addr="ha9"),
        _party("hk", "PAUL KING", addr="hk1"), _party("hk2", "PAUL KING", addr="hk2"),
        _party("ag", "SAM AGENT", addr="hk1")])  # fmt: skip
    _write(s / "business_role" / "0.parquet", [
        {"sos_id": "B9", "party_id": "h9", "role": "manager", "title": "MANAGER",
         "valid_from": "2020-08-01", "valid_to": None},
        {"sos_id": "B9", "party_id": "h9", "role": "registered_agent", "title": "AGENT",
         "valid_from": "2021-01-01", "valid_to": None},
        {"sos_id": "A1", "party_id": "hk", "role": "member", "title": "MEMBER",
         "valid_from": None, "valid_to": None},
        {"sos_id": "A2", "party_id": "hk", "role": "manager", "title": "MANAGER",
         "valid_from": None, "valid_to": None},
        {"sos_id": "A3", "party_id": "hk2", "role": "manager", "title": "MANAGER",
         "valid_from": None, "valid_to": None},
        {"sos_id": "A1", "party_id": "ag", "role": "registered_agent", "title": "AGENT",
         "valid_from": None, "valid_to": None},
        {"sos_id": "A4", "party_id": "ag", "role": "registered_agent", "title": "AGENT",
         "valid_from": None, "valid_to": None}])  # fmt: skip

    r = lk / "zz.recorder"
    # M2's lender is SMITH HOLDINGS LLC, the company JOHN A SMITH manages (zz.sos B9).
    # FIRST BANK released M1 (R1) eleven days after lending again on the lot (M3); M2 has a
    # partial release (P1) and a modification (X1) recorded against it.
    morts = [("M0", "2018-01-01", "2020-01-01", "OLD BANK"),
             ("M1", "2021-01-15", "2051-01-15", "FIRST BANK"),
             ("M2", "2021-03-01", None, "SMITH HOLDINGS LLC"),
             ("M3", "2021-05-20", None, "FIRST BANK")]  # fmt: skip
    later = [("R1", "RELEASE", "2021-05-31", "M1", "releases"),
             ("P1", "PARTIAL_RELEASE", "2021-04-01", "M2", "partial_release"),
             ("X1", "MODIFICATION", "2021-04-15", "M2", "modifies")]  # fmt: skip
    _write(r / "instrument" / "0.parquet", [
        _inst(u, "zz.recorder", "MORTGAGE", on, amount=100000.0, maturity=mat)
        for u, on, mat, _ in morts]
        + [_inst(u, "zz.recorder", dt_, on) for u, dt_, on, _, _ in later])  # fmt: skip
    _write(
        r / "instrument_parcel" / "0.parquet",
        [{"instrument_uid": u, "parcel_uid": "36061-2"} for u, *_ in morts + later],
    )
    _write(r / "instrument_ref" / "0.parquet",
           [{"from_uid": u, "to_uid": m, "ref_type": t} for u, _, _, m, t in later])  # fmt: skip
    _write(r / "party" / "0.parquet", [_party(f"L{u}", bank, "org", bank.removesuffix(" LLC"))
                                       for u, _, _, bank in morts]
           + [_party("B1", "SMITH HOLDINGS LLC", "org", "SMITH HOLDINGS")])  # fmt: skip
    _write(
        r / "instrument_party" / "0.parquet",
        [{"instrument_uid": u, "party_id": f"L{u}", "role": "lender"} for u, *_ in morts]
        + [{"instrument_uid": u, "party_id": "B1", "role": "borrower"} for u, *_ in morts]
        + [{"instrument_uid": "R1", "party_id": "LM1", "role": "lender"}],
    )
    return lk


@pytest.fixture
def config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        derived_facts, "debt_kinds", lambda: {"zz.debts": "tax_lien", "zz.court": "court_judgment"}
    )
    monkeypatch.setattr(derived_facts, "classifications", lambda config_dir=None: (
        {"zz.parcels": "2[0-9]{2}"}, {"zz.deeds": "last_first"}))  # fmt: skip


def _run(lake: Path, out: Path) -> dict[str, object]:
    return run(lake, out, ["zz.debts"], ["zz.parcels", "zz.parcels2"],
               mortgage_sources=["zz.recorder"], court_sources=["zz.court"],
               registry_sources=["zz.sos"], deed_sources=["zz.deeds"])  # fmt: skip


COLS = ("fact, subject_kind, subject_id, related_kind, related_id, rule_id, value_num, "
        "value_bool, value_text, CAST(citations AS VARCHAR)")  # fmt: skip


def _facts(out: Path) -> set[tuple[Any, ...]]:
    rows = duckdb.connect().execute(
        f"SELECT {COLS} FROM '{out.as_posix()}/derived_fact.parquet'").fetchall()  # fmt: skip
    return {(*r[:-1], tuple(json.loads(r[-1]))) for r in rows}


def F(fact: str, subject: tuple[str, str], related: tuple[str, str] | None, rule: str,
      *, num: float | None = None, yes: bool | None = None, text: str | None = None,
      cites: tuple[str, ...]) -> tuple[Any, ...]:  # fmt: skip
    rk, rid = related or (None, None)
    return (fact, *subject, rk, rid, f"derived_facts.{rule}", num, yes, text, cites)


def test_every_derived_fact_row(lake: Path, tmp_path: Path, config: None) -> None:
    out = tmp_path / "out"
    result = _run(lake, out)
    deed, judg, inst = "instrument", "judgment", "instrument"
    smith = "cp1"  # JOHN A SMITH's person id: his court and lien parties merged, smallest id
    expected = {
        # Transfers: k1 (2020-09-01) by JOHN A SMITH, auto-matched to its parcel 36061-2.
        F(
            "deed_days_after_judgment",
            (deed, "k1"),
            (judg, "j1"),
            "deed_days_after_judgment.matched_parcel",
            num=_days("2020-06-01", "2020-09-01"),
            cites=("k1", "j1"),
        ),
        F(
            "deed_days_after_suit_filed",
            (deed, "k1"),
            ("case", "c1"),
            "deed_days_after_suit_filed.matched_parcel",
            num=_days("2019-01-15", "2020-09-01"),
            cites=("k1", "c1"),
        ),
        F("deed_consideration", (deed, "k1"), None, "deed_consideration", num=10.0, cites=("k1",)),
        # "12 MAIN ST" and "12 Main Street" are one street line.
        F(
            "grantee_shares_mailing_address",
            (deed, "k1"),
            None,
            "grantee_shares_mailing_address",
            yes=True,
            cites=("k1",),
        ),
        F(
            "grantor_holds_grantee_registry_role",
            (deed, "k1"),
            ("business", "B9"),
            "grantor_holds_grantee_registry_role",
            text="manager",
            cites=("k1", "B9", "h9"),
        ),
        F(
            "grantee_company_age_days",
            (deed, "k1"),
            ("business", "B9"),
            "grantee_company_age_days",
            num=_days("2020-08-01", "2020-09-01"),
            cites=("k1", "B9"),
        ),
        # The roll (observed 2026) still mails 36061-2's bill to the grantor's address.
        F(
            "grantor_still_mailing_address",
            (deed, "k1"),
            ("parcel", "36061-2"),
            "grantor_still_mailing_address",
            yes=True,
            cites=("k1", "36061-2"),
        ),
        # k2: MARY JONES (printed "JONES, MARY") in i3's county; the grantee is a JONES.
        F(
            "grantee_shares_surname",
            (deed, "k2"),
            None,
            "grantee_shares_surname",
            yes=True,
            cites=("k2",),
        ),
        # Liens.
        F(
            "lien_age_days",
            (inst, "i1"),
            None,
            "lien_age_days",
            num=_days("2020-01-01", AS_OF),
            cites=("i1",),
        ),
        F(
            "lien_age_days",
            (inst, "i2"),
            None,
            "lien_age_days",
            num=_days("2019-06-01", AS_OF),
            cites=("i2",),
        ),
        F(
            "lien_age_days",
            (inst, "i3"),
            None,
            "lien_age_days",
            num=_days("2020-01-01", AS_OF),
            cites=("i3",),
        ),
        F(
            "lien_age_days",
            (judg, "j1"),
            None,
            "lien_age_days",
            num=_days("2020-06-01", AS_OF),
            cites=("j1",),
        ),
        F(
            "lien_age_days",
            (inst, "M0"),
            None,
            "lien_age_days",
            num=_days("2018-01-01", AS_OF),
            cites=("M0",),
        ),
        F(
            "lien_age_days",
            (inst, "M1"),
            None,
            "lien_age_days",
            num=_days("2021-01-15", AS_OF),
            cites=("M1",),
        ),
        F(
            "lien_age_days",
            (inst, "M2"),
            None,
            "lien_age_days",
            num=_days("2021-03-01", AS_OF),
            cites=("M2",),
        ),
        F(
            "lien_age_days",
            (inst, "M3"),
            None,
            "lien_age_days",
            num=_days("2021-05-20", AS_OF),
            cites=("M3",),
        ),
        # Recorded against M2 without closing it: a partial release and a modification.
        F(
            "mortgage_later_instrument",
            (inst, "M2"),
            (inst, "P1"),
            "mortgage_later_instrument",
            text="partial_release",
            cites=("M2", "P1"),
        ),
        F(
            "mortgage_later_instrument",
            (inst, "M2"),
            (inst, "X1"),
            "mortgage_later_instrument",
            text="modifies",
            cites=("M2", "X1"),
        ),
        # JOHN A SMITH (same name and address as the debtor) manages SMITH HOLDINGS (B9),
        # formed 2020-08-01: after i1 (2020-01-01) and j1 (2020-06-01).
        F(
            "company_formed_after_debt",
            (inst, "i1"),
            ("business", "B9"),
            "company_formed_after_debt.debtor_officer",
            num=213.0,
            cites=("i1", "B9", "d1"),
        ),
        F(
            "company_formed_after_debt",
            (judg, "j1"),
            ("business", "B9"),
            "company_formed_after_debt.debtor_officer",
            num=61.0,
            cites=("j1", "B9", "cp1"),
        ),
        # PAUL KING runs ACME HOLDINGS (A1) and, at the same address, ACME TWO (A2), formed
        # 92 days after i2. KING VENTURES (other address) and the agent's A4 are not listed.
        F(
            "company_formed_after_debt",
            (inst, "i2"),
            ("business", "A2"),
            "company_formed_after_debt.shared_officer",
            num=92.0,
            cites=("i2", "A2", "A1"),
        ),
        # JOHN A SMITH's address is 36061-5's situs; SMITH HOLDINGS (B9, his company) owns it.
        F(
            "debtor_address_at_company_parcel",
            ("party", "d1"),
            ("parcel", "36061-5"),
            "debtor_address_at_company_parcel",
            yes=True,
            cites=("d1", "B9", "36061-5"),
        ),
        F(
            "debtor_address_at_company_parcel",
            ("party", "cp1"),
            ("parcel", "36061-5"),
            "debtor_address_at_company_parcel",
            yes=True,
            cites=("cp1", "B9", "36061-5"),
        ),
        # Latest assessment year with a homestead value: 36061-1 says yes (2025; 2026 has
        # none), 36061-2 and 36061-5 say no.
        F(
            "homestead_exemption_on_parcel",
            ("parcel", "36061-1"),
            None,
            "homestead_exemption_on_parcel",
            yes=True,
            cites=("36061-1",),
        ),
        F(
            "homestead_exemption_on_parcel",
            ("parcel", "36061-2"),
            None,
            "homestead_exemption_on_parcel",
            yes=False,
            cites=("36061-2",),
        ),
        F(
            "homestead_exemption_on_parcel",
            ("parcel", "36061-5"),
            None,
            "homestead_exemption_on_parcel",
            yes=False,
            cites=("36061-5",),
        ),
        # 36061-1's owner SMITH JOHN A has its situs (MAIN, 10001) as mailing address.
        F(
            "owner_mailing_address_is_situs",
            ("parcel", "36061-1"),
            None,
            "owner_mailing_address_is_situs",
            yes=True,
            cites=("36061-1", "o1"),
        ),
        # 36061-4 sits at MAIN, but ACME's tax bill goes to 1 FAR RD.
        F(
            "owner_mailing_address_is_situs",
            ("parcel", "36061-4"),
            None,
            "owner_mailing_address_is_situs",
            yes=False,
            cites=("36061-4", "o4"),
        ),
        # SMITH HOLDINGS, k1's grantee, grants 36061-2 on (k5) 273 days later.
        F(
            "grantee_resold_days_after",
            (deed, "k1"),
            (deed, "k5"),
            "grantee_resold_days_after",
            num=273.0,
            cites=("k1", "k5"),
        ),
        # One person runs each debtor company the registry lists people for (B9, A1).
        F(
            "company_control_people",
            ("business", "B9"),
            None,
            "company_control_people",
            num=1.0,
            cites=("B9",),
        ),
        F(
            "company_control_people",
            ("business", "A1"),
            None,
            "company_control_people",
            num=1.0,
            cites=("A1",),
        ),
        # FIRST BANK's M3 was recorded 11 days before its release of M1 (R1).
        F(
            "same_lender_mortgage_days_from_release",
            (inst, "M1"),
            (inst, "M3"),
            "same_lender_mortgage_days_from_release",
            num=-11.0,
            cites=("M1", "R1", "M3"),
        ),
        # i1's creditor of record, OLD BANK, is one registry entity, now inactive.
        F(
            "holder_registry_status",
            (inst, "i1"),
            ("business", "FDIC:1"),
            "holder_registry_status",
            text="inactive",
            cites=("i1", "c9", "FDIC:1"),
        ),
        # Lenders named by exactly one registry entity: M0's is inactive, M2's active.
        F(
            "lender_registry_status",
            (inst, "M0"),
            ("business", "FDIC:1"),
            "lender_registry_status",
            text="inactive",
            cites=("M0", "LM0", "FDIC:1"),
        ),
        F(
            "lender_registry_status",
            (inst, "M2"),
            ("business", "B9"),
            "lender_registry_status",
            text="active",
            cites=("M2", "LM2", "B9"),
        ),
        # M2's lender is the company both of JOHN A SMITH's debtor parties are linked to.
        F(
            "lender_related_to_debtor",
            (inst, "M2"),
            ("party", "d1"),
            "lender_related_to_debtor",
            text="debtor_company",
            cites=("M2", "d1", "LM2"),
        ),
        F(
            "lender_related_to_debtor",
            (inst, "M2"),
            ("party", "cp1"),
            "lender_related_to_debtor",
            text="debtor_company",
            cites=("M2", "cp1", "LM2"),
        ),
        F(
            "days_past_maturity",
            (inst, "M0"),
            None,
            "days_past_maturity",
            num=_days("2020-01-01", AS_OF),
            cites=("M0",),
        ),
        F(
            "days_past_maturity",
            (inst, "M1"),
            None,
            "days_past_maturity",
            num=_days("2051-01-15", AS_OF),
            cites=("M1",),
        ),
        F(
            "instrument_unmatched",
            (inst, "i1"),
            None,
            "instrument_unmatched",
            yes=False,
            cites=("i1",),
        ),
        F(
            "instrument_unmatched",
            (inst, "i2"),
            None,
            "instrument_unmatched",
            yes=False,
            cites=("i2",),
        ),
        F(
            "instrument_unmatched",
            (inst, "i3"),
            None,
            "instrument_unmatched",
            yes=True,
            cites=("i3",),
        ),
        # Liens and parcels: k1 conveys 36061-2 out of JOHN A SMITH, who bought it (k0) in
        # 2015, before i1 and j1; the first mortgage after k1 is M1 (M0 came before it).
        F(
            "deed_out_days_after_lien",
            (inst, "i1"),
            ("parcel", "36061-2"),
            "deed_out_days_after_lien.matched_parcel",
            num=_days("2020-01-01", "2020-09-01"),
            cites=("i1", "k1"),
        ),
        F(
            "deed_out_days_after_lien",
            (judg, "j1"),
            ("parcel", "36061-2"),
            "deed_out_days_after_lien.matched_parcel",
            num=_days("2020-06-01", "2020-09-01"),
            cites=("j1", "k1"),
        ),
        F(
            "deed_out_days_after_lien",
            (inst, "i3"),
            ("parcel", "36047-9"),
            "deed_out_days_after_lien.same_county",
            num=_days("2020-01-01", "2021-02-01"),
            cites=("i3", "k2"),
        ),
        # zz.debts has a released debt (i2): releases are loaded; i1 and i3 have none.
        F(
            "release_after_deed_out",
            (inst, "i1"),
            ("parcel", "36061-2"),
            "release_after_deed_out.matched_parcel",
            yes=False,
            cites=("i1", "k1"),
        ),
        F(
            "release_after_deed_out",
            (inst, "i3"),
            ("parcel", "36047-9"),
            "release_after_deed_out.same_county",
            yes=False,
            cites=("i3", "k2"),
        ),
        # j1 was satisfied on 2021-03-15, after k1.
        F(
            "release_after_deed_out",
            (judg, "j1"),
            ("parcel", "36061-2"),
            "release_after_deed_out.matched_parcel",
            yes=True,
            cites=("j1", "k1"),
        ),
        F(
            "new_mortgage_after_deed_out",
            (inst, "i1"),
            ("parcel", "36061-2"),
            "new_mortgage_after_deed_out.matched_parcel",
            text="FIRST BANK",
            cites=("i1", "k1", "M1"),
        ),
        F(
            "new_mortgage_after_deed_out",
            (judg, "j1"),
            ("parcel", "36061-2"),
            "new_mortgage_after_deed_out.matched_parcel",
            text="FIRST BANK",
            cites=("j1", "k1", "M1"),
        ),
        F(
            "lien_recorded_during_debtor_ownership",
            (inst, "i1"),
            ("parcel", "36061-2"),
            "lien_recorded_during_debtor_ownership.matched_parcel",
            yes=True,
            cites=("i1", "k0"),
        ),
        F(
            "lien_recorded_during_debtor_ownership",
            (judg, "j1"),
            ("parcel", "36061-2"),
            "lien_recorded_during_debtor_ownership.matched_parcel",
            yes=True,
            cites=("j1", "k0"),
        ),
        # People: JOHN A SMITH's residential parcels are 36061-1, 36061-2 (roll) and 36061-5
        # (his company's); 36047-3 is class 411. 36061-1's latest homestead value is 2025's.
        F(
            "residential_parcels_owned",
            ("entity", smith),
            None,
            "residential_parcels_owned",
            num=3.0,
            cites=("36061-1", "36061-2", "36061-5"),
        ),
        F(
            "counties_with_parcels",
            ("entity", smith),
            None,
            "counties_with_parcels",
            num=1.0,
            cites=("36061-1", "36061-2", "36061-5"),
        ),
        F(
            "homestead_exemption_parcels",
            ("entity", smith),
            None,
            "homestead_exemption_parcels",
            num=1.0,
            cites=("36061-1", "36061-2", "36061-5"),
        ),
        F(
            "residential_parcels_owned",
            ("entity", "d2"),
            None,
            "residential_parcels_owned",
            num=0.0,
            cites=("36061-4",),
        ),
        F(
            "counties_with_parcels",
            ("entity", "d2"),
            None,
            "counties_with_parcels",
            num=0.0,
            cites=("36061-4",),
        ),
        # j1 is recorded in 36061, where JOHN A SMITH's 36061-1 and 36061-2 are; for his
        # 36047-3 the court loads no Kings filings, so no row (unknown, not "no").
        F(
            "judgment_recorded_in_parcel_county",
            (judg, "j1"),
            ("parcel", "36061-1"),
            "judgment_recorded_in_parcel_county",
            yes=True,
            cites=("j1", "36061-1"),
        ),
        F(
            "judgment_recorded_in_parcel_county",
            (judg, "j1"),
            ("parcel", "36061-2"),
            "judgment_recorded_in_parcel_county",
            yes=True,
            cites=("j1", "36061-2"),
        ),
        F(
            "counties_with_judgment_recorded",
            ("entity", smith),
            None,
            "counties_with_judgment_recorded",
            num=1.0,
            cites=("j1",),
        ),
        F(
            "judgments_against",
            ("entity", smith),
            None,
            "judgments_against",
            num=1.0,
            cites=("j1",),
        ),
        F(
            "judgments_satisfied",
            ("entity", smith),
            None,
            "judgments_satisfied",
            num=1.0,
            cites=("j1",),
        ),
        # j1 was assigned before it was satisfied; no renewal is loaded.
        F(
            "judgments_assigned",
            ("entity", smith),
            None,
            "judgments_assigned",
            num=1.0,
            cites=("j1",),
        ),
        F(
            "judgments_renewed",
            ("entity", smith),
            None,
            "judgments_renewed",
            num=0.0,
            cites=("j1",),
        ),
        F(
            "days_since_last_satisfaction",
            ("entity", smith),
            None,
            "days_since_last_satisfaction",
            num=_days("2021-03-15", AS_OF),
            cites=("j1",),
        ),
        # j1 is auto-matched to three parcels; 36061-2 also has DOE JANE (zz.parcels2), 36047-3
        # also JANE B SMITH (a joint owner string).
        F(
            "co_owner_on_same_judgment",
            ("parcel", "36061-1"),
            (judg, "j1"),
            "co_owner_on_same_judgment",
            yes=True,
            cites=("36061-1", "j1"),
        ),
        F(
            "co_owner_on_same_judgment",
            ("parcel", "36061-2"),
            (judg, "j1"),
            "co_owner_on_same_judgment",
            yes=False,
            cites=("36061-2", "j1"),
        ),
        F(
            "co_owner_on_same_judgment",
            ("parcel", "36047-3"),
            (judg, "j1"),
            "co_owner_on_same_judgment",
            yes=False,
            cites=("36047-3", "j1"),
        ),
        # 36047-3's owner string says H/W: owned with a spouse, form not stated.
        F(
            "owner_tenancy",
            ("parcel", "36047-3"),
            None,
            "owner_tenancy",
            text="spouses",
            cites=("36047-3",),
        ),
        F(
            "owner_sources_disagree",
            ("parcel", "36061-1"),
            None,
            "owner_sources_disagree",
            yes=False,
            cites=("36061-1", "o1", "q1"),
        ),
        F(
            "owner_sources_disagree",
            ("parcel", "36061-2"),
            None,
            "owner_sources_disagree",
            yes=True,
            cites=("36061-2", "o1b", "q2"),
        ),
        # Parties named A JOHN SMITH in the run's sources: d1, cp1, o1, o1b, q1, g1, h9 (o1c's
        # raw name also names JANE B, so its name key differs).
        F(
            "name_frequency_in_state",
            ("party", "d1"),
            None,
            "name_frequency_in_state",
            num=7.0,
            cites=("d1",),
        ),
        F(
            "name_frequency_in_state",
            ("party", "cp1"),
            None,
            "name_frequency_in_state",
            num=7.0,
            cites=("cp1",),
        ),
        # ACME HOLDINGS: d2, o4. MARY JONES: d3 and g5 ("JONES, MARY").
        F(
            "name_frequency_in_state",
            ("party", "d2"),
            None,
            "name_frequency_in_state",
            num=2.0,
            cites=("d2",),
        ),
        F(
            "name_frequency_in_state",
            ("party", "d3"),
            None,
            "name_frequency_in_state",
            num=2.0,
            cites=("d3",),
        ),
    }
    got = _facts(out)
    assert got - expected == set()
    assert expected - got == set()
    con = duckdb.connect()
    path = f"'{out.as_posix()}/derived_fact.parquet'"
    meta = con.execute(f"SELECT count(DISTINCT row_id), count(*), min(as_of), max(as_of), "
                       f"count(DISTINCT run_id), min(rule_version) FROM {path}"
                       ).fetchone()  # fmt: skip
    assert meta == (len(expected), len(expected), AS_OF, AS_OF, 1, derived_facts.RULE_VERSION)
    run_ids = con.execute(f"SELECT DISTINCT run_id FROM {path}").fetchall()
    assert run_ids[0][0].startswith(f"derived_facts@{derived_facts.RULE_VERSION}:2021-06-30:")
    facts = result["derived_facts"]
    assert isinstance(facts, dict)
    assert facts["derived_facts_by_fact"]["lien_age_days"] == 8
    assert facts["derived_facts_true"]["instrument_unmatched"] == 1
    # A re-run on the same lake gives the same rows, ids included.
    again = tmp_path / "again"
    _run(lake, again)
    sql = "SELECT * FROM '{}' ORDER BY row_id"
    assert con.execute(sql.format(f"{out.as_posix()}/derived_fact.parquet")).fetchall() == (
        con.execute(sql.format(f"{again.as_posix()}/derived_fact.parquet")).fetchall()
    )


def test_every_value_obeys_the_schema(lake: Path, tmp_path: Path, config: None) -> None:
    from datetime import UTC, datetime

    from equity.schema.clock import fixed_clock
    from equity.schema.migrate import connect, migrate

    out = tmp_path / "out"
    _run(lake, out)
    con = connect()
    migrate(con, fixed_clock(datetime(2026, 12, 1, tzinfo=UTC)))
    con.execute(f"INSERT INTO derived_fact SELECT * FROM '{out.as_posix()}/derived_fact.parquet'")
    row = con.execute("SELECT count(*) FROM derived_fact").fetchone()
    assert row is not None and row[0] > 0


def test_facts_whose_inputs_a_run_lacks_give_no_rows(lake: Path, tmp_path: Path,
                                                     config: None) -> None:  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"])
    facts = {
        r[0]
        for r in duckdb.connect()
        .execute(f"SELECT DISTINCT fact FROM '{out.as_posix()}/derived_fact.parquet'")
        .fetchall()
    }
    assert facts == {"lien_age_days", "instrument_unmatched", "residential_parcels_owned",
                     "counties_with_parcels", "homestead_exemption_parcels",
                     "name_frequency_in_state", "owner_tenancy",
                     "homestead_exemption_on_parcel",
                     "owner_mailing_address_is_situs"}  # fmt: skip


def test_a_federal_suit_is_tied_by_county_only_where_the_united_states_sued(
    lake: Path, tmp_path: Path, config: None
) -> None:
    """The federal civil file's county is its plaintiff's, except where the United States is the
    plaintiff (form JS 44). Every suit here is in 36061, where each defendant deeded a lot
    nobody is matched to (JOHN A SMITH: k1, a lot he is matched to, which needs no county)."""
    fed, courts = "us.fjc.idb.direct.civil_judgments", "zz.courts"
    suits = {  # case: court, plaintiff, defendant
        "us": (fed, "UNITED STATES OF AMERICA", "TESTOWNER ANN B"),
        "bond": (fed, "UNITED STATES OF AMERICA", "TESTOWNER DEE E"),  # Miller Act
        "private": (fed, "TESTOWNER LENDER INC", "TESTOWNER BOB C"),
        "matched": (fed, "TESTOWNER LENDER INC", "JOHN A SMITH"),
        "county": (courts, "TESTOWNER LENDER INC", "TESTOWNER CAL D"),
    }
    for src, roles in ((fed, ("creditor", "debtor")), (courts, ("plaintiff", "defendant"))):
        cases = [c for c, suit in suits.items() if suit[0] == src]
        _write(lake / src / "address" / "0.parquet", [_addr("ca1", MAIN, "10001")])
        _write(lake / src / "party" / "0.parquet", [
            *(_party(f"{c}-0", suits[c][1], "org") for c in cases),
            *(_party(f"{c}-1", suits[c][2], addr="ca1" if c == "matched" else None)
              for c in cases)])  # fmt: skip
        _write(lake / src / "case_party" / "0.parquet", [
            {"case_uid": c, "party_id": f"{c}-{n}", "role": role}
            for c in cases for n, role in enumerate(roles)])  # fmt: skip
        _write(lake / src / "court_case" / "0.parquet", [
            {"case_uid": c, "source_id": src, "court_id": src, "case_number_norm": c,
             "filed_on": "2020-01-02", "jurisdiction": "36061",
             "nature_of_suit": "130" if c == "bond" else "190"} for c in cases])  # fmt: skip
        _write(lake / src / "judgment" / "0.parquet", [
            {"judgment_uid": f"{c}-j", "case_uid": c, "source_id": src,
             "entered_on": "2020-12-01", "principal": 5000.0, "jurisdiction": "36061",
             "judgment_type": "money"} for c in cases])  # fmt: skip
    k, sellers = lake / "zz.deeds", ["us", "bond", "private", "county"]
    _write(k / "instrument" / "1.parquet",
           [_inst(f"k-{c}", "zz.deeds", "DEED", "2021-01-02") for c in sellers])  # fmt: skip
    _write(k / "instrument_parcel" / "1.parquet",
           [{"instrument_uid": f"k-{c}", "parcel_uid": f"36061-{c}"} for c in sellers])  # fmt: skip
    _write(k / "party" / "1.parquet", [_party(f"g-{c}", suits[c][2]) for c in sellers])
    _write(k / "instrument_party" / "1.parquet",
           [{"instrument_uid": f"k-{c}", "party_id": f"g-{c}", "role": "grantor"}
            for c in sellers])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], court_sources=[fed, courts],
        deed_sources=["zz.deeds"])  # fmt: skip
    rule = "deed_days_after_suit_filed"
    assert {f for f in _facts(out) if f[0] == rule} == {
        F(rule, ("instrument", deed), ("case", case), f"{rule}.{link}",
          num=_days("2020-01-02", on), cites=(deed, case))
        for deed, on, case, link in (("k-us", "2021-01-02", "us", "same_county"),
                                     ("k-county", "2021-01-02", "county", "same_county"),
                                     ("k1", "2020-09-01", "matched", "matched_parcel"))
    }  # fmt: skip


@pytest.mark.parametrize(("as_of", "given"), [
    ("2020-08", False), ("2020-10-01", True),
    ("2020-10-01 but older in 36061", False)])  # fmt: skip
def test_an_old_owner_list_does_not_say_the_seller_still_gets_the_tax_bill(
    lake: Path, tmp_path: Path, config: None, monkeypatch: pytest.MonkeyPatch, as_of: str,
    given: bool,
) -> None:  # fmt: skip
    """The roll was read in 2026, but its own date is what counts: only a list made after k1
    (2020-09-01) can show who got the bill after it."""
    older = {"36061": "2020-08-31"} if "older" in as_of else {}
    dated = owner_dates.OwnerDate(as_of[:10], "test", dt.date(2026, 12, 28), older)
    monkeypatch.setattr(owner_dates, "load", lambda: {"zz.parcels": dated})
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], court_sources=["zz.court"],
        deed_sources=["zz.deeds"])  # fmt: skip
    rule = "grantor_still_mailing_address"
    assert ("k1" in {f[2] for f in _facts(out) if f[0] == rule}) is given


def test_obligor_class_reads_the_names_words() -> None:
    con = duckdb.connect()
    con.execute(derived_facts.ROWS_SQL)
    con.execute("CREATE TABLE debtors (party_id VARCHAR, raw_name VARCHAR, party_kind VARCHAR)")
    con.execute("""INSERT INTO debtors VALUES
        ('p1', 'CITY OF NEW YORK', 'unknown'), ('p2', 'FIRST BAPTIST CHURCH OF X', 'org'),
        ('p3', 'SMITH FAMILY FOUNDATION INC', 'org'), ('p4', 'ACME HOLDINGS LLC', 'org'),
        ('p5', 'SHIRLEY TEMPLE', 'person'), ('p6', 'TEMPLE FOUNDATION', 'org'),
        ('owner-of:x', 'TOWN OF Y', 'org')""")
    con.execute(derived_facts.obligor_sql(derived_facts.obligor_classes()))
    got = con.execute("SELECT subject_id, value_text FROM df_rows ORDER BY 1").fetchall()
    # A person is never classed; the first class in config order wins (religious before
    # nonprofit); an owner placeholder is not a debtor of record.
    assert got == [("p1", "public"), ("p2", "religious"), ("p3", "nonprofit"),
                   ("p6", "religious")]  # fmt: skip


def test_surnames_follow_the_sources_name_order(tmp_path: Path) -> None:
    con = duckdb.connect()
    stop = ", ".join(f"'{w}'" for w in derived_facts.STOP)
    con.execute(derived_facts.SURNAME_MACRO.format(stop=stop))
    rows = [("SMITH JOHN A", "last_first", "SMITH"), ("JOHN A SMITH JR", "first_last", "SMITH"),
            ("DE LA CRUZ, MARIA", "first_last", "DELACRUZ"), ("O'BRIEN, PAT", "last_first",
            "OBRIEN"), ("JOHN SMITH ET AL", "first_last", "SMITH"),
            ("JOHN SMITH", None, None), ("JOHN SMITH", "comma_only", None),
            ("SMITH, JOHN", "comma_only", "SMITH")]  # fmt: skip
    for raw, order, want in rows:
        got = con.execute("SELECT df_surname(?, ?)", [raw, order]).fetchone()
        assert got is not None and got[0] == want, raw


def test_the_repos_classifications_load() -> None:
    residential, order = derived_facts.classifications()
    assert residential["ny.statewide.parcels"] == "2[0-9]{2}"
    assert order["ny.nyc.acris.real"] == "comma_only"
    con = duckdb.connect()
    nyc = residential["ny.nyc.parcels"]
    for code, want in (("A1", True), ("D4", True), ("R4", True), ("S1", True), ("R5", False),
                       ("R0", False), ("K1", False), ("O4", False)):  # fmt: skip
        row = con.execute("SELECT regexp_full_match(?, ?)", [code, nyc]).fetchone()
        assert row is not None and row[0] is want, code


# Codes as each source prints them -> (residential, manufactured home); None = a code the
# source's table does not define (unknown, no parcel_land_use row).
LAND_USE_CASES: dict[str, list[tuple[str, tuple[bool, bool] | None]]] = {
    "oh.franklin.parcels": [("510", (True, False)), ("511", (True, False)),
                            ("520", (True, False)), ("550", (True, False)),
                            ("560", (True, True)), ("402", (True, False)),
                            ("500", (False, False)), ("599", (False, False)),
                            ("101", (False, False)), ("540", None), ("580", None),
                            ("640", None), ("710", None), ("999", None)],
    "oh.statewide.parcels": [("510: Res-Single Family", (True, False)),
                             ("560: Res-Mobile Home", (True, True)),
                             ("500: Res-Vacant Land", (False, False)), ("999", None)],
    "oh.cuyahoga.parcels": [("5100", (True, False)), ("5600", (True, True)),
                            ("5000", (False, False))],
    "in.marion.parcels": [("510", (True, False)), ("541", (True, True)),
                          ("591", (True, True)), ("141", (True, True)), ("403", (True, False)),
                          ("415", (False, False)), ("557", (False, False)),
                          ("599", (False, False)), ("560", None), ("999", None)],
    "fl.statewide.parcels": [("001", (True, False)), ("002", (True, True)),
                             ("004", (True, False)), ("008", (True, False)),
                             ("000", (False, False)), ("007", (False, False)),
                             ("041", (False, False)), ("009", None)],
    "tx.statewide.parcels": [("A1", (True, False)), ("A2P", (True, False)),
                             ("B1", (True, False)), ("M1", (True, True)),
                             ("C1", (False, False)), ("D2", (False, False)),
                             ("F1", (False, False)), ("E", None), ("E1", None),
                             ("C3", None)],
    "nj.statewide.parcels": [("2", (True, False)), ("4C", (True, False)),
                             ("1", (False, False)), ("15A", (False, False)), ("9", None)],
    "wa.pierce.parcels": [("1101", (True, False)), ("1201", (True, False)),
                          ("1400", (True, False)), ("1500", (False, False)),
                          ("1600", (False, False)), ("9100", (False, False)),
                          ("1800", None)],
    "ma.statewide.parcels": [("101", (True, False)), ("1010", (True, False)),
                             ("103", (True, True)), ("112", (True, False)),
                             ("106", (False, False)), ("130", None), ("013", None)],
    "mi.wayne.parcels": [("401", (True, False)), ("407", (True, False)),
                         ("402", (False, False)), ("201", (False, False)),
                         ("403", None)],
    "ny.statewide.parcels": [("210", (True, False)), ("270", (True, True)),
                             ("271", (True, True)), ("311", (False, False))],
    "pa.york.parcels": [("101", (True, False)), ("114", (True, True)), ("111", (True, True)),
                        ("601", (True, False)), ("117", (False, False)),
                        ("220", (False, False)), ("110", None), ("199", None), ("800", None)],
    "pa.cumberland.parcels": [("Residential 1 Family (101)", (True, False)),
                              ("Mobile Home (108)", (True, True)),
                              ("Mobile Home Park (302)", (False, False)),
                              ("Residential Vacant Land (100)", (False, False)),
                              ("Mixed Residential/Commercial (105)", None), ("101", None)],
    "ga.clayton.parcels": [("101", (True, False)), ("2A1", (True, False)),
                           ("213", (False, False)), ("100", (False, False)),
                           ("301", None), ("9999", None), ("108", None)],
    "ga.gwinnett.parcels": [("101", (True, False)), ("108", (True, True)),
                            ("213", (False, False)), ("111", None), ("677", None),
                            ("999", None)],
    "sc.lexington.parcels": [("1001", (True, False)), ("1085", (True, True)),
                             ("1072", (True, True)), ("1037", (False, False)),
                             ("0001", (False, False)), ("1101", None), ("1002", None)],
    "sc.york.parcels": [("RI", (True, False)), ("RIO", (True, False)), ("RV", (False, False)),
                        ("CI", (False, False)), ("FUV", None), ("RIL", None), ("XX", None)],
    "ca.alameda.parcels": [("1100", (True, False)), ("0700", (True, True)),
                           ("1900", (True, True)), ("1901", (True, False)),
                           ("7300", (True, False)), ("9100", (False, False)),
                           ("1000", (False, False)), ("1950", None), ("700", None),
                           ("1234", None)],
    "ca.losangeles.parcels": [("0100", (True, False)), ("010C", (True, False)),
                              ("0500", (True, False)), ("0700", (True, True)),
                              ("070P", (True, True)), ("010V", (False, False)),
                              ("0800", (False, False)), ("0900", (False, False)),
                              ("2100", (False, False)), ("01T0", None), ("0600", None),
                              ("010", None)],
    "la.lafayette.parcels": [("R,", (True, False)), ("T,", (True, False)),
                             ("V,", (False, False)), ("A,", (False, False)),
                             ("M,", None), ("Z,", None)],
}  # fmt: skip


@pytest.mark.parametrize("source", sorted(LAND_USE_CASES))
def test_land_use_code_tables(source: str) -> None:
    table = derived_facts.land_use_tables()[source]
    assert table.table and table.table.startswith("https://")
    con = duckdb.connect()

    def full(pattern: str | None, code: str) -> bool:
        if pattern is None:
            return False
        row = con.execute("SELECT regexp_full_match(?, ?)", [code, pattern]).fetchone()
        return bool(row and row[0])

    for code, want in LAND_USE_CASES[source]:
        if want is None:
            assert table.published is not None and not full(table.published, code), code
            continue
        assert table.published is None or full(table.published, code), code
        got = (full(table.residential, code), full(table.manufactured_home, code))
        assert got == want, code


def test_every_land_use_table_is_well_formed() -> None:
    tables = derived_facts.land_use_tables()
    con = duckdb.connect()
    for source, t in tables.items():
        for pattern in (t.residential, t.manufactured_home, t.published):
            if pattern is not None:  # RE2 accepts it
                con.execute("SELECT regexp_full_match('x', ?)", [pattern]).fetchone()
        assert t.table is not None or source.startswith("ny.nyc."), source
    # Every state with a published table is listed by its owner sources.
    states = {s.split(".")[0] for s in tables}
    assert states >= {"ny", "oh", "in", "fl", "tx", "nj", "wa", "ma", "mi", "pa", "ga", "sc", "ca",
                      "la"}  # fmt: skip


@pytest.mark.parametrize(("entry", "error"), [
    ({"residential": "1"}, "needs residential and table"),
    ({"table": "https://x"}, "needs residential and table"),
    ({"residential": "1", "table": "https://x", "homestead": "Y"}, "unknown keys"),
    (["1"], "pattern or a mapping"),
])  # fmt: skip
def test_land_use_entries_are_checked(tmp_path: Path, entry: Any, error: str) -> None:
    import yaml

    (tmp_path / "derived_facts.yaml").write_text(
        yaml.safe_dump({"residential_land_use": {"zz.parcels": entry}}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match=error):
        derived_facts.land_use_tables(tmp_path)


def test_parcel_land_use_reads_the_code_table(lake: Path, tmp_path: Path, config: None,
                                              monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    url = "https://example.test/codes"
    table = derived_facts.LandUseTable("2[0-9]{2}", manufactured_home="220",
                                       published="2[0-9]{2}|411", table=url)  # fmt: skip
    monkeypatch.setattr(derived_facts, "land_use_tables",
                        lambda config_dir=None: {"zz.parcels": table})  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    got = (
        duckdb.connect()
        .execute(f"SELECT * FROM '{out.as_posix()}/parcel_land_use.parquet' ORDER BY ALL")
        .fetchall()
    )
    # 36061-4's 464 is not in the table: unknown, no row. 36061-5's 220 is the table's
    # manufactured-home code; no other code is flagged either way (null, never no).
    assert got == [("36047-3", "zz.parcels", "411", False, None, url),
                   ("36061-1", "zz.parcels", "210", True, None, url),
                   ("36061-2", "zz.parcels", "210", True, None, url),
                   ("36061-5", "zz.parcels", "220", True, True, url)]  # fmt: skip
    # ACME's only parcel has no known land use, so it has no residential count at all.
    facts = _facts(out)
    assert not [f for f in facts if f[0] == "residential_parcels_owned" and f[2] == "d2"]


def test_homestead_assumed_residential(tmp_path: Path) -> None:
    folder = tmp_path / "derived" / "zz"
    folder.mkdir(parents=True)
    con = duckdb.connect()

    def table(name: str, sql: str) -> None:
        con.execute(f"COPY ({sql}) TO '{(folder / (name + '.parquet')).as_posix()}' "
                    "(FORMAT PARQUET)")  # fmt: skip

    # TESTOWNER parcels: L1 a residence mailed at its situs with no homestead value; L2 the
    # same but the roll says homestead no; L3 mailed elsewhere; L4 not residential; L5 a
    # manufactured home owned through a debt naming a company too; L6 a manufactured home.
    table(
        "parcel_land_use",
        """SELECT * FROM (VALUES
        ('L1', 'zz.parcels', '510', true, NULL::BOOLEAN, 'u'),
        ('L2', 'zz.parcels', '510', true, NULL, 'u'),
        ('L3', 'zz.parcels', '510', true, NULL, 'u'),
        ('L4', 'zz.parcels', '400', false, NULL, 'u'),
        ('L5', 'zz.parcels', '560', true, true, 'u'),
        ('L6', 'zz.parcels', '560', true, true, 'u'),
        ('L6', 'zz.other', '599', false, NULL, 'v'))
        t(parcel_uid, source_id, land_use_code, residential, manufactured_home, code_table)""",
    )
    table(
        "derived_fact",
        """SELECT * FROM (VALUES
        ('homestead_exemption_on_parcel', 'parcel', 'L2', false),
        ('owner_mailing_address_is_situs', 'parcel', 'L1', true),
        ('owner_mailing_address_is_situs', 'parcel', 'L2', true),
        ('owner_mailing_address_is_situs', 'parcel', 'L3', false),
        ('owner_mailing_address_is_situs', 'parcel', 'L4', true),
        ('owner_mailing_address_is_situs', 'parcel', 'L5', true),
        ('owner_mailing_address_is_situs', 'parcel', 'L6', true))
        t(fact, subject_kind, subject_id, value_bool)""",
    )
    table(
        "matches",
        """SELECT * FROM (VALUES
        ('d1', 'i1', 'L1', 'auto'), ('d1', 'i1', 'L2', 'auto'), ('d1', 'i1', 'L3', 'auto'),
        ('d1', 'i1', 'L4', 'auto'), ('d2', 'i2', 'L5', 'auto'), ('d3', 'i3', 'L6', 'auto'),
        ('d3', 'i3', 'L1', 'review'))
        t(debtor_party_id, instrument_uid, parcel_uid, decision)""",
    )
    table(
        "claims",
        """SELECT * FROM (VALUES
        ('i1', ['person']), ('i2', ['org', 'person']), ('i3', ['person']))
        t(claim_uid, debtor_party_kinds)""",
    )
    table(
        "person_of",
        """SELECT * FROM (VALUES ('d1', 'P1'), ('d2', 'P2'), ('d3', 'P3'))
        t(party_id, person_id)""",
    )
    res = searches.run_search(_search("homestead_assumed_residential"), "zz", tmp_path / "derived")
    assert res == {"search": "homestead_assumed_residential", "run": "ZZ", "rows": 2}
    got = con.execute(f"SELECT * FROM '{(folder / 'searches').as_posix()}/"
                      "homestead_assumed_residential.parquet'").fetchall()  # fmt: skip
    assert got == [("P1", "L1", "zz.parcels 510", False),
                   ("P3", "L6", "zz.other 599 | zz.parcels 560", True)]  # fmt: skip


def test_not_yet_names_only_defined_facts() -> None:
    from equity.schema.enums import VOCABULARIES

    defined = set(VOCABULARIES[("derived_fact", "fact")])
    assert set(derived_facts.NOT_YET) <= defined


# --- searches ------------------------------------------------------------------------------


def _search(name: str) -> dict[str, Any]:
    return searches.load(searches.SEARCH_DIR / f"{name}.yaml")


def test_saved_searches_over_the_run(lake: Path, tmp_path: Path, config: None) -> None:
    derived = tmp_path / "derived"
    _run(lake, derived / "zz")

    def rows(name: str, spec: dict[str, Any] | None = None) -> list[tuple[Any, ...]]:
        res = searches.run_search(spec or _search(name), "ZZ", derived)
        assert res.get("skipped") is None, res
        path = derived / "zz" / "searches" / f"{name}.parquet"
        got = duckdb.connect().execute(f"SELECT * FROM '{path.as_posix()}'").fetchall()
        assert res["rows"] == len(got)
        return got

    # k1 is 92 days after j1 and 595 after case c1 was filed (outside the 365-day window),
    # to a company the grantor manages at his own address.
    got = rows("transfer_to_related_party")
    assert got == [("k1", "deed_days_after_judgment", "judgment", "j1", 92.0, "matched_parcel",
                    True, False, "manager", 10.0)]  # fmt: skip
    # k2's only tie is the grantee's surname; with a wider suit window nothing changes (k2 has
    # no suit), and a consideration limit set by the owner adds nothing either.
    spec = _search("transfer_to_related_party")
    spec["params"] = {**spec["params"], "suit_days_max": 1000, "max_consideration": 100}
    assert [r[:2] for r in rows("transfer_to_related_party", spec)] == [
        ("k1", "deed_days_after_judgment"),
        ("k1", "deed_days_after_suit_filed"),
    ]
    # JOHN A SMITH has three residential parcels (two of his three roll parcels are assessed).
    assert rows("more_than_one_home") == [("cp1", 3.0, 1.0, 1.0, 1.0, 1, 1000.0, 3, 2.0)]
    # i1 and j1 were recorded while he owned 36061-2 and k1 deeded it away; j1 was satisfied
    # after the deed, i1 shows no release.
    assert rows("lien_may_have_survived_sale") == [
        ("instrument", "i1", "36061-2", 244.0, "matched_parcel", False, "FIRST BANK")
    ]
    # The county's first release (R1) is later than every open mortgage: nothing is "no
    # release found".
    assert rows("expired_not_released") == []
    # 36047-3 is held SMITH JOHN A & JANE B H/W and only JOHN A SMITH owes j1.
    assert rows("one_owner_owes_on_shared_title") == [("36047-3", "spouses", "judgment", "j1")]
    # M2 (lender SMITH HOLDINGS LLC, the debtor's company) has no release matched.
    assert [r[:2] + r[5:7] for r in rows("insider_lender")] == [
        ("M2", "36061-2", "cp1", "debtor_company"),
        ("M2", "36061-2", "d1", "debtor_company"),
    ]
    # JOHN A SMITH's one unpaid claim of record is i1 (1,000; j1 is satisfied): below the
    # default minimums, listed when they are lowered.
    assert rows("lead_minimum") == []
    spec = _search("lead_minimum")
    spec["params"] = {"min_claim_amount": 1000}
    assert [r[:4] for r in rows("lead_minimum", spec)] == [("cp1", "JOHN A SMITH", 1, 1000.0)]
    spec = _search("involuntary_bankruptcy_inputs")
    spec["params"] = {"min_claim_amount": 800, "min_open_claims": 1}
    assert [r[:6] for r in rows("involuntary_bankruptcy_inputs", spec)] == [
        ("cp1", "JOHN A SMITH", 1, 1000.0, 1.0, 1.0)
    ]
    # The two owner layers name different owners of 36061-2; i3 matched no parcel.
    assert [r[0] for r in rows("owner_sources_disagree")] == ["36061-2"]
    assert [r[0] for r in rows("unmatched_instruments")] == ["i3"]
    # M0's lender is inactive in the registry and no release of M0 is matched.
    assert [r[:2] + r[5:7] for r in rows("lender_not_active")] == [
        ("M0", "36061-2", "FDIC:1", "inactive")
    ]
    # M2 is open with a partial release and a modification recorded against it.
    assert [r[:3] + r[5:8] for r in rows("mortgage_later_documents")] == [
        ("M2", "36061-2", "releases_not_loaded", "modifies | partial_release", 2, "P1 | X1")
    ]
    # Unpaid claims: i1 (1,000, matched to JOHN A SMITH's parcels) and i3 (700, no match);
    # i2 is released and j1 satisfied.
    assert [(r[0], r[5], r[9]) for r in rows("open_claims")] == [("i1", 1000.0, 3),
                                                                  ("i3", 700.0, 0)]  # fmt: skip
    # k1 went to SMITH HOLDINGS (JOHN A SMITH manages it), which sold 36061-2 on in k5.
    assert [r[:3] for r in rows("transfer_then_resale")] == [("k1", "k5", 273)]
    # i1 is unpaid and its creditor of record, OLD BANK, is inactive in the registry.
    assert [r[:2] + r[5:7] for r in rows("holder_not_active")] == [
        ("i1", "instrument", "FDIC:1", "inactive")
    ]
    # B9 (JOHN A SMITH) after j1 and i1; A2 (ACME's PAUL KING) after i2.
    assert [r[:5] for r in rows("possible_successor_company")] == [
        ("judgment", "j1", "B9", "debtor_officer", 61),
        ("instrument", "i2", "A2", "shared_officer", 92),
        ("instrument", "i1", "B9", "debtor_officer", 213),
    ]
    # FIRST BANK's M3 came 11 days before its release of M1; not within 10 days.
    assert [r[:7] for r in rows("same_lender_refinance")] == [
        ("M1", "36061-2", "R1", "M3", -11, 100000.0, "releases_not_loaded")
    ]
    spec = _search("same_lender_refinance")
    spec["params"] = {"max_days": 10}
    assert rows("same_lender_refinance", spec) == []


def test_expired_not_released_compares_maturity_and_age(tmp_path: Path) -> None:
    folder = tmp_path / "derived" / "zz"
    folder.mkdir(parents=True)
    con = duckdb.connect()
    con.execute(f"""
        COPY (SELECT * FROM (VALUES
            ('m_mat', 'instrument', 'p1', '36061', 'no_release_found', false, 'recorded_mortgage',
             'any', 100.0, 'actual', DATE '2021-06-30'),
            ('m_old', 'instrument', 'p1', '36061', 'no_release_found', false, 'recorded_mortgage',
             'any', NULL, 'unknown', DATE '2021-06-30'),
            ('m_young', 'instrument', 'p1', '36061', 'no_release_found', false,
             'recorded_mortgage', 'any', 5.0, 'actual', DATE '2021-06-30'),
            ('m_rel', 'instrument', 'p1', '36061', 'release_matched', false, 'recorded_mortgage',
             'any', 5.0, 'actual', DATE '2021-06-30'))
            t(lien_uid, lien_kind, parcel_uid, county_fips, status, restricted, legal_form,
              creditor, amount, amount_basis, as_of))
        TO '{(folder / "lien_status.parquet").as_posix()}' (FORMAT PARQUET);
        COPY (SELECT * FROM (VALUES
            ('lien_age_days', 'instrument', 'm_mat', 100.0),
            ('days_past_maturity', 'instrument', 'm_mat', 10.0),
            ('lien_age_days', 'instrument', 'm_old', 20000.0),
            ('lien_age_days', 'instrument', 'm_young', 20000.0),
            ('days_past_maturity', 'instrument', 'm_young', -5.0),
            ('lien_age_days', 'instrument', 'm_rel', 20000.0))
            t(fact, subject_kind, subject_id, value_num))
        TO '{(folder / "derived_fact.parquet").as_posix()}' (FORMAT PARQUET);
    """)
    res = searches.run_search(_search("expired_not_released"), "zz", tmp_path / "derived")
    got = con.execute(f"SELECT lien_uid, lien_age_days, days_past_maturity FROM "
                      f"'{(folder / 'searches' / 'expired_not_released.parquet').as_posix()}'"
                      ).fetchall()  # fmt: skip
    # m_old: no maturity printed, older than the set age; m_mat: past maturity; m_young: has a
    # maturity date not yet reached (its age does not count); m_rel: released.
    assert got == [("m_old", 20000.0, None), ("m_mat", 100.0, 10.0)]
    assert res == {"search": "expired_not_released", "run": "ZZ", "rows": 2}
    # A run without lien_status skips the search instead of failing.
    other = tmp_path / "derived" / "yy"
    other.mkdir()
    skipped = searches.run_search(_search("expired_not_released"), "YY", tmp_path / "derived")
    assert skipped["skipped"] == "missing derived_fact, lien_status"


def test_every_saved_search_file_is_valid() -> None:
    files = sorted(searches.SEARCH_DIR.glob("*.yaml"))
    assert {f.stem for f in files} >= {
        "expired_not_released",
        "transfer_to_related_party",
        "more_than_one_home",
        "lien_may_have_survived_sale",
        "one_owner_owes_on_shared_title",
        "insider_lender",
        "lender_not_active",
        "owner_sources_disagree",
        "unmatched_instruments",
        "lead_minimum",
        "involuntary_bankruptcy_inputs",
    }
    for f in files:
        name, *_ = searches.validate(searches.load(f))
        assert name == f.stem


@pytest.mark.parametrize(("change", "error"), [
    ({"name": "bad name"}, "letters, digits"),
    ({"sql": "DELETE FROM derived_fact"}, "one SELECT"),
    ({"sql": "SELECT 1; SELECT 2"}, "one SELECT"),
    ({"params": {}}, "not given"),
    ({"params": {"n": 1, "extra": 2}}, "not used"),
    ({"params": {"n": {"a": 1}}}, "must be a number"),
    ({"requires": ["Bad-Table"]}, "requires"),
    ({"order": "x"}, "unknown keys"),
    ({"over": "lake"}, "over must be"),
])  # fmt: skip
def test_search_files_are_checked(change: dict[str, Any], error: str) -> None:
    spec = {"name": "ok", "sql": "SELECT $n AS n", "params": {"n": 1}, **change}
    with pytest.raises(ValueError, match=error):
        searches.validate(spec)


def test_the_cli_runs_every_search(lake: Path, tmp_path: Path, config: None,
                                   capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    derived = tmp_path / "derived"
    _run(lake, derived / "zz")
    assert searches.main(["--run", "ZZ", "--derived", str(derived)]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert {x["search"]: x.get("rows", x.get("skipped")) for x in lines} == {
        "bankruptcy_dismissed_open_claims": "missing bankruptcy_flags",  # no bankruptcy run
        "claims_by_creditor": 1,  # OLD BANK, creditor of record on i1
        "creditors_per_debtor": 0,  # one creditor of record per debtor
        "court_land_satisfaction_gap": 0,  # court_land has not run on this lake
        "court_renewal_unrecorded": 0,
        "days_left_bands": 0,  # run ZZ is no state with a clock in config/sol.yaml
        "debtor_is_plaintiff": 0,  # no debtor is a judgment's creditor or plaintiff
        "commercial_judgments": 0,  # j1 is satisfied and under $30K
        "debtor_holds_receivable": 0,  # no debtor is named as the one owed
        "default_judgments_on_owned_land": 0,  # the court loads no judgment_detail
        "expired_not_released": 0,
        "holder_not_active": 1,
        "homestead_assumed_residential": 0,  # 36061-1, mailed at its situs, has a homestead
        "insider_lender": 2,
        "lapsed_ucc_filings": 0,  # no UCC filing in this lake
        "judgment_not_recorded_where_owned": 0,  # j1 is recorded where the court loads filings
        "involuntary_bankruptcy_inputs": 0,
        "lead_minimum": 0,
        "lis_pendens_by_lien_holder": 0,  # no lis pendens in this lake
        "lender_not_active": 1,
        "lien_may_have_survived_sale": 1,
        "more_than_one_home": 1,
        "mortgage_later_documents": 1,
        "one_owner_owes_on_shared_title": 1,
        "open_claims": 2,
        "owner_sources_disagree": 1,
        "paid_once_still_owes": 1,  # JOHN A SMITH: j1 satisfied, i1 unpaid
        "possible_successor_company": 3,
        "prepetition_lien_after_discharge": "missing bankruptcy_flags",  # no bk feed
        "registered_agent_owns_parcels": 0,  # ACME's agent and member own no parcel
        "review_by_value": 0,  # every match in this run is auto
        "same_lender_refinance": 1,
        "seniors_likely_lower": 0,  # M0 is senior to i1 but young; M2's partial release is junior
        "split_title_debtor_parcels": 0,  # no life estate or tenancy in common
        "transfer_then_resale": 1,
        "transfer_to_related_party": 1,
        "ucc_secured_party_related": 0,  # no UCC filing in this lake
        "unmatched_by_amount": 1,
        "unmatched_instruments": 1,
        "unmatched_releases": 0,  # R1 is matched to M1
        "surplus_with_junior_of_record": 0,  # no forced sale in this lake
        # over the search index (equity.rules.searches --index), not a run
        **{
            name: "over the search index (equity.rules.searches --index)"
            for name in (
                "co_borrower_not_on_debt",
                "debtor_companies_share_address",
                "debtor_company_sponsors_plan",
                "debtor_holds_mortgage_or_contract",
                "debtor_on_permit_for_others_land",
                "debtor_plaintiff_pending",
                "debtors_repeatedly_together",
                "garnishee_in_other_cases",
                "grantee_at_debtor_company_address",
                "lender_sued_mortgagor",
                "open_mortgage_same_lender_prior",
                "tax_lien_vs_value",
                "two_debtors_co_own_parcel",
                "ucc_co_debtor_not_on_debt",
                "upcoming_sale_with_junior",
            )
        },
    }
    with pytest.raises(SystemExit):
        searches.main(["--run", "ZZ", "--search", "nope", "--derived", str(derived)])


def test_a_judgment_not_recorded_where_the_court_loads_filings_is_no(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # The court also loads Kings (36047) land-record filings (for another judgment), so j1's
    # absence there is a "no" on JOHN A SMITH's 36047-3.
    _write(lake / "zz.court" / "judgment_lien_filing" / "1.parquet", [
        {"judgment_uid": "j9", "county_fips": "36047", "venue": "land_records",
         "filing_kind": "abstract", "filed_on": "2020-01-01",
         "source_id": "zz.court"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rows = duckdb.connect().execute(
        "SELECT related_id, value_bool FROM "
        f"'{(out / 'derived_fact.parquet').as_posix()}' "
        "WHERE fact = 'judgment_recorded_in_parcel_county' ORDER BY 1").fetchall()  # fmt: skip
    assert rows == [("36047-3", False), ("36061-1", True), ("36061-2", True)]
    spec = searches.load(Path(__file__).parents[1] / "config/searches"
                         / "judgment_not_recorded_where_owned.yaml")  # fmt: skip
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 1
    found = (out / "searches" / "judgment_not_recorded_where_owned.parquet").as_posix()
    got = (
        duckdb.connect()
        .execute(f"SELECT judgment_uid, parcel_uid, county_fips, released FROM '{found}'")
        .fetchall()
    )
    assert got == [("j1", "36047-3", "36047", True)]  # satisfied j1 still listed, last


def test_a_lis_pendens_has_an_age_and_no_debt_facts(
    lake: Path, tmp_path: Path, config: None
) -> None:
    d = lake / "zz.debts"
    _write(d / "instrument" / "1.parquet",
           [_inst("lp1", "zz.debts", "LIS_PENDENS", "2019-01-01")])  # fmt: skip
    _write(d / "instrument_party" / "1.parquet",
           [{"instrument_uid": "lp1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rows = duckdb.connect().execute(
        "SELECT subject_id, fact, value_num FROM "
        f"'{(out / 'derived_fact.parquet').as_posix()}' "
        "WHERE subject_id IN ('lp1', 'i1') AND fact LIKE 'li%age_days'").fetchall()  # fmt: skip
    got = {(r[0], r[1]): r[2] for r in rows}
    # a notice of suit, not a debt: its own age fact, no lien_age_days
    assert set(got) == {("lp1", "lis_pendens_age_days"), ("i1", "lien_age_days")}
    assert got[("lp1", "lis_pendens_age_days")] == got[("i1", "lien_age_days")] + 365


def test_an_unpaid_default_judgment_on_owned_land_is_listed(
    lake: Path, tmp_path: Path, config: None
) -> None:
    c = lake / "zz.court"
    # j1 unpaid this time (the only satisfaction names another judgment), entered by default
    # against a defendant who filed pro se.
    _write(c / "judgment_event" / "0.parquet",
           [{"judgment_uid": "j0", "event": "satisfied", "event_date": "2021-03-15"}])  # fmt: skip
    _write(c / "judgment_detail" / "0.parquet", [
        {"judgment_uid": "j1", "entry_method": "default", "court_level": "federal_district",
         "defendant_represented": False, "service_method": "posting", "served_on": "2020-03-02",
         "defendant_appeared": False, "source_id": "zz.court"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    cols = "entry_method, defendant_represented, service_method, served_on, defendant_appeared"
    claim = duckdb.connect().execute(
        f"SELECT {cols} FROM '{(out / 'claims.parquet').as_posix()}'"
        " WHERE claim_uid = 'j1'").fetchall()  # fmt: skip
    assert claim == [("default", False, "posting", date(2020, 3, 2), False)]
    spec = searches.load(Path(__file__).parents[1] / "config/searches"
                         / "default_judgments_on_owned_land.yaml")  # fmt: skip
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 1
    found = (out / "searches" / "default_judgments_on_owned_land.parquet").as_posix()
    cols = "judgment_uid, amount, defendant_represented"
    got = duckdb.connect().execute(f"SELECT {cols} FROM '{found}'").fetchall()
    assert got == [("j1", 5000.0, False)]


def test_commercial_judgments_reads_raw_case_facts_and_its_settings(
    lake: Path, tmp_path: Path, config: None
) -> None:
    c = lake / "zz.court"
    # j1 unpaid (the only satisfaction names another judgment), a district-court debt case
    # against a person.
    _write(c / "judgment_event" / "0.parquet",
           [{"judgment_uid": "j0", "event": "satisfied", "event_date": "2021-03-15"}])  # fmt: skip
    _write(c / "judgment_detail" / "0.parquet", [
        {"judgment_uid": "j1", "entry_method": "default", "court_level": "district",
         "defendant_represented": False, "source_id": "zz.court"}])  # fmt: skip

    def case(case_type: str, nos: str | None) -> None:
        _write(c / "court_case" / "0.parquet", [
            {"case_uid": "c1", "source_id": "zz.court", "court_id": "nysd",
             "case_number_norm": "1:19-cv-1", "filed_on": "2019-01-15", "jurisdiction": "36061",
             "case_type": case_type, "nature_of_suit": nos}])  # fmt: skip

    path = Path(__file__).parents[1] / "config/searches" / "commercial_judgments.yaml"
    found = (tmp_path / "out" / "searches" / "commercial_judgments.parquet").as_posix()

    def run(**params: object) -> list[tuple[object, ...]]:
        _run(lake, tmp_path / "out")
        spec = searches.load(path)
        spec["params"] = {**spec["params"], "min_amount": 1000, **params}
        searches.run_search(spec, "out", tmp_path)
        cols = (
            "claim_uid, court_level, case_type, nature_of_suit, debtor_party_kinds, "
            "business_debtor, commercial_case_text, commercial_nos, consumer_case_text"
        )
        return duckdb.connect().execute(f"SELECT {cols} FROM '{found}'").fetchall()

    case("DEBT/CONTRACT - DEBT/CONTRACT", "DCD")
    assert run() == [("j1", "district", "DEBT/CONTRACT - DEBT/CONTRACT", "DCD", ["person"],
                      False, True, False, False)]  # fmt: skip
    # The claims table carries the raw facts the search reads.
    got = (
        duckdb.connect()
        .execute(
            "SELECT court_level, case_type, nature_of_suit, debtor_party_kinds FROM "
            f"'{(tmp_path / 'out' / 'claims.parquet').as_posix()}' WHERE claim_uid = 'j1'"
        )
        .fetchall()
    )
    assert got == [("district", "DEBT/CONTRACT - DEBT/CONTRACT", "DCD", ["person"])]
    # A federal contract code counts; a consumer case does not, unless the owner sets a large
    # consumer amount; the default minimum ($30K) leaves this $5,000 judgment out.
    case("civil", "190")
    assert [r[7] for r in run()] == [True]
    case("DEBT/CONTRACT - CONSUMER/DTPA", "DCC")
    assert run() == []
    assert [r[0] for r in run(large_consumer_min=5000)] == ["j1"]
    case("DEBT/CONTRACT - DEBT/CONTRACT", "DCD")
    assert run(min_amount=30000) == []


def test_a_claim_lists_the_creditors_attorney_where_the_court_names_one(
    lake: Path, tmp_path: Path, config: None
) -> None:
    c = lake / "zz.court"
    _write(c / "party" / "1.parquet", [_party("at1", "LAW FIRM PC", "org", "LAW FIRM")])
    _write(c / "claim_holder" / "0.parquet", [
        {"claim_uid": "j1", "claim_kind": "judgment", "holder_party_id": "cp2",
         "holder_type": "original_creditor", "via": "original", "attorney_party_id": "at1",
         "source_id": "zz.court"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    got = dict(duckdb.connect().execute(
        f"SELECT claim_uid, attorney_names FROM '{(out / 'claims.parquet').as_posix()}'"
    ).fetchall())  # fmt: skip
    assert got["j1"] == ["LAW FIRM PC"] and got["i1"] is None


def test_a_one_lot_deeds_price_is_a_sale_value_of_the_matched_parcel(
    lake: Path, tmp_path: Path, config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity.matching import transfers

    # rules.yaml sets nominal_consideration_max; this test reads the rule with it unset.
    monkeypatch.setattr(transfers, "nominal_max", lambda config_dir=None: None)
    out = tmp_path / "out"
    _run(lake, out)
    rows = duckdb.connect().execute(
        "SELECT parcel_uid, source_id, tax_year, value, latest FROM "
        f"'{(out / 'value_estimates.parquet').as_posix()}' WHERE basis = 'sale' ORDER BY 3"
    ).fetchall()  # fmt: skip
    # 36061-2 (auto-matched to JOHN A SMITH): k0, the $10 k1 (nominal_consideration_max is
    # unset) and the resale k5, latest marked; k2 states no price and 36047-9, 99999-1 are not
    # auto-matched lots.
    assert rows == [("36061-2", "zz.deeds", 2015, 250000.0, False),
                    ("36061-2", "zz.deeds", 2020, 10.0, False),
                    ("36061-2", "zz.deeds", 2021, 300000.0, True)]  # fmt: skip


def test_a_nominal_price_is_no_sale_value_once_the_limit_is_set(
    lake: Path, tmp_path: Path, config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity.matching import transfers

    monkeypatch.setattr(transfers, "nominal_max", lambda config_dir=None: 100.0)
    out = tmp_path / "out"
    _run(lake, out)
    values = duckdb.connect().execute(
        f"SELECT value FROM '{(out / 'value_estimates.parquet').as_posix()}' "
        "WHERE basis = 'sale' ORDER BY 1").fetchall()  # fmt: skip
    assert values == [(250000.0,), (300000.0,)]


def _ucc(lake: Path) -> None:
    """zz.ucc: JOHN A SMITH's financing statement to OLD BANK past its 2019 lapse date (u1),
    one lapsing in 2099 (u2) and one past lapse but terminated (u3)."""
    u = lake / "zz.ucc"
    _write(u / "party" / "0.parquet", [_party("ud1", "JOHN A SMITH"),
                                       _party("us1", "OLD BANK", "org", "OLD BANK")])  # fmt: skip
    _write(u / "instrument_party" / "0.parquet", [
        {"instrument_uid": f"u{n}", "party_id": pid, "role": role}
        for n in (1, 2, 3) for pid, role in (("ud1", "debtor"), ("us1", "creditor"))])  # fmt: skip
    _write(u / "instrument" / "0.parquet", [
        _inst("u1", "zz.ucc", "FIXTURE_FILING", "2014-03-01", maturity="2019-03-01"),
        _inst("u2", "zz.ucc", "FIXTURE_FILING", "2024-03-01", maturity="2099-03-01"),
        _inst("u3", "zz.ucc", "FIXTURE_FILING", "2014-03-01", maturity="2019-03-01"),
        _inst("u3r", "zz.ucc", "RELEASE", "2018-01-01"),
        _inst("u4", "zz.ucc", "TAX_LIEN_FEDERAL", "2014-03-01")])  # fmt: skip
    _write(u / "instrument_ref" / "0.parquet",
           [{"from_uid": "u3r", "to_uid": "u3", "ref_type": "releases"}])  # fmt: skip


@pytest.mark.parametrize("counted", [True, False])
def test_ucc_filings_past_their_lapse_date(lake: Path, tmp_path: Path, config: None,
                                           counted: bool) -> None:  # fmt: skip
    _ucc(lake)
    derived = tmp_path / "derived"
    out = derived / "zz"
    # CT counts every filing as a debt; CO and OR only their tax and statutory liens.
    run(lake, out, ["zz.debts", "zz.ucc"], ["zz.parcels", "zz.parcels2"],
        debtor_doc_types=None if counted else {"zz.ucc": ["TAX_LIEN_FEDERAL"]})  # fmt: skip
    con = duckdb.connect()
    rows = con.execute(
        "SELECT filing_uid, filed_on, lapse_on, past_lapse_date, released, debtor_names, "
        f"secured_party_names, len(person_ids) > 0 FROM '{out.as_posix()}/ucc_filings.parquet'"
        " ORDER BY filing_uid").fetchall()  # fmt: skip
    linked = counted  # person_of covers only the run's debtors
    assert rows == [
        ("u1", date(2014, 3, 1), date(2019, 3, 1), True, False, ["JOHN A SMITH"], ["OLD BANK"],
         linked),
        ("u2", date(2024, 3, 1), date(2099, 3, 1), False, False, ["JOHN A SMITH"], ["OLD BANK"],
         linked),
        ("u3", date(2014, 3, 1), date(2019, 3, 1), True, True, ["JOHN A SMITH"], ["OLD BANK"],
         linked),
    ]  # fmt: skip
    assert searches.main(["--run", "ZZ", "--derived", str(derived),
                          "--search", "lapsed_ucc_filings"]) == 0  # fmt: skip
    found = con.execute(
        "SELECT filing_uid, days_past_lapse > 0, open_claims FROM "
        f"'{out.as_posix()}/searches/lapsed_ucc_filings.parquet'"
    ).fetchall()
    # counted: the same debtor's open u2 is an open claim (u3 is released, u4 names no one)
    assert found == [("u1", True, 1 if counted else 0)]


def _ucc_lake_part(lake: Path, cfg: dict[str, Any], part: str,
                   rows: list[dict[str, Any]], tmp: Path) -> None:  # fmt: skip
    """Normalize rows with a lien config (equity.adapters.liens) and write the instrument
    tables as one lake part, as a build would."""
    from datetime import UTC, datetime
    from decimal import Decimal

    import yaml

    from equity.adapters.base import Fetched
    from equity.adapters.liens import lien_adapter_for, load_lien_config

    path = tmp / f"{cfg['source_id']}.yaml"
    path.write_text(yaml.safe_dump(cfg))
    cls = lien_adapter_for(load_lien_config(path))
    out = cls().normalize(Fetched(cls.source_id, "x", datetime(2021, 7, 1, tzinfo=UTC), 200,
                                  json.dumps({"rows": rows}).encode(), ""))  # fmt: skip
    tables: dict[str, list[dict[str, Any]]] = {}
    for r in out:
        if r.table in ("instrument", "instrument_party", "party", "instrument_ref"):
            tables.setdefault(r.table, []).append({
                k: (v.isoformat() if hasattr(v, "isoformat") else
                    float(v) if isinstance(v, Decimal) else v)
                for k, v in r.row.items() if not isinstance(v, dict | list)})  # fmt: skip
    for table, got in tables.items():
        _write(lake / cfg["source_id"] / table / f"{part}.parquet", got)


def _ucc_cfg(source_id: str, kind: str, originals: list[str]) -> dict[str, Any]:
    return {
        "source_id": source_id, "state": "NY", "portal": "https://p.test", "dataset": "a-b",
        "county_fips": "36", "date_field": "filed", "uid": "orig", "lapse_date": "lapse",
        "doc_type": "FIXTURE_FILING", "doc_type_raw": {"field": kind},
        "parties": [{"role": "debtor", "name": "debtor"},
                    {"role": "creditor", "name": "secured"}],
        "amendments": {"field": kind, "originals": originals, "uid": "number",
                       "original": "orig",
                       "map": {"CONTINUATION": ["EXTENSION", "extends"],
                               "TERMINATION": ["RELEASE", "releases"],
                               "ASSIGNMENT": ["ASSIGNMENT", "assigns"]}},
        "terms": {"summary": "s", "checked_on": "2026-12-15", "cost_model": "free"},
    }  # fmt: skip


def test_ucc_continuations_move_the_lapse_date_and_terminations_release(
    lake: Path, tmp_path: Path, config: None
) -> None:
    """CT (zz.ct): every row of a lien prints its current lapse date, and its amendments are
    their own instruments. OR (zz.or): the monthly list's first entry of a filing, then the
    current secured-party list printing the lapse date as continued, as a later part."""
    ct = _ucc_cfg("zz.ct", "kind", ["ORIG FIN STMT"])
    acme = {"debtor": "ACME WIDGETS LLC", "secured": "OLD BANK"}
    _ucc_lake_part(lake, ct, "0", [
        # F1: filed 2010, continued in 2014 and amended in 2019; lapses 2025 as printed
        {**acme, "orig": "F1", "number": "F1", "kind": "ORIG FIN STMT", "filed": "2010-01-04",
         "lapse": "2025-01-04"},
        {**acme, "orig": "F1", "number": "F1-C", "kind": "CONTINUATION", "filed": "2014-07-01",
         "lapse": "2025-01-04"},
        {**acme, "orig": "F1", "number": "F1-A", "kind": "AMENDMENT", "filed": "2019-07-01",
         "lapse": "2025-01-04"},
        # F2: terminated before its 2015 lapse date
        {**acme, "orig": "F2", "number": "F2", "kind": "ORIG FIN STMT", "filed": "2010-02-01",
         "lapse": "2015-02-01"},
        {**acme, "orig": "F2", "number": "F2-T", "kind": "TERMINATION", "filed": "2014-06-01",
         "lapse": "2015-02-01"},
        # F3: assigned, never continued: past its 2015 lapse date
        {**acme, "orig": "F3", "number": "F3", "kind": "ORIG FIN STMT", "filed": "2010-03-01",
         "lapse": "2015-03-01"},
        {**acme, "orig": "F3", "number": "F3-S", "kind": "ASSIGNMENT", "filed": "2012-01-01",
         "lapse": "2015-03-01", "secured": "NEW BANK"},
    ], tmp_path)  # fmt: skip
    oregon = _ucc_cfg("zz.or", "file_type", ["INITIAL"])
    beta = {"debtor": "BETA TOOLS INC", "secured": "LENDER NA"}
    _ucc_lake_part(lake, oregon, "0", [  # the month each was filed
        {**beta, "orig": "O1", "number": "O1", "file_type": "INITIAL", "filed": "2014-03-01",
         "lapse": "2019-03-01"},
        {**beta, "orig": "O2", "number": "O2", "file_type": "INITIAL", "filed": "2014-04-01",
         "lapse": "2019-04-01"},
    ], tmp_path)  # fmt: skip
    _ucc_lake_part(lake, oregon, "1", [  # a later poll: O1 continued; O2 left the list
        {"orig": "O1", "number": "O1", "file_type": "INITIAL", "filed": "2014-03-01",
         "lapse": "2024-03-01", "secured": "LENDER NA"},
        {"orig": "O1", "number": "O1-2", "file_type": "AMENDMENT", "filed": "2018-11-01",
         "lapse": "2024-03-01", "secured": "LENDER NA"},
    ], tmp_path)  # fmt: skip
    from equity.schema.ids import stable_id

    def uid(source: str, number: str) -> str:
        return stable_id(source, "lien", number)

    derived = tmp_path / "derived"
    out = derived / "zz"
    # CT counts every filing as a debt; OR only its tax liens.
    run(lake, out, ["zz.debts", "zz.ct", "zz.or"], ["zz.parcels", "zz.parcels2"],
        debtor_doc_types={"zz.or": ["TAX_LIEN_FEDERAL"]})  # fmt: skip
    con = duckdb.connect()
    got = {r[0]: r[1:] for r in con.execute(
        "SELECT filing_uid, lapse_on, past_lapse_date, released, secured_party_names FROM "
        f"'{out.as_posix()}/ucc_filings.parquet'").fetchall()}  # fmt: skip
    assert got == {
        uid("zz.ct", "F1"): (date(2025, 1, 4), False, False, ["OLD BANK"]),
        uid("zz.ct", "F2"): (date(2015, 2, 1), True, True, ["OLD BANK"]),
        uid("zz.ct", "F3"): (date(2015, 3, 1), True, False, ["OLD BANK"]),
        uid("zz.or", "O1"): (date(2024, 3, 1), False, False, ["LENDER NA"]),
        uid("zz.or", "O2"): (date(2019, 4, 1), True, False, ["LENDER NA"]),
    }  # fmt: skip
    # An amendment names no debtor, so it is never a debt, even where every filing is one.
    claims = {r[0] for r in con.execute(
        f"SELECT claim_uid FROM '{out.as_posix()}/claims.parquet'").fetchall()}  # fmt: skip
    amended = {stable_id(s, "amendment", n) for s, n in (
        ("zz.ct", "F1-C"), ("zz.ct", "F1-A"), ("zz.ct", "F2-T"), ("zz.ct", "F3-S"),
        ("zz.or", "O1-2"))}  # fmt: skip
    assert uid("zz.ct", "F1") in claims and not claims & amended
    assert searches.main(["--run", "ZZ", "--derived", str(derived),
                          "--search", "lapsed_ucc_filings"]) == 0  # fmt: skip
    lapsed = {r[0] for r in con.execute(
        f"SELECT filing_uid FROM '{out.as_posix()}/searches/lapsed_ucc_filings.parquet'"
    ).fetchall()}  # fmt: skip
    assert lapsed == {uid("zz.ct", "F3"), uid("zz.or", "O2")}


def test_geocoded_parcels_get_a_tract_and_the_nearest_plant(lake: Path, tmp_path: Path,
                                                            config: None) -> None:  # fmt: skip
    """m1 (MAIN, 10001) geocodes inside 36061; a plant 1.4 km away is nearest, one 40 km away
    is not, and one 150 km away is out of range. 36047-3's situs m4 geocodes into 36061, not
    its own county 36047, so it is not placed."""
    _write(lake / "zz.parcels2" / "parcel" / "9.parquet", [
        {"parcel_uid": "36047-3", "situs_address_id": "m4", "source_id": "zz.parcels2",
         "land_use_code": None}])  # fmt: skip
    gc = lake / "us.census.geocoder" / "address_geocode"
    _write(gc / "00000.parquet", [
        {"address_id": "m1", "match": "Match", "county_fips": "36061",
         "tract_geoid": "36061000100", "lon": -73.99, "lat": 40.75},
        {"address_id": "m4", "match": "Match", "county_fips": "36061",
         "tract_geoid": "36061000200", "lon": -73.95, "lat": 40.65},
    ])  # fmt: skip
    _write(lake / "us.eia.form860" / "facility" / "0.parquet", [
        {"facility_uid": f"eia-plant:{u}", "facility_kind": "power_plant", "latitude": la,
         "longitude": lo, "superseded_at": None}
        for u, la, lo in (("2", 40.76, -73.98), ("1", 40.75, -73.52), ("3", 42.10, -73.99))
    ])  # fmt: skip
    _write(lake / "us.treasury.qoz_2027" / "area_fact" / "0.parquet", [
        {"geo_type": "tract", "geoid": g, "measure": m, "value": v, "vintage": "qoz_2027",
         "source_record_id": "sr-q1", "superseded_at": None}
        for g, m, v in (("36061000100", "qoz_designated", 1.0),
                        ("36061000100", "qoz_rural_tract", 0.0),
                        ("36061000200", "qoz_rural_tract", 1.0))])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rows = (
        duckdb.connect()
        .execute(
            "SELECT subject_id, fact, value_text, value_num, related_id, "
            "CAST(citations AS VARCHAR) "
            f"FROM '{out.as_posix()}/derived_fact.parquet' "
            "WHERE fact IN ('parcel_census_tract', 'nearest_power_plant_km') ORDER BY ALL"
        )
        .fetchall()
    )
    placed = sorted({r[0] for r in rows})
    assert "36061-1" in placed and all(p.startswith("36061-") for p in placed)
    for uid in placed:
        assert (uid, "parcel_census_tract", "36061000100", None, None,
                f'["{uid}","m1"]') in rows  # fmt: skip
        (near,) = [r for r in rows if r[0] == uid and r[1] == "nearest_power_plant_km"]
        assert near[4] == "eia-plant:2" and near[3] == pytest.approx(1.4, abs=0.1)
        assert near[5] == f'["{uid}","m1","eia-plant:2"]'
    qoz = (
        duckdb.connect()
        .execute(
            "SELECT subject_id, value_bool, CAST(citations AS VARCHAR) "
            f"FROM '{out.as_posix()}/derived_fact.parquet' WHERE fact = 'parcel_tract_in_qoz_2027'"
        )
        .fetchall()
    )
    assert sorted(qoz) == [(u, True, f'["{u}","m1","sr-q1"]') for u in placed]


def test_no_opportunity_zone_rows_without_the_list(lake: Path, tmp_path: Path,
                                                  config: None) -> None:  # fmt: skip
    _write(lake / "us.census.geocoder" / "address_geocode" / "00000.parquet", [
        {"address_id": "m1", "match": "Match", "county_fips": "36061",
         "tract_geoid": "36061000100", "lon": -73.99, "lat": 40.75}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    sql = f"SELECT DISTINCT fact FROM '{out.as_posix()}/derived_fact.parquet'"
    facts = {r[0] for r in duckdb.connect().execute(sql).fetchall()}
    assert "parcel_census_tract" in facts and "parcel_tract_in_qoz_2027" not in facts


def test_filings_from_a_recorder_source_the_run_reads_count(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # A recorder source the run reads (zz.debts here) also writes land-record filings
    # (equity.judgment_filings); j1's filing there adds Kings (36047) to its counties.
    _write(lake / "zz.debts" / "judgment_lien_filing" / "0.parquet", [
        {"judgment_uid": "j1", "county_fips": "36047", "venue": "land_records",
         "filing_kind": "abstract", "filed_on": "2020-07-01",
         "source_id": "zz.debts"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    got = duckdb.connect().execute(
        f"SELECT value_num FROM '{(out / 'derived_fact.parquet').as_posix()}' "
        "WHERE fact = 'counties_with_judgment_recorded'").fetchall()  # fmt: skip
    assert got == [(2.0,)]


def test_a_debtor_named_as_the_one_owed_is_a_receivable_lead(
    lake: Path, tmp_path: Path, config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PETER PAN owes a lien to a party named JOHN A SMITH (i4), gave a UCC financing
    statement to one named ACME HOLDINGS LLC (u4) and a mortgage to ACME HOLDINGS L.L.C.
    (M9): those names are debtors in the run, so each record is a receivable they may hold
    (name only). A one-word name matches no one."""
    d = lake / "zz.debts"
    _write(d / "party" / "1.parquet", [
        _party("c4", "JOHN A SMITH"), _party("c5", "ACME HOLDINGS LLC", "org", "ACME HOLDINGS"),
        _party("c6", "SMITH"), _party("d6", "PETER PAN")])  # fmt: skip
    _write(d / "instrument" / "1.parquet", [
        _inst("i4", "zz.debts", "JUDGMENT_LIEN", "2022-01-01", amount=900.0),
        _inst("u4", "zz.debts", "FIXTURE_FILING", "2022-02-01")])  # fmt: skip
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": u, "party_id": p, "role": r} for u, p, r in (
            ("i4", "d6", "debtor"), ("i4", "c4", "creditor"), ("i4", "c6", "creditor"),
            ("u4", "d6", "debtor"), ("u4", "c5", "creditor"))])  # fmt: skip
    r = lake / "zz.recorder"
    _write(r / "instrument" / "1.parquet",
           [_inst("M9", "zz.recorder", "MORTGAGE", "2022-03-01", amount=50000.0)])  # fmt: skip
    _write(
        r / "party" / "1.parquet",
        [_party("LM9", "ACME HOLDINGS L.L.C.", "org", "ACME HOLDINGS"), _party("B9", "PETER PAN")],
    )
    _write(r / "instrument_party" / "1.parquet", [
        {"instrument_uid": "M9", "party_id": "LM9", "role": "lender"},
        {"instrument_uid": "M9", "party_id": "B9", "role": "borrower"}])  # fmt: skip

    def facts(out: Path) -> list[tuple[Any, ...]]:
        return duckdb.connect().execute(
            "SELECT subject_kind, subject_id, related_kind, related_id, value_text, "
            f"CAST(citations AS VARCHAR) FROM '{(out / 'derived_fact.parquet').as_posix()}' "
            "WHERE fact = 'debtor_named_as_creditor' ORDER BY ALL").fetchall()  # fmt: skip

    out = tmp_path / "out"
    _run(lake, out)
    # The run counts u4 as a debt here, so its secured party is its creditor of record.
    assert facts(out) == [
        ("party", "cp1", "instrument", "i4", "creditor_of_record", '["cp1","i4","c4"]'),
        ("party", "d1", "instrument", "i4", "creditor_of_record", '["d1","i4","c4"]'),
        ("party", "d2", "instrument", "M9", "lender", '["d2","M9","LM9"]'),
        ("party", "d2", "instrument", "u4", "creditor_of_record", '["d2","u4","c5"]'),
    ]
    spec = searches.load(Path(__file__).parents[1] / "config/searches"
                         / "debtor_holds_receivable.yaml")  # fmt: skip
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 4
    found = (out / "searches" / "debtor_holds_receivable.parquet").as_posix()
    cols = "debtor_party_id, receivable_uid, role, receivable_amount, own_open_amount"
    # d1 owes i1 ($1,000) and comes first; M9 is no claim of the run, so it has no amount here.
    assert duckdb.connect().execute(f"SELECT {cols} FROM '{found}'").fetchall() == [
        ("d1", "i4", "creditor_of_record", 900.0, 1000.0),
        ("cp1", "i4", "creditor_of_record", 900.0, None),
        ("d2", "M9", "lender", None, None),
        ("d2", "u4", "creditor_of_record", None, None),
    ]
    spec["params"] = {"include_released": False, "min_own_open_amount": 1}
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 1
    # A name with more pairs than the limit (a bank) has one row per debtor: how many records.
    monkeypatch.setattr(derived_facts, "CREDITOR_PAIRS_MAX", 1)
    _run(lake, out)
    assert facts(out) == [
        ("party", "cp1", None, None, "creditor_of_record", '["cp1","c4"]'),
        ("party", "d1", None, None, "creditor_of_record", '["d1","c4"]'),
        ("party", "d2", None, None, "creditor_of_record; lender", '["d2","LM9"]'),
    ]
    spec["params"] = {"include_released": False, "min_own_open_amount": 0}
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 0  # none of them a receivable

    # A run that does not count UCC filings as debts reads u4's secured party directly.
    out2 = tmp_path / "out2"
    run(lake, out2, ["zz.debts"], ["zz.parcels"],
        debtor_doc_types={"zz.debts": ["TAX_LIEN_STATE", "JUDGMENT_LIEN"]})  # fmt: skip
    assert ("party", "d2", "instrument", "u4", "secured_party", '["d2","u4","c5"]') in facts(out2)


def test_borrower_not_owner_lender_at_debtor_address_and_lender_taking_title(
    lake: Path, tmp_path: Path, config: None
) -> None:
    """JOHN A SMITH borrows on ACME's 36061-4 (M8) and on his own 36061-1 (M7) from PAT LEE,
    whose address of record is his; a deed puts 36061-1 in PAT LEE's name 100 days later."""
    r = lake / "zz.recorder"
    _write(r / "address" / "1.parquet", [_addr("ra1", MAIN, "10001")])
    _write(r / "instrument" / "1.parquet", [
        _inst("M7", "zz.recorder", "MORTGAGE", "2022-01-01", amount=40000.0),
        _inst("M8", "zz.recorder", "MORTGAGE", "2022-01-01", amount=30000.0)])  # fmt: skip
    _write(r / "instrument_parcel" / "1.parquet", [
        {"instrument_uid": "M7", "parcel_uid": "36061-1"},
        {"instrument_uid": "M8", "parcel_uid": "36061-4"}])  # fmt: skip
    _write(r / "party" / "1.parquet", [
        _party("PL", "PAT LEE", addr="ra1"), _party("BJ", "SMITH JOHN A")])  # fmt: skip
    _write(r / "instrument_party" / "1.parquet", [
        {"instrument_uid": u, "party_id": p, "role": role} for u, p, role in (
            ("M7", "PL", "lender"), ("M7", "BJ", "borrower"),
            ("M8", "PL", "lender"), ("M8", "BJ", "borrower"))])  # fmt: skip
    k = lake / "zz.deeds"
    _write(k / "instrument" / "1.parquet",
           [_inst("k9", "zz.deeds", "DEED", "2022-04-11", price=1.0)])  # fmt: skip
    _write(k / "instrument_parcel" / "1.parquet",
           [{"instrument_uid": "k9", "parcel_uid": "36061-1"}])  # fmt: skip
    _write(k / "party" / "1.parquet", [_party("g9", "LEE PAT")])
    _write(k / "instrument_party" / "1.parquet", [
        {"instrument_uid": "k9", "party_id": "g1", "role": "grantor"},
        {"instrument_uid": "k9", "party_id": "g9", "role": "grantee"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    got = (
        duckdb.connect()
        .execute(
            "SELECT fact, subject_id, related_id, "
            "coalesce(value_text, CAST(value_num AS VARCHAR)), "
            f"CAST(citations AS VARCHAR) FROM '{(out / 'derived_fact.parquet').as_posix()}' "
            "WHERE fact IN ('debtor_borrower_not_owner', 'lender_took_title_days_after') "
            "OR (fact = 'lender_related_to_debtor' AND subject_id = 'M7') ORDER BY ALL"
        )
        .fetchall()
    )
    assert got == [
        ("debtor_borrower_not_owner", "M8", "cp1", "36061-4", '["M8","cp1","BJ"]'),
        ("debtor_borrower_not_owner", "M8", "d1", "36061-4", '["M8","d1","BJ"]'),
        ("lender_related_to_debtor", "M7", "cp1", "debtor_address", '["M7","cp1","PL"]'),
        ("lender_related_to_debtor", "M7", "d1", "debtor_address", '["M7","d1","PL"]'),
        ("lender_took_title_days_after", "M7", "k9", "100.0", '["M7","k9","PL"]'),
    ]


def test_a_ucc_secured_party_tied_to_the_debtor_is_listed(
    lake: Path, tmp_path: Path, config: None
) -> None:
    """JOHN A SMITH (d1) gives a financing statement to "Smith Holdings, LLC", the company
    he manages at his own address (zz.sos B9), and another to FIRST BANK."""
    d = lake / "zz.debts"
    _write(d / "party" / "1.parquet", [_party("s5", "Smith Holdings, LLC", "org"),
                                       _party("s6", "FIRST BANK", "org")])  # fmt: skip
    _write(
        d / "instrument" / "1.parquet",
        [
            _inst("u5", "zz.debts", "FIXTURE_FILING", "2022-02-01", maturity="2027-02-01"),
            _inst("u6", "zz.debts", "FIXTURE_FILING", "2022-02-01", maturity="2027-02-01"),
        ],
    )
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": u, "party_id": p, "role": r} for u, p, r in (
            ("u5", "d1", "debtor"), ("u5", "s5", "creditor"),
            ("u6", "d1", "debtor"), ("u6", "s6", "creditor"))])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    spec = searches.load(Path(__file__).parents[1] / "config/searches"
                         / "ucc_secured_party_related.yaml")  # fmt: skip
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 1
    found = (out / "searches" / "ucc_secured_party_related.parquet").as_posix()
    got = (
        duckdb.connect()
        .execute(f"SELECT filing_uid, secured_party, how, sos_id FROM '{found}'")
        .fetchall()
    )
    assert got == [("u5", "Smith Holdings, LLC", "debtor_company", "B9")]
    spec["params"] = {"decisions": ["review"]}
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 0


def test_a_case_link_records_the_court_judgment_where_the_document_is(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # A recorder the run reads (zz.debts) holds a recorded judgment r9 in Kings (36047) whose
    # index text names c1, j1's case (equity.case_links). The court loads no Kings filings, so
    # without the link 36047-3 has no row; with it, yes (a link never gives a "no").
    _write(lake / "zz.debts" / "judgment_lien_filing" / "0.parquet", [
        {"judgment_uid": "r9", "county_fips": "36047", "venue": "land_records",
         "filing_kind": "certified_copy", "filed_on": "2020-07-01", "instrument_uid": "r9",
         "source_id": "zz.debts"}])  # fmt: skip
    _write(lake / "zz.debts" / "instrument_case" / "0.parquet",
           [{"instrument_uid": "r9", "case_uid": "c1"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rows = duckdb.connect().execute(
        "SELECT related_id, value_bool FROM "
        f"'{(out / 'derived_fact.parquet').as_posix()}' "
        "WHERE fact = 'judgment_recorded_in_parcel_county' ORDER BY 1").fetchall()  # fmt: skip
    assert rows == [("36047-3", True), ("36061-1", True), ("36061-2", True)]
    got = duckdb.connect().execute(
        f"SELECT value_num FROM '{(out / 'derived_fact.parquet').as_posix()}' "
        "WHERE fact = 'counties_with_judgment_recorded'").fetchall()  # fmt: skip
    assert got == [(2.0,)]


def test_deeds_and_debts_timed_against_judgment_recordings_and_a_petition(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # j1 (recorded in 36061 on 2020-06-10) is recorded again on 2021-01-01; JOHN A SMITH's
    # deed out k1 (2020-09-01) falls between. He buys 36061-1 (k6) after the first recording,
    # and files a chapter 7 petition on 2021-04-01 that is discharged.
    _write(lake / "zz.court" / "judgment_lien_filing" / "1.parquet", [
        {"judgment_uid": "j1", "county_fips": "36061", "venue": "land_records",
         "filing_kind": "renewal", "filed_on": "2021-01-01", "instrument_uid": "jr2",
         "source_id": "zz.court"}])  # fmt: skip
    k = lake / "zz.deeds"
    _write(k / "instrument" / "1.parquet",
           [_inst("k6", "zz.deeds", "DEED", "2021-02-01", price=90000.0)])  # fmt: skip
    _write(k / "instrument_parcel" / "1.parquet",
           [{"instrument_uid": "k6", "parcel_uid": "36061-1"}])  # fmt: skip
    _write(k / "instrument_party" / "1.parquet", [
        {"instrument_uid": "k6", "party_id": "g3", "role": "grantor"},
        {"instrument_uid": "k6", "party_id": "g1", "role": "grantee"}])  # fmt: skip
    bk = lake / "us.zzb.rss"
    _write(bk / "court_case" / "0.parquet", [
        {"case_uid": "zzb:1", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 7", "filed_on": "2021-04-01"}])  # fmt: skip
    _write(bk / "party" / "0.parquet", [
        {"party_id": "b1", "raw_name": "Smith John A", "party_kind": "person",
         "org_name_norm": None}])  # fmt: skip
    _write(bk / "case_party" / "0.parquet",
           [{"case_uid": "zzb:1", "party_id": "b1", "role": "debtor"}])  # fmt: skip
    _write(bk / "docket_entry" / "0.parquet", [
        {"case_uid": "zzb:1", "entry_date": "2021-07-20",
         "text": "[BNC Certificate of Mailing - Order of Discharge]"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels", "zz.parcels2"], mortgage_sources=["zz.recorder"],
        court_sources=["zz.court"], registry_sources=["zz.sos"], deed_sources=["zz.deeds"],
        bankruptcy_sources=["us.zzb.rss"])  # fmt: skip
    facts = {r for r in _facts(out) if r[0] in (
        "parcel_acquired_days_after_judgment_recorded", "deed_between_judgment_filings",
        "lien_recorded_days_before_petition", "deed_days_before_petition")}  # fmt: skip
    assert facts == {
        F("deed_between_judgment_filings", ("instrument", "k1"), ("judgment", "j1"),
          "deed_between_judgment_filings.matched_parcel", num=_days("2020-06-10", "2020-09-01"),
          cites=("k1", "j1", "jr2")),
        F("deed_days_before_petition", ("instrument", "k1"), ("case", "zzb:1"),
          "deed_days_before_petition.matched_parcel", num=_days("2020-09-01", "2021-04-01"),
          cites=("k1", "zzb:1")),
        F("lien_recorded_days_before_petition", ("instrument", "i1"), ("case", "zzb:1"),
          "lien_recorded_days_before_petition.person_name",
          num=_days("2020-01-01", "2021-04-01"), cites=("i1", "zzb:1")),
        F("lien_recorded_days_before_petition", ("judgment", "j1"), ("case", "zzb:1"),
          "lien_recorded_days_before_petition.person_name",
          num=_days("2020-06-01", "2021-04-01"), cites=("j1", "zzb:1")),
        F("parcel_acquired_days_after_judgment_recorded", ("judgment", "j1"),
          ("parcel", "36061-1"), "parcel_acquired_days_after_judgment_recorded.matched_parcel",
          num=_days("2020-06-10", "2021-02-01"), cites=("j1", "36061-1", "k6")),
    }  # fmt: skip
    spec = _search("prepetition_lien_after_discharge")
    got = searches.run_search(spec, "out", tmp_path)
    found = (out / "searches" / "prepetition_lien_after_discharge.parquet").as_posix()
    rows = duckdb.connect().execute(
        f"SELECT debt_uid, case_uid, parcel_uid, days_before_petition FROM '{found}' "
        "ORDER BY ALL").fetchall()  # fmt: skip
    # i1 is open on JOHN A SMITH's three parcels (j1 is satisfied, so released: not listed).
    assert got["rows"] == len(rows) == 3
    assert rows == [("i1", "zzb:1", p, 456.0) for p in ("36047-3", "36061-1", "36061-2")]


def test_recorded_judgment_liens_get_a_lien_status(
    lake: Path, tmp_path: Path, config: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity.matching import resolve

    monkeypatch.setattr(resolve, "debt_kinds", derived_facts.debt_kinds)
    # j1 is satisfied (2021-03-15); j2, entered later in the same case, has no release, and
    # the court states releases from before it, so "no release found" means something.
    _write(lake / "zz.court" / "judgment" / "1.parquet", [
        {"judgment_uid": "j2", "case_uid": "c1", "source_id": "zz.court",
         "entered_on": "2021-05-01", "principal": 8000.0, "jurisdiction": "36061",
         "judgment_type": "default"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rows = duckdb.connect().execute(
        "SELECT lien_uid, lien_kind, parcel_uid, status, release_uid, release_problem, "
        "legal_form, CAST(amount AS DOUBLE), CAST(citations AS VARCHAR) "
        f"FROM '{(out / 'lien_status.parquet').as_posix()}' "
        "WHERE legal_form = 'court_judgment' ORDER BY ALL").fetchall()  # fmt: skip
    lots = ("36047-3", "36061-1", "36061-2")
    assert rows == [
        ("j1", "judgment", p, "release_matched", None, False, "court_judgment", 5000.0, '["j1"]')
        for p in lots
    ] + [
        ("j2", "judgment", p, "no_release_found", None, False, "court_judgment", 8000.0,
         '["j2"]') for p in lots
    ]  # fmt: skip
    # A run without mortgage sources still states its judgment liens.
    bare = tmp_path / "bare"
    run(lake, bare, ["zz.debts"], ["zz.parcels"], court_sources=["zz.court"])
    got = (
        duckdb.connect()
        .execute(
            "SELECT lien_uid, status, count(*) FROM "
            f"'{(bare / 'lien_status.parquet').as_posix()}' GROUP BY ALL ORDER BY ALL"
        )
        .fetchall()
    )
    assert got == [("j1", "release_matched", 3), ("j2", "no_release_found", 3)]


def test_a_mortgages_assignment_chain(lake: Path, tmp_path: Path, config: None) -> None:
    # FIRST BANK assigns M1 to MERS (A1); MERS records an assignment naming no assignee (A2).
    # FIRST BANK, M1's own lender, signs its release (R1): inside the chain.
    r = lake / "zz.recorder"
    _write(r / "instrument" / "1.parquet", [
        _inst("A1", "zz.recorder", "ASSIGNMENT", "2021-02-01"),
        _inst("A2", "zz.recorder", "ASSIGNMENT", "2021-03-01")])  # fmt: skip
    _write(
        r / "instrument_ref" / "1.parquet",
        [{"from_uid": a, "to_uid": "M1", "ref_type": "assigns"} for a in ("A1", "A2")],
    )
    _write(r / "party" / "1.parquet", [
        _party("AM", "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS INC", "org",
               "MORTGAGE ELECTRONIC REGISTRATION SYSTEMS")])  # fmt: skip
    _write(r / "instrument_party" / "1.parquet", [
        {"instrument_uid": "A1", "party_id": "LM1", "role": "assignor"},
        {"instrument_uid": "A1", "party_id": "AM", "role": "assignee"},
        {"instrument_uid": "A2", "party_id": "AM", "role": "assignor"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    facts = {
        r
        for r in _facts(out)
        if r[0] in ("mers_named", "assignment_names_assignee", "release_party_in_assignment_chain")
    }
    assert facts == {
        F("mers_named", ("instrument", "M1"), None, "mers_named", text="assignee; assignor",
          cites=("M1", "A1", "A2")),
        F("assignment_names_assignee", ("instrument", "M1"), ("instrument", "A1"),
          "assignment_names_assignee", yes=True, cites=("M1", "A1")),
        F("assignment_names_assignee", ("instrument", "M1"), ("instrument", "A2"),
          "assignment_names_assignee", yes=False, cites=("M1", "A2")),
        F("release_party_in_assignment_chain", ("instrument", "M1"), ("instrument", "R1"),
          "release_party_in_assignment_chain", yes=True, cites=("M1", "R1")),
    }  # fmt: skip


def test_a_lis_pendens_naming_an_earlier_holder_on_the_parcel(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # A lis pendens against JOHN A SMITH names OLD BANK (creditor of his tax lien i1, and
    # lender of M0 on 36061-2) and FIRST BANK (lender of M1 and M3). M2's lender is not named.
    d = lake / "zz.debts"
    _write(d / "instrument" / "1.parquet",
           [_inst("lp1", "zz.debts", "LIS_PENDENS", "2021-06-01")])  # fmt: skip
    _write(d / "party" / "1.parquet", [_party("f1", "FIRST BANK", "org", "FIRST BANK")])
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": "lp1", "party_id": "d1", "role": "debtor"},
        {"instrument_uid": "lp1", "party_id": "c9", "role": "other"},
        {"instrument_uid": "lp1", "party_id": "f1", "role": "other"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    facts = {r for r in _facts(out) if r[0] == "lis_pendens_names_prior_holder"}
    rule = "lis_pendens_names_prior_holder"

    def row(uid: str, on: str, doc: str, lot: str) -> tuple[Any, ...]:
        return F(rule, ("instrument", "lp1"), ("instrument", uid), f"{rule}.{doc}",
                 num=_days(on, "2021-06-01"), cites=("lp1", uid, lot))  # fmt: skip

    assert facts == {
        row("M0", "2018-01-01", "mortgage", "36061-2"),
        row("M1", "2021-01-15", "mortgage", "36061-2"),
        row("M3", "2021-05-20", "mortgage", "36061-2"),
        # i1 is on each of his parcels; the first parcel is cited
        row("i1", "2020-01-01", "tax_lien_state", "36047-3"),
    }
    spec = _search("lis_pendens_by_lien_holder")
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 1
    found = (out / "searches" / "lis_pendens_by_lien_holder.parquet").as_posix()
    got = (
        duckdb.connect()
        .execute(f"SELECT lis_pendens_uid, lien_uid, lien_doc_type, days_after_lien FROM '{found}'")
        .fetchall()
    )
    assert got == [("lp1", "i1", "tax_lien_state", 517.0)]


def test_releases_matched_to_no_lien(lake: Path, tmp_path: Path, config: None) -> None:
    # R1 releases M1 (matched: no row). R2 cites nothing and names no borrower, so no party
    # rule ties it; R3 cites a mortgage that is not loaded; R4 cites X1, a modification.
    r = lake / "zz.recorder"
    dated = (("R2", "2022-01-01"), ("R3", "2022-02-01"), ("R4", "2022-03-01"))
    _write(r / "instrument" / "1.parquet",
           [_inst(u, "zz.recorder", "RELEASE", on) for u, on in dated])  # fmt: skip
    lots = [{"instrument_uid": u, "parcel_uid": "36061-2"} for u, _ in dated]
    _write(r / "instrument_parcel" / "1.parquet", lots)
    _write(r / "instrument_ref" / "1.parquet", [
        {"from_uid": "R3", "to_uid": "GONE", "ref_type": "releases"},
        {"from_uid": "R4", "to_uid": "X1", "ref_type": "releases"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rule = "release_matches_no_lien"
    facts = {f for f in _facts(out) if f[0] == rule}
    assert facts == {
        F(rule, ("instrument", "R2"), None, f"{rule}.cites_none", yes=True, cites=("R2",)),
        F(rule, ("instrument", "R3"), ("instrument", "GONE"), f"{rule}.cites_unloaded",
          yes=True, cites=("R3", "GONE")),
        F(rule, ("instrument", "R4"), ("instrument", "X1"), f"{rule}.cites_loaded", yes=True,
          cites=("R4", "X1")),
    }  # fmt: skip
    spec = _search("unmatched_releases")
    assert searches.run_search(spec, "out", tmp_path)["rows"] == 3
    only = {**spec, "params": {"cites": "cites_unloaded"}}
    assert searches.run_search(only, "out", tmp_path)["rows"] == 1
    found = (out / "searches" / "unmatched_releases.parquet").as_posix()
    got = (
        duckdb.connect().execute(f"SELECT release_uid, cites, cited_uid FROM '{found}'").fetchall()
    )
    assert got == [("R3", "cites_unloaded", "GONE")]


def test_a_forced_sales_surplus_deadline_bid_and_junior_liens(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # s1 enforces M0 (2018) on 36061-2 and was held 2021-04-01: M1 (released only after the
    # sale) and M2 are junior; M3 was recorded after the sale. The list prints a claim on s1
    # resting on M1. s2 names no enforced lien, and its deadline comes from a rule set.
    _write(lake / "zz.debts" / "forced_sale" / "1.parquet", [
        {"sale_uid": "s1", "source_id": "zz.debts", "sale_type": "mortgage_judicial",
         "parcel_uid": "36061-2", "foreclosed_uid": "M0", "status": "held",
         "held_on": "2021-04-01", "winning_bid": 300000.0, "surplus_amount": 250000.0,
         "surplus_claim_deadline": "2021-07-01", "deadline_basis": "document"},
        {"sale_uid": "s2", "source_id": "zz.debts", "sale_type": "tax_deed",
         "parcel_uid": "36061-2", "status": "held", "held_on": "2021-04-01",
         "surplus_amount": 900.0, "surplus_claim_deadline": "2021-07-01",
         "deadline_basis": "rule_set"}])  # fmt: skip
    _write(lake / "zz.debts" / "surplus_claim" / "1.parquet", [
        {"sale_uid": "s1", "source_id": "zz.debts", "claimant_party_id": "p1",
         "filed_on": "2021-05-01", "basis_uid": "M1", "result": "pending"}])  # fmt: skip
    out = tmp_path / "derived" / "zz"
    _run(lake, out)
    sale = {f for f in _facts(out) if f[1] == "sale"}
    path = (out / "derived_fact.parquet").as_posix()
    got = duckdb.connect().execute(f"SELECT any_value(as_of) FROM '{path}'").fetchone()
    assert got is not None
    as_of = got[0]
    rel = ("instrument", "M0")
    assert sale == {
        F("days_to_surplus_deadline", ("sale", "s1"), None, "days_to_surplus_deadline.document",
          num=-_days("2021-07-01", as_of), cites=("s1",)),
        F("winning_bid_minus_debt", ("sale", "s1"), rel, "winning_bid_minus_debt",
          num=200000.0, cites=("s1", "M0")),
        F("surplus_minus_junior_liens", ("sale", "s1"), rel, "surplus_minus_junior_liens",
          num=50000.0, cites=("s1", "M0", "M1", "M2")),
        F("junior_liens_without_surplus_claim", ("sale", "s1"), rel,
          "junior_liens_without_surplus_claim", num=1.0, cites=("s1", "M0", "M1", "M2")),
    }  # fmt: skip

    # The saved search lists s1 while its printed deadline is far enough off (as_of, the
    # latest recording in the run, is the day before it).
    def found(days: int) -> int:
        spec = {**_search("surplus_with_junior_of_record"), "params": {"min_days_left": days}}
        return int(searches.run_search(spec, "ZZ", tmp_path / "derived")["rows"])

    assert (found(1), found(2)) == (1, 0)


def test_a_mortgage_recorded_the_same_day_as_the_deed_to_its_borrower(
    lake: Path, tmp_path: Path, config: None
) -> None:
    # k0 deeds 36061-2 to SMITH JOHN A on 2015-03-01. M6, recorded that day, has JOHN A SMITH
    # as borrower; M7, the same day, has RICHARD ROE (the grantor), so it is not tied.
    r = lake / "zz.recorder"
    _write(r / "instrument" / "1.parquet", [
        _inst(u, "zz.recorder", "MORTGAGE", "2015-03-01", amount=200000.0)
        for u in ("M6", "M7")])  # fmt: skip
    lots = [{"instrument_uid": u, "parcel_uid": "36061-2"} for u in ("M6", "M7")]
    _write(r / "instrument_parcel" / "1.parquet", lots)
    _write(r / "party" / "1.parquet", [_party("B6", "JOHN A SMITH"), _party("B7", "RICHARD ROE"),
                                       _party("L6", "HOME BANK", "org", "HOME BANK")])  # fmt: skip
    _write(r / "instrument_party" / "1.parquet", [
        {"instrument_uid": "M6", "party_id": "B6", "role": "borrower"},
        {"instrument_uid": "M7", "party_id": "B7", "role": "borrower"},
        {"instrument_uid": "M6", "party_id": "L6", "role": "lender"},
        {"instrument_uid": "M7", "party_id": "L6", "role": "lender"}])  # fmt: skip
    out = tmp_path / "out"
    _run(lake, out)
    rule = "mortgage_same_day_as_deed_to_borrower"
    assert {f for f in _facts(out) if f[0] == rule} == {
        F(rule, ("instrument", "M6"), ("instrument", "k0"), rule, yes=True,
          cites=("M6", "k0", "36061-2")),
    }  # fmt: skip
