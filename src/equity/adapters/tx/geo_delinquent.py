"""County tax-office rolls whose accounts are numbered by the appraisal district's geographic id.

Red River County posts its collection system's flat export (a zip of fixed-width files, with a
count and total per tax year that a reading must equal), Kerr County the PACS collection export
saved as comma-separated pieces. Neither names the district's property id, which is what
``tx.statewide.parcels`` calls a parcel: the state's StratMap file for the county gives it for the
geographic id (``geo_ids``), and an account whose id is not there keeps no parcel link.
"""

from __future__ import annotations

import csv
import html
import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any, ClassVar
from urllib.parse import quote

from equity.adapters.base import FetchRequest
from equity.adapters.tx.district_delinquent import (
    Accounts,
    AngelinaDelinquent,
    _day,
    _dec,
    _words,
)
from equity.adapters.tx.stratmap import TexasStratMapParcels

# Red River: MM = accounts, MR = bills, MS = bills and unpaid tax per year (start, end from 0).
MM = {"owner1": (334, 384), "addr0": (384, 434), "addr1": (434, 484), "addr2": (484, 534),
      "city": (534, 584), "state": (584, 604), "zip": (604, 622), "legal": (36, 160)}  # fmt: skip
GEO = (0, 24)
MR = {"year": (30, 34), "due": (75, 87), "late_from": (87, 97)}
# Kerr: the packed numbers are 5-letter unit, year, value (cents), ... and the delinquency date.
KERR_WIDTHS = (10, 7, 2)  # the export cut the owner's name into pieces and trimmed each
KERR_UNIT = re.compile(r"\d{44}.{5}(\d{4})\d{42}(\d{8})")
LEGAL_ENTITY = re.compile(r"[^A-Z0-9]+")

GeoIds = Mapping[str, tuple[str, str]]


def letters(name: str) -> str:
    return LEGAL_ENTITY.sub("", name.upper())


def geo_ids(rows: Iterable[Mapping[str, Any]]) -> dict[str, tuple[str, str]]:
    """Geographic id: (property id, owner), for the ids that name one property."""
    out: dict[str, set[tuple[str, str]]] = {}
    for r in rows:
        geo, prop = (str(r.get(k) or "").strip() for k in ("GEO_ID", "PROP_ID"))
        if geo and prop not in ("", "0"):
            owner = _words(str(r.get("OWNER_NAME") or ""))
            out.setdefault(geo, set()).add((prop, owner))
    return {g: next(iter(v)) for g, v in out.items() if len(v) == 1}


def red_river_accounts(content: bytes, today: date) -> list[dict[str, Any]]:
    """Tax past its delinquency date, per account. The bills must add up to the counts and
    amounts the export prints for each year."""
    z = zipfile.ZipFile(io.BytesIO(content))
    text = {n.rsplit("/", 1)[-1][:2]: z.read(n).decode("cp1252", "replace").splitlines()
            for n in z.namelist()}  # fmt: skip

    def cut(line: str, spans: Mapping[str, tuple[int, int]]) -> dict[str, str]:
        return {k: _words(line[a:b]) for k, (a, b) in spans.items()}

    people = {line[slice(*GEO)].strip(): cut(line, MM) for line in text["MM"] if line.strip()}
    acc = Accounts()
    count: Counter[str] = Counter()
    total: dict[str, Decimal] = {}
    for line in text["MR"]:
        geo, r = line[slice(*GEO)].strip(), cut(line, MR)
        if not geo:
            continue
        year, due, late = r["year"], _dec(r["due"]), _day(r["late_from"])
        count[year] += 1
        total[year] = total.get(year, Decimal(0)) + due
        if late is None or late > today or geo not in people:
            continue
        p = people[geo]
        acc.add(geo, int(year), due,
                {"owner1": p["owner1"], "addr1": p["addr1"] if p["addr2"] else "",
                 "addr2": p["addr2"] or p["addr1"], "city": p["city"], "state": p["state"],
                 "zip": p["zip"], "legal": p["legal"]}, "")  # fmt: skip
    printed = {r[0]: (int(r[1]), Decimal(r[2])) for r in
               (line.split("\t") for line in text["MS"]) if r[0].isdigit()}  # fmt: skip
    read = {y: (count[y], total[y]) for y in count}
    if read != printed:
        bad = sorted(y for y in {*read, *printed} if read.get(y) != printed.get(y))
        raise ValueError(f"red_river_accounts: read {bad} unlike the export's own totals")
    return acc.result()


def kerr_name(pieces: list[str]) -> str:
    """The owner's name, joined from its pieces. A piece shorter than its width ended in a space.
    A full piece may have too: that space is lost, except after a comma or where the parcel
    list spells the name."""
    out = ""
    for i, piece in enumerate(pieces):
        width = KERR_WIDTHS[i] if i < len(KERR_WIDTHS) else 0
        out += piece + (" " if len(piece) < width else "")
    return _words(out.replace(",", ", "))


