"""Who holds the open judgments in a county, one line per creditor: who to ask about buying.

`forensic.creditor_portfolios` groups the open judgments held against graded leads. This reads a
county court's own judgments instead, so it needs no search index and covers every creditor.
Per creditor: judgments and dollars, how many the record still leaves open, whether it is a
government, a bank, a business or a person, and where the state registry says it takes papers.

    uv run python -m equity.creditor_contacts --county all [--company-debtors] [--remote]

It contacts no one. The output names real people: it goes under data/derived/ (git-ignored).

How each column is read, so that nothing is overstated:

- **A judgment is counted once.** These courts store a row for each debtor, so in one case a
  creditor's rows that share a debtor or an amount are one judgment. What a second amount means
  depends on the court. The Pennsylvania courts print it again with costs, or as the balance left:
  one judgment, at its latest amount, and `amounts_differ` counts those where one amount is over
  half again another. Westchester dockets each award: amounts more than a tenth apart are separate
  judgments there.
- **A writ is not a judgment.** Butler files one on a docket of its own. It counts only where the
  docket it cites, or a judgment of that creditor against that debtor, is not on the list. Where
  the docket it cites is another creditor's, it is unclear which of them holds the judgment now.
- **One debt can be on two dockets**: a judgment and its revival, a transcript filed twice, or one
  docket for the borrower and one for the guarantor. The same creditor, debtor and exact amount
  are one judgment (`on_two_dockets`); from $5,000 up, so are the same creditor and exact amount
  with another debtor. Fines, fees and rents repeat by nature, so each is counted where the
  creditor is a government, the amount is under $500, or it is round ($25s) and under $5,000, or
  it is under $5,000 and on more than three of the creditor's dockets.
- **foreclosures** counts open judgments that are mortgage foreclosures (Dauphin marks them): these
  are normally collected from that property only. A docket for possession or title with no amount
  is no debt.
- **Left out:** filings that are no debt (a name change, a divorce master, a lien waiver), a
  contractor's lien claim until a court rules on it, and rows whose printed creditor is not one:
  the debtor itself, or a private name on a tax lien. In Pennsylvania, so is a garnished bank's
  own row.
- **open_on_record** means the record shows no ending on it, less any part payment it prints.
  **unclear** means the case is closed with no satisfaction printed, only some of its debtors are
  released, one of its two dockets has ended, or its latest filing is a satisfaction, a release or
  an assignment to someone else.
  Where a court prints no endings at all, `share_open` is empty: can't tell.
- **held_with_others** counts judgments that name another creditor too, often a trust and its
  trustee: the same dollars are then on both lines.
- **kind** comes from fixed word lists, and the Census Bureau's lists of first names and surnames.
  A name that fits none is "can't tell", never a guess.
- **registry** is an exact name match, forms agreeing, and never for a person. Several companies
  with the name are reported as several; none is picked. The stored registries list active
  companies only, so "not found" may be a dissolved one, or one registered in another state.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

import duckdb

from equity.big_creditors import BigCreditors
from equity.big_creditors import load as load_big
from equity.intake_screen import org_key
from equity.matching.orgs import classify, clean
from equity.search_index import CONTINUED, GOVERNMENT, LAKE, WITHHELD, FileSource, RemoteSource

OUT = Path("data/derived/creditor_contacts")


@dataclass(frozen=True)
class County:
    court: str  # source id of its civil judgments
    registry: str  # source id of the state's business registry
    agents: bool  # whether that registry publishes a registered agent
    cut_at: int = 0  # the court cuts names at this many letters (0: it does not)
    writ_dockets: bool = False  # a writ gets a docket of its own, apart from its judgment's
    commas: bool = False  # prints every person as LAST, FIRST
    restates: bool = True  # a second amount in a case restates the first; else it is another award


COUNTIES = {
    "westchester_ny": County(
        "ny.westchester.civil_judgments", "ny.sos.business", True, 35, restates=False
    ),
    "dauphin_pa": County("pa.dauphin.civil_judgments", "pa.dos.business", False, commas=True),
    "butler_pa": County("pa.butler.civil_judgments", "pa.dos.business", False, 0, True),
}

# A court's case type is the docket's latest filing. These are no judgment for money unless an
# amount is printed.
_NO_DEBT = re.compile(
    r"RESUME PRIOR NAME|APPOINTMENT OF MASTER|LIENS$|ADDITIONAL COUNT|POSSESSION|EJECTMENT|"
    r"NON PROS|LAND JUDGMENT|CERTIFICATE OF READINESS|TRANSMIT RECORD"
)
_NO_DEBT_DOCKET = re.compile(r"-(EJ|QT)$")  # Dauphin's docket ends in its kind: ejectment, title
# A contractor's claim on a building. It is a judgment only once a later filing says so.
_LIEN_CLAIM = re.compile(r"^(MECHANICS|BROKERS) LIEN")
_FORECLOSURE = re.compile(r"MORTGAGE FORECLOSURE|-MF$")
# The latest filing says the judgment may be over, or may be someone else's now.
_MAYBE_OVER = re.compile(
    r"(?<!PARTIAL )SATISFACTION|TO SATISFY|^RELEASE\b|AVOIDING JUDGMENT|(?<!PARTIAL )DISCONTINU"
)
_ASSIGNED = re.compile(r"ASSIGNMENT OF JUDGMENT")
_WRIT = re.compile(r"\bWRIT\b(?! OF (REVIVAL|SCIRE))")
# A writ's debtor is printed with the docket it collects on: 'TESTOWNER INC CP 21 21454'.
_CITES = re.compile(r"\s+(CP|ED|MSD|CW) (\d\d) (\d{4,5})\b.*$")
_ODD_AMOUNT = Decimal(20_000_000)
_START = 6  # letters of a name that must agree before the registry's row is read

# What follows the creditor's own name: whose care, whose claim, or its other names.
_TAIL = re.compile(
    r"[\s,;(-]+(?:C/O|CARE OF|D/?B/?A|T/?D/?B/?A|T/A|A/?K/?A|F/?K/?A|N/?K/?A|ET\.? ?AL\b|"
    r"(?:AS )?(?:ASSIGNEE|SUCCESSOR|SUBROGEE|TRUSTEE|SERVICER|AGENT|ATTORNEY[- ]IN[- ]FACT)"
    r"(?:S| IN INTEREST)? (?:OF|TO|FOR|BY)|"
    r"BY (?:AND THROUGH )?ITS|(?:A |AN )?(?:DIVISION|SUBSIDIARY) OF)\b.*$"
)  # fmt: skip
# 'C O' is 'care of' only after an entity form: JOHN C O'BRIEN is a person.
_CARE_OF = re.compile(r"\b(LLC|INC|CORP|LTD|LP|LLP|NA|BANK)[\s,;]+C O\b.*$")
_ROLE_LAST = re.compile(r"[\s,-]+(?:TR|TRUSTEES?|ASSIGNEE|TTEE)$")
# The largest holders, under spellings the word rules cannot join: whole names only.
_ALIASES = tuple((re.compile(p), n) for p, n in (
    (r"^(THE )?(TRUSTEES? (OF )?)?COLUMBIA ?UNIV\w*( (IN|OF|AT|NEW|NYC?|THE|CITY|N|STATE|YORK))*$",
     "TRUSTEES OF COLUMBIA UNIVERSITY"),
    (r"^CA[LV]+[AV]*L?R[YTI] ?SPV ?(I|1)?( LLC)*$", "CAVALRY SPV I LLC"),
    (r"^MIDLAND CR?EDIT MA?NA?GE?M\w*( (INC|LLC))*$", "MIDLAND CREDIT MANAGEMENT INC"),
    (r"^CAP\w{3,6} ON\w{0,2}( BANK)?( \(?USA\)?)?( N ?A)*$", "CAPITAL ONE NA"),
    (r"^CAP\w{3,6} ONE BANK,? \(?USA ?N ?A\)?( N ?A)*$", "CAPITAL ONE NA"),
    (r"^BAR[CL]+AYS? BANK( OF)?( DEL\w*)?$", "BARCLAYS BANK DELAWARE"),
    (r"^S[YN]+CH?RON[HYG]+ BANK\b.*$", "SYNCHRONY BANK"),
    (r"^DISC\w*V\w*R BANK\b.*$", "DISCOVER BANK"),
    (r"^AMERICREDIT( FIN\w*( S\w+)?)?( INC)?$", "AMERICREDIT FINANCIAL SERVICES INC"),
    # Debt buyers whose short names mean nothing without their LLC.
    (r"^(CACH|PYOD|AUTOVEST)( LLC)?$", r"\1 LLC"), (r"^UHG [I1]( LLC)?$", "UHG I LLC"),
))  # fmt: skip
_PLACE_LAST = re.compile(r"^(.+?) (CITY|COUNTY|TOWN|TOWNSHIP|VILLAGE|BOROUGH|STATE) OF$")

_PUBLIC = re.compile(
    GOVERNMENT
    + r"|\b(TOWNSHIP|TWP|BOROUGH|BORO|BOROUGH COUNCIL)$|\b(CITY|TOWN|VILLAGE|JUSTICE) COURT$|"
    r"\b(TOWNSHIP|MUNICIPAL|SEWER|WATER|STORMWATER|TRANSIT|TRANSPORTATION|TURNPIKE|PARKING|"
    r"BOROUGH|COUNTY|CITY|SANITARY|HOUSING FINANCE) (\w+ )?(AUTHORITY|AUTH|AGENCY)\b|"
    r"\b(AUTHORITY|AUTH)$|\bTOWNSHIP AUTHORITY\b|"
    r"\b(DEPT|DEPARTMENT|SECRETARY|BUREAU|COMMISSIONERS?) OF\b|\bCOMPTROLLER\b|"
    r"^(NEW YORK STATE|NYS)( |$)|\b(COMPENSATION|HEARING) BOARD\b|"
    r"\bBOARD OF (APPEALS|SUPERVISORS)\b|"
    r"\bCIVIL ?RECOVER\w+ BUR|\b(TURNPIKE|EXCHANGE|PLANNING|WASTE|DEVELOPMENT) COMMISSION\b|"
    r"\b(NORTHERN|SOUTHERN|EASTERN|WESTERN|WESTSERN|MIDDLE) DIST(RICT)?[- ](OF )?[A-Z]|"
    r"\bPENSION BENEFIT GUARANTY\b|"
    r"\bHOUSING AUTH?\b|\bJUVENILE COURT\b|\bFIRE (DISTRICT|DEPARTMENT)\b|\bTOWN COURT\b|"
    r"\bFUND FOR CLI\w*|"
    r"\b(YONKERS|MT VERNON|MOUNT VERNON|NEW ROCHELLE|WHITE PLAINS|PEEKSKILL|RYE|HARRISON|CORTLANDT|"
    r"GREENBURGH|MT PLEASANT|MOUNT PLEASANT|NEW CASTLE|NORTH CASTLE|OSSINING|BEDFORD|YORKTOWN|"
    r"MAMARONECK|EASTCHESTER|SCARSDALE|PELHAM|SOMERS|LEWISBORO|NORTH SALEM|POUND RIDGE|NEWBURGH|"
    r"NEW YORK) (CITY|TOWN|VILLAGE)$|"
    r"\bSTATE OF (NEW YORK|PENNSYLVANIA|NY|PA)\b|\bCOMM?(ONW|W)E?A?LTH OF PA\w*\b|"
    r"\bU ?S (TREASURY|DEPARTMENT|DEPT|GOVERNMENT|ATTORNEY)\b|^U ?S ?A?$|\bINTERNAL REVENUE\b|"
    r"\bCLERK OF COURTS?\b|\bPROTHONOTARY\b|\bSHERIFF\b|\bPROBATION\b|"
    r"\bWORKERS COMPENSATION (BOARD|BD)\b|"
    r"\bSTATE INSURANCE FUND\b|\bCOMMUNITY COLLEGE\b|\bSCHOOL DIST\b|\bUNION FREE SCHOOL\b|"
    r"\bPUBLIC SCHOOLS?\b|\bVOCATIONAL\b|\bCOUNTY HEALTH ?CARE CORP|"
    r"\bTAX (CLAIM|COLLECTOR)\b|"
    r"\b(COUNTY|CITY|TOWN) OF\b|^\w+ COUNTY$|\bURBAN RENEWAL\b|\bPEOPLE OF THE STATE\b"
)  # fmt: skip
_NOT_PUBLIC = re.compile(
    r"^(NEW YORK STATE|NYS) .*"
    r"(\b(NURSES|OFFICERS?|ELECTRIC|INC|CORP|ASSN|ASSOCIATION|FEDERATION|UNION)\b)|"
    r"\b(CLUB|COUNCIL|TRUSTEES) OF THE\b|\bTRUSTEES\b.*\bFUNDS?\b|^BOARD OF TRUSTEES\b|"
    r"\bUNIVERSITY\b|\bLAW OFFICES?\b|\bBANK (N ?A|USA)\b|\bCREDIT UNION\b|\bCONDOMINIUM\b|"
    r"^UNITED STATES .*\b(INSURANCE|TENNIS|STEEL|GYPSUM|LIFE|CORP|INC|LLC)\b"
)
_BANK = re.compile(
    r"\b(BANK|BK)\b|\bBANKERS\b|\bBANCORP\b|\bBANC\b|\bCREDIT UNION\b|\bF ?C ?U$|\bSAVINGS\b|"
    r"\bNATIONAL ASSOCIATION\b|\bTRUST CO(MPANY)?\b|\bCR UNION\b|\bF ?S ?B\b"
)
# A debtor that only holds the real debtor's account.
_HOLDS = re.compile(_BANK.pattern + r"|\bF ?C ?U\b|\bPSECU\b|\bGARNISHEE\b")
_NOT_BANK = re.compile(r"\b(FOOD|BLOOD|LAND|RIVER) BANK\b|\bBANK (STREET|ST|APARTMENTS)\b")
# The largest banks by brand, for the affiliates and trust arms the list of banks does not name.
_BIG_BRAND = re.compile(
    r"^(CAPITAL ONE|J ?P ?MORGAN( CHASE)?|WELLS FARGO|BANK OF AMERICA|PNC|DEUTSCHE (BANK|BK)|"
    r"(THE )?BANK OF NEW YORK( MELLON)?|BARCLAYS BANK|HSBC|SYNCHRONY|DISCOVER BANK|CITIBANK|"
    r"AMERICAN EXPRES+|CHASE (BANK|HOME|MANHATTAN)|FIFTH THIRD|TD (BANK|AUTO FINANCE)|"
    r"U ?S BANK)\b"
)
# Names the word lists would misread.
_KNOWN = (
    (re.compile(r"^MR COOPER$|^(FANNIE|SALLIE|GINNIE) MAE$|^FREDDIE MAC$"), "business", "lender"),
    (re.compile(r"\bWESTCHESTER MEDICAL CENTER\b|\b(WESTCHESTER|NASSAU)( \w+)? HEALTH ?CARE CORP|"
                r"\bHOUSING TRUST FUND\b|\bHIGHER EDUCATION (ASSISTANCE|STUDENT LOAN)\b|"
                r"\bRUTGERS\b"), "government", "a public body by law"),
    (re.compile(r"^(H ?A )?BERK[HB]EIMER\b"), "government", "collects local taxes for towns"),
    (re.compile(r"\b(REVOCABLE|IRREVOCABLE|LIVING|FAMILY) TRUST\b|"
                r"^(THE )?ESTATE OF\b|\b(ESTATE OF|EST)$"),
     "person", "a person's trust or estate"),
)  # fmt: skip
# Words that mark a business where the court's name carries no INC or LLC.
_TRADE_WORDS = """
ACADEMY ACCEPTANCE ACCOUNTING ACQUISITION ACQUISITIONS ADVANCE ADVERTISING AGENCY AIRLINES AMERICAN
ANESTHESIA ANESTHESIOLOGISTS ANIMAL APARTMENT APARTMENTS APTS ARCHITECTS ASSET ASSETS ASSOC
ASSOCIATED ASSOCIATES ASSOCS ASSURANCE ATLANTIC ATTORNEYS AUTO AUTOMOTIVE AVIATION BAKERY BENEFIT
BROKERAGE BROKERS BUILDERS BUILDING BUSINESS CABLE CAFE CARE CARPET CARTING CASHING CASUALTY
CATERING CCR CENTER CENTERS CENTRE CHEVROLET CHILDCARE CHIROPRACTIC CLINIC CLUB COLLECTION
COLLECTIONS COM COMMERCIAL COMMONS COMMUNICATIONS COMMUNITIES COMMUNITY COMPANIES CONCRETE CONDO
CONDOMINIUMS CONDOS CONSTRUCTION CONSULTANTS CONSULTING CONSUMER CONTRACTING CONTRACTORS
COOPERATIVE CORPORATE COUNCIL CREATIONS CREDITORS DAYCARE DEALERSHIP DENTAL DENTISTRY DESIGN
DESIGNS DISPOSAL DISTRIBUTING DISTRIBUTION DISTRIBUTORS EDISON ELECTRIC ELECTRICAL ENERGY
ENGINEERING ENTERPRISE ENVIRONMENTAL EQUIPMENT EQUITIES EQUITY ESTATES EXCAVATING EXCHANGE EXPRESS
FABRICATION FAMILY FARM FARMS FINANCE FINANCING FIRE FLOORING FOOD FOODS FOODSERVICE FREIGHT FUEL
FUELS FUNDING FURNITURE GARAGE GARDENS GAS GLOBAL GP GRILL HEALTH HEALTHCARE HEATING HOA HOME HOMES
HONDA HOSPICE HOSPITAL HOTEL HOUSING HVAC HYUNDAI INC INDEMNITY INDUSTRIES INN INSTITUTE INSURANCE
INTERIORS INTERNATIONAL INVESTIGATIONS INVESTMENT INVESTMENTS INVESTORS JEWELERS LABORATORIES LABS
LANDSCAPE LANDSCAPING LAW LAWYERS LEAGUE LEARNING LEASING LEGAL LENDER LINES LLC LLP LOAN LOANS
LOCAL LODGING LOGISTICS LP LUMBER MACHINERY MANAGEMENT MANOR MANUFACTURING MARINE MARKET
MARKETPLACE MASTER MATERIALS MECHANICAL MEDIA MEDICAL MEDICINE MGMT MOTOR MOTORS NATIONAL NETWORK
NETWORKS NISSAN NURSERY NURSES NURSING OFFICE OFFICES OIL ORGANIZATION ORTHODONTICS ORTHOPEDIC
ORTHOPEDICS OWNERS PARK PARTICIPATION PAVING PAYROLL PENSION PHARMACY PIZZA PLAZA PLUMBING POOLS
PORTFOLIO PORTFOLIOS POWER PRESERVATION PRINTING PRODUCTS PROPANE PROPERTY PUBLISHING RADIOLOGY
RAILROAD RECEIVABLES RECOVERY REHAB REHABILITATION RENTAL RENTALS REPAIR REPAIRS RESCUE RESORT
RESOURCES RESTAURANT RESTORATION RESTORATIONS ROOFING SALES SANITATION SCHOOL SECURITIES SECURITY
SENIORLIFE SERVICE SERVICERS SERVICING SHOP SHOWER SOCIETY SOFTWARE SOLUTIONS SPA SPV STAFFING
STEEL STORAGE STORE STORES STUDIO STUDIOS SUBARU SUPPLIES SUPPLY SURGERY SURGICAL SYSTEMS TAVERN
TEAMSTERS TECHNOLOGIES TECHNOLOGY TELEPHONE TENANTS TERRACE THERAPY TIRE TIRES TOWING TOWNHOMES
TOWNHOUSES TOYOTA TRANSPORT TRANSPORTATION TRUCK TRUCKING UNIV VENTURES VETERINARY VFC VILLAGE
VILLAS VOLKSWAGEN WAREHOUSE WASTE WELFARE WHOLESALE WIRELESS
"""
_TRADE = frozenset(_TRADE_WORDS.split())
_ALL_WORDS = re.compile(r"[A-Z][A-Z' -]*(?:,[A-Z' -]+)?")
# Words after a surname that make it a place or a trade: CHAMBERS KNOLL, CASTLE WINDOWS.
_PLACES = """
ACRES ALLEY AREA ARMS AVE AVENUE BD BEACH BEND BLINDS BODY BOND BRIDGE BROADWAY BROOK CAN CAP COURT
CRANE CREEK CROSSING DAIRY DAVIDSON DOORS DRIVE ENT FIRST FIVE FOREST GLEN GREEN GROVE HALL HARLEY
HEIGHTS HILL HILLS HOUSE ISLAND KNOLL KNOLLS LADY LAKE LAKES LANDING LANE MEADOW MEADOWS MGR MILL
MILLS MUNICIPAL NEW OAKS ORCHARD PLACE POINT POND RIDGE RIVER ROAD RUN RX SEEDS SEWER SPRINGS
SQUARE STAR STATE STATION STREET TOOLS TOWER TOWERS TOWNSHIP TRAIL TRANSFER TWP VALLEY VIEW VISTA
WALK WATER WINDOWS WOOD WOODS WORKS
"""
_PLACE_WORDS = frozenset(_PLACES.split())
_SUFFIX = {"JR", "SR", "II", "III", "IV", "ESQ", "MD", "DDS", "ADM", "ADMR", "EXTR", "EXR", "EXEC"}


@lru_cache(maxsize=1)
def given_names() -> frozenset[str]:
    """First names and their short forms (equity/data/nicknames.csv)."""
    text = resources.files("equity.data").joinpath("nicknames.csv").read_text()
    return frozenset(w.strip().upper() for r in csv.DictReader(text.splitlines())
                     for w in (r["name1"], r["name2"]) if len(w.strip()) > 2)  # fmt: skip


@lru_cache(maxsize=2)
def _census(file: str) -> frozenset[str]:
    """The Census Bureau's names of 1990 (equity/data/README.md)."""
    return frozenset(resources.files("equity.data").joinpath(file).read_text().split())


