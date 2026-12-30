"""Saved searches for unusual links (docs/unusual_links.md): each finds the planted link, cites
the records behind it, and leaves out the namesake, the hub and the person already on the debt."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.rules import searches
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

R, B, P, C = (
    "oh.testcounty.liens",
    "oh.sos.businesses",
    "oh.testcounty.parcels",
    "oh.testcounty.civil",
)
Rows = list[dict[str, Any]]
World = dict[str, dict[str, Rows]]


def run(tmp: Path, name: str, world: World, **params: Any) -> Rows:
    write_sources(tmp / "lake", world)
    con = _index(tmp / "lake", tmp / "index.duckdb")
    spec = searches.load(searches.SEARCH_DIR / f"{name}.yaml")
    got = searches.run_index_search(spec, con, tmp / "out", {"state": "OH", **params})
    con.close()
    assert "skipped" not in got, got
    cur = duckdb.connect().execute(
        "SELECT * FROM read_parquet(?)", [(tmp / "out" / f"{name}.parquet").as_posix()]
    )
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def person(pid: str, name: str, addr: str | None = None) -> dict[str, Any]:
    return {
        "party_id": pid,
        "raw_name": f"TESTOWNER {name}",
        "party_kind": "person",
        "address_id": addr,
    }


def org(pid: str, name: str, addr: str | None = None) -> dict[str, Any]:
    return {**person(pid, name, addr), "party_kind": "org"}


def addr(aid: str, line: str, zip5: str = "45001") -> dict[str, Any]:
    return {"address_id": aid, "line1": f"{line} TEST ST", "city": "X", "state": "OH", "zip5": zip5}


def doc(uid: str, kind: str, on: str, **more: Any) -> dict[str, Any]:
    return {"instrument_uid": uid, "doc_type": kind, "recorded_on": on, **more}


def on_doc(uid: str, **roles: str) -> Rows:
    """on_doc("m1", d1="borrower"): party d1 is a borrower on m1."""
    return [{"instrument_uid": uid, "party_id": p, "role": r} for p, r in roles.items()]


def test_companies_in_debt_at_one_address(tmp_path: Path) -> None:
    world: World = {
        R: {
            "address": [addr("a1", "1"), addr("a2", "2"), addr("a3", "3")],
            "party": [
                org("c1", "ALPHA HOLDINGS LLC", "a1"), org("c2", "BETA VENTURES INC", "a1"),
                org("c1b", "ALPHA HOLDINGS L.L.C.", "a2"),  # one company twice is not two
                org("c3", "GAMMA WORKS LLC"), org("c4", "DELTA PAID LLC", "a2"),
            ],
            "instrument": [
                *(doc(f"j{i}", "JUDGMENT_LIEN", "2024-01-01") for i in range(1, 6)),
                doc("r5", "RELEASE", "2024-06-01"),
            ],
            "instrument_party": [
                *on_doc("j1", c1="debtor"), *on_doc("j2", c2="debtor"), *on_doc("j3", c1b="debtor"),
                *on_doc("j4", c3="debtor"), *on_doc("j5", c4="debtor"),
            ],
            "instrument_ref": [{"from_uid": "r5", "to_uid": "j5", "ref_type": "releases"}],
        },
        B: {  # the third company's address comes from the registry
            "address": [addr("a1", "1")],
            "business": [{"sos_id": "s3", "name": "TESTOWNER GAMMA WORKS LLC",
                          "principal_address_id": "a1"}],
        },
    }  # fmt: skip
    [row] = run(tmp_path, "debtor_companies_share_address", world)
    assert row["companies"] == 3 and row["debt_refs"] == [f"{R}:j1", f"{R}:j2", f"{R}:j4"]
    assert f"registry:{B}:s3" in row["address_from"]
    assert (
        run(tmp_path / "hub", "debtor_companies_share_address", world, max_names_at_address=1) == []
    )


@pytest.mark.parametrize(
    ("search", "kind", "role"),
    [("co_borrower_not_on_debt", "MORTGAGE", "borrower"),
     ("ucc_co_debtor_not_on_debt", "FIXTURE_FILING", "debtor")],
)  # fmt: skip
def test_the_other_signer(tmp_path: Path, search: str, kind: str, role: str) -> None:
    world: World = {R: {
        "party": [
            person("d1", "ALPHA SMITH"), person("b1", "ALPHA SMITH"), person("b2", "BETA JONES"),
            person("b3", "ALPHA Q SMITH"), person("b4", "ALPHA SMITH"), person("b5", "LATER WHITE"),
            person("n1", "ALPHA SMYTHE"), person("n2", "OMEGA GREEN"),
        ],
        "instrument": [
            doc("j1", "JUDGMENT_LIEN", "2024-01-01"), doc("m1", kind, "2018-01-01"),
            doc("m2", kind, "2025-01-01"), doc("m3", kind, "2018-01-01"),
        ],
        "instrument_party": [
            *on_doc("j1", d1="debtor"),
            # b3 is the debtor with a middle initial, not another person
            *on_doc("m1", b1=role, b2=role, b3=role),
            *on_doc("m2", b4=role, b5=role),  # signed after the debt
            *on_doc("m3", n1=role, n2=role),  # a similar name is not the debtor
        ],
        "instrument_parcel": [{"instrument_uid": u, "parcel_uid": "39001-1"} for u in ("j1", "m1")],
    }}  # fmt: skip
    rows = run(tmp_path, search, world)
    assert [(r["debt_ref"], r["document_ref"], r["other_ref"]) for r in rows] == [
        (f"{R}:j1", f"{R}:m1", f"{R}:b2")
    ]
    assert rows[0]["shares_parcel_with_debt"] and not rows[0]["document_released"]
    assert rows[0]["co_signers_under_name"] == 3  # b2, b3's fuller name and b5


def test_buyer_at_the_debtors_company_address(tmp_path: Path) -> None:
    world: World = {
        R: {
            "address": [addr("a1", "1"), addr("a9", "9")],
            "party": [
                person("d1", "ALPHA SMITH"), person("g1", "ALPHA SMITH"), org("e1", "BETA LLC",
                    "a1"),
                person("g2", "ALPHA SMITH"), org("e2", "GAMMA LLC", "a9"),
                person("g3", "ALPHA SMITH"), org("e3", "OMEGA LLC", "a1"),
            ],
            "instrument": [
                doc("j1", "JUDGMENT_LIEN", "2024-01-01"), doc("x1", "DEED", "2024-03-01"),
                doc("x2", "DEED", "2024-03-01"), doc("x3", "DEED", "2019-03-01"),
            ],
            "instrument_party": [
                *on_doc("j1", d1="debtor"), *on_doc("x1", g1="grantor", e1="grantee"),
                *on_doc("x2", g2="grantor", e2="grantee"),  # another address
                *on_doc("x3", g3="grantor", e3="grantee"),  # years before the debt
            ],
        },
        B: {
            "address": [addr("a1", "1"), addr("a9", "9")],
            "party": [person("o1", "ALPHA SMITH"), person("o2", "ALPHA SMITH")],
            "business": [
                {"sos_id": "s1", "name": "TESTOWNER WORKS LLC", "mailing_address_id": "a1"},
                {"sos_id": "s2", "name": "TESTOWNER AGENCY LLC", "mailing_address_id": "a9"},
            ],
            "business_role": [
                {"sos_id": "s1", "party_id": "o1", "role": "manager"},
                {"sos_id": "s2", "party_id": "o2",
                    "role": "registered_agent"},  # not a company of theirs
            ],
        },
    }  # fmt: skip
    [row] = run(tmp_path, "grantee_at_debtor_company_address", world)
    assert (row["deed_ref"], row["grantee_ref"], row["company_ref"], row["days_after_debt"]) == (
        f"{R}:x1", f"{R}:e1", f"{B}:s1", 60)  # fmt: skip


def test_debtors_who_keep_turning_up_together(tmp_path: Path) -> None:
    crowd = [person(f"z{i}", f"CROWD {'ABCDEFGHIJKL'[i] * 3}") for i in range(12)]
    docs = [f"m{i}" for i in range(1, 5)]
    world: World = {R: {
        "party": [person("d1", "ALPHA SMITH"), person("d2", "BETA JONES"),
                  person("d3", "ALPHA Q SMITH"), person("d4", "OMEGA GREEN"), *crowd],
        "instrument": [*(doc(f"j{i}", "JUDGMENT_LIEN", "2024-01-01") for i in range(1, 5)),
                       *(doc(u, "MORTGAGE", "2020-01-01") for u in docs)],
        "instrument_party": [
            *(r for i in range(1, 5) for r in on_doc(f"j{i}", **{f"d{i}": "debtor"})),
            *(r for u in docs[:3] for r in on_doc(u, d1="borrower", d2="borrower", d3="borrower")),
            *on_doc("m1", d4="borrower"),  # once is not repeatedly
            *on_doc("m4", d1="borrower", d4="borrower", **{f"z{i}": "borrower" for i in range(12)}),
        ],
    }}  # fmt: skip
    rows = run(tmp_path, "debtors_repeatedly_together", world)
    assert {(r["name_a"], r["name_b"], r["documents"]) for r in rows} == {
        ("TESTOWNER ALPHA SMITH", "TESTOWNER BETA JONES", 3),
        ("TESTOWNER ALPHA Q SMITH", "TESTOWNER BETA JONES", 3),
    }
    assert all(r["debts_together"] == 0 and len(r["document_refs"]) == 3 for r in rows)
    # a name on more documents than the limit (a bank, a builder) is not a pattern
    assert run(tmp_path / "hub", "debtors_repeatedly_together", world,
               max_documents_per_name=2) == []  # fmt: skip


PERMITS = "oh.testcity.permits"


def test_permit_owner_who_is_not_on_title(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.e2e import world as w

    monkeypatch.setitem(w.COLUMNS, "instrument_fact", {
        "source_id": "VARCHAR", "instrument_uid": "VARCHAR", "fact": "VARCHAR",
        "value_num": "DECIMAL(14,2)", "value_text": "VARCHAR", "source_field": "VARCHAR",
        "superseded_at": "TIMESTAMPTZ"})  # fmt: skip
    ids = ("w1", "w2", "w3")
    world: World = {
        R: {"party": [person("d1", "ALPHA SMITH")], "instrument": [doc("j1", "JUDGMENT_LIEN",
            "2024-01-01")],
            "instrument_party": on_doc("j1", d1="debtor")},
        PERMITS: {
            "party": [person(f"p{u}", "ALPHA SMITH") for u in ids],
            "instrument": [doc(u, "OTHER", "2025-01-01") for u in ids],
            "instrument_party": [*on_doc("w1", pw1="owner"), *on_doc("w2", pw2="owner"),
                                 *on_doc("w3", pw3="other")],  # the contractor
            "instrument_parcel": [{"instrument_uid": u, "parcel_uid": f"39001-{i}"}
                                  for i, u in enumerate(ids, 1)],
            "instrument_fact": [{"instrument_uid": u, "fact": "permit_status",
                "value_text": "issued",
                                 "source_field": "status"} for u in ids],
        },
        P: {
            "party": [org("o1", "BETA LLC"), person("o2", "SMITH ALPHA J"), org("o3", "GAMMA LLC")],
            "owner_snapshot": [{"party_id": f"o{i}", "parcel_uid": f"39001-{i}"}
                for i in (1, 2, 3)],
        },
    }  # fmt: skip
    [row] = run(tmp_path, "debtor_on_permit_for_others_land", world)
    assert (row["permit_ref"], row["owner_refs"]) == (f"{PERMITS}:w1", [f"{P}:o1"])
    assert row["was_owner_of_record"] is False


def test_debtor_company_with_a_benefit_plan(tmp_path: Path) -> None:
    f5500 = "us.dol.form5500"
    world: World = {
        R: {"address": [addr("a1", "1")],
            "party": [org("c1", "ALPHA WORKS LLC", "a1"), org("c2", "BETA WORKS LLC", "a1")],
            "instrument": [doc("j1", "JUDGMENT_LIEN", "2024-01-01"), doc("j2", "JUDGMENT_LIEN",
                "2024-01-01")],
            "instrument_party": [*on_doc("j1", c1="debtor"), *on_doc("j2", c2="debtor")]},
        f5500: {
            "address": [addr("a1", "1"), {**addr("a2", "2"), "state": "TX"}],
            "business": [
                {"sos_id": "EIN:000000001", "name": "Testowner Alpha Works, L.L.C.",
                    "mailing_address_id": "a1"},
                {"sos_id": "EIN:000000002", "name": "TESTOWNER BETA WORKS LLC",
                    "mailing_address_id": "a2"},
            ],
        },
    }  # fmt: skip
    [row] = run(tmp_path, "debtor_company_sponsors_plan", world)
    assert (row["debt_ref"], row["sponsor_ref"]) == (f"{R}:j1", f"{f5500}:EIN:000000001")
    assert row["same_zip"] and row["same_address"]


def test_garnishee_served_in_other_cases(tmp_path: Path) -> None:
    world: World = {
        R: {"party": [person("d1", "ALPHA SMITH")], "instrument": [doc("j1", "JUDGMENT_LIEN",
            "2024-01-01")],
            "instrument_party": on_doc("j1", d1="debtor")},
        C: {
            "party": [person("v1", "ALPHA SMITH"), org("g1", "SAVINGS BANK NA"), person("v2",
                "BETA JONES"),
                      org("g2", "SAVINGS BANK, N.A."), org("g3", "ONCE ONLY LLC")],
            "court_case": [{"case_uid": c, "court_id": "t", "filed_on": "2024-05-01"}
                for c in ("c1", "c2")],
            "case_party": [{"case_uid": c, "party_id": p, "role": r} for c, p, r in (
                ("c1", "v1", "defendant"), ("c1", "g1", "garnishee"), ("c1", "g3", "garnishee"),
                ("c2", "v2", "defendant"), ("c2", "g2", "garnishee"))],
        },
    }  # fmt: skip
    [row] = run(tmp_path, "garnishee_in_other_cases", world)
    assert (row["garnishee_ref"], row["case_ref"], row["debt_ref"], row["other_cases"]) == (
        f"{C}:g1", f"{C}:c1", f"{R}:j1", 1)  # fmt: skip


def test_two_names_together_on_title(tmp_path: Path) -> None:
    bk = "us.courtlistener.bankruptcy"
    names = {
        "c1": ("ALPHA J SMITH", "BETA K SMITH"), "c2": ("OMEGA GREEN", "DELTA GREEN"),
        "c3": ("ALPHA X SMITH", "BETA SMITH"), "c4": ("ALPHA J SMITH", "BETA K SMITH"),
    }  # fmt: skip
    courts = {"c1": "ohsb", "c2": "ohsb", "c3": "ohsb", "c4": "txsb"}
    world: World = {
        R: {"party": [person("d1", "GAMMA WHITE"), person("d2", "IOTA WHITE")],
            "instrument": [doc("j1", "JUDGMENT_LIEN", "2024-01-01")],
            "instrument_party": on_doc("j1", d1="debtor", d2="debtor")},
        bk: {
            "party": [person(f"{c}{i}", n) for c, ns in names.items() for i, n in enumerate(ns)],
            "court_case": [{"case_uid": c, "court_id": t, "case_type": "bk",
                "filed_on": "2024-05-01"}
                           for c, t in courts.items()],
            "case_party": [{"case_uid": c, "party_id": f"{c}{i}", "role": "debtor"}
                           for c in names for i in (0, 1)],
        },
        P: {
            "party": [person("o1", "SMITH ALPHA J"), person("o2", "SMITH BETA K"),
                      person("o3", "GREEN OMEGA"),  # only one of the two filers
                      person("o4", "WHITE GAMMA"), person("o5", "WHITE IOTA")],
            "owner_snapshot": [{"party_id": o, "parcel_uid": p} for o, p in (
                ("o1", "39001-1"), ("o2", "39001-1"), ("o3", "39001-2"),
                ("o4", "39001-3"), ("o5", "39001-3"))],
        },
    }  # fmt: skip
    rows = run(tmp_path, "two_debtors_co_own_parcel", world)
    # c3's middle initial conflicts and c4 is a Texas court: neither is a row
    assert [(r["record_ref"], r["basis"], r["parcel_uid"], r["same_initials"]) for r in rows] == [
        (f"{bk}:c1", "joint_bankruptcy", "39001-1", True),
        (f"{R}:j1", "recorded_debt", "39001-3", False),
    ]
