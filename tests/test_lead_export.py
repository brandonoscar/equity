"""equity.lead_export over the derived-facts fixture run (pseudonymous test names)."""

from __future__ import annotations

import csv
import datetime as dt
import json
from pathlib import Path

import duckdb
import pytest

from equity import big_creditors, lead_export
from equity.rules import searches

from .test_derived_facts import _run, config, lake  # noqa: F401  (fixtures)
from .test_resolve import _addr, _write


@pytest.fixture(autouse=True)
def _no_big_creditors(monkeypatch: pytest.MonkeyPatch) -> None:
    # The fixture's creditor OLD BANK is also the name of a real bank that merged into a mega
    # bank: these tests are about the export, so no creditor is screened as one.
    monkeypatch.setattr(
        lead_export.big_creditors, "load", lambda *a, **k: big_creditors.BigCreditors()
    )


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open() as f:
        return list(csv.DictReader(f))


def test_export_lists_unpaid_claims_with_holder_debtors_reasons_and_assets(
    lake: Path,  # noqa: F811
    tmp_path: Path,
    config: None,  # noqa: F811
) -> None:
    _run(lake, tmp_path / "zz")
    # The holder's registry entry (OLD BANK, FDIC:1) with its principal address.
    _write(lake / "zz.sos" / "business" / "1.parquet", [
        {"sos_id": "FDIC:1", "name": "Old Bank", "principal_address_id": "hb1"}])  # fmt: skip
    _write(lake / "zz.sos" / "address" / "1.parquet", [_addr("hb1", "1 BANK PLZ", "10005")])
    log = tmp_path / "contact_log.jsonl"
    when = dt.datetime(2026, 12, 1, 15, 0, tzinfo=dt.UTC)
    lead_export.add_contact("i1", "phone", "holder's counsel", path=log, now=when)
    out = tmp_path / "leads.csv"
    kw = {"derived": tmp_path, "lake": lake, "registry": ["zz.sos"], "log": log}
    assert lead_export.export("ZZ", out, **kw) == 2  # type: ignore[arg-type]
    i1, i3 = _rows(out)  # largest first: i1 $1,000, then i3 $700; i2 is released
    keys = (
        "claim_uid",
        "amount",
        "holder_names",
        "holder_registry_status",
        "debtor_names",
        "parcels",
        "counties",
        "contacts",
        "last_contact_on",
    )
    assert [i1[k] for k in keys] == ["i1", "1000.0", "OLD BANK", "FDIC:1 inactive",
                                     "JOHN A SMITH", "36047-3; 36061-1; 36061-2",
                                     "36047; 36061", "1", "2026-12-01"]  # fmt: skip
    assert i1["holder_registry_address"].startswith("1 BANK PLZ")
    assert "holder_registry_status" in i1["reasons"].split("; ")
    assert (i3["claim_uid"], i3["parcels_matched"], i3["contacts"]) == ("i3", "0", "0")
    assert "instrument_unmatched" in i3["reasons"].split("; ")
    # Filters: a matched parcel's county, a minimum amount, a saved search's rows.
    assert lead_export.export("ZZ", out, county="36047", **kw) == 1  # type: ignore[arg-type]
    assert lead_export.export("ZZ", out, min_amount=800, **kw) == 1  # type: ignore[arg-type]
    spec = searches.load(Path(__file__).parents[1] / "config/searches/open_claims.yaml")
    searches.run_search(spec, "zz", tmp_path)
    assert lead_export.export("ZZ", out, search="open_claims", **kw) == 2  # type: ignore[arg-type]
    spec = searches.load(Path(__file__).parents[1] / "config/searches/review_by_value.yaml")
    searches.run_search(spec, "zz", tmp_path)
    with pytest.raises(ValueError, match="no claim_uid"):
        lead_export.export("ZZ", out, search="review_by_value", **kw)  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError, match="no output"):
        lead_export.export("ZZ", out, search="nope", **kw)  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError, match="no claims"):
        lead_export.export("XX", out, **kw)  # type: ignore[arg-type]


