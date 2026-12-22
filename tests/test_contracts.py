"""Source data contracts (equity.contracts): a renamed, dropped or retyped publisher column
fails the fetch, and config-vs-contract drift fails offline. Synthetic configs and rows only."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from equity import contracts
from equity.adapters.base import Adapter, Fetched
from equity.adapters.liens import lien_adapter_for, lien_source_columns, load_lien_config
from equity.adapters.state_parcels import adapter_for, load_config
from equity.ingest import load_fetched
from equity.schema.clock import fixed_clock
from equity.schema.migrate import connect, migrate

CLOCK = fixed_clock(datetime(2026, 1, 1, tzinfo=UTC))
WHEN = datetime(2026, 1, 2, tzinfo=UTC)

PARCEL_YAML = """\
source_id: zz.testcounty.parcels
state: WV
layer_url: https://example.invalid/arcgis/rest/services/Parcels/FeatureServer/0
order_by: OBJECTID
county: {constant: "001"}
fields:
  parcel_id: PARCELID
  owner1: OWNERNME1
  total_value: TOTVALUE
  tax_year: TAXYR
value_basis: "TOTVALUE = appraised value (synthetic)"
terms: {summary: synthetic, checked_on: 2026-01-01, cost_model: free}
"""

LIEN_YAML = """\
source_id: zz.testcounty.liens
state: WV
county_fips: "54001"
api: {api}
{location}
date_field: filed_date
uid: [case_number, case]
doc_type: JUDGMENT_LIEN
doc_type_raw: synthetic judgment lien
amount: amount
address_split: {{field: debtor_address, prefix: d_}}
parties:
  - role: debtor
    name: debtor_name
    address: {{line1: d_line1, city: d_city, state: d_state, zip: d_zip}}
  - {{role: creditor, const: TESTCREDITOR LLC}}
