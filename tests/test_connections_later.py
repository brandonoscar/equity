"""Later companies and the network: who counts as running a company, what a cut keeps, and names
on a suppression list (equity.connections). Made-up data only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import connections as cx
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources
from tests.test_connections import LIENS, ROLL, SOS, World, _edges


def _open(tmp: Path, w: World) -> duckdb.DuckDBPyConnection:
    write_sources(tmp / "lake", w.sources)
    return _index(tmp / "lake", tmp / "i.duckdb")


def test_later_company_is_drawn_for_a_debtor_the_matcher_ties_to_the_registry(
    tmp_path: Path,
) -> None:
    """Debts and registries are different sources: the debtor's registry record is grade A."""
    w = World()
    w.party(LIENS, "d", "ALPHA QUINCE", 1)
    w.party(LIENS, "bank", "LENDING BANK", kind="org")
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, d="debtor", bank="creditor")
    w.party(SOS, "s", "ALPHA QUINCE", 1)
    w.firm("B2", "ORCHARD TWO LLC", "2024-07-01", s="member")
    con = _open(tmp_path, w)
    people = {p["ref"]: p["type"] for p in cx.connections(con, f"{LIENS}:d")["people"]}
    assert people[f"{SOS}:business:B2"] == "later_company"
    for ref in (f"{LIENS}:d", f"{SOS}:s"):
        edges = _edges(cx.network(con, ref))
        assert (f"party:{SOS}:s", f"business:{SOS}:B2", "role:member") in edges
        assert "later_company" in {k for _a, _b, k in edges}, ref


def test_a_company_is_not_its_own_successor(tmp_path: Path) -> None:
    w = World()
    w.party(LIENS, "firm", "ORCHARD LLC", kind="org")
    w.party(LIENS, "bank", "LENDING BANK", kind="org")
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, firm="debtor", bank="creditor")
    w.party(SOS, "boss", "MU SPRUCE", 1)
    w.firm("B1", "ORCHARD LLC", "2024-07-01", boss="manager")
    con = _open(tmp_path, w)
    links = cx.connections(con, f"{LIENS}:firm")["links"]
    bad = [x for x in links if x["type"] == "successor_company"]
    assert not [(x["to_node"], x["note"]) for x in bad]


def _agent_world() -> World:
    w = World()
    w.party(LIENS, "d", "ALPHA QUINCE", 1)
    w.party(LIENS, "s", "BETA MAPLE", 2)
    w.party(LIENS, "far", "GAMMA BIRCH", 3)
    w.doc(LIENS, "loan", "MORTGAGE", "2024-06-01", None, d="borrower", s="borrower")
    w.doc(LIENS, "sdeed", "DEED", "2024-07-01", "39001-7", s="grantor", far="grantee")
    w.party(LIENS, "big", "DELTA CEDAR", 4)
    for i in range(60):
        w.doc(LIENS, f"m{i}", "OTHER", "2020-01-01", None, big="debtor")
    w.doc(LIENS, "loan2", "MORTGAGE", "2024-06-02", None, d="borrower", big="borrower")
    return w


