"""Delinquent tax rolls that eight Texas districts collecting their county's property tax
(Bell, Brown, Calhoun, Gillespie, Hood, Kendall, Trinity and Walker) and three county tax
offices (Angelina, Real, San Patricio) post with their downloads (all read 2026-12-23).
Each account with past-due tax is one instrument owed by its owner, as in
equity.adapters.tx.tarrant_taxroll,
whose normalization is shared: TAX_LIEN_STATE dated January 1 of the earliest unpaid year, or
COURT_ORDER dated the judgment where the roll prints one. Amounts are the base tax still due,
without penalty, interest or fees.

  tx.brown, tx.calhoun, tx.gillespie, tx.trinity, tx.walker   the PACS collection export:
      coll_dat.txt, one 1,457-byte record per bill (layout
      'True Automation Collection Transfer File Layout 8.0.50.x', in Gillespie's zip).
      Amounts are in cents; an account's bills are summed, credits included. None prints
      a judgment date; all but Gillespie print tax-suit numbers.
  tx.bell                   'Delinquent Roll Condensed', a weekly spreadsheet with a header, one
      row per account: base tax due, the years owed run together ('20252024', newest first),
      situs, owner, the mailing address in one string and the date of the data. The sheet
      stored the years as a number, which keeps 15 digits: of four or more years only the
      newest three are whole. Those accounts are dated by the oldest whole year and say so
      in the raw label. (The district's complete file is a .rar, not read.)
  tx.hood                   'Prior Year Delinquent Tax Roll': a CSV with a header, one row per
      account, year and taxing unit: tax less paid. It prints suit numbers and judgment dates.
      Year 9999 is suit costs (abstract fees), not tax: left out.
  tx.kendall                a spreadsheet with one row per account whose columns are numbered,
      not named: 1 account, 2 property type, 3-4 owner, 5-9 mailing address, 12 base tax,
      13 tax with penalty and interest (never below 12), 14 the years ('2016-2025').
  tx.angelina               the tax office's TRW file (the layout of equity.adapters.tx.dallas_trw,
      one record per account, year and taxing unit), with a report of its own record count and
      levy due that the reading must equal. The file is a snapshot (the one posted on
      2026-12-23 was run 2025-11-04), so 'past due' is judged on its run date, and bills
      paid since are still in it. A suit code (A or J) has no stated meaning beyond 'suit is
      pending': kept in the raw label, not read as a judgment.
  tx.san_patricio           the same TRW file, run 2026-12-07. Roll code I (262 accounts) has no
      stated meaning: kept in the raw label.
  tx.real                   a PDF with text, read by equity.adapters.tx.real_delinquent. It prints
      no property type; the raw label says none.

All property types are loaded; the type is in the raw label. Only real property (R) is linked to
a parcel: its account is the district's property id, PROP_ID in tx.statewide.parcels.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from abc import abstractmethod
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar
from urllib.parse import urljoin

from equity.adapters import fixed_width
from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import RangeClient
from equity.adapters.liens import xlsx_table
from equity.adapters.rows import canonical_json
from equity.adapters.tx import dallas_trw
from equity.adapters.tx.cad_rolls import RemoteZip, mdy
from equity.adapters.tx.pacs_districts import ANCHOR, SHEET, newest_export
from equity.adapters.tx.real_delinquent import CITY, real_accounts
from equity.adapters.tx.tarrant_taxroll import TarrantTaxRollDelinquent

# (name, start, end): 1-based inclusive positions of coll_dat.txt
COLL: tuple[tuple[str, int, int], ...] = (
    ("prop_id", 1, 12), ("prop_type", 13, 17), ("owner", 80, 149), ("addr1", 150, 209),
    ("addr2", 210, 269), ("addr3", 270, 329), ("city", 330, 379), ("state", 380, 429),
    ("zip", 430, 479), ("year", 790, 793), ("due_on", 836, 860), ("mno_due", 893, 908),
    ("ins_due", 909, 924), ("code", 925, 934), ("suit", 935, 984), ("judged_on", 1035, 1059),
    ("deferral_begin", 1188, 1212), ("deferral_end", 1213, 1237))  # fmt: skip
TYPES = {"R": "real property", "P": "business personal property", "MH": "mobile home",
         "MN": "mineral", "M": "mobile home", "N": "mineral", "Z": "other property"}  # fmt: skip
# Stand-ins for an owner who is unknown or withheld: the account is not loaded.
NOBODY = re.compile(r"\W*(UNKNOWN|CONFIDENTIAL|WITHHELD)\b", re.I)


TRW = (*(f for f in dallas_trw.FIELDS if f[0] != "total_due"),
       ("levy_due", 111, 121), ("deferral", 219, 219))  # fmt: skip


def _dec(v: str) -> Decimal:
    try:
        d = Decimal(v.strip().replace(",", "") or "0")
    except InvalidOperation:
        return Decimal(0)
    return d if d.is_finite() else Decimal(0)


def _day(v: str) -> date | None:
    """'01312020' or '1/31/2020' (1/1/1900 is Hood's empty date)."""
    s = v.strip()
    iso = mdy(f"{s[:2]}/{s[2:4]}/{s[4:]}" if re.fullmatch(r"\d{8}", s) else s)
    return date.fromisoformat(iso) if iso and iso > "1900-01-01" else None


class Accounts:
    """Unpaid tax added up per account; the owner and address are the latest year's."""

    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}

    def add(self, account: str, year: int, due: Decimal, owner: Mapping[str, str],
            kind: str, judged: date | None = None, suit: str = "", code: str = "",
            deferred: bool = False, installment: bool = False) -> None:  # fmt: skip
        a = self.rows.setdefault(account, {
            "due": {}, "judged": None, "lawsuits": set(), "codes": set(), "owner": (0, {}),
            "prop_type": kind, "deferred": False, "installment": False})  # fmt: skip
        a["due"][year] = a["due"].get(year, Decimal(0)) + due
        if year >= a["owner"][0]:
            a["owner"] = (year, dict(owner))
        if judged and (a["judged"] is None or judged > a["judged"]):
            a["judged"] = judged
        if suit:
            a["lawsuits"].add(suit)
        if code:
            a["codes"].add(code)
        a["deferred"] = a["deferred"] or deferred
        a["installment"] = a["installment"] or installment

    def result(self) -> list[dict[str, Any]]:
        out = []
        for account in sorted(self.rows):
            a = self.rows[account]
            due = sum(a["due"].values(), Decimal(0))
            years = sorted(y for y, d in a["due"].items() if d > 0)
            owner = a["owner"][1]
            if due <= 0 or not years or NOBODY.match(owner.get("owner1", "")):
                continue
            out.append({"account": account, **owner, "amount": f"{due:.2f}", "years": years,
                        "prop_type": a["prop_type"],
                        "judged": a["judged"].isoformat() if a["judged"] else None,
                        "lawsuits": sorted(a["lawsuits"]), "codes": sorted(a["codes"]),
                        "deferred": a["deferred"], "installment": a["installment"],
                        **({"bankruptcies": sorted(a["bankruptcies"])}
                           if a.get("bankruptcies") else {})})  # fmt: skip
        return out


