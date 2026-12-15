"""Tarrant County (TX) Constable Precinct 3: real property sales under writs of execution.

The precinct's monthly sale pages (tarrantcountytx.gov, Constable 3, Delinquent Tax Sales,
Monthly Tax Sales Listings; one page per first-Tuesday sale) list the tax-suit accounts
for sale (already in tx.tarrant.tax_roll_delinquent) and, under "WRITS OF EXECUTION", each
property levied upon under a writ: cause number, plaintiff (the judgment creditor: HOAs,
lenders, contractors) vs. defendant (the owners), the property's street address, its legal
description and, once decided, the status (WITHDRAWN, SOLD...).

Cause numbers carry their court: '236-371424-25' is the 236th District Court (Tarrant
district clerk numbers start with the court), 'DC-26-07123' a Dallas County district court
cause. The listing prints no judgment or writ date, so the judgment is dated by the sale it
was listed for (it was entered before then; writ_sales docstring). Every defendant named
in the caption had the property levied upon as theirs, so the caption's defendant side is
the debtor (as printed: 'A and B' joint names are split by the matcher), at the property's
address.

robots.txt asks for a 30 s crawl delay (honored by the client); the listing index answers
403 at its directory URL but serves the same page as '.html'.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import canonical_json
from equity.adapters.writ_sales import (
    WritSale,
    notices_rows,
    parse_address,
    parse_date,
    scrub_notices,
)

COUNTY = "48439"
BASE = "https://www.tarrantcountytx.gov"
INDEX = (BASE + "/en/constables/constable-3/delinquent-tax-sales/"
         "monthly-tax-sales-listings.html")  # fmt: skip
_MONTH_LINK = re.compile(
    r'href="(/en/constables/constable-3/delinquent-tax-sales/monthly-tax-sales-listings/'
    r'([a-z]+-\d{1,2}--\d{4})\.html)"'
)
_SECTION = re.compile(r'<div class="text section">(.*?)</div>', re.S)
_P = re.compile(r"<p\b[^>]*>(.*?)</p>", re.S)
_TAG = re.compile(r"<[^>]+>")
# 'CAUSE  Plaintiff vs. Defendant'; the cause is one token with a digit and a hyphen.
_CAPTION = re.compile(
    r"^(?P<case>[A-Z0-9]+(?:-[A-Z0-9]+)+)\s+(?P<pl>.+?)\s+vs\.?\s+(?P<df>.+)$", re.IGNORECASE
)
_STATUS = re.compile(r"^(WITHDRAWN|SOLD|CANCELL?ED|POSTPONED|STRUCK OFF|NO SALE|RESET)\b",
                     re.IGNORECASE)  # fmt: skip


def text_lines(fragment: str) -> list[str]:
    """The non-blank paragraph texts of an HTML fragment."""
    out = []
    for p in _P.findall(fragment):
        line = " ".join(html.unescape(_TAG.sub(" ", p)).replace("\xa0", " ").split())
        if line:
            out.append(line)
    return out


def writ_blocks(page: str) -> list[list[str]]:
    """The paragraphs of each writ under the page's WRITS OF EXECUTION heading."""
    at = page.find("WRITS OF EXECUTION")
    if at < 0:
        return []
    end = page.find('class="modifiedDate"', at)
    body = page[at : end if end > 0 else len(page)]
    return [lines for lines in (text_lines(s) for s in _SECTION.findall(body)) if lines]


def sale_date_of(slug: str) -> date | None:
    """'december-1--2026' -> 2026-12-01; anything else -> None."""
    parts = re.split(r"-+", slug)
    return parse_date(f"{parts[0]} {parts[1]}, {parts[2]}") if len(parts) == 3 else None


def court_of(case: str) -> str:
    """The court a cause number names: Tarrant district ('236-371424-25'), justice
    ('JP01-10-JS00021659') and county-at-law ('2025-001854-3') courts, Dallas district
    courts ('DC-26-07123')."""
    if m := re.match(r"^(\d{2,3})-\d{5,7}-\d{2}$", case):
        return f"tx.tarrant.district.{int(m[1])}"
    if m := re.match(r"^JP(\d{1,2})-", case, re.IGNORECASE):
        return f"tx.tarrant.jp.{int(m[1])}"
    if m := re.match(r"^\d{4}-\d{6}-(\d)$", case):
        return f"tx.tarrant.ccl.{int(m[1])}"
    if re.match(r"^DC-\d{2}-\d+$", case, re.IGNORECASE):
        return "tx.dallas.district"
    return "tx.tarrant.unknown_court"


def caption(lines: list[str]) -> re.Match[str] | None:
    """The caption, which may wrap over several paragraphs: every line before the first
    status or PROPERTY ADDRESS line."""
    head: list[str] = []
    for ln in lines:
        if _STATUS.match(ln) or ln.upper().startswith("PROPERTY ADDRESS"):
            break
        head.append(ln)
    return _CAPTION.match(" ".join(head).strip(" ,"))


