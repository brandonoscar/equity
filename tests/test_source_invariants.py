"""Checks swept over every registered source, so a new adapter is covered the day it is added.

Each one is a loss that reached the data without failing anything:

- a date range that skips days, or a search sent with a fixed UTC offset (Newton and Dougherty
  GA lost every 31 December: a summer offset ended winter searches an hour early, and the site's
  own total was short by the same documents, so comparing counts could not show it);
- two documents under one id (Westchester NY: a tax lien and its release share a liber and page);
- a day stored short of the source's own total, or filled with another day's documents
  (Chester PA: later result pages came from the session's first search).
"""

from __future__ import annotations

import ast
import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlsplit

import pytest

import equity
from equity.adapters import tyler_eagleweb
from equity.adapters.base import Adapter, Fetched, FetchRequest
from equity.adapters.day_index import DayIndexAdapter
from equity.adapters.registry import REGISTRY
from equity.adapters.tyler_eagleweb import TylerEagleWeb, all_tyler_eagleweb_adapters
from equity.adapters.tyler_selfservice import SessionTransport, TylerClient

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "adapters"
SRC = Path(equity.__file__).parent
ONE_DAY = timedelta(days=1)

# --- date ranges and time zones ----------------------------------------------------------------

# 3 a.m. UTC on New Year's Day: still 31 December in every county.
NEW_YEAR = datetime(2027, 1, 1, 3, tzinfo=UTC)


class Offline:
    """A client that knows the time and nothing else."""

    def now(self) -> datetime:
        return NEW_YEAR

    def __getattr__(self, name: str) -> Any:
        raise RuntimeError(f"offline: {name}")


def windows(partitions: list[Mapping[str, str]]) -> list[tuple[date, date]] | None:
    """(first, last) as the plan writes them; None for a plan that is not made of dates. A plan
    that names only a day every seven days (Westchester's notices of pendency) searches weeks."""
    try:
        # A set: a window may be planned once per document type.
        spans = sorted(
            {
                (
                    date.fromisoformat(p.get("day") or p["from"]),
                    date.fromisoformat(p.get("to") or p["day"]),
                )
                for p in partitions
            }
        )
    except (KeyError, ValueError):
        return None
    if {b[0] - a[0] for a, b in pairwise(spans)} == {7 * ONE_DAY} and not any(
        "to" in p for p in partitions
    ):
        return [(first, first + 6 * ONE_DAY) for first, _ in spans]
    return spans


def plan_problems(spans: list[tuple[date, date]]) -> list[str]:
    """Days a plan leaves out. Each window starts the day after the last one ended (both ends
    searched) or on the day it ended (the end not searched), the same way throughout: a plan that
    mixes the two loses or repeats a day where it changes. Only a weekend may be left out (the
    Harris County clerk records on business days)."""
    out, steps = [], set()
    for (_, last), (following, _) in pairwise(spans):
        steps.add(following == last)
        left_out = [last + n * ONE_DAY for n in range(1, (following - last).days)]
        if following < last or any(day.weekday() < 5 for day in left_out):
            out.append(f"{last} is followed by {following}")
    if not out and len(steps) > 1:
        out.append("windows sometimes share an end day and sometimes do not")
    return out


def test_plan_problems_sees_a_missing_new_years_eve() -> None:
    d = date.fromisoformat
    whole = [(d("2025-10-01"), d("2025-12-31")), (d("2026-01-01"), d("2026-03-31"))]
    short = [(d("2025-10-01"), d("2025-12-30")), (d("2026-01-01"), d("2026-03-31"))]
    mixed = [*whole, (d("2026-03-31"), d("2026-06-30"))]
    assert plan_problems(whole) == []
    assert plan_problems(short) == ["2025-12-30 is followed by 2026-01-01"]
    assert plan_problems(mixed) != []