def _words(*parts: str) -> str:
    return " ".join(" ".join(parts).split())


def pacs_accounts(lines: Iterable[bytes], today: date) -> list[dict[str, Any]]:
    """coll_dat.txt records whose due date has passed, per account."""
    acc = Accounts()
    for raw in lines:
        line = raw.decode("cp1252", "replace")
        r = {k: line[a - 1 : b].strip() for k, a, b in COLL}
        due_on = _day(r["due_on"])
        if not r["prop_id"].isdigit() or not r["year"].isdigit():
            continue
        if due_on is not None and due_on >= today:
            continue
        ended = _day(r["deferral_end"])
        acc.add(str(int(r["prop_id"])), int(r["year"]),
                (_dec(r["mno_due"]) + _dec(r["ins_due"])) / 100,
                {"owner1": _words(r["owner"]), "addr1": _words(r["addr1"]),
                 "addr2": _words(r["addr2"], r["addr3"]), "city": _words(r["city"]),
                 "state": r["state"], "zip": r["zip"]},
                r["prop_type"], judged=_day(r["judged_on"]), suit=_words(r["suit"]),
                code="" if r["code"] == "N" else _words(r["code"]),
                deferred=_day(r["deferral_begin"]) is not None
                and (ended is None or ended >= today))  # fmt: skip
    return acc.result()


