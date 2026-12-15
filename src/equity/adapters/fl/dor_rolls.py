"""Florida Department of Revenue property tax roll files, per county: NAL, SDF and NAP.

Property appraisers submit three roll files to DOR Property Tax Oversight each year
(preliminary July 1, initial final in October, final after the value adjustment board), and
DOR publishes the current version of each, free and with no login, on its data portal
(floridarevenue.com/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx): "There are
no restrictions on the use of tax rolls or public records unless specified here: Ch. 119,
F.S."; owner records exempt under s. 119.071 F.S. are already removed by DOR. Each county's
file is one zip holding one comma-delimited CSV with a header row; the fields are defined in
DOR's "2026 User's Guide, Department Property Tax Data Files" (NAL fields 1-167, SDF 1-23,
NAP 1-36). Zips sit in Tax Roll Data Files/<NAL|SDF|NAP>/<year><F|P>/ as '<County> <CO_NO>
<Final|Preliminary> <NAL|SDF|TPP> <year>.zip'; the folders are listed through the portal
site's own SharePoint REST endpoint (the page's file browser reads the same folders), and a
county's newest final file wins over its preliminary one.

Three sources, one partition per county (DOR county number CO_NO 11-77, mapped to FIPS with
config/states/fl.yaml's code_map, so every key below is the one fl.statewide.parcels uses):

  fl.dor.nal  real property roll (Name-Address-Legal): one parcel per row. parcel (situs
              PHY_ADDR1/2, PHY_CITY, PHY_ZIPCD; land use DOR_UC), the owner OWN_NAME as party
              with the mailing address OWN_ADDR1/2, OWN_CITY, OWN_STATE, OWN_ZIPCD,
              owner_snapshot (deed OR_BOOK1/OR_PAGE1), and parcel_assessment for ASMNT_YR
              (valid from Jan 1): appraised_land LND_VAL, appraised_total JV (just value),
              assessed_value AV_SD (school-district assessed value), homestead true when the
              parcel has a Save Our Homes homestead just value (JV_HMSTD) or a homestead
              exemption (EXMPT_01) above zero, false when both are blank or zero (the guide:
              "left blank if not applicable"). parcel_uid '<FIPS5>-<PARCEL_ID>' (upper case,
              no whitespace), e.g. '12077-0061S5W00083024'.
  fl.dor.sdf  sale data file: one row per parcel per sale, no grantor or grantee names. The
              rows of one recorded deed (same clerk instrument number, or same OR book and
              page: a multi-parcel sale) are one DEED instrument (LAND_CONTRACT for
              qualification code 21, contract or agreement for deed) with SALE_PRC (from
              the documentary stamps) as consideration, recorded_on the first day of
              SALE_YR/SALE_MO (the file gives no day), the qualification and vacant/improved
              codes in doc_type_raw, and an instrument_parcel link to each parcel. Rows with
              neither reference are one sale each, keyed by SALE_ID_CD and parcel (the sale
              id is not unique in every county: Miami-Dade reuses 80 codes over 125,117 rows).
  fl.dor.nap  tangible personal property roll (Name-Address-Property): one business account
              per row (ACCT_ID). The owner OWN_NAM is a party with the mailing address
              OWN_ADDR, OWN_CITY, OWN_STATE, OWN_ZIPCD (and the fiduciary FIDU_NAME, when a
              county gives one, with FIDU_ADDR...). An owner whose name carries an entity
              form (LLC, INC, ...) also gets a business row (sos_id FL-DOR-TPP:<FIPS5>-<ACCT_ID>,
              principal address = the property's location PHY_ADDR, PHY_CITY, PHY_ZIPCD;
              mailing address = the owner's) with the owner, and the fiduciary, as
              business_role 'other' (titles OWNER, FIDUCIARY), as the FCC ULS licensees are.

Nothing is held whole in memory: a county zip is streamed to data/work/<source_id>/ once
(DownloadClient, cached 20 hours) and its CSV is read row by row. NAL and NAP counties are
cut into windows of rows ({county, rows: 'lo-hi'}, the last window open-ended), sized from
the zip's listed length with a deliberately low bytes-per-row figure, so a window rarely
holds more than window_rows rows and an extra trailing window is simply empty; a build that
reads one county's windows in order continues one open reader instead of re-reading the
file. SDF counties are one partition each, since the rows of a multi-parcel deed are spread
over the file. fetch() returns JSON {file, member, url, county, rows_from, rows_to, rows}
with only the columns read below (non-empty values). Parameters: county (CO_NO), rows,
limit (fixtures: at most that many rows), path (a hand-saved zip, read instead of
downloading). A file the portal does not list can also be saved by hand to
data/manual/<source_id>/<its URL-encoded name>.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.building import parcel_facts
from equity.adapters.federal.bulk_zip import DownloadClient, file_time, is_zip, locate_zip
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import (
    STATES_DIR,
    load_config,
    norm_parcel_id,
    normalized_address,
)
from equity.geo import County, county_by_fips
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

SITE = "https://floridarevenue.com"
PORTAL = SITE + "/property/Pages/DataPortal_RequestAssessmentRollGISData.aspx"
WEB = "/property/dataportal"
ROLLS = WEB + "/Documents/PTO Data Portal/Tax Roll Data Files"
GUIDE = (SITE + WEB + "/Documents/PTO%20Data%20Portal/User%20Guides/2026%20Users%20guide%20and"
         "%20quick%20reference/2026_NAL_SDF_NAP_Users_Guide.pdf")  # fmt: skip
CHECKED_ON = "2026-12-01"
TERMS = (
    "Florida Department of Revenue, Property Tax Oversight data portal: county assessment "
    "roll files (NAL, SDF, NAP) as zipped CSV, free, no login, form or fee. The portal page "
    "(read 2026-12-01): 'There are no restrictions on the use of tax rolls or public records "
    "unless specified here: Ch. 119, F.S.'; the published files 'do not contain confidential "
    "records, such as social security numbers and the records of property owners exempt from "
    "public records disclosure under section 119.071'. Only the current roll of each type is "
    "posted; prior years are by request. floridarevenue.com/robots.txt answers 200; for * it "
    "disallows only /Forms_library/20*, /dor/*, */Lists/* and seasonal campaign pages, so "
    "/property/dataportal/ (documents and the folder listing) is allowed. Field layout: "
    "DOR 2026 User's Guide for Department Property Tax Data Files."
)
FILE_NAME = re.compile(r"^(?P<county>.+?) (?P<co>\d{2}) (?P<stage>Final|Preliminary) "
                       r"(?P<label>NAL|SDF|TPP) (?P<year>\d{4})\.zip$", re.IGNORECASE)  # fmt: skip
FOLDER = re.compile(r"^(?P<year>\d{4})(?P<stage>[FP])$", re.IGNORECASE)
ATOM = "{http://www.w3.org/2005/Atom}"
META = "{http://schemas.microsoft.com/ado/2007/08/dataservices/metadata}"


@cache
def county_numbers() -> dict[str, str]:
    """DOR county number ('11'..'77') -> 3-digit FIPS, from fl.statewide.parcels' own config
    (config/states/fl.yaml county.code_map), so both sources key parcels identically."""
    spec = load_config(STATES_DIR / "fl.yaml").county
    return {str(k): str(v) for k, v in dict(spec["code_map"]).items()}


def county_of(co_no: str) -> County:
    """'49' -> Liberty County (12077). KeyError for a number outside 11-77."""
    return county_by_fips("FL", county_numbers()[co_no])


def co_number(value: Any) -> str:
    """'49', 49 or '049' -> '49'; ValueError for anything that is not a DOR county number."""
    text = str(value or "").strip().lstrip("0")
    if text not in county_numbers():
        raise ValueError(f"not a Florida DOR county number: {value!r}")
    return text


def sp_entries(xml: bytes) -> list[dict[str, str]]:
    """The entries of a SharePoint REST (OData Atom) listing as {property: text}. A listing
    never declares a DTD, so one that does is refused (no entity expansion)."""
    if b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise ValueError("listing declares a DTD; refused")
    root = ET.fromstring(xml)  # noqa: S314 - DTDs refused above; the DOR portal's own listing
    out: list[dict[str, str]] = []
    for entry in root.iter(f"{ATOM}entry"):
        props = entry.find(f"{ATOM}content/{META}properties")
        if props is not None:
            out.append({child.tag.rsplit("}", 1)[-1]: child.text or "" for child in props})
    return out


def listing_url(folder: str, what: str) -> str:
    """REST listing of a portal folder's Files or Folders."""
    path = urllib.parse.quote(folder, safe="/")
    return f"{SITE}{WEB}/_api/web/GetFolderByServerRelativeUrl('{path}')/{what}"


