"""EPA ECHO Exporter: every facility ECHO tracks (CAA, CWA, RCRA, SDWA, TRI, GHG), one row per
FRS registry id, with its street address and coordinates (audit H7; owner approved
2026-12-10, docs/epa_site_parcel_proposal.md).

Each facility becomes one environmental_site (program 'echo', site_uid us.epa.frs:<registry
id>) at its address: program_id lists the programs the facility is tracked under (CAA, CWA,
SDWA, RCRA, TRI, GHG flags), status is ECHO's compliance status, status_on the date of its
latest formal enforcement action. Penalties, inspection dates and permit types stay in the
source record. A run ties a site to a parcel only by the street address
(equity.matching.environmental_sites).

Source: https://echo.epa.gov/tools/data-downloads (ECHO Exporter, echo_exporter.zip, about
392 MB, updated weekly). Columns: echo_exporter_columns_7-16-2025_0.xlsx on the same page.
echo.epa.gov robots.txt (read 2026-12-10) disallows search and report paths, not
/tools/data-downloads or /files/echodownloads/, and asks for a 10-second crawl delay.
The page puts no terms on the file ("can be downloaded and used for many different
functions"); EPA's disclaimers page says EPA geospatial data is public domain by default.

The zip is streamed to data/work/us.epa.echo.exporter/ once and re-read for each state
partition (equity.adapters.federal.bulk_zip).
"""

from __future__ import annotations

import csv
import json
import zipfile
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_files import jurisdiction, scrub_json
from equity.adapters.federal.bulk_zip import DownloadClient, file_time, locate_zip, member_lines
from equity.adapters.federal.fcc_uls import OTHER, state_partition, us_states
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address

PAGE = "https://echo.epa.gov/tools/data-downloads"
URL = "https://echo.epa.gov/files/echodownloads/echo_exporter.zip"
CHECKED_ON = "2026-12-10"
KEEP = ("REGISTRY_ID", "FAC_NAME", "FAC_STREET", "FAC_CITY", "FAC_STATE", "FAC_ZIP",
        "FAC_COUNTY", "FAC_FIPS_CODE", "FAC_LAT", "FAC_LONG", "FAC_ACTIVE_FLAG",
        "FAC_COMPLIANCE_STATUS", "FAC_SNC_FLG", "FAC_DATE_LAST_INSPECTION",
        "FAC_FORMAL_ACTION_COUNT", "FAC_DATE_LAST_FORMAL_ACTION", "FAC_TOTAL_PENALTIES",
        "FAC_DATE_LAST_PENALTY", "AIR_FLAG", "NPDES_FLAG", "SDWIS_FLAG", "RCRA_FLAG",
        "TRI_FLAG", "GHG_FLAG", "RCRA_PERMIT_TYPES", "FEC_CASE_IDS", "FEC_TOTAL_PENALTIES",
        "DFR_URL")  # fmt: skip
# Program flag -> the program's name in program_id.
PROGRAMS = (("AIR_FLAG", "CAA"), ("NPDES_FLAG", "CWA"), ("SDWIS_FLAG", "SDWA"),
            ("RCRA_FLAG", "RCRA"), ("TRI_FLAG", "TRI"), ("GHG_FLAG", "GHG"))  # fmt: skip


def _text(value: Any) -> str | None:
    s = " ".join(str(value).split()) if value is not None else ""
    return s or None


def day(value: Any, today: date) -> date | None:
    """'07/14/2024' (or '2024-07-14') -> date; blank, impossible or future dates -> None."""
    s = str(value or "").strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, fmt).replace(tzinfo=UTC).date()
        except ValueError:
            continue
        return d if d <= today else None
    return None


def coordinate(value: Any, bound: float) -> float | None:
    try:
        v = float(str(value).strip())
    except ValueError:
        return None
    return v if -bound <= v <= bound and v != 0.0 else None


def exporter_member(path: Path) -> str:
    """The zip's CSV member (ECHO_EXPORTER.csv)."""
    with zipfile.ZipFile(path) as zf:
        names = [i.filename for i in zf.infolist() if i.filename.lower().endswith(".csv")]
    named = [n for n in names if "EXPORTER" in n.upper()]
    if len(named) == 1 or len(names) == 1:
        return (named or names)[0].rsplit("/", 1)[-1]
    raise RuntimeError(f"{path.name}: expected one exporter CSV, found {names}")


