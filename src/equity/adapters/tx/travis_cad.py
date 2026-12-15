"""Travis Central Appraisal District (TX) appraisal roll export: owners, values, homestead and
deed of record for every real property account.

TCAD posts its appraisal roll free on traviscad.org (Public Information > Publicly Available
Data Export): the July certified export and, through the year, a supplemental export of the
whole roll with every supplement applied ("2026 Supplemental Appraisal Roll Export",
travis_SUPP <n>_2026_WEBSITE EXPORT_Renamed.zip; supplement 336 run 11/06/2026). Each is the
True Automation "Legacy 8.0.33" appraisal export (layout: Website_Legacy8.0.33-
AppraisalExportLayout_06182026.zip on the same page). Read here: PROP.TXT, one fixed-width
9,922-character record per property and owner (493,463 records on supplement 336), and the
run date in APPR_HDR.TXT. Only real property (prop_type_cd 'R') is kept.

Per record (1-based inclusive positions from the layout): prop_id (1-12; the TCAD property
id, PROP_ID in tx.statewide.parcels and tx.travis.parcels), the PACS owner id (597-608), the
property-year owner name and mailing address (609-989), its confidential flag (990, 'T' when
the owner's name and address are withheld under Tax Code 25.025), the situs, the land and
improvement values (homestead and non-homestead), agricultural and timber market value,
appraised, assessed (after the homestead cap) and market value, the deed volume, page and
date and the deed (instrument) number, the homestead exemption flag hs_exempt (2609, 'T' = has
the exemption), the land and improvement state codes and prop_owner_sequence ('100301',
'100301-1', ... one per owner).

The zip is read through Range requests (traviscad.org answers them): only PROP.TXT and
APPR_HDR.TXT are transferred, 130 MB of a 510 MB zip.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar

import duckdb

from equity.adapters import fixed_width
from equity.adapters.base import HealthReport
from equity.adapters.http import RangeClient
from equity.adapters.tx.cad_rolls import (
    CadRollAdapter,
    RemoteZip,
    join,
    mdy,
    money,
    rows_by_key,
)

PAGE = "https://traviscad.org/publicinformation"
COUNTY = "48453"
# The anchor whose text names the supplemental export (the file name changes each run).
LINK = re.compile(r'<a[^>]+href="([^"]+\.zip)"[^>]*>\s*(?:<[^>]+>\s*)*'
                  r"\d{4} Supplemental Appraisal Roll Export\s*<", re.I)  # fmt: skip
Spec = tuple[tuple[str, int, int], ...]
# (name, start, end): 1-based inclusive positions, Legacy 8.0.33 PROP.TXT layout
PROP: Spec = (
    ("prop_id", 1, 12), ("prop_type_cd", 13, 17), ("prop_val_yr", 18, 22),
    ("owner_id", 597, 608), ("name", 609, 678), ("partial_owner", 679, 679),
    ("addr1", 694, 753), ("addr2", 754, 813), ("addr3", 814, 873), ("city", 874, 923),
    ("state", 924, 973), ("country", 974, 978), ("zip", 979, 983), ("confidential", 990, 990),
    ("situs_prefix", 1040, 1049), ("situs_street", 1050, 1099), ("situs_suffix", 1100, 1109),
    ("situs_city", 1110, 1139), ("situs_zip", 1140, 1149), ("land_hstd", 1796, 1810),
    ("land_non_hstd", 1811, 1825), ("imprv_hstd", 1826, 1840), ("imprv_non_hstd", 1841, 1855),
    ("ag_market", 1871, 1885), ("timber_market", 1901, 1915), ("appraised", 1916, 1930),
    ("assessed", 1946, 1960), ("deed_book", 1994, 2013), ("deed_page", 2014, 2033),
    ("deed_dt", 2034, 2058), ("hs_exempt", 2609, 2609), ("imprv_state_cd", 2732, 2741),
    ("land_state_cd", 2742, 2751), ("owner_seq", 4051, 4090), ("market", 4214, 4227),
    ("situs_num", 4460, 4474), ("situs_unit", 4475, 4479), ("deed_num", 5358, 5407),
)  # fmt: skip
COLUMNS = tuple(n for n, _, _ in PROP)
REAL = "R"


def parse_prop(line: str) -> dict[str, str]:
    return fixed_width.cut(line, fixed_width.inclusive(PROP))


def prop_records(lines: Iterable[bytes]) -> Iterator[list[str]]:
    """Real property records of PROP.TXT as cache rows (COLUMNS order), prop_id unpadded."""
    for raw in lines:
        r = parse_prop(raw.decode("cp1252", "replace"))
        if r["prop_type_cd"] != REAL or not r["prop_id"].isdigit():
            continue
        r["prop_id"] = str(int(r["prop_id"]))
        yield [r[c] for c in COLUMNS]


def _int(v: str | None) -> int:
    m = money(v)
    return int(float(m)) if m else 0


def _seq(owner_seq: str) -> int:
    """'100301' -> 0, '100301-2' -> 2: the owner's place on the property."""
    _, _, n = owner_seq.partition("-")
    return int(n) if n.isdigit() else 0


def _book_page(v: str) -> str | None:
    """A volume or page as printed, unless it is empty or all zeros ('00000')."""
    s = v.strip()
    return s if s and s.strip("0") else None


