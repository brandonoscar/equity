from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from equity import buy_box, intake_docket, lead_export
from equity.intake_screen import Solvent, load

SC = load()
BOX = buy_box.load()
STATS = frozenset(SC.statistics_sources)
SRC = "us.fjc.idb.direct.civil_judgments"
UID = f"{SRC}:us.flmd:8:1302776:2013-10-28#2015-07-20"


def _row(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "claim_uid": UID, "source_id": SRC, "state": None,
        "debtor_names": "TESTOWNER DEVELOPMENT INC, ET", "creditor_names": "TESTBANK",
        "debtor_kind": "org", "amount": 250000.0, "amount_source": None,
        "nature_of_suit": "190", "claim_class": None, "lead_flags": "", "notes": "ref x",
        "assignments": "", "attorney_names": None, "satisfaction": None, "bankruptcy": None,
        "parcels_matched": 1, "entry_date": "2015-07-20",
    }  # fmt: skip
    return base | kw


def _facts(**kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "status": "found", "docket_number": "8:13-cv-02776",
        "url": "https://www.courtlistener.com/docket/77/x/", "date_filed": "2013-10-28",
        "date_last_filing": "2019-05-15", "entries_held": 4, "entry_numbers_held": "47-90",
        "parties": [
            {"name": "Testbank", "types": ["Plaintiff"],
             "attorneys": [{"name": "Testlawyer One", "contact": "x"}]},
            {"name": "Testowner Development, Inc.", "types": ["Defendant"], "attorneys": []},
        ],
        "events": [
            {"kind": "judgment", "entry": 70, "date": "2015-07-20", "text": "JUDGMENT"},
            {"kind": "execution", "entry": 80, "date": "2016-01-05", "text": "WRIT"},
            {"kind": "assignment", "entry": 85, "date": "2017-03-01",
             "text": "Notice of assignment of judgment to Testbuyer LLC"},
        ],
        "amounts_stated": [{"amount": "$1,234,567.89", "where": "entry 70 document 70 text"}],
    }  # fmt: skip
    return base | kw


def test_a_docket_with_a_judgment_entry_backs_a_statistics_row() -> None:
    kept, out = lead_export.apply_screens(
        [_row()], SC, Solvent(), dockets={"flmd_8_1302776": _facts()}
    )
    assert out == []
    r = kept[0]
    assert r["amount"] == 1234567.89
    assert r["amount_source"].startswith("docket judgment text states: $1,234,567.89 (entry 70")
    assert r["debtor_names"] == "Testowner Development, Inc."  # the docket's, not the cut name
    assert r["attorney_names"] == "Testlawyer One"
    assert r["execution_status"] == "execution #80 2016-01-05"
    assert r["last_enforcement_on"] == "2016-01-05"
    assert r["last_docket_entry_on"] == "2019-05-15"
    assert "#85 2017-03-01" in r["assignments"]
    assert r["satisfaction"] is None  # none held: blank, never "unsatisfied"
    flags = r["lead_flags"].split("; ")
    assert "docket_pulled" in flags and "needs_docket" not in flags and "name_cut" not in flags
    assert r["fjc_figure"] == 250000.0


def test_several_amounts_are_quoted_and_none_is_chosen() -> None:
    two = _facts(
        amounts_stated=[{"amount": "$900,000", "where": "a"}, {"amount": "$400", "where": "b"}]
    )
    kept, _ = lead_export.apply_screens([_row()], SC, Solvent(), dockets={"flmd_8_1302776": two})
    assert kept[0]["amount"] is None
    assert kept[0]["amount_source"] == "docket judgment text states: $900,000 (a); $400 (b)"


def test_a_satisfaction_entry_is_reported_with_its_date() -> None:
    events = [
        *_facts()["events"],
        {"kind": "satisfaction", "entry": 90, "date": "2019-05-15", "text": "x"},
    ]
    kept, _ = lead_export.apply_screens(
        [_row()], SC, Solvent(), dockets={"flmd_8_1302776": _facts(events=events)}
    )
    assert (kept[0]["satisfaction"], kept[0]["satisfaction_date"]) == ("satisfied", "2019-05-15")


def test_a_docket_without_a_judgment_entry_stays_in_the_queue() -> None:
    bare = _facts(events=[], amounts_stated=[])
    kept, out = lead_export.apply_screens([_row()], SC, Solvent(), dockets={"flmd_8_1302776": bare})
    assert kept == [] and out[0]["excluded_because"] == "statistics_only"
    assert "no judgment entry held" in out[0]["notes"]
    assert out[0]["amount"] is None


def test_a_pulled_dockets_full_name_is_screened() -> None:
    facts = _facts(
        parties=[
            {
                "name": "The Partnerships and Unincorporated Associations Identified on Schedule A",
                "types": ["Defendant"],
                "attorneys": [],
            }
        ]
    )
    kept, out = lead_export.apply_screens(
        [_row()], SC, Solvent(), dockets={"flmd_8_1302776": facts}
    )
    assert kept == [] and out[0]["excluded_because"] == "placeholder_debtor"


def test_load_facts_reads_docket_pull_output(tmp_path: Path) -> None:
    (tmp_path / "dockets").mkdir()
    (tmp_path / "dockets" / "flmd_8_1302776.json").write_text(json.dumps(_facts()))
    assert list(intake_docket.load_facts(tmp_path)) == ["flmd_8_1302776"]
    assert intake_docket.federal_state(_row()) == "FL"


def test_buy_box_ranks_and_never_drops() -> None:
    rows = [
        _row(claim_uid="small", source_id="x", amount=5000.0),
        _row(claim_uid="paid", source_id="x", satisfaction="satisfied"),
        _row(claim_uid="best", source_id="x", state="OH"),
        _row(claim_uid="far", source_id="x", state="WY"),
    ]
    ranked = buy_box.rank(rows, BOX, STATS)
    assert [r["claim_uid"] for r in ranked] == ["best", "far", "paid", "small"]
    assert [r["priority"] for r in ranked] == [1, 2, 3, 4]
    assert ranked[0]["buy_box"] == (
        "8 of 8: buy_box_state, commercial, at_least_minimum, sweet_spot, record_backed, "
        "property_linked, no_bankruptcy_name, no_release_found"
    )
    # A statistics row is not record-backed until its docket is pulled.
    assert "record_backed" not in buy_box.met(_row(), BOX, STATS)
    assert "record_backed" in buy_box.met(_row(lead_flags="docket_pulled"), BOX, STATS)


def test_review_grade_parcels_are_listed_but_never_linked() -> None:
    import duckdb

    con = duckdb.connect()
    con.execute(
        "CREATE TABLE matches AS SELECT * FROM (VALUES "
        "('c1', '39005-P1', 'person_name_zip', 'review'), "
        "('c1', '39005-P2', 'person_name_address', 'auto'), "
        "('c2', NULL, 'org_name_county', 'review')) "
        "t(instrument_uid, parcel_uid, rule_id, decision)"
    )
    assert lead_export._review_parcels(con) == {"c1": ["39005-P1 (person_name_zip)"]}
