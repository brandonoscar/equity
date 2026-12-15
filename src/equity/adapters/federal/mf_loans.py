"""Federal multifamily mortgage files: which properties carry a HUD-insured, HUD direct or USDA
Rural Development multifamily loan, with its amount, dates (maturity included), rate, balance,
holder, servicer or lender, and the property's street address.

  us.hud.fha_mf_active_loans      HUD FHA-BF90-RM-A.xlsx: every FHA-insured multifamily,
                                  healthcare (Section 232) and hospital (Section 242) mortgage
                                  in force at month end, joined to HUD's insured-property
                                  address file on the 8-character FHA number
  us.hud.fha_mf_terminated_loans  HUD FHA-BF90-RM-T.xlsx: every terminated one since the 1930s,
                                  with the termination type, claim flag and date (same join;
                                  most terminated loans have no address row)
  us.hud.sec202_direct_loans      HUD 202directloans.xlsx: Section 202 direct loans, with the
                                  owner organization and the street address
  us.usda.mfh_514_515_loans       USDA RD Multi-Family Housing program exit data (Section 514
                                  and 515 direct loans), joined to the active-projects file on
                                  Borrower ID + Project ID for the street address and county
  us.usda.mfh_538_loans           USDA RD Section 538 guaranteed rural rental loans (BIFF .xls)

A loan here is not a recorded instrument. As with the SBA loan files
(equity.adapters.federal.sba_loans), no instrument row is written: the amounts, dates, rate,
term, balance and termination stay in the raw record exactly as the file prints them. No
equity, balance or legal effect is computed. HUD's own balance caveat: "UPB is based on the
current month's amortization schedule in our system and is assumed to remain unchanged.
Actual UBP may differ".

Rows, with existing tables only:

  source_record  the loan row as printed (blank cells left out, cells trimmed; numbers in their
                 shortest form, date cells as ISO dates), with the joined address or project
                 row(s): {"loan": {...}, "addresses" | "projects": [...]}
  business       the financed project, keyed by the publisher's number: sos_id
                 HUD-FHA-<FHA number> (both HUD BF90 files, so an active and a terminated
                 loan of one project number meet), HUD-202-<FHA number>,
                 USDA-MFH-<Borrower ID>-<Project ID> or USDA-538-<project:facility:closing
                 date:amount>; name = the property (project) name as printed, or the number
                 when the name is blank (HUD names the project by its property; the BF90 files
                 do not name the mortgagor); principal address = the property's street
                 address, else its city, state and ZIP; status and status_date = the
                 terminated file's TERMINATION TYPE DESCRIPTION and TERM_DATE (no status
                 elsewhere); valid_from = the initial endorsement date (HUD), the closing date
                 (538) or the file's Report Date (514/515, which dates no loan)
  party          each name the file prints for the loan: the borrower (USDA), the owner
                 organization (202), the holder and servicer (HUD), the lender (538), with the
                 city and state the file gives for it
  business_role  party -> the project's business row: role 'other', title BORROWER, OWNER,
                 HOLDER, SERVICER or LENDER, valid from the business row's date as in sba_loans
                 (the holder and servicer are those of the file's date: HUD dates no transfer
                 of a loan); a party with two titles (holder and servicer) gets one row with
                 both, "HOLDER, SERVICER"
  address        normalized property and party addresses, for a later match to parcels

Not loaded: USDA borrowers of type Individual (the "nopii" sheet leaves their name blank: the
loan is loaded without a person), placeholder names ("No Data Available"), management agents
(USDA's Management Name can be a person) and the 202 file's project phone number. HUD's
Section 8 owner file (individual owner names) waits for an owner decision.

Access (checked 2026-12-15): hud.gov robots.txt disallows only Drupal paths (/core/, /admin/,
/search/, /user/...), not /sites/; sc.egov.usda.gov serves no robots.txt (404) and says
"RD is offering the following datasets for public use". No login, no challenge; U.S.
government works. USDA file names carry their date, so the current file is found on the
dataset page at each fetch; HUD's names are fixed.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response
from equity.adapters.liens import xlsx_table
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.geo import state_fips
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CHECKED_ON = "2026-12-15"
HUD_DOCS = "https://www.hud.gov/sites/default/files/Housing/documents/"
HUD_ACTIVE_URL = HUD_DOCS + "FHA-BF90-RM-A.xlsx"
HUD_TERMINATED_URL = HUD_DOCS + "FHA-BF90-RM-T.xlsx"
HUD_ADDRESS_URL = HUD_DOCS + "InsuredActiveMultifamilyFHAPropertyAddresses.xlsx"
HUD_202_URL = HUD_DOCS + "202directloans.xlsx"
HUD_LOANS_PAGE = "https://www.hud.gov/hud-partners/multifamily-fhasl-active"
HUD_202_PAGE = "https://www.hud.gov/hud-partners/multifamily-202-direct-loans"
USDA_DATA = "https://www.sc.egov.usda.gov/data/"
USDA_MFH_PAGE = USDA_DATA + "MFH.html"
USDA_515_PAGE = USDA_DATA + "MFH_section_515.html"
# Dated file names on the USDA pages; the latest date linked is read.
USDA_EXIT_FILE = r"files/MFH/USDA_RD_MFH_Program_Exit-(\d{4}-\d{2}-\d{2})\.xlsx$"
USDA_ACTIVE_FILE = (
    r"files/MFH_Section_515/ActiveProjects/USDA_RD_MFH_Active_Projects-(\d{4}-\d{2}-\d{2})\.xlsx$"
)
USDA_538_FILE = r"files/MFH_Section_538/USDA_RD_MFHG_538_(\d{4}-\d{2}-\d{2})\.xls$"
# Workbook signatures: .xlsx is a zip, .xls an OLE2 compound file. Anything else (an HTML
# challenge or error page) is refused.
MAGIC = (b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")
NO_NAME = frozenset({"NO DATA AVAILABLE"})

HUD_COMMON = (
    "HUD PROJECT NUMBER", "PROPERTY NAME", "PROPERTY CITY", "PROPERTY STATE", "PROPERTY ZIP",
    "UNITS", "INITIAL ENDORSEMENT DATE", "FINAL ENDORSEMENT DATE", "ORIGINAL MORTGAGE AMOUNT",
    "FIRST PAYMENT DATE", "MATURITY DATE", "TERM IN MONTHS", "INTEREST RATE", "HOLDER NAME",
    "HOLDER CITY", "HOLDER STATE", "SERVICER NAME", "SERVICER CITY", "SERVICER STATE",
    "SECTION OF ACT CODE", "TE", "TC", "BUSINESS_TYPE", "SA_TYPE_CODE",
)  # fmt: skip
HUD_ACTIVE_KEEP = (*HUD_COMMON, "CURRENT PRINCIPAL AND INTEREST", "AMORITIZED PRINCIPAL BALANCE",
                   "SOA CATEGORY/SUB CATEGORY")  # fmt: skip
HUD_TERMINATED_KEEP = (*HUD_COMMON, "SOA CATEGORY/Sub Category", "TERM_TYPE",
                       "TERMINATION TYPE DESCRIPTION", "TYPE (Claim/Non Claim)", "TERM_DATE",
                       "Status")  # fmt: skip
HUD_ADDRESS_KEEP = (
    "property_name_text", "address_line1_text", "address_line2_text", "city_name_text",
    "state_code", "zip_code", "property_id", "fha_number", "soa_code", "soa_numeric_name",
    "soa_description_text", "is_primary_fha_ind", "is_insured_ind",
)  # fmt: skip
# Every column but "Project Phone Number".
HUD_202_KEEP = (
    "Hub", "Servicing Site", "REMS Proerty ID", "Property Name", "Project Street Address 1",
    "Project Street Address 2", "Project City Address", "Project State", "Project Zip Code",
    "Project Zip Code Plus 4", "Project Occupancy Date", "Project FHA Number",
    "Project FHA Number Suffix", "Mortgage Holder Name", "Servicing Mortgagee Name",
    "Section Act Code", "SOA Numeric Name", "SOA Description", "Project Number of Units",
    "Project Number of Assisted Units", "Initial Endorsement Date", "Final Endorsement Date",
    "Loan Maturity Date", "Original Mortgage Amount", "Original Interest Rate",
    "Amortized Unpaid Principal Balance", "Owner Organization Name",
)  # fmt: skip
# Every column but "Management Name" (a company or a person).
USDA_EXIT_KEEP = (
    "Report Date", "Borrower ID", "Project ID", "Project Check Digit",
    "Estimated Property Exit Date", "State", "Property Name", "City", "Zip Code",
    "Number of Total Units", "Rental Type", "Rural Housing/Labor Housing - Section of Housing Act",
    "Revitalization Indicator", "Tax Credit Indicator", "Vacant Units", "Rental Assistance Units",
    "Year Restrictive Clause Expires", "Borrower Name", "Borrower Type", "Borrower City State",
    "FY of Loan Obligation", "Interest Rate at Loan Closing %", "Loan Amt", "Balloon Pmt Ind",
    "Remaining Term Days", "Orig Loan Term", "Prepay Eligible", "Prepay Eligible Date Yr",
    "Loan Payoff Year", "Estimated Property Exit Year", "Latitude", "Longitude",
    "Date of Operation", "Tax Credit Expires", "Natural Maturity", "UPB Maturity",
    "Project Mfis Id Key",
)  # fmt: skip
USDA_ACTIVE_KEEP = (
    "Report Date", "#Borrower_ID", "Project_ID", "Project_Check_Digit", "Latitude", "Longitude",
    "State_County_FIPS_Code", "Project_Name", "Main_Address_Line1", "Main_Address_Line2",
    "Main_Address_Line3", "City", "State_Abbreviation", "Zip_Code", "Project_Mfis_Id_Key",
)  # fmt: skip
USDA_538_KEEP = (
    "Report Date", "FY Obligation Year", "Lender_Name", "Borrower_Name", "Project Name",
    "Main_Address_Line1", "Main_Address_Line2", "Main_Address_Line3", "City",
    "State Abbreviation", "Zip_Code", "Date_Loan_Closing", "Loan_Amount", "Tax_Credit_Indicator",
    "Total_Development_Cost", "Colonia_Tribal_Indicator", "EZ/EC_Indicator",
    "Population_Obligation", "Median_Household_Income_Obligation", "Project_Size",
    "Total_1_Bedroom_Units", "Total_2_Bedroom_Units", "Total_3_Bedroom_Units",
    "Total_4_Bedroom_Units", "Total_5_Bedroom_Units", "Br1 Unit Average Contract Rent",
    "Br2 Unit Average Contract Rent", "Br3 Unit Average Contract Rent",
    "Br4 Unit Average Contract Rent", "Br5 Unit Average Contract Rent", "Construction_Type",
    "Latitude", "Longitude", "Loan_to_Cost", "Project_Type", "Loan Asst Type Cd",
    "Loan Asst Type Desc", "Term Rsn Cd", "Borr Gls Id Key", "Prj Gls Id Key", "Fcly Gls Id Key",
    "Sect 515 Type Cd", "Sect 515 Type Desc",
)  # fmt: skip

Party = tuple[str, str, dict[str, Any] | None, str]  # (title, name, address, role key)


class MfLoanError(RuntimeError):
    pass


def workbook_rows(content: bytes, url: str, first: str, keep: Sequence[str]
                  ) -> tuple[list[str], list[str], list[dict[str, str]]]:  # fmt: skip
    """(the header, the non-blank cells above it, each row's kept non-blank cells) of a
    workbook's first sheet. The header is the row whose first cell is `first` (HUD's BF90
    files put a file id and row count above it)."""
    if not content.startswith(MAGIC):
        raise MfLoanError(f"{url}: not a workbook ({content[:40]!r})")
    table = [[c.strip() for c in r] for r in xlsx_table(content)]
    at = next((i for i, r in enumerate(table[:10]) if r and r[0] == first), None)
    if at is None:
        raise MfLoanError(f"{url}: no header row starting {first!r}")
    header = table[at]
    above = [c for r in table[:at] for c in r if c]
    rows = []
    for r in table[at + 1 :]:
        row = {h: v for h, v in zip(header, r, strict=False) if h in keep and v}
        if row:
            rows.append(row)
    return header, above, rows


def zip5(v: Any) -> str | None:
    """The 5-digit ZIP of a ZIP or ZIP+4 cell; a cell stored as a number lost its leading zero
    (4 or 8 digits), which is put back."""
    s = re.sub(r"\D", "", str(v or ""))
    if len(s) in (4, 8):
        s = "0" + s
    return s[:5] if len(s) in (5, 9) else None


def _day(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v or "").strip()[:10])
    except ValueError:
        return None


def _addr(street: Any, city: Any, state: Any, zip_: Any) -> dict[str, Any] | None:
    def text(x: Any) -> str | None:
        return (" ".join(str(x).split()) or None) if x is not None else None

    return normalized_address(text(street), text(city), text(state), zip5(zip_))


def jurisdiction(state: str | None, county: str | None = None) -> str:
    """The county FIPS when the file gives one, else the state's FIPS, else the state as
    printed (a code outside the FIPS list), else US."""
    c = re.sub(r"\D", "", county or "")
    if len(c) == 4:
        c = "0" + c
    if len(c) == 5:
        return c
    if state:
        try:
            return state_fips(state)
        except KeyError:
            return state
    return "US"


def base_key(loan: Mapping[str, Any], fields: Sequence[str], sep: str) -> str:
    return sep.join(str(loan.get(f) or "") for f in fields).strip(sep)


def keyed(rows: list[dict[str, Any]], fields: Sequence[str], sep: str
          ) -> Iterator[tuple[str, dict[str, Any]]]:  # fmt: skip
    """(record key, row) in sorted order. The key joins `fields` of the loan row; rows the
    file does not tell apart are numbered (key~2, key~3), as in sba_loans."""
    seen: dict[str, int] = {}
    for rec in sorted(rows, key=canonical_json):
        k = base_key(rec["loan"], fields, sep)
        seen[k] = seen.get(k, 0) + 1
        yield (k if seen[k] == 1 else f"{k}~{seen[k]}"), rec


class _LoanFile(Adapter):
    """One publisher's loan workbook (plus a join file), read whole: a few MB each."""

    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    page: ClassVar[str]
    terms: ClassVar[str]
    record_type: ClassVar[str]
    sos_prefix: ClassVar[str]
    key_fields: ClassVar[tuple[str, ...]]
    key_sep: ClassVar[str] = "-"
    state_field: ClassVar[str]
    keep: ClassVar[tuple[str, ...]]
    pii_fields: ClassVar[tuple[str, ...]] = ()

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "federal_loan",
            "jurisdiction": "US",
            "access_method": "bulk",
            "base_url": self.page,
            "terms_url": self.page,
            "terms_summary": self.terms,
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {}

    def _get(self, url: str) -> Response:
        resp = self.client.get(url)
        if resp.status != 200:
            raise MfLoanError(f"HTTP {resp.status} from {url}")
        return resp

    def _link(self, page: str, pattern: str) -> str:
        """The page's link matching `pattern` with the latest date in its name."""
        text = self._get(page).content.decode("utf-8", errors="replace")
        found = sorted({(m.group(1), href)
                        for href in re.findall(r"""href\s*=\s*["']([^"']+)["']""", text)
                        if (m := re.search(pattern, href))})  # fmt: skip
        if not found:
            raise MfLoanError(f"no file matching {pattern!r} linked on {page}")
        return urllib.parse.urljoin(page, str(found[-1][1]).replace(" ", "%20"))

    def read(self) -> tuple[str, datetime, dict[str, Any]]:
        """(the loan file's URL, when it was read, the body: columns and rows)."""
        raise NotImplementedError

    def fetch(self, request: FetchRequest) -> Fetched:
        """params (fixtures only): keys (comma-separated record keys before numbering), state
        (the property's state code), limit (the first N rows left)."""
        p = request.params
        url, at, body = self.read()
        rows: list[dict[str, Any]] = body["rows"]
        if p.get("keys"):
            want = set(p["keys"].split(","))
            rows = [r for r in rows
                    if base_key(r["loan"], self.key_fields, self.key_sep) in want]  # fmt: skip
        if p.get("state"):
            rows = [r for r in rows if r["loan"].get(self.state_field) == p["state"]]
        if p.get("limit"):
            rows = rows[: int(p["limit"])]
        return Fetched(self.source_id, url, at, 200, canonical_json({**body, "rows": rows}),
                       "application/json")  # fmt: skip

    def health(self) -> HealthReport:
        """Live: the dataset page still links the loan file."""
        now = datetime.now(UTC)
        try:
            url = self.loan_link()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        name = url.rsplit("/", 1)[-1]
        return HealthReport(self.source_id, True, now, name, (name,))

    def loan_link(self) -> str:
        raise NotImplementedError

    def records(self, fetched: Fetched) -> Iterator[tuple[str, dict[str, Any]]]:
        rows = json.loads(fetched.content).get("rows") or []
        return keyed(rows, self.key_fields, self.key_sep)

    def emit(self, ctx: RecordContext, name: str, prop: dict[str, Any] | None,
             status: str | None, status_date: date | None, valid_from: date,
             parties: list[Party]) -> Iterator[NormalizedRow]:  # fmt: skip
        """The record's address, business, party and business_role rows."""
        today = ctx.fetched.retrieved_at.astimezone(UTC).date()
        start = valid_from if valid_from <= today else today
        named: dict[str, tuple[list[str], str, dict[str, Any] | None]] = {}
        for title, who, addr, role_key in parties:
            party_id = stable_id(self.source_id, ctx.record_key, role_key, clean(who))
            if party_id in named:
                named[party_id][0].append(title)  # e.g. the holder is also the servicer
            else:
                named[party_id] = ([title], who, addr)
        addrs = [a for a in (prop, *(v[2] for v in named.values())) if a is not None]
        for a in sorted({a["address_id"]: a for a in addrs}.values(), key=canonical_json):
            yield NormalizedRow("address", a)
        sos_id = f"{self.sos_prefix}-{ctx.record_key}"
        yield ctx.fact(
            "business", sos_id=sos_id, name=name, org_form=classify(name).org_form,
            status=status,
            status_date=status_date if status_date is not None and status_date <= today else None,
            formed_on=None, principal_address_id=None if prop is None else prop["address_id"],
            mailing_address_id=None, valid_from=start, valid_to=None,
        )  # fmt: skip
        for party_id, (titles, who, addr) in named.items():
            pc = classify(who)
            yield ctx.fact(
                "party", party_id=party_id, raw_name=who, party_kind=pc.party_kind,
                org_form=pc.org_form, org_name_norm=pc.org_name_norm,
                address_id=None if addr is None else addr["address_id"],
            )  # fmt: skip
            yield ctx.fact("business_role", sos_id=sos_id, party_id=party_id, role="other",
                           title=", ".join(titles), valid_from=start, valid_to=None)  # fmt: skip


