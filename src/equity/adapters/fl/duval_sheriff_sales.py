"""Duval County (FL): Jacksonville Sheriff's Office notices of sheriff's sale under a writ.

jaxsheriff.org/Notices/Public-Auctions.aspx lists the open notices; each notice is its own
page: "Pursuant to a writ of execution issued on <date> out of the <court>, Case No. <no>,
in the matter of <plaintiff>, Plaintiff vs. <defendants>, Defendant, I have this <date>
levied upon all the right, title and interest of the defendant, <debtor> on the following
described property: Address: <street ZIP>. Description: <legal>. RE #: <parcel>. On <date>
... the Sheriff will sell this property". A cancelled sale keeps its page with a
'Cancelled' banner. Vehicles and other personal property are sold the same way (no
address).

Only open notices are listed (old pages answer 404 once taken down), so the source is
snapshotted daily and the lake keeps every notice seen. See equity.adapters.writ_sales for
the rows.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import canonical_json
from equity.adapters.writ_sales import (
    DATE,
    WritSale,
    debtor_name,
    flat,
    florida_court,
    notices_rows,
    parse_address,
    parse_date,
    scrub_notices,
)

COUNTY = "12031"
BASE = "https://www.jaxsheriff.org"
INDEX = BASE + "/Notices/Public-Auctions.aspx"
_LINK = re.compile(r'href="(/Notices/Public-Auctions/[^"<>]+?\.aspx)"', re.IGNORECASE)
_TITLE = re.compile(r'class="NewsTitle introductory_message">(.*?)</div>', re.S)
_CONTENT = re.compile(r'class="NewsContent">(.*?)<div class="SocialMediaShare"', re.S)
_WRIT = re.compile(
    rf"writ of execution issued on (?P<writ>{DATE}),?\s+out of the (?P<court>.+?),\s*"
    rf"Case No\.?:?\s*(?P<case>[\w-]+),?\s+in the matter of (?P<pl>.+?),?\s+Plaintiffs?,?\s+"
    rf"(?:vs?\.?|versus)\s+(?P<df>.+?),?\s+Defendants?,?\s+I have(?: this| on)?\s+"
    rf"(?P<levy>{DATE}),?\s+levied upon all (?:of )?the right, title,? and interest of "
    rf"(?:the |said )*defendants?,?\s*(?P<debtor>.+?),?\s+(?:on|in|to) the following",
    re.IGNORECASE,
)
_ADDRESS = re.compile(r"\bAddress:\s*(?P<a>.+?)(?:\s+Description:|\s+RE\s*#|$)", re.IGNORECASE)
_PARCEL = re.compile(r"\bRE\s*#:?\s*(?P<re>\d{6}-\d{4})")
_SALE = re.compile(rf"\bOn (?P<sale>{DATE}),? at\b", re.IGNORECASE)


def notice_text(page: str) -> tuple[str, str]:
    """(title, body text with line breaks) of one notice page."""
    title = _TITLE.search(page)
    body = _CONTENT.search(page)

    def text(fragment: str) -> str:
        s = re.sub(r"<br\s*/?>|</p>|</h\d>|</div>", "\n", fragment, flags=re.IGNORECASE)
        s = html.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\xa0", " ")
        return "\n".join(" ".join(ln.split()) for ln in s.splitlines() if ln.strip())

    return (text(title[1]) if title else "", text(body[1]) if body else "")


def parse_notice(notice: Mapping[str, Any]) -> WritSale | None:
    text = flat(str(notice.get("text") or ""))
    m = _WRIT.search(text)
    if m is None:
        return None
    title = str(notice.get("title") or "")
    cancelled = re.search(r"cancel", f"{title} {text}", re.IGNORECASE) is not None
    addr = _ADDRESS.search(text)
    parcel = _PARCEL.search(text)
    sale = _SALE.search(text)
    debtor = debtor_name(m["debtor"])
    return WritSale(
        case_number=m["case"].upper(), court_id=florida_court(m["court"]),
        court_name=m["court"].strip(), creditor=m["pl"].strip(" ,"),
        debtors=(debtor,) if debtor else (),
        status="Cancelled" if cancelled else "Scheduled",
        writ_on=parse_date(m["writ"]), levy_on=parse_date(m["levy"]),
        sale_on=parse_date(sale["sale"]) if sale else parse_date(title),
        address=parse_address(addr["a"], "FL") if addr else None,
        extra={"parcel": parcel["re"]} if parcel else {},
    )  # fmt: skip


def names_of(notice: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    m = _WRIT.search(flat(str(notice.get("text") or "")))
    if m is None:
        return [], []
    addr = _ADDRESS.search(flat(str(notice.get("text") or "")))
    street = re.sub(r"\s+\d{5}(?:-\d{4})?\.?$", "", addr["a"].strip()) if addr else ""
    return [m["pl"], m["df"], debtor_name(m["debtor"]), m["debtor"]], [street]


class DuvalSheriffWritSales(Adapter):
    source_id: ClassVar[str] = "fl.duval.sheriff_writ_sales"
    adapter_version: ClassVar[str] = "2"  # 2: judgment_obligor (equity.adapters.writ_sales)
    access_method: ClassVar[str] = "html"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=120.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": INDEX,
            "terms_url": BASE + "/Special-Pages/disclaimer.aspx",
            "terms_summary": (
                "Jacksonville Sheriff's Office public auction notices (sheriff's sales under "
                "writs of execution), public web pages, no login, CAPTCHA or fee; the site's "
                "disclaimer and privacy policy states no license or reuse terms for notices. "
                "robots.txt disallows only a CMS dialog."
            ),
            "terms_checked_on": "2026-12-01",
            "robots_checked_on": "2026-12-01",
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"page": "current"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """The auction list, then each notice page it links (open notices only)."""
        resp = self.client.get(INDEX)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {INDEX}")
        links = sorted(set(_LINK.findall(resp.content.decode("utf-8", errors="replace"))))
        notices: list[dict[str, Any]] = []
        for path in links:
            r = self.client.get(BASE + path)
            if r.status != 200:
                continue
            title, text = notice_text(r.content.decode("utf-8", errors="replace"))
            notices.append({"url": BASE + path, "title": title, "text": text})
        body = canonical_json({"index": INDEX, "notices": notices})
        return Fetched(self.source_id, INDEX, resp.retrieved_at, 200, body, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        return scrub_notices(content, names_of, ("text",))

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        yield from notices_rows(fetched, COUNTY, "fl.duval.writ", parse_notice)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            f = self.fetch(FetchRequest({}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        n = len(json.loads(f.content)["notices"])
        # An empty list is normal between sales: reachable is healthy.
        return HealthReport(self.source_id, True, now, f"{n} open notices")
