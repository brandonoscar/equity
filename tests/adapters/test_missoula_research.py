"""Missoula County Land Research (JSON) adapter, on synthetic answers (pseudonymized names)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from equity.adapters import day_index as di
from equity.adapters import missoula_research as mr
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import CodeSpec

DAY = date(2025, 6, 2)
AT = datetime(2026, 12, 18, 12, tzinfo=UTC)
BASE = "https://gis.test/"
CONFIG = di.DayIndexConfig(
    platform=mr.PLATFORM,
    source_id="mt.testcounty.recorder_index",
    name="Test County MT documents",
    state="MT",
    county_name="Missoula",
    county_fips="30063",
    base_url=BASE,
    first_day=date(2016, 12, 11),
    index_lag_days=14,
    skip_names=frozenset(),
    codes={"DT": CodeSpec("DEED_OF_TRUST", "borrower", "lender", None, "Deed Of Trust"),
           "FTL": CodeSpec("TAX_LIEN_FEDERAL", "creditor", "debtor", None, "Federal Tax Lien")},
    creditor_sides={"FTL": "us_government"},
    excluded=frozenset({"VBC"}),
    terms={"url": BASE, "summary": "test", "checked_on": "x", "robots_checked_on": "x",
           "cost_model": "free"},
)  # fmt: skip


def _api(number: str, code: str, grantor: str, grantee: str, **over: Any) -> dict[str, Any]:
    r = {"Grantor": grantor, "Grantee": grantee, "DateFiled": "2025-06-02",
         "DateFiledDT": "2025-06-02T00:00:00", "DocumentId": "x==", "DocumentType": code,
         "DocumentTypeDesc": None, "Book": "1112", "BookType": "MICRO", "Page": "1337",
         "Parcel": "", "Pages": "7", "Error": None, "DocumentCode": "PUBLIC",
         "DocumentTitle": number, "DocumentNumber": None, "DocumentSubdivison": "1",
         "DocumentLegalSummary": "Subdivision TEST SUBDIVISION Lot 1", "LegalRemarks": "",
         "RelatedDocumentNumbers": "", "RelatedDocuments": []}  # fmt: skip
    r.update(over)
    return r


class JsonSite:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.asked: list[tuple[str, dict[str, str]]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/html"
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query, keep_blank_values=True).items()}
        self.asked.append((url.split("?")[0], q))
        return 200, json.dumps(self.rows).encode(), "application/json"

    def post(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
             ) -> tuple[int, bytes, str]:  # fmt: skip
        raise AssertionError("no POST")


def _adapter(rows: list[dict[str, Any]]) -> tuple[di.DayIndexAdapter, JsonSite]:
    site = JsonSite(rows)
    cls = type("T", (mr.MissoulaResearch,), {"source_id": CONFIG.source_id, "config": CONFIG})
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return cls(client=client), site


def test_one_request_reads_the_whole_day() -> None:
    rows = [
        _api("202506948", "DT", "TESTOWNER A|TESTOWNER B", "TESTBANK NA",
             Parcel="0418044008|0419340005|see note",
             RelatedDocuments=[{"Book": "MICRO", "Volume": "1109", "Page": "1351"},
                               {"Book": None, "Volume": "", "Page": ""}]),
        _api("202506950", "FTL", "TESTOWNER C", "UNITED STATES OF AMERICA"),
    ]  # fmt: skip
    a, site = _adapter(rows)
    found = a.search(DAY)
    assert site.asked == [(BASE + mr.API, {"recname": "", "docCode": "", "startdate": "06022025",
                                           "enddate": "06022025"})]  # fmt: skip
    assert (found.total, found.read, found.cap, found.pages) == (2, 2, 500, 1)
    dt = found.docs[0]
    assert (dt["number"], dt["filed"], dt["code"], dt["book"], dt["page"]) == (
        "202506948", "06/02/2025", "DT", "1112", "1337")  # fmt: skip
    assert dt["grantors"] == ["TESTOWNER A", "TESTOWNER B"] and dt["grantees"] == ["TESTBANK NA"]
    assert dt["legal"] == ["Subdivision TEST SUBDIVISION Lot 1", "Tax ID 0418044008",
                           "Tax ID 0419340005"]  # fmt: skip
    assert dt["related"] == ["MICRO 1109/1351"]


def test_federal_lien_roles_follow_the_government_side_and_a_full_day_is_flagged() -> None:
    rows = [_api("202506950", "FTL", "UNITED STATES OF AMERICA", "TESTOWNER C")]
    a, _ = _adapter(rows)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    roles = {r.row["role"] for r in out if r.table == "instrument_party"}
    assert roles == {"creditor", "debtor"}
    full = [_api(f"2025{n:05d}", "DT", "TESTOWNER A", "TESTBANK NA") for n in range(mr.CAP)]
    a, _ = _adapter(full)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    assert [r.row["issue_code"] for r in out if r.table == "data_issue"] == ["search_capped"]


def test_a_non_list_answer_refuses_the_day() -> None:
    a, site = _adapter([])
    site.rows = {"Message": "error"}  # type: ignore[assignment]
    with pytest.raises(di.SearchRefused, match="not a list"):
        a.search(DAY)


@pytest.mark.parametrize(("raw", "want"), [("2025-06-02", "06/02/2025"), ("", ""), ("x", "")])
def test_us_filed(raw: str, want: str) -> None:
    assert mr.us_filed(raw) == want


def test_an_empty_day_is_believed_only_while_a_day_with_documents_still_answers() -> None:
    a, site = _adapter([])
    health = a.health_day.strftime("%m%d%Y")
    filed = [_api("202612001", "DT", "TESTOWNER A", "TESTBANK NA")]

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        site.get(url, headers, timeout)
        day = parse_qs(urlsplit(url).query).get("startdate", [""])[0]
        return 200, json.dumps(filed if day == health else []).encode(), "application/json"

    a.client.transport = get
    found = a.search(DAY)
    assert (found.total, found.docs) == (0, [])
    assert [q["startdate"] for _, q in site.asked] == ["06022025", health]
    filed = []
    with pytest.raises(di.SearchRefused, match="empty, and so is a day that is not"):
        a.search(DAY)


def _capped_site(filed: list[dict[str, Any]], cap: int) -> tuple[di.DayIndexAdapter, JsonSite]:
    """A site that answers at most `cap` documents, as the county's does, and takes a type."""
    a, site = _adapter([])

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        site.get(url, headers, timeout)
        code = parse_qs(urlsplit(url).query).get("docCode", [""])[0]
        rows = [r for r in filed if code in ("", r["DocumentType"])][:cap]
        return 200, json.dumps(rows).encode(), "application/json"

    a.client.transport = get
    return a, site


