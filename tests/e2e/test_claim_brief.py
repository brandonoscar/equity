"""The eight answers and the two-minute page of a claim package: what is not loaded reads
"can't tell" or partial, never "no", and every line of the page cites its record. Synthetic
world only (tests/e2e/world.py)."""

from __future__ import annotations

import copy
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from equity import claim_package as cp
from tests.e2e.test_judgments import LIENS, WORLD, _index
from tests.e2e.world import write_sources

ON = date(2026, 1, 15)


@pytest.fixture(scope="module")
def packet(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    tmp = tmp_path_factory.mktemp("brief")
    write_sources(tmp / "lake", copy.deepcopy(WORLD))
    con = _index(tmp / "lake", tmp / "i.duckdb")
    p = cp.package(con, f"{LIENS}:i1", ON, lake=tmp / "lake", cache=tmp / "none.json")
    assert p is not None
    return p


def test_each_question_is_answered_partial_or_cant_tell(packet: dict[str, Any]) -> None:
    got = cp.answers(packet)
    assert list(got) == list(cp.QUESTIONS)
    assert {a["status"] for a in got.values()} <= {cp.ANSWERED, cp.PARTIAL, cp.CANT_TELL}
    for k, a in got.items():  # answered exactly when nothing is missing, and it says what is
        assert (a["status"] == cp.ANSWERED) is (a["missing"] == []), k
    assert got["1_owned"]["status"] == cp.ANSWERED and got["3_against_whom"]["missing"] == []
    assert got["2_who_enforces"]["status"] == cp.PARTIAL  # the holder now is never assumed
    assert any("no court judgment is loaded" in x for x in got["7_net"]["missing"])
    md = cp.markdown(packet)
    assert "## The eight questions" in md and "2. Who enforces it: **partial** (missing: " in md
    assert "- Action gate: unknown: " in md


def test_an_unloaded_thing_lowers_its_own_question(packet: dict[str, Any]) -> None:
    p = copy.deepcopy(packet)
    q = p["questions"]
    q["1_owned"]["amount"] = None
    q["3_against_whom"].update(obligors=[], identity_grade=None, identity_rule=None)
    q["7_net"]["money"] = []
    q["2_who_enforces"]["creditors_of_record"] = []
    got = cp.answers(p)
    assert got["1_owned"] == {"status": cp.PARTIAL, "missing": ["amount"]}
    for k in ("2_who_enforces", "3_against_whom", "7_net"):
        assert got[k]["status"] == cp.CANT_TELL, k
    assert "no parcel is tied to the judgment" in got["7_net"]["missing"]
    page = cp.brief(p)
    assert "can't tell: no debtor of record is loaded".replace("'", "&#x27;") in page
    assert "amount not stated" in page


def test_the_two_minute_page_cites_every_line(packet: dict[str, Any]) -> None:
    page = cp.brief(packet)
    rows = re.findall(r"<tr><th>(.*?)</th><td>(.*?)</td></tr>", page)
    heads = [k for k, _ in rows]
    sources = re.findall(r"<li> <code>(.*?)</code> <span class=\"d\">(.*?)</span></li>", page)
    assert len(sources) == len({ref for ref, _ in sources}) and all(d for _, d in sources)
    assert sources[0][0].startswith(LIENS)  # the debtor's own record comes first
    assert heads[:5] == ["Who owes", "How much", "On which property", "What is ahead",
                         "What is left"]  # fmt: skip
    for k, cell in rows:
        for line in cell.split("<br>"):
            n = re.search(r"<sup>\[(\d+)\]</sup>$", line)
            assert n and 1 <= int(n[1]) <= len(sources), (k, line)
    cells = dict(rows)
    assert "$25,000.00 judgment of 2024-01-15" in cells["How much"]
    assert "not calculated (no court judgment is loaded" in cells["How much"]
    assert "$50,000" in cells["What is ahead"] and "$150,000" in cells["What is left"]
    assert "couldn&#x27;t check" in page or "couldn't check" in page
    assert "<script" not in page and "Not for credit" in page


def test_ahead_is_cant_tell_where_no_mortgage_is_tied_to_parcels(packet: dict[str, Any]) -> None:
    p = copy.deepcopy(packet)
    for m in p["questions"]["7_net"]["money"]:
        m.update(mortgages_recorded=False, senior_items=[], equity_behind_lien=None)
    for c in p["questions"]["7_net"]["collect_grade"]["checks"]:
        if c["check"] == "senior_debt":
            c.update(status="unknown", fact="the county's mortgages are not loaded")
    text = cp.brief(p).replace("&#x27;", "'")
    assert "can't tell: the county's mortgages are not tied to parcels in the data" in text
    assert "can't tell: the debts ahead are not known" in text
    assert "nothing found ahead" not in text


def test_write_makes_the_brief_beside_the_packet(packet: dict[str, Any], tmp_path: Path) -> None:
    md = cp.write(packet, tmp_path)
    assert md.with_name(f"{md.stem}_brief.html").read_text().startswith("<!DOCTYPE html>")