def hood_accounts(rows: Iterable[Mapping[str, str]], today: date) -> list[dict[str, Any]]:
    """Hood's rows of a real tax year that are past due, per account."""
    acc = Accounts()
    for r in rows:
        year = int(r["yr"]) if r["yr"].isdigit() else 0
        if not 1900 < year < 2200:
            continue
        # Penalty starts on pidt; where it is empty, on February 1 of the next year (Tax Code
        # 31.02).
        if (_day(r["pidt"]) or date(year + 1, 2, 1)) > today:
            continue
        judged = _day(r["suitjdgdt"])
        acc.add(r["id"].strip(), year, _dec(r["tax"]) - _dec(r["paid"]),
                {"owner1": _words(r["owner_name"]), "addr1": _words(r["owner_line1"]),
                 "addr2": _words(r["owner_line2"], r["owner_line3"]),
                 "city": _words(r["owner_city"]), "state": r["owner_state"],
                 "zip": r["owner_zip"]},
                r["id"][:1], judged=judged if judged and judged <= today else None,
                suit=_words(r["suitnum"]), deferred=r["isdefer"] == "True",
                installment=r["isinstall"] == "True")  # fmt: skip
    return acc.result()


def kendall_accounts(table: Iterable[list[str]]) -> list[dict[str, Any]]:
    """Kendall's rows (the columns are numbered 0-14 in the header)."""
    out = []
    for r in table:
        years = re.fullmatch(r"((?:19|20)\d\d)-((?:19|20)\d\d)", r[14].strip()) \
            if len(r) > 14 else None  # fmt: skip
        amount = _dec(r[12]) if years else Decimal(0)
        owner = _words(r[3]) if years else ""
        if years is None or amount <= 0 or not owner or NOBODY.match(owner):
            continue
        # A name ending in '&' goes on in the next column; otherwise that column is a
        # care-of line or an address.
        second = _words(r[4]) if owner.endswith("&") else ""
        out.append({"account": r[1].strip(), "owner1": owner.rstrip("& "), "owner2": second,
                    "addr1": _words(r[5]), "addr2": _words(r[6]), "city": _words(r[7]),
                    "state": r[8].strip(), "zip": r[9].strip(), "amount": f"{amount:.2f}",
                    "years": sorted({int(years[1]), int(years[2])}),
                    "prop_type": r[2].strip()})  # fmt: skip
    return sorted(out, key=lambda x: str(x["account"]))


def bell_accounts(table: Iterable[list[str]]) -> list[dict[str, Any]]:
    """Bell's rows, one per account. The mailing address is split where it ends in a state and
    zip, and its city where that is the property's."""
    rows = iter(table)
    head = next(rows, [])
    out: list[dict[str, Any]] = []
    for cells in rows:
        r = dict(zip(head, cells, strict=True))
        owed = r["years_owed"].strip()
        whole = re.fullmatch(r"((?:19|20)\d\d){1,3}", owed[:12])
        if not re.fullmatch(r"\d+[A-Z]?", r["prop_id"]) or whole is None or len(owed) % 4:
            raise ValueError(f"bell_accounts: row {len(out) + 1} does not read")
        years = sorted({int(owed[i : i + 4]) for i in range(0, min(len(owed), 12), 4)})
        amount, owner = _dec(r["Base_Tax_Due"]), _words(r["Ownr_Name"])
        if amount <= 0 or not owner or NOBODY.match(owner):
            continue
        street, city = _words(r["Ownr_Addr"]), _words(r["situs_city"])
        m = re.fullmatch(r"(.*?),? ([A-Z]{2}) (\d{5}(?:-\d{4})?)", street)
        state, zipcode = (m[2], m[3]) if m else ("", "")
        street = m[1] if m else street
        if city and street.upper().endswith(" " + city.upper()):
            street = street[: -len(city)].rstrip(" ,")
        else:
            city = ""
        out.append({"account": r["prop_id"].lstrip("0"), "owner1": owner, "addr1": street,
                    "addr2": "", "city": city, "state": state, "zip": zipcode,
                    "amount": f"{amount:.2f}", "years": years,
                    "prop_type": r["prop_type"].strip(), "years_cut": len(owed) > 12})  # fmt: skip
    return sorted(out, key=lambda x: str(x["account"]))


