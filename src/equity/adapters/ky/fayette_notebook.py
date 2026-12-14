"""Fayette County (KY, Lexington) Clerk: the Daily Notebook, every instrument indexed today.

One page of www.fayettedeeds.com (config/recorders/ky.fayette.recorder.yaml, `notebook`; what
it shares with the land-records search, ky.fayette.recorder_index, is in fayette.py):

    nontemp.php   the current day's instruments, one table row per party: recording date and
                  time, instrument code (a label such as MORTGAGE or FED LIEN), book code, book,
                  page, last name, first name, and an Image cell whose id is the clerk's
                  instrument number (YYYYMMDD + a 4-digit sequence). Grantee rows have their
                  name cells wrapped in <div style="color:red;"> ("Grantees are in red");
                  grantor rows are plain. "Last update: December 10, 2026 02:56:30 PM" dates
                  the snapshot.

A fetch reads the page once and stores the parsed rows as JSON (excluded codes dropped first).
Rows are grouped into instruments by the instrument number (by book code, book and page for a
row without one); the recording date and time, the code, the book code, book and page must
agree on every row of one (a data_issue otherwise). An instrument is
ky.fayette.recorder:<instrument number>, the uid the land-records search gives it too. The page
carries no amounts, parcel ids, addresses or legal descriptions, so its parties are matched by
name only.

The page holds only the current day: a partition is that day, read after the clerk's
afternoon update, and config/refresh.yaml polls it daily in append mode (rows already stored
are dropped). A planned day the page no longer shows is refused: past days come from the
land-records search (ky.fayette.recorder_index).

Source: https://www.fayettedeeds.com/nontemp.php (robots.txt 404, no rules; no terms on the
host; re-read 2026-12-10). Vendor: Business Information Systems (BIS).
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.ky.fayette import (
    COUNTY,
    FayetteClerk,
    Site,
    instrument_uid,
    load_config,
    text,
)
from equity.adapters.rows import RecordContext, canonical_json

SOURCE_ID = "ky.fayette.recorder_daily_notebook"
# Fields replaced with pseudonyms when recording fixtures (the repo is public).
PII_FIELDS: tuple[str, ...] = ("last_name", "first_name")
HEADER: tuple[str, ...] = (
    "Recording Date", "Recording Time", "Instrument Code", "Book Code", "Book#", "Page#",
    "Last Name", "First Name", "Image",
)  # fmt: skip
LEGEND_TEXT = "Grantees are in red"
# The fields every row of one instrument must share.
SHARED = ("recorded_date", "recorded_time", "code", "book_code", "book", "page")

_TABLE = re.compile(r"<table\b[^>]*nonTempTable[^>]*>(.*?)</table>", re.S | re.I)
_TR = re.compile(r"<tr\b[^>]*>(.*?)</tr>", re.S | re.I)
_TD = re.compile(r"<td\b([^>]*)>(.*?)</td>", re.S | re.I)
_TH = re.compile(r"<th\b[^>]*>(.*?)</th>", re.S | re.I)
_RED = re.compile(r"color\s*:\s*red\b", re.I)
_ID = re.compile(r"""\bid\s*=\s*["']?(\d+)""", re.I)
_UPDATED = re.compile(
    r"Last update:\s*([A-Za-z]+\s+\d{1,2},\s*\d{4}\s+\d{1,2}:\d{2}:\d{2}\s*[AP]M)", re.I
)


def last_update(page: str) -> datetime | None:
    """'Last update: December 10, 2026 02:56:30 PM' -> that time in the clerk's zone."""
    m = _UPDATED.search(page)
    if m is None:
        return None
    zone = ZoneInfo(load_config().timezone)
    try:
        return datetime.strptime(" ".join(m.group(1).split()), "%B %d, %Y %I:%M:%S %p").replace(
            tzinfo=zone
        )
    except ValueError:
        return None


