"""Harris County (TX) Clerk real property index. Offline."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.adapters.tx.harris_clerk_rp import (
    CAP,
    PREFIX,
    URL,
    HarrisClerkRealProperty,
    file_day,
    legal_text,
    load_config,
    parse_results,
)
from equity.schema.enums import DOC_TYPES

AT = datetime(2026, 12, 5, tzinfo=UTC)
FIX = Path(__file__).parents[1] / "fixtures" / "adapters" / "tx.harris.clerk.rp"
FORM = '<input type="hidden" name="__VIEWSTATE" id="__VIEWSTATE" value="abc" />'


def _row(i: int, file_no: str, kind: str, parties: list[tuple[str, str]],
         legal: Mapping[str, str] | None = None, day: str = "12/01/2026") -> str:  # fmt: skip
    c = f"ctl00_ContentPlaceHolder1_ListView1_ctrl{i}"
    names = "".join(
        f'<tr id="{c}_lvOR_ctrl{j}_row" valign="top"> <td style="width: 30px"> '
        f'<b>{role}</b>: </td> <td style="width: 98%"> '
        f'<span id="{c}_lvOR_ctrl{j}_lblNames">{name}</span> </td> </tr>'
        for j, (role, name) in enumerate(parties)
    )
    spans = {"desc": "lblSubDivAdd", "section": "lblSection", "lot": "lblLot",
             "block": "lblBlock", "unit": "lblUnit", "comment": "lblComment"}  # fmt: skip
    legal_html = (
        "".join(
            f'<span id="{c}_lvLegal_ctrl0_{spans[k]}">{v}</span>' for k, v in (legal or {}).items()
        )
        + f'<span id="{c}_lvLegal_ctrl0_lblTract"></span>'
    )
    return (
        f'<tr valign="top" class="odd"><td><span id="{c}_lblFileNo">{file_no}</span></td>'
        f'<td><span id="{c}_lblFileDate">{day}</span></td>'
        f'<td><a id="{c}_lnkdetailtest" href="javascript:x">{kind}</a> '
        f'<span id="{c}_lblVolNo"></span> <span id="{c}_lblPageNo"></span></td>'
        f"<td><table>{names}</table></td><td><table>{legal_html}</table></td>"
        f'<td><span id="{c}_lblPgs">3</span></td></tr>'
    )


PAGE = "<html>" + "".join([
    _row(0, "RP-2026-477711", "REL",
         [("Grantor", "BANK OF AMERICA N A"), ("Grantee", "DOE ANN &amp; ROE"),
          ("Grantee", "SEE INSTRUMENT")],
         {"desc": "EAGLE  SPRINGS", "section": "40", "lot": "6", "block": "2"}),
    _row(1, "RP-2026-477785", "D/T",
         [("Grantor", "DOE ANN"), ("Grantee", "KIND LENDING LLC"), ("Trustee", "ROE RAY")]),
    _row(2, "RP-2026-477790", "NEWCODE", [("Grantor", "X")]),
    _row(3, "RP-2026-477791", "REL", [("Grantor", "X")], day="12/31/2026"),
    _row(4, "RP-2026-477792", "", [("Grantor", "X")]),
]) + "</html>"  # fmt: skip


def _norm(
    records: list[dict[str, Any]], capped: list[str] | None = None
) -> list[tuple[str, dict[str, Any]]]:
    body = canonical_json({"day": "2026-12-01", "type": "REL", "capped": capped or [],
                           "records": records})  # fmt: skip
    f = Fetched(HarrisClerkRealProperty.source_id, URL, AT, 200, body, "application/json")
    return [(r.table, dict(r.row)) for r in HarrisClerkRealProperty().normalize(f)]


def _of(out: list[tuple[str, dict[str, Any]]], table: str) -> list[dict[str, Any]]:
    return [r for t, r in out if t == table]


def test_parse_and_helpers() -> None:
    rows = parse_results(PAGE)
    assert [r["file_no"] for r in rows] == ["RP-2026-477711", "RP-2026-477785",
                                            "RP-2026-477790", "RP-2026-477791",
                                            "RP-2026-477792"]  # fmt: skip
    rel = rows[0]
    assert rel["type"] == "REL" and rel["file_date"] == "12/01/2026" and rel["pages"] == "3"
    assert rel["parties"][1] == ["Grantee", "DOE ANN & ROE"]
    assert rel["legal"] == [{"desc": "EAGLE SPRINGS", "section": "40", "lot": "6", "block": "2"}]
    assert legal_text(rel["legal"][0]) == "EAGLE SPRINGS SEC 40 LOT 6 BLK 2"
    assert legal_text({"lot": "1", "comment": "SEE INSTRUMENT"}) == "LOT 1 SEE INSTRUMENT"
    assert file_day("12/01/2026") == date(2026, 12, 1)
    assert file_day("13/01/2026") is None and file_day("x") is None
    assert parse_results("<html>No records found.</html>") == []
    cfg = load_config()
    assert {t.doc_type for t in cfg.types.values()} <= set(DOC_TYPES)
    assert cfg.types["REL"].frm == "lender" and cfg.types["D/T"].frm == "borrower"
    # The clerk indexes an abstract creditor-first (Grantor = judgment creditor).
    aj = cfg.types["A/J"]
    assert (aj.doc_type, aj.frm, aj.to) == ("ABSTRACT_OF_JUDGMENT", "creditor", "debtor")


def test_normalize() -> None:
    out = _norm(parse_results(PAGE))
    inst = {i["instrument_number"]: i for i in _of(out, "instrument")}
    assert set(inst) == {"RP-2026-477711", "RP-2026-477785", "RP-2026-477790"}
    rel = inst["RP-2026-477711"]
    assert rel["doc_type"] == "RELEASE" and rel["recorded_on"] == date(2026, 12, 1)
    assert rel["legal_desc_raw"] == "EAGLE SPRINGS SEC 40 LOT 6 BLK 2"
    assert rel["recorded_seq"] == 2026 * 10_000_000 + 477711
    assert rel["instrument_uid"] == "tx.harris.clerk.rp:RP-2026-477711" and rel["book"] is None
    assert inst["RP-2026-477790"]["doc_type"] == "OTHER"
    names = {p["party_id"]: p["raw_name"] for p in _of(out, "party")}
    roles = sorted((p["instrument_uid"][-6:], names[p["party_id"]], p["role"])
                   for p in _of(out, "instrument_party"))  # fmt: skip
    assert roles == [
        ("477711", "BANK OF AMERICA N A", "lender"),
        ("477711", "DOE ANN & ROE", "borrower"),
        ("477785", "DOE ANN", "borrower"),
        ("477785", "KIND LENDING LLC", "lender"),
        ("477785", "ROE RAY", "trustee"),
        ("477790", "X", "other"),
    ]
    assert "SEE INSTRUMENT" not in names.values()
    issues = sorted(i["issue_code"] for i in _of(out, "data_issue"))
    assert issues == ["missing_doc_type_or_recorded_date", "recorded_after_retrieval",
                      "unknown_doc_code"]  # fmt: skip
    capped = _of(_norm([], capped=["MA"]), "data_issue")
    assert [c["issue_code"] for c in capped] == ["search_at_result_cap"]
    assert capped[0]["detail"]["grantor_prefixes"] == ["MA"]


class FakeSite:
    """The search form: every grantor prefix in `full` returns CAP rows, others a few."""

    def __init__(self, full: set[str], status: int = 200) -> None:
        self.full = full
        self.status = status
        self.searches: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 200, b"User-agent: *\nDisallow: /Forms/\n", "text/plain"
        return self.status, FORM.encode(), "text/html"

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes, str]:
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        assert form["__VIEWSTATE"] == "abc" and form[PREFIX + "txtFrom"] == form[PREFIX + "txtTo"]
        grantor = form[PREFIX + "txtOR"]
        self.searches.append(grantor)
        n = CAP if grantor in self.full else 2
        rows = "".join(_row(i, f"RP-2026-{grantor or '_'}{i:03d}", form[PREFIX + "txtInstrument"],
                            [("Grantor", f"{grantor}X {i}")]) for i in range(n))  # fmt: skip
        # The whole-day search shares its first rows with letter "A".
        if grantor == "":
            rows = "".join(_row(i, f"RP-2026-A{i:03d}", "REL", [("Grantor", "AX")])
                           for i in range(CAP))  # fmt: skip
        return 200, f"<html>{rows}</html>".encode(), "text/html"


def _adapter(site: FakeSite) -> HarrisClerkRealProperty:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          post_transport=site.post, sleep=lambda _s: None,
                          now=lambda: AT)  # fmt: skip
    return HarrisClerkRealProperty(client=client)


def test_fetch_splits_by_grantor_prefix() -> None:
    site = FakeSite(full={"", "M", "MA"})
    f = _adapter(site).fetch(FetchRequest({"day": "2026-12-01", "type": "REL"}))
    data = json.loads(f.content)
    assert site.searches[:2] == ["", "A"] and "MA" in site.searches and "MAB" not in site.searches
    assert len(site.searches) == 1 + 36 + 36
    assert data["capped"] == ["MA"]
    nos = [r["file_no"] for r in data["records"]]
    assert nos == sorted(set(nos))  # one row per file number
    assert f.request == URL + "?day=2026-12-01&type=REL" and f.retrieved_at == AT
    small = _adapter(FakeSite(full=set())).fetch(
        FetchRequest({"day": "2026-12-01", "type": "REL", "limit": "1"})
    )
    assert len(json.loads(small.content)["records"]) == 1
    with pytest.raises(ValueError, match="unknown instrument type"):
        _adapter(site).fetch(FetchRequest({"day": "2026-12-01", "type": "NOPE"}))
    with pytest.raises(RuntimeError, match="HTTP 500"):
        _adapter(FakeSite(set(), status=500)).fetch(
            FetchRequest({"day": "2026-12-01", "type": "REL"})
        )


def test_partitions_and_health() -> None:
    a = _adapter(FakeSite(full=set()))
    parts = list(a.partitions())
    days = {date.fromisoformat(p["day"]) for p in parts}
    start = load_config().start
    first = start + timedelta(days=max(0, 7 - start.weekday()) if start.weekday() >= 5 else 0)
    assert min(days) == first and max(days) == date(2026, 12, 4)
    assert all(d.weekday() < 5 for d in days)
    assert len(parts) == len(days) * len(load_config().types)
    report = a.health()
    assert report.ok and report.detail.startswith("REL 2026-11-27 B: 2 rows")
    assert not _adapter(FakeSite(set(), status=500)).health().ok


def test_scrub_fixture_and_fixture_privacy() -> None:
    body = canonical_json({"day": "2026-12-01", "type": "REL", "capped": [],
                           "records": parse_results(PAGE)})  # fmt: skip
    data = json.loads(HarrisClerkRealProperty.scrub_fixture(body))
    names = [p[1] for r in data["records"] for p in r["parties"]]
    assert all(n.startswith("TESTOWNER") or n == "SEE INSTRUMENT" for n in names)
    assert data["records"][0]["legal"][0]["desc"] == "TEST SUBDIVISION"
    assert by_source_id("tx.harris.clerk.rp") is HarrisClerkRealProperty
    paths = sorted(FIX.glob("*.json"))
    assert paths
    for path in paths:
        for r in json.loads(path.read_text())["records"]:
            assert all(p[1].startswith("TESTOWNER") for p in r["parties"])
            for part in r["legal"]:
                assert part.get("desc", "TEST SUBDIVISION") == "TEST SUBDIVISION"
                assert "comment" not in part
