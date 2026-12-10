"""U.S. Treasury list of Qualified Opportunity Zones designated for 2027 (IRC 1400Z-1, as
amended in 2025): one row per designated census tract, with Treasury's QOZID and whether the
zone is rural.

Read from the Office of Tax Policy's data-transparency page, which links the workbook
OZ2-Designations-2027-Data-Transparency-<MMDDYYYY>.xlsx (6,576 tracts in the 2026-10-30
release; columns Census Tract Number, QOZID, State or Territory, County or County-Equivalent
Entity, Rural QOZ). Treasury's press release of 2026-11-05 says the designations "will become
effective on January 1, 2027, and retain this designation for ten years"; valid_from is
2027-01-01 and valid_to is left empty (the list gives no end date).

Tract vintage: Treasury's eligibility criteria (OZ2-Eligibility-Criteria-Data-Transparency
PDF on the same page) read the 2020-2024 ACS 5-year estimates, which are published on 2020
census tracts, so tract_vintage is 2020. The 2018 zones (2010 tracts) are not read.

Emitted: tract_designation (designation qualified_opportunity_zone, list_name qoz_2027).
One partition (list=qoz_2027). `limit` (fixtures) keeps the first rows.

Source: https://home.treasury.gov/policy-issues/tax-policy/data-transparency/qualified-opportunity-zones
(U.S. government data, public domain, free, no login). robots.txt (read 2026-12-10) allows /.
"""

from __future__ import annotations

import io
import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar, NamedTuple

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_files import BulkClient, text
from equity.adapters.person_lists import xlsx_rows
from equity.adapters.rows import RecordContext, canonical_json

PAGE = ("https://home.treasury.gov/policy-issues/tax-policy/data-transparency/"
        "qualified-opportunity-zones")  # fmt: skip
CHECKED_ON = "2026-12-10"
FILE = re.compile(r"/OZ2-Designations-2027-Data-Transparency-\d{8}\.xlsx$", re.I)


class ListSpec(NamedTuple):
    file: re.Pattern[str]
    valid_from: date
    tract_vintage: int


LISTS = {"qoz_2027": ListSpec(FILE, date(2027, 1, 1), 2020)}
HEADER = "Census Tract Number"


def designation_rows(raw: bytes) -> list[dict[str, str]]:
    """The workbook's rows keyed by its header row (the first row naming the tract column)."""
    header: list[str] | None = None
    out = []
    for cells in xlsx_rows(io.BytesIO(raw)):
        if header is None:
            if HEADER in [c.strip() for c in cells]:
                header = [c.strip() for c in cells]
            continue
        row = {h: v for h, c in zip(header, cells, strict=False) if h and (v := text(c))}
        if row:
            out.append(row)
    if header is None:
        raise KeyError(f"no '{HEADER}' header row")
    return out


class OpportunityZones(Adapter):
    source_id: ClassVar[str] = "us.treasury.qoz"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # census tracts only

    def __init__(self, client: BulkClient | None = None) -> None:
        self.client = client or BulkClient(min_interval_s=2.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "zoning",  # nearest kind: a published list of designated areas
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": PAGE,
            "terms_url": PAGE,
            "terms_summary": (
                "U.S. Treasury Office of Tax Policy data-transparency page: workbook of the "
                "census tracts designated as Qualified Opportunity Zones for 2027; U.S. "
                "government data, public domain, free, no login. robots.txt allows /."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def file_url(self, name: str) -> str:
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {PAGE}")
        html = resp.content.decode("utf-8", errors="replace")
        for m in re.finditer(r"""href\s*=\s*["']?([^"'\s>]+)""", html):
            href: str = m.group(1)
            if LISTS[name].file.search(href):
                return urllib.parse.urljoin(PAGE, href)
        raise RuntimeError(f"{name}: no designation workbook linked on {PAGE}")

    def partitions(self) -> Iterator[dict[str, str]]:
        for name in LISTS:
            yield {"list": name}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: list (qoz_2027); limit (fixtures: the first rows)."""
        p = request.params
        name = p["list"]
        if name not in LISTS:
            raise ValueError(f"unknown list {name!r}")
        url = self.file_url(name)
        resp = self.client.get(url)
        if resp.status != 200 or not resp.content.startswith(b"PK"):
            raise RuntimeError(f"{url}: HTTP {resp.status} ({resp.content_type}); not a workbook")
        rows = designation_rows(resp.content)
        if "limit" in p:
            rows = rows[: int(p["limit"])]
        return Fetched(self.source_id, url, resp.retrieved_at, 200,
                       canonical_json({"list": name, "url": url, "rows": rows}),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        name = str(data.get("list") or "")
        spec = LISTS.get(name)
        if spec is None:
            return
        seen: set[str] = set()
        for r in sorted(data.get("rows") or [], key=canonical_json):
            geoid = text(r.get("Census Tract Number")) or ""
            if len(geoid) == 10:  # a spreadsheet that dropped state 01-09's leading zero
                geoid = "0" + geoid
            if not re.fullmatch(r"\d{11}", geoid) or geoid in seen:
                continue
            seen.add(geoid)
            qozid = text(r.get("QOZID"))
            ctx = RecordContext(fetched, geoid[:5], qozid or geoid, "qoz_tract", r)
            yield ctx.source_record()
            yield ctx.fact(
                "tract_designation", tract_geoid=geoid, designation="qualified_opportunity_zone",
                designation_id=qozid, list_name=name, tract_vintage=spec.tract_vintage,
                area_class=text(r.get("Rural QOZ")),
                county_name=text(r.get("County or County-Equivalent Entity")),
                valid_from=spec.valid_from, valid_to=None,
            )  # fmt: skip

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            url = self.file_url("qoz_2027")
        except (OSError, RuntimeError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        return HealthReport(self.source_id, True, now, url)
