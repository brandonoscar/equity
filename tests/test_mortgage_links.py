"""Mortgages tied to parcels through the deed recorded with them. Offline, synthetic lake."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import deed_links, mortgage_links
from tests.test_deed_links import REC, _doc, _part

LENDER = "TESTBANK NA"
Rows = list[dict[str, Any]]


class Lake:
    """Documents with their people and parcels, written as one recorder part."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.docs: Rows = []
        self.ip: Rows = []
        self.party: Rows = []
        self.lots: Rows = []
        self.refs: Rows = []

    def add(self, uid: str, kind: str, people: dict[str, str | list[str]], lots: str = "",
            on: str = "2020-05-01", county: str = "99001", old: bool = False,
            legal: str | None = None) -> None:  # fmt: skip
        no = str(len(self.docs) + 1)
        self.docs.append({**_doc(uid, "10", no, kind, on, county, old), "instrument_number": no,
                          "legal_desc_raw": legal})  # fmt: skip
        for role, names in people.items():
            for name in [names] if isinstance(names, str) else names:
                pid = f"p{len(self.party)}"
                self.ip.append({"instrument_uid": uid, "party_id": pid, "role": role,
                                "superseded_at": None})  # fmt: skip
                self.party.append({"party_id": pid, "raw_name": name, "superseded_at": None})
        for lot in lots.split():
            self.lots.append({"instrument_uid": uid, "parcel_uid": lot, "superseded_at": None,
                              "method": "book_page_xref"})  # fmt: skip

    def deed(self, uid: str, buyer: str | list[str], lots: str = "", **kw: Any) -> None:
        self.add(uid, "DEED", {"grantor": "TESTSELLER ANN", "grantee": buyer}, lots, **kw)

    def loan(self, uid: str, borrower: str | list[str], lots: str = "",
             kind: str = "MORTGAGE", **kw: Any) -> None:  # fmt: skip
        self.add(uid, kind, {"borrower": borrower, "lender": LENDER}, lots, **kw)

    def cite(self, uid: str, to: str) -> None:
        self.refs.append({"from_uid": uid, "to_uid": to, "superseded_at": None})

    def write(self) -> Path:
        for table, rows in (("instrument", self.docs), ("instrument_party", self.ip),
                            ("party", self.party), ("instrument_parcel", self.lots),
                            ("instrument_ref", self.refs)):  # fmt: skip
            if rows:
                _part(self.root, REC, table, rows)
        return self.root


def _links(lake: Lake) -> Rows:
    con = duckdb.connect()
    mortgage_links.prepare(con, lake.write(), REC)
    return mortgage_links.rows(con, lake.root, REC)


def _pairs(rows: Rows) -> list[tuple[str, str]]:
    return [(r["instrument_uid"], r["parcel_uid"]) for r in rows]


@pytest.fixture
def lake(tmp_path: Path) -> Lake:
    return Lake(tmp_path / "lake")


def test_a_mortgage_takes_the_parcel_of_the_one_deed_recorded_with_it(lake: Lake) -> None:
    lake.deed("d1", ["TESTOWNER ADA B", "TESTOWNER CAL"], "99001-A")
    lake.loan("m1", "Testowner, Ada B.")  # case and punctuation do not matter
    lake.deed("d2", "TESTOWNER DOT E", "99001-B")
    lake.loan("m2", "DOT E TESTOWNER", kind="DEED_OF_TRUST")  # nor the order of the words
    rows = _links(lake)
    assert _pairs(rows) == [("m1", "99001-A"), ("m2", "99001-B")]
    assert rows[0]["method"] == "same_day_deed" and rows[0]["source_record_id"] == "sr-m1"
    assert rows[0]["evidence"] == {
        "label": "linked by rule", "rule": "mortgage_link.same_day_deed@1",
        "mortgage": {"instrument_uid": "m1", "number": "2", "book": "10", "page": "2"},
        "deed": {"instrument_uid": "d1", "number": "1", "book": "10", "page": "1"},
        "deed_parcel_method": "book_page_xref", "recorded_on": "2020-05-01",
        "deeds_that_fit": 1, "legal_descriptions": "not compared"}  # fmt: skip


