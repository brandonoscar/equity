"""Nashville Circuit Court judgments on CaseSearch. Offline: a fake site answers the visitor
session, the search and the case reads; the fixture is a live answer with pseudonymized names."""

from __future__ import annotations

import itertools
import json
import re
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.tn.davidson_circuit import (
    SOURCE_ID,
    DavidsonCircuit,
    load_config,
    read_case,
    read_docket,
    read_search,
    us_date,
)
from equity.config import source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / SOURCE_ID
Entry = tuple[str, str, str]
DAY = date(2024, 3, 5)
DEBT = "CONTRACT/DEBT COMPLAINT"


def _column(name: str, values: list[str]) -> str:
    escaped = "".join("\xfd" + v.replace('"', '\\"') for v in values)
    return f'parent.PutMvals("{name}","{escaped}",{len(values)},0);\n'


def _case_page(number: str, entries: list[Entry], plaintiffs: list[str],
               defendants: list[str]) -> str:  # fmt: skip
    return (f'parent.MainForm.P_21.value="{number}";\n'
            + "".join(_column(f"TRN_{i + 1}", [e[i] for e in entries]) for i in range(3))
            + _column("NFO_3", plaintiffs) + _column("NFO_8", defendants))  # fmt: skip


class FakeSite:
    """cases: (number, filed, type, page or None when the site has no docket for it)."""

    def __init__(self, cases: list[tuple[str, date, str, str | None]], limit: int = 1000) -> None:
        self.cases, self.limit = cases, limit
        self.searches: list[tuple[str, str]] = []
        self.read: list[str] = []
        self.sessions = 0
        self.live = False
        self.stored = ""
        self.shift = 0

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        assert "/gsapdfs/" in url
        return 200, self.stored.encode("latin-1"), "text/html"

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        f = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True, encoding="latin-1"))
        if f["XEVENT"] == "MFA":
            return 200, b"SUBMIT", "text/html"
        self.stored = self.answer(f)
        return 200, b'<script>self.location="/gsapdfs/1.html";</script>', "text/html"

    def answer(self, f: dict[str, str]) -> str:
        if f["XEVENT"] == "VERIFY":
            self.sessions += 1
            self.live = True
            return '<form id="mmain"><input type=hidden name="OPERCODE" value="GUEST">'
        if not self.live:
            return 'var msg="You are not Logged in or have been Logged out"'
        if f["XEVENT"] == "STDHUB" and f["FINDDEFKEY"] == "LVP.GUEST.MAIN":
            state = "\xfd".join(["", "9", "clnk", "", "/X/DAV.CASELINK", "GUEST", "9", "U", "W"])
            return f"SetDC('{state.encode('latin-1').hex().upper()}','/x.html')"
        if f["XEVENT"] == "STDHUB":
            return 'function StateVars() { AuxForm.HUBFILE.value="TRANS"; }'
        if f["XEVENT"] == "POSTBACK":
            v = dict(zip(f["WCVARS"].split("\xfe"), f["WCVALS"].split("\xfe"), strict=True))
            assert v["P_30"] == "davcir" and "P_22" not in v  # no party name is sent
            self.searches.append((v["P_26"], v["P_27"]))
            a, b = (us_date(v[k]) or DAY for k in ("P_26", "P_27"))
            found = [c for c in self.cases if a <= c[1] <= b]
            if len(found) > self.limit:
                return 'alert("Your search results have exceeded 1000 matches.\\nPlease refine")'
            return "".join(
                f'parent.PutFormVar("P_{k}_{n + self.shift}","{val}",0);\n'
                for n, c in enumerate(found, 1)
                for k, val in (("101", "Circuit"), ("102", c[0]), ("104", f"{c[1]:%m/%d/%Y}"),
                               ("105", c[2]), ("106", "SOMEONE")))  # fmt: skip
        if f["HUBFILE"] != "TRANS":
            return "search form filled"
        self.read.append(f["STDID"])
        page = next(c[3] for c in self.cases if c[0] == f["STDID"])
        return page or 'var msg="Unable to load.\\nDocket Information not found for Circuit Case"'