def kerr_accounts(table: Iterable[list[str]], ids: GeoIds, today: date) -> list[dict[str, Any]]:
    acc = Accounts()
    for r in table:
        packed = KERR_UNIT.match(r[11]) if len(r) == 20 else None
        if packed is None or not r[1][:12].isdigit():
            raise ValueError("kerr_accounts: a row is not in the known layout")
        geo, late = r[0].strip(), _day(packed[2])
        if late is None or late >= today:
            continue
        name = kerr_name([r[1][12:], r[2], r[3], r[4]])
        spelled = ids.get(geo, ("", ""))[1]
        if letters(spelled) == letters(name):
            name = spelled
        acc.add(geo or f"OWNER-{int(r[1][:12])}", int(packed[1]),
                (_dec(r[12][32:48]) + _dec(r[12][48:64])) / 100,
                {"owner1": name, "addr1": _words(r[5]), "addr2": _words(r[6]),
                 "city": _words(r[7]), "state": r[8], "zip": r[9].split(" ")[0],
                 "legal": _words(r[10][1:])}, "P" if re.match(r"P\d", geo) else "",
                suit=_words(r[12][74:]), code="" if r[12][64:74].strip() == "N"
                else _words(r[12][64:74]))  # fmt: skip
    return acc.result()


class GeoDelinquent(AngelinaDelinquent):
    """A roll keyed by geographic id; ``cad_id`` is the property id StratMap gives for it."""

    adapter_version: ClassVar[str] = "1"

    @staticmethod
    def order(m: re.Match[str]) -> tuple[int, ...]:
        return tuple(int(g) for g in m.groups()[1:])

    def file_url(self) -> str:
        return quote(html.unescape(super().file_url()), safe=":/%?=&")

    def ids(self) -> dict[str, tuple[str, str]]:
        maps = TexasStratMapParcels()
        maps.client.min_interval_s = max(2.0, maps.client.min_interval_s)
        return geo_ids(row for p in maps.partitions() if p["county_fips"] == self.county[2:]
                       for row in maps.attributes(maps.fetch(FetchRequest(p))))  # fmt: skip

    def read(self, content: bytes, ids: GeoIds, today: date) -> list[dict[str, Any]]:
        raise NotImplementedError

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        resp = self.ranges.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {url}")
        ids = self.ids()
        rows = self.read(resp.content, ids, today)
        for r in rows:
            r["cad_id"] = ids.get(r["account"], ("", ""))[0]
        return rows

    def parcel_key(self, row: Mapping[str, Any]) -> str | None:
        return str(row.get("cad_id") or "") or None


class RedRiverDelinquent(GeoDelinquent):
    source_id: ClassVar[str] = "tx.red_river.tax_roll_delinquent"
    county: ClassVar[str] = "48387"
    label: ClassVar[str] = "Red River County"
    creditor: ClassVar[str] = "Red River County Tax Assessor-Collector"
    page: ClassVar[str] = "https://www.co.red-river.tx.us/page/redriver.County.Assessor.Collector"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'href="([^"]*/TaxRoll_RedRiver_Flat_V\d+_(20\d\d)_(\d\d)_(\d\d)\.zip)"',
        re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Red River County Tax Assessor-Collector page, the current tax roll: a free zip, no "
        "login, CAPTCHA or fee; no limit on use, copying or automated access stated there, and "
        "no terms, disclaimer or privacy page linked from it. No robots.txt (404)."
    )

    def read(self, content: bytes, ids: GeoIds, today: date) -> list[dict[str, Any]]:
        return red_river_accounts(content, today)


class KerrDelinquent(GeoDelinquent):
    source_id: ClassVar[str] = "tx.kerr.tax_roll_delinquent"
    county: ClassVar[str] = "48265"
    label: ClassVar[str] = "Kerr County"
    creditor: ClassVar[str] = "Kerr County Tax Assessor-Collector"
    page: ClassVar[str] = (
        "https://www.kerrcountytx.gov/kerr-county-all-departments/"
        "kerr-county-tax-assessor-collector"
    )
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'href="([^"]*coll_dat[^"]*?(\d\d)-(\d\d)-(20\d\d)\.csv)"', re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Kerr County Tax Assessor-Collector page, 'Delinquent Tax Roll': a free csv, no login, "
        "CAPTCHA or fee; no limit on use, copying or automated access stated there, and no terms, "
        "disclaimer or privacy page linked from it. robots.txt of the county's file server "
        "(legacy.co.kerr.tx.us) bars pdf and image files and some folders, not this csv."
    )

    @staticmethod
    def order(m: re.Match[str]) -> tuple[int, ...]:
        return int(m[4]), int(m[2]), int(m[3])

    def read(self, content: bytes, ids: GeoIds, today: date) -> list[dict[str, Any]]:
        text = content.decode("cp1252", "replace")
        return kerr_accounts(csv.reader(io.StringIO(text)), ids, today)


GEO_DELINQUENT = (KerrDelinquent, RedRiverDelinquent)