def test_the_contact_log_only_appends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                      capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    log = tmp_path / "d" / "contact_log.jsonl"
    monkeypatch.setattr(lead_export, "CONTACT_LOG", log)
    monkeypatch.setattr(lead_export.read_log, "__defaults__", (log,))
    monkeypatch.setattr(lead_export.add_contact, "__defaults__", (log, None))
    assert lead_export.main(["log", "add", "--claim", "c1", "--channel", "mail"]) == 0
    assert lead_export.main(["log", "add", "--claim", "c2", "--channel", "phone",
                             "--note", "no answer"]) == 0  # fmt: skip
    capsys.readouterr()
    assert lead_export.main(["log", "list", "--claim", "c2"]) == 0
    got = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    assert [(r["claim_uid"], r["channel"], r["note"]) for r in got] == [
        ("c2", "phone", "no answer")
    ]
    assert len(log.read_text().splitlines()) == 2
    with pytest.raises(ValueError, match="claim and a channel"):
        lead_export.add_contact("", "phone", "", path=log)
    assert lead_export.main(["export", "--run", "XX", "--derived", str(tmp_path)]) == 1


def test_a_vacated_judgment_is_not_shown_as_one_the_debtor_paid(
    lake: Path,  # noqa: F811
    tmp_path: Path,
    config: None,  # noqa: F811
) -> None:
    for f in (lake / "zz.court" / "judgment_event").glob("*.parquet"):
        f.unlink()
    _write(lake / "zz.court" / "judgment_event" / "0.parquet", [
        {"judgment_uid": "j1", "event": "vacated", "event_date": "2021-03-15",
         "source_id": "zz.court"}])  # fmt: skip
    _run(lake, tmp_path / "zz")
    out = tmp_path / "intake.csv"
    lead_export.intake("ZZ", out, derived=tmp_path, lake=lake, log=tmp_path / "log.jsonl")
    i1 = {r["Record ID"]: r for r in _rows(out)}["i1"]
    assert i1["Debtor paid another judgment"] == ""
    assert "vacated by the court [j1]" in i1["Other judgments against debtor"]
    assert "release found" not in i1["Other judgments against debtor"]


