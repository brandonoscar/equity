from __future__ import annotations

import csv
import io
import json
import urllib.error
import urllib.parse
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from equity import docket_pull as dp

REF = "us.fjc.idb.direct.civil_judgments:us.flmd:8:1302776:2013-10-28#2015-07-20"
API = "https://cl.test/api/rest/v4"


class Clock:
    def __init__(self) -> None:
        self.t = 1_000_000.0

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.t += s


def _budget(tmp_path: Path, clock: Clock, **kw: Any) -> dp.Budget:
    limits = {"per_minute": 4, "per_hour": 48, "per_day": 120} | kw
    return dp.Budget(ledger=tmp_path / "ledger.jsonl", now=clock.now, sleep=clock.sleep, **limits)


def test_parse_ref() -> None:
    t = dp.parse_ref(REF)
    assert t is not None
    assert (t.court, t.office, t.core, t.key) == ("flmd", "8", "1302776", "flmd_8_1302776")
    assert dp.parse_ref("fl.hillsborough.official_records:123") is None


def test_kinds_first_match_wins() -> None:
    cfg = dp.load()
    assert (
        dp.kind_of(["MOTION for Default Judgment against TESTOWNER LLC"], cfg)
        == "motion_for_judgment"
    )
    assert dp.kind_of(["DEFAULT JUDGMENT in favor of plaintiff"], cfg) == "judgment"
    assert dp.kind_of(["Clerk's Judgment"], cfg) == "judgment"
    assert dp.kind_of(["SATISFACTION of Judgment"], cfg) == "satisfaction"
    for paid in ("Acknowledgment of Satisfaction", "Judgment satisfied in full",
                 "NOTICE that the judgment has been fully satisfied"):  # fmt: skip
        assert dp.kind_of([paid], cfg) == "satisfaction", paid
    seal = ("ORDER granting 83 Letter Motion to Seal.    After review, the Court is satisfied "
            "that sealing the exhibits is proper")  # fmt: skip
    assert dp.kind_of([seal], cfg) != "satisfaction"
    assert dp.kind_of(["PARTIAL SATISFACTION of Judgment"], cfg) == "partial_satisfaction"
    ask = "MOTION for Entry of Satisfaction of Judgment by Defendant"
    assert dp.kind_of([ask], cfg) == "satisfaction_motion"
    draft = "Proposed Satisfaction of Judgment by TESTOWNER LLC"
    assert dp.kind_of([draft], cfg) == "satisfaction_motion"
    # A judgment's own interest clause is not a payoff.
    for until in ("until the judgment is satisfied", "until judgment is fully satisfied",
                  "until said judgment is satisfied"):  # fmt: skip
        text = f"JUDGMENT BY DEFAULT against TESTOWNER LLC, with interest {until}"
        assert dp.kind_of([text], cfg) == "judgment", until
    assert dp.kind_of(["Motion for post-judgment discovery"], cfg) == "post_judgment_discovery"
    assert dp.kind_of(["WRIT of Garnishment issued"], cfg) == "execution"
    assert dp.kind_of(["Notice of Assignment of Judgment"], cfg) == "assignment"
    settled = "Unopposed MOTION for Settlement (Preliminary Approval of Class Action Settlement)"
    assert dp.kind_of([settled], cfg, own=settled) == "class_settlement"
    final = "ORDER that the Motion for Final Approval of the Settlement Agreement is APPROVED"
    assert dp.kind_of([final], cfg, own=final) == "class_settlement"
    heading = "CLERK'S JUDGMENT re: 39 Order. Post-judgment interest at the statutory rate."
    assert dp.kind_of([heading], cfg, own=heading) == "judgment"
    motion = "MOTION for Default Judgment as to TESTOWNER LLC"
    assert dp.kind_of([motion, "Default Judgment"], cfg, own=motion) == "motion_for_judgment"
    assert dp.kind_of(["JUDGMENT DEBTOR examination"], cfg, own="JUDGMENT DEBTOR examination") == (
        "post_judgment_discovery"
    )
    for judge in (
        "Notice of Assignment to United States Judges (CV-18)",
        "Case assigned to Chief Judge A and Magistrate Judge B. Case Assignment Packet.",
        "A magistrate judge has been assigned as the presiding judge in this case",
        "Case Opening Initial Assignment Notice",
    ):
        assert dp.kind_of([judge], cfg) != "assignment", judge
    assert dp.kind_of(["Trial Brief"], cfg) is None