def trw_accounts(content: bytes) -> list[dict[str, Any]]:
    """A TRW zip's unpaid levy per account, past due on the day the file was run. The unpaid
    accounts report in the zip gives the file's record count and levy due: a reading that does
    not equal both raises."""
    z = zipfile.ZipFile(io.BytesIO(content))
    names = {n.rsplit("/", 1)[-1].split(".")[0]: n for n in z.namelist()}
    ran = re.search(r"flat404\.[^/]*\.(20[0-9]{6})\.", names.get("flat404", ""))
    if ran is None or "tcs404p" not in names:
        raise ValueError("trw_accounts: no dated data file or no report in the zip")
    report = z.read(names["tcs404p"]).decode("cp1252", "replace")
    final = re.search(r"Final Totals +([0-9,]+) +[0-9,.]+ +([0-9,.]+)", report)
    acc = Accounts()
    count, total = 0, Decimal(0)
    with z.open(names["flat404"]) as raw:
        for b in raw:
            line = b.decode("cp1252", "replace")
            r = fixed_width.cut(line, fixed_width.inclusive(TRW))
            if not r["account"] or not r["year"].isdigit():
                continue
            due = _dec(r["levy_due"]) / 100
            count, total = count + 1, total + due
            if r["due_date"] >= ran[1]:
                continue
            acc.add(r["account"], int(r["year"]), due,
                    {"owner1": _words(r["owner"]), "addr1": _words(r["addr2"]),
                     "addr2": _words(r["addr3"], r["addr4"]), "city": _words(r["city"]),
                     "state": r["state"], "zip": r["zip"]},
                    r["roll"], suit=_words(r["suit"], r["cause"]),
                    deferred=r["deferral"] == "D", installment=r["agreement"] == "Y")  # fmt: skip
            if r["bankrupt"]:
                acc.rows[r["account"]].setdefault("bankruptcies", set()).add(
                    r["bankrupt_no"] or "on file")  # fmt: skip
    if final is None or (final[1], final[2]) != (f"{count:,}", f"{total:,.2f}"):
        raise ValueError(f"trw_accounts: read {count} records and {total}, the report prints "
                         f"{final.groups() if final else None}")  # fmt: skip
    return acc.result()


class DistrictDelinquent(TarrantTaxRollDelinquent):
    """One district's roll: the page, the pattern of the file's address and how it is read."""

    adapter_version: ClassVar[str] = "1"
    page: ClassVar[str]
    link: ClassVar[re.Pattern[str]]  # number groups: the upload year and month
    anchor: ClassVar[re.Pattern[str]] = ANCHOR
    terms: ClassVar[str]
    checked: ClassVar[str] = "2026-12-23"

    def __init__(self, client: RangeClient | None = None) -> None:
        self.ranges = client or RangeClient(min_interval_s=3.0, timeout_s=600.0)
        super().__init__(self.ranges)

    def source_row(self) -> Mapping[str, Any]:
        return {"source_id": self.source_id, "kind": "tax", "jurisdiction": self.county,
                "access_method": "bulk", "base_url": self.page, "terms_url": self.page,
                "terms_summary": self.terms, "terms_checked_on": self.checked,
                "robots_checked_on": self.checked, "cost_model": "free"}  # fmt: skip

    def file_url(self) -> str:
        resp = self.ranges.get(self.page)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {self.page}")
        url = newest_export(resp.content.decode("utf-8", "replace"), self.page, self.link,
                            self.anchor)  # fmt: skip
        if url is None:
            raise RuntimeError(f"{self.source_id}: no delinquent roll link on {self.page}")
        return url

    @abstractmethod
    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        """The roll's accounts with past-due tax."""

    def fetch(self, request: FetchRequest) -> Fetched:
        url = self.file_url()
        at = self.ranges.now()
        rows = self.accounts(url, at.date())
        limit = request.params.get("limit")
        if limit:
            rows = rows[: int(limit)]
        return Fetched(self.source_id, url, at, 200,
                       canonical_json({"file": url.rsplit("/", 1)[-1], "rows": rows}),
                       "application/json")  # fmt: skip

    def notes(self, row: Mapping[str, Any]) -> list[str]:
        kind = str(row.get("prop_type") or "")
        out = [TYPES.get(kind, f"roll code {kind}" if kind else "")]
        if row.get("deferred"):
            out.append("tax deferral")
        if row.get("years_cut"):
            out.append("and older years, cut off in the list")
        if row.get("codes"):
            out.append("district code " + ", ".join(row["codes"]))
        return [*(n for n in out if n), *super().notes(row)]

    def parcel_key(self, row: Mapping[str, Any]) -> str | None:
        if row.get("prop_type") != "R":
            return None
        return str(row["account"]).lstrip("R").lstrip("0") or None