class EPAEchoExporter(Adapter):
    source_id: ClassVar[str] = "us.epa.echo.exporter"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    # Mostly businesses, but a facility can be named for a person at a home address.
    pii_fields: ClassVar[tuple[str, ...]] = ("FAC_NAME", "FAC_STREET")
    max_age_s: ClassVar[float] = 6 * 24 * 3600.0  # a weekly file; one build reuses one download

    def __init__(self, client: DownloadClient | None = None) -> None:
        # robots.txt: Crawl-delay 10.
        self.client = client or DownloadClient(min_interval_s=10.0, timeout_s=3600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "environmental",
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": URL,
            "terms_url": PAGE,
            "terms_summary": (
                "EPA ECHO Exporter (echo_exporter.zip, about 392 MB, weekly): every facility "
                "ECHO tracks, with address, coordinates and compliance summary. Free, no "
                "login, no terms on the file; EPA's disclaimers page calls EPA geospatial "
                "data public domain by default. echo.epa.gov robots.txt allows "
                "/tools/data-downloads and /files/echodownloads/ with Crawl-delay 10."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for st in (*us_states(), OTHER):
            yield {"state": st}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: state (a partition); limit (fixtures: the first `limit` facilities);
        path (a hand-saved zip, read instead of downloading)."""
        p = request.params
        state = p.get("state", "")
        if state != OTHER and state not in us_states():
            raise ValueError(f"unknown state partition {state!r}")
        limit = int(p["limit"]) if "limit" in p else None
        path, url, status = locate_zip(self.client, self.source_id, URL, p, self.max_age_s)
        rows = []
        for r in csv.DictReader(member_lines(path, exporter_member(path))):
            if state_partition(r.get("FAC_STATE")) != state:
                continue
            rows.append({k: (r.get(k) or "").strip() or None for k in KEEP if k in r})
            if limit is not None and len(rows) >= limit:
                break
        body = {"url": url, "state": state, "rows": rows}
        return Fetched(self.source_id, f"{url}#state={state}", file_time(path), status,
                       canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names become TESTOWNER pseudonyms, street lines <n> TEST ST; coordinates are cut
        to two decimals (about a kilometre)."""
        data = json.loads(scrub_json(content, ("FAC_NAME",), ("FAC_STREET",)))
        for r in data.get("rows") or []:
            for col in ("FAC_LAT", "FAC_LONG"):
                v = coordinate(r.get(col), 180.0)
                r[col] = None if v is None else f"{v:.2f}"
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        seen: set[str] = set()
        for r in sorted(data.get("rows") or [], key=canonical_json):
            registry = _text(r.get("REGISTRY_ID"))
            if registry is None or registry in seen:
                continue
            seen.add(registry)
            ctx = RecordContext(fetched, jurisdiction(_text(r.get("FAC_STATE"))), registry,
                                "echo_facility", r)  # fmt: skip
            yield ctx.source_record()
            z = (_text(r.get("FAC_ZIP")) or "")[:5]
            zip5 = z if z.isdigit() and len(z) == 5 else None
            addr = normalized_address(_text(r.get("FAC_STREET")), _text(r.get("FAC_CITY")),
                                      _text(r.get("FAC_STATE")), zip5)  # fmt: skip
            if addr is not None:
                yield NormalizedRow("address", addr)
            programs = [name for flag, name in PROGRAMS if r.get(flag) == "Y"]
            yield ctx.fact(
                "environmental_site", site_uid=f"us.epa.frs:{registry}", program="echo",
                registry_id=registry, program_id="; ".join(programs) or None,
                name=_text(r.get("FAC_NAME")),
                address_id=None if addr is None else addr["address_id"],
                status=_text(r.get("FAC_COMPLIANCE_STATUS")),
                status_on=day(r.get("FAC_DATE_LAST_FORMAL_ACTION"), today),
                lat=coordinate(r.get("FAC_LAT"), 90.0), lon=coordinate(r.get("FAC_LONG"), 180.0),
            )  # fmt: skip

    def health(self) -> HealthReport:
        """The data-downloads page links the exporter zip."""
        now = datetime.now(UTC)
        try:
            resp = self.client.get(PAGE)
        except (OSError, RuntimeError) as exc:  # RuntimeError: robots.txt AccessDenied
            return HealthReport(self.source_id, False, now, repr(exc))
        listed = resp.status == 200 and b"echo_exporter.zip" in resp.content
        return HealthReport(self.source_id, listed, now,
                            f"status={resp.status} listed={listed}")  # fmt: skip