def _mail(r: Mapping[str, str]) -> dict[str, str]:
    us = r["country"].upper() in ("", "US", "USA")
    return {"mail_address1": join(r["addr1"], r["addr2"]), "mail_address2": r["addr3"],
            "mail_city": r["city"], "mail_state": r["state"] if us else "",
            "mail_zip": r["zip"]}  # fmt: skip


Deed = Callable[[Mapping[str, str]], dict[str, Any] | None]


def travis_deed(r: Mapping[str, str]) -> dict[str, Any] | None:
    """The deed of record as TCAD fills it: the instrument number and the volume and page
    (MM-DD-YYYY deed date)."""
    date = mdy(r["deed_dt"])
    if not date:
        return None
    return {"number": r["deed_num"] or None, "book": _book_page(r["deed_book"]),
            "page": _book_page(r["deed_page"]), "date": date}  # fmt: skip


def roll_row(recs: Sequence[Mapping[str, str]], deed: Deed = travis_deed) -> dict[str, Any]:
    """One property's records as a roll row. A property held in undivided interests has one
    record per owner, each with that owner's mailing address and share of the values: the
    property's values are their sum, and it is a homestead when any owner's share is. Owners
    are in prop_owner_sequence order, then by PACS owner id (districts that leave the sequence
    blank)."""
    recs = sorted(recs, key=lambda r: (_seq(r["owner_seq"]), r["owner_seq"], r["owner_id"]))
    first = recs[0]

    def total(*cols: str) -> str:
        return str(sum(_int(r[c]) for r in recs for c in cols))

    found = deed(first)
    deeds = [found] if found else []
    year = first["prop_val_yr"].lstrip("0")
    return {
        "account": first["prop_id"],
        "owners": [
            {"seq": i, "name": r["name"], **_mail(r)}
            for i, r in enumerate(recs, start=1)
            if r["name"]
        ],
        "withheld": any(r["confidential"] == "T" for r in recs),
        **_mail(first),
        "situs_address": join(
            first["situs_num"],
            first["situs_prefix"],
            first["situs_street"],
            first["situs_suffix"],
            first["situs_unit"],
        ),
        "situs_city": first["situs_city"],
        "situs_zip": first["situs_zip"],
        "state_class": first["land_state_cd"] or first["imprv_state_cd"],
        "tax_year": int(year) if year.isdigit() else None,
        "land": total("land_hstd", "land_non_hstd", "ag_market", "timber_market"),
        "improvement": total("imprv_hstd", "imprv_non_hstd"),
        "market": total("market"),
        "assessed": total("assessed"),
        "homestead": any(r["hs_exempt"] == "T" for r in recs),
        "deeds": deeds,
    }


class TravisCadRoll(CadRollAdapter):
    source_id: ClassVar[str] = "tx.travis.cad_roll"
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = COUNTY
    label: ClassVar[str] = "Travis CAD"
    slices: ClassVar[int] = 10  # ~43,000 properties a slice
    key_table: ClassVar[str] = "prop"
    key_column: ClassVar[str] = "prop_id"
    placeholders: ClassVar[frozenset[str]] = frozenset({"UNKNOWN"})

    def __init__(self, client: RangeClient | None = None) -> None:
        # robots.txt: Crawl-delay: 10
        self.client = client or RangeClient(min_interval_s=10.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": COUNTY,
            "access_method": "bulk",
            "base_url": PAGE,
            "terms_url": PAGE,
            "terms_summary": (
                "Travis Central Appraisal District 'Publicly Available Data' exports on the "
                "Public Information page ('regularly posts and updates the documents below for "
                "public review'), free, no login, CAPTCHA or fee; no license or use restriction "
                "stated (read 2026-12-02). traviscad.org/robots.txt (2xx) allows everything "
                "('Disallow:' empty) with Crawl-delay: 10. Owners the district marks "
                "confidential (Tax Code 25.025) are loaded as unknown owners."
            ),
            "terms_checked_on": "2026-12-02",
            "robots_checked_on": "2026-12-02",
            "cost_model": "free",
        }

    def export_url(self) -> str:
        resp = self.client.get(PAGE)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {PAGE}")
        m = LINK.search(resp.content.decode("utf-8", "replace"))
        if m is None:
            raise RuntimeError(f"{self.source_id}: no supplemental export link on {PAGE}")
        return html.unescape(m.group(1))

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        url = self.export_url()
        z = RemoteZip(self.client, url)
        header = b"".join(z.chunks("APPR_HDR.TXT")).decode("cp1252", "replace")
        m = re.match(r"\s*(\d{2}/\d{2}/\d{4})", header)
        meta = {"export": url, "file_date": mdy(m.group(1)) if m else None,
                "retrieved_at": self.client.now().astimezone(UTC).isoformat()}  # fmt: skip
        return {"prop": (COLUMNS, prop_records(z.lines("PROP.TXT")))}, meta

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        recs = rows_by_key(con, "prop", "prop_id", keys)
        return [roll_row(recs[k]) for k in keys if k in recs]

    def health(self) -> HealthReport:
        try:
            url = self.export_url()
            names = set(RemoteZip(self.client, url).members())
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        ok = {"prop.txt", "appr_hdr.txt"} <= names
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"export {url}",
                            shape=tuple(sorted(names)))  # fmt: skip
