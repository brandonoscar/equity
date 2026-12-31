"""Generic statewide parcel adapter: config validation, county handling, normalization, and a
check of every config in config/states/ against its recorded fixture."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.state_parcels import (
    COUNTIES_DIR,
    STATES_DIR,
    StateConfigError,
    adapter_for,
    all_state_adapters,
    config_paths,
    load_config,
    norm_parcel_id,
)
from equity.geo import state_fips

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 11, 15, 12, tzinfo=UTC)


def _cfg(tmp_path: Path, **over: Any) -> Path:
    base: dict[str, Any] = {
        "source_id": "zz.test.parcels", "state": "WV", "layer_url": "https://x.test/FeatureServer/0/",
        "order_by": "OID", "page_size": 2, "county": {"field": "CO", "format": "fips3"},
        "fields": {"parcel_id": "PID", "owner1": "OWN", "owner2": "OWN2", "mail_line1": "M1",
                   "mail_city": "MC", "mail_state": "MS", "mail_zip": "MZ", "total_value": "TV",
                   "tax_year": {"const": 2025}},
        "value_basis": "test", "terms": {"summary": "s", "checked_on": "2026-11-15",
                                         "cost_model": "free"},
    }  # fmt: skip
    base.update(over)
    path = tmp_path / "zz.yaml"
    path.write_text(yaml.safe_dump(base))
    return path


def _rows(cls, attrs: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:  # type: ignore[no-untyped-def]
    body = json.dumps({"layer": "x", "where": "1=1", "attributes": attrs}).encode()
    f = Fetched(cls.source_id, "fixture://zz", AT, 200, body, "application/json")
    return [(r.table, dict(r.row)) for r in cls().normalize(f)]


def test_normalize_maps_fields(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path)))
    out = _rows(cls, [
        {"OID": 2, "PID": "01 23-4", "CO": "061", "OWN": "ACME LLC", "OWN2": "", "M1": "1 Main",
         "MC": "Morgantown", "MS": "WV", "MZ": "26505", "TV": "1,500"},
        {"OID": 1, "PID": "0123-4", "CO": "061", "OWN": "First Row Wins", "TV": 9},
        {"OID": 3, "PID": "77", "CO": "999", "OWN": "Bad County"},
        {"OID": 4, "PID": None, "CO": "061"},
    ])  # fmt: skip
    c = Counter(t for t, _ in out)
    assert c["parcel"] == 1  # duplicate ids collapse; bad county and missing id skipped
    (parcel,) = [r for t, r in out if t == "parcel"]
    assert parcel["parcel_uid"] == "54061-0123-4"
    (party,) = [r for t, r in out if t == "party"]
    assert party["raw_name"] == "First Row Wins"  # lowest order_by value
    (a,) = [r for t, r in out if t == "parcel_assessment"]
    assert (a["tax_year"], a["appraised_total"], a["valid_from"]) == (
        2025,
        "9.00",
        date(2025, 1, 1),
    )


def test_address_and_org(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path)))
    out = _rows(cls, [{"OID": 1, "PID": "9", "CO": "61", "OWN": "ACME LLC", "M1": "1 Main",
                       "MC": "Morgantown", "MS": "WV", "MZ": "26505-1111",
                       "TV": "-5"}])  # fmt: skip
    (addr,) = [r for t, r in out if t == "address"]
    assert addr["zip5"] == "26505"
    (party,) = [r for t, r in out if t == "party"]
    assert party["org_form"] == "LLC"
    assert party["address_id"] == addr["address_id"]
    assert not [r for t, r in out if t == "parcel_assessment"]  # negative value dropped


@pytest.mark.parametrize(
    ("county", "value", "where", "fips5"),
    [
        ({"field": "C", "format": "fips3"}, "061", "C='061'", "54061"),
        ({"field": "C", "format": "fips5"}, "54061", "C='54061'", "54061"),
        ({"field": "C", "format": "int"}, 61, "C=61", "54061"),
        ({"field": "C", "format": "code_map", "code_map": {"31": "061"}}, "31", "C='31'", "54061"),
        ({"constant": "061"}, None, "1=1", "54061"),
    ],
)
def test_county_formats(tmp_path: Path, county: dict[str, Any], value: Any, where: str,
                        fips5: str) -> None:  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, county=county)))
    a = cls()
    assert a.where(FetchRequest({"county_fips": "061"})) == where
    assert a.county_of({"C": value}).fips5 == fips5


def test_name_format_and_other_partitions(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, county={"field": "C", "format": "name"})))
    a = cls()
    assert a.county_of({"C": "monongalia"}).fips5 == "54061"
    with pytest.raises(StateConfigError, match="oid range"):
        a.where(FetchRequest({"county_fips": "061"}))
    assert a.where(FetchRequest({"oid_min": "1", "oid_max": "5"})) == "OID>=1 AND OID<5"
    assert a.where(FetchRequest({"sample": "1"})) == "1=1"
    with pytest.raises(StateConfigError, match="need"):
        a.where(FetchRequest({}))
    with pytest.raises(KeyError):
        a.county_of({"C": ""})


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"fields": {"owner1": "X"}}, "parcel_id"),
        ({"fields": {"parcel_id": "P", "bogus": "X"}}, "unknown canonical"),
        ({"county": {"field": "C"}}, "county needs"),
        ({"county": {"field": "C", "format": "code_map"}}, "code_map"),
        ({"terms": {"summary": "s"}}, "terms.checked_on"),
        ({"state": "XX"}, "unknown state"),
    ],
)
def test_config_validation(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises((StateConfigError, KeyError), match=message):
        load_config(_cfg(tmp_path, **over))


def test_config_requires_keys(tmp_path: Path) -> None:
    p = tmp_path / "bad.yaml"
    p.write_text("source_id: x\n")
    with pytest.raises(StateConfigError, match="missing"):
        load_config(p)
    p.write_text("- 1\n")
    with pytest.raises(StateConfigError, match="mapping"):
        load_config(p)


def test_norm_parcel_id() -> None:
    assert norm_parcel_id(" 01 23-4a ") == "0123-4A"


def test_year_of_and_pii(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_line1": "M1", "total_value": "TV",
              "tax_year": {"year_of": "D"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, extra_pii=["SITUS"])))
    assert cls.pii_fields == ("M1", "OWN", "SITUS")
    assert "D" in cls.fields
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "TV": 5, "D": 1767225600000},
                      {"OID": 2, "PID": "2", "CO": "061", "TV": 5, "D": None}])  # fmt: skip
    years = sorted(r["tax_year"] for t, r in out if t == "parcel_assessment")
    assert years == [2026]


def test_parcel_id_prefix_makes_town_ids_county_unique(tmp_path: Path) -> None:
    # A Rhode Island town's plat-lot ("22-94-0") is unique only within the town: the prefix
    # gives the statewide PlatLot form ("CR 22-94-0" -> "CR22-94-0").
    cls = adapter_for(load_config(_cfg(tmp_path, parcel_id_prefix="CR ")))
    out = _rows(cls, [{"OID": 1, "PID": "22-94-0", "CO": "061", "TV": 5}])
    uids = [r["parcel_uid"] for t, r in out if t == "parcel"]
    assert uids == ["54061-CR22-94-0"]


def test_present_code_is_a_yes_and_blank_is_unknown(tmp_path: Path) -> None:
    # Pierce's senior exemption column: a code ('SA', 'PDLA') on exempt parcels, blank on the
    # rest, which says nothing about owner occupancy.
    fields = {"parcel_id": "PID", "total_value": "TV", "tax_year": {"const": 2026},
              "homestead": {"present": "SR"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert "SR" in cls.fields
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "TV": 5, "SR": "SA"},
                      {"OID": 2, "PID": "2", "CO": "061", "TV": 5, "SR": " "},
                      {"OID": 3, "PID": "3", "CO": "061", "TV": 5, "SR": None}])  # fmt: skip
    flags = [r["homestead"] for t, r in out if t == "parcel_assessment"]
    assert flags == [True, None, None]


def test_lookup_maps_listed_codes_and_leaves_the_rest_unknown(tmp_path: Path) -> None:
    # A published code table over two exemption columns: a listed code in either column gives
    # its value (text, number or float from a numeric column); unlisted, blank and
    # disagreeing codes give nothing.
    fields = {"parcel_id": "PID", "total_value": "TV", "tax_year": {"const": 2026},
              "homestead": {"lookup": ["E1", "E2"], "codes": {"4185": "Y", "n1": "N"}}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"E1", "E2"} <= set(cls.fields)
    codes = [("1350", 4185), (4185.0, None), ("N1", " "), ("1350", None), ("4185", "n1"),
             ("4185", 4185)]  # fmt: skip
    out = _rows(cls, [{"OID": i, "PID": str(i), "CO": "061", "TV": 5, "E1": e1, "E2": e2}
                      for i, (e1, e2) in enumerate(codes, 1)])  # fmt: skip
    flags = [r["homestead"] for t, r in out if t == "parcel_assessment"]
    assert flags == [True, True, False, None, None, True]


@pytest.mark.parametrize(
    ("spec", "message"),
    [({"lookup": [], "codes": {"H": "Y"}}, "lookup must list"),
     ({"lookup": "OOI", "codes": {"H": "Y"}}, "lookup must list"),
     ({"lookup": ["OOI"], "codes": {}}, "codes must map"),
     ({"lookup": ["OOI"], "codes": {"H": True}}, "codes must map"),
     ({"lookup": ["OOI"], "codes": {"h": "Y", "H": "N"}}, "repeated code"),
     ({"lookup": ["OOI"], "codes": {" ": "Y"}}, "blank")],
)  # fmt: skip
def test_lookup_config_errors(tmp_path: Path, spec: dict[str, Any], message: str) -> None:
    fields = {"parcel_id": "PID", "homestead": spec}
    with pytest.raises(StateConfigError, match=message):
        load_config(_cfg(tmp_path, fields=fields))


def test_maryland_owner_occupancy_code_is_the_homestead_flag() -> None:
    # SDAT glossary: H or D = the owner's principal residence, N = not; blank says nothing.
    cls = adapter_for(load_config(STATES_DIR / "md.yaml"))
    assert "OOI" in cls.fields
    base = json.loads((FIX / cls.source_id / "limit-25_sample-1.json").read_text())["attributes"]
    rows = [{**r, "OOI": c} for r, c in zip(base, ["H", "D", "N", None, "X"], strict=False)]
    flags = [r["homestead"] for t, r in _rows(cls, rows) if t == "parcel_assessment"]
    assert flags == [True, True, False, None, None]


def test_positive_amount_is_a_yes_and_zero_is_unknown(tmp_path: Path) -> None:
    # An exemption only some owner-occupants qualify for: 0 or blank says nothing.
    fields = {"parcel_id": "PID", "total_value": "TV", "tax_year": {"const": 2026},
              "homestead": {"positive": "HX"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert "HX" in cls.fields
    amounts = [29000, "1,250.50", 0, "0.00", None, "n/a", -5]
    out = _rows(cls, [{"OID": i, "PID": str(i), "CO": "061", "TV": 5, "HX": hx}
                      for i, hx in enumerate(amounts, 1)])  # fmt: skip
    flags = [r["homestead"] for t, r in out if t == "parcel_assessment"]
    assert flags == [True, True, None, None, None, None, None]


def test_holmes_ohio_homestead_exemption_amount_is_the_homestead_flag() -> None:
    # ORC 323.152(A) homestead exemption (65 or older, disabled, surviving spouse): above 0 is
    # a yes; 0 stays unknown because most owner-occupants do not qualify.
    cls = adapter_for(load_config(COUNTIES_DIR / "39075.yaml"))
    assert "Homestead_Exempt_100" in cls.fields
    base = json.loads((FIX / cls.source_id / "limit-25_sample-1.json").read_text())["attributes"]
    rows = [{**r, "Homestead_Exempt_100": x}
            for r, x in zip(base, [29000, 58000, 0, None], strict=False)]  # fmt: skip
    expected = {f"39075-{r['Parcel_Number']}": x for r, x in
                zip(rows, [True, True, None, None], strict=True)}  # fmt: skip
    flags = {r["parcel_uid"]: r["homestead"] for t, r in _rows(cls, rows)
             if t == "parcel_assessment"}  # fmt: skip
    assert flags == expected


# --- every real state config ------------------------------------------------------------

CONFIGS = config_paths()


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.stem)
def test_state_config_against_fixture(path: Path) -> None:
    cfg = load_config(path)
    fixtures = sorted((FIX / cfg.source_id).glob("*.json"))
    assert fixtures, f"{cfg.source_id}: record a fixture with equity.adapters.record"
    cls = adapter_for(cfg)
    out: list[tuple[str, dict[str, Any]]] = []
    for fx in fixtures:
        out += [
            (r.table, dict(r.row))
            for r in cls().normalize(
                Fetched(cls.source_id, "fixture://s", AT, 200, fx.read_bytes(), "application/json")
            )
        ]
    parcels = [r for t, r in out if t == "parcel"]
    assert len(parcels) >= 5, "fixture should yield at least 5 parcels"
    assert all(r["parcel_uid"].startswith(state_fips(cfg.state)) for r in parcels)
    assert any(t == "owner_snapshot" for t, _ in out) or "owner1" not in cfg.fields
    # A fixture recorded with locations (shapes, or point columns) gives one to most parcels.
    located = {r["parcel_uid"] for t, r in out if t == "parcel_geometry"}
    shaped = any(b'"shapes"' in fx.read_bytes() for fx in fixtures)
    if shaped or {"lat", "point"} & set(cfg.fields):
        assert len(located) >= len(parcels) // 2, f"{len(located)} of {len(parcels)} located"


def test_all_configs_load() -> None:
    adapters = all_state_adapters()
    assert len(adapters) == len(CONFIGS)
    assert len({a.source_id for a in adapters}) == len(adapters)


def test_partitions_by_county_and_by_oid_window(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path)))
    plan = list(cls().partitions())
    assert len(plan) == 55
    assert plan[30] == {"county_fips": "061"}

    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        body = {"features": [{"attributes": {"lo": 1, "hi": 120000}}]}
        return 200, json.dumps(body).encode(), "application/json"

    named = adapter_for(load_config(_cfg(tmp_path, county={"field": "C", "format": "name"})))
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    windows = list(named(client).partitions(window=50_000))
    assert windows == [{"oid_min": "1", "oid_max": "50001"},
                       {"oid_min": "50001", "oid_max": "100001"},
                       {"oid_min": "100001", "oid_max": "150001"}]  # fmt: skip


def test_partition_window_overrides_county_partitions(tmp_path: Path) -> None:
    """Counties too big for one fetch: id windows of the configured size, county per row."""
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "returnCountOnly" in url:
            return 200, json.dumps({"count": 45000}).encode(), "application/json"
        body = {"features": [{"attributes": {"lo": 1, "hi": 45000}}]}
        return 200, json.dumps(body).encode(), "application/json"

    cfg = load_config(_cfg(tmp_path, partition_window=20000))
    assert cfg.partition_window == 20000
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    windows = list(adapter_for(cfg)(client).partitions())
    assert windows == [{"oid_min": "1", "oid_max": "20001"},
                       {"oid_min": "20001", "oid_max": "40001"},
                       {"oid_min": "40001", "oid_max": "60001"}]  # fmt: skip
    assert load_config(_cfg(tmp_path)).partition_window is None


def test_county_window_splits_each_county_by_its_id_list(tmp_path: Path) -> None:
    from collections.abc import Mapping as _M
    from urllib.parse import parse_qs, urlsplit

    from equity.adapters.base import FetchRequest
    from equity.adapters.http import PoliteClient

    wheres: list[str] = []

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        where = parse_qs(urlsplit(url).query)["where"][0]
        wheres.append(where)
        if "'003'" in where:
            body: dict[str, Any] = {"objectIds": None}  # county with no rows
        elif "'005'" in where:
            body = {"error": {"code": 400, "message": "bad"}}
        else:  # scattered ids: windows follow the ids, not the id range
            body = {"objectIds": [907, 101, 102, 5000, 5001, 103, 104, 105, 106, 107, 108, 109]}
        return 200, json.dumps(body).encode(), "application/json"

    cfg = load_config(_cfg(tmp_path, county_window=5, filter="Y=1"))
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    a = adapter_for(cfg)(client)
    assert a.split_partition({"county_fips": "001"}) == [
        {"county_fips": "001", "oid_min": "101", "oid_max": "106"},
        {"county_fips": "001", "oid_min": "106", "oid_max": "908"},
        {"county_fips": "001", "oid_min": "5000", "oid_max": "5002"}]  # fmt: skip
    assert wheres[-1].startswith("(Y=1) AND (")
    assert a.split_partition({"county_fips": "003"}) == []
    with pytest.raises(StateConfigError, match="id list for county 005"):
        a.split_partition({"county_fips": "005"})
    already = {"county_fips": "001", "oid_min": "1", "oid_max": "2"}
    assert a.split_partition(already) == [already]
    plain = adapter_for(load_config(_cfg(tmp_path)))()
    assert plain.split_partition({"county_fips": "1"}) == [{"county_fips": "1"}]
    w = a.where(FetchRequest({"county_fips": "001", "oid_min": "5", "oid_max": "9"}))
    assert w.startswith("(Y=1) AND ((") and "OID>=5 AND OID<9" in w


def test_use_restrictions_are_recorded_in_source_terms(tmp_path: Path) -> None:
    cls = adapter_for(
        load_config(_cfg(tmp_path, use_restrictions=["no_resale", "no_mailing_list"]))
    )
    assert cls.config.use_restrictions == ("no_mailing_list", "no_resale")
    assert cls().source_row()["terms_summary"].startswith("RESTRICTED[no_mailing_list,no_resale] ")
    plain = adapter_for(load_config(_cfg(tmp_path)))
    assert not plain().source_row()["terms_summary"].startswith("RESTRICTED")


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("123 N MAIN ST , MADISON, WI 53703", ("123 N MAIN ST", "MADISON", "WI", "53703")),
        ("PO BOX 9 , EAU CLAIRE, wi 54701-1234", ("PO BOX 9", "EAU CLAIRE", "WI", "54701")),
        ("123 MAIN ST ANYTOWN WI 53703", ("123 MAIN ST ANYTOWN WI 53703", None, None, None)),
        ("PO BOX 1\r\nHOPE, KS 67449", ("PO BOX 1", "HOPE", "KS", "67449")),
    ],
)
def test_parse_full_address(text: str, parsed: tuple[str | None, ...]) -> None:
    from equity.adapters.state_parcels import parse_full_address

    assert parse_full_address(text) == parsed


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("PO BOX 100 \r\nANYTOWN, KS 67502-3108", ("PO BOX 100", "ANYTOWN", "KS", "67502")),
        ("C/O X\n1 MAIN ST\nANYTOWN, NM 88310", ("C/O X 1 MAIN ST", "ANYTOWN", "NM", "88310")),
        ("1 MAIN ST ANYTOWN, KS 67502", None),
        ("1 MAIN ST\nUNIT 2", None),
        ("", None),
    ],
)
def test_parse_address_lines(text: str, parsed: tuple[str | None, ...] | None) -> None:
    from equity.adapters.state_parcels import parse_address_lines

    assert parse_address_lines(text) == parsed


def test_first_of_owner_columns_are_personal_data(tmp_path: Path) -> None:
    """The fixture recorder masks pii_fields: every column of a first_of owner must be there."""
    fields = {"parcel_id": "PID", "owner1": {"first_of": ["FULL", "SHORT"]}}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"FULL", "SHORT"} <= set(cls.pii_fields)


def test_mail_lines_take_the_city_from_the_last_filled_line(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_full": {"lines": ["A1", "A2", "A3"]}}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"A1", "A2", "A3"} <= set(cls.fields) & set(cls.pii_fields)
    row = {"CO": "061", "OWN": "X"}
    out = _rows(cls, [
        {**row, "OID": 1, "PID": "1", "A1": "1 MAIN ST", "A2": "ANYTOWN    MN 56236", "A3": " "},
        {**row, "OID": 2, "PID": "2", "A1": "C/O Y, LLC", "A2": "2 OAK ST",
         "A3": "SMALLTOWN, IA 51201"},
        {**row, "OID": 3, "PID": "3", "A1": "3 ELM ST", "A2": None, "A3": None},
        {**row, "OID": 4, "PID": "4", "A1": None, "A2": None, "A3": None},
    ])  # fmt: skip
    assert [r["norm_key"] for t, r in out if t == "address"] == [
        "1 MAIN ST|ANYTOWN|MN|56236", "C O Y LLC 2 OAK ST|SMALLTOWN|IA|51201", "3 ELM ST|||",
    ]  # fmt: skip


def test_mail_full_on_separate_lines_gets_its_city(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_full": "ADDR"}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "OWN": "X",
                       "ADDR": "1 MAIN ST\r\nANYTOWN, KS 67502"}])  # fmt: skip
    assert [r["norm_key"] for t, r in out if t == "address"] == ["1 MAIN ST|ANYTOWN|KS|67502"]


def test_gap_laid_out_mailing_address_and_placeholder_situs(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_full": "ADDR", "situs_line1": "SIT",
              "total_value": "TV", "tax_year": {"const": 2025}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, mail_form="gap",
                                       skip_situs=["Unassigned"])))  # fmt: skip
    base = {"OID": 1, "PID": "1", "CO": "061", "OWN": "X", "TV": 1, "SIT": "UNASSIGNED   "}
    for text, want in (
        ("1 MAIN ST   MT JEWETT PA 26505-1234", ("1 MAIN ST", "MT JEWETT", "PA", "26505")),
        ("C/O A B  1 MAIN ST   KANE PA 26505", ("C O A B 1 MAIN ST", "KANE", "PA", "26505")),
        ("1 MAIN ST KANE PA 26505", ("1 MAIN ST KANE PA 26505", None, None, None)),
        ("   KANE PA 26505", ("KANE PA 26505", None, None, None)),
    ):
        (addr,) = [r for t, r in _rows(cls, [{**base, "ADDR": text}]) if t == "address"]
        assert (addr["line1"], addr["city"], addr["state"], addr["zip5"]) == want


def test_mail_full_used_when_no_split_fields(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_full": "ADDR", "total_value": "TV",
              "tax_year": {"const": 2025}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert "ADDR" in cls.pii_fields
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "OWN": "X", "TV": 1,
                       "ADDR": "1 MAIN ST , MORGANTOWN, WV 26505"}])  # fmt: skip
    (addr,) = [r for t, r in out if t == "address"]
    assert (addr["line1"], addr["city"], addr["state"], addr["zip5"]) == (
        "1 MAIN ST", "MORGANTOWN", "WV", "26505")  # fmt: skip


def _fake_server(responses: list[dict[str, Any]], seen: list[str]):  # type: ignore[no-untyped-def]
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    served: list[str] = []

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        seen.append(url)
        served.append(url)
        return 200, json.dumps(responses[len(served) - 1]).encode(), "application/json"

    return PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None,
                        now=lambda: AT)  # fmt: skip


def test_multiple_layers_with_per_layer_county(tmp_path: Path) -> None:
    layers = [{"url": "https://x.test/FS/1", "county": {"constant": "001"}},
              "https://x.test/FS/2/"]  # fmt: skip
    cfg = load_config(_cfg(tmp_path, layers=layers))
    assert cfg.layer_count == 2
    assert cfg.layer_url == "https://x.test/FeatureServer/0"  # explicit layer_url kept
    cls = adapter_for(cfg)
    seen: list[str] = []
    stats = {"features": [{"attributes": {"lo": 1, "hi": 3}}]}
    plan = list(cls(_fake_server([stats, {"count": 3}], seen)).partitions(window=10))
    assert plan[0] == {"layer": "0", "oid_min": "1", "oid_max": "11"}  # constant county
    assert plan[1] == {"layer": "1", "county_fips": "001"}  # county field on layer 2
    page = {"features": [{"attributes": {"OID": 1, "PID": "9", "TV": 5}}]}
    a = cls(_fake_server([page], seen))
    fetched = a.fetch(FetchRequest({"layer": "0", "oid_min": "1", "oid_max": "11"}))
    assert fetched.request.startswith("https://x.test/FS/1/query")
    assert a.layer_of(fetched) == 0
    out = [(r.table, dict(r.row)) for r in a.normalize(fetched)]
    assert [r["parcel_uid"] for t, r in out if t == "parcel"] == ["54001-9"]


def test_layers_without_layer_url_and_bad_layer(tmp_path: Path) -> None:
    path = _cfg(tmp_path, layers=["https://x.test/FS/5"])
    data = yaml.safe_load(path.read_text())
    del data["layer_url"]
    path.write_text(yaml.safe_dump(data))
    assert load_config(path).layer_url == "https://x.test/FS/5"
    del data["layers"]
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(StateConfigError, match="layer_url or layers"):
        load_config(path)
    data["layers"] = [42]
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(StateConfigError, match="each layer"):
        load_config(path)


def test_no_paging_mode_uses_small_windows(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, paginate=False, page_size=2)))
    seen: list[str] = []
    stats = {"features": [{"attributes": {"LO": 1, "HI": 4}}]}  # upper-cased by some servers
    plan = list(cls(_fake_server([stats, {"count": 4}], seen)).partitions())
    assert plan == [{"oid_min": "1", "oid_max": "3"}, {"oid_min": "3", "oid_max": "5"}]
    page = {"features": [{"attributes": {"OID": 1, "PID": "1", "CO": "061"}}]}
    a = cls(_fake_server([page], seen))
    a.fetch(FetchRequest({"oid_min": "1", "oid_max": "3"}))
    assert "resultOffset" not in seen[-1]
    assert "orderByFields" not in seen[-1]
    from equity.adapters.arcgis import ArcGISError

    too_big = {"features": [], "exceededTransferLimit": True}
    with pytest.raises(ArcGISError, match="record limit"):
        cls(_fake_server([too_big], seen)).fetch(FetchRequest({"oid_min": "1", "oid_max": "3"}))


def test_state_health_respects_paging_mode(tmp_path: Path) -> None:
    for paginate, marker in ((True, "resultRecordCount"), (False, "OID+IN")):
        cls = adapter_for(load_config(_cfg(tmp_path, paginate=paginate)))
        seen: list[str] = []
        attrs = dict.fromkeys(cls.fields, 1)
        ok = cls(_fake_server([{"features": [{"attributes": attrs}]}], seen)).health()
        assert ok.ok
        assert marker in seen[-1]
        bad = cls(_fake_server([{"features": [{"attributes": {"X": 1}}]}], seen)).health()
        assert not bad.ok

    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def broken(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (502, b"<html>", "text/html")

    down = cls(PoliteClient(min_interval_s=0, transport=broken, sleep=lambda s: None)).health()
    assert not down.ok


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("WASHINGTON DC 20001-1234", ("WASHINGTON", "DC", "20001")),
        ("Saint Paul, mn 55101", ("Saint Paul", "MN", "55101")),
        ("CHALMETTE LA 70043-    ", ("CHALMETTE", "LA", "70043")),
        ("FLORENCE     SC29501-0001", ("FLORENCE", "SC", "29501")),
        ("NOWHERE", (None, None, None)),
    ],
)
def test_parse_city_state_zip(text: str, parsed: tuple[str | None, ...]) -> None:
    from equity.adapters.state_parcels import parse_city_state_zip

    assert parse_city_state_zip(text) == parsed


def test_composite_ids_numeric_codes_and_csz(tmp_path: Path) -> None:
    fields = {"parcel_id": ["TOWN", "PROP"], "owner1": "OWN", "mail_line1": "M1",
              "mail_city_state_zip": "CSZ", "total_value": "TV",
              "tax_year": {"const": 2025}}  # fmt: skip
    county = {"field": "TOWN", "format": "code_map", "numeric": True,
              "code_map": {"35": "061", "57": "061"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county=county)))
    assert {"TOWN", "PROP", "CSZ"} <= set(cls.fields)
    assert cls().where(FetchRequest({"county_fips": "061"})) == "TOWN=35 OR TOWN=57"
    out = _rows(cls, [
        {"OID": 1, "TOWN": 35, "PROP": "A-1", "OWN": "X", "M1": "1 Main",
         "CSZ": "MORGANTOWN WV 26505", "TV": 1},
        {"OID": 2, "TOWN": 35, "PROP": "A-2", "OWN": "Y", "TV": 1},
        {"OID": 3, "TOWN": 35, "PROP": None, "OWN": "Z", "TV": 1},
    ])  # fmt: skip
    assert sorted(r["parcel_uid"] for t, r in out if t == "parcel") == [
        "54061-35-A-1",
        "54061-35-A-2",
    ]
    (addr,) = [r for t, r in out if t == "address"]
    assert (addr["city"], addr["state"], addr["zip5"]) == ("MORGANTOWN", "WV", "26505")
    assert addr["line1"] == "1 MAIN"


def test_sparse_object_ids_get_dense_windows(tmp_path: Path) -> None:
    cls = adapter_for(load_config(_cfg(tmp_path, county={"constant": "061"})))
    seen: list[str] = []
    responses = [
        {"features": [{"attributes": {"LO": 1_000_000, "HI": 9_000_000}}]},
        {"count": 3},
        {"objectIds": [9_000_000, 1_000_000, 5_000_000]},
    ]
    plan = list(cls(_fake_server(responses, seen)).partitions(window=2))
    assert plan == [{"oid_min": "1000000", "oid_max": "5000001"},
                    {"oid_min": "9000000", "oid_max": "9000001"}]  # fmt: skip
    assert "returnIdsOnly" in seen[-1]


def test_ids_of_another_field_do_not_cut_the_windows(tmp_path: Path) -> None:
    """Sangamon IL lists its ESRI_OID, 1 to 104,868, while its order_by field runs to 1,012,316:
    windows cut from that list missed 8,740 parcels."""
    cls = adapter_for(load_config(_cfg(tmp_path, county={"constant": "061"})))
    ids = {"objectIdFieldName": "ESRI_OID", "objectIds": [1, 2, 3]}
    stats = {"features": [{"attributes": {"LO": 1, "HI": 90}}]}
    plan = list(cls(_fake_server([stats, {"count": 3}, ids], [])).partitions(window=50))
    assert plan == [{"oid_min": "1", "oid_max": "51"}, {"oid_min": "51", "oid_max": "101"}]
    with pytest.raises(StateConfigError, match="id list refused"):
        list(cls(_fake_server([{"error": {"code": 400}}, ids], [])).partitions())


def test_address_rows_are_normalized_value_objects() -> None:
    from equity.adapters.state_parcels import normalized_address

    a = normalized_address("12 Main St.", "Morgantown", "wv", "26505")
    b = normalized_address("12 MAIN ST", "MORGANTOWN", "WV", "26505")
    assert a == b  # same key, same content: re-loads never conflict
    assert normalized_address(None, None, "WV", None) is None


def test_fixed_filter_and_deed_ref(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "deed_ref": "DREF", "total_value": "TV",
              "tax_year": {"const": 2025}}  # fmt: skip
    pattern = r"(?P<book>\d+)\s*[-/]\s*(?P<page>\d+)"
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, filter="ROLL_YEAR = 2026",
                                       deed_ref_pattern=pattern)))  # fmt: skip
    a = cls()
    assert a.where(FetchRequest({"county_fips": "061"})) == "(ROLL_YEAR = 2026) AND (CO='061')"
    out = _rows(
        cls,
        [
            {"OID": 1, "PID": "1", "CO": "061", "OWN": "X", "DREF": "282 - 520", "TV": 1},
            {"OID": 2, "PID": "2", "CO": "061", "OWN": "Y", "DREF": "see plat", "TV": 1},
        ],
    )
    snaps = {r["parcel_uid"]: (r["deed_book"], r["deed_page"]) for t, r in out
             if t == "owner_snapshot"}  # fmt: skip
    assert snaps == {"54061-1": ("282", "520"), "54061-2": (None, None)}
    seen: list[str] = []
    stats = {"features": [{"attributes": {"lo": 1, "hi": 2}}]}
    named = adapter_for(load_config(_cfg(tmp_path, county={"constant": "061"},
                                         filter="ROLL_YEAR = 2026")))  # fmt: skip
    list(named(_fake_server([stats, {"count": 2}], seen)).partitions())
    assert all("ROLL_YEAR" in u for u in seen)


def test_nc_deed_ref_reads_only_a_full_book_and_page() -> None:
    cfg = load_config(Path("config/states/nc.yaml"))
    assert cfg.fields["deed_ref"] == "sourceref" and cfg.deed_ref_pattern is not None
    a = adapter_for(cfg)()
    got = [a._deed({"sourceref": ref}) for ref in (
        "Deed Book/Page 003893/02370", "Deed Book/Page 003322/00044",
        "Deed Book/Page 000000/00000", "Deed Book/Page 001841/00000",
        "Deed Book/Page 0/730", "Deed Book/Page /", "Deed Book/Page 0111DC/000236",
        "Deed Book/Page 757/30", "Deed Book and Page 5050481", "Deed Book and Page 50504811",
        "Deed Book and Page 5050000", "Deed Book and Page 0", "37155_931070971300", "",
        None)]  # fmt: skip
    none = (None, None)
    assert got == [("3893", "2370"), ("3322", "44"), *[none] * 5, ("757", "30"),
                   ("505", "481"), *[none] * 6]  # fmt: skip


def test_ms_deed_ref_reads_only_a_plain_book_and_page() -> None:
    cfg = load_config(Path("config/states/ms.yaml"))
    assert cfg.fields["deed_ref"] == "DEEDREF" and cfg.deed_ref_pattern is not None
    a = adapter_for(cfg)()
    got = [a._deed({"DEEDREF": ref}) for ref in (
        "815 - 635", "0815 - 0035", "99A - 635", "AA12 - 100", "WB -", " -", "0 - 0",
        "815 - 0", "12-3-45", "2012 - 1234", "", None, "1026 - 7")]  # fmt: skip
    assert got == [("815", "635"), ("815", "35"), *[(None, None)] * 10, ("1026", "7")]


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"fields": {"parcel_id": "P", "deed_ref": "D"}}, "needs deed_ref_pattern"),
        ({"fields": {"parcel_id": "P", "deed_ref": "D"}, "deed_ref_pattern": r"(\d+)"},
         "named"),
    ],
)  # fmt: skip
def test_deed_ref_validation(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises(StateConfigError, match=message):
        load_config(_cfg(tmp_path, **over))


def test_id_range_error_is_reported(tmp_path: Path) -> None:
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        return 200, b'{"error":{"code":400,"message":"Invalid field"}}', "application/json"

    named = adapter_for(load_config(_cfg(tmp_path, county={"field": "C", "format": "name"})))
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    with pytest.raises(StateConfigError, match="id range for"):
        list(named(client).partitions())


def test_refused_statistics_fall_back_to_the_id_list(tmp_path: Path) -> None:
    """MARIS (Mississippi) answers 400 to outStatistics but serves returnIdsOnly."""
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "outStatistics" in url:
            body: dict[str, Any] = {"error": {"code": 400, "message": "Unable to complete"}}
        else:
            body = {"objectIdFieldName": "OID", "objectIds": [9, 0, 1, 2, 3, 4, 5, 6, 7, 8]}
        return 200, json.dumps(body).encode(), "application/json"

    cfg = load_config(_cfg(tmp_path, partition_window=4))
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    assert list(adapter_for(cfg)(client).partitions()) == [
        {"oid_min": "0", "oid_max": "4"},
        {"oid_min": "4", "oid_max": "8"},
        {"oid_min": "8", "oid_max": "10"}]  # fmt: skip


def test_null_statistics_fall_back_to_the_id_list(tmp_path: Path) -> None:
    """Montgomery MD once answered outStatistics with null LO/HI; the id list still worked."""
    from collections.abc import Mapping as _M

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: _M[str, str], timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("robots.txt"):
            return 404, b"", ""
        if "outStatistics" in url:
            body: dict[str, Any] = {"features": [{"attributes": {"LO": None, "HI": None}}]}
        else:
            body = {"objectIdFieldName": "OID", "objectIds": [5, 1, 2]}
        return 200, json.dumps(body).encode(), "application/json"

    cfg = load_config(_cfg(tmp_path, partition_window=4))
    client = PoliteClient(min_interval_s=0, transport=transport, sleep=lambda s: None)
    assert list(adapter_for(cfg)(client).partitions()) == [{"oid_min": "1", "oid_max": "6"}]


def test_homestead_values() -> None:
    from equity.adapters.state_parcels import parse_homestead

    assert [parse_homestead(v) for v in ("Yes", "Y", "Homestead", "1", 7500, "$25,000.00")] == [
        True
    ] * 6
    assert [parse_homestead(v) for v in ("No", "NOT ENROLLED", "Non-Homestead", "0", 0)] == [
        False
    ] * 5
    assert [parse_homestead(v) for v in (None, "", "None", "S1", "SENIOR")] == [None] * 5


def test_situs_owner_type_and_homestead_reach_the_rows(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "situs_line1": ["NUM", "ST"],
              "situs_city": "SC", "situs_zip": "SZ", "owner_type": "OT", "homestead": "HX",
              "total_value": "TV", "tax_year": {"const": 2026}}  # fmt: skip
    a = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"})))()
    body = {"attributes": [
        {"OID": 1, "PID": "1", "OWN": "ANN LEE", "NUM": "12", "ST": "MAIN ST", "SC": "Elkins",
         "SZ": "26241-1234", "OT": "Individual", "HX": "Y", "TV": 100},
        {"OID": 2, "PID": "2", "OWN": "B LLC", "NUM": None, "ST": None, "TV": 5}]}  # fmt: skip
    f = Fetched("zz.test.parcels", "https://x.test/FeatureServer/0/query", AT, 200,
                json.dumps(body).encode(), "")  # fmt: skip
    rows = list(a.normalize(f))
    parcels = {r.row["parid_raw"]: r.row for r in rows if r.table == "parcel"}
    addrs = {r.row["address_id"]: r.row for r in rows if r.table == "address"}
    situs = addrs[parcels["1"]["situs_address_id"]]
    assert (situs["line1"], situs["city"], situs["state"], situs["zip5"]) == (
        "12 MAIN ST", "ELKINS", "WV", "26241")  # fmt: skip
    assert parcels["2"]["situs_address_id"] is None
    owners = {r.row["parcel_uid"]: r.row for r in rows if r.table == "owner_snapshot"}
    assert owners["54001-1"]["owner_type"] == "Individual"
    hx = {r.row["parcel_uid"]: r.row["homestead"] for r in rows if r.table == "parcel_assessment"}
    assert hx == {"54001-1": True, "54001-2": None}
    full = adapter_for(load_config(_cfg(tmp_path, fields={"parcel_id": "PID",
                                                          "situs_full": "SF"})))()  # fmt: skip
    assert full._situs({"SF": "5 OAK RD, ELKINS, WV 26241"})["line1"] == "5 OAK RD"
    assert full._situs({"SF": None}) is None


def test_land_use_and_zoning_reach_the_parcel_rows(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "land_use_code": "LUC", "land_use_desc": "LUD", "zoning": "ZN"}
    a = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"})))
    out = _rows(a, [{"OID": 1, "PID": "1", "LUC": "0100", "LUD": " Single Family ", "ZN": "R-1"},
                    {"OID": 2, "PID": "2", "LUC": "", "LUD": None}])  # fmt: skip
    parcels = {r["parid_raw"]: r for t, r in out if t == "parcel"}
    assert (
        parcels["1"]["land_use_code"],
        parcels["1"]["land_use_desc"],
        parcels["1"]["zoning"],
    ) == ("0100", "Single Family", "R-1")
    assert (
        parcels["2"]["land_use_code"],
        parcels["2"]["land_use_desc"],
        parcels["2"]["zoning"],
    ) == (None, None, None)


def test_building_facts_reach_the_parcel_rows(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "tax_year": "TY", "year_built": "YB", "living_sqft": "LA",
              "residential_units": "U", "land_sqft": "LS", "building_count": "BC"}  # fmt: skip
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"}))
    assert {"YB", "LA", "U"} <= set(cfg.source_fields)
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "TY": "2026", "YB": 1964, "LA": 3734.4, "U": "2", "LS": 8712,
         "BC": 1},
        {"OID": 2, "PID": "2", "TY": "2026", "YB": 0, "LA": 0, "U": "1.5", "LS": -5,
         "BC": None},
        {"OID": 3, "PID": "3", "TY": "2026", "YB": 2028}])  # fmt: skip
    parcels = {r["parid_raw"]: r for t, r in out if t == "parcel"}
    cols = ("year_built", "living_sqft", "residential_units", "land_sqft", "building_count")
    assert tuple(parcels["1"][c] for c in cols) == (1964, 3734, 2, 8712, 1)
    assert tuple(parcels["2"][c] for c in cols) == (None, 0, None, None, None)
    assert parcels["3"]["year_built"] is None  # later than the roll year + 1
    assert parcels["3"]["census_block"] is None  # not mapped


def test_owner_name_parts_in_separate_fields_are_joined(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": {"join": ["LAST", "FIRST"]}, "mail_line1": "M1"}
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"}))
    assert {"LAST", "FIRST"} <= set(cfg.source_fields)
    assert {"LAST", "FIRST", "M1"} <= set(cfg.pii_fields)  # pseudonymized in fixtures
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "LAST": "LEE", "FIRST": " ANN  B "},
        {"OID": 2, "PID": "2", "LAST": "ACME HOLDINGS LLC", "FIRST": ""},
        {"OID": 3, "PID": "3", "LAST": "", "FIRST": None}])  # fmt: skip
    owners = {r["parcel_uid"]: r for t, r in out if t == "owner_snapshot"}
    names = {r["party_id"]: r["raw_name"] for t, r in out if t == "party"}
    assert sorted(names.values()) == ["ACME HOLDINGS LLC", "LEE ANN B"]
    assert "54001-3" not in owners


def test_line_city_zip_situs_form_splits_after_the_street_suffix(tmp_path: Path) -> None:
    from equity.adapters.state_parcels import parse_line_city_zip

    assert parse_line_city_zip("100 TEST RD PEEBLES 45660") == ("100 TEST RD", "PEEBLES", "45660")
    assert parse_line_city_zip("123 MAIN ST ST MARYS 45885") == ("123 MAIN ST", "ST MARYS", "45885")
    assert parse_line_city_zip("9 ST CLAIR AVE CLEVELAND 44114")[:2] == ("9 ST CLAIR AVE",
                                                                        "CLEVELAND")  # fmt: skip
    assert parse_line_city_zip("55 OAK ST APT 2 DAYTON 45402")[0] == "55 OAK ST APT 2"
    assert parse_line_city_zip("102 TEST RD") == ("102 TEST RD", None, None)
    assert parse_line_city_zip("8 PARK CENTER 43000") == ("8 PARK CENTER", None, "43000")
    fields = {"parcel_id": "PID", "situs_full": "SF"}
    with_form = adapter_for(load_config(_cfg(tmp_path, fields=fields, situs_form="line_city_zip",
                                             county={"constant": "001"})))()  # fmt: skip
    assert with_form._situs({"SF": "100 TEST RD PEEBLES 45660"})["zip5"] == "45660"
    plain = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"})))()
    assert plain._situs({"SF": "100 TEST RD PEEBLES 45660"})["zip5"] is None  # opt-in only


def test_doubled_house_number_is_read_once_and_scrubbed(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_line1": {"undouble": "MAIL"}}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"})))
    assert "MAIL" in cls.config.source_fields and "MAIL" in cls.pii_fields
    lines = {"100 100 N TEST ST": "100 N TEST ST", " PO BOX 653": "PO BOX 653",
             "12 125 OAK LN": "12 125 OAK LN", "5A 5A ELM ST": "5A ELM ST"}  # fmt: skip
    for given, want in lines.items():
        rows = _rows(cls, [{"OID": 1, "PID": "1", "OWN": "TESTOWNER A", "MAIL": given}])
        assert [r["line1"] for t, r in rows if t == "address"] == [want]


def test_part_of_reads_one_piece_of_an_address_column(tmp_path: Path) -> None:
    """Bayamon prints street, state, country and ZIP in one column."""
    tail = r"(?:,\s*PR\s*,(?:[^,]*,)?\s*[\d-]*)?\s*$"
    fields = {"parcel_id": "PID", "owner1": "OWN",
              "mail_line1": {"part_of": "MAIL", "pattern": r"^(.*?)" + tail},
              "mail_zip": {"part_of": "MAIL", "pattern": r"(\d{5}(?:-\d{4})?)-?\s*$"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"})))
    assert "MAIL" in cls.config.source_fields and "MAIL" in cls.pii_fields
    for given, line, zip5 in (
        ("URB TEST, 5 TEST ST, PR, Puerto Rico, 00956-", "URB TEST 5 TEST ST", "00956"),
        ("PO BOX 12, PR, 00960-0012", "PO BOX 12", "00960"),
        ("9 TEST ST", "9 TEST ST", None),
    ):
        rows = _rows(cls, [{"OID": 1, "PID": "1", "OWN": "TESTOWNER A", "MAIL": given}])
        assert [(r["line1"], r["zip5"]) for t, r in rows if t == "address"] == [(line, zip5)]


def test_part_of_needs_one_group(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": {"part_of": "OWN", "pattern": "x"}}
    with pytest.raises(StateConfigError, match="one group"):
        load_config(_cfg(tmp_path, fields=fields))


def test_a_whole_number_column_keeps_its_digits(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "situs_line1": ["NO", "ST"]}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "001"})))
    situs = cls()._situs({"NO": 2106.0, "ST": "PULASKI HWY"})
    assert situs is not None and situs["line1"] == "2106 PULASKI HWY"


@pytest.mark.parametrize(("text", "expected"), [
    ("100 TWP RD 12 ASHLAND OH 44805", ("100 TWP RD 12", "ASHLAND", "OH", "44805")),
    ("100 N. US ROUTE 23 S WAVERLY OH 45690", ("100 N. US ROUTE 23 S", "WAVERLY", "OH", "45690")),
    ("20 ST RT 36 APT 2 URBANA OH 43078", ("20 ST RT 36 APT 2", "URBANA", "OH", "43078")),
    ("PO BOX 126 CALEDONIA OH 43314-0126", ("PO BOX 126", "CALEDONIA", "OH", "43314")),
    ("8 OAK VIEW RD CELINA OH 45822", ("8 OAK VIEW RD", "CELINA", "OH", "45822")),
    ("5 MAIN ST 716A CELINA OH 45822", ("5 MAIN ST 716A", "CELINA", "OH", "45822")),
])  # fmt: skip
def test_no_city_starts_with_a_road_or_box_number(
    text: str, expected: tuple[str, str, str, str]
) -> None:
    from equity.adapters.state_parcels import parse_line_city_state_zip

    line, city, st, zip5 = parse_line_city_state_zip(text)
    assert (line, city, st, zip5) == expected


def test_a_situs_that_ends_in_the_state_without_a_zip_is_split() -> None:
    from equity.adapters.state_parcels import parse_line_city_state_zip

    assert parse_line_city_state_zip("7 LAKE RD CELINA OH", "OH") == (
        "7 LAKE RD", "CELINA", "OH", None)  # fmt: skip
    assert parse_line_city_state_zip("100 COUNTY RD 12 OH", "OH") == (
        "100 COUNTY RD 12", None, "OH", None)  # fmt: skip
    assert parse_line_city_state_zip("7 LAKE RD OH", "OH") == ("7 LAKE RD", None, "OH", None)
    assert parse_line_city_state_zip("7 LAKE RD OH") == ("7 LAKE RD OH", None, None, None)


def test_line_csz_mail_form_reads_a_city_with_no_comma_before_the_state(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN", "mail_full": "MF"}
    text = "12-345 COUNTY ROAD Z, NAPOLEON OH 43545"
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, mail_form="line_csz")))
    row = {"OID": 1, "PID": "1", "CO": "061", "OWN": "TESTER ANN"}
    got = [r for t, r in _rows(cls, [{**row, "MF": text}]) if t == "address"]
    assert [(r["line1"], r["city"], r["state"], r["zip5"]) for r in got] == [
        ("12 345 COUNTY ROAD Z", "NAPOLEON", "OH", "43545")]  # fmt: skip
    # no ZIP after the last comma: the whole text stays on the line, nothing is guessed
    odd = [r for t, r in _rows(cls, [{**row, "MF": "PO BOX 1, C/O BANK"}]) if t == "address"]
    assert (odd[0]["city"], odd[0]["zip5"]) == (None, None) and "BANK" in odd[0]["line1"]
    plain = adapter_for(load_config(_cfg(tmp_path, fields=fields)))  # opt-in only
    assert [r["zip5"] for t, r in _rows(plain, [{**row, "MF": text}]) if t == "address"] == [None]
    with pytest.raises(StateConfigError, match="mail_form"):
        load_config(_cfg(tmp_path, fields=fields, mail_form="other"))


def test_columns_listed_for_a_pii_field_are_all_pii(tmp_path: Path) -> None:
    """situs_line1: [A1, A2] joins two columns; both must be scrubbed from fixtures."""
    fields = {"parcel_id": "PID", "owner1": "OWN", "situs_line1": ["A1", "A2"],
              "total_value": "TV", "tax_year": {"const": 2025}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"OWN", "A1", "A2"} <= set(cls.pii_fields)


def test_first_of_and_match_columns_of_a_pii_field_are_all_pii(tmp_path: Path) -> None:
    """mail_line1 from {first_of: [M2, M1]} or owner1 from {match: [...]} scrubs every column."""
    fields = {"parcel_id": "PID", "owner1": {"match": ["O1", "O2"], "pattern": "([A-Z ]+)"},
              "mail_line1": {"first_of": ["M2", "M1"]},
              "total_value": "TV", "tax_year": {"const": 2025}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"O1", "O2", "M1", "M2"} <= set(cls.pii_fields)


def test_values_without_a_tax_year_are_refused(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "total_value": "TV"}
    with pytest.raises(StateConfigError, match="need fields"):
        load_config(_cfg(tmp_path, fields=fields))
    fields["tax_year"] = {"as_retrieved": "yes"}  # type: ignore[assignment]
    with pytest.raises(StateConfigError, match="as_retrieved must be true"):
        load_config(_cfg(tmp_path, fields=fields))


def test_as_retrieved_records_values_on_the_retrieval_date(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "total_value": "TV", "tax_year": {"as_retrieved": True}}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "TV": "250000"},
                      {"OID": 2, "PID": "2", "CO": "061", "TV": None}])  # fmt: skip
    rows = [r for t, r in out if t == "parcel_assessment"]
    assert [(r["parcel_uid"], r["tax_year"], r["valid_from"], r["appraised_total"])
            for r in rows] == [("54061-1", 2026, date(2026, 11, 15), "250000.00")]  # fmt: skip


def test_first_of_columns_of_a_name_or_street_are_pii(tmp_path: Path) -> None:
    fields = {"parcel_id": "PIN", "owner1": "OWN", "mail_line1": {"first_of": ["ADDR", "ADDR1"]}}
    cfg = load_config(_cfg(tmp_path, fields=fields))
    assert {"OWN", "ADDR", "ADDR1"} <= set(cfg.pii_fields)
    assert "PIN" not in cfg.pii_fields


def test_part_of_reads_a_piece_of_a_column(tmp_path: Path) -> None:
    fields = {"parcel_id": "PIN", "owner1": "OWN", "mail_line1": "ADDR",
              "mail_city": {"part_of": "TOWN", "pattern": r"^(.+?)\s+[A-Za-z]{2}$"},
              "mail_state": {"part_of": "TOWN", "pattern": r"\s([A-Za-z]{2})$"},
              "mail_zip": {"part_of": "ZIP", "pattern": r"^0(?!00000)([0-9]{5})0*$"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"TOWN", "ZIP"} <= set(cls.fields)
    out = _rows(cls, [{"OID": 1, "PIN": "1", "CO": "061", "OWN": "A", "ADDR": "1 TEST ST",
                       "TOWN": "TESTVILLE SC", "ZIP": "0299070000"},
                      {"OID": 2, "PIN": "2", "CO": "061", "OWN": "B", "ADDR": "2 TEST ST",
                       "TOWN": None, "ZIP": "0000000000"}])  # fmt: skip
    mail = [(r["city"], r["state"], r["zip5"]) for t, r in out if t == "address"]
    assert ("TESTVILLE", "SC", "29907") in mail
    assert all(z != "00000" for _, _, z in mail)


def test_first_of_takes_the_first_non_empty_column(tmp_path: Path) -> None:
    fields = {"parcel_id": {"first_of": ["PROP", "GEO"]}, "owner1": "OWN"}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"PROP", "GEO"} <= set(cls.fields)
    rows = [{"OID": 1, "PROP": " ", "GEO": "G-7", "CO": "061", "OWN": "A"},
            {"OID": 2, "PROP": "P-8", "GEO": "G-8", "CO": "061", "OWN": "B"}]  # fmt: skip
    out = _rows(cls, rows)
    assert sorted(r["parcel_uid"] for t, r in out if t == "parcel") == ["54061-G-7", "54061-P-8"]


def test_first_of_beside_never_mixes_two_peoples_addresses(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "owner1": "OWN",
              "mail_line1": {"first_of": ["O1", "M1"], "beside": ["O2", "M2"]},
              "mail_city_state_zip": {"first_of": ["O2", "M2"], "beside": ["O1", "M1"]},
              }  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"O1", "O2", "M1", "M2"} <= set(cls.fields)
    row = {"CO": "061", "OWN": "X", "M1": "9 BILL ST", "M2": "BILLTOWN IL 61349"}
    out = _rows(cls, [
        {**row, "OID": 1, "PID": "1", "O1": "1 MAIN ST", "O2": "ANYTOWN IL 61021"},
        {**row, "OID": 2, "PID": "2", "O1": "2 OAK ST", "O2": " "},
        {**row, "OID": 3, "PID": "3", "O1": "", "O2": "ANYTOWN IL 61021"},
        {**row, "OID": 4, "PID": "4", "O1": "", "O2": "", "M2": None},
    ])  # fmt: skip
    lines = [(r["line1"], r["city"], r["zip5"]) for t, r in out if t == "address"]
    assert Counter(lines) == {("1 MAIN ST", "ANYTOWN", "61021"): 1,
                              ("9 BILL ST", "BILLTOWN", "61349"): 2}  # fmt: skip


def test_match_reads_an_id_in_another_sources_form(tmp_path: Path) -> None:
    fields = {"parcel_id": {"match": "ACCT", "pattern": "R0*([1-9][0-9]*)U?"}, "owner1": "OWN"}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert "ACCT" in cls.fields
    rows = [{"OID": 1, "ACCT": "R000012345", "CO": "061", "OWN": "A"},
            {"OID": 2, "ACCT": " R269207 ", "CO": "061", "OWN": "B"},
            {"OID": 3, "ACCT": "R000097118U", "CO": "061", "OWN": "C"},
            {"OID": 4, "ACCT": "M000012346", "CO": "061", "OWN": "D"},  # no match: no parcel
            {"OID": 5, "ACCT": "R0000123456X", "CO": "061", "OWN": "E"},  # not a full match
            {"OID": 6, "ACCT": None, "CO": "061", "OWN": "F"}]  # fmt: skip
    out = _rows(cls, rows)
    uids = sorted(r["parcel_uid"] for t, r in out if t == "parcel")
    assert uids == ["54061-12345", "54061-269207", "54061-97118"]
    for spec, msg in (
        ({"match": "ACCT"}, "needs a field and a pattern"),
        ({"match": "", "pattern": "(x)"}, "needs a field and a pattern"),
        ({"match": "ACCT", "pattern": "R0*[0-9]+"}, "exactly one group"),
        ({"match": "ACCT", "pattern": "(R)(0*)"}, "exactly one group"),
        ({"match": "ACCT", "pattern": "(R"}, r"parcel_id\.pattern:"),
    ):
        with pytest.raises(StateConfigError, match=msg):
            load_config(_cfg(tmp_path, fields={"parcel_id": spec}))


def test_match_over_a_list_of_columns_takes_the_first_full_match(tmp_path: Path) -> None:
    fields = {"parcel_id": {"match": ["NUM", "VOL"], "pattern": "([0-9]{6})"}, "owner1": "OWN"}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    assert {"NUM", "VOL"} <= set(cls.fields)
    rows = [{"OID": 1, "NUM": "123456", "VOL": "654321", "CO": "061", "OWN": "A"},
            {"OID": 2, "NUM": "0", "VOL": "222222", "CO": "061", "OWN": "B"},  # NUM no match
            {"OID": 3, "NUM": None, "VOL": "1234", "CO": "061", "OWN": "C"}]  # fmt: skip
    uids = sorted(r["parcel_uid"] for t, r in _rows(cls, rows) if t == "parcel")
    assert uids == ["54061-123456", "54061-222222"]
    for bad in ([], ["NUM", ""], ["NUM", 3]):
        with pytest.raises(StateConfigError, match="needs a field and a pattern"):
            load_config(_cfg(tmp_path, fields={"parcel_id": {"match": bad, "pattern": "(x)"}}))


def test_nyc_bbl10_builds_the_acris_parcel_key() -> None:
    from equity.adapters.liens import BOROUGHS
    from equity.adapters.state_parcels import NYC_SWIS, nyc_parcel_id

    assert nyc_parcel_id("2044810081") == "6001002044810081"
    assert nyc_parcel_id(1000010001) == "6201001000010001"
    assert [nyc_parcel_id(v) for v in ("", None, "6044810081", "2000000081", "20448100")] == [
        None
    ] * 5
    # the same borough -> SWIS prefixes the NYC lien and deed sources use
    assert {b: BOROUGHS[b][1] for b in NYC_SWIS} == NYC_SWIS


def test_parse_ymd_reads_only_real_eight_digit_dates() -> None:
    from equity.adapters.state_parcels import parse_ymd

    assert parse_ymd("20130410") == parse_ymd(20130410) == date(2013, 4, 10)
    assert [parse_ymd(v) for v in (None, "", 0, "2013041", "20130230", "2013-04-10")] == [None] * 6


def test_parse_mmddyy_uses_the_configured_century_pivot() -> None:
    from equity.adapters.state_parcels import parse_mmddyy

    assert parse_mmddyy("122019", 40) == date(2019, 12, 20)
    assert parse_mmddyy("081766", 40) == date(1966, 8, 17)
    assert parse_mmddyy("010140", 40) == date(1940, 1, 1)  # YY == pivot is 19YY
    assert parse_mmddyy("010139", 40) == date(2039, 1, 1)
    assert parse_mmddyy("081766", 70) == date(2066, 8, 17)  # the pivot, not the row, decides
    for bad in ("000000", "023021", "13011", "1301x9", "", None, "2019-12-20"):
        assert parse_mmddyy(bad, 40) is None


def test_parse_yymmdd_uses_the_configured_century_pivot() -> None:
    from equity.adapters.state_parcels import parse_yymmdd

    assert parse_yymmdd("220929", 40) == date(2022, 9, 29)
    assert parse_yymmdd("000511", 40) == date(2000, 5, 11)  # year 00 is a real year
    assert parse_yymmdd("660817", 40) == date(1966, 8, 17)
    assert parse_yymmdd("400101", 40) == date(1940, 1, 1)  # YY == pivot is 19YY
    assert parse_yymmdd("391231", 40) == date(2039, 12, 31)
    assert parse_yymmdd("660817", 70) == date(2066, 8, 17)  # the pivot, not the row, decides
    assert parse_yymmdd("990101", 100) == date(2099, 1, 1)
    assert parse_yymmdd("000101", 0) == date(1900, 1, 1)
    for bad in ("000000", "221329", "220931", "220229", "220900", "22092", "2209290",
                "22O929", "", " ", None, "NULL", "2022-09-29"):  # fmt: skip
        assert parse_yymmdd(bad, 40) is None


def test_parse_yyyymmdd() -> None:
    from equity.adapters.state_parcels import parse_yyyymmdd

    assert parse_yyyymmdd("20220929") == date(2022, 9, 29)
    assert parse_yyyymmdd(20220929) == date(2022, 9, 29)
    assert parse_yyyymmdd(20220929.0) == date(2022, 9, 29)
    assert parse_yyyymmdd(" 19991222 ") == date(1999, 12, 22)
    assert parse_yyyymmdd("20240229") == date(2024, 2, 29)
    for bad in (
        "00000000",
        0,
        "20221329",
        "20220931",
        "20230229",
        "20220900",
        "2022092",
        "202209290",
        "00010101",
        "2022-09-29",
        20220929.5,
        True,
        "",
        None,
        "NULL",
    ):
        assert parse_yyyymmdd(bad) is None


def test_parse_mdyyyy() -> None:
    from equity.adapters.state_parcels import parse_mdyyyy

    assert parse_mdyyyy("9/29/2022") == date(2022, 9, 29)
    assert parse_mdyyyy("09/02/2022") == date(2022, 9, 2)
    assert parse_mdyyyy(" 2/29/2024 ") == date(2024, 2, 29)
    assert parse_mdyyyy("9/29/2022 12:00:00 AM") == date(2022, 9, 29)  # time ignored
    assert parse_mdyyyy("09/29/2022 3:15 pm") == date(2022, 9, 29)
    assert parse_mdyyyy("1/1/1900") == date(1900, 1, 1)  # placeholders: deed_date_min
    assert parse_mdyyyy("9-29-2022") == date(2022, 9, 29)  # '-' both times (PACS exports)
    assert parse_mdyyyy("04-20-1997") == date(1997, 4, 20)
    for bad in (
        "13/01/2022",  # month 13
        "0/10/2022",
        "9/31/2022",  # no such day
        "2/29/2023",
        "9/0/2022",
        "9/29/22",  # two-digit year
        "9/29/022",
        "9/29/0999",
        "00/00/0000",
        "9/29-2022",  # mixed separators
        "9-29/2022",
        "9-29-22",
        "2022-09-29",
        "9/29/2022 noon",
        "9/29/2022 12:00:00",  # a time without AM/PM is not this form
        "",
        " ",
        None,
        "NULL",
        20220929,
    ):
        assert parse_mdyyyy(bad) is None, bad


def test_parse_mmddyyyy() -> None:
    from equity.adapters.state_parcels import parse_mmddyyyy

    assert parse_mmddyyyy("09292022") == date(2022, 9, 29)
    assert parse_mmddyyyy(" 02292024 ") == date(2024, 2, 29)
    assert parse_mmddyyyy("01011900") == date(1900, 1, 1)  # placeholders: deed_date_min
    for bad in ("13012022", "09312022", "02292023", "00000000", "09290999", "9292022",
                "092920221", "20220929", "9/29/2022", "", None, 9292022):  # fmt: skip
        assert parse_mmddyyyy(bad) is None, bad


def test_mmddyyyy_deed_dates_are_read(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_number": "DOC", "deed_date": {"mmddyyyy": "DD"}}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"})))
    out = _rows(cls, [{"OID": 1, "PID": "1", "DOC": "2022-5", "DD": "09292022"},
                      {"OID": 2, "PID": "2", "DOC": "2022-6", "DD": "9/29/2022"}])  # fmt: skip
    assert [r["recorded_on"] for t, r in out if t == "instrument"] == [date(2022, 9, 29)]


def test_parse_ymd_parts() -> None:
    from equity.adapters.state_parcels import parse_ymd_parts

    assert parse_ymd_parts(2022, 4, 11) == date(2022, 4, 11)
    assert parse_ymd_parts("2022", "04", " 11 ") == date(2022, 4, 11)
    assert parse_ymd_parts(2022.0, 4.0, 11.0) == date(2022, 4, 11)
    for bad in (
        (None, 4, 11),
        (2022, None, 11),
        (2022, 4, None),
        (22, 4, 11),
        (2023, 2, 29),
        (2022, 13, 1),
        (2022, 0, 1),
        ("2022", "4a", "1"),
        (True, 4, 11),
        (0, 0, 0),
    ):
        assert parse_ymd_parts(*bad) is None, bad


def test_ymd_parts_deed_dates_are_read(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG",
              "deed_date": {"ymd_parts": ["YY", "MM", "DD"]}}  # fmt: skip
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"}))
    assert {"YY", "MM", "DD"} <= set(cfg.source_fields)
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "BK": "2770", "PG": "0431", "YY": 2022, "MM": 4, "DD": 11},
        {"OID": 2, "PID": "2", "BK": "369U", "PG": "327", "YY": None, "MM": None, "DD": None},
        {"OID": 3, "PID": "3", "BK": "12", "PG": "3", "YY": 2023, "MM": 2, "DD": 29},
    ])  # fmt: skip
    assert [(r["book"], r["recorded_on"]) for t, r in out if t == "instrument"] == [
        ("2770", date(2022, 4, 11))
    ]
    for bad in (
        {"ymd_parts": ["YY", "MM"]},
        {"ymd_parts": "YY"},
        {"ymd_parts": ["YY", "MM", "DD"], "century_pivot": 40},
    ):
        with pytest.raises(StateConfigError, match="ymd_parts"):
            load_config(
                _cfg(tmp_path, fields={**fields, "deed_date": bad}, county={"constant": "061"})
            )


def test_century_year() -> None:
    from equity.adapters.state_parcels import century_year

    assert century_year(20, 16) == 2016
    assert century_year("19", "05") == 1905
    assert century_year(20.0, 0) == 2000
    for bad in ((None, 16), (20, None), (20, 100), (20, -1), ("2O", 16)):
        assert century_year(*bad) is None, bad


def test_ymd_parts_century_year_deed_dates(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG",
              "deed_date": {"ymd_parts": [["CN", "YR"], "MO", "DA"]}}  # fmt: skip
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"}))
    assert {"CN", "YR", "MO", "DA"} <= set(cfg.source_fields)
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "BK": "1042", "PG": "930", "CN": 20, "YR": 15, "MO": 4, "DA": 24},
        {"OID": 2, "PID": "2", "BK": "548", "PG": "22", "CN": 19, "YR": 89, "MO": 10, "DA": 1},
        {"OID": 3, "PID": "3", "BK": "12", "PG": "3", "CN": 2, "YR": 5, "MO": 1, "DA": 29},  # 205
        {"OID": 4, "PID": "4", "BK": "12", "PG": "4", "CN": 0, "YR": 0, "MO": 0, "DA": 0},
        {"OID": 5, "PID": "5", "BK": "12", "PG": "5", "CN": 20, "YR": 106, "MO": 1, "DA": 2},
    ])  # fmt: skip
    assert [(r["book"], r["recorded_on"]) for t, r in out if t == "instrument"] == [
        ("1042", date(2015, 4, 24)),
        ("548", date(1989, 10, 1)),
    ]
    for bad in (
        {"ymd_parts": [["CN"], "MO", "DA"]},
        {"ymd_parts": [["CN", 1], "MO", "DA"]},
        {"ymd_parts": [["CN", "YR"], ["MO"], "DA"]},
    ):
        with pytest.raises(StateConfigError, match="ymd_parts"):
            load_config(
                _cfg(tmp_path, fields={**fields, "deed_date": bad}, county={"constant": "061"})
            )


def test_deed_date_exclude_drops_stand_in_dates(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG",
              "deed_date": {"mdyyyy": "DD"}}  # fmt: skip
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"},
                           deed_date_exclude=["2000-01-01"]))  # fmt: skip
    assert cfg.deed_date_exclude == frozenset({date(2000, 1, 1)})
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "BK": "2013", "PG": "1472", "DD": "5/29/2013"},
        {"OID": 2, "PID": "2", "BK": "2000", "PG": "15", "DD": "1/1/2000"},  # year-only sale
        {"OID": 3, "PID": "3", "BK": "2000", "PG": "16", "DD": "1/2/2000"},
    ])  # fmt: skip
    assert [r["recorded_on"] for t, r in out if t == "instrument"] == [
        date(2013, 5, 29),
        date(2000, 1, 2),
    ]
    for bad in ("2000-01-01", ["2000-13-01"]):
        with pytest.raises(StateConfigError, match="deed_date_exclude"):
            load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"},
                             deed_date_exclude=bad))  # fmt: skip


def test_mdyyyy_deed_date_config_is_checked(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_number": "DOC", "deed_date": {"mdyyyy": "DD"}}
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"}))
    assert "DD" in cfg.source_fields
    bad = {**fields, "deed_date": {"mdyyyy": "DD", "century_pivot": 40}}
    with pytest.raises(StateConfigError, match="unknown keys"):
        load_config(_cfg(tmp_path, fields=bad, county={"constant": "061"}))


def test_deed_number_pattern_keeps_only_matching_document_types(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_number": "DOC", "deed_book": "BK", "deed_page": "PG",
              "deed_date": {"mdyyyy": "DD"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"},
                                       deed_number_pattern="(WD|QCD) ?[0-9]+")))  # fmt: skip
    out = _rows(cls, [
        {"OID": 1, "PID": "1", "DOC": "WD  12345", "DD": "9/29/2022"},  # spaces collapsed
        {"OID": 2, "PID": "2", "DOC": "QCD99", "DD": "9/29/2022"},
        {"OID": 3, "PID": "3", "DOC": "PLT 12345", "DD": "9/29/2022"},  # a plat: no deed
        {"OID": 4, "PID": "4", "DOC": "SWD 1", "DD": "9/29/2022"},  # prefix not listed
        {"OID": 5, "PID": "5", "DOC": "WD 1 & 2", "DD": "9/29/2022"},  # not a full match
        {"OID": 6, "PID": "6", "DOC": None, "BK": "12", "PG": "3", "DD": "9/29/2022"},
    ])  # fmt: skip
    links = sorted(r["parcel_uid"] for t, r in out if t == "instrument_parcel")
    assert links == ["54061-1", "54061-2"]
    nums = sorted(r["instrument_number"] for t, r in out if t == "instrument")
    assert nums == ["QCD99", "WD 12345"]
    for bad, msg in (("(WD", "deed_number_pattern:"), (5, r"regex for fields\.deed_number")):
        with pytest.raises(StateConfigError, match=msg):
            load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"},
                             deed_number_pattern=bad))  # fmt: skip
    no_number = {k: v for k, v in fields.items() if k != "deed_number"}
    with pytest.raises(StateConfigError, match=r"regex for fields\.deed_number"):
        load_config(_cfg(tmp_path, fields=no_number, county={"constant": "061"},
                         deed_number_pattern="WD"))  # fmt: skip


def test_one_field_writes_book_page_or_number(tmp_path: Path) -> None:
    """Tioga PA: one column holds book/page on older deeds and an instrument number on newer
    ones; deed_ref splits the first form and a match spec reads the second."""
    fields = {"parcel_id": "PID", "deed_ref": "REF",
              "deed_number": {"match": "REF", "pattern": r"(\d{9})"},
              "deed_date": {"mdyyyy": "DD"}}  # fmt: skip
    cfg = load_config(
        _cfg(
            tmp_path,
            fields=fields,
            county={"constant": "061"},
            deed_ref_pattern=r"^(?P<book>\d{1,5})/(?P<page>\d{1,5})$",
        )
    )
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "REF": "202100228", "DD": "9/29/2021"},
        {"OID": 2, "PID": "2", "REF": "0381/0775", "DD": "5/2/1988"},
        {"OID": 3, "PID": "3", "REF": "202000123/45", "DD": "9/29/2020"},  # neither form
        {"OID": 4, "PID": "4", "REF": "0000/0000", "DD": "1/1/1901"},  # zeros: no reference
        {"OID": 5, "PID": "5", "REF": "20210022", "DD": "9/29/2021"},  # eight digits
    ])  # fmt: skip
    assert [(r["instrument_number"], r["book"], r["page"], r["recorded_on"])
            for t, r in out if t == "instrument"] == [
        ("202100228", None, None, date(2021, 9, 29)),
        (None, "0381", "0775", date(1988, 5, 2))]  # fmt: skip
    links = {r["parcel_uid"]: r["evidence"]["deed"] for t, r in out if t == "instrument_parcel"}
    assert links == {"54061-1": "202100228", "54061-2": "0381/0775"}


def test_deed_number_from_reads_one_form_per_era(tmp_path: Path) -> None:
    """Lancaster PA: before the switch the number-like values are book and page run together
    (not a number) and only a separated book-page counts; from the switch only the number
    counts, and an older book-page on a later sale is not that deed's."""
    fields = {"parcel_id": "PID", "deed_ref": "REF",
              "deed_number": {"match": "REF", "pattern": r"(0?\d{7}|\d{11})"},
              "deed_date": {"yyyymmdd": "DD"}}  # fmt: skip
    cfg = load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"},
                           deed_ref_pattern=r"^(?P<book>\d{3,4})[-/](?P<page>\d{1,4})$",
                           deed_number_from="2001-01-01"))  # fmt: skip
    assert cfg.deed_number_from == date(2001, 1, 1)
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "REF": "5626216", "DD": "19980220"},  # run together: nothing
        {"OID": 2, "PID": "2", "REF": "3674-558", "DD": "19930401"},
        {"OID": 3, "PID": "3", "REF": "6510301", "DD": "20010507"},
        {"OID": 4, "PID": "4", "REF": "6270-491", "DD": "20160622"},  # stale book-page
        {"OID": 5, "PID": "5", "REF": "20260003958", "DD": "20261203"},  # after the day read
        {"OID": 6, "PID": "6", "REF": "20250008746", "DD": "20250311"},
    ])  # fmt: skip
    assert sorted((r["instrument_number"] or "", r["book"], r["page"], r["recorded_on"])
                  for t, r in out if t == "instrument") == [
        ("", "3674", "558", date(1993, 4, 1)),
        ("20250008746", None, None, date(2025, 3, 11)),
        ("6510301", None, None, date(2001, 5, 7))]  # fmt: skip
    # A separate book column with a number column: the number wins from the switch on and
    # the book and page are not written with it.
    both = {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG", "deed_number": "DOC",
            "deed_date": {"yyyymmdd": "DD"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=both, county={"constant": "061"},
                                       deed_number_from="1998-12-01")))  # fmt: skip
    out = _rows(cls, [
        {"OID": 1, "PID": "1", "BK": "0758", "PG": "121", "DOC": "200314908", "DD": "20030115"},
        {"OID": 2, "PID": "2", "BK": "1984", "PG": "77", "DOC": "199812345", "DD": "19981102"},
    ])  # fmt: skip
    assert sorted((r["instrument_number"] or "", r["book"], r["page"])
                  for t, r in out if t == "instrument") == [
        ("", "1984", "77"), ("200314908", None, None)]  # fmt: skip
    for over, msg in (({"deed_number_from": "2001-13-01"}, "deed_number_from must be"),
                      ({"deed_number_from": "2001-01-01",
                        "fields": {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG",
                                   "deed_date": {"yyyymmdd": "DD"}}},
                       "deed_number_from needs fields.deed_number")):  # fmt: skip
        with pytest.raises(StateConfigError, match=msg):
            load_config(
                _cfg(
                    tmp_path,
                    **{
                        "fields": fields,
                        "county": {"constant": "061"},
                        "deed_ref_pattern": r"^(?P<book>\d+)-(?P<page>\d+)$",
                        **over,
                    },
                )
            )


