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


def _with(*extra: dict[str, object]) -> dict[str, object]:
    return _facts(events=[*_facts()["events"], *extra])


def test_a_judgment_satisfied_after_it_was_entered_is_screened_out() -> None:
    facts = _with({"kind": "satisfaction", "entry": 90, "date": "2019-05-15", "text": "x"})
    kept, out = lead_export.apply_screens(
        [_row()], SC, Solvent(), dockets={"flmd_8_1302776": facts}
    )
    assert kept == [] and out[0]["excluded_because"] == "satisfied_after_judgment"
    assert (out[0]["satisfaction"], out[0]["satisfaction_date"]) == ("satisfied", "2019-05-15")
    assert "#90 2019-05-15" in out[0]["notes"]


def test_an_earlier_judgments_satisfaction_is_flagged_not_screened() -> None:
    facts = _with(
        {"kind": "satisfaction", "entry": 60, "date": "2015-01-02", "text": "x"},
        {"kind": "partial_satisfaction", "entry": 88, "date": "2018-02-02", "text": "x"},
        {"kind": "satisfaction_motion", "entry": 89, "date": "2018-03-03", "text": "x"},
    )
    kept, _ = lead_export.apply_screens([_row()], SC, Solvent(), dockets={"flmd_8_1302776": facts})
    assert kept[0]["satisfaction"] is None  # never "satisfied" for want of this judgment's
    assert "satisfaction_entry" in kept[0]["lead_flags"]
    assert "#60 2015-01-02" in kept[0]["notes"] and "#88 2018-02-02" in kept[0]["notes"]


def test_an_undated_judgment_cannot_be_shown_paid() -> None:
    facts = _facts(events=[
        {"kind": "judgment", "entry": 70, "date": None, "text": "JUDGMENT"},
        {"kind": "satisfaction", "entry": 90, "date": "2019-05-15", "text": "x"},
    ])  # fmt: skip
    assert intake_docket.paid(facts) == []
    assert [e["entry"] for e in intake_docket.unpaid_satisfactions(facts)] == [90]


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


def _party(name: str, *types: str) -> dict[str, Any]:
    return {"name": name, "types": list(types), "attorneys": []}


def _assigned(entry: int, date: str, text: str) -> dict[str, Any]:
    return {"kind": "assignment", "entry": entry, "date": date, "text": text}


PARTIES = [
    _party("Testbank", "Plaintiff"),
    _party("Testowner Development, Inc.", "Defendant"),
    _party("Testbuyer Fund 1, LLC", "Miscellaneous Party"),
    _party("Testcapital LLC", "Creditor"),
    _party("Testcapital LLC II", "Creditor"),
]


def _holder(*events: dict[str, Any]) -> tuple[list[str], Any, list[str]]:
    return intake_docket.holder({"parties": PARTIES, "events": list(events)})


def test_the_filer_of_a_notice_of_assignment_is_the_holder() -> None:
    names, entry, types = _holder(
        _assigned(
            15,
            "2024-05-01",
            "NOTICE by Testbuyer Fund 1, LLC - Notice of Assignment of "
            "Judgment (Testlawyer, Two) (Entered: 05/01/2024)",
        )
    )
    assert names == ["Testbuyer Fund 1, LLC"] and entry["entry"] == 15
    assert types == ["Miscellaneous Party"]


def test_the_filer_is_matched_through_its_role_and_punctuation() -> None:
    names, _, types = _holder(
        _assigned(
            53,
            "2022-02-01",
            "NOTICE of Assignment of Judgment by Creditor TESTCAPITAL "
            "LLC, assignee of Testbank (Attachments: # 1 Exhibit)",
        )
    )
    assert names == ["Testcapital LLC"] and types == ["Creditor"]


def test_a_longer_party_name_wins_over_one_it_contains() -> None:
    names, _, _ = _holder(
        _assigned(
            60,
            "2023-01-01",
            "NOTICE of Assignment of Judgment. Document filed by Testcapital LLC II.",
        )
    )
    assert names == ["Testcapital LLC II"]


def test_the_original_creditor_filing_that_it_sold_names_no_holder() -> None:
    names, entry, _ = _holder(
        _assigned(
            20,
            "2025-03-01",
            "NOTICE of Assignment of Judgment re: 19 Clerk's Judgment. Document filed by Testbank.",
        )
    )
    assert names == [] and entry["entry"] == 20


def test_the_latest_party_filed_statement_names_the_holder() -> None:
    first = _assigned(15, "2020-01-01", "NOTICE of Assignment of Judgment by Testcapital LLC")
    later = _assigned(30, "2024-06-01", "NOTICE by Testbuyer Fund 1, LLC of assignment of judgment")
    order = _assigned(
        31, "2024-07-01", "ORDER re 30 Notice of Assignment of Judgment. Signed by Judge Testjudge."
    )
    objection = _assigned(
        32,
        "2024-08-01",
        "OBJECTION by Testowner Development, Inc. to 30 Notice of Assignment of Judgment",
    )
    assert _holder(first, later, order, objection)[0] == ["Testbuyer Fund 1, LLC"]
    # The original creditor's later notice that it sold the judgment leaves the holder blank:
    # the earlier assignee is not reported, it may have been sold since.
    resold = _assigned(40, "2025-01-01", "NOTICE of Assignment of Judgment by Testbank")
    assert _holder(first, later, resold)[0] == []


def test_entries_that_do_not_state_an_assignment_name_no_holder() -> None:
    judge = _assigned(
        5, "2019-01-01", "NOTICE of Assignment to Magistrate Judge by Testcapital LLC"
    )
    no_filer = _assigned(85, "2017-03-01", "Notice of assignment of judgment to Testbuyer LLC")
    assert _holder(judge, no_filer) == ([], None, [])


def test_a_pulled_dockets_assignee_fills_the_holder_column() -> None:
    events = [
        *_facts()["events"],
        _assigned(
            86,
            "2017-04-01",
            "NOTICE by Testbuyer Fund 1, LLC re 70 Judgment NOTICE OF ASSIGNMENT OF JUDGMENT",
        ),
    ]
    facts = _facts(
        parties=[*_facts()["parties"], _party("Testbuyer Fund 1, LLC", "Creditor")], events=events
    )
    kept, _ = lead_export.apply_screens([_row()], SC, Solvent(), dockets={"flmd_8_1302776": facts})
    assert kept[0]["holder_of_record"] == "Testbuyer Fund 1, LLC"
    assert (
        "holder of record: filer of docket entry #86 2017-04-01, a docket party typed "
        "Creditor" in kept[0]["notes"]
    )
    # The base docket's assignment names no filer: the column stays blank.
    kept, _ = lead_export.apply_screens(
        [_row()], SC, Solvent(), dockets={"flmd_8_1302776": _facts()}
    )
    assert not kept[0].get("holder_of_record")
