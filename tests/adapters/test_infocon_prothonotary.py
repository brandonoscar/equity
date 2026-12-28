"""Lackawanna County PA judgments on INFOCON (src/equity/adapters/infocon_prothonotary.py)."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from equity.adapters import infocon_prothonotary as ip
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.quality.gates import provenance_violations
from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

SID = "pa.lackawanna.civil_judgments"
DAY = "2022-06-14"
PER_PAGE = 9
BANK, ANN, BOB = "TESTOWNER BANK NA", "TESTOWNER ANN", "TESTOWNER BOB"
HIDDEN = '<input type="hidden" name="__VIEWSTATE" value="s&amp;1" />'

Row = tuple[str, str, str, str, str]  # case, name, time, what was entered, amount


def row(number: str, name: str, said: str = "JUDGMENT", amount: str = "$1,500.25",
        time: str = "9:42") -> Row:  # fmt: skip
    return number, name, time, said, amount


def case(*debtors: str, cause: str = "CONTRACT - DEBT COLLECTION: CREDIT CARD", end: str = "",
         ended: str = "00/00/0000", writ: str = "00/00/0000", creditor: str = BANK,
         lines: tuple[tuple[str, str], ...] = (("JUDGMENT", "$1,500.25"),),
         sides: tuple[str, str] = ("PLAINTIFF", "DEFENDANT"),
         ) -> dict[str, Any]:  # fmt: skip
    return {"debtors": debtors, "cause": cause, "end": end, "ended": ended, "writ": writ,
            "creditor": creditor, "lines": lines, "sides": sides}  # fmt: skip


def span(name: str, value: str) -> str:
    return f'<span id="CenPH_{name}" class="x">{value or "&nbsp;"}</span>'


class Site:
    """The county's screens. As on the real site, every list sits in a block with an id too."""

    def __init__(self, rows: list[Row], cases: Mapping[str, dict[str, Any]]) -> None:
        self.rows, self.cases = rows, cases
        self.keys: list[str] = []
        self.at, self.page, self.marked = "message", 0, list[str]()
        self.filtered = False
        self.line = 0  # the first line shown of the open case's history
        self.lose_at: set[str] = set()  # cases whose first opening ends the session
        self.day = "06/14/2022"

    def screen(self, body: str, fields: tuple[str, ...] = ()) -> str:
        typed = "".join(f'<input name="ctl00$CenPH${f}" type="text" value="" />' for f in fields)
        return (
            f"<form method='post' action=\"./{self.at}.aspx?a=1&amp;b=2\">{HIDDEN}"
            '<input type="hidden" name="ctl00$FKeyPH$XControl" value="" />'
            f'<div id="CenPH_CASDTA2_Panel">{typed}{body}</div></form>'
        )

    def show(self) -> str:
        if self.at in ("message", "gone"):
            return self.screen("Welcome")
        if self.at == "menu":
            return self.screen("Offices", ("MNULIN_OPTION",))
        if self.at == "office":
            return self.screen("Options", ("PRMPT_OPT",))
        if self.at == "filter":
            return self.screen("Filter", ("POS2DT_WKFDT", "POS2DT_WKTDT", "POS2DT_WKPC"))
        if self.at == "case":
            return self.case_page(self.marked[0])
        first = self.page * PER_PAGE
        shown = list(enumerate(self.rows))[first : first + PER_PAGE]
        body = "".join(
            span(f"CASDTA2_S2NAM1.{i}", name) + span(f"CASDTA2_S2NAM2.{i}", "")
            + span(f"CASDTA2_S2CASE.{i}", f"<b>{number}</b>")
            + span(f"CASDTA2_S2FDT.{i}", self.day) + span(f"CASDTA2_S2FTM.{i}", time)
            + span(f"CASDTA2_S2JDSC.{i}", said) + span(f"CASDTA2_S2JAMT.{i}", amount)
            for i, (number, name, time, said, amount) in shown
        )  # fmt: skip
        if not self.rows:
            body = span("CASDTA2_S2NAM1.0", "Search value found no match")
        end = "More..." if len(self.rows) > first + PER_PAGE else "Bottom"
        body += span("CASDTA2_End", end)
        return self.screen(body, tuple(f"CASDTA2_S2SEL.{i}" for i, _ in shown))

    def case_page(self, number: str) -> str:
        c = self.cases[number]
        history = list(enumerate(c["lines"]))
        people = [(c["sides"][0], c["creditor"]), *((c["sides"][1], d) for d in c["debtors"])]
        return self.screen(
            span("SCHCTL1_PCASE", f"<b>{number}</b>") + span("SCHCTL1_FDATE", "04/01/2022")
            + span("SCHCTL1_DCADES", c["cause"]) + span("SCHCTL1_HDCDES", c["end"])
            + span("SCHCTL1_SATDAT", c["ended"]) + span("SCHCTL1_EXDTE", c["writ"])
            + "".join(span(f"SCHDTA1_STYPE.{i}", side) + span(f"SCHDTA1_SNAM.{i}", name)
                      for i, (side, name) in enumerate(people))
            + "".join(span(f"SCHDTA2_JSNAM.{i}", c["debtors"][0])
                      + span(f"SCHDTA2_JSDESC.{i}", said) + span(f"SCHDTA2_JSJAMT.{i}", amount)
                      for i, (said, amount) in history[self.line : self.line + 4])
            + span("SCHDTA2_End", "More..." if len(history) > self.line + 4 else "Bottom")
        )  # fmt: skip

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        self.at, self.page, self.marked = "message", 0, []
        return 200, self.show().encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        sent = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        if self.at == "gone":  # an expired session shows the opening message again
            self.at = "message"
            return 200, self.show().encode(), "text/html"
        assert url.endswith(f"/{self.at}.aspx?a=1&b=2") and sent["__VIEWSTATE"] == "s&1"
        key = sent["ctl00$FKeyPH$XControl"]
        self.keys.append(key)
        self.press(key, {k.removeprefix("ctl00$CenPH$"): v for k, v in sent.items()})
        return 200, self.show().encode(), "text/html"

    def press(self, key: str, sent: Mapping[str, str]) -> None:
        if self.at == "message":
            self.at = "menu"
        elif self.at == "menu":
            assert sent["MNULIN_OPTION"] == "001."
            self.at = "office"
        elif self.at == "office":
            assert sent["PRMPT_OPT"] == "J"
            self.at, self.filtered = "index", False
        elif self.at == "index" and key == "F12":
            self.filtered = False
        elif self.at == "index" and key == "F5":
            assert not self.filtered  # the site has no F5 on a filtered index
            self.at = "filter"
        elif self.at == "filter":
            assert sent["POS2DT_WKFDT"] == sent["POS2DT_WKTDT"]
            self.page, self.day, self.filtered = 0, sent["POS2DT_WKFDT"], True
            self.at = "index"
        elif self.at == "index" and key == "PgDn":
            self.page += 1
        elif self.at == "index":
            chosen = [k for k, v in sent.items() if k.startswith("CASDTA2_S2SEL") and v]
            self.marked = [self.rows[int(k.split(".")[1])][0] for k in chosen]
            self.open()
        elif self.at == "case" and key == "PgDn":
            self.line += 4
        elif self.at == "case":
            assert key == "F12"
            self.marked = self.marked[1:]
            self.open()

    def open(self) -> None:
        self.line = 0
        self.at = "case" if self.marked else "index"
        if self.marked and self.marked[0] in self.lose_at:
            self.lose_at.discard(self.marked[0])
            self.at = "gone"


