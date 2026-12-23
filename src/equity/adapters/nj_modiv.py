"""New Jersey MOD-IV tax list: the lender's bank code on each property, statewide.

The Division of Taxation publishes every municipality's MOD-IV tax list on its statistical data
page (www.nj.gov/treasury/taxation/lpt/statdata.shtml), free, no login or form: one zip per tax
year ('modiv-2026.zip', 268 MB), one fixed-width text file per county, 700-column records (layout
and field descriptions: taxation/pdf/lpt/MODIVLayoutandDescrip.pdf). BANK-CODE is 'a numeric code
indicating the name of the lending institution holding a mortgage on the parcel'. The Department
of Community Affairs publishes the key, its Bank Billing Code Book
(dca/dlgs/programs/tax_collector_docs/bank_billing_code_book.xlsx): a code's name, and a mark in
'Real Estate Tax Service' when it belongs to a company that pays tax bills for lenders.

Each property with a bank code becomes one parcel_lender_listing row (V0061): listed_as the code
as printed, code_name the book's name for it (none for a code the book does not list), and
listing_kind tax_service (marked in the book, or a name config/lender_listings.yaml calls one),
lender_name (any other listed code: the book lists who may be billed for a mortgage escrow
account) or code (not in the book). A code of zeros or blanks gives no row: most towns' lists
leave it out, so it is not 'no mortgage'. On modiv-2026 (2026-12-23): 3,208,097 properties,
666,607 with a code, 627,646 of them named; Gloucester County fills it on 6.

It is not a recorded mortgage: no amount, date, borrower or document. The owner names are
published blank (Daniel's Law). The columns after BANK-CODE that identify a loan or a person
(mortgage account number, the owner's mailing street, the rebate block) are never read, and the
code book's contact people and phone numbers are dropped at fetch.

Parcels are keyed as nj.statewide.parcels keys them (PAMS_PIN; equity.adapters.nj_sr1a.pams_pin):
in Red Bank 1,927 of 1,930 coded properties were in that layer, in Absecon 1,722 of 1,732.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from python_calamine import CalamineWorkbook

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.fixed_width import Columns, cut, inclusive
from equity.adapters.http import USER_AGENT, PoliteClient
from equity.adapters.lender_listing import rules, words
from equity.adapters.nj_sr1a import COUNTIES, MIN_INTERVAL_S, PAGE, county_name, pams_pin
from equity.adapters.rows import RecordContext, canonical_json

BASE = "https://www.nj.gov/treasury/taxation/pdf/lpt/"
BOOK = "https://www.nj.gov/dca/dlgs/programs/tax_collector_docs/bank_billing_code_book.xlsx"
FILE_LINK = re.compile(r'href="(?:[^"]*/)?(modiv-(\d{4}))\.zip"', re.I)

# MODIVLayoutandDescrip.pdf: (field, first column, last column), 1-based and inclusive. Only
# the columns read are listed.
SPEC: tuple[tuple[str, int, int], ...] = (
    ("municipality", 1, 4), ("block", 5, 9), ("block_suffix", 10, 13), ("lot", 14, 18),
    ("lot_suffix", 19, 22), ("qualifier", 23, 33), ("bank_code", 281, 285),
)  # fmt: skip
COLUMNS: Columns = inclusive(SPEC)
RECORD_LENGTH = 700


def zip_url(name: str) -> str:
    return f"{BASE}{name}.zip"


def bank_code(value: str) -> str | None:
    """The code as printed, or None for blanks and zeros (no code)."""
    code = value.strip()
    return code if code.strip("0") else None


def parse_record(line: str) -> dict[str, str] | None:
    """One MOD-IV record -> {pin, bank_code}, or None when it has no code or no lot."""
    r = cut(line.rstrip("\r\n"), COLUMNS)
    code = bank_code(r["bank_code"])
    if code is None:
        return None
    pin = pams_pin(r["municipality"], r["block"], r["block_suffix"], r["lot"], r["lot_suffix"],
                   r["qualifier"])  # fmt: skip
    return {"pin": pin, "bank_code": code} if pin else None


def county_rows(content: bytes, county: str) -> list[dict[str, str]]:
    """The coded properties of one county (code '01'..'21') in a MOD-IV zip, in file order."""
    out: list[dict[str, str]] = []
    found = False
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        for member in sorted(n for n in z.namelist() if n.lower().endswith(".txt")):
            with z.open(member) as raw:
                if raw.read(2).decode("latin-1") != county:  # one file per county
                    continue
            found = True
            with z.open(member) as raw:
                for line in io.TextIOWrapper(raw, encoding="latin-1", newline=""):
                    if line[:2] == county and len(line.rstrip("\r\n")) >= RECORD_LENGTH - 10:
                        row = parse_record(line)
                        if row is not None:
                            out.append(row)
    if not found:
        raise RuntimeError(f"no file for county {county} in the MOD-IV zip")
    return out


def read_book(content: bytes) -> dict[str, dict[str, Any]]:
    """The Bank Billing Code Book: {code: {name, tax_service}}. Contacts are not kept."""
    sheets = CalamineWorkbook.from_filelike(io.BytesIO(content))
    rows = sheets.get_sheet_by_index(0).to_python()
    head = next((i for i, r in enumerate(rows) if str(r[0]).strip().lower() == "tax code"), None)
    if head is None:
        raise RuntimeError("Bank Billing Code Book: no 'Tax code' header row")
    cols = [str(c).strip() for c in rows[head]]
    name_at, service_at = cols.index("Name"), cols.index("Real Estate Tax Service")
    out: dict[str, dict[str, Any]] = {}
    for r in rows[head + 1 :]:
        code = re.fullmatch(r"(\d{1,5})(?:\.0)?", str(r[0]).strip())
        name = " ".join(str(r[name_at]).split())
        if code and name:
            out[code[1].zfill(5)] = {
                "name": name,
                "tax_service": str(r[service_at]).strip().upper() == "X",
            }
    return out


def listing_kind(entry: Mapping[str, Any] | None) -> str:
    if entry is None:
        return "code"
    if entry["tax_service"] or rules().tax_service.search(words(entry["name"])):
        return "tax_service"
    return "lender_name"


# The last files downloaded: {url: bytes}. A build walks the 21 counties in order, so the zip
# and the code book are downloaded once, not once per county.
_FILES: dict[str, bytes] = {}


class NewJerseyModivLenders(Adapter):
    source_id: ClassVar[str] = "nj.treasury.modiv_lenders"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ()

    def __init__(self, client: PoliteClient | None = None) -> None:
        # www.nj.gov sits behind a bot check that answers rapid downloads with an HTML page
        # (equity.adapters.nj_sr1a), so requests are spaced and a body is checked for 'PK'.
        self.client = client or PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=600.0,
                                             user_agent=USER_AGENT)  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": "34",
            "access_method": "bulk",
            "base_url": PAGE,
            "terms_url": PAGE,
            "terms_summary": (
                "New Jersey Division of Taxation, Local Property Tax statistical data page: the "
                "MOD-IV tax lists, free download, no login, form, fee or licence text; 'For any "
                "additional information please file an OPRA request.' Owner names are published "
                "blank (Daniel's Law). Code names from the Department of Community Affairs' "
                "Bank Billing Code Book, on its public tax collector page, free, no login. "
                "www.nj.gov/robots.txt disallows neither path."
            ),
            "terms_checked_on": "2026-12-23",
            "robots_checked_on": "2026-12-23",
            "cost_model": "free",
        }

    def latest(self) -> str:
        """The newest MOD-IV zip the statistical data page links ('modiv-2026')."""
        page = self.client.get(PAGE)
        if page.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {page.status} from {PAGE}")
        names = sorted(
            m[0].lower() for m in FILE_LINK.findall(page.content.decode("utf-8", "replace"))
        )
        if not names:  # the bot check's page answers 200 too: no links is not 'no files'
            raise RuntimeError(
                f"{self.source_id}: no MOD-IV zip linked on {PAGE} "
                f"({len(page.content)} bytes; the site's bot check?)"
            )
        return str(names[-1])

    def partitions(self) -> Iterator[dict[str, str]]:
        name = self.latest()
        for n in range(1, COUNTIES + 1):
            yield {"file": name, "county": f"{n:02d}"}

    def _bytes(self, url: str) -> bytes:
        if url not in _FILES:
            resp = self.client.get(url)
            if resp.status != 200:
                raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
            if not resp.content.startswith(b"PK"):  # the bot check's HTML page
                raise RuntimeError(
                    f"{self.source_id}: {url} answered {len(resp.content)} "
                    "bytes that are not a zip (the site's bot check); retry later"
                )
            if url != BOOK:  # keep one tax list (268 MB) at a time
                for old in [u for u in _FILES if u != BOOK]:
                    del _FILES[old]
            _FILES[url] = resp.content
        return _FILES[url]

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file ('modiv-2026'), county (01-21); limit (fixtures)."""
        p = request.params
        name, county = str(p["file"]), str(p["county"]).zfill(2)
        if not re.fullmatch(r"modiv-\d{4}", name) or county_name(county) is None:
            raise ValueError(f"{self.source_id}: bad partition {dict(p)}")
        now = datetime.now(UTC)
        book = read_book(self._bytes(BOOK))
        rows = county_rows(self._bytes(zip_url(name)), county)
        if p.get("limit"):
            rows = rows[: int(p["limit"])]
        codes = {r["bank_code"].zfill(5) for r in rows}
        body = canonical_json({
            "url": zip_url(name), "tax_year": int(name[-4:]), "county": county,
            "code_book": {c: book[c] for c in sorted(codes & set(book))}, "rows": rows,
        })  # fmt: skip
        return Fetched(self.source_id, f"{zip_url(name)}#county={county}", now, 200, body,
                       "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        book, fips = data["code_book"], f"34{2 * int(data['county']) - 1:03d}"
        seen: set[str] = set()
        for r in data["rows"]:
            pin, code = r["pin"], r["bank_code"]
            if pin in seen:  # 9 properties statewide are listed twice; the first stands
                continue
            seen.add(pin)
            entry = book.get(code.zfill(5))
            ctx = RecordContext(fetched, fips, pin, "modiv_property", [r, entry])
            yield ctx.source_record()
            yield ctx.fact("parcel_lender_listing", parcel_uid=f"{fips}-{pin}", listed_as=code,
                           code_name=entry["name"] if entry else None,
                           listing_kind=listing_kind(entry), source_field="BANK-CODE",
                           tax_year=data["tax_year"],
                           observed_on=fetched.retrieved_at.date())  # fmt: skip

    def health(self) -> HealthReport:
        """Up when the statistical data page still links a MOD-IV zip; none is downloaded."""
        now = datetime.now(UTC)
        try:
            name = self.latest()
        except RuntimeError as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"latest {name}")
