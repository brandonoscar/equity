"""Westchester County NY judgment docket (src/equity/adapters/ny/westchester_judgments.py)."""

from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.ny import westchester_judgments as w

HEAD = "".join(f"<th>{c}</th>" for c in ("&nbsp;", *w.COLUMNS))
STATE = '<input type="hidden" name="__VIEWSTATE" value="s&amp;1" />'
FRONT = f"<html>{STATE}<a id='lnkLegal'>Search</a></html>"
LEGAL = f"<html>{STATE}<script src='jscripts/judgmentSearch.js'></script></html>"


def grid_row(file_no: str, defendant: str, plaintiff: str, filed: str, kind: str = "JUD",
             ref: str = "t") -> str:  # fmt: skip
    cells = ("", file_no, defendant, plaintiff, filed, "", "", "", kind)
    return (
        "<tr>"
        + "".join(f"<td>{c}</td>" for c in cells)
        + f"<td><a onclick=\"judgmentIndexNoClick(this,'{ref}','d')\">Details</a></td></tr>"
    )


def reply(obj: Any) -> str:
    return "3|abc" + json.dumps(obj)


def grid(rows: list[str], total: int | None = None, cap: int = 1000) -> dict[str, Any]:
    body = f"<table><tr>{HEAD}</tr>{''.join(rows[:cap])}</table>" if rows else "<div></div>"
    return {"responseTime": "0", "gridHTML": body, "displayCount": cap,
            "totalCount": len(rows) if total is None else total}  # fmt: skip


def detail(number: int, amendments: str = " ", **over: Any) -> dict[str, Any]:
    d = {
        "judgNo": number, "indexNo": " 12345", "year": "24", "amount": "1234.50",
        "dateTimeFiled": "2025/02/04 10:15 AM", "docketedDatetime": "2025/02/04 10:15 AM",
        "perfectedDatetime": "2025/02/03 09:00 AM", "wherePerfected": "Westchester Supreme",
        "transcriptFiledIn": "", "amendments": amendments,
        "attorney": {"name": "TESTOWNER LAW", "address": "1 TEST ST"},
        "plaintiff": {"name": "TESTOWNER BANK NA",
                      "address": "9 TEST ST<br/>TESTVILLE NY&nbsp;10999"},
        "defendent": [
            {"name": "TESTOWNER ANN ", "address": "12 TEST ST 4B<br/>YONKERS NY&nbsp;10701"},
            {"name": "TESTOWNER BOB", "address": "12 TEST ST 4B<br/>YONKERS NY&nbsp;10701"},
        ],
    }  # fmt: skip
    return {**d, **over}


def amended(what: str, amount: str = "0.00") -> str:
    return ("<div><table><tr>\n<th>&nbsp;</th><th>Amendment Date</th><th>Amendment</th>"
            f"<th>Amount</th></tr><tr><td> </td><td>2025/06/01</td><td>{what}   </td>"
            f"<td>{amount}</td></tr></table></div>")  # fmt: skip


