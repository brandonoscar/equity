"""Westchester County NY land records index (src/equity/adapters/ny/westchester_land.py)."""

from __future__ import annotations

import json
import urllib.parse
from datetime import UTC, date, datetime
from typing import Any

import pytest

from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.ny import westchester_land as wl
from equity.quality.gates import provenance_violations
from tests.adapters.test_westchester_judgments import FRONT, reply
from tests.test_adapter_contract import ADAPTER_FIXTURES, check_contract

DAY = "2025-02-04"
FORM = '<input type="hidden" name="__VIEWSTATE" value="s&amp;1" />'
LAND = f'<html><script src="jscripts/landsearch.js?b"></script>{FORM}</html>'
HEAD = "".join(f"<th>{c}</th>" for c in ("Image", *wl.COLUMNS))
GROUP_OF = {"DED": "1", "FTL": "2", "MTG": "3", "WLL": "4", "STM": "5", "COR": "5",
            "PCR": "5"}  # fmt: skip


def row(number: str, code: str, party: str, name: str, town: str = "Yonkers",
        notes: str = "N", filed: str = "2025/02/04") -> tuple[str, str]:  # fmt: skip
    cells = ("", name, party, "TESTOWNER OTHER", filed, code, town, number, notes, "Details")
    return code, "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"


DEED = [row("650340001", "DED", "1st", "TESTOWNER ANN"),
        row("650340001", "DED", "2nd", "TESTOWNER BOB"),
        row("650340001", "DED", "2nd", "TESTOWNER CAT")]  # fmt: skip
MORTGAGE = [row("650340002", "MTG", "1st", "TESTOWNER BOB", notes="Y"),
            row("650340002", "MTG", "2nd", "TESTOWNER BANK NA", notes="Y")]  # fmt: skip
SATISFACTION = [row("650340003", "STM", "1st", "TESTOWNER DEE", "Miscellaneous"),
                row("650340003", "STM", "2nd", "TESTOWNER BANK NA", "Miscellaneous")]  # fmt: skip
TAX_LIEN = [row("57012/ 123", "FTL", "1st", "TESTOWNER EVE", "Liens"),
            row("57012/ 123", "FTL", "2nd", "UNITED STATES OF AMERICA I R S", "Liens")]  # fmt: skip
WILL = [row("650340004", "WLL", "1st", "TESTOWNER FAY", "Miscellaneous"),
            row("650340004", "WLL", "2nd", "TESTOWNER GUS", "Miscellaneous")]  # fmt: skip
ALL = [*DEED, *MORTGAGE, *SATISFACTION, *TAX_LIEN, *WILL]


