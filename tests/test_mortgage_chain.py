"""equity.mortgage_chain: every mortgage of a recorder and the documents that name it."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import mortgage_chain as mc

SRC = "xx.test.or"
ROLL = "xx.test.parcels"
CITES = """sources:
  xx.test.or:
    field: legal_desc_raw
    book_page: "\\\\bOR\\\\s*(\\\\d+)\\\\s*PG\\\\s*(\\\\d+)"
    instrument: "(?:\\\\bCLERK\\\\s*#?|&)\\\\s*#?\\\\s*(\\\\d{6,})"
    ref_types: {RELEASE: releases}
"""

# uid, doc_type, doc_type_raw, recorded_on, number, book, page, legal text, maturity, superseded
INST: list[tuple[str | None, ...]] = [
    ("L1", "MORTGAGE", "MTG", "2008-01-10", "200800000001", "100", "10", "LT 1 BLK A TESTSUB",
     "2013-01-10", None),
    ("R1", "RELEASE", "SAT", "2015-03-01", "201500000011", "200", "1", "OR 100 PG 10", None, None),
    ("A1", "ASSIGNMENT", "ASG", "2010-01-01", "201000000012", "150", "1",
     "CLERK #200800000001", None, None),
    ("M1", "MODIFICATION", "MOD", "2012-01-01", "201200000013", "170", "1", "OR 100 PG 10",
     None, None),
    ("X1", "OTHER", "AGR", "2009-01-01", "200900000014", "130", "1", "OR 0100 PG 0010", None,
     None),
    ("E1", "RELEASE", "SAT", "2007-01-01", "200700000015", "90", "1", "OR 100 PG 10", None, None),
    ("L2", "MORTGAGE", "MTG", "2009-05-05", "200900000002", "120", "5", "LT 2 BLK B TESTSUB",
     None, None),
    ("R2", "RELEASE", "SAT", "2016-01-01", "201600000021", "210", "1", "OR 120 OG 5", None, None),
    ("U2", "RELEASE", "SAT", "2017-01-01", "201700000022", "220", "1", "", None, None),
    ("U0", "RELEASE", "SAT", "2008-06-01", "200800000023", "110", "1", None, None, None),
    ("R3", "RELEASE", "SAT", "2018-01-01", "201800000024", "230", "1", "OR 999 PG 1", None, None),
    ("L4", "MORTGAGE", "MTG", "2011-02-02", "201100000003", "140", "2", "LT 2 BLK B TESTSUB",
     None, None),
    ("D0", "DEED", "D", "2009-05-01", "200900000031", "119", "9", "LT 2 BLK B TESTSUB", None,
     None),
    ("D1", "DEED", "D", "2013-01-01", "201300000032", "180", "1", "LT 2 BLK B TESTSUB", None,
     None),
    ("D2", "DEED", "D", "2014-01-01", "201400000033", "190", "1", "LT 9 TESTSUB", None, None),
    ("L3", "MORTGAGE", "MTG", "2010-03-03", "201000000004", "150", "3", "LT 3 TESTSUB", None,
     None),
    ("S3", "RELEASE", "SAT", "2019-01-01", "201900000041", "240", "1", "OR 150 PG 3", None,
     "2026-01-01 00:00:00"),
    ("L5", "MORTGAGE", "MTG", "2020-01-01", "202000000005", "300", "1", "LT 5 TESTSUB", None,
     None),
]  # fmt: skip

# instrument uid, party id, role, seq
IP = [
    ("L1", "P_A", "borrower", 1), ("L1", "P_L1", "lender", 2),
    ("L2", "P_B", "borrower", 1), ("L2", "P_L2", "lender", 2),
    ("L4", "P_B", "borrower", 1), ("L4", "P_L2", "lender", 2),
    ("R2", "P_B", "debtor", 1), ("R2", "P_L2", "creditor", 2),
    ("U2", "P_B", "debtor", 1), ("U2", "P_L2", "creditor", 2),
    ("U0", "P_B", "debtor", 1), ("U0", "P_L2", "creditor", 2),
    ("R3", "P_B", "debtor", 1), ("R3", "P_L2", "creditor", 2),
    ("D0", "P_L2", "grantor", 1), ("D0", "P_B", "grantee", 2),
    ("D1", "P_B", "grantor", 1), ("D1", "P_C", "grantee", 2),
    ("D2", "P_B", "grantor", 1), ("D2", "P_C", "grantee", 2),
    ("L3", "P_G", "borrower", 1), ("L3", "P_BANK", "lender", 2),
]  # fmt: skip
PARTY = [
    ("P_A", "TESTOWNER ALPHA"), ("P_L1", "TESTLENDER ONE"), ("P_B", "TESTOWNER BETA"),
    ("P_L2", "TESTLENDER TWO"), ("P_C", "TESTBUYER CHARLIE"), ("P_G", "TESTOWNER GAMMA"),
    ("P_BANK", "TESTBANK NA"),
]  # fmt: skip


def _q(v: Any) -> str:
    if v is None:
        return "NULL"
    return str(v) if isinstance(v, int) else "'" + str(v).replace("'", "''") + "'"


def _write(con: duckdb.DuckDBPyConnection, lake: Path, sid: str, table: str, cols: str,
           rows: list[tuple[Any, ...]], select: str = "*") -> None:  # fmt: skip
    d = lake / sid / table
    d.mkdir(parents=True, exist_ok=True)
    vals = ", ".join("(" + ", ".join(_q(v) for v in r) + ")" for r in rows)
    sql = f"SELECT {select} FROM (VALUES {vals}) t({cols})"
    con.execute(f"COPY ({sql}) TO '{(d / 'part.parquet').as_posix()}' (FORMAT PARQUET)")


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path]:
    lake, cfg = tmp_path / "lake", tmp_path / "config"
    cfg.mkdir()
    (cfg / "claim_citations.yaml").write_text(CITES, encoding="utf-8")
    con = duckdb.connect()
    _write(con, lake, SRC, "instrument",
           "instrument_uid, doc_type, doc_type_raw, recorded_on, instrument_number, book, page, "
           "legal_desc_raw, maturity_date, superseded_at", INST,
           f"* REPLACE (CAST(recorded_on AS DATE) AS recorded_on, CAST(maturity_date AS DATE) "
           f"AS maturity_date, CAST(superseded_at AS TIMESTAMP) AS superseded_at), "
           f"'{SRC}' AS source_id")  # fmt: skip
    _write(con, lake, SRC, "instrument_party", "instrument_uid, party_id, role, seq", IP)
    _write(con, lake, SRC, "party", "party_id, raw_name", PARTY)
    # The roll: the owner's name in another word order, two tax years, a parcel elsewhere.
    _write(con, lake, ROLL, "owner_snapshot", "parcel_uid, party_id",
           [("99001-P1", "O1"), ("99002-P9", "O1"), ("99001-P2", "O2")])  # fmt: skip
    _write(con, lake, ROLL, "party", "party_id, raw_name",
           [("O1", "ALPHA TESTOWNER"), ("O2", "TESTOWNER ZETA")])  # fmt: skip
    _write(con, lake, ROLL, "parcel_assessment",
           "parcel_uid, tax_year, appraised_total, homestead",
           [("99001-P1", 2025, 100000.0, False), ("99001-P1", 2026, 150000.0, True)])  # fmt: skip
    return lake, cfg


def _run(setup: tuple[Path, Path], **kw: Any) -> dict[str, dict[str, Any]]:
    lake, cfg = setup
    rows = mc.chains(duckdb.connect(), lake, SRC, date(2006, 1, 1), date(2016, 12, 31),
                     config_dir=cfg, **kw)  # fmt: skip
    return {r["instrument_uid"]: r for r in rows}


def test_cited_documents_by_type(setup: tuple[Path, Path]) -> None:
    r = _run(setup, roll=ROLL, county="99001")
    assert set(r) == {"L1", "L2", "L3", "L4"}  # L5 is after the range
    one = r["L1"]
    assert one["borrowers"] == "TESTOWNER ALPHA" and one["lenders"] == "TESTLENDER ONE"
    assert (one["cited_release_n"], one["cited_release"]) == (1, "201500000011 (2015-03-01)")
    assert one["cited_assignment"] == "201000000012 (2010-01-01)"
    assert one["cited_modification_n"] == 1
    # Another type shows its raw code; a citing document recorded before the loan is ignored.
    assert one["cited_other"] == "AGR 200900000014 (2009-01-01)"
    assert one["cited_lis_pendens_n"] == 0 and one["cited_lis_pendens"] is None
    assert one["maturity_plus_5y"] == date(2018, 1, 10)
    assert one["recorded_plus_20y"] == date(2028, 1, 10)
    assert one["index_through"] == date(2020, 1, 1)
    assert one["years_since_recorded"] == 12.0
    # The latest tax year, homestead flag; the parcel in another county is not listed.
    assert one["owner_parcels"] == "99001-P1 (150000 appraised 2026, homestead)"
    assert one["owner_parcels_n"] == 1


def test_loose_uncited_and_deeds(setup: tuple[Path, Path]) -> None:
    two = _run(setup)["L2"]
    assert two["cited_release_n"] == 0
    # "OR 120 OG 5": the pattern misses it, the loose rule reads the two numbers.
    assert two["loose_text"] == "RELEASE 201600000021 (2016-01-01)"
    # U2 names both parties and cites nothing. Not R2 (loose), U0 (before the loan) or R3
    # (cites another record).
    assert two["uncited_same_parties"] == "RELEASE 201700000022 (2017-01-01)"
    assert two["uncited_same_parties_n"] == 1
    assert two["same_parties_other_loans"] == "201100000003 (2011-02-02)"
    # The seller (the lender) deeded to the borrower four days before.
    assert two["deed_in"] == "200900000031 (2009-05-01)" and two["deed_in_from_lender"]
    assert (two["deeds_out_n"], two["deeds_out_same_legal_n"]) == (2, 1)
    assert two["owner_parcels_n"] == 0 and two["owner_parcels"] is None
    # A superseded release does not count.
    assert _run(setup)["L3"]["cited_release_n"] == 0
    assert not _run(setup)["L1"]["deed_in_from_lender"]


def test_loose_instrument_number(setup: tuple[Path, Path]) -> None:
    lake, _ = setup
    con = duckdb.connect()
    rows = [*INST, ("R9", "RELEASE", "SAT", "2019-05-05", "201900000099", "250", "1",
                    "CFN 0201000000004", None, None)]  # fmt: skip
    _write(con, lake, SRC, "instrument",
           "instrument_uid, doc_type, doc_type_raw, recorded_on, instrument_number, book, page, "
           "legal_desc_raw, maturity_date, superseded_at", rows,
           f"* REPLACE (CAST(recorded_on AS DATE) AS recorded_on, CAST(maturity_date AS DATE) "
           f"AS maturity_date, CAST(superseded_at AS TIMESTAMP) AS superseded_at), "
           f"'{SRC}' AS source_id")  # fmt: skip
    assert _run(setup)["L3"]["loose_text"] == "RELEASE 201900000099 (2019-05-05)"


def test_screens(setup: tuple[Path, Path]) -> None:
    assert set(_run(setup, lender_exclude=r"\bTESTBANK\b")) == {"L1", "L2", "L4"}
    # Cited (L1) and loose (L2) loans drop out; L4 and L3 have nothing citing them.
    assert set(_run(setup, no_citing=True)) == {"L3", "L4"}
    assert set(_run(setup, instrument="0200900000002")) == {"L2"}


def test_list_cap(setup: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mc, "LIST_MAX", 1)
    assert _run(setup)["L2"]["deeds_out"] == "201300000032 (2013-01-01); +1 more"


def test_source_without_citation_rule(setup: tuple[Path, Path]) -> None:
    lake, cfg = setup
    with pytest.raises(ValueError, match="no citation patterns"):
        mc.chains(duckdb.connect(), lake, "xx.other.or", date(2006, 1, 1), date(2016, 1, 1),
                  config_dir=cfg)  # fmt: skip


def test_summary_and_csv(setup: tuple[Path, Path], tmp_path: Path) -> None:
    lake, cfg = setup
    rows = mc.chains(duckdb.connect(), lake, SRC, date(2006, 1, 1), date(2016, 12, 31),
                     roll=ROLL, county="99001", config_dir=cfg)  # fmt: skip
    s = mc.summary(rows)
    assert s["loans"] == 4 and s["maturity_in_index"] == 1
    assert (s["cited_release"], s["cited_assignment"], s["cited_modification"]) == (1, 1, 1)
    assert s["open_no_cited_release_assignment_modification"] == 3
    # L2 loose; L4 (same parties as L2) has U2 and R2 uncited; L3 nothing.
    assert (s["open_loose_text"], s["open_uncited_same_parties"]) == (1, 1)
    assert s["open_nothing_found"] == 1
    assert s["deed_in_from_lender"] == 1 and s["owner_name_match"] == 1
    assert s["index_through"] == "2020-01-01"
    assert mc.summary([])["index_through"] is None
    out = tmp_path / "out" / "chains.csv"
    mc.write_csv(rows, out)
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("instrument_uid,instrument_number,book,page,recorded_on")
    assert len(lines) == 5
    mc.write_csv([], tmp_path / "empty.csv")
    assert (tmp_path / "empty.csv").read_text(encoding="utf-8") == ""