def _last_first(name: str) -> list[str]:
    """The words of a name that could be LAST FIRST with nothing of a business or place in it."""
    words = [w for w in clean(name).split() if w not in _SUFFIX]
    ok = 2 <= len(words) <= 4 and all(w.isalpha() for w in words) and len(words[1]) > 2
    return words if ok and not (_TRADE | _PLACE_WORDS | {"OF", "THE", "AT", "ON", "FOR", "AND"}
                                ) & set(words) else []  # fmt: skip


_SPACED = re.compile(r"\b(?:P L L C|L L C|L L P|L P|P C|F S B|F C U|N A)\b")
# Short forms a court and a registry print differently.
_SHORT = {"ASSOC": "ASSOCIATES", "ASSOCS": "ASSOCIATES", "ASSN": "ASSOCIATION", "BK": "BANK",
          "NATL": "NATIONAL", "TR": "TRUST",
          "HSG": "HOUSING", "MGMT": "MANAGEMENT", "DEPT": "DEPARTMENT", "TWP": "TOWNSHIP",
          "COPORATION": "CORPORATION", "FCU": "FEDERAL CREDIT UNION",
          "CR": "CREDIT", "SVCS": "SERVICES"}  # fmt: skip


def creditor_name(raw: str) -> str:
    """The creditor's own name: 'LVNV FUNDING LLC C/O A LAW FIRM' is LVNV FUNDING LLC."""
    text = " ".join(raw.upper().split())[:300]
    text = _SPACED.sub(lambda m: m.group(0).replace(" ", ""), text)
    name = _CARE_OF.sub(r"\1", _TAIL.sub("", text))
    name = _ROLE_LAST.sub("", name).strip(" ,;(-")
    name = text if not name or name.endswith(" OF") else name
    plain = clean(name)
    return next((p.sub(n, plain) for p, n in _ALIASES if p.match(plain)), name)


