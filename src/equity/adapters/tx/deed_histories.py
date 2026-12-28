"""Deed histories two Texas appraisal districts post with their data exports: every transfer the
district entered on each parcel, with names, date, reference and the district's deed code.

  tx.fort_bend.deeds   Fort Bend CAD, 'Property Data Export' (monthly): a zip of zips, whose
      'Property Data - Sales' member is one comma-separated file with a header (925,525 rows on
      2026-12-10): DeedDate, InstrumentNumber, Book, Page, PrevOwnerName, InstrumentType. The
      previous owner is the grantor (on 90% of parcels it is not the present owner on the
      latest row). No grantee column: none is loaded, and none is inferred from the next row.
      Plat entries ('P', 'Slide 20240215') are not transfers and are left out. Parcels are
      keyed by QuickRefID, as in the district's public parcel layer.
  tx.brazoria.sales    Brazoria County AD, 'ProTax Export' (monthly): a zip whose member
      PROTAX_SalesExport_Exclude_Confidential_Sales.txt is pipe-separated with no header
      (331,811 rows, 55 fields, November 2026). Only that member is read: the district posts
      another that includes confidential sales. Fields found from the rows themselves:
        3, 4   grantee, grantor: a parcel's next transfer names field 3 as its field 4 on
               129,483 pairs, the other way round on 3,470
        6, 8   the clerk's year and number ('2022' / '034707'), printed as volume and page
        7, 10  the deed's date and the recording date: numbers run in order of field 10
               (99% within a year), not of field 7, and it is mostly 0 to 10 days later
      The price fields are the district's own research (surveys, MLS), not the deed's: they
      are not loaded.

Neither district publishes a key to its codes that can be read here, so only codes that spell a
deed are DEED and every other row is OTHER; the code stays in doc_type_raw. Rows are loaded from
the data window's first day, by recording date where there is one, else by the deed's date. A
transfer with no document number and no volume and page is numbered by cad_rolls.district_key.
"""

from __future__ import annotations

import csv
import json
import re
import tempfile
import zipfile
from abc import abstractmethod
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import Fetched, HealthReport, NormalizedRow
from equity.adapters.http import RangeClient
from equity.adapters.rows import RecordContext
from equity.adapters.tx.cad_rolls import (
    CadRollAdapter,
    RemoteZip,
    district_key,
    join,
    mdy,
    rows_by_key,
)
from equity.adapters.tx.pacs_districts import ANCHOR, newest_export
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

FIRST_DAY = date(2016, 12, 11)
COLUMNS = ("account", "code", "signed", "recorded", "number", "book", "page", "grantor",
           "grantee")  # fmt: skip


