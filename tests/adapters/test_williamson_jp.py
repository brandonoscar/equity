"""Williamson County TX justice courts (src/equity/adapters/tx/williamson_jp.py) on a synthetic
Odyssey Public Access site shaped like the real one (names are pseudonyms)."""

from __future__ import annotations

import json
import urllib.parse
from collections import Counter
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.tx import williamson_jp as wj

AT = datetime(2026, 12, 22, tzinfo=UTC)
FORM = ('<form><input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="VS1" />'
        '<input type="hidden" name="__EVENTVALIDATION" value="EV1" /></form>')  # fmt: skip


def _row(case_id: int, number: str, court: str, kind: str, status: str) -> str:
    return (f'<tr><td><a href="CaseDetail.aspx?CaseID={case_id}">{number}</a></td>'
            f"<td>Style withheld</td><td><div>03/04/2025</div><div>{court}</div></td>"
            f"<td><div>{kind}</div><div>{status}</div></td></tr>")  # fmt: skip


def _results(rows: list[str], count: int | None = None) -> str:
    n = len(rows) if count is None else count
    return (f"<div>Record Count:</div><div>{n}</div><table><tr><th>Case Number</th></tr>"
            + "".join(rows) + "</table>")  # fmt: skip


RESULTS = {
    "301": _results([
        _row(11, "1DC-25-0001", "JP1", "Debt Claim", "Disposed"),
        _row(12, "1DL-25-0002", "JP1", "Occupational Driver License", "Disposed"),
        _row(13, "1EV-25-0003", "JP1", "Evictions", "Dismissed"),
    ]),
    "302": _results([]), "303": _results([]), "304": _results([]),
}  # fmt: skip


def _parties(*pairs: tuple[str, str]) -> str:
    rows = "".join(f'<tr><th class="ssTableHeader" id="PIr0{i}">{role}</th>'
                   f'<th class="ssTableHeader" id="PIr1{i}">{name}</th><td></td></tr>'
                   for i, (role, name) in enumerate(pairs, 1))  # fmt: skip
    title = '<caption><div class="ssCaseDetailSectionTitle">Party Information</div></caption>'
    return f"<table>{title}{rows}</table>"


def _disp(on: str, name: str, amount: str | None, to: str = "", against: str = "") -> str:
    award = ""
    if amount:
        award = (f'<div><table><tr><td class="ssMenuText"><nobr>Judgment of $<span>{amount}</span>'
                 f'</nobr></td></tr><tr><td class="ssMenuText">Awarded To: <nobr>{to}</nobr></td>'
                 f'</tr><tr><td class="ssMenuText">Awarded Against: <nobr>{against}</nobr></td>'
                 "</tr></table></div>")  # fmt: skip
    return (f'<tr><th class="ssTableHeaderLabel" id="RDISPDATE1">{on}<br /></th><td></td>'
            f"<td></td><td><b>{name}</b>(Judicial Officer: Withheld)<br />"
            f"{award}</td></tr>")  # fmt: skip


def _case(parties: str, disps: str, events: str) -> str:
    return (
        '<table><tr><th>Case Type:</th><td><b>Debt Claim</b></td></tr>'
        "<tr><th>Date Filed:</th><td><b>03/04/2025</b></td></tr>"
        "<tr><th>Location:</th><td><b>JP1</b></td></tr></table>" + parties
        + '<table><caption><div class="ssCaseDetailSectionTitle">Events &amp; Orders of the '
        'Court</div></caption><tr><th id="CDisp" class="ssEventsAndOrdersSubTitle">'
        "DISPOSITIONS</th></tr>" + disps
        + '<tr><th id="COtherEventsAndHearings" class="ssEventsAndOrdersSubTitle">OTHER EVENTS'
        " AND HEARINGS</th></tr>" + events + "</table>"
    )  # fmt: skip


def _event(on: str, name: str) -> str:
    return (f'<tr><th class="ssTableHeaderLabel" id="RCDER1">{on}</th><td></td><td></td>'
            f"<td><b>{name}</b></td></tr>")  # fmt: skip


CASES = {
    "11": _case(
        _parties(("Defendant", "TESTOWNER, ANN B"), ("Defendant", "TESTOWNER, CARL"),
                 ("Plaintiff", "TESTLENDER FUNDING LLC")),
        _disp("05/01/2025", "Default Judgment", "4,210.55", "TESTLENDER FUNDING LLC",
              "ANN TESTOWNER"),
        _event("03/04/2025", "Plaintiff's Original Petition")
        + _event("09/02/2025", "Release of Judgment"),
    ),
    "13": _case(
        _parties(("Defendant", "TESTOWNER, DORA"), ("Plaintiff", "TESTLANDLORD LP")),
        _disp("04/01/2025", "Order of Nonsuit", None), "",
    ),
}  # fmt: skip


