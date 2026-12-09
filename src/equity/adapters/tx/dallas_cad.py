"""Dallas Central Appraisal District (TX) data products: current owners, values, homestead and
deed of record for every real property account.

DCAD posts its roll free as comma-delimited zips on dallascad.org/DataProducts.aspx ('These
files are all .ZIP files ... Each download zip file contains reference documents explaining
the fields'; layout: TABLES AND FIELD NAMES.xlsx, DCAD Data Dictionary.rtf and
DCAD_Certified_READ_ME.rtf inside each zip). Two are read:

  "<Y> Data Files (Most Current Ownership)" (DCAD2027_CURRENT.zip, files dated 2026-11-09):
      ACCOUNT_INFO.CSV  one row per account (864,502): division (RES, COM, BPP), owner name,
                        EXCLUDE_OWNER, four mailing lines, city, state (spelled out), ZIP,
                        situs (STREET_NUM, STREET_HALF_NUM, FULL_STREET_NAME, UNIT_ID,
                        PROPERTY_CITY, PROPERTY_ZIPCODE) and the deed of record in LEGAL4
                        ('INT202400011023 DD01172024 CO-DC': county clerk instrument and deed
                        date; 'VOL99040/1242 DD021999 CO-DALLAS': volume / page and date)
      MULTI_OWNER.CSV   every owner (OWNER_SEQ_NUM, OWNER_NAME) of the 53,997 accounts with
                        more than one
      ACCOUNT_APPRL_YEAR.CSV  SPTD_CODE (state property tax division code, e.g. A11)
    Its values are not yet set (TOT_VAL 0 on every account: the next roll is appraised in
    spring), so values come from the certified roll:
  "<Y-1> Certified Data Files with Supplemental Changes" (DCAD2026_CURRENT.ZIP):
      ACCOUNT_APPRL_YEAR.CSV  LAND_VAL, IMPR_VAL, TOT_VAL (market) for the certified year
      ACCT_EXEMPT_VALUE.CSV   one row per account and exemption; EXEMPTION_CD 1 'HOMESTEAD
                              EXEMPTION' marks a homestead (every account is listed, so an
                              account without it is not one)

Kept: real property, divisions RES and COM (761,924 accounts); BPP (business personal
property) is not a parcel. The 17-character account is the parcel key of tx.dallas_city.
parcels, tx.statewide.parcels and tx.dallas.tax_roll_delinquent.

25.025: EXCLUDE_OWNER 'Y' (1,787 accounts) blanks the owner and mailing address; those
accounts are unknown owners. Co-owner names spill into the mailing lines ('MARTINEZ
FRANCISCO JAVIER M &' / line 1 'CAMARILLO BLANCA FATIMA V'), so the mailing street is read
from the first line that starts with a house number or a PO box.

dallascad.org does not answer Range requests: each zip is fetched whole (171 MB and 207 MB),
one at a time, and read member by member.
"""

from __future__ import annotations

import html
import io
import re
import urllib.parse
import zipfile
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.licenses import US_STATES
from equity.adapters.tx.cad_rolls import CadRollAdapter, csv_rows, join, money, rows_by_key

HOST = "https://www.dallascad.org/"
PAGE = HOST + "DataProducts.aspx"
COUNTY = "48113"
REAL = ("RES", "COM")
HOMESTEAD_CD = "1"
ANCHOR = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.I | re.S)
CURRENT = re.compile(r"(\d{4}) Data Files \(Most Current Ownership\)")
CERTIFIED = re.compile(r"(\d{4}) Certified Data Files with Supplemental Changes")
INFO = ("ACCOUNT_NUM", "DIVISION_CD", "OWNER_NAME1", "OWNER_NAME2", "EXCLUDE_OWNER",
        "OWNER_ADDRESS_LINE1", "OWNER_ADDRESS_LINE2", "OWNER_ADDRESS_LINE3",
        "OWNER_ADDRESS_LINE4", "OWNER_CITY", "OWNER_STATE", "OWNER_ZIPCODE", "OWNER_COUNTRY",
        "STREET_NUM", "STREET_HALF_NUM", "FULL_STREET_NAME", "UNIT_ID", "PROPERTY_CITY",
        "PROPERTY_ZIPCODE", "LEGAL4", "DEED_TXFR_DATE")  # fmt: skip
MULTI = ("ACCOUNT_NUM", "OWNER_SEQ_NUM", "OWNER_NAME", "OWNERSHIP_PCT")
CLASS = ("ACCOUNT_NUM", "SPTD_CODE")
VALUES = ("ACCOUNT_NUM", "APPRAISAL_YR", "LAND_VAL", "IMPR_VAL", "TOT_VAL")
EXEMPT = ("ACCOUNT_NUM", "EXEMPTION_CD")
# LEGAL4's deed of record: instrument or volume/page, then 'DD' and the deed date.
DEED_INT = re.compile(r"^INT(\d{8,13})\s+DD(\d{8}|\d{6})\b")
DEED_VOL = re.compile(r"^VOL(\d+)/(\d+)\s+DD(\d{8}|\d{6})\b")
US = "UNITED STATES OF AMERICA"
PAREN = re.compile(r"\s*\([^)]*\)\s*$")
STREET = re.compile(r"^(\d|P\.?\s?O\.?\s+BOX\b|POB\b|BOX\b)", re.I)


