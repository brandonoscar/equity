"""What 316 real questions on the index found search missing (docs/search.md, "Questions
asked of the real index"). Every name and address here is made up."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import address_lines as al
from equity import search as s
from equity.search_index import connect

SID = "oh.testcounty.parcels"


@pytest.fixture(scope="module")
def con(tmp_path_factory: pytest.TempPathFactory) -> Iterator[duckdb.DuckDBPyConnection]:
    c = connect(tmp_path_factory.mktemp("answers") / "i.duckdb")
    c.execute(
        "INSERT INTO sources (source_id, version, state, indexed_at) VALUES (?, 'v', 'OH', now())",
        [SID],
    )
    # address id, line, city, ZIP, and the street_key as an older version of the rules wrote it
    for aid, line, city, zip5, key in [
        ("a1", "8 TESTMAIN ST", "SAMPLEVILLE", "45999", "8 TESTMAIN ST"),
        ("a2", "8 TESTMAIN ST", "OTHERTOWN", "45998", "8 TESTMAIN ST"),
        ("a3", "77 TESTY BRANCH RD", "SAMPLEVILLE", "45999", "77 TESTY BRANCH RD"),
        ("a4", "39 SOUTH TESTMOOR CREST RD", "SAMPLEVILLE", "45999", "39 S TESTMOOR CREST RD"),
        ("a5", "12 FOURTH ST", "SAMPLEVILLE", "45999", "12 FOURTH ST"),
        ("a6", "20 W 88TH ST", "SAMPLEVILLE", "45999", "20 W 88TH ST"),
        ("a7", "P.O. BOX 77", "SAMPLEVILLE", "45999", "P O BOX 77"),
        ("a8", "31 TESTELM CT", "SAMPLEVILLE", "45999", "31 TESTELM CT"),
        ("a9", "9 TESTOAK AVE UNIT 3", "SAMPLEVILLE", "45999", "9 TESTOAK AVE UNIT 3"),
        ("b1", "77 TESTPINE RD SAMPLEVILLE OH 45999", None, None,
         "77 TESTPINE RD SAMPLEVILLE OH 45999"),
    ]:  # fmt: skip
        c.execute("INSERT INTO addresses (address_id, line1, city, state, zip5, street_key) "
                  "VALUES (?, ?, ?, 'OH', ?, ?)", [aid, line, city, zip5, key])  # fmt: skip
        c.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, party_kind, "
                  "address_id) VALUES (?, ?, ?, name_key(?), 'unknown', ?)",
                  [SID, f"p-{aid}", f"TESTOWNER {aid}", f"TESTOWNER {aid}", aid])  # fmt: skip
    for pid, raw, kind in [
        ("j1", "TESTGOR XAVIER Y & TESTROG BERYL ANN", "unknown"),
        ("j2", "TESTSMI JOHN ROBERT AND MARY ELLEN", "unknown"),
        ("j3", "JOHN R & MARYLOU ANNE TESTDOE", "unknown"),
        ("j4", "TESTGOR PLUMBING HEATING AND XAVIER SUPPLY STORES", "org"),
        ("k1", "TESTKIND PAUL", "unknown"),
        ("k2", "TESTKIND PAUL", "person"),
        ("k3", "TESTKIND PAUL", "org"),
        ("k4", "TESTKIND PAUL", None),
    ]:
        c.execute("INSERT INTO names (source_id, party_id, raw_name, name_key, party_kind) "
                  "VALUES (?, ?, ?, name_key(?), ?)", [SID, pid, raw, raw, kind])  # fmt: skip
    c.execute("INSERT INTO name_words SELECT DISTINCT unnest(string_split(name_key, ' ')), "
              "name_key, source_id FROM names")  # fmt: skip
    c.execute("INSERT INTO word_sounds SELECT DISTINCT word, soundex(word) FROM name_words")
    yield c
    c.close()


def _at(con: duckdb.DuckDBPyConnection, *ask: Any, **kw: Any) -> list[str]:
    return [p["ref"].split(":p-")[1] for p in s.address_search(con, *ask, **kw)["parties"]]


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("8 Testmain Street, Sampleville, OH 45999", ["a1"]),
        ("8 Testmain Street, Sampleville, OH 45999-1234", ["a1"]),
        ("8 Testmain Street, Sampleville OH 45999", ["a1"]),
        ("8 testmain st sampleville oh 45999", ["a1"]),
        ("8 Testmain St, Othertown, OH", ["a2"]),
        ("8 Testmain St, 45998", ["a2"]),
        ("8 Testmain St", ["a1", "a2"]),
        # the post office's city is not always the record's: the ZIP and street decide
        ("8 Testmain St, Postville, OH 45999", ["a1"]),
        # another state, ZIP or city is another place
        ("8 Testmain St, Sampleville, KY 45999", []),
        ("8 Testmain St, Sampleville, OH 45000", []),
        ("8 Testmain St, Postville, OH", []),
        ("88 Testmain St, Sampleville, OH 45999", []),
        # CT ends a street as often as it names a state
        ("31 Testelm Ct", ["a8"]),
        ("31 Testelm Ct 45999", ["a8"]),
        ("31 Testelm Court, Sampleville, OH 45999", ["a8"]),
        ("77 Testpine Road, Sampleville, OH 45999", ["b1"]),
        ("77 Testpine Road, Sampleville, OH 45000", []),
        ("PO Box 77, Sampleville, OH 45999", ["a7"]),
    ],
)
def test_a_whole_address_on_one_line(
    con: duckdb.DuckDBPyConnection, typed: str, found: list[str]
) -> None:
    assert _at(con, typed) == found


@pytest.mark.parametrize(
    ("typed", "found"),
    [
        ("77 Testy Branch Road", "a3"),
        ("77 testy br rd", "a3"),
        ("39 south testmoor crest rd", "a4"),
        ("12 4th Street", "a5"),
        ("12 Fourth St", "a5"),
        ("20 West 88 Street", "a6"),
        ("PO Box 77", "a7"),
        ("P.O. Box 77", "a7"),
    ],
)
def test_a_street_is_found_under_any_version_of_the_spelling_rules(
    con: duckdb.DuckDBPyConnection, typed: str, found: str
) -> None:
    assert _at(con, typed, "45999") == [found]


def test_a_unit_no_record_gives_falls_back_to_the_building(con: duckdb.DuckDBPyConnection) -> None:
    for typed in ("8 Testmain St Apt 2, Sampleville, OH 45999",
                  "8 Testmain St, Unit 2, Sampleville, OH 45999", "8 Testmain St #2, 45999",
                  "8 testmain st apt 2 sampleville oh 45999"):  # fmt: skip
        out = s.address_search(con, typed)
        assert [p["ref"] for p in out["parties"]] == [f"{SID}:p-a1"], typed
        assert "without a unit" in str(out["notes"])
    # a unit the records do give answers alone, however it is written
    for unit in ("Unit 3", "Apt 3", "# 3"):
        out = s.address_search(con, f"9 Testoak Avenue {unit}", "45999")
        assert [p["ref"] for p in out["parties"]] == [f"{SID}:p-a9"]
        assert "notes" not in out


def test_a_list_cut_at_the_limit_says_so(con: duckdb.DuckDBPyConnection) -> None:
    out = s.address_search(con, "8 Testmain St", limit=1)
    assert len(out["parties"]) == 1 and "more than 1 parties" in str(out["notes"])
    assert "notes" not in s.address_search(con, "8 Testmain St", limit=2)


def test_every_reading_of_a_street_has_one_canonical_form() -> None:
    for line in ("77 Testy Branch Road", "12 Fourth St", "20 W 88 St", "P O Box 7", "5 St Clair"):
        assert {al.canon(k) for k in al.keys(line)} == {al.canon(line)}
        assert len(al.keys(line)) <= al.MAX_KEYS


@pytest.mark.parametrize(
    ("typed", "found"),
    [("TESTGOR XAVIER", "j1"), ("BERYL TESTROG", "j1"), ("MARY TESTSMI", "j2"),
     ("MARYLOU TESTDOE", "j3")],
)  # fmt: skip
def test_either_person_of_a_joint_record_is_found(
    con: duckdb.DuckDBPyConnection, typed: str, found: str
) -> None:
    assert [h.party_id for h in s.search(con, typed)] == [found]


def test_words_of_two_people_are_not_one_person(con: duckdb.DuckDBPyConnection) -> None:
    assert s.search(con, "XAVIER TESTROG") == []
    hit = s.search(con, "TESTGOR XAVIER")[0]
    assert (hit.rule, hit.change) == ("joint_name", "one of the names in the record")


def test_people_include_parties_of_no_stated_kind(con: duckdb.DuckDBPyConnection) -> None:
    assert {h.party_id for h in s.search(con, "PAUL TESTKIND", kind="person")} == {"k1", "k2", "k4"}
    assert {h.party_id for h in s.search(con, "PAUL TESTKIND", kind="org")} == {"k3"}


def test_no_answer_in_a_grade_names_the_grades_held(tmp_path: Path) -> None:
    c = connect(tmp_path / "g.duckdb")
    c.execute("CREATE TABLE IF NOT EXISTS judgments_ranked (source_id VARCHAR, state VARCHAR, "
              "grade VARCHAR)")  # fmt: skip
    c.execute("INSERT INTO judgments_ranked BY NAME SELECT ? AS source_id, 'OH' AS state, "
              "unnest(['C', 'C', NULL]) AS grade", [SID])  # fmt: skip
    assert "C 2, none 1" in s.other_grades(c, "OH", "A")
    assert "no judgments are held" in s.other_grades(c, "TX", "A")