def _suppress(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    from equity.suppression import name_keys

    keys = frozenset(name_keys(name))
    monkeypatch.setattr(cx, "suppression_keys", lambda: keys)


def test_a_suppressed_name_is_not_walked_through(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    con = _open(tmp_path, _agent_world())
    _suppress(monkeypatch, "TESTOWNER BETA MAPLE")
    ids = {n["id"] for n in cx.network(con, f"{LIENS}:d")["nodes"]}
    assert f"party:{LIENS}:s" not in ids
    assert not ids & {f"doc:{LIENS}:sdeed", "parcel:39001-7", f"party:{LIENS}:far"}


def test_a_suppressed_name_is_not_printed_as_a_hub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    con = _open(tmp_path, _agent_world())
    _suppress(monkeypatch, "TESTOWNER DELTA CEDAR")
    net = cx.network(con, f"{LIENS}:d")
    assert "DELTA CEDAR" not in json.dumps(net["nodes"])
    assert "DELTA CEDAR" not in json.dumps(net["hubs"])


def test_showing_says_how_far_it_really_went(tmp_path: Path) -> None:
    con = _open(tmp_path, _agent_world())
    net = cx.network(con, f"{LIENS}:d", 2, max_nodes=4)
    assert any("stopped after 1 of 2" in c for c in net["cut"])
    assert "up to 2 steps out" not in net["showing"]


def test_a_debtor_with_many_documents_keeps_its_parcel_and_co_borrower(tmp_path: Path) -> None:
    w = World()
    w.party(LIENS, "d", "ALPHA QUINCE", 1)
    w.party(LIENS, "co", "BETA MAPLE", 2)
    for i in range(210):
        w.doc(LIENS, f"m{i:03d}", "MORTGAGE", "2020-01-01", None, d="borrower")
    w.doc(LIENS, "z", "MORTGAGE", "2021-01-01", "39001-7", d="borrower", co="borrower")
    con = _open(tmp_path, w)
    net = cx.network(con, f"{LIENS}:d", 1)
    assert "nodes left out, the farthest first" in net["cut"][-1]
    ids = {n["id"] for n in net["nodes"]}
    assert "parcel:39001-7" in ids and f"party:{LIENS}:co" in ids


def test_successor_when_the_officer_also_owes(tmp_path: Path) -> None:
    """The usual guarantor: the person who runs the debtor company owes one of its loans."""
    w = World()
    w.party(LIENS, "firm", "ORCHARD LLC", kind="org")
    w.party(LIENS, "p", "MU SPRUCE", 1)
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, firm="debtor")
    w.doc(LIENS, "loan", "MORTGAGE", "2023-06-01", None, firm="borrower", p="borrower")
    w.party(SOS, "boss", "MU SPRUCE", 1)
    w.firm("B1", "ORCHARD LLC", "2019-01-01", boss="manager")
    w.firm("B2", "ORCHARD TWO LLC", "2024-07-01", boss="member")
    con = _open(tmp_path, w)
    got = {p["ref"]: p["type"] for p in cx.connections(con, f"{LIENS}:firm")["people"]}
    assert got[f"{SOS}:business:B2"] == "successor_company"


def test_an_agent_for_process_or_a_filer_is_not_who_runs_a_company(tmp_path: Path) -> None:
    """NY prints its process address, CT and PA their filers, as roles other/organizer."""
    w = World()
    w.party(LIENS, "firm", "ORCHARD LLC", kind="org")
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, firm="debtor")
    w.party(SOS, "filer", "FILING SERVICE", 9, kind="org")
    w.firm("B1", "ORCHARD LLC", "2019-01-01", filer="other")
    w.firm("B2", "UNRELATED LLC", "2024-07-01", filer="other")
    con = _open(tmp_path, w)
    got = {p["ref"]: p["type"] for p in cx.connections(con, f"{LIENS}:firm")["people"]}
    assert got.get(f"{SOS}:business:B2") != "successor_company"


def test_null_formation_dates_and_runs_agree(tmp_path: Path) -> None:
    w = World()
    w.party(LIENS, "firm", "ORCHARD LLC", kind="org")
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, firm="debtor")
    w.party(SOS, "boss", "MU SPRUCE", 1)
    w.firm("B1", "ORCHARD LLC", "2019-01-01", boss="manager")
    w.firm("B2", "NO DATE LLC", None, boss="member")  # type: ignore[arg-type]
    w.firm("B3", "SAME DAY LLC", "2024-06-01", boss="member")
    w.party(ROLL, "o", "ORCHARD LLC", kind="org")
    w.owner("o", "39001-3")
    con = _open(tmp_path, w)
    got = {p["ref"]: p["type"] for p in cx.connections(con, f"{LIENS}:firm")["people"]}
    assert got[f"{SOS}:business:B2"] == got[f"{SOS}:business:B3"] == "runs_company"
    nets = {json.dumps(cx.network(con, f"{LIENS}:firm", 4), default=str) for _ in range(3)}
    assert len(nets) == 1


def test_a_role_that_runs_the_company_counts_before_a_filing_role(tmp_path: Path) -> None:
    """One person printed as incorporator and as member of both companies."""
    w = World()
    w.party(LIENS, "firm", "ORCHARD LLC", kind="org")
    w.doc(LIENS, "debt", "JUDGMENT_LIEN", "2024-06-01", None, firm="debtor")
    w.party(SOS, "boss", "MU SPRUCE", 1)
    w.firm("B1", "ORCHARD LLC", "2019-01-01", boss="incorporator")
    w.firm("B2", "ORCHARD TWO LLC", "2024-07-01", boss="incorporator")
    for sos in ("B1", "B2"):
        w.sources[SOS]["business_role"].append(
            {"sos_id": sos, "party_id": "boss", "role": "member"}
        )
    con = _open(tmp_path, w)
    got = {p["ref"]: p["type"] for p in cx.connections(con, f"{LIENS}:firm")["people"]}
    assert got[f"{SOS}:business:B2"] == "successor_company"


def test_a_crowded_address_is_counted_and_not_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = World()
    for i in range(70):
        w.party(LIENS, f"p{i}", f"NAME{i} ACORN", 1)
    con, read = _open(tmp_path, w), [0]
    real = cx._rows

    def rows(*a: Any) -> list[dict[str, Any]]:
        out = real(*a)
        read[0] = max(read[0], len(out))
        return out

    monkeypatch.setattr(cx, "_rows", rows)
    net = cx.network(con, f"{LIENS}:p0", 1)
    assert [(h["records"], h["what"]) for h in net["hubs"]] == [(70, "names at an address")]
    assert len(net["nodes"]) == 1 and read[0] < 70