def test_parse_yyyy_mmdd() -> None:
    from equity.adapters.state_parcels import parse_yyyy_mmdd

    assert parse_yyyy_mmdd("2021-0817") == date(2021, 8, 17)
    assert parse_yyyy_mmdd(" 2024-0229 ") == date(2024, 2, 29)
    for bad in ("2023-0229", "2021-1301", "2021-0800", "0999-0101", "20210817", "2021-08-17",
                "21-0817", "17-MAR-92", "2021-817", "", " ", None, 20210817):  # fmt: skip
        assert parse_yyyy_mmdd(bad) is None, bad


def test_yyyy_mmdd_deed_dates_are_read(tmp_path: Path) -> None:
    """Fayette PA: SALEDATE 'YYYY-MMDD'; BOOK is eight characters wide, so only a shorter value
    is a whole book and page."""
    fields = {"parcel_id": "PID", "deed_ref": "BOOK", "deed_date": {"yyyy_mmdd": "SD"}}
    cfg = load_config(
        _cfg(
            tmp_path,
            fields=fields,
            county={"constant": "061"},
            deed_ref_pattern=r"^(?=.{1,7}$)RB(?P<book>\d+)-(?P<page>\d+)$",
        )
    )
    assert "SD" in cfg.source_fields
    out = _rows(adapter_for(cfg), [
        {"OID": 1, "PID": "1", "BOOK": "RB651-12", "SD": "1989-0614"},  # eight: may be cut
        {"OID": 2, "PID": "2", "BOOK": "RB942-1", "SD": "1990-0109"},
        {"OID": 3, "PID": "3", "BOOK": "RB94-12", "SD": "2068-0101"},  # after the day read
        {"OID": 4, "PID": "4", "BOOK": "RB95-12", "SD": "17-MAR-92"},
    ])  # fmt: skip
    assert [(r["book"], r["page"], r["recorded_on"]) for t, r in out if t == "instrument"] == [
        ("942", "1", date(1990, 1, 9))
    ]
    with pytest.raises(StateConfigError, match="unknown keys"):
        load_config(
            _cfg(
                tmp_path,
                fields={**fields, "deed_date": {"yyyy_mmdd": "SD", "x": 1}},
                county={"constant": "061"},
                deed_ref_pattern=r"^RB(?P<book>\d+)-(?P<page>\d+)$",
            )
        )


