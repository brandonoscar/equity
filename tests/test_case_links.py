"""Recorded judgments linked to court cases by printed case number. Offline."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity import case_links, judgment_filings

SPEC = case_links.parse({"sources": {"zz.rec": {
    "pattern": r"(?P<year>\d{2}|\d{4})\s*-?\s*(?P<type>CA|CC)\s*-?\s*(?P<num>\d{1,6})"
               r"(?:\s*-?\s*[A-Z])?",
    "format": "{yy}-{type}-{num:0>6}", "court_ids": ["zz.court.civil"]}}})["zz.rec"]  # fmt: skip
CODES = {"JUD": "certified_copy", "CCJ": "certified_copy"}
ON = date(2026, 12, 14)


def _inst(n: str, text: str | None, raw: str = "JUD", on: date | None = date(2026, 6, 1),
          county: str = "99001") -> dict[str, Any]:  # fmt: skip
    return {"row_id": f"ir{n}", "instrument_uid": f"zz.rec:{n}", "doc_type_raw": raw,
            "doc_type": "LIS_PENDENS" if raw == "LP" else "JUDGMENT_LIEN",
            "recorded_on": on, "legal_desc_raw": text, "source_id": "zz.rec",
            "jurisdiction": county}  # fmt: skip


def _case(n: str, number: str, court: str = "zz.court.civil", filed: date | None = None,
          source: str = "zz.court") -> dict[str, Any]:  # fmt: skip
    return {"row_id": f"cr{n}", "case_uid": f"case:{n}", "court_id": court,
            "case_number_norm": number, "filed_on": filed, "source_id": source}  # fmt: skip


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("26CC034906", "26-CC-034906"),
        ("25 cc 15613", "25-CC-015613"),  # case and spacing as indexed; the number padded
        ("26-CA-008218-A", "26-CA-008218"),  # a party letter is not part of the number
        ("2026 CA 77", "26-CA-000077"),  # a four-digit year keeps its last two digits
        ("26CF010517", None),  # criminal: not a listed type
        ("CLK#2026106808", None),
        ("26CC034906 SEE ALSO 26CC1", None),  # the whole text must be one case number
        ("", None),
        (None, None),
    ],
)
def test_case_number(text: str | None, number: str | None) -> None:
    assert case_links.case_number(text, SPEC) == number


def test_parse_rejects_bad_specs() -> None:
    def bad(spec: dict[str, Any]) -> None:
        with pytest.raises(ValueError, match=r"case_links\.yaml"):
            case_links.parse({"sources": {"zz.rec": spec}})

    ok = {"pattern": r"(?P<year>\d\d)-(?P<num>\d+)", "format": "{yy}-{num}", "court_ids": ["c"]}
    case_links.parse({"sources": {"zz.rec": ok}})
    bad(ok | {"pattern": "("})
    bad(ok | {"pattern": r"(?P<num>\d+)"})  # no year group
    bad(ok | {"court_ids": []})
    bad(ok | {"format": "{nope}"})
    bad("x")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="non-empty"):
        case_links.parse({"sources": {}})


def test_the_shipped_config_lists_recorders_with_judgment_kinds() -> None:
    specs, codes = case_links.load(), judgment_filings.load()
    assert specs
    for source_id in specs:
        assert source_id in codes, source_id


def test_links_exact_number_in_a_listed_court_filed_before_recording() -> None:
    instruments = [
        _inst("1", "26CC034906"),
        _inst("2", "26 CC 999"),  # no such case: no link
        _inst("3", "26CC034906", raw="SAT"),  # not a recorded judgment: no link
        _inst("4", "26CC034906", county="12"),  # not a county: no link
        _inst("5", "26CC034906", on=None),  # no recording date: no link
        _inst("6", "26CC111111", on=date(2026, 1, 1)),  # case filed after the recording
        _inst("7", "26CC222222"),
        _inst("8", "26CC222222", raw="LP"),  # a lis pendens printing its case number
        _inst("9", "L 1 B 2 SUBD", raw="LP"),  # a legal description: no link
    ]
    cases = [
        _case("a", "26-CC-034906", filed=date(2026, 2, 1)),
        _case("b", "26-CC-034906", source="zz.garnish"),  # the same case in a second source
        _case("c", "26-CC-034906", court="zz.other.court"),  # not a listed court
        _case("d", "26-CC-111111", filed=date(2026, 3, 1)),
        _case("e", "26-CC-222222"),  # filed date unknown: linked
    ]
    got = list(case_links.links(instruments, cases, SPEC, CODES, ON))
    assert [(r["instrument_uid"], r["case_uid"], r["case_source_id"]) for r in got] == [
        ("zz.rec:1", "case:a", "zz.court"),
        ("zz.rec:1", "case:b", "zz.garnish"),
        ("zz.rec:7", "case:e", "zz.court"),
        ("zz.rec:8", "case:e", "zz.court"),
    ]
    first = got[0]
    assert (first["county_fips"], first["case_number_text"], first["case_number_norm"]) == (
        "99001",
        "26CC034906",
        "26-CC-034906",
    )
    assert (first["instrument_row_id"], first["case_row_id"]) == ("ir1", "cra")
    assert (first["rule_id"], first["rule_version"], first["computed_on"]) == (
        case_links.RULE_ID,
        case_links.RULE_VERSION,
        ON,
    )
    assert len({r["row_id"] for r in got}) == 4


def _parquet(path: Path, rows: list[dict[str, Any]], types: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t (" + ", ".join(f"{c} {t}" for c, t in types.items()) + ")")
    for r in rows:
        con.execute(f"INSERT INTO t VALUES ({', '.join('?' * len(types))})",
                    [r.get(c) for c in types])  # fmt: skip
    con.execute(f"COPY t TO '{path.as_posix()}' (FORMAT parquet)")


INST_TYPES = {"row_id": "VARCHAR", "instrument_uid": "VARCHAR", "doc_type_raw": "VARCHAR",
              "recorded_on": "DATE", "legal_desc_raw": "VARCHAR", "source_id": "VARCHAR",
              "jurisdiction": "VARCHAR", "superseded_at": "TIMESTAMPTZ"}  # fmt: skip
CASE_TYPES = {"row_id": "VARCHAR", "case_uid": "VARCHAR", "court_id": "VARCHAR",
              "case_number_norm": "VARCHAR", "filed_on": "DATE",
              "source_id": "VARCHAR"}  # fmt: skip


def test_run_writes_links_beside_the_instrument_parts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(case_links, "load", lambda config_dir=None: {"zz.rec": SPEC})
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: {"zz.rec": CODES})
    lake = tmp_path / "lake"
    assert case_links.counts(lake) == []
    _parquet(lake / "zz.rec" / "instrument" / "00000.parquet",
             [_inst("1", "26CC034906"), _inst("2", "26CC000001")], INST_TYPES)  # fmt: skip
    _parquet(lake / "zz.rec" / "instrument" / "00001.parquet", [_inst("3", "x")], INST_TYPES)
    _parquet(lake / "zz.court" / "court_case" / "0.parquet",
             [_case("a", "26-CC-034906"), _case("z", "26-CC-000001", court="zz.other")],
             CASE_TYPES)  # fmt: skip
    stale = lake / "zz.rec" / "instrument_case" / "00001.parquet"
    stale.parent.mkdir(parents=True)
    stale.write_bytes(b"stale")
    assert case_links.run(lake, log=lambda _: None) == {"zz.rec": 1}
    assert not stale.exists()
    got = duckdb.connect().execute(
        "SELECT instrument_uid, case_uid, recorded_on FROM read_parquet(?)",
        [str(lake / "zz.rec" / "instrument_case" / "00000.parquet")]).fetchall()  # fmt: skip
    assert got == [("zz.rec:1", "case:a", date(2026, 6, 1))]
    assert case_links.counts(lake) == [("99001", "zz.rec", "zz.court.civil", 1, 1, 1)]
    assert case_links.main(["counts", "--lake", str(lake)]) == 0
    assert "99001\tzz.rec\tzz.court.civil\t1\t1\t1" in capsys.readouterr().out
    assert case_links.main(["run", "--lake", str(lake), "--source", "zz.rec"]) == 0
    with pytest.raises(SystemExit, match="not in config"):
        case_links.run(lake, ["zz.nope"], log=lambda _: None)


def test_run_with_no_court_cases_in_the_lake_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(case_links, "load", lambda config_dir=None: {"zz.rec": SPEC})
    monkeypatch.setattr(judgment_filings, "load", lambda config_dir=None: {"zz.rec": CODES})
    lake = tmp_path / "lake"
    _parquet(lake / "zz.rec" / "instrument" / "00000.parquet", [_inst("1", "26CC034906")],
             INST_TYPES)  # fmt: skip
    assert case_links.run(lake, log=lambda _: None) == {"zz.rec": 0}
    assert not (lake / "zz.rec" / "instrument_case").exists()