class PacsDelinquent(DistrictDelinquent):
    member: ClassVar[str] = r"coll_dat\.txt"

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        z = RemoteZip(self.ranges, url)
        [name] = [n for n in z.members() if re.fullmatch(self.member, n)]
        return pacs_accounts(z.lines(name), today)


class BrownDelinquent(PacsDelinquent):
    source_id: ClassVar[str] = "tx.brown.tax_roll_delinquent"
    county: ClassVar[str] = "48049"
    label: ClassVar[str] = "Brown County"
    creditor: ClassVar[str] = "Brown County Appraisal District (tax collector)"
    page: ClassVar[str] = "https://brown-cad.org/downloads/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/Brown-CAD-Delq-[^/]*\.zip$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Brown County Appraisal District Downloads page: free zips, no login, CAPTCHA or fee; no "
        "limit on use or automated access stated there, and no terms-of-use page linked from it. "
        "robots.txt (2xx) disallows only /wp-admin/."
    )
    member: ClassVar[str] = r"brown cad delq [\d-]+\.txt"  # names come lowercased


class BellDelinquent(DistrictDelinquent):
    source_id: ClassVar[str] = "tx.bell.tax_roll_delinquent"
    county: ClassVar[str] = "48027"
    label: ClassVar[str] = "Bell County"
    creditor: ClassVar[str] = "Tax Appraisal District of Bell County (tax collector)"
    page: ClassVar[str] = "https://bellcad.org/data-portal/"
    anchor: ClassVar[re.Pattern[str]] = SHEET
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/BellCAD-Delinquent-Roll-Condensed-(20\d\d)(\d\d)(\d\d)\.xlsx$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Tax Appraisal District of Bell County Data Portal: a free spreadsheet, no login, CAPTCHA "
        "or fee; no limit on use or automated access stated there and no terms-of-use page linked "
        "from it. robots.txt (2xx) disallows only /wp-admin/, for every agent it names (ClaudeBot "
        "included), with Content-Signal ai-train=no: the file is parsed by fixed rules."
    )

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        resp = self.ranges.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {url}")
        return bell_accounts(xlsx_table(resp.content))

    def parcel_key(self, row: Mapping[str, Any]) -> str | None:
        key = super().parcel_key(row)  # '51316U' is an account, not a parcel id of the roll
        return key if key and key.isdigit() else None


class CalhounDelinquent(PacsDelinquent):
    source_id: ClassVar[str] = "tx.calhoun.tax_roll_delinquent"
    county: ClassVar[str] = "48057"
    label: ClassVar[str] = "Calhoun County"
    creditor: ClassVar[str] = "Calhoun County Appraisal District (tax collector)"
    page: ClassVar[str] = "https://calhouncad.org/data-downloads/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/Delinquent-Tax-Roll-as-of[^/]*\.zip$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Calhoun County Appraisal District Data Downloads page: free zips, no login, CAPTCHA or "
        "fee. The site's disclaimer is about accuracy; no limit on use or automated access, and "
        "no terms-of-use page linked. robots.txt (2xx) disallows only /wp-admin/."
    )


class GillespieDelinquent(PacsDelinquent):
    source_id: ClassVar[str] = "tx.gillespie.tax_roll_delinquent"
    county: ClassVar[str] = "48171"
    label: ClassVar[str] = "Gillespie County"
    creditor: ClassVar[str] = "Gillespie Central Appraisal District (tax collector)"
    page: ClassVar[str] = "https://gillespiecad.org/public-information/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/Delinquent-Tax-Roll-Export[^/]*\.zip$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Gillespie Central Appraisal District Public Information page, 'Data for Downloading': "
        "free zips, no login, CAPTCHA or fee. Its Data Download Disclaimer (PDF) says the files "
        "are provided 'as a public service' to simplify access to public information and "
        "disclaims accuracy; no limit on use or automated access. robots.txt (2xx) disallows "
        "only /wp-admin/."
    )