def test_no_link_where_two_deeds_fit_even_when_only_one_has_a_parcel(lake: Lake) -> None:
    lake.deed("d1", "TESTOWNER ADA", "99001-A")
    lake.deed("d2", "TESTOWNER ADA")  # tied to no parcel: it still might be the one
    lake.loan("m1", "TESTOWNER ADA")
    lake.deed("d3", "TESTOWNER CAL", "99001-C")  # two borrowers, a deed each
    lake.deed("d4", "TESTOWNER DOT", "99001-D")
    lake.loan("m2", ["TESTOWNER CAL", "TESTOWNER DOT"])
    lake.deed("d5", "TESTOWNER EVE", "99001-E")  # the same parcel twice is still two deeds
    lake.deed("d6", "TESTOWNER EVE", "99001-E")
    lake.loan("m3", "TESTOWNER EVE")
    assert _links(lake) == []


@pytest.mark.parametrize(
    ("deed", "loan"),
    [
        ({"buyer": "TESTOWNER ADA B"}, {"borrower": "TESTOWNER ADA"}),  # not the exact name
        ({"buyer": "TESTOWNER ADA", "on": "2020-04-30"}, {"borrower": "TESTOWNER ADA"}),
        ({"buyer": "TESTOWNER ADA", "county": "99002"}, {"borrower": "TESTOWNER ADA"}),
        ({"buyer": "TESTOWNER"}, {"borrower": "TESTOWNER"}),  # a surname alone
        ({"buyer": LENDER}, {"borrower": LENDER}),  # the lender's own name
        ({"buyer": "TESTOWNER ADA", "old": True}, {"borrower": "TESTOWNER ADA"}),
        ({"buyer": "TESTOWNER ADA", "lots": "99001-A 99001-B"}, {"borrower": "TESTOWNER ADA"}),
        ({"buyer": "TESTOWNER ADA", "lots": ""}, {"borrower": "TESTOWNER ADA"}),
        ({"buyer": "TESTOWNER ADA"}, {"borrower": "TESTOWNER ADA", "lots": "99001-Z"}),
    ],
)
def test_near_misses_make_no_link(lake: Lake, deed: dict[str, Any], loan: dict[str, Any]) -> None:
    lake.deed("d1", **{"lots": "99001-A", **deed})
    lake.deed("d9", "TESTOWNER ZED", "99001-Y", on="2019-01-02")
    lake.loan("m1", **loan)
    assert _links(lake) == []


@pytest.mark.parametrize(
    ("deed", "loan", "found"),
    [
        ("LOT 4 BLK 2 TESTACRES", "Testacres, Blk 2 Lot 4", "same words"),
        ("LOT 004 TESTACRES", "L 4 TEST ACRES PH 9", "share a number"),
        ("LOT 4 TESTACRES", "TESTACRES", "not compared"),
        (None, "LOT 4", "not compared"),
        ("LOT 4 TESTACRES", "LOT 17 TESTACRES", None),  # other land: no link
    ],
)
def test_a_deed_of_other_land_makes_no_link(
    lake: Lake, deed: str | None, loan: str, found: str | None
) -> None:
    lake.deed("d1", "TESTOWNER ADA", "99001-A", legal=deed)
    lake.loan("m1", "TESTOWNER ADA", legal=loan)
    got = [r["evidence"]["legal_descriptions"] for r in _links(lake)]
    assert got == ([found] if found else [])


