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
    address_row,
    all_countysuite_adapters,
    config_paths,
    contact_address,
    day_of,
    debtor_addresses,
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


def _placed_contact(cid: int, name: str, street: str, zip_code: str,
             private: bool = False) -> dict[str, Any]:  # fmt: skip
    """A case contact as the judgments call prints it, identity fields and all."""
    return {
        "ContactId": cid, "IsPrivate": private,
        "Contact": {
            "ContactId": cid, "LastNameFirstFullName": name, "FullName": name,
            "SocialSecurityNumber": "000-00-0000", "DateOfBirth": "1970-01-01T00:00:00",
            "Mobile": "555-0100", "Email": "x@example.invalid",
            "ContactAddresses": [
                {"ContactAddressId": 9, "IsMailing": False, "IsPrimary": False, "IsPrivate": False,
                 "EndDate": "2020-01-01T00:00:00", "Sequence": 1,
                 "Address": {"Address1": "OLD PLACE", "City": "GONE", "State": "PA",
                             "PostalCode": "17000"}},
                {"ContactAddressId": 10, "IsMailing": True, "IsPrimary": True, "IsPrivate": False,
                 "EndDate": None, "Sequence": 2,
                 "Address": {"Address1": street, "Address2": "APT 2", "City": "LANCASTER",
                             "State": "pa", "PostalCode": zip_code, "Phone": "555-0101",
                             "Notes": "call first"}},
            ],
        },
    }  # fmt: skip


class FakePortal:
    def __init__(self, items: list[dict[str, Any]], status: int = 200,
                 batch_status: int = 200) -> None:  # fmt: skip
        self.items, self.status, self.batch_status = items, status, batch_status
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

    def case_judgments(self, case_ids: list[int]) -> bytes:
        """The search page's own call: each case's judgment records, contacts and all."""
        out = []
        for it in self.items:
            if it["CaseId"] not in case_ids:
                continue
            for j in it["Judgments"]:
                out.append({
                    "CaseId": it["CaseId"], "CaseJudgmentId": j["CaseJudgmentId"],
                    "FilingDate": "2026-12-09T10:00:00.0000000", "Amount": 1234.5,
                    "DispositionCategoryName": "S - Satisfied",
                    "DispositionDate": "2026-12-12T09:00:00.0000000", "Notes": "",
                    "DebtorContact": _placed_contact(2, "DOE, JANE", "12 TEST RD", "17601-1234"),
                    "CreditorContact": _placed_contact(
                        1, "ACME FUNDING LLC", "1 CREDITOR WAY", "10001"),
                    "Participants": [
                        {"Role": "DEBTOR", "CaseContact": _placed_contact(
                            2, "DOE, JANE", "12 TEST RD", "17601-1234")},
                        {"Role": "DEBTOR", "CaseContact": _placed_contact(
                            3, "HIDDEN, PERSON", "9 SECRET LN", "17602", private=True)},
                        {"Role": "CREDITOR", "CaseContact": _placed_contact(
                            1, "ACME FUNDING LLC", "1 CREDITOR WAY", "10001")},
                    ],
                })  # fmt: skip
        return json.dumps({"CaseJudgments": out}).encode()

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        payload = json.loads(body)
        self.posts.append(payload)
        if self.status != 200:
            return self.status, b"<html>error</html>", "text/html"
        if url.endswith("api/Case/Judgments"):
            if self.batch_status != 200:
                return self.batch_status, b"<html>not found</html>", "text/html"
            return 200, self.case_judgments(payload["CaseIds"]), "application/json"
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
    # One call reads both kept cases' judgments; only the civil case's record is kept, and only
    # four fields of it.
    assert portal.gets == [] and portal.posts[-1] == {"CaseIds": [10, 11]}
    assert list(data["judgment_records"]) == ["101"]
    assert set(data["judgment_records"]["101"]) == {
        "FilingDate",
        "Amount",
        "DispositionCategoryName",
        "DispositionDate",
    }
    # Each case keeps its debtor's current, public address and nothing else of the contact.
    assert data["cases"][0]["DebtorAddresses"] == [
        {"ContactId": 2, "Name": "DOE, JANE", "Address1": "12 TEST RD", "Address2": "APT 2",
         "City": "LANCASTER", "State": "pa", "PostalCode": "17601-1234"},
    ]  # fmt: skip
    for gone in (b"CREDITOR WAY", b"SECRET LN", b"OLD PLACE", b"000-00-0000", b"1970-01-01",
                 b"555-01", b"example.invalid", b"call first"):  # fmt: skip
        assert gone not in f.content
    assert f.request.endswith("api/v2/Case/Search?day=2026-12-01")


