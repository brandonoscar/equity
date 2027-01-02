"""County reading guides: documents tied to parcels by what they print. Offline, made-up lake."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import county_guide_score as score
from equity import county_guides as cg

REC, ROLL = "zz.rec", "zz.parcels"
_TYPES = {"recorded_on": "DATE", "observed_on": "DATE", "retrieved_at": "TIMESTAMPTZ",
          "superseded_at": "TIMESTAMPTZ", "seq": "INTEGER", "owner_seq": "INTEGER"}  # fmt: skip


def _part(lake: Path, source: str, table: str, rows: list[dict[str, Any]], no: int = 1) -> None:
    folder = lake / source / table
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / f"{no}.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    cols = {k: _TYPES.get(k, "VARCHAR") for k in rows[0]}
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_json('{src.as_posix()}', columns={cols})) "
        f"TO '{(folder / f'{no:05d}.parquet').as_posix()}' (FORMAT parquet)"
    )
    src.unlink()
    # the build's own record that this part is finished, and what it holds
    (lake / source / "_parts").mkdir(exist_ok=True)
    marker = lake / source / "_parts" / f"{no:05d}.json"
    counts = json.loads(marker.read_text())["counts"] if marker.exists() else {}
    marker.write_text(json.dumps({"params": {}, "counts": {**counts, table: len(rows)}}))


def _doc(uid: str, text: str | None = None, kind: str = "DEED", on: str = "2026-05-01",
         place: str | None = None, number: str | None = None,
         raw: str = "D") -> dict[str, Any]:  # fmt: skip
    book, page = (place or "/").split("/")
    return {"instrument_uid": uid, "doc_type": kind, "doc_type_raw": raw, "recorded_on": on,
            "instrument_number": number, "book_type": "OR", "book": book or None,
            "page": page or None, "legal_desc_raw": text, "jurisdiction": "99001",
            "source_id": REC, "source_record_id": f"sr-{uid}", "record_key": uid,
            "source_uri": "https://x.test", "retrieved_at": "2026-12-01T00:00:00Z",
            "content_sha256": "a" * 64, "superseded_at": None}  # fmt: skip


def _parcel(no: str, owner: str = "TESTOWNER, NOBODY", deed: str | None = None,
            street: str | None = None) -> dict[str, Any]:  # fmt: skip
    return {"no": no, "owner": owner, "deed": deed, "street": street}


def _roll(lake: Path, parcels: list[dict[str, Any]]) -> None:
    live = {"superseded_at": None}
    uid = {p["no"]: "99001-" + "".join(c for c in p["no"] if c.isalnum()) for p in parcels}
    _part(lake, ROLL, "parcel", [
        {"parcel_uid": uid[p["no"]], "parid_raw": p["no"], "situs_address_id": f"a-{p['no']}",
         **live} for p in parcels])  # fmt: skip
    _part(lake, ROLL, "address", [
        {"address_id": f"a-{p['no']}", "line1": p["street"], "city": "TESTTOWN",
         "zip5": "00000", **live} for p in parcels])  # fmt: skip
    _part(lake, ROLL, "party", [
        {"party_id": f"p-{p['no']}", "raw_name": p["owner"], **live} for p in parcels])  # fmt: skip
    _part(lake, ROLL, "owner_snapshot", [
        {"parcel_uid": uid[p["no"]], "party_id": f"p-{p['no']}", "observed_on": "2026-06-30",
         "deed_book": (p["deed"] or "/").split("/")[0] or None,
         "deed_page": (p["deed"] or "/").split("/")[1] or None, **live}
        for p in parcels])  # fmt: skip


HEAD = {"version": 1, "source_id": REC, "roll": {"source_id": ROLL, "county": "99001"}}


def _guide(ties: list[dict[str, Any]], **more: Any) -> cg.Guide:
    return cg.parse({**HEAD, "ties": ties, **more})


def _ties(lake: Path, guide: cg.Guide) -> cg.Ties:
    return cg.build(duckdb.connect(), lake, guide)


def _tied(lake: Path, guide: cg.Guide) -> dict[str, tuple[str, ...]]:
    ties = _ties(lake, guide)
    got = {d.uid: ties.first(d)[1].parcels for d in ties.docs}
    return {uid: tuple(p.split("-", 1)[1] for p in ps) for uid, ps in got.items() if ps}


STREET = {"id": "street", "document": {"pattern": "(?P<n>.+)"},
          "roll": {"fields": {"n": {"from": "situs_line1"}}}}  # fmt: skip
NUMBER = {"id": "printed", "kind": "number",
          "document": {"pattern": r"PARCEL: (?P<n>[0-9-]+)", "steps": {"n": ["keep_alnum"]}},
          "roll": {"fields": {"n": {"from": "parid_raw", "steps": ["keep_alnum"]}}}}  # fmt: skip


# --- reading ------------------------------------------------------------------------------


def _read(document: dict[str, Any], text: str,
          tables: dict[str, dict[str, str]] | None = None) -> list[str]:  # fmt: skip
    guide = _guide([{"id": "x", "document": document}], tables=tables or {})
    reader = guide.ties[0].document
    assert reader is not None
    return [r.key for r in reader.read([text])]


def test_every_number_a_document_prints_is_read_once() -> None:
    doc = {"pattern": r"PARCEL: (?P<n>\S+)"}
    assert _read(doc, "Parcel: 1-2  Parcel: 3-4 parcel:  1-2") == ["1-2", "3-4"]


def test_a_town_printed_once_holds_until_the_next_town() -> None:
    doc = {"split": r"\|", "carry": {"town": r"TOWN: (\w+)", "ward": r"WARD: (\w+)"},
           "pattern": r"LOT: (?P<lot>\d+)", "steps": {"town": [{"table": "code"}]},
           "key": "{town}.{ward?}.{lot}"}  # fmt: skip
    codes = {"code": {"ALPHA": "01", "BETA": "02"}}
    text = "Town: Alpha Ward: 3 Lot: 1 | Lot: 2 | Town: Beta Lot: 9 | Town: Gamma Lot: 5"
    # a new town clears the ward; a town the table does not hold gives no key
    assert _read(doc, text, codes) == ["01.3.1", "01.3.2", "02..9"]


@pytest.mark.parametrize(("steps", "text", "want"), [
    (["keep_alnum"], "1-2.3", "123"),
    (["strip_zeros"], "0070", "70"),
    (["strip_zeros"], "000", "0"),
    ([{"drop_left": 2}], "AB12", "12"),
    ([{"drop_right": 2}], "AB12", "AB"),
    ([{"pad_left": 4}], "12", "0012"),
    ([{"insert": {"at": 2, "text": "-"}}], "1234", "12-34"),
    ([{"replace": {"pattern": r"^(\d)(\d)$", "with": r"\2\1"}}], "12", "21"),
    ([{"table_or_same": "t"}], "A", "ONE"),
    ([{"table_or_same": "t"}], "Z", "Z"),
    ([{"table": "t"}], "A|9", "ONE"),
    ([{"table": "t"}], "Z", None),
    ([{"keep": r"\d+"}], "12A", None),
    ([{"prefix": {"when": r"\d", "with": "0"}}], "7", "07"),
    ([{"prefix": {"when": r"\d", "with": "0"}}], "77", "77"),
    ([{"suffix": {"when": r"\d", "with": "-0"}}], "7", "7-0"),
    (["street"], "12 N. MAIN STREET", "12 N MAIN ST"),
    (["street"], "9 4TH AVENUE", "9 4 AVE"),
    (["words"], "LOT A A", "A LOT"),
])  # fmt: skip
def test_steps(steps: list[Any], text: str, want: str | None) -> None:
    got = _read({"pattern": "(?P<n>.+)", "steps": {"n": steps}}, text, {"t": {"a": "ONE"}})
    assert got == ([] if want is None else [want])


@pytest.mark.parametrize(("change", "message"), [
    ({"version": 2}, "only 1 is known"),
    ({"surprise": 1}, "unknown surprise"),
    ({"roll": {"source_id": ROLL, "county": "99"}}, "five digits"),
    ({"roll": {"source_id": ROLL, "county": "99001", "owners_as_of": date(2026, 1, 1)}},
     "go together"),
    ({"tables": {"t": {"A": 7}}}, "must be text"),
    ({"ties": [{"id": "x", "document": {"pattern": "("}}]}, "pattern"),
    ({"ties": [{"id": "x", "document": {"pattern": r"\d+"}}]}, "named group"),
    ({"ties": [{"id": "x", "document": {"pattern": "(?P<n>.)", "key": "{m}"}}]}, "no field m"),
    ({"ties": [{"id": "x", "document": {"pattern": "(?P<n>.)", "steps": {"n": ["guess"]}}}]},
     "unknown step guess"),
    ({"ties": [{"id": "x", "document": {"steps": {"n": [{"table": "none"}]}}}]}, "no table none"),
    ({"ties": [{"id": "x", "kind": "maybe"}]}, "must be one of"),
    ({"ties": [{"id": "x", "doc_types": ["LETTER"], "document": {}}]}, "LETTER"),
    ({"ties": [NUMBER, NUMBER]}, "same id"),
    ({"ties": [{"id": "x", "kind": "cited", "doc_types": ["RELEASE"]}]}, "needs citations"),
    ({"ties": [{"id": "x", "kind": "lot_in_number", "document": {"pattern": "(?P<lot>.)"}}]},
     "group named plat"),
    ({"ties": [NUMBER | {"reads_lot": "no"}]}, "true, on the kind number only"),
    ({"ties": [NUMBER | {"kind": "same_lot", "reads_lot": True}]}, "on the kind number only"),
])  # fmt: skip
def test_a_guide_that_is_not_well_formed_is_refused(change: dict[str, Any], message: str) -> None:
    good: dict[str, Any] = {**HEAD, "ties": [NUMBER]}
    cg.parse(good)
    with pytest.raises(cg.GuideError, match=message):
        cg.parse(good | change)


# --- tying --------------------------------------------------------------------------------


def test_a_printed_number_ties_when_one_parcel_has_it(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1-2"), _parcel("3-4"), _parcel("5-6")])
    _part(tmp_path, REC, "instrument", [
        _doc("one", "Parcel: 12"), _doc("two", "Parcel: 1-2 Parcel: 3-4"),
        _doc("none", "Parcel: 99"), _doc("text", "LOT 5"), _doc("empty")])  # fmt: skip
    assert _tied(tmp_path, _guide([NUMBER])) == {"one": ("12",), "two": ("12", "34")}


def test_a_key_two_parcels_share_ties_nothing(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1-2", street="5 OAK ST"), _parcel("3-4", street="5 OAK STREET"),
                     _parcel("5-6", street="7 OAK ST")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [_doc("a", "5 Oak Street"), _doc("b", "7 Oak Street")])
    guide = _guide([{
        "id": "street", "document": {"pattern": "(?P<n>.+)", "steps": {"n": ["street"]}},
        "roll": {"fields": {"n": {"from": "situs_line1", "steps": ["street"]}}}}])  # fmt: skip
    assert _tied(tmp_path, guide) == {"b": ("56",)}
    ties = _ties(tmp_path, guide)
    assert ties.result(guide.ties[0], ties.library.docs["a"]).several == 1


LOT = {"id": "lot", "kind": "same_lot",
       "document": {"pattern": r"(?P<plat>[A-Z]+) LOT (?P<lot>\d+)"}}  # fmt: skip


def test_a_lot_is_learned_from_documents_that_print_the_number_too(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1"), _parcel("2"), _parcel("3")])
    _part(tmp_path, REC, "instrument", [
        _doc("teacher", "Elm lot 7 Parcel: 1"), _doc("pupil", "ELM LOT 7"),
        _doc("t2", "Oak lot 1 Parcel: 2"), _doc("t3", "Oak lot 1 Parcel: 3"),
        _doc("torn", "OAK LOT 1"),  # its teachers disagree
        _doc("wide", "Ash lot 1 Ash lot 2 Parcel: 3"),  # two lots teach nothing
        _doc("lone", "ASH LOT 2")])  # fmt: skip
    guide = _guide([NUMBER, LOT])
    got = _tied(tmp_path, guide)
    assert got["pupil"] == ("1",) and not {"torn", "lone"} & set(got)
    ties = _ties(tmp_path, guide)
    # a document is not its own proof: with its own lesson left out, the teacher knows nothing
    assert ties.result(guide.ties[1], ties.library.docs["teacher"]).parcels == ()


IN_NUMBER = {"id": "inside", "kind": "lot_in_number", "owner_teaches": True,
             "document": {"pattern": r"(?P<plat>[A-Z]+) (?:BLK (?P<block>\w) )?LOT (?P<lot>\d+)"},
             "roll": {"fields": {
                 "code": {"from": "parid_raw", "pattern": r"^(\d+)-"},
                 "block": {"from": "parid_raw", "pattern": r"-([A-Z])\."},
                 "lot": {"from": "parid_raw", "pattern": r"(\d+)$",
                         "steps": ["strip_zeros"]}}}}  # fmt: skip


def test_a_plat_name_learns_its_code_in_the_parcel_number(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("77-A.0001"), _parcel("77-A.0002"), _parcel("77-B.0002"),
                     _parcel("88-0002")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("teacher", "Elm blk A lot 1 Parcel: 77-10001"), _doc("pupil", "ELM BLK A LOT 2"),
        _doc("other", "ELM LOT 2"), _doc("unknown", "OAK LOT 2")])  # fmt: skip
    as_printed = [{"replace": {"pattern": r"A\.", "with": "1"}}]
    number = {**NUMBER, "document": {"pattern": r"PARCEL: (?P<n>[0-9-]+)"},
              "roll": {"fields": {"n": {"from": "parid_raw", "steps": as_printed}}}}  # fmt: skip
    got = _tied(tmp_path, _guide([number, IN_NUMBER]))
    assert got == {"teacher": ("77A0001",), "pupil": ("77A0002",)}


def test_the_list_s_own_last_deed(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1", deed="0012/0034"), _parcel("2", deed="12/35"),
                     _parcel("3", deed="12/35"), _parcel("4", deed="12/36"),
                     _parcel("5", deed="12/37")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("one", place="12/34"), _doc("both", place="12/35"),
        _doc("x1", place="12/36"), _doc("x2", place="12/36", kind="MORTGAGE"),  # not alone
        _doc("late", place="12/37", on="2026-12-01")])  # after the list was read  # fmt: skip
    assert _tied(tmp_path, _guide([{"id": "deed", "kind": "list_deed"}])) == {
        "one": ("1",), "both": ("2", "3")}  # fmt: skip


def test_a_column_that_is_empty_in_a_whole_file_is_not_in_it(tmp_path: Path) -> None:
    """Colorado's list has no street, some indexes print no text on a whole day."""

    def without(row: dict[str, Any], *gone: str) -> dict[str, Any]:
        return {k: v for k, v in row.items() if k not in gone}

    row = {"parcel_uid": "99001-1", "parid_raw": "1", "superseded_at": None}
    _part(tmp_path, ROLL, "parcel", [row])
    _part(tmp_path, ROLL, "owner_snapshot", [
        {"parcel_uid": "99001-1", "party_id": "p", "observed_on": "2026-06-30"}])  # fmt: skip
    _part(tmp_path, ROLL, "address", [{"address_id": "a", "city": "TESTTOWN"}])
    _part(tmp_path, REC, "instrument", [_doc("a", "Parcel: 1")], 1)
    _part(tmp_path, REC, "instrument", [
        without(_doc("b"), "legal_desc_raw", "book", "page", "instrument_number")], 2)  # fmt: skip
    by_street = {"id": "street", "kind": "number", "document": {"pattern": "(?P<s>.+)"},
                 "roll": {"fields": {"s": {"from": "situs_line1"}}}}  # fmt: skip
    deed = {"id": "deed", "kind": "list_deed"}
    assert _tied(tmp_path, _guide([deed, by_street, NUMBER])) == {"a": ("1",)}