def test_budget_waits_out_the_minute(tmp_path: Path) -> None:
    clock = Clock()
    b = _budget(tmp_path, clock)
    for _ in range(5):
        b.take("u")
    assert clock.t >= 1_000_060.0  # the fifth request waited for the minute to roll
    assert b.used()["last_hour"] == 5


def test_budget_stops_at_the_hour_unless_waiting(tmp_path: Path) -> None:
    clock = Clock()
    b = _budget(tmp_path, clock, per_minute=100, per_hour=3)
    for _ in range(3):
        b.take("u")
    with pytest.raises(dp.BudgetSpent) as exc:
        b.take("u")
    assert exc.value.resume_at == pytest.approx(1_000_000.0 + 3600)
    b.wait = True
    b.take("u")
    assert clock.t >= 1_003_600.0


def test_budget_counts_the_day(tmp_path: Path) -> None:
    clock = Clock()
    b = _budget(tmp_path, clock, per_minute=100, per_hour=100, per_day=2)
    b.take("u")
    clock.t += 7200
    b.take("u")
    with pytest.raises(dp.BudgetSpent, match="day"):
        b.take("u")
    b.wait = True  # --wait sleeps out an hour, never a day
    with pytest.raises(dp.BudgetSpent, match="day"):
        b.take("u")


DOCKET = {
    "id": 77,
    "docket_number": "8:13-cv-02776",
    "federal_dn_office_code": "8",
    "absolute_url": "/docket/77/testcreditor-v-testowner/",
    "case_name": "Testcreditor Bank v. Testowner Development, Inc.",
    "case_name_full": "",
    "nature_of_suit": "190 Other contract actions",
    "date_filed": "2013-10-28",
    "date_terminated": "2015-07-20",
    "date_last_filing": "2019-05-15",
}
CRIMINAL = DOCKET | {"id": 78, "docket_number": "8:13-cr-02776"}


def _entry(
    n: int, date: str, text: str, plain: str = "", available: bool = False
) -> dict[str, Any]:
    doc = {"description": text, "document_number": n, "attachment_number": None}
    doc |= {"plain_text": plain, "is_available": available}
    return {"entry_number": n, "date_filed": date, "description": "", "recap_documents": [doc]}


ENTRIES = [
    _entry(47, "2015-04-27", "Pretrial statement"),
    _entry(70, "2015-07-20", "JUDGMENT", "judgment for $1,234,567.89 plus costs of $400", True),
    _entry(80, "2016-01-05", "WRIT of Garnishment"),
    _entry(90, "2019-05-15", "SATISFACTION of Judgment"),
]
PARTIES = [
    {
        "name": "Testcreditor Bank",
        "party_types": [{"name": "Plaintiff"}],
        "attorneys": [{"attorney": f"{API}/attorneys/5/"}],
    },
    {
        "name": "Testowner Development, Inc.",
        "party_types": [{"name": "Defendant"}],
        "attorneys": [],
    },
]
ATTORNEYS = [{"resource_uri": f"{API}/attorneys/5/", "name": "Testlawyer One", "contact_raw": "x"}]