def test_every_date_plan_covers_every_day() -> None:
    """Ten years of partitions of each source that plans by date without asking its site."""
    planned, problems = 0, {}
    for cls in REGISTRY:
        try:
            adapter: Any = cls(client=Offline())  # type: ignore[call-arg]
            parts = list(adapter.partitions())
        except (AttributeError, KeyError, RuntimeError, TypeError):
            continue  # asks its site first, takes no client, or has no plan
        spans = windows(parts) if parts else None
        if spans is None:
            continue
        planned += 1
        if found := plan_problems(spans):
            problems[cls.source_id] = found[:3]
    assert problems == {}
    assert planned > 400, "the sweep no longer reaches the sources it was written for"


# A clock time with a UTC offset written into the code: right for half the year at most.
FIXED_OFFSET = re.compile(r"T\d\d:\d\d(?::\d\d(?:\.\d+)?)?[+-](?!00:?00)\d\d:?\d\d")


def fixed_offsets(source: str) -> list[int]:
    """Lines whose string (f-strings included; docstrings not) carries a fixed offset."""
    tree = ast.parse(source)
    docs = {id(n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}  # fmt: skip
    return sorted(
        n.lineno for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
        and FIXED_OFFSET.search(n.value)
    )  # fmt: skip


def test_fixed_offsets_finds_the_line_that_lost_new_years_eve() -> None:
    assert fixed_offsets('x = {"toDateFile": f"{last}T00:00:00-04:00"}') == [1]
    assert fixed_offsets('x = f"{last}T23:59:59.999-0500"') == [1]
    assert fixed_offsets('x = f"{last}T00:00:00-0{4 if summer else 5}:00"') == []
    assert fixed_offsets('x = [f"{d}T00:00:00", f"{d}T00:00:00Z", f"{d}T00:00:00+00:00"]') == []
    assert fixed_offsets('"""Sent as 2026-07-01T00:00:00-04:00."""') == []


def test_no_adapter_sends_a_fixed_utc_offset() -> None:
    found = [f"{p.relative_to(SRC).as_posix()}:{line}" for p in sorted(SRC.rglob("*.py"))
             for line in fixed_offsets(p.read_text(encoding="utf-8"))]  # fmt: skip
    assert found == [], "take the offset from the day itself (zoneinfo), not from the code"


# --- one id, one document ----------------------------------------------------------------------


def bodies(cls: type[Adapter]) -> Iterator[bytes]:
    for path in sorted((FIXTURES / cls.source_id).glob("*")):
        # The prefix lets Windows open a path longer than 260 characters.
        name = str(path)
        yield Path("\\\\?\\" + name if name[1:2] == ":" else name).read_bytes()


def fetched(cls: type[Adapter], content: bytes) -> Fetched:
    return Fetched(cls.source_id, "mem://fixture", NEW_YEAR, 200, content, "application/json")


def recorders() -> list[type[Adapter]]:
    return [c for c in REGISTRY if c.source_id.endswith(("recorder_index", "clerk_index",
                                                         "archive_land_records"))]  # fmt: skip


def test_no_recorder_fixture_gives_one_id_to_two_documents() -> None:
    shared = {}
    for cls in recorders():
        documents: dict[str, set[tuple[Any, Any]]] = defaultdict(set)
        for body in bodies(cls):
            rows = list(cls().normalize(fetched(cls, body)))
            uids = [r.row["instrument_uid"] for r in rows if r.table == "instrument"]
            assert len(uids) == len(set(uids)), f"{cls.source_id}: an id twice in one fetch"
            for r in rows:
                if r.table == "instrument":
                    documents[r.row["instrument_uid"]].add(
                        (r.row["doc_type_raw"], r.row["recorded_on"])
                    )
        shared |= {uid: found for uid, found in documents.items() if len(found) > 1}
    assert shared == {}


# Day-index platforms for which nobody has yet recorded whether a later document can carry the
# number of the one it acts on. If one can, the loader keeps the first and drops the second
# without a word. Add a new platform's answer to its adapter (a key per document, as
# westchester_land gives), or its name here once the site's numbers are seen to be unique.
NUMBERS_NOT_PROVEN = frozenset({
    "bis_davidson", "bis_lookup", "bis_namepick", "burlington_press", "ccs_asp",
    "clatsop_records", "cogov_index", "computer_arts", "duprocess", "dutchess_clerk",
    "edoctec_records", "edoctec_webforms", "greenwood_docsearch", "helion_drr",
    "laserfiche_weblink", "missoula_research", "mtcounty_webx", "wa_digital_archives",
    # On branches not merged yet:
    "dts_paxworld", "eagleweb", "eagleweb_filing", "eagleweb_liber", "eagleweb_list",
    "ims_probate", "tyler_research",
})  # fmt: skip


def lien_and_release(cls: type[DayIndexAdapter]) -> list[set[str]] | None:
    """The ids given to a lien and a release filed under its number: on one day, and on two.
    None when the county's codes hold no such pair."""
    codes = cls.config.codes
    lien = next((c for c, s in codes.items() if s.doc_type.startswith("TAX_LIEN")), None)
    release = next((c for c, s in codes.items() if s.doc_type == "RELEASE"), None)
    if lien is None or release is None:
        return None

    def ids(*filed: tuple[str, str]) -> set[str]:
        docs = [{"number": "57012/123", "code": code, "filed": day, "book": "57012",
                 "page": "123", "legal": [], "grantors": ["TESTOWNER A"],
                 "grantees": ["TESTOWNER B"]} for code, day in filed]  # fmt: skip
        body = {"day": "2025-02-04", "total": len(docs), "unit": "documents", "read": len(docs),
                "cap": None, "pages": 1, "partial": False, "docs": docs}  # fmt: skip
        rows = cls().normalize(fetched(cls, json.dumps(body).encode()))
        return {r.row["instrument_uid"] for r in rows if r.table == "instrument"}

    first, later = "02/04/2025", "06/04/2025"
    return [ids((lien, first), (release, first)), ids((lien, first)) | ids((release, later))]


def test_a_new_day_index_platform_keeps_a_lien_and_its_release_apart() -> None:
    merged: dict[str, str] = {}
    for cls in REGISTRY:
        if not issubclass(cls, DayIndexAdapter) or cls.config.platform in NUMBERS_NOT_PROVEN:
            continue
        ids = lien_and_release(cls)
        if ids is not None and any(len(found) != 2 for found in ids):
            merged.setdefault(cls.config.platform, cls.source_id)
    assert merged == {}, "see NUMBERS_NOT_PROVEN"


# --- counts against the source's own total -----------------------------------------------------

READ_KEYS = ("read", "rows_read", "listed")
SHORT_CODES = {"search_rows_missing", "result_count_mismatch"}


def test_a_day_short_of_the_sites_total_is_reported() -> None:
    """Every recorder that stores the site's total beside its own count says so when it read one
    fewer: a fixture made whole gives no such issue, and the same one a document short does."""
    silent, noisy, platforms = [], [], set()
    for cls in recorders():
        body = next((json.loads(b) for b in bodies(cls) if b[:1] == b"{"), {})
        read = next((k for k in READ_KEYS if k in body), None)
        if read is None or body.get("total") is None:
            continue
        platforms.add(cls.__mro__[1].__module__)  # a county's class is made from its vendor's
        body |= {k: False for k in ("partial", "limited") if k in body}
        for missing, wrong in ((0, noisy), (1, silent)):
            body["total"] = int(body[read]) + missing
            rows = cls().normalize(fetched(cls, json.dumps(body).encode()))
            issues = {r.row["issue_code"] for r in rows if r.table == "data_issue"}
            if bool(issues & SHORT_CODES) != bool(missing):
                wrong.append(cls.source_id)
    assert (silent, noisy) == ([], [])
    assert len(platforms) >= 15, "the sweep no longer reaches the platforms it was written for"


class EagleWebSession(SessionTransport):
    """An EagleWeb site as it behaves: a session numbers its searches from 0, each result page
    links them all, and page N of search S is page N of *that* search's day."""

    def __init__(self, per_day: int) -> None:
        super().__init__()
        self.per_day = per_day
        self.searches: list[str] = []

    def _results(self, search: int, page: int) -> str:
        day = self.searches[search]
        first = (page - 1) * tyler_eagleweb.PAGE_SIZE
        numbers = range(first, min(first + tyler_eagleweb.PAGE_SIZE, self.per_day))
        links = "".join(
            f"<li><a href='../eagleweb/docSearchResults.jsp?searchId={i}'>*{self.per_day} results"
            "</a></li>" for i in reversed(range(len(self.searches)))
        )  # fmt: skip
        tag = day.replace("/", "")
        return links + "".join(
            f"<tr class=\"odd\"><td><strong><a href='viewDoc.jsp?node=D{tag}{n}'>Mortgage<br/> "
            f"{tag}{n:04d}</a></strong></td><td><b> Rec. Date: </b>{day} 08:00:00 AM "
            f"<b>Book Page: </b>B: {tag} P: {n + 1} </td></tr>" for n in numbers
        )  # fmt: skip

    def _open(
        self, url: str, headers: Mapping[str, str], data: bytes | None, timeout: float
    ) -> tuple[int, bytes, str]:
        self.last_headers = {}
        parts = urlsplit(url)
        name = parts.path.rsplit("/", 1)[-1].split(";")[0]
        if name == "robots.txt":
            return 404, b"", "text/plain"
        if name == "login.jsp":
            page = '<form action="../web/loginPOST.jsp"><input name="guest"></form>'
        elif name == "loginPOST.jsp":
            page = '<form action="docSearchPOST.jsp"><input name="RecordingDateIDStart"></form>'
        elif name == "docSearchPOST.jsp":
            self.searches.append(dict(parse_qsl((data or b"").decode()))["RecordingDateIDStart"])
            page = self._results(len(self.searches) - 1, 1)
        elif name == "docSearchResults.jsp":
            asked = parse_qs(parts.query)
            page = self._results(int(asked["searchId"][0]), int(asked["page"][0]))
        else:
            page = "<html></html>"
        return 200, page.encode(), "text/html"


# The fault is still in main: the fix (commit 7a94d217, "fix later result pages") is on a branch
# with the Muscogee GA index. Once the fixed address is gone this test counts, with no edit here.
PAGES_ONE_SEARCH = "searchId=0&page={n}" in Path(tyler_eagleweb.__file__).read_text(
    encoding="utf-8"
)


@pytest.mark.xfail(PAGES_ONE_SEARCH, reason="later pages are asked of the session's first search")
@pytest.mark.parametrize(
    "cls", all_tyler_eagleweb_adapters(), ids=lambda c: str(c.source_id)
)  # fmt: skip
def test_each_day_of_an_eagleweb_session_gets_its_own_later_pages(
    cls: type[TylerEagleWeb],
) -> None:
    """Chester PA: from a session's second day on, documents after the first 100 were the first
    day's. The number of rows agreed with the site's total, so only the dates show it."""
    site = EagleWebSession(per_day=150)
    adapter = cls(client=TylerClient(min_interval_s=0, retries=0, sleep=lambda _s: None,
                                     now=lambda: NEW_YEAR, session=site))  # fmt: skip
    for day in ("2026-12-01", "2026-12-02"):
        rows = list(adapter.normalize(adapter.fetch(FetchRequest({"day": day}))))
        found = [r.row for r in rows if r.table == "instrument"]
        assert len({r["instrument_uid"] for r in found}) == 150
        assert {str(r["recorded_on"]) for r in found} == {day}
