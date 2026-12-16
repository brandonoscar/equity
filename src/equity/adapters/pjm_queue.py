"""PJM Interconnection's generation and transmission interconnection queue, as PJM prints it in
the "Export to Excel" workbook (PlanningQueues.xlsx) of its public Serial Service Request Status
page, saved by hand.

Access (checked 2026-12-15): the page (www.pjm.com/planning/service-requests/
serial-service-request-status) needs no login, and pjm.com's robots.txt disallows only CMS and
admin paths. Its table and its export button are not a file, though: the page's script asks
services.pjm.com's Planning API with an API subscription key, and this project does not call an
API with a key it was not issued. So this adapter does not fetch: it reads the workbook a person
exported from the page in a browser and saved into data/manual/us.pjm.interconnection_queue/
(or path=, a file or a folder; the newest file is read), as .xlsx or .csv. PJM's legal page
(pjm.com/about-pjm/legal.aspx) disclaims warranty and says access confers no licence in the
site's content; the rows stay in the private lake and fixtures are synthetic.

What PJM prints is kept whole in the raw record (every column of the row, as cell text). What
is emitted, from existing tables only (no migration):

- a facility (facility_kind `interconnection_request`, facility_uid `pjm-queue:<queue
  number>`): facility_name = the project name; county_fips = the county PJM names, read with
  the state's Census county names (empty when PJM names more than one county or a name that
  does not resolve); sector = the fuel PJM prints; capacity_mw = PJM's "MW Energy" (the energy
  injection the request asks for); valid_from = the date PJM says the request was submitted
  (the file's save date when it prints none); valid_to = PJM's withdrawal date, when it prints
  one on or after the submitted date.

PJM's status words (Active, In Service, Suspended, Withdrawn, ...), the in-service dates, the
transmission owner and the other MW figures have no column in `facility`: they are in the raw
record only until a table for them exists (see docs/sources/substations-pjm.md, proposed DDL).
Project names are not geocoded: PJM gives a state and county, not a point.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.person_lists import xlsx_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.geo import county_by_name, state_fips
from equity.schema.ids import sha256_hex

PAGE = "https://www.pjm.com/planning/service-requests/serial-service-request-status"
TERMS = "https://www.pjm.com/about-pjm/legal.aspx"
CHECKED_ON = "2026-12-15"
MANUAL_DIR = Path("data") / "manual"
SUFFIXES = (".xlsx", ".csv")
EXCEL_EPOCH = date(1899, 12, 30)

# Column -> the header texts PJM has used for it (compared without case or extra spaces).
COLUMNS: dict[str, tuple[str, ...]] = {
    "queue_id": ("Queue Number", "Queue ID", "Queue #", "Queue No", "Queue"),
    "name": ("Name", "Project Name"),
    "state": ("State",),
    "county": ("County",),
    "status": ("Status",),
    "fuel": ("Fuel", "Fuel Type"),
    "mw_energy": ("MW Energy",),
    "submitted": ("Submitted Date", "Queue Date", "Request Date"),
    "withdrawn": ("Withdrawal Date", "Withdrawn Date"),
}
REQUIRED = ("queue_id", "state", "county", "status")
NAMES = ("Name", "Project Name", "Commercial Name")  # may name a landowner's farm (fixtures)


def _key(header: str) -> str:
    return " ".join(header.split()).casefold()


def columns(header: list[str]) -> dict[str, str]:
    """Our column -> the header PJM printed for it. Refuses a header without the required
    columns, naming the headers it saw (PJM renamed a column: update COLUMNS)."""
    by_key = {_key(h): h for h in header if h.strip()}
    out = {}
    for col, names in COLUMNS.items():
        for n in names:
            if _key(n) in by_key:
                out[col] = by_key[_key(n)]
                break
    missing = [c for c in REQUIRED if c not in out]
    if missing:
        raise ValueError(f"PJM queue file: no {missing} column among {sorted(by_key.values())}")
    return out


def table(rows: list[list[str]]) -> tuple[list[str], list[dict[str, str]]]:
    """The header (the first row naming a queue-number column) and the rows under it, keyed by
    the printed header, blank cells dropped, blank rows skipped."""
    wanted = {_key(n) for n in COLUMNS["queue_id"]}
    for i, cells in enumerate(rows):
        if any(_key(c) in wanted for c in cells):
            header = [" ".join(c.split()) for c in cells]
            columns(header)
            out = []
            for r in rows[i + 1 :]:
                row = {h: v.strip() for h, v in zip(header, r, strict=False) if h and v.strip()}
                if row:
                    out.append(row)
            return header, out
    raise ValueError("PJM queue file: no header row with a queue number column")


def read_file(path: Path) -> list[list[str]]:
    if path.suffix.lower() == ".csv":
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
        return [list(r) for r in csv.reader(io.StringIO(text))]
    with path.open("rb") as fh:
        return list(xlsx_rows(fh))


def manual_file(source_id: str, path: str | None = None) -> Path:
    """The saved file to read: `path` (a file, or the newest data file in a folder), else the
    newest data file in data/manual/<source_id>/."""
    root = Path(path) if path else MANUAL_DIR / source_id
    if root.is_file():
        return root
    files = sorted((p for p in root.glob("*") if p.is_file()
                    and p.name.lower().endswith(SUFFIXES)),
                   key=lambda p: (p.stat().st_mtime, p.name)) if root.is_dir() else []  # fmt: skip
    if not files:
        raise FileNotFoundError(
            f"no saved PJM queue file in {root}: export it from {PAGE} in a browser "
            f"(Export to Excel) and save it there"
        )
    return files[-1]


def as_date(value: str | None) -> date | None:
    """A date as PJM's export prints it: an Excel serial day number, ISO (with or without a
    time), or M/D/YYYY. Anything else is None (the raw record keeps the text)."""
    if not value:
        return None
    v = value.strip()
    if re.fullmatch(r"\d{4,5}(\.\d+)?", v):
        n = float(v)
        return EXCEL_EPOCH + timedelta(days=int(n)) if 1 <= n < 2_958_466 else None
    if m := re.match(r"^(\d{4})-(\d{2})-(\d{2})", v):
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    if m := re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})\b", v):
        try:
            return date(int(m[3]), int(m[1]), int(m[2]))
        except ValueError:
            return None
    return None


def as_mw(value: str | None) -> float | None:
    try:
        n = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return n if n == n and n >= 0 else None  # NaN, negative: none


def county_fips(state: str | None, county: str | None) -> str | None:
    """The county PJM names, as a 5-digit FIPS code; None for several counties (PJM joins
    them with ',', ';', '/' or '&') or a name the state's Census list does not hold."""
    if not state or not county or re.search(r"[,;/&]| and ", county):
        return None
    try:
        return county_by_name(state, county).fips5
    except KeyError:
        return None