def adapter(site: Site) -> ip.InfoconProthonotary:
    cls = next(a for a in ip.all_infocon_adapters() if a.source_id == SID)
    client = PoliteClient(min_interval_s=0, transport=site.get, post_transport=site.post,
                          sleep=lambda _: None)  # fmt: skip
    return cls(client)


def fetch(site: Site, **params: str) -> dict[str, Any]:
    out = adapter(site).fetch(FetchRequest({"day": DAY, **params}))
    data: dict[str, Any] = json.loads(out.content)
    return data


def rows_of(site: Site, table: str) -> list[dict[str, Any]]:
    a = adapter(site)
    return [dict(r.row) for r in a.normalize(a.fetch(FetchRequest({"day": DAY})))
            if r.table == table]  # fmt: skip


def one(end: str = "", ended: str = "00/00/0000", said: str = "JUDGMENT",
        amount: str = "$1,500.25", **more: Any) -> Site:  # fmt: skip
    more.setdefault("lines", ((said, amount),))
    return Site([row("2022-1", ANN, said, amount)],
                {"2022-1": case(ANN, end=end, ended=ended, **more)})  # fmt: skip


def test_reads_the_judgments_of_a_day_across_pages() -> None:
    other = [row(f"2020-{n}", BOB, "SATISFACTION", "$.00") for n in range(8)]
    rows = [row("2022-1", ANN), *other, row("2022-2", BOB), row("2022-1", ANN, "WRIT OF EXECUTION")]
    site = Site(rows, {"2022-1": case(ANN), "2022-2": case(BOB)})
    data = fetch(site)
    assert [c["number"] for c in data["cases"]] == ["2022-1", "2022-2"]
    assert (data["listed"], data["cases_opened"], data["broken"]) == (11, 2, [])
    assert data["left_out"] == {"no_judgment": 9, "garnishee": 0, "creditor": 0, "case_type": 0}
    # Five keys to the day's index, one to open a page's cases, one to leave each, one page down.
    assert site.keys == ["Enter"] * 3 + ["F5", "Enter", "Enter", "F12", "PgDn", "Enter", "F12"]


