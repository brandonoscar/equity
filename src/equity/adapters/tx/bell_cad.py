"""Bell (TX) Tax Appraisal District certified export: the roll, and every ownership transfer.

The district's Data Portal links one zip a year ('2026 Bell County Certified Export') of
tab-separated members with a header line. Two sources read it:

  tx.bell.cad_roll   ExternalNal (name, mailing and situs address, values, use code, and the
                     deed of record: the clerk's document number and RECD DATE) and the
                     homestead codes in ExternalExemptions (HS, DVHS): the shared roll form of
                     equity.adapters.tx.cad_rolls.
  tx.bell.sales      ExternalSale: one row per transfer the district entered on a parcel, with
                     grantor, grantee, date and document number or volume and page. Rows
                     dated in the data window are loaded, with both parties.

Read from the 2026 file (633,905 transfer rows, 167,065 parcels):
  sale_date   the date on the deed. RECD DATE is the clerk's recording date: its year is the
              document number's for 99.8% of parcels, and it is mostly 0 to 10 days after
              sale_date. A transfer is recorded_on RECD DATE where the roll names that same
              document, else on sale_date (as in the other district transfer tables).
  instr_num   a spreadsheet turned about a third of the numbers into '2.014E+11'. Such a
              number is filled from the roll when the roll's own number for the parcel rounds
              to it, and is otherwise dropped, never rebuilt. A transfer left with no
              reference is numbered by cad_rolls.district_key.
  instr_cd    a number the district publishes no key for (its property search is closed to
              robots). It is kept in doc_type_raw and not interpreted. Rows whose grantor and
              grantee are the same name (94-99% of codes 4, 16, 0, 19 and 21: splits, roll
              conversions, corrections) are OTHER. Rows that change the name are DEED: where
              one is a parcel's latest transfer, its grantee is the owner on the roll.
  price       always 0 (Texas is a non-disclosure state): not loaded.
"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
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
    money,
    rows_by_key,
)
from equity.adapters.tx.pacs_districts import drop_future_deeds, newest_export
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PAGE = "https://bellcad.org/data-portal/"
COUNTY = "48027"
TITLE = re.compile(r"^(20\d\d) Bell County Certified Export$", re.I)
NAL, SALE, EXEMPT = "externalnal.tab", "externalsale.tab", "externalexemptions.tab"
FIRST_DAY = date(2016, 12, 11)
HOMESTEAD = frozenset({"HS", "DVHS"})
# column name in ExternalNal -> name in the cache
NAL_COLUMNS = {
    "PARCEL ID": "account", "NAME": "name", "NAME2": "name2", "MAIL ADDRESS LINE 1": "mail1",
    "MAIL ADDRESS LINE 2": "mail2", "MAIL CITY": "mail_city", "MAIL STATE": "mail_state",
    "MAIL ZIP": "mail_zip", "SITUS STREET NUM": "situs_num", "SITUS STREET NAME": "situs_street",
    "SITUS UNIT": "situs_unit", "SITUS CITY": "situs_city", "SITUS STREET SFX": "situs_suffix",
    "RECD DATE": "recd", "INSTRUMENT NUM": "number", "PARCEL USE CD": "use_code",
    "LAND MKT VALUE": "land", "TOTAL BUILDING VALUE": "building", "MKT VAL": "market",
    "ASSESSED VALUE": "assessed",
}  # fmt: skip
SALE_COLUMNS = ("parcel_id", "instr_cd", "sale_date", "or_book", "or_page", "instr_num",
                "grantee", "grantor")  # fmt: skip


def tab_rows(lines: Iterable[bytes]) -> Iterator[dict[str, str]]:
    """Rows of a tab-separated member whose fields are quoted when they hold a comma. A line
    with fewer or more fields than the header (a record broken over two lines) is skipped,
    never read into the wrong columns."""
    it = iter(lines)
    head = next(it, None)
    if head is None:
        return
    cols = [h.strip() for h in head.decode("utf-8-sig", "replace").split("\t")]
    for line in it:
        rec = next(csv.reader([line.decode("cp1252", "replace")], delimiter="\t"), [])
        if len(rec) == len(cols):
            yield dict(zip(cols, (v.strip() for v in rec), strict=True))


def full_number(printed: str, roll_number: str) -> str | None:
    """A transfer's document number: as printed when whole; the roll's number for the parcel
    when the printed one was rounded ('2.014E+11') and the roll's rounds to it; else None."""
    s = printed.strip()
    if re.fullmatch(r"\d[\d-]*[A-Z]?", s):
        return s if s.strip("0-") else None
    if re.fullmatch(r"\d(?:\.\d+)?E\+\d+", s) and roll_number.isdigit():
        digits = len(s.split("E")[0].replace(".", ""))
        if f"{float(roll_number):.{digits - 1}E}" == f"{float(s):.{digits - 1}E}":
            return roll_number
    return None