def test_last_deed_book_page_with_yymmdd_and_yyyymmdd_dates(tmp_path: Path) -> None:
    for spec, good, zeros in (({"yymmdd": "DD", "century_pivot": 40}, "220929", "000000"),
                              ({"yyyymmdd": "DD"}, "20220929", "00000000")):  # fmt: skip
        fields = {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG", "deed_date": spec}
        cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"})))
        out = _rows(cls, [
            {"OID": 1, "PID": "1", "BK": "1234", "PG": "56", "DD": good},
            {"OID": 2, "PID": "2", "BK": "1234", "PG": "57", "DD": zeros},  # no date
            {"OID": 3, "PID": "3", "BK": "1234", "PG": "58", "DD": None},
        ])  # fmt: skip
        (inst,) = [r for t, r in out if t == "instrument"]
        assert (inst["book"], inst["page"], inst["recorded_on"]) == (
            "1234",
            "56",
            date(2022, 9, 29),
        )
        (link,) = [r for t, r in out if t == "instrument_parcel"]
        assert link["parcel_uid"] == "54061-1"


def test_last_document_number_and_mmddyy_date_without_owners(tmp_path: Path) -> None:
    fields = {"parcel_id": "PID", "deed_number": "DOC", "deed_type": "DT",
              "deed_date": {"mmddyy": "DD", "century_pivot": 40}}  # fmt: skip
    types = {"1": ["DEED", "Grant deed"], "4": ["OTHER", "Recorded death certificate"]}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, deed_types=types,
                                       county={"constant": "061"})))  # fmt: skip
    out = _rows(cls, [
        {"OID": 1, "PID": "1", "DOC": "597339", "DT": "1", "DD": "122019"},
        {"OID": 2, "PID": "2", "DOC": "065024", "DT": "4", "DD": "031466"},
        {"OID": 3, "PID": "3", "DOC": "111111", "DT": "3", "DD": "122019"},  # unrecorded type
        {"OID": 4, "PID": "4", "DOC": "222222", "DT": " ", "DD": "122019"},  # blank type
        {"OID": 5, "PID": "5", "DOC": "333333", "DT": "1", "DD": "000000"},  # no date
        {"OID": 6, "PID": "6", "DOC": "444444", "DT": "1", "DD": "010139"},  # after the fetch
        {"OID": 7, "PID": "7", "DOC": "000000", "DT": "1", "DD": "122019"},  # no number
    ])  # fmt: skip
    assert not [r for t, r in out if t in ("party", "owner_snapshot")]
    inst = {r["instrument_uid"]: r for t, r in out if t == "instrument"}
    links = {r["parcel_uid"]: r for t, r in out if t == "instrument_parcel"}
    assert sorted(links) == ["54061-1", "54061-2"]
    one, two = inst[links["54061-1"]["instrument_uid"]], inst[links["54061-2"]["instrument_uid"]]
    assert (one["instrument_number"], one["book"], one["doc_type"], one["recorded_on"]) == (
        "597339", None, "DEED", date(2019, 12, 20))  # fmt: skip
    assert one["doc_type_raw"] == "Grant deed (type 1)"
    assert (two["doc_type"], two["recorded_on"]) == ("OTHER", date(1966, 3, 14))
    assert links["54061-1"]["method"] == "assessor_deed_ref"


