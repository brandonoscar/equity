"""Vermont probate calendars: estate hearings parsed from the page, roles mapped, rows built."""

from __future__ import annotations

from datetime import UTC, date, datetime

from equity.adapters.base import Fetched
from equity.adapters.rows import canonical_json
from equity.adapters.vt_probate_calendars import (
    VermontProbateCalendars,
    case_role,
    parse_calendar,
)

TD = "<td style = 'padding:0px; font-size: 12px;'>"
PAGE = (
    "<title>Addison Probate Division Calendar</title><th>As of  12/9/2026 3:31:11 AM</th>"
    "<b style='font-size: 15px;'> Cases Heard by TESTOWNER JUDGE</b><table>"
    f"<tr>{TD}12/10/2026 <br>9:00 AM <br>Courtroom 3</td>{TD}Guardianship - Involuntary Adult"
    f" Case<br>15946-10-13 Anpr&#160;&#160;&#160;Probate <br>Motion Hearing</td>"
    f"{TD}Respondent - Respondent&#160;     </td></tr>"
    f"<tr>{TD}<br>12/10/2026 <br>10:45 AM <br>Courtroom 1</td>{TD}<br>Estate of: TESTOWNER A1"
    f"<br>24-PR-02946&#160;&#160;&#160;&#160;&#160;&#160;Probate <br>Status Conference</td>"
    f"{TD}<br>Co-Administrator - TESTOWNER B2 &#160; ( TESTOWNER C3 ) <br>Creditor - "
    f"TESTOWNER D4 LTD&#160;      <br>Co-Counsel - TESTOWNER E5 <br>Petitioner - TESTOWNER F6"
    f"</td></tr>"
    f"<tr>{TD}<br>01/07/2027 <br>1:00 PM <br>Courtroom 1</td>{TD}<br>Estate of: TESTOWNER A1"
    f"<br>24-PR-02946&#160;&#160;&#160;&#160;&#160;&#160;Probate <br>Show Cause Hearing</td>"
    f"{TD}<br>Co-Administrator - TESTOWNER B2</td></tr></table>"
)


def test_parse_keeps_estates_only_with_parties_and_roles() -> None:
    d = parse_calendar(PAGE)
    assert d["court"] == "Addison Probate Division"
    assert d["as_of"] == "12/9/2026 3:31:11 AM"
    assert [h["docket"] for h in d["hearings"]] == ["24-PR-02946", "24-PR-02946"]
    h = d["hearings"][0]
    assert (h["decedent"], h["hearing_date"], h["hearing_time"], h["place"], h["judge"],
            h["proceeding"]) == ("TESTOWNER A1", "12/10/2026", "10:45 AM", "Courtroom 1",
                                 "TESTOWNER JUDGE", "Status Conference")  # fmt: skip
    assert h["parties"][0] == {"role": "Co-Administrator", "name": "TESTOWNER B2",
                               "attorney": "TESTOWNER C3"}  # fmt: skip
    assert [p["role"] for p in h["parties"]] == [
        "Co-Administrator", "Creditor", "Co-Counsel", "Petitioner"]  # fmt: skip


def test_case_roles() -> None:
    assert case_role("Executor") == case_role("Petitioner/Administrator") == "trustee"
    assert case_role("Creditor") == "creditor"
    assert case_role("Petitioner") == case_role("Beneficiary") == case_role("Guardian") == "other"
    assert case_role("Co-Counsel") is None and case_role("Interpreter") is None


def test_rows_one_case_per_docket_decedent_distinct_from_fiduciary_and_creditor() -> None:
    body = {"url": "u", "unit": "anp", **parse_calendar(PAGE)}
    f = Fetched(VermontProbateCalendars.source_id, "u", datetime(2026, 12, 9, tzinfo=UTC), 200,
                canonical_json(body), "application/json")  # fmt: skip
    rows = list(VermontProbateCalendars().normalize(f))
    cases = [r.row for r in rows if r.table == "court_case"]
    assert [(c["case_uid"], c["case_type"], c["jurisdiction"]) for c in cases] == [
        ("vt.addison.probate:24-PR-02946", "Estate", "50001")]  # fmt: skip
    names = {r.row["party_id"]: r.row["raw_name"] for r in rows if r.table == "party"}
    roles = sorted((r.row["role"], names[r.row["party_id"]]) for r in rows
                   if r.table == "case_party")  # fmt: skip
    assert roles == [("creditor", "TESTOWNER D4 LTD"), ("debtor", "TESTOWNER A1"),
                     ("other", "TESTOWNER F6"), ("trustee", "TESTOWNER B2")]  # fmt: skip
    entries = [(r.row["entry_date"], r.row["text"]) for r in rows if r.table == "docket_entry"]
    assert entries == [
        (date(2026, 12, 10), "Hearing set: Status Conference, 10:45 AM, Courtroom 1"),
        (date(2027, 1, 7), "Hearing set: Show Cause Hearing, 1:00 PM, Courtroom 1")]  # fmt: skip
