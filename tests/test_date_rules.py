"""Impossible printed dates never order anything; a coming sale's date stays.

Typos as counties print them (0001-01-01, 7202-02-04) are planted beside real records, then the
matcher's run and the search tools that order by a date are asked again. `apply` stands in for the
lines the owners of the readers need (docs/date_rules.md): it reads the lake through
date_rules.cleaned.
"""

from __future__ import annotations

import copy
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import claim_package, forensic, title_report
from equity.adapters.base import Fetched
from equity.adapters.rows import RecordContext, fetch_log_row
from equity.quality import date_rules
from equity.quality.gates import invariant_violations
from equity.schema.catalog import FACT_TABLES
from equity.schema.clock import fixed_clock, system_clock
from equity.schema.load import load_rows
from equity.schema.migrate import connect, migrate
from tests.e2e.test_as_of import ON, OR, PARCEL, WORLD
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

from . import test_derived_facts as facts
from .test_derived_facts import config, lake  # noqa: F401 - fixtures
from .test_ingest import Tiny
from .test_resolve import _write

OLD, FAR = "0001-01-01", "7202-02-04"
READ = date(2026, 12, 28)


def test_every_date_column_has_a_rule() -> None:
    con = connect(":memory:")
    migrate(con, system_clock)
    have = {(t, c) for t, c in con.execute(
        "SELECT table_name, column_name FROM information_schema.columns WHERE data_type = 'DATE'"
    ).fetchall() if t in FACT_TABLES}  # fmt: skip
    assert have == {(t, c) for t, cols in date_rules.RULES.items() for c in cols}


CASES = [
    ("instrument", "recorded_on", "7202-02-04", "DEED", "xx.last_sale", True),
    ("instrument", "recorded_on", "0965-06-28", "DEED", "xx.parcels", True),
    ("instrument", "recorded_on", "1753-01-01", "DEED", "xx.last_sale", False),
    ("instrument", "recorded_on", "2026-12-29", "DEED", "xx.recorder_index", False),
    ("instrument", "recorded_on", "2026-12-30", "DEED", "xx.recorder_index", True),
    # a coming sale, and a date no sale is set for
    ("instrument", "recorded_on", "2028-11-20", "EXECUTION", "nj.x.sheriff_sales", False),
    ("instrument", "recorded_on", "2027-02-04", "LIS_PENDENS", "mn.x.foreclosure_sales", False),
    ("instrument", "recorded_on", "2027-02-04", "LIS_PENDENS", "mn.x.recorder_index", True),
    ("instrument", "recorded_on", "2070-12-11", "EXECUTION", "nj.x.sheriff_sales", True),
    # a mortgage may fall due long after it was read
    ("instrument", "maturity_date", "2066-12-01", "MORTGAGE", "xx.recorder_index", False),
    ("instrument", "maturity_date", "7202-12-01", "MORTGAGE", "xx.recorder_index", True),
    ("judgment", "entered_on", "3036-01-21", "", "xx.civil", True),
    ("forced_sale", "redemption_deadline", "2028-01-01", "", "xx.sales", False),
    ("owner_snapshot", "observed_on", "7202-01-01", "", "xx.parcels", False),
    ("instrument", "recorded_on", None, "DEED", "xx.last_sale", False),
]


@pytest.mark.parametrize(("table", "column", "value", "doc", "sid", "bad"), CASES)
def test_the_rule_and_its_sql_agree(
    table: str, column: str, value: str | None, doc: str, sid: str, bad: bool
) -> None:
    assert date_rules.impossible(table, column, value, READ, doc, sid) is bad
    con = duckdb.connect()
    con.execute(f"CREATE TABLE t AS SELECT CAST(? AS DATE) AS {column}, ? AS doc_type, "
                "? AS source_id, TIMESTAMPTZ '2026-12-28 12:00:00+00' AS retrieved_at",
                [value, doc, sid])  # fmt: skip
    src = date_rules.cleaned(table, "t", (column, "doc_type", "source_id", "retrieved_at"))
    got = con.execute(f"SELECT {column} FROM {src}").fetchone()
    want = None if bad or value is None else date.fromisoformat(value)
    assert got == (want,)


def test_the_printed_value_is_kept_with_an_issue() -> None:
    prov = {"source_record_id": "s1", "source_id": "xx.recorder_index", "jurisdiction": "1",
            "record_key": "k1", "source_uri": "u", "retrieved_at": "2026-12-28T12:00:00+00:00",
            "content_sha256": "0" * 64}  # fmt: skip
    row = {"doc_type": "DEED", "recorded_on": FAR, "executed_on": date(2020, 1, 1), **prov}
    fetched = {"instrument": [row], "party": [prov]}
    before = copy.deepcopy(fetched)
    (issue,) = date_rules.issues(fetched)
    assert issue["issue_code"] == "impossible_date" and issue["record_key"] == "k1"
    assert json.loads(issue["detail"]) == {
        "dates": [{"column": "recorded_on", "printed": FAR, "table": "instrument"}]}  # fmt: skip
    assert fetched == before  # nothing is changed or dropped
    row["recorded_on"] = "2020-01-02"
    assert date_rules.issues(fetched) == []


