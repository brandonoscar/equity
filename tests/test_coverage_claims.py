"""What a Coverage line may claim (equity.search_coverage): each case once read as a search that
was made, or as a gap that is not there. Made-up data only."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from equity import mcp_server
from equity import search_coverage as sc
from equity.search_index import connect
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources
from tests.test_search_coverage import ALPHA, LIENS, ROLL, SOURCES

EXTRA: dict[str, dict[str, list[dict[str, Any]]]] = {
    # a parcel list that prints no owner names (as IN, NJ, WA, MD, TN statewide lists do)
    "wa.statewide.parcels": {
        "parcel": [{"parcel_uid": "53005-1", "parid_raw": "1"},
                   # a county's printed id that looks like another county's parcel_uid
                   {"parcel_uid": "53007-9", "parid_raw": "02060-9"}],
    },
    # a national list: no company registry is loaded for it
    "us.sba.chargeoffs": {
        "party": [{"party_id": "u1", "raw_name": "TESTOWNER UMBER FINCH"}],
        "instrument": [{"instrument_uid": "ud", "doc_type": "OTHER", "recorded_on": "2022-02-02"}],
    },
    "nc.buncombe.unpaid_taxes_2023": {  # one county's source, absent from the document
        "party": [{"party_id": "n1", "raw_name": "TESTOWNER NACRE WREN"}],
        "instrument": [{"instrument_uid": "nd", "doc_type": "OTHER", "recorded_on": "2023-02-02"}],
    },
    # a source of the same state and kind that stops years before the other one
    "oh.testcounty.old_liens": {
        "party": [{"party_id": "x1", "raw_name": "TESTOWNER OCHRE FINCH"}],
        "instrument": [{"instrument_uid": "xd", "doc_type": "OTHER", "recorded_on": "2010-02-02"}],
    },
    # an address kept as one unsplit line, with no ZIP column
    "tx.testcounty.liens": {
        "address": [{"address_id": "t1", "line1": "5 FIR TEST ST TESTVILLE TX 75999"}],
        "party": [{"party_id": "t", "raw_name": "TESTOWNER TEAL HERON", "address_id": "t1"}],
        "instrument": [{"instrument_uid": "td", "doc_type": "OTHER", "recorded_on": "2022-02-02"}],
    },
}  # fmt: skip


@pytest.fixture(scope="module")
def db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("review378")
    write_sources(tmp / "lake", {**SOURCES, **EXTRA})
    _index(tmp / "lake", tmp / "i.duckdb").close()
    return tmp / "i.duckdb"


def reply(db: Path, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    out = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": tool, "arguments": args}}, db)  # fmt: skip
    assert out is not None
    return dict(out["result"])


def ask(db: Path, tool: str, args: dict[str, Any]) -> str:
    return str(reply(db, tool, args)["content"][-1]["text"])


def test_a_found_parcel_was_found_in_some_source(db: Path) -> None:
    text = ask(db, "parcel", {"parcel": "53005-1"})
    assert "in 0 sources" not in text, text


def test_a_missing_parcel_where_a_parcel_list_is_loaded(db: Path) -> None:
    text = ask(db, "parcel", {"parcel": "53005-999"})
    assert text.startswith("Coverage: nothing found"), text


def test_a_printed_parcel_id_is_not_read_as_another_county(db: Path) -> None:
    assert mcp_server.call("parcel", {"parcel": "02060-9"}, db)[0]["parcel_uid"] == "53007-9"
    text = ask(db, "parcel", {"parcel": "02060-9"})
    assert "AK" not in text, text


def test_leads_never_computed_for_a_state_are_not_nothing_found(db: Path, tmp_path: Path) -> None:
    """A build ranks leads for some states and not for others."""
    shutil.copy(db, tmp_path / "i.duckdb")
    con = connect(tmp_path / "i.duckdb")
    n = con.execute("SELECT count(*) FROM debtor_owner_candidates WHERE state = 'OH'").fetchall()
    assert n[0][0] > 0
    con.execute("DELETE FROM leads WHERE state = 'OH'")
    con.close()
    text = ask(tmp_path / "i.duckdb", "leads", {"state": "OH"})
    assert not text.startswith("Coverage: nothing found"), text


@pytest.mark.parametrize("name", ["###", "   "])
def test_a_name_with_nothing_to_search_claims_no_search(db: Path, name: str) -> None:
    text = ask(db, "search", {"name": name, "state": "OH"})
    assert "nothing found in" not in text, text


def test_show_given_a_name_claims_no_search(db: Path) -> None:
    text = ask(db, "show", {"ref": ALPHA})  # the name is in three sources; show takes a ref
    assert "nothing found in" not in text, text


def test_show_given_a_document_ref_does_not_deny_the_document(db: Path) -> None:
    text = ask(db, "show", {"ref": f"{LIENS}:debt1"})
    assert "nothing found in" not in text, text


@pytest.mark.parametrize("tool", ["entity_ring", "transfer_badges"])
def test_a_national_record_is_not_searched_in_every_state(db: Path, tool: str) -> None:
    """Both tools read only sources whose state is the record's own ('US')."""
    text = ask(db, tool, {"ref": "us.sba.chargeoffs:u1"})
    assert "in any state" not in text, text


