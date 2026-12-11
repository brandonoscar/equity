"""The 2018 list of designated Qualified Opportunity Zones (IRC 1400Z-1, as enacted by P.L.
115-97), by 2010 census tract, as area_fact rows (V0040).

Read from the CDFI Fund's spreadsheet designated-qozs.12.14.18.xlsx (linked from
cdfifund.gov/opportunity-zones): State, County, Census Tract Number (11-digit 2010 GEOID),
Tract Type (Low-Income Community / Non-LIC Contiguous) and ACS Data Source (the ACS 5-year
span the eligibility was read from: 2011-2015 or 2012-2016). The sheet itself says it is not
the official list: the official list is IRS Notice 2018-48 (2018-28 I.R.B. 9, July 9, 2018)
as amplified by Notice 2019-42 (2019-29 I.R.B., July 15, 2019), which adds two Puerto Rico
tracts (72119130102, 72137122002) deemed designated under IRC 1400Z-1(b)(3). On 2026-12-11 the
spreadsheet's 8,764 tracts were checked against both notices' tract numbers: the same 8,764
(8,762 + 2), no tract on one and not the other.

Each tract gets three area_fact rows (geo_type tract, vintage qoz_2018, dataset cdfi_qoz_2018):
  qoz_designated                1 (unit flag): the tract is on the list
  qoz_contiguous_tract          1 when Tract Type is "Non-LIC Contiguous", 0 when
                                "Low-Income Community" (unit flag); no row for another text
  qoz_eligibility_acs_end_year  2015 for "2011-2015", 2016 for "2012-2016" (unit year)
period_start = period_end = the date of the Internal Revenue Bulletin that lists the tract
(2018-07-09 for Notice 2018-48; 2019-07-15 for the two Notice 2019-42 tracts): the date the
official list states the designation, not a date the designation ends (IRC 1400Z-1(f) sets
that; it is not stored).

Tract vintage: the GEOIDs are 2010 census tracts, and designations keep their 2018 boundaries
even where 2020 tracts differ (CDFI Fund; IRS Announcement 2021-10). A parcel reaches them
through point_in_area on the 2010 TIGER tracts (us.census.tiger_tracts_2010), and a 2020
tract through tract_relationship (us.census.tract_rel_2020). The 2027 designations (2020
tracts) are a separate list, not read here.

Source: https://www.cdfifund.gov/opportunity-zones (U.S. government data, public domain,
free, no login). cdfifund.gov robots.txt (read 2026-12-11) allows / except /search/.
"""

from __future__ import annotations

import io
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.area_rows import area_fact
from equity.adapters.http import PoliteClient
from equity.adapters.person_lists import xlsx_rows
from equity.adapters.rows import RecordContext, canonical_json

PAGE = "https://www.cdfifund.gov/opportunity-zones"
FILE_URL = "https://www.cdfifund.gov/system/files/documents/designated-qozs.12.14.18.xlsx"
CHECKED_ON = "2026-12-11"
HEADER = "Census Tract Number"
VINTAGE = "qoz_2018"
DATASET = "cdfi_qoz_2018"
NOTICE_2018_48 = date(2018, 7, 9)  # 2018-28 I.R.B. 9
NOTICE_2019_42 = date(2019, 7, 15)  # 2019-29 I.R.B.
NOTICE_2019_42_TRACTS = frozenset({"72119130102", "72137122002"})
TRACT_TYPES = {"Low-Income Community": 0.0, "Non-LIC Contiguous": 1.0}
_ACS_SPAN = re.compile(r"(20\d\d)\s*[-\u2013]\s*(20\d\d)")


class QozError(RuntimeError):
    pass


def list_rows(raw: bytes) -> list[dict[str, str]]:
    """The spreadsheet's rows keyed by its header row (the row naming the tract column; the
    first header cell carries a filter note before 'State')."""
    header: list[str] | None = None
    out: list[dict[str, str]] = []
    for cells in xlsx_rows(io.BytesIO(raw)):
        clean = [" ".join(c.split()) for c in cells]
        if header is None:
            if HEADER in clean:
                header = ["State" if c.endswith("State") else c for c in clean]
            continue
        row = {h: v for h, v in zip(header, clean, strict=False) if h and v}
        if row:
            out.append(row)
    if header is None:
        raise QozError(f"no '{HEADER}' header row")
    return out


