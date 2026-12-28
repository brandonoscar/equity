"""Clark County (NV) justice courts on CourtView (nv_clark_justice.py)."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import nv_clark_justice as nv
from equity.adapters.base import FetchRequest
from equity.adapters.caselook_courts import SessionLost
from equity.adapters.http import USER_AGENT, PoliteClient

(COURT,) = nv.all_nv_clark_justice_adapters()
MOVED = '<p>Please click <a href=";jsessionid=1?x=home">this link</a></p>'
NOTICE = (
    '<form id="id27" method="post"><input type="hidden" name="id27_hf_0" /></form>'
    '<a href="#" name="linkFrag:beginButton" onclick="var w=wicketSubmitFormById(\'id27\', '
    "'?x=begin', 'linkFrag:beginButton' ,function() { })\">Click Here</a>"
)
VISITOR = (
    '<form name="postback" method="post" action="?x=visitor"><input type="hidden" '
    'name="id1_hf_0"/><input type="text" name="navigatorUserAgent"/>'
    '<input type="text" name="screenWidth"/></form>'
)
TABS = (
    '<select id="id3d" name="topSearchPanel:pageSize" onchange="var w=wicketAjaxPost(\'?x=size\','
    ' 0)"></select><a href="?x=name"><span> Name </span></a>'
    '<a href="?x=tab"><span> Case Type </span></a>'
)
TAB = (
    '<form id="ida4" method="post" action="?x=find"><input type="hidden" name="ida4_hf_0" />'
    '<input type="text" name="fileDateRange:dateInputBegin"/><select name="caseCd">'
    + "".join(f'<option value="{c:<10}">X</option>' for c in (*COURT.config.case_types, "CRH"))
    + '</select><select name="ptyCd"><option value="PLNTF     ">PLAINTIFF</option></select></form>'
)
NOTHING = "<div>No Records Found</div>"
PER_PAGE = 100


def person(side: str, name: str) -> str:
    return (
        f'<div class="ptyInfoLabel">{name}</div> <div class="ptyType">- {side}</div>'
        '<li class="ptyAttyInfo">SOMEONE, ELSE</li>'
    )


def line(day: str, said: str) -> str:
    return f'<tr><td>{day}</td><td class="formattedText">{said}</td><td>$9.00</td></tr>'


def summons(name: str, *address: str) -> str:
    where = "\n   ".join((name, *address))
    return line("06/03/2024", "ISSUE Date:  06/03/2024\nService:  JUSTICE CIVIL SUMMONS\n"
                f"Cost Per:  $\n\n\n   {where}\n   Tracking No: R2003068208\n\n")  # fmt: skip


def judged(against: str, amount: str = "1,472.04", kind: str = "DEFAULT JUDGMENT FOR PLAINTIFF",
           day: str = "07/23/2024") -> str:  # fmt: skip
    return line("07/23/2024", (
        f"PARTY JUDGMENT INFORMATION\n \nJudgment Amount:       {amount}  \n"
        "Attorney Fees:      118.00  \nCourt Costs:   132.50  \nJudgment Total:   9.99  \n\n"
        f"Judgment Type: {kind} \nJudgment Date: {day} \n \n"
        f"Judgment For: TESTOWNER BANK, N.A. - PLAINTIFF \n \nJudgment Against: {against} \n \n"
        "Judgment Balance:   9.99  \nCase Total:   9.99  \nCase Balance:  9.99"
    ))  # fmt: skip


WRIT = line("09/01/2024", "PARTY JUDGMENT INFORMATION\nTotal Accrued Costs: 5.00\n"
            "Judgment Against: TESTOWNER, ANN - DEFENDANT\nWrit Type: WRIT")  # fmt: skip
SATISFIED = line("06/10/2025", "SATISFACTION OF JUDGMENT FILED - CASE CLOSED\n"
                 "Attorney: SOMEONE, ELSE (005368)")  # fmt: skip


def page(number: str, *parts: str, disposed: Sequence[tuple[str, str]] = ()) -> str:
    head = {"Case Type": "CIVIL HND", "Case Status": "CLOSED", "File Date": "06/03/2024",
            "Action": "CIVIL 2500 OR LESS/$74 FILING FEE"}  # fmt: skip
    rows = "".join(f'<tr class="rowodd"> <td>{k}</td><td>{d}</td><td>X</td> </tr>'
                   for k, d in disposed)  # fmt: skip
    return (
        f'<div id="caseDetailHeader">{number} A vs B</div>'
        + "".join(
            f'<li class="caseHdrLabel infoWidth120">{k}:</li> <li class="caseHdrInfo">{v}</li>'
            for k, v in head.items()
        )
        + "".join(parts)
        + f'<div id="dispositionInfo" class="x"><table><tbody>{rows}</tbody></table></div>'
    )


class Site:
    """The portal: a session, a day's list by case type, and the cases."""

    def __init__(self, cases: Mapping[str, str], rows_each: int = 1) -> None:
        self.cases, self.rows_each = cases, rows_each
        self.sent: list[list[tuple[str, str]]] = []
        self.searches: list[tuple[list[str], str]] = []

    def list_page(self, start: int) -> str:
        rows = self.rows[:250]
        shown = rows[start : start + PER_PAGE]
        if not shown:
            return NOTHING
        body = "".join(
            f'<td id="grid~row-{i}~cell-3" class="x"> <span> <a href="?x=case{n}" id="g">'
            f'<i id="i"></i><span>{n}</span></a></span></td><td id="grid~row-{i}~cell-4">'
            f'<a href="?x=case{n}"><span>CIVIL HND</span></a></td>'
            for i, n in enumerate(shown, 1)
        )
        end = start + len(shown)
        order = "descending" if self.rows != sorted(self.rows) else "ascending"
        head = (f'<th class="wicket_orderUp null .caseNumber" aria-sort="{order}" role="x">'
                '<a href="?x=turn"><span>Case Number</span></a></th>')  # fmt: skip
        after = f'<a id="i9" href="?x=page{end}" title="Go to next page">&gt;</a>'
        return (f"<span>Showing {start + 1} to {end} of {len(rows)}</span>{head}{body}"
                + (after if end < len(rows) else ""))  # fmt: skip

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", "text/html"
        x = urllib.parse.urlsplit(url).query.removeprefix("x=")
        if x.startswith("page"):
            body = self.list_page(int(x[4:]))
        elif x == "turn":
            self.rows.reverse()
            body = self.list_page(0)
        elif x.startswith("case"):
            body = self.cases[x[4:]]
        else:
            body = {"": MOVED, "home": NOTICE, "tab": TAB}[x]
        return 200, body.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        fields = urllib.parse.parse_qsl(body.decode(), keep_blank_values=True)
        x = urllib.parse.urlsplit(url).query.removeprefix("x=")
        if x != "find":
            self.sent.append(fields)
            return 200, {"begin": VISITOR, "visitor": TABS, "size": "<x/>"}[x].encode(), "text/html"
        types = [v.strip() for k, v in fields if k == "caseCd"]
        party = dict(fields)["ptyCd"].strip()
        assert len(types) <= nv.MAX_TYPES
        self.searches.append((types, party))
        listed = [n for n in self.cases if nv.NUMBER.fullmatch(n)[1] in types]  # type: ignore[index]
        self.rows = [n for n in sorted(listed) for _ in range(1 if party else self.rows_each)]
        return 200, self.list_page(0).encode(), "text/html"

    def adapter(self) -> nv.ClarkJustice:
        return COURT(PoliteClient(transport=self.get, post_transport=self.post,
                                  sleep=lambda s: None))  # fmt: skip