CITES = {"citations": [{"id": "page", "document": {"pattern": r"OR (?P<book>\d+)/(?P<page>\d+)"},
                        "doc_types": {"RELEASE": "releases"}, "finds": ["MORTGAGE"]}]}  # fmt: skip


def test_a_release_takes_the_parcel_of_the_loan_it_cites(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1"), _parcel("2")])
    _part(tmp_path, REC, "instrument", [
        _doc("loan", "Parcel: 1", "MORTGAGE", "2020-01-01", "0050/7"),
        _doc("deed", "Parcel: 2", "DEED", "2020-01-01", "50/8"),
        _doc("paid", "OR 50/007", "RELEASE"), _doc("wrong", "OR 50/8", "RELEASE"),
        _doc("early", "OR 50/7", "RELEASE", "2019-01-01")])  # fmt: skip
    cited = {"id": "by_loan", "kind": "cited", "doc_types": ["RELEASE"]}
    guide = _guide([NUMBER, cited], **CITES)
    assert _tied(tmp_path, guide) == {"loan": ("1",), "deed": ("2",), "paid": ("1",)}
    ties = _ties(tmp_path, guide)
    hit = ties.library.cites(guide.citations[0], ties.library.docs["paid"])
    assert hit is not None and (hit.ref_type, hit.found) == ("releases", ("loan",))


# --- how often it is right ----------------------------------------------------------------


def _people(lake: Path, rows: list[tuple[str, str, str]], no: int = 1) -> None:
    live = {"superseded_at": None}
    _part(lake, REC, "instrument_party", [
        {"instrument_uid": uid, "role": role, "party_id": f"{uid}-{role}", "seq": 1, **live}
        for uid, role, _ in rows], no)  # fmt: skip
    party = [{"party_id": f"{uid}-{role}", "raw_name": who, **live} for uid, role, who in rows]
    _part(lake, REC, "party", party, no)


def _score(lake: Path, guide: cg.Guide, half: str = "held", **more: Any) -> score.Scorer:
    return score.Scorer(duckdb.connect(), lake, guide, half, **more)


def test_the_owner_check_counts_right_wrong_and_unknown(tmp_path: Path) -> None:
    names = [f"TESTOWNER{chr(65 + i)}, {chr(65 + i)}NNA" for i in range(26)]
    _roll(tmp_path, [_parcel(str(i), n) for i, n in enumerate(names)])
    docs = [_doc(f"d{i}", f"Parcel: {i}", "MORTGAGE", "2026-05-01") for i in range(24)]
    docs[0]["legal_desc_raw"] = "Parcel: 1"  # its borrower is on parcel 0
    docs[23]["recorded_on"] = "2020-01-01"  # too old to be judged by today's owner
    _part(tmp_path, REC, "instrument", docs)
    who = [(f"d{i}", "borrower", names[i]) for i in range(24)]
    who[2] = ("d2", "borrower", "TESTOWNER, MOVEDAWAY")
    who[3] = ("d3", "borrower", "TESTOWNER HOLDINGS LLC")  # companies are left out
    _people(tmp_path, who)
    s = _score(tmp_path, _guide([NUMBER]))
    row = s.report()["ties"]["printed"]["MORTGAGE"]
    assert (row["documents"], row["printed"], row["one_parcel"]) == (24, 24, 24)
    owner = row["checks"]["owner"]
    assert (owner["right"], owner["of"], owner["unknown"]) == (20, 21, 2)
    assert row["verdict"] == "possible"  # too few checks to call it a link
    assert s.wrong[("printed", "MORTGAGE", "owner")] == ["d0"]
    assert not _score(tmp_path, _guide([NUMBER]), "tune").docs  # the file has an odd number


@pytest.mark.parametrize(("bad", "verdict"), [(3, "links"), (4, "possible")])
def test_links_needs_enough_checks_and_98_in_100(tmp_path: Path, bad: int, verdict: str) -> None:
    n = 160
    names = [f"TESTOWNER{'ABCDEFGH'[i // 26]}{chr(65 + i % 26)}, ANNA" for i in range(n)]
    _roll(tmp_path, [_parcel(str(i), who) for i, who in enumerate(names)])
    docs = [_doc(f"d{i}", f"Parcel: {(i + 1) % n if i < bad else i}") for i in range(n)]
    _part(tmp_path, REC, "instrument", docs)
    _people(tmp_path, [(f"d{i}", "grantee", names[i]) for i in range(n)])
    s = _score(tmp_path, _guide([NUMBER]))
    row = s.report()["ties"]["printed"]["DEED"]
    assert row["checks"]["owner"] == {"right": n - bad, "of": n, "chance": 0.0}
    assert row["verdict"] == verdict


def test_shares_can_come_from_the_spread_files_alone(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1")])
    _part(tmp_path, REC, "instrument", [_doc(f"a{i}", "Parcel: 1") for i in range(20)], 1)
    _part(tmp_path, REC, "instrument", [_doc(f"b{i}", "nothing") for i in range(20)], 3)
    row = _score(tmp_path, _guide([NUMBER]), shares_from=["00001.parquet"]).report()
    assert row["ties"]["printed"]["DEED"]["documents"] == 20 and row["files_checked"] == 2


def test_a_type_that_the_spread_files_do_not_have_is_printed_too(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1")])
    _part(tmp_path, REC, "instrument", [_doc("loan", "Parcel: 1", "MORTGAGE", place="50/7")], 1)
    _part(tmp_path, REC, "instrument", [
        _doc(f"r{i}", "OR 50/7", "RELEASE") for i in range(20)], 3)  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER], **CITES), shares_from=["00001.parquet"])
    report = s.report()
    assert report["citations"]["page"]["RELEASE"]["documents"] == 0
    assert any("RELEASE" in line and "printed 0.0%" in line for line in score.lines(report))


@pytest.mark.parametrize(("name", "other", "want"), [
    ("TESTOWNER, ANNA B", "TESTOWNER ANNA", True),
    ("TESTOWNER, ANNA", "TESTOWNER BERTHA", False),
    ("TESTOWNER", "TESTOWNER ANNA", False),  # a surname alone is nobody
    ("TESTCO HOMES LLC", "TESTCO HOMES INC", True),
    ("TESTCO LLC", "TESTCO HOMES LLC", False),
    ("T & R INC", "T & R Inc", True),  # nothing but single letters: the same text
    ("TESTCO COMPANY LLC THE", "TESTCO COMPANY LLC", True),
])  # fmt: skip
def test_the_same_name(name: str, other: str, want: bool) -> None:
    assert score.same(score.words(name), score.words(other)) is want


def test_a_company_spelled_letter_by_letter_is_a_company() -> None:
    spelled = score.words("Testco Home Buyers L L C")
    assert spelled.org and spelled.words == {"TESTCO", "HOME", "BUYERS"}
    assert not score.words("TESTOWNER, ANNA L").org


def test_what_the_owner_check_cannot_say(tmp_path: Path) -> None:
    """A deed to a family trust is right when the list names the trust; a list that prints the
    surname alone says nothing; so does a document with companies alone."""
    _roll(tmp_path, [_parcel("1", "TESTOWNER FAMILY TRUST"), _parcel("2", "OTHERTEST TRUST"),
                     _parcel("3", "TESTOWNER, ANNA"), _parcel("4", "TESTCO LLC"),
                     _parcel("5", "NOBODY, NEW")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc(f"d{i}", f"Parcel: {i}", "MORTGAGE") for i in (1, 2, 4, 5)])  # fmt: skip
    _people(tmp_path, [
        ("d1", "borrower", "TESTOWNER, ANNA TRUSTEE"), ("d2", "borrower", "OTHERTEST, ANNA"),
        ("d4", "borrower", "TESTCO LLC"), ("d5", "borrower", "TESTOWNER, ANNA")])  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER]))
    got = {d.uid: s.judge_owner(d, s.ties.result(s.guide.ties[0], d).parcels[0]) for d in s.docs}
    assert got == {"d1": None, "d2": None, "d4": None, "d5": False}