class Site:
    """The site: a front page, the legal search page and the callbacks."""

    def __init__(self, rows: list[str], details: dict[str, dict[str, Any]] | None = None,
                 cap: int = 1000, lose: int = 0, broken: str = "") -> None:  # fmt: skip
        self.rows, self.details, self.cap, self.lose = rows, details or {}, cap, lose
        self.asked: list[dict[str, Any]] = []
        self.opened = 0
        self.broken = broken  # the judgments the server fails on

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 200, FRONT.encode(), "text/html"  # what the site does
        return 200, FRONT.encode(), "text/html"

    def post(self, url: str, headers: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        assert form["__VIEWSTATE"] == "s&1"
        if url.endswith("Login/Login.aspx"):
            assert form["__EVENTTARGET"] == "lnkLegal"
            self.opened += 1
            return 200, LEGAL.encode(), "text/html"
        if self.lose:
            self.lose -= 1
            return 200, b"eThere was an error in the callback.", "text/html"
        raw = form["__CALLBACKPARAM"]
        q = json.loads(raw)
        self.asked.append(q)
        if "judgment" in q and q["judgment"]["judgmentNo"] in self.broken:
            return 200, b"eThere was an error in the callback.0|", "text/html"
        if "judgment" in q:
            return 200, reply(self.details[q["judgment"]["judgmentNo"]]).encode(), "text/html"
        assert '"startdate":"\\/Date(' in raw  # the server wants the escaped slashes
        name = q["judgmentSearch"]["lastname"]
        hits = [r for r in self.rows if name == "_" or r.split("<td>")[3].startswith(name)]
        return 200, reply(grid(hits, cap=self.cap)).encode(), "text/html"

    def adapter(self) -> w.WestchesterJudgments:
        return w.WestchesterJudgments(PoliteClient(
            transport=self.get, post_transport=self.post, sleep=lambda s: None))  # fmt: skip


def rows_of(a: w.WestchesterJudgments, day: str = "2025-02-04") -> list[Any]:
    return list(a.normalize(a.fetch(FetchRequest({"day": day}))))


def table(rows: list[Any], name: str) -> list[dict[str, Any]]:
    return [dict(r.row) for r in rows if r.table == name]


def test_a_day_keeps_its_own_civil_judgments_and_counts_the_rest() -> None:
    site = Site([
        grid_row("12345-24", "TESTOWNER ANN", "TESTOWNER BANK NA", "2025/02/04", ref="a"),
        grid_row("12345-24", "TESTOWNER BOB", "TESTOWNER BANK NA", "2025/02/04", ref="a"),
        grid_row("T5-25", "TESTOWNER X", "PEOPLE OF THE STATE OF NY", "2025/02/04", "TRA", "b"),
        grid_row("T6-25", "TESTOWNER Y", "TESTOWNER TOWN JUSTICE COURT", "2025/02/04", "TRA", "c"),
        grid_row("E1W1", "TESTOWNER Z", "NYS TAX COMMISSION", "2025/02/04", "TAX", "d"),
        grid_row("9-25", "TESTOWNER N", "TESTOWNER BANK NA", "2025/02/05", ref="e"),
    ], {"a": detail(77)})  # fmt: skip
    a = site.adapter()
    got = json.loads(a.fetch(FetchRequest({"day": "2025-02-04"})).content)
    assert (got["listed"], got["total"]) == (6, 6)
    assert sum(got["left_out"].values()) == 3
    assert got["left_out"]["state tax warrant"] == 1
    # One request for the judgment, not one per defendant; the next day's row is not opened.
    assert [q["judgment"]["judgmentNo"] for q in site.asked if "judgment" in q] == ["a"]
    assert "TESTOWNER LAW" not in json.dumps(got)  # the attorney is not kept


@pytest.mark.parametrize("field", ["wherePerfected", "transcriptFiledIn"])
def test_a_family_court_judgment_is_dropped_when_opened(field: str) -> None:
    site = Site([grid_row("T1-25", "TESTOWNER ANN", "TESTOWNER BOB", "2025/02/04", "TRA")],
                {"t": detail(5, **{field: "WHITE PLAINS FAMILY"})})  # fmt: skip
    got = json.loads(site.adapter().fetch(FetchRequest({"day": "2025-02-04"})).content)
    assert (got["judgments"], got["left_out"]) == ([], {"court": 1})


def test_rows_of_one_judgment() -> None:
    site = Site([grid_row("12345-24", "TESTOWNER ANN", "TESTOWNER BANK NA", "2025/02/04")],
                {"t": detail(77, amended("SATISFACTION PIECE"))})  # fmt: skip
    rows = rows_of(site.adapter())
    (j,) = table(rows, "judgment")
    assert j["judgment_uid"] == "ny.westchester:12345-24:J77"
    assert (j["entered_on"], str(j["principal"])) == (date(2025, 2, 4), "1234.50")
    assert len(table(rows, "judgment_obligor")) == 2
    assert len(table(rows, "claim_holder")) == 1
    (d,) = table(rows, "judgment_detail")
    assert d["court_level"] == "superior"
    (f,) = table(rows, "judgment_lien_filing")
    assert (f["filing_kind"], f["county_fips"]) == ("docketed", "36119")
    (e,) = table(rows, "judgment_event")
    assert (e["event"], e["event_date"], e["amount"]) == ("satisfied", date(2025, 6, 1), None)
    home = next(x for x in table(rows, "address") if x["city"] == "YONKERS")
    assert (home["line1"], home["state"], home["zip5"]) == ("12 TEST ST 4B", "NY", "10701")


def test_a_transcript_names_its_court() -> None:
    site = Site([grid_row("T000123-25", "TESTOWNER ANN", "TESTOWNER LLC", "2025/02/04", "TRA")],
                {"t": detail(5, wherePerfected="YONKERS CITY")})  # fmt: skip
    rows = rows_of(site.adapter())
    assert table(rows, "judgment_detail")[0]["court_level"] == "municipal"
    assert table(rows, "judgment_lien_filing")[0]["filing_kind"] == "transcript"
    assert table(rows, "court_case")[0]["case_type"] == "Transcript of judgment: YONKERS CITY"


@pytest.mark.parametrize(("what", "event"), [
    ("SATISFACTION PIECE", "satisfied"), ("SATISFACTION EXECUTION", "satisfied"),
    ("PARTIAL SAT EXECUTION", "partial_satisfaction"), ("VACATED", "vacated"),
    ("PART SAT EXECUTION", "partial_satisfaction"), ("PART SAT PIECE", "partial_satisfaction"),
    ("PAT SAT EXECUTION", "partial_satisfaction"), ("PARTSAT EXECUTION", "partial_satisfaction"),
    ("CORRECTED: PART SAT EXECUTION", "partial_satisfaction"),
    ("PART SAT PIECE-$10.00 REMAINS UNPAID", "partial_satisfaction"),
    ("SAT PIECE VS TESTOWNER BOB", "partial_satisfaction"),
    ("SAT PIECE VS. TESTOWNER BOB", "partial_satisfaction"),
    ("JUDGT DELETED-ENTERED IN ERROR", "vacated"), ("DELETED- DUPLICATE ENTRY", "vacated"),
    ("JUDGMENT DELETED-DUPLICATE ENTRY", "vacated"),
    ("CLERICAL ERROR: JUDGMENT DELETED", "vacated"),
    ("REVERSED BY APPELLATE DIVISION ORDER", "vacated"),
    ("RELEASE", "satisfied"), ("RELEASED", "satisfied"),
    ("RELEASE OF JUDGMENT LIEN", "satisfied"),
    ("FULLY SATISFIED PER NY COUNTY ORDER", "satisfied"),
    ("PART SATEXECUTION", "partial_satisfaction"),
    ("JUDGMENT VACATED BY ORDER", "vacated"), ("TRANSCRIPT OF JUDGMENT VACATED", "vacated"),
    ("JUDGMENT DEEMED NULL & VOID", "vacated"),
])  # fmt: skip
def test_amendment_wordings(what: str, event: str) -> None:
    site = Site([grid_row("1-25", "TESTOWNER ANN", "TESTOWNER LLC", "2025/02/04")],
                {"t": detail(5, amended(what, "100.00"))})  # fmt: skip
    (e,) = table(rows_of(site.adapter()), "judgment_event")
    assert (e["event"], str(e["amount"])) == (event, "100.00")


@pytest.mark.parametrize("what", [
    "SOMETHING NEW",
    # Not a payment: a discharge, a release of one property or one defendant, an undone
    # satisfaction, an unsatisfied execution, a corrected amount.
    "BY BANKRUPTCY COURT ORDER", "RELEASED AS TO CERTAIN PREMISES", "RELEASE VS TESTOWNER BOB",
    "SATISFACTION DELETED- ENTERED IN ERROR", "SATISFACTION VACATED BY ORDER",
    "UNSATISFIED EXECUTION", "ERROR: AMOUNT CORRECTED",
    "DELETED SATISFACTION", "DELETED: SAT PIECE ENTERED IN ERROR", "REVERSED IN PART",
    "REVERSED AS TO TESTOWNER BOB", "FULLY SATISFIED AS TO TESTOWNER BOB",
])  # fmt: skip
def test_unknown_amendment_is_an_issue_not_an_event(what: str) -> None:
    site = Site([grid_row("1-25", "TESTOWNER ANN", "TESTOWNER LLC", "2025/02/04")],
                {"t": detail(5, amended(what))})  # fmt: skip
    rows = rows_of(site.adapter())
    assert not table(rows, "judgment_event")
    assert [i["issue_code"] for i in table(rows, "data_issue")] == ["judgment_amendment_unmapped"]


def test_a_day_over_the_cap_is_searched_by_first_letter() -> None:
    names = ["ANN", "BOB", "CAL", "DOT", "9 LLC"]
    listed = [grid_row(f"{i}-25", n, "TESTOWNER LLC", "2025/02/04", ref=str(i))
              for i, n in enumerate(names)]  # fmt: skip
    details = {str(i): detail(i) for i in range(len(names))}
    a = Site(listed, details, cap=2).adapter()
    got = json.loads(a.fetch(FetchRequest({"day": "2025-02-04"})).content)
    assert (got["listed"], got["total"], len(got["judgments"])) == (5, 5, 5)
    # A name no letter or digit starts is missed, and said so.
    a = Site([*listed, grid_row("7-25", "&amp;CO", "TESTOWNER LLC", "2025/02/04", ref="0")],
             details, cap=2).adapter()  # fmt: skip
    rows = rows_of(a)
    assert [i["issue_code"] for i in table(rows, "data_issue")] == ["search_capped"]


def test_an_empty_day_and_a_lost_session() -> None:
    site = Site([], lose=1)
    assert rows_of(site.adapter()) == []
    assert site.opened == 2  # the session was opened again, without the old cookies
    a = Site([], lose=1).adapter()
    forgot: list[int] = []
    a._forget = lambda: forgot.append(1)
    rows_of(a)
    assert forgot == [1]
    with pytest.raises(RuntimeError, match="not a callback answer"):
        rows_of(Site([], lose=9).adapter())


def test_a_judgment_the_site_cannot_open_is_an_issue_and_the_day_goes_on() -> None:
    listed = [grid_row(f"T{i}-25", "TESTOWNER ANN", "TESTOWNER LLC", "2025/02/04", "TRA", ref)
              for i, ref in enumerate("abcde")]  # fmt: skip
    details = {ref: detail(i) for i, ref in enumerate("abcde")}
    rows = rows_of(Site(listed, details, broken="b").adapter())
    assert len(table(rows, "judgment")) == 4
    (issue,) = table(rows, "data_issue")
    assert issue["issue_code"] == "judgment_unreadable"
    assert "T1-25" in str(issue["detail"]) and "TESTOWNER" not in str(issue["detail"])
    with pytest.raises(RuntimeError, match="over 3 unread"):
        rows_of(Site(listed, details, broken="abcd").adapter())


def test_an_outage_in_the_middle_of_a_day_is_not_an_unread_judgment() -> None:
    site = Site([grid_row("1-25", "TESTOWNER ANN", "TESTOWNER LLC", "2025/02/04")],
                {"t": detail(5)})  # fmt: skip
    a = site.adapter()
    search = a.search

    def then_down(*args: Any) -> Any:
        got = search(*args)
        site.lose = 4 if len(site.asked) == 1 else 0
        return got

    a.search = then_down  # type: ignore[assignment, method-assign]
    rows = rows_of(a)
    assert (len(table(rows, "judgment")), table(rows, "data_issue")) == (1, [])


def test_a_challenge_stops_the_load() -> None:
    site = Site([])
    site.get = lambda url, headers, timeout: (200, b"<div class='g-recaptcha'>", "text/html")  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="challenge"):
        rows_of(site.adapter())


