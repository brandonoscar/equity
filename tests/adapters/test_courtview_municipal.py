"""Auglaize County Municipal Court (OH) on CourtView eServices (courtview_municipal.py)."""

from __future__ import annotations

import http.cookiejar
import json
import urllib.parse
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import courtview_municipal as cv
from equity.adapters.base import FetchRequest
from equity.adapters.caselook_courts import SessionLost
from equity.adapters.http import USER_AGENT, PoliteClient

MUNICIPAL = "oh.auglaize.municipal_civil_judgments"
VISITOR = (
    '<form name="postback" method="post" action=";jsessionid=1?x=visitor">'
    '<input type="hidden" name="id1_hf_0" /><input type="text" name="navigatorUserAgent"/>'
    '<input type="text" name="screenWidth"/></form>'
)
TABS = '<a href="?x=name">Name</a><a href="?x=tab"><span>Case Type</span></a>'
TAB = (
    '<form id="id8b" method="post" action="?x=find"><input type="hidden" name="id8b_hf_0" />'
    '<input type="text" name="fileDateRange:dateInputBegin"/><select name="caseCd">'
    + "".join(f'<option value="{c:<10}">X</option>'
              for c in ("CJ", "JD", "TL", "CR", "CVE", "CVF", "CVG", "CVH", "CVI", "TRC"))
    + "</select><select name=\"statCd\"></select></form>"
)  # fmt: skip
SHELL = "<title>eServices</title>"
PER_PAGE = 25


# the page after a full last page, as the live site sends it (2026-11-30, 25 rows)
EMPTY_LAST = """<table><tbody id="grid"></tbody></table>
<div class="data-table-status" id="id1b2"></div> </div> <div class="data-table-pagination">
<a class="btn btn-link" id="prevPaginationLink" href="#">&laquo; Previous</a>
<select name="pageDropDown" id="id1b3"> <option value="0">1</option>
<option selected="selected" value="1">{number}</option> </select>
<span class="btn btn-link" id="nextPaginationLink"><em>Next &raquo;</em></span>"""


def cookie(value: str) -> http.cookiejar.Cookie:
    return http.cookiejar.Cookie(
        0, "S", value, None, False, "dockets.auglaizecounty.org", True, False, "/", True, True,
        None, True, None, None, {},
    )  # fmt: skip


def person(side: str, name: str) -> str:
    return (
        f'<span class="pty-name flex">{name}</span> <span class="pty-cd flex"> - {side}</span>'
        '<li class="ptyPersLabel">DOB</li><li class="ptyPersInfo">01/02/1960</li>'
        '<div class="addrLn1">12 TEST ST</div><div class="addrLn2"></div>'
        '<div class="state-city-zip">TESTVILLE\n , &nbsp; OH &nbsp; 43999</div>'
    )


def line(day: str, said: str) -> str:
    return f'<tr><td>{day}</td><td class="formattedText">{said}</td><td>$9.00</td></tr>'


def judged(against: str, amount: str = "1,234.50", kind: str = "DEFAULT JUDGEMENT",
           day: str = "07/18/2019") -> str:  # fmt: skip
    return line("07/19/2019", (
        f"CIVIL JUDGMENT INFORMATION\n \nJudgment Amount:      {amount}  \nCourt Costs:   39.95 \n"
        f"Judgment Total:    9.99  \n\nTerms: $50 A MONTH \n\nJudgment Type: {kind} \n"
        f"Judgment Date: {day} \n \nJudgment For: TESTOWNER BANK, N.A. - Plaintiff \n \n"
        f"Judgment Against: {against} \n \nJudgment Balance:   9.99  \nCase Total:   9.99"
    ))  # fmt: skip


SATISFIED = line("06/10/2021", "CIVIL JUDGMENT INFORMATION\nJudgment Type: SATISFACTION \n"
                 "Referee: NONE \nRecommendation Date: 06/09/2021 \n")  # fmt: skip