def test_a_citation_is_tested_by_names_and_by_the_amount(tmp_path: Path) -> None:
    """`paid` and its lien share the debtor and the amount; `moved` shares only a lender, on
    the other side; `typo` cites a lien of someone else with another amount."""
    _roll(tmp_path, [_parcel("1")])
    _part(tmp_path, REC, "instrument", [
        _doc("lien", "Amount 1,484.27", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("lien2", "Amount 5.00", "MORTGAGE", "2020-01-01", "50/8"),
        _doc("paid", "OR 50/7 amount 1484.27", "RELEASE"),
        _doc("moved", "OR 50/8", "RELEASE"), _doc("typo", "OR 50/8 amount 9.00", "RELEASE"),
        *(_doc(f"x{i}", "", "RELEASE") for i in range(20))])  # fmt: skip
    _people(tmp_path, [
        ("lien", "borrower", "TESTOWNER, ANNA"), ("lien2", "borrower", "OTHERTEST, BERTA"),
        ("lien2", "lender", "TESTCO LOANS INC"), ("paid", "borrower", "TESTOWNER, ANNA"),
        ("moved", "borrower", "THIRDTEST, CARLA"), ("moved", "assignor", "TESTCO LOANS INC"),
        ("typo", "borrower", "FOURTHTEST, DORA")])  # fmt: skip
    cites = [{**CITES["citations"][0], "amount": r"AMOUNT ([\d,]+\.\d\d)"}]
    s = _score(tmp_path, _guide([NUMBER], citations=cites))
    row = s.report()["citations"]["page"]["RELEASE"]
    assert {k: (c["right"], c["of"]) for k, c in row["checks"].items()} == {
        "same_name": (1, 3), "any_name": (2, 3), "amount": (1, 2)}  # fmt: skip
    assert row["verdict"] == "possible" and row["found"] == 3


@pytest.mark.parametrize(
    ("bad", "loans_off", "tests", "verdict"),
    [(3, 0, True, "links"), (4, 0, True, "possible"), (0, 9, True, "possible"),
     (0, 0, False, "possible")],
)  # fmt: skip
def test_a_release_s_parcel_is_tested_by_the_loan_it_cites(
    tmp_path: Path, bad: int, loans_off: int, tests: bool, verdict: str
) -> None:
    """The owner check cannot test a release. The loan it cites can, once loans passed their own
    check (`loans_off`: too many are on a stranger's parcel), and only where the guide asks."""
    n = 160
    names = [f"TESTOWNER{'ABCDEFGH'[i // 26]}{chr(65 + i % 26)}, ANNA" for i in range(n)]
    _roll(tmp_path, [_parcel(str(i), who) for i, who in enumerate(names)])
    _part(tmp_path, REC, "instrument", [
        *(_doc(f"m{i}", f"Parcel: {(i + 1) % n if i < loans_off else i}", "MORTGAGE")
          for i in range(n)),
        *(_doc(f"r{i}", f"Parcel: {(i + 1) % n if i < bad else i}", "RELEASE", "2026-06-01")
          for i in range(n)),
        _doc("two", "Parcel: 1", "RELEASE"),
        _doc("early", "Parcel: 7", "RELEASE", "2026-04-01")])  # fmt: skip
    _people(tmp_path, [(f"m{i}", "borrower", names[i]) for i in range(n)])
    live = {"ref_type": "releases", "superseded_at": None}
    _part(tmp_path, REC, "instrument_ref", [
        *({"from_uid": f"r{i}", "to_uid": f"m{i}", **live} for i in range(n)),
        {"from_uid": "two", "to_uid": "m1", **live},  # two loans: no single answer
        {"from_uid": "early", "to_uid": "m3", **live},  # a loan recorded after it: a misprint
        {"from_uid": "two", "to_uid": "m2", **live}])  # fmt: skip
    cites = [{"id": "its_loan", "stored": True, **({"tests_ties": True} if tests else {})}]
    # a rule that reads a lot: a release does not pass on the word of other types
    s = _score(tmp_path, _guide([{**NUMBER, "reads_lot": True}], citations=cites))
    row = s.report()["ties"]["printed"]["RELEASE"]
    want = {"right": n - bad, "of": n, "unknown": 2, "chance": 0.0}
    assert row["checks"] == ({"its_loan": want} if tests and not loans_off else {})
    assert row["verdict"] == verdict
    assert ("printed", "RELEASE") not in s.tested  # a release proves no other paper


@pytest.mark.parametrize(("bad", "verdict"), [(2, "links"), (3, "possible")])
def test_loans_that_fall_afterwards_vouch_for_no_release(
    tmp_path: Path, bad: int, verdict: str
) -> None:
    """20 loans are tied by the lot alone. With 3 of them wrong the lot rule falls for loans,
    though 157 of all 160 are right, and the releases it ties like their loans fall with them."""
    n = 160
    names = [f"TESTOWNER{'ABCDEFGH'[i // 26]}{chr(65 + i % 26)}, ANNA" for i in range(n)]
    lots = [i - bad if i >= n - bad else i for i in range(n)]
    _roll(tmp_path, [_parcel(str(i), who) for i, who in enumerate(names)])
    _part(tmp_path, REC, "instrument", [
        *(_doc(f"m{i}", f"Lot: {lots[i]}" + (f" Parcel: {i}" if i < n - 20 else ""), "MORTGAGE")
          for i in range(n)),
        *(_doc(f"r{i}", f"Lot: {lots[i]}", "RELEASE", "2026-06-01")
          for i in range(n))])  # fmt: skip
    _people(tmp_path, [(f"m{i}", "borrower", names[i]) for i in range(n)])
    _part(tmp_path, REC, "instrument_ref", [
        {"from_uid": f"r{i}", "to_uid": f"m{i}", "ref_type": "releases", "superseded_at": None}
        for i in range(n)])  # fmt: skip
    reader = {"pattern": r"LOT: (?P<n>[0-9-]+)", "steps": {"n": ["keep_alnum"]}}
    lot = {**NUMBER, "id": "lot", "reads_lot": True, "document": reader}
    cites = [{"id": "its_loan", "stored": True, "tests_ties": True}]
    rows = _score(tmp_path, _guide([NUMBER, lot], citations=cites)).report()["ties"]["lot"]
    assert rows["MORTGAGE"]["verdict"] == rows["RELEASE"]["verdict"] == verdict
    assert ("its_loan" in rows["RELEASE"]["checks"]) is (verdict == "links")


def test_only_a_stored_citation_can_test_a_release() -> None:
    with pytest.raises(cg.GuideError, match="tests_ties"):
        _guide([NUMBER], citations=[{**CITES["citations"][0], "tests_ties": True}])


def test_one_of_a_couple_on_each_paper_says_nothing(tmp_path: Path) -> None:
    """The release names the husband and the loan the wife: neither right nor wrong. A company
    that begins with their surname is somebody else."""
    _roll(tmp_path, [_parcel("1")])
    _part(tmp_path, REC, "instrument", [
        _doc("loan", "", "MORTGAGE", "2020-01-01", "50/7"), _doc("couple", "OR 50/7", "RELEASE"),
        _doc("shop", "OR 50/7", "RELEASE"), _doc("nameless", "OR 50/7", "RELEASE")])  # fmt: skip
    _people(tmp_path, [
        ("loan", "borrower", "TESTOWNER, ANNA"), ("couple", "borrower", "TESTOWNER, BERT"),
        ("shop", "borrower", "TESTOWNER PLUMBING LLC")])  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER], **CITES))
    for name, judge in s.citation_checks(s.guide.citations[0])[:2]:
        got = {
            uid: judge(s.ties.library.docs[uid], "loan") for uid in ("couple", "shop", "nameless")
        }
        assert got == {"couple": None, "shop": False, "nameless": None}, name


def test_a_check_looks_only_at_its_own_document_types(tmp_path: Path) -> None:
    check = {"id": "town", "doc_types": ["DEED"], "document": {"pattern": r"TOWN (?P<t>\d)"},
             "roll": {"fields": {"t": {"from": "parid_raw", "pattern": r"^(\d)"}}}}  # fmt: skip
    _roll(tmp_path, [_parcel("1"), _parcel("2")])
    _part(tmp_path, REC, "instrument", [
        _doc("deed", "Town 1 Parcel: 1"), _doc("typo", "Town 2 Parcel: 1"),
        _doc("loan", "Town 2 Parcel: 1", "MORTGAGE")])  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER], checks=[check]))
    judge = dict(s.checks(s.guide.ties[0]))["town"]
    assert {d.uid: judge(d, "99001-1") for d in s.docs} == {
        "deed": True, "typo": False, "loan": None}  # fmt: skip


def test_what_chance_would_give_is_taken_off_first() -> None:
    for chance, want in ((0.0, "links"), (0.2, "possible")):
        verdict = score.Verdict()
        verdict.add(score.Tally(right=196, wrong=4, chance=chance))  # 98.0%
        assert str(verdict) == want
    verdict.add(score.Tally(right=200))
    verdict.add(score.Tally(right=180, wrong=20))  # one check of this size under 95% spoils it
    assert str(verdict) == "possible"


def test_the_day_the_owner_list_runs_to(tmp_path: Path) -> None:
    """Forty deeds, two a day: the list, read on June 30, knows the buyers of May only."""
    n = 40
    buyers = [f"TESTOWNER, {'AB'[i // 26]}{chr(65 + i % 26)}X" for i in range(n)]
    knows = [i < 30 for i in range(n)]
    _roll(tmp_path, [_parcel(str(i), buyers[i] if knows[i] else f"SELLERTEST, X{i}Y")
                     for i in range(n)])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc(f"d{i}", f"Parcel: {i}", on=f"2026-05-{10 + i // 2}") for i in range(n)])  # fmt: skip
    _people(tmp_path, [(f"d{i}", role, who) for i in range(n) for role, who in (
        ("grantee", buyers[i]), ("grantor", f"SELLERTEST, X{i}Y"))])  # fmt: skip
    day, days = score.list_day(_score(tmp_path, _guide([NUMBER])))
    assert day == date(2026, 5, 24) and days[date(2026, 5, 25)] == [0, 2]


# --- the second source --------------------------------------------------------------------


@pytest.mark.parametrize(("paper", "place", "number"), [
    ({"source_id": "zz.sales"}, "12/34", None),
    ({"source_id": "zz.sales", "pattern": r"-(?P<book>\d+)-(?P<page>\d+)$"}, "12/34", None),
    ({"source_id": "zz.sales", "pattern": r"^S(?P<number>\d+)-"}, None, "2026001"),
])  # fmt: skip
def test_the_same_paper_in_a_second_source(
    tmp_path: Path, paper: dict[str, Any], place: str | None, number: str | None
) -> None:
    _roll(tmp_path, [_parcel("1"), _parcel("2")])
    sale = _doc("s1", place="0012/034", number="S2026001-X-12-34")
    _part(tmp_path, "zz.sales", "instrument", [sale, _doc("s2", place="12/99", number="S9-1-2")])
    _part(tmp_path, "zz.sales", "instrument_parcel", [
        {"instrument_uid": "s1", "parcel_uid": "99001-1", "superseded_at": None},
        {"instrument_uid": "s1", "parcel_uid": "99001-9", "superseded_at": None},  # not listed
        {"instrument_uid": "s2", "parcel_uid": "99001-2", "superseded_at": None}])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("deed", place=place, number=number), _doc("other", place="12/35", number="77"),
        _doc("loan", kind="MORTGAGE", place="12/99", number="9")])  # fmt: skip
    guide = _guide([{"id": "sales", "kind": "same_paper", "paper": paper}])
    assert _tied(tmp_path, guide) == {"deed": ("1",)}


def test_a_second_list_is_met_by_its_own_number_printed_in_our_text(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1"), _parcel("2"), _parcel("3")])
    _part(tmp_path, "zz.sales", "instrument", [
        _doc(f"s{i}", number=f"2024-00{i}-X") for i in (1, 2, 3)])  # fmt: skip
    _part(tmp_path, "zz.sales", "instrument_parcel", [
        {"instrument_uid": f"s{i}", "parcel_uid": f"99001-{i}", "superseded_at": None}
        for i in (1, 2, 3)])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("one", "Elm TransNo:2024-001"), _doc("two", "TransNo:2024-02 TransNo:2024-9"),
        _doc("again", "TransNo:2024-002"),  # two papers print number 2
        _doc("loan", "TransNo:2024-003", "MORTGAGE")])  # not a deed  # fmt: skip
    rule = {
        "id": "transfer",
        "kind": "same_paper",
        "paper": {"source_id": "zz.sales", "pattern": r"^(?P<number>\d{4}-\d+)-X$"},
        "document": {"pattern": r"TRANSNO:(?P<y>\d{4})-0*(?P<n>\d+)", "key": "{y}-00{n}"},
    }
    assert _tied(tmp_path, _guide([rule])) == {"one": ("1",)}
    loans = {**rule, "doc_types": ["MORTGAGE"]}
    assert _tied(tmp_path, _guide([loans])) == {"loan": ("3",)}
    with pytest.raises(cg.GuideError, match="the group number"):
        _guide([{**rule, "paper": {"source_id": "zz.sales"}}])


def test_a_second_list_s_paper_is_of_the_same_year_and_the_only_one(tmp_path: Path) -> None:
    """Book numbers start again: book 12 page 34 of 1961 is not book 12 page 34 of 2021."""
    _roll(tmp_path, [_parcel("1"), _parcel("2")])
    sold = {"old": ("12/34", "1961-03-01", 1), "new": ("12/35", "2021-04-05", 1),
            "older": ("12/35", "1961-03-01", 2), "a": ("12/36", "2021-04-05", 1),
            "b": ("12/36", "2021-05-06", 2), "c": ("12/37", "2021-04-05", 1),
            "d": ("12/37", "2021-04-05", 2)}  # fmt: skip
    _part(tmp_path, "zz.sales", "instrument", [
        _doc(uid, place=place, on=on) for uid, (place, on, _) in sold.items()])  # fmt: skip
    _part(tmp_path, "zz.sales", "instrument_parcel", [
        {"instrument_uid": uid, "parcel_uid": f"99001-{p}", "superseded_at": None}
        for uid, (_, _, p) in sold.items()])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc(f"at{n}", place=f"12/{n}", on="2021-05-05") for n in (34, 35, 36, 37)])  # fmt: skip
    guide = _guide([{"id": "sales", "kind": "same_paper", "paper": {"source_id": "zz.sales"}}])
    assert _tied(tmp_path, guide) == {"at35": ("1",), "at37": ("1", "2")}