class TrinityDelinquent(PacsDelinquent):
    source_id: ClassVar[str] = "tx.trinity.tax_roll_delinquent"
    county: ClassVar[str] = "48455"
    label: ClassVar[str] = "Trinity County"
    creditor: ClassVar[str] = "Trinity County Appraisal District (tax collector)"
    page: ClassVar[str] = "https://trinitycad.net/public-information/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/DTR-AS-OF-[^/]*\.zip$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Trinity County Appraisal District Public Information page, 'Delinquent Tax Roll - text "
        "format': free zips, no login, CAPTCHA or fee; no limit on use or automated access "
        "stated there, and no terms-of-use page linked from it. robots.txt (2xx) disallows only "
        "/wp-admin/."
    )


class WalkerDelinquent(PacsDelinquent):
    source_id: ClassVar[str] = "tx.walker.tax_roll_delinquent"
    county: ClassVar[str] = "48471"
    label: ClassVar[str] = "Walker County"
    creditor: ClassVar[str] = "Walker County Appraisal District (tax collector)"
    page: ClassVar[str] = "https://walkercad.org/texas-public-information-act/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/Delinquent-Tax-Roll[^/]*\.zip$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Walker County Appraisal District Texas Public Information Act page: free zips, no "
        "login, CAPTCHA or fee; no limit on use or automated access stated there, and no "
        "terms-of-use page linked from it. robots.txt (2xx) disallows only /wp-admin/."
    )


class HoodDelinquent(DistrictDelinquent):
    source_id: ClassVar[str] = "tx.hood.tax_roll_delinquent"
    county: ClassVar[str] = "48221"
    label: ClassVar[str] = "Hood County"
    creditor: ClassVar[str] = "Hood Central Appraisal District (tax collector)"
    page: ClassVar[str] = "https://hoodcad.net/data-downloads/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/DELINQUENT-TAXES[^/]*PRIOR[^/]*\.zip$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Hood Central Appraisal District Data Downloads page, 'Delinquent Tax Roll Data' "
        "('updated monthly'): free zips, no login, CAPTCHA or fee; no limit on use or automated "
        "access stated there, and no terms-of-use page linked from it. robots.txt (2xx) "
        "disallows only /wp-admin/."
    )

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        z = RemoteZip(self.ranges, url)
        names = [n for n in z.members() if n.endswith(".csv")]
        if len(names) != 1:
            raise RuntimeError(f"{self.source_id}: {len(names)} csv files in {url}")
        lines = (b.decode("utf-8-sig", "replace") for b in z.lines(names[0]))
        return hood_accounts(csv.DictReader(lines), today)


class KendallDelinquent(DistrictDelinquent):
    source_id: ClassVar[str] = "tx.kendall.tax_roll_delinquent"
    county: ClassVar[str] = "48259"
    label: ClassVar[str] = "Kendall County"
    creditor: ClassVar[str] = "Kendall Appraisal District (tax collector)"
    page: ClassVar[str] = "https://kendallad.org/"
    anchor: ClassVar[re.Pattern[str]] = SHEET
    link: ClassVar[re.Pattern[str]] = re.compile(
        r"/(20\d\d)/(\d\d)/Kendall-County-as-of[^/]*\.xlsx$", re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Kendall Appraisal District site menu, Downloads > Delinquent Tax Roll: a free "
        "spreadsheet, no login, CAPTCHA or fee; no limit on use or automated access stated on "
        "the page, and no terms-of-use page linked from it. robots.txt (2xx) disallows only "
        "/wp-admin/."
    )

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        resp = self.ranges.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {url}")
        return kendall_accounts(xlsx_table(resp.content))


class AngelinaDelinquent(DistrictDelinquent):
    source_id: ClassVar[str] = "tx.angelina.tax_roll_delinquent"
    county: ClassVar[str] = "48005"
    label: ClassVar[str] = "Angelina County"
    creditor: ClassVar[str] = "Angelina County Tax Assessor-Collector"
    page: ClassVar[str] = "https://www.angelinacounty.net/tax/"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'href="([^"]*/trwfile\.([0-9]{2})([0-9]{2})([0-9]{2})\.zip)"', re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Angelina County Tax Assessor-Collector page, Links > Delinquent Tax Roll: a free zip, "
        "no login, CAPTCHA or fee; no limit on use or automated access stated there, and no "
        "terms, disclaimer or privacy page linked from the site. robots.txt (2xx): one * group, "
        "disallows /wp-admin/ and /wp-content/uploads/wpforms/ only."
    )

    @staticmethod
    def order(m: re.Match[str]) -> tuple[int, ...]:
        """Where a link's file stands in time, newest highest: here its month, day and year."""
        return int(m[4]), int(m[2]), int(m[3])

    def file_url(self) -> str:
        resp = self.ranges.get(self.page)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {self.page}")
        found = [(self.order(m), urljoin(self.page, m[1]))
                 for m in self.link.finditer(resp.content.decode("utf-8", "replace"))]  # fmt: skip
        if not found:
            raise RuntimeError(f"{self.source_id}: no delinquent roll link on {self.page}")
        _, url = max(found)
        return str(url)

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        resp = self.ranges.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {url}")
        return trw_accounts(resp.content)