@dataclass(frozen=True)
class RollFile:
    county: str  # DOR county number
    name: str  # 'Liberty 49 Final NAL 2026.zip'
    url: str
    year: int
    final: bool
    size: int  # bytes, as listed


def pick_files(label: str, folders: Mapping[str, list[dict[str, str]]]) -> dict[str, RollFile]:
    """{county number: its current file} from {folder name: file entries}: folders newest
    year first and, within a year, final (F) before preliminary (P); the first file found
    for a county wins."""
    ranked = sorted(((int(m["year"]), m["stage"].upper() == "F", name)
                     for name in folders if (m := FOLDER.match(name))), reverse=True)  # fmt: skip
    out: dict[str, RollFile] = {}
    for _year, _final, folder in ranked:
        for e in sorted(folders[folder], key=lambda e: e.get("Name", "")):
            m = FILE_NAME.match(e.get("Name", ""))
            if m is None or m["label"].upper() != label or m["co"] not in county_numbers():
                continue
            if m["co"] in out:
                continue
            url = SITE + urllib.parse.quote(e.get("ServerRelativeUrl", ""), safe="/")
            size = int(e["Length"]) if e.get("Length", "").isdigit() else 0
            out[m["co"]] = RollFile(m["co"], e["Name"], url, int(m["year"]),
                                    m["stage"].lower() == "final", size)  # fmt: skip
    return out


