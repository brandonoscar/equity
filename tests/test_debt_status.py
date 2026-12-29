"""One status per debt with its exact reason (equity.debt_status, config/debt_status.yaml)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import debt_status
from equity.adapters.base import FetchRequest
from equity.adapters.liens import LienConfigError, lien_adapter_for, load_lien_config

ROOT = Path(__file__).parents[1]
FIX = ROOT / "tests/fixtures/adapters"
OATH = "ny.nyc.oath.judgments"
UTAH = "ut.courts.tax_liens"


def _client(body: bytes) -> Any:
    from collections.abc import Mapping

    from equity.adapters.http import PoliteClient

    def transport(url: str, headers: Mapping[str, str], timeout: float) -> tuple[int, bytes, str]:
        return (404, b"", "") if url.endswith("robots.txt") else (200, body, "")

    return PoliteClient(transport=transport, min_interval_s=0, sleep=lambda _s: None)


def _oath_marks(rows: list[dict[str, Any]]) -> dict[str, str]:
    cls = lien_adapter_for(load_lien_config(ROOT / "config/liens" / f"{OATH}.yaml"))
    a = cls(_client(json.dumps(rows).encode()))
    f = a.fetch(FetchRequest({"from": "2026-10-01", "to": "2026-11-01"}))
    return {r.row["instrument_number"]: r.row["doc_type_raw"] for r in a.normalize(f)
            if r.table == "instrument"}  # fmt: skip


def test_oath_saved_sample_paid_in_full_is_paid() -> None:
    """The saved sample: 'PAID IN FULL' with no balance is paid even where compliance_status is
    not 'All Terms Met' (ticket 000608846R prints 'Compliance Due': an order to comply with,
    not money). Before this change only 'All Terms Met' marked a judgment paid, so that one
    read as open; 2,525,484 judgments print 'PAID IN FULL', 1,618,364 'All Terms Met'."""
    rows = json.loads((FIX / OATH / "from-2026-10-01_limit-25_to-2026-11-01.json").read_text())
    marks = _oath_marks(rows["rows"])
    paid = {k for k, v in marks.items() if v.endswith(" (satisfied)")}
    assert paid == {"000608439J", "000608846R"}
    assert all(v == "OATH docketed judgment" for k, v in marks.items() if k not in paid)


def _oath(ticket: str, balance: str | None, **fields: str) -> dict[str, Any]:
    return {"ticket_number": ticket, "date_judgment_docketed": "2026-10-15T00:00:00.000",
            "balance_due": balance, "respondent_last_name": "TESTOWNER LLC",
            "issuing_agency": "DEPT OF SANITATION", **fields}  # fmt: skip


def test_oath_dismissed_and_written_off_are_not_paid() -> None:
    marks = _oath_marks([
        _oath("1", "0", hearing_status="HEARING COMPLETED", hearing_result="DISMISSED"),
        _oath("2", "0", hearing_status="WRITTEN OFF", hearing_result="DEFAULTED"),
        _oath("3", "0", hearing_status="WRITTEN OFF", compliance_status="All Terms Met"),
        _oath("4", "120.00", hearing_status="PAID IN FULL", compliance_status="Penalty Due"),
        _oath("5", None, hearing_status="DOCKETED", compliance_status="Penalty Due"),
    ])  # fmt: skip
    assert marks == {
        "1": "OATH docketed judgment (dismissed)",
        "2": "OATH docketed judgment (written off)",
        "3": "OATH docketed judgment (satisfied)",  # paid wins over written off
        "4": "OATH docketed judgment",  # 'PAID IN FULL' beside a balance due stays open
        "5": "OATH docketed judgment",
    }


def test_an_unknown_printed_word_stops_the_load() -> None:
    with pytest.raises(debt_status.UnknownStatusWord, match="'SETTLED ELSEWHERE'"):
        _oath_marks([_oath("1", "0", hearing_status="SETTLED ELSEWHERE")])
    with pytest.raises(debt_status.UnknownStatusWord, match="status is blank"):
        debt_status.status_of(UTAH, [{"status": " "}], None)


def test_utah_status_letters() -> None:
    rows = json.loads((FIX / UTAH / "limit-2.json").read_text())["rows"]
    assert {debt_status.status_of(UTAH, [r], None).status for r in rows} == {"open"}  # all F
    got = debt_status.status_of(UTAH, [{"status": "F"}, {"status": "V"}], Decimal("10"))
    assert (got.status, got.reason) == ("released", "status=V")


def test_every_oath_word_counted_in_the_index_is_listed() -> None:
    """The printed words of the index of 2026-12-06 (counts in the config's comments)."""
    seen = {
        "hearing_status": ["PAID IN FULL", "DOCKETED", "DEFAULTED", "HEARING COMPLETED",
                           "WRITTEN OFF", "APPEAL DECIS RENDERD", "RESCHEDULED", "NEW ISSUANCE",
                           "STAY REQUESTED", "ACCEPTED FOR APPEAL", "ASSIGNED TO APPEALS",
                           "PERFECTION REQUIRED", "ASSIGNED", "STAYED", "STAY DENIED",
                           "STIP NEEDS REVIEW"],
        "hearing_result": ["DEFAULTED", "IN VIOLATION", "DEFAULT", "SETTL IN-VIO", "STIPULATED",
                           "DISMISSED", "WRITTEN OFF", "ADMIT IN-VIO", "POP IN-VIOL",
                           "ADJOURNED", "NONE", "COSRV INVIO", "POP/IN-VIOL"],
        "compliance_status": ["All Terms Met", "Penalty Due", "Both Due", "Compliance Due"],
    }  # fmt: skip
    for field, words in seen.items():
        for word in words:
            debt_status.status_of(OATH, [{field: word}], None)  # raises if not listed


def _config(tmp_path: Path, **flags: bool) -> Path:
    data = yaml.safe_load(debt_status.CONFIG.read_text())
    data.update(flags)
    path = tmp_path / "debt_status.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_sql_macros_keep_todays_behaviour_by_default(tmp_path: Path) -> None:
    """debt_closed() closes what "LIKE '%(satisfied)'" closed, plus vacated and released;
    dismissed and written off stay open until the owner's setting says otherwise."""
    marks = ["X", "X (satisfied)", "X (vacated)", "X (released)", "X (dismissed)",
             "X (written off)", None]  # fmt: skip
    con = duckdb.connect()
    debt_status.install(con)
    q = "SELECT debt_status(r), debt_closed(r) FROM unnest(?::VARCHAR[]) t(r)"
    assert con.execute(q, [marks]).fetchall() == [
        ("open", False), ("paid", True), ("vacated", True), ("released", True),
        ("dismissed", False), ("written_off", False), ("open", False)]  # fmt: skip
    debt_status.install(con, _config(tmp_path, dismissed_is_closed=True,
                                     written_off_is_closed=True))  # fmt: skip
    assert [r[1] for r in con.execute(q, [marks]).fetchall()] == [
        False, True, True, True, True, True, False]  # fmt: skip


def test_printed_status_macro() -> None:
    con = duckdb.connect()
    debt_status.install(con)
    got = con.execute("""SELECT printed_status('ca.dir.labor_judgments', 'court_case', 'status',
                                               w) FROM unnest(?::VARCHAR[]) t(w)""",
                      [["Closed - Satisfied", " closed -  SATISFIED ", "Closed-Claimant Judgment",
                        None, "Closed - Paid Elsewhere"]]).fetchall()  # fmt: skip
    assert [r[0] for r in got] == ["paid", "paid", "open", "open", None]


def test_config_errors(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "dismissed_is_closed": False,
                "written_off_is_closed": False,
                "sources": {"x": {"fields": [{"field": "s", "words": {"A": "gone"}}]}},
            }
        )
    )
    with pytest.raises(debt_status.DebtStatusError, match="unknown statuses"):
        debt_status.load(bad)
    lien = yaml.safe_load((ROOT / "config/liens" / f"{OATH}.yaml").read_text())
    lien["satisfied_flag"] = "compliance_status"
    path = tmp_path / f"{OATH}.yaml"
    path.write_text(yaml.safe_dump(lien))
    with pytest.raises(LienConfigError, match="drop satisfied_flag"):
        load_lien_config(path)
    lien.pop("satisfied_flag")
    lien["select"] = [f for f in lien["select"] if f != "hearing_result"]
    path.write_text(yaml.safe_dump(lien))
    with pytest.raises(LienConfigError, match="hearing_result"):
        load_lien_config(path)