def test_several_cases_of_a_page_open_one_after_another() -> None:
    site = Site([row("2022-1", ANN), row("2022-1", BOB), row("2022-2", BOB)],
                {"2022-1": case(ANN, BOB), "2022-2": case(BOB)})  # fmt: skip
    data = fetch(site)
    assert [len(c["judgments"]) for c in data["cases"]] == [2, 1]
    assert site.keys[5:] == ["Enter", "F12", "F12"]
    assert len(fetch(site, limit="1")["cases"]) == 1


def test_a_day_without_entries_is_empty_only_when_the_site_says_so() -> None:
    assert fetch(Site([], {}))["cases"] == []
    site = Site([], {})
    site.show = lambda: Site.show(site).replace("Search value found no match", "")  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="without rows"):
        fetch(site)


def test_another_day_than_the_one_asked_for_raises() -> None:
    site = one()

    def other_day() -> str:
        return Site.show(site).replace("06/14/2022<", "06/15/2022<")

    site.show = other_day  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="another day"):
        fetch(site)


def test_the_next_day_is_read_in_the_same_session_until_it_expires() -> None:
    site = one()
    a = adapter(site)
    for day in ("2022-06-14", "2022-06-15"):
        a.fetch(FetchRequest({"day": day}))
    one_day = ["F5", "Enter", "Enter", "F12"]
    assert site.keys == ["Enter"] * 3 + one_day + ["F12"] + one_day
    site.at, site.keys = "gone", []
    data = json.loads(a.fetch(FetchRequest({"day": "2022-06-16"})).content)
    assert len(data["cases"]) == 1 and site.keys[-7:] == ["Enter"] * 3 + one_day


def test_a_lost_session_starts_again_and_keeps_what_was_read() -> None:
    site = Site([row("2022-1", ANN), row("2022-2", BOB)],
                {"2022-1": case(ANN), "2022-2": case(BOB)})  # fmt: skip
    site.lose_at = {"2022-2"}
    data = fetch(site)
    assert len(data["cases"]) == 2 and data["broken"] == []


def test_a_captcha_stops_the_load() -> None:
    site = one()
    site.show = lambda: "<form action='x'><div class='g-recaptcha'></div></form>"  # type: ignore[method-assign]
    with pytest.raises(RuntimeError, match="CAPTCHA"):
        fetch(site)