def rows_of(site: Site) -> dict[str, list[dict[str, Any]]]:
    a = site.adapter()
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(a.fetch(FetchRequest({"day": "2024-06-03"}))):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def names(rows: dict[str, list[dict[str, Any]]], table: str, key: str) -> list[str]:
    ids = {r[key] for r in rows.get(table, [])}
    return [p["raw_name"] for p in rows["party"] if p["party_id"] in ids]


BANK = person("PLAINTIFF", "TESTOWNER BANK, N.A.")
ANN, BOB = person("DEFENDANT", "TESTOWNER, ANN"), person("DEFENDANT", "TESTOWNER, BOB")
ANN_OWES = "TESTOWNER, ANN - DEFENDANT"
SERVED = summons("TESTOWNER, ANN", "12 TEST ST", "APT 4", "HENDERSON, NV   89012")


def test_a_session_says_who_we_are_and_asks_for_civil_cases_only() -> None:
    site = Site({})
    assert rows_of(site) == {}
    begin, visitor, size = site.sent
    assert dict(begin)["linkFrag:beginButton"] == "1"
    assert dict(visitor)["navigatorUserAgent"] == USER_AGENT
    assert dict(visitor)["screenWidth"] == ""
    assert size == [("topSearchPanel:pageSize", "3")]
    asked = [c for types, _ in site.searches for c in types]
    assert sorted(asked) == sorted(COURT.config.case_types)
    assert "CRH" not in asked  # a criminal complaint