def test_intake_writes_every_claim_in_the_template_columns(
    lake: Path,  # noqa: F811
    tmp_path: Path,
    config: None,  # noqa: F811
    capsys: pytest.CaptureFixture[str],
) -> None:
    # j1's docket: served (method not stated) and answered.
    _write(lake / "zz.court" / "judgment_detail" / "0.parquet", [
        {"judgment_uid": "j1", "entry_method": "default", "court_level": "county",
         "service_method": "unknown", "served_on": "2020-02-03", "defendant_appeared": True,
         "source_id": "zz.court"}])  # fmt: skip
    _run(lake, tmp_path / "zz")
    for name in ("open_claims", "more_than_one_home"):
        spec = searches.load(Path(__file__).parents[1] / f"config/searches/{name}.yaml")
        searches.run_search(spec, "zz", tmp_path)
    # OLD BANK assigned i1 by a recorded assignment (read from the lake at export time).
    d = lake / "zz.debts"
    _write(d / "instrument" / "1.parquet", [{"instrument_uid": "a9", "source_id": "zz.debts",
           "doc_type": "ASSIGNMENT", "recorded_on": "2021-02-01"}])  # fmt: skip
    _write(d / "instrument_ref" / "1.parquet",
           [{"from_uid": "a9", "to_uid": "i1", "ref_type": "assigns"}])  # fmt: skip
    _write(d / "party" / "1.parquet", [{"party_id": "c8", "raw_name": "TESTBUYER LLC"}])
    _write(d / "instrument_party" / "1.parquet", [
        {"instrument_uid": "a9", "party_id": "c9", "role": "assignor"},
        {"instrument_uid": "a9", "party_id": "c8", "role": "assignee"}])  # fmt: skip
    out = tmp_path / "intake.csv"
    kw = {"derived": tmp_path, "lake": lake, "log": tmp_path / "log.jsonl"}
    report: dict[str, object] = {}
    assert lead_export.intake("ZZ", out, mortgage_sources=["zz.recorder"], report=report, **kw) == 4  # type: ignore[arg-type]
    # Nothing in the fixture trips a screen; the registries for the solvent check are absent
    # from this lake and are reported as not checked, never as passed.
    assert (report["excluded"], report["reasons"]) == (0, {})
    assert report["not_checked"] == ["us.fdic.institutions", "us.sec.insiders"]
    with lead_export.excluded_path(out).open() as f:
        assert next(csv.reader(f))[0] == "Excluded because"
    with out.open() as f:
        header = next(csv.reader(f))
    assert header == [c["header"] for c in lead_export.load_template()]
    rows = {r["Record ID"]: r for r in _rows(out)}
    # Buy-box order (flags met, then amount): i1 is the only open claim with property;
    # released ones are kept, below it. Priority is the rank; the notes say which flags.
    assert list(rows) == ["i1", "i2", "j1", "i3"]
    assert [rows[k]["Priority"] for k in rows] == ["1", "2", "3", "4"]
    assert rows["i1"]["Notes"].startswith(
        "buy box 4 of 8: record_backed, property_linked, no_bankruptcy_name, no_release_found; "
    )
    j1, i1, i2, i3 = rows["j1"], rows["i1"], rows["i2"], rows["i3"]
    # A court judgment: entry date, creditor of record, people, parcels, homestead.
    assert (j1["Judgment entry date"], j1["Original creditor"], j1["Debtor name"]) == (
        "2020-06-01", "BIG LENDER INC", "JOHN A SMITH")  # fmt: skip
    assert (j1["Debtor type"], j1["Number of parcels linked"], j1["Homestead claimed"]) == (
        "Individual", "3", "Yes")  # fmt: skip
    assert (j1["Service method"], j1["Service date"], j1["Defendant appeared or had a lawyer"]) == (
        "Unknown", "2020-02-03", "Yes")  # fmt: skip
    assert (i1["Service method"], i1["Service date"], i1["Defendant appeared or had a lawyer"]) == (
        "", "", "")  # fmt: skip
    assert (
        j1["Other judgments against debtor"] == "OLD BANK 1000.0 2020-01-01 no release found [i1]"
    )
    # j1 is the one that was paid: its debtor paid no other claim; i1's debtor paid j1.
    assert (j1["Debtor paid another judgment"], i1["Debtor paid another judgment"]) == ("", "Yes")
    assert j1["Lead flags"].split("; ") == [
        "assignment_found", "more_than_one_home", "release_found"]  # fmt: skip
    # j1's docket says it was assigned but names no one: no holder of record is reported.
    assert (j1["Assignments of record"], j1["Number of assignments"]) == (
        "2020-09-01 assignor not named to assignee not named (docket, judgment_event)",
        "1",
    )
    assert j1["Current holder of record"] == ""
    assert (i1["Current holder of record"], i1["Number of assignments"]) == ("TESTBUYER LLC", "1")
    assert i1["Assignments of record"] == "2021-02-01 OLD BANK to TESTBUYER LLC (recorded, a9)"
    assert j1["Satisfaction status"] == ""  # a court release may be a vacatur: flag only
    # Liens ahead of j1 (2020-06-01) on its parcels, oldest first: the mortgage (lender
    # inactive) and i1 (its creditor is inactive too, but i1 was assigned: no reason).
    assert j1["Liens ahead"] == (
        "2018-01-01 mortgage OLD BANK 100000.00 on 36061-2 (looks unperfected: "
        "lender_not_active) [M0]; 2020-01-01 claim OLD BANK 1000.00 on 36047-3, 36061-1, "
        "36061-2 [i1]")  # fmt: skip
    # 36047 has no recorder index loaded: mortgages not checked there, so no estimate.
    assert (j1["Estimated equity"], i2["Liens ahead"]) == ("", "")
    assert j1["Equity estimate basis"] == (
        "value 36061-1 1.00 appraised 2026 source not named; 36061-2 1.00 appraised 2025 "
        "source not named; mortgages not checked in every county of the debtor's parcels "
        "(no recorder index loaded, not all its mortgages are tied to parcels, or a company's "
        "loan on many lots may not be the owner's): "
        "no estimate")  # fmt: skip
    assert (i2["Equity estimate basis"], i3["Equity estimate basis"]) == (
        "no parcel value loaded: no estimate", "")  # fmt: skip
    # Registry entities linked to the debtor, and the parcels they own.
    assert (j1["LLCs and entities linked"], j1["Entity property"]) == (
        "Smith Holdings, LLC [B9] (person_officer_address)",
        "36061-5 SMITH HOLDINGS LLC via Smith Holdings, LLC [B9] value 1.00")  # fmt: skip
    assert (i2["LLCs and entities linked"], i2["Entity property"]) == (
        "Acme Holdings, LLC [A1] (org_name_registry)",
        "36061-4 ACME HOLDINGS L.L.C. via Acme Holdings, LLC [A1] no value loaded")  # fmt: skip
    assert {r["Other assets"] for r in rows.values()} == {""}
    assert i1["Lead flags"].split("; ") == ["assignment_found", "more_than_one_home", "open_claims"]
    i1_refs = i1["Notes"].split("; ", 1)[1]  # after the buy-box flags
    assert i1_refs.startswith("ref zz.debts:i1; people cp1; debtor parties d1; "
                                  "creditor registry FDIC:1 inactive; facts ")  # fmt: skip
    assert (i2["Satisfaction status"], i2["Debtor type"]) == ("Satisfied", "Business entity")
    assert i1["Amount source"] == "as the source states it"
    assert (i3["Number of parcels linked"], i3["Real property linked"]) == ("0", "")
    # Never collected here: left blank, not guessed.
    assert {i2["Current holder of record"], i3["Number of assignments"]} == {""}
    for col in ("Current holder status", "Debtor bankruptcy", "Clock status"):
        assert {r[col] for r in rows.values()} == {""}
    assert lead_export.intake("ZZ", out, min_amount=1000, header=False, **kw) == 2  # type: ignore[arg-type]
    with out.open() as f:
        assert [r[0] for r in csv.reader(f)] == ["i1", "j1"]  # buy-box order
    assert lead_export.main(["intake", "--run", "ZZ", "--derived", str(tmp_path),
                             "--lake", str(lake), "--out", str(out)]) == 0  # fmt: skip
    assert json.loads(capsys.readouterr().out)["rows"] == 4
    assert lead_export.main(["intake", "--run", "XX", "--derived", str(tmp_path)]) == 1