def transfer(r: Mapping[str, str], roll: Mapping[str, str] | None) -> dict[str, Any] | None:
    """One ExternalSale row as a transfer row; None when it is undated or before the window."""
    sold = mdy(r["sale_date"])
    if sold is None or date.fromisoformat(sold) < FIRST_DAY:
        return None
    roll_number = roll["number"] if roll else ""
    number = full_number(r["instr_num"], roll_number)
    book, page = r["or_book"], r["or_page"]
    if book.lower().startswith("deed num"):  # the number typed into the page field
        number, book, page = number or full_number(page, ""), "", ""
    if not (re.search(r"[1-9]", book) and re.search(r"[1-9]", page)):
        book = page = ""
    recorded = mdy(roll["recd"]) if roll and number and number == roll_number else None
    return {
        "code": r["instr_cd"], "sold": sold, "recorded": recorded, "number": number,
        "book": book or None, "page": page or None,
        "grantor": join(*r["grantor"].split()), "grantee": join(*r["grantee"].split()),
    }  # fmt: skip


class _BellExport(CadRollAdapter):
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = COUNTY
    label: ClassVar[str] = "Bell CAD"
    key_table: ClassVar[str] = "nal"
    key_column: ClassVar[str] = "account"
    page: ClassVar[str] = PAGE
    title: ClassVar[re.Pattern[str]] = TITLE
    terms: ClassVar[str] = (
        "Tax Appraisal District of Bell County Data Portal, 'Certified Data': free "
        "zips, no login, CAPTCHA or fee; no limit on use or automated access stated "
        "there and no terms-of-use page linked from it. robots.txt (2xx) disallows only "
        "/wp-admin/, for every agent it names (ClaudeBot included), with "
        "Content-Signal ai-train=no: the files are parsed by fixed rules."
    )
    placeholders: ClassVar[frozenset[str]] = frozenset({"CONFIDENTIAL OWNER", "UNKNOWN"})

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
            "terms_summary": self.terms,
            "terms_checked_on": "2026-12-23",
            "robots_checked_on": "2026-12-23",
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

    def _nal(self, z: RemoteZip) -> Iterator[list[str]]:
        for r in tab_rows(z.lines(NAL)):
            if r["PARCEL ID"].isdigit():
                yield [r[c] for c in NAL_COLUMNS]

    def _meta(self, url: str) -> dict[str, Any]:
        return {"export": url, "file_date": None,
                "retrieved_at": self.client.now().astimezone(UTC).isoformat()}  # fmt: skip

    def health(self) -> HealthReport:
        try:
            z = RemoteZip(self.client, self.export_url())
            names = set(z.members())
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(self.source_id, {NAL, SALE, EXEMPT} <= names, datetime.now(UTC),
                            f"export {z.url}",
                            shape=tuple(sorted(n for n in names if n)))  # fmt: skip


class BellCadRoll(_BellExport):
    source_id: ClassVar[str] = "tx.bell.cad_roll"
    slices: ClassVar[int] = 21

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        url = self.export_url()
        z = RemoteZip(self.client, url)
        homestead = {r["parcel_id"] for r in tab_rows(z.lines(EXEMPT))
                     if r["EXEMPT CD"] in HOMESTEAD}  # fmt: skip
        nal = ([*rec, "T" if rec[0] in homestead else "F"] for rec in self._nal(z))
        return {"nal": ((*NAL_COLUMNS.values(), "homestead"), nal)}, self._meta(url)

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        year = (
            int(m.group(1))
            if (m := re.search(r"/(20\d\d)-(?:Bell|Certified)", meta["export"]))
            else None
        )
        recs = rows_by_key(con, "nal", "account", keys)
        return [drop_future_deeds(roll_row(recs[k], year), meta) for k in keys if k in recs]


