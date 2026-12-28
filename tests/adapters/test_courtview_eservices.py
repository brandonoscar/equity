"""CourtView eServices (Ohio clerks): certificates of judgment and state tax liens."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.courtview_eservices import (
    CourtviewEservices,
    address,
    config_paths,
    court_level,
    docket_fields,
    load_config,
    read_case,
    yearly_rate,
)
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError
from equity.adapters.registry import REGISTRY, by_source_id
from equity.config import source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
COUNTIES = {
    "oh.hancock.judgment_liens": "39063",
    "oh.allen.judgment_liens": "39003", "oh.auglaize.judgment_liens": "39011",
    "oh.meigs.judgment_liens": "39105", "oh.washington.judgment_liens": "39167",
}  # fmt: skip
DAY = date(2022, 6, 8)


def _party(name: str, kind: str, *lines: str) -> str:
    adr = "".join(f'<div class="addrLn{i}">{x}</div>' for i, x in enumerate(lines[:-1], 1))
    if lines:
        adr += f'<div class="state-city-zip">{lines[-1]}</div>'
    return (f'<div class="rowodd"><span class="pty-name flex">{name}</span>'
            f'<span class="pty-cd flex">- {kind}</span><li class="ptyPersLabel">DOB</li>'
            f'<li class="ptyPersInfo">01/02/1970</li>{adr}</div>')  # fmt: skip


def _case(kind: str = "JUDGMENT LIEN", lien: Mapping[str, str] | None = None,
          amounts: list[tuple[str, ...]] | None = None, docket: list[tuple[str, str]] | None = None,
          filed: str = "06/08/2022", parties: str | None = None) -> str:  # fmt: skip
    head = {"Case Type:": kind, "Case Status:": "Open", "File Date:": filed}
    out = '<div id="caseDetailHeader">' + "".join(
        f'<ul><li class="caseHdrLabel infoWidth120">{k}</li>'
        f'<li class="caseHdrInfo">{v}</li></ul>' for k, v in head.items()) + "</div>"  # fmt: skip
    out += "<section>" + (parties if parties is not None else (
        _party("ACME FUNDING LLC", "Creditor", "1 BANK ST", "COLUMBUS, OH 43215-0001")
        + _party("DOE, JANE", "Debtor", "2 ELM ST", "MARIETTA , OH 45750")))  # fmt: skip
    out += "</section>"
    if lien is not None:
        out += "<table>" + "".join(
            f'<tr><td><li class="lienLabel">{k}</li><li class="lienInfo">{v}</li></td></tr>'
            for k, v in lien.items()) + "</table>"  # fmt: skip
    if amounts is not None:
        heads = ("Amount", "Interest", "Per", "From Date", "Cost")
        out += "<h4><span>Judgments:</span></h4><table><tr>"
        out += "".join(f"<th>{h}</th>" for h in heads) + "</tr>"
        out += "".join("<tr>" + "".join(f"<td><span>{c}</span></td>" for c in a) + "</tr>"
                       for a in amounts) + "</table>"  # fmt: skip
    return out + "<table>" + "".join(
        f'<tr class="roweven"><td>{d}</td><td class="formattedText">{t}</td></tr>'
        for d, t in docket or []) + "</table>"  # fmt: skip


class FakeSite:
    """The site: home, browser form, search tab, and one day's results, two parties a page."""

    def __init__(self, cases: Mapping[str, str], day: date = DAY, department: bool = False,
                 lapse: bool = False, home: str = "eServices") -> None:  # fmt: skip
        self.cases, self.day, self.department = dict(cases), day, department
        self.lapse, self.home = lapse, home
        self.gets: list[str] = []
        self.posts: list[tuple[str, dict[str, list[str]]]] = []

    def _results(self, first: int) -> str:
        labels = ("", "Case Number", "File Date", "Party/Company", "Party Type")
        rows = [(n, p) for n in self.cases for p in ("ACME BANK NA", "DOE, JANE")]
        out = f"<h1>Search Results</h1> filed {self.day:%m/%d/%Y} <table><tr>"
        out += "".join(f"<th>{h}</th>" for h in labels) + "</tr>"
        for n, p in rows[first : first + 3]:
            link = f'<a href="?x=case-{urllib.parse.quote(n)}">'
            out += (f"<tr><td></td><td>{link}{n}</a></td>"
                    f"<td>{link}{self.day:%m/%d/%Y}</a></td><td>{p}</td>"
                    f"<td>{'CREDITOR' if 'ACME' in p else 'DEBTOR'}</td></tr>")  # fmt: skip
        out += "</table>"
        if first + 3 < len(rows):
            out += (f'<a id="nextPaginationLink" href="#" onclick="var wcall=wicketAjaxGet('
                    f"'?x=next-{first + 3}',function() {{}});\">Next</a>")  # fmt: skip
        return out

    def _tab(self) -> str:
        return ('<form action="?x=submit"><input type="hidden" name="id1_hf_0"/>'
                '<input name="fileDateRange:dateInputBegin"/><select name="caseCd">'
                + "".join(f'<option value="{c:<10}">x</option>'
                          for c in ("CJ", "JL", "TL", "STL", "SCJ", "JD", "FJ", "CV"))
                + "</select></form>")  # fmt: skip

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        self.gets.append(url)
        x = urllib.parse.unquote(url.partition("?x=")[2])
        if url.endswith("search.page?prtlCd=PUBLIC"):
            body = '<form action="?x=browser"><input name="navigatorAppName" value=""/></form>'
        elif x == "tab":
            body = self._tab()
        elif x.startswith("next-"):
            body = self._results(int(x[5:]))
        elif x.startswith("case-"):
            body = self.cases[x[5:]]
        else:
            body = self.home
        return 200, body.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        x = url.partition("?x=")[2]
        self.posts.append((x, urllib.parse.parse_qs(body.decode(), keep_blank_values=True)))
        tab = '<a href="?x=tab"><span>Case Type</span></a>'
        if x == "browser" and self.department:
            page = ("<select name=\"sdeptCd\" onchange=\"var wcall=wicketAjaxPost('?x=dept',1)\">"
                    "</select>")  # fmt: skip
        elif x in ("browser", "dept"):
            page = tab
        elif self.lapse:
            self.lapse, page = False, "Your session has expired"
        else:
            page = self._results(0)
        return 200, page.encode(), "text/html"