def row_window(value: str | None) -> tuple[int, int | None]:
    """'0-25000' -> (0, 25000); '25000-' -> (25000, None); None -> (0, None)."""
    if not value:
        return 0, None
    m = re.fullmatch(r"(\d+)-(\d*)", value.strip())
    if m is None:
        raise ValueError(f"rows must look like 'lo-hi' or 'lo-': {value!r}")
    lo, hi = int(m[1]), (int(m[2]) if m[2] else None)
    if hi is not None and hi < lo:
        raise ValueError(f"empty row window {value!r}")
    return lo, hi


class RollReader:
    """Forward-only reader over the one CSV member of a roll zip, counting data rows (blank
    lines are not rows). Reused while requests move forward through the same file."""

    def __init__(self, path: Path) -> None:
        st = path.stat()
        self.key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
        self.zf = zipfile.ZipFile(path)
        members = sorted(n for n in self.zf.namelist() if n.lower().endswith(".csv"))
        if not members:
            self.zf.close()
            raise RuntimeError(f"{path.name}: no .csv member")
        self.member = members[0].rsplit("/", 1)[-1]
        raw = self.zf.open(members[0])
        self.text = io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline="")
        self.reader = csv.reader(self.text)
        self.header = [h.strip() for h in next(self.reader, [])]
        self.pos = 0
        self.done = False

    def take(self, lo: int, hi: int | None) -> list[dict[str, str]]:
        """Rows lo (inclusive) to hi (exclusive, None: to the end) as {column: text}."""
        out: list[dict[str, str]] = []
        while not self.done and (hi is None or self.pos < hi):
            cells = next(self.reader, None)
            if cells is None:
                self.close()
                break
            if not any(c.strip() for c in cells):
                continue
            if self.pos >= lo:
                out.append(dict(zip(self.header, cells, strict=False)))
            self.pos += 1
        return out

    def close(self) -> None:
        self.done = True
        self.text.close()
        self.zf.close()


def _text(value: Any) -> str | None:
    s = " ".join(str(value or "").split())
    return s or None


def _zip5(value: Any) -> str | None:
    z = str(value or "").strip()
    return z[:5] if len(z) >= 5 and z[:5].isdigit() else None


def _money(value: Any) -> str | None:
    """A whole-dollar roll amount as '123.00'; blank, negative or unreadable -> None."""
    try:
        d = Decimal(str(value or "").replace(",", "").strip())
    except InvalidOperation:
        return None
    return None if d < 0 else str(d.quantize(Decimal("0.01")))