def test_the_issue_is_a_row_the_database_takes() -> None:
    body = b'{"id": "k1"}'
    at = datetime(2026, 12, 28, 12, tzinfo=UTC)
    fetched = Fetched("test.tiny", "mem://tiny", at, 200, body, "json")
    ctx = RecordContext(fetched, "99001", "k1", "row", {"id": "k1"})
    rows = [ctx.source_record(),
            ctx.fact("instrument", instrument_uid="99001:k1", doc_type="DEED",
                     doc_type_raw="DEED", instrument_number="k1", recorded_on=FAR)]  # fmt: skip
    by_table = {r.table: [dict(r.row)] for r in rows}
    by_table["data_issue"] = date_rules.issues(by_table)
    con, clock = connect(":memory:"), fixed_clock(at)
    migrate(con, clock)
    load_rows(con, "source", [Tiny().source_row()], clock)
    log = fetch_log_row(fetched, "Tiny", "1", "raw")
    load_rows(con, "fetch_log", [dict(log.row)], clock)
    for table in ("source_record", "instrument", "data_issue"):
        load_rows(con, table, by_table[table], clock)
    got = con.execute("SELECT i.recorded_on, d.issue_code, d.target_table FROM instrument i "
                      "JOIN data_issue d USING (source_id, record_key)").fetchall()  # fmt: skip
    assert got == [(date(7202, 2, 4), "impossible_date", "instrument")]


def test_the_gate_reports_them(scratch_db: Any, doc_types_cfg: Any) -> None:
    def named() -> set[tuple[str, str]]:
        return {(v.check, v.table) for v in invariant_violations(scratch_db, doc_types_cfg)}

    assert ("impossible_date", "instrument") not in named()
    scratch_db.execute("UPDATE instrument SET recorded_on = DATE '0199-12-11' "
                       "WHERE instrument_uid = '99001:2022-000110'")  # fmt: skip
    assert ("impossible_date", "instrument") in named()


def test_a_runs_date_is_never_one_to_come() -> None:
    con = duckdb.connect()
    days = "DATE '2021-06-30', DATE '7202-02-04', CAST(current_date + 90 AS DATE), NULL"
    con.execute(f"CREATE TABLE t AS SELECT unnest([{days}]) AS recorded_on")
    assert con.execute(date_rules.latest("recorded_on", "t")).fetchone() == (date(2021, 6, 30),)


# --- the readers -------------------------------------------------------------------------------


def apply(lake_dir: Path) -> None:
    """The lake as its readers see it once they read through date_rules.cleaned."""
    con = duckdb.connect()
    for f in lake_dir.glob("*/*/*.parquet"):
        have = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM '{f}'").fetchall()]
        src = date_rules.cleaned(f.parent.name, f"read_parquet('{f}')", have)
        con.execute(f"COPY (SELECT * FROM {src}) TO '{f}.new' (FORMAT PARQUET)")
        Path(f"{f}.new").replace(f)


def plant_debts(lk: Path) -> None:
    """Deeds, mortgages, a release, a judgment and tax liens with impossible dates, on the
    debtor's own parcel, beside the records of test_derived_facts' lake."""
    lot = "36061-2"

    def docs(sid: str, uids: dict[str, tuple[str, str]], parties: list[tuple[str, str]],
             parcel: bool = True) -> None:  # fmt: skip
        _write(lk / sid / "instrument" / "9.parquet",
               [facts._inst(u, sid, kind, on, amount=9.0, price=5.0)
                for u, (kind, on) in uids.items()])  # fmt: skip
        _write(lk / sid / "instrument_party" / "9.parquet",
               [{"instrument_uid": u, "party_id": p, "role": r}
                for u in uids for p, r in parties])  # fmt: skip
        if parcel:
            _write(lk / sid / "instrument_parcel" / "9.parquet",
                   [{"instrument_uid": u, "parcel_uid": lot} for u in uids])  # fmt: skip

    docs("zz.deeds", {"kOld": ("DEED", OLD), "kFar": ("DEED", FAR)},
         [("g1", "grantor"), ("g2", "grantee")])  # fmt: skip
    docs("zz.recorder", {"MOld": ("MORTGAGE", OLD), "MFar": ("MORTGAGE", FAR),
                         "RFar": ("RELEASE", FAR)},
         [("B1", "borrower"), ("LM1", "lender")])  # fmt: skip
    docs("zz.debts", {"iOld": ("TAX_LIEN_STATE", OLD), "iFar": ("TAX_LIEN_STATE", FAR)},
         [("d1", "debtor")], parcel=False)  # fmt: skip
    _write(lk / "zz.court" / "judgment" / "9.parquet", [
        {"judgment_uid": "jFar", "case_uid": "c1", "source_id": "zz.court", "entered_on": FAR,
         "principal": 7.0, "jurisdiction": "36061", "judgment_type": "default"}])  # fmt: skip