def _spelled_out(name: str) -> str:
    """The name with its short forms written out: PNC BANK NATL ASSN is ... NATIONAL ASSOCIATION."""
    text = clean(re.sub(r"\s*&\s*", " AND ", name.replace("NAT'L", "NATL")))
    text = re.sub(r"\b(\w*OWNERS|CONDOMINIUM|CONDO|COMMUNITY|CIVIC|TENANTS) ASSOC\b",
                  r"\1 ASSOCIATION", text)  # fmt: skip
    return " ".join(_SHORT.get(w, w) for w in text.split())


def creditor_key(raw: str) -> str:
    """One key for one creditor's spellings: punctuation, entity form, a last COMPANY, a 'c/o' tail
    and a place printed last ('STEELTON BOROUGH OF') do not matter. Nothing fuzzy."""
    key = _PLACE_LAST.sub(r"\2 OF \1", org_key(_spelled_out(creditor_name(raw))))
    words = key.split()
    if len(words) > 2 and words[-1] in ("COMPANY", "CO"):
        words.pop()
    return " ".join(words)


def _flat(key: str) -> str:
    """The key without spaces: 'MIDLAND CREDIT MANA GEMENT' is one creditor with the next."""
    return key.replace(" ", "")


def _person(name: str, words: list[str]) -> bool:
    """LAST, FIRST as printed; or LAST FIRST M; or two words, one of them a known first name."""
    if not _ALL_WORDS.fullmatch(name.replace(".", "")):
        return False
    full = [w for w in words if w not in _SUFFIX and len(w) > 1]
    if not 1 < len(full) <= 4 or len(words) > 6 or {"OF", "THE", "AT", "ON"} & set(words):
        return False
    if "," in name:
        last, first = (clean(x).split() for x in name.split(",", 1))
        if not first:
            return False
        trade = bool(_TRADE & set(words)) and first[0] not in given_names()
        return len(last) <= 3 and len(first) <= 3 and not trade
    initial = len(words) == 3 and len(words[2]) == 1 and words[2] not in "IVX"
    return initial or bool(set(full[:2]) & given_names())