def parse_notebook(page: str) -> dict[str, Any]:
    """The page's table: header labels, party rows, and rows of the wrong shape (counted)."""
    table = _TABLE.search(page)
    rows: list[dict[str, Any]] = []
    header: list[str] = []
    unparsed = 0
    for tr in _TR.findall(table.group(1) if table else ""):
        if not header and (th := _TH.findall(tr)):
            header = [text(h) for h in th]
            continue
        cells = _TD.findall(tr)
        if not cells:
            continue
        if len(cells) != len(HEADER):
            unparsed += 1
            continue
        red_last, red_first = (bool(_RED.search(cells[i][1])) for i in (6, 7))
        m = _ID.search(cells[8][0])
        row: dict[str, Any] = {
            "recorded_date": text(cells[0][1]),
            "recorded_time": text(cells[1][1]),
            "code": text(cells[2][1]),
            "book_code": text(cells[3][1]),
            "book": text(cells[4][1]),
            "page": text(cells[5][1]),
            "last_name": text(cells[6][1]),
            "first_name": text(cells[7][1]),
            "grantee": red_last or red_first,
            "inst_num": m.group(1) if m else None,
            "image": text(cells[8][1]),
        }
        if red_last != red_first:
            row["side_unclear"] = True
        rows.append(row)
    updated = last_update(page)
    return {
        "table": table is not None,
        "header": header,
        "legend": LEGEND_TEXT.lower() in page.lower(),
        "last_update": updated.isoformat() if updated else None,
        "rows": rows,
        "unparsed_rows": unparsed,
    }


def us_date(value: str) -> date | None:
    """'12/10/2026' -> date (a calendar date: no time zone)."""
    parts = value.split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def instrument_key(row: Mapping[str, Any]) -> str | None:
    """The clerk's instrument number; <book code>-<book>-<page> for a row without one."""
    if row.get("inst_num"):
        return str(row["inst_num"])
    if row["book_code"] and row["book"] and row["page"]:
        return f"{row['book_code']}-{row['book']}-{row['page']}"
    return None


