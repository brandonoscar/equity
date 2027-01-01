"""Parcel numbers printed differently by a debt list and its county roll
(src/equity/matching/parcel_crosswalk.py, config/parcel_id_rules.yaml)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching import parcel_crosswalk as pc

JEFFERSON = {"county": "21111", "sources": ["zz.test.tax_sale_bills"], "steps": [{"drop_left": 2}]}


@pytest.mark.parametrize(("steps", "number", "out"), [
    ([{"drop_left": 2}], "25999900990000", "999900990000"),
    ([{"drop_right": 3}], "123456000", "123456"),
    ([{"keep_alnum": True}], "12-34.5 A", "12345A"),
    ([{"strip_zeros": True}], "000120", "120"),
    ([{"pad_left": 9}], "1234567", "001234567"),
    ([{"pad_left": 4}], "123456", "123456"),
    ([{"upper": True}], "12a", "12A"),
    ([{"replace": {"pattern": r"^(\d{2})(\d{3})$", "with": r"\1-\2"}}], "12345", "12-345"),
    ([{"insert": {"at": 2, "text": "-"}}], "12345", "12-345"),
    ([{"keep_alnum": True}, {"strip_zeros": True}], "00-12-3", "123"),
])  # fmt: skip
def test_python_and_sql_rewrite_agree(steps: list[dict[str, Any]], number: str, out: str) -> None:
    assert pc.rewrite(number, steps) == out
    sql = pc.sql_rewrite("n", steps)
    got = duckdb.connect().execute(f"SELECT {sql} FROM (SELECT ? AS n)", [number]).fetchall()
    assert got == [(out,)]


@pytest.mark.parametrize(
    "step",
    [
        {"drop_left": 0},
        {"chop": 1},
        {"keep_alnum": 1},
        {"replace": {"pattern": "x"}},
        {"drop_left": 1, "upper": True},
    ],
)
def test_bad_steps_are_refused(step: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"step|takes"):
        pc.rewrite("1", [step])


def test_the_committed_rules_load_and_carry_their_check() -> None:
    rules = pc.load_rules()
    assert rules
    for rule in rules:
        checked = rule.get("checked") or {}
        assert checked.get("roll_numbers_from_two_printed") == 0, rule["county"]
        assert checked.get("joined_by_rule", 0) > 0, rule["county"]
        assert rule.get("why"), rule["county"]


def _matcher_views(
    con: duckdb.DuckDBPyConnection,
    lots: list[tuple[str, str]],
    source: str = "zz.test.tax_sale_bills",
) -> None:
    con.execute("CREATE TABLE d_lot_raw (instrument_uid VARCHAR, parcel_uid VARCHAR)")
    con.execute("CREATE TABLE d_inst (instrument_uid VARCHAR, source_id VARCHAR)")
    con.execute("CREATE TABLE parcel_succ (a VARCHAR, b VARCHAR)")
    con.execute("CREATE TABLE o_parcel (parcel_uid VARCHAR)")
    con.execute("INSERT INTO o_parcel VALUES ('21111-999900990000'), ('21111-999Z00990000')")
    for uid, parcel in lots:
        con.execute("INSERT INTO d_lot_raw VALUES (?, ?)", [uid, parcel])
        con.execute("INSERT INTO d_inst VALUES (?, ?)", [uid, source])


def _joined(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str]]:
    return sorted(
        con.execute(
            "SELECT instrument_uid, parcel_uid FROM d_lot "
            "WHERE parcel_uid IN (SELECT parcel_uid FROM o_parcel)"
        ).fetchall()
    )


def test_a_long_number_joins_the_roll_only_with_its_rule() -> None:
    lots = [("b1", "21111-25999900990000"), ("b2", "21111-999Z00990000")]
    con = duckdb.connect()
    _matcher_views(con, lots)
    con.execute(pc.d_lot_sql([]))
    assert _joined(con) == [("b2", "21111-999Z00990000")]  # what the matcher joined before
    con.execute(pc.d_lot_sql([JEFFERSON]))
    assert _joined(con) == [("b1", "21111-999900990000"), ("b2", "21111-999Z00990000")]


def test_a_rule_touches_only_its_sources_and_county() -> None:
    con = duckdb.connect()
    _matcher_views(con, [("x1", "21111-25999900990000")], source="zz.other.list")
    con.execute(pc.d_lot_sql([JEFFERSON]))
    assert _joined(con) == []
    other_county = {**JEFFERSON, "county": "21112"}
    con2 = duckdb.connect()
    _matcher_views(con2, [("b1", "21111-25999900990000")])
    con2.execute(pc.d_lot_sql([other_county]))
    assert _joined(con2) == []


def test_renumbered_parcels_still_join() -> None:
    con = duckdb.connect()
    _matcher_views(con, [("b1", "21111-OLD")])
    con.execute("INSERT INTO parcel_succ VALUES ('21111-OLD', '21111-999Z00990000')")
    con.execute(pc.d_lot_sql([JEFFERSON]))
    assert _joined(con) == [("b1", "21111-999Z00990000")]


# --- on a small synthetic lake ----------------------------------------------------------------


def _write(lake: Path, source: str, table: str, rows: list[dict[str, Any]]) -> None:
    (lake / source / table).mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    cols = list(rows[0])
    con.execute(f"CREATE TABLE t ({', '.join(c + ' VARCHAR' for c in cols)})")
    con.executemany(
        f"INSERT INTO t VALUES ({', '.join('?' for _ in cols)})",
        [[r[c] for c in cols] for r in rows],
    )
    con.execute(f"COPY t TO '{lake / source / table / '00000.parquet'}' (FORMAT parquet)")


def _lake(tmp_path: Path, n: int = 40, *, same_street: bool = True) -> Path:
    lake = tmp_path / "lake"
    roll, addr, lots, ip, party, daddr = [], [], [], [], [], []
    for k in range(n):
        number = f"{k:04d}00770000"
        roll.append({"parcel_uid": f"21111-{number}", "situs_address_id": f"s{k}"})
        addr.append(
            {"address_id": f"s{k}", "norm_key": f"{100 + k} TESTOWNER RD|LOUISVILLE|KY|40299"}
        )
        lots.append({"instrument_uid": f"i{k}", "parcel_uid": f"21111-25{number}"})
        ip.append({"instrument_uid": f"i{k}", "party_id": f"p{k}", "role": "debtor"})
        party.append({"party_id": f"p{k}", "raw_name": f"TESTOWNER {k}", "address_id": f"d{k}"})
        street = 100 + k if same_street else 900 + k
        daddr.append({"address_id": f"d{k}", "norm_key": f"{street} TESTOWNER RD||KY|"})
    _write(lake, "zz.test.parcels", "parcel", roll)
    _write(lake, "zz.test.parcels", "address", addr)
    _write(lake, "zz.test.tax_sale_bills", "instrument_parcel", lots)
    _write(lake, "zz.test.tax_sale_bills", "instrument_party", ip)
    _write(lake, "zz.test.tax_sale_bills", "party", party)
    _write(lake, "zz.test.tax_sale_bills", "address", daddr)
    return lake


def test_check_accepts_a_confirmed_one_to_one_rule(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    got = pc.check(
        duckdb.connect(),
        lake,
        "zz.test.tax_sale_bills",
        ["zz.test.parcels"],
        "21111",
        [{"drop_left": 2}],
    )
    assert got["joined_by_rule"] == 40
    assert got["joined_as_printed"] == 0
    assert got["one_to_one"]
    assert got["agree_by_rule"] == 40
    assert got["accepted"]


def test_check_refuses_a_rule_no_address_confirms(tmp_path: Path) -> None:
    lake = _lake(tmp_path, same_street=False)
    got = pc.check(
        duckdb.connect(),
        lake,
        "zz.test.tax_sale_bills",
        ["zz.test.parcels"],
        "21111",
        [{"drop_left": 2}],
    )
    assert got["joined_by_rule"] == 40
    assert not got["confirmed"]
    assert not got["accepted"]


def test_check_refuses_a_rule_that_folds_two_numbers_into_one(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    # Two printed numbers that differ only in a dropped character become the same roll number.
    _write(
        lake,
        "zz.test.tax_sale_bills",
        "instrument_parcel",
        [
            {"instrument_uid": "i0", "parcel_uid": "21111-25000000770000"},
            {"instrument_uid": "i1", "parcel_uid": "21111-35000000770000"},
            *[
                {"instrument_uid": f"i{k}", "parcel_uid": f"21111-25{k:04d}00770000"}
                for k in range(2, 40)
            ],
        ],
    )
    got = pc.check(
        duckdb.connect(),
        lake,
        "zz.test.tax_sale_bills",
        ["zz.test.parcels"],
        "21111",
        [{"drop_left": 2}],
    )
    assert got["roll_numbers_from_two_printed"] == 1
    assert not got["one_to_one"]
    assert not got["accepted"]


def test_search_finds_the_rule(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    found = pc.search(
        duckdb.connect(), lake, "zz.test.tax_sale_bills", ["zz.test.parcels"], "21111"
    )
    assert found[0] == {"steps": [{"drop_left": 2}], "joined_by_rule": 40}


def test_join_rates_and_the_alarm(tmp_path: Path) -> None:
    lake = _lake(tmp_path, n=120)
    con = duckdb.connect()
    before = pc.join_rates(con, lake, ["zz.test.tax_sale_bills"], ["zz.test.parcels"])
    assert before == [
        {
            "source": "zz.test.tax_sale_bills",
            "county": "21111",
            "named": 120,
            "joined": 0,
            "joined_with_rules": 0,
        }
    ]
    assert pc.alarms(before, {"21111"}) == before
    assert pc.alarms(before, set()) == []  # no roll for the county: nothing to join to
    after = pc.join_rates(con, lake, ["zz.test.tax_sale_bills"], ["zz.test.parcels"], [JEFFERSON])
    assert after[0]["joined_with_rules"] == 120
    assert pc.alarms(after, {"21111"}) == []


def test_a_small_list_does_not_alarm() -> None:
    rows = [
        {
            "source": "s",
            "county": "21111",
            "named": pc.MIN_LOTS - 1,
            "joined": 0,
            "joined_with_rules": 0,
        }
    ]
    assert pc.alarms(rows, {"21111"}) == []


def test_one_number_printed_two_ways_is_not_a_collision(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    _write(
        lake,
        "zz.test.tax_sale_bills",
        "instrument_parcel",
        [
            {"instrument_uid": "i0", "parcel_uid": "21111-25000000770000"},
            {"instrument_uid": "i1", "parcel_uid": "21111-25-0000-0077-0000"},
            *[
                {"instrument_uid": f"i{k}", "parcel_uid": f"21111-25{k:04d}00770000"}
                for k in range(2, 40)
            ],
        ],
    )
    got = pc.check(
        duckdb.connect(),
        lake,
        "zz.test.tax_sale_bills",
        ["zz.test.parcels"],
        "21111",
        [{"keep_alnum": True}, {"drop_left": 2}],
    )
    assert got["roll_numbers_from_two_printed"] == 0
    assert got["one_to_one"]


# One made-up number per committed rule, in the list's format, and the roll's format it must
# become. Every committed rule needs one (test below), so a rule can't go in untested.
NE_PAD = ("12345678", "012345678")
NE_POINT = ("1234500", "0012345.00")
EXAMPLES: dict[str, tuple[str, str]] = {
    "21111": ("25999900990000", "999900990000"),
    "29195": ("0102030405060070080", "01-02-03-04-05-060-070.080"),
    "27015": ("00100200300400", "001.002.003.00.400"),
    "17081": ("12-34-567-890", "1234567890"),
    "17005": ("12-34-567-890", "1234567890"),
    "01087": ("1234567890123.456", "1234567890123456"),
    "06017": ("123-456-789-000", "123456789"),
    "45075": ("01230004005006", "0123-00-04-005.006"),
    "42043": ("90-040-061-000-0000", "90-040-061"),
    **{c: NE_PAD for c in ("31153", "31157", "31041", "31035", "31017", "31181", "31007")},
    **{c: NE_POINT for c in ("31129", "31061", "31037", "31121", "31137", "31099", "31049")},
}


def test_every_committed_rule_has_an_example() -> None:
    assert sorted(r["county"] for r in pc.load_rules()) == sorted(EXAMPLES)


@pytest.mark.parametrize("rule", pc.load_rules(), ids=lambda r: r["county"])
def test_each_committed_rule_turns_its_list_format_into_the_roll_format(
    rule: dict[str, Any],
) -> None:
    printed, roll = EXAMPLES[rule["county"]]
    assert printed != roll  # as printed it would not join
    assert pc.rewrite(printed, rule["steps"]) == roll
    con = duckdb.connect()
    sql = pc.sql_rewrite("?", rule["steps"])
    assert con.execute(f"SELECT {sql}", [printed] * sql.count("?")).fetchall()[0][0] == roll


# --- two different numbers that read the same once their separators are dropped --------------
# '1-23' and '12-3' are two parcels; dropping the dash makes both '123'. One number printed with
# and without separators ('25-0000-0077-0000' and '25000000770000') stays one number.

KEEP_ALNUM = {**JEFFERSON, "steps": [{"keep_alnum": True}, {"drop_left": 2}]}


def test_check_counts_1_23_and_12_3_as_a_collision(tmp_path: Path) -> None:
    lake = _lake(tmp_path)
    _write(
        lake,
        "zz.test.tax_sale_bills",
        "instrument_parcel",
        [
            {"instrument_uid": "ia", "parcel_uid": "21111-2500-0100770000"},
            {"instrument_uid": "ib", "parcel_uid": "21111-25000-100770000"},
            *[
                {"instrument_uid": f"i{k}", "parcel_uid": f"21111-25{k:04d}00770000"}
                for k in range(2, 40)
            ],
        ],
    )
    got = pc.check(
        duckdb.connect(),
        lake,
        "zz.test.tax_sale_bills",
        ["zz.test.parcels"],
        "21111",
        KEEP_ALNUM["steps"],
    )
    assert got["roll_numbers_from_two_printed"] == 1
    assert not got["one_to_one"]
    assert not got["accepted"]


def test_the_matcher_puts_neither_1_23_nor_12_3_on_the_parcel_123() -> None:
    con = duckdb.connect()
    _matcher_views(
        con,
        [
            ("ia", "21111-2599-9900990000"),  # 25 + 99 + 9900990000 ...
            ("ib", "21111-25999-900990000"),  # ... and 25 + 999 + 900990000: two parcels
            ("ic", "21111-25-999Z00990000"),  # alone on its roll number: still joins
        ],
    )
    con.execute(pc.d_lot_sql([KEEP_ALNUM]))
    assert _joined(con) == [("ic", "21111-999Z00990000")]


def test_the_matcher_still_joins_one_number_printed_two_ways() -> None:
    con = duckdb.connect()
    _matcher_views(con, [("ia", "21111-25999900990000"), ("ib", "21111-25-9999-0099-0000")])
    con.execute(pc.d_lot_sql([KEEP_ALNUM]))
    assert _joined(con) == [("ia", "21111-999900990000"), ("ib", "21111-999900990000")]


@pytest.mark.parametrize(("a", "b", "alike"), [
    ("1-23", "12-3", False),
    ("1-23", "123", True),
    ("1--23", "1-23", True),
    ("25-0000-0077", "2500000077", True),
    ("1-23", "1-24", False),
    ("01-23", "1-23", False),
])  # fmt: skip
def test_printed_alike(a: str, b: str, alike: bool) -> None:
    assert pc.printed_alike(a, b) is alike


def test_a_number_already_on_the_roll_does_not_also_join_its_rewrite() -> None:
    # the list prints 21111-999900990000 (on the roll); a strip_zeros-like rule would also send
    # it to another roll number: one debt, two houses.
    con = duckdb.connect()
    _matcher_views(con, [("ia", "21111-999900990000")])
    con.execute("INSERT INTO o_parcel VALUES ('21111-99990099')")
    rule = {**JEFFERSON, "steps": [{"drop_right": 4}]}
    con.execute(pc.d_lot_sql([rule]))
    assert _joined(con) == [("ia", "21111-999900990000")]


def test_two_rules_of_one_county_see_each_others_collisions() -> None:
    con = duckdb.connect()
    _matcher_views(con, [("ia", "21111-2599-9900990000")])
    con.execute("INSERT INTO d_lot_raw VALUES ('ib', '21111-25999-900990000')")
    con.execute("INSERT INTO d_inst VALUES ('ib', 'zz.test.other_list')")
    other = {**KEEP_ALNUM, "sources": ["zz.test.other_list"]}
    con.execute(pc.d_lot_sql([KEEP_ALNUM, other]))
    assert _joined(con) == []


def test_check_counts_a_printed_number_that_its_rule_sends_to_a_second_parcel(
    tmp_path: Path,
) -> None:
    lake = _lake(tmp_path)
    _write(
        lake,
        "zz.test.tax_sale_bills",
        "instrument_parcel",
        [
            {"instrument_uid": "ia", "parcel_uid": "21111-000100770000"},  # on the roll as printed
            *[
                {"instrument_uid": f"i{k}", "parcel_uid": f"21111-25{k:04d}00770000"}
                for k in range(2, 40)
            ],
        ],
    )
    roll = [{"parcel_uid": f"21111-{k:04d}00770000", "situs_address_id": f"s{k}"}
            for k in range(40)]  # fmt: skip
    roll.append({"parcel_uid": "21111-0100770000", "situs_address_id": "sx"})
    _write(lake, "zz.test.parcels", "parcel", roll)
    got = pc.check(
        duckdb.connect(), lake, "zz.test.tax_sale_bills", ["zz.test.parcels"], "21111",
        [{"drop_left": 2}],
    )  # fmt: skip
    assert got["printed_on_two_roll_numbers"] == 1
    assert not got["one_to_one"]


@pytest.mark.parametrize(("a", "b"), [("1\u00df2", "1SS2"), ("1\u0131-2", "1I-2")])
def test_python_and_sql_agree_outside_ascii(a: str, b: str) -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE t (k VARCHAR, n VARCHAR)")
    con.executemany("INSERT INTO t VALUES ('x', ?)", [[a], [b]])
    sql_amb = con.execute(
        f"SELECT {pc._sql_ambiguous('k', pc._sql_alnum('n'), pc._sql_layout('n'))} AS x FROM t"
    ).fetchall()
    assert any(r[0] for r in sql_amb) is not pc.printed_alike(a, b)


# --- in the search index ------------------------------------------------------------------------

DAUPHIN = next(r for r in pc.load_rules() if r["county"] == "42043")
REC = "pa.dauphin.recorder_index"


def _index(rows: list[tuple[str, str, str]], roll: list[str]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE TABLE instrument_parcels (source_id VARCHAR, instrument_uid VARCHAR, "
                "parcel_uid VARCHAR, method VARCHAR)")  # fmt: skip
    con.execute("CREATE TABLE parcels (source_id VARCHAR, parcel_uid VARCHAR)")
    for source, uid, parcel in rows:
        con.execute("INSERT INTO instrument_parcels VALUES (?, ?, ?, 'index_parcel_id')",
                    [source, uid, parcel])  # fmt: skip
    for parcel in roll:
        con.execute("INSERT INTO parcels VALUES ('pa.dauphin.parcels', ?)", [parcel])
    return con


def _lots(con: duckdb.DuckDBPyConnection) -> list[tuple[str, str]]:
    return con.execute(
        "SELECT instrument_uid, parcel_uid FROM instrument_parcels ORDER BY ALL"
    ).fetchall()


def test_dauphin_documents_get_the_rolls_number_and_nothing_else_moves() -> None:
    con = _index(
        [
            (REC, "a-joins", "42043-90-040-061-000-0000"),
            (REC, "b-unit", "42043-90-040-061-000-0007"),  # may be a unit inside the parcel
            (REC, "c-unit", "42043-90-040-061-C02-0000"),
            (REC, "d-not-on-roll", "42043-90-040-999-000-0000"),
            (REC, "e-names-both", "42043-90-040-061"),
            (REC, "e-names-both", "42043-90-040-061-000-0000"),
            (REC, "f-on-roll", "42043-90-040-062-000-0000"),  # the roll prints this one too
            (REC, "g-other-county", "42041-90-040-061-000-0000"),
            ("pa.dauphin.sheriff_sales", "h-other-list", "42043-90-040-061-000-0000"),
        ],
        ["42043-90-040-061", "42043-90-040-062", "42043-90-040-062-000-0000", "42041-90-040-061"],
    )
    before = _lots(con)
    assert pc.apply_to_index(con) == 1
    after = _lots(con)
    assert [r for r in after if r not in before] == [("a-joins", "42043-90-040-061")]
    assert len(after) == len(before)  # moved, never doubled
    assert con.execute("SELECT method FROM instrument_parcels WHERE instrument_uid = 'a-joins'"
                       ).fetchall() == [("index_parcel_id:parcel_id_rule",)]  # fmt: skip
    assert pc.apply_to_index(con) == 0


def test_the_index_takes_only_rules_marked_for_it_and_no_doubtful_number() -> None:
    rows = [(REC, "a", "42043-1-23"), (REC, "b", "42043-12-3")]
    rule = {"county": "42043", "sources": [REC], "steps": [{"keep_alnum": True}]}
    con = _index(rows, ["42043-123"])
    assert pc.apply_to_index(con, [rule]) == 0  # not marked
    assert pc.apply_to_index(con, [{**rule, "index": True}]) == 0  # 1-23 and 12-3: either one
    con = _index(rows[:1], ["42043-123"])
    assert pc.apply_to_index(con, [{**rule, "index": True}]) == 1


def test_only_dauphin_is_applied_in_the_index() -> None:
    assert [r["county"] for r in pc.load_rules() if r.get("index")] == ["42043"]


def test_index_must_be_true_or_false(tmp_path: Path) -> None:
    bad = tmp_path / "rules.yaml"
    bad.write_text("rules: [{county: '42043', sources: [x], steps: [{drop_left: 1}], index: 1}]")
    with pytest.raises(ValueError, match="true or false"):
        pc.load_rules(bad)


def test_a_dauphin_mortgage_shows_on_its_parcel_after_the_index_is_built(tmp_path: Path) -> None:
    from equity import search_index
    from tests.e2e.world import write_sources

    write_sources(tmp_path / "lake", {
        "pa.dauphin.parcels": {
            "party": [{"party_id": "o1", "raw_name": "TESTOWNER ALPHA"}],
            "owner_snapshot": [{"party_id": "o1", "parcel_uid": "42043-90-040-061"}],
            "parcel": [{"parcel_uid": "42043-90-040-061", "jurisdiction": "42043"}]},
        REC: {
            "instrument": [{"instrument_uid": "m1", "doc_type": "MORTGAGE",
                            "recorded_on": "2020-01-02", "principal_amount": 50000}],
            "instrument_parcel": [{"instrument_uid": "m1",
                                   "parcel_uid": "42043-90-040-061-000-0000"}]},
    })  # fmt: skip
    con = search_index.connect(tmp_path / "i.duckdb")
    source = search_index.FileSource(tmp_path / "lake")
    found = ("SELECT count(*) FROM instrument_parcels x JOIN owners o USING (parcel_uid) "
             "WHERE x.instrument_uid = 'm1'")  # fmt: skip
    search_index.build(con, source, log=lambda _m: None)
    assert con.execute(found).fetchall() == [(1,)]
    # a reload brings the printed number in again: tied before the watchlist looks
    search_index.build(con, source, force=True, log=lambda _m: None)
    assert con.execute(found).fetchall() == [(1,)]
    # an index built before the rule: the next compact ties it
    con.execute("UPDATE instrument_parcels SET parcel_uid = parcel_uid || '-000-0000', "
                "method = 'index_parcel_id'")  # fmt: skip
    assert con.execute(found).fetchall() == [(0,)]
    search_index.compact(con)
    assert con.execute(found).fetchall() == [(1,)]


def test_a_number_is_rewritten_once_and_a_document_named_once() -> None:
    rule = {"county": "42043", "sources": [REC], "steps": [{"drop_left": 2}], "index": True}
    con = _index([(REC, "a", "42043-9912345")], ["42043-12345"])
    assert pc.apply_to_index(con, [rule]) == 1
    con.execute("UPDATE parcels SET parcel_uid = '42043-345'")
    assert pc.apply_to_index(con, [rule]) == 0  # not 12345 -> 345
    alnum = {**rule, "steps": [{"keep_alnum": True}]}
    con = _index([(REC, "a", "42043-1-23"), (REC, "a", "42043-1.23")], ["42043-123"])
    assert pc.apply_to_index(con, [alnum]) == 1
    assert sorted(p for _u, p in _lots(con)).count("42043-123") == 1