def deed_date(dd: str, pivot: int) -> str | None:
    """'01172024' (MMDDYYYY) or '021999'/'112196' (MMDDYY; 20yy up to the pivot year's last
    two digits, else 19yy) -> ISO date."""
    try:
        if len(dd) == 8:
            d = date(int(dd[4:]), int(dd[:2]), int(dd[2:4]))
        else:
            yy = int(dd[4:])
            d = date((2000 if yy <= pivot % 100 else 1900) + yy, int(dd[:2]), int(dd[2:4]))
    except ValueError:
        return None
    return d.isoformat()


def legal4_deed(legal4: str, pivot: int) -> dict[str, Any] | None:
    s = legal4.strip().upper()
    m = DEED_INT.match(s)
    if m:
        when = deed_date(m[2], pivot)
        return {"number": m[1], "book": None, "page": None, "date": when} if when else None
    m = DEED_VOL.match(s)
    if m:
        when = deed_date(m[3], pivot)
        return {"number": None, "book": m[1], "page": m[2], "date": when} if when else None
    return None


def mailing_street(lines: Sequence[str]) -> str:
    """The mailing street: from the first line that starts with a house number or a PO box
    (lines before it carry co-owner or care-of names); all lines when none does."""
    kept = [x for x in lines if x]
    for i, x in enumerate(kept):
        if STREET.match(x):
            return join(*kept[i:])
    return join(*kept)


def roll_row(info: Mapping[str, str], multi: Sequence[Mapping[str, str]],
             klass: Sequence[Mapping[str, str]], vals: Sequence[Mapping[str, str]],
             exempt: Sequence[Mapping[str, str]], pivot: int) -> dict[str, Any]:  # fmt: skip
    if multi:
        names = [
            m["OWNER_NAME"]
            for m in sorted(
                multi, key=lambda m: int(m["OWNER_SEQ_NUM"]) if m["OWNER_SEQ_NUM"].isdigit() else 0
            )
        ]
    else:
        names = [info["OWNER_NAME1"], info["OWNER_NAME2"]]
    names = [n for n in names if n]
    state = info["OWNER_STATE"].upper()
    country = info["OWNER_COUNTRY"].upper()
    v = vals[0] if vals else None
    year = v["APPRAISAL_YR"] if v else ""
    deed = legal4_deed(info["LEGAL4"], pivot)
    return {
        "account": info["ACCOUNT_NUM"],
        "owners": [{"seq": i, "name": n} for i, n in enumerate(names, start=1)],
        "withheld": info["EXCLUDE_OWNER"] == "Y",
        "mail_address1": mailing_street([info[f"OWNER_ADDRESS_LINE{i}"] for i in (1, 2, 3, 4)]),
        "mail_address2": "",
        "mail_city": info["OWNER_CITY"],
        "mail_state": US_STATES.get(state, "") if country in ("", US) else "",
        "mail_zip": info["OWNER_ZIPCODE"],
        "situs_address": join(
            info["STREET_NUM"], info["STREET_HALF_NUM"], info["FULL_STREET_NAME"], info["UNIT_ID"]
        ),
        "situs_city": PAREN.sub("", info["PROPERTY_CITY"]),  # 'COPPELL (DALLAS CO)'
        "situs_zip": info["PROPERTY_ZIPCODE"],
        "state_class": klass[0]["SPTD_CODE"] if klass else "",
        "tax_year": int(year) if year.isdigit() else None,
        "land": money(v["LAND_VAL"]) if v else None,
        "improvement": money(v["IMPR_VAL"]) if v else None,
        "market": money(v["TOT_VAL"]) if v else None,
        "assessed": None,
        "homestead": any(e["EXEMPTION_CD"] == HOMESTEAD_CD for e in exempt) if exempt else None,
        "deeds": [deed] if deed else [],
    }


def pick(rows: Iterable[Mapping[str, str]], cols: Sequence[str],
         keep: Any = None) -> Iterator[list[str]]:  # fmt: skip
    for r in rows:
        if r.get(cols[0]) and (keep is None or keep(r)):
            yield [r.get(c) or "" for c in cols]


