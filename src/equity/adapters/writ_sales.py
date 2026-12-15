"""Sheriff and constable sales under a writ of execution or an order of sale: shared parsing
and rows for the notice adapters (fl.duval, fl.palm_beach, tx.tarrant, tx.fort_bend).

A writ of execution (or, in Texas, an order of sale) issues only on a final money judgment,
so each notice names a court money judgment that its creditor is already enforcing: the
court, the case number, the plaintiff (the judgment creditor), the defendants and the
defendant whose property was levied upon (the debtor), the property (often real estate,
with its street address), and the writ, levy, judgment and sale dates the notice prints.

Each notice becomes, under one source record (provenance: the notice's own URL):
  court_case   one per case number (case_uid '<prefix>:<CASE>'), status = the sale status
  party        the creditor (plaintiff) and each levied debtor; the debtor carries the
               levied property's address when the notice prints one (it is the debtor's
               property, so the matcher's situs-address rules can reach it)
  case_party   roles 'creditor' and 'debtor' (other defendants are not named debtors: the
               notice does not say the judgment runs against them)
  judgment     one per case (judgment_uid '<case_uid>:judgment'), type 'money', with the
               amount when the notice states it. entered_on is the judgment date when the
               notice prints it, else the writ's issue date, else the levy date, else the
               sale date: the judgment was entered on or before each of these.
  judgment_obligor each levied debtor (role principal, liability unknown: notices print
               neither a capacity nor a share); the other defendants are not named debtors
  judgment_event 'execution_issued' on the writ's issue date (or the levy date).

Parsing is regular expressions over the notice text; a notice whose case number, creditor
or debtor cannot be read yields nothing (counted by the caller as unparsed).
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from equity.adapters.base import Fetched, NormalizedRow
from equity.adapters.obligors import obligor_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

MONTHS = {m: i for i, m in enumerate(
    ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER",
     "OCTOBER", "NOVEMBER", "DECEMBER"], start=1)}  # fmt: skip
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
MONTHS["SEPT"] = 9
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
_ORD = r"(?:st|nd|rd|th)?"
# A date as notices print it, with no groups, so it can sit inside larger patterns:
# 'the 24th day of January, 2025', '26 day of OCTOBER, 2026', 'November 3rd 2026',
# 'August 5, 2025', 'January 05, 2027', '12/08/2026'.
DATE = (rf"(?:(?:the\s+)?\d{{1,2}}{_ORD}\s+day\s+of\s+{_MONTH},?\s*(?:A\.D\.,?\s*)?\d{{4}}"
        rf"|{_MONTH}\s+\d{{1,2}}{_ORD},?\s*\d{{4}}|\d{{1,2}}/\d{{1,2}}/\d{{4}})")  # fmt: skip
_DAY_OF = re.compile(
    rf"(\d{{1,2}}){_ORD}\s+day\s+of\s+([A-Za-z]+)\.?,?\s*(?:A\.D\.,?\s*)?(\d{{4}})", re.IGNORECASE
)
_MDY = re.compile(rf"([A-Za-z]+)\.?\s+(\d{{1,2}}){_ORD},?\s*(\d{{4}})", re.IGNORECASE)
_NUMERIC = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_MONEY = re.compile(r"\$?\s?(\d{1,3}(?:,\d{3})*(?:\.\d{2})|\d+\.\d{2})")
# Lines a word processor sets apart: the raised ordinal of '26TH', alone on its line.
_ORDINAL_LINE = re.compile(r"^\s*(?:st|nd|rd|th)\s*$", re.IGNORECASE | re.MULTILINE)
STATES = {"TEXAS": "TX", "FLORIDA": "FL"}
_ADDRESS = re.compile(
    r"^(?P<line>.+?)(?:,\s*(?P<city>[A-Za-z .'-]+?))?,\s*(?P<state>[A-Za-z]{2}|Texas|TEXAS|"
    r"Florida|FLORIDA)\.?,?\s*(?P<zip>\d{5})(?:-\d{4})?\.?$"
)
_ZIP_ONLY = re.compile(r"^(?P<line>.+?)\s*,?\s+(?P<zip>\d{5})(?:-\d{4})?\.?$")
# The state follows a comma ('..., Fort Worth, Texas 76119'): '12 OAK ST 32254' has none.
# What follows a debtor's name and is not part of it.
_NAME_TAIL = re.compile(
    r"(?:,?\s*(?:the\s+within\s+named\s+defendants?|jointly\s+and\s+severally|"
    r"an\s+individual|individually|et\s+al\.?|defendants?)\s*)+$",
    re.IGNORECASE,
)


def _month(word: str) -> int | None:
    w = word.upper().rstrip(".")
    return MONTHS.get(w) or (MONTHS.get(w[:3]) if w[:3] in MONTHS and len(w) >= 3 else None)


def parse_date(text: str | None) -> date | None:
    """The date in a snippet matched by DATE; None when there is none or it is not a real
    calendar date."""
    s = " ".join((text or "").split())
    found: tuple[int, int, int] | None = None
    if (m := _DAY_OF.search(s)) is not None and (mo := _month(m[2])) is not None:
        found = (int(m[3]), mo, int(m[1]))
    elif (m := _NUMERIC.search(s)) is not None:
        found = (int(m[3]), int(m[1]), int(m[2]))
    else:
        for m in _MDY.finditer(s):
            if (mo := _month(m[1])) is not None:
                found = (int(m[3]), mo, int(m[2]))
                break
    if found is None:
        return None
    try:
        return date(*found)
    except ValueError:
        return None


def money(text: str | None) -> Decimal | None:
    m = _MONEY.search(text or "")
    if m is None:
        return None
    try:
        value = Decimal(m[1].replace(",", ""))
    except InvalidOperation:
        return None
    return value if value > 0 else None


def flat(text: str) -> str:
    """Notice text as one line: raised ordinals set on their own line dropped, whitespace
    collapsed, no space before a comma."""
    text = _ORDINAL_LINE.sub(" ", html.unescape(text))
    quotes: dict[str, str | int | None] = {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
    }
    text = text.translate(str.maketrans(quotes))
    return re.sub(r"\s+([,.;:])", r"\1", " ".join(text.split()))


def case_norm(raw: str) -> str:
    return re.sub(r"\s+", "", raw.upper()).strip(".,;:")


def debtor_name(raw: str) -> str:
    """'DAVID C. ALLEN JR' / 'CARLOS CHAVEZ AND ANA MARQUEZ, JOINTLY AND SEVERALLY' ->
    the name as printed, without the trailing role words."""
    name = _NAME_TAIL.sub("", " ".join(raw.split()).strip(" ,;:"))
    return name.strip(" ,;:")


def parse_address(text: str | None, default_state: str) -> dict[str, Any] | None:
    """'2937 Pima Lane, Fort Worth, Texas 76119', '11627 SLICK ROCK DR, RICHMOND, TX 77406',
    '300 NW 16TH COURT BOYNTON BEACH, FL 33435' (city left in the street line: it cannot be
    told from the street), '2935 8th ST W 32254' (street and ZIP only)."""
    s = " ".join((text or "").split()).strip(" .,")
    if not s:
        return None
    m = _ADDRESS.match(s)
    if m is not None:
        state = m["state"].upper()
        return normalized_address(m["line"].strip(" ,"), m["city"],
                                  STATES.get(state, state), m["zip"])  # fmt: skip
    z = _ZIP_ONLY.match(s)
    if z is not None:
        return normalized_address(z["line"].strip(" ,"), None, default_state, z["zip"])
    return None


def florida_court(name: str) -> str:
    """'Circuit Court of Duval County, Florida' -> 'fl.duval.circuit'; 'County Court in and
    for PALM BEACH County' -> 'fl.palm_beach.county'."""
    m = re.search(r"(Circuit|County) Court (?:of|in and for) ([A-Za-z.\- ]+?)\s*County", name,
                  re.IGNORECASE)  # fmt: skip
    if m is None:
        return "fl.unknown_court"
    county = "_".join(m[2].lower().replace(".", "").split())
    return f"fl.{county}.{m[1].lower()}"


