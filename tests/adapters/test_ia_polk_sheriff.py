"""Polk County (IA) sheriff writs (Sheriff Sale Viewer detail pages and sale list). Offline."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.ia.polk_sheriff import (
    BASE,
    MISS_RUN,
    PART_IDS,
    TAIL_IDS,
    PolkSheriffWrits,
    case_parts,
    money,
    parse_detail,
    sheriff_year,
    split_parties,
    street_address,
    us_date,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

AT = datetime(2026, 12, 1, 15, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "ia.polk.sheriff_writs"


def page(fields: dict[str, str], history: list[tuple[str, str, str, str]] = ()) -> str:  # type: ignore[assignment]
    rows = "".join(f"<tr><th>{k}</th><td>\n  {v}\n</td></tr>" for k, v in fields.items())
    hist = "".join("<tr>" + "".join(f"<td> {c} </td>" for c in h) + "</tr>" for h in history)
    return (
        '<html><body><div class="card"><h2>Sales Listing Detail (Polk County, IA)</h2>'
        f"<table><tbody>{rows}</tbody></table></div><div><h2>Status History</h2><table>"
        "<thead><tr><th>Status</th><th>Date</th><th>Sale Price</th><th>Buyer</th></tr></thead>"
        f"<tbody>{hist}</tbody></table></div></body></html>"
    )


WRIT = {"Sheriff Number": "25023482", "Approximate Judgment": "$2,277.50",
        "Court Case Number": "SCSC736458", "Sales Date": "", "Plaintiff": "ACME ASSET LLC",
        "Defendant": "ANN B DOE", "Address": "", "Attorney": "LAW FIRM PLC",
        "Attorney Phone": "515-555-0100", "Redemption Period": ""}  # fmt: skip
SALE = {**WRIT, "Sheriff Number": "19020015", "Approximate Judgment": "$96,226.80",
        "Court Case Number": "EQCE083620", "Sales Date": "7/16/2019",
        "Plaintiff": "BIG BANK NATIONAL ASSOCIATION, AS TRUSTEE",
        "Defendant": "DALE V. ROE, MELISSA M. ROE; NATIONSTAR MORTGAGE LLC\nAND PARTIES IN "
                     "POSSESSION", "Address": "3512 Easton Boulevard, Des Moines, IA, USA",
        "Redemption Period": "NONE"}  # fmt: skip
SALE_HISTORY = [("Delayed", "7/16/2019", "", ""), ("Sold", "7/23/2019", "", ""),
                ("Scheduled", "6/12/2019", "$80,000.00", "BIG BANK NA")]  # fmt: skip


def record(pid: int, fields: dict[str, str], history: Any = ()) -> dict[str, Any]:
    parsed = parse_detail(page(fields, history))
    assert parsed is not None
    return {"id": pid, **parsed}


def _norm(records: list[dict[str, Any]], at: datetime = AT) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"from": 1, "to": 9, "records": records, "missing": []})
    f = Fetched(PolkSheriffWrits.source_id, "https://x.test/x", at, 200, body, "")
    return [(r.table, dict(r.row)) for r in PolkSheriffWrits(FakeClient()).normalize(f)]  # type: ignore[arg-type]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_helpers() -> None:
    assert us_date("3/19/2019") == date(2019, 3, 19) and us_date("") is None
    assert us_date("2019-03-19") is None and us_date("13/40/2019") is None
    assert money("$2,277.50") == Decimal("2277.50") and money("") is None
    assert money("x") is None and money("-5") is None
    assert sheriff_year("26038168") == 2026 and sheriff_year("19024505") == 2019
    assert sheriff_year("") is None and sheriff_year("12AB") is None
    assert case_parts("SCSC736458") == ("SCSC", "SCSC736458")
    assert case_parts(" lacv 008336 ") == ("LACV", "LACV008336")
    assert case_parts("STA1067259") == ("STA", "STA1067259")
    assert case_parts("") is None and case_parts("05771 SCSC1") is None


def test_split_parties() -> None:
    assert split_parties("ANN B DOE") == ["ANN B DOE"]
    assert split_parties("ANN DOE AND BOB DOE") == ["ANN DOE", "BOB DOE"]
    assert split_parties("BLITT AND GAINES PC") == ["BLITT AND GAINES PC"]
    assert split_parties("PRAIRIE LIFE HEALTH & FITNESS LLC") == [
        "PRAIRIE LIFE HEALTH & FITNESS LLC"]  # fmt: skip
    assert split_parties(SALE["Defendant"]) == [
        "DALE V. ROE", "MELISSA M. ROE", "NATIONSTAR MORTGAGE LLC"]  # fmt: skip
    assert split_parties("DOE, ANN") == ["DOE, ANN"]
    assert split_parties("CATHY POE AKA CATHY M POE") == ["CATHY POE"]
    assert split_parties("ACME HOMES, LLC FKA ACME CO") == ["ACME HOMES, LLC"]
    assert split_parties("SUE ROE AND SPOUSE OF SUE ROE, IF ANY") == ["SUE ROE"]
    assert split_parties("All Unknown Heirs of Harry Poe, Deceased, et al.") == []
    assert split_parties("JOE POE, et al.") == ["JOE POE"]
    assert split_parties("ANN DOE; ann doe") == ["ANN DOE"]
    assert split_parties("") == [] and split_parties(None) == []


def test_street_address() -> None:
    a = street_address("3512 Easton Boulevard, Des Moines, IA, USA")
    assert a is not None and (a["line1"], a["city"], a["state"], a["zip5"]) == (
        "3512 EASTON BOULEVARD", "DES MOINES", "IA", None)  # fmt: skip
    b = street_address("1544 E Park Ave, Des Moines, IA 50320")
    assert b is not None and (b["city"], b["zip5"]) == ("DES MOINES", "50320")
    c = street_address("831 JERLYNN AVE DES MOINES, IA 50313")
    assert c is not None and (c["line1"], c["city"], c["zip5"]) == (
        "831 JERLYNN AVE", "DES MOINES", "50313")  # fmt: skip
    d = street_address("831 JERLYNN AVE, IA 50313")
    assert d is not None and (d["line1"], d["city"]) == ("831 JERLYNN AVE", None)
    e = street_address("9 OAK ST, IA")
    assert e is not None and (e["line1"], e["city"], e["zip5"]) == ("9 OAK ST", None, None)
    assert street_address("Lot 4, Somewhere, IA") is None
    assert street_address("") is None and street_address(", USA") is None


def test_parse_detail() -> None:
    p = parse_detail(page(SALE, SALE_HISTORY))
    assert p is not None
    assert p["fields"]["Sheriff Number"] == "19020015" and "Attorney Phone" in p["fields"]
    assert "Sales Date" in p["fields"] and "Redemption Period" in p["fields"]
    assert p["history"][2] == {"Status": "Scheduled", "Date": "6/12/2019",
                               "Sale Price": "$80,000.00", "Buyer": "BIG BANK NA"}  # fmt: skip
    assert p["history"][0] == {"Status": "Delayed", "Date": "7/16/2019"}
    w = parse_detail(page(WRIT))
    assert w is not None and w["history"] == [] and "Address" not in w["fields"]
    assert parse_detail("<html>Foreclosure Sales Listing</html>") is None
    assert parse_detail("<p>Sales Listing Detail</p>") is None
    assert parse_detail("Sales Listing Detail <table><tr><th>X</th><td>1</td></tr></table>") is None


def test_money_writ() -> None:
    out = _norm([record(200000, WRIT)])
    (case,) = _of(out, "court_case")
    assert case["case_uid"] == "ia.polk.district:SCSC736458" and case["court_id"] == (
        "ia.polk.district"
    )
    assert case["case_type"] == "Small claims" and case["nature_of_suit"] == "SCSC"
    assert case["status"] is None and case["filed_on"] is None
    names = {p["party_id"]: p for p in _of(out, "party")}
    roles = {names[cp["party_id"]]["raw_name"]: cp["role"] for cp in _of(out, "case_party")}
    assert roles == {"ACME ASSET LLC": "creditor", "ANN B DOE": "debtor", "LAW FIRM PLC": "other"}
    (j,) = _of(out, "judgment")
    assert j["judgment_uid"] == "ia.polk.district:SCSC736458:writ:25023482"
    assert j["principal"] == Decimal("2277.50") and j["judgment_type"] == "money"
    assert j["entered_on"] == date(2025, 12, 31)  # the latest the 2025 writ's judgment can be
    (e,) = _of(out, "judgment_event")
    assert (e["event"], e["event_date"], e["amount"]) == (
        "execution_issued", date(2025, 12, 31), Decimal("2277.50"))  # fmt: skip
    assert {r["jurisdiction"] for _, r in out if "jurisdiction" in r} == {"19153"}
    assert {r["record_key"] for _, r in out if "record_key" in r} == {"25023482"}
    # A writ of the current year is dated no later than the retrieval day.
    (j26,) = _of(_norm([record(255000, {**WRIT, "Sheriff Number": "26038168"})]), "judgment")
    assert j26["entered_on"] == date(2026, 12, 1)


def test_sale_in_equity_case() -> None:
    out = _norm([record(1261, SALE, SALE_HISTORY)])
    (case,) = _of(out, "court_case")
    assert case["case_type"] == "Equity (civil)" and case["status"] == "Sold"
    names = {p["party_id"]: p for p in _of(out, "party")}
    roles = sorted((cp["role"], names[cp["party_id"]]["raw_name"]) for cp in _of(out, "case_party"))
    assert roles == [("defendant", "DALE V. ROE"), ("defendant", "MELISSA M. ROE"),
                     ("defendant", "NATIONSTAR MORTGAGE LLC"), ("other", "LAW FIRM PLC"),
                     ("plaintiff", "BIG BANK NATIONAL ASSOCIATION, AS TRUSTEE")]  # fmt: skip
    assert _of(out, "address") == []  # two defendants: the property is not given to either
    (j,) = _of(out, "judgment")
    assert j["judgment_type"] == "other" and j["entered_on"] == date(2019, 6, 12)


def test_two_history_entries_on_one_date() -> None:
    """The live list has them (2026-12-24): the later row on the page is the status."""
    twice = [("Scheduled", "7/16/2019", "", ""), ("Canceled", "7/16/2019", "", ""),
             ("Delayed", "6/12/2019", "", "")]  # fmt: skip
    (case,) = _of(_norm([record(100001, SALE, twice)]), "court_case")
    assert case["status"] == "Canceled"


def test_sale_on_execution_gives_the_debtor_the_address() -> None:
    sale = {**WRIT, "Address": "1544 E Park Ave, Des Moines, IA 50320", "Sales Date": "1/5/2026"}
    out = _norm([record(9, sale, [("Scheduled", "11/20/2025", "", "")])])
    (addr,) = _of(out, "address")
    debtor = next(p for p in _of(out, "party") if p["raw_name"] == "ANN B DOE")
    assert debtor["address_id"] == addr["address_id"] and addr["zip5"] == "50320"
    assert _of(out, "judgment")[0]["entered_on"] == date(2025, 11, 20)


def test_what_is_skipped() -> None:
    catch_all = {**WRIT, "Defendant": "PARTIES IN POSSESSION"}
    rows = [
        record(1, {**WRIT, "Court Case Number": ""}),  # no case number
        record(2, {**WRIT, "Sheriff Number": "x1"}),  # not a sheriff number
        record(3, {**WRIT, "Sheriff Number": "25000003", "Approximate Judgment": ""}),
        record(4, {**catch_all, "Sheriff Number": "25000004", "Attorney": ""}),
    ]
    out = _norm(rows)
    assert sorted(r["record_key"] for r in _of(out, "source_record")) == ["25000003", "25000004"]
    js = {j["judgment_uid"].rsplit(":", 1)[1]: j for j in _of(out, "judgment")}
    assert js["25000003"]["principal"] is None
    # One case, two writs: one court_case row per writ, the parties shared.
    assert len(_of(out, "court_case")) == 2
    assert Counter(cp["role"] for cp in _of(out, "case_party")) == Counter(
        {"creditor": 2, "debtor": 1, "other": 1})  # fmt: skip


class FakeClient:
    """Detail pages by id (missing ids answer the search page), the search page with a token,
    and the sale list."""

    def __init__(self, pages: dict[int, str] | None = None, top: int = 0,
                 listed: list[dict[str, Any]] | None = None) -> None:  # fmt: skip
        self.pages = pages or {}
        self.top = top
        self.listed = listed or []
        self.gets: list[str] = []
        self.posts: list[dict[str, str]] = []

    def now(self) -> datetime:
        return AT

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.gets.append(url)
        if url == BASE + "/":
            body = '<input name="__RequestVerificationToken" type="hidden" value="TOK" />'
            return Response(url, 200, body.encode(), "text/html", AT)
        pid = int(url.rsplit("/", 1)[1])
        if pid in self.pages:
            return Response(url, 200, self.pages[pid].encode(), "text/html", AT)
        if pid <= self.top:
            sheriff = f"26{pid:06d}"
            body = page({**WRIT, "Sheriff Number": sheriff})
            return Response(url, 200, body.encode(), "text/html", AT)
        return Response(url, 200, b"<html>Foreclosure Sales Listing</html>", "text/html", AT)

    def post_form(self, url: str, fields: dict[str, str]) -> Response:
        self.posts.append(dict(fields))
        rows = self.listed if fields["IsOpenStatus"] == "true" else []
        start, length = int(fields["start"]), int(fields["length"])
        body = {"draw": 1, "recordsTotal": 9, "recordsFiltered": len(rows),
                "data": rows[start:start + length]}  # fmt: skip
        return Response(url, 200, json.dumps(body).encode(), "application/json", AT)


def test_fetch_range_and_scan() -> None:
    fake = FakeClient({5: page(SALE, SALE_HISTORY)}, top=12)
    a = PolkSheriffWrits(fake)  # type: ignore[arg-type]
    f = a.fetch(FetchRequest({"from": "4", "to": "6"}))
    d = json.loads(f.content)
    assert [r["id"] for r in d["records"]] == [4, 5, 6] and d["missing"] == []
    assert d["records"][1]["fields"]["Sheriff Number"] == "19020015"
    assert f.request.endswith("?from=4&to=6")
    s = json.loads(a.fetch(FetchRequest({"from": "10", "to": "11", "scan": "1"})).content)
    assert [r["id"] for r in s["records"]] == [10, 11, 12]
    assert s["missing"] == list(range(13, 13 + MISS_RUN))
    with pytest.raises(ValueError, match="id range"):
        a.fetch(FetchRequest({"from": "6", "to": "5"}))
    with pytest.raises(ValueError, match="id range"):
        a.fetch(FetchRequest({"from": "1", "to": str(20 * PART_IDS)}))


def test_top_id_and_partitions() -> None:
    fake = FakeClient(top=251_234, pages={251_100: "<html>gone</html>"})
    a = PolkSheriffWrits(fake)  # type: ignore[arg-type]
    assert a.top_id() == 251_234
    plan = list(a.partitions())
    assert plan[0] == {"from": "251001", "to": "251500", "scan": "1"}
    assert plan[1] == {"from": "250501", "to": "251000"}
    assert plan[-1] == {"from": "1", "to": "500"} and len(plan) == 503
    with pytest.raises(RuntimeError, match="probe start"):
        PolkSheriffWrits(FakeClient(top=10)).top_id()  # type: ignore[arg-type]


def test_poll_reads_lists_and_newest_ids() -> None:
    top = 250_000 + 2 * TAIL_IDS
    listed = [{"propertyId": 1261, "referenceNumber": 19020015, "plaintiff": "X",
               "defendant": "Y", "propertyAddress": "1 A St"},
              {"propertyId": top - 5, "referenceNumber": 1}]  # fmt: skip
    fake = FakeClient({1261: page(SALE, SALE_HISTORY)}, top=top, listed=listed)
    a = PolkSheriffWrits(fake)  # type: ignore[arg-type]
    f = a.fetch(FetchRequest({"poll": "2026-12-01T15:00:00+00:00"}))
    d = json.loads(f.content)
    ids = [r["id"] for r in d["records"]]
    assert ids[:2] == [top - TAIL_IDS + 1, top - TAIL_IDS + 2] and ids[-1] == 1261
    assert len(ids) == TAIL_IDS + 1 and d["from"] == top - TAIL_IDS + 1
    assert len(d["missing"]) == MISS_RUN and len(d["list"]) == 2
    sold = [p for p in fake.posts if p["IsOpenStatus"] == "false"]
    assert sold[0]["SaleStartDate"] == "2026-10-17" and sold[0]["__RequestVerificationToken"]
    assert len(_of(_norm(d["records"]), "judgment")) == TAIL_IDS + 1


def test_scrub_health_source_row() -> None:
    fake = FakeClient({1261: page(SALE, SALE_HISTORY), 200_000: page(WRIT)}, top=1)
    a = PolkSheriffWrits(fake)  # type: ignore[arg-type]
    f = a.fetch(FetchRequest({"from": "1261", "to": "1261"}))
    body = json.loads(f.content)
    body["list"] = [{"propertyId": 1261, "plaintiff": "BIG BANK", "defendant": "DALE ROE",
                     "propertyAddress": "3512 Easton Boulevard"}]  # fmt: skip
    text = PolkSheriffWrits.scrub_fixture(canonical_json(body)).decode()
    for leak in ("ROE", "NATIONSTAR", "Easton", "LAW FIRM", "BIG BANK"):
        assert leak not in text, leak
    (rec,) = json.loads(text)["records"]
    assert len(split_parties(rec["fields"]["Defendant"])) == 3
    assert rec["history"][2]["Buyer"].startswith("TESTOWNER")
    report = a.health()
    assert report.ok and "25023482" in report.detail and "Sheriff Number" in report.shape
    assert not PolkSheriffWrits(FakeClient()).health().ok  # type: ignore[arg-type]
    row = a.source_row()
    assert row["kind"] == "court" and row["cost_model"] == "free"
    assert by_source_id("ia.polk.sheriff_writs") is PolkSheriffWrits


def test_fixture_writs() -> None:
    path = next(FIX.glob("*.json"))
    f = Fetched(PolkSheriffWrits.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
    out = [(r.table, dict(r.row)) for r in PolkSheriffWrits().normalize(f)]
    t = Counter(table for table, _ in out)
    assert t["court_case"] == t["source_record"] == t["judgment"] == t["judgment_event"] > 50
    roles = Counter(r["role"] for r in _of(out, "case_party"))
    assert roles["creditor"] > 0 and roles["debtor"] > 0 and roles["other"] > 0
    assert all(p["raw_name"].startswith("TESTOWNER") for p in _of(out, "party"))


def test_each_debtor_of_a_money_writ_owes_its_judgment() -> None:
    two = {**WRIT, "Plaintiff": "TESTCREDIT LLC", "Defendant": "ANN TESTOWNER, BOB TESTOWNER"}
    out = _norm([record(200000, two)])
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    (j,) = _of(out, "judgment")
    obligors = _of(out, "judgment_obligor")
    assert sorted(names[o["party_id"]] for o in obligors) == ["ANN TESTOWNER", "BOB TESTOWNER"]
    assert {(o["judgment_uid"], o["role"], o["liability"]) for o in obligors} == {
        (j["judgment_uid"], "principal", "unknown")}  # fmt: skip
    # an equity case's defendants (junior lienholders, occupants) are not named debtors
    assert _of(_norm([record(1261, SALE, SALE_HISTORY)]), "judgment_obligor") == []