def test_a_full_day_is_read_again_type_by_type(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mr, "CAP", 5)
    filed = [_api(f"20250{n:04d}", code, f"TESTOWNER {n}", "TESTBANK NA")
             for n, code in enumerate(["DT"] * 4 + ["FTL"] * 3 + ["DT", "ZZ"])]  # fmt: skip
    a, site = _capped_site(filed, 5)
    fetched = a.fetch(FetchRequest({"day": "2025-06-02"}))
    out = list(a.normalize(fetched))
    # Everything of the types the site was asked for; DT alone fills an answer, so the day is
    # still flagged, with the type that is short.
    assert {r.row["instrument_number"] for r in out if r.table == "instrument"} == {
        f"20250{n:04d}" for n in range(8)
    }
    (issue,) = [r.row for r in out if r.table == "data_issue"]
    assert issue["issue_code"] == "search_capped" and issue["detail"]["full_types"] == ["DT"]
    asked = [q["docCode"] for _, q in site.asked]
    assert asked[:2] == ["", "DT"] and len(asked) == len(set(asked))
    assert not set(asked) & set(CONFIG.excluded)

    # Six documents and no type full: whole as far as asked, which is not the same as whole.
    a, _ = _capped_site(filed[1:7], 5)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    assert sum(r.table == "instrument" for r in out) == 6
    (issue,) = [r.row for r in out if r.table == "data_issue"]
    assert issue["issue_code"] == "search_capped" and issue["detail"]["full_types"] == []