class Fake:
    def __init__(self, fail_after: int | None = None) -> None:
        self.calls: list[str] = []
        self.fail_after = fail_after
        self.headers: list[dict[str, str]] = []

    def __call__(self, method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
        self.calls.append(url)
        self.headers.append(headers)
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            msg = Message()
            msg["Retry-After"] = "53"
            raise urllib.error.HTTPError(url, 429, "throttled", msg, io.BytesIO(b"{}"))
        path = urllib.parse.urlparse(url).path
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        if path.endswith("/dockets/"):
            body: dict[str, Any] = {"results": [DOCKET, CRIMINAL], "next": None}
        elif path.endswith("/parties/"):
            body = {"results": PARTIES, "next": None}
        elif path.endswith("/attorneys/"):
            body = {"results": ATTORNEYS, "next": None}
        elif q.get("page") == "2":
            body = {"results": ENTRIES[2:], "next": None}
        else:
            body = {"results": ENTRIES[:2], "next": url + "&page=2"}
        return json.dumps(body).encode()


def _client(tmp_path: Path, fake: Fake, **kw: Any) -> dp.Client:
    clock = Clock()
    b = _budget(tmp_path, clock, per_minute=100)
    return dp.Client(b, api=API, cache_dir=tmp_path / "cache", transport=fake, token="t", **kw)  # noqa: S106


def test_pull_lists_events_amounts_and_attorneys(tmp_path: Path) -> None:
    fake = Fake()
    client = _client(tmp_path, fake)
    target = dp.parse_ref(REF)
    assert target is not None
    report = dp.pull(client, [target], tmp_path / "out", log=lambda _: None)
    assert report == {"pulled": 1, "found": 1, "requests": 5, "left": []}
    assert fake.headers[0]["Authorization"] == "Token t"
    facts = json.loads((tmp_path / "out" / "dockets" / "flmd_8_1302776.json").read_text())
    assert facts["cl_docket_id"] == 77  # the civil docket, not the criminal one
    assert facts["entries_held"] == 4 and facts["entry_numbers_held"] == "47-90"
    assert [e["kind"] for e in facts["events"]] == ["judgment", "execution", "satisfaction"]
    assert [a["amount"] for a in facts["amounts_stated"]] == ["$1,234,567.89", "$400"]
    assert facts["amounts_stated"][0]["where"] == "entry 70 document 70 text"
    with (tmp_path / "out" / "docket_facts.csv").open(encoding="utf-8") as fh:
        row = next(csv.DictReader(fh))
    assert row["satisfaction"] == "#90 2019-05-15"
    assert row["assignment"] == "none held"
    assert row["plaintiff_attorneys"] == "Testlawyer One"


def test_second_run_reads_the_cache(tmp_path: Path) -> None:
    target = dp.parse_ref(REF)
    assert target is not None
    dp.pull(_client(tmp_path, Fake()), [target], tmp_path / "out", log=lambda _: None)
    fake = Fake()
    report = dp.pull(_client(tmp_path, fake), [target], tmp_path / "out", log=lambda _: None)
    assert fake.calls == [] and report["requests"] == 0
    fresh = _client(tmp_path, fake, refresh=frozenset({target.key}))
    dp.pull(fresh, [target], tmp_path / "out", log=lambda _: None)
    assert len(fake.calls) == 5


def test_throttle_stops_and_lists_what_is_left(tmp_path: Path) -> None:
    target = dp.parse_ref(REF)
    other = dp.parse_ref(REF.replace("1302776", "1301419"))
    assert target is not None and other is not None
    report = dp.pull(
        _client(tmp_path, Fake(fail_after=2)), [target, other], tmp_path / "out", log=lambda _: None
    )
    assert report["pulled"] == 0 and report["left"] == [target.ref, other.ref]
    assert "resume_at" in report


def test_not_found(tmp_path: Path) -> None:
    class Empty(Fake):
        def __call__(self, method: str, url: str, data: Any, headers: dict[str, str]) -> bytes:
            self.calls.append(url)
            return b'{"results": [], "next": null}'

    target = dp.parse_ref(REF)
    assert target is not None
    facts = dp.pull_one(_client(tmp_path, Empty()), target, dp.load())
    assert facts["status"] == "not_found"
    assert dp.summary_row(facts)["satisfaction"] == ""


def test_targets_from_intake(tmp_path: Path) -> None:
    path = tmp_path / "intake.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["Record ID", "Debtor name"])
        w.writerow([REF, "TESTOWNER A"])
        w.writerow([REF, "TESTOWNER A"])
        w.writerow(["fl.hillsborough.official_records:9", "TESTOWNER B"])
    assert [t.key for t in dp.targets_from_intake(path)] == ["flmd_8_1302776"]