def _adapter(site: FakeSite, sid: str = "oh.washington.judgment_liens") -> CourtviewEservices:
    adapter = by_source_id(sid)
    assert issubclass(adapter, CourtviewEservices)
    client = PoliteClient(
        min_interval_s=0, retries=0, transport=site.get, post_transport=site.post,
        sleep=lambda _s: None, now=lambda: AT,
    )  # fmt: skip
    return adapter(client)


def _rows(adapter: CourtviewEservices, fetched: Fetched) -> list[NormalizedRow]:
    return list(adapter.normalize(fetched))


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


def _one(page: str, sid: str = "oh.washington.judgment_liens") -> list[NormalizedRow]:
    adapter = _adapter(FakeSite({"22JL1": page}), sid)
    return _rows(adapter, adapter.fetch(FetchRequest({"day": DAY.isoformat()})))


def test_counties_registered_with_configs_and_rates() -> None:
    ids = {a.source_id for a in REGISTRY}
    for sid, fips in COUNTIES.items():
        assert sid in ids
        cfg = by_source_id(sid).config  # type: ignore[attr-defined]
        assert cfg.fips == fips and cfg.first_day == date(2016, 12, 11)
        assert float(source_params(sid)["min_interval_s"]) >= 2.0
        assert debt_kinds()[sid] == "court_judgment"
        raw = yaml.safe_load(cfg.path.read_text(encoding="utf-8"))
        assert raw["terms"]["cost_model"] == "free"
    assert len(config_paths()) == len(COUNTIES)


def test_a_day_is_paged_and_each_case_read_once() -> None:
    site = FakeSite({f"22JL{i}": _case(amounts=[("$10.00", "", "", "", "")]) for i in range(4)})
    fetched = _adapter(site).fetch(FetchRequest({"day": "2022-06-08"}))
    data = json.loads(fetched.content)
    assert data["listed"] == 4
    assert [c["number"] for c in data["cases"]] == ["22JL0", "22JL1", "22JL2", "22JL3"]
    assert sum("case-" in u for u in site.gets) == 4
    asked = site.posts[-1][1]
    assert asked["caseCd"] == ["JL        ", "TL        "]
    assert asked["fileDateRange:dateInputBegin"] == asked["fileDateRange:dateInputEnd"]
    assert asked["fileDateRange:dateInputEnd"] == ["06/08/2022"]