def _positive(value: Any) -> bool:
    m = _money(value)
    return m is not None and Decimal(m) > 0


def _year(value: Any) -> int | None:
    text = str(value or "").strip()
    return int(text) if re.fullmatch(r"\d{4}", text) and 1800 <= int(text) <= 2200 else None


def _address(lines: list[Any], city: Any, state: Any, zipc: Any) -> dict[str, Any] | None:
    street = " ".join(t for t in (_text(x) for x in lines) if t) or None
    return normalized_address(street, _text(city), _text(state), _zip5(zipc))


class FloridaDORRoll(Adapter):
    """One DOR roll type, one county per partition (NAL and NAP cut into row windows)."""

    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    url: ClassVar[str] = PORTAL  # equity.lake groups builds by this host
    roll: ClassVar[str]  # portal folder: NAL | SDF | NAP
    label: ClassVar[str]  # in the file name: NAL | SDF | TPP
    title: ClassVar[str]
    keep: ClassVar[tuple[str, ...]]  # columns kept in the fetched JSON
    pii_fields: ClassVar[tuple[str, ...]] = ()
    window_rows: ClassVar[int | None] = None  # None: one partition per county
    min_row_bytes: ClassVar[int] = 40  # low estimate of zipped bytes per row
    max_age_s: ClassVar[float] = 20 * 3600.0  # one build reuses one download

    def __init__(self, client: DownloadClient | None = None) -> None:
        self.client = client or DownloadClient(min_interval_s=2.0, timeout_s=900.0)
        self._files: dict[str, RollFile] | None = None
        self._reader: RollReader | None = None

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": "12",
            "access_method": self.access_method,
            "base_url": PORTAL,
            "terms_url": PORTAL,
            "terms_summary": f"{self.title}. {TERMS} {GUIDE}",
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    # -- listing and partitions -----------------------------------------------------------
    def roll_files(self, refresh: bool = False) -> dict[str, RollFile]:
        """{county number: current file}, read from the portal's folder listing once."""
        if self._files is None or refresh:
            base = f"{ROLLS}/{self.roll}"
            folders = [e.get("Name", "") for e in self._list(base, "Folders")]
            listed = {f: self._list(f"{base}/{f}", "Files") for f in folders if FOLDER.match(f)}
            self._files = pick_files(self.label, listed)
        return self._files

    def _list(self, folder: str, what: str) -> list[dict[str, str]]:
        url = listing_url(folder, what)
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} listing {folder}")
        return sp_entries(resp.content)

    def partitions(self) -> Iterator[dict[str, str]]:
        for co, f in sorted(self.roll_files().items()):
            if not self.window_rows:
                yield {"county": co}
                continue
            n = max(1, math.ceil(f.size / (self.window_rows * self.min_row_bytes)))
            for i in range(n):
                hi = "" if i == n - 1 else str((i + 1) * self.window_rows)
                yield {"county": co, "rows": f"{i * self.window_rows}-{hi}"}

    # -- fetch ----------------------------------------------------------------------------
    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        co = co_number(p.get("county"))
        lo, hi = row_window(p.get("rows"))
        if p.get("limit"):
            cap = lo + int(p["limit"])
            hi = cap if hi is None else min(hi, cap)
        if p.get("path"):
            path = Path(p["path"])
            if not is_zip(path):
                raise RuntimeError(f"{path}: not a zip file")
            name, url, status = path.name, path.resolve().as_uri(), None
        else:
            f = self.roll_files().get(co)
            if f is None:
                raise RuntimeError(f"{self.source_id}: the portal lists no file for county {co}")
            path, url, status = locate_zip(self.client, self.source_id, f.url, {},
                                           self.max_age_s)  # fmt: skip
            name = f.name
        member, rows = self.rows_between(path, lo, hi)
        keep = self.keep
        kept = [{k: v.strip() for k in keep if (v := row.get(k) or "").strip()} for row in rows]
        body = {"file": name, "member": member, "url": url, "county": co, "rows_from": lo,
                "rows_to": hi, "rows": kept}  # fmt: skip
        window = f"&rows={lo}-{'' if hi is None else hi}" if p.get("rows") or p.get("limit") else ""
        return Fetched(self.source_id, f"{url}#county={co}{window}", file_time(path), status,
                       canonical_json(body), "application/json")  # fmt: skip

    def rows_between(self, path: Path, lo: int, hi: int | None) -> tuple[str, list[dict[str, str]]]:
        """Rows [lo, hi) of the zip's CSV, continuing the open reader when the request starts
        at or after where it stopped (a build reads a county's windows in order)."""
        st = path.stat()
        key = (str(path.resolve()), st.st_mtime_ns, st.st_size)
        r = self._reader
        if r is not None and r.key == key and r.done and lo >= r.pos:
            return r.member, []  # past the end: a trailing window the size estimate added
        if r is None or r.key != key or r.pos > lo or r.done:
            if r is not None and not r.done:
                r.close()
            r = self._reader = RollReader(path)
        return r.member, r.take(lo, hi)

    # -- normalize ------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        county = county_of(co_number(data.get("county")))
        yield from self.records(fetched, county, list(data.get("rows") or []))

    def records(
        self, fetched: Fetched, county: County, rows: list[dict[str, Any]]
    ) -> Iterator[NormalizedRow]:
        raise NotImplementedError

    def health(self) -> HealthReport:
        """Up when the portal lists this roll's file for at least 60 of the 67 counties (no
        zip is downloaded)."""
        now = datetime.now(UTC)
        try:
            files = self.roll_files(refresh=True)
        except (OSError, RuntimeError, ValueError, ET.ParseError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        years = sorted({f.year for f in files.values()})
        ok = len(files) >= 60
        detail = f"{len(files)} county files listed, years {years}"
        return HealthReport(self.source_id, ok, now, detail if not ok else "ok " + detail,
                            rows=len(files))  # fmt: skip


def _first(rows: list[dict[str, Any]]) -> dict[str, Any]:
    return min(rows, key=canonical_json)


class FloridaDORNAL(FloridaDORRoll):
    """fl.dor.nal: the real property roll (owners, mailing and situs addresses, values,
    homestead)."""

    source_id: ClassVar[str] = "fl.dor.nal"
    roll: ClassVar[str] = "NAL"
    label: ClassVar[str] = "NAL"
    title: ClassVar[str] = "Florida DOR real property assessment roll (NAL), per county"
    keep: ClassVar[tuple[str, ...]] = (
        "CO_NO", "PARCEL_ID", "FILE_T", "ASMNT_YR", "DOR_UC", "PA_UC", "JV", "AV_SD", "AV_NSD",
        "TV_SD", "TV_NSD", "JV_HMSTD", "AV_HMSTD", "LND_VAL", "EXMPT_01", "EXMPT_02",
        "APP_STAT", "QUAL_CD1", "SALE_PRC1", "SALE_YR1", "SALE_MO1", "OR_BOOK1", "OR_PAGE1",
        "CLERK_NO1", "OWN_NAME", "OWN_ADDR1", "OWN_ADDR2", "OWN_CITY", "OWN_STATE",
        "OWN_ZIPCD", "OWN_STATE_DOM", "PHY_ADDR1", "PHY_ADDR2", "PHY_CITY", "PHY_ZIPCD",
        "ALT_KEY", "STATE_PAR_ID", "ACT_YR_BLT", "EFF_YR_BLT", "TOT_LVG_AREA", "NO_BULDNG",
        "NO_RES_UNTS", "LND_SQFOOT", "CENSUS_BK",
    )  # fmt: skip
    # Situs lines are often the owner's home: pseudonymized in fixtures like the mailing lines.
    pii_fields: ClassVar[tuple[str, ...]] = ("OWN_ADDR1", "OWN_ADDR2", "OWN_NAME", "PHY_ADDR1",
                                             "PHY_ADDR2")  # fmt: skip
    window_rows: ClassVar[int | None] = 25_000
    min_row_bytes: ClassVar[int] = 40  # Liberty 2026F: 78 bytes zipped per row

    def records(
        self, fetched: Fetched, county: County, rows: list[dict[str, Any]]
    ) -> Iterator[NormalizedRow]:
        observed = fetched.retrieved_at.astimezone(UTC).date()
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            pid = _text(r.get("PARCEL_ID"))
            if pid is not None:
                groups.setdefault(norm_parcel_id(pid), []).append(r)
        for local_id in sorted(groups):
            a = _first(groups[local_id])  # a duplicated parcel row: one wins, deterministically
            uid = f"{county.fips5}-{local_id}"
            ctx = RecordContext(fetched, county.fips5, local_id, "parcel", a)
            yield ctx.source_record()
            situs = _address([a.get("PHY_ADDR1"), a.get("PHY_ADDR2")], a.get("PHY_CITY"), "FL",
                             a.get("PHY_ZIPCD"))  # fmt: skip
            if situs is not None:
                yield NormalizedRow("address", situs)
            yield ctx.fact("parcel", parcel_uid=uid, parid_raw=local_id,
                           situs_address_id=situs["address_id"] if situs else None,
                           land_use_code=_text(a.get("DOR_UC")), land_use_desc=None,
                           zoning=None,
                           **parcel_facts(roll_year=_year(a.get("ASMNT_YR")),
                                          year_built_raw=a.get("ACT_YR_BLT"),
                                          effective_year_built_raw=a.get("EFF_YR_BLT"),
                                          living_sqft_raw=a.get("TOT_LVG_AREA"),
                                          building_count_raw=a.get("NO_BULDNG"),
                                          residential_units_raw=a.get("NO_RES_UNTS"),
                                          land_sqft_raw=a.get("LND_SQFOOT"),
                                          census_block_raw=a.get("CENSUS_BK")))  # fmt: skip
            name = _text(a.get("OWN_NAME"))
            if name is not None:
                addr = _address([a.get("OWN_ADDR1"), a.get("OWN_ADDR2")], a.get("OWN_CITY"),
                                a.get("OWN_STATE"), a.get("OWN_ZIPCD"))  # fmt: skip
                if addr is not None:
                    yield NormalizedRow("address", addr)
                nc = classify(name)
                party_id = stable_id(self.source_id, uid, "owner", "1", clean(name))
                yield ctx.fact("party", party_id=party_id, raw_name=name,
                               party_kind=nc.party_kind, org_form=nc.org_form,
                               org_name_norm=nc.org_name_norm,
                               address_id=addr["address_id"] if addr else None)  # fmt: skip
                yield ctx.fact("owner_snapshot", parcel_uid=uid, owner_seq=1, party_id=party_id,
                               deed_book=_text(a.get("OR_BOOK1")),
                               deed_page=_text(a.get("OR_PAGE1")), owner_type=None,
                               observed_on=observed)  # fmt: skip
            year = _year(a.get("ASMNT_YR"))
            values = {"appraised_land": _money(a.get("LND_VAL")), "appraised_bldg": None,
                      "appraised_total": _money(a.get("JV")),
                      "assessed_value": _money(a.get("AV_SD"))}  # fmt: skip
            if year is not None and any(values.values()):
                homestead = _positive(a.get("JV_HMSTD")) or _positive(a.get("EXMPT_01"))
                yield ctx.fact("parcel_assessment", parcel_uid=uid, tax_year=year,
                               valid_from=date(year, 1, 1), homestead=homestead,
                               **values)  # fmt: skip


# Qualification code 21: "Contract for Deed; Agreement for Deed".
LAND_CONTRACT_CODES = frozenset({"21"})
VACANT_IMPROVED = {"V": "VACANT", "I": "IMPROVED"}


def sale_key(r: Mapping[str, Any]) -> str | None:
    """The recorded document a sale row names: 'CLERK <number>', 'OR <book>/<page>', or, with
    neither, 'SALE <sale id> <parcel>' (that row alone); None without a parcel."""
    pid = _text(r.get("PARCEL_ID"))
    if pid is None:
        return None
    clerk = _text(r.get("CLERK_NO"))
    book, page = _text(r.get("OR_BOOK")), _text(r.get("OR_PAGE"))
    if clerk:
        return f"CLERK {clerk}"
    if book and page:
        return f"OR {book}/{page}"
    return f"SALE {_text(r.get('SALE_ID_CD')) or ''} {norm_parcel_id(pid)}"


def sale_month(r: Mapping[str, Any]) -> date | None:
    year, month = _year(r.get("SALE_YR")), str(r.get("SALE_MO") or "").strip()
    if year is None or not month.isdigit() or not 1 <= int(month) <= 12:
        return None
    return date(year, int(month), 1)


class FloridaDORSDF(FloridaDORRoll):
    """fl.dor.sdf: the sale data file (sales with prices and deed references, no names)."""

    source_id: ClassVar[str] = "fl.dor.sdf"
    roll: ClassVar[str] = "SDF"
    label: ClassVar[str] = "SDF"
    title: ClassVar[str] = "Florida DOR sale data file (SDF), per county; no party names"
    keep: ClassVar[tuple[str, ...]] = (
        "CO_NO", "PARCEL_ID", "ASMNT_YR", "DOR_UC", "SALE_ID_CD", "SAL_CHG_CD", "VI_CD",
        "OR_BOOK", "OR_PAGE", "CLERK_NO", "QUAL_CD", "SALE_YR", "SALE_MO", "SALE_PRC",
        "MULTI_PAR_SAL", "STATE_PARCEL_ID",
    )  # fmt: skip

    def records(
        self, fetched: Fetched, county: County, rows: list[dict[str, Any]]
    ) -> Iterator[NormalizedRow]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            key = sale_key(r)
            if key is not None and sale_month(r) is not None:
                groups.setdefault(key, []).append(r)
        for key in sorted(groups):
            group = sorted(groups[key], key=canonical_json)
            first = group[0]
            recorded = min(d for d in (sale_month(r) for r in group) if d is not None)
            ctx = RecordContext(fetched, county.fips5, key, "sale",
                                first if len(group) == 1 else {"rows": group})  # fmt: skip
            uid = stable_id(self.source_id, county.fips5, key)
            qual = _text(first.get("QUAL_CD"))
            vi = VACANT_IMPROVED.get((_text(first.get("VI_CD")) or "").upper())
            raw_type = " ".join(x for x in ("SALE", f"QUAL {qual}" if qual else None, vi) if x)
            price = _money(first.get("SALE_PRC"))
            if price is not None and Decimal(price) <= 0:
                price = None
            clerk = _text(first.get("CLERK_NO"))
            book, page = _text(first.get("OR_BOOK")), _text(first.get("OR_PAGE"))
            has_book = bool(book and page)
            yield ctx.source_record()
            yield ctx.fact(
                "instrument", instrument_uid=uid,
                instrument_number=clerk or (None if has_book else key),
                book_type="OR" if has_book else None, book=book if has_book else None,
                page=page if has_book else None, doc_type_raw=raw_type,
                doc_type="LAND_CONTRACT" if qual in LAND_CONTRACT_CODES else "DEED",
                recorded_on=recorded, recorded_seq=None, executed_on=None, consideration=price,
                principal_amount=None, max_secured_amount=None, maturity_date=None,
                amount_source="assessor" if price is not None else None, legal_desc_raw=None,
            )  # fmt: skip
            lots = sorted({norm_parcel_id(str(r["PARCEL_ID"])) for r in group})
            for local_id in lots:
                yield ctx.fact("instrument_parcel", instrument_uid=uid,
                               parcel_uid=f"{county.fips5}-{local_id}", method="index_parcel_id",
                               evidence={"source_fields": ["CO_NO", "PARCEL_ID"]})  # fmt: skip


class FloridaDORNAP(FloridaDORRoll):
    """fl.dor.nap: the tangible personal property roll (business accounts, owners and
    addresses)."""

    source_id: ClassVar[str] = "fl.dor.nap"
    roll: ClassVar[str] = "NAP"
    label: ClassVar[str] = "TPP"
    title: ClassVar[str] = ("Florida DOR tangible personal property assessment roll (NAP), "
                            "per county")  # fmt: skip
    keep: ClassVar[tuple[str, ...]] = (
        "CO_NO", "ACCT_ID", "FILE_T", "ASMNT_YR", "NAICS_CD", "JV_TOTAL", "AV_TOTAL",
        "EXMPT_VAL", "TAX_VAL", "OWN_NAM", "OWN_ADDR", "OWN_CITY", "OWN_STATE", "OWN_ZIPCD",
        "OWN_STATE_DOM", "FIDU_NAME", "FIDU_ADDR", "FIDU_CITY", "FIDU_STATE", "FIDU_ZIPCD",
        "FIDU_CD", "PHY_ADDR", "PHY_CITY", "PHY_ZIPCD", "ALT_KEY", "EXMPT", "ACCT_ID_CNG",
    )  # fmt: skip
    pii_fields: ClassVar[tuple[str, ...]] = ("FIDU_ADDR", "FIDU_NAME", "OWN_ADDR", "OWN_NAM",
                                             "PHY_ADDR")  # fmt: skip
    window_rows: ClassVar[int | None] = 50_000
    min_row_bytes: ClassVar[int] = 30  # Miami-Dade 2026F: 41 bytes zipped per row

    def records(
        self, fetched: Fetched, county: County, rows: list[dict[str, Any]]
    ) -> Iterator[NormalizedRow]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            acct = _text(r.get("ACCT_ID"))
            if acct is not None:
                groups.setdefault(acct, []).append(r)
        for acct in sorted(groups):
            a = _first(groups[acct])
            name = _text(a.get("OWN_NAM"))
            if name is None:
                continue
            ctx = RecordContext(fetched, county.fips5, acct, "tpp_account", a)
            yield ctx.source_record()
            mail = _address([a.get("OWN_ADDR")], a.get("OWN_CITY"), a.get("OWN_STATE"),
                            a.get("OWN_ZIPCD"))  # fmt: skip
            site = _address([a.get("PHY_ADDR")], a.get("PHY_CITY"), "FL", a.get("PHY_ZIPCD"))
            seen: set[str] = set()
            for addr in (mail, site):
                if addr is not None and addr["address_id"] not in seen:
                    seen.add(addr["address_id"])
                    yield NormalizedRow("address", addr)
            nc = classify(name)
            year = _year(a.get("ASMNT_YR"))
            valid_from = date(year, 1, 1) if year else fetched.retrieved_at.date()
            sos_id = f"FL-DOR-TPP:{county.fips5}-{acct}"
            business = nc.party_kind == "org"
            if business:
                yield ctx.fact("business", sos_id=sos_id, name=name, org_form=nc.org_form,
                               status=None, formed_on=None, status_date=None,
                               principal_address_id=site["address_id"] if site else None,
                               mailing_address_id=mail["address_id"] if mail else None,
                               valid_from=valid_from, valid_to=None)  # fmt: skip
            owner_id = stable_id(self.source_id, county.fips5, acct, "owner", clean(name))
            yield ctx.fact("party", party_id=owner_id, raw_name=name, party_kind=nc.party_kind,
                           org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                           address_id=mail["address_id"] if mail else None)  # fmt: skip
            if business:
                yield ctx.fact("business_role", sos_id=sos_id, party_id=owner_id, role="other",
                               title="OWNER", valid_from=valid_from, valid_to=None)  # fmt: skip
            fidu = _text(a.get("FIDU_NAME"))
            if fidu is None:
                continue
            faddr = _address([a.get("FIDU_ADDR")], a.get("FIDU_CITY"), a.get("FIDU_STATE"),
                             a.get("FIDU_ZIPCD"))  # fmt: skip
            if faddr is not None and faddr["address_id"] not in seen:
                yield NormalizedRow("address", faddr)
            fc = classify(fidu)
            fidu_id = stable_id(self.source_id, county.fips5, acct, "fiduciary", clean(fidu))
            yield ctx.fact("party", party_id=fidu_id, raw_name=fidu, party_kind=fc.party_kind,
                           org_form=fc.org_form, org_name_norm=fc.org_name_norm,
                           address_id=faddr["address_id"] if faddr else None)  # fmt: skip
            if business:
                yield ctx.fact("business_role", sos_id=sos_id, party_id=fidu_id, role="other",
                               title="FIDUCIARY", valid_from=valid_from,
                               valid_to=None)  # fmt: skip


FL_DOR_ROLLS: tuple[type[FloridaDORRoll], ...] = (FloridaDORNAL, FloridaDORSDF, FloridaDORNAP)