def _named(name: Any) -> str | None:
    s = " ".join(str(name or "").split())
    return s if s and s.upper() not in NO_NAME else None


def party(title: str, name: Any, addr: dict[str, Any] | None, role_key: str = "lender"
          ) -> list[Party]:  # fmt: skip
    who = _named(name)
    return [] if who is None else [(title, who, addr, role_key)]


# --- HUD FHA multifamily insured mortgages (BF90 files) ----------------------------------


def hud_addresses(content: bytes) -> tuple[list[str], dict[str, list[dict[str, str]]]]:
    """HUD's insured-property address file, by FHA number (distinct rows, sorted)."""
    header, _, rows = workbook_rows(content, HUD_ADDRESS_URL, "property_name_text",
                                    HUD_ADDRESS_KEEP)  # fmt: skip
    by_fha: dict[str, dict[bytes, dict[str, str]]] = {}
    for r in rows:
        if r.get("fha_number"):
            by_fha.setdefault(r["fha_number"], {})[canonical_json(r)] = r
    return header, {k: [v[c] for c in sorted(v)] for k, v in by_fha.items()}


def street_row(addresses: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The address row to use for the property: a primary FHA number's row with a street line
    first, else any row with a street line."""
    lined = [a for a in addresses if a.get("address_line1_text")]
    lined.sort(key=lambda a: (a.get("is_primary_fha_ind") != "Y", canonical_json(a)))
    return lined[0] if lined else None


class _HudFhaLoans(_LoanFile):
    page: ClassVar[str] = HUD_LOANS_PAGE
    url: ClassVar[str]
    file_id: ClassVar[str]
    sos_prefix: ClassVar[str] = "HUD-FHA"
    key_fields: ClassVar[tuple[str, ...]] = ("HUD PROJECT NUMBER",)
    state_field: ClassVar[str] = "PROPERTY STATE"
    pii_fields: ClassVar[tuple[str, ...]] = (
        "PROPERTY NAME",
        "property_name_text",
        "address_line1_text",
        "address_line2_text",
    )

    def loan_link(self) -> str:
        text = self._get(self.page).content
        name = self.url.rsplit("/", 1)[-1]
        if name.encode() not in text:
            raise MfLoanError(f"{self.page} no longer links {name}")
        return self.url

    def read(self) -> tuple[str, datetime, dict[str, Any]]:
        resp = self._get(self.url)
        header, above, loans = workbook_rows(resp.content, self.url, "HUD PROJECT NUMBER",
                                             self.keep)  # fmt: skip
        # Above the header: the file id and its row count ("FHA_BF90_RM_A", "15792").
        if not above or above[0] != self.file_id:
            raise MfLoanError(f"{self.url}: file id {above[:1]} is not {self.file_id}")
        stated = int(above[1]) if len(above) > 1 and above[1].isdigit() else None
        if stated is not None and stated != len(loans):
            raise MfLoanError(f"{self.url}: {len(loans)} rows read, the file states {stated}")
        addr_header, by_fha = hud_addresses(self._get(HUD_ADDRESS_URL).content)
        rows = [{"loan": a, "addresses": by_fha.get(a.get("HUD PROJECT NUMBER", ""), [])}
                for a in loans]  # fmt: skip
        body = {"url": self.url, "file_id": self.file_id, "stated_rows": stated,
                "columns": header, "address_url": HUD_ADDRESS_URL,
                "address_columns": addr_header, "rows": rows}  # fmt: skip
        return self.url, resp.retrieved_at, body

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        for key, rec in self.records(fetched):
            a = rec["loan"]
            st = a.get("PROPERTY STATE")
            ctx = RecordContext(fetched, jurisdiction(st), key, self.record_type, rec)
            yield ctx.source_record()
            street = street_row(rec.get("addresses") or [])
            prop = (_addr(street.get("address_line1_text"), street.get("city_name_text"),
                          street.get("state_code"), street.get("zip_code"))
                    if street else _addr(None, a.get("PROPERTY CITY"), st,
                                         a.get("PROPERTY ZIP")))  # fmt: skip
            parties = [
                *party("HOLDER", a.get("HOLDER NAME"),
                       _addr(None, a.get("HOLDER CITY"), a.get("HOLDER STATE"), None)),
                *party("SERVICER", a.get("SERVICER NAME"),
                       _addr(None, a.get("SERVICER CITY"), a.get("SERVICER STATE"), None)),
            ]  # fmt: skip
            status = _named(a.get("TERMINATION TYPE DESCRIPTION"))
            yield from self.emit(
                ctx, _named(a.get("PROPERTY NAME")) or key, prop, status,
                _day(a.get("TERM_DATE")), _day(a.get("INITIAL ENDORSEMENT DATE")) or today,
                parties,
            )  # fmt: skip


HUD_TERMS = (
    "HUD Office of Housing FHA multifamily insured-mortgage files (BF90, from the FHA "
    "Subsidiary Ledger, updated monthly after month-end closing) and the insured-property "
    "address file, xlsx, free, no login. U.S. government works; HUD's disclaimer: furnished "
    "for convenience, does not purport to be complete. hud.gov robots.txt disallows only "
    "Drupal paths (/core/, /admin/, /search/, /user/), not /sites/."
)


class HudFhaActiveLoans(_HudFhaLoans):
    """Every FHA-insured multifamily mortgage in force (FHA-BF90-RM-A.xlsx)."""

    source_id: ClassVar[str] = "us.hud.fha_mf_active_loans"
    url: ClassVar[str] = HUD_ACTIVE_URL
    file_id: ClassVar[str] = "FHA_BF90_RM_A"
    record_type: ClassVar[str] = "hud_fha_mf_active_loan"
    keep: ClassVar[tuple[str, ...]] = HUD_ACTIVE_KEEP
    terms: ClassVar[str] = HUD_TERMS


class HudFhaTerminatedLoans(_HudFhaLoans):
    """Every terminated FHA-insured multifamily mortgage (FHA-BF90-RM-T.xlsx)."""

    source_id: ClassVar[str] = "us.hud.fha_mf_terminated_loans"
    url: ClassVar[str] = HUD_TERMINATED_URL
    file_id: ClassVar[str] = "FHA_BF90_RM_T"
    record_type: ClassVar[str] = "hud_fha_mf_terminated_loan"
    keep: ClassVar[tuple[str, ...]] = HUD_TERMINATED_KEEP
    terms: ClassVar[str] = HUD_TERMS


# --- HUD Section 202 direct loans -------------------------------------------------------


class HudSection202Loans(_LoanFile):
    """Every active Section 202 direct loan, with its owner organization (202directloans.xlsx)."""

    source_id: ClassVar[str] = "us.hud.sec202_direct_loans"
    page: ClassVar[str] = HUD_202_PAGE
    record_type: ClassVar[str] = "hud_202_direct_loan"
    sos_prefix: ClassVar[str] = "HUD-202"
    key_fields: ClassVar[tuple[str, ...]] = ("Project FHA Number", "Project FHA Number Suffix")
    key_sep: ClassVar[str] = ""
    state_field: ClassVar[str] = "Project State"
    keep: ClassVar[tuple[str, ...]] = HUD_202_KEEP
    pii_fields: ClassVar[tuple[str, ...]] = (
        "Property Name",
        "Project Street Address 1",
        "Project Street Address 2",
        "Owner Organization Name",
    )
    terms: ClassVar[str] = (
        "HUD Section 202 direct loan list (Northridge Loan Accounting System), xlsx, free, no "
        "login. U.S. government work. hud.gov robots.txt disallows only Drupal paths, not "
        "/sites/. The project phone column is not kept."
    )

    def loan_link(self) -> str:
        name = HUD_202_URL.rsplit("/", 1)[-1]
        if name.encode() not in self._get(self.page).content:
            raise MfLoanError(f"{self.page} no longer links {name}")
        return HUD_202_URL

    def read(self) -> tuple[str, datetime, dict[str, Any]]:
        resp = self._get(HUD_202_URL)
        header, _, loans = workbook_rows(resp.content, HUD_202_URL, "Hub", self.keep)
        body = {"url": HUD_202_URL, "columns": header, "rows": [{"loan": a} for a in loans]}
        return HUD_202_URL, resp.retrieved_at, body

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        for key, rec in self.records(fetched):
            a = rec["loan"]
            st = a.get("Project State")
            ctx = RecordContext(fetched, jurisdiction(st), key, self.record_type, rec)
            yield ctx.source_record()
            prop = _addr(a.get("Project Street Address 1"), a.get("Project City Address"), st,
                         a.get("Project Zip Code"))  # fmt: skip
            parties = [*party("OWNER", a.get("Owner Organization Name"), None, "borrower"),
                       *party("HOLDER", a.get("Mortgage Holder Name"), None),
                       *party("SERVICER", a.get("Servicing Mortgagee Name"), None)]  # fmt: skip
            yield from self.emit(
                ctx, _named(a.get("Property Name")) or key, prop, None, None,
                _day(a.get("Initial Endorsement Date")) or today, parties,
            )  # fmt: skip


# --- USDA Rural Development multifamily ---------------------------------------------------


USDA_TERMS = (
    "USDA Rural Development Multi-Family Housing datasets (sc.egov.usda.gov/data): 'RD is "
    "offering the following datasets for public use'. xlsx/xls, free, no login. U.S. "
    "government works. robots.txt: 404 (no restrictions)."
)


class UsdaMfh514515Loans(_LoanFile):
    """Section 514 and 515 direct loans (program exit data) with the project's street address
    and county from the active-projects file."""

    source_id: ClassVar[str] = "us.usda.mfh_514_515_loans"
    page: ClassVar[str] = USDA_MFH_PAGE
    record_type: ClassVar[str] = "usda_mfh_514_515_loan"
    sos_prefix: ClassVar[str] = "USDA-MFH"
    key_fields: ClassVar[tuple[str, ...]] = ("Borrower ID", "Project ID")
    state_field: ClassVar[str] = "State"
    keep: ClassVar[tuple[str, ...]] = USDA_EXIT_KEEP
    pii_fields: ClassVar[tuple[str, ...]] = (
        "Property Name", "Borrower Name", "Latitude", "Longitude", "Project_Name",
        "Main_Address_Line1", "Main_Address_Line2", "Main_Address_Line3",
    )  # fmt: skip
    terms: ClassVar[str] = USDA_TERMS + " Management agent names are not kept."

    def loan_link(self) -> str:
        return self._link(USDA_MFH_PAGE, USDA_EXIT_FILE)

    def read(self) -> tuple[str, datetime, dict[str, Any]]:
        url = self.loan_link()
        resp = self._get(url)
        header, _, loans = workbook_rows(resp.content, url, "Report Date", self.keep)
        projects_url = self._link(USDA_515_PAGE, USDA_ACTIVE_FILE)
        p_header, _, projects = workbook_rows(self._get(projects_url).content, projects_url,
                                              "Report Date", USDA_ACTIVE_KEEP)  # fmt: skip
        by_key: dict[tuple[str, str], dict[bytes, dict[str, str]]] = {}
        for p in projects:
            k = (p.get("#Borrower_ID", ""), p.get("Project_ID", ""))
            by_key.setdefault(k, {})[canonical_json(p)] = p
        rows = []
        for a in loans:
            found = by_key.get((a.get("Borrower ID", ""), a.get("Project ID", ""))) or {}
            rows.append({"loan": a, "projects": [found[c] for c in sorted(found)]})
        body = {"url": url, "columns": header, "projects_url": projects_url,
                "projects_columns": p_header, "rows": rows}  # fmt: skip
        return url, resp.retrieved_at, body

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        for key, rec in self.records(fetched):
            a = rec["loan"]
            proj = next((p for p in rec.get("projects") or [] if p.get("Main_Address_Line1")),
                        None)  # fmt: skip
            st = a.get("State")
            county = proj.get("State_County_FIPS_Code") if proj else None
            ctx = RecordContext(fetched, jurisdiction(st, county), key, self.record_type, rec)
            yield ctx.source_record()
            prop = (_addr(proj.get("Main_Address_Line1"), proj.get("City"),
                          proj.get("State_Abbreviation"), proj.get("Zip_Code"))
                    if proj else _addr(None, a.get("City"), st, a.get("Zip Code")))  # fmt: skip
            parties: list[Party] = []
            if a.get("Borrower Type") != "Individual":  # their name is blank in the file
                city, _, state = str(a.get("Borrower City State") or "").rpartition(",")
                where = _addr(None, city, state, None) if city else None
                parties = party("BORROWER", a.get("Borrower Name"), where, "borrower")
            yield from self.emit(
                ctx, _named(a.get("Property Name")) or key, prop, None, None,
                _day(a.get("Report Date")) or today, parties,
            )  # fmt: skip


class UsdaMfh538Loans(_LoanFile):
    """Section 538 guaranteed rural rental housing loans: borrower, lender, street address,
    amount and closing date (the file gives no maturity)."""

    source_id: ClassVar[str] = "us.usda.mfh_538_loans"
    page: ClassVar[str] = USDA_MFH_PAGE
    record_type: ClassVar[str] = "usda_mfh_538_loan"
    sos_prefix: ClassVar[str] = "USDA-538"
    # One project can have several loans (Prj Gls Id Key repeats): the closing date and amount
    # tell them apart.
    key_fields: ClassVar[tuple[str, ...]] = (
        "Prj Gls Id Key",
        "Fcly Gls Id Key",
        "Date_Loan_Closing",
        "Loan_Amount",
    )
    key_sep: ClassVar[str] = ":"
    state_field: ClassVar[str] = "State Abbreviation"
    keep: ClassVar[tuple[str, ...]] = USDA_538_KEEP
    pii_fields: ClassVar[tuple[str, ...]] = (
        "Borrower_Name", "Project Name", "Main_Address_Line1", "Main_Address_Line2",
        "Main_Address_Line3", "Latitude", "Longitude",
    )  # fmt: skip
    terms: ClassVar[str] = USDA_TERMS

    def loan_link(self) -> str:
        return self._link(USDA_MFH_PAGE, USDA_538_FILE)

    def read(self) -> tuple[str, datetime, dict[str, Any]]:
        url = self.loan_link()
        resp = self._get(url)
        header, _, loans = workbook_rows(resp.content, url, "Report Date", self.keep)
        body = {"url": url, "columns": header, "rows": [{"loan": a} for a in loans]}
        return url, resp.retrieved_at, body

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        for key, rec in self.records(fetched):
            a = rec["loan"]
            st = a.get("State Abbreviation")
            ctx = RecordContext(fetched, jurisdiction(st), key, self.record_type, rec)
            yield ctx.source_record()
            prop = _addr(a.get("Main_Address_Line1"), a.get("City"), st, a.get("Zip_Code"))
            parties = [*party("BORROWER", a.get("Borrower_Name"), None, "borrower"),
                       *party("LENDER", a.get("Lender_Name"), None)]  # fmt: skip
            yield from self.emit(
                ctx, _named(a.get("Project Name")) or key, prop, None, None,
                _day(a.get("Date_Loan_Closing")) or today, parties,
            )  # fmt: skip


MF_LOAN_ADAPTERS: tuple[type[_LoanFile], ...] = (
    HudFhaActiveLoans, HudFhaTerminatedLoans, HudSection202Loans, UsdaMfh514515Loans,
    UsdaMfh538Loans,
)  # fmt: skip
