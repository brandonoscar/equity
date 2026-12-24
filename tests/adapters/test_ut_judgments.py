"""Utah weekly Judgments Report adapter (src/equity/adapters/ut_judgments.py) on a synthetic site
shaped like the real one (names are pseudonyms)."""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, date, datetime

import pytest

from equity.adapters import ut_judgments as ut
from equity.adapters.base import FetchRequest
from equity.adapters.http import PoliteClient

AT = datetime(2026, 12, 22, tzinfo=UTC)
LIST = (
    '<a href="current/filings/Week_52-Filing_Report-2026.csv">f</a>'
    '<a href="current/judgments/Week_51-Judgments_Report-2026.csv">51</a>'
    '<a href="current/judgments/Week_52-Judgments_Report-2026.csv">52</a>'
)
HEAD = ",".join(ut.FIELDS)
CSV = "\n".join([
    HEAD,
    "1868,Salt Lake City District,DC,269900001,2026-12-16,,DJ,TESTLENDER BANK,,PLA",
    "1868,Salt Lake City District,DC,269900001,2026-12-16,,DJ,TESTOWNER,A,DEF",
    "1868,Salt Lake City District,DC,269900001,2026-12-16,,DJ,TESTOWNER,B,DEF",
    "2714,St. George District,AJ,269900002,2026-12-17,,AB,TESTCREDITOR LLC,,PLA",
    "2714,St. George District,AJ,269900002,2026-12-17,,AB,TESTOWNER,C,DEF",
    "2714,St. George District,AJ,269900002,2026-12-18,,JU,TESTOWNER,C,DEF",
    "1869,BUSINESS AND CHANCERY COURT,CN,269900003,2026-12-15,,JU,TESTOWNER D INC,,PET",
    "0609,Farmington District,DA,269900004,2026-12-15,,JU,TESTOWNER,E,PET",
    "2921,Ogden District,FS,269900005,2026-12-15,,JU,TESTOWNER,F,DEF",
    "9999,Nowhere District,DC,269900006,2026-12-15,,DJ,TESTOWNER,G,DEF",
]) + "\n"  # fmt: skip


class Site:
    def __init__(self) -> None:
        self.gets: list[str] = []

    def get(self, url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 200, b"User-agent: *\nDisallow: /records/weeklyreports/show.asp\n", "text/plain"
        self.gets.append(url)
        if url.endswith("view.php"):
            return 200, LIST.encode(), "text/html"
        if url.endswith("Week_52-Judgments_Report-2026.csv"):
            return 200, CSV.encode("latin-1"), "text/csv"
        return 404, b"", "text/html"


def _adapter(site: Site) -> ut.UtWeeklyJudgments:
    client = PoliteClient(min_interval_s=0, retries=0, transport=site.get,
                          sleep=lambda _s: None, now=lambda: AT)  # fmt: skip
    return ut.UtWeeklyJudgments(client=client)


def test_a_listed_week_keeps_civil_cases_and_names_no_debtor() -> None:
    site = Site()
    a = _adapter(site)
    assert list(a.partitions()) == [{"week": "2026-51"}, {"week": "2026-52"}]
    fetched = a.fetch(FetchRequest({"week": "2026-52"}))
    body = json.loads(fetched.content)
    assert (body["rows"], body["kept"]) == (10, 7)
    assert body["dropped_case_types"] == {"DA": 1, "FS": 1}
    assert body["unknown_locations"] == {"9999": 1}
    raw = fetched.content.decode()
    assert 'TESTOWNER", "party_code": "PET"' not in raw  # the divorce row is not stored
    assert ",E," not in raw and "269900004" not in raw and "269900005" not in raw

    rows = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    tables = Counter(t for t, _ in rows)
    assert (tables["court_case"], tables["judgment"], tables["judgment_obligor"]) == (3, 4, 0)
    roles = Counter(r["role"] for t, r in rows if t == "case_party")
    assert roles == {"plaintiff": 2, "defendant": 3, "other": 1}
    names = {r["raw_name"] for t, r in rows if t == "party"}
    assert {"TESTOWNER, A", "TESTLENDER BANK", "TESTOWNER D INC"} <= names
    sg = [r for t, r in rows if t == "judgment" and "2714" in r["case_uid"]]
    assert [(j["entered_on"], j["judgment_type"], j["principal"]) for j in sg] == [
        (date(2026, 12, 17), "other", None),
        (date(2026, 12, 18), "other", None),
    ]
    case = next(
        r for t, r in rows if t == "court_case" and r["case_uid"].startswith("ut.district.2714")
    )
    assert (case["court_id"], case["nature_of_suit"]) == (
        "ut.district.2714",
        "Abstract of Judgment",
    )
    levels = {r["court_level"] for t, r in rows if t == "judgment_detail"}
    assert levels == {"district", "other"}  # Business and Chancery Court is statewide


def test_a_week_no_longer_listed_is_refused() -> None:
    a = _adapter(Site())
    with pytest.raises(RuntimeError, match="not listed"):
        a.fetch(FetchRequest({"week": "2026-49"}))


def test_every_listed_location_resolves_to_a_county() -> None:
    for code in ut.load_config().locations:
        assert ut.fips_for(code) is not None
    assert ut.fips_for("1868") == "49035" and ut.fips_for("1869") == "49"