def _capped_day(monkeypatch: pytest.MonkeyPatch, codes: list[str]) -> tuple[set[str], Any]:
    """(the documents loaded, the search_capped detail) of a day filed in this order, cap 5."""
    monkeypatch.setattr(mr, "CAP", 5)
    filed = [_api(f"20250{n:04d}", code, f"TESTOWNER {n}", "TESTBANK NA")
             for n, code in enumerate(codes)]  # fmt: skip
    a, _ = _capped_site(filed, 5)
    out = list(a.normalize(a.fetch(FetchRequest({"day": "2025-06-02"}))))
    (detail,) = [r.row["detail"] for r in out if r.table == "data_issue"
                 and r.row["issue_code"] == "search_capped"]  # fmt: skip
    return {r.row["instrument_number"] for r in out if r.table == "instrument"}, detail


def test_a_type_nobody_asked_for_is_never_lost_in_silence(monkeypatch: pytest.MonkeyPatch) -> None:
    # ZZ is not in the first five documents or in the config: it is not read, and no type is full.
    got, detail = _capped_day(monkeypatch, ["DT"] * 3 + ["FTL"] * 3 + ["ZZ", "DT"])
    assert "202500006" not in got and len(got) == 7
    assert detail["full_types"] == [] and "not asked for" in detail["why"]
    assert detail["numbers_unused"] == 1  # the county's running number shows the hole
    # Without a hole the day is still flagged: a third of the county's days also hold documents
    # numbered outside the running series, and one filed last leaves no hole either.
    got, detail = _capped_day(monkeypatch, ["DT"] * 3 + ["FTL"] * 4 + ["ZZ"])
    assert len(got) == 7 and detail["numbers_unused"] == 0


def test_a_type_left_out_on_purpose_is_named_apart(monkeypatch: pytest.MonkeyPatch) -> None:
    got, detail = _capped_day(monkeypatch, ["DT"] * 3 + ["VBC"] + ["FTL"] * 4)
    assert len(got) == 7 and "202500003" not in got
    assert detail["not_asked"] == ["VBC"] and detail["full_types"] == []
    # The one it read (and dropped) in the first answer is not a hole in the numbers.
    assert detail["numbers_unused"] == 0


def test_a_type_the_day_holds_and_its_own_search_does_not(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty list is also what the site says when its index goes down between two searches."""
    monkeypatch.setattr(mr, "CAP", 5)
    a, site = _adapter([])
    health = a.health_day.strftime("%m%d%Y")
    filed = [_api(f"20250{n:04d}", "DT", "TESTOWNER A", "TESTBANK NA") for n in range(5)]
    up = True

    def get(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        site.get(url, headers, timeout)
        q = parse_qs(urlsplit(url).query)
        rows = [] if "docCode" in q or (q.get("startdate") == [health] and not up) else filed
        return 200, json.dumps(rows).encode(), "application/json"

    a.client.transport = get
    # The site answers another day: this one is kept, with the type named.
    fetched = a.fetch(FetchRequest({"day": "2025-06-02"}))
    out = list(a.normalize(fetched))
    assert sum(r.table == "instrument" for r in out) == 5
    (issue,) = [r.row for r in out if r.table == "data_issue"]
    assert issue["issue_code"] == "search_capped" and issue["detail"]["unanswered"] == ["DT"]
    up = False
    with pytest.raises(di.SearchRefused, match="no DT"):
        a.search(DAY)


def test_a_type_is_asked_for_as_the_site_writes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mr, "CAP", 5)
    filed = [_api(f"20250{n:04d}", code, "TESTOWNER A", "TESTBANK NA")
             for n, code in enumerate(["DT", "DT", "A  B", "DT", "FTL", "A  B"])]  # fmt: skip
    a, site = _capped_site(filed, 5)
    found = a.search(DAY)
    assert "A  B" in [q["docCode"] for _, q in site.asked]
    assert len(found.docs) == 6 and found.unanswered is None


def test_an_entry_that_is_not_a_document_does_not_hide_a_full_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mr, "CAP", 3)
    a, site = _adapter([_api("202500001", "DT", "TESTOWNER A", "TESTBANK NA")])
    site.rows = [*site.rows, None, None]  # type: ignore[list-item]
    with pytest.raises(di.SearchRefused, match="not a list of documents"):
        a.search(DAY)