def test_last_deed_book_page_kept_without_owner_names(tmp_path: Path) -> None:
    """Henrico: book and page, no owner names, dated by an ArcGIS date field."""
    ms = int(datetime(2024, 9, 25, tzinfo=UTC).timestamp() * 1000)
    fields = {"parcel_id": "PID", "deed_book": "BK", "deed_page": "PG",
              "deed_date": {"date_of": "SD"}}  # fmt: skip
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields, county={"constant": "061"},
                                       deed_date_min="1800-01-02",
                                       deed_label="last deed of record")))  # fmt: skip
    placeholder = int(datetime(1800, 1, 1, tzinfo=UTC).timestamp() * 1000)
    out = _rows(cls, [
        {"OID": 1, "PID": "1", "BK": "6600", "PG": "1049", "SD": ms},
        {"OID": 2, "PID": "2", "BK": "0", "PG": "0", "SD": ms},  # zeros: no reference
        {"OID": 3, "PID": "3", "BK": "0330", "PG": "0052", "SD": placeholder},
        {"OID": 4, "PID": "4", "BK": "6600", "PG": None, "SD": ms},  # no page
        {"OID": 5, "PID": "5", "BK": "6600", "PG": "1", "SD": None},  # no date
    ])  # fmt: skip
    (inst,) = [r for t, r in out if t == "instrument"]
    assert (inst["instrument_number"], inst["book"], inst["page"], inst["recorded_on"],
            inst["doc_type"], inst["doc_type_raw"]) == (
        None, "6600", "1049", date(2024, 9, 25), "DEED", "last deed of record")  # fmt: skip
    (link,) = [r for t, r in out if t == "instrument_parcel"]
    assert link["parcel_uid"] == "54061-1"
    assert link["evidence"] == {"parcel": "1", "deed": "6600/1049"}