def test_a_default_judgment_its_address_and_its_satisfaction() -> None:
    case = page("24CH000001", BANK, ANN, BOB, SERVED, judged(ANN_OWES), WRIT, SATISFIED,
                disposed=[("DEFAULT JUDGMENT FOR PLAINTIFF", "07/23/2024")])  # fmt: skip
    rows = rows_of(Site({"24CH000001": case}))
    (j,) = rows["judgment"]
    assert (j["principal"], j["costs"], j["entered_on"], j["judgment_type"]) == (
        Decimal("1472.04"), Decimal("250.50"), date(2024, 7, 23), "money",
    )  # fmt: skip
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN"]
    assert names(rows, "claim_holder", "holder_party_id") == ["TESTOWNER BANK, N.A."]
    (address,) = rows["address"]
    assert (address["line1"], address["city"], address["state"], address["zip5"]) == (
        "12 TEST ST APT 4", "HENDERSON", "NV", "89012",
    )  # fmt: skip
    assert rows["judgment_detail"][0]["entry_method"] == "default"
    assert rows["judgment_detail"][0]["court_level"] == "justice"
    assert rows["court_case"][0]["nature_of_suit"] == "CIVIL 2500 OR LESS/$74 FILING FEE"
    assert [e["event_date"] for e in rows["judgment_event"]] == [date(2025, 6, 10)]
    assert "data_issue" not in rows


def test_a_court_that_hides_its_docket_gives_the_disposition() -> None:
    said = [("DEFAULT JUDGMENT FOR PLAINTIFF", "08/13/2024")]
    rows = rows_of(Site({"24CN000001": page("24CN000001", BANK, ANN, BOB, disposed=said)}))
    (j,) = rows["judgment"]
    assert (j["principal"], j["entered_on"], j["judgment_type"]) == (
        None, date(2024, 8, 13), "default")  # fmt: skip
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN", "TESTOWNER, BOB"]
    assert [i["issue_code"] for i in rows["data_issue"]] == [
        "judgment_amount_missing", "judgment_sides_assumed"]  # fmt: skip


@pytest.mark.parametrize(
    ("dispositions", "kept"),
    [
        (["DISMISSED WITH PREJUDICE"], None),
        (["JUDGMENT FOR DEFENDANT"], None),
        (["BENCH TRIAL HELD - NO JUDGMENT AWARDED"], None),
        (["DEFERRED JUDGMENT AFTER MEDIATION"], None),
        (["DEFAULT JUDGMENT FOR PLAINTIFF", "DEFAULT JUDGMENT SET ASIDE"], None),
        (["DEFAULT JUDGMENT SET ASIDE", "STIPULATED JUDGMENT"], "STIPULATED JUDGMENT"),
        (["ORDER FOR JUDGMENT", "SATISFACTION OF JUDGMENT"], "ORDER FOR JUDGMENT"),
    ],
)
def test_which_dispositions_are_judgments(dispositions: list[str], kept: str | None) -> None:
    said = nv.disposed(page("24CN000001", disposed=[(d, "08/13/2024") for d in dispositions]))
    assert (said["type"] if said else None) == kept