def parse_block(notice: Mapping[str, Any]) -> WritSale | None:
    lines: list[str] = list(notice.get("lines") or [])
    if not lines:
        return None
    m = caption(lines)
    if m is None:
        return None
    status = next((s[1].upper() for ln in lines[1:] if (s := _STATUS.match(ln))), None)
    addr_text = None
    for i, ln in enumerate(lines):
        if ln.upper().startswith("PROPERTY ADDRESS"):
            rest = ln.split(":", 1)[1].strip() if ":" in ln else ""
            addr_text = rest or (lines[i + 1] if i + 1 < len(lines) else None)
            addr_text = re.sub(r"^\(\d+\)\s*", "", addr_text or "")  # '(1) 3785 S Cooper St'
            break
    return WritSale(
        case_number=m["case"].upper(), court_id=court_of(m["case"].upper()),
        creditor=m["pl"].strip(" ,"), debtors=(m["df"].strip(" ,"),),
        status=(status or "LISTED").title(),
        sale_on=sale_date_of(str(notice.get("sale_date") or "")),
        address=parse_address(addr_text, "TX"),
    )  # fmt: skip


def names_of(notice: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    lines = list(notice.get("lines") or [])
    m = caption(lines)
    if m is None:
        return [], []
    sale = parse_block(notice)
    names = [m["pl"].strip(" ,"), m["df"].strip(" ,")]
    street = (sale.address or {}).get("line1") if sale else None
    addresses = []
    for ln in lines:
        numbered = re.match(r"^\(\d+\)\s*\d+\s+\S", ln) is not None  # (2) 3455 S Cooper St.
        if (
            ln.upper().startswith("PROPERTY ADDRESS")
            or numbered
            or (street and street in ln.upper())
        ):
            raw = ln.split(":", 1)[1] if ":" in ln else ln
            addresses.append(re.sub(r"^\(\d+\)\s*", "", raw.split(",")[0].strip()))
    return names, [a for a in addresses if a]


class TarrantConstable3Writs(Adapter):
    source_id: ClassVar[str] = "tx.tarrant.constable3_writ_sales"
    adapter_version: ClassVar[str] = "2"  # 2: judgment_obligor (equity.adapters.writ_sales)
    access_method: ClassVar[str] = "html"

    def __init__(self, client: PoliteClient | None = None) -> None:
        # robots.txt Crawl-delay: 30, honored by the client on top of this spacing.
        self.client = client or PoliteClient(min_interval_s=30.0, timeout_s=120.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": INDEX,
            "terms_url": INDEX,
            "terms_summary": (
                "Tarrant County Constable Precinct 3 monthly sale listings, public web pages, "
                "no login, CAPTCHA or fee. The site says the information is provided as a "
                "public service and the official records should be consulted where legal "
                "reliance is required; no license or reuse terms. robots.txt allows the "
                "pages with Crawl-delay: 30 (honored)."
            ),
            "terms_checked_on": "2026-12-01",
            "robots_checked_on": "2026-12-01",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"page": "all"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """The index, then every monthly page it links (newest first); params: limit
        (fixtures) keeps the first N months that list writs."""
        resp = self.client.get(INDEX)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {INDEX}")
        page = resp.content.decode("utf-8", errors="replace")
        slugs = sorted({(sale_date_of(s) or date.min, path, s)
                        for path, s in _MONTH_LINK.findall(page)}, reverse=True)  # fmt: skip
        limit = int(request.params.get("limit", "0") or 0)
        notices: list[dict[str, Any]] = []
        months = 0
        for _, path, slug in slugs:
            r = self.client.get(BASE + path)
            if r.status != 200:
                continue
            blocks = writ_blocks(r.content.decode("utf-8", errors="replace"))
            notices += [{"url": BASE + path, "sale_date": slug, "lines": b} for b in blocks]
            months += 1 if blocks else 0
            if limit and months >= limit:
                break
        body = canonical_json({"index": INDEX, "notices": notices})
        return Fetched(self.source_id, INDEX, resp.retrieved_at, 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Party names and street lines pseudonymized; a caption that wraps over several
        paragraphs is first joined into one, so a name split across them is replaced."""
        data = json.loads(content)
        for n in data.get("notices") or []:
            lines = list(n.get("lines") or [])
            m = caption(lines)
            if m is not None:
                k = next((i for i, ln in enumerate(lines)
                          if _STATUS.match(ln) or ln.upper().startswith("PROPERTY ADDRESS")),
                         len(lines))  # fmt: skip
                n["lines"] = [m[0], *lines[k:]]
        return scrub_notices(canonical_json(data), names_of, ("lines",))

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        yield from notices_rows(fetched, COUNTY, "tx.tarrant.writ", parse_block)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            f = self.fetch(FetchRequest({"limit": "1"}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        n = len(json.loads(f.content)["notices"])
        return HealthReport(self.source_id, n > 0, now, f"{n} writs in the newest month")
