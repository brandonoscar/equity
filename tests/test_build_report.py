"""equity.build_report: a failed build's public line names our code, never a record."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity import build_report as br
from equity.adapters.lien_no_parcel import amendment_refs


def _raised(call) -> BaseException:  # type: ignore[no-untyped-def]
    with pytest.raises(Exception) as caught:  # noqa: PT011
        call()
    return caught.value


def test_the_line_of_our_code_and_the_cause() -> None:
    def broken() -> None:
        try:
            list(amendment_refs(None, "u", ["TESTOWNER ANN"], "assigns"))  # type: ignore[arg-type]
        except AttributeError as e:
            raise RuntimeError("HTTP 500 for TESTOWNER ANN") from e

    line = br.describe(_raised(broken))
    first, cause = line.split(" <- ")
    assert first == "RuntimeError HTTP 500"
    assert cause.startswith("AttributeError at adapters/lien_no_parcel.py:")
    assert "TESTOWNER" not in line


def test_a_database_check_names_its_table() -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE instrument_ref (a VARCHAR CHECK (a <> 'TESTOWNER ANN'))")
    line = br.describe(_raised(
        lambda: con.execute("INSERT INTO instrument_ref VALUES ('TESTOWNER ANN')")))  # fmt: skip
    assert line == "ConstraintException table instrument_ref"


def test_the_last_reason_of_a_log_is_read_back(tmp_path: Path) -> None:
    log = tmp_path / "x.log"
    assert "killed" in br.failure_in(log)
    log.write_text("TESTOWNER ANN\n")
    assert "killed" in br.failure_in(log) and "TESTOWNER" not in br.failure_in(log)
    log.write_text(f"{br.failure_line('one')}\nTESTOWNER ANN\n{br.failure_line('two')}\n")
    assert br.failure_in(log) == "two"


def test_parts_left_are_counted_by_cause() -> None:
    left = [{"part": f"{i:05d}", "error": "A" if i else "B"} for i in range(12)]
    said = br.left_summary(left)
    assert said.startswith("12 parts left (00000, 00001,") and said.endswith(": 11x A; 1x B")
    assert "00011" not in said
