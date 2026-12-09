"""Restricted debt kinds (docs/definitions.md; config/debt_kinds.yaml restricted_kinds): a
privacy category such as child support shows on the parcel's own lien list (flagged, its
parties withheld) and nowhere in a search across people: name search, --show, grading,
leads, network, same-name and household expansion, the watchlist. The config is read at
query time, so restricting a kind hides rows an older build stored."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import facts, forensic, golden, mcp_server, search, watch
from equity.search_index import restricted_sources
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

CS = "oh.testcounty.childsupport"
DEBTOR = f"{CS}:d1"
OWNER = "oh.testcounty.parcels:o1"
NAME = "TESTOWNER ALPHA SMITH"

ADDR = {"city": "TESTVILLE", "state": "OH", "zip5": "43001"}
WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "oh.testcounty.parcels": {
        "party": [{"party_id": "o1", "raw_name": NAME, "address_id": "a1"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-0001",
                            "observed_on": "2026-11-01"}],
        "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001",
                    "situs_address_id": "a1"}],
        "parcel_assessment": [{"parcel_uid": "39001-0001", "tax_year": 2025,
                               "appraised_total": 200000}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR}],
    },
    CS: {
        "party": [{"party_id": "d1", "raw_name": NAME, "address_id": "a1"},
                  {"party_id": "c1", "raw_name": "TESTOWNER BETA SMITH", "address_id": "a2"}],
        "instrument": [{"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN",
                        "recorded_on": "2025-01-15", "principal_amount": 25000}],
        "instrument_party": [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"},
                             {"instrument_uid": "i1", "party_id": "c1", "role": "creditor"}],
        "instrument_parcel": [{"instrument_uid": "i1", "parcel_uid": "39001-0001"}],
        "address": [{"address_id": "a1", "line1": "1 ELM TEST ST", **ADDR},
                    {"address_id": "a2", "line1": "2 ELM TEST ST", **ADDR}],
    },
}  # fmt: skip


def _kinds(tmp: Path, restricted: bool) -> Path:
    p = tmp / "debt_kinds.yaml"
    p.write_text(yaml.safe_dump({
        "restricted_kinds": ["child_support"] if restricted else [],
        "sources": {CS: "child_support"},
    }))  # fmt: skip
    return p


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    def make(restricted_at_build: bool) -> Any:
        monkeypatch.setenv("EQUITY_DEBT_KINDS", str(_kinds(tmp_path, restricted_at_build)))
        write_sources(tmp_path / "lake", WORLD)
        return _index(tmp_path / "lake", tmp_path / "index.duckdb")

    return make


def _restrict(tmp: Path) -> None:
    p = _kinds(tmp, True)
    # a new mtime even on a coarse clock, so the cached set is read again
    st = p.stat()
    os.utime(p, (st.st_atime, st.st_mtime + 5))
    assert CS in restricted_sources()


def test_unrestricted_the_lead_is_found(world: Any) -> None:
    """The control: the same world with nothing restricted is an A lead."""
    con = world(False)
    refs = [h.ref for h in search.search(con, NAME, "OH")]
    assert DEBTOR in refs and OWNER in refs
    assert search.grade_pair(con, DEBTOR, OWNER)["grade"] == "A"
    assert con.execute("SELECT count(*) FROM leads").fetchone() == (1,)


def test_restricted_kind_is_kept_out_of_cross_person_searches(world: Any, tmp_path: Path) -> None:
    con = world(True)
    assert [h.ref for h in search.search(con, NAME, "OH")] == [OWNER]
    assert search.show(con, DEBTOR) is None
    e = search.show(con, OWNER)
    assert e is not None and all(not s["ref"].startswith(CS) for s in e.same_name)
    g = search.grade_pair(con, DEBTOR, OWNER)
    assert (g["grade"], g["rule"]) == ("reject", "restricted_record")
    assert con.execute("SELECT count(*) FROM debtor_owner_candidates").fetchone() == (0,)
    assert con.execute("SELECT count(*) FROM leads").fetchone() == (0,)
    net = search.network(con, OWNER)
    assert not [n for n in net["nodes"] if CS in n["id"]]
    parties = search.address_search(con, "1 ELM TEST ST", "43001")["parties"]
    assert [p["ref"] for p in parties] == [OWNER]
    assert forensic._same_name(con, "ALPHA SMITH TESTOWNER", "OH") == [
        ("oh.testcounty.parcels", "o1")
    ]
    assert "error" in forensic.timeline(con, DEBTOR)
    w = watch._parties(con, {"name": NAME, "state": "OH"})
    assert w == ([("oh.testcounty.parcels", "o1")], "")
    assert watch._parties(con, {"ref": DEBTOR})[0] == []
    # the parcel's own lien list still shows it: flagged, parties withheld
    docs = search.show_parcel(con, "39001-0001")[0]["documents"]
    assert [(d["instrument_uid"], d["restricted"], d["parties"]) for d in docs] == [
        ("i1", True, [])
    ]


def test_restricting_after_a_build_hides_stored_leads(world: Any, tmp_path: Path) -> None:
    """Leads stored before the kind was restricted stop showing at once, before a rebuild."""
    con = world(False)
    lead_id = int(con.execute("SELECT lead_id FROM leads").fetchone()[0])
    _restrict(tmp_path)
    assert facts.lead_row(con, lead_id) is None
    assert facts.top_leads(con, "OH", 10) == []
    assert mcp_server.leads(con, {"state": "OH"}) == []
    assert golden.candidates(con, states=["OH"]) == []
    assert forensic.creditor_portfolios(con, "OH", 1) == []


# -- suppression lists (equity.suppression) on lead reports ------------------------------------


@pytest.fixture
def listed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A suppression folder listing the debtor (as a protected person), used by default."""
    import equity.suppression

    d = tmp_path / "suppression"
    d.mkdir()
    (d / "protected_person.csv").write_text("name,reason\nSMITH TESTOWNER ALPHA,test\n")
    monkeypatch.setattr(equity.suppression, "SUPPRESSION_DIR", d)
    return d


