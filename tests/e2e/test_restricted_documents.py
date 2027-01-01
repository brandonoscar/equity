"""Child-support and hospital / medical liens inside a county's recorder index, and in Colorado's
state lien filings: stored, listed on their own parcel (flagged, parties withheld, still a lien
ahead) and in no search across people (equity.restricted_docs). Told apart by the printed type."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import connections, facts, forensic, mcp_server, restricted_docs, search, search_index
from equity import opportunities as opp
from equity.adapters import recorder_platform as rp
from equity.search_index import compact, pull
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources
from tests.test_search_index import MemStore

REC = "tx.tom_green.recorder_index"  # its type names are printed whole
CODED = "ok.cleveland.recorder_index"  # prints codes only: HL is HOSPITAL LIEN in its config
UCC = "co.sos.ucc"  # state filings, outside config/recorders
PERMITS = "tx.testcity.permits"  # no recorder config
ROLL = "tx.testcounty.parcels"
PARCEL = "48451-0001"
ONLY = "TESTOWNER ALPHA TESTMID"  # on a child-support lien, and an owner
BOTH = "TESTOWNER BETA TESTMID"  # on a child-support lien and on a judgment
SICK = "TESTOWNER GAMMA TESTMID"  # on a hospital lien
HOLDER = "TESTOWNER KINGSLEY TESTMID"  # owed the child support
ADDR = {"city": "TESTVILLE", "state": "TX", "zip5": "76901"}


def _doc(
    uid: str, raw: str, doc_type: str = "STATUTORY_LIEN", amount: int = 9000
) -> dict[str, Any]:
    return {"instrument_uid": uid, "doc_type": doc_type, "doc_type_raw": raw,
            "recorded_on": "2025-01-15", "principal_amount": amount}  # fmt: skip


def _on(uid: str, party: str, role: str = "debtor") -> dict[str, Any]:
    return {"instrument_uid": uid, "party_id": party, "role": role}


WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    ROLL: {
        "party": [{"party_id": "o1", "raw_name": ONLY, "address_id": "a1"},
                  {"party_id": "o2", "raw_name": BOTH, "address_id": "a2"},
                  {"party_id": "o3", "raw_name": SICK, "address_id": "a3"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": PARCEL},
                           {"party_id": "o2", "parcel_uid": "48451-0002"},
                           {"party_id": "o3", "parcel_uid": "48451-0003"}],
        "parcel": [{"parcel_uid": f"48451-000{n}", "situs_address_id": f"a{n}"} for n in (1, 2, 3)],
        "parcel_assessment": [{"parcel_uid": f"48451-000{n}", "tax_year": 2025,
                               "appraised_total": 200000} for n in (1, 2, 3)],
        "address": [{"address_id": f"a{n}", "line1": f"{n} ELM TEST ST", **ADDR}
                    for n in (1, 2, 3)],
    },
    REC: {
        "party": [{"party_id": "d1", "raw_name": ONLY, "address_id": "a1"},
                  {"party_id": "d2", "raw_name": BOTH, "address_id": "a2"},
                  {"party_id": "d3", "raw_name": SICK, "address_id": "a3"},
                  {"party_id": "c1", "raw_name": HOLDER}],
        "instrument": [_doc("cs1", "CHILD SUPPORT LIEN"), _doc("cs2", "CHILD SUPPORT LIEN"),
                       _doc("rel1", "RELEASE CHILD SUPPORT LIEN", "RELEASE"),
                       _doc("hosp1", "HOSPITAL LIEN"),
                       _doc("j1", "ABSTRACT JUDGMENT", "ABSTRACT_OF_JUDGMENT", 30000)],
        "instrument_party": [_on("cs1", "d1"), _on("cs1", "c1", "creditor"), _on("cs2", "d2"),
                             _on("rel1", "d1"), _on("hosp1", "d3"), _on("j1", "d2")],
        "instrument_parcel": [{"instrument_uid": "cs1", "parcel_uid": PARCEL},
                              {"instrument_uid": "j1", "parcel_uid": "48451-0002"}],
        "address": [{"address_id": f"a{n}", "line1": f"{n} ELM TEST ST", **ADDR}
                    for n in (1, 2, 3)],
    },
    PERMITS: {
        "party": [{"party_id": "p1", "raw_name": "TESTOWNER EPSILON TESTMID"}],
        "instrument": [_doc("p1", "TEST ANIMAL HOSPITAL", "OTHER")],
        "instrument_party": [_on("p1", "p1")],
    },
    UCC: {
        "party": [{"party_id": "h1", "raw_name": "TESTOWNER HARRIET TESTMID"},
                  {"party_id": "h2", "raw_name": "TESTOWNER IGNATIUS TESTMID"},
                  {"party_id": "h3", "raw_name": "TESTOWNER JOSEPHINE TESTMID"},
                  {"party_id": "h4", "raw_name": "TESTOWNER LEOPOLD TESTMID"},
                  {"party_id": "h5", "raw_name": "TESTOWNER MORTIMER TESTMID"}],
        "instrument": [_doc("u1", "Hospital lien"),
                       _doc("u2", "Hospital lien amendment-termination", "RELEASE"),
                       _doc("u3", "Filing officer correction", "MODIFICATION"),
                       _doc("u4", "Other statutory lien"),
                       _doc("u5", "Filing officer correction", "MODIFICATION")],
        "instrument_party": [_on("u1", "h1"), _on("u2", "h2"), _on("u3", "h3"),
                             _on("u4", "h4"), _on("u5", "h5")],
        # u3 corrects the hospital lien only; u5 corrects an ordinary lien too
        "instrument_ref": [{"from_uid": f, "to_uid": t, "ref_type": r} for f, t, r in (
            ("u2", "u1", "releases"), ("u3", "u1", "corrects"), ("u5", "u1", "corrects"),
            ("u5", "u4", "corrects"))],
    },
}  # fmt: skip


def _build(tmp: Path) -> duckdb.DuckDBPyConnection:
    write_sources(tmp / "lake", WORLD)
    return _index(tmp / "lake", tmp / "index.duckdb")


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    return _build(tmp_path)


@pytest.fixture
def before(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> duckdb.DuckDBPyConnection:
    """The same world in an index built before the rule."""
    with monkeypatch.context() as m:
        m.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
        c = _build(tmp_path)
    c.execute("DROP TABLE restricted_types")
    c.execute("DROP TABLE restricted_documents")
    return c


def _refs(con: duckdb.DuckDBPyConnection, name: str) -> set[str]:
    return {h.ref for h in search.search(con, name, "TX")}


def _nowhere(con: duckdb.DuckDBPyConnection) -> None:
    """Nobody is reachable through the hidden liens; the judgment beside them still is."""
    assert _refs(con, ONLY) == {f"{ROLL}:o1"}
    assert _refs(con, SICK) == {f"{ROLL}:o3"}
    assert _refs(con, HOLDER) == set()
    assert _refs(con, BOTH) == {f"{ROLL}:o2", f"{REC}:d2"}
    assert search.show(con, f"{REC}:d1") is None and search.show(con, f"{REC}:d3") is None
    kept = search.show(con, f"{REC}:d2")
    assert kept is not None and "cs2" not in str(kept) and "j1" in str(kept)
    leads = mcp_server.leads(con, {"state": "TX"})
    assert [x["debtor_name"] for x in leads] == [BOTH]
    assert "cs2" not in str(leads) and "9000" not in str(leads)
    assert "cs2" not in str(facts.fact_sheet(con, int(leads[0]["lead_id"])))
    names = con.execute("SELECT DISTINCT name_key FROM debtor_owner_candidates").fetchall()
    assert names == con.execute("SELECT DISTINCT name_key(?)", [BOTH]).fetchall()
    assert "cs1" not in str(search.network(con, f"{ROLL}:o1"))
    people = search.address_search(con, "1 ELM TEST ST", "76901")["parties"]
    assert [p["ref"] for p in people] == [f"{ROLL}:o1"]
    assert "error" in forensic.timeline(con, f"{REC}:d1")
    assert con.execute("SELECT count(*) FROM name_words WHERE source_id = ? AND word = 'KINGSLEY'",
                       [REC]).fetchone() == (0,)  # fmt: skip


def test_the_liens_name_nobody_in_a_search(con: duckdb.DuckDBPyConnection) -> None:
    _nowhere(con)
    assert con.execute("SELECT count(*) FROM restricted_types").fetchone() == (5,)
    papers = con.execute("SELECT instrument_uid FROM restricted_documents ORDER BY 1").fetchall()
    assert [u for (u,) in papers] == ["cs1", "cs2", "hosp1", "rel1", "u1", "u2", "u3"]


def test_colorado_hospital_liens(con: duckdb.DuckDBPyConnection) -> None:
    """And a correction that says only "Filing officer correction" but cites one. The state's
    other liens stay."""
    for who, there in (("HARRIET", False), ("IGNATIUS", False), ("JOSEPHINE", False),
                       ("LEOPOLD", True), ("MORTIMER", True)):  # fmt: skip
        hits = search.search(con, f"TESTOWNER {who} TESTMID", "CO")
        assert (who in {w for h in hits for w in h.raw_name.split()}) is there, who
    kept = con.execute("SELECT count(*) FROM instruments WHERE source_id = ?", [UCC]).fetchone()
    assert kept == (5,)


def test_unhidden_they_are_leads(before: duckdb.DuckDBPyConnection) -> None:
    """The control: without the rule, two people are leads on these liens alone."""
    assert f"{REC}:d1" in _refs(before, ONLY) and f"{REC}:d3" in _refs(before, SICK)
    names = {x["debtor_name"] for x in mcp_server.leads(before, {"state": "TX"})}
    assert names == {ONLY, BOTH, SICK}
    docs = search.show_parcel(before, PARCEL)[0]["documents"]
    assert [d["restricted"] for d in docs] == [False] and docs[0]["parties"]


def test_the_document_stays_on_its_parcel(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    """Stored, a lien ahead there, and flagged; the lake is not touched."""
    docs = search.show_parcel(con, PARCEL)[0]["documents"]
    assert [(d["instrument_uid"], d["restricted"], d["parties"]) for d in docs] == [
        ("cs1", True, [])
    ]
    other = search.show_parcel(con, "48451-0002")[0]["documents"]
    assert [(d["instrument_uid"], d["restricted"], len(d["parties"])) for d in other] == [
        ("j1", False, 1)
    ]
    assert con.execute("SELECT count(*) FROM instruments WHERE source_id = ?",
                       [REC]).fetchone() == (5,)  # fmt: skip
    lake = tmp_path / "lake" / REC / "instrument_party" / "*.parquet"
    assert con.execute(f"SELECT count(*) FROM '{lake}'").fetchone() == (6,)


def test_a_category_leaves_them_out(con: duckdb.DuckDBPyConnection) -> None:
    """A category listing documents gives a row to one that names nobody: not to these."""
    ctx = opp._prepare(con, opp.load(), None, "TX")
    part = opp._inst_rows("i.doc_type IN ('STATUTORY_LIEN', 'ABSTRACT_OF_JUDGMENT')", None,
                          "('creditor')", ctx)  # fmt: skip
    got = con.execute(f"SELECT DISTINCT instrument_uid FROM ({part.sql})").fetchall()
    assert got == [("j1",)]


def test_an_older_index_is_put_right_by_compact(before: duckdb.DuckDBPyConnection) -> None:
    compact(before)
    _nowhere(before)
    n = before.execute("SELECT count(*) FROM instrument_parties").fetchone()
    compact(before)  # again: nothing more to take out
    assert before.execute("SELECT count(*) FROM instrument_parties").fetchone() == n


def test_an_older_export_is_put_right_by_a_pull(
    before: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    before.execute(search_index.SCHEMA)
    store = MemStore()
    search_index.export(before, store, tmp_path / "work", log=lambda _m: None)
    db = tmp_path / "pulled.duckdb"
    pull(store, db, tmp_path / "work2", log=lambda _m: None)
    _nowhere(search_index.connect(db))


def test_a_crash_part_way_takes_nothing_out(
    before: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Names left without their links would be found by a search and by no later compact."""
    whole = restricted_docs.withhold

    def cut(con: duckdb.DuckDBPyConnection, source_id: str | None = None) -> dict[str, int]:
        con.execute("DELETE FROM instrument_parties WHERE instrument_uid = 'cs1'")
        raise KeyboardInterrupt

    n = before.execute("SELECT count(*) FROM instrument_parties").fetchone()
    monkeypatch.setattr(restricted_docs, "withhold", cut)
    with pytest.raises(KeyboardInterrupt):
        compact(before)
    assert before.execute("SELECT count(*) FROM instrument_parties").fetchone() == n
    monkeypatch.setattr(restricted_docs, "withhold", whole)
    compact(before)
    _nowhere(before)


