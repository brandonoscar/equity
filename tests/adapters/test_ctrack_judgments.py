"""Washington County (PA) on C-Track's judgment index. Offline: a fake portal answers the index,
the week's cases, and one case's entries, parties and docket."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.ctrack_judgments import (
    CTrackJudgments,
    address,
    all_ctrack_judgment_adapters,
    end_of,
    load_config,
    local_day,
)
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.config import CONFIG_DIR, source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
SID = "pa.washington.civil_judgments"
CONFIG = CONFIG_DIR / "courts_state" / f"{SID}.yaml"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / SID
API = "https://portal-api.ctrack.washingtoncourts.us/"
WEEK = "2024-03-03"
LIEN = "Civil NR - Municipal Lien - Municipal Lien: Other/Sci Fa (041/064)"
SUIT = "Civil - Contract - Debt Collection: Credit Card (008)"


def _who(*names: str) -> list[dict[str, Any]]:
    return [{"partyActorInstance": {"displayName": "x", "sortName": n}} for n in names]


def _entry(case: str, day: str, kind: str, amount: float | None = None, status: str = "Active",
           debtors: tuple[str, ...] = ("DOE, JANE",),
           creditor: str = "ACME FUNDING LLC") -> dict[str, Any]:  # fmt: skip
    j: dict[str, Any] = {
        "judgmentDate": f"{day}T05:00:00.000+00:00", "judgmentType": kind,
        "judgmentStatus": status, "forParties": _who(creditor), "againstParties": _who(*debtors),
        "caseHeader": {"caseInstanceUUID": f"id-{case}", "caseNumber": case},
    }  # fmt: skip
    if amount is not None:
        j["judgmentAmount"] = amount
    return j


AMT, DEF = "Amount (AMT)", "Default Judgment (DEF)"


class FakePortal:
    """The API's answers for a set of cases: number -> (classification, filed day, closed)."""

    def __init__(
        self,
        cases: Mapping[str, tuple[str, str, bool]],
        entries: list[dict[str, Any]],
        dockets: Mapping[str, list[tuple[str, str, str]]] | None = None,
    ) -> None:
        self.cases, self.entries, self.dockets = cases, entries, dockets or {}
        self.asked: list[str] = []
        self.page_size = 500

    def _case(self, number: str) -> dict[str, Any]:
        kind, filed, closed = self.cases[number]
        return {"caseHeader": {
            "caseInstanceUUID": f"id-{number}", "caseNumber": number, "caseClassification": kind,
            "closedFlag": closed, "filedDate": f"{filed}T15:00:00.000+00:00"}}  # fmt: skip

    def _rows(self, path: str, q: Mapping[str, str]) -> list[dict[str, Any]] | dict[str, Any]:
        def within(day: str, field: str) -> bool:
            return q[f"{field}From"][:10] <= day[:10] <= q[f"{field}To"][:10]

        if path == "courts/cms/judgments":
            return [e for e in self.entries if within(e["judgmentDate"], "judgmentDate")]
        if path == "courts/cms/cases":
            return [self._case(n) for n, c in self.cases.items()
                    if within(c[1], "caseHeader.filedDate")]  # fmt: skip
        number, _, part = path.split("/cms/cases/id-")[1].partition("/")
        if not part:
            return self._case(number)
        if part == "judgments":
            return [e for e in self.entries if e["caseHeader"]["caseNumber"] == number]
        if part == "docketentries":
            return [{"docketEntryType": a, "docketEntrySubType": b, "docketEntryDescription": "PII",
                     "filedDate": f"{d}T15:00:00.000+00:00"}
                    for d, a, b in self.dockets.get(number, [])]  # fmt: skip
        assert part == "parties"
        return [
            {"partyHeader": {"partySubType": "Defendant", **_who("DOE, JANE")[0]},
             "address": {"formattedAddress": "12 Elm Street\nWashington PA 15301"}},
            {"partyHeader": {"partySubType": "Plaintiff", **_who("ACME FUNDING LLC")[0]}},
            {"partyHeader": {"partySubType": "Defendant", **_who("HIDDEN, H")[0]},
             "nonPublicFlag": True},
        ]  # fmt: skip

    def get(self, url: str, headers: Mapping[str, str],
            timeout_s: float) -> tuple[int, bytes, str]:  # fmt: skip
        if url.endswith("/robots.txt"):
            return 404, b"", ""
        path, _, query = url.removeprefix(API).partition("?")
        self.asked.append(path)
        q = dict(urllib.parse.parse_qsl(query))
        rows = self._rows(path, q)
        if isinstance(rows, dict):
            return 200, json.dumps(rows).encode(), "application/json"
        n, at = self.page_size, int(q["page"])
        body = {"_embedded": {"results": rows[at * n : (at + 1) * n]},
                "page": {"totalElements": len(rows), "totalPages": -(-len(rows) // n)}}  # fmt: skip
        return 200, json.dumps(body).encode(), "application/json"


def _adapter(portal: FakePortal) -> CTrackJudgments:
    client = PoliteClient(min_interval_s=0.0, transport=portal.get, retries=0, now=lambda: AT,
                          sleep=lambda s: None)  # fmt: skip
    cls = by_source_id(SID)
    assert issubclass(cls, CTrackJudgments)
    return cls(client)


def _load(portal: FakePortal, **params: str) -> tuple[dict[str, Any], list[NormalizedRow]]:
    a = _adapter(portal)
    fetched = a.fetch(FetchRequest({"week": WEEK, **params}))
    return json.loads(fetched.content), list(a.normalize(fetched))


def _table(rows: list[NormalizedRow], name: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == name]


def _issues(rows: list[NormalizedRow]) -> list[str]:
    return sorted(r["issue_code"] for r in _table(rows, "data_issue"))


def _events(rows: list[NormalizedRow]) -> list[tuple[str, str]]:
    return sorted((r["event"], str(r["event_date"])) for r in _table(rows, "judgment_event"))


def test_registered_with_rate_and_debt_kind() -> None:
    assert [a.source_id for a in all_ctrack_judgment_adapters()] == [SID]
    assert float(source_params(SID)["min_interval_s"]) >= 1.0
    assert debt_kinds()[SID] == "court_judgment"
    row = _adapter(FakePortal({}, [])).source_row()
    assert (row["jurisdiction"], row["cost_model"]) == ("42125", "free")


@pytest.mark.parametrize(("old", "new", "message"), [
    ("platform: ctrack_judgments", "platform: other", "platform"),
    ('fips: "42125"', 'fips: "39001"', "Pennsylvania"),
    ("court_level: justice", "court_level: moon", "court_level"),
    ("filing_kind: transcript", "filing_kind: moon", "filing_kind"),
    ("  assigned: [", "  moon: [", "types are"),
    ("(DEF)\": default", "(DEF)\": moon", "entry method"),
    ('"Vacated": vacated', '"Vacated": moon', "end_statuses"),
])  # fmt: skip
def test_config_checks(tmp_path: Path, old: str, new: str, message: str) -> None:
    raw = CONFIG.read_text(encoding="utf-8")
    assert old in raw
    path = tmp_path / "x.yaml"
    path.write_text(raw.replace(old, new), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        load_config(path)


def test_partitions_are_weeks_newest_first() -> None:
    weeks = [p["week"] for p in _adapter(FakePortal({}, [])).partitions()]
    assert weeks[-1] == "2016-12-11" and weeks[0] == "2026-12-20"
    assert len(weeks) == len(set(weeks)) == 524


def test_field_helpers() -> None:
    assert local_day("2026-12-02T03:00:00.000+00:00") == date(2026, 12, 1)
    assert local_day(None) is None
    adr = address("C/O A FIRM\n12 Elm Street\nWest Newton, PA 15089-1234")
    assert adr and (adr["line1"], adr["city"], adr["zip5"]) == (
        "C O A FIRM 12 ELM STREET", "WEST NEWTON", "15089")  # fmt: skip
    assert address("") is None and address("no city line") is None
    assert end_of("Judgment | Satisfied") == "satisfied"
    assert end_of("Certificate | Certificate of Release of Federal Tax Lien") == "satisfied"
    assert end_of("Order | Judgment Vacated") == "vacated"
    assert end_of("Praecipe | Praecipe to Dissolve/Satisfy Garnishment") is None
    assert end_of("Lien | Municipal Lien") is None


def test_an_open_lien_has_its_debtors_address() -> None:
    portal = FakePortal({"CV-2024-1": (LIEN, "2024-03-05", False)},
                        [_entry("CV-2024-1", "2024-03-05", AMT, 1408.13)])  # fmt: skip
    data, rows = _load(portal)
    assert not any(p.endswith(("docketentries", "judgments")) for p in portal.asked[2:])
    (j,) = _table(rows, "judgment")
    assert j["judgment_uid"] == "pa.washington:CV-2024-1:J2024-03-05:1408.13"
    assert (j["principal"], j["judgment_type"]) == (Decimal("1408.13"), "other")
    assert j["entered_on"] == date(2024, 3, 5)
    (owed,) = _table(rows, "judgment_obligor")
    by_id = {p["party_id"]: p for p in _table(rows, "party")}
    debtor = by_id[owed["party_id"]]
    assert debtor["raw_name"] == "DOE, JANE" and debtor["address_id"]
    assert "HIDDEN" not in json.dumps(data)
    assert _events(rows) == [] and _issues(rows) == []


def test_ends_are_dated_by_the_docket() -> None:
    cases = {f"CV-2024-{n}": (LIEN, "2024-03-05", True) for n in range(1, 6)}
    portal = FakePortal(
        cases,
        [_entry("CV-2024-1", "2024-03-05", AMT, 10, "Satisfied"),
         _entry("CV-2024-2", "2024-03-05", AMT, 20, "Migrated"),
         _entry("CV-2024-3", "2024-03-05", AMT, 30, "Vacated"),
         _entry("CV-2024-4", "2024-03-05", AMT, 40, "Migrated"),
         _entry("CV-2024-5", "2024-03-05", AMT, 50, "Partially Satisfied")],
        {"CV-2024-1": [("2024-03-01", "Satisfaction", "Satisfaction"),
                       ("2025-07-08", "Praecipe", "Praecipe to Satisfy Judgment")],
         "CV-2024-2": [("2019-01-01", "Judgment", "Satisfied"),
                       ("2024-11-06", "Judgment", "Satisfied")],
         "CV-2024-3": [("2024-04-01", "Satisfaction", "Satisfaction")],
         "CV-2024-5": [("2024-05-01", "Satisfaction", "Satisfaction")]},
    )  # fmt: skip
    data, rows = _load(portal)
    assert not any(p.endswith("parties") for p in portal.asked)
    assert "PII" not in json.dumps(data)
    assert _events(rows) == [("partial_satisfaction", "2024-05-01"), ("satisfied", "2024-11-06"),
                             ("satisfied", "2025-07-08")]  # fmt: skip
    # Vacated without such a docket entry, and closed with no end on the docket.
    assert _issues(rows) == ["judgment_end_undated"] * 2


def test_debtors_of_one_judgment_with_different_ends_are_an_issue() -> None:
    portal = FakePortal(
        {"CV-2024-1": (LIEN, "2024-03-05", False)},
        [_entry("CV-2024-1", "2024-03-05", AMT, 10, "Satisfied"),
         _entry("CV-2024-1", "2024-03-05", AMT, 10, debtors=("ROE, RICHARD",))],
    )  # fmt: skip
    _, rows = _load(portal)
    assert len(_table(rows, "judgment")) == 1 and len(_table(rows, "judgment_obligor")) == 2
    assert _issues(rows) == ["judgment_ended_for_some"]


def test_steps_are_events_on_the_earlier_judgment() -> None:
    old = "CV-2023-7"
    portal = FakePortal(
        {old: (SUIT, "2023-02-01", False)},
        [_entry(old, "2023-06-01", DEF, 500), _entry(old, "2023-07-01", DEF, 900),
         _entry(old, "2024-03-04", "Writ of Execution (WEX)", 500),
         _entry(old, "2024-03-05", "Assignment of Judgment (ASM)", creditor="NEW HOLDER LLC"),
         _entry(old, "2024-03-05", "Writ of Revival (WRV)", debtors=("SOMEONE, ELSE",))],
    )  # fmt: skip
    _, rows = _load(portal)
    assert _table(rows, "judgment") == []
    assert {(r["event"], r["judgment_uid"][-6:]) for r in _table(rows, "judgment_event")} == {
        ("execution_issued", "500.00"), ("assigned", "900.00")}  # fmt: skip
    (holder,) = _table(rows, "claim_holder")
    assert (holder["via"], holder["held_from"]) == ("recorded_assignment", date(2024, 3, 5))
    (party,) = _table(rows, "party")
    assert party["raw_name"] == "NEW HOLDER LLC" and party["party_id"] == holder["holder_party_id"]
    assert _issues(rows) == ["judgment_step_without_judgment"]


def test_a_step_on_a_judgment_before_the_window_is_an_issue() -> None:
    old = "CV-2007-9"
    portal = FakePortal({old: (SUIT, "2007-02-01", False)}, [
        _entry(old, "2007-06-01", AMT, 500),
        _entry(old, "2024-03-05", "Assignment of Judgment (ASM)")])  # fmt: skip
    _, rows = _load(portal)
    assert _events(rows) == [] and _table(rows, "claim_holder") == []
    assert _issues(rows) == ["judgment_step_before_window"]


def test_the_same_amount_again_is_not_a_second_debt() -> None:
    a, b = "CV-2023-1", "CV-2023-2"
    portal = FakePortal(
        {a: (SUIT, "2023-02-01", False), b: (LIEN, "2023-02-01", False)},
        [_entry(a, "2023-06-01", AMT, 500), _entry(a, "2024-03-05", DEF, 500),
         _entry(b, "2023-02-01", AMT, 700), _entry(b, "2024-03-05", DEF, 1200)],
    )  # fmt: skip
    _, rows = _load(portal)
    (j,) = _table(rows, "judgment")
    assert j["principal"] == Decimal("1200.00")
    (d,) = _table(rows, "judgment_detail")
    assert d["entry_method"] == "default"
    assert _issues(rows) == ["case_has_earlier_judgment", "judgment_row_repeated"]


def test_what_is_left_out_and_flagged() -> None:
    day = "2024-03-05"
    portal = FakePortal(
        {"CV-1": ("Civil NR - Judgment - Criminal Cost Judgment - Adult (096)", day, False),
         "CV-2": ("Civil NR - Lien - Waiver of Liens (014/058)", day, False),
         "CV-3": ("Martian - Case", day, False)},
        [_entry("CV-1", day, AMT, 5), _entry("CV-2", day, "Waiver or No Lien Agreement (WAV)"),
         _entry("CV-3", day, "Amended Lien (ALN)", 7), _entry("CV-3", day, "Moon (MOO)")],
    )  # fmt: skip
    data, rows = _load(portal)
    assert (data["listed"], data["excluded_cases"]) == (4, 1)
    assert [c["number"] for c in data["cases"]] == ["CV-3"]
    assert _issues(rows) == ["case_category_unmapped", "judgment_amount_amended",
                             "judgment_type_unmapped"]  # fmt: skip


def test_lists_are_paged_and_limited() -> None:
    cases = {f"CV-{n}": (LIEN, "2024-03-05", False) for n in range(5)}
    portal = FakePortal(cases, [_entry(n, "2024-03-05", AMT, 9) for n in cases])
    portal.page_size = 2
    data, _ = _load(portal)
    assert portal.asked.count("courts/cms/judgments") == 3 and len(data["cases"]) == 5
    assert len(_load(portal, limit="2")[0]["cases"]) == 2


@pytest.mark.parametrize(("status", "body", "message"), [
    (404, {}, "HTTP 404"),
    (200, {"status": "FORBIDDEN", "threadIdentifier": "x"}, "error answer"),
    (200, {"hello": 1}, "no page count"),
    (200, {"page": {"totalElements": 10_000, "totalPages": 20}}, "cap"),
    (200, {"page": {"totalElements": 3, "totalPages": 1}}, "0 of 3"),
])  # fmt: skip
def test_bad_answers_stop_the_read(status: int, body: dict[str, Any], message: str) -> None:
    def answer(url: str, headers: Mapping[str, str],
               timeout_s: float) -> tuple[int, bytes, str]:  # fmt: skip
        if url.endswith("/robots.txt"):
            return 404, b"", ""
        return status, json.dumps(body).encode(), "application/json"

    portal = FakePortal({}, [])
    portal.get = answer  # type: ignore[method-assign]
    adapter = _adapter(portal)
    with pytest.raises(RuntimeError, match=message):
        adapter.fetch(FetchRequest({"week": WEEK}))
    assert adapter.health().ok is False


def test_health_counts_the_last_week() -> None:
    portal = FakePortal({}, [_entry("CV-1", "2026-12-21", AMT, 5)])
    report = _adapter(portal).health()
    assert report.ok and report.detail.startswith("1 index entries")


def test_recorded_fixture_normalizes() -> None:
    (path,) = FIXTURES.glob("*.json")
    adapter = _adapter(FakePortal({}, []))
    content = path.read_bytes()
    rows = list(adapter.normalize(Fetched(SID, "fixture", AT, 200, content, "application/json")))
    uids = [j["judgment_uid"] for j in _table(rows, "judgment")]
    assert uids and len(uids) == len(set(uids))
    assert ("satisfied", "2024-11-06") in _events(rows)
    assert all(p["raw_name"].startswith("TESTOWNER") for p in _table(rows, "party"))