def _log() -> list[dict[str, Any]]:
    import json

    import equity.security

    path = equity.security.ACTION_LOG
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def test_unlisted_sheets_are_written_and_logged(world: Any, tmp_path: Path) -> None:
    con = world(False)
    lead_id = int(con.execute("SELECT lead_id FROM leads").fetchone()[0])
    sheet = facts.fact_sheet(con, lead_id)
    assert sheet is not None and sheet["suppression_checked"] is False
    counts = facts.write_sheets(con, [lead_id], tmp_path / "out")
    assert counts == {"written": 1, "suppressed": 0, "missing": 0}
    rec = _log()[-1]
    assert (rec["kind"], rec["rows"], rec["suppression_checked"]) == ("fact_sheets", 1, False)


def test_listed_debtor_is_withheld_from_reports(world: Any, listed: Path, tmp_path: Path) -> None:
    con = world(False)
    lead_id = int(con.execute("SELECT lead_id FROM leads").fetchone()[0])
    sheet = facts.fact_sheet(con, lead_id)
    assert sheet is not None and sheet["suppressed"] is True
    assert NAME not in str(sheet) and "lead" not in sheet
    assert facts.top_leads(con, "OH", 10) == []
    assert mcp_server.leads(con, {"state": "OH"}) == []
    assert golden.candidates(con, states=["OH"]) == []
    counts = facts.write_sheets(con, [lead_id], tmp_path / "out")
    assert counts == {"written": 0, "suppressed": 1, "missing": 0}
    assert not list((tmp_path / "out").glob("*.json"))
    rec = _log()[-1]
    assert (rec["rows"], rec["suppressed"], rec["suppression_checked"]) == (0, 1, True)
