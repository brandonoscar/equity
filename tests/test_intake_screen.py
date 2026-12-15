"""equity.intake_screen and lead_export.apply_screens: each screen from the buyer's review of
the first intake sheet, on pseudonymous rows."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from equity import intake_screen, lead_export
from equity.intake_screen import Solvent, load, org_key, screen, solvent_names

from .test_resolve import _write

SC = load()


def _row(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "source_id": "fl.hillsborough.official_records", "debtor_names": "TESTOWNER DEVCO LLC",
        "creditor_names": "TESTBANK NA", "debtor_kind": "org", "amount": 250000.0,
        "nature_of_suit": None, "claim_class": None, "lead_flags": "", "notes": "ref x",
    }  # fmt: skip
    return base | kw


def test_a_docket_or_recorded_row_passes_with_its_stated_amount() -> None:
    v = screen(_row(), SC, Solvent())
    assert (v.reasons, v.flags, v.amount, v.amount_source) == (
        [], [], 250000.0, "as the source states it")  # fmt: skip


@pytest.mark.parametrize("name", [
    "THE PARTNERSHIPS AND UNINCORPORATED ASSOCIATIONS IDENTIFIED ON SCHEDULE A",
    "DOES 1-10", "JOHN DOE", "UNKNOWN PARTY", "INDIVIDUALS, CORPORATIONS, LIMITED",
])  # fmt: skip
def test_placeholder_debtors_are_screened_out(name: str) -> None:
    assert "placeholder_debtor" in screen(_row(debtor_names=name), SC, Solvent()).reasons


def test_a_real_debtor_named_beside_a_placeholder_is_kept() -> None:
    v = screen(_row(debtor_names="TESTOWNER DEVCO LLC; DOES 1-10"), SC, Solvent())
    assert "placeholder_debtor" not in v.reasons


def test_ip_cases_are_screened_out_by_nature_of_suit() -> None:
    assert screen(_row(nature_of_suit="840"), SC, Solvent()).reasons == ["ip_case"]
    assert screen(_row(nature_of_suit="190"), SC, Solvent()).reasons == []


def test_statistics_file_rows_report_no_amount_and_need_a_docket() -> None:
    v = screen(_row(source_id="us.fjc.idb.civil_judgments", amount=123000.0), SC, Solvent())
    assert v.reasons == ["statistics_only"] and v.amount is None
    assert "needs_docket" in v.flags
    assert v.amount_source is not None and "not the award" in v.amount_source
    top = screen(_row(source_id="us.fjc.idb.direct.civil_judgments", amount=None), SC, Solvent())
    assert top.amount_source is not None and "9,999,000 or more" in top.amount_source
    cut = "TESTOWNER BROTHERS PROPERTIES "[:30]
    assert len(cut) == 30
    v = screen(_row(source_id="us.fjc.idb.civil_judgments", debtor_names=cut), SC, Solvent())
    assert "name_cut" in v.flags
    full = "TESTOWNER BROTHERS PROPERTIES HOLDINGS LLC"
    v = screen(_row(source_id="us.fjc.idb.civil_judgments", debtor_names=full), SC, Solvent())
    assert "name_cut" not in v.flags  # a docket's full name is longer than the cut


def test_org_key_joins_the_same_company_written_two_ways() -> None:
    assert org_key("Testbank, National Association") == org_key("TESTBANK")
    assert org_key("The Testco Corporation") == org_key("TESTCO CORP")
    assert org_key("TESTCO HOLDINGS") != org_key("TESTCO")  # exact keys only


def test_solvent_debtors_match_registries_in_the_lake(tmp_path: Path) -> None:
    _write(tmp_path / "us.fdic.institutions" / "business" / "1.parquet", [
        {"name": "Testbank, National Association", "status": "active"},
        {"name": "Gone Testbank", "status": "inactive"}])  # fmt: skip
    _write(tmp_path / "us.sec.insiders" / "business" / "1.parquet", [{"name": "TESTCO CORP"}])
    s = solvent_names(tmp_path, SC)
    assert s.missing == []
    assert s.keys == {"TESTBANK": "FDIC-insured bank",
                      "TESTCO": "SEC reporting company (insider filings)"}  # fmt: skip
    assert screen(_row(debtor_names="TESTCO CORPORATION"), SC, s).reasons == ["solvent_debtor"]
    assert screen(_row(debtor_names="GONE TESTBANK"), SC, s).reasons == []  # inactive bank
    assert solvent_names(tmp_path / "none", SC).missing == sorted(SC.solvent_sources)


def test_small_consumer_claims_are_screened_out_and_large_ones_flagged() -> None:
    kw = {"creditor_names": "AMERICAN EXPRESS NATIONAL BANK", "debtor_kind": "person",
          "debtor_names": "TESTOWNER JANE Q"}  # fmt: skip
    small = screen(_row(amount=4200.0, **kw), SC, Solvent())
    assert small.reasons == ["consumer_below_minimum"] and small.flags == ["consumer_creditor"]
    big = screen(_row(amount=SC.consumer_min_amount, **kw), SC, Solvent())
    assert (big.reasons, big.flags) == ([], ["consumer_creditor"])
    org = screen(_row(amount=4200.0, **(kw | {"debtor_kind": "org"})), SC, Solvent())
    assert org.reasons == []  # a card issuer's claim against a business is not consumer debt


def test_apply_screens_splits_rows_and_keeps_a_reason_on_request() -> None:
    rows = [_row(claim_uid="a"), _row(claim_uid="b", nature_of_suit="840"),
            _row(claim_uid="c", source_id="us.fjc.idb.civil_judgments")]  # fmt: skip
    kept, out = lead_export.apply_screens([dict(r) for r in rows], SC, Solvent())
    assert [r["claim_uid"] for r in kept] == ["a"]
    assert [(r["claim_uid"], r["excluded_because"]) for r in out] == [
        ("b", "ip_case"), ("c", "statistics_only")]  # fmt: skip
    assert out[1]["amount"] is None and "needs_docket" in out[1]["lead_flags"]
    kept, out = lead_export.apply_screens([dict(r) for r in rows], SC, Solvent(),
                                          frozenset({"statistics_only"}))  # fmt: skip
    assert [r["claim_uid"] for r in kept] == ["a", "c"]
    assert kept[1]["lead_flags"].split("; ") == ["needs_docket", "statistics_only"]


def test_the_config_names_only_known_reasons(tmp_path: Path) -> None:
    bad = tmp_path / "s.yaml"
    bad.write_text(intake_screen.CONFIG.read_text().replace("exclude:\n", "exclude:\n  - nope\n"))
    with pytest.raises(ValueError, match="unknown exclude"):
        load(bad)
