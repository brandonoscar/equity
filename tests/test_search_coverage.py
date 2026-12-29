"""Every search tool gives one of three answers about what it covered: found, nothing found in
N sources, or not covered and why (equity.search_coverage)."""

from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from equity import mcp_server, opportunities
from equity import search_coverage as sc
from equity.adapters.registry import REGISTRY
from equity.search_index import FileSource, connect
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

LIENS, ROLL, SOS = "oh.testcounty.liens", "oh.testcounty.parcels", "oh.sos.business"
HIDDEN = "oh.testcounty.warrants"  # a kind of debt kept out of searches
ALPHA = "TESTOWNER ALPHA QUINCE"
SOURCES: dict[str, dict[str, list[dict[str, Any]]]] = {
    ROLL: {
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", "city": "TESTVILLE",
                     "state": "OH", "zip5": "43001"}],
        "party": [{"party_id": "o1", "raw_name": ALPHA, "address_id": "a1"},
                  {"party_id": "o2", "raw_name": "TESTOWNER BETA MAPLE"}],
        "parcel": [{"parcel_uid": "39001-1", "parid_raw": "1", "situs_address_id": "a1"},
                   {"parcel_uid": "39001-2", "parid_raw": "2"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-1"},
                           {"party_id": "o2", "parcel_uid": "39001-2"}],
        "parcel_assessment": [{"parcel_uid": "39001-1", "tax_year": 2025,
                               "appraised_total": 200000}],
    },
    LIENS: {
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", "city": "TESTVILLE",
                     "state": "OH", "zip5": "43001"},
                    {"address_id": "a2", "line1": "7 ASH TEST ST", "city": "TESTVILLE",
                     "state": "OH", "zip5": "43001"}],
        "party": [{"party_id": "alpha", "raw_name": ALPHA, "address_id": "a1"},
                  {"party_id": "bank", "raw_name": "TESTOWNER LENDING BANK", "party_kind": "org"},
                  {"party_id": "pat", "raw_name": "TESTOWNER PATIENCE ELDER", "address_id": "a2"},
                  {"party_id": "alone", "raw_name": "TESTOWNER OMEGA CEDAR"}],
        "instrument": [
            {"instrument_uid": "debt1", "doc_type": "JUDGMENT_LIEN", "recorded_on": "2020-06-01",
             "principal_amount": 50000},
            {"instrument_uid": "deed1", "doc_type": "DEED", "recorded_on": "2021-01-05",
             "consideration": 1},
            {"instrument_uid": "typo", "doc_type": "OTHER", "recorded_on": "0205-01-05"}],
        "instrument_party": [
            {"instrument_uid": "debt1", "party_id": "alpha", "role": "debtor"},
            {"instrument_uid": "debt1", "party_id": "bank", "role": "creditor"},
            {"instrument_uid": "deed1", "party_id": "alpha", "role": "grantor"}],
        "instrument_parcel": [{"instrument_uid": "debt1", "parcel_uid": "39001-1"}],
    },
    SOS: {
        "party": [{"party_id": "p1", "raw_name": ALPHA}],
        "business": [{"sos_id": "B1", "name": "TESTOWNER QUINCE LLC", "formed_on": "2019-01-01"}],
        "business_role": [{"sos_id": "B1", "party_id": "p1", "role": "manager"}],
    },
    HIDDEN: {"party": [{"party_id": "w1", "raw_name": "TESTOWNER GAMMA HAZEL"}]},
    "ky.testcounty.liens": {"party": [{"party_id": "k1", "raw_name": "TESTOWNER KAPPA BIRCH"}]},
}  # fmt: skip
KY = "ky.testcounty.liens:k1"  # a source of names only, in a state with nothing else loaded
PAT = f"{LIENS}:pat"  # an address of their own, and nothing else on record
OMEGA, NOBODY = f"{LIENS}:alone", f"{LIENS}:nobody"
GONE = "ky.henderson.recorder_index:x1"  # registered, not in this index


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("coverage")
    write_sources(tmp / "lake", SOURCES)
    _index(tmp / "lake", tmp / "i.duckdb").close()
    return tmp / "i.duckdb"


