"""Hidden parties (equity.connections) on a synthetic index: one case per kind of link, the
300-company registered agent, namesakes that stay leads, and every link found again."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import connections as cx
from equity import mcp_server, search
from equity.search_index import connect
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

LIENS, ROLL, SOS, COURT = (
    "oh.testcounty.liens",
    "oh.testcounty.parcels",
    "oh.testsos.business",
    "oh.testcourt.civil",
)
AGENTS = 300


class World:
    """Rows per source and table, added a record at a time."""

    def __init__(self) -> None:
        self.sources: dict[str, dict[str, list[dict[str, Any]]]] = {}

    def add(self, src: str, table: str, **row: Any) -> None:
        self.sources.setdefault(src, {}).setdefault(table, []).append(row)

    def party(self, src: str, pid: str, name: str, addr: int | None = None,
              zip5: str = "43001", kind: str = "person") -> None:  # fmt: skip
        self.add(src, "party", party_id=pid, raw_name=f"TESTOWNER {name}", party_kind=kind,
                 address_id=addr and f"a{addr}-{zip5}")  # fmt: skip
        if addr:
            self.add(src, "address", address_id=f"a{addr}-{zip5}", line1=f"{addr} ELM TEST ST",
                     city="TESTVILLE", state="OH", zip5=zip5)  # fmt: skip

    def doc(self, src: str, uid: str, kind: str, on: str, parcel: str | None = None,
            **roles: str) -> None:  # fmt: skip
        """roles: party id -> role."""
        self.add(src, "instrument", instrument_uid=uid, doc_type=kind, recorded_on=on)
        for pid, role in roles.items():
            self.add(src, "instrument_party", instrument_uid=uid, party_id=pid, role=role)
        if parcel:
            self.add(src, "instrument_parcel", instrument_uid=uid, parcel_uid=parcel)

    def owner(self, pid: str, parcel: str) -> None:
        if not any(p["parcel_uid"] == parcel for p in self.sources[ROLL].get("parcel", [])):
            self.add(ROLL, "parcel", parcel_uid=parcel, jurisdiction="39001")
        self.add(ROLL, "owner_snapshot", party_id=pid, parcel_uid=parcel)

    def firm(self, sos: str, name: str, formed: str, **roles: str) -> None:
        self.add(SOS, "business", sos_id=sos, name=f"TESTOWNER {name}", formed_on=formed)
        for pid, role in roles.items():
            self.add(SOS, "business_role", sos_id=sos, party_id=pid, role=role)


def _world() -> World:
    w = World()
    # one debt: two debtors, a creditor, a trustee, someone who only signed, and its parcel
    w.party(LIENS, "alpha", "ALPHA QUINCE", 1)
    w.party(LIENS, "beta", "BETA MAPLE", 2)
    w.party(LIENS, "bank", "LENDING BANK", 3, kind="org")
    w.party(LIENS, "signer", "GAMMA BIRCH")
    w.party(LIENS, "tru", "DELTA CEDAR")
    w.doc(LIENS, "debt1", "JUDGMENT_LIEN", "2024-06-01", "39001-1", alpha="debtor",
          beta="debtor", bank="creditor", signer="grantor", tru="trustee")  # fmt: skip
    w.doc(LIENS, "loan1", "MORTGAGE", "2020-02-02", None, alpha="borrower", cobor="borrower",
          bank="lender")  # fmt: skip
    w.party(LIENS, "cobor", "EPSILON WILLOW")
    # the debtor's own roll record (same name and address: grade A), a co-owner and a parcel
    # document that names a stranger; a namesake far away; someone at the same address
    w.party(ROLL, "o_alpha", "ALPHA QUINCE", 1)
    w.party(ROLL, "o_spouse", "ZETA QUINCE", 1)
    w.owner("o_alpha", "39001-2")
    w.owner("o_spouse", "39001-2")
    w.party(ROLL, "o_lot", "ETA ASPEN")
    w.owner("o_lot", "39001-1")
    w.party(LIENS, "stranger", "THETA LARCH")
    w.doc(LIENS, "ld1", "LIS_PENDENS", "2023-03-03", "39001-2", stranger="plaintiff")
    w.party(ROLL, "o_namesake", "ALPHA QUINCE", 77, "44999")
    w.owner("o_namesake", "39001-9")
    w.party(ROLL, "o_neighbor", "IOTA POPLAR", 77, "44999")
    w.owner("o_neighbor", "39001-9")
    w.party(ROLL, "o_mate", "KAPPA ELDER", 1)
    # deeds out: inside the window on both sides of the debt, and just outside each
    days = {"d_before": "2023-12-04", "d_after": "2025-06-01", "d_early": "2023-12-03",
            "d_late": "2025-06-02"}  # fmt: skip
    for i, (uid, on) in enumerate(days.items()):
        w.party(LIENS, f"buyer{i}", f"BUYER{'ABCD'[i] * 3} HAZEL")
        w.doc(LIENS, uid, "DEED", on, None, **{"alpha": "grantor", f"buyer{i}": "grantee"})
    w.party(LIENS, "far", "LAMBDA ALDER")  # a second step through a buyer
    w.doc(LIENS, "m2", "MORTGAGE", "2025-07-07", None, buyer1="borrower", far="borrower")
    # the debtor's companies: a partner, an agent of 300 others, and one formed after the debt
    w.party(SOS, "s_alpha", "ALPHA QUINCE", 1)
    w.party(SOS, "s_partner", "MU SPRUCE")
    w.party(SOS, "agent", "AGENT SERVICES", kind="org")
    w.firm("B1", "ORCHARD LLC", "2019-01-01", s_alpha="member", s_partner="manager",
           agent="registered_agent", agent2="registered_agent")  # fmt: skip
    w.party(SOS, "agent2", "SMALL AGENT")  # under the 50-record limit: the role alone stops it
    w.firm("Y1", "OTHER CLIENT LLC", "2018-01-01", agent2="registered_agent")
    w.firm("B2", "ORCHARD TWO LLC", "2024-07-01", s_alpha="member")
    w.party(ROLL, "o_firm", "ORCHARD LLC", kind="org")
    w.owner("o_firm", "39001-3")
    for i in range(AGENTS):
        w.firm(f"X{i:03d}", f"UNRELATED{i:03d} LLC", "2018-01-01", agent="registered_agent")
    # a court judgment: a guarantor who owes it, and a defendant it is not entered against
    for pid, name in (("c1", "NU SUMAC"), ("c2", "XI LAUREL"), ("c3", "OMICRON FIR"),
                      ("c4", "PI PLAINTIFF")):  # fmt: skip
        w.party(COURT, pid, name)
    w.add(COURT, "court_case", case_uid="k1", case_number_raw="1", filed_on="2024-01-05")
    for pid, role in (("c1", "defendant"), ("c2", "defendant"), ("c3", "defendant"),
                      ("c4", "plaintiff")):  # fmt: skip
        w.add(COURT, "case_party", case_uid="k1", party_id=pid, role=role)
    w.add(COURT, "judgment", judgment_uid="j1", case_uid="k1", entered_on="2024-05-05")
    w.add(COURT, "judgment_obligor", judgment_uid="j1", party_id="c1", role="principal")
    w.add(COURT, "judgment_obligor", judgment_uid="j1", party_id="c2", role="guarantor",
          liability="joint_and_several")  # fmt: skip
    w.party(COURT, "b1", "RHO TEAK")
    w.party(COURT, "b2", "SIGMA TEAK")
    w.add(COURT, "court_case", case_uid="bk1", case_number_raw="2", filed_on="2022-01-05")
    w.add(COURT, "bankruptcy", case_uid="bk1", chapter="7", petition_on="2022-01-05")
    for pid in ("b1", "b2"):
        w.add(COURT, "case_party", case_uid="bk1", party_id=pid, role="debtor")
    # father and son on one deed; two people in one printed name; an assignment of the debt
    w.party(LIENS, "jr", "TAU ACACIA JR")
    w.party(LIENS, "sr", "TAU ACACIA SR")
    w.doc(LIENS, "d9", "DEED", "2021-01-01", None, jr="grantee", sr="grantee")
    w.party(ROLL, "joint", "UPSILON A & PHI B")
    w.party(LIENS, "holder", "DEBT BUYER LLC", kind="org")
    w.doc(LIENS, "as1", "ASSIGNMENT", "2025-01-01", None, bank="assignor", holder="assignee")
    w.add(LIENS, "instrument_ref", from_uid="as1", to_uid="debt1", ref_type="assigns")
    # a mass document (60 names), and a landlord on 60 documents
    for i in range(60):
        w.party(LIENS, f"mass{i}", f"MASS{i:02d} LINDEN")
    w.doc(LIENS, "list1", "LIS_PENDENS", "2022-02-02", None, alpha="other",
          **{f"mass{i}": "other" for i in range(60)})  # fmt: skip
    w.party(LIENS, "busy", "CHI WALNUT")
    w.party(LIENS, "poor", "PSI WALNUT")
    w.doc(LIENS, "b_debt", "JUDGMENT_LIEN", "2024-01-01", None, busy="debtor", poor="debtor")
    for i in range(60):
        w.party(LIENS, f"tenant{i}", f"TENANT{i:02d} CHERRY")
        w.doc(LIENS, f"lease{i}", "LEASE", f"2020-01-{i % 28 + 1:02d}", None,
              **{"busy": "grantor", f"tenant{i}": "grantee"})  # fmt: skip
    return w


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("cx")
    write_sources(tmp / "lake", _world().sources)
    _index(tmp / "lake", tmp / "i.duckdb").close()
    return tmp / "i.duckdb"


@pytest.fixture
def con(db: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    c = connect(db, read_only=True)
    yield c
    c.close()


def _people(con: duckdb.DuckDBPyConnection, ref: str, steps: int = 2) -> dict[str, dict[str, Any]]:
    out = cx.connections(con, ref, steps)
    assert not [c for c in out["cut"] if "stopped" in c]
    return {p["ref"]: p for p in out["people"]}


def _is(p: dict[str, Any], strength: int, kind: str) -> bool:
    return (p["strength"], p["type"]) == (strength, kind)


def test_everyone_on_a_debt_and_who_it_says_owes(con: duckdb.DuckDBPyConnection) -> None:
    got = _people(con, f"{LIENS}:debt1")
    want = {
        f"{LIENS}:alpha": (1, "on_this_debt"),
        f"{LIENS}:beta": (1, "on_this_debt"),
        f"{LIENS}:signer": (2, "on_this_record"),  # a grantor on a lien is not shown to owe
        f"{LIENS}:tru": (2, "trustee"),
        f"{LIENS}:bank": (2, "not_followed_party"),
        f"{LIENS}:holder": (2, "related_document"),
        f"{ROLL}:o_lot": (2, "owner_of_liened_parcel"),
        f"{LIENS}:cobor": (2, "co_borrower"),  # owes another loan, not this debt
        f"{ROLL}:o_alpha": (3, "same_identity"),
        f"{ROLL}:o_spouse": (3, "co_owner"),  # a co-owner, through a grade A record
        f"{ROLL}:o_mate": (5, "same_address"),
        f"{SOS}:business:B1": (3, "runs_company"),
        f"{SOS}:business:B2": (3, "later_company"),
        f"{SOS}:s_partner": (3, "company_officer"),
        f"{ROLL}:o_firm": (3, "company_record"),
        f"{LIENS}:stranger": (3, "on_parcel_document"),
        f"{LIENS}:buyer0": (2, "got_land"),
        f"{LIENS}:buyer1": (2, "got_land"),
        f"{LIENS}:buyer2": (2, "deed_other_side"),
        f"{LIENS}:buyer3": (2, "deed_other_side"),
        f"{LIENS}:far": (2, "co_borrower"),
    }
    assert {k: (got[k]["strength"], got[k]["type"]) for k in want} == want
    assert not got[f"{LIENS}:bank"]["followed"]
    assert got[f"{LIENS}:buyer1"]["path"][-1]["note"] == "365 days after a debt"
    assert got[f"{LIENS}:buyer0"]["path"][-1]["note"] == "180 days before a debt"
    assert "formed 30 days after the debt" in got[f"{SOS}:business:B2"]["path"][-1]["note"]


def test_only_the_same_debt_is_owed_together(con: duckdb.DuckDBPyConnection) -> None:
    got = _people(con, f"{LIENS}:alpha")
    assert _is(got[f"{LIENS}:cobor"], 1, "co_borrower")  # the loan both are printed on
    assert _is(got[f"{LIENS}:beta"], 1, "co_debtor")
    assert _is(_people(con, f"{LIENS}:cobor")[f"{LIENS}:beta"], 2, "co_debtor")


def test_agent_of_300_companies_is_listed_and_the_debtor_is_kept(
    con: duckdb.DuckDBPyConnection,
) -> None:
    got = _people(con, f"{SOS}:business:B1")
    assert _is(got[f"{SOS}:s_alpha"], 2, "company_officer")
    assert _is(got[f"{LIENS}:alpha"], 3, "same_identity")
    assert _is(got[f"{SOS}:agent"], 2, "registered_agent")
    assert not [r for r in got if ":business:X" in r]
    assert _is(got[f"{SOS}:agent2"], 2, "registered_agent")
    assert f"{SOS}:business:Y1" not in got
    assert f"{SOS}:business:Y1" not in _people(con, f"{LIENS}:alpha")
    hubs = cx.connections(con, f"{SOS}:business:B1")["hubs"]
    assert [(h["ref"], h["records"]) for h in hubs if h["ref"] == f"{SOS}:agent"] == [
        (f"{SOS}:agent", AGENTS + 1)
    ]


def test_namesakes_never_rise_above_lead_or_get_followed(con: duckdb.DuckDBPyConnection) -> None:
    for ref in (f"{LIENS}:alpha", f"{LIENS}:debt1"):
        got = _people(con, ref)
        assert _is(got[f"{ROLL}:o_namesake"], 5, "same_name")
        assert not got[f"{ROLL}:o_namesake"]["followed"]
        assert f"{ROLL}:o_neighbor" not in got  # the namesake's co-owner


def test_strength_is_the_weakest_link_and_a_lead_ends_a_path(
    con: duckdb.DuckDBPyConnection,
) -> None:
    refs = [f"{LIENS}:debt1", f"{LIENS}:alpha", "39001-2", f"{SOS}:business:B1", f"{COURT}:k1"]
    for ref in refs:
        for p in cx.connections(con, ref)["people"]:
            weakest = max(x["strength"] for x in p["path"])
            one_debt = len({x["document"] for x in p["path"]}) == 1
            assert p["strength"] == (weakest if one_debt else max(weakest, 2))
            assert all(x["strength"] < 5 for x in p["path"][:-1])


def test_court_obligors_owe_and_other_defendants_do_not(con: duckdb.DuckDBPyConnection) -> None:
    got = _people(con, f"{COURT}:k1")
    assert _is(got[f"{COURT}:c2"], 1, "on_this_debt")
    assert _is(got[f"{COURT}:c3"], 2, "on_this_record")
    assert _is(got[f"{COURT}:c4"], 2, "not_followed_party")
    from_debtor = _people(con, f"{COURT}:c1")
    guarantor = from_debtor[f"{COURT}:c2"]
    assert _is(guarantor, 1, "co_obligor")
    assert guarantor["path"][0]["to_role"] == "guarantor"
    assert guarantor["path"][0]["note"] == "joint_and_several"
    assert _is(from_debtor[f"{COURT}:c3"], 2, "same_case")
    assert _is(_people(con, f"{COURT}:b1")[f"{COURT}:b2"], 2, "joint_bankruptcy")


def test_father_and_son_and_two_names_in_one(con: duckdb.DuckDBPyConnection) -> None:
    assert _is(_people(con, f"{LIENS}:jr")[f"{LIENS}:sr"], 2, "co_grantee")
    joint = cx.connections(con, f"{ROLL}:joint")["people"]
    assert [p["type"] for p in joint] == ["joint_name"]


def test_start_from_a_parcel_and_from_a_name(con: duckdb.DuckDBPyConnection) -> None:
    got = _people(con, "39001-2")
    assert _is(got[f"{ROLL}:o_spouse"], 2, "on_this_record")
    assert _is(got[f"{LIENS}:stranger"], 2, "on_parcel_document")
    assert _is(got[f"{LIENS}:beta"], 3, "co_debtor")
    starts = cx.named(con, "Quince, Testowner Alpha", "oh")
    assert len(starts) == 4 and f"party:{ROLL}:o_namesake" in starts
    with pytest.raises(LookupError):
        cx.named(con, "TESTOWNER NOBODY HERE")
    for bad in ("39001-404", f"{LIENS}:nothing"):
        with pytest.raises(LookupError):
            cx.resolve(con, bad)


def test_a_mass_document_and_a_busy_party_are_listed_not_followed(
    con: duckdb.DuckDBPyConnection,
) -> None:
    out = cx.connections(con, f"{LIENS}:alpha")
    assert not [p for p in out["people"] if "mass" in p["ref"]]
    assert (f"{LIENS}:list1", 61) in {(h["ref"], h["records"]) for h in out["hubs"]}
    got = _people(con, f"{LIENS}:poor")
    assert _is(got[f"{LIENS}:busy"], 1, "co_debtor") and not got[f"{LIENS}:busy"]["followed"]
    assert not [r for r in got if "tenant" in r]
    busy = cx.connections(con, f"{LIENS}:busy")  # the start is read, newest first
    assert f"{LIENS}:poor" in {p["ref"] for p in busy["people"]}
    assert busy["cut"] == [f"{LIENS}:busy: newest 50 of 61 documents read"]


def test_every_link_is_found_again_and_a_changed_one_is_not(
    con: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    seen = set()
    for ref in (f"{LIENS}:debt1", f"{LIENS}:alpha", "39001-2", f"{SOS}:business:B1",
                f"{COURT}:k1", f"{COURT}:c1", f"{COURT}:b1", f"{ROLL}:joint"):  # fmt: skip
        out = cx.connections(con, ref)
        path = tmp_path / "links.parquet"
        assert cx.store(out, path) == len(out["links"]) > 0
        cur = duckdb.execute("SELECT * FROM read_parquet(?)", [str(path)])
        cols = [d[0] for d in cur.description]
        assert cols == list(cx.LINK_COLUMNS)
        for r in (dict(zip(cols, row, strict=True)) for row in cur.fetchall()):
            assert cx.find_again(con, r), r
            assert not cx.find_again(con, r | {"to_node": f"party:{LIENS}:mass0"}), r
            seen.add(r["via"])
    assert seen == {"document", "case", "judgment", "parcel", "registry", "address", "name"}


@pytest.mark.parametrize("kind", sorted(cx.rules()["link_types"]))
def test_each_link_type_has_a_strength_and_a_label(kind: str) -> None:
    t = cx.rules()["link_types"][kind]
    assert t["strength"] in cx.rules()["strengths"] and t["label"]
    assert not (t["strength"] == 5 and t["follow"])
    assert not {"liable", "liability"} & set(t["label"].split())


def test_rules_reject_a_followed_lead_and_an_unknown_strength(tmp_path: Path) -> None:
    text = cx.RULES.read_text()
    old = "same_name: {strength: 5, follow: false"
    for i, new in enumerate(("same_name: {strength: 5, follow: true",
                             "same_name: {strength: 6, follow: false")):  # fmt: skip
        p = tmp_path / f"{i}.yaml"
        p.write_text(text.replace(old, new))
        with pytest.raises(ValueError, match="same_name"):
            cx.rules(p)


def test_block_is_short_strongest_first_and_counts_the_rest(
    con: duckdb.DuckDBPyConnection,
) -> None:
    w = cx.walk(con, [f"doc:{LIENS}:debt1"])
    text = cx.block(w)
    lines = text.splitlines()
    assert cx.tokens(text) <= 400
    strengths = [int(x[0]) for x in lines[1:-1]]
    assert 0 < len(strengths) <= 10 and strengths == sorted(strengths)
    assert "more (" in lines[-1] and "too common to follow" in lines[-1]
    total = len({(n["name_key"], w.best[k].strength == 5) for k, n in w.names.items()
                 if k in w.best})  # fmt: skip
    assert int(lines[-1].split(" more", 1)[0]) <= total
    alone = cx.block(cx.walk(con, [f"party:{ROLL}:o_firm"], steps=0))
    assert alone.splitlines()[1] == "none found in the loaded records"


def test_the_page_lists_names_by_strength_and_says_what_is_missing(
    con: duckdb.DuckDBPyConnection,
) -> None:
    out = cx.connections(con, f"{LIENS}:debt1")
    text = cx.page(out)
    heads = [x[:5] for x in text.splitlines() if x.startswith("## ") and x[3].isdigit()]
    assert heads == ["## 1.", "## 2.", "## 3.", "## 5."]
    assert "| TESTOWNER EPSILON WILLOW | co-borrower | TESTOWNER ALPHA QUINCE |" in text
    assert "Too common to follow" in text and f"{AGENTS + 1} rows in business_roles" in text
    short = cx.page(out, rows=1)
    assert short.count("| TESTOWNER") < text.count("| TESTOWNER") and "more not shown" in short
    assert "newest 50 of 61" in cx.page(cx.connections(con, f"{LIENS}:busy"))
    assert "EPSILON WILLOW: co-borrower" in cx.text(out) and "not followed: " in cx.text(out)


def test_running_out_of_time_is_said(con: duckdb.DuckDBPyConnection) -> None:
    w = cx.walk(con, [f"party:{LIENS}:alpha"], seconds=0)
    assert w.cut == ["stopped after 0 seconds: more links may exist"]
    assert "incomplete: stopped on time" in cx.block(w)


def test_near_debt_window_edges() -> None:
    d = date(2024, 6, 1)
    assert cx._near_debt(date(2023, 12, 4), [d]) == -180
    assert cx._near_debt(date(2023, 12, 3), [d]) is None
    assert cx._near_debt(date(2025, 6, 1), [d]) == 365
    assert cx._near_debt(None, [d]) is None


MENTIONS = [
    # value, kind, role, record, date: the columns of docs/mentions.md
    ("TESTOWNER ALPHA QUINCE", "name", "debtor", "m1", "2024-06-01"),
    ("TESTOWNER BETA MAPLE", "name", "debtor", "m1", "2024-06-01"),
    ("TESTOWNER LENDING BANK", "business", "creditor", "m1", "2024-06-01"),
    ("1001", "document", "judgment_lien", "m1", "2024-06-01"),
    ("TESTOWNER ALPHA QUINCE", "name", "owner", "39001-9", None),
    ("TESTOWNER IOTA POPLAR", "name", "owner", "39001-9", None),
    ("TESTOWNER ALPHA QUINCE", "name", "defendant", "k9", "2024-01-05"),
    ("TESTOWNER NU SUMAC", "name", "principal", "k9", "2024-01-05"),
    ("24-1", "case", "case", "k9", "2024-01-05"),
    ("TESTOWNER XI LAUREL", "name", "grantor", "m2", "2020-01-05"),
]


def test_the_mentions_table_gives_one_step_and_no_identity(tmp_path: Path) -> None:
    con = connect(tmp_path / "m.duckdb")
    con.execute("CREATE TABLE m (value VARCHAR, kind VARCHAR, role VARCHAR, record VARCHAR, "
                "date DATE, source VARCHAR DEFAULT 'oh.testcounty.liens')")  # fmt: skip
    con.executemany("INSERT INTO m (value, kind, role, record, date) VALUES (?, ?, ?, ?, ?)",
                    MENTIONS)  # fmt: skip
    con.execute("CREATE TABLE mentions AS SELECT *, name_key(value) AS value_key FROM m")
    out = cx.answer(cx.from_mentions(con, "mentions", name="Quince, Testowner Alpha"))
    assert {p["name"].removeprefix("TESTOWNER "): (p["strength"], p["type"])
            for p in out["people"]} == {
        "BETA MAPLE": (1, "co_debtor"), "LENDING BANK": (2, "not_followed_party"),
        "IOTA POPLAR": (2, "co_owner"), "NU SUMAC": (2, "same_case"),
    }  # fmt: skip
    assert len(out["start"]) == 3  # three records of one name: three starts, never one person
    w = cx.from_mentions(con, "mentions", record="m1")
    assert [(p["name"], p["strength"]) for p in cx.answer(w)["people"]] == [
        ("TESTOWNER ALPHA QUINCE", 1), ("TESTOWNER BETA MAPLE", 1),
        ("TESTOWNER LENDING BANK", 2)]  # fmt: skip
    assert "BETA MAPLE" in cx.block(w)
    con.execute("INSERT INTO mentions SELECT value, kind, role, 'r' || i, date, source, value_key "
                "FROM mentions, range(60) t(i) WHERE record = 'm2'")  # fmt: skip
    common = cx.from_mentions(con, "mentions", name="TESTOWNER XI LAUREL")
    assert not common.best and [h["records"] for h in common.hubs.values()] == [61]
    with pytest.raises(ValueError, match="name or a record"):
        cx.from_mentions(con, "mentions")
    con.close()


CALLS: list[tuple[str, dict[str, Any]]] = [
    ("search", {"name": "TESTOWNER ALPHA QUINCE", "state": "OH"}),
    ("show", {"ref": f"{LIENS}:alpha"}),
    ("show", {"ref": f"{SOS}:business:B1"}),
    ("parcel", {"parcel": "39001-2"}),
    ("lien_stack", {"parcel": "39001-1"}),
    ("network", {"ref": f"{LIENS}:alpha"}),
    ("timeline", {"ref": f"{LIENS}:alpha"}),
    ("address", {"address": "1 ELM TEST ST", "zip": "43001"}),
    ("judgments", {"state": "OH", "grades": ["A", "B", "C"]}),
    ("judgments", {"state": "OH", "grades": ["A", "B", "C"], "with_totals": True}),
    ("judgment", {"ref": f"{LIENS}:debt1"}),
    ("leads", {"state": "OH"}),
    ("facts", {"lead_id": 1}),
]


@pytest.mark.parametrize(("tool", "args"), CALLS)
def test_every_answer_carries_the_block(db: Path, tool: str, args: dict[str, Any]) -> None:
    reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": tool, "arguments": args}}, db)  # fmt: skip
    assert reply is not None
    content = reply["result"]["content"]
    assert not reply["result"]["isError"] and len(content) == 3, content[0]["text"][:300]
    json.loads(content[0]["text"])  # the answer itself is unchanged
    text = content[1]["text"]
    assert text.startswith("Related names") and cx.tokens(text) <= 400
    assert len(text.splitlines()) <= 14
    assert content[2]["text"].startswith("Coverage: found")


def test_the_connections_tool_and_an_answer_with_nothing_to_relate(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = mcp_server.call("connections", {"ref": f"{LIENS}:debt1"}, db)
    assert {p["ref"] for p in out["people"]} >= {f"{LIENS}:alpha", f"{LIENS}:beta"}
    assert "links" not in out
    assert mcp_server.call("connections", {"ref": f"{LIENS}:debt1", "links": True}, db)["links"]
    assert mcp_server.related("search", {}, [], db) == ""

    def broken(*_a: object, **_k: object) -> str:
        raise duckdb.Error("no such table")

    monkeypatch.setattr(cx, "related", broken)
    said = mcp_server.related("show", {"ref": f"{LIENS}:alpha"}, {"ref": "x"}, db)
    assert said == "Related names: not available for this answer (Error)"


# -- the network -----------------------------------------------------------------------------------

READ_IN = {"co_borrower", "got_land", "later_company"}  # edges search.network never drew


def _nodes(net: dict[str, Any]) -> dict[str, tuple[Any, ...]]:
    """Each node, less a company's label: the old network printed its number, the new its name."""
    return {n["id"]: (n["kind"], n["label"] if n["kind"] != "business" else "", n.get("party_kind"))
            for n in net["nodes"]}  # fmt: skip