def test_an_interrupted_pull_stores_the_leads_again(
    before: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pull cut off by the code before the rule, then finished by this one."""
    before.execute(search_index.SCHEMA)
    store, db = MemStore(), tmp_path / "pulled.duckdb"
    search_index.export(before, store, tmp_path / "work", log=lambda _m: None)

    def stop(*_a: Any, **_k: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
        m.setattr(search_index, "build_trust_facts", stop)  # after the leads
        with pytest.raises(KeyboardInterrupt):
            pull(store, db, tmp_path / "work2", log=lambda _m: None)
    pull(store, db, tmp_path / "work2", log=lambda _m: None)
    _nowhere(search_index.connect(db))


def test_a_type_no_longer_hidden_comes_back(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its names are only in the lake: compact marks the source, the next build reads it."""
    monkeypatch.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
    compact(con)
    lake = search_index.FileSource(tmp_path / "lake")
    assert search_index.build(con, lake, workers=1, log=lambda _m: None) == [UCC, REC]
    compact(con)
    assert f"{REC}:d1" in _refs(con, ONLY)


def test_an_older_index_still_answers(before: duckdb.DuckDBPyConnection) -> None:
    """Read before its next compact: no table, nothing hidden, no error."""
    assert restricted_docs.types(before) == set() and restricted_docs.not_hidden(before, "i") == ""
    assert search.show_parcel(before, PARCEL)


def test_unhidden_after_a_pull_comes_back(
    con: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The export says what it hid; the matcher rows that went load again too."""
    con.execute("INSERT INTO matcher_runs (state, version) VALUES ('TX', 'v1'), ('TX-A', 'v1'), "
                "('OH', 'v1')")  # fmt: skip
    store, db = MemStore(), tmp_path / "pulled.duckdb"
    search_index.export(con, store, tmp_path / "work", log=lambda _m: None)
    monkeypatch.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
    pull(store, db, tmp_path / "work2", log=lambda _m: None)
    got = search_index.connect(db)
    assert got.execute("SELECT state FROM matcher_runs").fetchall() == [("OH",)]
    lake = search_index.FileSource(tmp_path / "lake")
    assert search_index.build(got, lake, workers=1, log=lambda _m: None) == [UCC, REC]
    assert got.execute("SELECT count(*) FROM restricted_parties").fetchone() == (0,)
    compact(got)
    assert f"{REC}:d1" in _refs(got, ONLY)


def test_a_pull_cut_off_inside_a_stored_view(
    before: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Chunks the older code finished are not kept."""
    before.execute(search_index.SCHEMA)
    store, db = MemStore(), tmp_path / "pulled.duckdb"
    search_index.export(before, store, tmp_path / "work", log=lambda _m: None)

    whole = search_index.store_view

    def cut(con: duckdb.DuckDBPyConnection, table: str, *_a: Any, **_k: Any) -> int:
        whole(con, table)  # every chunk done, the swap not
        con.execute(f"CREATE TABLE _{table}_new AS SELECT * FROM {table}")
        con.execute(f"CREATE TABLE _{table}_done AS {search_index.STORED_VIEWS[table][3]}")
        con.execute(f"ALTER TABLE _{table}_done RENAME COLUMN state TO chunk")
        raise KeyboardInterrupt

    with monkeypatch.context() as m:
        m.setattr(restricted_docs, "hidden_types", lambda *_a, **_k: [])
        m.setattr(search_index, "store_view", cut)
        with pytest.raises(KeyboardInterrupt):
            pull(store, db, tmp_path / "work2", log=lambda _m: None)
    pull(store, db, tmp_path / "work2", log=lambda _m: None)
    _nowhere(search_index.connect(db))


def test_which_papers_go_with_a_lien() -> None:
    """A paper about a paper about one goes; not one naming another kind of lien, nor a number
    an ordinary document shares."""
    c = duckdb.connect()
    c.execute(search_index.SCHEMA)
    for uid, printed, kind in (
        ("h", "Hospital lien", "STATUTORY_LIEN"), ("r", "Release", "RELEASE"),
        ("r2", "Correction", "MODIFICATION"), ("r3", "Correction", "MODIFICATION"),
        ("dt", "RELEASE OF DEED OF TRUST", "RELEASE"), ("lien", "Notice", "OTHER"),
        ("two", "Hospital lien", "STATUTORY_LIEN"), ("two", "DEED", "DEED"),
    ):  # fmt: skip
        c.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type_raw, doc_type) "
                  "VALUES (?, ?, ?, ?)", [UCC, uid, printed, kind])  # fmt: skip
    for a, b in (("r", "h"), ("r2", "r"), ("r2", "h"), ("r3", "r2"), ("dt", "h"), ("lien", "h")):
        c.execute("INSERT INTO instrument_refs (source_id, from_uid, to_uid) VALUES (?, ?, ?)",
                  [UCC, a, b])  # fmt: skip
    assert restricted_docs.sync(c) == 4
    got = c.execute("SELECT instrument_uid FROM restricted_documents ORDER BY 1").fetchall()
    assert [u for (u,) in got] == ["h", "r", "r2", "r3"]


