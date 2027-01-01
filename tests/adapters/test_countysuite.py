"""Pennsylvania prothonotaries on CountySuite. Offline: a fake portal answers the case search and
judgment records; the fixtures are live answers with pseudonymized names."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.countysuite import (
    PORTAL_CAP,
    CountySuite,
    CountySuitePortal,
    all_countysuite_adapters,
    config_paths,
    day_of,
    judgment_names,
    load_config,
    money,
    portal_day,
    portal_participants,
    role_of,
)
from equity.adapters.http import PoliteClient
from equity.adapters.registry import REGISTRY, by_source_id
from equity.config import CONFIG_DIR, source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 17, 12, tzinfo=UTC)
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters"
COUNTIES = {
    "pa.butler.civil_judgments": "42019", "pa.centre.civil_judgments": "42027",
    "pa.dauphin.civil_judgments": "42043", "pa.greene.civil_judgments": "42059",
    "pa.indiana.civil_judgments": "42063",
    "pa.lancaster.civil_judgments": "42071", "pa.lebanon.civil_judgments": "42075",
    "pa.lycoming.civil_judgments": "42081", "pa.york.civil_judgments": "42133",
}  # fmt: skip


def _item(case_id: int, number: str, category: str, judgments: list[dict[str, Any]],
          **extra: Any) -> dict[str, Any]:  # fmt: skip
    return {
        "CaseId": case_id, "CaseNumber": number, "CaseCaption": "A VS. B", "IsSealed": False,
        "CategoryName": category, "SubCategoryName": None,
        "EnteredDate": "2026-12-01T16:10:00.0000000", "IsOpen": True,
        "Participants": [
            {"ContactId": 1, "Name": "ACME FUNDING LLC", "Category": "Plaintiff",
             "IsPrivate": False, "IsWithdrawn": False},
            {"ContactId": 2, "Name": "DOE, JANE", "Category": "Defendant", "IsPrivate": False,
             "IsWithdrawn": False},
            {"ContactId": 3, "Name": "HIDDEN, PERSON", "Category": "Defendant", "IsPrivate": True,
             "IsWithdrawn": False},
        ],
        "Judgments": judgments, **extra,
    }  # fmt: skip


def _v2(jid: int, amount: float, creditors: bool = True, **disp: Any) -> dict[str, Any]:
    return {"CaseJudgmentId": jid, "Amount": amount, "DispositionCategoryName": None,
            "DispositionDate": None, "Debtors": [{"ContactId": 2, "Name": "DOE, JANE"}],
            "Creditors": [{"ContactId": 1, "Name": "ACME FUNDING LLC"}] if creditors else [],
            **disp}  # fmt: skip


class FakePortal:
    def __init__(self, items: list[dict[str, Any]], status: int = 200) -> None:
        self.items, self.status = items, status
        self.posts: list[dict[str, Any]] = []
        self.gets: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        self.gets.append(url)
        record = {"FilingDate": "2026-12-09T10:00:00.0000000", "Amount": 1234.5,
                  "DispositionCategoryName": "S - Satisfied",
                  "DispositionDate": "2026-12-12T09:00:00.0000000",
                  "Participants": [{"Contact": {"DateOfBirth": "1970-01-01"}}]}  # fmt: skip
        return 200, json.dumps(record).encode(), "application/json"

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        payload = json.loads(body)
        self.posts.append(payload)
        if self.status != 200:
            return self.status, b"<html>error</html>", "text/html"
        start, size = payload["StartRow"], payload["MaxRows"]
        page = self.items[start : start + size]
        answer = {"Total": len(self.items), "TotalAvailable": len(self.items), "Items": page}
        return 200, json.dumps(answer).encode(), "application/json"


def _adapter(portal: FakePortal, sid: str = "pa.lancaster.civil_judgments") -> CountySuite:
    client = PoliteClient(min_interval_s=0, retries=0, transport=portal.get,
                          post_transport=portal.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    adapter = by_source_id(sid)(client=client)
    assert isinstance(adapter, CountySuite)
    return adapter


def _rows(adapter: CountySuite, fetched: Fetched) -> list[NormalizedRow]:
    return list(adapter.normalize(fetched))


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


def test_counties_registered_with_configs_and_rates() -> None:
    ids = {cls.source_id: cls for cls in all_countysuite_adapters()}
    assert set(ids) == set(COUNTIES)
    for sid, fips in COUNTIES.items():
        assert sid in {c.source_id for c in REGISTRY}
        cfg = ids[sid].config
        assert cfg.fips == fips and cfg.first_day == date(2016, 12, 11)
        assert float(source_params(sid)["min_interval_s"]) >= 4.0
        assert debt_kinds()[sid] == "court_judgment"
        raw = yaml.safe_load(cfg.path.read_text(encoding="utf-8"))
        assert raw["terms"]["cost_model"] == "free"
    assert len(config_paths()) == len(COUNTIES)


def test_config_refuses_unknown_values(tmp_path: Path) -> None:
    src = (CONFIG_DIR / "courts_state" / "pa.butler.civil_judgments.yaml").read_text("utf-8")
    bad = tmp_path / "x.yaml"
    bad.write_text(src.replace("court_level: justice", "court_level: supreme", 1), "utf-8")
    with pytest.raises(ValueError, match="court_level"):
        load_config(bad)
    bad.write_text(src.replace('"SATISFIED": satisfied', '"SATISFIED": paid'), "utf-8")
    with pytest.raises(ValueError, match="dispositions"):
        load_config(bad)
    bad.write_text(src.replace("platform: countysuite", "platform: other"), "utf-8")
    with pytest.raises(ValueError, match="platform"):
        load_config(bad)


def test_field_helpers() -> None:
    assert day_of("2026-12-01T16:10:00.0000000") == date(2026, 12, 1)
    assert day_of(None) is None and day_of("12/01/2026") is None
    assert str(money(6913.92)) == "6913.92" and money(-1) is None and money(None) is None
    assert role_of("Appellant as Plaintiff") == "plaintiff" and role_of("Garnishee") == "other"
    v1 = {"DebtorName": "TESTOWNER, BOB E", "CreditorName": "NEWBERRY TOWNSHIP", "DebtorCount": 2,
          "CreditorCount": 1}  # fmt: skip
    assert judgment_names(v1) == (["TESTOWNER, BOB E"], ["NEWBERRY TOWNSHIP"], True)
    assert judgment_names(_v2(1, 5.0)) == (["DOE, JANE"], ["ACME FUNDING LLC"], False)


def test_partitions_run_from_first_day_to_the_lag() -> None:
    parts = list(_adapter(FakePortal([])).partitions())
    assert parts[0] == {"day": "2016-12-11"} and parts[-1] == {"day": "2026-12-14"}


def test_fetch_keeps_judgment_cases_and_reads_dates_it_needs() -> None:
    items = [
        _item(10, "CI-26-1", "JUDGMENT - MDJ", [_v2(100, 6913.92)]),
        _item(11, "CI-26-2", "CIVIL: CONTRACT", [_v2(101, 2000.0)]),
        _item(12, "CR-26-3", "CRIMINAL JUDGMENT", [_v2(102, 50.0)]),
        _item(13, "CI-26-4", "COMPLAINT IN DIVORCE", [_v2(103, 10.0)]),
        _item(14, "CI-26-5", "JUDGMENT - MDJ", [_v2(104, 10.0)], IsSealed=True),
    ]
    portal = FakePortal(items)
    f = _adapter(portal).fetch(FetchRequest({"day": "2026-12-01"}))
    assert portal.posts[0]["StartDate"] == "2026-12-01T00:00:00"
    assert portal.posts[0]["OnlyWithJudgments"] is True and portal.posts[0]["SearchText"] == ""
    data = json.loads(f.content)
    assert [c["CaseNumber"] for c in data["cases"]] == ["CI-26-1", "CI-26-2"]
    assert all(p["Name"] != "HIDDEN, PERSON" for c in data["cases"] for p in c["Participants"])
    # Only the civil case's judgment needs its own record, and only four fields are kept.
    assert portal.gets == [_adapter(portal).config.base_url + "api/Case/11/Judgment/101"]
    assert set(data["judgment_records"]["101"]) == {
        "FilingDate",
        "Amount",
        "DispositionCategoryName",
        "DispositionDate",
    }
    assert f.request.endswith("api/v2/Case/Search?day=2026-12-01")


def test_fetch_pages_and_errors() -> None:
    items = [_item(i, f"CI-26-{i}", "JUDGMENT - MDJ", [_v2(i, 1.0)]) for i in range(1, 1202)]
    portal = FakePortal(items)
    data = json.loads(_adapter(portal).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert data["pages"] == 3 and len(data["cases"]) == 1201
    assert [p["StartRow"] for p in portal.posts] == [0, 500, 1000]
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _adapter(FakePortal([], status=500)).fetch(FetchRequest({"day": "2026-12-01"}))


class CappedPortal(FakePortal):
    """Like the York portal: Total stops at 2,000, later rows are empty, and SearchText keeps the
    cases whose number contains it."""

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        payload = json.loads(body)
        self.posts.append(payload)
        hits = [i for i in self.items if payload["SearchText"] in i["CaseNumber"]][:2000]
        start, size = payload["StartRow"], payload["MaxRows"]
        answer = {"Total": len(hits), "Items": hits[start : start + size]}
        return 200, json.dumps(answer).encode(), "application/json"


def test_a_day_at_the_search_cap_is_searched_again_by_case_number() -> None:
    tax = [_item(i, f"2026-MT-{i:06d}", "JUDGMENT - MDJ", [_v2(i, 1.0)]) for i in range(4100)]
    suits = [_item(9000 + i, f"2026-SU-{i:06d}", "JUDGMENT - MDJ", [_v2(9000 + i, 1.0)])
             for i in range(3)]  # fmt: skip
    portal = CappedPortal(suits + tax)
    adapter = _adapter(portal)
    fetched = adapter.fetch(FetchRequest({"day": "2026-04-21"}))
    data = json.loads(fetched.content)
    assert len(data["cases"]) == 4103 and data["capped"] == []
    texts = [p["SearchText"] for p in portal.posts if p["StartRow"] == 0]
    # The day, then each stem seen, then one more digit where a stem is still at the cap.
    assert texts[:3] == ["", "2026-MT-", "2026-SU-"]
    assert "2026-MT-0" in texts and "2026-MT-00" in texts and "2026-MT-004" in texts
    # "2026-MT-001" holds 1,000 cases, under the cap, so it is not split again.
    assert "2026-MT-001" in texts and not any(t.startswith("2026-MT-0010") for t in texts)
    assert all(p["StartRow"] < 2000 for p in portal.posts)
    assert not [r for r in _rows(adapter, fetched) if r.table == "data_issue"
                and r.row["issue_code"] == "search_capped"]  # fmt: skip


def test_a_prefix_still_at_the_cap_is_an_issue() -> None:
    same = [_item(i, "2026-MT-1", "JUDGMENT - MDJ", [_v2(i, 1.0)]) for i in range(2001)]
    portal = CappedPortal(same)
    adapter = _adapter(portal)
    fetched = adapter.fetch(FetchRequest({"day": "2026-04-21"}))
    data = json.loads(fetched.content)
    assert data["capped"] == ["2026-MT-1"] and len(data["cases"]) == 2000
    issues = [r.row for r in _rows(adapter, fetched) if r.table == "data_issue"
              and r.row["issue_code"] == "search_capped"]  # fmt: skip
    assert issues and issues[0]["detail"]["capped"] == ["2026-MT-1"]


def test_normalize_rows_from_a_fake_day() -> None:
    items = [
        _item(10, "CI-26-1", "JUDGMENT - MDJ", [_v2(100, 6913.92)]),
        _item(11, "CI-26-2", "CIVIL: CONTRACT", [_v2(101, 2000.0, creditors=False)]),
        _item(15, "CI-26-6", "SOMETHING NEW", [_v2(105, 3.0)]),
    ]
    portal = FakePortal(items)
    adapter = _adapter(portal)
    rows = _rows(adapter, adapter.fetch(FetchRequest({"day": "2026-12-01"})))
    judgments = {r["judgment_uid"]: r for r in _of(rows, "judgment")}
    mdj = judgments["pa.lancaster:CI-26-1:J100"]
    assert mdj["entered_on"] == date(2026, 12, 1) and str(mdj["principal"]) == "6913.92"
    civil = judgments["pa.lancaster:CI-26-2:J101"]
    assert civil["entered_on"] == date(2026, 12, 9) and str(civil["principal"]) == "1234.50"
    detail = {r["judgment_uid"]: r for r in _of(rows, "judgment_detail")}
    assert detail["pa.lancaster:CI-26-1:J100"]["court_level"] == "justice"
    filings = {r["judgment_uid"]: r for r in _of(rows, "judgment_lien_filing")}
    assert filings["pa.lancaster:CI-26-1:J100"]["filing_kind"] == "transcript"
    assert filings["pa.lancaster:CI-26-1:J100"]["county_fips"] == "42071"
    events = _of(rows, "judgment_event")
    assert [(e["judgment_uid"], e["event"], e["event_date"]) for e in events] == [
        ("pa.lancaster:CI-26-2:J101", "satisfied", date(2026, 12, 12)),
        ("pa.lancaster:CI-26-6:J105", "satisfied", date(2026, 12, 12)),
    ]
    issues = {
        (r["issue_code"], json.dumps(r["detail"], sort_keys=True)) for r in _of(rows, "data_issue")
    }
    assert any(code == "judgment_creditor_from_plaintiff" for code, _ in issues)
    assert any(code == "case_category_unmapped" and "SOMETHING NEW" in d for code, d in issues)
    roles = {(r["case_uid"], r["role"]) for r in _of(rows, "case_party")}
    assert ("pa.lancaster:CI-26-2", "creditor") in roles
    assert ("pa.lancaster:CI-26-1", "debtor") in roles
    cases = {r["case_uid"]: r for r in _of(rows, "court_case")}
    assert cases["pa.lancaster:CI-26-1"]["court_id"] == "pa.lancaster.ccp"


def test_butler_ignores_docket_step_dispositions_and_flags_others() -> None:
    items = [_item(20, "2026-1", "Judgment", [_v2(200, 9.0)])]
    portal = FakePortal(items)
    adapter = _adapter(portal, "pa.butler.civil_judgments")
    f = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    data = json.loads(f.content)
    data["judgment_records"]["200"]["DispositionCategoryName"] = "JUDGMENT"
    rows = _rows(adapter, Fetched(f.source_id, f.request, AT, 200,
                                  json.dumps(data).encode(), "application/json"))  # fmt: skip
    assert not _of(rows, "judgment_event")
    assert "judgment_disposition_unmapped" not in {r["issue_code"] for r in _of(rows, "data_issue")}
    data["judgment_records"]["200"]["DispositionCategoryName"] = "Withdrawn"
    rows = _rows(adapter, Fetched(f.source_id, f.request, AT, 200,
                                  json.dumps(data).encode(), "application/json"))  # fmt: skip
    assert "judgment_disposition_unmapped" in {r["issue_code"] for r in _of(rows, "data_issue")}


@pytest.mark.parametrize(
    ("sid", "words", "event"),
    [
        ("pa.dauphin.civil_judgments", "Vacated", "vacated"),
        ("pa.dauphin.civil_judgments", "Stricken", "vacated"),
        ("pa.dauphin.civil_judgments", "Voided", "vacated"),
        # Nothing says that the judgment ended with these.
        ("pa.dauphin.civil_judgments", "Discontinued", None),
        ("pa.dauphin.civil_judgments", "Released", None),
        # A few in 27,799: left unread on purpose (the config says why).
        ("pa.butler.civil_judgments", "S - Satisfied", None),
    ],
)
def test_an_ending_in_the_countys_own_words_is_read(
    sid: str, words: str, event: str | None
) -> None:
    adapter = _adapter(FakePortal([_item(20, "2026-1", "Judgment", [_v2(200, 9.0)])]), sid)
    f = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    data = json.loads(f.content)
    data["judgment_records"]["200"] |= {"DispositionCategoryName": words,
                                        "DispositionDate": "2026-12-15T00:00:00"}  # fmt: skip
    rows = _rows(adapter, Fetched(f.source_id, f.request, AT, 200,
                                  json.dumps(data).encode(), "application/json"))  # fmt: skip
    assert [r["event"] for r in _of(rows, "judgment_event")] == ([event] if event else [])
    unread = {r["issue_code"] for r in _of(rows, "data_issue")}
    assert ("judgment_disposition_unmapped" in unread) is (event is None)


def test_a_judgment_without_a_date_is_an_issue() -> None:
    items = [_item(11, "CI-26-2", "CIVIL: CONTRACT", [_v2(101, 2000.0)])]
    adapter = _adapter(FakePortal(items))
    f = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    data = json.loads(f.content)
    data["judgment_records"]["101"] = {"error": "HTTP 500"}
    rows = _rows(adapter, Fetched(f.source_id, f.request, AT, 200,
                                  json.dumps(data).encode(), "application/json"))  # fmt: skip
    assert not _of(rows, "judgment")
    assert "judgment_date_missing" in {r["issue_code"] for r in _of(rows, "data_issue")}


def test_recorded_fixtures_normalize() -> None:
    for sid, name, n_judgments in (
        ("pa.lancaster.civil_judgments", "day-2018-03-05_limit-6.json", 6),
        ("pa.york.civil_judgments", "day-2026-11-02_limit-4.json", 5),
        ("pa.indiana.civil_judgments", "day-2025-02-10_limit-8.json", 5),
        ("pa.centre.civil_judgments", "day-2017-05-08_limit-8.json", 5),
        ("pa.centre.civil_judgments", "day-2026-11-02_limit-8.json", 8),
        ("pa.lebanon.civil_judgments", "day-2017-05-08_limit-8.json", 8),
        ("pa.lebanon.civil_judgments", "day-2026-11-02_limit-8.json", 8),
        ("pa.lycoming.civil_judgments", "day-2024-03-05_limit-8.json", 2),
    ):
        body = (FIXTURES / sid / name).read_bytes()
        adapter = by_source_id(sid)()
        assert isinstance(adapter, CountySuite)
        rows = _rows(adapter, Fetched(sid, "fixture", AT, 200, body, "application/json"))
        assert len(_of(rows, "judgment")) == n_judgments
        assert all(r["raw_name"].startswith("TESTOWNER") for r in _of(rows, "party"))


def test_health_reads_the_health_day() -> None:
    items = [_item(10, "CI-26-1", "JUDGMENT - MDJ", [_v2(100, 1.0)])]
    report = _adapter(FakePortal(items)).health()
    assert report.ok and "1 judgment cases" in report.detail
    assert not _adapter(FakePortal([], status=500)).health().ok


# -- the older civil portal (Centre, Lebanon) -----------------------------------------------
def _row(case_id: int, number: str, category: str, **extra: Any) -> dict[str, Any]:
    return {"caseId": case_id, "caseNumber": number, "caseCategoryName": category,
            "opened": "12/01/2026 04:10 PM", "status": "Open",
            "caseParticipants": "Pla: ACME FUNDING LLC,</br>Def: DOE, JANE &amp; CO",
            **extra}  # fmt: skip


def _contact(name: str, private: bool = False) -> dict[str, Any]:
    return {"IsPrivate": private,
            "Contact": {"LastNameFirstFullName": name, "SocialSecurityNumber": "SECRET",
                        "ContactAddresses": ["SECRET"]}}  # fmt: skip


def _judgment(case_id: int, jid: int, creditor: str | None, **extra: Any) -> dict[str, Any]:
    return {"CaseId": case_id, "CaseJudgmentId": jid, "Amount": 1200.5,
            "FilingDate": "2026-12-09T10:00:00", "DispositionCategoryName": "Satisfied",
            "DispositionDate": "2026-12-12T09:00:00", "Notes": "SECRET",
            "DebtorContact": _contact("DOE, JANE"),
            "CreditorContact": _contact(creditor) if creditor else None,
            "Participants": [{"Role": "DEBTOR", "CaseContact": _contact("DOE, JANE")},
                             {"Role": "DEBTOR", "CaseContact": _contact("DOE, JOHN")},
                             {"Role": "DEBTOR", "CaseContact": _contact("HIDDEN, X", True)}],
            **extra}  # fmt: skip


class OldPortal(FakePortal):
    """Answers the portal's two calls: the search, then the judgments of the cases asked."""

    def __init__(self, rows: list[dict[str, Any]], judgments: list[dict[str, Any]]) -> None:
        super().__init__(rows)
        self.judgments = judgments

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        payload = json.loads(body)
        self.posts.append(payload)
        if url.endswith("CaseSearch/Search"):
            answer = {"caseSearchDTOs": self.items}
        else:
            assert url.endswith("CivilCourt/Redirect/Case/Judgments")
            asked = [j for j in self.judgments if j["CaseId"] in payload["CaseIds"]]
            answer = {"CaseJudgments": asked}
        return 200, json.dumps(answer).encode(), "application/json"