def test_a_deed_page_read_as_a_number_needs_the_only_deed_there(tmp_path: Path) -> None:
    """As list_deed does, but among the types the rule reads: loans have books of their own."""
    _roll(tmp_path, [_parcel("1", deed="12/34"), _parcel("2", deed="12/35"),
                     _parcel("3", deed="12/36")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("one", place="12/34"), _doc("twin", place="0012/034"), _doc("deed", place="12/35"),
        _doc("loan", kind="MORTGAGE", place="12/35"),
        _doc("late", place="12/36", on="2026-07-01")])  # after the list was read  # fmt: skip
    rule = {"id": "page", "doc_types": ["DEED"],
            "document": {"from": "book_page", "pattern": r"^0*(?P<b>\d+)/0*(?P<p>\d+)$",
                         "key": "{b}/{p}"},
            "roll": {"fields": {"n": {"from": "deed"}}}}  # fmt: skip
    assert _tied(tmp_path, _guide([rule])) == {"deed": ("2",)}


def test_one_teacher_against_two_is_a_disagreement(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1"), _parcel("2")])
    papers = [_doc("t1", "Elm lot 7 Parcel: 1"), _doc("t2", "Elm lot 7 Parcel: 1"),
              _doc("pupil", "Elm lot 7")]  # fmt: skip
    guide = _guide([NUMBER, {**LOT, "min_teachers": 2}])
    _part(tmp_path, REC, "instrument", papers)
    assert _tied(tmp_path, guide)["pupil"] == ("1",)
    _part(tmp_path, REC, "instrument", [*papers, _doc("t3", "Elm lot 7 Parcel: 2")])
    assert "pupil" not in _tied(tmp_path, guide)


def test_a_small_check_that_is_clearly_low_fails_a_rule() -> None:
    papers = [(cg.Doc(str(i), "DEED", "D", date(2026, 1, 1), *[None] * 5, 1), str(i))
              for i in range(200)]  # fmt: skip
    for right, of, want in ((17, 20, "possible"), (18, 20, "links"), (16, 19, "links")):
        verdict = score.Verdict()
        verdict.add(score.tally(papers, lambda d, p: p == d.uid))
        verdict.add(score.tally(papers[:of], lambda d, p, n=right: p == d.uid and int(p) < n))
        assert str(verdict) == want, (right, of)
    alone = score.Verdict()
    alone.add(score.tally(papers, lambda *_: True), proves=False)
    assert str(alone) == "possible"


def test_a_buyer_who_sold_on_the_same_day_had_the_parcel(tmp_path: Path) -> None:
    """Two deeds of one day: the seller's trust to the seller, the seller to the buyer."""
    _roll(tmp_path, [_parcel("1", "OTHERTEST, PETER LEE", deed="12/35"),
                     _parcel("2", "TESTOWNER, ANNA")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("first", "Parcel: 1", place="12/34", on="2026-05-01"),
        _doc("second", "x", place="12/35", on="2026-05-01"),
        _doc("alone", "Parcel: 1", place="12/36", on="2026-05-02")])  # fmt: skip
    _people(
        tmp_path,
        [
            ("first", "grantee", "TESTOWNER, ANNA"),
            ("second", "grantor", "TESTOWNER, ANNA"),
            ("second", "grantee", "OTHERTEST, PETER LEE"),
            ("alone", "grantor", "TESTOWNER, ANNA"),
            ("alone", "grantee", "TESTOWNER, ANNA"),
        ],
    )
    s = _score(tmp_path, _guide([NUMBER]))
    docs = {d.uid: d for d in s.docs}
    assert s.judge_owner(docs["first"], "99001-1") is True
    s.sold = {"99001-1": [(date(2026, 5, 1), [score.words("TESTOWNER, ANNA")], "first", False)]}
    assert s.judge_owner(docs["first"], "99001-1") is False  # its own sale says nothing


def test_a_rule_is_checked_on_the_papers_that_only_it_ties(tmp_path: Path) -> None:
    """The street agrees with the number wherever both are printed. Where only a street is
    printed it is a post office box's, and three owners in ten are others."""
    names = [f"TEST{a}{b}, X{b}{a}{a}" for a in "ABCDEFGHIJKLMNOP" for b in "ABCDEFGHIJKLMN"]
    _roll(tmp_path, [_parcel(str(1000 + i), n, street=f"{i + 1} OAK ST")
                     for i, n in enumerate(names)])  # fmt: skip
    n = cg.ENOUGH + 10
    papers = [_doc(f"b{i}", f"{i + 1} OAK ST Parcel: {1000 + i}", on="2026-06-01")
              for i in range(n)]  # fmt: skip
    alone = [_doc(f"s{i}", f"{i + 1} OAK ST", on="2026-06-01") for i in range(n, n + 30)]
    _part(tmp_path, REC, "instrument", papers + alone)
    street = {**STREET, "document": {"pattern": r"^(?P<n>\d+ OAK ST)"}, "fact": "street"}
    for wrong, want in ((0, "links"), (9, "possible")):
        buyers = [(f"b{i}", "grantee", names[i]) for i in range(n)]
        buyers += [(f"s{n + i}", "grantee", names[i if i < wrong else n + i]) for i in range(30)]
        _people(tmp_path, buyers)
        report = _score(tmp_path, _guide([NUMBER, street])).report()
        assert report["alone"] == {"street": {"owner": {"right": 30 - wrong, "of": 30}}}
        row = report["ties"]["street"]["DEED"]
        assert (row["verdict"], row.get("fails")) == (want, "alone" if wrong else None)
        assert report["ties"]["printed"]["DEED"]["verdict"] == "links"
        said = [line for line in score.lines(report) if "only it ties" in line]
        assert len(said) == bool(wrong)
    # after a rule on the list's last deed, a recent deed that it leaves is seldom a sale
    deed = {"id": "list_deed", "kind": "list_deed"}
    report = _score(tmp_path, _guide([deed, NUMBER, street])).report()
    assert "alone" not in report["ties"]["street"]["DEED"].get("fails", "")
    assert "street" not in report["alone"]


def test_papers_on_two_lots_are_checked_by_themselves(tmp_path: Path) -> None:
    """The house stands on one lot and a strip of the next. The index prints both lots, and the
    second one's parcel is the neighbor's."""
    n = cg.ENOUGH + 10
    names = [f"TEST{a}{b}, X{b}{a}{a}" for a in "ABCDEFGHIJKLMNOP" for b in "ABCDEFGHIJKLMN"]
    _part(tmp_path, REC, "instrument", [
        *(_doc(f"d{i}", f"Elm lot {i} Parcel: {1000 + i}", on="2026-06-01") for i in range(n)),
        *(_doc(f"m{i}", f"Elm lot {i}", "MORTGAGE", on="2026-06-01") for i in range(n)),
        *(_doc(f"t{i}", f"Elm lot {i} Elm lot {i + 1}", "MORTGAGE", on="2026-06-01")
          for i in range(0, 60, 2))])  # fmt: skip
    for neighbor, want in ((False, "links"), (True, "possible")):
        owner = [names[i if neighbor or i >= 60 else i - i % 2] for i in range(n)]
        _roll(tmp_path, [_parcel(str(1000 + i), owner[i]) for i in range(n)])
        _people(tmp_path, [
            *((f"d{i}", "grantee", owner[i]) for i in range(n)),
            *((f"m{i}", "borrower", owner[i]) for i in range(n)),
            *((f"t{i}", "borrower", owner[i]) for i in range(0, 60, 2))])  # fmt: skip
        report = _score(tmp_path, _guide([NUMBER, LOT])).report()
        assert report["several"] == {
            "printed": {"right": 0, "of": 0, "verdict": "links"},  # the county's own numbers
            "lot": {"right": 0 if neighbor else 30, "of": 30, "verdict": want}}  # fmt: skip
        assert report["ties"]["lot"]["MORTGAGE"]["verdict"] == "links"  # on one lot it is right
        said = [line for line in score.lines(report) if "on several parcels: " in line]
        assert [line.endswith(", not written") for line in said] == [False, neighbor]


def test_a_lot_is_no_better_than_the_number_that_taught_it(tmp_path: Path) -> None:
    """Every printed number leads to the neighbour. The lots learned from it agree with it."""
    n = cg.ENOUGH + 10
    _roll(tmp_path, [_parcel(str(1000 + i), "|") for i in range(n)])
    _part(tmp_path, REC, "instrument", [
        _doc(f"{k}{i}", f"Elm lot {i} Parcel: {1000 + (i + 1) % n}", t)
        for i in range(n) for k, t in (("d", "DEED"), ("m", "MORTGAGE"))])  # fmt: skip
    ties = _score(tmp_path, _guide([NUMBER, LOT])).report()["ties"]
    row = ties["lot"]["DEED"]
    assert (row["checks"]["printed"]["right"], row["verdict"]) == (n, "possible")


def test_which_rules_test_a_rule(tmp_path: Path) -> None:
    """Not one that reads the same fact, and not one that learned its lots from it."""
    _roll(tmp_path, [_parcel("1", street="5 OAK ST")])
    _part(tmp_path, REC, "instrument", [_doc("a", "Parcel: 1")])
    again = {**NUMBER, "id": "again"}
    street = {"id": "street", "document": {"pattern": "(?P<n>.+)"},
              "roll": {"fields": {"n": {"from": "situs_line1"}}}}  # fmt: skip
    own = {**again, "id": "own", "fact": "tag"}
    s = _score(tmp_path, _guide([NUMBER, again, street, LOT, own]))
    number, _, _, lot, below = s.guide.ties
    assert [name for name, _ in s.checks(number)] == ["owner", "deed", "street", "own"]
    assert [name for name, _ in s.checks(lot)] == [
        "owner", "deed", "printed", "again", "street", "own"]  # fmt: skip
    assert "lot" in [name for name, _ in s.checks(below)]  # it stands below the lot rule


def test_two_rules_on_one_printed_lot_do_not_test_each_other(tmp_path: Path) -> None:
    """Both read the lot the clerk prints, so a lot read wrong would look right twice."""
    _roll(tmp_path, [_parcel("OAK7")])
    _part(tmp_path, REC, "instrument", [_doc("a", "Oak lot 7")])
    by_number = {"id": "by_number", "kind": "number", "reads_lot": True,
                 "document": {"pattern": r"(?P<plat>[A-Z]+) LOT (?P<lot>\d+)",
                              "key": "{plat}{lot}"},
                 "roll": {"fields": {"n": {"from": "parid_raw"}}}}  # fmt: skip
    by_text = {**by_number, "id": "by_text", "roll": {"fields": {"n": {"from": "legal_desc_raw"}}}}
    s = _score(tmp_path, _guide([by_number, by_text, {**STREET, "id": "street"}]))
    assert [name for name, _ in s.checks(s.guide.ties[1])] == ["owner", "deed", "street"]


def test_a_learned_rule_teaches_no_other(tmp_path: Path) -> None:
    """`a` prints the number and teaches lot 5; `b` takes the parcel from it. A second learned
    rule may learn from `a`, never from `b`, or `a` would be confirmed by its own lesson."""
    _roll(tmp_path, [_parcel("1")])
    _part(tmp_path, REC, "instrument", [
        _doc("a", "Oak lot 5 Parcel: 1"), _doc("b", "Oak lot 5")])  # fmt: skip
    ties = _ties(tmp_path, _guide([NUMBER, LOT, {**LOT, "id": "lot2"}]))
    a, b = ties.docs
    lot, lot2 = ties.guide.ties[1:]
    assert ties.result(lot, b).parcels == ties.result(lot2, b).parcels == ("99001-1",)
    assert ties.result(lot2, a).parcels == ()


def test_the_owner_check_knows_who_sold_the_parcel_later(tmp_path: Path) -> None:
    """The list prints a deed of June by TESTOWNER as the parcel's last: their mortgage of May
    is right though the list names the buyer; one of July is not."""
    _roll(tmp_path, [_parcel("1", "BUYERTEST, NEW", "12/34"), _parcel("2", "TESTOWNER, ANNA")])
    _part(tmp_path, REC, "instrument", [
        _doc("may", "Parcel: 1", "MORTGAGE", on="2026-05-01"),
        _doc("june", "", on="2026-06-01", place="12/34"),
        _doc("july", "Parcel: 1", "MORTGAGE", on="2026-06-20")])  # fmt: skip
    seller, buyer = "TESTOWNER, ANNA", "BUYERTEST, NEW"
    _people(tmp_path, [("may", "borrower", seller), ("july", "borrower", seller),
                       ("june", "grantor", seller), ("june", "grantee", buyer)])  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER]))
    got = {d.uid: s.judge_owner(d, "99001-1") for d in s.docs}
    assert got == {"may": True, "june": True, "july": False}