terms: {{summary: synthetic, checked_on: 2026-01-01, cost_model: free}}
"""

ROW = {"OBJECTID": 1, "PARCELID": "01-02-0003", "OWNERNME1": "TESTOWNER ALPHA",
       "TOTVALUE": 125000, "TAXYR": 2025}  # fmt: skip


def parcel_adapter(tmp_path: Path) -> type[Adapter]:
    path = tmp_path / "zz.testcounty.parcels.yaml"
    path.write_text(PARCEL_YAML)
    return adapter_for(load_config(path))


def lien_adapter(tmp_path: Path, api: str = "socrata") -> type[Adapter]:
    location = ("portal: https://example.invalid\ndataset: abcd-1234" if api == "socrata"
                else "url: https://example.invalid/liens.csv")  # fmt: skip
    path = tmp_path / "zz.testcounty.liens.yaml"
    path.write_text(LIEN_YAML.format(api=api, location=location))
    return lien_adapter_for(load_lien_config(path))


def parcel_fetch(rows: list[dict[str, Any]]) -> Fetched:
    body = {"layer": "https://example.invalid/0", "where": "1=1", "attributes": rows}
    return Fetched("zz.testcounty.parcels", "https://example.invalid/0/query?where=1=1", WHEN,
                   200, json.dumps(body).encode(), "application/json")  # fmt: skip


def lien_fetch(rows: list[dict[str, Any]]) -> Fetched:
    body = {"dataset": "abcd-1234", "where": "1=1", "rows": rows}
    return Fetched("zz.testcounty.liens", "https://example.invalid/liens?where=1=1", WHEN, 200,
                   json.dumps(body).encode(), "application/json")  # fmt: skip


def write_override(folder: Path, sid: str, text: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sid}.yaml"
    path.write_text(f"source_id: {sid}\n{text}")
    return path


# -- derived contracts ---------------------------------------------------------------------


def test_parcel_contract_is_derived_from_the_config(tmp_path: Path) -> None:
    contract = contracts.contract_for(parcel_adapter(tmp_path), tmp_path / "none")
    assert contract is not None
    assert contract.columns == ("OBJECTID", "OWNERNME1", "PARCELID", "TAXYR", "TOTVALUE")
    assert contract.required == ("PARCELID",)
    assert contract.dense and contract.expected == contract.columns
    assert contract.config_path.endswith("zz.testcounty.parcels.yaml")


def test_passing_source_loads(tmp_path: Path) -> None:
    cls = parcel_adapter(tmp_path)
    contracts.enforce(cls(), parcel_fetch([ROW, {**ROW, "OBJECTID": 2, "TAXYR": None}]),
                      tmp_path / "none")  # fmt: skip


def test_renamed_column_fails_with_its_name_and_the_close_match(tmp_path: Path) -> None:
    renamed = [{**{k: v for k, v in ROW.items() if k != "TAXYR"}, "TAXYR_2": 2025}]
    with pytest.raises(contracts.ContractError) as e:
        contracts.enforce(parcel_adapter(tmp_path)(), parcel_fetch(renamed), tmp_path / "none")
    msg = str(e.value)
    assert "zz.testcounty.parcels" in msg and "'TAXYR' is missing from all 1 fetched rows" in msg
    assert "rename it to 'TAXYR_2'" in msg and "zz.testcounty.parcels.yaml" in msg
    assert "TESTOWNER" not in msg  # never a value


def test_dropped_column_fails(tmp_path: Path) -> None:
    dropped = [{k: v for k, v in ROW.items() if k != "OWNERNME1"}] * 3
    with pytest.raises(contracts.ContractError, match="'OWNERNME1' is missing from all 3"):
        contracts.enforce(parcel_adapter(tmp_path)(), parcel_fetch(dropped), tmp_path / "none")


def test_an_empty_fetch_says_nothing_about_columns(tmp_path: Path) -> None:
    contracts.enforce(parcel_adapter(tmp_path)(), parcel_fetch([]), tmp_path / "none")


def test_type_change_fails_with_an_override_rule(tmp_path: Path) -> None:
    folder = tmp_path / "contracts"
    write_override(folder, "zz.testcounty.parcels", (
        "columns:\n"
        "  TOTVALUE: {type: number, min: 0}\n"
        "  TAXYR: {type: integer, not_null: true, min: 1990, max: 2100}\n"))  # fmt: skip
    cls = parcel_adapter(tmp_path)
    contracts.enforce(cls(), parcel_fetch([ROW]), folder)
    retyped = [{**ROW, "TOTVALUE": "SEE ASSESSOR"}, ROW]
    with pytest.raises(contracts.ContractError, match="'TOTVALUE' is not number on 1 of 2 rows"):
        contracts.enforce(cls(), parcel_fetch(retyped), folder)
    out = contracts.problems(contracts.contract_for(cls, folder),  # type: ignore[arg-type]
                             [{**ROW, "TAXYR": None}, {**ROW, "TAXYR": 1850}, ROW])  # fmt: skip
    assert out == [
        "column 'TAXYR' is empty on 1 of 3 rows (first: row 0); its contract says never empty",
        "column 'TAXYR' is outside [1990.0, 2100.0] on 1 of 3 rows (first: row 1)",
    ]


def test_max_null_share(tmp_path: Path) -> None:
    folder = tmp_path / "contracts"
    write_override(
        folder, "zz.testcounty.parcels", "columns:\n  OWNERNME1: {max_null_share: 0.5}\n"
    )
    contract = contracts.contract_for(parcel_adapter(tmp_path), folder)
    assert contract is not None
    blank = {**ROW, "OWNERNME1": " "}
    assert contracts.problems(contract, [ROW, blank]) == []
    assert contracts.problems(contract, [ROW, blank, blank]) == [
        "column 'OWNERNME1' is empty on 2 of 3 rows, more than its contract's 50%"
    ]


# -- sparse APIs and alternative columns ---------------------------------------------------


def test_lien_columns_leave_out_derived_fields_and_group_lists() -> None:
    found = lien_source_columns({
        "date_field": "filed_date", "uid": ["case_number", "case"], "amount": "amount",
        "address_split": {"field": "debtor_address", "prefix": "d_"},
        "parties": [{"role": "debtor", "name": ["NAME", "NAME_1"],
                     "address": {"line1": "d_line1", "zip": "d_zip"}},
                    {"role": "creditor", "const": "TESTCREDITOR"}]})  # fmt: skip
    assert found.singles == ("amount", "debtor_address", "filed_date")
    assert found.groups == (("NAME", "NAME_1"), ("case", "case_number"))
    assert found.key_singles == ("filed_date",)
    assert found.key_groups == (("case", "case_number"),)


def test_socrata_checks_only_row_keys(tmp_path: Path) -> None:
    """Socrata's JSON leaves nulls out, so a column absent from every row of a fetch may only
    be empty there: only the row keys (uid, date) are required."""
    cls = lien_adapter(tmp_path)
    folder = tmp_path / "none"
    contract = contracts.contract_for(cls, folder)
    assert contract is not None and not contract.dense
    assert contract.expected == ("filed_date",)
    contracts.enforce(cls(), lien_fetch([{"case_number": "TEST-1", "filed_date": "2025-01-02"}]),
                      folder)  # fmt: skip
    with pytest.raises(contracts.ContractError, match="none of the columns"):
        contracts.enforce(cls(), lien_fetch([{"case_no": "TEST-1", "filed_date": "2025-01-02"}]),
                          folder)  # fmt: skip


def test_one_column_of_a_list_is_enough_on_a_dense_api(tmp_path: Path) -> None:
    """uid [case_number, case]: 'Case' in one year's file, 'Case Number' in the next."""
    cls = lien_adapter(tmp_path, api="csv")
    folder = tmp_path / "none"
    row = {
        "case": "TEST-1",
        "filed_date": "2025-01-02",
        "amount": "10.00",
        "debtor_name": "TESTOWNER BETA",
        "debtor_address": "1 TEST ST, TESTTOWN, WV 25000",
    }
    contracts.enforce(cls(), lien_fetch([row]), folder)
    with pytest.raises(contracts.ContractError, match="'amount' is missing"):
        contracts.enforce(cls(), lien_fetch([{k: v for k, v in row.items() if k != "amount"}]),
                          folder)  # fmt: skip