def test_portal_field_helpers() -> None:
    assert portal_day("11/02/2026 04:10 PM") == "2026-11-02T00:00:00" and portal_day("") is None
    assert portal_participants("Pla: ACME LLC,</br>Def: DOE, JANE &amp; CO") == [
        {"Name": "ACME LLC", "Category": "Plaintiff"},
        {"Name": "DOE, JANE & CO", "Category": "Defendant"},
    ]
    assert portal_participants(None) == []


def test_portal_reads_both_answers_and_keeps_only_what_it_needs() -> None:
    rows = [
        _row(1, "2026-1", "Civil: Contract</br>Debt Collection: Credit Card"),
        _row(2, "2026-2", "Judgment: Transcript of Judgment from MDJ"),
        _row(2, "2026-2", "Judgment: Transcript of Judgment from MDJ"),
        _row(3, "2026-3", "Judgment: Probation Judgment"),
        _row(4, "2026-4", "Divorce</br>Contract"),
    ]
    found = [
        _judgment(1, 11, "ACME FUNDING LLC"),
        _judgment(2, 12, None),
        _judgment(2, 13, "B LLC"),
    ]
    portal = OldPortal(rows, found)
    adapter = _adapter(portal, "pa.centre.civil_judgments")
    assert isinstance(adapter, CountySuitePortal)
    f = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    # Probation costs and divorces are never asked for; nothing else of a contact is written.
    assert portal.posts[1] == {"CaseIds": [1, 2]}
    assert b"SECRET" not in f.content and b"HIDDEN" not in f.content
    out = _rows(adapter, f)
    judgments = {r["judgment_uid"]: r for r in _of(out, "judgment")}
    assert set(judgments) == {
        "pa.centre:2026-1:J11",
        "pa.centre:2026-2:J12",
        "pa.centre:2026-2:J13",
    }
    # A contract case's judgment has its own date; a transcript is entered when its case opens.
    assert judgments["pa.centre:2026-1:J11"]["entered_on"] == date(2026, 12, 9)
    assert judgments["pa.centre:2026-2:J12"]["entered_on"] == date(2026, 12, 1)
    assert str(judgments["pa.centre:2026-1:J11"]["principal"]) == "1200.50"
    owed = [r for r in _of(out, "judgment_obligor") if r["judgment_uid"] == "pa.centre:2026-1:J11"]
    assert len(owed) == 2
    cases = {r["case_uid"]: r for r in _of(out, "court_case")}
    assert cases["pa.centre:2026-1"]["nature_of_suit"] == "Debt Collection: Credit Card"
    issues = [r["detail"] for r in _of(out, "data_issue")
              if r["issue_code"] == "judgment_creditor_from_plaintiff"]  # fmt: skip
    assert issues == [{"judgment_uid": "pa.centre:2026-2:J12"}]