def test_a_judgment_and_its_parties() -> None:
    site = Site([row("2022-1", ANN), row("2022-1", BOB)], {"2022-1": case(ANN, BOB)})
    (j,) = rows_of(site, "judgment")
    assert j["principal"] == Decimal("1500.25") and j["entered_on"] == date(2022, 6, 14)
    assert j["case_uid"] == "pa.lackawanna:2022-1:20220614"
    assert len(rows_of(site, "judgment_obligor")) == 2
    names = {p["party_id"]: p["raw_name"] for p in rows_of(site, "party")}
    assert [names[h["holder_party_id"]] for h in rows_of(site, "claim_holder")] == [BANK]
    (lien,) = rows_of(site, "judgment_lien_filing")
    assert lien["county_fips"] == "42069" and lien["filing_kind"] == "docketed"


@pytest.mark.parametrize(("said", "how", "level", "kind"), [
    ("JUDGMENT", "unknown", "other", "docketed"),
    ("JUDGMENT DJ", "unknown", "justice", "transcript"),
    ("JUDGMENT NOTE", "confession", "other", "docketed"),
    ("JUDGMENT(CONFESSION)", "confession", "other", "docketed"),
    ("JUDGMENT (CONSENT)", "consent", "other", "docketed"),
    ("JUDGMENT(FOREIGN)", "unknown", "other", "certified_copy"),
    ("ORDER/JUDGMENT", "unknown", "other", "docketed"),
    ("JUDGMENT(FINAL)", "unknown", "other", "docketed"),
    ("FEDERAL TAX LIEN", "unknown", "other", "certified_copy"),
])  # fmt: skip
def test_what_was_entered(said: str, how: str, level: str, kind: str) -> None:
    (d,) = rows_of(one(said=said), "judgment_detail")
    assert (d["entry_method"], d["court_level"]) == (how, level)
    assert rows_of(one(said=said), "judgment_lien_filing")[0]["filing_kind"] == kind


@pytest.mark.parametrize(("end", "event"), [
    ("SATISFIED", "satisfied"), ("VACATED", "vacated"), ("STRICKEN", "vacated"),
])  # fmt: skip
def test_the_end_of_a_judgment(end: str, event: str) -> None:
    (e,) = rows_of(one(end, "08/17/2022"), "judgment_event")
    assert (e["event"], e["event_date"]) == (event, date(2022, 8, 17))
    assert rows_of(one("DISCONTINUED", "08/17/2022"), "judgment_event") == []


def test_an_execution_date_is_an_event() -> None:
    (e,) = rows_of(one(writ="11/07/2022"), "judgment_event")
    assert (e["event"], e["event_date"]) == ("execution_issued", date(2022, 11, 7))


def test_the_end_of_a_case_with_two_judgments_is_not_guessed() -> None:
    site = one("SATISFIED", "08/17/2022",
               lines=(("JUDGMENT", "$1,500.25"), ("JUDGMENT", "$90.00")))  # fmt: skip
    assert rows_of(site, "judgment_event") == []
    (issue,) = rows_of(site, "data_issue")
    assert issue["issue_code"] == "satisfaction_unmatched"


def test_two_judgments_of_one_case_and_day() -> None:
    lines = (("JUDGMENT", "$1,500.25"), ("JUDGMENT", "$90.00"))
    rows = [row("2022-1", ANN), row("2022-1", ANN, amount="$90.00", time="2:10")]
    site = Site(rows, {"2022-1": case(ANN, lines=lines)})
    assert [j["principal"] for j in rows_of(site, "judgment")] == [Decimal("1500.25"), 90]
    assert len(rows_of(site, "party")) == 2 and len(rows_of(site, "court_case")) == 1
    assert len(rows_of(site, "judgment_obligor")) == 2