def test_session_is_reused_across_days_and_opened_again_when_it_lapses() -> None:
    site = FakeSite({})
    adapter = _adapter(site)
    adapter.fetch(FetchRequest({"day": "2022-06-08"}))
    opened = len(site.gets)
    adapter.fetch(FetchRequest({"day": "2022-06-08"}))
    assert len(site.gets) == opened  # an empty day is one POST
    site.lapse = True
    adapter.fetch(FetchRequest({"day": "2022-06-08"}))
    assert len(site.gets) == 2 * opened


def test_a_day_the_site_did_not_search_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="did not answer"):
        _adapter(FakeSite({}, day=date(2022, 6, 9))).fetch(FetchRequest({"day": "2022-06-08"}))


def test_allen_picks_its_court_department_first() -> None:
    site = FakeSite({}, department=True)
    _adapter(site, "oh.allen.judgment_liens").fetch(FetchRequest({"day": "2022-06-08"}))
    assert [x for x, _ in site.posts] == ["browser", "dept", "submit"]
    assert site.posts[1][1] == {"sdeptCd": ["CP1       "]}


def test_challenge_stops_the_fetch() -> None:
    site = FakeSite({}, home='<div class="g-recaptcha" data-sitekey="x"></div>')
    with pytest.raises(ChallengeError):
        _adapter(site).fetch(FetchRequest({"day": "2022-06-08"}))


def test_certificate_with_labelled_fields() -> None:
    rows = _one(_case(
        lien={"Court": "MUNICIPAL", "Rendered Date": "02/03/2022", "Serial #": "123",
              "Released": "05/21/2024"},
        amounts=[("$4,450.13", "8.00%", "ANNUM", "02/03/2022", "$44.91")]))  # fmt: skip
    (j,) = _of(rows, "judgment")
    assert (j["entered_on"], j["principal"]) == (date(2022, 2, 3), Decimal("4450.13"))
    assert (j["rate"], j["costs"]) == (Decimal("0.08"), Decimal("44.91"))
    assert j["judgment_type"] == "money"
    assert _of(rows, "judgment_detail")[0]["court_level"] == "municipal"
    filings = {f["filing_kind"]: f["filed_on"] for f in _of(rows, "judgment_lien_filing")}
    assert filings == {"certificate": DAY, "release": date(2024, 5, 21)}
    assert not _of(rows, "judgment_event")  # a released lien is not a paid judgment
    assert {p["role"] for p in _of(rows, "case_party")} == {"creditor", "debtor"}
    assert all(p["address_id"] for p in _of(rows, "party"))
    assert len(_of(rows, "judgment_obligor")) == len(_of(rows, "claim_holder")) == 1
    assert not _of(rows, "data_issue")


def test_tax_lien_reads_its_own_amount_and_dates() -> None:
    rows = _one(_case("TAX LIEN", lien={
        "Tax Amount": "$4,588.08", "Tax Lien Rendered": "02/26/2022",
        "Tax Lien Released": "07/21/2022"}))  # fmt: skip
    (j,) = _of(rows, "judgment")
    assert (j["principal"], j["judgment_type"]) == (Decimal("4588.08"), "other")
    assert j["entered_on"] == date(2022, 2, 26)
    assert _of(rows, "judgment_lien_filing")[1]["filed_on"] == date(2022, 7, 21)


OLD = ("Court: LIMA MUNICIPAL COURT County: ALLEN St: OH Rendered Dt: 04/29/2022 Case #: 22CVF1 "
       "Foreign #: Execution #: Jdgmt Amt: 2894.28 Interest: 3.00% Per: ANNUM From Date: "
       "04/29/2022 Cost: 162.00 Title: ACME vs. DOE Attorney: X Rels Dt:")  # fmt: skip
NEW = ("RENDERED DATE: 08/31/2021 ORIGINAL CASE: CV 2021 0131 FR: ALLEN COUNTY COMMON PLEAS "
       "JUDGMENT AMOUNT: $56,504.56 INTEREST: PLUS INTEREST AT THE RATE OF 7% PER: PLUS COSTS "
       "INTEREST START DATE: 08/31/2021 TOTAL COST: $257.50 JUDGMENT TOTAL WITH COSTS: FILED: "
       "JUNE 8,2022 AT 2:30PM")  # fmt: skip


