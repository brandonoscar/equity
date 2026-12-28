"""Recent federal judgments in the buyer's order (equity.federal_recent). Synthetic lake."""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import pytest

from equity import federal_recent as fr
from equity.config import _load
from tests.e2e import world as lake_world
from tests.test_federal_keys import CL, IDB, cases


def test_recent_judgments_are_ranked_and_screened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cols = lake_world.COLUMNS["court_case"] | {"case_number_norm": "VARCHAR"}
    monkeypatch.setitem(lake_world.COLUMNS, "court_case", cols)
    fed = cases(
        ("old", "us.ohsd", "1:1800001", "TESTOWNER SUPPLY LLC", "TESTOWNER OLD LLC"),
        ("small", "us.ohsd", "1:2200002", "TESTOWNER SUPPLY LLC", "TESTOWNER SMALL LLC"),
        ("sweet", "us.ohsd", "1:2200003", "TESTOWNER SUPPLY LLC", "TESTOWNER BROTHER PROPERT"),
        ("far", "us.cod", "1:2200004", "TESTOWNER SUPPLY LLC", "TESTOWNER FAR LLC"),
        ("doe", "us.ohsd", "1:2200005", "TESTOWNER SUPPLY LLC", "JOHN DOE 1"),
        ("other", "us.ohsd", "1:2200006", "TESTOWNER SUPPLY LLC", "TESTOWNER SIGMA LLC"),
    )  # fmt: skip
    for j in fed["judgment"]:
        uid = j["case_uid"]
        j["entered_on"] = "2019-01-01" if uid == "old" else "2023-01-01"
        j["principal"] = {"small": 5000, "sweet": 150000, "far": 150000}.get(uid, 40000)
    dockets = cases(
        ("d3", "us.ohsd", "1:2200003", "Testowner Supply, LLC",
         "Testowner Brother Properties of Ohio LLC"),
        ("d6", "us.ohsd", "1:2200006", "Omega", "Gamma LLC"),  # no name agrees: not used
        money=None,
    )  # fmt: skip
    lake_world.write_sources(tmp_path / "lake", {IDB: fed, CL: dockets})
    done = fr.run(tmp_path / "lake", tmp_path / "out", since=date(2021, 7, 1))
    rows = list(csv.DictReader((tmp_path / "out" / "judgments.csv").open()))
    assert [r["judgment_ref"].rsplit(":", 1)[1] for r in rows] == [
        "sweet", "far", "other", "small", "doe"]  # fmt: skip
    top = rows[0]
    assert top["debtor_names"] == "Testowner Brother Properties of Ohio LLC"
    assert top["flags_met"] == "buy_box_state; commercial; at_least_minimum; sweet_spot"
    assert top["docket_ref"] == f"{CL}:d3" and top["names_from"] == "docket"
    assert "property_linked" in top["not_checked"]
    assert rows[2]["debtor_names"] == "TESTOWNER SIGMA LLC" and not rows[2]["docket_ref"]
    assert rows[-1]["screened_out"] == "placeholder_debtor" and rows[-1]["priority"] == ""
    assert (done["judgments"], done["ranked"], done["with_docket_names"]) == (5, 4, 1)
    assert done["registries_not_checked"] == ["us.fdic.institutions", "us.sec.insiders"]


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("City of Testville", ["government_debtor"]),
        ("Testville County, Texas by its agent", ["government_debtor"]),
        ("United States", ["government_debtor"]),
        ("$5,000 in United States Currency", ["seized_property"]),
        ("Real Property at 1 TEST ST", ["seized_property"]),
        ("Testville County Land Company, LLC", []),
        ("TESTOWNER USA Inc", []),
    ],
)
def test_governments_and_seized_property_are_not_ranked(name: str, why: list[str]) -> None:
    assert fr.not_collectible(name, _load(fr.CONFIG)["recent"]) == why