def test_a_later_sale_to_the_listed_owner_explains_an_earlier_document(tmp_path: Path) -> None:
    """Parcel 1 went from ANNA (May) to BERTA (June) to the listed owner (July), each deed read
    by the rule under test: ANNA's and BERTA's papers are right. Parcel 3 also passed from
    CARLA, but to nobody the list knows: her mortgage stays wrong."""
    anna, berta, carla, owner = (f"TESTOWNER, {n}" for n in ("ANNA", "BERTA", "CARLA", "OWEN"))
    _roll(tmp_path, [_parcel("1", owner), _parcel("2", anna), _parcel("3", "OTHERTEST, NAME"),
                     _parcel("4", berta), _parcel("5", carla)])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("m1", "Parcel: 1", "MORTGAGE", on="2026-05-01"),
        _doc("d1", "Parcel: 1", on="2026-06-01"), _doc("d2", "Parcel: 1", on="2026-06-10"),
        _doc("m3", "Parcel: 3", "MORTGAGE", on="2026-05-01"),
        _doc("d3", "Parcel: 3", on="2026-06-01")])  # fmt: skip
    _people(tmp_path, [
        ("m1", "borrower", anna), ("d1", "grantor", anna), ("d1", "grantee", berta),
        ("d2", "grantor", berta), ("d2", "grantee", owner), ("m3", "borrower", carla),
        ("d3", "grantor", carla), ("d3", "grantee", "TESTOWNER, UNLISTED")])  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER]))
    got = {d.uid: s.judge_owner(d, s.first(d)[1].parcels[0]) for d in s.docs}
    assert got == {"m1": True, "d1": True, "d2": True, "m3": False, "d3": None}


def test_a_tax_writ_may_name_the_owner_of_the_tax_year(tmp_path: Path) -> None:
    """ANNA sold the parcel in March 2025. A writ of 2026 for the taxes of 2025 names her
    rightly, a mortgage of 2026 does not, and neither does a writ of 2027."""
    anna = "TESTOWNER, ANNA"
    _roll(tmp_path, [_parcel("1", "BUYERTEST, NEW", "12/34"), _parcel("2", anna)])
    days = {"writ": ("EXECUTION", "2026-04-01"), "loan": ("MORTGAGE", "2026-04-01"),
            "late": ("EXECUTION", "2027-04-01")}  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc("sale", "", on="2025-03-01", place="12/34"),
        *(_doc(uid, "Parcel: 1", kind, on=day) for uid, (kind, day) in days.items())])  # fmt: skip
    _people(tmp_path, [("sale", "grantor", anna), ("writ", "debtor", anna),
                       ("loan", "borrower", anna), ("late", "debtor", anna)])  # fmt: skip
    s = _score(tmp_path, _guide([NUMBER]))
    got = {d.uid: s.judge_owner(d, "99001-1") for d in s.docs if d.uid in days}
    assert got == {"writ": True, "loan": False, "late": False}


def test_a_spouse_on_the_list_is_neither_right_nor_wrong(tmp_path: Path) -> None:
    """The index keeps one borrower. HUGO is on parcel 2; parcel 1 is his wife's, parcel 3 is a
    trust with the surname alone, parcel 4 a stranger's, parcel 5 a company with the name."""
    _roll(tmp_path, [
        _parcel("1", "TESTOWNER, WILMA"), _parcel("2", "TESTOWNER, HUGO"),
        _parcel("3", "TESTOWNER TRUST"), _parcel("4", "OTHERTEST, HUGO"),
        _parcel("5", "TESTOWNER PLUMBING LLC")])  # fmt: skip
    _part(tmp_path, REC, "instrument", [_doc("m", "Parcel: 1", "MORTGAGE")])
    _people(tmp_path, [("m", "borrower", "TESTOWNER, HUGO")])
    s = _score(tmp_path, _guide([NUMBER]))
    got = [s.judge_owner(s.docs[0], f"99001-{n}") for n in "12345"]
    assert got == [None, True, None, False, False]