def test_deed_book_without_deed_date_stays_on_owner_rows_only(tmp_path: Path) -> None:
    """Configs that do not map deed_date write exactly what they wrote before."""
    fields = {"parcel_id": "PID", "owner1": "OWN", "deed_book": "BK", "deed_page": "PG"}
    cls = adapter_for(load_config(_cfg(tmp_path, fields=fields)))
    out = _rows(cls, [{"OID": 1, "PID": "1", "CO": "061", "OWN": "X", "BK": "1", "PG": "2"},
                      {"OID": 2, "PID": "2", "CO": "061", "BK": "3", "PG": "4"}])  # fmt: skip
    assert Counter(t for t, _ in out) == Counter({"source_record": 2, "parcel": 2, "party": 1,
                                                  "owner_snapshot": 1})  # fmt: skip


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"fields": {"parcel_id": "P", "deed_date": {"mmddyy": "D"}}}, "century_pivot"),
        ({"fields": {"parcel_id": "P", "deed_date": {"mmddyy": "D", "century_pivot": 140}}},
         "century_pivot"),
        ({"fields": {"parcel_id": "P", "deed_date": {"dmy": "D"}}}, "deed_date is a field"),
        ({"fields": {"parcel_id": "P", "deed_date": {"yymmdd": "D"}}}, "century_pivot"),
        ({"fields": {"parcel_id": "P", "deed_date": {"yymmdd": "D", "century_pivot": -1}}},
         "century_pivot"),
        ({"fields": {"parcel_id": "P", "deed_date": {"yymmdd": "D", "century_pivot": True}}},
         "century_pivot"),
        ({"fields": {"parcel_id": "P", "deed_date": {"yyyymmdd": "D", "century_pivot": 40}}},
         "unknown keys"),
        ({"fields": {"parcel_id": "P", "deed_date": {"yyyymmdd": ["D"]}}},
         "deed_date is a field"),
        ({"fields": {"parcel_id": "P", "deed_date": {"yyyymmdd": "D", "date_of": "E"}}},
         "deed_date is a field"),
        ({"fields": {"parcel_id": "P", "deed_type": "T"}, "deed_types": {"1": ["GIFT", "x"]}},
         "DOC_TYPE"),
        ({"fields": {"parcel_id": "P"}, "deed_types": {"1": ["DEED", "x"]}}, "fields.deed_type"),
        ({"deed_date_min": "Jan 1"}, "ISO date"),
    ],
)  # fmt: skip
def test_deed_date_and_type_validation(tmp_path: Path, over: dict[str, Any], message: str) -> None:
    with pytest.raises(StateConfigError, match=message):
        load_config(_cfg(tmp_path, **over))