@pytest.fixture(autouse=True)
def kinds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    p = tmp_path / "debt_kinds.yaml"
    p.write_text(f"restricted_kinds: [warrant]\nsources:\n  {HIDDEN}: warrant\n")
    monkeypatch.setenv("EQUITY_DEBT_KINDS", str(p))


def ask(db: Path, tool: str, args: dict[str, Any]) -> str:
    """The Coverage text of one tool call, as a caller gets it."""
    reply = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                               "params": {"name": tool, "arguments": args}}, db)  # fmt: skip
    assert reply is not None
    return str(reply["result"]["content"][-1]["text"])


OH = {"state": "OH"}
# tool -> (a call that finds, one that finds nothing, one the index cannot answer)
THREE: dict[str, tuple[dict[str, Any], dict[str, Any], dict[str, Any]]] = {
    "search": ({"name": ALPHA, **OH}, {"name": "TESTOWNER ZETA YARROW", **OH},
               {"name": ALPHA, "state": "NV"}),
    "show": ({"ref": f"{LIENS}:alpha"}, {"ref": NOBODY}, {"ref": GONE}),
    "parcel": ({"parcel": "39001-1"}, {"parcel": "39001-99"}, {"parcel": "39003-1"}),
    "grade": ({"debtor_ref": f"{LIENS}:alpha", "owner_ref": f"{ROLL}:o1"},
              {"debtor_ref": NOBODY, "owner_ref": f"{ROLL}:o1"},
              {"debtor_ref": GONE, "owner_ref": f"{ROLL}:o1"}),
    "network": ({"ref": f"{LIENS}:alpha"}, {"ref": OMEGA}, {"ref": GONE}),
    "connections": ({"ref": f"{LIENS}:alpha"}, {"ref": OMEGA}, {"ref": GONE}),
    "leads": (OH, {**OH, "min_debt": 9e9}, {"state": "NV"}),
    "judgments": ({**OH, "grades": ["A", "B", "C"]}, {**OH, "min_amount": 9e9}, {"state": "NV"}),
    "judgment": ({"ref": f"{LIENS}:debt1"}, {"ref": f"{LIENS}:nope"}, {"ref": GONE}),
    "facts": ({"lead_id": 1}, {"lead_id": 999}, {"lead_id": 1}),  # third: with no leads table
    "address": ({"address": "1 ELM TEST ST", "zip": "43001"},
                {"address": "9 OAK TEST ST", "zip": "43001"},
                {"address": "1 ELM TEST ST", "zip": "89501"}),
    "lien_stack": ({"parcel": "39001-1"}, {"parcel": "39001-2"}, {"parcel": "39003-1"}),
    "transfer_badges": ({"ref": f"{LIENS}:alpha"}, {"ref": OMEGA}, {"ref": KY}),
    "entity_ring": ({"ref": f"{LIENS}:alpha"}, {"ref": OMEGA}, {"ref": KY}),
    "timeline": ({"ref": f"{LIENS}:alpha"}, {"ref": OMEGA}, {"ref": GONE}),
    "household": ({"ref": f"{LIENS}:alpha"}, {"ref": PAT}, {"ref": KY}),
    "category": ({"category": "money_judgments", **OH}, {"category": "mechanics_liens", **OH},
                 {"category": "tax_deeds", **OH}),
    "creditor_portfolios": ({**OH, "min_leads": 1}, {**OH, "min_leads": 50}, {"state": "NV"}),
}  # fmt: skip


def test_every_search_tool_is_in_the_table() -> None:
    assert set(THREE) == {t["name"] for t in mcp_server.TOOLS} - {"coverage"}


@pytest.mark.parametrize("tool", THREE)
def test_three_answers(db: Path, tool: str, tmp_path: Path) -> None:
    found, nothing, uncovered = THREE[tool]
    assert ask(db, tool, found).startswith("Coverage: found ")
    text = ask(db, tool, nothing)
    assert re.match(r"Coverage: nothing found in \d+ sources? .* through 20\d\d-", text), text
    assert "does not exist" in text and "Looked in: " in text
    if tool == "facts":  # leads are numbered, so only a missing table is out of reach
        shutil.copy(db, tmp_path / "i.duckdb")
        db = tmp_path / "i.duckdb"
        con = connect(db)
        con.execute("DROP TABLE leads")
        con.close()
    text = ask(db, tool, uncovered)
    assert text.startswith("Coverage: not covered: "), text