def _adapter(site: FakeSite) -> DavidsonCircuit:
    return DavidsonCircuit(PoliteClient(
        min_interval_s=0, retries=0, transport=site.get, post_transport=site.post,
        sleep=lambda _s: None, now=lambda: AT))  # fmt: skip


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


JUDGED = _case_page("24C1", [
    ("03/05/2024", "C", 'COMPLAINT "A"'),
    ("06/03/2024", "FO", "FINAL ORDER DEFAULT JUDGMENT"),
    ("06/03/2024", "JE", "JUDGMENT AWARDED TO RECORD JUDGMENT IN FAVOR OF P1 AGST D2"),
    ("06/03/2024", "J", "JUDGMENT AWARDED-D2   12,345.67"),
    ("09/03/2024", "EX", "EXECUTION BANK LEVY (D2)-D2"),
], ["ACME FUNDING LLC"], ["DOE, JANE", "ROE, RICHARD"])  # fmt: skip


def _fetch(site: FakeSite, first: str = "2024-03-05", last: str = "2024-03-05") -> Fetched:
    return _adapter(site).fetch(FetchRequest({"from": first, "to": last}))


def test_registered_with_a_rate_a_debt_kind_and_terms() -> None:
    cfg = load_config()
    assert cfg.first_day == date(2016, 12, 11) and cfg.terms["cost_model"] == "free"
    assert float(source_params(SOURCE_ID)["min_interval_s"]) >= 2.0
    assert debt_kinds()[SOURCE_ID] == "court_judgment"
    assert cfg.keeps("PO GSA CONTRACT/DEBT") and cfg.keeps("FOREIGN JUDGMENT PETITION")
    for left_out in ("DIVORCE COMPLAINT-NO CHILD", "DAMAGE/TORT COMPLAINT",
                     "COURT APPROVED SETTLEMENT", "FOREIGN JUDGMENT - DIVORCE"):  # fmt: skip
        assert not cfg.keeps(left_out)


def test_windows_are_newest_first_with_fixed_starts_and_no_gap() -> None:
    parts = list(_adapter(FakeSite([])).partitions())
    assert parts[-1] == {"from": "2016-12-11", "to": "2016-12-24"}
    assert parts[0]["to"] == "2026-12-20"
    for newer, older in itertools.pairwise(parts):
        gap = date.fromisoformat(newer["from"]) - date.fromisoformat(older["to"])
        assert gap.days == 1


def test_fetch_reads_kept_types_and_keeps_judged_cases() -> None:
    pending = _case_page("24C3", [("03/05/2024", "C", "COMPLAINT")], ["A"], ["B"])
    site = FakeSite([("24C1", DAY, DEBT, JUDGED), ("24C2", DAY, "DIVORCE COMPLAINT-CHILD", None),
                     ("24C3", DAY, DEBT, pending), ("24C4", DAY, DEBT, None)])  # fmt: skip
    data = json.loads(_fetch(site).content)
    assert site.read == ["24C1", "24C3", "24C4"] and site.sessions == 1
    assert (data["listed"], data["read"], data["missing"]) == (4, 3, ["24C4"])
    assert [c["number"] for c in data["cases"]] == ["24C1"]


def test_a_range_over_the_sites_limit_is_split_and_one_day_over_it_is_an_error() -> None:
    cases = [(f"24C{i}", date(2024, 3, i), DEBT, None) for i in range(1, 9)]
    site = FakeSite(cases, limit=2)
    got = _adapter(site).search(date(2024, 3, 1), date(2024, 3, 8))
    assert [r["number"] for r in got] == [c[0] for c in cases] and len(site.searches) == 7
    crowded = FakeSite([(f"24C{i}", DAY, DEBT, None) for i in range(3)], limit=2)
    with pytest.raises(RuntimeError, match="alone is over the site's limit"):
        _adapter(crowded).search(DAY, DAY)


