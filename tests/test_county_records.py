"""equity.county_records: county mapping of index sources and the research file format."""

from __future__ import annotations

from typing import Any

from equity import county_records as cr


def test_source_ids_map_to_county_fips() -> None:
    assert cr.source_counties("fl.miami_dade.waste_judgments") == ("12086",)
    assert cr.source_counties("fl.hillsborough.or") == ("12057",)
    assert cr.source_counties("ny.nyc.acris.real") == ("36005", "36047", "36061", "36081", "36085")
    assert cr.source_counties("il.chicago.doah_judgments") == ("17031",)
    assert cr.source_counties("va.lynchburg.last_sale") == ("51680",)
    assert cr.source_counties("va.virginia_beach.property_sales") == ("51810",)
    assert cr.source_counties("in.st_joseph.transfer_history") == ("18141",)
    assert cr.source_counties("la.nola.code_judgments") == ("22071",)


def test_statewide_and_federal_sources_stay_at_state_level() -> None:
    assert cr.source_counties("md.sdat.transfers_1") == ()
    assert cr.source_counties("us.fjc.idb.direct.civil_judgments") == ()
    assert cr.source_counties("il.ptax.transfers") == ()


def _raw() -> dict[str, Any]:
    return {
        "instruments": [
            ["fl.hernando.or", "DEED", 10, "2024-08-02", "2026-11-01"],
            ["fl.hernando.or", "MORTGAGE", 4, "2024-08-09", "2026-10-01"],
            ["fl.hernando.or", "JUDGMENT_LIEN", 2, "2025-01-01", "2025-02-01"],
            ["md.sdat.transfers_1", "DEED", 7, "2020-01-01", "2021-01-01"],
        ],
        "court_judgments": [
            ["tx.harris.district.civil_judgments", "TX", 5, "2019-01-01", "2024-01-01"],
            ["us.fjc.idb.direct.civil_judgments", "OH", 3, "2010-01-01", "2020-01-01"],
        ],
    }


def test_index_coverage_counts_per_county_and_state() -> None:
    by_county, by_state = cr.index_coverage(_raw())
    hernando = by_county["12053"]
    assert (hernando["deeds"]["n"], hernando["mortgages"]["n"], hernando["judgments"]["n"]) == (
        10,
        4,
        2,
    )
    assert hernando["deeds"]["from"] == "2024-08-02"
    assert by_county["48201"]["judgments"]["n"] == 5
    assert by_state["MD"]["deeds"]["n"] == 7
    assert by_state["OH"]["judgments"]["sources"] == ["us.fjc.idb.direct.civil_judgments"]


GOOD = {
    "state": "DE",
    "checked_on": "2026-12-10",
    "statewide": {
        "judgments": {"name": "Courts", "url": "https://example.gov/c", "access": "paid"},
    },
    "counties": {
        "10001": {
            "name": "Kent County",
            "deeds": {"name": "Recorder", "url": "https://example.gov/r", "access": "free_search"},
            "mortgages": {"access": "none_found"},
        }
    },
}


def test_research_file_validation() -> None:
    assert cr.validate("DE", GOOD) == []
    bad = {
        "state": "DE",
        "counties": {
            "99999": {},
            "10003": {"deeds": {"access": "maybe"}, "liens": {}},
        },
    }
    errs = cr.validate("DE", bad)
    assert any("checked_on" in e for e in errs)
    assert any("99999 is not a county" in e for e in errs)
    assert any("access 'maybe'" in e for e in errs)
    assert any("unknown keys ['liens']" in e for e in errs)


def test_rows_prefer_county_source_over_statewide() -> None:
    out = cr.rows(_raw(), {"DE": GOOD})
    kent = next(c for c in out["counties"] if c["fips"] == "10001")
    assert kent["researched"] is True
    assert kent["source"]["deeds"]["access"] == "free_search"
    assert kent["source"]["deeds"]["via"] == "county"
    assert kent["source"]["judgments"]["via"] == "statewide"
    assert kent["source"]["judgments"]["phase"] == 3
    assert len(out["counties"]) == 3143  # 50 states + DC, no territories
    assert out["states"]["DE"]["researched"] is True


def test_next_state_skips_researched() -> None:
    assert cr.next_state({}) == "AK"
    assert cr.next_state({"AK": {}}) == "AL"


def test_committed_research_files_are_valid() -> None:
    errs = [e for st, doc in cr.load_research().items() for e in cr.validate(st, doc)]
    assert errs == []


def test_unparsable_file_is_reported_not_fatal(tmp_path: Any) -> None:
    (tmp_path / "AK.yaml").write_text("state: AK\nchecked_on: 2026-12-10\n", encoding="utf-8")
    (tmp_path / "CO.yaml").write_text("a: *missing_alias\n", encoding="utf-8")
    errs: list[str] = []
    got = cr.load_research(tmp_path, errors=errs)
    assert list(got) == ["AK"]
    assert errs and errs[0].startswith("CO: does not parse")
