"""New Jersey SR1A sales file: every recorded deed statewide, with its price and transfer fee.

County recording officers send the Division of Taxation an SR1A (Statement of Real Property
Transfer) for each deed recorded under the Realty Transfer Fee Act; the Division publishes
the whole state's SR1A records on its statistical data page
(www.nj.gov/treasury/taxation/lpt/statdata.shtml), free, no login or form, one zip per sales
year ('Sales2020.zip' .. 'Sales2026.zip', each about 170-205K deeds) plus the current
year to date ('YTDSR1A2027.zip'). Each zip holds one fixed-width text file of 663-column
records (layout: taxation/pdf/lpt/SR1Afilelayout.pdf): county and district (the 4-digit
municipality code), reported and verified sales price, the realty transfer fee and its
exemption code, a serial number, deed book and page, deed and recording dates, the block,
lot and qualifier sold (plus up to five additional lots), the usable / non-usable flag with
its N.J.A.C. 18:12-1.1 non-usable code, the property class and the assessed values. The
grantor and grantee name and address columns are published blank (Daniel's Law, P.L. 2020,
c. 125): no party is read.

Each record becomes a LienAdapter row: one DEED instrument per municipality and serial number
(unique over every file published on 2026-12-10), recorded on DATE-RECORDED (DEED-DATE when
blank), the reported sales price as consideration, 'SR1A usable' or 'SR1A non-usable <code>'
as doc_type_raw, and an instrument_parcel link to each lot as nj.statewide.parcels keys it:
<county FIPS>-<mun>_<block>[.<suffix>]_<lot>[.<suffix>][_<qualifier>] (PAMS_PIN), leading
zeros dropped from block and lot and a one-digit suffix written with two ('3' -> '.03'; on a
sample of 2026 records 141 of 150 main lots matched a PAMS_PIN as printed, and one-digit
suffixes matched 30 of 40 padded against 9 of 40 as printed). Two-digit years are read in
the window ending next year.

Partitions are {file, county}: the zips the page links, times the 21 county codes (01
Atlantic .. 21 Warren, alphabetical; FIPS = 2 x code - 1). The module keeps the last zip
downloaded, so a build reads each file's counties from one download. www.nj.gov answers
rapid downloads with its bot check's HTML page (seen after three zips a few seconds apart),
so requests are spaced MIN_INTERVAL_S apart and a body that is not a zip fails the
partition (to be retried) instead of being read.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.fixed_width import Columns, cut, inclusive
from equity.adapters.http import USER_AGENT, PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.rows import canonical_json
from equity.geo import county_by_fips

PAGE = "https://www.nj.gov/treasury/taxation/lpt/statdata.shtml"
BASE = "https://www.nj.gov/treasury/taxation/lpt/statdata/"
LAYOUT = "https://www.nj.gov/treasury/taxation/pdf/lpt/SR1Afilelayout.pdf"
FILE_LINK = re.compile(r'href="(?:[^"]*/)?statdata/((?:Sales|YTDSR1A)\d{4})\.zip"', re.I)
COUNTIES = 21
ADDITIONAL_LOTS = 5
MIN_INTERVAL_S = 30.0

# SR1Afilelayout.pdf: (field, first column, last column), 1-based and inclusive. Only the
# columns read are listed; GRANTOR-* and GRANTEE-* (110-297) are published blank.
SPEC: tuple[tuple[str, int, int], ...] = (
    ("county", 1, 2), ("district", 3, 4), ("u_n_type", 34, 34), ("nu_code", 35, 37),
    ("reported_price", 38, 46), ("verified_price", 47, 55), ("assessed_total", 74, 82),
    ("transfer_fee", 88, 96), ("fee_exempt_code", 98, 98), ("serial", 99, 105),
    ("property_address", 298, 322), ("deed_book", 329, 333), ("deed_page", 334, 338),
    ("deed_date", 339, 344), ("date_recorded", 345, 350), ("block", 351, 355),
    ("block_suffix", 356, 359), ("lot", 360, 364), ("lot_suffix", 365, 368),
    *((f"addl_block{i}", 370 + 50 * (i - 1), 378 + 50 * (i - 1)) for i in range(1, 6)),
    *((f"addl_lot{i}", 379 + 50 * (i - 1), 387 + 50 * (i - 1)) for i in range(1, 6)),
    *((f"addl_qual{i}", 388 + 50 * (i - 1), 392 + 50 * (i - 1)) for i in range(1, 6)),
    ("qualifier", 620, 624), ("assess_year", 625, 626), ("property_class", 627, 629),
    ("year_built", 653, 656), ("living_space", 657, 663),
)  # fmt: skip
COLUMNS: Columns = inclusive(SPEC)
RECORD_LENGTH = 663

CONFIG = LienConfig({
    "source_id": "nj.treasury.sr1a",
    "state": "NJ",
    "county_fips": "34",
    "api": "csv",
    "url": PAGE,
    "date_field": "recorded_on",
    "uid": "sr1a_id",
    "doc_type": "DEED",
    "doc_type_raw": {"field": "kind"},
    "consideration": "price",
    "county_name_field": "county_name",
    "parcel": {"kind": "pin", "field": [f"pin{i}" for i in range(1, ADDITIONAL_LOTS + 2)],
               "county_fips": None},
    "parties": [],
    "extra_pii": ["property_address"],
    "terms": {
        "url": PAGE,
        "summary": (
            "New Jersey Division of Taxation, Local Property Tax statistical data page: the "
            "SR1A sales files (one fixed-width text file per zip, layout in "
            "SR1Afilelayout.pdf), free download, no login, form, fee or licence text; 'For "
            "any additional information please file an OPRA request.' Grantor and grantee "
            "names and addresses are published blank (Daniel's Law). www.nj.gov/robots.txt "
            "disallows /treasury/treasdocuments/ and other paths, not "
            "/treasury/taxation/lpt/."
        ),
        "checked_on": "2026-12-10",
        "robots_checked_on": "2026-12-10",
        "cost_model": "free",
    },
})  # fmt: skip


def county_name(code: str) -> str | None:
    """NJ county code (alphabetical, 01-21) -> census county name ('01' -> 'Atlantic
    County', '21' -> 'Warren County'); None outside 01-21."""
    try:
        n = int(code)
    except ValueError:
        return None
    return county_by_fips("NJ", f"{2 * n - 1:03d}").name if 1 <= n <= COUNTIES else None


def zip_url(name: str) -> str:
    return f"{BASE}{name}.zip"


def sr1a_date(value: str, this_year: int) -> str | None:
    """'260819' -> '2026-08-19'. A two-digit year is in the century that puts it no later
    than next year ('99' -> 1999 in 2026); zeros or a bad date -> None."""
    m = re.fullmatch(r"(\d{2})(\d{2})(\d{2})", value.strip())
    if not m or not ("01" <= m[2] <= "12" and "01" <= m[3] <= "31"):
        return None
    year = 2000 + int(m[1])
    if year > this_year + 1:
        year -= 100
    return f"{year}-{m[2]}-{m[3]}"


def _part(number: str, suffix: str) -> str | None:
    """A block or lot as PAMS_PIN writes it: leading zeros dropped ('00290' -> '290', '00000'
    -> '0'), the suffix after a dot, one digit written with two ('3' -> '03')."""
    number, suffix = number.strip(), suffix.strip()
    if not number:
        return None
    base = number.lstrip("0") or "0"
    if suffix:
        base += "." + (suffix.zfill(2) if len(suffix) == 1 and suffix.isdigit() else suffix)
    return base


def pams_pin(mun: str, block: str, block_suffix: str, lot: str, lot_suffix: str,
             qualifier: str) -> str | None:  # fmt: skip
    """'0436', '02401', '02', '00023', '', '' -> '0436_2401.02_23' (nj.statewide.parcels)."""
    b, lt = _part(block, block_suffix), _part(lot, lot_suffix)
    if b is None or lt is None or (b, lt) == ("0", "0"):
        return None  # an unused additional-lot slot is printed as zeros in older files
    pin = f"{mun}_{b}_{lt}"
    return pin + (f"_{qualifier.strip()}" if qualifier.strip() else "")


def _money(value: str, scale: int = 0) -> str | None:
    digits = value.strip()
    if not digits.replace(".", "", 1).isdigit():
        return None
    amount = float(digits) / (10**scale)
    return f"{amount:.2f}" if amount > 0 else None


def parse_record(line: str, this_year: int) -> dict[str, Any] | None:
    """One 663-column SR1A record -> a compact row, or None for a record with no county,
    serial number or recording date."""
    r = cut(line.rstrip("\r\n"), COLUMNS)
    code, serial = r["county"], r["serial"]
    name = county_name(code)
    recorded = sr1a_date(r["date_recorded"], this_year) or sr1a_date(r["deed_date"], this_year)
    if name is None or not serial.strip("0") or recorded is None:
        return None
    mun = code + r["district"]
    usable = r["u_n_type"].upper()
    if usable == "U":
        kind = "SR1A usable"
    elif usable == "N":
        kind = f"SR1A non-usable {r['nu_code']}".strip()
    else:
        kind = "SR1A"
    row: dict[str, Any] = {
        "sr1a_id": f"{mun}-{serial}", "county_code": code, "county_name": name,
        "municipality": mun, "recorded_on": recorded,
        "deed_date": sr1a_date(r["deed_date"], this_year), "kind": kind,
        "price": _money(r["reported_price"]), "verified_price": _money(r["verified_price"]),
        "transfer_fee": _money(r["transfer_fee"]) if r["transfer_fee"] else None,
        "fee_exempt_code": r["fee_exempt_code"] or None,
        "deed_book": r["deed_book"] or None, "deed_page": r["deed_page"] or None,
        "property_class": r["property_class"] or None,
        "property_address": r["property_address"] or None,
        "assessed_total": _money(r["assessed_total"]),
        "pin1": pams_pin(mun, r["block"], r["block_suffix"], r["lot"], r["lot_suffix"],
                         r["qualifier"]),
    }  # fmt: skip
    for i in range(1, ADDITIONAL_LOTS + 1):
        block9, lot9 = r[f"addl_block{i}"].ljust(9), r[f"addl_lot{i}"].ljust(9)
        row[f"pin{i + 1}"] = pams_pin(mun, block9[:5], block9[5:], lot9[:5], lot9[5:],
                                      r[f"addl_qual{i}"])  # fmt: skip
    return {k: v for k, v in row.items() if v is not None}


def county_rows(content: bytes, county: str, this_year: int) -> list[dict[str, Any]]:
    """The rows of one county (code '01'..'21') in an SR1A zip, in file order."""
    out: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        for member in sorted(n for n in z.namelist() if n.lower().endswith(".txt")):
            with z.open(member) as raw:
                for line in io.TextIOWrapper(raw, encoding="latin-1", newline=""):
                    if line[:2] == county and len(line.rstrip("\r\n")) >= RECORD_LENGTH - 10:
                        row = parse_record(line, this_year)
                        if row is not None:
                            out.append(row)
    return out


# The last zip downloaded: {url: bytes}. A build walks a file's 21 counties in order, so each
# zip (11-13 MB) is downloaded once per file, not once per county.
_ZIP: dict[str, bytes] = {}


class NewJerseySR1A(LienAdapter):
    config: ClassVar[LienConfig] = CONFIG
    source_id = "nj.treasury.sr1a"
    pii_fields: ClassVar[tuple[str, ...]] = CONFIG.pii_fields

    def __init__(self, client: PoliteClient | None = None) -> None:
        # www.nj.gov sits behind a bot check (Imperva) that answered an HTML page instead of
        # the zip after three downloads a few seconds apart (2026-12-10): one request per
        # MIN_INTERVAL_S. A build makes one request per zip plus the page.
        super().__init__(client or PoliteClient(min_interval_s=MIN_INTERVAL_S,
                                                user_agent=USER_AGENT))  # fmt: skip

    def files(self) -> list[str]:
        """The SR1A zips the statistical data page links ('Sales2020', 'YTDSR1A2027', ...)."""
        page = self.client.get(PAGE)
        if page.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {page.status} from {PAGE}")
        names = sorted(set(FILE_LINK.findall(page.content.decode("utf-8", "replace"))))
        if not names:  # the bot check's page answers 200 too: no links is not 'no files'
            raise RuntimeError(
                f"{self.source_id}: no SR1A zip linked on {PAGE} "
                f"({len(page.content)} bytes; the site's bot check?)"
            )
        return names

    def partitions(self) -> Iterator[dict[str, str]]:
        for name in self.files():
            for n in range(1, COUNTIES + 1):
                yield {"file": name, "county": f"{n:02d}"}

    def zip_bytes(self, name: str) -> bytes:
        url = zip_url(name)
        if url not in _ZIP:
            resp = self.client.get(url)
            if resp.status != 200:
                raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
            if not resp.content.startswith(b"PK"):  # the bot check's HTML page, not the zip
                raise RuntimeError(
                    f"{self.source_id}: {url} answered {len(resp.content)} "
                    "bytes that are not a zip (the site's bot check); retry later"
                )
            _ZIP.clear()
            _ZIP[url] = resp.content
        return _ZIP[url]

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file ('Sales2026', 'YTDSR1A2027'), county (01-21); limit (fixtures)."""
        p = request.params
        name, county = str(p["file"]), str(p["county"]).zfill(2)
        if not re.fullmatch(r"(?:Sales|YTDSR1A)\d{4}", name) or county_name(county) is None:
            raise ValueError(f"{self.source_id}: bad partition {dict(p)}")
        now = datetime.now(UTC)
        rows = county_rows(self.zip_bytes(name), county, now.year)
        if p.get("limit"):
            rows = rows[: int(p["limit"])]
        url = zip_url(name)
        body = canonical_json({"url": url, "county": county, "rows": rows})
        return Fetched(self.source_id, f"{url}#county={county}", now, 200, body,
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Up when the statistical data page still links an SR1A sales zip; none is
        downloaded."""
        now = datetime.now(UTC)
        try:
            names = self.files()
        except RuntimeError as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        ok = any(n.startswith("Sales") for n in names)
        return HealthReport(self.source_id, ok, now,
                            "ok" if ok else f"no Sales<year>.zip linked on {PAGE}")  # fmt: skip