def test_a_site_without_the_judgments_call_is_read_one_judgment_at_a_time() -> None:
    items = [
        _item(10, "CI-26-1", "JUDGMENT - MDJ", [_v2(100, 6913.92)]),
        _item(11, "CI-26-2", "CIVIL: CONTRACT", [_v2(101, 2000.0)]),
    ]
    portal = FakePortal(items, batch_status=404)
    adapter = _adapter(portal)
    data = json.loads(adapter.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert portal.gets == [adapter.config.base_url + "api/Case/11/Judgment/101"]
    assert data["judgment_records"]["101"]["FilingDate"] == "2026-12-09T10:00:00.0000000"
    assert all("DebtorAddresses" not in c for c in data["cases"])
    with pytest.raises(RuntimeError, match="HTTP 500 reading judgments"):
        _adapter(FakePortal(items, batch_status=500)).fetch(FetchRequest({"day": "2026-12-01"}))


def test_a_debtor_party_gets_its_address() -> None:
    items = [
        _item(10, "CI-26-1", "JUDGMENT - MDJ", [_v2(100, 6913.92)]),
        _item(11, "CI-26-2", "CIVIL: CONTRACT", [_v2(101, 2000.0)]),
    ]
    adapter = _adapter(FakePortal(items))
    rows = _rows(adapter, adapter.fetch(FetchRequest({"day": "2026-12-01"})))
    addresses = {r["address_id"]: r for r in _of(rows, "address")}
    assert {(a["line1"], a["city"], a["state"], a["zip5"]) for a in addresses.values()} == {
        ("12 TEST RD APT 2", "LANCASTER", "PA", "17601")
    }
    parties = {(r["party_id"], r["raw_name"]): r["address_id"] for r in _of(rows, "party")}
    roles = {r["party_id"]: r["role"] for r in _of(rows, "case_party")}
    placed = {roles[pid] for (pid, _), aid in parties.items() if aid is not None}
    assert placed == {"debtor"}  # the defendant and the creditor get none
    debtors = [aid for (pid, name), aid in parties.items() if roles[pid] == "debtor"]
    assert len(debtors) == 2 and all(aid in addresses for aid in debtors)
    # The judgment's own debtor (judgment_obligor) is the party with the address.
    obligors = {r["party_id"] for r in _of(rows, "judgment_obligor")}
    assert obligors == {pid for (pid, _), aid in parties.items() if aid is not None}


def test_a_debtor_is_matched_to_its_address_by_contact_id_or_by_name() -> None:
    adapter = _adapter(FakePortal([]))
    place = {"ContactId": 7, "Name": "DOE, JANE", "Address1": "1 A ST", "Address2": None,
             "City": "YORK", "State": "PA", "PostalCode": "17401"}  # fmt: skip
    v1 = {"CaseJudgmentId": 1, "DebtorName": "JANE DOE", "DebtorContactId": 7}
    it = {"DebtorAddresses": [place]}
    assert adapter._debtor_places(it, [(v1, ["JANE DOE"], [], False, False)]) == {"JANE DOE": place}
    other = {"CaseJudgmentId": 2, "Debtors": [{"Name": "DOE, JANE"}]}
    assert adapter._debtor_places(it, [(other, ["DOE, JANE"], [], False, False)]) == {
        "DOE JANE": place
    }
    stranger = {"CaseJudgmentId": 3, "Debtors": [{"ContactId": 8, "Name": "ROE, RICHARD"}]}
    assert adapter._debtor_places(it, [(stranger, ["ROE, RICHARD"], [], False, False)]) == {}


def test_fetch_pages_and_errors() -> None:
    items = [_item(i, f"CI-26-{i}", "JUDGMENT - MDJ", [_v2(i, 1.0)]) for i in range(1, 1202)]
    portal = FakePortal(items)
    data = json.loads(_adapter(portal).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert data["pages"] == 3 and len(data["cases"]) == 1201
    assert [p["StartRow"] for p in portal.posts if "StartRow" in p] == [0, 500, 1000]
    assert [len(p["CaseIds"]) for p in portal.posts if "CaseIds" in p] == [50] * 24 + [1]
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _adapter(FakePortal([], status=500)).fetch(FetchRequest({"day": "2026-12-01"}))


class CappedPortal(FakePortal):
    """Like the York portal: Total stops at 2,000, later rows are empty, and SearchText keeps the
    cases whose number contains it."""

    def post(self, url: str, headers: Mapping[str, str], body: bytes,
             timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
        payload = json.loads(body)
        if url.endswith("api/Case/Judgments"):
            return 200, self.case_judgments(payload["CaseIds"]), "application/json"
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


def test_portal_keeps_each_debtors_address() -> None:
    rows = [_row(1, "2026-1", "Civil: Contract</br>Debt Collection: Credit Card")]
    placed = _judgment(
        1, 11, "ACME FUNDING LLC",
        DebtorContact=_placed_contact(5, "DOE, JANE", "12 TEST RD", "16801"),
        Participants=[{"Role": "DEBTOR",
                       "CaseContact": _placed_contact(5, "DOE, JANE", "12 TEST RD", "16801")},
                      {"Role": "CREDITOR", "CaseContact": _placed_contact(
                          1, "ACME FUNDING LLC", "1 CREDITOR WAY", "10001")}],
    )  # fmt: skip
    adapter = _adapter(OldPortal(rows, [placed]), "pa.centre.civil_judgments")
    f = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    assert json.loads(f.content)["cases"][0]["DebtorAddresses"][0]["Address1"] == "12 TEST RD"
    assert b"CREDITOR WAY" not in f.content and b"000-00-0000" not in f.content
    out = _rows(adapter, f)
    (address,) = _of(out, "address")
    assert (address["line1"], address["zip5"]) == ("12 TEST RD APT 2", "16801")
    debtor = [p for p in _of(out, "party") if p["address_id"] is not None]
    assert [p["raw_name"] for p in debtor] == ["DOE, JANE"]
    assert {r["party_id"] for r in _of(out, "judgment_obligor")} == {debtor[0]["party_id"]}


def test_fixture_scrub_hides_debtor_addresses() -> None:
    cls = by_source_id("pa.lancaster.civil_judgments")
    assert issubclass(cls, CountySuite)
    raw = {"cases": [{"CaseCaption": "X", "Participants": [], "Judgments": [],
                      "DebtorAddresses": [{"ContactId": 2, "Name": "DOE, JANE",
                                           "Address1": "12 REAL RD", "Address2": "APT 2",
                                           "City": "LANCASTER", "State": "PA",
                                           "PostalCode": "17601"}]}]}  # fmt: skip
    out = cls.scrub_fixture(json.dumps(raw).encode())
    assert b"REAL RD" not in out and b"DOE" not in out and b"APT 2" not in out
    assert b"TEST ST" in out and b"TESTOWNER" in out


def test_a_garnishee_or_a_contact_private_anywhere_gives_no_address() -> None:
    debtor = _placed_contact(2, "DOE, JANE", "12 TEST RD", "17601")
    bank = {**_placed_contact(8, "BIG BANK NA", "77 GARNISHEE AVE", "17601"),
            "CaseContactCategoryName": "Garnishee"}  # fmt: skip
    record = {"DebtorContact": bank, "Participants": [
        {"Role": "DEBTOR", "CaseContact": debtor},
        {"Role": "DEBTOR", "CaseContactCategoryName": "Garnishee",
         "CaseContact": _placed_contact(9, "ACME PAYROLL", "5 WORK ST", "17601")},
        {"Role": "DEBTOR", "IsPrivate": True,
         "CaseContact": _placed_contact(3, "HIDDEN, A", "1 SECRET LN", "17601")},
        "not a participant",
    ]}  # fmt: skip
    assert [e["Name"] for e in debtor_addresses(record)] == ["DOE, JANE"]
    inner = _placed_contact(4, "HIDDEN, B", "2 SECRET LN", "17601")
    inner["Contact"]["IsPrivate"] = True
    assert contact_address(inner) is None
    flagged = _placed_contact(5, "HIDDEN, C", "3 SECRET LN", "17601")
    flagged["Contact"]["ContactAddresses"][1]["Address"]["IsPrivate"] = True
    assert contact_address(flagged) is None
    odd = _placed_contact(6, "DOE, JOHN", "4 TEST RD", "17601")
    odd["Contact"]["ContactAddresses"][1]["Sequence"] = "A"
    assert contact_address(odd) is not None and contact_address(odd)["Address1"] == "4 TEST RD"


def test_address_rows_take_only_a_street_line_one_starts() -> None:
    def row(**e: Any) -> Any:
        return address_row({"Address1": None, "Address2": None, "City": "YORK", "State": "PA",
                            "PostalCode": "17401", **e})  # fmt: skip

    assert row(Address2="APT 2")["line1"] is None
    assert row(Address1="1 A ST", Address2="APT 2")["line1"] == "1 A ST APT 2"
    assert row(PostalCode="17401 1234")["zip5"] == "17401"
    assert row(PostalCode="174011234")["zip5"] == "17401"
    assert row(PostalCode="1740")["zip5"] is None
    assert row(State="pa")["state"] == "PA" and row(State="PENNSYLVANIA")["state"] is None


def test_a_contact_the_search_marks_private_keeps_no_address() -> None:
    class Unflagged(FakePortal):
        def case_judgments(self, case_ids: list[int]) -> bytes:
            data = json.loads(super().case_judgments(case_ids))
            for r in data["CaseJudgments"]:
                for x in r["Participants"]:
                    x["CaseContact"]["IsPrivate"] = False
            return json.dumps(data).encode()

    adapter = _adapter(Unflagged([_item(10, "CI-26-1", "JUDGMENT - MDJ", [_v2(100, 1.0)])]))
    f = adapter.fetch(FetchRequest({"day": "2026-12-01"}))
    # Contact 3 is private in the search answer (_item), though not in the judgments answer.
    assert b"SECRET LN" not in f.content
    assert [e["ContactId"] for e in json.loads(f.content)["cases"][0]["DebtorAddresses"]] == [2]


def test_a_judgment_the_batch_left_out_or_a_late_404_is_read_on_its_own() -> None:
    items = [_item(i, f"CI-26-{i}", "CIVIL: CONTRACT", [_v2(100 + i, 1.0)]) for i in range(60)]

    class Partial(FakePortal):
        def case_judgments(self, case_ids: list[int]) -> bytes:
            data = json.loads(super().case_judgments(case_ids))
            data["CaseJudgments"] = [r for r in data["CaseJudgments"] if r["CaseId"] != 7]
            return json.dumps(data).encode()

    portal = Partial(items)
    adapter = _adapter(portal)
    data = json.loads(adapter.fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert portal.gets == [adapter.config.base_url + "api/Case/7/Judgment/107"]
    assert data["judgment_records"]["107"]["FilingDate"] == "2026-12-09T10:00:00.0000000"

    class LateNotFound(FakePortal):
        calls = 0

        def case_judgments(self, case_ids: list[int]) -> bytes:
            return super().case_judgments(case_ids)

        def post(self, url: str, headers: Mapping[str, str], body: bytes,
                 timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
            if url.endswith("api/Case/Judgments"):
                LateNotFound.calls += 1
                if LateNotFound.calls == 2:
                    return 404, b"", "text/html"
            return super().post(url, headers, body, timeout)

    portal = LateNotFound(items)
    data = json.loads(_adapter(portal).fetch(FetchRequest({"day": "2026-12-01"})).content)
    assert len(portal.gets) == 60 and len(data["judgment_records"]) == 60
    assert all("DebtorAddresses" not in c for c in data["cases"])


def test_a_debtor_named_by_contact_id_is_not_matched_by_name() -> None:
    adapter = _adapter(FakePortal([]))
    other = {"ContactId": 9, "Name": "DOE, JOHN", "Address1": "9 OTHER ST", "Address2": None,
             "City": "YORK", "State": "PA", "PostalCode": "17401"}  # fmt: skip
    j = {"CaseJudgmentId": 1, "Debtors": [{"ContactId": 7, "Name": "DOE, JOHN"}]}
    assert adapter._debtor_places({"DebtorAddresses": [other]},
                                  [(j, ["DOE, JOHN"], [], False, False)]) == {}  # fmt: skip
