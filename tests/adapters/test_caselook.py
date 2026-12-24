"""CaseLook (Ohio clerks): judgment liens by file date, amounts, and releases off the docket."""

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
from equity.adapters.caselook import Caselook, all_caselook_adapters, is_release
from equity.adapters.courtview_eservices import config_paths
from equity.adapters.http import PoliteClient
from equity.adapters.recorder_platform import ChallengeError
from equity.adapters.registry import REGISTRY
from equity.config import source_params
from equity.matching.resolve import debt_kinds

AT = datetime(2026, 12, 22, 12, tzinfo=UTC)
SID = "oh.crawford.judgment_liens"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / SID
DAY = date(2019, 6, 5)


def _party(kind: str, n: int, name: str, street: str, city: str) -> str:
    return (f'<div class="row"><label>{kind} {n}:</label>{name}<br><label>D.B.A./A.K.A.:</label>'
            f"<br><label>Address:</label>{street}<br><label>City/Sate/ZIP:</label>{city}<br>"
            f"<label>Attorney:</label>SMITH, SAM<br></div>")  # fmt: skip


def _record(amount: str = "$1,039.46", rendered: str = "02/11/2019") -> str:
    return (
        '<div class="card card--parties-CJ mb-3"><h4 class="mb-0">Plaintiff</h4>'
        + _party("Plaintiff", 1, "ACME FUNDING LLC", "1 BANK ST", "COLUMBUS, OH 43215")
        + '</div><div class="card card--parties-CJ mb-3"><h4 class="mb-0">Defendants</h4>'
        + _party("Defendant", 1, "DOE, JANE", "2 ELM ST", "BUCYRUS, OH 44820")
        + _party("Defendant", 2, "DOE, JOHN", "", "")
        + '</div><div class="card card--miscellaneous-CJ"><label>File Date:</label>06/05/2019<br>'
        + f"<label>Claim Amount:</label>{amount}</div>"
        + f'<div class="card card--disposition-CJ"><label>Judgment Date:</label>{rendered}</div>'
    )


def _docket(entries: Mapping[str, list[str]]) -> str:
    return "".join(
        f'<div class="card card--docket-entry-group"><h4 class="mb-0">{on}</h4><table>'
        + "".join(f"<tr><td></td><td>{e}<br></td></tr>" for e in rows) + "</table></div>"
        for on, rows in entries.items())  # fmt: skip


class FakeSite:
    def __init__(self, cases: Mapping[str, tuple[str, str]], found: int | None = None,
                 lapse: bool = False, home: str = "", per_page: int = 250) -> None:  # fmt: skip
        self.cases, self.found, self.lapse, self.home = dict(cases), found, lapse, home
        self.gets: list[str] = []
        self.per_page, self.day = per_page, ""
        self.views = 0  # results pages served: a case link works only on the last one

    def _results(self, query: Mapping[str, list[str]]) -> str:
        """A search, or `?page=N` of the session's last one."""
        self.views += 1
        self.day = query.get("fileDate", [self.day])[0]
        start = (int(query.get("page", ["1"])[0]) - 1) * self.per_page
        shown = f"{date.fromisoformat(self.day):%m/%d/%Y}"
        cards = [
            f'<div class="card card--results-case mb-3"><h4 class="mb-0"><span class="badge">1'
            f'</span>{n}</h4><a href="https://x.test/record/1701/'
            f'{self.views}/{urllib.parse.quote(n)}"></a>'
            f"<label>Concerning:</label>{who}<br><label>Date Filed:</label>{shown}<br></div>"
            for n in self.cases
            for who in ("ACME", "DOE")
        ]
        n = len(cards) if self.found is None else self.found
        return f"<h5> {n} {'Match' if n == 1 else 'Matches'} Found </h5>" + "".join(
            cards[start : start + self.per_page]
        )

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        parts = urllib.parse.urlsplit(url)
        if parts.path == "/robots.txt":
            return 200, b"User-agent: *\nDisallow:\n", "text/plain"
        self.gets.append(url)
        kind, last = parts.path.strip("/").split("/", 1)
        number = urllib.parse.unquote(last.split("/")[-1])
        if kind == "search" and parts.query:
            body = '<form id="searchForm"><input type="hidden" name="_token" value="tok"></form>'
        elif kind == "search":
            body = f'{self.home}<a href="https://caselook.crawford-co.org/search/1701?accept=a">'
        elif kind == "records" and self.lapse:
            self.lapse, body = False, "Page expired"
        elif kind == "records":
            body = self._results(urllib.parse.parse_qs(parts.query))
        elif last.split("/")[1] != str(self.views):
            body = "An Error Occurred"
        else:
            body = self.cases[number][0 if kind == "record" else 1]
        return 200, body.encode(), "text/html"


def _adapter(site: FakeSite) -> Caselook:
    (cls,) = all_caselook_adapters()
    return cls(PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                            sleep=lambda _s: None, now=lambda: AT))  # fmt: skip


def _fetch(site: FakeSite, **params: str) -> Fetched:
    return _adapter(site).fetch(FetchRequest({"day": DAY.isoformat(), **params}))


def _of(rows: list[NormalizedRow], table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in rows if r.table == table]


def _rows(record: str, docket: Mapping[str, list[str]] | None = None) -> list[NormalizedRow]:
    site = FakeSite({"JL 20190341": (record, _docket(docket or {}))})
    return list(_adapter(site).normalize(_fetch(site)))