def creditor_kind(raw: str, big: BigCreditors | None = None) -> tuple[str, str]:
    """(kind, why): government, bank, business, person or can't tell."""
    name = creditor_name(raw)
    text = _spelled_out(name)
    if re.search(WITHHELD, text) or re.search(CONTINUED.replace("''", "'"), name):
        return "can't tell", "name withheld or cut"
    turned = _PLACE_LAST.sub(r"\2 OF \1", text)
    for pattern, kind, why in _KNOWN:
        if pattern.search(text):
            return kind, why
    if (m := _PUBLIC.search(turned)) and not _NOT_PUBLIC.search(text):
        return "government", m.group(0).strip()
    named = len(_flat(text)) > 3  # 'Z, B' is no bank
    if big is not None and named and (label := big.match(name) or big.match(text)):
        return "bank", f"{label} (largest banks list)"
    if _BIG_BRAND.search(text) and "," not in name.split(" ")[0]:
        return "bank", "one of the largest banks, by its brand"
    if (m := _BANK.search(text)) and not _NOT_BANK.search(text):
        return "bank", m.group(0)
    found = classify(name)
    if found.party_kind == "org":
        return "business", found.org_form or "business word"
    words = text.split()
    if "," in name and _person(name, words):
        return "person", "printed LAST, FIRST"
    if hit := next((w for w in words if w in _TRADE), None):
        return "business", hit
    if re.search(r"[0-9&]| USA$", name):
        return "business", "a number, & or USA"
    if _person(name, words):
        return "person", "a person's name"
    if (parts := _last_first(name)) and parts[1] in _census("given_names.txt"):
        return "person", "a first name after another word"
    return "can't tell", ""