def roll_row(recs: Sequence[Mapping[str, str]], year: int | None) -> dict[str, Any]:
    r = recs[0]
    names = list(dict.fromkeys(join(x["name"], x["name2"]) for x in recs if x["name"]))
    recd = mdy(r["recd"])
    number = r["number"] if re.search(r"[1-9]", r["number"]) else None
    return {
        "account": r["account"],
        "owners": [{"seq": i, "name": n} for i, n in enumerate(names, start=1)],
        "mail_address1": r["mail1"], "mail_address2": r["mail2"], "mail_city": r["mail_city"],
        "mail_state": r["mail_state"], "mail_zip": r["mail_zip"],
        "situs_address": join(r["situs_num"], r["situs_street"], r["situs_suffix"],
                              r["situs_unit"]),
        "situs_city": r["situs_city"], "situs_zip": None, "state_class": r["use_code"],
        "tax_year": year, "land": money(r["land"]), "improvement": money(r["building"]),
        "market": money(r["market"]), "assessed": money(r["assessed"]),
        "homestead": r["homestead"] == "T",
        "deeds": [{"number": number, "book": None, "page": None, "date": recd}]
        if recd and number else [],
    }  # fmt: skip


class BellSales(_BellExport):
    source_id: ClassVar[str] = "tx.bell.sales"
    slices: ClassVar[int] = 16
    key_table: ClassVar[str] = "sale"
    key_column: ClassVar[str] = "parcel_id"
    pii_fields: ClassVar[tuple[str, ...]] = ("grantor", "grantee")

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        url = self.export_url()
        z = RemoteZip(self.client, url)
        sales = ([r[c] for c in SALE_COLUMNS] for r in tab_rows(z.lines(SALE))
                 if r["parcel_id"].isdigit())  # fmt: skip
        return {"nal": (tuple(NAL_COLUMNS.values()), self._nal(z)),
                "sale": (SALE_COLUMNS, sales)}, self._meta(url)  # fmt: skip

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        roll = rows_by_key(con, "nal", "account", keys)
        sales = rows_by_key(con, "sale", "parcel_id", keys)
        out = []
        for k in keys:
            nal = roll.get(k)
            found = [t for r in sales.get(k, ()) if (t := transfer(r, nal[0] if nal else None))]
            unique = {json.dumps(t, sort_keys=True): t for t in found}
            if unique:
                out.append({"account": k, "transfers": list(unique.values())})
        return out

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        latest = fetched.retrieved_at.astimezone(UTC).date().isoformat()
        for r in json.loads(fetched.content).get("rows") or []:
            account = str(r["account"])
            for t in r["transfers"]:
                on = t["recorded"] or t["sold"]
                if max(on, t["sold"]) > latest:  # a mistyped year
                    continue
                key = "|".join(
                    str(t[c] or "")
                    for c in ("sold", "code", "number", "book", "page", "grantor", "grantee")
                )
                uid = stable_id(self.source_id, account, key)
                ctx = RecordContext(fetched, COUNTY, uid, "transfer", {"account": account, **t})
                yield ctx.source_record()
                same = clean(t["grantor"]) == clean(t["grantee"])
                number = t["number"] or (None if t["book"] else district_key(account, t["sold"]))
                yield ctx.fact(
                    "instrument", instrument_uid=uid, instrument_number=number,
                    book_type="OR" if t["book"] else None, book=t["book"], page=t["page"],
                    doc_type_raw="Bell CAD ownership transfer"
                    + (f", instrument code {t['code']}" if t["code"] else ""),
                    doc_type="OTHER" if same else "DEED", recorded_on=date.fromisoformat(on),
                    recorded_seq=None, executed_on=date.fromisoformat(t["sold"]),
                    consideration=None, principal_amount=None, max_secured_amount=None,
                    maturity_date=None, amount_source=None, legal_desc_raw=None,
                )  # fmt: skip
                yield ctx.fact("instrument_parcel", instrument_uid=uid,
                               parcel_uid=f"{COUNTY}-{account}", method="index_parcel_id",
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


BELL = (BellCadRoll, BellSales)
