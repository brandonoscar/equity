"""One file of a many-file list that comes back empty does not replace what it said. Offline."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from equity import refresh
from equity.adapters.liens import LienConfigError
from equity.adapters.registry import by_source_id
from equity.lake_sync import UNACCEPTED

NOW = datetime(2026, 12, 28, tzinfo=UTC)
LISTING = refresh.Rule(("*",), (), timedelta(hours=24), "listing", "instrument")
REBUILD = refresh.Rule(("*",), (), timedelta(hours=168), "rebuild")
OLD = {"2024": 9, "2025": 134, "2026": 28}


def build(src: Path, files: dict[str, int], key: str = "file") -> None:
    (src / "_parts").mkdir(parents=True, exist_ok=True)
    (src / "instrument").mkdir(exist_ok=True)
    (src / "_plan.json").write_text(json.dumps([{key: f} for f in files]))
    for i, n in enumerate(files.values()):
        got = {"fetch_log": 1, **({"instrument": n} if n else {})}
        (src / "_parts" / f"{i:05d}.json").write_text(json.dumps({"counts": got}))
        duckdb.sql(f"COPY (SELECT 'x' AS instrument_uid FROM range({n})) TO "
                   f"'{src}/instrument/{i:05d}.parquet' (FORMAT PARQUET)")  # fmt: skip
    total = {"fetch_log": len(files), "instrument": sum(files.values())}
    (src / "_counts.json").write_text(json.dumps(total))


def rebuilt(
    tmp_path: Path, new: dict[str, int], rule: refresh.Rule = LISTING, key: str = "file"
) -> Path:
    """A source whose good build (OLD) was just rebuilt as `new`, not yet accepted."""
    src = tmp_path / "zz.src"
    build(src, OLD, key)
    before = {"at": None, "counts": json.loads((src / "_counts.json").read_text()),
              "filled": None, "files": refresh.file_rows(src)}  # fmt: skip
    (src / refresh.BEFORE).write_text(json.dumps(before))
    (src / UNACCEPTED).write_text(rule.mode)
    build(src, new, key)
    return src


@pytest.mark.parametrize("rule", [LISTING, REBUILD])
def test_a_file_that_comes_back_empty_is_refused(tmp_path: Path, rule: refresh.Rule) -> None:
    src = rebuilt(tmp_path, {**OLD, "2026": 0}, rule)
    assert refresh.finish("zz.src", tmp_path, NOW, rule) is None
    rec = refresh.failed_try(src)
    assert rec is not None
    assert (rec["reason"], rec["detail"]) == ("file emptied", '{"file": "2026"}: 28 -> 0 rows')


@pytest.mark.parametrize(("new", "key"), [
    ({**OLD, "2026": 1}, "file"),                 # fewer rows, but not none
    ({"2024": 9, "2025": 134, "2027": 0}, "file"),  # another file, empty from the start
    ({**OLD, "2026": 0}, "site"),                 # a site's current list can truly be empty
])  # fmt: skip
def test_what_is_still_accepted(tmp_path: Path, new: dict[str, int], key: str) -> None:
    rebuilt(tmp_path, new, key=key)
    assert refresh.finish("zz.src", tmp_path, NOW, LISTING) is not None


def test_a_file_that_had_a_few_rows_may_empty(tmp_path: Path) -> None:
    few = {'{"file": "a"}': {"instrument": refresh.FILE_ROWS - 1}}
    none: dict[str, dict[str, int]] = {'{"file": "a"}': {}}
    assert refresh.emptied("zz.src", LISTING, few, none) is None


def test_the_owner_can_accept_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(refresh, "may_shrink", lambda sid: True)
    rebuilt(tmp_path, {**OLD, "2026": 0})
    assert refresh.finish("zz.src", tmp_path, NOW, LISTING) is not None


@pytest.mark.parametrize("copied", [False, True])
def test_it_is_believed_later_only_if_a_dated_copy_exists(tmp_path: Path, copied: bool) -> None:
    src = rebuilt(tmp_path, {**OLD, "2026": 0})
    if copied:
        copy = src / refresh.SNAPSHOTS / "2026-12-20" / "instrument.parquet"
        refresh.snapshot_table(src, "instrument", copy)
    got = [refresh.finish("zz.src", tmp_path, NOW + timedelta(days=d), LISTING) is not None
           for d in (0, 1, 2)]  # fmt: skip
    assert got == [False, False, copied]


@pytest.mark.parametrize("body", [b"", b"<html><body>Please wait</body></html>"])
def test_a_download_that_is_not_a_pdf_is_an_error_not_an_empty_list(body: bytes) -> None:
    adapter = by_source_id("in.county_sites.tax_sale_ads")()
    with pytest.raises(LienConfigError, match="not a PDF"):
        adapter._file_rows(body, "Ohio")  # type: ignore[attr-defined]