def test_a_listed_name_of_punctuation_alone_is_no_name(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1", "|"), _parcel("2", "TESTOWNER, HUGO"), _parcel("3", "...")])
    _part(tmp_path, REC, "instrument", [_doc("m", "Parcel: 1", "MORTGAGE")])
    _people(tmp_path, [("m", "borrower", "TESTOWNER, HUGO")])
    s = _score(tmp_path, _guide([NUMBER]))
    assert [s.judge_owner(s.docs[0], f"99001-{n}") for n in "123"] == [None, True, None]


def test_a_number_that_passes_on_one_type_is_read_the_same_on_the_others() -> None:
    def row(verdict: str, right: int, of: int, chance: float = 0.0) -> dict[str, Any]:
        check = {"right": right, "of": of, "chance": chance}
        return {"verdict": verdict, "checks": {"owner": check} if of else {}}

    rows = {"DEED": row("links", 990, 1000), "RELEASE": row("possible", 0, 0),
            "MORTGAGE": row("possible", 960, 1000), "HOA_LIEN": row("possible", 18, 20),
            "MODIFICATION": row("possible", 9, 10), "LEASE": row("possible", 97, 100),
            "PLAT": row("possible", 19, 20, 0.8),  # by chance alone 16 would be right
            "EASEMENT": row("possible", 2, 5)}  # fmt: skip
    score._carry(rows)
    assert {t: r["verdict"] for t, r in rows.items()} == {
        "DEED": "links", "RELEASE": "links", "MORTGAGE": "possible", "HOA_LIEN": "possible",
        "MODIFICATION": "links", "LEASE": "links", "PLAT": "possible",
        "EASEMENT": "possible"}  # fmt: skip
    assert rows["RELEASE"]["tested_on"] == ["DEED"] and "tested_on" not in rows["DEED"]
    score._uncarry(rows)
    assert rows["RELEASE"]["verdict"] == "links"
    rows["DEED"]["verdict"] = "possible"  # it failed on the papers that only this rule ties
    score._uncarry(rows)
    assert {r["verdict"] for r in rows.values()} == {"possible"}
    assert not any("tested_on" in r for r in rows.values())
    alone = {"DEED": row("possible", 9, 10), "RELEASE": row("possible", 0, 0)}
    score._carry(alone)
    assert {r["verdict"] for r in alone.values()} == {"possible"}


def test_papers_that_are_all_on_one_parcel_pass_nothing() -> None:
    """Nothing can be shuffled, so nothing tells a right rule from chance."""
    papers = [(cg.Doc(str(i), "DEED", "D", date(2026, 1, 1), *[None] * 5, 1), "p")
              for i in range(200)]  # fmt: skip
    verdict = score.Verdict()
    verdict.add(score.tally(papers, lambda *_: True))
    assert str(verdict) == "possible"


NAMES = [
    f"TEST{a}{b}{c}, X{b}{a}{c}" for a in "ABCDEFGHIJ" for b in "ABCDEFGHIJ" for c in "KLMNOPQR"
]


def test_after_the_loader_s_own_numbers_the_deeds_a_rule_adds_are_checked(tmp_path: Path) -> None:
    """Only a rule on the list's last deed leaves over deeds that are no sale."""
    n, more = 620, 20
    _roll(tmp_path, [_parcel(str(1000 + i), who, street=f"{i + 1} OAK ST")
                     for i, who in enumerate(NAMES)])  # fmt: skip
    _part(tmp_path, REC, "instrument", [
        _doc(f"d{i}", f"{i + 1} OAK ST", on="2026-06-01") for i in range(n + more)])  # fmt: skip
    _people(tmp_path, [(f"d{i}", "grantee", NAMES[i if i < n or i % 2 else i - 300])
                       for i in range(n + more)])  # fmt: skip
    street = {**STREET, "fact": "street"}
    guide = _guide([{"id": "stored", "kind": "stored"}, street])
    for method, want in (("index_parcel_id", "possible"), ("book_page_xref", "links")):
        _part(tmp_path, REC, "instrument_parcel", [
            {"instrument_uid": f"d{i}", "parcel_uid": f"99001-{1000 + i}", "method": method,
             "superseded_at": None} for i in range(n)])  # fmt: skip
        got = _score(tmp_path, guide).report()
        assert got["ties"]["street"]["DEED"]["verdict"] == want, method


def test_a_lot_does_not_pass_on_a_teacher_that_fails_for_that_kind(tmp_path: Path) -> None:
    n = 160
    _roll(tmp_path, [_parcel(str(1000 + i), who) for i, who in enumerate(NAMES[:n])])
    docs, people = [], []
    for i in range(n):  # every deed prints the neighbor's number, every loan its own
        beside = 1000 + (i + 1) % n
        docs += [_doc(f"a{i}", f"Elm lot {i} Parcel: {beside}", on="2015-01-01"),
                 _doc(f"b{i}", f"Elm lot {i} Parcel: {beside}", on="2016-01-01"),
                 _doc(f"c{i}", f"Parcel: {beside}", on="2026-06-01"),
                 _doc(f"m{i}", f"Parcel: {1000 + i}", "MORTGAGE", on="2026-06-01")]  # fmt: skip
        people += [(f"c{i}", "grantee", NAMES[i]), (f"m{i}", "borrower", NAMES[i])]
    _part(tmp_path, REC, "instrument", docs)
    _people(tmp_path, people)
    ties = _score(tmp_path, _guide([NUMBER, LOT])).report()["ties"]
    assert ties["printed"]["MORTGAGE"]["verdict"] == "links"
    assert ties["lot"]["DEED"]["checks"]["printed"]["right"] == 2 * n
    assert ties["lot"]["DEED"]["verdict"] == "possible"


def test_a_second_list_does_not_vouch_for_itself(tmp_path: Path) -> None:
    """It puts every deed one parcel too far, the later ones too; each buyer has sold since."""
    n = 160
    _roll(tmp_path, [_parcel(str(1000 + i), who) for i, who in enumerate(NAMES[:n])])
    docs = [_doc(f"d{i}", place=f"1/{i + 1}", on="2026-05-01") for i in range(n)]
    docs += [_doc(f"e{i}", place=f"2/{i + 1}", on="2026-08-01") for i in range(n)]
    for source in (REC, "zz.sales"):
        _part(tmp_path, source, "instrument", docs)
    _part(tmp_path, "zz.sales", "instrument_parcel", [
        {"instrument_uid": f"{k}{i}", "parcel_uid": f"99001-{1000 + (i + 1) % n}", "method": "x",
         "superseded_at": None} for i in range(n) for k in "de"])  # fmt: skip
    _people(tmp_path, [row for i in range(n) for row in (
        (f"d{i}", "grantee", NAMES[i]), (f"e{i}", "grantor", NAMES[i]),
        (f"e{i}", "grantee", NAMES[i + 200]))])  # fmt: skip
    sales = {"id": "sales", "kind": "same_paper", "paper": {"source_id": "zz.sales"}}
    row = _score(tmp_path, _guide([sales])).report()["ties"]["sales"]["DEED"]
    assert row["checks"]["owner"]["right"] == 0 and row["verdict"] == "possible"


def test_a_kind_that_no_rule_ties_is_counted_too(tmp_path: Path) -> None:
    _roll(tmp_path, [_parcel("1")])
    _part(tmp_path, REC, "instrument", [
        *(_doc(f"d{i}", "Parcel: 1") for i in range(20)),
        *(_doc(f"r{i}", None, "RELEASE") for i in range(20))])  # fmt: skip
    first = _score(tmp_path, _guide([NUMBER])).report()["first_rule"]
    assert first["RELEASE"] == {"documents": 20, "tied": 0}


def test_the_order_of_a_guide_s_fields_is_part_of_its_rules() -> None:
    """A field printed again clears the fields written after it."""
    town, ward = ("town", r"TOWN: (\w+)"), ("ward", r"WARD: (\w+)")
    nos = {
        cg.rules_no(
            {**HEAD, "ties": [{**NUMBER, "document": {**NUMBER["document"], "carry": dict(c)}}]}
        )
        for c in ((town, ward), (ward, town))
    }
    assert len(nos) == 2


def test_an_owner_of_many_parcels_teaches_no_plat_code(tmp_path: Path) -> None:
    """The builder's only lot 5 on the list lies in another plat than the deed's new one."""
    rule = {"id": "code", "kind": "lot_in_number", "owner_teaches": True,
            "document": {"pattern": r"(?P<plat>[A-Z]+) LOT (?P<lot>\d+)"},
            "roll": {"fields": {"code": {"from": "parid_raw", "pattern": r"^(\d\d)-"},
                                "lot": {"from": "parid_raw", "pattern": r"-(\d+)$"}}}}  # fmt: skip
    for many, want in ((score.MANY, {"deed": ("775",)}), (score.MANY + 1, {})):
        lake = tmp_path / str(many)
        _roll(
            lake,
            [
                _parcel("77-5", "TESTCO HOMES LLC"),
                *(_parcel(f"77-{100 + i}", "TESTCO HOMES LLC") for i in range(many - 1)),
            ],
        )
        _part(lake, REC, "instrument", [_doc("teacher", "New lot 5"), _doc("deed", "New lot 5")])
        _people(lake, [("teacher", "grantee", "TESTCO HOMES LLC")])
        s = _score(lake, _guide([rule]))
        assert {d.uid: tuple(p[6:] for p in s.first(d)[1].parcels)
                for d in s.docs if s.first(d)[1].parcels} == want  # fmt: skip


# --- files --------------------------------------------------------------------------------


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "config"
    (folder / cg.FOLDER).mkdir(parents=True)
    monkeypatch.setattr(cg, "CONFIG_DIR", folder)
    cg.load.cache_clear()
    return folder


def _write_guide(config: Path, ties: list[dict[str, Any]], **more: Any) -> Path:
    """With figures (`measured`), as the scorer saves them: with the number of these rules."""
    path = config / cg.FOLDER / f"{REC}.yaml"
    data = {**HEAD, "ties": ties, **more}
    if "measured" in more:
        data["measured"] = {"rules": cg.rules_no(data), **more["measured"]}
    path.write_text(yaml.safe_dump(data, sort_keys=False))
    cg.load.cache_clear()
    return path


def _links(lake: Path, table: str = "instrument_parcel") -> list[tuple[Any, ...]]:
    """What `run` wrote for the county, without provenance."""
    out = lake / REC / table / cg.FILE
    cols = ("instrument_uid, parcel_uid, method" if table == "instrument_parcel"
            else "from_uid, to_uid, ref_type, scope_parcel_uid")  # fmt: skip
    sql = f"SELECT {cols} FROM '{out.as_posix()}' ORDER BY ALL"
    return duckdb.connect().execute(sql).fetchall() if out.exists() else []


def _run(lake: Path, only: list[str] | None = None) -> list[str]:
    """What the run said."""
    said: list[str] = []
    cg.run(lake, only or [REC], log=said.append)
    return said


PASSED = {"verdict": "links"}


def test_only_measured_number_rules_are_written(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    _part(lake, REC, "instrument", [
        _doc("a", "Elm lot 7 Parcel: 1"), _doc("b", "Elm lot 7"),
        _doc("m", "Parcel: 2", "MORTGAGE")])  # fmt: skip
    ties = {"printed": {"DEED": {"verdict": "links"}, "MORTGAGE": {"verdict": "possible"}},
            "lot": {"DEED": {"verdict": "links"}}}  # fmt: skip
    _write_guide(config, [NUMBER, LOT], measured={"ties": ties})
    out = lake / REC / "instrument_parcel" / cg.FILE
    for _ in range(2):  # safe to run again: it replaces its own file
        cg.run(lake, [REC], log=lambda _: None)
        got = duckdb.connect().execute(
            f"SELECT instrument_uid, parcel_uid, method, evidence FROM '{out}'"
        ).fetchall()  # fmt: skip
        assert [r[:3] for r in got] == [("a", "99001-1", "index_parcel_id")]
        assert json.loads(got[0][3])["rule"] == "county_guide.printed@1"


def test_a_number_built_from_a_printed_lot_waits_for_the_owner(
    tmp_path: Path, config: Path
) -> None:
    """The same rule with the same verdict: written, and not once it is marked reads_lot."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [_doc("a", "Parcel: 1")])
    ties = {"printed": {"DEED": {"verdict": "links"}}}
    for rule, n in ((NUMBER, 1), (NUMBER | {"reads_lot": True}, 0)):
        _write_guide(config, [rule], measured={"ties": ties})
        cg.run(lake, [REC], log=lambda _: None)
        assert len(list((lake / REC / "instrument_parcel").glob(cg.FILE))) == n


def test_a_lot_the_list_prints_in_its_legal_text(
    tmp_path: Path, config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clerk and the owner list print the same plat, block and lot. The tie reads a lot, so it
    waits for the owner. A parcel stored with two different texts ties nothing."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2"), _parcel("3"), _parcel("4")])
    texts = {"1": "OAK PARK BLK 2 L 14", "2": "OAK PARK BLK 3 L 14", "3": "OAK PARK L 14",
             "4": None}  # fmt: skip
    _part(lake, ROLL, "parcel", [
        {"parcel_uid": f"99001-{n}", "parid_raw": n, "situs_address_id": None,
         "legal_desc_raw": text, "superseded_at": None} for n, text in texts.items()])  # fmt: skip
    _part(lake, ROLL, "parcel", [
        {"parcel_uid": "99001-5", "parid_raw": "5", "situs_address_id": None,
         "legal_desc_raw": f"ELM L {n}", "superseded_at": None} for n in (1, 2)], 2)  # fmt: skip
    _part(lake, REC, "instrument", [
        _doc("block", "Subdivision: OAK PARK Lot: 14 Block: 3"),
        _doc("no_block", "Subdivision: OAK PARK Lot: 14"),
        _doc("other_lot", "Subdivision: OAK PARK Lot: 15 Block: 3"),
        _doc("two_texts", "Subdivision: ELM Lot: 1"),
        _doc("no_land", "SEE INSTRUMENT")])  # fmt: skip
    legal = {"from": "legal_desc_raw"}
    rule = {"id": "lot", "kind": "number", "reads_lot": True,
            "document": {"pattern": r"SUBDIVISION: (?P<plat>.+?) LOT: (?P<lot>\d+)"
                                    r"(?: BLOCK: (?P<block>\d+))?$",
                         "key": "{plat}|{block?}|{lot}"},
            "roll": {"fields": {
                         "plat": legal | {"pattern": r"^(.+?)(?: BLK \d+)? L \d+$"},
                         "block": legal | {"pattern": r" BLK (\d+) L"},
                         "lot": legal | {"pattern": r" L (\d+)$"}},
                     "key": "{plat}|{block?}|{lot}"}}  # fmt: skip
    with pytest.raises(cg.GuideError, match="say reads_lot: true"):
        _guide([{k: v for k, v in rule.items() if k != "reads_lot"}])
    _write_guide(config, [rule], measured={"ties": {"lot": {"DEED": PASSED}}})
    assert _tied(lake, cg.load(REC)) == {"block": ("2",), "no_block": ("3",)}
    assert cg.load(REC).ties[0].facts == {"lot"}
    _run(lake)
    assert _links(lake) == []
    monkeypatch.setattr(cg, "lots_approved", lambda: True)
    _run(lake)
    assert _links(lake) == [("block", "99001-2", cg.LOT_METHOD),
                            ("no_block", "99001-3", cg.LOT_METHOD)]  # fmt: skip
    path = lake / REC / "instrument_parcel" / cg.FILE
    said = duckdb.connect().execute(f"SELECT evidence FROM '{path.as_posix()}'").fetchall()
    assert all(json.loads(e[0])["label"] == cg.LABEL for e in said)


def test_lots_are_written_once_the_owner_has_approved_them(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    _part(lake, REC, "instrument", [
        _doc("a", "Elm lot 7 Parcel: 1"), _doc("b", "Elm lot 7"),
        _doc("c", "Elm lot 8")])  # fmt: skip
    links = {"DEED": {"verdict": "links"}}
    _write_guide(config, [NUMBER, LOT], measured={"ties": {"printed": links, "lot": links}})
    out = lake / REC / "instrument_parcel" / cg.FILE

    def written() -> list[tuple[Any, ...]]:
        cg.run(lake, [REC], log=lambda _: None)
        sql = f"SELECT instrument_uid, parcel_uid, method FROM '{out}' ORDER BY ALL"
        return duckdb.connect().execute(sql).fetchall()

    number = ("a", "99001-1", "index_parcel_id")
    assert written() == [number]
    (config / cg.LOT_RULE).write_text("approved: null\n")
    assert written() == [number]
    (config / cg.LOT_RULE).write_text("approved: 2027-01-04\n")
    assert written() == [number, ("b", "99001-1", "legal_desc_rule")]
    (config / cg.LOT_RULE).write_text("approved: yes\n")  # a word is no day
    with pytest.raises(cg.GuideError, match="must be a day"):
        cg.lots_approved()


def test_several_parcels_are_written_only_where_that_was_right(
        tmp_path: Path, config: Path) -> None:  # fmt: skip
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    _part(lake, REC, "instrument", [
        _doc("a", "Elm lot 7 Parcel: 1"), _doc("b", "Elm lot 8 Parcel: 2"), _doc("c", "Elm lot 7"),
        _doc("lots", "Elm lot 7 Elm lot 8"), _doc("nos", "Parcel: 1 Parcel: 2")])  # fmt: skip
    (config / cg.LOT_RULE).write_text("approved: 2027-01-04\n")
    ties = {"printed": {"DEED": PASSED}, "lot": {"DEED": PASSED}}

    def written(several: dict[str, Any]) -> list[str]:
        _write_guide(config, [NUMBER, LOT], measured={"ties": ties, "several": several})
        _run(lake)
        return sorted(str(r[0]) for r in _links(lake))

    one = ["a", "b", "c"]
    assert written({}) == [*one, "nos", "nos"]  # never checked: numbers yes, lots no
    assert written({"lot": PASSED}) == [*one, "lots", "lots", "nos", "nos"]
    failed = {"verdict": "possible"}
    assert written({"lot": PASSED, "printed": failed}) == [*one, "lots", "lots"]
    assert written({"lot": failed, "printed": failed}) == one


def test_the_owner_has_not_approved_lots_yet() -> None:
    """Whoever changes this changes what is loaded: only with the owner's word."""
    assert not cg.lots_approved()


def test_a_measured_citation_writes_the_paper_it_ends(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    _part(lake, REC, "instrument", [
        _doc("loan", "Parcel: 1", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("loan2", "Parcel: 1", "MORTGAGE", "2020-01-01", "50/8"),
        _doc("paid", "OR 50/7", "RELEASE"), _doc("known", "OR 50/8", "RELEASE"),
        _doc("moved", "OR 50/7", "ASSIGNMENT"),  # this type did not pass
        _doc("lot", "OR 50/7 Parcel: 1", "PARTIAL_RELEASE"),
        _doc("vague", "OR 50/8", "PARTIAL_RELEASE")])  # frees a lot it does not name  # fmt: skip
    _part(
        lake,
        REC,
        "instrument_ref",
        [{"from_uid": "known", "to_uid": "loan2", "ref_type": "releases", "superseded_at": None}],
    )
    acts = {"RELEASE": "releases", "PARTIAL_RELEASE": "partial_release", "ASSIGNMENT": "assigns"}
    cites = [{**CITES["citations"][0], "doc_types": acts}]
    links, possible = {"verdict": "links"}, {"verdict": "possible"}
    page = {"RELEASE": links, "PARTIAL_RELEASE": links, "ASSIGNMENT": possible}
    _write_guide(config, [NUMBER], citations=cites, measured={
        "ties": {"printed": {"PARTIAL_RELEASE": links}}, "citations": {"page": page}})  # fmt: skip
    (lake / REC / "_counts.json").write_text('{"instrument": 7, "instrument_ref": 1}')
    cg.run(lake, [REC], log=lambda _: None)
    got = (
        duckdb.connect()
        .execute(f"""SELECT from_uid, to_uid, ref_type, scope_parcel_uid, method
        FROM '{lake / REC / "instrument_ref" / cg.FILE}' ORDER BY 1""")
        .fetchall()
    )
    assert got == [("lot", "loan", "partial_release", "99001-1", "notation"),
                   ("paid", "loan", "releases", None, "notation")]  # fmt: skip
    assert json.loads((lake / REC / "_counts.json").read_text())["instrument_ref"] == 3


ACTS = {"RELEASE": "releases", "PARTIAL_RELEASE": "partial_release", "ASSIGNMENT": "assigns"}
PAGES = [{**CITES["citations"][0], "doc_types": ACTS}]
PART = {**NUMBER, "document": {"pattern": r"(?:P/O )?PARCEL: (?P<n>[0-9-]+)", "part": "P/O",
                               "steps": {"n": ["keep_alnum"]}}}  # fmt: skip


def _pages(config: Path, **checks: Any) -> None:
    """A guide whose printed number and citations passed for every type."""
    _write_guide(config, [PART], citations=PAGES, measured={
        "ties": {"printed": dict.fromkeys((*ACTS, "DEED", "MORTGAGE"), PASSED)},
        "citations": {"page": {t: {**PASSED, **checks} for t in ACTS}}})  # fmt: skip


def test_a_release_for_less_land_than_the_loan_does_not_end_it(
    tmp_path: Path, config: Path
) -> None:
    """A builder's loan on three lots, freed lot by lot, is still open on the others."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel(str(i)) for i in range(1, 7)])
    _part(lake, REC, "instrument", [
        _doc("lots", "Parcel: 1 Parcel: 2 Parcel: 3", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("gone", "Parcel: 4 Parcel: 9", "MORTGAGE", "2020-01-01", "50/8"),  # 9: not listed
        _doc("bare", "no number", "MORTGAGE", "2020-01-01", "50/9"),
        _doc("one_lot", "OR 50/7 Parcel: 1", "RELEASE"),
        _doc("other_lot", "OR 50/7 Parcel: 6", "RELEASE"),
        _doc("a_part", "OR 50/9 P/O Parcel: 5", "RELEASE"),
        _doc("one_of_two", "OR 50/8 Parcel: 4", "RELEASE"),
        _doc("all_lots", "OR 50/7 Parcel: 3 Parcel: 2 Parcel: 1", "RELEASE"),
        _doc("both", "OR 50/8 Parcel: 4 Parcel: 9", "RELEASE"),
        _doc("no_lot", "OR 50/7", "RELEASE"), _doc("loan_mute", "OR 50/9 Parcel: 5", "RELEASE"),
        _doc("moved", "OR 50/7 Parcel: 1", "ASSIGNMENT"),  # the loan moves whole
        _doc("not_moved", "OR 50/7 Parcel: 6", "ASSIGNMENT")])  # fmt: skip
    _pages(config)
    said = _run(lake)
    assert [r[0] for r in _links(lake, "instrument_ref")] == [
        "all_lots", "both", "loan_mute", "moved", "no_lot"]  # fmt: skip
    assert "  3 links to an earlier paper left out: for less land than the loan" in said
    assert "  2 links to an earlier paper left out: on other land" in said


def test_a_partial_release_frees_one_whole_parcel_of_the_loan(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel(str(i)) for i in range(1, 7)])
    _part(lake, REC, "instrument", [
        _doc("loan", "Parcel: 1 Parcel: 2", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("good", "OR 50/7 Parcel: 2", "PARTIAL_RELEASE"),
        _doc("strip", "OR 50/7 P/O Parcel: 1", "PARTIAL_RELEASE"),
        _doc("two", "OR 50/7 Parcel: 1 Parcel: 9", "PARTIAL_RELEASE"),  # 9 is not on the list
        _doc("stranger", "OR 50/7 Parcel: 6", "PARTIAL_RELEASE")])  # fmt: skip
    _pages(config)
    _run(lake)
    assert _links(lake, "instrument_ref") == [("good", "loan", "partial_release", "99001-2")]


def test_a_release_by_lot_or_street_is_held_to_the_same_land(tmp_path: Path, config: Path) -> None:
    """Lots of which no parcel is known, and numbers that are on no list, count as land too."""
    lot = {**LOT, "document": {"pattern": r"(?:P/O )?(?P<plat>ELM|OAK) LOT (?P<lot>\d+)",
                               "part": "P/O"}}  # fmt: skip
    street = {**STREET, "document": {"pattern": r"\|(?P<n>.+)"}}
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1", street="5 OAK ST"), _parcel("2", street="7 OAK ST")])
    _part(lake, REC, "instrument", [
        _doc("lots", "Elm lot 1 Elm lot 2 Elm lot 3", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("lot", "Oak lot 4", "MORTGAGE", "2020-01-01", "50/8"),
        _doc("two", "Parcel: 1 Parcel: 9", "MORTGAGE", "2020-01-01", "50/9"),  # 9: not listed
        _doc("gone", "Parcel: 9", "MORTGAGE", "2020-01-01", "60/1"),
        _doc("one_lot", "OR 50/7 Elm lot 1", "RELEASE"),
        _doc("all_lots", "OR 50/7 Elm lot 3 Elm lot 2 Elm lot 1", "RELEASE"),
        _doc("strip", "OR 50/8 P/O Oak lot 4", "RELEASE"),
        _doc("by_street", "OR 50/9 |5 OAK ST", "RELEASE"),
        _doc("elsewhere", "OR 60/1 Parcel: 1", "ASSIGNMENT"),
        _doc("whole", "OR 50/8 Oak lot 4", "RELEASE")])  # fmt: skip
    _write_guide(config, [NUMBER, street, lot], citations=PAGES, measured={
        "ties": {}, "citations": {"page": dict.fromkeys(ACTS, PASSED)}})  # fmt: skip
    said = _run(lake)
    assert [r[0] for r in _links(lake, "instrument_ref")] == ["all_lots", "whole"]
    assert "  3 links to an earlier paper left out: for less land than the loan" in said
    assert "  1 links to an earlier paper left out: on other land" in said


def test_land_the_guide_cannot_read_keeps_a_release_from_ending_the_loan(
    tmp_path: Path, config: Path
) -> None:
    """The loan is on more than the lot the rules read. A release that prints the same words, or
    names no land, is of the whole loan; one that prints only the lot may not be. Where a column
    holds the parcel numbers, the text beside it says nothing about more land."""
    lot = {**LOT, "document": {"split": "; ?", "skip": "ACRES|OR ",
                               "pattern": r"^(?P<plat>ELM|OAK) LOTS? (?P<lot>\d+)"}}  # fmt: skip
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    _part(lake, REC, "instrument", [
        _doc("acres", "Elm lot 1; 40 acres sec 24", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("odd", "Elm lot 1; pt of lot 2", "MORTGAGE", "2020-01-01", "50/8"),
        _doc("list", "Elm lots 1 thru 40", "MORTGAGE", "2020-01-01", "50/9"),
        _doc("column", "Oak estates 7", "MORTGAGE", "2020-01-01", "60/1"),
        _doc("r1", "OR 50/7; Elm lot 1", "RELEASE"), _doc("r2", "OR 50/8; Elm lot 1", "RELEASE"),
        _doc("r3", "OR 50/9; Elm lot 1", "RELEASE"), _doc("r4", "OR 60/1", "RELEASE"),
        _doc("same", "OR 50/7; 40 acres sec 24; Elm lot 1", "RELEASE"),
        _doc("same_list", "OR 50/9; Elm lots 1 thru 40", "RELEASE"),
        _doc("no_land", "OR 50/8", "RELEASE")])  # fmt: skip
    _part(lake, REC, "instrument_parcel", [
        {"instrument_uid": u, "parcel_uid": "99001-1", "method": "x", "superseded_at": None}
        for u in ("column", "r4")])  # fmt: skip
    _write_guide(config, [{"id": "stored", "kind": "stored"}, lot], citations=PAGES, measured={
        "ties": {}, "citations": {"page": dict.fromkeys(ACTS, PASSED)}})  # fmt: skip
    said = _run(lake)
    assert [r[0] for r in _links(lake, "instrument_ref")] == ["no_land", "r4", "same", "same_list"]
    assert "  3 links to an earlier paper left out: for less land than the loan" in said


def test_part_of_a_parcel_is_a_part_wherever_it_is_printed(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [
        _doc("loan", "Parcel: 1", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("strip", "OR 50/7 Parcel: 1 P/O Parcel: 1", "RELEASE")])  # fmt: skip
    _pages(config)
    assert "  1 links to an earlier paper left out: for less land than the loan" in _run(lake)
    assert _links(lake, "instrument_ref") == []


@pytest.mark.parametrize(("printed", "listed", "tied"), [
    ("12 N MAIN ST", "12 S MAIN ST", False), ("12 MAIN ST NE", "12 SW MAIN ST", False),
    ("12 NORTH MAIN ST", "12 N MAIN ST", True), ("12 MAIN ST", "12 S MAIN ST", True),
    ("12 E MAIN ST", "12 MAIN ST", True), ("12 N MAIN ST NE", "12 MAIN ST NE", True)])  # fmt: skip
def test_a_key_without_the_direction_does_not_tie_the_other_side_of_town(
    tmp_path: Path, config: Path, printed: str, listed: str, tied: bool
) -> None:
    """The key leaves the direction out, because one side often does. The label says that no parcel
    number was printed."""
    steps = {"n": ["street", {"replace": {"pattern": r"\b(?:[NS][EW]?|[EW])\b ?", "with": ""}},
                   {"replace": {"pattern": " $", "with": ""}}]}  # fmt: skip
    rule = {"id": "street", "kind": "number", "document": {"pattern": "(?P<n>.+)", "steps": steps},
            "roll": {"fields": {"n": {"from": "situs_line1", "steps": steps["n"]}}}}  # fmt: skip
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1", street=listed)])
    _part(lake, REC, "instrument", [_doc("a", printed)])
    _write_guide(config, [rule], measured={"ties": {"street": {"DEED": PASSED}}})
    _run(lake)
    assert _links(lake) == ([("a", "99001-1", "index_parcel_id")] if tied else [])
    if tied:
        out = lake / REC / "instrument_parcel" / cg.FILE
        ((said,),) = duckdb.connect().execute(f"SELECT evidence FROM '{out}'").fetchall()
        assert json.loads(said)["label"] == "linked by rule"


def test_a_large_part_is_read_in_all_its_pieces(tmp_path: Path, config: Path) -> None:
    """lake.export_part cuts a large file in pieces, each table where it needs to: a missing piece
    stops the county, and names are joined over the pieces."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1", street="5 OAK ST"), _parcel("2", street="5 OAK ST")])
    _part(lake, REC, "instrument", [
        _doc("a", "5 OAK ST"), _doc("loan", "x", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("other", "OR 50/7", "RELEASE")])  # fmt: skip
    _people(lake, [("loan", "borrower", "TESTOWNER, ANNA MAY"),
                   ("other", "borrower", "OTHERTEST, PETER LEE")])  # fmt: skip

    def cut(table: Path) -> Path:
        whole, first, second = (table / f"00001{x}.parquet" for x in ("", ".tmp", "_1"))
        for to, half in ((first, "LIMIT 1"), (second, "OFFSET 1")):
            duckdb.connect().execute(
                f"COPY (FROM '{whole}' {half}) TO '{to}' (FORMAT parquet)")  # fmt: skip
        first.replace(whole)
        return second

    cut(lake / REC / "party")
    piece = cut(lake / ROLL / "parcel")
    ties = {"street": {"DEED": PASSED}}
    tested = {**PASSED, "checks": {"same_name": {"right": cg.ENOUGH, "of": cg.ENOUGH}}}
    street = {**STREET, "document": {"pattern": r"(?P<n>\d+ OAK ST)"}}
    _write_guide(config, [street], citations=PAGES, measured={
        "ties": ties, "citations": {"page": dict.fromkeys(ACTS, tested)}})  # fmt: skip
    assert "  1 links to an earlier paper left out: of other people" in _run(lake)
    assert _links(lake) == []  # two parcels share the address
    piece.unlink()
    assert any("NOT RUN" in line and "parcel/00001" in line for line in _run(lake))
    assert _links(lake) == []


def test_a_run_says_how_many_links_there_were(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _part(lake, REC, "instrument", [_doc("a", "Parcel: 1"), _doc("b", "Parcel: 2")])
    _write_guide(config, [NUMBER], measured={"ties": {"printed": {"DEED": PASSED}}})
    for listed in (["1", "2"], ["1"]):
        _roll(lake, [_parcel(no) for no in listed])
        said = _run(lake)
    assert "  instrument_parcel: 2 links before this run, 1 now" in said


def test_only_the_parcel_that_is_split_is_marked_a_part(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    _part(lake, REC, "instrument", [_doc("deed", "P/O Parcel: 1 Parcel: 2")])
    _pages(config)
    _run(lake)
    out = (lake / REC / "instrument_parcel" / cg.FILE).as_posix()
    rows = duckdb.connect().execute(f"SELECT evidence FROM '{out}' ORDER BY parcel_uid").fetchall()
    assert [json.loads(e)["part_of_parcel"] for (e,) in rows] == [True, False]


def test_a_release_of_other_people_is_left_out_where_names_were_tested(
    tmp_path: Path, config: Path
) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [
        _doc("loan", "x", "MORTGAGE", "2020-01-01", "50/7"), _doc("same", "OR 50/7", "RELEASE"),
        _doc("other", "OR 50/7", "RELEASE"), _doc("nameless", "OR 50/7", "RELEASE")])  # fmt: skip
    _people(lake, [("loan", "borrower", "TESTOWNER, ANNA MAY"),
                   ("same", "borrower", "TESTOWNER, ANNA M"),
                   ("other", "borrower", "OTHERTEST, PETER LEE")])  # fmt: skip
    for of, want in ((cg.ENOUGH - 1, ["nameless", "other", "same"]),
                     (cg.ENOUGH, ["nameless", "same"])):  # fmt: skip
        _pages(config, checks={"same_name": {"right": of, "of": of}})
        said = _run(lake)
        assert [r[0] for r in _links(lake, "instrument_ref")] == want
    assert "  1 links to an earlier paper left out: of other people" in said


def test_a_second_run_writes_the_same_links(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [
        _doc("loan", "Parcel: 1", "MORTGAGE", "2020-01-01", "50/7"),
        _doc("paid", "OR 50/7", "RELEASE")])  # fmt: skip
    (lake / REC / "_counts.json").write_text('{"instrument": 2}')
    _pages(config)
    for _ in range(3):
        _run(lake)
        assert _links(lake, "instrument_ref") == [("paid", "loan", "releases", None)]
        assert _links(lake) == [("loan", "99001-1", "index_parcel_id")]
        assert json.loads((lake / REC / "_counts.json").read_text()) == {
            "instrument": 2, "instrument_parcel": 1, "instrument_ref": 1}  # fmt: skip


def test_a_later_rule_writes_what_the_first_one_may_not(tmp_path: Path, config: Path) -> None:
    """The list's last deed is equity.deed_links' to write, and a lot waits for the owner: the
    printed number is written when it gives the same parcel, and nothing when it does not."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1", deed="12/34"), _parcel("2", deed="12/35")])
    _part(lake, REC, "instrument", [
        _doc("agree", "Parcel: 1", place="12/34"), _doc("differ", "Parcel: 1", place="12/35"),
        _doc("mute", "x", place="12/36")])  # fmt: skip
    deed = {"id": "list_deed", "kind": "list_deed"}
    _write_guide(config, [deed, NUMBER], measured={
        "ties": {"list_deed": {"DEED": PASSED}, "printed": {"DEED": PASSED}}})  # fmt: skip
    _run(lake)
    assert _links(lake) == [("agree", "99001-1", "index_parcel_id")]


@pytest.mark.parametrize("gone", [
    f"{ROLL}/address/00001.parquet", f"{ROLL}/parcel/00001.parquet", f"{ROLL}/_parts/00001.json",
    f"{REC}/instrument_parcel/00001.parquet", f"{REC}/instrument_ref/00001.parquet",
    f"{REC}/_parts/00001.json", "zz.sales/instrument_parcel/00001.parquet"])  # fmt: skip
def test_a_file_that_is_not_here_stops_the_county(tmp_path: Path, config: Path, gone: str) -> None:
    """Of the owner list, the second list or the index's own links: without it the links would
    be wrong, or fewer, and would take the place of the right ones."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1", street="5 OAK ST"), _parcel("2", street="7 OAK ST")])
    for source in (REC, "zz.sales"):
        _part(lake, source, "instrument", [_doc("a", "5 OAK ST"), _doc("b", "7 OAK ST")])
        _part(lake, source, "instrument_parcel", [
            {"instrument_uid": "b", "parcel_uid": "99001-2", "method": "x",
             "superseded_at": None}])  # fmt: skip
    _part(lake, REC, "instrument_ref", [
        {"from_uid": "b", "to_uid": "a", "ref_type": "releases",
         "superseded_at": None}])  # fmt: skip
    sales = {"id": "sales", "kind": "same_paper", "paper": {"source_id": "zz.sales"}}
    _write_guide(config, [STREET, sales], measured={"ties": {"street": {"DEED": PASSED}}})
    _run(lake)
    assert _links(lake) == [("a", "99001-1", "index_parcel_id")]
    (lake / gone).unlink()
    assert any("NOT RUN" in line for line in _run(lake))
    assert _links(lake) == [("a", "99001-1", "index_parcel_id")]