def test_a_state_tax_lien_is_kept_and_not_called_a_money_judgment() -> None:
    site = one(said="COMMONWEALTH LIEN", creditor="COMMONWEALTH OF PENNSYLVANIA")
    (j,) = rows_of(site, "judgment")
    assert j["judgment_type"] == "other" and j["principal"] == Decimal("1500.25")


@pytest.mark.parametrize("said", ["MUNICIPAL LIEN", "JUDG/REST", "ORDER", "SATISFIED"])
def test_other_entries_are_counted_not_opened(said: str) -> None:
    site = one(said=said)
    assert fetch(site)["left_out"]["no_judgment"] == 1 and "F12" not in site.keys


def test_a_final_judgment_without_an_amount_is_not_a_debt() -> None:
    assert fetch(one(said="JUDGMENT(FINAL)", amount="$.00"))["left_out"]["no_judgment"] == 1


def test_a_garnishee_is_not_a_debtor() -> None:
    site = Site([row("2022-1", "TESTOWNER CREDIT UNION GARNISHEE")], {"2022-1": case(ANN)})
    data = fetch(site)
    assert data["cases"] == [] and data["left_out"]["garnishee"] == 1


def test_a_judgment_against_the_plaintiff_is_the_defendants() -> None:
    site = Site([row("2022-1", BANK)], {"2022-1": case(ANN)})
    names = {p["party_id"]: p["raw_name"] for p in rows_of(site, "party")}
    assert [names[o["party_id"]] for o in rows_of(site, "judgment_obligor")] == [BANK]
    assert [names[h["holder_party_id"]] for h in rows_of(site, "claim_holder")] == [ANN]


def test_a_lien_claim_names_its_sides_creditor_and_debtor() -> None:
    site = one(cause="MUNICIPAL LIEN CLAIM", sides=("CREDITOR", "DEBTOR"))
    names = {p["party_id"]: p["raw_name"] for p in rows_of(site, "party")}
    assert [names[o["party_id"]] for o in rows_of(site, "judgment_obligor")] == [ANN]
    assert [names[h["holder_party_id"]] for h in rows_of(site, "claim_holder")] == [BANK]


def test_a_long_history_is_read_to_its_end() -> None:
    again = [("JUDGMENT", "$1,500.25"), ("WRIT OF EXECUTION", "$.00")] * 4
    lines = (*again, ("JUDGMENT", "$7.00"))
    site = one("SATISFIED", "08/17/2022", lines=lines)
    (c,) = fetch(site)["cases"]
    assert [(x["text"], x["amount"]) for x in c["lines"]] == list(lines)
    assert site.keys.count("PgDn") == 2
    assert rows_of(site, "judgment_event") == []  # the last line is a second judgment


def test_no_amount_is_said() -> None:
    (j,) = rows_of(one(amount="$.00"), "judgment")
    assert j["principal"] is None
    (issue,) = rows_of(one(amount="$.00"), "data_issue")
    assert issue["issue_code"] == "judgment_amount_unread"


@pytest.mark.parametrize(("more", "why"), [
    ({"cause": "JUDGMENT RESTITUTION"}, "case_type"),
    ({"cause": "CUSTODY"}, "case_type"),
    ({"creditor": "TESTVILLE CHILD SUPPORT AGENCY"}, "creditor"),
    ({"creditor": "COMMONWEALTH OF PENNSYLVANIA"}, "creditor"),
])  # fmt: skip
def test_left_out(more: dict[str, str], why: str) -> None:
    data = fetch(one(**more))
    assert data["cases"] == [] and data["left_out"][why] == 1


def test_a_debtor_the_case_page_spells_another_way_is_kept() -> None:
    site = Site([row("2022-1", "TESTOWNER ANNE")], {"2022-1": case(ANN)})
    assert {p["raw_name"] for p in rows_of(site, "party")} == {"TESTOWNER ANNE", BANK}


def test_recorded_day_passes_the_source_contract(empty_db: Any) -> None:
    (cls,) = ip.all_infocon_adapters()
    files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
    check_contract(cls, files, empty_db, gate=False)
    assert provenance_violations(empty_db) == []
