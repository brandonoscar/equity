"""Match review end to end on a synthetic index: the side-by-side view of a pair, a person's
decision through the CLI, the C (possible) level stored for a name-only pair, and name counts
that are displayed and never change a grade. Pseudonyms only (TESTOWNER ..., ... TEST ST)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from equity import match_review as mr
from equity import search
from tests.e2e.test_scenarios import _index
from tests.e2e.world import write_derived, write_sources
from tests.test_match_review import rule_run

LIENS, PARCELS, OTHER = "oh.testcounty.liens", "oh.testcounty.parcels", "oh.othercounty.parcels"
D1, O1 = f"{LIENS}:d1", f"{PARCELS}:o1"  # a matcher review link (B)
D2, O2 = f"{LIENS}:d2", f"{PARCELS}:o2"  # the same name, another ZIP, no rule link (C)


def _addr(aid: str, n: int, zip5: str, state: str = "OH") -> dict[str, str]:
    return {"address_id": aid, "line1": f"{n} ELM TEST ST", "city": "TESTVILLE",
            "state": state, "zip5": zip5}  # fmt: skip


def _owner(pid: str, name: str, aid: str, parcel: str, county: str) -> dict[str, Any]:
    return {"party": [{"party_id": pid, "raw_name": name, "address_id": aid,
                       "jurisdiction": county}],
            "owner_snapshot": [{"party_id": pid, "parcel_uid": parcel}],
            "parcel": [{"parcel_uid": parcel, "jurisdiction": county,
                        "situs_address_id": aid}]}  # fmt: skip


def _world(lake: Path) -> None:
    parcels = _owner("o1", "TESTOWNER ALPHA SMYTHE", "a1", "39001-0001", "39001")
    two = _owner("o2", "TESTOWNER BETA JONES", "a3", "39001-0002", "39001")
    for table, rows in two.items():
        parcels[table] += rows
    parcels["address"] = [_addr("a1", 1, "43001"), _addr("a3", 3, "43002")]
    write_sources(lake, {
        PARCELS: parcels,
        OTHER: {**_owner("o3", "TESTOWNER BETA JONES", "a5", "39003-0005", "39003"),
                "address": [_addr("a5", 5, "43003")]},
        "pa.testcounty.parcels": {  # another state: not counted in OH
            **_owner("o9", "TESTOWNER BETA JONES", "a6", "42001-0006", "42001"),
            "address": [_addr("a6", 6, "17001", "PA")]},
        LIENS: {"party": [{"party_id": "d1", "raw_name": "TESTOWNER ALPHA SMITH",
                           "address_id": "a9", "jurisdiction": "39001"},
                          {"party_id": "d2", "raw_name": "JONES, TESTOWNER BETA",
                           "address_id": "a8", "jurisdiction": "39001"}],
                "instrument": [{"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN",
                                "recorded_on": "2025-01-15", "principal_amount": 25000},
                               {"instrument_uid": "i2", "doc_type": "JUDGMENT_LIEN",
                                "recorded_on": "2025-02-01", "principal_amount": 8000}],
                "instrument_party": [{"instrument_uid": "i1", "party_id": "d1",
                                      "role": "debtor"},
                                     {"instrument_uid": "i2", "party_id": "d2",
                                      "role": "debtor"}],
                "address": [_addr("a9", 9, "44999"), _addr("a8", 8, "44000")]},
    })  # fmt: skip
    match = {"debtor_party_id": "d1", "instrument_uid": "i1", "owner_party_id": "o1",
             "parcel_uid": "39001-0001", "rule_id": "person_name_zip", "decision": "review",
             "key": "k1"}  # fmt: skip
    write_derived(lake, {"oh": {"matches": [match]}})
    rule_run(lake.parent / "derived" / "oh", [tuple(match[k] for k in (
        "debtor_party_id", "instrument_uid", "owner_party_id", "parcel_uid", "rule_id",
        "decision"))])  # fmt: skip


def test_review_decide_and_name_counts_end_to_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    lake, db = tmp_path / "lake", tmp_path / "index.duckdb"
    derived = tmp_path / "derived"
    _world(lake)
    con = _index(lake, db)
    folder = mr.run_folder("OH", derived)

    view = mr.review(folder, "OH", D1, O1, idx=con)
    d, o = view["debtor"], view["owner"]
    assert (d["raw_name"], d["zip5"], d["jurisdiction"]) == ("TESTOWNER ALPHA SMITH", "44999",
                                                             "39001")  # fmt: skip
    assert (o["raw_name"], o["zip5"], o["line1"]) == ("TESTOWNER ALPHA SMYTHE", "43001",
                                                      "1 ELM TEST ST")  # fmt: skip
    assert view["grade"]["grade"] == "B" and view["grade"]["rule"] == "matcher_review"
    assert view["grade"]["level_from_grade"] == "likely"
    [p] = view["pairs"]
    inst = p["instrument"]
    assert inst["doc_type"] == "JUDGMENT_LIEN" and float(inst["amount"]) == 25000
    assert p["parcel"]["parcel_uid"] == "39001-0001" and p["parcel"]["county"] == "39001"
    assert p["parcel"]["situs_line1"] == "1 ELM TEST ST"
    [r] = p["rule_decisions"]
    assert (r["rule_id"], r["level"]) == ("person_name_zip", "likely")
    assert p["person_decision"] is None
    assert d["same_name"]["in_state"] == 1 and p["same_name_in_county"]["debtor"] == 1

    # The name-only pair: grade C, level possible by definition, no rule decision.
    c_view = mr.review(folder, "OH", D2, O2, instrument="i2", parcel="39001-0002", idx=con)
    assert (c_view["grade"]["grade"], c_view["grade"]["rule"]) == ("C", "name_only")
    assert c_view["grade"]["level_from_grade"] == "possible"
    assert c_view["pairs"][0]["rule_decisions"] == []
    # TESTOWNER BETA JONES: d2, o2 (county 39001) and o3 (county 39003) in OH; o9 is in PA.
    assert c_view["debtor"]["same_name"]["in_state"] == 3
    assert c_view["pairs"][0]["same_name_in_county"] == {"county": "39001", "debtor": 2,
                                                         "owner": 2}  # fmt: skip
    text = mr.render(c_view)
    assert "DEBTOR" in text and "JONES, TESTOWNER BETA" in text
    assert "level by definition: possible" in text
    assert "same name_key in county 39001: debtor 2, owner 2" in text
    con.close()

    # A person stores the C level through the CLI; the pair is checked against the index.
    args = ["--run", "OH", "--derived", str(derived), "--index", str(db)]
    pair = ["--debtor", D2, "--owner", O2, "--instrument", "i2", "--parcel", "39001-0002"]
    assert mr.main(["decide", *args, *pair, "--level", "possible", "--by", "TESTOWNER REVIEWER",
                    "--reason", "same name, different ZIP"]) == 0  # fmt: skip
    row = json.loads(capsys.readouterr().out)
    assert row["level"] == "possible" and row["evidence"]["grade"] == "C"
    sides = ["--debtor", D2, "--owner", O2]
    for wrong, why in (
        (["--instrument", "i1", "--parcel", "39001-0002"], "does not name"),
        (["--instrument", "i2", "--parcel", "39003-0005"], "is not owned by"),
    ):
        assert mr.main(["decide", *args, *sides, *wrong, "--level", "rejected",
                        "--by", "TESTOWNER A", "--reason", "x"]) == 1  # fmt: skip
        assert why in capsys.readouterr().err
    assert mr.main(["decide", *args, "--debtor", D1, "--owner", O1, "--level", "rejected",
                    "--by", "TESTOWNER REVIEWER",
                    "--reason", "the deed gives SMYTHE"]) == 0  # fmt: skip
    capsys.readouterr()
    assert mr.main(["show", *args, *pair]) == 0
    assert "person decision in force: possible by TESTOWNER REVIEWER" in capsys.readouterr().out

    # A decision and the name counts leave every grade as the code gives it.
    con = _index(lake, db)
    assert search.grade_pair(con, D1, O1)["grade"] == "B"
    assert search.grade_pair(con, D2, O2)["grade"] == "C"
    con.close()
    write_sources(lake, {OTHER: {**_owner("o4", "TESTOWNER BETA JONES", "a7", "39003-0007",
                                          "39003"),
                                 "address": [_addr("a7", 7, "43003")]}})  # fmt: skip
    con = _index(lake, db)
    more = mr.review(folder, "OH", D2, O2, instrument="i2", parcel="39001-0002", idx=con)
    assert more["debtor"]["same_name"]["in_state"] == 4  # one more of the name in the state
    assert (more["grade"]["grade"], more["grade"]["rule"]) == ("C", "name_only")  # unchanged
    assert more["pairs"][0]["person_decision"]["level"] == "possible"
    con.close()