def test_an_unsplit_address_line_with_the_zip_counts(db: Path) -> None:
    hit = mcp_server.call("address", {"address": "5 FIR TEST ST", "zip": "75999"}, db)
    assert len(hit["parties"]) == 1  # the search does read such lines
    text = ask(db, "address", {"address": "6 FIR TEST ST", "zip": "75999"})
    assert "no record in this index has an address in ZIP" not in text, text


def test_zip_plus_four_is_not_an_uncovered_zip(db: Path) -> None:
    text = ask(db, "address", {"address": "1 ELM TEST ST", "zip": "43001-1234"})
    assert "no record in this index has an address in ZIP" not in text, text


def test_a_state_spelled_out_is_not_an_unregistered_state(db: Path) -> None:
    text = ask(db, "search", {"name": ALPHA, "state": "Ohio"})
    assert "none is registered" not in text, text


def test_leads_with_an_empty_state_did_not_look_in_any_state(db: Path) -> None:
    text = ask(db, "leads", {"state": ""})  # the tool reads state = '' and nothing else
    assert "nothing found in" not in text, text


def test_one_countys_unlisted_source_is_not_statewide(db: Path) -> None:
    out = mcp_server.call("coverage", {"state": "NC", "county": "Guilford"}, db)
    assert out["sources"] == []


def test_a_cut_answer_does_not_give_the_limit_as_the_count(db: Path) -> None:
    everything = mcp_server.call("search", {"name": ALPHA, "state": "OH"}, db)
    assert len(everything) > 1
    text = ask(db, "search", {"name": ALPHA, "state": "OH", "limit": 1})
    assert not text.startswith("Coverage: found 1 in"), text


@pytest.mark.parametrize("fails", [2, 3])
def test_a_later_connection_that_fails_never_costs_the_answer(
    db: Path, monkeypatch: pytest.MonkeyPatch, fails: int
) -> None:
    real, calls = mcp_server.connect, [0]

    def flaky(*a: Any, **k: Any) -> Any:
        calls[0] += 1
        if calls[0] == fails:  # after the answer: the related names and the coverage
            raise OSError("locked by a writer")
        return real(*a, **k)

    monkeypatch.setattr(mcp_server, "connect", flaky)
    assert reply(db, "show", {"ref": f"{ROLL}:o1"})["isError"] is False


def test_a_replaced_index_is_measured_again(db: Path, tmp_path: Path) -> None:
    path = tmp_path / "i.duckdb"
    write_sources(tmp_path / "lake", {ROLL: SOURCES[ROLL]})
    _index(tmp_path / "lake", path).close()
    assert "documents" not in ask(path, "search", {"name": "TESTOWNER ZETA", "state": "OH"})
    con = connect(path, read_only=True)
    before = len(sc.covered(con))
    con.close()
    new = tmp_path / "new.duckdb"
    new.write_bytes(db.read_bytes())
    os.replace(new, path)
    con = connect(path, read_only=True)
    assert len(sc.covered(con)) > before
    con.close()


def test_more_ways_a_call_can_match_nothing(db: Path) -> None:
    def said(tool: str, args: dict[str, Any]) -> str:
        return ask(db, tool, args).split("\n")[0]

    assert "five digits" in said("address", {"address": "1 ELM TEST ST", "zip": "OH 43001"})
    assert "leaves nothing to look for" in said("address", {"address": "#", "zip": "43001"})
    assert "leaves nothing to look for" in said(
        "category", {"category": "money_judgments", "name": "&"}
    )
    assert "is a party, and judgment takes a document or a case" in said(
        "judgment", {"ref": f"{LIENS}:pat"})  # fmt: skip
    assert "is a document, and network takes a party" in said("network", {"ref": f"{LIENS}:debt1"})
    assert "show needs ref" in said("show", {"ref": ""})
    # a stack is read by parcel_uid only, so a printed number was never looked up
    assert "give the parcel_uid (53007-9)" in said("lien_stack", {"parcel": "02060-9"})
    assert "no list prints 39003-1" in said("parcel", {"parcel": "39003-1"})


def test_zip_plus_four_finds_the_address(db: Path) -> None:
    hit = mcp_server.call("address", {"address": "1 ELM TEST ST", "zip": "43001-1234"}, db)
    assert hit["parcels"] and hit["parties"]


def test_a_limit_below_one_is_refused_not_answered_with_nothing(db: Path) -> None:
    got = reply(db, "search", {"name": ALPHA, "limit": -1})
    assert got["isError"] and got["content"][0]["text"] == (
        "ValueError: limit must be a whole number of at least 1, not -1")  # fmt: skip


def test_a_full_answer_says_at_least_and_a_short_one_does_not(db: Path) -> None:
    for tool, args in (("address", {"address": "1 ELM TEST ST", "zip": "43001"}),
                       ("search", {"name": ALPHA, "state": "OH"})):  # fmt: skip
        assert "found at least" not in ask(db, tool, args)
        assert "found at least" in ask(db, tool, {**args, "limit": 1})


def test_a_source_that_stops_sooner_is_said(db: Path) -> None:
    text = ask(db, "leads", {"state": "OH", "min_debt": 9e9})
    assert "for OH through 2021-01-05 (one only through 2010-02-02)." in text, text


@pytest.mark.parametrize(("source", "fips"), [
    ("nc.buncombe.anything", "37021"), ("la.stlandry.anything", "22097"),
    ("oh.testcounty.liens", ""), ("va.roanoke.anything", ""),  # a county and a city of the name
])  # fmt: skip
def test_a_source_id_names_its_county(source: str, fips: str) -> None:
    assert sc._home_county(source) == fips
