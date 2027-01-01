"""equity.quality.completeness: warnings read from storage, pinned counts, empty days, ranking."""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.lake_sync import BUNDLE
from equity.quality import completeness as c

SID = "zz.test.recorder_index"
TODAY = date(2026, 12, 28)
ALL = frozenset(c.SHORT_CODES)


class FakeStore:
    """The bucket as {key: bytes}."""

    base_url = "https://bucket.test"

    def __init__(self, files: Mapping[str, bytes]) -> None:
        self.files = dict(files)
        self.read: list[str] = []

    def download(self, key: str) -> bytes:
        return self.files[key]

    def list_files(self, prefix: str) -> tuple[dict[str, tuple[int, str]], list[str]]:
        n = len(prefix) + 1
        return {k[n:]: (len(v), "") for k, v in self.files.items()
                if k.startswith(prefix + "/")}, []  # fmt: skip

    def tail(self, key: str, n: int) -> bytes:
        self.read.append(key)
        return self.files[key][-n:]


def _issue_file(tmp_path: Path, rows: list[tuple[str, dict[str, Any]]], old: bool = False) -> bytes:
    p = tmp_path / "i.parquet"
    con = duckdb.connect()
    con.execute("CREATE TABLE t (issue_code VARCHAR, detail JSON, superseded_at TIMESTAMP)")
    for code, detail in rows:
        con.execute("INSERT INTO t VALUES (?, ?, ?)",
                    [code, json.dumps(detail), "2026-01-01" if old else None])  # fmt: skip
    con.execute(f"COPY t TO '{p.as_posix()}' (FORMAT parquet)")
    return p.read_bytes()


def _store(counts: list[int], issues: Mapping[int, bytes] | None = None,
           first: date = date(2026, 6, 1)) -> FakeStore:  # fmt: skip
    """One part per working day from `first`, holding counts[i] documents."""
    issues = issues or {}
    files, bundle, day = {}, {}, first
    for i, n in enumerate(counts):
        while day.weekday() > 4:
            day += timedelta(1)
        held = {"instrument": n} | ({"data_issue": 1} if i in issues else {})
        bundle[f"_parts/{i:05d}.json"] = json.dumps(
            {"params": {"day": day.isoformat()}, "counts": held})  # fmt: skip
        if i in issues:
            files[f"{SID}/data_issue/{i:05d}.parquet"] = issues[i]
        day += timedelta(1)
    return FakeStore({f"{SID}/{BUNDLE}": json.dumps(bundle).encode(), **files})


def _scan(store: FakeStore, **kw: Any) -> dict[str, Any]:
    kw = {"codes": ALL, "budget": c.Budget(1e9), **kw}
    return c.scan_source(SID, store, store.tail, TODAY, **kw)  # type: ignore[arg-type]


def test_a_stored_warning_is_read_with_what_the_site_counted(tmp_path: Path) -> None:
    short = _issue_file(tmp_path, [("search_rows_missing", {"day": "x", "total": 90, "read": 50}),
                                   ("unknown_doc_code", {"code": "Z"})])  # fmt: skip
    old = _issue_file(tmp_path, [("search_capped", {})], old=True)  # a version since replaced
    store = _store([50, 33, 12], {0: short, 2: old})
    (s,) = c.shorts(_scan(store))
    assert (s.day, s.why, s.code, s.stored) == ("2026-06-01", "warned", "search_rows_missing", 50)
    assert (s.site, s.read, s.missing) == (90, 50, 40)
    assert sorted(store.read) == [f"{SID}/data_issue/{p}.parquet" for p in ("00000", "00002")]


def test_rows_that_could_not_be_read_are_not_counted_as_read() -> None:
    (s,) = c.warned(SID, "2026-06-01", 7, [("unparsed_result_rows", '{"rows": 3}')])
    assert (s.why, s.site, s.read, s.missing) == ("warned", None, None, 0)


def test_a_day_that_cannot_be_told_is_listed_apart(tmp_path: Path) -> None:
    unsure = _issue_file(tmp_path, [("rows_read_unknown", {"records_total": 70, "kept": 4})])
    found = _scan(_store([4, 9], {0: unsure}), codes=c.codes_of("de.sussex.recorder_index"))
    assert found["short"] == [] and found["unsure"] == ["2026-06-01"]
    text = c.report([found], TODAY)
    assert "0 sources have a short one" in text
    assert f"`{SID}`: 1 days, 2026-06-01 to 2026-06-01" in text


def test_a_warning_file_is_read_whole_however_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = _issue_file(tmp_path, [("search_capped", {"total": 9, "read": 9})])
    monkeypatch.setattr(c, "FILE_LIMIT", len(body) - 1)
    assert len(c.shorts(_scan(_store([9], {0: body})))) == 1


