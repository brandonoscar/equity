"""Wayne County (PA) Legal Journal: the judgment docket and civil actions. Offline: made-up lines,
and a fixture that is one live issue with pseudonymized names."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import PoliteClient
from equity.adapters.pa import wayne_journal as wj
from equity.adapters.pa.legal_journal import SITE
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.matching.resolve import STATES, debt_kinds

SID = "pa.wayne.civil_judgments"
AT = datetime(2026, 12, 23, 12, tzinfo=UTC)
CFG = wj.load_config()
D = "\u2014"
OLD = [
    (150.0, "JUDGMENTS"),
    (45.0, "NUMBER LITIGANT DATE/TIME DESCRIPTION AMOUNT"),
    (45.0, "2019-20001 DOE JANE A 4/02/2019 9:05 JP TRANSCRIPT 1,234.56"),
    (45.0, "2019-20001 DOE JOHN 4/02/2019 9:05 JP TRANSCRIPT 1,234.56"),
    (84.0, "A/K/A JACK DOE"),
    (45.0, "2019-20002 ROE RICHARD 4/02/2019 MuNiCiPAL LiEN 300.00"),
    (45.0, f"2009-20777 POE EDGAR 4/03/2019 SATISFACTION {D}"),
    (45.0, "2019-20003 ROE ANN 4/x3/2019 JUDGMENT 50.00"),
    (45.0, "2019-20004 ROE ANN 4/03/2019 SOMETHING NEW 50.00"),
    (45.0, "CIVIL ACTIONS FILED"),
    (45.0, f"REALPROPERTY{D} MORTGAGE FORECLOSURE RESIDENTIAL"),
    (45.0, "CASE NO. INDExED PArTY TYPE DATE AmOuNT"),
    (45.0, f"2019-00010 ACME BANK N A PLAINTIFF 4/01/2019 {D}"),
    (45.0, f"2019-00010 SMITH ANN DEFENDANT 4/01/2019 {D}"),
    (45.0, "MORTGAGES"),
    (45.0, "2019-00099 NOT READ PLAINTIFF 4/01/2019"),
]
NEW = [
    (45.0, "NUMBER LITIGANT DATE DESCRIPTION AMOUNT"),
    (45.0, "2019-00010 SMITH ANN 7/0l/2019 DEFAULT JUDGMENT 90,000.00 2"),
    (45.0, "2019-20001 DOE JANE A 8/01/2019 WRIT OF EXECUTION 1,234.56"),
    (45.0, f"2019-20001 DOE JANE A 9/01/2020 SATISFACTION {D}"),
    (45.0, f"2019-20002 ROE RICHARD 9/01/2020 SATISFACTION {D}"),
    (45.0, f"2020-00011 ACME LLC PLAINTIFF 9/02/2020 {D}"),
]


def _body(*issues: list[tuple[float, str]]) -> dict[str, Any]:
    read = [wj.read_issue(lines, CFG) for lines in issues]
    return {"issues": [{"issue": f"i{n}", "pdf": "x", **b} for n, b in enumerate(read)]}


def _adapter(pages: Mapping[str, bytes] | None = None) -> wj.WayneJournal:
    def answer(url: str, headers: Any, timeout: float) -> tuple[int, bytes, str]:
        if url.endswith("/robots.txt"):
            return 404, b"", "text/plain"
        return 200, (pages or {})[url], "text/html"

    return wj.WayneJournal(client=PoliteClient(transport=answer, min_interval_s=0, now=lambda: AT))


def _normalize(body: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    fetched = Fetched(SID, "https://x.test/", AT, 200, canonical_json(body), "application/json")
    out: dict[str, list[dict[str, Any]]] = {}
    for r in _adapter().normalize(fetched):
        out.setdefault(r.table, []).append(dict(r.row))
    return out


def test_both_tables_are_read_and_a_damaged_date_is_counted() -> None:
    old = wj.read_issue(OLD, CFG)
    assert (len(old["judgments"]), len(old["actions"]), old["unread"]) == (5, 2, 1)
    assert old["judgments"][1]["name"] == "DOE JOHN A/K/A JACK DOE"
    assert old["actions"][0] == {
        "number": "2019-00010", "name": "ACME BANK N A", "day": "2019-04-01", "role": "PLAINTIFF",
        "nature": f"REAL PROPERTY {D} MORTGAGE FORECLOSURE RESIDENTIAL"}  # fmt: skip
    new = wj.read_issue(NEW, CFG)
    # An l for a 1 is read, a stray mark after the amount dropped, and a row with a party's side
    # is a civil action whatever heading it stands under.
    assert new["judgments"][0]["day"] == "2019-07-01"
    assert new["judgments"][0]["amount"] == "90000.00"
    assert [a["number"] for a in new["actions"]] == ["2020-00011"]


def test_a_satisfaction_in_a_later_issue_closes_its_judgment() -> None:
    rows = _normalize(_body(OLD, NEW))
    judgments = {j["judgment_uid"]: j for j in rows["judgment"]}
    assert set(judgments) == {
        "pa.wayne:2019-20001:J1", "pa.wayne:2019-20002:J1", "pa.wayne:2019-00010:J1"}  # fmt: skip
    assert judgments["pa.wayne:2019-20001:J1"]["principal"] == Decimal("1234.56")
    assert judgments["pa.wayne:2019-20002:J1"]["judgment_type"] == "other"
    events = {(e["judgment_uid"], e["event"], e["event_date"]) for e in rows["judgment_event"]}
    # Jane's own satisfaction does not close the judgment John owes too; the 2009 judgment is not
    # in the archive, so its satisfaction is a docket entry only.
    assert events == {
        ("pa.wayne:2019-20001:J1", "execution_issued", date(2019, 8, 1)),
        ("pa.wayne:2019-20002:J1", "satisfied", date(2020, 9, 1))}  # fmt: skip
    issues = sorted(i["issue_code"] for i in rows["data_issue"])
    assert issues == ["case_category_unmapped", "judgment_satisfied_for_some", "row_unreadable"]
    entries = {(e["case_uid"], e["text"]) for e in rows["docket_entry"]}
    assert ("pa.wayne:2009-20777", "SATISFACTION") in entries


def test_a_default_judgment_takes_its_creditor_from_the_civil_action() -> None:
    rows = _normalize(_body(OLD, NEW))
    party = {p["party_id"]: p["raw_name"] for p in rows["party"]}
    assert [(h["claim_uid"], party[h["holder_party_id"]]) for h in rows["claim_holder"]] == [
        ("pa.wayne:2019-00010:J1", "ACME BANK N A")]  # fmt: skip
    sides = {(p["role"], party[p["party_id"]]) for p in rows["case_party"]
             if p["case_uid"] == "pa.wayne:2019-00010"}  # fmt: skip
    assert sides == {
        ("plaintiff", "ACME BANK N A"), ("defendant", "SMITH ANN"),
        ("debtor", "SMITH ANN")}  # fmt: skip


@pytest.mark.parametrize(("kind", "event", "judgment"), [
    ("SATiSFACTiOn", "satisfied", False), ("LSATISFACTION", "satisfied", False),
    ("GARNISHEE/SATISFIED", "", False), ("PARTIAL RELEASE", "", False),
    ("WAIVER OF LIENS", "", False), ("JUDGMENT NON PROS", "", False),
    ("VACATE JUDGMENT", "vacated", False), ("DEFAULT JDMT OPENED", "", False),
    ("WRIT EXEC/GARNISHEE", "", False), ("WRIT OF EXECUTION", "execution_issued", False),
    ("WRIT OF SCIRE FACIAS", "", False), ("JUDGMENT IN EJECTMT", "", False),
    ("JUDG/NASSAU CTY NY", "", True), ("CONFESSION OF JDGMT", "", True), ("JUDGMENT", "", True),
    ("FEDERAL TAX LIEN", "", True), ("MUNCIPAL LIEN", "", True), ("ESTATE CLAIM", "", False),
])  # fmt: skip
def test_what_a_description_is(kind: str, event: str, judgment: bool) -> None:
    e = CFG.entry(kind)
    assert e is not None
    assert (e.event, not e.event and not e.ignore) == (event, judgment)


def test_a_judgment_in_rem_or_without_an_amount_makes_no_debtor() -> None:
    lines = [NEW[0], (45.0, "2020-00001 DOE JANE 7/01/2020 DEFAULT JUDG IN REM 9,000.00"),
             (45.0, f"2020-00002 DOE JANE 7/01/2020 JUDGMENT {D}")]  # fmt: skip
    rows = _normalize(_body(lines))
    assert {j["judgment_type"] for j in rows["judgment"]} == {"other"}
    assert {p["role"] for p in rows["case_party"]} == {"defendant"}


def test_fetch_reads_every_issue_and_refuses_a_garbled_one(monkeypatch: pytest.MonkeyPatch) -> None:
    base = f"{SITE}/legal-ads/wayne-county"
    slugs = ["W-Vol.-16-No.-50", "W-Vol.-16-No.-49"]
    pages = {base: "".join(f'<a href="{base}/{s}">' for s in slugs).encode(),
             f"{base}/page/2": b""}  # fmt: skip
    for s in slugs:
        pages[f"{base}/{s}"] = f'<object data="{SITE}/x/../journals/pdf/{s}.pdf#a">'.encode()
        pages[f"{SITE}/journals/pdf/{s}.pdf"] = b"%PDF"
    monkeypatch.setattr(wj, "issue_lines", lambda pdf: NEW)
    adapter = _adapter(pages)
    assert list(adapter.partitions()) == [{"issues": "all"}]
    fetched = adapter.fetch(FetchRequest({"issues": "all"}))
    assert len(wj.json.loads(fetched.content)["issues"]) == 2
    pages[f"{base}/{slugs[1]}"] = b'<object data="/x/../journals/pdf/#a">'
    monkeypatch.setattr(wj.WayneJournal, "issues", lambda self: iter([slugs[0]] * 5 + slugs[1:]))
    fetched = adapter.fetch(FetchRequest({"issues": "all"}))
    logged = [r.row["issue_code"] for r in adapter.normalize(fetched) if r.table == "data_issue"]
    assert "issue_not_posted" in logged
    bad = [NEW[0], *[(45.0, "2020-00001 DOE JANE 7/01")] * 3]
    monkeypatch.setattr(wj, "issue_lines", lambda pdf: bad)
    with pytest.raises(ValueError, match="3 rows unread"):
        adapter.fetch(FetchRequest({"issues": "all"}))


def test_registered_and_matched() -> None:
    assert by_source_id(SID) is wj.WayneJournal
    assert debt_kinds()[SID] == "court_judgment"
    assert SID in STATES["PA"]["courts"]
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "adapters" / SID
    assert any(fixture.iterdir())