def test_registered_with_its_rate_and_debt_kind() -> None:
    assert SID in {a.source_id for a in REGISTRY}
    assert float(source_params(SID)["min_interval_s"]) >= 2.0
    assert debt_kinds()[SID] == "court_judgment"
    assert all("crawford" not in p.name for p in config_paths())  # not a CourtView config


def test_a_day_lists_each_case_once_whatever_its_number_of_parties() -> None:
    site = FakeSite({f"JL {n}": (_record(), _docket({})) for n in (1, 2, 3)})
    data = json.loads(_fetch(site).content)
    assert data["listed"] == 3 and [c["number"] for c in data["cases"]] == ["JL 1", "JL 2", "JL 3"]
    assert len(site.gets) == 2 + 1 + 3 * 2
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(site.gets[2]).query)
    assert query["fileDate"] == ["2019-06-05"] and query["caseTypes[]"] == ['["JL"]']
    assert query["_token"] == ["tok"]


def test_an_empty_day_and_a_lapsed_session() -> None:
    site = FakeSite({}, lapse=True)
    assert json.loads(_fetch(site).content)["cases"] == []
    assert len(site.gets) == 6  # opened, refused, opened again


def test_a_busy_day_is_read_page_by_page() -> None:
    site = FakeSite({f"JL {n}": (_record(), _docket({})) for n in range(5)}, per_page=4)
    data = json.loads(_fetch(site).content)  # 10 cards: 4, 4 and 2
    assert data["listed"] == 5 and [c["number"] for c in data["cases"]] == list(site.cases)
    assert [u.split("?")[1] for u in site.gets if "?page=" in u] == ["page=2", "page=3"]


def test_a_list_shorter_than_its_count_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="not all"):
        _fetch(FakeSite({"JL 1": (_record(), "")}, found=251))


def test_challenge_stops_the_fetch() -> None:
    with pytest.raises(ChallengeError):
        _fetch(FakeSite({}, home='<div class="g-recaptcha" data-sitekey="x"></div>'))


def test_a_lien_with_its_parties_and_release() -> None:
    docket = {
        "06/05/2019": ["CLERK'S FEES $ 10.00", "C OF J FILED"],
        "02/03/2020": ["JUDGMENT SATISFIED &amp; RELEASED $5 PAID"],
    }
    rows = _rows(_record(), docket)
    (j,) = _of(rows, "judgment")
    assert (j["principal"], j["entered_on"]) == (Decimal("1039.46"), date(2019, 2, 11))
    assert j["rate"] is None and j["costs"] is None and j["judgment_type"] == "money"
    assert sorted(p["role"] for p in _of(rows, "case_party")) == [
        "defendant", "defendant", "plaintiff"]  # fmt: skip
    assert [p["raw_name"] for p in _of(rows, "party")] == ["ACME FUNDING LLC", "DOE, JANE",
                                                           "DOE, JOHN"]  # fmt: skip
    assert [bool(p["address_id"]) for p in _of(rows, "party")] == [True, True, False]
    assert len(_of(rows, "judgment_obligor")) == 2
    filings = {f["filing_kind"]: f["filed_on"] for f in _of(rows, "judgment_lien_filing")}
    assert filings == {"certificate": DAY, "release": date(2020, 2, 3)}
    assert not _of(rows, "data_issue")


def test_zero_is_a_missing_amount_not_a_debt_of_nothing() -> None:
    rows = _rows(_record(amount="$0.00", rendered=""))
    (j,) = _of(rows, "judgment")
    assert j["principal"] is None and j["entered_on"] == DAY
    assert [i["issue_code"] for i in _of(rows, "data_issue")] == ["judgment_amount_missing"]


@pytest.mark.parametrize(
    ("entry", "whole"),
    [
        ("JUDGMENT SATISFIED & RELEASED $5 PAID BY X", True),
        ("SATISFIED AND RELEASED", True),
        ("RELEASE OF JDGMT LIEN", True),
        ("RELEASE & SATISFACTION OF JUDGMENT $5.00 PAID BY X", True),
        ("LIEN RELEASE $5 PAID BY X", True),
        ("PARTIAL RELEASE AS TO PROPERTY IN 03CV0161, COSTS PAID", False),
        ("REL OF C OF J ON REAL ESTATE SOLD IN #99CV0001", False),
        ("MOTION TO VACATE JUDGMENT & REQUEST FOR STAY", False),
        ("CERTIFICATE OF JUDGMENT FILED $30 PAID BY X", False),
    ],
)
def test_release_wording(entry: str, whole: bool) -> None:
    assert is_release(entry) is whole


def test_recorded_fixture_normalizes() -> None:
    (path,) = FIXTURES.glob("*.json")
    fetched = Fetched(SID, "fixture", AT, 200, path.read_bytes(), "application/json")
    rows = list(_adapter(FakeSite({})).normalize(fetched))
    assert len(_of(rows, "judgment")) == 5 and all(j["principal"] for j in _of(rows, "judgment"))
    assert all(p["raw_name"].startswith("TESTOWNER") for p in _of(rows, "party"))
    assert "release" in {f["filing_kind"] for f in _of(rows, "judgment_lien_filing")}


def test_health() -> None:
    assert _adapter(FakeSite({"JL 1": (_record(), "")})).health().ok
    assert not _adapter(FakeSite({})).health().ok
