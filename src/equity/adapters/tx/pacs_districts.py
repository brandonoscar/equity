"""Texas appraisal districts that post the True Automation / PACS "Legacy 8.0" appraisal export.

The layout is the one tx.travis.cad_roll reads (equity.adapters.tx.travis_cad): a fixed-width
property file with one record per property and owner, and a header file with the run date. These
districts keep the export's own file names, '<run date>_<number>_appraisal_info.txt' and
'..._appraisal_header.txt', where Travis renames them PROP.TXT and APPR_HDR.TXT, and link one
zip per certified roll year from a public downloads page: the newest year is read. Positions
were checked on live 2026 records of each district (9,714-character records, layout 8.0.33:
the export stops before fields Travis's longer file has, none of them read here).

Differences from Travis, read from live rows: the deed date is MMDDYYYY without separators
('03142016'); a deed number, volume or page of zeros is empty; a deed number with no digit in it
('SEE COMMENT') is a remark, not an instrument; and a volume that only repeats the deed number
is dropped, since it is the instrument number again. Only real property is
kept, and owners the district marks confidential (Tax Code 25.025) are loaded as unknown
owners (see equity.adapters.tx.cad_rolls).
"""

from __future__ import annotations

import html
import re
import urllib.parse
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import HealthReport
from equity.adapters.http import RangeClient
from equity.adapters.tx.cad_rolls import CadRollAdapter, RemoteZip, mdy, rows_by_key
from equity.adapters.tx.travis_cad import COLUMNS, prop_records, roll_row

INFO = re.compile(r"(?:^|_)appraisal_info\.txt$")
HEADER = re.compile(r"(?:^|_)appraisal_header\.txt$")
ANCHOR = re.compile(r'<a\b[^>]*href="([^"]+\.zip)"[^>]*>(.*?)</a>', re.I | re.S)
SHEET = re.compile(r'<a\b[^>]*href="([^"]+\.xlsx)"[^>]*>(.*?)</a>', re.I | re.S)
TAGS = re.compile(r"<[^>]+>")


def _reference(v: str) -> str:
    """A deed number, volume or page as printed; '' when it is empty, zeros or has no digit."""
    s = " ".join(v.split())
    return s if re.search(r"[1-9]", s) else ""


def fix_deed(r: Mapping[str, str]) -> dict[str, str]:
    """The record with its deed fields in the form travis_cad.roll_row reads."""
    dt = r["deed_dt"].strip()
    if re.fullmatch(r"\d{8}", dt):
        dt = f"{dt[:2]}/{dt[2:4]}/{dt[4:]}"
    number, book, page = (_reference(r[c]) for c in ("deed_num", "deed_book", "deed_page"))
    # Two volumes in one field ('8488 17362') belong to two deeds: no single reference.
    if not (book and page) or book == number or " " in book or " " in page:
        book = page = ""
    return {**r, "deed_dt": dt, "deed_num": number, "deed_book": book, "deed_page": page}


def drop_future_deeds(row: dict[str, Any], meta: Mapping[str, Any]) -> dict[str, Any]:
    """The roll row without a deed dated after the export was run (or, with no run date, read):
    a mistyped year ('2626') or month."""
    read = str(meta.get("file_date") or meta["retrieved_at"])[:10]
    return {**row, "deeds": [d for d in row["deeds"] if d["date"] <= read]}


def newest_export(page: str, base: str, title: re.Pattern[str],
                  anchor: re.Pattern[str] = ANCHOR) -> str | None:  # fmt: skip
    """The zip (or, with SHEET, the spreadsheet) whose link text (or, for a page whose links all
    read 'Download', whose address) matches `title` with the highest numbers in its groups: the
    roll year first. The first link of a tie wins: the pages list the newest file first."""
    best: tuple[tuple[int, ...], str] | None = None
    for href, inner in anchor.findall(re.sub(r"<!--.*?-->", "", page, flags=re.S)):
        text = " ".join(html.unescape(TAGS.sub(" ", inner)).split())
        m = title.search(text) or title.search(href)
        if m is None:
            continue
        key = tuple(int(g) for g in m.groups())
        if best is None or key > best[0]:
            best = (key, urllib.parse.urljoin(base, html.unescape(href)))
    return best[1] if best else None


