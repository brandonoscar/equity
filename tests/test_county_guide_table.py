"""The accuracy tables of docs/county_guides.md, made from each guide's own saved figures."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from equity import county_guide_table as table
from equity.county_guides import FOLDER


@pytest.mark.parametrize(("source", "name"), [
    ("pa.dauphin.recorder_index", "Dauphin PA"), ("de.newcastle.recorder_index", "New Castle DE"),
    ("ms.desoto.recorder_index", "DeSoto MS"), ("ri.cumberland.recorder_index", "Cumberland RI"),
    ("mt.lewis_and_clark.recorder_index", "Lewis and Clark MT"),
])  # fmt: skip
def test_a_county_is_called_by_its_census_name(source: str, name: str) -> None:
    assert table.county(source) == name


def _check(right: int, of: int) -> dict[str, int]:
    return {"right": right, "of": of}


def _guide() -> dict[str, Any]:
    ties = {
        "stored": {"DEED": {"verdict": "possible"}},
        "number": {
            "DEED": {"verdict": "links", "checks": {"owner": _check(495, 500), "x": _check(9, 9)}},
            "RELEASE": {"verdict": "links", "checks": {"x": _check(3, 3)}, "tested_on": ["DEED"]},
        },
        "lot": {"DEED": {"verdict": "links", "checks": {"owner": _check(200, 200)}}},
        "weak": {"DEED": {"verdict": "possible", "checks": {}}},
        "cited": {"RELEASE": {"verdict": "links", "checks": {"owner": _check(160, 160)}}},
    }  # fmt: skip
    return {
        "ties": [
            {"id": "stored", "kind": "stored"},
            {"id": "number", "kind": "number"},
            {"id": "lot", "kind": "same_lot"},
            {"id": "weak", "kind": "number"},
            {"id": "cited", "kind": "cited"},
        ],
        "measured": {
            "ties": ties,
            "first_rule": {
                "DEED": {"documents": 1000, "tied": 950, "stored": 100, "number": 500,
                         "lot": 300, "weak": 50},
                "RELEASE": {"documents": 200, "tied": 100, "number": 60, "cited": 40},
                "ASSIGNMENT": {"documents": 19, "tied": 19, "number": 19},
            },
            "citations": {
                "book": {
                    "RELEASE": {"documents": 200, "printed": 150, "found": 80,
                                "verdict": "links", "checks": {"names": _check(79, 80)}},
                    "ASSIGNMENT": {"documents": 300, "printed": 50, "found": 2,
                                   "verdict": "possible", "checks": {}},
                    "MODIFICATION": {"documents": 300, "printed": 50, "found": 50,
                                     "verdict": "links", "checks": {}},
                }
            },
        },
    }  # fmt: skip


@pytest.mark.parametrize(
    ("rule", "verdict", "want"),
    [
        ({"kind": "stored"}, "possible", "stored"),
        ({"kind": "list_deed"}, "links", "stored"),
        ({"kind": "number"}, "links", "run"),
        ({"kind": "same_paper"}, "links", "run"),
        ({"kind": "number"}, "possible", "unproven"),
        ({"kind": "number"}, None, "unproven"),
        ({"kind": "number", "reads_lot": True}, "links", "lot rule"),
        ({"kind": "same_lot"}, "links", "lot rule"),
        ({"kind": "lot_in_number"}, "links", "lot rule"),
        ({"kind": "cited"}, "links", "its loan"),
        ({"kind": "cited"}, "possible", "unproven"),
    ],
)
def test_the_column_a_rule_counts_in(rule: dict[str, Any], verdict: str | None, want: str) -> None:
    assert table.group(rule, verdict) == want


def test_a_document_counts_once_and_the_shares_add_up() -> None:
    rows = list(table.tie_rows({"zz.test_county.recorder_index": _guide()}))[2:]
    assert rows == [
        "| Test County ZZ | deeds | 1,000 | 10% | 50% | 30% |  | 5% | 5% | 495 of 500 (owner) |",
        "| Test County ZZ | releases | 200 |  | 30% |  | 20% |  | 50% | as on deed |",
    ]  # 19 assignments say nothing: no row


def test_a_paper_named_is_shown_when_one_in_a_hundred_is_found() -> None:
    rows = list(table.paper_rows({"zz.test_county.recorder_index": _guide()}))[2:]
    assert rows == [
        "| Test County ZZ | release | book | 200 | 75% | 40% | 79 of 80 (names) | links |"
    ]


def test_writing_replaces_the_tables_and_nothing_else(tmp_path: Path) -> None:
    folder = tmp_path / FOLDER
    folder.mkdir()
    (folder / "zz.test_county.recorder_index.yaml").write_text(yaml.safe_dump(_guide()))
    (folder / "zz.draft.recorder_index.yaml").write_text("ties: []\n")  # not measured: no row
    page = tmp_path / "page.md"
    page.write_text(f"before\n{table.START}\nold\n{table.END}\nafter\n")
    table.write(page, tmp_path)
    once = page.read_text()
    table.write(page, tmp_path)
    assert page.read_text() == once
    assert once.startswith(f"before\n{table.START}\n\n### Documents tied")
    assert once.endswith(f"{table.END}\nafter\n")
    assert "Test County ZZ" in once and "Draft" not in once and "\nold\n" not in once


def test_the_page_shows_the_figures_the_guides_carry() -> None:
    page = table.PAGE.read_text()
    shown = page.split(table.START)[1].split(table.END)[0].strip()
    assert shown == table.tables(), "run: uv run python -m equity.county_guide_table --write"


def test_the_page_says_whose_deeds_are_not_linked_yet() -> None:
    """`stored` counts deeds by the list's page: only a county in config/deed_links.yaml has
    them written."""
    by_page = {"ties": [{"id": "list_deed", "kind": "list_deed"}]}
    said = table.not_yet_linked({"wv.cabell.recorder_index": by_page,
                                 "fl.osceola.recorder_index": by_page,
                                 "pa.butler.recorder_index": _guide()})  # fmt: skip
    assert said.endswith("so not written: Osceola FL.")