def test_line_city_state_zip_forms_split_an_address_without_commas(tmp_path: Path) -> None:
    from equity.adapters.state_parcels import parse_line_city_state_zip as split

    assert split("100 TEST ST BELPRE OH 45714") == ("100 TEST ST", "BELPRE", "OH", "45714")
    assert split("12 ELM RD NEW MADISON OH 45346-1234") == ("12 ELM RD", "NEW MADISON", "OH",
                                                            "45346")  # fmt: skip
    # No street suffix: the state and ZIP are certain, the city is not, so it stays on the line.
    assert split("8 PARK CENTER BELPRE OH 45714") == ("8 PARK CENTER BELPRE", None, "OH", "45714")
    # A box number ends the line as surely as a suffix does.
    assert split("PO BOX 7 BELPRE OH 45714") == ("PO BOX 7", "BELPRE", "OH", "45714")
    assert split("100 TEST ST") == ("100 TEST ST", None, None, None)
    fields = {"parcel_id": "PID", "mail_full": "MF", "situs_full": "SF"}
    form = "line_city_state_zip"
    a = {"MF": "9 OAK ST ERIE PA 16501", "SF": "100 TEST ST BELPRE OH 45714"}
    county = {"constant": "001"}
    with_form = adapter_for(load_config(_cfg(tmp_path, fields=fields, situs_form=form,
                                             mail_form=form, county=county)))()  # fmt: skip
    mail, situs = with_form._address(a), with_form._situs(a)
    assert mail is not None
    assert (mail["city"], mail["state"], mail["zip5"]) == ("ERIE", "PA", "16501")
    assert situs is not None and situs["zip5"] == "45714"
    plain = adapter_for(load_config(_cfg(tmp_path, fields=fields, county=county)))()
    assert plain._address(a)["zip5"] is None  # opt-in only


