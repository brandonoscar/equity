"""Owner-only file access, the export action log, and retention that waits for the owner."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
import pytest

from equity import security
from equity.suppression import Suppression, export_csv

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
posix = pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")


@posix
def test_check_and_fix_permissions(tmp_path: Path) -> None:
    root = tmp_path / "derived"
    (root / "ny").mkdir(parents=True)
    f = root / "ny" / "matches.parquet"
    f.write_bytes(b"x")
    root.chmod(0o755)
    (root / "ny").chmod(0o750)
    f.chmod(0o644)
    assert set(security.check([root])) == {str(root), str(root / "ny"), str(f)}
    assert security.fix([root]) == 3
    assert security.check([root]) == []
    assert oct(f.stat().st_mode & 0o777) == "0o600"
    assert oct(root.stat().st_mode & 0o777) == "0o700"
    assert security.check([tmp_path / "missing"]) == []


def test_every_export_is_logged_without_names(tmp_path: Path) -> None:
    log = security.ACTION_LOG  # redirected to a temporary file by conftest
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM (VALUES ('JANE DOE'), ('EDGAR POE')) "
                "t(debtor_name)")  # fmt: skip
    sup = Suppression({"protected_person": ("Jane Doe",), "do_not_contact": (),
                       "deletion_request": ()})  # fmt: skip
    export_csv(con, "SELECT * FROM t", tmp_path / "a.csv", sup, purpose="weekly_review")
    rec = json.loads(log.read_text().splitlines()[-1])
    assert rec["rows"] == 1 and rec["suppressed"] == 1 and rec["suppression_checked"]
    assert rec["purpose"] == "weekly_review" and rec["kind"] == "csv_export"
    assert rec["file"].endswith("a.csv") and "DOE" not in log.read_text()
    if os.name == "posix":
        assert log.stat().st_mode & 0o077 == 0


def test_retention_refuses_under_null_rules(tmp_path: Path) -> None:
    derived, log = tmp_path / "derived", tmp_path / "actions.jsonl"
    (derived / "ny").mkdir(parents=True)
    old = derived / "ny" / "review_queue.csv"
    old.write_text("x")
    os.utime(old, ((NOW - timedelta(days=40)).timestamp(),) * 2)
    new = derived / "ny" / "changes.csv"
    new.write_text("y")
    os.utime(new, (NOW.timestamp(),) * 2)
    keep = derived / "ny" / "matches.parquet"
    keep.write_text("z")
    os.utime(keep, ((NOW - timedelta(days=400)).timestamp(),) * 2)
    for days in (100, 1):
        security.log_action("csv_export", new, 1, 0, True, "t", log, NOW - timedelta(days=days))
    undecided = {"exports_days": None, "action_log_days": None}
    assert security.prune(NOW, undecided, derived, log) == {
        "exports": "kept: exports_days is null",
        "action_log": "kept: action_log_days is null",
    }
    assert old.exists() and len(log.read_text().splitlines()) == 2
    got = security.prune(NOW, {"exports_days": 30, "action_log_days": 30}, derived, log)
    assert got == {"exports": 1, "action_log": 1}
    assert not old.exists() and new.exists() and keep.exists()  # parquet is not an export


def test_shipped_retention_is_undecided(tmp_path: Path) -> None:
    assert security.retention() == {"exports_days": None, "action_log_days": None}
    (tmp_path / "retention.yaml").write_text("exports_days: 0\n")
    with pytest.raises(ValueError, match="exports_days"):
        security.retention(tmp_path)
