"""Fort Bend County (TX) Constables Precincts 1 and 3: notices of constable's sale.

Each precinct's "Property Sales" page (fortbendcountytx.gov) links one county-calendar
entry per sale, and each entry links the notice as a PDF. A notice says that by virtue of
an order of sale (or writ of execution) issued by the clerk of a court in a cause, in
which a judgment was rendered on a date in favor of the plaintiff for a sum, the constable
levied upon and will sell all the right, title and interest of the defendant in the
described real property. The two precincts word it differently; both are read:

  Pct. 3: "... ORDER OF SALE Issued by the Clerk of the 400TH JUDICIAL DISTRICT COURT Court
  of FORT BEND County, on the 26TH day of OCTOBER, 2026, in a certain cause number
  26-DCV-339504 wherein <plaintiff> plaintiff, and <defendant> defendant, in which cause a
  judgment was rendered on the 8TH day of JUNE, 2026, in favor of ... for the sum of $...;
  THE SUM OF $... AS ATTORNEY'S FEES ... AT THE RATE OF 7.5% ..."
  Pct. 1: "... Order of Sale issued by the clerk of the 434th Judicial District Court of
  Fort Bend County, Texas on November 3rd 2026, in cause numbered 25-DCV-337618 styled
  <plaintiff> vs. <defendant> in which a judgment was rendered on August 7th 2026, in favor
  of <plaintiff> for Six-Thousand... ($6,125.95)"

Precinct 2's notices are scanned images with no text layer (no OCR here), so Precinct 2 is
not read; PDFs of the other precincts that are scans are skipped the same way.

Money: principal is the first sum of the judgment; costs are the further sums of the same
judgment clause (attorney's fees, fines); rate is the post-judgment rate as a fraction.
These judgments are mostly owners' association assessment judgments foreclosed by order
of sale, and tax-suit judgments: court money judgments either way (writ_sales docstring).
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.pdf_table import flow_text
from equity.adapters.rows import canonical_json
from equity.adapters.writ_sales import (
    DATE,
    WritSale,
    debtor_name,
    flat,
    money,
    notices_rows,
    parse_address,
    parse_date,
    scrub_notices,
)

COUNTY = "48157"
BASE = "https://www.fortbendcountytx.gov"
PAGES = {
    "1": BASE + "/government/departments/constables/constable-precinct-1/property-sales",
    "3": BASE + "/government/departments/constables/constable-precinct-3/property-sales",
}
_ENTRY = re.compile(r'href="((?:https://www\.fortbendcountytx\.gov)?/your-county/county-calendar/'
                    r'[a-z0-9-]+)"')  # fmt: skip
_PDF = re.compile(r'href="((?:https://www\.fortbendcountytx\.gov)?/sites/default/files/[^"<>]+?'
                  r'\.pdf)"', re.IGNORECASE)  # fmt: skip
_TITLE = re.compile(r"<title>(.*?)</title>", re.S | re.IGNORECASE)
_KIND = re.compile(r"by virtue of an? (?:certain )?(?P<kind>ORDER OF SALE|WRIT OF EXECUTION|"
                   r"EXECUTION)", re.IGNORECASE)  # fmt: skip
_COURT = re.compile(r"(?:clerk|Clerk|CLERK) of the (?P<court>.+?COURT)\b", re.IGNORECASE)
_ISSUED = re.compile(rf"County(?:,\s*Texas)?,?\s+on (?P<d>{DATE})", re.IGNORECASE)
_CASE = re.compile(r"cause (?:number|numbered|no\.?)\s*(?P<case>\d{2}-\s?[A-Z]{2,4}-\s?\d{5,7}|"
                   r"[\dA-Z]+(?:-[\dA-Z]+)+)", re.IGNORECASE)  # fmt: skip
_WHEREIN = re.compile(r"wherein (?P<pl>.+?),?\s*plaintiffs?\s*,?\s*and (?P<df>.+?),?\s*"
                      r"defendants?\s*,", re.IGNORECASE)  # fmt: skip
_STYLED = re.compile(r"styled (?P<pl>.+?)\s+(?:vs?\.?|versus)\s+(?P<df>.+?),?\s+in which",
                     re.IGNORECASE)  # fmt: skip
_JUDGMENT = re.compile(rf"judgment was rendered on (?:the )?(?P<d>{DATE})", re.IGNORECASE)
_CLAUSE = re.compile(r"judgment was rendered on (?P<c>.+?)(?:I have levied|I levied|levied upon)",
                     re.IGNORECASE)  # fmt: skip
_AMOUNTS = re.compile(r"\(?\$\s?(\d{1,3}(?:,\d{3})*\.\d{2})|\((\d{1,3}(?:,\d{3})*\.\d{2})\)")
_RATE = re.compile(r"RATE OF (\d{1,2}(?:\.\d+)?)\s?%", re.IGNORECASE)
_LEVY = re.compile(rf"(?:Date of Levy|levied upon(?: the below listed property)? on)\s+"
                   rf"(?:the )?(?P<d>{DATE})", re.IGNORECASE)  # fmt: skip
_SALE = re.compile(rf"(?:Date of Sale|and will,? on)\s+(?:the )?(?P<d>{DATE})", re.IGNORECASE)
_DEBTOR = re.compile(
    r"right, title,? and interest of (?P<debtor>.+?),?\s+(?:in and to|to and in)\b", re.IGNORECASE
)
_KNOWN_AS = re.compile(r"(?:COMMONLY KNOWN AS|KNOWN AS|PROPERTY ADDRESS:?|STREET ADDRESS:?)\s*"
                       r"(?P<a>\d+[^()\"]+?\b\d{5})(?:-\d{4})?\b", re.IGNORECASE)  # fmt: skip


def links(page: str, pattern: re.Pattern[str]) -> list[str]:
    return sorted({u if u.startswith("http") else BASE + u for u in pattern.findall(page)})


def _amounts(clause: str) -> list[Decimal]:
    out = []
    for a, b in _AMOUNTS.findall(clause):
        v = money(a or b)
        if v is not None:
            out.append(v)
    return out


def court_of(name: str) -> str:
    """'400TH JUDICIAL DISTRICT COURT' -> 'tx.fort_bend.district.400'."""
    m = re.search(r"(\d{1,3})\s*(?:st|nd|rd|th)?\s+(?:JUDICIAL\s+)?DISTRICT", name, re.IGNORECASE)
    if m:
        return f"tx.fort_bend.district.{int(m[1])}"
    m = re.search(r"COUNTY COURT AT LAW\D*(\d+)", name, re.IGNORECASE)
    return f"tx.fort_bend.ccl.{int(m[1])}" if m else "tx.fort_bend.unknown_court"


def parse_notice(notice: Mapping[str, Any]) -> WritSale | None:
    text = flat(str(notice.get("text") or ""))
    case = _CASE.search(text)
    parties = _WHEREIN.search(text) or _STYLED.search(text)
    debtor = _DEBTOR.search(text)
    if case is None or parties is None:
        return None
    court = _COURT.search(text)
    kind = _KIND.search(text)
    clause = _CLAUSE.search(text)
    amounts = _amounts(clause["c"]) if clause else []
    rate = _RATE.search(clause["c"]) if clause else None
    name = debtor_name(debtor["debtor"] if debtor else parties["df"])
    addr = _KNOWN_AS.search(text)
    issued, judgment = _ISSUED.search(text), _JUDGMENT.search(text)
    levy, sale = _LEVY.search(text), _SALE.search(text)
    said = f"{notice.get('title') or ''} {notice.get('entry') or ''}"
    status = "Cancelled" if re.search(r"cancel", said, re.IGNORECASE) else "Scheduled"
    return WritSale(
        case_number=re.sub(r"\s+", "", case["case"].upper()),
        court_id=court_of(court["court"]) if court else "tx.fort_bend.unknown_court",
        court_name=" ".join(court["court"].split()) if court else None,
        case_type=kind["kind"].capitalize() if kind else "Order of sale",
        creditor=" ".join(parties["pl"].split()).strip(" ,"),
        debtors=(name,) if name else (), status=status,
        judgment_on=parse_date(judgment["d"]) if judgment else None,
        writ_on=parse_date(issued["d"]) if issued else None,
        levy_on=parse_date(levy["d"]) if levy else None,
        sale_on=parse_date(sale["d"]) if sale else None,
        principal=amounts[0] if amounts else None,
        costs=sum(amounts[1:], Decimal(0)) if len(amounts) > 1 else None,
        rate=(Decimal(rate[1]) / 100).quantize(Decimal("0.000001")) if rate else None,
        address=parse_address(addr["a"], "TX") if addr else None,
    )  # fmt: skip


def names_of(notice: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    text = flat(str(notice.get("text") or ""))
    names: list[str] = []
    for pattern in (_WHEREIN, _STYLED):
        names += [x for m in pattern.finditer(text) for x in (m["pl"], m["df"])]
    names += [x for m in _DEBTOR.finditer(text) for x in (m["debtor"], debtor_name(m["debtor"]))]
    # The caption block at the top of the Pct. 3 form: plaintiff line, VS., defendant line.
    cap = re.search(r"Docket No\.?\s*\S+\s+(?P<pl>.+?)\s+Plaintiff\s+VS\.?\s+(?P<df>.+?)\s+"
                    r"Defendant\b", text, re.IGNORECASE)  # fmt: skip
    names += [cap["pl"], cap["df"]] if cap else []
    streets = [m["a"].split(",")[0] for m in _KNOWN_AS.finditer(text)]
    return [n.strip(" ,.") for n in names if n.strip(" ,.")], streets


class FortBendConstableSales(Adapter):
    source_id: ClassVar[str] = "tx.fort_bend.constable_sales"
    adapter_version: ClassVar[str] = "2"  # 2: judgment_obligor (equity.adapters.writ_sales)
    access_method: ClassVar[str] = "html"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=3.0, timeout_s=120.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": PAGES["1"],
            "terms_url": BASE,
            "terms_summary": (
                "Fort Bend County Constables Precincts 1 and 3 property-sale pages and notice "
                "PDFs (fortbendcountytx.gov), public, no login, CAPTCHA or fee; no license or "
                "reuse terms stated. robots.txt disallows only /core/, /profiles/ and a few "
                "files. Text-layer PDFs only (no OCR)."
            ),
            "terms_checked_on": "2026-12-01",
            "robots_checked_on": "2026-12-01",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for precinct in sorted(PAGES):
            yield {"precinct": precinct}

    def fetch(self, request: FetchRequest) -> Fetched:
        """One precinct's property-sales page, each calendar entry it links, and each
        notice PDF those link (as text; '' for a scan). params: precinct (1 or 3); limit
        (fixtures) keeps the first N entries."""
        url = PAGES[request.params["precinct"]]
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {url}")
        page = resp.content.decode("utf-8", errors="replace")
        entries = [u for u in links(page, _ENTRY) if not u.endswith("/county-calendar")]
        limit = int(request.params.get("limit", "0") or 0)
        notices: list[dict[str, Any]] = []
        seen: set[str] = set()
        for entry in entries[:limit] if limit else entries:
            r = self.client.get(entry)
            if r.status != 200:
                continue
            body = r.content.decode("utf-8", errors="replace")
            title = _TITLE.search(body)
            for pdf in links(body, _PDF):
                if pdf in seen:
                    continue
                seen.add(pdf)
                p = self.client.get(pdf)
                text = flow_text(p.content, gap=1.5) if p.status == 200 else ""
                name = html.unescape(title[1]).strip() if title else ""
                notices.append({"url": pdf, "entry": entry, "text": text, "title": name})
        out = canonical_json({"index": url, "notices": notices})
        return Fetched(self.source_id, url, resp.retrieved_at, 200, out, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        data = json.loads(scrub_notices(content, names_of, ("text", "title")))
        from equity.adapters.record import pseudonym

        for n in data["notices"]:  # calendar titles and entry slugs can name the parties
            for k in ("title", "entry"):
                v = str(n.get(k, ""))
                if re.search(r"\bvs?\b\.?", v, re.IGNORECASE):
                    cancelled = " CANCELLED" if re.search("cancel", v, re.IGNORECASE) else ""
                    n[k] = pseudonym(k, v) + cancelled
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        yield from notices_rows(fetched, COUNTY, "tx.fort_bend.writ", parse_notice)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            f = self.fetch(FetchRequest({"precinct": "3", "limit": "2"}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        n = json.loads(f.content)["notices"]
        return HealthReport(self.source_id, True, now, f"{len(n)} notices (Pct. 3, 2 entries)")