def test_padded_parcel_id_equals_the_form_the_tax_sale_list_prints(tmp_path: Path) -> None:
    padded = {"padded": ["DIST", "PIN", "NUM"], "widths": [2, 4, 7]}
    cfg = load_config(_cfg(tmp_path, fields={"parcel_id": padded, "owner1": "OWN"}))
    adapter = adapter_for(cfg)()
    assert {"DIST", "PIN", "NUM"} <= set(cfg.source_fields)
    row = {"DIST": "2", "PIN": "5497", "NUM": 1}
    assert adapter._get(row, "parcel_id") == "02-5497-0000001"
    assert adapter._get({**row, "NUM": None}, "parcel_id") is None


def test_undashed_parcel_id_equals_the_plain_form(tmp_path: Path) -> None:
    cfg = load_config(_cfg(tmp_path, fields={"parcel_id": {"undashed": "PIN"}, "owner1": "OWN"}))
    adapter = adapter_for(cfg)()
    assert "PIN" in cfg.source_fields
    assert adapter._get({"PIN": "05-00184.000"}, "parcel_id") == "0500184000"
    assert adapter._get({"PIN": " - "}, "parcel_id") is None


def test_dashed_parcel_id_equals_the_form_the_debt_list_prints(tmp_path: Path) -> None:
    dashed = {"dashed": "PIN", "groups": [5, 3]}
    cfg = load_config(_cfg(tmp_path, fields={"parcel_id": dashed, "owner1": "OWN"}))
    adapter = adapter_for(cfg)()
    assert "PIN" in cfg.source_fields
    assert adapter._get({"PIN": "11203020002"}, "parcel_id") == "11203-020-002"
    assert adapter._get({"PIN": "1120302000203"}, "parcel_id") == "11203-020-00203"
    assert adapter._get({"PIN": "11203020"}, "parcel_id") == "11203020"  # no rest: as printed
    assert adapter._get({"PIN": " "}, "parcel_id") is None