def test_a_broken_file_stops_only_its_own_county(tmp_path: Path, config: Path) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    for source in ("zz.broken", REC):
        _part(lake, source, "instrument", [_doc("a", "Parcel: 1")])
    data = yaml.safe_load(_write_guide(config, [NUMBER], measured={
        "ties": {"printed": {"DEED": PASSED}}}).read_text())  # fmt: skip
    data |= {"source_id": "zz.broken"}
    data["measured"]["rules"] = cg.rules_no(data)
    (config / cg.FOLDER / "zz.broken.yaml").write_text(yaml.safe_dump(data, sort_keys=False))
    part = lake / "zz.broken/instrument/00001.parquet"
    part.write_bytes(part.read_bytes()[:200])
    assert any("NOT RUN" in line for line in _run(lake, ["zz.broken", REC]))
    assert _links(lake) == [("a", "99001-1", "index_parcel_id")]


def test_a_sample_runs_without_the_build_s_record_but_never_in_the_lake(
    tmp_path: Path, config: Path
) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [_doc("a", "Parcel: 1")])
    (lake / REC / "_parts/00001.json").unlink()
    _write_guide(config, [NUMBER], measured={"ties": {"printed": {"DEED": PASSED}}})
    assert cg.main(["run", "--lake", str(lake)]) == 1 and not _links(lake)
    assert cg.main(["run", "--lake", str(lake), "--sample"]) == 0 and len(_links(lake)) == 1
    with pytest.raises(ValueError, match="a sample is not run"):
        cg.run(cg.LAKE, [REC], sample=True)