# -- build time ----------------------------------------------------------------------------


def test_load_fetched_refuses_a_broken_fetch_before_loading_anything(tmp_path: Path) -> None:
    con = connect(str(tmp_path / "work.duckdb"))
    migrate(con, CLOCK)
    cls = parcel_adapter(tmp_path)
    renamed = [{**{k: v for k, v in ROW.items() if k != "TAXYR"}, "TAX_YEAR": 2025}]
    with pytest.raises(contracts.ContractError, match="'TAXYR' is missing"):
        load_fetched(con, cls(), parcel_fetch(renamed), tmp_path / "raw.gz", CLOCK)
    assert con.execute("SELECT count(*) FROM fetch_log").fetchone() == (0,)
    stats = load_fetched(con, cls(), parcel_fetch([ROW]), tmp_path / "raw.gz", CLOCK)
    assert stats.inserted > 0
    con.close()


# -- static checks: config vs contract -----------------------------------------------------


def test_override_naming_a_column_the_config_no_longer_maps(tmp_path: Path) -> None:
    cls = parcel_adapter(tmp_path)
    folder = tmp_path / "contracts"
    write_override(folder, "zz.testcounty.parcels",
                   "mapped: [parcel_id, tax_year, land_value]\nrequired: [TAXYR]\n"
                   "columns:\n  TAX_YR: {type: integer}\n")  # fmt: skip
    found = contracts.static_problems([cls], folder)
    assert len(found) == 2
    assert "column 'TAX_YR' is not mapped by" in found[0]
    assert "fields.land_value is no longer mapped" in found[1]


