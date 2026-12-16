"""Tax-warrant list rows linked to recorded instruments by name key, amount and date.
Offline, synthetic lake; names are pseudonyms."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import tax_list_links

ON = date(2026, 12, 15)
SPECS = tax_list_links.parse({"lists": {
    "zz.list": {"date": "same_day", "recorders": {"zz.rec": ["TAX_LIEN_STATE"]}},
    "zz.asof": {"date": "on_or_before", "recorders": {"zz.rec": ["TAX_LIEN_STATE"]}},
}})  # fmt: skip


def _part(lake: Path, source: str, table: str, rows: list[dict[str, Any]]) -> None:
    folder = lake / source / table
    folder.mkdir(parents=True, exist_ok=True)
    src = folder / "0.json"
    src.write_text("\n".join(json.dumps(r) for r in rows))
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_json_auto('{src.as_posix()}')) "
        f"TO '{(folder / '00000.parquet').as_posix()}' (FORMAT parquet)"
    )
    src.unlink()


def _source(lake: Path, source: str, docs: list[tuple[str, str, float | None, str, str, str]],
            superseded: tuple[str, ...] = ()) -> None:  # fmt: skip
    """docs: (uid, county, amount, date, doc_type, debtor name)."""
    _part(lake, source, "instrument", [
        {"instrument_uid": u, "source_id": source, "jurisdiction": c, "principal_amount": a,
         "recorded_on": d, "doc_type": t,
         "superseded_at": "2026-12-01T00:00:00Z" if u in superseded else None}
        for u, c, a, d, t, _ in docs])  # fmt: skip
    _part(
        lake,
        source,
        "instrument_party",
        [{"instrument_uid": u, "party_id": f"p-{u}", "role": "debtor"} for u, *_ in docs],
    )
    _part(lake, source, "party", [{"party_id": f"p-{u}", "raw_name": n} for u, *_, n in docs])


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    w = "TAX_LIEN_STATE"
    _source(
        lake,
        "zz.rec",
        [
            ("r1", "99001", 1234.56, "2026-03-02", w, "TESTOWNER, ALPHA B"),
            ("r2", "99001", 1234.56, "2026-03-02", w, "TESTOWNER ALPHA B"),  # a second candidate
            ("r3", "99001", 500.00, "2026-03-02", w, "TESTOWNER BETA"),
            ("r4", "99002", 777.00, "2026-03-02", w, "TESTOWNER GAMMA"),  # another county
            ("r5", "99001", 900.00, "2026-03-02", "MORTGAGE", "TESTOWNER DELTA"),  # not listed
            ("r6", "99001", 300.00, "2026-03-02", w, "TESTOWNER EPSILON JR"),
            ("r7", "99001", 410.00, "2026-01-02", w, "TESTOWNER ZETA"),
            ("r8", "99001", 410.00, "2026-05-02", w, "TESTOWNER ZETA"),  # after the as-of date
            ("r9", "99001", 222.00, "2026-03-02", w, "TESTOWNER ETA"),
        ],
        superseded=("r9",),
    )
    _source(
        lake,
        "zz.list",
        [
            ("l1", "99001", 1234.56, "2026-03-02", w, "ALPHA B TESTOWNER"),
            ("l2", "99001", 500.01, "2026-03-02", w, "TESTOWNER BETA"),  # a cent apart
            ("l3", "99003", 777.00, "2026-03-02", w, "TESTOWNER GAMMA"),  # county not recorded
            ("l4", "99001", 900.00, "2026-03-02", w, "TESTOWNER DELTA"),
            ("l5", "99001", 300.00, "2026-03-02", w, "TESTOWNER EPSILON SR"),  # suffixes differ
            ("l6", "99001", 500.00, "2026-03-03", w, "TESTOWNER BETA"),  # a day apart
            ("l7", "99001", 222.00, "2026-03-02", w, "TESTOWNER ETA"),  # only a superseded row
            ("l8", "99001", 410.00, "2026-01-02", w, "ZETA"),  # one word: never compared
        ],
    )
    _source(
        lake,
        "zz.asof",
        [
            ("a1", "99001", 410.00, "2026-04-01", w, "TESTOWNER ZETA"),
        ],
    )
    return lake


def test_links_on_name_key_amount_and_date(lake: Path) -> None:
    con = duckdb.connect()
    got = tax_list_links.links(con, lake, "zz.list", SPECS["zz.list"], ON)
    assert sorted((r["subject_id"], json.loads(r["result"])["recorder_instrument_uid"])
                  for r in got) == [("l1", "r1"), ("l1", "r2")]  # fmt: skip
    result = json.loads(got[0]["result"])
    assert {k: result[k] for k in ("county_fips", "name_key", "amount", "list_date",
                                   "recorded_on", "date_rule", "candidates")} == {
        "county_fips": "99001", "name_key": "ALPHA B TESTOWNER", "amount": "1234.56",
        "list_date": "2026-03-02", "recorded_on": "2026-03-02", "date_rule": "same_day",
        "candidates": 2}  # fmt: skip
    cites = json.loads(got[0]["citations"])
    assert {"instrument:l1", "party:p-l1"} <= set(cites)
    assert (got[0]["rule_id"], got[0]["subject_kind"]) == (tax_list_links.RULE_ID, "instrument")


def test_an_as_of_list_links_recordings_on_or_before_it(lake: Path) -> None:
    got = tax_list_links.links(duckdb.connect(), lake, "zz.asof", SPECS["zz.asof"], ON)
    assert [json.loads(r["result"])["recorded_on"] for r in got] == ["2026-01-02"]


def test_run_counts_and_main(lake: Path, monkeypatch: pytest.MonkeyPatch,
                             capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    monkeypatch.setattr(tax_list_links, "load", lambda config_dir=None: SPECS)
    assert tax_list_links.run(lake, log=lambda _: None, computed_on=ON) == {
        "zz.asof": 1,
        "zz.list": 2,
    }
    assert (lake / "zz.asof" / "rule_output" / tax_list_links.FILE).exists()
    assert tax_list_links.counts(lake) == [
        ("zz.asof", "zz.rec", "99001", 1, 1, 1),
        ("zz.list", "zz.rec", "99001", 2, 1, 0),
    ]
    assert tax_list_links.main(["counts", "--lake", str(lake)]) == 0
    assert "zz.list\tzz.rec\t99001\t2\t1\t0" in capsys.readouterr().out
    assert tax_list_links.main(["run", "--lake", str(lake), "--source", "zz.list"]) == 0
    with pytest.raises(SystemExit, match="not in config"):
        tax_list_links.run(lake, ["zz.nope"], log=lambda _: None)


def test_a_list_or_recorder_missing_from_the_lake_gives_no_rows(tmp_path: Path) -> None:
    lake = tmp_path / "lake"
    assert tax_list_links.links(duckdb.connect(), lake, "zz.list", SPECS["zz.list"], ON) == []
    _source(lake, "zz.rec", [("r1", "99001", 1.0, "2026-03-02", "TAX_LIEN_STATE", "A B")])
    assert tax_list_links.links(duckdb.connect(), lake, "zz.list", SPECS["zz.list"], ON) == []
    assert tax_list_links.counts(lake) == []


def test_parse_rejects_bad_specs() -> None:
    def bad(spec: Any) -> None:
        with pytest.raises(ValueError, match=r"tax_list_links\.yaml"):
            tax_list_links.parse({"lists": {"zz.list": spec}})

    ok = {"date": "same_day", "recorders": {"zz.rec": ["TAX_LIEN_STATE"]}}
    tax_list_links.parse({"lists": {"zz.list": ok}})
    bad(ok | {"date": "near"})
    bad(ok | {"recorders": {}})
    bad(ok | {"recorders": {"zz.rec": ["NOT_A_TYPE"]}})
    bad("x")
    with pytest.raises(ValueError, match="non-empty"):
        tax_list_links.parse({"lists": {}})


def test_the_shipped_config_pairs_lists_with_recorders_that_index_amounts() -> None:
    specs = tax_list_links.load()
    assert specs["fl.dor.tax_warrants"].date_rule == "on_or_before"
    assert specs["ny.dtf.tax_warrants"].recorders == {"ny.erie.clerk_index": ("TAX_LIEN_STATE",)}