class DeedHistory(CadRollAdapter):
    """One district's transfer file. Subclasses say where it is (`export_url`) and turn it into
    COLUMNS rows (`transfers`); dates are ISO or ''."""

    adapter_version: ClassVar[str] = "1"
    key_table: ClassVar[str] = "transfer"
    key_column: ClassVar[str] = "account"
    pii_fields: ClassVar[tuple[str, ...]] = ("grantor", "grantee")
    placeholders: ClassVar[frozenset[str]] = frozenset(
        {"UNKNOWN", "UNKNOWN OWNER", "CONFIDENTIAL", "CONFIDENTIAL OWNER"})  # fmt: skip
    page: ClassVar[str]
    terms: ClassVar[str]
    checked: ClassVar[str]
    deed_codes: ClassVar[frozenset[str]]

    def __init__(self, client: RangeClient | None = None) -> None:
        self.client = client or RangeClient(min_interval_s=3.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {"source_id": self.source_id, "kind": "assessor", "jurisdiction": self.county,
                "access_method": "bulk", "base_url": self.page, "terms_url": self.page,
                "terms_summary": self.terms, "terms_checked_on": self.checked,
                "robots_checked_on": self.checked, "cost_model": "free"}  # fmt: skip

    @abstractmethod
    def newest(self, page: str) -> str | None:
        """The current export's address, from the district's page."""

    @abstractmethod
    def transfers(self, z: RemoteZip) -> Iterator[list[str]]:
        """COLUMNS rows of every transfer in the window."""

    def export_url(self) -> str:
        resp = self.client.get(self.page)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {self.page}")
        url = self.newest(resp.content.decode("utf-8", "replace"))
        if url is None:
            raise RuntimeError(f"{self.source_id}: no export link on {self.page}")
        return url

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        url = self.export_url()
        meta = {"export": url, "file_date": None,
                "retrieved_at": self.client.now().astimezone(UTC).isoformat()}  # fmt: skip
        return {"transfer": (COLUMNS, self.transfers(RemoteZip(self.client, url)))}, meta

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        found = rows_by_key(con, "transfer", "account", keys)
        # A row printed twice for a parcel is one transfer.
        return [{"account": k, "transfers": list({json.dumps(t, sort_keys=True): t
                 for t in found[k]}.values())} for k in keys if k in found]  # fmt: skip

    def is_deed(self, t: Mapping[str, Any]) -> bool:
        return t["code"] in self.deed_codes

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        latest = fetched.retrieved_at.astimezone(UTC).date().isoformat()
        for r in json.loads(fetched.content).get("rows") or []:
            account = str(r["account"])
            for t in r["transfers"]:
                on = t["recorded"] or t["signed"]
                if max(on, t["signed"]) > latest:  # a mistyped year
                    continue
                uid = stable_id(self.source_id, *(str(t[c]) for c in COLUMNS))
                ctx = RecordContext(fetched, self.county, uid, "transfer", t)
                yield ctx.source_record()
                paged = bool(t["book"] and t["page"])
                number = t["number"] or (None if paged else district_key(account, on))
                yield ctx.fact(
                    "instrument", instrument_uid=uid, instrument_number=number, book_type=None,
                    book=t["book"] if paged else None, page=t["page"] if paged else None,
                    doc_type_raw=f"{self.label} deed history"
                    + (f", code {t['code']}" if t["code"] else ""),
                    doc_type="DEED" if self.is_deed(t) else "OTHER",
                    recorded_on=date.fromisoformat(on), recorded_seq=None,
                    executed_on=date.fromisoformat(t["signed"]) if t["signed"] else None,
                    consideration=None, principal_amount=None, max_secured_amount=None,
                    maturity_date=None, amount_source=None, legal_desc_raw=None,
                )  # fmt: skip
                yield ctx.fact("instrument_parcel", instrument_uid=uid,
                               parcel_uid=f"{self.county}-{account}", method="index_parcel_id",
                               evidence={"account": account})  # fmt: skip
                for role in ("grantor", "grantee"):
                    name = t[role]
                    if not name or name.upper() in self.placeholders:
                        continue
                    nc = classify(name)
                    pid = stable_id(self.source_id, account, role, clean(name))
                    yield ctx.fact("party", party_id=pid, raw_name=name,
                                   party_kind=nc.party_kind, org_form=nc.org_form,
                                   org_name_norm=nc.org_name_norm, address_id=None)  # fmt: skip
                    yield ctx.fact("instrument_party", instrument_uid=uid, party_id=pid,
                                   role=role, seq=1)  # fmt: skip

    def health(self) -> HealthReport:
        try:
            z = RemoteZip(self.client, self.export_url())
            ok = self.member.lower() in z.members()
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, ok, datetime.now(UTC), f"export {z.url}",
                            shape=(self.member,))  # fmt: skip

    member: ClassVar[str]


def _in_window(day: str | None) -> bool:
    return day is not None and date.fromisoformat(day) >= FIRST_DAY