def _edges(net: dict[str, Any]) -> set[tuple[str, str, str]]:
    return {(e["from"], e["to"], e["kind"]) for e in net["edges"]}


def test_the_network_keeps_the_debtor_whose_company_shares_an_agent(
    db: Path, con: duckdb.DuckDBPyConnection
) -> None:
    ref = f"{SOS}:s_alpha"
    old = {n["id"] for n in search.network(con, ref)["nodes"]}
    assert len(old) == 200 and f"party:{ref}" not in old  # what it did: 200 companies, no debtor
    net = mcp_server.call("network", {"ref": ref}, db)
    ids = [n["id"] for n in net["nodes"]]
    assert ids[0] == f"party:{ref}" and f"party:{LIENS}:alpha" in ids
    assert f"business:{SOS}:B1" in ids and f"party:{SOS}:agent" in ids
    assert not [i for i in ids if ":X" in i or i.endswith(":Y1")]  # neither agent's other clients
    assert (f"{SOS}:agent", AGENTS + 1) in {(h["ref"], h["records"]) for h in net["hubs"]}
    assert net["showing"] == f"{len(ids)} of {len(ids)} nodes, up to 2 steps out"
    assert net["cut"] == []


def test_a_cut_network_keeps_the_nearest_and_says_so(con: duckdb.DuckDBPyConnection) -> None:
    ref = f"{LIENS}:alpha"
    whole = cx.network(con, ref)
    steps = [n["step"] for n in whole["nodes"]]
    assert steps == sorted(steps) and steps[0] == 0 and steps[-1] == 2
    some = cx.network(con, ref, max_nodes=30)
    assert some["nodes"] == whole["nodes"][:30]
    assert some["showing"].startswith("30 of ") and "the farthest first" in some["cut"][-1]
    near = {n["id"] for n in some["nodes"]}
    assert all({e["from"], e["to"]} <= near for e in some["edges"])