class DallasCadRoll(CadRollAdapter):
    source_id: ClassVar[str] = "tx.dallas.cad_roll"
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = COUNTY
    label: ClassVar[str] = "Dallas CAD"
    slices: ClassVar[int] = 16  # ~48,000 accounts a slice
    key_table: ClassVar[str] = "info"
    key_column: ClassVar[str] = "ACCOUNT_NUM"

    def __init__(self, client: PoliteClient | None = None) -> None:
        # No Crawl-delay; the server resets connections now and then, so retries back off
        # longer than the default.
        self.client = client or PoliteClient(min_interval_s=5.0, timeout_s=1800.0, retries=5,
                                             backoff_s=15.0)  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": COUNTY,
            "access_method": "bulk",
            "base_url": PAGE,
            "terms_url": PAGE,
            "terms_summary": (
                "Dallas Central Appraisal District Data Products: free .ZIP downloads, no login, "
                "CAPTCHA or fee; 'Dallas Central Appraisal District is unable to provide "
                "technical support for your use of the data'. The READ_ME in each zip is a "
                "disclaimer of liability ('provided as is'); no license or use restriction "
                "(read 2026-12-02). www.dallascad.org/robots.txt (2xx) disallows only "
                "/HSExemptRes.aspx, /Staff/, /Controls/, /BizObjects/, /Test/ and /Acct; no "
                "Crawl-delay. Accounts with EXCLUDE_OWNER 'Y' (Tax Code 25.025) are loaded as "
                "unknown owners."
            ),
            "terms_checked_on": "2026-12-02",
            "robots_checked_on": "2026-12-02",
            "cost_model": "free",
        }

    def export_urls(self) -> tuple[str, str]:
        """(most current ownership zip, certified-with-supplements zip of the year before)."""
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {PAGE}")
        links: dict[str, str] = {}
        for href, text in ANCHOR.findall(resp.content.decode("utf-8", "replace")):
            label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())
            links.setdefault(label, html.unescape(href))
        current = sorted((int(m[1]), h) for t, h in links.items() if (m := CURRENT.search(t)))
        certified = {int(m[1]): h for t, h in links.items() if (m := CERTIFIED.search(t))}
        if not current or current[-1][0] - 1 not in certified:
            raise RuntimeError(f"{self.source_id}: data product links not found on {PAGE}")
        year, href = current[-1]
        return self._url(href), self._url(certified[year - 1])

    @staticmethod
    def _url(href: str) -> str:
        """'ViewPDFs.aspx?type=3&id=\\\\DCAD.ORG\\...\\x y.zip' as a request URL."""
        return HOST + urllib.parse.quote(href.lstrip("/"), safe="?&=:/%")

    def _zip(self, url: str) -> zipfile.ZipFile:
        resp = self.client.get(url)
        if resp.status != 200 or resp.content[:2] != b"PK":
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} (not a zip) for {url}")
        return zipfile.ZipFile(io.BytesIO(resp.content))

    @staticmethod
    def _name(z: zipfile.ZipFile, name: str) -> str:
        found = {n.rsplit("/", 1)[-1].upper(): n for n in z.namelist()}
        if name.upper() not in found:
            raise RuntimeError(f"{name} missing in the zip")
        return found[name.upper()]

    def _lines(self, z: zipfile.ZipFile, name: str) -> Iterator[bytes]:
        with z.open(self._name(z, name)) as f:
            for line in f:
                yield line.rstrip(b"\r\n")

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        current_url, certified_url = self.export_urls()
        meta: dict[str, Any] = {
            "export": current_url,
            "values_export": certified_url,
            "file_date": None,
            "retrieved_at": self.client.now().astimezone(UTC).isoformat(),
        }
        cache: dict[str, zipfile.ZipFile] = {}

        def rows(url: str, member: str, cols: Sequence[str], keep: Any = None,
                 last: bool = False) -> Iterator[list[str]]:  # fmt: skip
            # One zip in memory at a time: fetched on first use, dropped after its last table.
            if url not in cache:
                cache.clear()
                cache[url] = self._zip(url)
            if url == current_url and member == "ACCOUNT_INFO.CSV":
                # The export's date: its owner file's timestamp (Cache.write stores meta last).
                info = cache[url].getinfo(self._name(cache[url], member))
                meta["file_date"] = date(*info.date_time[:3]).isoformat()
            yield from pick(csv_rows(self._lines(cache[url], member)), cols, keep)
            if last:
                cache.pop(url, None)

        return {
            "vals": (VALUES, rows(certified_url, "ACCOUNT_APPRL_YEAR.CSV", VALUES,
                                  lambda r: r.get("DIVISION_CD") in REAL)),
            "exempt": (EXEMPT, rows(certified_url, "ACCT_EXEMPT_VALUE.CSV", EXEMPT,
                                    last=True)),
            "info": (INFO, rows(current_url, "ACCOUNT_INFO.CSV", INFO,
                                lambda r: r.get("DIVISION_CD") in REAL)),
            "multi": (MULTI, rows(current_url, "MULTI_OWNER.CSV", MULTI)),
            "class": (CLASS, rows(current_url, "ACCOUNT_APPRL_YEAR.CSV", CLASS,
                                  lambda r: r.get("DIVISION_CD") in REAL, last=True)),
        }, meta  # fmt: skip

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        pivot = datetime.fromisoformat(str(meta["retrieved_at"])).year
        got = {t: rows_by_key(con, t, "ACCOUNT_NUM", keys)
               for t in ("info", "multi", "class", "vals", "exempt")}  # fmt: skip
        return [roll_row(got["info"][k][0], got["multi"].get(k, []), got["class"].get(k, []),
                         got["vals"].get(k, []), got["exempt"].get(k, []), pivot)
                for k in keys if k in got["info"]]  # fmt: skip

    def health(self) -> HealthReport:
        try:
            current, certified = self.export_urls()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, True, datetime.now(UTC),
                            f"current {current}; certified {certified}")  # fmt: skip