class Site:
    """The site: a front page, the land search page and its callbacks."""

    def __init__(self, rows: list[tuple[str, str]], cap: int = 1000, head: str = HEAD) -> None:
        self.rows, self.cap, self.head = rows, cap, head
        self.asked: list[dict[str, Any]] = []

    def get(self, url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        return 200, (FRONT + "lnkLand").encode(), "text/html"

    def post(self, url: str, headers: Any, body: bytes, timeout: float) -> tuple[int, bytes, str]:
        form = dict(urllib.parse.parse_qsl(body.decode(), keep_blank_values=True))
        if url.endswith("Login/Login.aspx"):
            assert form["__EVENTTARGET"] == "lnkLand"
            return 200, LAND.encode(), "text/html"
        assert url.endswith("/landsearch.aspx")
        q = json.loads(form["__CALLBACKPARAM"])["landSearchByName"]
        self.asked.append(q)
        group = q["documentGroup"]
        side = {"-1": "", "0": "<td>1st</td>", "1": "<td>2nd</td>"}[
            json.loads(q["parties"][0])["partyType"]
        ]
        found = [r for code, r in self.rows if group in ("-1", GROUP_OF[code]) and side in r]
        shown = "".join(found[: self.cap])
        grid = f"<table><tr>{self.head}</tr>{shown}</table>" if found else "<div></div>"
        return 200, reply({"responseTime": "0", "gridHTML": grid, "displayCount": self.cap,
                           "totalCount": len(found)}).encode(), "text/html"  # fmt: skip


def adapter(site: Site) -> wl.WestchesterLand:
    (cls,) = wl.westchester_land_adapters()
    return cls(PoliteClient(
        transport=site.get, post_transport=site.post, sleep=lambda s: None,
        now=lambda: datetime(2026, 12, 23, tzinfo=UTC)))  # fmt: skip


def load(site: Site, **params: str) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    a = adapter(site)
    fetched = a.fetch(FetchRequest({"day": DAY, **params}))
    out: dict[str, list[dict[str, Any]]] = {}
    for r in a.normalize(fetched):
        out.setdefault(r.table, []).append(dict(r.row))
    return json.loads(fetched.content), out


def test_a_day_that_fits_is_one_search_with_documents_from_party_rows() -> None:
    site = Site(ALL)
    body, out = load(site)
    assert (body["total"], body["read"], body["cap"], body["pages"]) == (11, 11, None, 1)
    (asked,) = site.asked
    assert json.loads(asked["parties"][0])["lastName"] == "_"
    assert asked["startDate"] == asked["endDate"]
    docs = {i["instrument_number"]: i for i in out["instrument"]}
    assert {n: i["doc_type"] for n, i in docs.items()} == {
        "650340001": "DEED", "650340002": "MORTGAGE", "650340003": "RELEASE",
        "57012/123": "TAX_LIEN_FEDERAL"}  # fmt: skip
    assert all(i["recorded_on"] == date(2025, 2, 4) for i in docs.values())
    assert (docs["57012/123"]["book"], docs["57012/123"]["page"]) == ("57012", "123")
    assert docs["650340001"]["legal_desc_raw"] == "Yonkers"
    assert docs["650340003"]["legal_desc_raw"] is None  # indexed without a town
    noted = {d["number"]: d["noted"] for d in body["docs"]}
    assert noted["650340002"] and not noted["650340001"]


def test_the_two_sides_are_grantor_and_grantee_borrower_and_lender() -> None:
    _, out = load(Site(ALL))
    names = {p["party_id"]: p["raw_name"] for p in out["party"]}
    roles = {(names[p["party_id"]], p["role"]) for p in out["instrument_party"]}
    assert {("TESTOWNER ANN", "grantor"), ("TESTOWNER CAT", "grantee"),
            ("TESTOWNER BOB", "borrower"), ("TESTOWNER BANK NA", "lender"),
            ("TESTOWNER EVE", "debtor"),
            ("UNITED STATES OF AMERICA I R S", "creditor")} <= roles  # fmt: skip


def test_wills_are_never_stored() -> None:
    body, _ = load(Site(ALL))
    assert "WLL" not in {d["code"] for d in body["docs"]}


def test_a_full_day_is_read_once_per_document_group() -> None:
    site = Site(ALL, cap=5)
    body, out = load(site)
    assert [q["documentGroup"] for q in site.asked] == ["-1", *wl.GROUPS]
    assert (body["total"], body["read"], body["cap"]) == (11, 11, None)
    assert len(out["instrument"]) == 4 and "data_issue" not in out


def test_a_full_group_is_read_once_per_side() -> None:
    site = Site(ALL, cap=2)
    body, out = load(site)
    assert (body["total"], body["read"], body["cap"]) == (11, 11, None)
    assert [json.loads(q["parties"][0])["partyType"] for q in site.asked] == [
        "-1", "-1", "0", "1", "-1", "-1", "-1", "-1"]  # fmt: skip
    assert len(out["instrument"]) == 4 and "data_issue" not in out


def test_a_side_that_is_itself_full_is_reported() -> None:
    _, out = load(Site([*DEED, *MORTGAGE], cap=1))
    assert {i["issue_code"] for i in out["data_issue"]} == {"search_rows_missing", "search_capped"}


def test_a_release_filed_under_its_liens_number_is_its_own_document() -> None:
    release = [
        row("57012/ 123", "COR", "1st", "TESTOWNER EVE", "Liens"),
        row("57012/ 123", "COR", "2nd", "UNITED STATES OF AMERICA I R S", "Liens"),
    ]
    partial = [row("57012/ 123", "PCR", "1st", "TESTOWNER EVE", "Liens")]
    _, out = load(Site([*TAX_LIEN, *release, *partial]))
    lien = "ny.westchester.clerk_index:57012/123"
    assert {i["instrument_uid"]: i["doc_type"] for i in out["instrument"]} == {
        lien: "TAX_LIEN_FEDERAL", f"{lien}-COR-2025-02-04": "RELEASE",
        f"{lien}-PCR-2025-02-04": "PARTIAL_RELEASE"}  # fmt: skip
    assert {i["instrument_number"] for i in out["instrument"]} == {"57012/123"}
    assert [(r["from_uid"], r["to_uid"], r["ref_type"]) for r in out["instrument_ref"]] == [
        (f"{lien}-COR-2025-02-04", lien, "releases")]  # fmt: skip
    assert len({r["party_id"] for r in out["party"]}) == 5


def test_a_day_with_no_documents() -> None:
    body, out = load(Site([]))
    assert body["total"] == 0 and out == {}


def test_an_unknown_code_is_kept_as_other_with_an_issue() -> None:
    site = Site([("DED", row("650340009", "ZZZ", "1st", "TESTOWNER ANN")[1])])
    _, out = load(site)
    assert out["instrument"][0]["doc_type"] == "OTHER"
    assert [i["issue_code"] for i in out["data_issue"]] == ["unknown_doc_code"]


def test_other_columns_or_sides_are_refused() -> None:
    with pytest.raises(RuntimeError, match="unknown grid columns"):
        load(Site(DEED, head=HEAD.replace("Town", "City")))
    with pytest.raises(RuntimeError, match="unknown party side"):
        load(Site([row("650340001", "DED", "3rd", "TESTOWNER ANN")]))


def test_the_fixture_scrub_hides_names_and_places() -> None:
    a = adapter(Site(ALL))
    fetched = a.fetch(FetchRequest({"day": DAY}))
    text = a.scrub_fixture(fetched.content).decode()
    assert "ANN" not in text and "Yonkers" not in text


def test_health_reads_one_day() -> None:
    site = Site(ALL)
    assert adapter(site).health().ok
    assert len(site.asked) == 1


def test_the_recorded_fixture_meets_the_contract(empty_db: Any) -> None:
    (cls,) = wl.westchester_land_adapters()
    files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
    assert files
    check_contract(cls, files, empty_db, gate=False)
    assert not provenance_violations(empty_db)


def test_a_row_that_neither_side_shows_is_reported() -> None:
    rows = [row(f"65034000{i}", "MTG", side, "TESTOWNER ANN")
            for i in range(3) for side in ("1st", "2nd")]  # fmt: skip
    body, out = load(Site([*rows, row("650340009", "MTG", "3rd", "TESTOWNER BOB")], cap=4))
    assert (body["total"], body["read"]) == (7, 6)
    assert [i["issue_code"] for i in out["data_issue"]] == ["search_rows_missing"]