def test_a_source_the_limit_cut_off_is_read_by_the_next_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    store = _store([9], {0: _issue_file(tmp_path, [("search_capped", {})])})
    monkeypatch.setattr(c, "StoredTail", lambda s: s.tail)
    monkeypatch.setattr(c, "codes_of", lambda _sid: ALL)
    out = tmp_path / "out"
    assert c.scan(store, out, [SID], TODAY, 0) == 0  # type: ignore[arg-type]
    assert not (out / f"{SID}.json").exists()
    assert "1 sources left for the next run" in capsys.readouterr().out
    c.scan(store, out, [SID], TODAY, 1)  # type: ignore[arg-type]
    assert json.loads((out / f"{SID}.json").read_text())["short"]


def test_a_source_whose_adapter_never_warns_downloads_nothing(tmp_path: Path) -> None:
    store = _store([5], {0: _issue_file(tmp_path, [("search_capped", {})])})
    assert _scan(store, codes=frozenset())["short"] == [] and store.read == []


def test_the_download_limit_holds_and_is_reported(tmp_path: Path) -> None:
    body = _issue_file(tmp_path, [("search_capped", {"total": 9, "cap": 9})])
    store = _store([9] * 3, dict.fromkeys(range(3), body))
    found = _scan(store, budget=c.Budget(10))
    assert (found["warning_parts"], found["warning_parts_read"], store.read) == (3, 0, [])
    found["short"] = [vars(c.Short(SID, "2026-06-01", "empty"))]
    assert f"`{SID}`: 0 of 3" in c.report([found], TODAY)


def test_a_source_too_large_to_read_whole_reads_its_fullest_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(c, "SAMPLE", 2)
    body = _issue_file(tmp_path, [("search_capped", {})])
    store = _store([5, 99, 7, 98, 6, 8], dict.fromkeys(range(6), body))
    _scan(store, big_mb=0)
    assert {k[-13:-8] for k in store.read} == {"00000", "00001", "00003", "00005"}


@pytest.mark.parametrize(("detail", "want"), [
    ({"total": 12, "listed": 10}, (12, 10, 2)),
    ({"records_total": "12", "read": 12}, (12, 12, 0)),
    ({"total": 12, "missing": 5}, (12, 7, 5)),
    ({"day": "2026-06-01"}, (None, None, 0)),
    ([1], (None, None, 0)),
])  # fmt: skip
def test_the_counts_in_a_warning(detail: Any, want: tuple[Any, ...]) -> None:
    (s,) = c.warned(SID, "2026-06-01", 7, [("search_capped", json.dumps(detail))])
    assert (s.site, s.read, s.missing) == want


def test_a_day_searched_in_pieces_adds_them_up() -> None:
    issues = [("search_rows_missing", json.dumps({"count": n, "rows": n - 1})) for n in (5, 9)]
    (s,) = c.warned(SID, "2026-06-01", 7, issues)
    assert (s.site, s.read) == (14, 12)
    (s,) = c.warned(SID, "2026-06-01", 7, [*issues, ("search_rows_missing", "not json")])
    assert (s.site, s.read, s.missing) == (None, None, 0)


def test_days_that_stop_at_one_number_are_pins() -> None:
    ordinary = [n for n in range(20, 80) for _ in range(3)]
    assert c.pins([*ordinary]) == {}  # 50 is held as often as its neighbours
    below = [n for n in ordinary if n < 50]
    assert c.pins([*below, *[50] * 30, 114, 288]) == {50: 30}  # two days were asked in parts
    assert c.pins([*below, *[50] * 4, *range(60, 80)]) == {}  # the site gives more than 50
    assert c.pins([*range(400, 480), 500, 500, 500]) == {500: 3}
    assert c.pins([*range(400, 480), 500, 500]) == {}  # twice is chance
    assert c.pins([37] * 40) == {}  # no site stops at 37
    assert c.pins([0] * 400) == {}


def test_days_that_pile_up_just_under_a_number_are_a_cliff() -> None:
    """Klamath OR as stored: the site stopped at 50 and repeats were dropped, so no one number
    stood out."""
    stored = {44: 57, 45: 66, 46: 77, 47: 98, 48: 178, 49: 253, 50: 249, 51: 32, 52: 27, 53: 31}
    days = [n for n, d in stored.items() for _ in range(d)]
    assert c.pins(days) == {}
    assert c.cliffs(days) == {50: range(46, 51)}
    small = [n for n in range(5, 60) for _ in range(max(0, 60 - n))]  # rarer the fuller
    assert c.cliffs(small) == {}
    assert c.cliffs([n for n in range(30, 70) for _ in range(20)]) == {}
    assert c.cliffs([48, 49, 50] * 4) == {}  # twelve days are too few to say
    assert c.cliffs([]) == {}
    found = _scan(_store([48, 49, 50] * 8 + [20] * 10))
    assert found["cliffs"] == {"50": 24}
    assert sum(s.why == "pinned" for s in c.shorts(found)) == 24