def test_an_answer_with_a_missing_row_is_an_error() -> None:
    site = FakeSite([("24C1", DAY, DEBT, None)])
    site.shift = 1
    with pytest.raises(ValueError, match="not numbered 1 to 1"):
        _adapter(site).search(DAY, DAY)
    assert read_search("nothing found") == []
    with pytest.raises(ValueError, match="1 of 2 values"):
        read_case('PutMvals("NFO_3","\xfdA",2,0)')


def test_a_lost_session_is_opened_again_once() -> None:
    site = FakeSite([("24C1", DAY, DEBT, JUDGED)])
    adapter = _adapter(site)
    adapter.search(DAY, DAY)
    site.live = False
    assert adapter.case("24C1") is not None and site.sessions == 2


def test_a_search_answered_with_other_dates_is_asked_once_more() -> None:
    class Mixed(FakeSite):
        wrong = 1

        def answer(self, f: dict[str, str]) -> str:
            page = super().answer(f)
            if f["XEVENT"] == "POSTBACK" and self.wrong:
                self.wrong -= 1
                return page.replace("03/05/2024", "05/09/2023")
            return page

    site = Mixed([("24C1", DAY, DEBT, None)])
    assert [r["number"] for r in _adapter(site).search(DAY, DAY)] == ["24C1"]
    assert site.sessions == 2 and len(site.searches) == 2
    site = Mixed([("24C1", DAY, DEBT, None)])
    site.wrong = 2
    with pytest.raises(RuntimeError, match="answered another date"):
        _adapter(site).search(DAY, DAY)


def test_an_answer_for_another_case_is_refused() -> None:
    site = FakeSite([("24C9", DAY, DEBT, JUDGED)])
    with pytest.raises(RuntimeError, match="answered another"):
        _adapter(site).case("24C9")


def test_entries_of_one_day_and_amount_are_one_judgment() -> None:
    docket = read_docket([
        ("01/02/2020", "J", "FINAL ORDER-D1 $1,000.00"),
        ("01/02/2020", "J", "FINAL ORDER-D2.D3 $1,000.00"),
        ("01/02/2020", "J", "FINAL ORDER-D1   50.00"),
        ("02/03/2020", "JE", "JUDGMENT AWARDED JUDGMENT A/G D1.D2"),
        ("03/03/2020", "J", "ORDER-P1   75.00"),
        ("03/04/2020", "J", "JUDGMENT AWARDED PER ORDER"),
        ("", "J", "ORDER-D1 5.00"),
        ("01/01/2020", "EX", "EXECUTION-D1"),
        ("04/01/2020", "EX", "EXECUTION OF P1 FOR D1 (BANK)-D2"),
    ])  # fmt: skip
    assert [(j.entered.month, j.amount, j.debtors) for j in docket.judgments] == [
        (1, Decimal("1000.00"), ["D1", "D2", "D3"]), (1, Decimal("50.00"), ["D1"]),
        (2, None, ["D1", "D2"]), (3, Decimal("75.00"), ["P1"])]  # fmt: skip
    assert [(j.entered, e) for j, e, _ in docket.events] == [
        (date(2020, 2, 3), "execution_issued")]  # fmt: skip
    assert docket.issues == {"judgment_entry_unread": 1, "judgment_date_missing": 1,
                             "writ_without_judgment": 1}  # fmt: skip