class FayetteDailyNotebook(FayetteClerk):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS
    # Each daily poll (config/refresh.yaml, append mode) is a new lake part; rows already
    # stored are dropped from it (equity.lake.drop_known).
    append_polls: ClassVar[bool] = True

    def site(self) -> Site:
        return self.config.notebook

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition: today's page. Later days come from the daily refresh polls."""
        yield {"day": self.today().isoformat()}

    def _page(self) -> str:
        url = self.config.notebook.url
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {url}")
        return resp.content.decode("utf-8", errors="replace")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD, refused unless the page's last update is that day) or
        poll (an ISO time, added by equity.refresh: the page as it is); limit (fixtures):
        keep at most N instruments of each code."""
        page = self._page()
        parsed = parse_notebook(page)
        if "Daily Notebook" not in page or (parsed["table"] and parsed["header"] != list(HEADER)):
            raise RuntimeError(f"{self.source_id}: unexpected page (header {parsed['header']})")
        if parsed["rows"] and not parsed["legend"]:
            raise RuntimeError(f"{self.source_id}: the '{LEGEND_TEXT}' legend is gone")
        updated = parsed["last_update"]
        day = updated[:10] if updated else None
        want = request.params.get("day")
        if want is not None and day != want:
            raise RuntimeError(
                f"{self.source_id}: the page shows {day}, not {want}. It holds the current day "
                "only (updated in the afternoon); past days come from ky.fayette.recorder_index"
            )
        rows = [r for r in parsed["rows"] if r["code"] not in self.config.exclude_codes]
        limit = request.params.get("limit")
        if limit is not None:
            taken: dict[str, set[str | None]] = defaultdict(set)
            kept = []
            for r in rows:
                key, code = instrument_key(r), r["code"]
                if key in taken[code] or len(taken[code]) < int(limit):
                    taken[code].add(key)
                    kept.append(r)
            rows = kept
        body = {
            "day": day,
            "last_update": updated,
            "rows": rows,
            "unparsed_rows": parsed["unparsed_rows"],
        }
        return Fetched(
            source_id=self.source_id,
            request=self.config.notebook.url,
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Last and first names become pseudonyms (a person's from the whole name, so two
        people with one surname stay apart; entity suffixes kept)."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            whole = " ".join(f"{r['last_name']} {r['first_name']}".split())
            if r["last_name"]:
                r["last_name"] = pseudonym("name", whole)
            if r["first_name"]:
                r["first_name"] = pseudonym("first_name", r["first_name"])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        # Page-level problems, counted: issue code -> rows.
        day_issues: Counter[str] = Counter()
        if data.get("unparsed_rows"):
            day_issues["unparsed_rows"] += int(data["unparsed_rows"])
        if not data["rows"]:
            day_issues["notebook_empty"] += 1
        for r in data["rows"]:
            if r["code"] in self.config.exclude_codes:
                continue
            key = instrument_key(r)
            if key is None:
                day_issues["row_without_book_page_or_number"] += 1
                continue
            groups[key].append(r)
        if day_issues:
            raw = {k: data.get(k) for k in ("day", "last_update", "unparsed_rows")}
            ctx = RecordContext(
                fetched, COUNTY, f"notebook-{data.get('day') or 'unknown'}", "notebook_day", raw
            )
            yield ctx.source_record()
            for code, n in sorted(day_issues.items()):
                yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                               detail={**raw, "rows": n})  # fmt: skip
        for key, rows in groups.items():
            yield from self._instrument(fetched, key, rows)

    def _instrument(
        self, fetched: Fetched, key: str, rows: list[Mapping[str, Any]]
    ) -> Iterator[NormalizedRow]:
        ctx = RecordContext(fetched, COUNTY, key, "notebook_instrument", rows)
        yield ctx.source_record()

        def issue(code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue",
                issue_code=code,
                target_table=table,
                detail={"instrument": key, **detail},
            )

        first = rows[0]
        disagree = [f for f in SHARED if len({r.get(f) for r in rows}) > 1]
        if disagree:
            yield issue("instrument_rows_disagree", "instrument", fields=disagree)
        code = first["code"]
        recorded_on = us_date(first["recorded_date"])
        if not code or recorded_on is None:
            yield issue(
                "missing_doc_type_or_recorded_date",
                "instrument",
                code=code,
                recorded=first["recorded_date"],
            )
            return
        spec, known = self.spec(code)
        if not known:
            yield issue("unknown_doc_code", "instrument", code=code)
        uid = instrument_uid(key)
        number = first.get("inst_num") or None
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=number,
            book_type=first["book_code"] or None,
            book=first["book"] or None,
            page=first["page"] or None,
            doc_type_raw=code,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # The clerk's instrument number (YYYYMMDD + sequence) orders a day's recordings.
            recorded_seq=int(number) if number and number.isdigit() else None,
            executed_on=None,
            consideration=None,
            principal_amount=None,
            max_secured_amount=None,
            maturity_date=None,
            amount_source=None,
            legal_desc_raw=None,
        )
        if any(r.get("side_unclear") for r in rows):  # one name cell red, the other not
            yield issue("party_side_unclear", "instrument_party", code=code)
        named = [
            ("grantee" if r["grantee"] else "grantor", f"{r['last_name']} {r['first_name']}")
            for r in rows
        ]
        parties = self.party_rows(ctx, uid, key, named, spec)
        yield from parties
        if not parties:
            yield issue("no_party_names", "instrument_party", code=code)

    def health(self) -> HealthReport:
        try:
            page = self._page()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        parsed = parse_notebook(page)
        ok = (
            "Daily Notebook" in page
            and parsed["table"]
            and parsed["header"] == list(HEADER)
            and parsed["legend"]
            and parsed["last_update"] is not None
        )
        detail = "ok" if ok else f"unexpected page (header {parsed['header']})"
        return HealthReport(
            self.source_id,
            bool(ok),
            datetime.now(UTC),
            detail,
            tuple(parsed["header"]),
            len(parsed["rows"]),
        )
