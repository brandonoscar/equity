"""Chain of title from the deed indexes (equity.chain_of_title). Offline, synthetic names."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import chain_of_title as ct
from equity.search_index import connect

SRC = "zz.rec"
PARCEL = "99001-1"
NAMES = {
    "a": "TESTOWNER ALPHA",
    "b": "TESTOWNER BETA",
    "b2": "TESTOWNER BETA H/W",
    "c": "TESTOWNER GAMMA",
    "d": "TESTOWNER DELTA JTWROS",
    "e": "TESTOWNER EPSILON",
    "x": "NAME WITHHELD",
}
Deed = tuple[str, str, str, list[str], list[str]]
# A to B; B to B and C (co-owner added); A to D (A conveys again without reacquiring, and A
# is not the prior grantee); D to a withheld name (owner unknown).
CHAIN: list[Deed] = [
    ("d1", "2001-01-01", "WD", ["a"], ["b"]),
    ("d2", "2005-01-01", "QCD", ["b"], ["b2", "c"]),
    ("d3", "2010-01-01", "WD", ["a"], ["d"]),
    ("d4", "2012-01-01", "D", ["d"], ["x"]),
]


def _index(deeds: list[Deed], parcels: tuple[str, ...] = (PARCEL, "99001-2"),
           lot: str = PARCEL) -> duckdb.DuckDBPyConnection:  # fmt: skip
    con = connect(":memory:")
    for pid, n in NAMES.items():
        con.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, name_flag) "
                    "VALUES (?, ?, ?, name_key(?), name_flag(?))", [SRC, pid, n, n, n])  # fmt: skip
    for uid, on, raw, grantors, grantees in deeds:
        con.execute("INSERT INTO instruments VALUES (?, ?, 'DEED', ?, ?, NULL, 1000, NULL)",
                    [SRC, uid, raw, on])  # fmt: skip
        con.execute("INSERT INTO instrument_parcels VALUES (?, ?, ?, 'index_parcel_id')",
                    [SRC, uid, lot])  # fmt: skip
        for pid in grantors:
            con.execute(
                "INSERT INTO instrument_parties VALUES (?, ?, ?, 'grantor')", [SRC, uid, pid]
            )
        for pid in grantees:
            con.execute(
                "INSERT INTO instrument_parties VALUES (?, ?, ?, 'grantee')", [SRC, uid, pid]
            )
    for p in parcels:
        con.execute("INSERT INTO parcels (source_id, parcel_uid) VALUES ('zz.roll', ?)", [p])
    con.execute("INSERT INTO deed_subtypes VALUES (?, 'WD', 'warranty', 'WARRANTY DEED', 'x'), "
                "(?, 'QCD', 'quitclaim', 'QUIT CLAIM DEED', 'x')", [SRC, SRC])  # fmt: skip
    return con


def _facts(con: duckdb.DuckDBPyConnection) -> dict[tuple[str, str], dict[str, Any]]:
    rows = ct._rows(con, "SELECT * FROM chain_facts_for('')")
    return {(r["fact"], r["subject_id"]): r for r in rows}


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("WARRANTY DEED", "warranty"),
        ("SPECIAL WARRANTY DEED", "special_warranty"),
        ("DEED W/O WARRANTY", "without_warranty"),
        ("QUIT CLAIM DEED", "quitclaim"),
        ("QUITCLAIM", "quitclaim"),
        ("TRUSTEE'S DEED", "trustee"),
        ("SUBSTITUTE TRUSTEE DEED", "trustee"),
        ("SHERIFFS DEED", "sheriff"),
        ("DEED SHERIFF", "sheriff"),
        ("TAX DEED", "tax"),
        ("DEED IN LIEU OF FORECLOSURE", "in_lieu_of_foreclosure"),
        ("DEED IN LIEU OF AGREEMENT", None),  # says nothing about the kind of deed
        ("DEED", None),
        ("TRANSFER", None),
        ("DEED, OTHER", None),
    ],
)
def test_deed_subtype_reads_only_the_words_the_label_prints(label: str, kind: str | None) -> None:
    assert ct.deed_subtype(label) == kind


def test_subtypes_come_from_the_recorder_code_tables(tmp_path: Path) -> None:
    rec = tmp_path / "recorders"
    rec.mkdir()
    (rec / "zz.rec.yaml").write_text(
        "source_id: zz.rec\ncodes:\n"
        '  "WD": {desc: "WARRANTY DEED", doc_type: DEED}\n'
        '  "D": {desc: "DEED", doc_type: DEED}\n'
        '  "QD": {desc: "QUIT CLAIM DEED", doc_type: OTHER}\n'  # not a DEED in this config
        '  "SHERIFF\'S DEED": {doc_type: DEED}\n'
    )
    rows = {(r["source_id"], r["doc_type_raw"]): r["deed_subtype"] for r in ct.subtypes(tmp_path)}
    assert rows == {("zz.rec", "WD"): "warranty", ("zz.rec", "WARRANTY DEED"): "warranty",
                    ("zz.rec", "SHERIFF'S DEED"): "sheriff"}  # fmt: skip


def test_subtypes_of_the_real_configs() -> None:
    rows = {(r["source_id"], r["doc_type_raw"]): r["deed_subtype"] for r in ct.subtypes()}
    assert rows[("tx.carson.recorder_index", "WD")] == "warranty"
    assert rows[("ca.orange.recorder_index", "7")] == "quitclaim"
    assert rows[("ny.nyc.acris.real", "DEED, LE")] == "life_estate"  # file name is not the id
    assert ("tx.carson.recorder_index", "D") not in rows  # plain DEED: no subtype


def test_periods_open_and_close_by_deed() -> None:
    con = _index(CHAIN)
    p = ct.periods(con, [PARCEL])
    assert p is not None
    got = [(r["party_id"], r["owner_seq"], str(r["valid_from"]), str(r["valid_to"]),
            r["opened_by"], r["closed_by"], r["deed_subtype"], r["tenancy"])
           for r in p]  # fmt: skip
    assert got == [
        ("b", 1, "2001-01-01", "2005-01-01", "d1", "d2", "warranty", None),
        ("b2", 1, "2005-01-01", "2010-01-01", "d2", "d3", "quitclaim", "spouses"),
        ("c", 2, "2005-01-01", "2010-01-01", "d2", "d3", "quitclaim", None),
        ("d", 1, "2010-01-01", "2012-01-01", "d3", "d4", "warranty", "joint_survivorship"),
        ("x", 1, "2012-01-01", "None", "d4", None, None, None),
    ]
    # the tags are not part of the name the chain compares
    assert {r["party_id"]: r["name_key"] for r in p}["d"] == "DELTA TESTOWNER"


def test_owners_on_a_date_and_sole_owner_windows() -> None:
    con = _index(CHAIN)
    p = ct.periods(con, [PARCEL]) or []
    assert [o["ref"] for o in ct.owners_on(p, date(2006, 6, 1))] == ["zz.rec:b2", "zz.rec:c"]
    assert [o["ref"] for o in ct.owners_on(p, date(2010, 1, 1))] == ["zz.rec:d"]  # same day
    assert ct.owners_on(p, date(2000, 1, 1)) == []  # before the first deed: not known
    windows = ct.sole_owner_windows(p)
    assert [(w["ref"], str(w["valid_from"]), str(w["valid_to"])) for w in windows] == [
        ("zz.rec:b", "2001-01-01", "2005-01-01"),
        ("zz.rec:d", "2010-01-01", "2012-01-01"),
    ]  # the withheld grantee of d4 is no sole owner
    s = ct.summary(p, ct.chain_facts(con, [PARCEL]))
    assert [o["ref"] for o in s["open"]] == ["zz.rec:x"]


def test_chain_facts() -> None:
    f = _facts(_index(CHAIN))
    gap = {k[1]: v["value_bool"] for k, v in f.items() if k[0] == "deed_grantor_not_prior_grantee"}
    assert gap == {"d2": False, "d3": True, "d4": False}
    assert f[("deed_co_owners_changed", "d2")]["value_text"] == "added"
    again = f[("grantor_prior_conveyance_days", "d3")]
    assert (again["related_id"], again["value_num"]) == ("d1", 3287.0)
    assert again["citations"] == ["zz.rec:d3", "zz.rec:d1"]
    assert f[("chain_owner_unknown", "d4")]["value_bool"] is True
    nod = f[("parcel_no_deed_loaded", "99001-2")]
    assert nod["citations"] == ["zz.roll:99001-2"] and nod["value_bool"] is True
    assert ("parcel_no_deed_loaded", PARCEL) not in f
    assert {r["as_of"] for r in f.values()} == {date(2012, 1, 1)}
    assert {r["rule_id"] for r in f.values()} == {f"chain_of_title.{k[0]}" for k in f}
    assert all(r["citations"] for r in f.values())


def test_reacquiring_is_not_a_repeat_conveyance() -> None:
    f = _facts(_index([
        ("d1", "2001-01-01", "WD", ["a"], ["b"]),
        ("d2", "2003-01-01", "WD", ["b"], ["a"]),  # A buys it back
        ("d3", "2005-01-01", "WD", ["a"], ["c"]),
    ]))  # fmt: skip
    assert not [k for k in f if k[0] == "grantor_prior_conveyance_days"]
    assert not [k for k, v in f.items() if k[0] == "deed_grantor_not_prior_grantee"
                and v["value_bool"]]  # fmt: skip


def test_co_owner_removed_and_a_full_sale_is_no_co_owner_change() -> None:
    f = _facts(_index([
        ("d1", "2001-01-01", "WD", ["a"], ["b", "c"]),
        ("d2", "2003-01-01", "QCD", ["b", "c"], ["c"]),  # B leaves
        ("d3", "2005-01-01", "WD", ["c"], ["e"]),  # sold outright
    ]))  # fmt: skip
    assert f[("deed_co_owners_changed", "d2")]["value_text"] == "removed"
    assert ("deed_co_owners_changed", "d3") not in f


def test_same_day_deeds_follow_the_names() -> None:
    """B to C and A to B recorded the same day: A to B comes first whatever the ids say."""
    con = _index([
        ("d0", "2001-01-01", "WD", ["e"], ["a"]),
        ("z1", "2003-01-01", "WD", ["a"], ["b"]),
        ("a2", "2003-01-01", "WD", ["b"], ["c"]),
    ])  # fmt: skip
    p = ct.periods(con, [PARCEL]) or []
    got = [(r["opened_by"], r["owner_seq"], r["closed_by"]) for r in p]
    assert got == [("d0", 1, "z1"), ("z1", 1, "a2"), ("a2", 2, None)]
    gap = [k for k, v in _facts(con).items() if k[0] == "deed_grantor_not_prior_grantee"
           and v["value_bool"]]  # fmt: skip
    assert gap == []


def test_no_deed_fact_needs_deeds_in_the_county() -> None:
    con = _index(CHAIN, parcels=(PARCEL, "99002-7"))
    assert ("parcel_no_deed_loaded", "99002-7") not in _facts(con)


def test_an_index_without_the_chain_says_so() -> None:
    con = duckdb.connect()
    assert ct.periods(con, [PARCEL]) is None
    assert ct.summary(None, None)["available"] is False


# --- the lake writer ---------------------------------------------------------------------------

AT = datetime(2026, 12, 1, tzinfo=UTC)


def _prov(key: str) -> dict[str, Any]:
    return {"source_id": SRC, "jurisdiction": "99001", "record_key": key,
            "source_record_id": f"sr-{key}", "source_uri": f"file://zz/{key}",
            "retrieved_at": AT, "content_sha256": "0" * 64, "ingested_at": AT,
            "superseded_at": None}  # fmt: skip


def _write(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    cols = list(rows[0])
    con.execute("CREATE TABLE t AS SELECT * FROM (VALUES (" + ", ".join("?" for _ in cols)
                + ")) v(" + ", ".join(cols) + ") LIMIT 0", [rows[0][c] for c in cols])  # fmt: skip
    con.executemany(f"INSERT INTO t VALUES ({', '.join('?' for _ in cols)})",
                    [[r[c] for c in cols] for r in rows])  # fmt: skip
    con.execute(f"COPY t TO '{path}' (FORMAT PARQUET)")
    con.close()


def _lake(tmp: Path) -> Path:
    lake = tmp / "lake"
    base = lake / SRC
    _write(base / "party" / "p.parquet", [
        {"party_id": pid, "raw_name": n, **_prov(pid)} for pid, n in NAMES.items()])  # fmt: skip
    _write(base / "instrument" / "p.parquet", [
        {"instrument_uid": uid, "doc_type": "DEED", "doc_type_raw": raw,
         "recorded_on": date.fromisoformat(on), "consideration": 1000.0,
         "book": "10", "page": uid, **_prov(uid)}
        for uid, on, raw, _g, _e in CHAIN])  # fmt: skip
    _write(base / "instrument_parcel" / "p.parquet", [
        {"instrument_uid": uid, "parcel_uid": PARCEL, "method": "index_parcel_id",
         **_prov(uid)} for uid, *_ in CHAIN])  # fmt: skip
    _write(base / "instrument_party" / "p.parquet", [
        {"instrument_uid": uid, "party_id": pid, "role": role, **_prov(uid)}
        for uid, _on, _raw, gors, gees in CHAIN
        for role, ids in (("grantor", gors), ("grantee", gees)) for pid in ids])  # fmt: skip
    return lake


def test_lake_writer_writes_checked_ownership_periods(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    assert ct.deed_sources(lake) == [SRC]
    assert ct.run(lake, log=lambda _m: None) == {SRC: {"periods": 5, "facts": 6}}
    out = lake / SRC / "ownership_period" / ct.LAKE_FILE
    rows = ct._rows(duckdb.connect(), f"SELECT * FROM '{out}' ORDER BY valid_from, owner_seq")
    assert [
        (
            r["party_id"],
            str(r["valid_from"]),
            r["valid_to"] and str(r["valid_to"]),
            r["warranty_type"],
            r["survivorship"],
            r["deed_page"],
            r["source_record_id"],
        )
        for r in rows
    ] == [
        ("b", "2001-01-01", "2005-01-01", None, None, "d1", "sr-d1"),
        ("b2", "2005-01-01", "2010-01-01", None, None, "d2", "sr-d2"),
        ("c", "2005-01-01", "2010-01-01", None, None, "d2", "sr-d2"),
        ("d", "2010-01-01", "2012-01-01", None, True, "d3", "sr-d3"),
        ("x", "2012-01-01", None, None, None, "d4", "sr-d4"),
    ]  # fmt: skip  (no recorder config names zz.rec's codes: no subtype)
    assert all(r["row_id"] and r["fact_hash"] for r in rows)
    first = out.read_bytes()
    ct.run(lake, log=lambda _m: None)
    assert out.read_bytes() == first  # the same lake gives the same file


def test_lake_writer_leaves_an_adapters_history_alone(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    (lake / SRC / "ownership_period").mkdir()
    (lake / SRC / "ownership_period" / "00000.parquet").write_bytes(b"")
    seen: list[str] = []
    assert ct.run(lake, log=seen.append) == {}
    assert "skipped" in seen[0]


def test_lake_writer_writes_the_chain_facts_as_derived_facts(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    ct.run(lake, log=lambda _m: None)
    out = lake / SRC / "derived_fact" / ct.LAKE_FILE
    rows = ct._rows(duckdb.connect(), f"SELECT * FROM '{out}'")
    got = sorted((r["fact"], r["subject_id"], r["related_id"], r["value_bool"], r["value_num"],
                  r["value_text"]) for r in rows)  # fmt: skip
    assert got == sorted([
        ("deed_grantor_not_prior_grantee", "d2", "d1", False, None, None),
        ("deed_grantor_not_prior_grantee", "d3", "d2", True, None, None),
        ("deed_grantor_not_prior_grantee", "d4", "d3", False, None, None),
        ("deed_co_owners_changed", "d2", "d1", None, None, "added"),
        ("grantor_prior_conveyance_days", "d3", "d1", None, 3287.0, None),
        ("chain_owner_unknown", "d4", PARCEL, True, None, None),
    ])  # fmt: skip
    assert {r["run_id"] for r in rows} == {ct.fact_run_id(SRC, date(2012, 1, 1))}
    assert {str(r["as_of"]) for r in rows} == {"2012-01-01"}
    assert all(r["rule_id"] == "chain_of_title." + r["fact"] for r in rows)
    gap = next(r for r in rows if r["subject_id"] == "d3" and r["fact"].startswith("deed_g"))
    assert gap["citations"] == '["zz.rec:d3","zz.rec:d2"]'
    first = out.read_bytes()
    ct.run(lake, log=lambda _m: None)
    assert out.read_bytes() == first  # the same lake gives the same file


def test_lake_writer_removes_facts_when_none_remain(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    out = lake / SRC / "derived_fact" / ct.LAKE_FILE
    assert ct.write_facts([], out) == 0 and not out.exists()