def test_portal_stops_when_a_case_has_no_judgment_and_flags_a_full_answer() -> None:
    rows = [_row(1, "2026-1", "Civil: Contract")]
    with pytest.raises(RuntimeError, match="no judgment record"):
        _adapter(OldPortal(rows, []), "pa.centre.civil_judgments").fetch(
            FetchRequest({"day": "2026-12-01"}))  # fmt: skip
    many = [_row(i, f"2026-{i}", "Judgment: Probation Judgment") for i in range(PORTAL_CAP)]
    adapter = _adapter(OldPortal(many, []), "pa.centre.civil_judgments")
    out = _rows(adapter, adapter.fetch(FetchRequest({"day": "2026-12-01"})))
    assert [r["issue_code"] for r in _of(out, "data_issue")] == ["search_capped"]


def test_portal_skips_probation_plaintiffs_and_reads_a_missing_debtor_from_the_case() -> None:
    rows = [
        _row(1, "2018-1", "Public"),
        _row(2, "2018-2", "Public", caseParticipants="Pla: X COUNTY PROBATION,</br>Def: ROE, R"),
        _row(3, "2018-3", "Civil: Tort"),
    ]
    blank = {"DebtorContact": None, "CreditorContact": None, "Participants": []}
    found = [_judgment(1, 11, None, **blank), _judgment(3, 13, None, **blank)]
    portal = OldPortal(rows, found)
    adapter = _adapter(portal, "pa.lebanon.civil_judgments")
    out = _rows(adapter, adapter.fetch(FetchRequest({"day": "2026-12-01"})))
    assert portal.posts[1] == {"CaseIds": [1, 3]}
    # The lien's defendant owes it (flagged); who owes a tort judgment is not said, so nobody does.
    assert [r["judgment_uid"] for r in _of(out, "judgment_obligor")] == ["pa.lebanon:2018-1:J11"]
    issues = [r["detail"] for r in _of(out, "data_issue")
              if r["issue_code"] == "judgment_debtor_from_defendant"]  # fmt: skip
    assert issues == [{"judgment_uid": "pa.lebanon:2018-1:J11"}]
    assert len(_of(out, "judgment")) == 2