@pytest.mark.parametrize(
    ("entry", "amount", "rate", "costs", "entered", "level"),
    [
        (OLD, "2894.28", "0.03", "162.00", date(2022, 4, 29), "municipal"),
        (NEW, "56504.56", "0.07", "257.50", date(2021, 8, 31), "other"),
    ],
)
def test_allen_docket_entry_in_both_wordings(
    entry: str, amount: str, rate: str, costs: str, entered: date, level: str
) -> None:
    blank = "RENDERED DATE: ORIGINAL CASE: JUDGMENT AMOUNT: INTEREST: PER: TOTAL COST:"
    page = _case("CERTIFICATE OF JUDGEMENT", docket=[
        ("06/08/2022", blank), ("06/08/2022", entry), ("06/08/2022", entry),
        ("09/17/2025", "RELEASE OF LIEN ON RECORD IN CLERK'S OFFICE FILED")])  # fmt: skip
    data = read_case(page)
    assert "vs" not in json.dumps(data) and "Attorney" not in json.dumps(data)
    rows = _one(page, "oh.washington.judgment_liens")
    assert not _of(rows, "judgment")  # not one of Washington's case types
    adapter = by_source_id("oh.allen.judgment_liens")
    assert issubclass(adapter, CourtviewEservices)
    body = json.dumps({"day": "2022-06-08", "cases": [{"number": "JD 1", **data}]}).encode()
    rows = _rows(_adapter(FakeSite({}), "oh.allen.judgment_liens"),
                 Fetched(adapter.source_id, "x", AT, 200, body, "application/json"))  # fmt: skip
    (j,) = _of(rows, "judgment")
    assert (j["principal"], j["rate"], j["costs"]) == (Decimal(amount), Decimal(rate),
                                                       Decimal(costs))  # fmt: skip
    assert j["entered_on"] == entered
    assert _of(rows, "judgment_detail")[0]["court_level"] == level
    assert _of(rows, "judgment_lien_filing")[1]["filed_on"] == date(2025, 9, 17)


def test_release_dates_from_the_docket_only_where_the_field_is_blank() -> None:
    docket = [("06/08/2022", "MAKE AND FILE CJ"), ("01/02/2023", "PARTIAL RELEASE OF LIEN"),
              ("01/03/2023", "RELEASE OF LIEN, PARTIAL"),
              ("07/21/2024", "RELEASE CERT OF JUDGMENT Receipt: 1")]  # fmt: skip
    rows = _one(_case(lien={"Released": ""}, docket=docket))
    assert [f["filed_on"] for f in _of(rows, "judgment_lien_filing")] == [DAY, date(2024, 7, 21)]
    rows = _one(_case(lien={"Released": "07/20/2024"}, docket=docket))
    assert _of(rows, "judgment_lien_filing")[1]["filed_on"] == date(2024, 7, 20)


def _named(name: str, *lines: str) -> str:
    adr = "".join(f'<div class="addrLn{i}">{x}</div>' for i, x in enumerate(lines[:-1], 1))
    if lines:
        adr += f'<div class="state-city-zip"> {lines[-1]} </div>'
    return (f'<div class="rowodd"><span class="pty-name flex"> {name} </span>{adr}'
            '<div class="column pty-ptyAtty"><li class="ptyAttyInfo">ROE, SAM</li>'
            '<div class="addrLn1">9 LAW ST</div><div class="state-city-zip">LIMA , OH 45801</div>'
            "</div></div>")  # fmt: skip