class PacsCadRoll(CadRollAdapter):
    """One district's export: the page, the text of the link to read, and the terms read."""

    adapter_version: ClassVar[str] = "1"
    key_table: ClassVar[str] = "prop"
    key_column: ClassVar[str] = "prop_id"
    placeholders: ClassVar[frozenset[str]] = frozenset(
        {"NOT AVAILABLE", "UNKNOWN", "UNKNOWN OWNER"}  # Angelina prints 'Not Available' for all
    )
    page: ClassVar[str]
    title: ClassVar[re.Pattern[str]]  # number groups, the roll year first
    terms: ClassVar[str]
    checked: ClassVar[str]

    def __init__(self, client: RangeClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=3.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": self.county,
            "access_method": "bulk",
            "base_url": self.page,
            "terms_url": self.page,
            "terms_summary": self.terms + " Owners the district marks confidential (Tax Code "
            "25.025) are loaded as unknown owners.",
            "terms_checked_on": self.checked,
            "robots_checked_on": self.checked,
            "cost_model": "free",
        }

    def export_url(self) -> str:
        resp = self.client.get(self.page)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {self.page}")
        url = newest_export(resp.content.decode("utf-8", "replace"), self.page, self.title)
        if url is None:
            raise RuntimeError(f"{self.source_id}: no certified export link on {self.page}")
        return url

    def _members(self, z: RemoteZip) -> tuple[str, str]:
        names = list(z.members())
        info = [n for n in names if INFO.search(n)]
        header = [n for n in names if HEADER.search(n)]
        if len(info) != 1 or not header:
            raise RuntimeError(f"{self.source_id}: {len(info)} appraisal_info files in {z.url}")
        # A zip can hold a second run's header beside the roll's own: match the run prefix.
        own = info[0].replace("appraisal_info", "appraisal_header")
        return info[0], own if own in header else header[0]

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        url = self.export_url()
        z = RemoteZip(self.client, url)
        info, head = self._members(z)
        m = re.match(r"\s*(\d{2}/\d{2}/\d{4})",
                     b"".join(z.chunks(head)).decode("cp1252", "replace"))  # fmt: skip
        run = mdy(m.group(1)) if m else None
        if run is None and re.match(r"\d{4}-\d{2}-\d{2}_", info):
            run = info[:10]
        meta = {"export": url, "file_date": run,
                "retrieved_at": self.client.now().astimezone(UTC).isoformat()}  # fmt: skip
        return {"prop": (COLUMNS, prop_records(z.lines(info)))}, meta

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        recs = rows_by_key(con, "prop", "prop_id", keys)
        rows = [roll_row([fix_deed(r) for r in recs[k]]) for k in keys if k in recs]
        return [drop_future_deeds(r, meta) for r in rows]

    def health(self) -> HealthReport:
        try:
            z = RemoteZip(self.client, self.export_url())
            self._members(z)
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, True, datetime.now(UTC), f"export {z.url}",
                            shape=("appraisal_header.txt", "appraisal_info.txt"))  # fmt: skip


class KaufmanCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.kaufman.cad_roll"
    county: ClassVar[str] = "48257"
    label: ClassVar[str] = "Kaufman CAD"
    slices: ClassVar[int] = 13
    page: ClassVar[str] = "https://kaufman-cad.org/public-info/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Full Roll Download", re.I)
    terms: ClassVar[str] = (
        "Kaufman Central Appraisal District Public Info page, 'Certified Export Files': free "
        "zips, no login, CAPTCHA or fee. The page offers no support for loading them; the "
        "site's disclaimer (accuracy only) sets no limit on use, copying or automated access. "
        "robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class BrazosCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.brazos.cad_roll"
    county: ClassVar[str] = "48041"
    label: ClassVar[str] = "Brazos CAD"
    slices: ClassVar[int] = 11
    page: ClassVar[str] = "https://brazoscad.org/certified-data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"Download (20\d\d) Certified Data", re.I)
    terms: ClassVar[str] = (
        "Brazos Central Appraisal District Certified Data Downloads page: free zips, no login, "
        "CAPTCHA or fee; no limit on use or automated access stated there, and no terms-of-use "
        "page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class AngelinaCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.angelina.cad_roll"
    county: ClassVar[str] = "48005"
    label: ClassVar[str] = "Angelina CAD"
    slices: ClassVar[int] = 8
    page: ClassVar[str] = "https://www.angelinacad.org/open-records"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Roll Export", re.I)
    terms: ClassVar[str] = (
        "Angelina County Appraisal District Open Records page: free zips, no login, CAPTCHA or "
        "fee. Its disclaimer (accuracy and availability only, accepted by downloading) sets no "
        "limit on use, copying or automated access. robots.txt (2xx) bars system folders and "
        "/search only and allows ClaudeBot and Claude-SearchBot by name."
    )
    checked: ClassVar[str] = "2026-12-23"


class AransasCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.aransas.cad_roll"
    county: ClassVar[str] = "48007"
    label: ClassVar[str] = "Aransas CAD"
    slices: ClassVar[int] = 4
    page: ClassVar[str] = "https://aransascad.org/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Roll\b", re.I)
    terms: ClassVar[str] = (
        "Aransas County Appraisal District home page: free zips, no login, CAPTCHA or fee; no "
        "limit on use or automated access stated there, and no terms-of-use page linked from "
        "it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class HardinCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.hardin.cad_roll"
    county: ClassVar[str] = "48199"
    label: ClassVar[str] = "Hardin CAD"
    slices: ClassVar[int] = 6
    page: ClassVar[str] = "https://hardin-cad.org/data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Roll\b", re.I)
    terms: ClassVar[str] = (
        "Hardin County Appraisal District Data Downloads page: free zips, no login, "
        "CAPTCHA or fee; no limit on use or automated access stated there, and no terms-of-use "
        "page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class HillCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.hill.cad_roll"
    county: ClassVar[str] = "48217"
    label: ClassVar[str] = "Hill CAD"
    slices: ClassVar[int] = 6
    page: ClassVar[str] = "https://hillcad.org/download-data/"
    title: ClassVar[re.Pattern[str]] = re.compile(
        r"(20\d\d) Hill CAD Appraisal Data Export as of (\d+)/(\d+)", re.I
    )
    terms: ClassVar[str] = (
        "Hill County Appraisal District Download Data page: free zips, no login, CAPTCHA or "
        "fee; no limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class KenedyCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.kenedy.cad_roll"
    county: ClassVar[str] = "48261"
    label: ClassVar[str] = "Kenedy CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://kenedycad.org/forms-2/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Kenedy County Appraisal District Forms page: free zips, no login, CAPTCHA or fee. No "
        "limit on use or automated access stated there, and no terms-of-use page linked from "
        "it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class LavacaCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.lavaca.cad_roll"
    county: ClassVar[str] = "48285"
    label: ClassVar[str] = "Lavaca CAD"
    slices: ClassVar[int] = 3
    page: ClassVar[str] = "https://lavacacad.com/certified-appraisal-rolls/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Roll$", re.I)
    terms: ClassVar[str] = (
        "Lavaca County Appraisal District Certified Appraisal Rolls page: free zips, no login, "
        "CAPTCHA or fee. No limit on use or automated access stated there, and the site's "
        "privacy policy names none. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class MasonCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.mason.cad_roll"
    county: ClassVar[str] = "48319"
    label: ClassVar[str] = "Mason CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://masoncad.org/tnt-data/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Mason County Appraisal District TNT Data page: free zips, no login, CAPTCHA or fee. No "
        "limit on use or automated access stated there, and no terms-of-use page linked from "
        "it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class NewtonCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.newton.cad_roll"
    county: ClassVar[str] = "48351"
    label: ClassVar[str] = "Newton CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://newtoncad.org/certified-rolls/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Newton County Appraisal District Certified Rolls page: free zips, no login, CAPTCHA or "
        "fee. No limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class ShackelfordCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.shackelford.cad_roll"
    county: ClassVar[str] = "48417"
    label: ClassVar[str] = "Shackelford CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://shackelfordcad.com/appraisal-roll-downloads"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Shackelford County Appraisal District Appraisal Roll Downloads page: free zips, no "
        "login, CAPTCHA or fee. No limit on use or automated access stated there, and no terms- "
        "of-use page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class ShelbyCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.shelby.cad_roll"
    county: ClassVar[str] = "48419"
    label: ClassVar[str] = "Shelby CAD"
    slices: ClassVar[int] = 3
    page: ClassVar[str] = "https://www.shelbycad.com/open-records"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^Certified Roll - (20\d\d)", re.I)
    terms: ClassVar[str] = (
        "Shelby County Appraisal District Open Records page: free zips, no login, CAPTCHA or "
        "fee. No limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) allows the page and the files."
    )
    checked: ClassVar[str] = "2026-12-23"


class TitusCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.titus.cad_roll"
    county: ClassVar[str] = "48449"
    label: ClassVar[str] = "Titus CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://titus-cad.org/download-data/"
    title: ClassVar[re.Pattern[str]] = re.compile(
        r"^(20\d\d) Certified (?:as of|Information)", re.I
    )
    terms: ClassVar[str] = (
        "Titus County Appraisal District Download Data page: free zips, no login, CAPTCHA or "
        "fee. No limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class UpshurCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.upshur.cad_roll"
    county: ClassVar[str] = "48459"
    label: ClassVar[str] = "Upshur CAD"
    slices: ClassVar[int] = 4
    page: ClassVar[str] = "https://upshur-cad.org/certified-appraisal-rolls/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Roll", re.I)
    terms: ClassVar[str] = (
        "Upshur County Appraisal District Certified Appraisal Rolls page: free zips, no login, "
        "CAPTCHA or fee. No limit on use or automated access stated there, and no terms-of-use "
        "page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class YoakumCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.yoakum.cad_roll"
    county: ClassVar[str] = "48501"
    label: ClassVar[str] = "Yoakum CAD"
    slices: ClassVar[int] = 3
    page: ClassVar[str] = "https://yoakumcad.org/data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Yoakum County Appraisal District Data Downloads page: free zips, no login, CAPTCHA or "
        "fee. No limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class MedinaCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.medina.cad_roll"
    county: ClassVar[str] = "48325"
    label: ClassVar[str] = "Medina CAD"
    slices: ClassVar[int] = 7
    page: ClassVar[str] = "https://medinacad.org/certified-rolls/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Roll\b", re.I)
    terms: ClassVar[str] = (
        "Medina Central Appraisal District Certified Rolls page: free zips, no login, "
        "CAPTCHA or fee; no limit on use or automated access stated there, and no terms-of-use "
        "page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class SanPatricioCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.san_patricio.cad_roll"
    county: ClassVar[str] = "48409"
    label: ClassVar[str] = "San Patricio CAD"
    slices: ClassVar[int] = 7
    page: ClassVar[str] = "https://sanpatcad.org/data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Appraisal Data", re.I)
    terms: ClassVar[str] = (
        "San Patricio County Appraisal District Data Downloads page: free zips, no login, "
        "CAPTCHA or fee. Its disclaimer (no support, not a survey) sets no limit on use, "
        "copying or automated access, and no terms-of-use page is linked. robots.txt (2xx) "
        "disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class WallerCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.waller.cad_roll"
    county: ClassVar[str] = "48473"
    label: ClassVar[str] = "Waller CAD"
    slices: ClassVar[int] = 7
    page: ClassVar[str] = "https://waller-cad.org/data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Export Files", re.I)
    terms: ClassVar[str] = (
        "Waller County Appraisal District Data Downloads page: free zips, no login, "
        "CAPTCHA or fee; no limit on use or automated access stated there, and no terms-of-use "
        "page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class WashingtonCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.washington.cad_roll"
    county: ClassVar[str] = "48477"
    label: ClassVar[str] = "Washington CAD"
    slices: ClassVar[int] = 4
    page: ClassVar[str] = "https://washingtoncad.org/downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Washington County Appraisal District Downloads page: free zips, no login, CAPTCHA or "
        "fee. Its disclaimer (accuracy only, accepted by downloading) sets no limit on use, "
        "copying or automated access. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class BeeCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.bee.cad_roll"
    county: ClassVar[str] = "48025"
    label: ClassVar[str] = "Bee CAD"
    slices: ClassVar[int] = 5
    page: ClassVar[str] = "https://beecad.org/data-and-records/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll CSV", re.I)
    terms: ClassVar[str] = (
        "Bee County Appraisal District Data and Records page: free zips, no login, CAPTCHA "
        "or fee. No limit on use or automated access stated there, and no terms-of-use page "
        "linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class CalhounCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.calhoun.cad_roll"
    county: ClassVar[str] = "48057"
    label: ClassVar[str] = "Calhoun CAD"
    slices: ClassVar[int] = 4
    page: ClassVar[str] = "https://calhouncad.org/data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(
        r"^(20\d\d) Adjusted Appraisal Roll as of Supp (\d+)", re.I
    )
    terms: ClassVar[str] = (
        "Calhoun County Appraisal District Data Downloads page: free zips, no login, CAPTCHA "
        "or fee. The site's disclaimer is about accuracy. No limit on use or automated "
        "access stated there, and no terms-of-use page linked from it. robots.txt (2xx) "
        "disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class CampCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.camp.cad_roll"
    county: ClassVar[str] = "48063"
    label: ClassVar[str] = "Camp CAD"
    slices: ClassVar[int] = 4
    page: ClassVar[str] = "https://campcad.org/downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Supp Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Camp County Appraisal District Downloads page: free zips, no login, CAPTCHA or fee. "
        "The page's disclaimer is about accuracy and technical support. No limit on use or "
        "automated access stated there, and no terms-of-use page linked from it. robots.txt "
        "(2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class DimmitCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.dimmit.cad_roll"
    county: ClassVar[str] = "48127"
    label: ClassVar[str] = "Dimmit CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://dimmit-cad.org/data-downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Real/MH Certified Roll", re.I)
    terms: ClassVar[str] = (
        "Dimmit County Appraisal District Data Downloads page: free zips, no login, CAPTCHA "
        "or fee. No limit on use or automated access stated there, and no terms-of-use page "
        "linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class GillespieCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.gillespie.cad_roll"
    county: ClassVar[str] = "48171"
    label: ClassVar[str] = "Gillespie CAD"
    slices: ClassVar[int] = 6
    page: ClassVar[str] = "https://gillespiecad.org/public-information/"
    title: ClassVar[re.Pattern[str]] = re.compile(
        r"^(20\d\d) Gillespie CAD Certified Appraisal Roll Export", re.I
    )
    terms: ClassVar[str] = (
        "Gillespie County Appraisal District Public Information page: free zips, no login, "
        "CAPTCHA or fee. Its Data Download Disclaimer offers the files 'as a public service' "
        "and disclaims accuracy. No limit on use or automated access stated there, and no "
        "terms-of-use page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class HowardCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.howard.cad_roll"
    county: ClassVar[str] = "48227"
    label: ClassVar[str] = "Howard CAD"
    slices: ClassVar[int] = 6
    page: ClassVar[str] = "https://howardcad.org/appraisal-rolls/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Howard County Appraisal District Appraisal Rolls page: free zips, no login, CAPTCHA or "
        "fee. No limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class KimbleCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.kimble.cad_roll"
    county: ClassVar[str] = "48267"
    label: ClassVar[str] = "Kimble CAD"
    slices: ClassVar[int] = 2
    page: ClassVar[str] = "https://kimblecad.org/Downloads/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Appraisal Roll$", re.I)
    terms: ClassVar[str] = (
        "Kimble County Appraisal District Downloads page: free zips, no login, CAPTCHA or "
        "fee. Its Data Download Disclaimer offers the files 'as a public service' and "
        "disclaims accuracy. No limit on use or automated access stated there, and no "
        "terms-of-use page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class TrinityCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.trinity.cad_roll"
    county: ClassVar[str] = "48455"
    label: ClassVar[str] = "Trinity CAD"
    slices: ClassVar[int] = 5
    page: ClassVar[str] = "https://trinitycad.net/certified-totals-appraisal-rolls/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) . Certified Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Trinity County Appraisal District Certified Totals & Appraisal Rolls page: free "
        "zips, no login, CAPTCHA or fee. No limit on use or automated access stated there, "
        "and no terms-of-use page linked from it. robots.txt (2xx) disallows only "
        "/wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class WalkerCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.walker.cad_roll"
    county: ClassVar[str] = "48471"
    label: ClassVar[str] = "Walker CAD"
    slices: ClassVar[int] = 7
    page: ClassVar[str] = "https://walkercad.org/texas-public-information-act/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) Certified Roll$", re.I)
    terms: ClassVar[str] = (
        "Walker County Appraisal District Texas Public Information Act page: free zips, no "
        "login, CAPTCHA or fee. No limit on use or automated access stated there, and no "
        "terms-of-use page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class WilsonCadRoll(PacsCadRoll):
    # Registered at the owner's word on 2026-12-28: tx.wilson.parcels, named as another build of
    # the same roll, was never stored, so this is the only copy.
    source_id: ClassVar[str] = "tx.wilson.cad_roll"
    county: ClassVar[str] = "48493"
    label: ClassVar[str] = "Wilson CAD"
    slices: ClassVar[int] = 8
    page: ClassVar[str] = "https://wilson-cad.org/reports/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"^(20\d\d) WCAD Appraisal Roll", re.I)
    terms: ClassVar[str] = (
        "Wilson County Appraisal District Reports page: free zips, no login, CAPTCHA or fee. "
        "No limit on use or automated access stated there, and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


class NuecesCadRoll(PacsCadRoll):
    # The certified export for the year ('2026 Nueces County Certified Appraisal Roll Export',
    # Certified-Public-Export-2026.zip, 175 MB, run 10/09/2026; 213,286 records). No supplement
    # exports are posted: owners and values are as of that run until the next year's export.
    # Built on 2026-12-15 by an earlier class on a branch that was never merged; this one reads
    # the same zip.
    source_id: ClassVar[str] = "tx.nueces.cad_roll"
    county: ClassVar[str] = "48355"
    label: ClassVar[str] = "Nueces CAD"
    slices: ClassVar[int] = 5  # ~40,000 properties a slice
    page: ClassVar[str] = "https://nuecescad.net/downloads-reports/"
    # 2023's two exports carry a homestead note after the title and are never the newest.
    title: ClassVar[re.Pattern[str]] = re.compile(
        r"^(20\d\d) Nueces County Certified Appraisal Roll Export$", re.I
    )
    terms: ClassVar[str] = (
        "Nueces Central Appraisal District 'Downloads & Reports' page: certified appraisal roll "
        "exports 2021-2026 and the export layout, free, no login, CAPTCHA or fee ('cannot offer "
        "technical support for reading, loading, or manipulating our data exports'); no license "
        "or use restriction stated. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-28"


PACS_ROLLS = (
    AngelinaCadRoll, AransasCadRoll, BeeCadRoll, BrazosCadRoll, CalhounCadRoll, CampCadRoll,
    DimmitCadRoll, GillespieCadRoll, HardinCadRoll, HillCadRoll, HowardCadRoll, KaufmanCadRoll,
    KenedyCadRoll, KimbleCadRoll, LavacaCadRoll, MasonCadRoll, MedinaCadRoll, NewtonCadRoll,
    NuecesCadRoll,
    SanPatricioCadRoll, ShackelfordCadRoll, ShelbyCadRoll, TitusCadRoll, TrinityCadRoll,
    UpshurCadRoll, WalkerCadRoll, WallerCadRoll, WashingtonCadRoll, WilsonCadRoll,
    YoakumCadRoll)  # fmt: skip