def test_small_networks_do_not_change(con: duckdb.DuckDBPyConnection) -> None:
    """For every party of the index: the new network is the old one, and where they differ the
    old one had walked through a role, an address or a hub the rules stop at."""
    everyone, quiet = 10**9, set(cx.rules()["not_followed_roles"]) - search.HUB_ROLES
    same = 0
    for src, pid in con.execute("SELECT source_id, party_id FROM names ORDER BY ALL").fetchall():
        old = search.network(con, f"{src}:{pid}", 2, everyone)
        new = cx.network(con, f"{src}:{pid}", 2, everyone)
        edges = {e for e in _edges(new) if e[2] not in READ_IN}
        assert _nodes(new).items() <= _nodes(old).items() and edges <= _edges(old)
        kinds = {k for _a, _b, k in _edges(old)}
        if new["hubs"] or "same_address" in kinds or {k.split(":")[-1] for k in kinds} & quiet:
            continue
        assert (_nodes(new), edges) == (_nodes(old), _edges(old)), pid
        same += 1
    assert same >= 10


def test_a_network_reads_co_borrowers_buyers_and_later_companies(
    con: duckdb.DuckDBPyConnection,
) -> None:
    edges = _edges(cx.network(con, f"{LIENS}:alpha", 1))
    me = f"party:{LIENS}:alpha"
    assert (me, f"party:{LIENS}:cobor", "co_borrower") in edges
    # the two deeds inside the window, not the two just outside it
    got = {b for _a, b, k in edges if k == "got_land"}
    assert got == {f"party:{LIENS}:buyer0", f"party:{LIENS}:buyer1"}


