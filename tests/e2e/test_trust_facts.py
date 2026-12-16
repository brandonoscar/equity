"""Trust facts as an owner string prints them (equity.matching.names.trust_facts): stored by
compact in trust_facts with the field read and the rule version, and shown by --show,
--parcel and fact sheets. Synthetic, pseudonymized."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from equity import search
from equity.matching.names import TRUST_FACTS_VERSION
from equity.search_index import build_trust_facts
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_sources

WORLD: dict[str, dict[str, list[dict[str, Any]]]] = {
    "oh.testcounty.parcels": {
        "party": [
            {"party_id": "o1", "raw_name": "TESTOWNER FAMILY IRREVOCABLE TRUST U/A 1/2/03"},
            {"party_id": "o2", "raw_name": "TESTOWNER BETA JONES"},
            {"party_id": "o3", "raw_name": "TESTOWNER NATIONAL BANK & TRUST CO"}],
        "owner_snapshot": [{"party_id": "o1", "parcel_uid": "39001-0001"},
                           {"party_id": "o2", "parcel_uid": "39001-0001"},
                           {"party_id": "o3", "parcel_uid": "39001-0002"}],
        "parcel": [{"parcel_uid": "39001-0001", "jurisdiction": "39001"},
                   {"parcel_uid": "39001-0002", "jurisdiction": "39001"}],
    },
}  # fmt: skip


def test_trust_facts_stored_and_shown(tmp_path: Path) -> None:
    write_sources(tmp_path / "lake", WORLD)
    con = _index(tmp_path / "lake", tmp_path / "i.duckdb")  # compact stores trust_facts
    rows = con.execute("SELECT * FROM trust_facts ORDER BY fact").fetchall()
    # a two-digit year prints no century: the text is kept, no date is made of it
    assert rows == [
        ("oh.testcounty.parcels", "o1", "trust_date", "1/2/03", None, "U/A 1/2/03",
         "party.raw_name", TRUST_FACTS_VERSION),
        ("oh.testcounty.parcels", "o1", "trust_name", "TESTOWNER FAMILY IRREVOCABLE TRUST",
         None, "TESTOWNER FAMILY IRREVOCABLE TRUST", "party.raw_name", TRUST_FACTS_VERSION),
        ("oh.testcounty.parcels", "o1", "trust_revocability", "irrevocable", None,
         "IRREVOCABLE", "party.raw_name", TRUST_FACTS_VERSION),
    ]  # fmt: skip
    assert build_trust_facts(con) == 3  # a rebuild replaces the table, same rows
    rec = search.show_parcel(con, "39001-0001")[0]
    owners = {o["ref"]: o["trust_facts"] for o in rec["owners"]}
    assert [f["fact"] for f in owners["oh.testcounty.parcels:o1"]] == [
        "trust_name",
        "trust_revocability",
        "trust_date",
    ]
    assert owners["oh.testcounty.parcels:o2"] == []
    e = search.show(con, "oh.testcounty.parcels:o3")  # a bank's name is no trust's
    assert e is not None and e.trust_facts == []
