"""Saved searches over a run's claims, bankruptcy flags, derived facts and matches: paid once
and still owes, dismissed bankruptcy, creditors per debtor, unmatched by amount, split titles,
days-left bands, the review queue's order, seniors likely lower, debtor as plaintiff and role
holders of debtor companies who own parcels. Each runs on a hand-made run folder of
pseudonymized rows."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.rules import searches

SEARCHES = Path(__file__).parents[1] / "config" / "searches"

CLAIMS = (
    "claim_uid VARCHAR, claim_kind VARCHAR, source_id VARCHAR, debt_kind VARCHAR, "
    "is_claim BOOLEAN, released BOOLEAN, amount DOUBLE, claim_on DATE, person_ids VARCHAR[], "
    "creditor_names VARCHAR[]"
)


def _table(folder: Path, name: str, cols: str, rows: list[tuple[Any, ...]]) -> None:
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t ({cols})")
    if rows:
        con.executemany(f"INSERT INTO t VALUES ({', '.join('?' * len(rows[0]))})", rows)
    folder.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY t TO '{(folder / name).as_posix()}.parquet' (FORMAT PARQUET)")


def _run(tmp_path: Path, name: str, **params: Any) -> list[tuple[Any, ...]]:
    spec = searches.load(SEARCHES / f"{name}.yaml")
    spec["params"] = {**spec["params"], **params}
    res = searches.run_search(spec, "zz", tmp_path)
    assert "rows" in res, res
    out = (tmp_path / "zz" / "searches" / f"{name}.parquet").as_posix()
    return duckdb.connect().execute(f"SELECT * FROM '{out}'").fetchall()


def _run_folder(tmp_path: Path) -> Path:
    run = tmp_path / "zz"
    _table(run, "claims", CLAIMS, [
        # TESTOWNER ONE paid j1, still owes j2 (two creditors) and i3 (no creditor of record).
        ("j1", "judgment", "zz.court", "court_judgment", True, True, 4000.0, "2018-01-01",
         ["p1"], ["FIRST  BANK"]),
        ("j2", "judgment", "zz.court", "court_judgment", True, False, 50000.0, "2021-05-01",
         ["p1"], ["SECOND LENDER LLC", "first bank"]),
        ("i3", "instrument", "zz.rec", "tax_lien", True, False, 900.0, "2022-02-01",
         ["p1"], None),
        # TESTOWNER TWO owes j4 only; l5 is a compiled list row, a signal and not a claim.
        ("j4", "judgment", "zz.court", "court_judgment", True, False, 75000.0, "2019-03-01",
         ["p2"], ["THIRD CO"]),
        ("l5", "instrument", "zz.list", "compiled_list", False, True, 10.0, "2017-01-01",
         ["p2"], None),
    ])  # fmt: skip
    _table(run, "bankruptcy_flags",
           "person_id VARCHAR, case_uid VARCHAR, court_id VARCHAR, chapter VARCHAR, "
           "filed_on DATE, closed_on DATE, last_entry DATE, status VARCHAR, rule_id VARCHAR",
           [("p2", "bk1", "zzb", "7", "2020-01-10", None, "2020-06-01", "dismissed",
             "person_name"),
            ("p1", "bk2", "zzb", "13", "2023-01-10", None, None, "open", "person_name"),
           ])  # fmt: skip
    _table(run, "derived_fact",
           "subject_id VARCHAR, fact VARCHAR, value_bool BOOLEAN, value_num DOUBLE, "
           "value_text VARCHAR",
           [("i3", "instrument_unmatched", True, None, None),
            ("j4", "instrument_unmatched", True, None, None),
            ("j2", "instrument_unmatched", False, None, None),
            ("39001-1", "owner_tenancy", None, None, "life_estate"),
            ("39001-2", "owner_tenancy", None, None, "entireties"),
            ("39001-3", "owner_tenancy", None, None, "in_common")])  # fmt: skip
    _table(run, "matches",
           "instrument_uid VARCHAR, parcel_uid VARCHAR, decision VARCHAR",
           [("j2", "39001-1", "auto"), ("i3", "39001-1", "auto"), ("j2", "39001-2", "auto"),
            ("j4", "39001-3", "review")])  # fmt: skip
    return run


def test_paid_once_still_owes(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    got = _run(tmp_path, "paid_once_still_owes")
    assert [r[:5] for r in got] == [("p1", 1, date(2018, 1, 1), 2, 50900.0)]
    assert got[0][5:] == (["i3", "j2"], ["j1"])
    # p2's only released row is a signal, not a claim; the open total is a setting.
    assert _run(tmp_path, "paid_once_still_owes", min_open_amount=60000) == []


def test_bankruptcy_dismissed_open_claims(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    got = _run(tmp_path, "bankruptcy_dismissed_open_claims")
    # j4 (2019) predates p2's dismissed chapter 7 petition (2020); p1's case is open.
    assert [(r[0], r[6], r[12], r[14]) for r in got] == [("j4", "bk1", "dismissed", True)]
    assert {r[0] for r in _run(tmp_path, "bankruptcy_dismissed_open_claims",
                                statuses=["dismissed", "open"])} == {"j2", "i3", "j4"}  # fmt: skip


def test_creditors_per_debtor(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    # Names as written, case and spacing folded: FIRST BANK and SECOND LENDER LLC are j2's
    # creditors;
    # j1 is paid; i3 has no creditor of record.
    assert _run(tmp_path, "creditors_per_debtor") == [
        ("p1", 2, ["FIRST BANK", "SECOND LENDER LLC"], 2, 50900.0, 1)
    ]
    assert [r[0] for r in _run(tmp_path, "creditors_per_debtor", min_creditors=1)] == ["p1", "p2"]


def test_unmatched_by_amount(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    got = _run(tmp_path, "unmatched_by_amount")
    assert [(r[0], r[4]) for r in got] == [("j4", 75000.0), ("i3", 900.0)]
    assert [r[0] for r in _run(tmp_path, "unmatched_by_amount", min_amount=1000)] == ["j4"]


def test_split_title_debtor_parcels(tmp_path: Path) -> None:
    _run_folder(tmp_path)
    # 39001-2 is entireties (not in the default forms); 39001-3's only match is review.
    assert _run(tmp_path, "split_title_debtor_parcels") == [
        ("39001-1", "life_estate", 2, ["i3", "j2"])
    ]
    got = _run(tmp_path, "split_title_debtor_parcels", tenancy_forms=["entireties"])
    assert [r[0] for r in got] == ["39001-2"]


# The rest of the pack: days-left bands, review queue order, seniors likely lower, debtor as
# plaintiff, role holders of debtor companies who own parcels.
FACT = (
    "subject_kind VARCHAR, subject_id VARCHAR, related_id VARCHAR, fact VARCHAR, "
    "value_bool BOOLEAN, value_num DOUBLE, value_text VARCHAR"
)
FULL_CLAIMS = (
    "claim_uid VARCHAR, claim_kind VARCHAR, source_id VARCHAR, debt_kind VARCHAR, "
    "legal_form VARCHAR, is_claim BOOLEAN, released BOOLEAN, amount DOUBLE, claim_on DATE, "
    "debtor_party_ids VARCHAR[], person_ids VARCHAR[], creditor_names VARCHAR[], "
    "case_type VARCHAR, nature_of_suit VARCHAR"
)
SOL = [  # state, enforce years, lien years, renewable, renewal years, keeps priority, ...
    ("NY", 20, 10, True, None, None, "TEST STATUTE", "accepted unverified research", "unverified"),
]


def _claim(uid: str, kind: str, on: str | None, amount: float, parties: list[str],
           released: bool = False, claim_kind: str = "judgment",
           legal_form: str = "court_judgment") -> tuple[Any, ...]:  # fmt: skip
    return (uid, claim_kind, "zz.court", kind, legal_form, True, released, amount, on, parties,
            ["person-" + p for p in parties], ["TESTCREDITOR BANK"], "CIVIL", None)  # fmt: skip


def _spec_run(tmp_path: Path, run: str, name: str, **params: Any) -> list[dict[str, Any]]:
    spec = searches.load(SEARCHES / f"{name}.yaml")
    spec["params"] = {**spec["params"], **params}
    res = searches.run_search(spec, run, tmp_path)
    assert "rows" in res, res
    out = (tmp_path / run / "searches" / f"{name}.parquet").as_posix()
    cur = duckdb.connect().execute(f"SELECT * FROM '{out}'")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def test_sol_rules_keep_confirmed_entries_with_their_verification(tmp_path: Path) -> None:
    (tmp_path / "sol.yaml").write_text(
        "states:\n"
        "  NY: {judgment_enforceable_years: 20, lien_years: 10, statute: S1,\n"
        "       confirmed_by: 'TESTOWNER: accepted unverified research'}\n"
        "  OH: {judgment_enforceable_years: 5, statute: S2, confirmed_by: 'TESTOWNER 2026'}\n"
        "  PA: {lien_years: 5, statute: S3, confirmed_by: null}\n"
    )  # fmt: skip
    got = {r[0]: (r[1], r[2], r[8]) for r in searches.sol_rules(tmp_path)}
    # PA has no confirmer: it does not count, so no clock runs for it.
    assert got == {"NY": (20, 10, "unverified"), "OH": (5, None, "confirmed")}


def test_days_left_bands(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(searches, "sol_rules", lambda config_dir=None: SOL)
    for run in ("ny", "zz"):
        _table(tmp_path / run, "claims", FULL_CLAIMS, [
            _claim("k1", "court_judgment", "2001-01-10", 9000.0, ["p1"]),  # both clocks past
            # lien clock ends 2027-03-01 (76 days after as_of), enforce clock 2037
            _claim("k2", "recorded_judgment_or_lien", "2017-03-01", 40000.0, ["p2"],
                   legal_form="recorded_lien", claim_kind="instrument"),
            _claim("k3", "tax_lien", "2001-01-10", 500.0, ["p3"]),  # not a judgment kind
            _claim("k4", "court_judgment", "2001-01-10", 800.0, ["p4"], released=True),
            _claim("k5", "court_judgment", None, 700.0, ["p5"]),  # no date, no clock
        ])  # fmt: skip
    got = _spec_run(tmp_path, "ny", "days_left_bands", as_of="2026-12-15")
    assert [(r["claim_uid"], r["clock"], r["band"], r["days_left"]) for r in got] == [
        ("k1", "lien", "past", -5818),
        ("k1", "enforce", "past", -2165),
        ("k2", "lien", "within", 76),
        ("k2", "enforce", "current", 3729),
    ]
    assert {(r["state"], r["verification"], r["statute"]) for r in got} == {
        ("NY", "unverified", "TEST STATUTE")
    }
    assert str(got[2]["deadline"]) == "2027-03-01"
    # Bands and the window are settings; as_of defaults to the day the search runs.
    got = _spec_run(tmp_path, "ny", "days_left_bands", as_of="2026-12-15", within_days=30,
                    bands=["within", "current"])  # fmt: skip
    assert [(r["claim_uid"], r["clock"], r["band"]) for r in got] == [
        ("k2", "lien", "current"), ("k2", "enforce", "current")]  # fmt: skip
    assert {r["claim_uid"] for r in _spec_run(tmp_path, "ny", "days_left_bands")} == {"k1", "k2"}
    # A run that is no state with a clock in config/sol.yaml gets no rows.
    assert _spec_run(tmp_path, "zz", "days_left_bands", as_of="2026-12-15") == []


def test_review_by_value_puts_rows_with_facts_first(tmp_path: Path) -> None:
    run = tmp_path / "zz"
    cols = ("debtor_party_id VARCHAR, debtor_name VARCHAR, instrument_uid VARCHAR, "
            "owner_party_id VARCHAR, owner_name VARCHAR, parcel_uid VARCHAR, "
            "parcel_value DOUBLE, principal_amount DOUBLE, category VARCHAR, rule_id VARCHAR, "
            "source_id VARCHAR, recorded_on DATE, owners_with_name_in_zip BIGINT")  # fmt: skip

    def q(n: int, value: float) -> tuple[Any, ...]:
        return (f"d{n}", f"TESTOWNER {n}", f"i{n}", f"o{n}", f"TESTOWNER {n}", f"39001-{n}",
                value, 1000.0 * n, "different", "person_name_zip", "zz.rec", "2020-01-01",
                1)  # fmt: skip

    _table(run, "review_queue", cols, [q(1, 500000), q(2, 100000), q(3, 50000), q(4, 10000),
                                       q(5, 20000)])  # fmt: skip
    _table(
        run,
        "person_of",
        "party_id VARCHAR, person_id VARCHAR",
        [(f"d{n}", f"P{n}") for n in range(1, 6)],
    )
    _table(
        run,
        "person_reach",
        "person_id VARCHAR, parcel_uid VARCHAR, strength VARCHAR",
        [("P4", "39001-4", "auto"), ("P5", "39001-5", "review"), ("P1", "39001-9", "auto")],
    )
    _table(run, "derived_fact", FACT, [
        ("instrument", "i2", "39001-2", "deed_out_days_after_lien", None, 30.0, None),
        ("instrument", "i3", "39001-3", "deed_out_days_after_lien", None, 40.0, None),
        ("instrument", "i3", "39001-3", "lien_recorded_during_debtor_ownership", True, None,
         None),
        ("instrument", "i3", "39001-3", "release_after_deed_out", False, None, None),
    ])  # fmt: skip
    got = _spec_run(tmp_path, "zz", "review_by_value")
    # The lead parcel (an auto chain reaches it), then the survived-sale facts, then a deed
    # out after the debt, then parcel value; P5's reach is review only.
    assert [(r["parcel_uid"], r["parcel_reached_auto"], r["may_have_survived_sale"],
             r["deeded_after_debt"], r["deed_out_days_after_lien"], r["value_rank"])
            for r in got] == [
        ("39001-4", True, False, False, None, 5),
        ("39001-3", False, True, True, 40, 3),
        ("39001-2", False, False, True, 30, 2),
        ("39001-1", False, False, False, None, 1),
        ("39001-5", False, False, False, None, 4),
    ]  # fmt: skip
    got = _spec_run(tmp_path, "zz", "review_by_value", min_value=60000)
    assert [r["parcel_uid"] for r in got] == ["39001-2", "39001-1"]


def test_seniors_likely_lower(tmp_path: Path) -> None:
    run = tmp_path / "zz"
    _table(run, "claims", FULL_CLAIMS, [
        _claim("c1", "court_judgment", "2023-01-01", 9000.0, ["p1"]),
        _claim("c2", "court_judgment", "2023-01-01", 9000.0, ["p2"]),
    ])  # fmt: skip
    _table(
        run,
        "matches",
        "instrument_uid VARCHAR, parcel_uid VARCHAR, decision VARCHAR",
        [("c1", "39001-1", "auto"), ("c2", "39001-2", "review")],
    )
    _table(run, "lien_status",
           "lien_uid VARCHAR, lien_kind VARCHAR, parcel_uid VARCHAR, status VARCHAR, "
           "amount DECIMAL(14, 2), amount_basis VARCHAR, restricted BOOLEAN, as_of DATE", [
               ("S1", "instrument", "39001-1", "no_release_found", 200000, "actual", False,
                "2026-12-01"),
               ("S2", "instrument", "39001-1", "releases_not_loaded", 150000, "actual", False,
                "2026-12-01"),
               ("S3", "instrument", "39001-1", "no_release_found", 90000, "actual", False,
                "2026-12-01"),
               ("S4", "instrument", "39001-1", "no_release_found", 80000, "actual", False,
                "2026-12-01"),
               ("S5", "instrument", "39001-1", "release_matched", 70000, "actual", False,
                "2026-12-01"),
               ("S6", "instrument", "39001-2", "no_release_found", 60000, "actual", False,
                "2026-12-01"),
           ])  # fmt: skip

    def age(uid: str, days: float) -> tuple[Any, ...]:
        return ("instrument", uid, None, "lien_age_days", None, days, None)

    _table(run, "derived_fact", FACT, [
        age("c1", 1000), age("c2", 1000), age("S1", 5000), age("S2", 2000), age("S3", 2000),
        age("S4", 500), age("S5", 6000), age("S6", 9000),
        ("instrument", "S1", None, "days_past_maturity", None, 120.0, None),
        ("instrument", "S2", "R1", "mortgage_later_instrument", None, None, "partial_release"),
        ("instrument", "S2", "X1", "mortgage_later_instrument", None, None, "modifies"),
        ("instrument", "S4", "R2", "mortgage_later_instrument", None, None, "partial_release"),
    ])  # fmt: skip
    got = _spec_run(tmp_path, "zz", "seniors_likely_lower", min_age_days=3653)
    # S3 is senior but shows no sign; S4 is junior to c1; S5 is released; S6's parcel is
    # matched for review only.
    assert [(r["lien_uid"], r["status"], r["mortgage_age_days"], r["days_past_maturity"],
             r["partial_releases"], r["partial_release_uids"], r["junior_claim_uids"])
            for r in got] == [
        ("S2", "releases_not_loaded", 2000, None, 1, "R1", ["c1"]),
        ("S1", "no_release_found", 5000, 120, 0, None, ["c1"]),
    ]  # fmt: skip
    got = _spec_run(tmp_path, "zz", "seniors_likely_lower", decisions=["auto", "review"])
    assert [r["lien_uid"] for r in got] == ["S2", "S6", "S1"]


def test_debtor_is_plaintiff(tmp_path: Path) -> None:
    run = tmp_path / "zz"
    _table(run, "claims", FULL_CLAIMS, [
        _claim("c1", "court_judgment", "2022-01-01", 5000.0, ["pA"]),
        _claim("j9", "court_judgment", "2021-01-01", 20000.0, ["pX"]),
        _claim("j8", "court_judgment", "2020-01-01", 30000.0, ["pY"], released=True),
        _claim("i6", "recorded_judgment_or_lien", "2020-01-01", 70000.0, ["pZ"],
               claim_kind="instrument", legal_form="recorded_lien"),
    ])  # fmt: skip
    _table(run, "person_of", "party_id VARCHAR, person_id VARCHAR", [("pA", "PA1")])
    _table(run, "derived_fact", FACT, [
        ("party", "pA", "j9", "debtor_named_as_creditor", None, None, "creditor_of_record"),
        ("party", "pA", "j8", "debtor_named_as_creditor", None, None, "creditor_of_record"),
        ("party", "pB", "i6", "debtor_named_as_creditor", None, None, "creditor_of_record"),
        ("party", "pB", "m7", "debtor_named_as_creditor", None, None, "lender"),
    ])  # fmt: skip
    got = _spec_run(tmp_path, "zz", "debtor_is_plaintiff")
    # j8 is satisfied; i6 is a recorded lien, not a court judgment; m7 is a mortgage.
    assert [(r["debtor_party_id"], r["person_id"], r["judgment_uid"], r["judgment_amount"],
             r["judgment_debtor_party_ids"], r["own_open_claims"], r["own_open_amount"])
            for r in got] == [("pA", "PA1", "j9", 20000.0, ["pX"], 1, 5000.0)]  # fmt: skip
    got = _spec_run(tmp_path, "zz", "debtor_is_plaintiff", include_released=True)
    assert [r["judgment_uid"] for r in got] == ["j8", "j9"]


def test_registered_agent_owns_parcels(tmp_path: Path) -> None:
    run = tmp_path / "zz"
    _table(run, "claims", FULL_CLAIMS, [
        _claim("c1", "court_judgment", "2022-01-01", 45000.0, ["d1"]),
        _claim("c2", "court_judgment", "2022-01-01", 9000.0, ["d2"]),
    ])  # fmt: skip
    _table(run, "debtor_companies",
           "debtor_party_id VARCHAR, debtor_name VARCHAR, sos_id VARCHAR, "
           "business_name VARCHAR, rule_id VARCHAR, decision VARCHAR, ambiguous BOOLEAN", [
               ("d1", "TESTCO LLC", "S1", "TESTCO LLC", "org_name_registry", "auto", False),
               ("d2", "TESTOWNER DEBTOR", "S2", "TESTCO TWO LLC", "person_officer_address",
                "auto", False),
           ])  # fmt: skip
    people = [
        ("S1", "registered_agent", "h1", "TESTOWNER AGENT", "AGENT TESTOWNER"),
        ("S1", "member", "h2", "TESTOWNER MEMBER", "MEMBER TESTOWNER"),
        ("S1", "organizer", "h3", "TESTOWNER ORGANIZER", "ORGANIZER TESTOWNER"),
        ("S2", "manager", "h4", "TESTOWNER DEBTOR", "DEBTOR TESTOWNER"),
    ]
    # h1's name is the registered agent of eleven more entities: a hub agent.
    people += [(f"X{n}", "registered_agent", f"x{n}", "TESTOWNER AGENT", "AGENT TESTOWNER")
               for n in range(11)]  # fmt: skip
    _table(
        run,
        "company_people",
        "sos_id VARCHAR, role VARCHAR, party_id VARCHAR, name VARCHAR, name_key VARCHAR",
        people,
    )
    edges = []
    for h, n in (("h1", 1), ("h2", 2), ("h3", 3), ("h4", 4)):
        edges += [(f"officer:{h}", f"owner:o{n}", "officer_owner", "officer_name_address", "auto"),
                  (f"owner:o{n}", f"parcel:39001-{n}", "owns", "owner_roll", "auto")]  # fmt: skip
    _table(
        run,
        "graph_edges",
        "src VARCHAR, dst VARCHAR, link VARCHAR, rule_id VARCHAR, decision VARCHAR",
        edges,
    )
    got = _spec_run(tmp_path, "zz", "registered_agent_owns_parcels")
    # h1 is a hub agent (12 entities), h3 an organizer (not in roles), and d2 is a person
    # debtor linked to a company it runs: its parcels are its own matches.
    assert [(r["debtor_party_id"], r["sos_id"], r["officer_party_id"], r["roles"],
             r["agent_entities"], r["parcel_uid"], r["debtor_open_amount"]) for r in got] == [
        ("d1", "S1", "h2", ["member"], 0, "39001-2", 45000.0)]  # fmt: skip
    got = _spec_run(tmp_path, "zz", "registered_agent_owns_parcels", max_agent_entities=20)
    assert [(r["officer_party_id"], r["agent_entities"]) for r in got] == [("h1", 12), ("h2", 0)]
