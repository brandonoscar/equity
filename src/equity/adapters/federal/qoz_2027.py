"""The 2027 list of designated Qualified Opportunity Zones (IRC 1400Z-1, as amended in 2025),
by 2020 census tract, as area_fact rows (V0040, V0054).

Read from the U.S. Treasury Office of Tax Policy data-transparency page, which links the
workbook OZ2-Designations-2027-Data-Transparency-<MMDDYYYY>.xlsx (6,576 tracts in the
2026-10-30 release; columns Census Tract Number, QOZID, State or Territory, County or
County-Equivalent Entity, Rural QOZ). Treasury's press release of 2026-11-05 says the
designations "will become effective on January 1, 2027, and retain this designation for ten
years".

Each tract gets area_fact rows (geo_type tract, vintage qoz_2027, dataset treasury_qoz_2027):
  qoz_designated   1 (unit flag): the tract is on the list
  qoz_rural_tract  1 when Rural QOZ is "Rural", 0 when "Non-Rural" (unit flag); no row for
                   another text
period_start = period_end = 2027-01-01, the date Treasury states the designations take
effect (as qoz_2018 stores the date the official list states its designation). The QOZID is
kept in the source record.

Tract vintage: Treasury's eligibility criteria (OZ2-Eligibility-Criteria-Data-Transparency
PDF on the same page) read the 2020-2024 ACS 5-year estimates, published on 2020 census
tracts. The 2018 zones (2010 tracts) are us.cdfi.qoz_2018. A parcel reaches a 2027 zone
through its geocoded tract (derived fact parcel_tract_in_qoz_2027) or through point_in_area
on 2020 TIGER tracts.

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
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import area_fact
from equity.adapters.federal.bulk_files import BulkClient, text
from equity.adapters.person_lists import xlsx_rows
from equity.adapters.rows import RecordContext, canonical_json

PAGE = ("https://home.treasury.gov/policy-issues/tax-policy/data-transparency/"
        "qualified-opportunity-zones")  # fmt: skip
CHECKED_ON = "2026-12-10"
FILE = re.compile(r"/OZ2-Designations-2027-Data-Transparency-\d{8}\.xlsx$", re.I)
HEADER = "Census Tract Number"
VINTAGE = "qoz_2027"
DATASET = "treasury_qoz_2027"
EFFECTIVE = date(2027, 1, 1)
RURAL = {"Rural": 1.0, "Non-Rural": 0.0}


class QozError(RuntimeError):
    pass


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
        raise QozError(f"no '{HEADER}' header row")
    return out


class Qoz2027(Adapter):
    source_id: ClassVar[str] = "us.treasury.qoz_2027"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # census tracts only

    def __init__(self, client: BulkClient | None = None) -> None:
        self.client = client or BulkClient(min_interval_s=2.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "designation",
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

    def file_url(self) -> str:
        """The designation workbook the page links (its file name carries the release date)."""
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise QozError(f"HTTP {resp.status} from {PAGE}")
        html = resp.content.decode("utf-8", errors="replace")
        for m in re.finditer(r"""href\s*=\s*["']?([^"'\s>]+)""", html):
            href: str = m.group(1)
            if FILE.search(href):
                return urllib.parse.urljoin(PAGE, href)
        raise QozError(f"no designation workbook linked on {PAGE}")

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (fixtures: the first N rows)."""
        p = request.params
        url = self.file_url()
        resp = self.client.get(url)
        if resp.status != 200 or not resp.content.startswith(b"PK"):
            raise QozError(f"{url}: HTTP {resp.status} ({resp.content_type}); not a workbook")
        rows = designation_rows(resp.content)
        if p.get("limit"):
            rows = rows[: int(p["limit"])]
        return Fetched(self.source_id, url, resp.retrieved_at, 200,
                       canonical_json({"url": url, "rows": rows}),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        seen: set[str] = set()
        for r in sorted(json.loads(fetched.content).get("rows") or [], key=canonical_json):
            geoid = text(r.get(HEADER)) or ""
            if len(geoid) == 10 and geoid.isdigit():  # a sheet that dropped a leading zero
                geoid = "0" + geoid
            if not re.fullmatch(r"\d{11}", geoid) or geoid in seen:
                continue
            seen.add(geoid)
            county = text(r.get("County or County-Equivalent Entity"))
            name = ", ".join(x for x in (county, text(r.get("State or Territory"))) if x)
            ctx = RecordContext(fetched, geoid[:5], f"{VINTAGE}:{geoid}", "qoz_tract", r)
            yield ctx.source_record()
            common: dict[str, Any] = {
                "geo_type": "tract", "geoid": geoid, "geo_name": name or None,
                "period_start": EFFECTIVE, "period_end": EFFECTIVE, "vintage": VINTAGE,
                "dataset": DATASET,
            }  # fmt: skip
            yield area_fact(ctx, measure="qoz_designated", unit="flag", value=1.0,
                            variable=HEADER, **common)  # fmt: skip
            rural = RURAL.get(text(r.get("Rural QOZ")) or "")
            if rural is not None:
                yield area_fact(ctx, measure="qoz_rural_tract", unit="flag", value=rural,
                                variable="Rural QOZ", **common)  # fmt: skip

    def health(self) -> HealthReport:
        """Live: the Treasury page still links a designation workbook."""
        now = datetime.now(UTC)
        try:
            url = self.file_url()
        except (OSError, QozError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        return HealthReport(self.source_id, True, now, url, (url.rsplit("/", 1)[1],))