def test_hancock_parties_take_their_kind_from_the_result_list() -> None:
    # The page names the parties only; the list says who is the creditor. A name the list does not
    # have is not guessed at, and an attorney's address is not a party's.
    page = _case(
        "CERTIFICATE OF JUDGMENT",
        parties=_named("ACME BANK NA", "1 BANK ST", "FINDLAY , OH 45840")
        + _named("DOE, JANE") + _named("DOE, JOHN", "2 ELM ST", "FINDLAY , OH 45840"),
        docket=[
            ("06/08/2022", "CERTIFICATE OF JUDGMENT ISSUED AND FILED (SEE CASE 2021 CV 9)"),
            ("06/08/2022", "Civil Judgments (docket only) JUDGMENT DEBTOR: Original Court: "
             "COMMON PLEAS Original Court Case Number: 2021 CV 9 Rendered Dt: 05/02/2022 "
             "Jdgmt Aount: 12345.67 Interest Rate: 3.00 Per: ANNUM Interest Start Date: "
             "05/02/2022 Cost: 80.00"),
            ("07/01/2024", "EF_LIEN RELEASE FILED 07/01/2024 09:15"),
        ],
    )  # fmt: skip
    listed = {"ACME BANK NA": "CREDITOR", "DOE, JANE": "DEBTOR"}
    case = read_case(page, listed)
    assert case["parties"] == [
        {"role": "creditor", "name": "ACME BANK NA",
         "address": ["1 BANK ST", "FINDLAY , OH 45840"]},
        {"role": "debtor", "name": "DOE, JANE", "address": []},
    ]  # fmt: skip
    assert case["unread_parties"] == 1
    assert case["lien"] == {"Court": "COMMON PLEAS", "Rendered Date": "05/02/2022"}
    assert case["amounts"] == [
        {"Amount": "12345.67", "Interest": "3.00", "Per": "ANNUM", "Cost": "80.00"}
    ]
    assert case["docket_released"] == ["07/01/2024"]
    # Through the adapter: the list's kinds reach the page, and the unread name is an issue.
    rows = _one(page, "oh.hancock.judgment_liens")
    assert {r["role"] for r in _of(rows, "case_party")} == {"creditor", "debtor"}
    (j,) = _of(rows, "judgment")
    assert (j["principal"], j["entered_on"]) == (Decimal("12345.67"), date(2022, 5, 2))
    assert [i["issue_code"] for i in _of(rows, "data_issue")] == ["party_role_unread"]
    assert {f["filing_kind"] for f in _of(rows, "judgment_lien_filing")} == {
        "certificate", "release"}  # fmt: skip


def test_missing_amount_and_impossible_date_are_flagged() -> None:
    rows = _one(_case(lien={"Rendered Date": "06/08/2023"}))
    (j,) = _of(rows, "judgment")
    assert j["principal"] is None and j["entered_on"] == DAY
    assert {i["issue_code"] for i in _of(rows, "data_issue")} == {
        "judgment_amount_missing", "judgment_date_after_filing"}  # fmt: skip


def test_other_parties_and_birth_dates_are_not_kept() -> None:
    page = _case(parties=_party("DOE, JANE", "DEBTOR") + _party("DOE, CHILD", "CHILDREN")
                 + _party("SMITH, SAM", "ATTORNEYS"))  # fmt: skip
    data = read_case(page)
    assert [p["name"] for p in data["parties"]] == ["DOE, JANE"]
    assert "1970" not in json.dumps(data)


def test_field_readers() -> None:
    assert docket_fields("CERTIFICATE OF JUDGMENT FILED Receipt: 1 Date: 06/07/2022") == {}
    assert court_level("ALLEN COUNTY COMMON PLEAS") == "other"
    assert court_level("COUNTY") == "county" and court_level("LIMA MUNICIPAL") == "municipal"
    assert yearly_rate({"Interest": "24.990", "Per": "ANNUM"}) == Decimal("0.2499")
    assert yearly_rate({"Interest": "0.05", "Per": "DIEM"}) is None
    assert yearly_rate({"Interest": "PLUS INTEREST AT STATUTORY RATE", "Per": ""}) is None
    assert address(["PO BOX 1", "UNKNOWN"]) is None and address([]) is None


def test_config_is_checked(tmp_path: Path) -> None:
    good = yaml.safe_load(config_paths()[0].read_text(encoding="utf-8"))
    changes: list[dict[str, Any]] = [{"platform": "psi"}, {"fips": "42001"}, {"case_types": {}}]
    for change in changes:
        path = tmp_path / "x.yaml"
        path.write_text(yaml.safe_dump({**good, **change}))
        with pytest.raises(ValueError, match=r"x\.yaml"):
            load_config(path)


def test_recorded_fixtures_normalize() -> None:
    for sid in COUNTIES:
        files = sorted((FIXTURES / sid).glob("*.json"))
        assert files, sid
        for f in files:
            got = Fetched(sid, "fixture", AT, 200, f.read_bytes(), "application/json")
            rows = _rows(_adapter(FakeSite({}), sid), got)
            priced = [bool(j["principal"]) for j in _of(rows, "judgment")]
            # Hancock prices the certificates of its own common pleas court only.
            assert any(priced) if "hancock" in sid else priced and all(priced)
            assert all(r["raw_name"].startswith("TESTOWNER") for r in _of(rows, "party"))


def test_health_and_partitions() -> None:
    adapter = _adapter(FakeSite({"22JL1": _case()}))
    report = adapter.health()
    assert report.ok and "1 liens" in report.detail
    assert not _adapter(FakeSite({})).health().ok
    days = [p["day"] for p in adapter.partitions()]
    assert (days[0], days[-1]) == ("2016-12-11", "2026-12-19")