class Site:
    def __init__(self) -> None:
        self.reads: list[str] = []
        self.searches: list[dict[str, str]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        if "CaseDetail.aspx" in url:
            case_id = url.rsplit("=", 1)[1]
            self.reads.append(case_id)
            return 200, CASES[case_id].encode(), "text/html"
        return 200, b"<html>Williamson County Records Inquiry</html>", "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        fields = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        if "SearchBy" not in fields:
            return 200, FORM.encode(), "text/html"
        self.searches.append(fields)
        return 200, RESULTS[fields["NodeID"]].encode(), "text/html"


def _adapter(site: Site) -> wj.WilliamsonJpCivil:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return wj.WilliamsonJpCivil(client=client)


def _rows(a: wj.WilliamsonJpCivil, fetched: Any) -> list[tuple[str, dict[str, Any]]]:
    return [(r.table, dict(r.row)) for r in a.normalize(fetched)]


def test_a_day_reads_kept_cases_and_names_debtor_and_creditor() -> None:
    site = Site()
    a = _adapter(site)
    fetched = a.fetch(FetchRequest({"day": "2025-03-04"}))
    body = json.loads(fetched.content)
    assert body["listed"] == {"JP1": 3, "JP2": 0, "JP3": 0, "JP4": 0}
    assert body["skipped_types"] == {"Occupational Driver License": 1}
    assert site.reads == ["11", "13"]  # the license case is never read
    s = site.searches[0]
    assert (s["SearchBy"], s["DateFiledOnAfter"], s["DateFiledOnBefore"], s["chkCivil"]) == (
        "6",
        "03/04/2025",
        "03/04/2025",
        "on",
    )
    assert s["__VIEWSTATE"] == "VS1" and "chkFamily" not in s and "chkCriminal" not in s
    assert body["cases"][0]["events"] == [{"date": "09/02/2025", "label": "Release of Judgment"}]

    rows = _rows(a, fetched)
    tables = Counter(t for t, _ in rows)
    assert (tables["court_case"], tables["judgment"], tables["judgment_obligor"]) == (2, 1, 1)
    roles = {r["raw_name"]: None for t, r in rows if t == "party"}
    by_party = {r["party_id"]: r["raw_name"] for t, r in rows if t == "party"}
    for t, r in rows:
        if t == "case_party":
            roles[by_party[r["party_id"]]] = r["role"]
    assert roles == {
        "TESTOWNER, ANN B": "debtor",  # "ANN TESTOWNER" awarded against: middle initial left out
        "TESTOWNER, CARL": "defendant",
        "TESTLENDER FUNDING LLC": "creditor",
        "TESTOWNER, DORA": "defendant",
        "TESTLANDLORD LP": "plaintiff",
    }
    j = next(r for t, r in rows if t == "judgment")
    assert (j["entered_on"], str(j["principal"]), j["judgment_type"]) == (
        date(2025, 5, 1),
        "4210.55",
        "default",
    )
    detail = next(r for t, r in rows if t == "judgment_detail")
    assert (detail["entry_method"], detail["court_level"]) == ("default", "justice")
    ob = next(r for t, r in rows if t == "judgment_obligor")
    assert by_party[ob["party_id"]] == "TESTOWNER, ANN B"
    ev = [(r["event"], r["event_date"]) for t, r in rows if t == "judgment_event"]
    assert ev == [("satisfied", date(2025, 9, 2))]
    case = next(r for t, r in rows if t == "court_case" and r["case_number_norm"] == "1DC-25-0001")
    assert (case["court_id"], case["filed_on"], case["nature_of_suit"]) == (
        "tx.williamson.jp.1",
        date(2025, 3, 4),
        "Debt Claim",
    )


def test_a_count_that_disagrees_with_the_list_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(RESULTS, "302", _results([], count=5))
    with pytest.raises(RuntimeError, match="record count 5"):
        _adapter(Site()).fetch(FetchRequest({"day": "2025-03-04"}))


def test_names_match_reads_first_last_against_last_first() -> None:
    assert wj.names_match("TESTOWNER, ANN B", ["ANN TESTOWNER"])
    assert wj.names_match("TESTLENDER FUNDING LLC", ["TESTLENDER FUNDING LLC"])
    assert not wj.names_match("TESTOWNER, ANN", ["CARL TESTOWNER"])
    assert not wj.names_match("TESTOWNER, ANN", ["TESTOWNER"])  # a surname alone is not enough


def test_a_day_at_the_result_cap_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    rows = [_row(100 + i, f"2DC-25-{i:04d}", "JP2", "Debt Claim", "Open") for i in range(3)]
    monkeypatch.setitem(RESULTS, "302", _results(rows))
    a = _adapter(Site())
    a.config = replace(a.config, result_cap=3)
    with pytest.raises(RuntimeError, match="cut of 3"):
        a.fetch(FetchRequest({"day": "2025-03-04"}))


def test_one_case_number_on_two_cases_keeps_both_and_flags_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Seen on the real site (JP1, 2022-01-12): two CaseIDs filed the same day share a number.
    monkeypatch.setitem(RESULTS, "301", _results([
        _row(11, "1DC-25-0001", "JP1", "Debt Claim", "Disposed"),
        _row(13, "1DC-25-0001", "JP1", "Evictions", "Dismissed"),
    ]))  # fmt: skip
    a = _adapter(Site())
    rows = _rows(a, a.fetch(FetchRequest({"day": "2025-03-04"})))
    cases = sorted(r["case_uid"] for t, r in rows if t == "court_case")
    assert cases == ["tx.williamson.jp:1DC-25-0001#11", "tx.williamson.jp:1DC-25-0001#13"]
    assert {r["case_number_norm"] for t, r in rows if t == "court_case"} == {"1DC-25-0001"}
    keys = [r["record_key"] for t, r in rows if t == "source_record"]
    assert len(keys) == len(set(keys)) == 2
    issues = [r for t, r in rows if t == "data_issue"]
    assert [i["issue_code"] for i in issues] == ["case_number_repeated"] * 2