def test_a_network_starts_from_a_party(
    con: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    for ref in (f"{SOS}:business:B1", "39001-1", f"{LIENS}:nobody"):
        with pytest.raises(LookupError, match="network starts from a party"):
            cx.network(con, ref)
    whole = cx.network(con, f"{LIENS}:alpha")
    beta = "BETA MAPLE TESTOWNER"
    monkeypatch.setattr(cx, "suppression_keys", lambda: frozenset({beta}))
    net = cx.network(con, f"{LIENS}:alpha")
    assert len(net["nodes"]) == len(whole["nodes"]) - 1 and "BETA" not in json.dumps(net["nodes"])
    hidden = cx.network(con, f"{LIENS}:beta")
    assert hidden["nodes"] == [] and hidden["cut"] == ["the name is on a suppression list"]


def _successors(tmp: Path) -> duckdb.DuckDBPyConnection:
    """A company in debt, the two people who run it, and what each formed later."""
    w = World()
    w.party(LIENS, "firm", "ORCHARD LLC", kind="org")
    w.party(LIENS, "bank", "LENDING BANK", kind="org")
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, firm="debtor", bank="creditor")
    w.doc(LIENS, "loan", "MORTGAGE", "2023-06-01", None, firm="borrower", both="borrower",
          bank="lender")  # fmt: skip
    w.doc(LIENS, "deed", "DEED", "2024-09-01", None, firm="grantor", buyer="grantee")
    w.party(LIENS, "both", "EPSILON WILLOW", 5)
    w.party(LIENS, "buyer", "BUYERAAA HAZEL", 6)
    w.party(SOS, "boss", "MU SPRUCE", 1)
    w.party(SOS, "agent", "SMALL AGENT", 9)
    w.firm("B1", "ORCHARD LLC", "2019-01-01", boss="manager", agent="registered_agent")
    w.firm("B2", "ORCHARD TWO LLC", "2024-07-01", boss="member", agent="registered_agent")
    w.firm("B0", "OLDER LLC", "2018-01-01", boss="member")
    w.firm("B3", "CLIENT LLC", "2024-08-01", agent="registered_agent")
    # a namesake of each: same printed name, another address and ZIP
    w.party(SOS, "boss2", "MU SPRUCE", 77, "44999")
    w.firm("N1", "NAMESAKE LLC", "2024-07-02", boss2="member")
    for pid, name in (("both2", "EPSILON WILLOW"), ("buyer2", "BUYERAAA HAZEL")):
        w.party(LIENS, pid, name, 77, "44999")
        w.party(LIENS, f"{pid}_mate", f"{pid.upper()} MATE")
        w.doc(LIENS, f"{pid}_deed", "MORTGAGE", "2024-07-07", None,
              **{pid: "borrower", f"{pid}_mate": "borrower"})  # fmt: skip
    write_sources(tmp / "lake", w.sources)
    return _index(tmp / "lake", tmp / "i.duckdb")


