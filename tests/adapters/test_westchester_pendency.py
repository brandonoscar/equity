"""Westchester County NY notices of pendency (src/equity/adapters/ny/westchester_pendency.py)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.ny import westchester_judgments as w
from equity.adapters.ny import westchester_pendency as p
from equity.quality.gates import provenance_violations
from tests.adapters.test_westchester_judgments import Site, table
from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

BANK = "TESTOWNER BANK NA"


def row(file_no: str, defendant: str, plaintiff: str = BANK, filed: str = "2025/02/04",
        amended: str = "", code: str = "", kind: str = "LP") -> str:  # fmt: skip
    cells = ("", file_no, defendant, plaintiff, filed, "YONKERS", amended, code, kind, "Details")
    return "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


def adapter(site: Site) -> p.WestchesterPendency:
    return p.WestchesterPendency(PoliteClient(
        transport=site.get, post_transport=site.post, sleep=lambda s: None,
        now=lambda: datetime(2026, 12, 23, tzinfo=UTC)))  # fmt: skip


def load(*rows: str, cap: int = 1000) -> tuple[dict[str, Any], list[Any], Site]:
    site = Site(list(rows), cap=cap)
    a = adapter(site)
    fetched = a.fetch(FetchRequest({"day": "2025-02-03"}))
    return json.loads(fetched.content), list(a.normalize(fetched)), site


def test_a_notice_names_the_parties_as_listed() -> None:
    data, rows, site = load(
        row("12345-25", "TESTOWNER ANN"), row("12345-25", "TESTOWNER CREDIT UNION"),
        row("12345-25", "TESTOWNER ANN"), row("12345-25", "DOE JOHN 1-12"),
    )  # fmt: skip
    (asked,) = site.asked
    q = asked["judgmentSearch"]
    assert (q["LPML"], q["monetory"], q["lastname"]) == (True, False, "_")
    assert (q["startdate"], q["enddate"]) == (
        w.js_date(date(2025, 2, 3)), w.js_date(date(2025, 2, 9)),
    )  # fmt: skip
    assert data["left_out"] == {"plaintiff_not_an_organization": 0, "defendant_names_nobody": 1}
    (notice,) = table(rows, "instrument")
    assert (notice["doc_type"], notice["recorded_on"]) == ("LIS_PENDENS", date(2025, 2, 4))
    names = {x["party_id"]: x["raw_name"] for x in table(rows, "party")}
    assert [(x["role"], names[x["party_id"]]) for x in table(rows, "case_party")] == [
        ("plaintiff", BANK), ("defendant", "TESTOWNER ANN"),
        ("defendant", "TESTOWNER CREDIT UNION"),
    ]  # fmt: skip
    assert {x["role"] for x in table(rows, "instrument_party")} == {"other"}


@pytest.mark.parametrize(
    ("plaintiff", "kept"),
    [("TESTOWNER BOB", 0), ("TESTOWNER", 0), ("TESTOWNER CONDO NO 2", 1), ("TST FUNDING", 1)],
)
def test_only_an_organizations_notice_is_kept(plaintiff: str, kept: int) -> None:
    data, rows, _ = load(row("1-25", "TESTOWNER ANN", plaintiff))
    assert data["left_out"]["plaintiff_not_an_organization"] == 1 - kept
    assert len(table(rows, "instrument")) == kept
    assert ("TESTOWNER ANN" in json.dumps(data)) == bool(kept)


@pytest.mark.parametrize(("code", "words"), [("CAX", "CANCELLED"), ("VAC", "VACATED")])
def test_an_ended_notice_is_released_on_its_last_date(code: str, words: str) -> None:
    _, rows, _ = load(row("1-25", "TESTOWNER ANN", amended="2025/06/01", code=code),
                      row("1-25", "TESTOWNER BOB", amended="2025/06/03", code=code))  # fmt: skip
    notice, gone = table(rows, "instrument")
    assert (gone["doc_type"], gone["recorded_on"]) == ("RELEASE", date(2025, 6, 3))
    assert gone["doc_type_raw"] == f"NOTICE OF PENDENCY {words}"
    (ref,) = table(rows, "instrument_ref")
    assert (ref["from_uid"], ref["to_uid"], ref["ref_type"]) == (
        gone["instrument_uid"], notice["instrument_uid"], "releases",
    )  # fmt: skip


def test_a_notice_cancelled_for_one_defendant_stays_open() -> None:
    _, rows, _ = load(row("1-25", "TESTOWNER ANN"),
                      row("1-25", "TESTOWNER BOB", amended="2025/06/01", code="CAX"))  # fmt: skip
    assert [i["doc_type"] for i in table(rows, "instrument")] == ["LIS_PENDENS"]
    assert [i["issue_code"] for i in table(rows, "data_issue")] == ["notice_partly_cancelled"]


@pytest.mark.parametrize(("code", "issues"), [("MIS", 0), ("AMD", 0), ("ZZZ", 1)])
def test_only_an_unknown_amendment_is_an_issue(code: str, issues: int) -> None:
    _, rows, _ = load(row("1-25", "TESTOWNER ANN", amended="2025/06/01", code=code))
    assert [i["issue_code"] for i in table(rows, "data_issue")] == (
        ["notice_amendment_unmapped"] * issues
    )
    assert len(table(rows, "instrument")) == 1


def test_two_spellings_of_the_plaintiff_are_one_notice() -> None:
    _, rows, _ = load(row("1-25", "TESTOWNER ANN", "TESTOWNER BANK, NA"),
                      row("1-25", "TESTOWNER BOB", "TESTOWNER BANK NA"))  # fmt: skip
    assert len(table(rows, "source_record")) == len(table(rows, "instrument")) == 1
    assert [x["role"] for x in table(rows, "case_party")] == ["plaintiff"] + ["defendant"] * 2


def test_two_notices_in_one_action_share_the_case() -> None:
    _, rows, _ = load(row("1-25", "TESTOWNER ANN"),
                      row("1-25", "TESTOWNER ANN", filed="2025/02/06"))  # fmt: skip
    assert len(table(rows, "court_case")) == 1
    assert len({x["instrument_uid"] for x in table(rows, "instrument")}) == 2


def test_other_days_and_other_records_are_left_alone() -> None:
    data, rows, _ = load(row("1-25", "TESTOWNER ANN", filed="2025/02/10"),
                         row("2-25", "TESTOWNER ANN", kind="JUD"))  # fmt: skip
    assert data["notices"] == [] and rows == []


def test_a_week_over_the_cap_is_searched_by_day() -> None:
    data, rows, site = load(*(row(f"{i}-25", "TESTOWNER ANN") for i in range(3)), cap=2)
    assert len(site.asked) == 8
    # The stand-in site ignores the dates, so every day is over the cap too.
    assert [i["issue_code"] for i in table(rows, "data_issue")] == ["search_capped"]
    assert data["total"] == 21


def test_weeks_start_on_a_monday_and_cover_the_first_day() -> None:
    days = [date.fromisoformat(x["day"]) for x in adapter(Site([])).partitions()]
    assert days[0] == date(2026, 11, 23)
    assert {d.weekday() for d in days} == {0}
    assert days[-1] <= date(2016, 12, 11) < days[-2]


def test_health() -> None:
    assert adapter(Site([row("1-25", "TESTOWNER ANN")])).health().ok
    assert not adapter(Site([])).health().ok


def test_contract_on_the_recorded_week(empty_db: Any) -> None:
    files = sorted((ADAPTER_FIXTURES / p.SOURCE_ID).glob("*.json"))
    assert files
    check_contract(p.WestchesterPendency, files, empty_db, gate=False)
    assert not provenance_violations(empty_db)
