"""IRS PTIN holders: every paid tax return preparer with a current Preparer Tax Identification
Number, as the IRS publishes them under the Freedom of Information Act: name, trade name (DBA),
business address, website, phone and profession (CPA, EA, attorney...). The numbers themselves
are not in the files.

What is emitted, from existing tables only:

- business: one per preparer (the practice), sos_id "PTIN-LIST:<hash of name and address>"
  (the file has no public id), named for the preparer, at the business address, valid from the
  day the file was made. It is not named for the DBA: most DBAs are the firm that employs the
  preparer, and an employee must not read as the person behind the firm.
- business_role + party: the preparer (role 'other', title 'tax return preparer (CPA)'), and
  the DBA (role 'other', title 'doing business as').
- source_record: the row, without phone and website.

One partition per state file linked from the FOIA page (the consolidated file and the older
yearly files repeat the same people). The IRS rewrites the files about twice a year.

Source: https://www.irs.gov/tax-professionals/ptin-information-and-the-freedom-of-information-act
(U.S. government data, free, no login; www.irs.gov/robots.txt does not disallow /pub/foia/).
"""

from __future__ import annotations

import csv
import io
import json
import re
import urllib.parse
import zipfile
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_files import (
    BulkClient,
    Holder,
    address,
    emit_business,
    jurisdiction,
    scrub_json,
    text,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.schema.ids import stable_id

PAGE = "https://www.irs.gov/tax-professionals/ptin-information-and-the-freedom-of-information-act"
FILE = re.compile(r"/pub/foia/foia-([a-z-]+)-extract\.zip$")
CHECKED_ON = "2026-12-25"
KEEP = ("LAST_NAME", "First_NAME", "MIDDLE_NAME", "SUFFIX", "DBA", "BUS_ADDR_LINE1",
        "BUS_ADDR_LINE2", "BUS_ADDR_LINE3", "BUS_ADDR_CITY", "BUS_ST_CODE", "BUS_ADDR_ZIP",
        "BUS_CNTRY_CDE", "PROFESSION")  # fmt: skip
NAMES = ("LAST_NAME", "First_NAME", "MIDDLE_NAME", "DBA")
STREETS = ("BUS_ADDR_LINE1", "BUS_ADDR_LINE2", "BUS_ADDR_LINE3")


def read_zip(content: bytes, limit: int | None = None) -> tuple[date, list[dict[str, str]]]:
    """(the day the file was made, the KEEP columns of its rows)."""
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        members = [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]
        if len(members) != 1:
            raise RuntimeError(f"expected one CSV in the zip, found {len(members)}")
        made = date(*members[0].date_time[:3])
        rows: list[dict[str, str]] = []
        with zf.open(members[0]) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, "utf-8-sig", errors="replace",
                                                     newline=""))  # fmt: skip
            missing = set(KEEP) - set(reader.fieldnames or ())
            if missing:
                raise RuntimeError(f"the file has no column {', '.join(sorted(missing))}")
            for row in reader:
                if limit is not None and len(rows) >= limit:
                    break
                rows.append({k: v for k in KEEP if (v := text(row.get(k))) is not None})
    return made, rows


class IRSPtinHolders(Adapter):
    source_id: ClassVar[str] = "us.irs.ptin_holders"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = (*NAMES, *STREETS)

    def __init__(self, client: BulkClient | None = None) -> None:
        self.client = client or BulkClient(min_interval_s=2.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a registry of names
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": PAGE,
            "terms_url": PAGE,
            "terms_summary": (
                "IRS list of current PTIN holders, released under the Freedom of Information "
                "Act, one zip per state; U.S. government data, free, no login. robots.txt "
                "allows /pub/foia/. Phone numbers and websites are not kept."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def files(self) -> dict[str, str]:
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {PAGE}")
        out: dict[str, str] = {}
        for href in re.findall(r'href\s*=\s*["\']([^"\']+)["\']',
                               resp.content.decode("utf-8", errors="replace")):  # fmt: skip
            if m := FILE.search(href):
                out[m.group(1)] = urllib.parse.urljoin(PAGE, href)
        return dict(sorted(out.items()))

    def partitions(self) -> Iterator[dict[str, str]]:
        files = self.files()
        if not files:
            raise RuntimeError(f"no state file linked from {PAGE}")
        for name in files:
            yield {"file": name}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file ('alabama', as the zip is named); limit (fixtures: the first rows)."""
        p = request.params
        if not re.fullmatch(r"[a-z-]+", p["file"]):
            raise ValueError(f"bad file {p['file']!r}")
        url = f"https://www.irs.gov/pub/foia/foia-{p['file']}-extract.zip"
        resp = self.client.get(url)
        if resp.status != 200 or not resp.content.startswith(b"PK"):
            raise RuntimeError(f"{url}: HTTP {resp.status} ({resp.content_type}), not the zip")
        made, rows = read_zip(resp.content, int(p["limit"]) if "limit" in p else None)
        body = {"file": p["file"], "made": made.isoformat(), "rows": rows}
        return Fetched(self.source_id, url, resp.retrieved_at, 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        return scrub_json(content, NAMES, STREETS)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        made = min(date.fromisoformat(data["made"]), observed)
        seen: set[str] = set()
        for r in sorted(data["rows"], key=canonical_json):
            parts = {"first_name": text(r.get("First_NAME")), "middle": text(r.get("MIDDLE_NAME")),
                     "last_name": text(r.get("LAST_NAME")),
                     "suffix": text(r.get("SUFFIX"))}  # fmt: skip
            name = " ".join(v for v in parts.values() if v)
            if not parts["last_name"]:
                continue
            key = stable_id(name.upper(), *(str(r.get(k) or "").upper() for k in (
                "BUS_ADDR_LINE1", "BUS_ADDR_LINE2", "BUS_ADDR_CITY", "BUS_ST_CODE",
                "BUS_ADDR_ZIP")))  # fmt: skip
            if key in seen:
                continue
            seen.add(key)
            ctx = RecordContext(fetched, jurisdiction(r.get("BUS_ST_CODE")), key,
                                "tax_preparer", r)  # fmt: skip
            yield ctx.source_record()
            addr = None
            if (r.get("BUS_CNTRY_CDE") or "US").upper() in ("US", "USA"):
                street = " ".join(v for k in STREETS if (v := r.get(k)))
                addr = address(street, r.get("BUS_ADDR_CITY"), r.get("BUS_ST_CODE"),
                               r.get("BUS_ADDR_ZIP"))  # fmt: skip
            what = "tax return preparer"
            if job := r.get("PROFESSION"):
                what = f"{what} ({job})"
            holders = [Holder("other", what, name, addr, person=True, parts=parts)]
            if dba := text(r.get("DBA")):
                holders.append(Holder("other", "doing business as", dba))
            yield from emit_business(
                ctx, source_id=self.source_id, sos_id=f"PTIN-LIST:{key}", name=name,
                valid_from=made, principal=addr, holders=holders,
            )  # fmt: skip

    def health(self) -> HealthReport:
        try:
            files = self.files()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, len(files) >= 50, datetime.now(UTC),
                            f"{len(files)} state files", rows=None)  # fmt: skip