@pytest.mark.parametrize(
    ("number", "state", "zip5"),
    [
        (7030, "NJ", "07030"),
        (2134, "MA", "02134"),
        (703, "PR", "00703"),
        ("7030", "nj", "07030"),
        ("7030 ", "NJ", "07030"),  # Cambria County's text column pads the short number
        ("0    ", "NJ", None),
        (6390, "NY", "06390"),  # Fishers Island, the New York ZIP that starts with 06
        (18503, "PA", "18503"),
        (876, "NJ", None),  # no New Jersey ZIP starts with 00: a digit is missing, not a zero
        (2351, "VA", None),
        (2134, "RI", None),  # Boston's ZIP on a Rhode Island address
        (3901, "NH", None),
        (5501, "VT", None),
        (6390, "CT", None),
        (70301234, "NJ", "07030"),  # ZIP+4 without its dash
        (185031234, "PA", "18503"),
        (70301234, "PA", None),
        (1050, "NY", None),
        (7030, None, None),
        (0, "NJ", None),
        (None, "NJ", None),
    ],
)
def test_a_zip_stored_as_a_number_gets_its_zeros_back(
    tmp_path: Path, number: object, state: str | None, zip5: str | None
) -> None:
    fields = {"parcel_id": "PIN", "owner1": "OWN", "mail_line1": "L1", "mail_city": "C",
              "mail_state": "ST", "mail_zip": {"zip_number": "ZIP"}}  # fmt: skip
    cfg = load_config(_cfg(tmp_path, fields=fields))
    assert "ZIP" in cfg.source_fields
    row = {"L1": "9 TEST ST", "C": "TESTVILLE", "ST": state, "ZIP": number}
    address = adapter_for(cfg)()._address(row)
    assert address is not None and address["zip5"] == zip5


def test_joined_owner_lines_are_one_name_and_a_care_of_note_is_cut(tmp_path: Path) -> None:
    lines = {"join": ["L1", "L2"], "cut": r"(?:^|\s)(?:C/O|ATTN)\b.*"}
    cfg = load_config(_cfg(tmp_path, fields={"parcel_id": "PIN", "owner1": lines}))
    adapter = adapter_for(cfg)()
    assert {"L1", "L2"} <= set(cfg.source_fields) and {"L1", "L2"} <= set(cfg.pii_fields)

    def owner(first: str | None, second: str | None) -> object:
        return adapter._get({"L1": first, "L2": second}, "owner1")

    assert owner("DOE JANE REVOCABLE   ", "TRUST") == "DOE JANE REVOCABLE TRUST"
    assert owner("DOE JOHN &", "MARY") == "DOE JOHN & MARY"
    assert owner("DOE JANE", "C/O ROE BANK") == "DOE JANE"
    assert owner("DOE JANE", "ESTATE C/O ROE") == "DOE JANE ESTATE"
    assert owner("DOE JANE", "  ") == "DOE JANE"
    assert owner("C/O ROE BANK", None) is None


def test_a_cut_pattern_that_does_not_compile_is_refused(tmp_path: Path) -> None:
    owner = {"join": ["L1", "L2"], "cut": "("}
    with pytest.raises(StateConfigError, match="cut"):
        load_config(_cfg(tmp_path, fields={"parcel_id": "PIN", "owner1": owner}))


def test_zip_number_is_for_the_mailing_zip_only(tmp_path: Path) -> None:
    with pytest.raises(StateConfigError, match="zip_number"):
        load_config(_cfg(tmp_path, fields={"parcel_id": {"zip_number": "PIN"}, "owner1": "OWN"}))


def test_parse_mon_d_yyyy() -> None:
    from equity.adapters.state_parcels import parse_mon_d_yyyy

    assert parse_mon_d_yyyy("Sep 11 2026 12:00AM") == date(2026, 9, 11)
    assert parse_mon_d_yyyy("Nov  3 2008 12:00AM") == date(2008, 11, 3)  # SQL Server pads days
    assert parse_mon_d_yyyy("feb 29 2024") == date(2024, 2, 29)
    assert parse_mon_d_yyyy("Dec 31 1999 11:59PM") == date(1999, 12, 31)
    assert parse_mon_d_yyyy("Feb 30 2023 12:00AM") is None  # no such date
    assert parse_mon_d_yyyy("Sept 11 2026") is None  # not a three-letter month
    assert parse_mon_d_yyyy("Abc 11 2026") is None
    assert parse_mon_d_yyyy("Sep 11 26") is None  # two-digit year
    assert parse_mon_d_yyyy("Sep 11 0999") is None
    assert parse_mon_d_yyyy("2026-09-11") is None
    assert parse_mon_d_yyyy(None) is None
    assert parse_mon_d_yyyy("") is None


def test_east_baton_rouge_splits_the_owner_city_state_zip() -> None:
    """EBR prints the owner's city, state and ZIP as one string ("CITY, ST ZIP"): read as a
    second street line, every Baton Rouge owner address had no city or ZIP, so no address
    rule could meet it. A fixture row (la.eastbatonrouge.parcels), its last line invented."""
    page = FIX / "la.eastbatonrouge.parcels" / "oid_max-100025_oid_min-100000.json"
    row = json.loads(page.read_text())["attributes"][0]
    row = {**row, "OWNER_CITY_STATE_ZIP": "BATON ROUGE, LA 70808-1234"}
    cls = adapter_for(load_config(COUNTIES_DIR / "22033.yaml"))
    addrs = [r for t, r in _rows(cls, [row]) if t == "address"]
    mail = next(a for a in addrs if a["line1"] == "3058 TEST ST")
    assert (mail["city"], mail["state"], mail["zip5"]) == ("BATON ROUGE", "LA", "70808")