class SanPatricioDelinquent(AngelinaDelinquent):
    source_id: ClassVar[str] = "tx.san_patricio.tax_roll_delinquent"
    county: ClassVar[str] = "48409"
    label: ClassVar[str] = "San Patricio County"
    creditor: ClassVar[str] = "San Patricio County Tax Assessor-Collector"
    page: ClassVar[str] = "https://www.sanpatriciocountytx.gov/page/tax.assessor.collector"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'href="([^"]*/trwfile\.([0-9]+)\.zip)"', re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "San Patricio County Tax Assessor-Collector page, 'Tax Roll File': a free zip, no login, "
        "CAPTCHA or fee. The site's disclaimer (/page/web-disclaimer) is about accuracy and "
        "liability; no limit on use, copying or automated access. No robots.txt (404)."
    )

    @staticmethod
    def order(m: re.Match[str]) -> tuple[int, ...]:
        return (int(m[2]),)  # the office's job number, higher for a later run

    def parcel_key(self, row: Mapping[str, Any]) -> str | None:
        """The account of a real property bill is the appraisal district's property id. The
        ids that begin with R or have 15 digits are other numbers, not in the district's roll."""
        account = str(row["account"])
        real = row.get("prop_type") == "R" and account.isdigit() and len(account) <= 7
        return account.lstrip("0") or None if real else None


class RealDelinquent(AngelinaDelinquent):
    source_id: ClassVar[str] = "tx.real.tax_roll_delinquent"
    county: ClassVar[str] = "48385"
    label: ClassVar[str] = "Real County"
    creditor: ClassVar[str] = "Real County Tax Assessor-Collector"
    page: ClassVar[str] = "https://www.co.real.tx.us/page/County.Assessor.Collector"
    link: ClassVar[re.Pattern[str]] = re.compile(
        r'href="([^"]+\.pdf)"[^>]*>(?:\s|<[^>]*>)*(20[0-9]{2}) Delinquent Tax Roll',
        re.I)  # fmt: skip
    terms: ClassVar[str] = (
        "Real County Tax Assessor-Collector page, 'Delinquent Tax Roll': a free PDF with text, "
        "no login, CAPTCHA or fee. The site's disclaimer (/page/web-disclaimer) states no limit "
        "on use, copying or automated access. robots.txt does not bar the page or the file."
    )

    @staticmethod
    def order(m: re.Match[str]) -> tuple[int, ...]:
        return (int(m[2]),)

    def accounts(self, url: str, today: date) -> list[dict[str, Any]]:
        resp = self.ranges.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {url}")
        out = []
        for a in real_accounts(resp.content):
            mail = [m for m in a["mail"] if m]
            city = CITY.fullmatch(mail[-1]) if mail else None
            out.append({"account": a["account"], "owner1": a["owner"],
                        "addr1": " ".join(mail[:-1] if city else mail),
                        "city": city[1] if city else "", "state": city[2] if city else "",
                        "zip": city[3] or "" if city else "", "amount": f"{a['balance']:.2f}",
                        "years": a["years"], "legal": " ".join(x for x in a["legal"] if x),
                        "judged": None})  # fmt: skip
        return [r for r in out if not NOBODY.match(r["owner1"])]

    def parcel_key(self, row: Mapping[str, Any]) -> str | None:
        """The account is the appraisal district's property id (tx.statewide.parcels PROP_ID)."""
        return str(row["account"])


DISTRICT_DELINQUENT = (AngelinaDelinquent, BellDelinquent, BrownDelinquent,
                       CalhounDelinquent, GillespieDelinquent, HoodDelinquent,
                       KendallDelinquent, SanPatricioDelinquent,
                       TrinityDelinquent, WalkerDelinquent)  # fmt: skip
# RealDelinquent is held: tx.real.delinquent_taxes is the same roll.