def test_successors_co_borrowers_and_buyers_and_not_their_namesakes(tmp_path: Path) -> None:
    con = _successors(tmp_path)
    got = {p["ref"]: p for p in cx.connections(con, f"{LIENS}:firm")["people"]}
    later = got[f"{SOS}:business:B2"]
    assert _is(later, 3, "successor_company")  # through the company's registry record
    note = later["path"][-1]["note"]
    assert note == "formed 30 days after a debt of TESTOWNER ORCHARD LLC"
    assert _is(got[f"{SOS}:business:B0"], 3, "runs_company")  # formed before the debt
    assert _is(got[f"{LIENS}:both"], 1, "co_borrower")
    assert _is(got[f"{LIENS}:buyer"], 2, "got_land")
    assert got[f"{LIENS}:buyer"]["path"][-1]["note"] == "92 days after a debt"
    assert f"{SOS}:business:B3" not in got  # shares only the agent
    # the namesakes: at most a lead, and nothing of theirs is reached through one
    for pid in (f"{SOS}:boss2", f"{LIENS}:both2", f"{LIENS}:buyer2"):
        assert pid not in got or (got[pid]["strength"] == 5 and not got[pid]["followed"])
    for theirs in (f"{SOS}:business:N1", f"{LIENS}:both2_mate", f"{LIENS}:buyer2_mate"):
        assert theirs not in got
    net = _edges(cx.network(con, f"{SOS}:boss", 1))
    assert not [e for e in net if e[2] == "later_company"]  # the debt is the company's, not theirs
    con.close()
