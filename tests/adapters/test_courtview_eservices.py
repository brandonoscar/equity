"""Allen and Auglaize County (OH) on CourtView eServices (adapters/courtview_eservices.py)."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import courtview_eservices as cv
from equity.adapters.base import FetchRequest
from equity.adapters.caselook import SessionLost
from equity.adapters.http import USER_AGENT, PoliteClient

LIENS = "oh.auglaize.judgment_liens"
ALLEN = "oh.allen.judgment_liens"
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
PICKER = (
    '<select id="i" name="sdeptCd" onchange="var w=wicketAjaxPost(\'?x=court\', f());">'
    '<option value="">Choose One</option><option value="CP  ">COMMON PLEAS COURT</option>'
    '<option value="PR  ">PROBATE COURT</option></select>'
)
SHELL = "<title>eServices</title>"
PER_PAGE = 25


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


def lien(awards: list[tuple[str, ...]], released: str = "", **fields: str) -> str:
    heads = "".join(f"<th><span>{h}</span></th>" for h in cv.AWARD_COLUMNS)
    rows = "".join(
        '<tr class="rowodd">' + "".join(f"<td><span>{c}</span></td>" for c in a) + "</tr>"
        for a in awards
    )
    said = {"Court": "MUNICIPAL", "Rendered Date": "01/27/2018", "Case #": "2017 CVF 00123",
            "Released": released, "Tax Account #": "12345678"} | {
                k.replace("_", " "): v for k, v in fields.items()}  # fmt: skip
    pairs = "".join(f'<li class="lienLabel">{k}</li>\n<li class="lienInfo">{v}</li>'
                    for k, v in said.items())  # fmt: skip
    return (
        f'<table class="judgementTbl">{pairs}</table><table id="" summary="Table displaying the '
        f'Judgments on this case">{heads}{rows}</table><section id="dktInfo"></section>'
    )


def page(number: str, *parts: str, filed: str = "06/04/2019") -> str:
    return (
        f"<h1>{number} A vs. B</h1> Case Type: CIVIL Case Status: OPEN File Date: {filed} "
        + "".join(parts)
    )


class Site:
    """The portal: a session, one day's list in pages of 25 rows, and the cases."""

    def __init__(self, cases: Mapping[str, str], rows_each: int = 1, captcha: bool = False,
                 courts: bool = False) -> None:  # fmt: skip
        self.cases, self.captcha, self.courts = cases, captcha, courts
        self.rows = [n for n in cases for _ in range(rows_each)]
        self.asked: list[str] = []
        self.sent: list[list[tuple[str, str]]] = []
        self.opened = 0  # cases opened since the list was asked for

    def list_page(self, start: int) -> str:
        shown = self.rows[start : start + PER_PAGE]
        rows = "".join(
            f'<td id="grid~row-{i}~cell-3" class="x"><a href="?x=case{n.replace(" ", "")}" '
            f'id="g"><i id="i"></i>{n}</a></td><td id="grid~row-{i}~cell-9">01/02/1960</td>'
            for i, n in enumerate(shown, 1)
        )
        end = start + len(shown)
        after = (
            f"""<a id="nextPaginationLink" href="#" onclick="var w=wicketAjaxGet('?x=page{end}',"""
            'function() { })">Next</a>' if end < len(self.rows)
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
            body = PICKER if self.courts else TABS
            body = body if "api/portal/PUBLIC" in self.asked else VISITOR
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
        if url.endswith("/search.page?x=court"):
            return 200, f"<ajax-response>{TABS}</ajax-response>".encode(), "text/xml"
        assert url.endswith("/search.page?x=find")
        self.opened = 0
        out = self.list_page(0) if self.rows else "<p>No records found.</p>"
        return 200, out.encode(), "text/html"

    def adapter(self, source_id: str) -> cv.CourtViewEServices:
        cls = next(a for a in cv.all_courtview_eservices_adapters() if a.source_id == source_id)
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


def certificate(number: str, *parts: str, creditor: str = "TESTOWNER BANK, N.A.") -> str:
    return page(number, person("Creditor", creditor), person("Debtor", "TESTOWNER, ANN"), *parts,
                filed="02/06/2018")  # fmt: skip


def test_a_certificate_of_judgment_and_its_release() -> None:
    case = certificate("2018 CJ 0012", lien([("$3,331.18", "9%", "ANNUM", "01/27/2018", "$44.39")],
                                            released="12/18/2018"))  # fmt: skip
    rows = rows_of(Site({"2018 CJ 0012": case}), LIENS, "2018-02-06")
    (j,), (f,) = rows["judgment"], rows["judgment_lien_filing"]
    assert (j["principal"], j["costs"], j["rate"], j["entered_on"]) == (
        Decimal("3331.18"), Decimal("44.39"), Decimal("0.090000"), date(2018, 1, 27),
    )  # fmt: skip
    assert (f["filed_on"], f["county_fips"], f["venue"]) == (date(2018, 2, 6), "39011", "court")
    assert f["index_reference"].endswith("2018 CJ 0012 (of MUNICIPAL 2017 CVF 00123)")
    assert [e["event_date"] for e in rows["judgment_event"]] == [date(2018, 12, 18)]
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    assert "data_issue" not in rows


def test_certificates_with_other_amounts() -> None:
    two = certificate("2018 CJ 1", lien([("$5.00", "*", "", "", ""), ("$7.00", "", "", "", "")]))
    monthly = certificate("2018 CJ 2", lien([("$5.00", "2%", "MONTH", "", "")]))
    tax = certificate("2018 TL 3", lien([], Tax_Amount="$250.00", Tax_Lien_Released="03/01/2019"),
                      creditor="STATE OF OHIO")  # fmt: skip
    fines = certificate("2018 CJ 4", lien([("$5.00", "", "", "", "")]), creditor="STATE OF OHIO")
    rows = rows_of(Site({"2018 CJ 1": two, "2018 CJ 2": monthly, "2018 TL 3": tax,
                         "2018 CJ 4": fines}), LIENS, "2018-02-06")  # fmt: skip
    # Two awards are not added up; a monthly rate is not a yearly one; criminal costs are left out.
    assert [(j["principal"], j["rate"]) for j in rows["judgment"]] == [
        (None, None), (Decimal("5.00"), None), (Decimal("250.00"), None),
    ]  # fmt: skip
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_amount_unread"]
    assert [c["nature_of_suit"] for c in rows["court_case"]] == [None, None, "STATE TAX"]
    assert [e["event_date"] for e in rows["judgment_event"]] == [date(2019, 3, 1)]


def test_every_page_of_a_day_is_read_before_a_case_is_opened() -> None:
    cases = {f"2018 CJ {n}": certificate(f"2018 CJ {n}", lien([("$5.00", "", "", "", "")]))
             for n in range(1, 32)}  # fmt: skip
    site = Site(cases, rows_each=2)
    rows = rows_of(site, LIENS, "2018-02-06")
    assert len(rows["judgment"]) == 31 and "data_issue" not in rows
    opened = [i for i, x in enumerate(site.asked) if "x=case" in x]
    assert [i for i, x in enumerate(site.asked) if "x=page" in x] == [opened[0] - 2, opened[0] - 1]


def test_a_page_without_its_rows_is_an_error() -> None:
    with pytest.raises(SessionLost, match="not a result page"):
        cv.result_page(SHELL)
    with pytest.raises(SessionLost, match="0 rows read of rows 26 to 50"):
        cv.result_page("Showing 26 to 50")


def test_birth_dates_terms_and_account_numbers_are_not_stored() -> None:
    case = page("2019 CVF 1", BANK, ANN, judged(ANN_OWES),
                line("08/01/2019", "JUDGMENT NO 123456789 Receipt: 4  Date: 1/2/20"))  # fmt: skip
    raw = Site({"2019 CVF 1": case}).adapter(MUNICIPAL).fetch(FetchRequest({"day": "2019-06-04"}))
    lien_raw = Site({"2018 CJ 1": certificate("2018 CJ 1", lien([]))}).adapter(LIENS).fetch(
        FetchRequest({"day": "2018-02-06"}))  # fmt: skip
    for found in (raw.content, lien_raw.content):
        assert not any(x in found for x in (b"1960", b"MONTH", b"123456789", b"12345678"))


def test_a_scrubbed_fixture_keeps_the_sides() -> None:
    case = page("2019 CVF 1", BANK, ANN, BOB, judged(ANN_OWES)).replace("TESTOWNER", "REALNAME")
    a = Site({"2019 CVF 1": case}).adapter(MUNICIPAL)
    content = a.scrub_fixture(a.fetch(FetchRequest({"day": "2019-06-04"})).content)
    assert b"REALNAME" not in content
    (kept,) = json.loads(content)["cases"]
    assert [p["side"] for p in a.named(kept, kept["judgments"][0]["against"])] == ["Defendant"]
    assert [p["side"] for p in a.named(kept, kept["judgments"][0]["for"])] == ["Plaintiff"]


OLD_FORM = (
    "Court: TEST MUNICIPAL      County: ALLEN      St: OH     Rendered Dt: 10/19/2017\n"
    "Case #: 17CVF01234         Foreign #:         Execution #: \n"
    "Jdgmt Amt: 1234.56         Interest: 4%       Per: ANNUM     From Date: 11/01/2017  "
    "Cost: 111.00\nTitle: TESTOWNER BANK  vs.  TESTOWNER, ANN\n"
    "Attorney: TEST COUNSEL   Filed: 01        :15         PM        \nRels Dt: {released}"
)
NEW_FORM = (
    "RENDERED DATE: 11/13/2023\nORIGINAL CASE: 23CVF01234 TEST MUNICIPAL COURT\n"
    "JUDGMENT AMOUNT: $2,345.67\nINTEREST: NO INTEREST BEING SOUGHT\nPER: \n"
    "INTEREST START DATE: \nTOTAL COST: $150.00\nJUDGMENT TOTAL WITH COSTS: $2,495.67\n"
    "FILED BY TEST COUNSEL"
)
BLANK = "\n".join(x.split(":")[0] + ": " for x in NEW_FORM.split("\n")[:-1])


def test_allen_county_writes_a_certificate_in_the_docket() -> None:
    cases = {
        "JD 2018 0045": certificate("JD 2018 0045", line("02/06/2018", BLANK),
                                    line("02/06/2018", OLD_FORM.format(released="08/27/2018"))),
        "JD 2018 0046": certificate("JD 2018 0046", line("02/06/2018", NEW_FORM), line(
            "05/06/2024", "NOTICE OF SATISFACTION AND RELEASE OF LIEN FILED\n"
            "TEST COUNSEL (Attorney) on behalf of TESTOWNER BANK (Creditor)")),
        "TL 2018 0047": certificate("TL 2018 0047", line("02/06/2018", "STATE OF OHIO PRECIPE"),
                                    creditor="STATE OF OHIO"),
    }  # fmt: skip
    site = Site(cases, courts=True)
    raw = site.adapter(ALLEN).fetch(FetchRequest({"day": "2018-02-06"}))
    assert b"COUNSEL" not in raw.content
    assert site.sent[1] == [("sdeptCd", "CP  ")]
    assert ("statCd", " ") in site.sent[2]
    rows = rows_of(Site(cases, courts=True), ALLEN, "2018-02-06")
    assert [(str(j["principal"]), str(j["costs"]), j["rate"]) for j in rows["judgment"]] == [
        ("1234.56", "111.00", Decimal("0.040000")), ("2345.67", "150.00", None),
        ("None", "None", None),
    ]  # fmt: skip
    # A certificate cannot be filed before its judgment: the filing day stands in.
    assert [j["entered_on"] for j in rows["judgment"]] == [
        date(2017, 10, 19), date(2018, 2, 6), date(2018, 2, 6),
    ]  # fmt: skip
    assert [e["event_date"] for e in rows["judgment_event"]] == [
        date(2018, 8, 27), date(2024, 5, 6),
    ]  # fmt: skip
    assert rows["judgment_lien_filing"][0]["index_reference"].endswith(
        "JD 2018 0045 (of TEST MUNICIPAL 17CVF01234)"
    )
    assert rows["court_case"][2]["nature_of_suit"] == "STATE TAX"
    assert [i["issue_code"] for i in rows["data_issue"]] == ["judgment_amount_unread"]


def test_an_original_case_number_with_spaces() -> None:
    entry = cv.lien_entry(NEW_FORM.replace("23CVF01234 TEST", "CV 2023 0012 TEST"))
    assert entry is not None
    assert (entry["case"], entry["court"]) == ("CV 2023 0012", "TEST MUNICIPAL COURT")
    assert cv.lien_entry(BLANK) is None


def test_a_portal_without_the_court_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="does not offer the court"):
        rows_of(Site({}, courts=True), MUNICIPAL)