def test_a_lien_whose_court_judgment_was_satisfied_is_not_shown_as_open(
    lake: Path,  # noqa: F811
    tmp_path: Path,
    config: None,  # noqa: F811
) -> None:
    _run(lake, tmp_path / "zz")
    d = lake / "zz.debts"
    _write(d / "judgment" / "1.parquet", [
        {"judgment_uid": "jl", "case_uid": "cl", "source_id": "zz.debts", "jurisdiction": "36061",
         "lien_instrument_uid": "i1", "principal": 1000, "rate": 0.09}])  # fmt: skip
    _write(d / "court_case" / "1.parquet", [
        {"case_uid": "cl", "source_id": "zz.debts", "jurisdiction": "36061",
         "court_id": "ny.testcounty.supreme", "case_number_raw": "1234-19"}])  # fmt: skip
    _write(d / "judgment_event" / "1.parquet", [
        {"judgment_uid": "jl", "source_id": "zz.debts", "event": "satisfied",
         "event_date": "2022-01-01"}])  # fmt: skip
    out = tmp_path / "intake.csv"
    kw = {"derived": tmp_path, "lake": lake, "log": tmp_path / "log.jsonl"}
    assert lead_export.intake("ZZ", out, mortgage_sources=["zz.recorder"], **kw) == 4  # type: ignore[arg-type]
    i1 = next(r for r in _rows(out) if r["Record ID"] == "i1")
    assert (i1["County"], i1["Case number"], i1["Post-judgment interest rate (%)"]) == (
        "New York County", "1234-19", "9")  # fmt: skip
    # the lien's own release is not on record, so its status stays blank, but it is flagged,
    # it is not counted as open, and the notes say why
    assert i1["Satisfaction status"] == ""
    assert {"court_judgment_satisfied", "release_found"} <= set(i1["Lead flags"].split("; "))
    assert "no_release_found" not in i1["Notes"]
    assert "the court shows the judgment this lien records satisfied 2022-01-01" in i1["Notes"]