def test_override_for_an_unknown_source_or_malformed(tmp_path: Path) -> None:
    cls = parcel_adapter(tmp_path)
    folder = tmp_path / "contracts"
    write_override(folder, "zz.nowhere.parcels", "required: [X]\n")
    # A path outside the repository is printed as given.
    assert contracts.static_problems([cls], folder) == [
        f"{(folder / 'zz.nowhere.parcels.yaml').as_posix()}: no registered source has "
        "source_id 'zz.nowhere.parcels'"
    ]
    write_override(folder, "zz.nowhere.parcels", "columns:\n  X: {type: text}\n")
    assert contracts.static_problems([cls], folder) == [
        "zz.nowhere.parcels.yaml: columns.X: type must be one of "
        "('string', 'number', 'integer', 'boolean', 'epoch_ms', 'date')"
    ]
    (folder / "zz.nowhere.parcels.yaml").write_text("source_id: zz.other.parcels\n")
    assert contracts.static_problems([cls], folder) == [
        "zz.nowhere.parcels.yaml: source_id must match the file name"
    ]


def test_unreadable_mapping_form(tmp_path: Path) -> None:
    path = tmp_path / "zz.testcounty.parcels.yaml"
    path.write_text(PARCEL_YAML.replace("owner1: OWNERNME1", "owner1: {first_word: OWNERNME1}"))
    found = contracts.static_problems([adapter_for(load_config(path))], tmp_path / "none")
    assert len(found) == 1 and "fields.owner1: {'first_word': 'OWNERNME1'}" in found[0]


def test_repository_configs_keep_their_contracts() -> None:
    """Every registered config's mappings are readable as columns, and every override in
    config/contracts/ still matches its config."""
    assert contracts.static_problems() == []


# Fixtures recorded before the config mapped these columns (each config gained the mapping
# after its fixture was recorded). Re-record the fixture, then delete its line here; a fixture
# that keeps its contract again, or misses anything else, fails the test.
STALE_FIXTURES = {
    "ia.story.parcels": {"FullBuildingCount"},
    "ia.woodbury.parcels": {"land_sq_ft"},
    "in.dlgf.parcels": {"zoning"},
    "md.statewide.parcels": {"OOI"},
    "mo.greene.parcels": {
        "ADRDIR",
        "ADRNO",
        "ADRSTR",
        "ADRSUF",
        "ADRSUF2",
        "FID",
        "L_CITYNAME",
        "L_ZIP1",
    },
    "oh.holmes.parcels": {"Homestead_Exempt_100"},
    "tx.montgomery.parcels": {"imprvActualYearBuilt", "imprvMainArea"},
    "ut.salt_lake.parcels": {"num_housing_units", "year_built"},
    "ut.utah.parcels": {"GLA_RES", "YEARBLT_RES"},
}


def test_recorded_fixtures_keep_their_contracts() -> None:
    checked = 0
    stale: dict[str, set[str]] = {}
    for cls in contracts.registry():
        if cls.source_columns() is None:
            continue
        checked += 1
        for problem in contracts.fixture_problems(cls):
            col = problem.split("column '", 1)[1].split("'", 1)[0] if "column '" in problem else ""
            stale.setdefault(cls.source_id, set()).add(col or problem)
    assert checked > 800
    assert stale == STALE_FIXTURES


def test_cli(capsys: pytest.CaptureFixture[str]) -> None:
    assert contracts.main(["check", "--all"]) == 0
    assert capsys.readouterr().out.rstrip().endswith("ok")
    assert contracts.main(["show", "va.portsmouth_city.parcels"]) == 0
    shown = capsys.readouterr().out
    assert "source_id: va.portsmouth_city.parcels" in shown and "checked_on_every_fetch:" in shown
    assert contracts.main(["check", "va.portsmouth_city.parcels"]) == 0
    assert contracts.main(["check", "ut.utah.parcels"]) == 1
    assert "YEARBLT_RES" in capsys.readouterr().out