def test_satisfied_taken_back_and_reopened() -> None:
    owed = ("01/02/2020", "J", "FINAL ORDER-D1.D2 1,000.00")
    for entry, event, issue in (
        (("SJ", "SATISFACTION OF JUDGMENT    - D1.D2"), "satisfied", None),
        (("SJ", "SATISFACTION OF JUDGMENT    - D1"), None, "judgment_satisfied_for_some"),
        (("SJ", "PARTIAL SATISFACTION OF JUDGMENT - D1.D2"), None, "judgment_satisfied_for_some"),
        (("SJ", "SATISFACTION OF JUDGMENT    - D3"), None, "satisfaction_without_judgment"),
        (("JAR", "JUDGMENT AWARDED     -1,000.00"), "vacated", None),
        (("JAR", "JUDGMENT AWARDED     -999.00"), None, "award_taken_back_unmatched"),
        (
            ("CLOSED", "CASE CLOSED - SET ASIDE  UNCONTESTED/DEFAULT"),
            None,
            "case_reopened_after_judgment",
        ),
        (("CLOSED", "CASE CLOSED"), None, None),
    ):
        docket = read_docket([owed, ("03/04/2021", *entry)])
        assert [e for _, e, _ in docket.events] == ([event] if event else []), entry
        assert list(docket.issues) == ([issue] if issue else []), entry


@pytest.mark.parametrize(("order", "method"), [
    ("FINAL ORDER DEFAULT JUDGMENT", "default"), ("AGREED ORDER", "agreed"),
    ("FINAL ORDER GRANT P1'S MSJ AGAINST D1", "summary"), ("NON-JURY TRIAL HELD", "trial"),
    ("FINAL ORDER OF JUDGMENT", "unknown"),
])  # fmt: skip
def test_entry_method_comes_from_the_same_days_orders(order: str, method: str) -> None:
    (j,) = read_docket([("01/02/2020", "FO", order), ("01/02/2020", "J", "X-D1 5.00"),
                        ("01/01/2020", "M", "MOTION FOR DEFAULT JUDGMENT")]).judgments  # fmt: skip
    assert j.entry_method == method


def test_normalize_names_the_debtor_by_the_clerks_number() -> None:
    adapter = _adapter(FakeSite([]))
    rows = list(adapter.normalize(_fetch(FakeSite([("24C1", DAY, DEBT, JUDGED)]))))
    uid = "tn.davidson.circuit:24C1:J20240603-1234567"
    (j,), (detail,) = _of(rows, "judgment"), _of(rows, "judgment_detail")
    assert (j["judgment_uid"], j["principal"]) == (uid, Decimal("12345.67"))
    assert (detail["entry_method"], detail["court_level"]) == ("default", "circuit")
    assert j["judgment_type"] == "default"
    names = {p["party_id"]: p["raw_name"] for p in _of(rows, "party")}
    (obligor,), (holder,) = _of(rows, "judgment_obligor"), _of(rows, "claim_holder")
    assert names[obligor["party_id"]] == "ROE, RICHARD"
    assert names[holder["holder_party_id"]] == "ACME FUNDING LLC"
    (event,) = _of(rows, "judgment_event")
    assert (event["event"], event["event_date"]) == ("execution_issued", date(2024, 9, 3))
    assert not _of(rows, "judgment_lien_filing") and not _of(rows, "data_issue")


def test_a_debtor_the_case_does_not_list_is_reported() -> None:
    page = _case_page("24C1", [("06/03/2024", "J", "ORDER-D4 10.00")], ["A CO"], ["B"])
    rows = list(_adapter(FakeSite([])).normalize(_fetch(FakeSite([("24C1", DAY, DEBT, page)]))))
    assert not _of(rows, "judgment")
    assert [r["issue_code"] for r in _of(rows, "data_issue")] == ["judgment_party_not_listed"]


def test_recorded_fixture_normalizes_and_names_nobody() -> None:
    paths = sorted(FIXTURES.glob("*.json"))
    assert paths
    for path in paths:
        data = json.loads(path.read_bytes())
        for c in data["cases"]:
            assert all(n.startswith("TESTOWNER") for n in c["plaintiffs"] + c["defendants"])
            for _, code, t in c["entries"]:
                assert code in ("J", "JAR") or not re.search(r"\b(?!SATISFACTION\b)[A-Z]{10,}\b", t)
        fetched = Fetched(SOURCE_ID, "fixture", AT, 200, path.read_bytes(), "application/json")
        rows = list(_adapter(FakeSite([])).normalize(fetched))
        assert _of(rows, "judgment") and _of(rows, "judgment_obligor")