class FortBendDeeds(DeedHistory):
    source_id: ClassVar[str] = "tx.fort_bend.deeds"
    county: ClassVar[str] = "48157"
    label: ClassVar[str] = "Fort Bend CAD"
    slices: ClassVar[int] = 40
    member: ClassVar[str] = "Property Data - Sales.zip"
    page: ClassVar[str] = "https://www.fbcad.org/certified-and-supplements-reports/"
    # DG, DSW, DW: general, special and plain warranty deed (WVL: with vendor's lien); DQ
    # quitclaim; DST substitute trustee's deed; D deed.
    deed_codes: ClassVar[frozenset[str]] = frozenset(
        {"D", "DG", "DGWVL", "DQ", "DST", "DSW", "DSWVL", "DW"})  # fmt: skip
    terms: ClassVar[str] = (
        "Fort Bend Central Appraisal District Prelim/Certified/Supplemental data page: free "
        "zips, no login, CAPTCHA or fee; no limit on use or automated access stated there. The "
        "only policy linked is the board's Public Access Policy (public meetings; nothing on "
        "data). robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"

    def newest(self, page: str) -> str | None:
        """The export of the latest upload month: '/2026/12/December-2026-Property-Data-Export.zip'
        (some months' files are named by day)."""
        found = [(m[1], m[2], href) for href, _ in ANCHOR.findall(page)
                 if (m := re.search(r"/(20\d\d)/(\d\d)/[^/]*Property-Data-Export[^/]*\.zip$",
                                    href, re.I))]  # fmt: skip
        return max(found, key=lambda f: f[:2])[2] if found else None

    def transfers(self, z: RemoteZip) -> Iterator[list[str]]:
        # The member is itself a zip (18 MB): inflated through a temporary file.
        with tempfile.TemporaryDirectory() as tmp:
            inner = Path(tmp) / "sales.zip"
            with inner.open("wb") as f:
                for chunk in z.chunks(self.member):
                    f.write(chunk)
            with zipfile.ZipFile(inner) as zf:
                names = [i.filename for i in zf.infolist() if i.file_size]
                if len(names) != 1:
                    raise RuntimeError(f"{self.source_id}: {len(names)} files in {self.member}")
                with zf.open(names[0]) as raw:
                    lines = (line.decode("utf-8-sig", "replace") for line in raw)
                    yield from self.rows(csv.DictReader(lines))

    @staticmethod
    def rows(reader: Iterable[Mapping[str, str]]) -> Iterator[list[str]]:
        for r in reader:
            signed = mdy((r["DeedDate"] or "").split(" ")[0])
            if r["InstrumentType"] == "P" or not _in_window(signed) or not r["QuickRefID"]:
                continue
            yield [r["QuickRefID"], r["InstrumentType"], signed or "", "",
                   join(*r["InstrumentNumber"].split()), r["Book"].strip(), r["Page"].strip(),
                   join(*r["PrevOwnerName"].split()), ""]  # fmt: skip


class BrazoriaSales(DeedHistory):
    source_id: ClassVar[str] = "tx.brazoria.sales"
    county: ClassVar[str] = "48039"
    label: ClassVar[str] = "Brazoria CAD"
    slices: ClassVar[int] = 8
    member: ClassVar[str] = "PROTAX_SalesExport_Exclude_Confidential_Sales.txt"
    page: ClassVar[str] = "https://brazoriacad.org/public-gis-and-property-data-downloads/"
    # WD warranty deed, DV deed with vendor's lien, QC quitclaim: 99% of the rows in the window
    deed_codes: ClassVar[frozenset[str]] = frozenset({"DV", "QC", "WD"})
    terms: ClassVar[str] = (
        "Brazoria County Appraisal District 'Public GIS and Property Data Downloads' page, "
        "'ProTax Export': a free zip, no login, CAPTCHA or fee. Its disclaimer covers accuracy "
        "only ('for informational purposes'), and the site's privacy policy says nothing on "
        "use or automated access. robots.txt (2xx) disallows only /wp-admin/."
    )
    checked: ClassVar[str] = "2026-12-23"
    FIELDS: ClassVar[int] = 55

    def newest(self, page: str) -> str | None:
        """The month is only in the address: '/2026/11/ProTax_November_2026.zip'."""
        return newest_export(page, self.page, re.compile(r"/(20\d\d)/(\d\d)/ProTax_[^/]*\.zip$",
                                                         re.I))  # fmt: skip

    def transfers(self, z: RemoteZip) -> Iterator[list[str]]:
        yield from self.rows(z.lines(self.member))

    @classmethod
    def rows(cls, lines: Iterable[bytes]) -> Iterator[list[str]]:
        for line in lines:
            f = [join(*v.replace("\0", " ").split())
                 for v in line.decode("cp1252", "replace").split("|")]  # fmt: skip
            if len(f) != cls.FIELDS or not f[0].isdigit():
                continue
            signed, recorded = mdy(f[7]), mdy(f[10])
            if not _in_window(recorded or signed):
                continue
            yield [f[0], f[5], signed or "", recorded or "", "", f[6], f[8], f[4], f[3]]


DEED_HISTORIES = (BrazoriaSales, FortBendDeeds)
