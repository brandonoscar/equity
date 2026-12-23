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
    """The roll row without a deed dated after the export was read: a mistyped year ('2626')."""
    read = str(meta["retrieved_at"])[:10]
    return {**row, "deeds": [d for d in row["deeds"] if d["date"] <= read]}


def newest_export(page: str, base: str, title: re.Pattern[str]) -> str | None:
    """The zip whose link text (or, for a page whose links all read 'Download', whose address)
    matches `title` with the highest numbers in its groups: the roll year first. The first link
    of a tie wins: the pages list the newest file first."""
    best: tuple[tuple[int, ...], str] | None = None
    for href, inner in ANCHOR.findall(re.sub(r"<!--.*?-->", "", page, flags=re.S)):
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
    placeholders: ClassVar[frozenset[str]] = frozenset({"UNKNOWN", "UNKNOWN OWNER"})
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


class CameronCadRoll(PacsCadRoll):
    source_id: ClassVar[str] = "tx.cameron.cad_roll"
    county: ClassVar[str] = "48061"
    label: ClassVar[str] = "Cameron CAD"
    slices: ClassVar[int] = 25
    page: ClassVar[str] = "https://www.cameroncad.org/Pages/Data"
    title: ClassVar[re.Pattern[str]] = re.compile(
        r"/cameron-(20\d\d)-certified-appraisal-export-(\d{8})\.zip", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Cameron Appraisal District Data Export page: free zips, no login, CAPTCHA or fee. Its "
        "Data Disclaimer says all information there 'is considered in the public domain' and "
        "disclaims only accuracy; no limit on use or automated access. No robots.txt (404)."
    )
    checked: ClassVar[str] = "2026-12-23"


class JeffersonCadRoll(PacsCadRoll):
    """The latest supplement of the newest roll year: the whole roll with every supplement
    applied, as its file name says (SUPL_GRP_<year>_<number>_PUBLIC.zip)."""

    source_id: ClassVar[str] = "tx.jefferson.cad_roll"
    county: ClassVar[str] = "48245"
    label: ClassVar[str] = "Jefferson CAD"
    slices: ClassVar[int] = 18
    page: ClassVar[str] = "https://jcad.org/data-download/"
    title: ClassVar[re.Pattern[str]] = re.compile(r"/SUPL_GRP_(20\d\d)_(\d+)_PUBLIC\.zip", re.I)
    terms: ClassVar[str] = (
        "Jefferson Central Appraisal District Data Download page, 'Appraisal Roll Data': free "
        "zips, no login, CAPTCHA or fee; no limit on use or automated access stated there, and "
        "no terms-of-use page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"


PACS_ROLLS = (BrazosCadRoll, CameronCadRoll, JeffersonCadRoll, KaufmanCadRoll)