def test_pinned_and_empty_days_are_listed() -> None:
    counts = [40 + i % 9 for i in range(20)] + [50] * 12 + [0] + [44] * 8
    found = _scan(_store(counts))
    by = {w: [s.day for s in c.shorts(found) if s.why == w] for w in ("pinned", "empty")}
    assert found["pins"] == {"50": 12} and len(by["pinned"]) == 12
    assert len(by["empty"]) == 1


def test_every_warning_an_adapter_stores_about_a_short_answer_is_read() -> None:
    """A new adapter's own word for "there was more" must not go unread."""
    like = re.compile(
        r'"((?:(?:search|day|result|page|list|row|record|type)s?_[a-z_]*(?:cap|capped|missing'
        r"|large|unanswered|truncated|paginated|not_read|unread|unknown|mismatch|incomplete"
        r'|short))|un(?:parsed|read)_[a-z_]*(?:rows|types|pages))"'
    )
    # Not warnings: a config key, and the name of a warning's own list.
    settings = {"result_cap", "unread_types"}
    seen = set()
    for p in Path("src/equity/adapters").rglob("*.py"):
        seen |= set(like.findall(p.read_text()))
    assert seen, "no adapter names a warning any more?"
    codes = {*c.SHORT_CODES, *c.UNSURE_CODES}
    assert seen - settings <= codes
    for code in codes:
        assert any(f'"{code}"' in p.read_text() for p in Path("src/equity/adapters").rglob("*.py"))


def test_a_sources_own_adapter_says_which_warnings_it_can_store() -> None:
    assert c.codes_of("mt.missoula.recorder_index") >= {"search_capped", "search_rows_missing"}
    assert c.codes_of("zz.not.a_source") == frozenset()


def test_a_day_with_two_warnings_is_short_once() -> None:
    """As Westchester NY's: one search over the limit and the rows it left out."""
    two = [c.Short(SID, "2020-10-14", "warned", code, 653, 2115, 2088)
           for code in ("search_capped", "search_rows_missing")]  # fmt: skip
    assert c.missing([*two, c.Short(SID, "2020-10-15", "warned", "search_capped", 5, 9, 8)]) == 28


def test_the_report_ranks_known_missing_first_and_lists_every_day(tmp_path: Path) -> None:
    def one(sid: str, *shorts: c.Short) -> dict[str, Any]:
        return {"source_id": sid, "parts": 100, "pins": {}, "short": [vars(s) for s in shorts]}

    few = one("zz.few", *(c.Short("zz.few", f"2026-06-0{d}", "empty") for d in (1, 2)))
    gap = c.Short("zz.known", "2026-06-01", "warned", "day_rows_missing", 5, 9, 5)
    known = one("zz.known", gap)
    pinned = one("zz.pinned", c.Short("zz.pinned", "2026-06-01", "pinned", "stops at 50", 50))
    pinned["pins"] = {"50": 1}
    text = c.report([few, one("zz.clean"), pinned, known], TODAY)
    order = re.findall(r"^\| `(zz\.\w+)`", text, re.M)
    assert order == ["zz.known", "zz.pinned", "zz.few"]
    assert "4 sources built by date, 400 days" in text and "1 days stop at 50" in text
    out = tmp_path / "s.csv"
    assert c.write_csv([few, pinned, known], out) == 4
    rows = list(csv.reader(out.open()))
    assert rows[1] == ["zz.known", "2026-06-01", "warned", "day_rows_missing", "5", "9", "5"]


def test_scan_keeps_going_past_a_source_it_cannot_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store = _store([3, 4])
    ids = ["zz.broken", SID]
    assert c.scan(store, tmp_path, ids, TODAY, 1) == 1  # type: ignore[arg-type]
    assert "zz.broken: not scanned" in capsys.readouterr().err
    assert json.loads((tmp_path / f"{SID}.json").read_text())["parts"] == 2
    assert c.scan(store, tmp_path, [SID], TODAY, 1) == 0  # type: ignore[arg-type]
    assert c.main(["--out", str(tmp_path), "report", "--to", str(tmp_path / "r.md")]) == 0
