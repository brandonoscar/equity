"""Citrus County (FL) Clerk civil bulk data export. Offline."""

from __future__ import annotations

import base64
import csv
import io
import json
import re
import zipfile
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.fl.citrus_civil import (
    DOCKET_WORDS,
    CitrusCivil,
    CookieTransport,
    ExportClient,
    case_uid,
    default_client,
    event_rules,
    iso_date,
    judgment_amount,
    judgment_event_of,
    judgment_type,
    load_config,
    months,
    or_reference,
    party_address,
    party_name,
    unpack_export,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

AT = datetime(2026, 11, 23, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "fl.citrus.civil"
UCN = "092026CC000100XXXAIN"
CASE = {"UniformCaseNumber": UCN, "CaseNumber": "2026 CC 000100 A", "CourtType": "CC",
        "CourtTypeLong": "COUNTY CIVIL", "CaseType": "COUNTY CIVIL $8,001 TO $15,000",
        "FileDate": " 2026-03-02 00:00:00", "DispositionDate": " 2026-10-14 00:00:00",
        "CaseStatus": "CLOSED", "Disposition": "DISPOSED BY DEFAULT"}  # fmt: skip
PARTIES = [
    {"UniformCaseNumber": UCN, "Description": "Plaintiff", "PartyType": "PRIMARY",
     "LastName": "ACME FUNDING LLC", "ActiveAddress": "1 MAIN ST, TAMPA, FL 33602"},
    {"UniformCaseNumber": UCN, "Description": "Defendant", "PartyType": "PRIMARY",
     "LastName": "DOE", "FirstName": "ANN", "MiddleName": "B",
     "ActiveAddress": "2 OAK AVE, INVERNESS, FL 34450"},
    {"UniformCaseNumber": UCN, "Description": "Defendant", "PartyType": "AKA",
     "LastName": "DOE", "FirstName": "ANNIE"},
    {"UniformCaseNumber": UCN, "Description": "Defendant", "PartyType": "PRIMARY",
     "LastName": "DOE", "FirstName": "ANN", "MiddleName": "B"},
    {"UniformCaseNumber": UCN, "Description": "Third Party Defendant", "LastName": "ROE"},
]  # fmt: skip
DOCKETS = [
    {"UniformCaseNumber": UCN, "DocketDate": " 2026-10-14 00:00:00",
     "dockettext": "DEFAULT FINAL JUDGMENT E - RECORDED (OR.3725.1856. / 2026069564)"},
    {"UniformCaseNumber": UCN, "DocketDate": " 2026-10-14 00:00:00",
     "dockettext": "DEFAULT FINAL JUDGMENT E - RECORDED (OR.3725.1856. / 2026069564)"},
    {"UniformCaseNumber": UCN, "DocketDate": " 2026-09-01 00:00:00",
     "dockettext": "MOTION FOR DEFAULT FINAL JUDGMENT"},
    {"UniformCaseNumber": UCN, "DocketDate": " 2027-01-01 00:00:00",
     "dockettext": "FINAL JUDGMENT E - RECORDED"},
]  # fmt: skip


def _fetched(cases: list[dict[str, str]], parties: list[dict[str, str]],
             dockets: list[dict[str, str]]) -> Fetched:  # fmt: skip
    body = canonical_json({"from": "2026-10-01", "to": "2026-10-31", "cases": cases,
                           "parties": parties, "dockets": dockets})  # fmt: skip
    return Fetched(CitrusCivil.source_id, "https://x.test/x", AT, 200, body, "")


def _norm(f: Fetched) -> list[tuple[str, dict[str, Any]]]:
    return [(r.table, dict(r.row)) for r in CitrusCivil(client=ExportClient()).normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_helpers() -> None:
    assert iso_date(" 2026-11-16 00:00:00") == date(2026, 11, 16)
    assert iso_date("") is None and iso_date("11/16/2026") is None
    assert case_uid(" 092026cc000100xxxain ") == "fl.citrus:092026CC000100XXXAIN"
    assert party_name({"FirstName": "ANN", "MiddleName": " B ", "LastName": "DOE",
                       "SuffixName": "JR"}) == "ANN B DOE JR"  # fmt: skip
    assert party_name({"LastName": "ACME  LLC"}) == "ACME LLC"
    addr = party_address("2 OAK AVE, INVERNESS, FL 34450")
    assert addr is not None and addr["zip5"] == "34450" and addr["city"] == "INVERNESS"
    assert party_address("  ") is None
    assert or_reference("X E - RECORDED (OR.3725.1924. / 2026069580)") == (
        "OR 3725/1924 instrument 2026069580"
    )
    assert or_reference("FINAL JUDGMENT") is None
    assert list(months(date(2026, 1, 15), date(2026, 3, 9))) == [
        (date(2026, 1, 1), date(2026, 1, 31)),
        (date(2026, 2, 1), date(2026, 2, 28)),
        (date(2026, 3, 1), date(2026, 3, 9)),
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("DEFAULT FINAL JUDGMENT E - RECORDED (OR.3725.1856. / 2026069564)", "default"),
        ("FINAL JUDGMENT E - Recorded (OR.1.2. / 3)", "other"),
        ("FINAL JUDGMENT OF FORECLOSURE E - RECORDED", "other"),
        ("CONSENT FINAL JUDGMENT E - RECORDED", "consent"),
        ("FINAL DEFICIENCY JUDGMENT E - Recorded", "deficiency"),
        ("FINAL JUDGMENT E", "other"),
        ("MOTION FOR DEFAULT FINAL JUDGMENT", None),
        ("FINAL JUDGMENT FOR POSSESSION E - RECORDED", None),
        ("FINAL JUDGMENT - EVICTION E - RECORDED", None),
        ("SATISFACTION OF FINAL JUDGMENT", None),
        ("MOTION NOTICE AND JUDGMENT OF DISMISSAL E - Recorded", None),
        ("RETURNED MAIL- FINAL JUDGMENT 9/15/15", None),
        ("JUDGE THOMAS, AMBER: ASSIGNED", None),
        ("FINAL JUDGMENT", None),
    ],
)
def test_judgment_type(text: str, expected: str | None) -> None:
    assert judgment_type(load_config(), text) == expected


def test_normalize_case_parties_judgments() -> None:
    out = _norm(_fetched([CASE], PARTIES, DOCKETS))
    case = _of(out, "court_case")[0]
    uid = "fl.citrus:" + UCN
    assert case["case_uid"] == uid and case["court_id"] == "fl.5th_circuit.citrus.civil"
    assert case["filed_on"] == date(2026, 3, 2) and case["closed_on"] == date(2026, 10, 14)
    assert case["status"] == "CLOSED - DISPOSED BY DEFAULT"
    assert case["nature_of_suit"] == "COUNTY CIVIL $8,001 TO $15,000"
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = sorted((names[c["party_id"]], c["role"]) for c in _of(out, "case_party"))
    assert roles == [("ACME FUNDING LLC", "plaintiff"), ("ANN B DOE", "defendant"),
                     ("ANNIE DOE", "defendant"), ("ROE", "other")]  # fmt: skip
    debtor = next(p for p in _of(out, "party") if p["raw_name"] == "ANN B DOE")
    addr = {a["address_id"]: a for a in _of(out, "address")}[debtor["address_id"]]
    assert addr["zip5"] == "34450"
    # One judgment: the repeated docket line collapses; the motion and the future-dated
    # line do not count, and the default disposition adds nothing when the docket has one.
    (j,) = _of(out, "judgment")
    assert j["entered_on"] == date(2026, 10, 14) and j["judgment_type"] == "default"
    assert j["principal"] is None and j["judgment_uid"].startswith(uid + ":2026-10-14:default:")
    assert len(_of(out, "docket_entry")) == 2
    # The judgment entry prints its Official Records reference: a recorded filing in the
    # county's land records (the kind is a config setting).
    (f,) = _of(out, "judgment_lien_filing")
    assert (f["judgment_uid"], f["county_fips"], f["venue"], f["filing_kind"], f["filed_on"],
            f["index_reference"]) == (j["judgment_uid"], "12017", "land_records",
                                      "certified_copy", date(2026, 10, 14),
                                      "OR 3725/1856 instrument 2026069564")  # fmt: skip


@pytest.mark.parametrize(
    ("text", "event", "clock"),
    [
        ("SATISFACTION OF JUDGMENT", "satisfied", None),
        ("SATISFACTION OF DEFAULT FINAL JUDGMENT", "satisfied", None),
        ("COPY OF RECORDED SATISFACTION OF FINAL JUDGMENT", "satisfied", None),
        ("SATISFACTION OF JUDGMENT E - RECORDED (OR.3725.1856. / 2026069564)", "satisfied", None),
        ("NOTICE OF FILING SATISFACTION OF JUDGMENT", "satisfied", None),
        ("SATISFACTION OF JUDGMENT AS TO TESTOWNER TESTOWNER ONLY", "partial_satisfaction", None),
        ("PARTIAL SATISFACTION OF FINAL SUMMARY JUDGMENT", "partial_satisfaction", None),
        ("ASSIGNMENT OF JUDGMENT", "assigned", None),
        ("ASSIGNMENT OF JUDGMENT AND BID", "assigned", None),
        ("AFFIDAVIT AND ASSIGNMENT OF JUDGMENT", "assigned", None),
        ("NOTICE OF ASSIGNMENT JUDGMENT AND CREDIT BID", "assigned", None),
        ("ORDER VACATING DEFAULT FINAL JUDGMENT E - RECORDED (OR.1.2. / 3)", "vacated", None),
        ("ORDER TO VACATE AND SET ASIDE DEFAULT FINAL JUDGMENT", "vacated", None),
        ("ORDER GRANTING PLAINTIFFS MOTION TO VACATE FINAL JUDGMENT", "vacated", None),
        ("ORDER GRANTING MOTION TO RENEW FINAL JUDGMENT", "renewed", "renewal_granted"),
        ("RENEWAL JUDGMENT", "renewed", "renewal_granted"),
        ("ORDER OF REVIVAL OF JUDGMENT", "revived", "revived"),
        ("COMPLAINT TO RENEW FINAL JUDGMENT", None, "renewal_motion_filed"),
        ("MOTION TO REVIVE JUDGMENT", None, "revival_motion_filed"),
        # Left unmapped: the garnishee's judgment, motions, orders that do not grant, bids.
        ("SATISFACTION OF FINAL JUDGMENT OF GARNISHMENT", None, None),
        ("SATISFACTION OF WRIT OF EXECUTION", None, None),
        ("ORDER VACATING FINAL JUDGMENT OF GARNISHMENT", None, None),
        ("MOTION TO VACATE FINAL JUDGMENT", None, None),
        ("ORDER DENYING MOTION TO VACATE FINAL JUDGMENT", None, None),
        ("ORDER ON PLAINTIFFS MOTION TO VACATE DISMISSAL", None, None),
        ("ORDER VACATING AND SETTING ASIDE ORDER OF DISMISSAL", None, None),
        ("ASSIGNMENT OF BID", None, None),
        ("PLAINTIFFS MOTION TO COMPEL SATISFACTION OF JUDGMENT", None, None),
        ("PLAINTIFF'S ATTORNEY: DOE, ANN ESQ ASSIGNED", None, None),
        ("RENEWED MOTION FOR SUMMARY FINAL JUDGMENT OF FORECLOSURE", None, None),
        ("ORDER GRANTING RENEWED MOTION FOR SUMMARY JUDGMENT", None, None),
        ("FINAL JUDGMENT E - RECORDED", None, None),
    ],
)
def test_judgment_event_rules(text: str, event: str | None, clock: str | None) -> None:
    rule = judgment_event_of(load_config(), text)
    got = (None, None) if rule is None else (rule.event, rule.clock)
    assert got == (event, clock)
    # An event entry is never read as a new judgment.
    if rule is not None:
        assert judgment_type(load_config(), text + " E - RECORDED") is None


def test_event_rules_reject_unknown_vocabulary() -> None:
    with pytest.raises(ValueError, match="bad judgment_events rule"):
        event_rules([{"pattern": "X", "event": "paid"}])
    with pytest.raises(ValueError, match="bad judgment_events rule"):
        event_rules([{"pattern": "X", "clock": "renewed"}])
    with pytest.raises(ValueError, match="bad judgment_events rule"):
        event_rules([{"pattern": "X"}])


def _docket(day: str, text: str, ucn: str = UCN) -> dict[str, str]:
    return {"UniformCaseNumber": ucn, "DocketDate": f" {day} 00:00:00", "dockettext": text}


def test_events_attach_to_the_cases_only_judgment() -> None:
    dockets = [
        _docket("2016-06-02", "DEFAULT FINAL JUDGMENT E - RECORDED (OR.2762.1064. / 2016025858)"),
        _docket("2018-01-11", "ASSIGNMENT OF JUDGMENT"),
        _docket("2019-03-04", "ORDER GRANTING MOTION TO RENEW FINAL JUDGMENT"),
        _docket("2021-02-02", "SATISFACTION OF JUDGMENT"),
        _docket("2021-02-02", "SATISFACTION OF JUDGMENT"),  # repeated line: one event
        _docket("2021-03-01", "SATISFACTION OF FINAL JUDGMENT OF GARNISHMENT"),
    ]
    out = _norm(_fetched([CASE], PARTIES, dockets))
    (j,) = _of(out, "judgment")
    events = sorted((e["event"], e["event_date"], e["judgment_uid"])
                    for e in _of(out, "judgment_event"))  # fmt: skip
    assert events == [("assigned", date(2018, 1, 11), j["judgment_uid"]),
                      ("renewed", date(2019, 3, 4), j["judgment_uid"]),
                      ("satisfied", date(2021, 2, 2), j["judgment_uid"])]  # fmt: skip
    (clock,) = _of(out, "clock_event")
    assert (clock["event"], clock["event_date"]) == ("renewal_granted", date(2019, 3, 4))
    assert clock["judgment_uid"] == j["judgment_uid"] and not _of(out, "data_issue")


def test_events_with_no_single_judgment_are_not_guessed() -> None:
    # Two judgments before the satisfaction: which one it satisfies is not stated. A vacatur
    # in a case with no judgment has nothing to attach to. Each case lists its entries in one
    # data_issue.
    dockets = [
        _docket("2016-06-02", "DEFAULT FINAL JUDGMENT E - RECORDED (OR.1.2. / 3)"),
        _docket("2016-07-02", "FINAL DEFICIENCY JUDGMENT E - RECORDED (OR.1.3. / 4)"),
        _docket("2017-01-05", "SATISFACTION OF JUDGMENT"),
        _docket("2016-01-05", "ORDER VACATING DEFAULT FINAL JUDGMENT", "X9"),
    ]
    other = {**CASE, "UniformCaseNumber": "X9", "Disposition": "DISPOSED BY JUDGE"}
    out = _norm(_fetched([CASE, other], [], dockets))
    assert len(_of(out, "judgment")) == 2 and not _of(out, "judgment_event")
    issues = {i["detail"]["case_uid"]: i for i in _of(out, "data_issue")}
    assert set(issues) == {"fl.citrus:" + UCN, "fl.citrus:X9"}
    (entry,) = issues["fl.citrus:" + UCN]["detail"]["entries"]
    assert entry == {"date": "2017-01-05", "text": "SATISFACTION OF JUDGMENT",
                     "judgments_before": "2"}  # fmt: skip
    assert issues["fl.citrus:X9"]["issue_code"] == "judgment_event_unattached"


def test_events_fixture_counts() -> None:
    """The recorded sample of real dockets (2012, 2018 and 2024 dispositions, scrubbed)."""
    path = FIX / "from-2012-01-01_picked-judgment-events_to-2024-12-31.json"
    f = Fetched(CitrusCivil.source_id, path.as_uri(), datetime(2025, 12, 31, tzinfo=UTC), 200,
                path.read_bytes(), "application/json")  # fmt: skip
    out = _norm(f)
    assert Counter(e["event"] for e in _of(out, "judgment_event")) == {
        "satisfied": 5, "assigned": 3, "vacated": 2, "partial_satisfaction": 1}  # fmt: skip
    assert len(_of(out, "judgment")) == 10 and not _of(out, "clock_event")
    (issue,) = _of(out, "data_issue")
    assert issue["detail"]["entries"][0]["judgments_before"] == "0"


def test_disposition_fallback_and_open_cases() -> None:
    open_case = {**CASE, "UniformCaseNumber": "X1", "CaseStatus": "REOP",
                 "FileDate": " 2027-02-01 00:00:00"}  # fmt: skip
    judge = {**CASE, "UniformCaseNumber": "X2", "Disposition": "DISPOSED BY JUDGE"}
    out = _norm(_fetched([CASE, open_case, judge, {"CaseNumber": "no ucn"}], [], []))
    by_case = {j["case_uid"]: j for j in _of(out, "judgment")}
    assert set(by_case) == {"fl.citrus:" + UCN, "fl.citrus:X1"}
    assert by_case["fl.citrus:" + UCN]["judgment_uid"].endswith(":default:disposition")
    cases = {c["case_uid"]: c for c in _of(out, "court_case")}
    assert cases["fl.citrus:X1"]["closed_on"] is None and cases["fl.citrus:X1"]["filed_on"] is None
    # A disposition before the file date is not a closing date.
    early = {**CASE, "UniformCaseNumber": "X3", "FileDate": " 2026-11-01 00:00:00"}
    (c,) = _of(_norm(_fetched([early], [], [])), "court_case")
    assert c["closed_on"] is None and c["filed_on"] == date(2026, 11, 1)


def _csv(rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO()
    fields = sorted({k for r in rows for k in r})
    w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\r\n")
    w.writeheader()
    w.writerows(rows)
    return ("﻿" + buf.getvalue()).encode()


def _zip(dob: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("export_Case.csv", _csv([CASE]))
        party_rows = [{**p, "DOB": "1990-01-01", "Race": "W", "DLNo": "D123"} if dob else p
                      for p in PARTIES]  # fmt: skip
        party_rows.append({"UniformCaseNumber": UCN, "Description": "Attorney",
                           "LastName": "LAWYER", "BarNumber": "1"})  # fmt: skip
        z.writestr("export_Party.csv", _csv(party_rows))
        z.writestr("export_Docket.csv", _csv([*DOCKETS, *({"UniformCaseNumber": UCN,
                   "DocketDate": " 2026-01-01 00:00:00", "dockettext": x}
                   for x in ("NOTICE OF HEARING", "ANSWER"))]))  # fmt: skip
    return buf.getvalue()


def test_unpack_drops_sensitive_columns_attorneys_and_other_docket_rows() -> None:
    data = unpack_export(_zip(), load_config().docket_keep)
    assert len(data["cases"]) == 1 and data["cases"][0]["FileDate"] == "2026-03-02 00:00:00"
    assert all(not {"DOB", "Race", "DLNo", "BarNumber"} & set(p) for p in data["parties"])
    assert all(p["Description"] != "Attorney" for p in data["parties"])
    assert len(data["parties"]) == len(PARTIES)
    texts = [d["dockettext"] for d in data["dockets"]]
    assert "NOTICE OF HEARING" not in texts  # nothing about a judgment or its service
    assert texts.count("ANSWER") == 1  # kept: the service rules read it
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").close()
    assert unpack_export(empty.getvalue(), load_config().docket_keep) == {
        "cases": [],
        "parties": [],
        "dockets": [],
    }


PAGE = ('<html><head><meta name="csrf-token" content="tok123"></head><body>'
        '<div wire:snapshot="{&quot;data&quot;:{}}" wire:id="a"></div></body></html>')  # fmt: skip


class FakeTransport:
    def __init__(self, answer: Mapping[str, Any] | None, page: str = PAGE) -> None:
        self.answer, self.page = answer, page
        self.posts: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        return 200, self.page.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        self.posts.append((url, dict(headers), json.loads(body)))
        if self.answer is None:
            return 500, b"", "text/html"
        return 200, json.dumps(self.answer).encode(), "application/json"


def _client(t: FakeTransport) -> ExportClient:
    return ExportClient(min_interval_s=0, retries=0, transport=t.get, post_transport=t.post,
                        sleep=lambda _s: None, now=lambda: AT)  # fmt: skip


def _answer(zip_bytes: bytes) -> dict[str, Any]:
    content = base64.b64encode(zip_bytes).decode()
    return {"components": [{"effects": {"download": {"name": "export.zip",
                                                     "content": content}}}]}  # fmt: skip


def test_fetch_posts_the_livewire_form_and_keeps_the_zip_tables() -> None:
    t = FakeTransport(_answer(_zip()))
    adapter = CitrusCivil(client=_client(t))
    f = adapter.fetch(FetchRequest({"from": "2026-10-01", "to": "2026-10-31", "limit": "1"}))
    url, headers, payload = t.posts[0]
    assert url == "https://apps.citrusclerk.org/BulkDataExport/livewire/update"
    assert headers["X-CSRF-TOKEN"] == "tok123" and headers["Content-Type"] == "application/json"
    comp = payload["components"][0]
    assert payload["_token"] == "tok123" and comp["snapshot"]  # noqa: S105 - test token == '{"data":{}}'
    assert comp["updates"]["form.start_date"] == "2026-10-01"
    assert comp["updates"]["form.selected_court_types"] == ["CA", "CAM", "CC", "SC"]
    assert comp["calls"][0]["method"] == "submitForm"
    data = json.loads(f.content)
    assert data["from"] == "2026-10-01" and len(data["cases"]) == 1
    assert f.request.endswith("?dispositions=2026-10-01..2026-10-31")
    assert _of(_norm(f), "judgment")
    with pytest.raises(ValueError, match="1 day to 1 year"):
        adapter.fetch(FetchRequest({"from": "2026-10-31", "to": "2026-10-01"}))


def test_fetch_errors() -> None:
    req = FetchRequest({"from": "2026-10-01", "to": "2026-10-31"})
    with pytest.raises(RuntimeError, match="HTTP 500"):
        CitrusCivil(client=_client(FakeTransport(None))).fetch(req)
    with pytest.raises(RuntimeError, match="form changed"):
        CitrusCivil(client=_client(FakeTransport(None, page="<html></html>"))).fetch(req)
    no_file = {"components": [{"effects": {"html": "<div></div>"}}]}
    with pytest.raises(RuntimeError, match="no export"):
        CitrusCivil(client=_client(FakeTransport(no_file))).fetch(req)


def test_health_and_partitions() -> None:
    good = CitrusCivil(client=_client(FakeTransport(_answer(_zip()))))
    report = good.health()
    assert report.ok and report.detail == "1 cases" and "UniformCaseNumber" in report.shape
    bad = CitrusCivil(client=_client(FakeTransport(None)))
    assert not bad.health().ok
    empty = io.BytesIO()
    zipfile.ZipFile(empty, "w").close()
    assert not CitrusCivil(client=_client(FakeTransport(_answer(empty.getvalue())))).health().ok
    parts = list(good.partitions())
    assert parts[0] == {"from": "2026-11-01", "to": "2026-11-22"}
    assert parts[-1] == {"from": "2006-01-01", "to": "2006-01-31"}


def test_cookie_transport_and_default_client(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error

    class Resp:
        status = 200
        headers: Mapping[str, str] = {"Content-Type": "text/plain"}

        def read(self) -> bytes:
            return b"ok"

        def __enter__(self) -> Resp:
            return self

        def __exit__(self, *a: object) -> None:
            return None

    seen: list[Any] = []

    class Opener:
        def open(self, req: Any, timeout: float) -> Resp:
            seen.append(req)
            if req.data == b"fail":
                raise urllib.error.HTTPError(req.full_url, 419, "x", {}, io.BytesIO(b"no"))  # type: ignore[arg-type]
            return Resp()

    monkeypatch.setattr("urllib.request.build_opener", lambda *_a: Opener())
    t = CookieTransport()
    assert t.get("https://x.test/", {"User-Agent": "u"}, 5) == (200, b"ok", "text/plain")
    assert t.post("https://x.test/", {"Content-Type": "application/json"}, b"{}", 5)[0] == 200
    assert t.post("https://x.test/", {}, b"fail", 5)[:2] == (419, b"no")
    assert seen[1].get_header("Content-type") == "application/json"
    assert isinstance(default_client(), ExportClient)


def test_fixture_is_registered_and_scrubbed() -> None:
    assert by_source_id("fl.citrus.civil") is CitrusCivil
    paths = sorted(FIX.glob("*.json"))
    assert paths
    for path in paths:
        data = json.loads(path.read_text())
        for p in data["parties"]:
            assert all(not {"DOB", "Race", "DLNo", "Gender"} & set(p) for p in data["parties"])
            for col in ("LastName", "FirstName", "MiddleName", "ActiveAddress"):
                v = p.get(col, "")
                assert not v or v.startswith("TESTOWNER") or v.endswith(" TEST ST"), col
        for d in data["dockets"]:
            for w in d["dockettext"].split():
                assert (w == "TESTOWNER" or not re.search(r"[A-Za-z]", w)
                        or re.fullmatch(r"\(OR\.[\d.]+", w)
                        or w.upper().strip(",.()/-:'") in DOCKET_WORDS), w  # fmt: skip


def test_scrub_fixture() -> None:
    text = "FINAL JUDGMENT AGAINST ANN DOE E - RECORDED (OR.1.2. / 3)"
    raw = _fetched([CASE], PARTIES, [{**DOCKETS[0], "dockettext": text}]).content
    data = json.loads(CitrusCivil.scrub_fixture(raw))
    assert data["parties"][1]["LastName"].startswith("TESTOWNER")
    assert data["parties"][1]["ActiveAddress"].endswith(" TEST ST")
    assert data["dockets"][0]["dockettext"] == (
        "FINAL JUDGMENT AGAINST TESTOWNER TESTOWNER E - RECORDED (OR.1.2. / 3)"
    )


def test_judgment_amount_comes_only_from_a_stated_judgment_amount() -> None:
    receipt = ("DEPOSIT IN MORTGAGE FORECLOSURE ACCOUNT PROPERTY REDEEMED JUDGMENT AMOUNT "
               "$147,385.87 INTEREST $2180.05 REGISTRY FEES $2,250.99 PAID")  # fmt: skip
    assert str(judgment_amount([receipt])) == "147385.87"
    assert str(judgment_amount(["JUDGMENT AMOUNT $217,708 INTEREST $5,669.91"])) == "217708"
    assert judgment_amount(["FINAL JUDGMENT E - RECORDED (OR.3174.1264. / 2021040165)"]) is None
    assert judgment_amount(["JUDGMENT AMOUNT $1.00", "JUDGMENT AMOUNT $2.00"]) is None
    assert judgment_amount(["JUDGMENT AMOUNT $74.098.03"]) is None  # misprinted: not read
    assert judgment_amount(["PAID $7,797.18", "AFFIDAVIT OF AMOUNTS DUE AND OWING"]) is None
    dockets = [*DOCKETS, {"UniformCaseNumber": UCN, "DocketDate": " 2026-10-20 00:00:00",
                          "dockettext": receipt}]  # fmt: skip
    (j,) = _of(_norm(_fetched([CASE], PARTIES, dockets)), "judgment")
    assert str(j["principal"]) == "147385.87"
    two = [
        *dockets,
        {
            "UniformCaseNumber": UCN,
            "DocketDate": " 2026-10-21 00:00:00",
            "dockettext": "FINAL JUDGMENT OF FORECLOSURE E - RECORDED (OR.1.2. / 3)",
        },
    ]
    js = _of(_norm(_fetched([CASE], PARTIES, two)), "judgment")
    assert len(js) == 2 and all(j["principal"] is None for j in js)  # which one: unknown


def test_docket_entries_after_a_judgment_are_its_clock_events() -> None:
    from equity.adapters.fl.citrus_civil import clock_event

    cfg = load_config()
    assert clock_event(cfg, "SUGGESTION OF BANKRUPTCY") == "bankruptcy_stay_began"
    assert clock_event(cfg, "Notice of Filing Bankruptcy") == "bankruptcy_stay_began"
    assert clock_event(cfg, "ORDER GRANTING RELIEF FROM AUTOMATIC STAY") == "stay_lifted"
    assert clock_event(cfg, "NOTICE OF APPEAL") == "appeal_filed"
    assert clock_event(cfg, "ORDER STAYING EXECUTION") == "enforcement_stayed"
    # A request is not an event, nor is an order that refuses one.
    assert clock_event(cfg, "MOTION FOR STAY OF EXECUTION") is None
    assert clock_event(cfg, "ORDER DENYING RELIEF FROM STAY") is None
    assert clock_event(cfg, "DEFAULT FINAL JUDGMENT E - RECORDED") is None
    dockets = [*DOCKETS,
               {"UniformCaseNumber": UCN, "DocketDate": " 2026-09-15 00:00:00",
                "dockettext": "SUGGESTION OF BANKRUPTCY"},
               {"UniformCaseNumber": UCN, "DocketDate": " 2026-10-30 00:00:00",
                "dockettext": "NOTICE OF APPEAL"},
               {"UniformCaseNumber": UCN, "DocketDate": " 2026-11-02 00:00:00",
                "dockettext": "MOTION FOR STAY OF EXECUTION"}]  # fmt: skip
    out = _norm(_fetched([CASE], PARTIES, dockets))
    (j,) = _of(out, "judgment")
    events = [(e["judgment_uid"], e["event"], e["event_date"], e["note"])
              for e in _of(out, "clock_event")]  # fmt: skip
    # The bankruptcy notice came before the judgment (a stay of the suit, not of the
    # judgment): only the appeal notice is the judgment's clock event.
    assert events == [(j["judgment_uid"], "appeal_filed", date(2026, 10, 30), "NOTICE OF APPEAL")]


def test_a_judgment_has_its_court_level_and_entry_method() -> None:
    circuit = {**CASE, "UniformCaseNumber": "X4", "CourtType": "CA"}
    other = {**CASE, "UniformCaseNumber": "X5", "CourtType": "PR"}
    out = _norm(_fetched([CASE, circuit, other], [], []))
    judgments = {j["judgment_uid"]: j["case_uid"] for j in _of(out, "judgment")}
    detail = {judgments[d["judgment_uid"]]: d for d in _of(out, "judgment_detail")}
    # the default disposition reads as a default; a court type not listed gives no row
    assert {k: (d["court_level"], d["entry_method"]) for k, d in detail.items()} == {
        "fl.citrus:" + UCN: ("county", "default"),
        "fl.citrus:X4": ("circuit", "default"),
    }
    assert len(judgments) == 3


def test_service_and_appearance_from_the_docket() -> None:
    """A one-defendant case: served on the first RETURN OF SERVICE-SERVED (posted), answered
    before the judgment; entries after the judgment do not count."""
    dockets = [_docket(" 2026-03-20 00:00:00", "RETURN OF SERVICE-UNSERVED"),
               _docket(" 2026-04-02 00:00:00", "RETURN OF SERVICE-SERVED - POSTED"),
               _docket(" 2026-05-01 00:00:00", "RETURN OF SERVICE-SERVED"),
               _docket(" 2026-05-10 00:00:00", "DEFENDANT'S ANSWER AND AFFIRMATIVE DEFENSES"),
               *DOCKETS[:2]]  # fmt: skip
    out = _norm(_fetched([CASE], PARTIES, dockets))
    [d] = _of(out, "judgment_detail")
    assert (d["service_method"], d["served_on"], d["defendant_appeared"]) == (
        "posting",
        date(2026, 4, 2),
        True,
    )
    # the same docket with two defendants: the docket does not say which one
    two = [
        *PARTIES,
        {
            "UniformCaseNumber": UCN,
            "Description": "Defendant",
            "PartyType": "PRIMARY",
            "LastName": "ROE",
            "FirstName": "TESTOWNER",
        },
    ]
    [d2] = _of(_norm(_fetched([CASE], two, dockets)), "judgment_detail")
    assert (d2["service_method"], d2["served_on"], d2["defendant_appeared"]) == (None,) * 3


@pytest.mark.parametrize(("texts", "want"), [
    ([], (None, None, None)),
    (["RETURN OF SERVICE-SERVED", "RETURN OF SERVICE-SERVED (POSTED)"], ("unknown", 1, None)),
    (["RETURN OF SERVICE-SERVED (POSTED)"], ("posting", 1, None)),
    (["PROOF OF PUBLICATION", "MOTION FOR DEFAULT/DEFAULT - ENTERED"],
     ("publication", None, False)),
    (["MOTION FOR DEFAULT/DEFAULT NOT ENTERED"], (None, None, None)),
    (["MOTION FOR DEFAULT/DEFAULT - ENTERED", "ANSWER"], (None, None, True)),
    (["PLAINTIFFS ANSWER TO COUNTERCLAIM", "ANSWER TO COUNTERCLAIM"], (None, None, None)),
    (["CERTIFICATE OF SALE/PROOF OF PUBLICATION"], (None, None, None)),
])  # fmt: skip
def test_service_rules(texts: list[str], want: tuple[Any, ...]) -> None:
    from equity.adapters.fl.citrus_civil import service_facts

    day = date(2026, 1, 1)
    rules = load_config().service
    method, served, appeared = service_facts(rules, [(day, t) for t in texts], day)
    assert (method, 1 if served == day else served, appeared) == want
    # entries dated after the judgment are not read; no rules, nothing read
    assert service_facts(rules, [(day, t) for t in texts], date(2025, 12, 31)) == (None,) * 3
    assert service_facts(None, [(day, t) for t in texts], day) == (None,) * 3


def test_every_primary_defendant_owes_a_judgment_that_runs_against_the_defendants() -> None:
    def party(desc: str, last: str, first: str = "", kind: str = "PRIMARY") -> dict[str, str]:
        return {"UniformCaseNumber": UCN, "Description": desc, "PartyType": kind,
                "LastName": last, "FirstName": first}  # fmt: skip

    parties = [party("Plaintiff", "TESTCREDIT LLC"), party("Defendant", "TESTOWNER", "ANN"),
               party("Defendant", "TESTOWNER", "BOB"), party("Respondent", "TESTOWNER CO"),
               party("Defendant", "TESTOWNER", "ANNIE", kind="AKA"),
               party("Garnishee", "TESTBANK")]  # fmt: skip
    dockets = [
        _docket("2026-06-02", "DEFAULT FINAL JUDGMENT E - RECORDED"),
        _docket("2026-08-03", "SATISFACTION OF JUDGMENT AS TO TESTOWNER ONLY"),
    ]
    out = _norm(_fetched([CASE], parties, dockets))
    (j,) = _of(out, "judgment")
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    obligors = _of(out, "judgment_obligor")
    assert sorted(names[o["party_id"]] for o in obligors) == [
        "ANN TESTOWNER",
        "BOB TESTOWNER",
        "TESTOWNER CO",
    ]  # the AKA is another name: no row
    assert {(o["judgment_uid"], o["role"], o["liability"], o["liable_amount"])
            for o in obligors} == {(j["judgment_uid"], "principal", "unknown", None)}  # fmt: skip
    # one defendant released: the judgment stands; the event names no party
    (event,) = _of(out, "judgment_event")
    assert (event["event"], event["event_date"]) == ("partial_satisfaction", date(2026, 8, 3))
    # a final judgment that does not say it awards money names no obligor
    out = _norm(_fetched([CASE], parties, [_docket("2026-06-02", "FINAL JUDGMENT E - RECORDED")]))
    assert [j["judgment_type"] for j in _of(out, "judgment")] == ["other"]
    assert _of(out, "judgment_obligor") == []


def test_vacate_and_appeal_fields_from_the_docket() -> None:
    """judgment_detail's vacate and appeal columns from entries after the case's only
    judgment; an appellate decision is also the clock event appeal_decided."""
    dockets = [*DOCKETS[:2],
               _docket("2026-10-20", "DEFENDANTS MOTION TO VACATE DEFAULT FINAL JUDGMENT"),
               _docket("2026-11-02", "ORDER DENYING DEFENDANTS MOTION TO VACATE FINAL JUDGMENT"),
               _docket("2026-11-05", "NOTICE OF APPEAL"),
               _docket("2026-11-20", "MANDATE - AFFIRMED")]  # fmt: skip
    out = _norm(_fetched([CASE], PARTIES, dockets))
    (d,) = _of(out, "judgment_detail")
    assert (d["vacate_motion_on"], d["vacate_result"], d["appeal_filed_on"],
            d["appeal_result"]) == (date(2026, 10, 20), "denied", date(2026, 11, 5),
                                    "affirmed")  # fmt: skip
    clocks = sorted((c["event"], c["event_date"]) for c in _of(out, "clock_event"))
    assert clocks == [("appeal_decided", date(2026, 11, 20)),
                      ("appeal_filed", date(2026, 11, 5))]  # fmt: skip
    # no vacate or appeal entry: the columns stay NULL (never 'pending')
    (d0,) = _of(_norm(_fetched([CASE], PARTIES, DOCKETS[:2])), "judgment_detail")
    assert (d0["vacate_motion_on"], d0["vacate_result"], d0["appeal_filed_on"],
            d0["appeal_result"]) == (None,) * 4  # fmt: skip


def test_a_writ_of_execution_issued_is_a_judgment_event() -> None:
    dockets = [*DOCKETS[:2],
               _docket("2026-11-02", "WRIT OF EXECUTION ISSUED"),
               _docket("2026-11-03", "ALIAS WRIT OF EXECUTION"),  # issue not printed
               _docket("2026-12-01", "WRIT OF EXECUTION RETURNED UNSATISFIED"),
               _docket("2026-11-04", "WRIT OF EXECUTION ISSUED", "X9")]  # fmt: skip
    other = {**CASE, "UniformCaseNumber": "X9", "Disposition": "DISPOSED BY JUDGE"}
    out = _norm(_fetched([CASE, other], PARTIES, dockets))
    (j,) = _of(out, "judgment")
    events = [(e["judgment_uid"], e["event"], e["event_date"]) for e in _of(out, "judgment_event")]
    assert events == [(j["judgment_uid"], "execution_issued", date(2026, 11, 2))]
    # the case with no judgment: nothing guessed, the entry is listed in a data_issue
    (issue,) = _of(out, "data_issue")
    assert issue["detail"]["case_uid"] == "fl.citrus:X9"
    assert issue["detail"]["entries"][0]["text"] == "WRIT OF EXECUTION ISSUED"


def test_new_docket_words_survive_the_fixture_scrub() -> None:
    for word in ("ISSUED", "RETURNED", "UNSATISFIED", "NULLA", "BONA", "GARNISHEE", "MANDATE",
                 "AFFIRMED", "REVERSED", "DISSOLVING"):  # fmt: skip
        assert word in DOCKET_WORDS
    assert load_config().docket_keep.search("SHERIFF'S RETURN - NULLA BONA")
    assert load_config().docket_keep.search("MANDATE")