def test_changed_columns_raise() -> None:
    with pytest.raises(RuntimeError, match="unknown grid columns"):
        w.listing({"gridHTML": "<tr><th></th><th>File No</th></tr><tr><td>x</td></tr>"})


def test_fields() -> None:
    assert w.day_of("2025/13/01") is None
    assert w.money("1,234.5") == w.money("$1234.50")
    assert w.money("") is None
    assert w.address("") is None
    odd = w.address("CARE OF TESTOWNER")
    assert odd is not None and odd["zip5"] is None
    assert w.js_date(date(2025, 2, 4)) == "/Date(1738627200000)/"


def test_a_redirect_to_the_same_host_stays_on_https() -> None:
    at, follow = "https://a.example/x", w.WestchesterTransport().follow
    assert follow(at, "http://a.example/y?z=1") == "https://a.example/y?z=1"
    assert follow(at, "https://a.example:443/y") == "https://a.example/y"
    assert follow(at, "/y") == "https://a.example/y"
    assert follow(at, "http://b.example/y") == "http://b.example/y"


def test_the_recorded_day_loads_with_provenance(empty_db: Any) -> None:
    from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

    files = sorted((ADAPTER_FIXTURES / w.SOURCE_ID).glob("*"))
    check_contract(w.WestchesterJudgments, files, empty_db)
    count = empty_db.execute("SELECT count(*), count(principal) FROM judgment").fetchall()
    assert count == [(12, 12)]
    assert empty_db.execute("SELECT count(*) FROM data_issue").fetchall() == [(0,)]


def test_recorded_addresses_are_pseudonyms() -> None:
    from tests.test_adapter_contract import ADAPTER_FIXTURES

    files = sorted((ADAPTER_FIXTURES / w.SOURCE_ID).glob("*.json"))
    assert files
    for path in files:
        for j in json.loads(path.read_text())["judgments"]:
            for x in (j["plaintiff"], *j["defendants"]):
                fake = re.fullmatch(r"\d+ TEST ST<br/>TESTVILLE NY 10999", x["address"])
                assert not x["address"] or fake