def test_the_intake_template_has_the_buyers_119_columns() -> None:
    cols = lead_export.load_template()
    assert len(cols) == 119
    assert (cols[0]["header"], cols[-1]["header"]) == ("Record ID", "Notes")
    used = {c["field"] for c in cols if c.get("field")}
    assert used == set(lead_export.INTAKE_FIELDS)  # every field is placed, none is spare


@pytest.mark.parametrize(
    ("columns", "error"),
    [
        ([], "non-empty list"),
        ([{"header": "A"}, {"header": "A"}], "repeated"),
        ([{"header": "A", "field": "nope"}], "unknown field"),
        ([{"header": "A", "values": {"x": "X"}}], "values must map"),
        ([{"header": "A", "field": "state", "values": {"x": 1}}], "values must map"),
        ([{"header": "A", "colour": "red"}], "takes only"),
        ([{"field": "state"}], "no header"),
    ],
)
def test_template_errors(tmp_path: Path, columns: list[dict[str, object]], error: str) -> None:
    path = tmp_path / "t.yaml"
    path.write_text(json.dumps({"columns": columns}))
    with pytest.raises(ValueError, match=error):
        lead_export.load_template(path)


def test_cells_take_only_the_templates_listed_values() -> None:
    yes = {"true": "Yes"}
    assert [lead_export._cell(v, yes) for v in (True, False, None)] == ["Yes", "", ""]
    levels = {"federal_district": "Federal district court"}
    assert lead_export._cell("federal_district", levels) == "Federal district court"
    assert lead_export._cell("district", levels) == ""  # state-dependent: not mapped
    assert [lead_export._cell(v, None) for v in ("x", 3, [], "")] == ["x", 3, "", ""]


def test_creditor_class_is_government_by_kind_or_by_every_name() -> None:
    public = r"^(CITY|COUNTY|STATE) OF\b"
    assert lead_export.creditor_class("tax_lien", [], {"tax_lien"}, public) == "government"
    assert lead_export.creditor_class(None, ["CITY OF X", "COUNTY OF X"], set(), public) == (
        "government")  # fmt: skip
    assert lead_export.creditor_class(None, ["CITY OF X", "ACME LLC"], set(), public) is None
    assert lead_export.creditor_class(None, [], set(), public) is None


def test_asset_registries_are_listed_apart_from_other_entities() -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE debtor_companies AS SELECT * FROM (VALUES "
                "('d1', 'USDOT:77', 'TESTHAUL LLC', 'org_name_registry', 'auto', false), "
                "('d1', 'USPTO-TM:9:10-1', 'TESTHAUL LLC', 'org_name_registry', 'auto', false), "
                "('d1', 'S1', 'TESTHAUL LLC', 'org_name_registry', 'auto', true), "
                "('d1', 'S2', 'TESTOTHER LLC', 'person_officer_zip', 'review', false)) "
                "t(debtor_party_id, sos_id, business_name, rule_id, decision, ambiguous)"
                )  # fmt: skip
    con.execute(f"CREATE VIEW debtor_company_parcels AS "
                f"{lead_export.OPTIONAL['debtor_company_parcels']}")  # fmt: skip
    links = lead_export._companies(con)
    assert links["d1"]["assets"] == [
        "motor carrier (FMCSA): TESTHAUL LLC [USDOT:77] (org_name_registry)",
        "trademark owner (USPTO): TESTHAUL LLC [USPTO-TM:9:10-1] (org_name_registry)"]  # fmt: skip
    # A review link is not listed; a name several entities share says so.
    assert links["d1"]["entities"] == [
        "TESTHAUL LLC [S1] (org_name_registry, name shared by several entities)"]  # fmt: skip
    assert links["nobody"] == {"entities": [], "assets": [], "property": []}