class PJMInterconnectionQueue(Adapter):
    source_id: ClassVar[str] = "us.pjm.interconnection_queue"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "manual"
    pii_fields: ClassVar[tuple[str, ...]] = NAMES

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=5.0, timeout_s=60.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind, as for EIA-860: a register of generating projects
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": PAGE,
            "terms_url": TERMS,
            "terms_summary": (
                "PJM Interconnection's serial service request (interconnection queue) status, "
                "the page's Export to Excel workbook saved by hand: the page needs no login and "
                "robots.txt allows it, but the export calls an API with a subscription key, "
                "which this project does not use. PJM's legal notice disclaims warranty and "
                "grants no licence in site content; rows stay in the private lake."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: path (a saved file or folder instead of data/manual/<source_id>/); limit
        (fixtures: the first rows)."""
        p = request.params
        path = manual_file(self.source_id, p.get("path"))
        header, rows = table(read_file(path))
        if "limit" in p:
            rows = rows[: int(p["limit"])]
        saved = datetime.fromtimestamp(path.stat().st_mtime, UTC)
        body = {"file": path.name, "file_sha256": sha256_hex(path.read_bytes()),
                "saved_at": saved.isoformat(), "header": header, "rows": rows}  # fmt: skip
        return Fetched(self.source_id, path.resolve().as_uri(), saved, None,
                       canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.federal.bulk_files import scrub_json

        return scrub_json(content, NAMES, ())

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        cols = columns(list(data.get("header") or []))
        saved = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()

        def get(row: Mapping[str, str], col: str) -> str | None:
            h = cols.get(col)
            v = row.get(h) if h else None
            return (" ".join(v.split()) or None) if v else None

        for row in data.get("rows") or []:
            qid = get(row, "queue_id")
            if not qid or qid in seen:
                continue
            seen.add(qid)
            st = (get(row, "state") or "").upper()
            fips = county_fips(st, get(row, "county"))
            try:
                where = fips or state_fips(st)
            except KeyError:
                where = "US"
            ctx = RecordContext(fetched, where, qid, "pjm_queue_request", row)
            yield ctx.source_record()
            start = as_date(get(row, "submitted")) or saved
            end = as_date(get(row, "withdrawn"))
            yield ctx.fact(
                "facility", facility_uid=f"pjm-queue:{qid}",
                facility_kind="interconnection_request", facility_name=get(row, "name"),
                operator_sos_id=None, operator_name=None, business_sos_id=None,
                address_id=None, county_fips=fips, latitude=None, longitude=None, naics=None,
                sector=get(row, "fuel"), capacity_mw=as_mw(get(row, "mw_energy")),
                valid_from=start, valid_to=end if end is not None and end >= start else None,
            )  # fmt: skip

    def health(self) -> HealthReport:
        """PJM's status page answers (the export a person saves comes from it); the detail
        names the newest saved file, if any."""
        now = datetime.now(UTC)
        try:
            resp = self.client.get(PAGE)
        except (OSError, RuntimeError) as exc:  # RuntimeError: robots.txt AccessDenied
            return HealthReport(self.source_id, False, now, repr(exc))
        try:
            saved = manual_file(self.source_id).name
        except FileNotFoundError:
            saved = "none"
        return HealthReport(self.source_id, resp.status == 200, now,
                            f"page status={resp.status}; saved file: {saved}")  # fmt: skip
