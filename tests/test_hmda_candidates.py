"""HMDA loan records (us.ffiec.hmda_lar) and the candidate link from a recorded mortgage to
them (rule hmda.loan_candidate): the adapter on its recorded fixtures (loan-term columns only),
the rule's tests on synthetic documents, and a run over a small lake built from the Utah
County 2023 fixture and pseudonymous recorder rows."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.hmda_lar import (
    COLUMNS,
    HmdaError,
    HmdaLar,
    code,
    csv_url,
    filers_url,
    keep_columns,
    load_config,
    num,
)
from equity.adapters.http import PoliteClient
from equity.hmda_candidates import (
    MAX_LISTED,
    Doc,
    Loan,
    amount_band,
    lender_key,
    link,
    main,
    tract_test,
    years_for,
)
from equity.ingest import load_fetched
from equity.lake import export_part
from equity.schema.clock import fixed_clock
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate

AT = datetime(2026, 12, 14, tzinfo=UTC)
CLOCK = fixed_clock(AT)
DAY = date(2026, 12, 14)
FIX = Path(__file__).parent / "fixtures" / "adapters" / HmdaLar.source_id
UTAH = FIX / "year-2023_county-49049_limit-12.json"
DONLEY = FIX / "year-2018_county-48129_limit-12.json"
# Published columns that must never be loaded.
EXCLUDED = ("income", "debt_to_income_ratio", "applicant_credit_score_type", "applicant_age",
            "applicant_sex", "applicant_race-1", "applicant_ethnicity-1", "derived_race",
            "derived_sex", "derived_ethnicity", "denial_reason-1", "aus-1",
            "tract_minority_population_percent")  # fmt: skip


def _fetched(path: Path) -> Fetched:
    return Fetched(HmdaLar.source_id, path.as_uri(), AT, 200, path.read_bytes(),
                   "application/json")  # fmt: skip


def _loans(path: Path) -> list[dict[str, Any]]:
    return [dict(r.row) for r in HmdaLar().normalize(_fetched(path)) if r.table == "hmda_loan"]


# --- adapter ------------------------------------------------------------------------------------


def test_fixtures_hold_loan_terms_only() -> None:
    for path in (UTAH, DONLEY):
        data = json.loads(path.read_bytes())
        assert tuple(data["header"]) == COLUMNS
        assert not set(EXCLUDED) & set(data["header"])
        assert set(data["filers"]) == {r[1] for r in data["rows"]}


def test_normalize_utah_2023() -> None:
    rows = _loans(UTAH)
    assert len(rows) == 12
    first = rows[0]
    assert first["county_fips"] == "49049" and first["state"] == "UT"
    assert first["activity_year"] == 2023 and first["tract_vintage"] == "2020"
    assert first["respondent_name"] == "UNION HOME MORTGAGE CORP."
    assert first["loan_amount"] == 485000.0 and first["interest_rate"] == 6.75
    assert first["loan_term"] == 360 and first["intro_rate_period"] is None
    assert first["census_tract"] == "49049010121"
    assert not set(EXCLUDED) & set(first)
    assert len({r["loan_uid"] for r in rows}) == 12
    # loan_term published as NA is NULL, not zero
    assert any(r["loan_term"] is None for r in rows)


def test_normalize_2018_uses_2010_tracts() -> None:
    rows = _loans(DONLEY)
    assert rows and {r["tract_vintage"] for r in rows} == {"2010"}
    assert {r["activity_year"] for r in rows} == {2018}


def test_value_parsers() -> None:
    assert code("1111") == 1111 and code("NA") is None and code("") is None
    assert num("6.125") == 6.125 and num("Exempt") is None and num("NA") is None
    assert num("x") is None


def test_identical_rows_get_distinct_uids() -> None:
    data = json.loads(UTAH.read_bytes())
    data["rows"] = [data["rows"][0], data["rows"][0]]
    body = json.dumps(data).encode()
    fetched = Fetched(HmdaLar.source_id, "file://dup", AT, 200, body, "application/json")
    uids = [r.row["loan_uid"] for r in HmdaLar().normalize(fetched) if r.table == "hmda_loan"]
    assert len(uids) == 2 and uids[1] == uids[0] + ":2"


def test_fetch_drops_excluded_columns_offline() -> None:
    header = list(COLUMNS) + list(EXCLUDED)
    row = ["2023", "LEI1", "UT", "49049", "49049010121"] + ["1"] * (len(COLUMNS) - 5)
    row += ["secret"] * len(EXCLUDED)
    csv_text = ",".join(header) + "\n" + ",".join(row) + "\n"
    filers = json.dumps({"institutions": [{"lei": "LEI1", "name": "TEST LENDER LLC"},
                                          {"lei": "LEI9", "name": "OTHER BANK"}]})  # fmt: skip

    def transport(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        if url == filers_url(2023, "49049"):
            return 200, filers.encode(), "application/json"
        if url == csv_url(2023, "49049"):
            return 200, csv_text.encode(), "text/csv"
        return 404, b"", "text/plain"

    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    fetched = HmdaLar(client).fetch(FetchRequest({"year": "2023", "county": "49049"}))
    assert b"secret" not in fetched.content
    data = json.loads(fetched.content)
    assert data["filers"] == {"LEI1": "TEST LENDER LLC"}
    with pytest.raises(ValueError, match="year"):
        HmdaLar(client).fetch(FetchRequest({"year": "2017", "county": "49049"}))
    with pytest.raises(ValueError, match="county"):
        HmdaLar(client).fetch(FetchRequest({"year": "2023", "county": "49"}))
    with pytest.raises(HmdaError):
        keep_columns(b"activity_year,lei\n2023,X\n", None)


def test_config_and_partitions(tmp_path: Path) -> None:
    cfg = load_config()
    assert cfg["first_year"] >= 2018 and "49049" in cfg["counties"]
    parts = list(HmdaLar().partitions())
    assert len(parts) == len(cfg["counties"]) * (cfg["last_year"] - cfg["first_year"] + 1)
    bad = tmp_path / "hmda.yaml"
    bad.write_text("first_year: 2018\nlast_year: 2019\ncounties: ['4904']\n")
    with pytest.raises(ValueError, match="5-digit"):
        load_config(bad)
    bad.write_text("first_year: 2017\nlast_year: 2019\ncounties: []\n")
    with pytest.raises(ValueError, match="first_year"):
        load_config(bad)


def test_source_row() -> None:
    row = HmdaLar().source_row()
    assert row["kind"] == "loan_disclosure" and row["cost_model"] == "free"


# --- rule ---------------------------------------------------------------------------------------


def _doc(uid: str, keys: tuple[str, ...], recorded: date, amount: str | None = None,
         t20: tuple[str, ...] = (), t10: tuple[str, ...] = (),
         executed: date | None = None) -> Doc:  # fmt: skip
    return Doc(uid, "test.recorder", f"r-{uid}", "MORTGAGE", recorded, executed,
               Decimal(amount) if amount else None, keys, frozenset(t20),
               frozenset(t10))  # fmt: skip


def _loan(n: int, key: str, year: int, amount: float, tract: str | None) -> Loan:
    return Loan(f"l{n:03d}", f"{year}:49049:{n}", "us.ffiec.hmda_lar", key, year, tract, amount,
                {"activity_year": year, "interest_rate": 6.5, "loan_term": 360,
                 "loan_amount": amount, "census_tract": tract})  # fmt: skip


def test_lender_key() -> None:
    con = duckdb.connect()
    k = lender_key(con, "UNION HOME MORTGAGE CORP.")
    assert k == lender_key(con, "Union Home Mortgage Corp") == "UNIONHOMEMORTGAGE"
    fifth = lender_key(con, "Fifth Third Bank, National Association")
    assert fifth == lender_key(con, "FIFTH THIRD BANK NA") == "FIFTHTHIRDBANK"
    assert lender_key(con, "SMITH & SONS LLC") == lender_key(con, "SMITH AND SONS")
    assert lender_key(con, "GMFS LLC") != lender_key(con, "GMFS MORTGAGE LLC")


def test_years_and_amount_band() -> None:
    assert years_for(_doc("a", ("K",), date(2023, 6, 1))) == [2023]
    assert years_for(_doc("a", ("K",), date(2024, 2, 10))) == [2023, 2024]
    assert years_for(_doc("a", ("K",), date(2024, 1, 5), executed=date(2024, 1, 2))) == [2024]
    assert amount_band(Decimal("487500")) == 485000.0
    assert amount_band(Decimal("480000")) == 485000.0
    assert amount_band(Decimal("479999.99")) == 475000.0
    assert amount_band(Decimal("0")) is None and amount_band(None) is None


def test_tract_test() -> None:
    rel = {"49049010121": frozenset({"49049010100"})}
    d20 = _doc("a", ("K",), date(2023, 6, 1), t20=("49049010121",))
    assert tract_test(d20, 2023, rel) == (frozenset({"49049010121"}), "tract")
    assert tract_test(d20, 2020, rel) == (frozenset({"49049010100"}), "tract_2010_overlap")
    assert tract_test(d20, 2020, {}) == (None, "county")
    d10 = _doc("b", ("K",), date(2020, 6, 1), t20=("49049010121",), t10=("49049010199",))
    assert tract_test(d10, 2020, rel) == (frozenset({"49049010199"}), "tract")
    assert tract_test(_doc("c", ("K",), date(2023, 6, 1)), 2023, rel) == (None, "county")


def test_link_rule() -> None:
    loans = [_loan(1, "UHM", 2023, 485000.0, "49049010121"),
             _loan(2, "UHM", 2023, 485000.0, "49049010115"),
             _loan(3, "UHM", 2023, 135000.0, "49049010121"),
             _loan(4, "GMFS", 2023, 975000.0, None)]  # fmt: skip
    docs = [
        _doc("a", ("UHM",), date(2023, 6, 1), "487500", t20=("49049010121",)),  # 1 candidate
        _doc("b", ("UHM",), date(2023, 7, 1), "485000"),  # county level: loans 1 and 2
        _doc("c", ("GMFS", "MERS"), date(2023, 8, 1)),  # no amount, no tract: loan 4
        _doc("d", ("MERS",), date(2023, 9, 1)),  # searched, none
        _doc("e", ("UHM",), date(2019, 9, 1)),  # 2019 not loaded: no row
        _doc("f", (), date(2023, 9, 1)),  # no lender party: no row
        # a tract is required, and loan 4 publishes none
        _doc("g", ("GMFS",), date(2023, 8, 1), t20=("49049010219",)),
    ]
    rows = link(docs, loans, {}, "49049", DAY)
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r["instrument_uid"], []).append(r)
    assert set(by) == {"a", "b", "c", "d", "g"}
    a = by["a"][0]
    assert len(by["a"]) == 1 and a["candidates"] == 1 and a["loan_row_id"] == "l001"
    assert a["tract_basis"] == "tract" and a["parcel_tracts"] == "2020:49049010121"
    assert a["interest_rate"] == 6.5 and a["loan_candidate_of"] == 2
    assert sorted(r["loan_row_id"] for r in by["b"]) == ["l001", "l002"]
    assert {r["candidates"] for r in by["b"]} == {2} and by["b"][0]["tract_basis"] == "county"
    assert [r["loan_row_id"] for r in by["c"]] == ["l004"]
    assert by["c"][0]["lender_keys"] == "GMFS;MERS"
    assert by["d"][0]["candidates"] == 0 and by["d"][0]["loan_row_id"] is None
    assert by["d"][0]["years_searched"] == "2023"
    assert by["g"][0]["candidates"] == 0
    assert len({r["row_id"] for r in rows}) == len(rows)
    assert link(docs, loans, {}, "49049", DAY) == rows  # deterministic


def test_link_caps_listed_candidates() -> None:
    loans = [_loan(n, "BIG", 2023, 305000.0, None) for n in range(MAX_LISTED + 1)]
    rows = link([_doc("a", ("BIG",), date(2023, 6, 1))], loans, {}, "49049", DAY)
    assert len(rows) == 1 and rows[0]["candidates"] == MAX_LISTED + 1
    assert rows[0]["loan_row_id"] is None and rows[0]["interest_rate"] is None
    rows = link([_doc("a", ("BIG",), date(2023, 6, 1))], loans[:MAX_LISTED], {}, "49049", DAY)
    assert len(rows) == MAX_LISTED


# --- run over a small lake ----------------------------------------------------------------------


def _prov(source: str, key: str) -> dict[str, Any]:
    return {"source_record_id": f"sr-{key}", "source_id": source, "jurisdiction": "49049",
            "record_key": key, "source_uri": "file://test", "retrieved_at": AT,
            "content_sha256": "0" * 64}  # fmt: skip


def _copy(db: Path, table: str, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    ro = duckdb.connect(str(db), read_only=True)
    ro.execute(f"COPY {table} TO '{out.as_posix()}' (FORMAT PARQUET)")
    ro.close()


def _lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    db = tmp_path / "hmda.duckdb"
    con = connect(str(db))
    migrate(con, CLOCK)
    load_fetched(con, HmdaLar(), _fetched(UTAH), UTAH, CLOCK)
    con.close()
    export_part(db, lake / HmdaLar.source_id, "00000")
    rec = "test.recorder"
    db2 = tmp_path / "recorder.duckdb"
    con = connect(str(db2))
    migrate(con, CLOCK)
    load_rows(con, "source", [{"source_id": rec, "kind": "fixture", "jurisdiction": "49049",
                               "access_method": "fixture", "base_url": "file://test",
                               "terms_summary": "test", "cost_model": "free"}], CLOCK)  # fmt: skip
    docs = [("D1", "MORTGAGE", date(2023, 6, 1), Decimal("487500.00")),
            ("D2", "DEED_OF_TRUST", date(2023, 7, 1), None),
            ("D3", "DEED", date(2023, 7, 1), None)]  # fmt: skip
    load_rows(con, "instrument", [
        {"instrument_uid": u, "instrument_number": u, "doc_type_raw": t, "doc_type": t,
         "recorded_on": d, "principal_amount": a, **_prov(rec, u)}
        for u, t, d, a in docs], CLOCK)  # fmt: skip
    parties = [("P1", "TESTOWNER ONE", "person"), ("P2", "UNION HOME MORTGAGE CORP", "org"),
               ("P3", "GMFS, L.L.C.", "org")]  # fmt: skip
    load_rows(con, "party", [{"party_id": p, "raw_name": n, "party_kind": k, **_prov(rec, p)}
                             for p, n, k in parties], CLOCK)  # fmt: skip
    roles = [("D1", "P1", "borrower"), ("D1", "P2", "lender"), ("D2", "P1", "borrower"),
             ("D2", "P3", "beneficiary"), ("D3", "P2", "grantee")]  # fmt: skip
    load_rows(con, "instrument_party", [
        {"instrument_uid": u, "party_id": p, "role": r, "seq": 1, **_prov(rec, f"{u}-{p}")}
        for u, p, r in roles], CLOCK)  # fmt: skip
    load_rows(con, "instrument_parcel", [
        {"instrument_uid": "D1", "parcel_uid": "49049-TEST-1", "method": "index_parcel_id",
         "evidence": "{}", **_prov(rec, "D1-parcel")}], CLOCK)  # fmt: skip
    con.close()
    for table in ("instrument", "party", "instrument_party", "instrument_parcel"):
        _copy(db2, table, lake / rec / table / "00000.parquet")
    db3 = tmp_path / "points.duckdb"
    con = connect(str(db3))
    migrate(con, CLOCK)
    load_rows(con, "point_in_area", [{
        "row_id": "pia1", "rule_id": "area.point_in_polygon", "rule_version": "1",
        "computed_on": DAY, "subject_kind": "parcel", "subject_id": "49049-TEST-1",
        "subject_source_id": "test.parcels", "subject_row_id": "g1", "county_fips": "49049",
        "point_method": "server_centroid", "lon": -111.7, "lat": 40.3, "geo_type": "tract",
        "geoid": "49049010121", "boundary_row_id": "b1",
        "boundary_source_id": "us.census.tiger_tracts", "boundary_vintage": "tiger2024",
        "boundaries_loaded": 1}], CLOCK)  # fmt: skip
    con.close()
    _copy(db3, "point_in_area", lake / "us.census.tiger_tracts" / "point_in_area" / "49049.parquet")
    return lake


def test_run_writes_the_county_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake = _lake(tmp_path)
    assert main(["--county", "49049", "--lake", str(lake)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["hmda_loans"] == 12 and summary["documents"] == 2
    assert summary["one_candidate"] == 1 and summary["several"] == 1
    out = lake / HmdaLar.source_id / "mortgage_loan_candidate" / "49049.parquet"
    con = duckdb.connect()
    rows = con.execute(
        "SELECT instrument_uid, candidates, tract_basis, loan_amount, interest_rate, loan_term, "
        f"respondent_name FROM read_parquet('{out.as_posix()}') ORDER BY instrument_uid, "
        "loan_row_id"
    ).fetchall()
    con.close()
    d1 = [r for r in rows if r[0] == "D1"]
    assert d1 == [("D1", 1, "tract", 485000.0, 6.75, 360, "UNION HOME MORTGAGE CORP.")]
    d2 = [r for r in rows if r[0] == "D2"]
    assert len(d2) == 2 and {r[1] for r in d2} == {2} and {r[2] for r in d2} == {"county"}
    assert {r[6] for r in d2} == {"GMFS LLC"}
    assert main(["--county", "4904"]) == 2