def _form(name: str) -> str | None:
    """The entity form printed, if any. CO and COMPANY end an LLC's name as well as a
    corporation's, so they say nothing."""
    text = re.sub(r"[\s,]+(CO|COMPANY)\.?$", "", creditor_name(name))
    return classify(text).org_form


Read = Callable[[str, str, Iterable[str]], str]


def reader(con: duckdb.DuckDBPyConnection, lake: Path, store: Any = None) -> Read:
    """SQL for a source's current rows, only the columns asked for: from the local lake folder,
    else (with a store) from storage over HTTPS."""
    local, remote = FileSource(lake), RemoteSource(store) if store is not None else None

    def read(source: str, table: str, cols: Iterable[str]) -> str:
        files = local.files(source, table) or (remote.files(source, table) if remote else [])
        if not files:
            return f"(SELECT {', '.join(f'NULL AS {c}' for c in cols)} WHERE false)"
        paths = "[" + ", ".join("'" + f.replace("'", "''") + "'" for f in files) + "]"
        have = {c[0] for c in con.execute(f"DESCRIBE FROM read_parquet({paths})").fetchall()}
        now = "WHERE superseded_at IS NULL" if "superseded_at" in have else ""
        return (f"(SELECT {', '.join(cols)} "  # noqa: S608
                f"FROM read_parquet({paths}, union_by_name = true) {now})")  # fmt: skip

    return read


@dataclass(frozen=True)
class _Row:
    """One row of the court's judgment table: a judgment against one of its debtors."""

    case: str
    entered: date | None
    amount: Decimal | None
    paid: Decimal
    ended: bool
    closed: bool
    filing: str
    creditor: str
    debtors: tuple[tuple[str, bool], ...]  # (name as compared, is a company)
    others: bool  # another creditor is named on it
    cites: str = ""  # the docket a writ collects on


@dataclass
class _Judgment:
    rows: list[_Row]
    holder_unsure: bool = False

    def __post_init__(self) -> None:
        # A row naming only a bank is about its customer's account: its amount is what was held.
        own_rows = [r for r in self.rows if not all(_HOLDS.search(n) for n, _ in r.debtors)]
        priced = [r for r in own_rows if r.amount] or [r for r in self.rows if r.amount]
        last = max(priced, key=lambda r: (r.entered or date.min, r.amount), default=None)
        self.amount = last.amount if last else None
        amounts = [r.amount for r in self.rows if r.amount]
        self.differ = bool(amounts) and max(amounts) > min(amounts) * Decimal("1.5")
        self.paid = max((r.paid for r in self.rows), default=Decimal(0))
        self.entered = min((r.entered for r in self.rows if r.entered), default=None)
        self.debtors = {name for r in self.rows for name, _ in r.debtors}
        # A bank beside a person is the bank account being garnished, not a debtor.
        firms = {n for r in self.rows for n, org in r.debtors if org}
        own = {n for n in firms if not _HOLDS.search(n)} if firms != self.debtors else firms
        self.company = bool(own)
        self.writ = all(_WRIT.search(r.filing) for r in self.rows)
        self.foreclosure = any(_FORECLOSURE.search(f"{r.filing} {r.case}") for r in self.rows)
        self.assigned = any(_ASSIGNED.search(r.filing) for r in self.rows)
        ended = [r.ended for r in self.rows]
        over = any(r.closed or _MAYBE_OVER.search(r.filing) for r in self.rows)
        if all(ended):
            self.state = "ended"
        elif (any(ended) or over or self.assigned or self.holder_unsure
              or (self.amount and self.left == 0)):  # fmt: skip
            self.state = "unclear"
        else:
            self.state = "open"

    @property
    def left(self) -> Decimal | None:
        """What the record leaves owing, without interest."""
        return max(self.amount - self.paid, Decimal(0)) if self.amount else None