def listed_on(geoid: str) -> date:
    return NOTICE_2019_42 if geoid in NOTICE_2019_42_TRACTS else NOTICE_2018_48


def acs_end_year(span: str | None) -> int | None:
    m = _ACS_SPAN.search(span or "")
    return int(m.group(2)) if m else None


class Qoz2018(Adapter):
    source_id: ClassVar[str] = "us.cdfi.qoz_2018"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()  # census tracts only

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "designation",
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": FILE_URL,
            "terms_url": PAGE,
            "terms_summary": (
                "CDFI Fund (U.S. Treasury) list of the census tracts designated as Qualified "
                "Opportunity Zones in 2018 (updated 2018-12-14; the official list is IRS "
                "Notice 2018-48 as amplified by Notice 2019-42, checked identical). U.S. "
                "government data, public domain, free, no login. cdfifund.gov robots.txt "
                "allows / except /search/."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (fixtures: the first N rows); state (fixtures: one state's rows, by
        the 2-digit FIPS prefix of the tract)."""
        p = request.params
        resp = self.client.get(FILE_URL)
        if resp.status != 200 or not resp.content.startswith(b"PK"):
            raise QozError(f"{FILE_URL}: HTTP {resp.status} ({resp.content_type}); not a workbook")
        rows = list_rows(resp.content)
        if p.get("state"):
            rows = [r for r in rows if r.get(HEADER, "").startswith(p["state"])]
        if p.get("limit"):
            rows = rows[: int(p["limit"])]
        return Fetched(self.source_id, FILE_URL, resp.retrieved_at, 200,
                       canonical_json({"url": FILE_URL, "rows": rows}),
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        seen: set[str] = set()
        for r in sorted(json.loads(fetched.content).get("rows") or [], key=canonical_json):
            geoid = r.get(HEADER, "")
            if len(geoid) == 10 and geoid.isdigit():  # a sheet that dropped a leading zero
                geoid = "0" + geoid
            if not re.fullmatch(r"\d{11}", geoid) or geoid in seen:
                continue
            seen.add(geoid)
            on = listed_on(geoid)
            name = ", ".join(x for x in (r.get("County"), r.get("State")) if x) or None
            ctx = RecordContext(fetched, geoid[:5], f"{VINTAGE}:{geoid}", "qoz_tract", r)
            yield ctx.source_record()
            common = {"geo_type": "tract", "geoid": geoid, "geo_name": name,
                      "period_start": on, "period_end": on, "vintage": VINTAGE,
                      "dataset": DATASET}  # fmt: skip
            yield area_fact(ctx, measure="qoz_designated", unit="flag", value=1.0,
                            variable=HEADER, **common)  # fmt: skip
            contiguous = TRACT_TYPES.get(r.get("Tract Type", ""))
            if contiguous is not None:
                yield area_fact(ctx, measure="qoz_contiguous_tract", unit="flag",
                                value=contiguous, variable="Tract Type", **common)  # fmt: skip
            end = acs_end_year(r.get("ACS Data Source"))
            if end is not None:
                yield area_fact(ctx, measure="qoz_eligibility_acs_end_year", unit="year",
                                value=float(end), variable="ACS Data Source",
                                **common)  # fmt: skip

    def health(self) -> HealthReport:
        """Live: the CDFI Fund page still links the spreadsheet."""
        now = datetime.now(UTC)
        try:
            resp = self.client.get(PAGE)
        except OSError as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        name = FILE_URL.rsplit("/", 1)[1]
        ok = resp.status == 200 and name.encode() in resp.content
        return HealthReport(self.source_id, ok, now, f"HTTP {resp.status}", (name,) if ok else ())
