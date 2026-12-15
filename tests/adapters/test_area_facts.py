"""Area-level adapters (V0039): ACS 5-year Summary File, HUD FMR and Small Area FMR, LSC
eviction filings and TIGER tract boundaries. Parsers on synthetic input, normalize() on the
recorded fixtures (aggregate public statistics and boundaries; no personal data)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.federal.area_rows import fiscal_year_period, month_period, number
from equity.adapters.federal.census_acs import (
    CELLS,
    AcsError,
    CensusAcs5,
    level_of,
    published,
    select,
    url_for,
)
from equity.adapters.federal.hud_fmr import (
    HudFmr,
    HudFmrError,
    HudSafmr,
    county_of,
    fiscal_year,
)
from equity.adapters.federal.lsc_evictions import CSV_URL, PAGE_DATA, LscError, LscEvictions
from equity.adapters.federal.lsc_evictions import last_updated as lsc_updated
from equity.adapters.federal.tiger_tracts import TigerTracts
from equity.adapters.http import PoliteClient, RangeClient
from equity.schema.enums import AREA_MEASURES

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 12, 11, tzinfo=UTC)


def _fetched(cls: type[Adapter], name: str) -> Fetched:
    path = FIX / cls.source_id / name
    return Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "application/json")


def _rows(cls: type[Adapter], name: str, table: str) -> list[Mapping[str, Any]]:
    return [r.row for r in cls().normalize(_fetched(cls, name)) if r.table == table]


def _client(pages: Mapping[str, bytes], cls: type[PoliteClient] = PoliteClient) -> PoliteClient:
    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        for prefix, body in pages.items():
            if url.startswith(prefix):
                return 200, body, "application/octet-stream"
        return 404, b"", "text/plain"

    return cls(min_interval_s=0, transport=transport, sleep=lambda s: None)


# --- shared helpers ---------------------------------------------------------------------------


def test_periods_and_numbers() -> None:
    assert fiscal_year_period(2026) == (date(2025, 10, 1), date(2026, 9, 30))
    assert month_period(2024, 2) == (date(2024, 2, 1), date(2024, 2, 29))
    assert month_period(2025, 12) == (date(2025, 12, 1), date(2025, 12, 31))
    assert number("1,234") == 1234.0 and number("") is None and number("n/a") is None
    assert number(None) is None and number(5) == 5.0


def test_every_measure_is_defined_in_the_docs() -> None:
    text = (Path(__file__).parents[2] / "docs" / "definitions.md").read_text()
    for m in AREA_MEASURES:
        assert f"`{m}`" in text, m
    loaded = {c.measure for cells in CELLS.values() for c in cells}
    assert loaded <= set(AREA_MEASURES)


# --- ACS ----------------------------------------------------------------------------------------


def test_acs_levels_and_codes() -> None:
    assert level_of("1400000US39001770100") == ("tract", "39001770100")
    assert level_of("0500000US39001") == ("county", "39001")
    assert level_of("0400000US39") == ("state", "39")
    assert level_of("860Z200US43001") == ("zcta", "43001")
    assert level_of("1500000US390017701001") is None  # block group: not loaded
    assert level_of("1400000US3900177") is None  # wrong length
    assert published("164900") == (164900.0, None)
    assert published("-666666666") == (None, -666666666)
    assert published("") == (None, None) and published("x") == (None, None)


DAT = (
    b"GEO_ID|B25064_E001|B25064_M001|B25064_E002\n"
    b"0100000US|1300|5|1\n"
    b"0400000US39|1000|4|1\n"
    b"0500000US39001|800|30|1\n"
    b"0500000US39003|810|31|1\n"
    b"1400000US39001770100|-666666666|-222222222|1\n"
    b"1500000US390017701001|700|90|1\n"
    b"860Z200US43001|3501|-333333333|1\n"
    b"0400000US54|900|4|1\n"
)


def test_acs_select_levels_state_and_limit() -> None:
    cols, rows = select(DAT, "b25064")
    assert cols == ["GEO_ID", "B25064_E001", "B25064_M001"]
    assert [r[0] for r in rows] == [
        "0400000US39",
        "0500000US39001",
        "0500000US39003",
        "1400000US39001770100",
        "860Z200US43001",
        "0400000US54",
    ]
    _, ohio = select(DAT, "b25064", state="39")
    assert [r[0] for r in ohio] == [
        "0400000US39",
        "0500000US39001",
        "0500000US39003",
        "1400000US39001770100",
    ]  # no ZCTA, no WV
    _, one = select(DAT, "b25064", limit=1)
    assert [r[0] for r in one] == [
        "0400000US39",
        "0500000US39001",
        "1400000US39001770100",
        "860Z200US43001",
    ]
    with pytest.raises(AcsError):
        select(b"GEO_ID|X\n", "b25064")


def test_acs_fetch_offline_and_normalize_codes() -> None:
    client = _client({url_for("b25064"): DAT}, RangeClient)
    adapter = CensusAcs5(client)  # type: ignore[arg-type]
    fetched = adapter.fetch(FetchRequest({"table": "b25064"}))
    facts = [r.row for r in adapter.normalize(fetched) if r.table == "area_fact"]
    by = {(f["geo_type"], f["geoid"]): f for f in facts}
    tract = by[("tract", "39001770100")]
    assert tract["value"] is None and tract["value_code"] == -666666666
    assert tract["moe"] is None and tract["moe_code"] == -222222222
    zcta = by[("zcta", "43001")]
    assert zcta["value"] == 3501.0 and zcta["moe_code"] == -333333333  # open-ended, as given
    assert zcta["jurisdiction"] == "US" and tract["jurisdiction"] == "39001"
    county = by[("county", "39001")]
    assert (county["measure"], county["unit"], county["value"], county["moe"]) == (
        "median_gross_rent",
        "usd_per_month",
        800.0,
        30.0,
    )
    assert county["period_start"] == date(2020, 1, 1) and county["period_end"] == date(2024, 12, 31)
    assert county["vintage"] == "acs5_2024" and county["publisher_variable"] == "B25064_001"
    with pytest.raises(ValueError, match="table must be one of"):
        adapter.fetch(FetchRequest({"table": "b99999"}))
    with pytest.raises(ValueError, match="state must be"):
        adapter.fetch(FetchRequest({"table": "b25064", "state": "OH"}))


def test_acs_fixtures() -> None:
    home = _rows(CensusAcs5, "b25077_state-11.json", "area_fact")
    assert {r["geo_type"] for r in home} == {"state", "county", "tract"}
    tracts = [r for r in home if r["geo_type"] == "tract"]
    assert len(tracts) > 150 and all(r["geoid"].startswith("11001") for r in tracts)
    coded = [r for r in tracts if r["value_code"] is not None]
    assert coded and all(r["value"] is None for r in coded)
    capped = [r for r in tracts if r["value"] == 2000001.0]  # "$2,000,000+" as published
    assert capped and all(r["moe_code"] == -333333333 for r in capped)
    vac = _rows(CensusAcs5, "b25004_limit-2.json", "area_fact")
    assert {r["geo_type"] for r in vac} == {"state", "county", "tract", "zcta"}
    assert len({r["measure"] for r in vac}) == 7
    pov = _rows(CensusAcs5, "b17001_state-39_limit-3.json", "area_fact")
    assert {r["measure"] for r in pov} == {"poverty_status_determined", "below_poverty_level"}


# --- HUD ----------------------------------------------------------------------------------------


def test_hud_fiscal_year_and_codes() -> None:
    desc = "<p>Date of Coverage: </span><strong>FY2026 :&nbsp;Oct. 1 - Sept. 30</strong>"
    assert fiscal_year(desc) == 2026
    assert fiscal_year("Date of Coverage:&nbsp; Fiscal Year 2027 Date Update") == 2027
    with pytest.raises(HudFmrError):
        fiscal_year("Fair Market Rents for FY2026")  # not stated as the coverage
    assert county_of("NCNTY39163N39163") == "39163"
    assert county_of("METRO10420M10420") is None


def test_hud_fmr_fixture() -> None:
    facts = _rows(HudFmr, "codes-NCNTY39163N39163.json", "area_fact")
    assert [f["measure"] for f in facts] == ["fmr_0br", "fmr_1br", "fmr_2br", "fmr_3br", "fmr_4br"]
    f = facts[2]
    assert (f["geo_type"], f["geoid"], f["unit"], f["vintage"]) == (
        "hud_fmr_area",
        "NCNTY39163N39163",
        "usd_per_month",
        "fy2026",
    )
    assert (f["period_start"], f["period_end"]) == (date(2025, 10, 1), date(2026, 9, 30))
    assert f["jurisdiction"] == "39163" and f["geo_name"] == "Vinton County, OH"
    (b,) = _rows(HudFmr, "codes-NCNTY39163N39163.json", "area_boundary")
    assert b["coord_datum"] == "WGS84" and b["vertex_count"] > 100
    assert -83 < b["xmin"] < b["xmax"] < -82 and 39 < b["ymin"] < b["ymax"] < 40


def test_hud_safmr_fixture() -> None:
    facts = _rows(HudSafmr, "limit-6.json", "area_fact")
    assert len(facts) == 30 and {f["geo_type"] for f in facts} == {"zip"}
    assert all(f["parent_geoid"] == "METRO10180M10180" for f in facts)
    assert {f["measure"] for f in facts} == {f"safmr_{n}br" for n in range(5)}


def test_hud_fetch_needs_a_stated_fiscal_year() -> None:
    item = json.dumps({"title": "Fair Market Rents", "description": "no coverage here"})
    client = _client({"https://www.arcgis.com/": item.encode()})
    with pytest.raises(HudFmrError):
        HudFmr(client).fetch(FetchRequest({}))
    with pytest.raises(ValueError, match="16-character"):
        HudFmr(client)._where({"codes": "X'; DROP"})


# --- LSC ----------------------------------------------------------------------------------------


def test_lsc_fetch_offline_and_normalize() -> None:
    page = json.dumps({"result": {"data": {"national": {"data_last_updated": "2026-10-12"}}}})
    csv_text = ("fips,name,date,filings_count,percent_of_historical_average\n"
                "1001,Autauga,2024-12-01 12:00:00,9,105.88\n"
                "39001,Adams,2024-11-01 12:00:00,11,151.72\n"
                "39001,Adams,2024-11-01 12:00:00,11,151.72\n"
                "39003,Allen,bad,4,40.0\n")  # fmt: skip
    client = _client({PAGE_DATA: page.encode(), CSV_URL: csv_text.encode()})
    adapter = LscEvictions(client)
    facts = [r.row for r in adapter.normalize(adapter.fetch(FetchRequest({})))
             if r.table == "area_fact"]  # fmt: skip
    assert [(f["geoid"], f["value"]) for f in facts] == [("01001", 9.0), ("39001", 11.0)]
    assert facts[0]["period_start"] == date(2024, 12, 1)
    assert facts[0]["period_end"] == date(2024, 12, 31)
    assert facts[0]["vintage"] == "lsc_2026-10-12"
    ohio = adapter.fetch(FetchRequest({"state": "39"}))
    assert len(json.loads(ohio.content)["rows"]) == 3
    with pytest.raises(LscError):
        lsc_updated(b'{"result": {}}')


def test_lsc_fixture() -> None:
    facts = _rows(LscEvictions, "state-39_limit-12.json", "area_fact")
    assert len(facts) == 12 and all(f["geoid"].startswith("39") for f in facts)
    assert {f["measure"] for f in facts} == {"eviction_filings"}
    assert all(f["period_start"].day == 1 for f in facts)


# --- TIGER --------------------------------------------------------------------------------------


def test_tiger_fixture() -> None:
    rows = _rows(TigerTracts, "state-11_limit-3.json", "area_boundary")
    assert len(rows) == 3
    for r in rows:
        assert r["geo_type"] == "tract" and len(r["geoid"]) == 11
        assert r["geoid"].startswith("11001") and r["jurisdiction"] == "11001"
        assert r["coord_datum"] == "NAD83" and r["vintage"] == "tiger2024"
        assert r["land_m2"] > 0 and r["xmin"] <= r["intpt_lon"] <= r["xmax"]
    with pytest.raises(ValueError, match="state must be"):
        TigerTracts().fetch(FetchRequest({"state": "1"}))