def _claims(con: duckdb.DuckDBPyConnection, read: Read, court: str) -> list[_Row]:
    j = read(court, "judgment", ("judgment_uid", "case_uid", "entered_on", "principal",
                                 "judgment_type", "retrieved_at"))  # fmt: skip
    event = read(court, "judgment_event", ("judgment_uid", "event", "event_date", "amount"))
    party = read(court, "party", ("party_id", "raw_name", "party_kind"))
    case = read(court, "court_case", ("case_uid", "status", "case_type"))
    rows = con.execute(f"""
        WITH p AS MATERIALIZED (SELECT DISTINCT * FROM {party}),
        ev AS MATERIALIZED (SELECT DISTINCT * FROM {event}),
        ends AS (SELECT DISTINCT judgment_uid FROM ev WHERE event IN ('satisfied', 'vacated')),
        part AS (SELECT judgment_uid, sum(amount) AS paid FROM ev
                 WHERE event = 'partial_satisfaction' GROUP BY 1),
        owes AS (SELECT o.judgment_uid, list(DISTINCT (p.raw_name, p.party_kind = 'org')) AS who
                 FROM {read(court, "judgment_obligor", ("judgment_uid", "party_id"))} o
                 JOIN p USING (party_id) GROUP BY 1),
        c AS (SELECT case_uid, bool_or(lower(status) = 'closed') AS closed,
                     max(case_type) AS case_type FROM {case} GROUP BY 1)
        SELECT DISTINCT j.judgment_uid, coalesce(j.case_uid, j.judgment_uid),
               CASE WHEN j.entered_on <= j.retrieved_at::DATE THEN j.entered_on END,
               j.principal, coalesce(part.paid, 0), e.judgment_uid IS NOT NULL,
               coalesce(c.closed, false), upper(coalesce(c.case_type, '')), p.raw_name, o.who
        FROM {j} j
        JOIN {read(court, "claim_holder", ("claim_uid", "holder_party_id"))} h
          ON h.claim_uid = j.judgment_uid
        JOIN p ON p.party_id = h.holder_party_id
        LEFT JOIN c ON c.case_uid = j.case_uid
        LEFT JOIN ends e ON e.judgment_uid = j.judgment_uid
        LEFT JOIN part ON part.judgment_uid = j.judgment_uid
        LEFT JOIN owes o ON o.judgment_uid = j.judgment_uid
        WHERE j.judgment_type = 'money' AND trim(p.raw_name) <> ''
        ORDER BY ALL
    """).fetchall()  # noqa: S608  # fmt: skip
    keys: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        keys[r[0]].add(_group(r[8]))
    out = []
    for uid, case, entered, amount, paid, ended, closed, filing, raw, who in rows:
        cites, debtors = "", []
        for n, org in who or ():
            name = clean(n)
            if m := _CITES.search(name):
                cites, name = f"{m[1]}-20{m[2]}-{m[3].zfill(5)}", name[: m.start()]
            debtors.append((name, bool(org)))
        no_debt = _LIEN_CLAIM.search(filing) or (
            not amount and (_NO_DEBT.search(filing) or _NO_DEBT_DOCKET.search(case)))  # fmt: skip
        itself = _flat(clean(raw)) in {_flat(n) for n, _ in debtors}
        not_theirs = "TAX LIEN" in filing and creditor_kind(raw)[0] != "government"
        if not (no_debt or itself or not_theirs):
            out.append(_Row(case, entered, amount or None, paid, ended, closed, filing, raw,
                            tuple(debtors), len(keys[uid]) > 1, cites))  # fmt: skip
    return out


def _group(raw: str) -> str:
    """What one creditor's rows share: its key without spaces, or the text when it has none."""
    return _flat(creditor_key(raw)) or raw.strip()


def _in_case(rows: list[_Row], restates: bool = True) -> list[_Judgment]:
    """One creditor's rows of one case as judgments: rows that share a debtor or an amount are
    one, unless the court dockets each award and the amounts are over a tenth apart. Rows without
    an amount add one judgment only where no row of the case has one."""
    rows = [r for r in rows if r.amount] or rows
    groups: list[tuple[set[Any], list[_Row]]] = []
    for r in rows:
        marks: set[Any] = {name for name, _ in r.debtors} | {r.amount}
        kept = [r]
        for g in [g for g in groups if g[0] & marks]:
            groups.remove(g)
            marks |= g[0]
            kept = g[1] + kept
        groups.append((marks, kept))
    if restates:
        found = [_Judgment(kept) for _, kept in groups]
        # A bank alone on a row is where a debtor's account was garnished, not a second debt.
        return [j for j in found if not all(_HOLDS.search(n) for n in j.debtors)] or found
    out: list[list[_Row]] = []
    for _, kept in groups:
        base = None
        for r in sorted(kept, key=lambda r: r.amount or 0):
            if base is None or (r.amount or 0) > base * Decimal("1.1"):
                base = r.amount or Decimal(0)
                out.append([])
            out[-1].append(r)
    return [_Judgment(kept) for kept in out]


def _without_writs(judgments: list[_Judgment], mine: set[str], all_: set[str]) -> list[_Judgment]:
    """Drop a writ on its own docket where the docket it cites, this creditor's judgment against
    that debtor, or a later writ on either, is listed too. One that cites another creditor's docket
    stays, as unclear."""
    seen = {d for j in judgments if not j.writ for d in j.debtors} | mine
    out = [j for j in judgments if not j.writ]
    for j in sorted((j for j in judgments if j.writ), key=lambda j: j.entered or date.min,
                    reverse=True):  # fmt: skip
        cited = {r.cites for r in j.rows if r.cites}
        marks = j.debtors | cited
        if not marks & seen:
            out.append(_Judgment(j.rows, holder_unsure=True) if cited & all_ else j)
        seen |= marks
    return out


def _same_debt(judgments: list[_Judgment]) -> list[_Judgment]:
    """Join one creditor's judgments for one exact amount across dockets: against the same debtor,
    or from $5,000 up against any (a borrower and its guarantor)."""
    dockets: dict[Decimal, set[str]] = defaultdict(set)
    for j in judgments:
        for r in j.rows:
            dockets[r.amount or Decimal(0)].add(r.case)
    out: list[tuple[set[Any], _Judgment]] = []
    for j in judgments:
        amounts = {a for a in (r.amount for r in j.rows) if a and (a >= 5000 or (
            a >= 500 and a % 25 and len(dockets[a]) <= 3))}  # fmt: skip
        marks: set[Any] = {(d, a) for d in j.debtors for a in amounts}
        marks |= {a for a in amounts if a >= 5000 and a % 25}
        for g in [g for g in out if g[0] & marks]:
            out.remove(g)
            marks |= g[0]
            j = _Judgment(g[1].rows + j.rows, g[1].holder_unsure or j.holder_unsure)
        out.append((marks, j))
    return [j for _, j in out]


def _dockets(cases: Iterable[str]) -> set[str]:
    """Butler's docket numbers as a writ cites them: CP-2021-21454 or, older, 2021-21454."""
    numbers = {c.rsplit(":", 1)[-1] for c in cases}
    return numbers | {f"CP-{n}" for n in numbers if n[:1].isdigit()}