def test_documents_that_cite_a_mortgage_take_its_parcels(lake: Lake) -> None:
    lake.deed("d1", "TESTOWNER ADA", "99001-A")
    lake.loan("m1", "TESTOWNER ADA")  # linked by rule
    lake.loan("m2", "TESTOWNER BEA", "99001-B 99001-C", on="2020-06-01")  # printed parcels
    lake.loan("m3", "TESTOWNER CAL")  # no parcel
    for uid, kind, cites in (("a1", "ASSIGNMENT", "m1"), ("r1", "RELEASE", "m2"),
                             ("p1", "PARTIAL_RELEASE", "m2"),  # which of the two is not said
                             ("p2", "PARTIAL_RELEASE", "m1"), ("r3", "RELEASE", "m3"),
                             ("j1", "JUDGMENT_LIEN", "m1")):  # fmt: skip
        lake.add(uid, kind, {"lender": LENDER}, on="2021-01-01")
        lake.cite(uid, cites)
    lake.add("r0", "RELEASE", {"lender": LENDER}, on="2019-01-01")  # before the mortgage
    lake.cite("r0", "m1")
    lake.add("r4", "RELEASE", {"lender": LENDER}, "99001-Q", on="2021-01-01")  # has its own
    lake.cite("r4", "m1")
    lake.cite("a1", "m3")
    rows = _links(lake)
    assert _pairs(rows) == [("m1", "99001-A"), ("a1", "99001-A"), ("p2", "99001-A"),
                            ("r1", "99001-B"), ("r1", "99001-C")]  # fmt: skip
    a1, r1 = rows[1]["evidence"], rows[3]["evidence"]
    assert rows[1]["method"] == "cited_document" and a1["rule"].startswith("mortgage_link.cited")
    assert a1["label"] == r1["label"] == "linked by rule"
    assert [m["instrument_uid"] for m in a1["mortgages"]] == ["m1"]
    assert (a1["mortgage_parcel"], r1["mortgage_parcel"]) == (
        "linked by rule", "printed in the index")  # fmt: skip


def test_run_writes_once_counts_and_never_reads_its_own_rows(
    lake: Lake, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mortgage_links, "load", lambda: (REC,))
    lake.deed("d1", "TESTOWNER ADA", "99001-A")
    lake.loan("m1", "TESTOWNER ADA")
    lake.loan("m2", "TESTOWNER BEA")
    src, log = lake.write() / REC, []
    out = src / "instrument_parcel/mortgage_links.parquet"
    share = {"DEED": {"documents": 1, "before": 1, "after": 1},
             "MORTGAGE": {"documents": 2, "before": 0, "after": 1}}  # fmt: skip
    assert mortgage_links.run(lake.root, save=False, log=log.append) == {REC: share}
    assert not out.exists() and "MORTGAGE 0 -> 1 of 2" in log[0]
    (src / "_counts.json").write_text('{"instrument": 3}')
    (src / "_parts").mkdir()
    (src / "_parts/00000.json").write_text(
        '{"counts": {"instrument": 3, "instrument_parcel": 1, "party": 3}}')  # fmt: skip
    for _ in range(2):
        assert mortgage_links.run(lake.root, log=log.append) == {REC: share}
        assert json.loads((src / "_counts.json").read_text())["instrument_parcel"] == 2
    got = (
        duckdb.connect()
        .execute(f"SELECT instrument_uid, evidence->>'label' FROM '{out}'")
        .fetchall()
    )
    assert got == [("m1", "linked by rule")]
    # The deed links are counted beside them, whichever ran last.
    deed_links.write([], src)
    assert json.loads((src / "_counts.json").read_text())["instrument_parcel"] == 2
    with pytest.raises(SystemExit):
        mortgage_links.run(lake.root, ["zz.other"])


def test_missing_names_or_documents_are_refused(lake: Lake) -> None:
    with pytest.raises(RuntimeError, match="no instrument parts"):
        mortgage_links.prepare(duckdb.connect(), lake.root, REC)
    lake.deed("d1", "TESTOWNER ADA", "99001-A")
    src = lake.write() / REC
    (src / "_parts").mkdir()
    for table in ("party", "instrument_ref", "instrument_parcel"):
        (src / "_parts/00001.json").write_text(json.dumps({"counts": {table: 4}}))
        with pytest.raises(RuntimeError, match=f"{table} rows of 1 finished parts"):
            mortgage_links.prepare(duckdb.connect(), lake.root, REC)


def test_config_is_checked() -> None:
    from equity.adapters.registry import by_source_id

    listed = mortgage_links.load()
    assert all(by_source_id(s) for s in listed)
    assert set(deed_links.load()) <= set(listed)  # deeds tied to parcels carry their mortgages
    for bad in ({}, {"recorders": []}, {"recorders": ["a", "a"]}, {"recorders": [1]}):
        with pytest.raises(ValueError, match=r"mortgage_links\.yaml"):
            mortgage_links.parse(bad)