def test_matcher_rows_about_them_go(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("INSERT INTO m_matches (state, debtor_party_id, instrument_uid) VALUES "
                "('TX', 'd2', 'j1'), ('TX', 'zz', 'cs1')")  # fmt: skip
    con.execute("INSERT INTO m_debtor_summary (state, debtor_party_id, liens) VALUES "
                "('TX', 'd1', 1), ('TX', 'd2', 1), ('TX', 'd9', 1)")  # fmt: skip
    con.execute("INSERT INTO m_person_of VALUES ('TX', 'd1', 'x1'), ('TX', 'd2', 'x2'), "
                "('TX', 'd9', 'x9')")  # fmt: skip
    con.execute("INSERT INTO m_people (state, person_id) VALUES ('TX', 'x1'), ('TX', 'x2'), "
                "('TX', 'x9')")  # fmt: skip
    con.execute("ALTER TABLE m_transfer_flags ADD COLUMN IF NOT EXISTS debt_uid VARCHAR")
    con.execute("INSERT INTO m_transfer_flags (state, debt_uid) VALUES ('TX', 'cs1'), ('TX', 'j1')")
    con.execute("INSERT INTO m_claim_assignment (state, uid) VALUES ('TX', 'cs1'), ('TX', 'j1')")
    compact(con)
    for table, col in (("m_matches", "instrument_uid"), ("m_transfer_flags", "debt_uid"),
                       ("m_claim_assignment", "uid")):  # fmt: skip
        assert con.execute(f"SELECT {col} FROM {table}").fetchall() == [("j1",)], table
    # nor the totals of anyone on one, matched to an owner or not (d2 is on a judgment too)
    assert con.execute("SELECT debtor_party_id FROM m_debtor_summary").fetchall() == [("d9",)]
    assert con.execute("SELECT person_id FROM m_people").fetchall() == [("x9",)]


def test_other_printed_types_stay(con: duckdb.DuckDBPyConnection) -> None:
    """A permit's printed type can be a business's name; so can a type that is a tax."""
    assert _refs(con, "TESTOWNER EPSILON TESTMID") == {f"{PERMITS}:p1"}
    assert restricted_docs.hidden_types(PERMITS, ["HOSPITAL LIEN"]) == []
    stay = ["HOSPITAL DISTRICT TAX LIEN", "WAGE LIEN", "LATERAL SUPPORT AGREEMENT", "DEED",
            "JUDGMENT ABSTRACT NON SUPPORT", "MECHANICS LIEN", "STATUTORY_LIEN", ""]  # fmt: skip
    assert restricted_docs.hidden_types(REC, stay) == []


def test_a_code_is_read_from_the_countys_own_list() -> None:
    got = restricted_docs.hidden_types(CODED, ["HL", "RHL", "MED", "WD", "MTG", "hl (satisfied)"])
    assert got == ["HL", "MED", "RHL", "hl (satisfied)"]


def test_every_countys_types_are_read() -> None:
    """Each type a recorder config calls a support or medical lien is hidden by its code, and no
    type it calls anything else is, by its code or its name."""
    hidden = 0
    for sid, path in restricted_docs._configs().items():
        data = rp._parsed(path.read_text(encoding="utf-8"))
        codes = data.get("codes") if isinstance(data, dict) else None
        hide, keep = set(), set()
        for code, v in codes.items() if isinstance(codes, dict) else ():
            name = str(v.get("name") or v.get("desc") or code) if isinstance(v, dict) else code
            if rp.support_or_medical_lien(rp._type_words(str(code), v)):
                hide.add(str(code))
            else:
                keep |= {str(code), str(name)}
        assert set(restricted_docs.hidden_types(sid, hide)) == hide, sid
        assert restricted_docs.hidden_types(sid, keep) == [], sid
        hidden += len(hide)
    assert hidden > 100


def test_connections_name_nobody_on_them(con: duckdb.DuckDBPyConnection) -> None:
    got = str(connections.connections(con, f"{ROLL}:o1"))
    assert HOLDER not in got
