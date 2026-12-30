"""Recent federal judgments in the buyer's order (equity.federal_recent). Synthetic lake."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from equity import docket_pull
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
        ("Testowner Mutual Insurance Company", ["insurer"]),
        ("Testowner Casualty Co.", ["insurer"]),
        ("Testowner Insurance Services, LLC", []),
        ("Union Pacific Railroad Company", ["big_company"]),
        ("Union Pacifica Cafe LLC", []),
        ("Amazon Testowner Siding Inc.", []),
        ("Federal Deposit Insurance Corporation", ["government_debtor"]),
    ],
)
def test_governments_and_seized_property_are_not_ranked(name: str, why: list[str]) -> None:
    assert fr.not_collectible(name, _load(fr.CONFIG)["recent"]) == why


def test_top_dockets_are_read_back_to_the_judgment(tmp_path: Path) -> None:
    def entry(n: int, on: str, text: str) -> dict[str, Any]:
        return {"entry_number": n, "date_filed": on, "description": text, "recap_documents": []}

    paid = [
        entry(9, "2024-01-05", "SATISFACTION OF JUDGMENT"),
        entry(8, "2023-01-01", "CLERK'S JUDGMENT for $1,234.50 against Testowner"),
        entry(7, "2022-06-01", "ORDER"),
    ]
    calls: list[str] = []

    def transport(method: str, url: str, body: bytes | None, headers: dict[str, str]) -> bytes:
        calls.append(url)
        if "docket=11" in url:  # more pages stand behind it, all before the judgment
            return json.dumps({"results": paid, "next": "https://x/never-read"}).encode()
        return json.dumps({"results": [], "next": None}).encode()

    with (tmp_path / "judgments.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fr.FIELDS)
        w.writeheader()
        for i, did in enumerate((f"{CL}:courtlistener:11", f"{CL}:courtlistener:12", ""), 1):
            w.writerow({"priority": i, "docket_ref": did, "entry_date": "2023-01-01"})
        w.writerow({"priority": "", "docket_ref": f"{CL}:courtlistener:13"})  # screened out
    budget = docket_pull.Budget(9, 9, 2, ledger=tmp_path / "ledger")
    client = docket_pull.Client(budget, cache_dir=tmp_path / "cache", transport=transport)
    done = fr.pull_dockets(tmp_path, 3, client)
    assert done["read"] == {"yes": 1, "no entries held": 1, "no docket": 1}
    assert (done["award_stated"], done["payoff"], len(calls)) == (1, 1, 2)
    top = next(csv.DictReader((tmp_path / "top_dockets.csv").open()))
    assert top["award_stated"] == "$1,234.50 (entry 8 text)"
    assert top["payoff"] == "#9 2024-01-05" and top["all_entries_read"].startswith("no")
    # the day's two requests are spent: cached dockets still read, a new one waits
    (tmp_path / "cache").rename(tmp_path / "gone")
    again = fr.pull_dockets(tmp_path, 3, client)
    assert again["read"] == {"not yet": 2, "no docket": 1} and again["resume_at"]