def portfolios(
    con: duckdb.DuckDBPyConnection,
    read: Read,
    county: County,
    company_debtors: bool = False,
    big: BigCreditors | None = None,
) -> list[dict[str, Any]]:
    """One row per creditor of the court's money judgments, most open judgments first."""
    rows = _claims(con, read, county.court)
    prints_endings = any(r.ended for r in rows)
    dockets = _dockets(r.case for r in rows)
    held: dict[str, dict[str, list[_Row]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        held[_group(r.creditor)][r.case].append(r)
    out = []
    for by_case in held.values():
        mine = [j for case in by_case.values() for j in _in_case(case, county.restates)]
        if county.writ_dockets:
            mine = _without_writs(mine, _dockets(by_case), dockets)
        names: dict[str, int] = defaultdict(int)
        for case in by_case.values():
            for r in case:
                names[creditor_name(r.creditor)] += 1
        spellings = sorted(names, key=lambda n: (-names[n], n))
        kind, why = creditor_kind(spellings[0], big)
        if kind != "government":
            mine = _same_debt(mine)
        if company_debtors:
            mine = [j for j in mine if j.company]
        if not mine:
            continue
        still = [j for j in mine if j.state == "open"]
        days = sorted(j.entered for j in mine if j.entered)
        row = {
            "creditor": spellings[0], "kind": kind, "kind_why": why,
            "judgments": len(mine), "total": _sum(j.amount for j in mine),
            "open_on_record": len(still),
            "open_on_record_total": _sum(j.left for j in still),
            "unclear": sum(j.state == "unclear" for j in mine),
            "ended": sum(j.state == "ended" for j in mine),
            "share_open": round(len(still) / len(mine), 3) if prints_endings else None,
            "open_against_companies": sum(j.company for j in still),
            "largest": max((j.amount for j in mine if j.amount), default=None),
            "no_amount": sum(j.amount is None for j in mine),
            "open_no_amount": sum(j.amount is None for j in still),
            "foreclosures": sum(j.foreclosure for j in still),
            "amounts_differ": sum(j.differ for j in still),
            "on_two_dockets": sum(len({r.case for r in j.rows}) > 1 for j in mine),
            "assigned_away": sum(j.assigned for j in mine),
            "held_with_others": sum(any(r.others for r in j.rows) for j in mine),
            "first_entered": days[0] if days else None, "last_entered": days[-1] if days else None,
            "other_spellings": "; ".join(spellings[1:6]),
            "creditor_key": creditor_key(spellings[0]),
        }  # fmt: skip
        # "M & T BANK" and "M&T BANK"
        spaced = (spellings[0], re.sub(r"\s*&\s*", "&", spellings[0]))
        shared = next(filter(None, map(big.shared, spaced)), None) if big is not None else None
        out.append(row | {"check": _check(row, spellings, prints_endings, shared)})
    return sorted(
        out,
        key=lambda r: (-r["open_on_record"], -(r["open_on_record_total"] or 0), r["creditor_key"]),
    )


def _sum(values: Iterable[Decimal | None]) -> Decimal | None:
    """What they add up to; nothing where none prints an amount."""
    amounts = [v for v in values if v is not None]
    return sum(amounts, Decimal(0)) if amounts else None


def _check(row: dict[str, Any], names: list[str], prints_endings: bool,
           shared: str | None) -> str:  # fmt: skip
    """What to look at before relying on the row."""
    notes = []
    total, largest = row["total"], row["largest"]
    if not prints_endings:
        notes.append("this court prints no satisfactions: some of these may be paid")
    if row["kind"] == "person" and row["judgments"] > 1:
        notes.append("same name, may be more than one person")
    if shared:
        notes.append("one of the largest banks and a smaller one both use this name")
    if largest and largest >= _ODD_AMOUNT:
        notes.append(f"has a judgment printed at ${largest:,.0f}: check for a typing error")
    elif row["judgments"] > 3 and largest and largest * 2 > total:
        notes.append("one judgment is over half the total: check its amount")
    if row["foreclosures"]:
        notes.append(f"{row['foreclosures']} open are mortgage foreclosures: "
                     "normally collected from that property only")  # fmt: skip
    if row["amounts_differ"]:
        notes.append("some cases print amounts far apart: read those dockets")
    if row["held_with_others"] * 2 > row["judgments"]:
        notes.append("most of these name another creditor too: the same dollars are on both lines")
    if len({f for f in map(_form, names) if f}) > 1:
        notes.append("printed with different entity forms: may be more than one company")
    return "; ".join(notes)


def add_registry(
    con: duckdb.DuckDBPyConnection, read: Read, county: County, rows: list[dict[str, Any]]
) -> None:
    """Add the state registry's record and where it takes papers to each bank and business row,
    by exact name. A name several live companies share is reported, not picked."""
    wanted = {_flat(r["creditor_key"]): r for r in rows
              if r["creditor_key"] and r["kind"] in ("bank", "business", "can't tell")}  # fmt: skip
    for r in rows:
        r.update(registry="", registry_id="", registry_name="", registry_status="",
                 agent="", agent_is="", agent_address="", officer="")  # fmt: skip
    # Only registry names that start with the same letters are read: SPV I and S P V I both do.
    con.execute("CREATE OR REPLACE TEMP TABLE want (start VARCHAR)")
    starts = sorted({k[:_START] for k in wanted}) or [""]
    con.executemany("INSERT INTO want VALUES (?)", [(w,) for w in starts])
    cut: dict[str, list[str]] = defaultdict(list)  # start -> keys of names cut short
    for key, r in wanted.items():
        if county.cut_at and len(r["creditor"]) == county.cut_at:
            cut[key[:_START]].append(key)
    found: dict[str, list[tuple[Any, ...]]] = defaultdict(list)
    # A key shorter than that is followed by the registry's INC or LLC: compare its own length.
    same = " OR ".join(f"left(n, {k}) IN (FROM want)" for k in range(2, _START + 1))
    cur = con.execute(f"""
        SELECT sos_id, name, status FROM (
            SELECT DISTINCT sos_id, name, status, regexp_replace(regexp_replace(
                replace(upper(name), '&', 'AND'), '^\\s*THE ', ''), '[^A-Z0-9]', '', 'g') AS n
            FROM {read(county.registry, "business", ("sos_id", "name", "status"))})
        WHERE {same}
    """)  # noqa: S608  # fmt: skip
    while batch := cur.fetchmany(50_000):
        for sos_id, name, status in batch:
            full = _flat(creditor_key(name))
            if full in wanted:
                found[full].append((sos_id, name, status))
            for key in cut.get(full[:_START], ()):
                if full != key and _flat(clean(name)).startswith(
                    _flat(clean(wanted[key]["creditor"]))
                ):
                    found[key].append((sos_id, name, status))
    picked: dict[str, dict[str, Any]] = {}
    for key, hits in found.items():
        row, form = wanted[key], _form(wanted[key]["creditor"])
        if len(key) <= 5 and not form:
            row["registry"] = "name too short to match"  # TMCC, HSBC, a first name alone
            continue
        hits = [h for h in hits if not form or not _form(h[1]) or _form(h[1]) == form]
        # Words split differently (PENN POWER, PENNPOWER) are one name only under one form.
        hits = [
            h
            for h in hits
            if (form and _form(h[1]) == form)
            or key in cut.get(key[:_START], ())
            or creditor_key(h[1]) == row["creditor_key"]
        ]
        if not hits:
            continue
        live = [h for h in hits if str(h[2] or "").lower().startswith("active")] or hits
        if len(live) > 1:
            row["registry"] = f"{len(live)} companies have this name"
        elif live:
            sos_id, name, status = live[0]
            exact = "" if _form(name) == form else ", entity form not the same"
            row.update(registry="found" + exact, registry_id=sos_id, registry_name=name,
                       registry_status=status or "")  # fmt: skip
            if row["kind"] == "can't tell":
                row.update(kind="business", kind_why="registered business name")
            picked[sos_id] = row
    for r in wanted.values():
        r["registry"] = r["registry"] or "not found among active companies"
        # No company has the name, the court prints people without a comma, and a surname leads.
        if (
            r["kind"] == "can't tell"
            and not county.commas
            and (parts := _last_first(r["creditor"]))
            and parts[0] in _census("surnames.txt")
        ):
            r.update(kind="person", kind_why="a surname first, and no company has the name",
                     registry="")  # fmt: skip
        if not county.agents and r["registry_id"]:
            r["agent_is"] = "this state publishes no registered agent"
    _add_agents(con, read, county, picked)


def _add_agents(
    con: duckdb.DuckDBPyConnection, read: Read, county: County, picked: dict[str, dict[str, Any]]
) -> None:
    if not picked:
        return
    con.execute("CREATE OR REPLACE TEMP TABLE picked (sos_id VARCHAR)")
    con.executemany("INSERT INTO picked VALUES (?)", [(k,) for k in picked])
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE roles AS SELECT DISTINCT sos_id, party_id, role, title
        FROM {read(county.registry, "business_role", ("sos_id", "party_id", "role", "title"))}
        WHERE sos_id IN (SELECT sos_id FROM picked)""")  # noqa: S608
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE people AS SELECT DISTINCT party_id, raw_name, address_id
        FROM {read(county.registry, "party", ("party_id", "raw_name", "address_id"))}
        WHERE party_id IN (SELECT party_id FROM roles)""")  # noqa: S608
    cols = ("address_id", "line1", "line2", "city", "state", "zip5")
    places = con.execute(f"""
        SELECT r.sos_id, r.role, r.title, p.raw_name,
               concat_ws(', ', nullif(a.line1, ''), nullif(a.line2, ''), nullif(a.city, ''),
                         nullif(concat_ws(' ', a.state, a.zip5), ''))
        FROM roles r JOIN people p USING (party_id)
        LEFT JOIN (SELECT DISTINCT * FROM {read(county.registry, "address", cols)}
                   WHERE address_id IN (SELECT address_id FROM people)) a USING (address_id)
        ORDER BY r.sos_id, r.role = 'registered_agent' DESC, CASE
            WHEN regexp_matches(upper(r.title), 'CEO|CHIEF EXECUTIVE|OWNER') THEN 0
            WHEN regexp_matches(upper(r.title), 'PRESIDENT') AND upper(r.title) NOT LIKE '%VICE%'
                THEN 1
            WHEN upper(r.title) = 'GOVERNOR' THEN 2 ELSE 3 END, r.title, p.raw_name
    """).fetchall()  # noqa: S608  # fmt: skip
    for sos_id, role, title, name, address in places:
        row = picked[sos_id]
        if role == "registered_agent" or title == "DOS PROCESS":
            if re.search(r"\b(REVOKED|RESIGNED|NO AGENT)\b", (name or "").upper()):
                row["agent_is"] = row["agent_is"] or "its registered agent resigned"
            elif not row["agent"]:
                row.update(agent=name or "", agent_address=address or "",
                           agent_is="registered agent" if role == "registered_agent"
                           else "where the state sends court papers")  # fmt: skip
        elif not row["officer"]:
            row["officer"] = f"{name} ({(title or role).lower()})"


def who_to_call(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Businesses, smaller banks and people holding an open judgment with an amount: no government,
    none of the largest banks (they sell in bulk, not one county at a time)."""
    return [r for r in rows if r["open_on_record_total"] and r["kind"] != "government"
            and "largest banks" not in r["kind_why"]]  # fmt: skip


def combine(by_county: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """One line per company across the counties, so each is asked once. People are left out: the
    same name in two counties may be two people."""
    out: dict[str, dict[str, Any]] = {}
    contact = ("registry", "registry_name", "agent", "agent_is", "agent_address", "officer")
    for county, rows in by_county.items():
        for r in rows:
            if r["kind"] not in ("bank", "business"):
                continue
            row = out.setdefault(_flat(r["creditor_key"]) or r["creditor"], {
                "creditor": r["creditor"], "kind": r["kind"], "open_on_record": 0,
                "open_on_record_total": None, "open_against_companies": 0,
                "counties": ""})  # fmt: skip
            row["open_on_record"] += r["open_on_record"]
            row["open_against_companies"] += r["open_against_companies"]
            if r["open_on_record_total"] is not None:
                row["open_on_record_total"] = (row["open_on_record_total"] or 0) + r[
                    "open_on_record_total"
                ]
            state = county[-2:]
            row["counties"] += f"{'; ' if row['counties'] else ''}{county} {r['open_on_record']}"
            row.update({f"{state}_{c}": r[c] for c in contact})
    states = sorted({county[-2:] for county in by_county})
    for row in out.values():  # every row has every column
        for name in [f"{s}_{c}" for s in states for c in contact]:
            row[name] = row.pop(name, "")
    return sorted(out.values(), key=lambda r: (-r["open_on_record"], r["creditor"]))


def write(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["creditor"])
        w.writeheader()
        w.writerows({k: "" if v is None else v for k, v in r.items()} for r in rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--county", required=True, choices=["all", *sorted(COUNTIES)])
    ap.add_argument("--company-debtors", action="store_true",
                    help="count only judgments against a company")  # fmt: skip
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--remote", action="store_true",
                    help="read what the lake folder lacks from storage")  # fmt: skip
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    con, store = duckdb.connect(), None
    if args.remote:  # pragma: no cover - network
        from equity.lake_sync import Store

        store = Store()
    read, big = reader(con, args.lake, store), load_big()
    tail = "_companies" if args.company_debtors else ""
    calls: dict[str, list[dict[str, Any]]] = {}
    for name in sorted(COUNTIES) if args.county == "all" else [args.county]:
        county = COUNTIES[name]
        rows = portfolios(con, read, county, args.company_debtors, big)
        add_registry(con, read, county, rows)
        calls[name] = call = who_to_call(rows)
        write(rows, args.out / (name + tail) / "all_creditors.csv")
        write(call, args.out / (name + tail) / "who_to_call.csv")
        print(f"{name}: {len(rows):,} creditors, {sum(r['judgments'] for r in rows):,} "
              f"judgments; {len(call):,} to call, "
              f"{sum(r['open_on_record'] for r in call):,} open judgments")  # fmt: skip
    if args.county == "all":
        every = combine(calls)
        write(every, args.out / f"companies_to_call{tail}.csv")
        print(f"all: {len(every):,} companies")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