def test_cases_without_a_judgment_are_counted() -> None:
    open_case = page("24CH000001", BANK, ANN, line("07/01/2024", "DEFAULT JUDGMENT REJECTED"))
    data = json.loads(
        Site({"24CH000001": open_case}).adapter().fetch(FetchRequest({"day": "2024-06-03"})).content
    )
    assert (data["left_out"]["no_judgment"], data["cases"]) == (1, [])


def test_a_deferred_judgment_is_not_one() -> None:
    case = page("24AH000001", BANK, ANN, judged(ANN_OWES, kind="DEFERRED JUDGMENT AFTER MEDIATION"))
    assert "judgment" not in rows_of(Site({"24AH000001": case}))


def test_a_judgment_against_two_people_names_both() -> None:
    owed = judged("TESTOWNER, ANN - DEFENDANT \nTESTOWNER, BOB - DEFENDANT")
    third = person("DEFENDANT", "TESTOWNER, CAL")
    rows = rows_of(Site({"24CH000001": page("24CH000001", BANK, ANN, BOB, third, owed)}))
    assert names(rows, "judgment_obligor", "party_id") == ["TESTOWNER, ANN", "TESTOWNER, BOB"]


def test_a_long_list_is_read_page_by_page() -> None:
    cases = {f"24CH{n:06}": "" for n in range(120)}
    total, found = Site(cases, rows_each=2).adapter().day_cases(date(2024, 6, 3))
    assert (total, len(found)) == (240, 120)


def test_a_list_cut_at_the_cap_is_asked_for_in_parts() -> None:
    cases = {f"24{c}{n:06}": "" for c in ("CB", "CL") for n in range(130)}
    site = Site(cases, rows_each=2)
    total, found = site.adapter().day_cases(date(2024, 6, 3))
    assert (total, len(found)) == (260, 260)  # plaintiffs only: a row a case
    assert (["CB"], "") in site.searches and (["CB"], nv.PLAINTIFFS) in site.searches


def test_a_list_still_cut_is_read_from_both_ends() -> None:
    cases = {f"24CH{n:06}": "" for n in range(499)}
    total, found = Site(cases).adapter().day_cases(date(2024, 6, 3))
    assert (total, found.keys()) == (499, cases.keys())


def test_a_list_no_search_can_finish_is_an_error() -> None:
    cases = {f"24CH{n:06}": "" for n in range(501)}
    with pytest.raises(RuntimeError, match="twice the site's cap"):
        Site(cases).adapter().day_cases(date(2024, 6, 3))


def test_a_page_without_its_rows_is_an_error() -> None:
    with pytest.raises(SessionLost, match="not a result page"):
        nv.result_page("<title>eServices</title>")
    with pytest.raises(SessionLost, match="0 rows read of rows 1 to 2"):
        nv.result_page("Showing 1 to 2 of 2")


def test_attorneys_agents_and_tracking_numbers_are_not_kept() -> None:
    agent = summons("TESTOWNER, ANN", "C/O SOMEONE ELSE", "12 TEST ST", "HENDERSON, NV 89012")
    case = page("24CH000001", BANK, ANN, agent, judged(ANN_OWES), SATISFIED)
    raw = Site({"24CH000001": case}).adapter().fetch(FetchRequest({"day": "2024-06-03"})).content
    assert not any(x in raw for x in (b"SOMEONE", b"R2003068208", b"005368"))
    assert b"12 TEST ST" in raw


def test_searches_hold_every_case_type_once() -> None:
    with pytest.raises(ValueError, match="every case type once"):
        nv.adapter_for(COURT.config, [["CH"]])
