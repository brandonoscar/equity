"""Pennsylvania prothonotaries on the PSI viewer. Offline: a fake portal answers the case search
and case data; the fixtures are live answers with pseudonymized names."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.psi_prothonotary import (
    PsiProthonotary,
    address,
    all_psi_adapters,
    config_paths,
    dollars,
    group_judgments,
    load_config,
    read_listing,
    us_date,
)
from equity.config import CONFIG_DIR, source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
COUNTIES = {"pa.bradford.civil_judgments": "42015", "pa.cumberland.civil_judgments": "42041"}
CUMBERLAND = "pa.cumberland.civil_judgments"
Case = dict[str, Any]


def _case(cid: int, number: str, case_type: str, rows: list[tuple[str, ...]],
          judgment: str = "Yes", sealed: str = "No") -> Case:  # fmt: skip
    """rows: (select id, plaintiff, defendant, date, amount, satisfied, docket type)."""
    return {"id": cid, "number": number, "type": case_type, "rows": rows, "judgment": judgment,
            "sealed": sealed}  # fmt: skip


def _table(name: str, heads: list[str], rows: list[list[str]]) -> str:
    th = "".join(f"<th>{h}&nbsp;</th>" for h in ["&nbsp;", *heads])
    trs = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return (f'<div id="table_{name}"><table><thead><tr>{th}</tr></thead>'
            f"<tbody>{trs}</tbody></table></div>")  # fmt: skip


def _detail(c: Case) -> str:
    fields = {"Case Number": c["number"], "Commencement Date": "6/3/2025 9:20:52 AM",
              "Case Type": c["type"], "Judgment Indicator": c["judgment"],
              "Sealed": c["sealed"]}  # fmt: skip
    return "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in fields.items())


def _data(c: Case) -> dict[str, Any]:
    heads = ["Name", "Address", "Country"]
    return {
        "Detail": f"<table>{_detail(c)}</table>",
        "Relates": [
            _table("Plaintiffs", heads,
                   [["", "ACME FUNDING LLC", "1 MAIN ST<br>CARLISLE, PA 17013 United States", ""]]),
            _table("Defendants", heads,
                   [["", "DOE, JANE", "2 ELM ST<br>APT 3<br>CAMP HILL, PA 17011-1234", ""]]),
            _table("Judgments", ["Plaintiff", "Defendant", "Date", "Amount", "Satisfied Date",
                                 "Docket Type"],
                   [[f"<a ng-click=\"select('Judgment', {r[0]})\">Select</a>", *r[1:]]
                    for r in c["rows"]]),
        ],
        "Documents": [],
    }  # fmt: skip


class FakePortal:
    """Answers like the live viewer: one case answers a search with its own page, and a data
    call without a session answers HTTP 500."""

    def __init__(self, cases: list[Case], page_size: int = 1000, session: bool = True) -> None:
        self.cases, self.page_size, self.session = cases, page_size, session
        self.gets: list[str] = []
        self.posts: list[str] = []
        self.status, self.opened = 200, "6/3/2025"

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        self.gets.append(url)
        if "/detail/Case/" in url:
            self.session = True
            return 200, b"<html></html>", "text/html"
        if not self.cases:
            page = "<p>No results found for the specified criteria</p>0 Results"
        elif len(self.cases) == 1:
            c = self.cases[0]
            page = f'<table>{_detail(c)}</table>{{"name":"Case","id":"{c["id"]}"}}'
        else:
            m = re.search(r"Skip=(\d+)", url)
            start = int(m.group(1)) if m else 0
            heads = ["Case Number", "Commenced", "Case Type", "Caption Plaintiff",
                     "Caption Defendant", "Judgment"]  # fmt: skip
            rows = [[f"<a href='/psi/v/detail/Case/{c['id']}'>Select</a>", c["number"],
                     self.opened, c["type"], "A", "B", c["judgment"]]
                    for c in self.cases[start : start + self.page_size]]  # fmt: skip
            page = (f"<b>{len(self.cases):,} Results</b><div id='gridViewResults'>"
                    + _table("Grid", heads, rows))  # fmt: skip
        return self.status, page.encode(), "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        self.posts.append(url)
        assert body == b"{}" and headers["Content-Type"].startswith("application/json")
        if not self.session:
            return 500, b"error", "text/html"
        cid = int(url.split("/")[-2])
        case = next(c for c in self.cases if c["id"] == cid)
        return 200, json.dumps(_data(case)).encode(), "application/json"


def _adapter(portal: FakePortal, sid: str = CUMBERLAND) -> PsiProthonotary:
    client = PoliteClient(min_interval_s=0, retries=0, transport=portal.get,
                          post_transport=portal.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return {c.source_id: c for c in all_psi_adapters()}[sid](client=client)


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


def _run(cases: list[Case]) -> list[NormalizedRow]:
    adapter = _adapter(FakePortal(cases))
    return list(adapter.normalize(adapter.fetch(FetchRequest({"day": "2025-06-03"}))))


def test_counties_have_configs_rates_and_debt_kinds() -> None:
    ids = {cls.source_id: cls for cls in all_psi_adapters()}
    assert set(ids) == set(COUNTIES) and len(config_paths()) == len(COUNTIES)
    for sid, fips in COUNTIES.items():
        cfg = ids[sid].config
        assert cfg.fips == fips and cfg.first_day == date(2016, 12, 11)
        assert float(source_params(sid)["min_interval_s"]) >= 2.0
        assert debt_kinds()[sid] == "court_judgment"
        raw = yaml.safe_load(cfg.path.read_text(encoding="utf-8"))
        assert raw["terms"]["cost_model"] == "free"
        for word in ("COMPLAINT - DIVORCE", "PETITION FOR PROTECTION FROM ABUSE FILED"):
            assert cfg.excluded(word)


def test_config_refuses_unknown_values(tmp_path: Path) -> None:
    src = (CONFIG_DIR / "courts_state" / f"{CUMBERLAND}.yaml").read_text("utf-8")
    bad = tmp_path / "x.yaml"
    for old, new, message in (
        ("court_level: justice", "court_level: supreme", "court_level"),
        ("filing_kind: transcript", "filing_kind: other", "filing_kind"),
        ("platform: psi", "platform: other", "platform"),
        ('fips: "42041"', 'fips: "36001"', "fips"),
    ):
        bad.write_text(src.replace(old, new, 1), "utf-8")
        with pytest.raises(ValueError, match=message):
            load_config(bad)


def test_the_first_matching_prefix_is_the_category() -> None:
    cfg = _adapter(FakePortal([])).config
    mdj = cfg.category("Judgment - MDJ")
    assert mdj is not None and mdj.court_level == "justice" and mdj.filing_kind == "transcript"
    plain = cfg.category("JUDGMENT - NOTE")
    assert plain is not None and plain.court_level == "other"
    assert cfg.category("COMPLAINT CONTRACT DEBT COLLECTION: OTHER MONEY DAMAGES") is not None
    assert cfg.category("SOMETHING NEW") is None
    assert cfg.excluded("JUDGMENT - COSTS FINES")


def test_field_helpers() -> None:
    assert us_date("6/3/2025 2:00:27 AM") == date(2025, 6, 3)
    assert us_date("") is None and us_date("13/40/2025") is None
    assert dollars("$8,748.75") == Decimal("8748.75")
    assert dollars("$0.00") is None and dollars("") is None and dollars("N/A") is None
    a = address(["2 ELM ST", "APT 3", "CAMP HILL, PA 17011-1234 United States"])
    assert a is not None and (a["line1"], a["zip5"]) == ("2 ELM ST APT 3", "17011")
    assert address([]) is None and address([", United States"]) is None


def test_a_page_that_is_not_an_answer_is_an_error() -> None:
    with pytest.raises(ValueError, match="no result count"):
        read_listing("<html>maintenance</html>")
    with pytest.raises(ValueError, match="without a case number"):
        read_listing('{"name":"Case","id":"5"}')


def test_partitions_run_from_first_day_to_the_lag() -> None:
    parts = list(_adapter(FakePortal([])).partitions())
    assert parts[0] == {"day": "2016-12-11"} and parts[-1] == {"day": "2026-12-19"}


ROW = ("900", "ACME FUNDING LLC", "DOE, JANE", "6/3/2025 9:20:13 AM", "$8,748.75", "",
       "JUDGMENT - MDJ")  # fmt: skip


def test_fetch_reads_only_kept_judgment_cases() -> None:
    portal = FakePortal([
        _case(10, "2025-1", "JUDGMENT - MDJ", [ROW]),
        _case(11, "2025-2", "COMPLAINT", [], judgment="No"),
        _case(12, "2025-3", "COMPLAINT - DIVORCE", [ROW]),
        _case(13, "2025-4", "JUDGMENT", [ROW], sealed="Yes"),
    ])  # fmt: skip
    f = _adapter(portal).fetch(FetchRequest({"day": "2025-06-03"}))
    assert "DateCommencedFrom=6/3/2025&DateCommencedTo=6/3/2025" in portal.gets[0]
    assert [u.split("/")[-2] for u in portal.posts] == ["10", "13"]
    data = json.loads(f.content)
    assert (data["listed"], data["sealed"]) == (4, 1)
    assert [c["number"] for c in data["cases"]] == ["2025-1"]


def test_empty_single_and_paged_days() -> None:
    day = date(2025, 6, 3)
    assert _adapter(FakePortal([])).search(day) == []
    one = _adapter(FakePortal([_case(10, "2025-1", "JUDGMENT", [ROW])])).search(day)
    assert [(c["id"], c["number"], c["judgment"]) for c in one] == [("10", "2025-1", "Yes")]
    portal = FakePortal([_case(i, f"2025-{i}", "JUDGMENT", []) for i in range(1, 6)], page_size=2)
    assert len(_adapter(portal).search(day)) == 5 and len(portal.gets) == 3


class CappedPortal(FakePortal):
    """Lists only its last `page_size` cases, without a count, and finds one by its number."""

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        asked = re.search(r"CaseNumber=([\d-]+)", url)
        whole, size = self.cases, self.page_size
        if asked:
            self.cases = [c for c in whole if c["number"] == asked.group(1)]
        elif "search/case" in url:
            self.cases = whole[-size:]
        status, body, kind = super().get(url, headers, timeout)
        if not asked:
            body = re.sub(rb"<b>\d+ Results</b>",
                          b"more than 1000 (please specify additional criteria)", body)  # fmt: skip
        self.cases = whole
        return status, body, kind


def test_a_day_with_more_cases_than_the_site_lists_is_completed_by_number() -> None:
    # 00130 was opened another day; 00100-00129 are hidden, and 00141 is not in the list.
    numbers = [n for n in range(100, 141) if n != 130]
    cases = [_case(n, f"2025-{n:05d}", "JUDGMENT", []) for n in numbers]
    portal = CappedPortal(cases, page_size=5)
    found = _adapter(portal).search(date(2025, 6, 3))
    assert [int(c["id"]) for c in found] == numbers
    asked = [u for u in portal.gets if "CaseNumber=" in u]
    assert "DateCommencedFrom=6/3/2025" in asked[0]
    assert len(asked) == 36 + 25 + 25  # 135 down to 100, then 25 misses each way
    portal.cases = [_case(n, f"25-{n}", "JUDGMENT", []) for n in range(3)]
    with pytest.raises(RuntimeError, match="numbers are not known"):
        _adapter(portal).search(date(2025, 6, 3))


def test_data_without_its_detail_is_asked_for_again() -> None:
    class Partial(FakePortal):
        bad = 3

        def post(self, url: str, headers: Mapping[str, str], body: bytes,
                 timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
            status, data, kind = super().post(url, headers, body, timeout)
            self.bad -= 1
            return (200, b'{"Relates": []}', kind) if self.bad >= 0 else (status, data, kind)

    cases = [_case(10, "2025-1", "JUDGMENT - MDJ", [ROW])]
    f = _adapter(Partial(cases)).fetch(FetchRequest({"day": "2025-06-03"}))
    assert len(json.loads(f.content)["cases"]) == 1
    worse = Partial(cases)
    worse.bad = 4
    with pytest.raises(RuntimeError, match=r"no detail in case 10's data, only \['Relates'\]"):
        _adapter(worse).fetch(FetchRequest({"day": "2025-06-03"}))


def test_fetch_refuses_wrong_answers() -> None:
    cases = [_case(i, f"2025-{i}", "JUDGMENT", [ROW]) for i in (1, 2)]
    portal = FakePortal(cases)
    portal.opened = "6/4/2025"
    with pytest.raises(RuntimeError, match="answered cases of"):
        _adapter(portal).search(date(2025, 6, 3))
    short = FakePortal(cases, page_size=0)
    with pytest.raises(RuntimeError, match="lists 0 of 2"):
        _adapter(short).search(date(2025, 6, 3))
    down = FakePortal(cases)
    down.status = 500
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _adapter(down).search(date(2025, 6, 3))


def test_a_lapsed_session_is_renewed_by_the_case_page() -> None:
    portal = FakePortal([_case(10, "2025-1", "JUDGMENT - MDJ", [ROW])], session=False)
    f = _adapter(portal).fetch(FetchRequest({"day": "2025-06-03"}))
    assert len(json.loads(f.content)["cases"]) == 1
    assert portal.gets[-1].endswith("detail/Case/10") and len(portal.posts) == 2


def _row(rid: int, plaintiff: str, defendant: str, on: str, amount: str, docket: str = "JUDGMENT",
         satisfied: str = "") -> dict[str, str]:  # fmt: skip
    return {"id": str(rid), "plaintiff": plaintiff, "defendant": defendant, "date": on,
            "amount": amount, "satisfied": satisfied, "docket_type": docket}  # fmt: skip


def test_pairs_of_one_day_and_amount_are_one_judgment() -> None:
    rows = [
        _row(4, "B", "Y", "8/7/2018 3:37:05 PM", "$24,821.88"),
        _row(1, "A", "X", "8/7/2018 3:36:21 PM", "$24,821.88"),
        _row(2, "A", "Y", "8/7/2018 3:36:37 PM", "$24,821.88"),
        _row(3, "B", "X", "8/7/2018 3:36:52 PM", "$24,821.88"),
        _row(5, "A", "Z", "8/7/2018 3:38:00 PM", "$98,000.00"),
    ]
    judgments, writs, repeated, undated = group_judgments(rows)
    assert [(j.uid, len(j.rows)) for j in judgments] == [("1", 4), ("5", 1)]
    assert not writs and not repeated and not undated


def test_writ_rows_and_repeats_are_not_second_judgments() -> None:
    rows = [
        _row(1, "A", "X", "6/27/2016", "$100.00"),
        _row(2, "A", "X", "9/6/2016", "$90.00", "PRAECIPE FOR WRIT OF EXECUTION"),
        _row(3, "A", "X", "8/7/2017", "$100.00"),
        _row(4, "A", "W", "9/6/2016", "$90.00", "PRAECIPE FOR WRIT OF EXECUTION"),
        _row(5, "A", "X", "", "$5.00"),
    ]
    judgments, writs, repeated, undated = group_judgments(rows)
    assert [j.uid for j in judgments] == ["1"]
    assert [(j.uid if j else None, r["id"]) for j, r, _ in writs] == [("1", "2"), (None, "4")]
    assert [r["id"] for r in repeated] == ["3"] and [r["id"] for r in undated] == ["5"]


def test_normalize_a_judgment_with_its_parties_and_addresses() -> None:
    rows = _run([_case(10, "2025-1", "JUDGMENT - MDJ", [(*ROW[:5], "7/1/2025", *ROW[6:])])])
    uid = "pa.cumberland:2025-1:J900"
    (j,) = _of(rows, "judgment")
    assert (j["judgment_uid"], j["entered_on"], j["principal"]) == (
        uid, date(2025, 6, 3), Decimal("8748.75"))  # fmt: skip
    (detail,), (filing,) = _of(rows, "judgment_detail"), _of(rows, "judgment_lien_filing")
    assert detail["court_level"] == "justice" and filing["filing_kind"] == "transcript"
    assert filing["county_fips"] == "42041"
    (event,) = _of(rows, "judgment_event")
    assert (event["event"], event["event_date"]) == ("satisfied", date(2025, 7, 1))
    roles = {r["party_id"]: r["role"] for r in _of(rows, "case_party")}
    assert sorted(roles.values()) == ["creditor", "debtor", "defendant", "plaintiff"]
    addresses = {a["address_id"]: a for a in _of(rows, "address")}
    debtor = next(p for p in _of(rows, "party") if roles[p["party_id"]] == "debtor")
    assert debtor["raw_name"] == "DOE, JANE"
    assert addresses[debtor["address_id"]]["zip5"] == "17011"
    (obligor,), (holder,) = _of(rows, "judgment_obligor"), _of(rows, "claim_holder")
    assert obligor["party_id"] == debtor["party_id"]
    assert roles[holder["holder_party_id"]] == "creditor"
    assert not _of(rows, "data_issue")


def test_normalize_reports_what_it_does_not_read() -> None:
    who = ("ACME FUNDING LLC", "DOE, JANE")
    rows = _run([_case(10, "2025-1", "SOMETHING NEW", [
        ("1", *who, "6/3/2025", "$10.00", "7/1/2025", "JUDGMENT"),
        ("2", "ACME FUNDING LLC", "ROE, RICHARD", "6/3/2025", "$10.00", "", "JUDGMENT"),
        ("3", *who, "6/9/2025", "$10.00", "", "PRAECIPE FOR WRIT OF EXECUTION"),
        ("4", *who, "6/8/2025", "$10.00", "", "JUDGMENT"),
        ("5", *who, "", "$10.00", "", "JUDGMENT"),
        ("6", "OTHER", "DOE, JANE", "6/9/2025", "$1.00", "", "WRIT OF EXECUTION"),
    ])])  # fmt: skip
    issues = {r["issue_code"] for r in _of(rows, "data_issue")}
    assert issues == {"case_category_unmapped", "judgment_satisfied_for_some",
                      "writ_without_judgment", "judgment_row_repeated",
                      "judgment_date_missing"}  # fmt: skip
    (event,) = _of(rows, "judgment_event")
    assert (event["event"], event["event_date"]) == ("execution_issued", date(2025, 6, 9))
    assert len(_of(rows, "judgment")) == 1 and len(_of(rows, "judgment_obligor")) == 2


@pytest.mark.parametrize("sid", sorted(COUNTIES))
def test_recorded_fixtures_normalize(sid: str) -> None:
    for path in sorted((FIXTURES / sid).glob("*.json")):
        adapter = _adapter(FakePortal([]), sid)
        fetched = Fetched(sid, "fixture", AT, 200, path.read_bytes(), "application/json")
        rows = list(adapter.normalize(fetched))
        assert len(_of(rows, "judgment")) >= 5
        assert all(r["raw_name"].startswith("TESTOWNER") for r in _of(rows, "party"))
        assert all(r["entered_on"] >= date(2016, 12, 11) for r in _of(rows, "judgment"))


def test_health_reads_the_health_day() -> None:
    report = _adapter(FakePortal([_case(10, "2025-1", "JUDGMENT", [ROW])])).health()
    assert report.ok and "1 cases opened" in report.detail
    down = FakePortal([])
    down.status = 500
    assert not _adapter(down).health().ok
