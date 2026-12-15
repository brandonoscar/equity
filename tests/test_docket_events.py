"""Docket event classification (equity.docket_events): the per-court keyword tables in
config/courts_state/, the judgment_detail columns they fill, and the search index table
docket_events. Synthetic texts only."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from equity.docket_events import (
    APPEAL_EVENTS,
    ENFORCEMENT_EVENTS,
    VACATE_EVENTS,
    classify,
    clock_of,
    detail_fields,
    event_of,
    events_for,
    parse,
    store,
    table_for,
    tables,
)
from equity.search_index import connect

CITRUS = "fl.citrus.civil"
HILLS = "fl.hillsborough.garnishment"


def test_court_configs_carry_their_tables() -> None:
    got = tables()
    assert {CITRUS, HILLS} <= set(got)
    assert got[CITRUS].config == "courts_state/fl.citrus.civil.yaml"
    assert got[HILLS].config == "courts_state/fl.hillsborough.civil.yaml"
    # every rule names a value of its family's vocabulary (parse checks; this re-states it)
    for t in got.values():
        for r in t.rules:
            assert r.family in ("clock", "enforcement", "vacate", "appeal")
    assert table_for("xx.nowhere") is None


@pytest.mark.parametrize(
    "spec",
    [
        {"enforcement": {"rules": [{"pattern": "X", "event": "writ_paid"}]}, "source_ids": ["a"]},
        {"clock": {"rules": [{"pattern": "X", "event": "renewed"}]}, "source_ids": ["a"]},
        {"vacate": {"rules": [{"event": "vacate_granted"}]}, "source_ids": ["a"]},
        {
            "vacate": {
                "rules": [{"pattern": "X", "event": "vacate_granted", "judgment_event": "vacated"}]
            },
            "source_ids": ["a"],
        },
        {
            "enforcement": {
                "rules": [{"pattern": "X", "event": "levy", "judgment_event": "levied"}]
            },
            "source_ids": ["a"],
        },
        {"garnish": {"rules": []}, "source_ids": ["a"]},
        {"enforcement": {"rules": []}},
    ],
)
def test_parse_rejects_unknown_vocabulary(spec: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"test\.yaml"):
        parse(spec, "test.yaml")


def test_a_source_in_two_configs_is_refused(tmp_path: Path) -> None:
    d = tmp_path / "courts_state"
    d.mkdir()
    for name in ("a.yaml", "b.yaml"):
        (d / name).write_text("docket_events:\n  source_ids: [xx.one]\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"xx\.one"):
        tables(tmp_path)


@pytest.mark.parametrize(
    ("text", "family", "event"),
    [
        # clock (the rules Citrus had as clock_events)
        ("SUGGESTION OF BANKRUPTCY", "clock", "bankruptcy_stay_began"),
        ("NOTICE OF APPEAL", "clock", "appeal_filed"),
        ("ORDER STAYING EXECUTION", "clock", "enforcement_stayed"),
        ("MOTION FOR STAY OF EXECUTION", "clock", None),
        # writs of execution: issued, returned and how, as printed
        ("WRIT OF EXECUTION ISSUED", "enforcement", "execution_writ_issued"),
        ("ALIAS WRIT OF EXECUTION", "enforcement", "execution_writ"),
        ("WRIT OF EXECUTION RETURNED UNSATISFIED", "enforcement", "execution_returned_unsatisfied"),
        (
            "SHERIFF'S RETURN ON WRIT OF EXECUTION - NULLA BONA",
            "enforcement",
            "execution_returned_unsatisfied",
        ),
        ("RETURN OF WRIT OF EXECUTION - SATISFIED", "enforcement", "execution_returned_satisfied"),
        ("RETURN OF WRIT OF EXECUTION", "enforcement", "execution_returned"),
        ("SATISFACTION OF WRIT OF EXECUTION", "enforcement", "execution_satisfied"),
        ("MOTION FOR WRIT OF EXECUTION", "enforcement", None),
        ("ORDER GRANTING MOTION FOR ISSUANCE OF WRIT OF EXECUTION", "enforcement", None),
        ("SHERIFF'S NOTICE OF LEVY", "enforcement", "levy"),
        # garnishment: writ, answer, judgment, dismissal, satisfaction
        ("WRIT OF GARNISHMENT", "enforcement", "garnishment_writ"),
        ("CONTINUING WRIT OF GARNISHMENT AGAINST TESTOWNER", "enforcement", "garnishment_writ"),
        ("MOTION FOR WRIT OF GARNISHMENT", "enforcement", None),
        ("PREJUDGMENT WRIT OF GARNISHMENT", "enforcement", None),
        ("ANSWER TO WRIT OF GARNISHMENT", "enforcement", "garnishment_answer"),
        (
            "GARNISHEE'S ANSWER - NOT INDEBTED TO DEFENDANT",
            "enforcement",
            "garnishment_answer_nothing_held",
        ),
        ("ANSWER OF GARNISHEE NO FUNDS HELD", "enforcement", "garnishment_answer_nothing_held"),
        ("FINAL JUDGMENT OF GARNISHMENT", "enforcement", "garnishment_judgment"),
        ("MOTION FOR FINAL JUDGMENT OF CONTINUING GARNISHMENT", "enforcement", None),
        ("SATISFACTION OF FINAL JUDGMENT OF GARNISHMENT", "enforcement", "garnishment_satisfied"),
        (
            "ORDER VACATING FINAL JUDGMENT OF GARNISHMENT",
            "enforcement",
            "garnishment_judgment_vacated",
        ),
        ("ORDER DISSOLVING WRIT OF GARNISHMENT", "enforcement", "garnishment_dismissed"),
        (
            "ORDER GRANTING DEFENDANTS MOTION TO DISSOLVE WRIT OF GARNISHMENT",
            "enforcement",
            "garnishment_dismissed",
        ),
        ("ORDER DENYING MOTION TO DISSOLVE WRIT OF GARNISHMENT", "enforcement", None),
        (
            "NOTICE OF VOLUNTARY DISMISSAL OF WRIT OF GARNISHMENT",
            "enforcement",
            "garnishment_dismissed",
        ),
        ("PLAINTIFFS RESPONSE TO MOTION TO DISSOLVE WRIT OF GARNISHMENT", "enforcement", None),
        # vacate
        ("DEFENDANTS MOTION TO VACATE JUDGMENT", "vacate", "vacate_motion_filed"),
        ("MOTION TO VACATE DEFAULT FINAL JUDGMENT", "vacate", "vacate_motion_filed"),
        ("MOTION TO VACATE DEFAULT", "vacate", None),  # the clerk's default, not a judgment
        ("ORDER GRANTING DEFENDANTS MOTION TO VACATE JUDGMENT", "vacate", "vacate_granted"),
        ("ORDER VACATING DEFAULT FINAL JUDGMENT", "vacate", "vacate_granted"),
        ("ORDER DENYING DEFENDANTS MOTION TO VACATE FINAL JUDGMENT", "vacate", "vacate_denied"),
        ("ORDER ON MOTION TO VACATE JUDGMENT - DENIED", "vacate", "vacate_denied"),
        ("ORDER ON MOTION TO VACATE JUDGMENT", "vacate", None),  # the outcome is not printed
        ("NOTICE OF WITHDRAWAL OF MOTION TO VACATE JUDGMENT", "vacate", "vacate_withdrawn"),
        ("MOTION TO VACATE FINAL JUDGMENT OF GARNISHMENT", "vacate", None),
        # appeal decisions
        ("MANDATE - AFFIRMED", "appeal", "appeal_affirmed"),
        ("OPINION REVERSED AND REMANDED", "appeal", "appeal_reversed"),
        ("MANDATE AFFIRMED IN PART REVERSED IN PART", "appeal", "appeal_modified"),
        ("ORDER DISMISSING APPEAL", "appeal", "appeal_dismissed"),
        ("MOTION TO DISMISS APPEAL", "appeal", None),
        ("NOTICE OF APPEAL", "appeal", None),
    ],
)
def test_citrus_table(text: str, family: str, event: str | None) -> None:
    hit = event_of(table_for(CITRUS), text, family)
    assert (hit.event if hit else None) == event


def test_hillsborough_garnishment_table() -> None:
    t = table_for(HILLS)
    assert [h.event for h in classify(t, "WRIT OF GARNISHMENT FILED: TESTOWNER BANK")] == [
        "garnishment_writ_filed"
    ]
    assert [h.event for h in classify(t, "WRIT OF GARNISHMENT ISSUED")] == [
        "garnishment_writ_issued"
    ]
    assert classify(t, "RETURN OF NON-SERVICE: TESTOWNER BANK") == ()


def test_vocabularies_are_disjoint_and_named() -> None:
    names = [*ENFORCEMENT_EVENTS, *VACATE_EVENTS, *APPEAL_EVENTS]
    assert len(set(names)) == len(names)


def test_one_entry_can_be_in_several_families() -> None:
    t = table_for(CITRUS)
    hits = {h.family: h.event for h in classify(t, "MANDATE AFFIRMED ON APPEAL")}
    assert hits == {"appeal": "appeal_affirmed"}
    assert clock_of(t, "MANDATE AFFIRMED ON APPEAL") == "appeal_decided"
    assert clock_of(t, "NOTICE OF APPEAL") == "appeal_filed"
    assert clock_of(t, "WRIT OF GARNISHMENT") is None
    writ = next(h for h in classify(t, "WRIT OF EXECUTION ISSUED"))
    assert writ.judgment_event == "execution_issued"
    assert classify(None, "WRIT OF EXECUTION ISSUED") == ()


def test_detail_fields_read_only_what_is_printed() -> None:
    t = table_for(CITRUS)
    entered = date(2026, 1, 10)
    entries = [
        (date(2026, 1, 5), "DEFENDANTS MOTION TO VACATE JUDGMENT"),  # before: not this one's
        (date(2026, 2, 1), "DEFENDANTS MOTION TO VACATE JUDGMENT"),
        (date(2026, 2, 9), "AMENDED MOTION TO VACATE FINAL JUDGMENT"),
        (date(2026, 3, 1), "ORDER DENYING DEFENDANTS MOTION TO VACATE FINAL JUDGMENT"),
        (date(2026, 3, 20), "NOTICE OF APPEAL"),
        (date(2026, 9, 1), "MANDATE - AFFIRMED"),
    ]
    assert detail_fields(t, entries, entered) == {
        "vacate_motion_on": date(2026, 2, 1),
        "vacate_result": "denied",
        "appeal_filed_on": date(2026, 3, 20),
        "appeal_result": "affirmed",
    }
    # a motion with no order: the result stays NULL, never 'pending'
    assert detail_fields(t, entries[1:2], entered) == {
        "vacate_motion_on": date(2026, 2, 1),
        "vacate_result": None,
        "appeal_filed_on": None,
        "appeal_result": None,
    }
    assert set(detail_fields(t, [], entered).values()) == {None}
    assert set(detail_fields(None, entries, entered).values()) == {None}


def test_store_builds_the_index_table(tmp_path: Path) -> None:
    con = connect(tmp_path / "idx.duckdb")
    rows = [
        (CITRUS, "fl.citrus:C1", None, "2026-02-01", "DEFAULT FINAL JUDGMENT E - RECORDED"),
        (CITRUS, "fl.citrus:C1", None, "2026-03-01", "WRIT OF EXECUTION ISSUED"),
        (CITRUS, "fl.citrus:C1", None, "2026-05-01", "WRIT OF EXECUTION RETURNED UNSATISFIED"),
        (CITRUS, "fl.citrus:C1", None, "2026-05-01", "WRIT OF EXECUTION RETURNED UNSATISFIED"),
        (CITRUS, "fl.citrus:C1", None, "2026-01-02", "NOTICE OF APPEAL"),
        (HILLS, "fl.hillsborough:H1", None, "2026-04-01", "WRIT OF GARNISHMENT ISSUED: X"),
        (HILLS, "fl.hillsborough:H1", None, "2026-04-02", "RETURN OF NON-SERVICE: X"),
        ("xx.other", "xx:1", None, "2026-01-01", "WRIT OF EXECUTION ISSUED"),  # no table
    ]
    con.executemany("INSERT INTO docket_entries VALUES (?, ?, ?, ?, ?)", rows)
    con.execute("INSERT INTO judgments (source_id, case_uid, entered_on) "
                "VALUES (?, 'fl.citrus:C1', DATE '2026-02-01')", [CITRUS])  # fmt: skip
    assert store(con) == 4
    got = con.execute("SELECT case_uid, entry_date, family, event, judgment_event, "
                      "judgments_before, rule_version FROM docket_events "
                      "ORDER BY case_uid, entry_date").fetchall()  # fmt: skip
    assert got == [
        ("fl.citrus:C1", date(2026, 1, 2), "clock", "appeal_filed", None, 0, "1"),
        ("fl.citrus:C1", date(2026, 3, 1), "enforcement", "execution_writ_issued",
         "execution_issued", 1, "1"),
        ("fl.citrus:C1", date(2026, 5, 1), "enforcement", "execution_returned_unsatisfied",
         None, 1, "1"),
        ("fl.hillsborough:H1", date(2026, 4, 1), "enforcement", "garnishment_writ_issued",
         None, 0, "1"),
    ]  # fmt: skip
    events = events_for(con, ["fl.citrus:C1"]) or []
    assert [e["event"] for e in events] == [
        "appeal_filed", "execution_writ_issued", "execution_returned_unsatisfied"]  # fmt: skip
    assert events_for(con, []) == []
    # rebuilt from scratch: the same rows
    assert store(con) == 4


def test_events_for_on_an_index_built_before_the_table(tmp_path: Path) -> None:
    con = connect(tmp_path / "old.duckdb")
    assert events_for(con, ["fl.citrus:C1"]) is None
    con.execute("DROP TABLE docket_entries")
    assert store(con) == 0