def test_a_rule_that_changed_after_it_was_scored_writes_nothing(
    tmp_path: Path, config: Path
) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [_doc("a", "Parcel: 1")])
    path = _write_guide(config, [NUMBER], measured={"ties": {"printed": {"DEED": PASSED}}})
    scored = yaml.safe_load(path.read_text())
    remark = {**scored, "ties": [{**NUMBER, "why": "said better"}], "not_possible": []}
    other = {**scored, "ties": [{**NUMBER, "doc_types": ["DEED"]}]}
    for data, code in ((remark, 0), (other, 1)):
        path.write_text(yaml.safe_dump(data, sort_keys=False))
        cg.load.cache_clear()
        assert cg.main(["check", "--source", REC]) == code
        assert any("score it" in line for line in _run(lake)) == bool(code)
    _write_guide(config, [NUMBER], measured={"ties": {"printed": {"DEED": {"verdict": "no"}}}})
    assert "  instrument_parcel/county_guides.parquet is gone here" in "\n".join(_run(lake))


def test_lots_that_an_owner_teaches_are_written_as_they_were_measured(
    tmp_path: Path, config: Path
) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("77-5", "TESTOWNER, ANNA"), _parcel("77-6"), _parcel("88-6")])
    _part(lake, REC, "instrument", [_doc("teacher", "New lot 5"), _doc("deed", "New lot 6")])
    _people(lake, [("teacher", "grantee", "TESTOWNER, ANNA")])
    rule = {"id": "code", "kind": "lot_in_number", "owner_teaches": True,
            "document": {"pattern": r"(?P<plat>[A-Z]+) LOT (?P<lot>\d+)"},
            "roll": {"fields": {"code": {"from": "parid_raw", "pattern": r"^(\d\d)-"},
                                "lot": {"from": "parid_raw", "pattern": r"-(\d+)$"}}}}  # fmt: skip
    _write_guide(config, [rule], measured={"ties": {"code": {"DEED": PASSED}}})
    (config / cg.LOT_RULE).write_text("approved: 2027-01-04\n")
    _run(lake)
    assert _links(lake) == [("deed", "99001-776", "legal_desc_rule")]


def test_a_county_whose_files_are_not_here_does_not_stop_the_others(
    tmp_path: Path, config: Path
) -> None:
    """And its own links from an earlier run stay as they are."""
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    ties = {"printed": {"DEED": {"verdict": "links"}}}
    for source in (REC, "zz.other"):
        _part(lake, source, "instrument", [_doc("a", "Parcel: 1")])
    text = _write_guide(config, [NUMBER], measured={"ties": ties}).read_text()
    data = yaml.safe_load(text.replace(REC, "zz.other"))
    data["measured"]["rules"] = cg.rules_no(data)
    (config / cg.FOLDER / "zz.other.yaml").write_text(yaml.safe_dump(data, sort_keys=False))
    assert cg.main(["run", "--lake", str(lake)]) == 0
    kept = (lake / REC / "instrument_parcel" / cg.FILE).read_bytes()
    parts = lake / REC / "_parts"
    (parts / "00002.json").write_text('{"counts": {"instrument": 5}}')  # finished, not pulled
    said: list[str] = []
    got = cg.run(lake, log=said.append)
    assert got[REC] is None and got["zz.other"] == {"instrument_parcel": 1, "instrument_ref": 0}
    assert any("NOT RUN" in x and "pull them first" in x for x in said)
    assert (lake / REC / "instrument_parcel" / cg.FILE).read_bytes() == kept
    assert cg.main(["run", "--lake", str(lake)]) == 1


def test_a_guide_without_figures_leaves_the_stored_links_as_they_are(
    tmp_path: Path, config: Path
) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1")])
    _part(lake, REC, "instrument", [_doc("a", "Parcel: 1")])
    _write_guide(config, [NUMBER], measured={"ties": {"printed": {"DEED": PASSED}}})
    _run(lake)
    _write_guide(config, [NUMBER])  # its figures are taken out, to score it again
    assert "NOT RUN" in _run(lake)[0] and cg.main(["check"]) == 1
    assert _links(lake) == [("a", "99001-1", "index_parcel_id")]


def test_both_tables_are_written_or_neither(
    tmp_path: Path, config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lake = tmp_path / "lake"
    _roll(lake, [_parcel("1"), _parcel("2")])
    loan = _doc("loan", "Parcel: 1", "MORTGAGE", "2020-01-01", "50/7")
    _part(lake, REC, "instrument", [loan, _doc("paid", "OR 50/7", "RELEASE")])
    _pages(config)
    _run(lake)
    before = _links(lake), _links(lake, "instrument_ref")
    assert all(before)
    _part(lake, REC, "instrument", [{**loan, "legal_desc_raw": "Parcel: 2"},
                                    _doc("paid", "OR 50/7", "RELEASE")])  # fmt: skip
    write = cg.write_batches

    def full(batches: Any, src: Path, table: str, file: str) -> int:
        if table == "instrument_ref":
            raise duckdb.OutOfMemoryException("made up")
        return write(batches, src, table, file)

    monkeypatch.setattr(cg, "write_batches", full)
    assert "NOT RUN" in _run(lake)[0]
    assert (_links(lake), _links(lake, "instrument_ref")) == before
    assert sorted(p.name for p in lake.iterdir()) == sorted({REC, ROLL})


def test_a_guide_edited_while_it_was_scored_keeps_its_old_figures(
    tmp_path: Path, config: Path
) -> None:
    path = _write_guide(config, [NUMBER])
    rules = cg.rules_no(yaml.safe_load(path.read_text()))
    before = _write_guide(config, [STREET]).read_text()
    with pytest.raises(SystemExit, match="edited while it was scored"):
        score.save(path, {"half": "held"}, date(2026, 12, 29), rules)
    assert path.read_text() == before


def test_a_second_list_kept_with_the_owner_list_hides_none_of_its_tables() -> None:
    sales = {"id": "sales", "kind": "same_paper", "paper": {"source_id": ROLL}}
    assert cg._needs(_guide([sales, STREET]))[ROLL] == (
        "parcel", "address", "instrument", "instrument_parcel")  # fmt: skip


def test_saving_replaces_the_measured_block_only(tmp_path: Path, config: Path) -> None:
    path = _write_guide(config, [NUMBER])
    path.write_text("# a remark by hand\n" + path.read_text())
    for right in (3, 4):
        score.save(path, {"half": "held", "ties": {"printed": {"DEED": {"right": right}}}},
                   date(2026, 12, 29))  # fmt: skip
    text = path.read_text()
    assert text.count("measured:") == 1 and "right: 4" in text and "right: 3" not in text
    assert text.startswith("# a remark by hand")
    cg.load.cache_clear()
    assert cg.load(REC).links == {"printed": frozenset()} and not cg.load(REC).stale


def test_every_guide_in_the_repo_is_well_formed() -> None:
    for guide in cg.all_guides():
        assert not guide.stale, f"{guide.source_id}: a rule changed after it was scored"
        # some indexes print no land at all, only the paper a release pays off
        assert guide.ties or guide.citations, guide.source_id