def test_the_reasons_for_not_covered(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def why(tool: str, args: dict[str, Any]) -> str:
        return ask(db, tool, args).split("\n")[0].removeprefix("Coverage: not covered: ")

    assert why("show", {"ref": GONE}).startswith("ky.henderson.recorder_index is registered but")
    assert why("show", {"ref": "zz.nowhere:x"}).startswith("no source is registered as zz.now")
    assert "kept out of searches" in why("show", {"ref": f"{HIDDEN}:w1"})
    assert why("parcel", {"parcel": "39003-1"}).startswith("no parcel of Allen County, OH")
    assert "ZIP 89501" in why("address", {"address": "1 ELM TEST ST", "zip": "89501"})
    assert "no address with a ZIP" in why("household", {"ref": OMEGA})
    assert "company registry records for KY" in why("entity_ring", {"ref": KY})
    # a place with nothing registered says so; one with sources waiting lists them
    assert "none is registered" in why("search", {"name": ALPHA, "state": "ZZ"})
    assert "nv.churchill.recorder_index" in ask(db, "search", {"name": ALPHA, "state": "NV"})
    # one of the category's two rules had nothing to read: said, though the other looked
    transfers = {"category": "fraudulent_transfers", **OH}
    assert "matcher_transfer_after_debt: the index lacks" in ask(db, "category", transfers)
    monkeypatch.setattr(opportunities, "build_sql", lambda *_a: "SELECT 1")  # the table is there
    con = connect(db, read_only=True)
    gaps = sc._category_gaps(con, "fraudulent_transfers", "OH")
    con.close()
    assert gaps == (None, ("rule matcher_transfer_after_debt: no match run is loaded for OH",))


def test_an_empty_answer_names_what_it_did_not_look_in(db: Path) -> None:
    text = ask(db, "search", {"name": "TESTOWNER GAMMA HAZEL", **OH})  # only in the hidden source
    assert "1 source for OH of kinds of debt kept out of searches" in text
    assert "Filters used: min_debt" in ask(db, "leads", {**OH, "min_debt": 9e9})
    assert "recorded in Adams County, OH" in ask(db, "lien_stack", {"parcel": "39001-2"})


def test_the_date_is_where_the_first_kind_of_record_stops(db: Path) -> None:
    # owners were read in 2026, but a debt after January 2021 is not in the data
    text = ask(db, "leads", {**OH, "min_debt": 9e9})
    assert "nothing found in 2 sources for OH through 2021-01-05" in text
    assert "documents (1, 2020-06-01 to 2021-01-05)" in text  # the year 0205 is a typo


def test_a_lookup_error_keeps_its_message_and_a_bad_call_claims_nothing(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def content(tool: str, args: dict[str, Any]) -> list[str]:
        reply = mcp_server.handle({"id": 1, "method": "tools/call",
                                   "params": {"name": tool, "arguments": args}}, db)  # fmt: skip
        assert reply is not None
        return [str(c["text"]) for c in reply["result"]["content"]]

    assert len(content("search", {})) == 1  # no name given: nothing was looked up
    assert len(content("nope", {})) == 1
    assert len(content("category", {"category": "nope"})) == 1
    listed = content("category", {})  # the list of categories searches nothing
    assert len(listed) == 2 and listed[1].startswith("Showing: ")
    monkeypatch.setattr(sc, "report", lambda *_a: 1 / 0)
    said = content("show", {"ref": KY})[-1].split("\n")[0]
    assert said == "Coverage: not known for this answer (ZeroDivisionError)"


def test_the_stored_list_equals_the_measured_one_and_goes_stale(db: Path, tmp_path: Path) -> None:
    shutil.copy(db, tmp_path / "i.duckdb")
    con = connect(tmp_path / "i.duckdb")
    measured = sc.covered(con)
    assert sc.note_read(con, FileSource(db.parent / "lake"), LIENS) is None  # no fetch log
    con.execute("INSERT INTO source_reads VALUES (?, '2026-12-01')", [LIENS])
    assert sc.store(con) == len(measured) == 5
    con.execute("CREATE TABLE copy AS SELECT * FROM source_coverage")
    sc._CACHE.clear()
    stored = sc.covered(con)
    assert [c for c in stored if c.source_id != LIENS] == [
        c for c in measured if c.source_id != LIENS]  # fmt: skip
    assert next(c for c in stored if c.source_id == LIENS).read_on == date(2026, 12, 1)
    # a source indexed after the list was stored: measured again, never answered from the old
    con.execute("INSERT INTO sources SELECT 'nv.testcounty.liens', 'NV', version, "
                "indexed_at + INTERVAL 1 HOUR, '{\"names\": 7}' FROM sources LIMIT 1")  # fmt: skip
    assert [c.records for c in sc.covered(con) if c.state == "NV"] == [7]
    con.close()


def test_read_date_comes_from_the_fetch_log(tmp_path: Path) -> None:
    out = tmp_path / "lake" / LIENS / "fetch_log"
    out.mkdir(parents=True)
    con = connect(tmp_path / "i.duckdb")
    con.execute(f"COPY (SELECT TIMESTAMPTZ '2026-12-03 10:00:00+00' AS retrieved_at) "
                f"TO '{out / '1.parquet'}'")  # fmt: skip
    assert sc.note_read(con, FileSource(tmp_path / "lake"), LIENS) == date(2026, 12, 3)
    con.close()


def test_the_coverage_tool_and_command(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = mcp_server.call("coverage", OH, db)
    assert [(c["source_id"], c["kind"], c["records"]) for c in out["sources"]] == [
        (SOS, "companies", 1), (LIENS, "documents", 3), (ROLL, "owners", 2)]  # fmt: skip
    assert "oh.adams.recorder_index" in {r["source_id"] for r in out["registered_not_in_index"]}
    allen = mcp_server.call("coverage", {**OH, "county": "Allen", "kind": "owners"}, db)
    assert allen["county"] == "Allen County (39003)" and len(allen["sources"]) == 1
    assert {r["fips"] for r in allen["registered_not_in_index"]} == {"39003", ""}
    assert sc.main(["--state", "OH", "--county", "39001", "--db", str(db)]) == 0
    assert "2020-06-01 to 2021-01-05  indexed" in capsys.readouterr().out
    assert sc.main(["--state", "OH", "--county", "Nowhere", "--db", str(db)]) == 1
    assert "0 counties match" in capsys.readouterr().out
    assert sc.main(["--state", "KY", "--json", "--db", str(db)]) == 0
    assert '"kind": "names"' in capsys.readouterr().out


def test_the_registered_list_holds_every_source_of_the_registry() -> None:
    known = sc.registered()
    assert set(known) == {cls.source_id for cls in REGISTRY}
    assert known["ky.henderson.recorder_index"] == sc.Registered(
        "ky.henderson.recorder_index", "KY", "21101", "recorder")  # fmt: skip
    assert known["us.sba.chargeoffs"].state == "US"


def test_the_registered_list_is_kept_until_the_code_or_a_config_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    one = {"a.b": sc.Registered("a.b", "OH", "39001", "tax")}
    read: list[int] = []
    key = ["k1"]
    monkeypatch.setattr(sc, "_registry_key", lambda: key[0])
    monkeypatch.setattr(sc, "_from_registry", lambda: read.append(1) or one)
    kept = tmp_path / "derived" / "list.json"

    def ask(path: Path = kept) -> int:
        """How often the registry has been read after one more process asks."""
        sc.registered.cache_clear()
        assert sc.registered(path) == one
        return len(read)

    try:
        assert (ask(), ask()) == (1, 1)  # built once, then the copy
        key[0] = "k2"
        assert (ask(), ask()) == (2, 2)  # another version of the code: built again
        for broken in ("", "[]", '{"key": "k2"}', '{"key": "k2", "sources": [["a"]]}'):
            kept.write_text(broken, encoding="utf-8")
            before = len(read)
            assert ask() == before + 1
        (tmp_path / "file").write_text("", encoding="utf-8")
        assert ask(tmp_path / "file" / "list.json") == len(read)  # nowhere to keep it: no error
    finally:
        sc.registered.cache_clear()


def test_the_key_follows_the_configs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "x.yaml").write_text("a: 1", encoding="utf-8")
    monkeypatch.setattr(sc, "CONFIG_DIR", tmp_path)
    before = sc._registry_key()
    assert sc._registry_key() == before
    (tmp_path / "x.yaml").write_text("a: 12", encoding="utf-8")
    assert sc._registry_key() != before