@dataclass(frozen=True)
class WritSale:
    """One notice, read."""

    case_number: str
    court_id: str
    creditor: str
    debtors: tuple[str, ...]
    case_type: str = "Writ of execution"
    court_name: str | None = None
    status: str | None = None
    judgment_on: date | None = None
    writ_on: date | None = None
    levy_on: date | None = None
    sale_on: date | None = None
    principal: Decimal | None = None
    costs: Decimal | None = None
    rate: Decimal | None = None
    address: Mapping[str, Any] | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)

    @property
    def entered_on(self) -> date | None:
        return self.judgment_on or self.writ_on or self.levy_on or self.sale_on


def sale_rows(fetched: Fetched, county: str, case_prefix: str, sale: WritSale, uri: str,
              raw: Any, today: date) -> Iterator[NormalizedRow]:  # fmt: skip
    """The court rows of one notice (see the module docstring). Nothing when the notice has
    no usable judgment date."""
    entered = sale.entered_on
    if entered is None or entered > max(today, sale.sale_on or today):
        return
    norm = case_norm(sale.case_number)
    uid = f"{case_prefix}:{norm}"
    key = f"{norm}|{uri}"
    ctx = RecordContext(fetched, county, key, "writ_sale_notice", raw)
    yield ctx.source_record()
    yield ctx.fact(
        "court_case", case_uid=uid, court_id=sale.court_id,
        case_number_raw=sale.case_number, case_number_norm=norm, case_type=sale.case_type,
        nature_of_suit=sale.court_name, filed_on=None, closed_on=None, status=sale.status,
    )  # fmt: skip
    parties: list[tuple[str, str, Mapping[str, Any] | None]] = [("creditor", sale.creditor, None)]
    parties += [("debtor", d, sale.address) for d in sale.debtors]
    seen: set[tuple[str, str]] = set()
    debtors: list[str] = []
    for role, name, addr in parties:
        k = (role, clean(name))
        if not k[1] or k in seen:
            continue
        seen.add(k)
        if role == "debtor":
            debtors.append(stable_id(fetched.source_id, uid, role, k[1]))
        if addr is not None:
            yield NormalizedRow("address", dict(addr))
        nc = classify(name)
        party_id = stable_id(fetched.source_id, uid, role, clean(name))
        yield ctx.fact(
            "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=None if addr is None else addr["address_id"],
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
    judgment_uid = f"{uid}:judgment"
    yield ctx.fact(
        "judgment", judgment_uid=judgment_uid, case_uid=uid, entered_on=entered,
        principal=sale.principal, interest=None, costs=sale.costs, rate=sale.rate,
        judgment_type="money", lien_instrument_uid=None,
    )  # fmt: skip
    yield from obligor_rows(ctx, judgment_uid, debtors)
    issued = sale.writ_on or sale.levy_on
    if issued is not None and issued <= today:
        yield ctx.fact("judgment_event", judgment_uid=judgment_uid, event="execution_issued",
                       event_date=issued, amount=None)  # fmt: skip


def notices_rows(
    fetched: Fetched, county: str, case_prefix: str,
    parse: Callable[[Mapping[str, Any]], WritSale | None],
) -> Iterator[NormalizedRow]:  # fmt: skip
    """Rows of every notice in a fetched {"notices": [...]} body, each notice read by
    `parse`; one notice per (case, URL)."""
    today = fetched.retrieved_at.date()
    seen: set[tuple[str, str]] = set()
    for notice in sorted(json.loads(fetched.content).get("notices") or [], key=canonical_json):
        sale = parse(notice)
        if sale is None:
            continue
        k = (case_norm(sale.case_number), str(notice.get("url", "")))
        if k in seen:
            continue
        seen.add(k)
        yield from sale_rows(fetched, county, case_prefix, sale, str(notice.get("url", "")),
                             notice, today)  # fmt: skip


# -- fixtures -----------------------------------------------------------------------------
def pseudonymize(text: str, names: list[str], addresses: list[str]) -> str:
    """Every occurrence of each name (and street line) replaced by its pseudonym, longest
    first so a name inside a longer caption is replaced with the caption. Matching ignores
    case, line breaks and the punctuation between words ('Association, INC.' is also
    'Association INC')."""
    from equity.adapters.record import pseudonym  # the recorder imports the registry

    subs = [(n, pseudonym("name", " ".join(n.upper().split()))) for n in names if n.strip()]
    subs += [(a, pseudonym("ADDRESS", " ".join(a.upper().split()))) for a in addresses
             if a.strip()]  # fmt: skip
    for old, new in sorted(set(subs), key=lambda s: -len(s[0])):
        words = [re.escape(w) for w in re.findall(r"[A-Za-z0-9&'/#-]+", old)]
        if not words:
            continue
        pattern = r"(?<![A-Za-z0-9])" + r"[\s,.;]*".join(words) + r"(?![A-Za-z0-9])"
        text = re.sub(pattern, new, text, flags=re.IGNORECASE)
    return text


def scrub_notices(content: bytes, names_of: Callable[[Mapping[str, Any]], tuple[list[str],
                  list[str]]], text_keys: tuple[str, ...]) -> bytes:  # fmt: skip
    """A fetched {"notices": [...]} body with every party name and street line the parser
    finds replaced by pseudonyms in each of `text_keys`."""
    data = json.loads(content)
    for notice in data.get("notices") or []:
        names, addresses = names_of(notice)
        for k in text_keys:
            if isinstance(notice.get(k), str):
                notice[k] = pseudonymize(notice[k], names, addresses)
            elif isinstance(notice.get(k), list):
                notice[k] = [pseudonymize(x, names, addresses) for x in notice[k]]
    return canonical_json(data)