def absurd(out: Path) -> dict[str, str]:
    """{output column: a value} for every date, text or count of days in a run's output that
    comes from an impossible date."""
    con, found = duckdb.connect(), {}
    for f in sorted(out.glob("*.parquet")):
        for name, kind, *_ in con.execute(f"DESCRIBE SELECT * FROM '{f}'").fetchall():
            test = (f"{name} NOT BETWEEN DATE '1700-01-01' AND DATE '2100-01-01'"
                    if kind.startswith(("DATE", "TIMESTAMP")) else
                    f"contains({name}, '{FAR}') OR contains({name}, '{OLD}')"
                    if kind == "VARCHAR" else
                    f"abs({name}) > 100 * 366 AND fact LIKE '%day%'"
                    if (f.stem, name) == ("derived_fact", "value_num") else None)  # fmt: skip
            if test and (row := con.execute(
                f"SELECT {name} FROM '{f}' WHERE {test} LIMIT 1").fetchone()):  # fmt: skip
                found[f"{f.stem}.{name}"] = str(row[0])
    return found


def _as_of(out: Path) -> date:
    rows = duckdb.execute(f"SELECT DISTINCT as_of FROM '{out}/derived_fact.parquet'").fetchall()
    ((day,),) = rows
    assert isinstance(day, date)
    return day


@pytest.mark.usefixtures("config")
def test_the_matchers_outputs_hold_no_impossible_date(lake: Path, tmp_path: Path) -> None:  # noqa: F811
    """Without `apply` the whole run is as of the year 7202, and every age with it."""
    plant_debts(lake)
    apply(lake)
    facts._run(lake, tmp_path / "after")
    assert _as_of(tmp_path / "after") == facts.AS_OF
    assert absurd(tmp_path / "after") == {}


@pytest.mark.usefixtures("config")
def test_the_debts_with_real_dates_are_read_as_before(lake: Path, tmp_path: Path) -> None:  # noqa: F811
    """Every derived fact that names no planted record, and follows from no count of them, is
    the one the lake gives without them."""
    facts._run(lake, tmp_path / "clean")
    plant_debts(lake)
    apply(lake)
    facts._run(lake, tmp_path / "planted")
    first, then = facts._facts(tmp_path / "clean"), facts._facts(tmp_path / "planted")
    aged = {f for f in first if f[0] in ("lien_age_days", "days_past_maturity",
                                         "deed_days_after_judgment",
                                         "deed_days_after_suit_filed")}  # fmt: skip
    assert aged and aged <= then


BAD_DOCS: dict[str, dict[str, list[dict[str, Any]]]] = {
    OR: {
        "instrument": [
            {"instrument_uid": "mOld", "doc_type": "MORTGAGE", "recorded_on": OLD,
             "principal_amount": 777},
            {"instrument_uid": "dFar", "doc_type": "DEED", "recorded_on": FAR},
            {"instrument_uid": "dOld", "doc_type": "DEED", "recorded_on": OLD},
            {"instrument_uid": "lFar", "doc_type": "JUDGMENT_LIEN", "recorded_on": FAR,
             "principal_amount": 555}],
        "instrument_parcel": [{"instrument_uid": u, "parcel_uid": PARCEL}
                              for u in ("mOld", "dFar", "dOld", "lFar")],
        "instrument_party": [
            {"instrument_uid": "dFar", "party_id": "c2", "role": "grantee"},
            {"instrument_uid": "dOld", "party_id": "c2", "role": "grantee"},
            {"instrument_uid": "mOld", "party_id": "d1", "role": "borrower"},
            {"instrument_uid": "lFar", "party_id": "d1", "role": "debtor"}],
    },
}  # fmt: skip


@pytest.fixture
def made(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    """The search index over the title tools' world with the bad documents, read by the rule."""
    write_sources(tmp_path / "lake", WORLD)
    write_sources(tmp_path / "lake", BAD_DOCS)
    apply(tmp_path / "lake")
    return _index(tmp_path / "lake", tmp_path / "i.duckdb")


def test_the_lien_stack_and_the_title_report(made: duckdb.DuckDBPyConnection) -> None:
    # Read raw, the mortgage dated in the year 1 is senior to every lien on the parcel.
    stack = forensic.priority_stack(made, PARCEL, "i1", ON)
    assert stack["position"]["senior"] == ["m2", "i9"]
    assert stack["position"]["rank"] == 3
    assert not {"mOld", "lFar"} & {e["instrument_uid"] for e in stack["encumbrances"]}
    # With no date asked for they are still shown, last and undated, never ordered.
    today = forensic.priority_stack(made, PARCEL, "i1")["encumbrances"]
    undated = [e["instrument_uid"] for e in today if e["recorded_on"] is None]
    assert sorted(undated) == ["lFar", "mOld"]
    assert [e["instrument_uid"] for e in today][-2:] == undated

    report = title_report.report(made, PARCEL, ON)
    assert report is not None and FAR not in json.dumps(report, default=str)
    package = claim_package.package(made, f"{OR}:i1", ON)
    assert package is not None
    (at,) = package["questions"]["7_net"]["stack_as_of"]
    assert at["owners_on_as_of"]["last_deed"]["instrument_uid"] == "d1"
    made.close()