def page(number: str, *parts: str, filed: str = "06/04/2019") -> str:
    return (
        f"<h1>{number} A vs. B</h1> Case Type: CIVIL Case Status: OPEN File Date: {filed} "
        + "".join(parts)
    )


class Site:
    """The portal: a session, one day's list in pages of 25 rows, and the cases."""

    def __init__(self, cases: Mapping[str, str], rows_each: int = 1, captcha: bool = False) -> None:
        self.cases, self.captcha = cases, captcha
        self.rows = [n for n in cases for _ in range(rows_each)]
        self.asked: list[str] = []
        self.sent: list[list[tuple[str, str]]] = []
        self.opens_with_cookies: Callable[[], int] = lambda: 0
        self.opened = 0  # cases opened since the list was asked for

    def list_page(self, start: int) -> str:
        shown = self.rows[start : start + PER_PAGE]
        if start and not shown:
            return EMPTY_LAST.format(number=start // PER_PAGE + 1)
        rows = "".join(
            f'<td id="grid~row-{i}~cell-3" class="x"><a href="?x=case{n.replace(" ", "")}" '
            f'id="g"><i id="i"></i>{n}</a></td><td id="grid~row-{i}~cell-9">01/02/1960</td>'
            for i, n in enumerate(shown, 1)
        )
        end = start + len(shown)
        after = (
            f"""<a id="nextPaginationLink" href="#" onclick="var w=wicketAjaxGet('?x=page{end}',"""
            'function() { })">Next</a>' if len(shown) == PER_PAGE
            else '<span id="nextPaginationLink">Next</span>'
        )  # fmt: skip
        return f"{rows}<div>Showing {start + 1} to {end}</div>{after}"

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", "text/html"
        path = url.split("/", 4)[4]
        self.asked.append(path)
        x = urllib.parse.urlsplit(url).query.removeprefix("x=")
        if path == "api/portal/PUBLIC":
            body = json.dumps({"code": "PUBLIC", "recaptchaInd": self.captcha, "isActive": True})
        elif path == cv.SEARCH:
            visitor = self.asked[-2:-1] != ["api/portal/PUBLIC"] and not self.opens_with_cookies()
            body = VISITOR if visitor else TABS
        elif x == "tab":
            body = TAB
        elif x.startswith("page"):
            body = SHELL if self.opened else self.list_page(int(x[4:]))
        else:
            self.opened += 1
            body = next(v for n, v in self.cases.items() if x == "case" + n.replace(" ", ""))
        return 200, body.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        self.sent.append(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        if url.endswith("x=visitor"):
            return 200, SHELL.encode(), "text/html"
        assert url.endswith("/search.page?x=find")
        self.opened = 0
        out = self.list_page(0) if self.rows else "<p>No records found.</p>"
        return 200, out.encode(), "text/html"

    def adapter(self, source_id: str) -> cv.CourtViewMunicipal:
        cls = next(a for a in cv.all_courtview_municipal_adapters() if a.source_id == source_id)
        return cls(PoliteClient(transport=self.get, post_transport=self.post,
                                sleep=lambda s: None))  # fmt: skip


def rows_of(site: Site, source_id: str, day: str = "2019-06-04") -> dict[str, list[dict[str, Any]]]:
    a = site.adapter(source_id)
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(a.fetch(FetchRequest({"day": day}))):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def names(rows: dict[str, list[dict[str, Any]]], table: str, key: str) -> list[str]:
    ids = {r[key] for r in rows.get(table, [])}
    return [p["raw_name"] for p in rows["party"] if p["party_id"] in ids]


BANK = person("Plaintiff", "TESTOWNER BANK, N.A.")
ANN, BOB = person("Defendant", "TESTOWNER, ANN"), person("Defendant", "TESTOWNER, BOB")
ANN_OWES, BOB_OWES = "TESTOWNER, ANN - Defendant", "TESTOWNER, BOB - Defendant"


def test_a_session_says_who_we_are_and_asks_for_civil_cases_only() -> None:
    site = Site({})
    assert rows_of(site, MUNICIPAL) == {}
    visitor, search = site.sent
    assert dict(visitor)["navigatorUserAgent"] == USER_AGENT
    assert dict(visitor)["screenWidth"] == ""
    assert [v.strip() for k, v in search if k == "caseCd"] == ["CVE", "CVF", "CVG", "CVH", "CVI"]
    assert dict(search)["fileDateRange:dateInputBegin"] == "06/04/2019"
    assert dict(search)["fileDateRange:dateInputEnd"] == "06/04/2019"


def test_a_court_that_turns_its_captcha_on_is_not_read() -> None:
    site = Site({}, captcha=True)
    with pytest.raises(RuntimeError, match="asks for a CAPTCHA"):
        rows_of(site, MUNICIPAL)
    assert len(site.sent) == 1  # nothing was searched


def test_a_default_judgment_and_its_satisfaction() -> None:
    case = page("2019 CVF 00123", BANK, ANN, BOB, judged(ANN_OWES), SATISFIED,
                line("06/10/2021", "NOTICE OF SATISFACTION OF JUDGMENT FILED"))  # fmt: skip
    rows = rows_of(Site({"2019 CVF 00123": case}), MUNICIPAL)
    (j,) = rows["judgment"]
    assert (j["principal"], j["costs"], j["entered_on"]) == (
        Decimal("1234.50"), Decimal("39.95"), date(2019, 7, 18),
    )  # fmt: skip
    # The other defendant does not owe this judgment.
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    assert names(rows, "claim_holder", "holder_party_id") == ["TESTOWNER BANK, N.A."]
    assert rows["judgment_detail"][0]["entry_method"] == "default"
    assert rows["court_case"][0]["case_type"] == "CVF"
    assert [e["event_date"] for e in rows["judgment_event"]] == [date(2021, 6, 10)]
    assert {a["city"] for a in rows["address"]} == {"TESTVILLE"}
    assert "data_issue" not in rows


def test_a_judgment_against_each_of_two_defendants() -> None:
    case = page("2019 CVI 00007", BANK, ANN, BOB, judged(ANN_OWES), judged(ANN_OWES),
                judged(BOB_OWES, "99.00", "CONSENT JUDGMENT"), SATISFIED)  # fmt: skip
    rows = rows_of(Site({"2019 CVI 00007": case}), MUNICIPAL)
    assert [str(j["principal"]) for j in rows["judgment"]] == ["1234.50", "99.00"]
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN", "TESTOWNER, BOB"]
    assert len(rows["court_case"]) == 1 and len(rows["party"]) == 3
    assert {d["court_level"] for d in rows["judgment_detail"]} == {"small_claims"}
    assert [d["entry_method"] for d in rows["judgment_detail"]] == ["default", "consent"]
    # Which of the two was satisfied is not said.
    assert "judgment_event" not in rows
    assert [i["issue_code"] for i in rows["data_issue"]] == ["satisfaction_unmatched"]


def test_two_people_on_one_judgment_and_a_name_the_case_lacks() -> None:
    both = page("2019 CVF 1", BANK, ANN, BOB, judged(f"{ANN_OWES} \n{BOB_OWES}"))
    other = page("2019 CVF 2", BANK, ANN, judged("SOMEONE ELSE - Defendant"))
    rows = rows_of(Site({"2019 CVF 1": both, "2019 CVF 2": other}), MUNICIPAL)
    assert len(rows["judgment"]) == 1 and len(rows["judgment_obligor"]) == 2
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_sides_unread"]


def test_cases_without_a_money_judgment_are_counted() -> None:
    dismissed = page("2019 CVG 1", BANK, ANN, line("07/01/2019", "JUDGMENT ENTRY: DISMISSED"))
    a = Site({"2019 CVG 1": dismissed}).adapter(MUNICIPAL)
    data = json.loads(a.fetch(FetchRequest({"day": "2019-06-04"})).content)
    assert (data["left_out"]["no_judgment"], data["cases"]) == (1, [])


def test_every_page_of_a_day_is_read_before_a_case_is_opened() -> None:
    cases = {f"2019 CVF {n}": page(f"2019 CVF {n}", BANK, ANN, judged(ANN_OWES))
             for n in range(1, 32)}  # fmt: skip
    site = Site(cases, rows_each=2)
    rows = rows_of(site, MUNICIPAL)
    assert len(rows["judgment"]) == 31 and "data_issue" not in rows
    opened = [i for i, x in enumerate(site.asked) if "x=case" in x]
    assert [i for i, x in enumerate(site.asked) if "x=page" in x] == [opened[0] - 2, opened[0] - 1]


def test_a_day_that_fills_its_last_page_ends_at_the_empty_page() -> None:
    site = Site({})
    site.rows = [f"2019 CVF {i}" for i in range(2 * PER_PAGE)]
    total, cases = site.adapter(MUNICIPAL).day_cases(date(2019, 6, 4))
    assert (total, len(cases)) == (2 * PER_PAGE, 2 * PER_PAGE)
    assert not cv.ends_before(EMPTY_LAST.format(number=2), 3)
    assert not cv.ends_before(site.list_page(0), 1)


def test_a_page_without_its_rows_is_an_error() -> None:
    with pytest.raises(SessionLost, match="not a result page"):
        cv.result_page(SHELL)
    with pytest.raises(SessionLost, match="0 rows read of rows 26 to 50"):
        cv.result_page("Showing 26 to 50")


def test_a_case_page_of_another_case_is_an_error() -> None:
    other = page("2019 CVF 2", BANK, ANN, judged(ANN_OWES))
    for got in (other, SHELL):
        with pytest.raises(SessionLost, match="not the page of the case asked for"):
            cv.case_page("2019 CVF 1", got)


def test_a_case_number_of_an_unknown_form_is_an_error() -> None:
    a = Site({}).adapter(MUNICIPAL)
    assert a.wanted("2019 CVF 1") and not a.wanted("2019 TRC 1")
    with pytest.raises(RuntimeError, match="a case number of an unknown form"):
        a.wanted("CVF-2019-1")


@pytest.mark.parametrize(("was", "now", "said"), [
    ("navigatorUserAgent", "other", "no visitor form"),
    ("Case Type", "Other", "no case type search"),
    ("fileDateRange", "other", "the search form has changed"),
    ('value="CVG ', 'value="CVX ', r"case types not offered: \['CVG'\]"),
])  # fmt: skip
def test_a_search_that_has_changed_is_an_error_and_not_an_empty_day(
    was: str, now: str, said: str
) -> None:
    site = Site({})
    get = site.get

    def changed(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        status, body, kind = get(url, headers, timeout)
        return status, body.replace(was.encode(), now.encode()), kind

    site.get = changed  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match=said):
        rows_of(site, MUNICIPAL)
    assert not any("fileDateRange:dateInputBegin" in dict(s) for s in site.sent)


def test_a_page_that_skips_rows_is_an_error() -> None:
    site = Site({})
    site.rows = [f"2019 CVF {i}" for i in range(PER_PAGE + 5)]
    first = site.list_page
    site.list_page = lambda start: first(start and start + 2)  # type: ignore[method-assign]
    with pytest.raises(SessionLost, match="rows 28 to 30 after row 25"):
        site.adapter(MUNICIPAL).day_cases(date(2019, 6, 4))


def test_birth_dates_terms_and_account_numbers_are_not_stored() -> None:
    case = page("2019 CVF 1", BANK, ANN, judged(ANN_OWES),
                line("08/01/2019", "JUDGMENT NO 123456789 Receipt: 4  Date: 1/2/20"))  # fmt: skip
    raw = Site({"2019 CVF 1": case}).adapter(MUNICIPAL).fetch(FetchRequest({"day": "2019-06-04"}))
    assert not any(x in raw.content for x in (b"1960", b"MONTH", b"123456789"))


def test_a_scrubbed_fixture_keeps_the_sides() -> None:
    case = page("2019 CVF 1", BANK, ANN, BOB, judged(ANN_OWES)).replace("TESTOWNER", "REALNAME")
    a = Site({"2019 CVF 1": case}).adapter(MUNICIPAL)
    content = a.scrub_fixture(a.fetch(FetchRequest({"day": "2019-06-04"})).content)
    assert b"REALNAME" not in content
    (kept,) = json.loads(content)["cases"]
    assert [p["side"] for p in a.named(kept, kept["judgments"][0]["against"])] == ["Defendant"]
    assert [p["side"] for p in a.named(kept, kept["judgments"][0]["for"])] == ["Plaintiff"]


def test_a_lost_session_is_opened_again_without_its_cookies() -> None:
    site = Site({})
    a = site.adapter(MUNICIPAL)
    a.cookies = http.cookiejar.CookieJar()
    a.cookies.set_cookie(cookie("old"))
    lost = iter([True])
    first = site.list_page

    def list_page(start: int) -> str:
        return SHELL if next(lost, False) else first(start)

    site.list_page = list_page  # type: ignore[method-assign]
    site.rows = ["2019 CVF 1"]
    site.cases = {"2019 CVF 1": page("2019 CVF 1", BANK, ANN, judged(ANN_OWES))}
    site.opens_with_cookies = lambda: len(a.cookies or [])
    data = json.loads(a.fetch(FetchRequest({"day": "2019-06-04"})).content)
    assert len(data["cases"]) == 1
    assert len([x for x in site.sent if dict(x).get("navigatorUserAgent")]) == 2
    assert len(a.cookies) == 0


# -- a docket without "CIVIL JUDGMENT INFORMATION" (Auglaize since about September 2024) ---------
CERTIFICATE = line("11/12/2024", "CERTIFICATE OF JUDGMENT ISSUED TO THE ATTORNEY.")


def docket_case(number: str, *parts: str) -> dict[str, list[Any]]:
    return rows_of(Site({number: page(number, *parts)}), MUNICIPAL)


def issues(rows: Mapping[str, list[Any]]) -> list[str]:
    return [i["issue_code"] for i in rows.get("data_issue", [])]


def test_a_default_judgment_the_docket_files_without_an_amount() -> None:
    rows = docket_case(
        "2024 CVF 1", BANK, ANN, BOB,
        line("09/30/2024", "MOTION FOR DEFAULT JUDGMENT FILED."),
        line("10/01/2024", "DEFAULT JUDGMENT ENTRY FILED. Receipt: 4  Date: 10/2/24"),
        line("12/01/2024", "SATISFACTION OF JUDGMENT AND COURT COSTS FILED"),
    )  # fmt: skip
    (j,) = rows["judgment"]
    assert (j["principal"], j["entered_on"]) == (None, date(2024, 10, 1))
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN", "TESTOWNER, BOB"]
    assert names(rows, "claim_holder", "holder_party_id") == ["TESTOWNER BANK, N.A."]
    assert rows["judgment_detail"][0]["entry_method"] == "default"
    assert [e["event_date"] for e in rows["judgment_event"]] == [date(2024, 12, 1)]
    assert issues(rows) == ["judgment_amount_unread"]


def test_an_entry_that_prints_the_amount_and_who_owes() -> None:
    said = (
        "JUDGMENT ENTRY FILED. JUDGMENT IS THEREFORE ORDERED AWARDED TO THE PLAINTIFF, AGAINST "
        "THE DEFENDANT, ANN M. TESTOWNER, IN THE SUM OF $3,041.05 WITH INTEREST AT 25.000%"
    )
    rows = docket_case("2024 CVF 1", BANK, ANN, BOB, line("10/01/2024", said))
    assert [str(j["principal"]) for j in rows["judgment"]] == ["3041.05"]
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    assert issues(rows) == []


def test_a_bare_judgment_entry_needs_proof_that_the_defendant_owes() -> None:
    bare = line("10/01/2024", "JUDGMENT ENTRY FILED.")
    alone = docket_case("2024 CVF 1", BANK, ANN, bare)
    assert "judgment" not in alone and issues(alone) == ["judgment_sides_unread"]
    proved = docket_case("2024 CVF 1", BANK, ANN, bare, CERTIFICATE)
    assert names(proved, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    # With two defendants the certificate does not say which one owes, unless the entry does.
    two = docket_case("2024 CVF 1", BANK, ANN, BOB, bare, CERTIFICATE)
    assert "judgment" not in two and issues(two) == ["judgment_sides_unread"]
    one = line("10/01/2024", "JUDGMENT ENTRY AS TO BOB TESTOWNER ONLY FILED.")
    said = docket_case("2024 CVF 1", BANK, ANN, BOB, one, CERTIFICATE)
    assert names(said, "judgment_obligor", "party_id") == ["TESTOWNER, BOB"]


def test_an_eviction_is_a_judgment_only_with_an_amount() -> None:
    possession = line("06/27/2024", "DEFAULT JUDGMENT ENTRY FILED.")
    rows = docket_case("2024 CVG 1", BANK, ANN, possession)
    assert "judgment" not in rows and issues(rows) == ["judgment_amount_unread"]
    rent = line("10/09/2024", "JOURNAL ENTRY FILED. IT IS THEREFORE ORDERED ADJUDGED AND DECREED "
                "THAT THE PLAINTIFF RECOVER OF THE DEFENDANT IN THE SUM OF $7,114.58")  # fmt: skip
    rows = docket_case("2024 CVG 1", BANK, ANN, possession, rent)
    assert [(str(j["principal"]), j["entered_on"]) for j in rows["judgment"]] == [
        ("7114.58", date(2024, 10, 9))
    ]


@pytest.mark.parametrize("said", [
    "MOTION FOR DEFAULT JUDGMENT FILED.",
    "ENTRY OF CONTINUING DISTRIBUTION FILED.",
    "JUDGMENT ENTRY FILED. THE MOTION IS DENIED.",
    "JUDGMENT ENTRY FILED IN FAVOR OF THE DEFENDANT.",
    "JOURNAL ENTRY FILED. THE GARNISHMENT IS DISMISSED AT THE COST OF THE PLAINTIFF.",
])  # fmt: skip
def test_lines_that_are_no_judgment_against_a_defendant(said: str) -> None:
    site = Site(
        {"2024 CVF 1": page("2024 CVF 1", BANK, ANN, line("10/01/2024", said), CERTIFICATE)}
    )
    data = json.loads(site.adapter(MUNICIPAL).fetch(FetchRequest({"day": "2019-06-04"})).content)
    assert (data["left_out"]["no_judgment"], data["cases"]) == (1, [])


def test_a_judgment_that_also_dismisses_is_left_for_a_person() -> None:
    said = "DEFAULT JUDGMENT ENTRY FILED. COUNT TWO IS DISMISSED."
    rows = docket_case("2024 CVF 1", BANK, ANN, line("10/01/2024", said))
    assert "judgment" not in rows and issues(rows) == ["judgment_sides_unread"]


def test_the_same_judgment_filed_twice_is_kept_once_with_its_amount() -> None:
    first = line("10/01/2024", "DEFAULT JUDGMENT ENTRY FILED.")
    amount = line("10/03/2024", "DEFAULT JUDGMENT ENTRY FILED IN THE SUM OF $500.00")
    for lines in ((first, amount), (amount, first), (first, first, amount)):
        rows = docket_case("2024 CVF 1", BANK, ANN, *lines)
        assert [str(j["principal"]) for j in rows["judgment"]] == ["500.00"]
    two_sums = line("10/01/2024", "DEFAULT JUDGMENT ENTRY, SUM OF $500.00 AND SUM OF $20.00, FILED")
    assert docket_case("2024 CVF 1", BANK, ANN, two_sums)["judgment"][0]["principal"] is None


def test_the_clerks_own_entry_wins_over_the_docket_lines() -> None:
    rows = docket_case("2019 CVF 1", BANK, ANN, judged(ANN_OWES),
                       line("07/18/2019", "DEFAULT JUDGMENT ENTRY, SUM OF $9.00"))  # fmt: skip
    assert [str(j["principal"]) for j in rows["judgment"]] == ["1234.50"]
