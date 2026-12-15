"""Texas appraisal districts that post the standard PACS appraisal export on their own website:
Galveston, Guadalupe and Nueces (owners, values, homestead and deed of record per account).

PACS (True Automation, now Harris Govern) districts produce the same "Appraisal Export" the
Travis adapter reads (equity.adapters.tx.travis_cad): one fixed-width record per property and
owner in APPRAISAL_INFO.TXT (PROP.TXT in the short-name form), the run date in
APPRAISAL_HEADER.TXT (APPR_HDR.TXT). These three post layout 8.0.34 (Appraisal Export Layout -
8.0.34.xlsx, version date 01/23/2026: 9,714 characters a record), whose positions for every
field read here are the same as Travis's 8.0.33; members carry the long-name prefix
'<export date>_<dataset id>_' (2026-10-28_003544_APPRAISAL_INFO.TXT). prop_id unpadded is
PROP_ID in tx.statewide.parcels (StratMap) for each county, checked 2026-12-15 on accounts
whose appraised values agree in both.

Differences from Travis, read from the three exports (first ~11,000 records of each):
  deed date   MMDDYYYY without separators ('01262004'), not MM-DD-YYYY
  deed number deed_num holds the recording reference; the volume and page fields mostly repeat
              it ('2019037419' / '2019037419'), hold film codes ('015-30-2550') or text ('SEE
              COMMENT', 'UNRECORDED' / 'DEED'). The deed of record is therefore deed_num alone,
              read as volume/page only when it is written 'volume/page' and the volume and
              page fields say the same (Nueces: '2064/0547'); the volume and page fields are
              used by themselves only when both are plain numbers and deed_num is empty.
  owners      prop_owner_sequence is filler: co-owners are ordered by the PACS owner id
Owners the district withholds under Tax Code 25.025 carry the confidential flag 'T' and a
blank name and address (Nueces), and are loaded as unknown owners, as in Travis.

Each zip is read over Range requests (all three hosts answer them): only APPRAISAL_INFO.TXT and
APPRAISAL_HEADER.TXT are transferred.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import HealthReport
from equity.adapters.http import RangeClient
from equity.adapters.tx.cad_rolls import RemoteZip, mdy, rows_by_key
from equity.adapters.tx.travis_cad import COLUMNS, TravisCadRoll, prop_records, roll_row

INFO = ("APPRAISAL_INFO.TXT", "PROP.TXT")
HEADER = ("APPRAISAL_HEADER.TXT", "APPR_HDR.TXT")


def member_name(names: Iterable[str], long: str, short: str) -> str | None:
    """The member (lower-case base name, as RemoteZip keys them) that is `long` with or
    without the '<date>_<dataset>_' prefix, or `short`; None when there is none. Two matches
    (two datasets in one zip) are an error, never a guess."""
    lo, sh = long.lower(), short.lower()
    found = [n for n in names if n in (lo, sh) or n.endswith("_" + lo)]
    if len(found) > 1:
        raise RuntimeError(f"several {long} members: {sorted(found)}")
    return found[0] if found else None


def pacs_date(v: str | None) -> str | None:
    """'MMDDYYYY' (or 'MM/DD/YYYY', 'MM-DD-YYYY') -> ISO date; None for anything else."""
    s = (v or "").strip()
    if re.fullmatch(r"\d{8}", s):
        try:
            d = date(int(s[4:]), int(s[:2]), int(s[2:4]))
        except ValueError:
            return None
        return d.isoformat() if d.year >= 1800 else None
    return mdy(s)


def pacs_deed(r: Mapping[str, str]) -> dict[str, Any] | None:
    """The deed of record from deed_num (see module docstring); None without a date or a
    reference."""
    when = pacs_date(r["deed_dt"])
    if not when:
        return None
    num, book, page = (" ".join(r[c].split()) for c in ("deed_num", "deed_book", "deed_page"))
    if not re.search(r"[1-9]", num):  # empty, '0', or no digits at all
        num = ""
    vp = re.fullmatch(r"(\d+)\s*/\s*(\d+)", num)
    if vp and (vp[1], vp[2]) == (book, page):
        return {"number": None, "book": book, "page": page, "date": when}
    if num:
        return {"number": num, "book": None, "page": None, "date": when}
    if book.isdigit() and page.isdigit() and book.strip("0") and page.strip("0"):
        return {"number": None, "book": book, "page": page, "date": when}
    return None


class PacsCadRoll(TravisCadRoll):
    """A district's PACS export, found by the text of its link on the district's page: the
    newest year and, within it, the highest supplement."""

    page: ClassVar[str]
    # Anchor regex with groups url, year and (optional) supp.
    link: ClassVar[re.Pattern[str]]
    terms_summary: ClassVar[str]
    checked_on: ClassVar[str] = "2026-12-15"
    min_interval_s: ClassVar[float] = 2.0

    def __init__(self, client: RangeClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=self.min_interval_s, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": self.county,
            "access_method": "bulk",
            "base_url": self.page,
            "terms_url": self.page,
            "terms_summary": self.terms_summary,
            "terms_checked_on": self.checked_on,
            "robots_checked_on": self.checked_on,
            "cost_model": "free",
        }

    def export_url(self) -> str:
        resp = self.client.get(self.page)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {self.page}")
        text = resp.content.decode("utf-8", "replace")
        found = [(int(m["year"]), int(m["supp"] or 0), html.unescape(m["url"]))
                 for m in self.link.finditer(text)]  # fmt: skip
        if not found:
            raise RuntimeError(f"{self.source_id}: no appraisal export link on {self.page}")
        return max(found)[2]

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        url = self.export_url()
        z = RemoteZip(self.client, url)
        info, header = member_name(z.members(), *INFO), member_name(z.members(), *HEADER)
        if info is None or header is None:
            raise RuntimeError(f"{self.source_id}: {url} has no APPRAISAL_INFO/HEADER member")
        head = b"".join(z.chunks(header)).decode("cp1252", "replace")
        m = re.match(r"\s*(\d{2}/\d{2}/\d{4})", head)
        meta = {"export": url, "file_date": mdy(m.group(1)) if m else None,
                "retrieved_at": self.client.now().astimezone(UTC).isoformat()}  # fmt: skip
        return {"prop": (COLUMNS, prop_records(z.lines(info)))}, meta

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        recs = rows_by_key(con, "prop", "prop_id", keys)
        return [roll_row(recs[k], deed=pacs_deed) for k in keys if k in recs]

    def health(self) -> HealthReport:
        try:
            url = self.export_url()
            names = set(RemoteZip(self.client, url).members())
            ok = member_name(names, *INFO) is not None and member_name(names, *HEADER) is not None
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"export {url}",
                            shape=tuple(sorted(names)))  # fmt: skip


def _robots(host: str) -> str:
    return f"{host}/robots.txt (2xx) disallows only /wp-admin/ for every agent, no crawl delay"


class GalvestonCadRoll(PacsCadRoll):
    """Galveston Central Appraisal District: 'Current and Historical Supplement Roll Export',
    the whole roll with every supplement applied ('2026 Appraisal Export with Owner as of Supp
    2', 2026_as_of_Supp2_Appraisal_Export_w_Owner.zip, 157 MB; APPRAISAL_INFO.TXT 52 MB
    compressed, 2.0 GB, 210,004 records; run 10/28/2026)."""

    source_id: ClassVar[str] = "tx.galveston.cad_roll"
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = "48167"
    label: ClassVar[str] = "Galveston CAD"
    slices: ClassVar[int] = 5  # ~40,000 properties a slice
    page: ClassVar[str] = (
        "https://galvestoncad.org/current-and-historical-supplement-roll-export-data/"
    )
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'<a[^>]+href="(?P<url>[^"]+\.zip)"[^>]*>\s*(?P<year>\d{4}) Appraisal Export with Owner'
        r" as of Supp (?P<supp>\d+)\s*<", re.I)  # fmt: skip
    terms_summary: ClassVar[str] = (
        "Galveston Central Appraisal District 'Current and Historical Supplement Roll Export' "
        "page (Public Data): appraisal exports with owner for 2021-2026 as of each supplement "
        "and the export layout, free, no login, CAPTCHA or fee; no license or use restriction "
        f"stated (read 2026-12-15). {_robots('galvestoncad.org')}. Owners the district marks "
        "confidential (Tax Code 25.025) are loaded as unknown owners."
    )


class GuadalupeCadRoll(PacsCadRoll):
    """Guadalupe Appraisal District: 'Certified Appraisal Roll' page, the certified roll as of
    each supplement ('2026 Certified Appraisal Roll as of Supplement 47', 74 MB, with the
    8.0.34 layout inside; APPRAISAL_INFO.TXT 28 MB compressed, 1.1 GB, 113,611 records; run
    11/17/2026). The mineral roll posted beside it is not read."""

    source_id: ClassVar[str] = "tx.guadalupe.cad_roll"
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = "48187"
    label: ClassVar[str] = "Guadalupe AD"
    slices: ClassVar[int] = 3  # ~35,000 properties a slice
    page: ClassVar[str] = "https://guadalupead.org/certified-appraisal-roll/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'<a[^>]+href="(?P<url>[^"]+\.zip)"[^>]*>\s*(?P<year>\d{4}) Certified Appraisal Roll'
        r" as of Supplement (?P<supp>\d+)\s*<", re.I)  # fmt: skip
    terms_summary: ClassVar[str] = (
        "Guadalupe Appraisal District 'Certified Appraisal Roll' page: certified appraisal "
        "rolls as of each supplement, free, no login, CAPTCHA or fee ('For Appraisal Rolls that "
        "are not listed below, please submit an Open Records request'); no license or use "
        f"restriction stated (read 2026-12-15). {_robots('guadalupead.org')}. Owners the "
        "district marks confidential (Tax Code 25.025) are loaded as unknown owners."
    )


class NuecesCadRoll(PacsCadRoll):
    """Nueces Central Appraisal District: 'Downloads & Reports', the certified roll export for
    the year ('2026 Nueces County Certified Appraisal Roll Export', Certified-Public-Export-
    2026.zip, 175 MB, posted October; APPRAISAL_INFO.TXT 51 MB compressed, 2.1 GB, 213,286
    records; run 10/09/2026). No supplement exports are posted: owners and values are as of
    that run until the next year's export."""

    source_id: ClassVar[str] = "tx.nueces.cad_roll"
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = "48355"
    label: ClassVar[str] = "Nueces CAD"
    slices: ClassVar[int] = 5  # ~40,000 properties a slice
    page: ClassVar[str] = "https://nuecescad.net/downloads-reports/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'<a[^>]+href="(?P<url>[^"]+\.zip)"[^>]*>\s*(?P<year>\d{4}) Nueces County Certified'
        r" Appraisal Roll Export(?P<supp>)\s*<", re.I)  # fmt: skip
    terms_summary: ClassVar[str] = (
        "Nueces Central Appraisal District 'Downloads & Reports' page: certified appraisal roll "
        "exports 2021-2026 and the export layout, free, no login, CAPTCHA or fee ('cannot offer "
        "technical support for reading, loading, or manipulating our data exports'); no license "
        f"or use restriction stated (read 2026-12-15). {_robots('nuecescad.net')}. Owners the "
        "district marks confidential (Tax Code 25.025; blank name and address) are loaded as "
        "unknown owners."
    )
