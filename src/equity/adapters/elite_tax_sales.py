"""Pennsylvania tax sale results published by Elite Revenue Solutions, which runs the tax claim
bureaus of Luzerne, Lehigh and Schuylkill counties and ran the City of Scranton treasurer's sales.

Each sale's results are one PDF: sale number, municipality, parcel, owner, description, the upset
(or opening) price, which is the taxes and costs due, and what happened: a winning bid, no bid,
continued, or taken off the sale. Columns move from file to file, so a row is found by its parcel
number, its price is the first amount after it, and the cells between them go to the column whose
usual place in that file is nearest.

The files sit at fixed addresses, listed in SALES; a new sale is added there by hand. Results not
in the list: Lehigh judicial 2017-12-20, 2019-07-10 and 2025-10-01, Luzerne judicial 2017-04-27,
2017-08-10 and 2019-04-25 and upset 2019-04-25, and Schuylkill judicial 2026-06-18, which print no
upset price or wrap a row in ways this reader does not follow; and Luzerne upset 2024-04-25 and
Schuylkill judicial 2024-04-29, whose links no longer open.

An upset sale (72 P.S. 5860.601) or a treasurer's sale is for the tax debt itself; a judicial sale
(72 P.S. 5860.610) follows an upset sale with no buyer. One TAX_LIEN_STATE per parcel and sale.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from statistics import median

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import Text, pdf_engine
from equity.adapters.rows import canonical_json

ELITE = "https://www.eliterevenue.com/_files/ugd"
WIX = "https://docs.wixstatic.com/ugd"
FILES = "https://8d460c28-8665-4c7f-82ef-67e7c0ef3b0f.filesusr.com/ugd"
LEHIGH = "https://lehighcountytaxclaim.com/images"
LUZERNE = "https://luzernecountytaxclaim.com/wp-content/uploads"
SCHUYLKILL = "https://schuylkillcountytaxclaim.com/wp-content/uploads"

# county: {(kind, sale day): address}
# fmt: off
SALES: dict[str, dict[tuple[str, str], str]] = {
    "lehigh": {
        ("upset", "2017-09-20"): f"{WIX}/04c7b5_2321aff54c5c4000ad0d3dc1930bbb99.pdf",
        ("judicial", "2017-10-04"): f"{WIX}/04c7b5_1cf3187a63ac43e7bd604cc0299a8cc2.pdf",
        ("upset", "2018-09-19"): f"{WIX}/04c7b5_1123914bd99f41feb00dd4793f5575bd.pdf",
        ("judicial", "2018-12-05"): f"{WIX}/04c7b5_53ff8a08d1c1442bb91740974c24f495.pdf",
        ("upset", "2019-09-18"): f"{FILES}/04c7b5_7da55444ec6a4790b7ba9be1845b2d6f.pdf",
        ("judicial", "2019-12-04"): f"{FILES}/04c7b5_b6d34804325b4b00966f0bcb043f52c6.pdf",
        ("judicial", "2020-09-16"): f"{ELITE}/fdc4ea_454c7ec8130d4bd7ae55549c13830294.pdf",
        ("upset", "2020-09-16"): f"{ELITE}/fdc4ea_310f6f185b774295b7f39c269b220654.pdf",
        ("judicial", "2021-03-10"): f"{ELITE}/5a778e_97f47d1325284691b6233798efa5213a.pdf",
        ("upset", "2021-09-15"): f"{ELITE}/5a778e_a97bb1cd16564a5db4fc5455591c08c9.pdf",
        ("judicial", "2021-12-01"): f"{ELITE}/5a778e_f58524bc1a8442cdbd053f6aef39fca4.pdf",
        ("upset", "2022-09-14"): f"{ELITE}/5a778e_89cf46361396452ebc4230be763c59c0.pdf",
        ("judicial", "2022-12-07"): f"{ELITE}/5a778e_e882a30ad8e34a2f9c06272cf9bde2b5.pdf",
        ("upset", "2023-09-13"): f"{ELITE}/5a778e_2726ac8a912f412e8322cc5bdca51864.pdf",
        ("judicial", "2023-12-06"): f"{ELITE}/5a778e_ebf83a5ed3134721b5b16439ca0fdc60.pdf",
        ("upset", "2024-09-11"): f"{LEHIGH}/Lehigh_County_Upset_Sale_9-11-24_FINAL_RESULTS.pdf",
        ("judicial", "2024-12-06"): f"{LEHIGH}/2024_Judicial_Sale_12-6-24/"
            "Lehigh_County_Jud_Sale_12-6-24_Final.pdf",
        ("upset", "2025-09-10"): f"{LEHIGH}/2025_Upset_Sale/"
            "Upset_Sale_9-10-25_RESULTS_-_HallockTechnologies.pdf",
        ("upset", "2026-09-16"): f"{LEHIGH}/2026_Upset_Sale/"
            "Lehigh_County_Upset_Sale_9-16-26_Final_Results.pdf",
        ("judicial", "2026-10-21"): f"{LEHIGH}/Judicial_Sale_2026/"
            "Lehigh_Judicial_Sale_2026-10-21_Final_Results.pdf",
    },
    "luzerne": {
        ("upset", "2017-04-27"): f"{WIX}/04c7b5_51e12474fa0949b9a6cb97f0cb8c8e5c.pdf",
        ("upset", "2017-09-28"): f"{WIX}/04c7b5_40c1b5dc53ab4018b6053dc5895c494a.pdf",
        ("judicial", "2017-10-26"): f"{WIX}/04c7b5_0e15e1c3e83d4ac79381e51f25780a8a.pdf",
        ("upset", "2017-10-26"): f"{WIX}/04c7b5_f2e8fbf0bdcf40f4b638fa462f95ff3c.pdf",
        ("upset", "2018-04-26"): f"{WIX}/04c7b5_363479e22b8443f39167b85b8fee6b71.pdf",
        ("judicial", "2018-06-28"): f"{WIX}/04c7b5_74e929bd71154684bb1934349596c446.pdf",
        ("judicial", "2018-08-09"): f"{WIX}/04c7b5_7bb12a45bc0e4c98b39cf87c69730654.pdf",
        ("upset", "2018-09-27"): f"{WIX}/04c7b5_c231cee45616496baccdb3ffa9c72cdc.pdf",
        ("upset_judicial", "2018-10-25"): f"{WIX}/04c7b5_7ebe5445ec1e4d208ad0ad65be3db0a0.pdf",
        ("upset", "2019-09-26"): f"{FILES}/04c7b5_78480f51860244d8b4ed1cad164f116a.pdf",
        ("judicial", "2019-10-17"): f"{FILES}/04c7b5_93a80198c1984992b1a2e6b063170cf3.pdf",
        ("judicial", "2019-11-07"): f"{FILES}/04c7b5_b9e3fe7baf5c42e298bd074137dad949.pdf",
        ("upset", "2019-11-07"): f"{FILES}/04c7b5_463e3049d0cf41d884fa7360e25dca72.pdf",
        ("upset", "2020-09-24"): f"{ELITE}/fdc4ea_3ee6d442cdd5482f8c2cabd59f7e2688.pdf",
        ("upset_judicial", "2020-11-12"): f"{ELITE}/fdc4ea_e6c7c0e35b4e45c7a8d10c30192dc4bd.pdf",
        ("upset", "2021-04-29"): f"{ELITE}/5a778e_de36ac4ab52441aeb7272b8df49f2b25.pdf",
        ("judicial", "2021-08-12"): f"{ELITE}/5a778e_79792c7a65cb4991bf88e907b1a4ce36.pdf",
        ("upset", "2021-09-23"): f"{ELITE}/5a778e_e0b3e904daaa449e83f3f8eb52ae388f.pdf",
        ("judicial", "2021-11-04"): f"{ELITE}/5a778e_876b49db90044b5f9424afe8d69a4841.pdf",
        ("judicial", "2022-04-28"): f"{ELITE}/5a778e_2e94b2a161504a9c83161ea880cd02d4.pdf",
        ("upset", "2022-04-28"): f"{ELITE}/5a778e_68af196917f443afbe5902ee17982d19.pdf",
        ("judicial", "2022-08-11"): f"{ELITE}/5a778e_a528b3c4a3da4526aa16f827d3d93034.pdf",
        ("upset", "2022-09-22"): f"{ELITE}/5a778e_4277c42851df4b5a9d10de986d33e312.pdf",
        ("upset", "2023-04-27"): f"{ELITE}/5a778e_dfa0348b71a249838290bc077bf824e1.pdf",
        ("judicial", "2023-08-10"): f"{ELITE}/5a778e_300aa37a19124a4ebbe7afc6cfecc046.pdf",
        ("upset", "2023-09-21"): f"{ELITE}/5a778e_d4e038b5e05f46289cad8294757e325d.pdf",
        ("judicial", "2024-08-08"): f"{LUZERNE}/LCTC_JS-8-8-24/"
            "Luzerne-County-Judicial-Sale-8-8-24-Results-Final-w-Corrections.pdf",
        ("upset", "2025-04-24"): f"{LUZERNE}/2025/04/"
            "Luzerne-County-Upset-Sale-4-24-25-FINAL-RESULTS.pdf",
        ("judicial", "2025-08-07"): f"{LUZERNE}/2025/08/8-7-25-Judicial-Sale-List-w-results.pdf",
        ("upset", "2025-09-18"): f"{LUZERNE}/2025/09/Luzerne-Upset-Sale-9-18-25-Final-Results.pdf",
        ("upset", "2026-04-23"): f"{LUZERNE}/2026/05/4-23-26-Upset-Sale-Final-Results.pdf",
        ("judicial", "2026-08-06"): f"{LUZERNE}/2026/08/"
            "Luzerne-August-6-2026-Judicial-Sale-Final-Results.pdf",
        ("upset", "2026-09-24"): f"{LUZERNE}/2026/10/Luzerne-Upset-Sale-List-9-24-26.pdf",
    },
    "schuylkill": {
        ("judicial", "2022-08-22"): f"{ELITE}/5a778e_502923dbdeb748afb2b8effc7a1c303d.pdf",
        ("judicial", "2022-10-24"): f"{ELITE}/5a778e_2deded28a8524d9f97dac5b98d165baa.pdf",
        ("judicial", "2023-04-17"): f"{ELITE}/5a778e_4b56fdce34104d718e0da8753a018bbf.pdf",
        ("judicial", "2023-08-28"): f"{ELITE}/5a778e_e325b0dcb2034344b148e729fede8e01.pdf",
        ("judicial", "2023-12-11"): f"{ELITE}/5a778e_f4b1f0894b634d6caae7582b528629a1.pdf",
        ("judicial", "2024-08-26"): f"{ELITE}/71eec1_dfdadca232df4059a187f8a6102be7f2.pdf",
        ("judicial", "2024-12-12"): f"{ELITE}/71eec1_f915fda4f9b9413d838334f5b5d37629.pdf",
        ("judicial", "2025-04-15"): f"{SCHUYLKILL}/2025/04/"
            "Schuylkill-County-Judicial-Sale-4-15-25-RESULTS.pdf",
        ("upset", "2025-09-25"): f"{SCHUYLKILL}/2025/10/"
            "Schuylkill-Upset-Sale-9-25-25-List-w-Results.pdf",
        ("judicial", "2025-10-23"): f"{SCHUYLKILL}/2025/11/"
            "Schuylkill-10-23-25-Judicial-Sale-List-with-Results.pdf",
        ("upset", "2026-09-17"): f"{SCHUYLKILL}/2026/10/"
            "Schuylkill-County-Upset-Sale-List-92426-Final-Results-1.pdf",
        ("judicial", "2026-11-19"): "https://7f2107b4-5b53-4490-8a03-bfa6238a4f53.usrfiles.com/ugd/"
            "71eec1_a27c2cd6c5874849949f531d8e3cfa8b.pdf",
    },
    "scranton": {
        ("treasurer", "2017-06-05"): f"{WIX}/04c7b5_a9068793e5534b428b1ff20886614a2e.pdf",
        ("treasurer", "2018-06-04"): f"{WIX}/04c7b5_f39f972a225f4af38df962dee99c63ab.pdf",
        ("treasurer", "2019-06-03"): f"{FILES}/04c7b5_6434b822a5664bbab809a46a8c5a6f9f.pdf",
        ("treasurer", "2020-09-01"): f"{ELITE}/04c7b5_9e753dbe9d41422b882c8578c39be9e6.pdf",
    },
}
# fmt: on

_PIN = {
    "luzerne": re.compile(r"\d\d-[A-Z]\w*\s*-\s*\w{3}\s*-\s*\w{3}(?:\s*-\s*\w{3})?(?!\w)"),
    "lehigh": re.compile(r"\d\d-\d{12}-\d{1,7}(?!\d)"),
    "schuylkill": re.compile(r"\d\d-\d\d-\d{4}\.\d{3}|\d\d?-\d\d?-[\d.]+(?:\(\d+\))?"),
    "scranton": re.compile(r"\d{3}-\d{5}-\d{3}-\d{3}\d*(?:\s*/\s*\d+)?"),
}
_OLD_PIN = re.compile(r"(\d+)-(\d+)-(\d+)(?:[.(](\d*)\)?)?")

# What stands between the parcel number and the price, where it is not owner and address.
_AFTER = {
    ("lehigh", "2017-10-04"): "owner situs municipality",
    ("lehigh", "2024-12-06"): "situs municipality",
    ("luzerne", "2018-06-28"): "owner situs municipality",
    ("luzerne", "2018-08-09"): "owner situs municipality",
    ("schuylkill", "2023-12-11"): "owner situs municipality",
    ("schuylkill", "2024-08-26"): "owner situs municipality",
    ("schuylkill", "2024-12-12"): "municipality owner situs",
    ("schuylkill", "2025-10-23"): "municipality owner situs",
    ("luzerne", "2017-04-27"): "situs",
    ("luzerne", "2018-04-26"): "situs",
    ("scranton", "2017-06-05"): "situs",
    ("scranton", "2018-06-04"): "situs",
    ("scranton", "2019-06-03"): "situs",
}
# Files that print the price and the result on the line below the parcel.
_TWO_LINES = {("luzerne", "2017-04-27"), ("luzerne", "2018-04-26"), ("scranton", "2017-06-05")}
# Files that print the winning bid and the buyer's name in place of a result.
_BUYER = {("schuylkill", "2026-09-17"), ("schuylkill", "2026-11-19")}

_MONEY = r"[\d,]+\.\d\d"
_PRICE = re.compile(rf"\$|{_MONEY}")
_SALE_NO = re.compile(r"(?:\d{1,3} )?(?:(\d\d(?:\d\d)?-(?:tx-)?\d+)\b)?(.*)", re.I)
_BIDDER = re.compile(r"bid+er\s*[#$]?\s*\d+(?![\d,.]*\d)|[#(]\s*#?\s*\d+(?![\d,.]*\d)\)?")
_SPLIT = re.compile(r"(\d),\s+(\d{3})(?!\d)")  # '$16, 005.92'
_DEED = re.compile(r"\s*\d{5}-\d{6}$")  # the deed's book and page, after the address
_BID = re.compile(
    r"\$\s*([\d,]+(?:\.\d\d)?)|(?<![\d,.])(\d{1,3}(?:,\d{3})+(?:\.\d\d)?|\d{3,}(?:\.\d\d)?)"
)
KINDS = {
    "upset": "Upset tax sale",
    "judicial": "Judicial tax sale",
    "upset_judicial": "Upset or judicial tax sale",
    "treasurer": "City treasurer's tax sale",
}


class SiteChanged(RuntimeError):
    """A file no longer holds the table the adapter knows."""


def parcel_key(county: str, printed: str) -> str:
    """The number as the county's parcel layer writes it. Schuylkill's older lists drop the
    zeros: '2-15-96(1)' is 02-15-0096.001."""
    pin = re.sub(r"\s|/.*", "", printed)
    if county == "schuylkill" and (m := _OLD_PIN.fullmatch(pin)) is not None:
        return f"{m[1]:0>2}-{m[2]:0>2}-{m[3]:0>4}.{m[4] or '':0>3}"
    if county == "lehigh":
        head, _, tail = pin.rpartition("-")
        return f"{head}-{tail:0>7}"
    return pin


def outcome(printed: str, upset: str) -> tuple[str, str]:
    """(status, winning bid) of a printed result."""
    text = _SPLIT.sub(r"\1,\2", printed.lower())
    sold = re.search(r"(?<!not )\bsold\b(.*)", text) or re.search(r"^(.*) to bidder.*", text)
    sold = sold or re.search(r"^(\$[\d,.]+)(?: [\d &]+)?$", text)  # price, bidder, runner-up
    if "land bank" in text:
        return "taken by a land bank", ""
    if re.search(r"forf|failed|default|re-?expose|not paid|void", text):
        return "sale fell through", ""
    if re.search(r"^removed|rejected", text):
        return "removed", ""
    if sold:
        bid = _BID.search(_BIDDER.sub(" ", sold[1]))
        if bid is None:
            return "sold", upset if "min" in sold[1] else ""
        price = bid[1] or bid[2]
        # A bid far under the upset price is a misprint ('$2.500.00'), not a price.
        return "sold", price if _dollars(price) >= _dollars(upset) / 2 else ""
    if "no bid" in text:
        return "no bid", ""
    if re.search(r"contin|postpone", text):
        return "continued", ""
    if re.search(r"remov|paid|pulled|withdr|stay|agreement", text):
        return "removed", ""
    return "result not stated", ""


def _dollars(text: str) -> float:
    return float(text.replace(",", ""))


def _runs(line: Sequence[Text]) -> list[tuple[float, str]]:
    cells = [(t.x, " ".join(t.text.replace("\u2007", " ").split())) for t in line]
    return [(x, t) for x, t in cells if t]


def result_rows(pdf: bytes, county: str, kind: str, day: str) -> list[dict[str, str]]:
    after = _AFTER.get((county, day), "owner situs").split()
    before = "municipality" if "owner" in after else "owner"
    with pdf_engine("pdfminer"):
        lines = [_runs(line) for _, line in pdf_lines(pdf, advance=True)]
    found: list[tuple[str, str, list[tuple[float, str]], str]] = []
    for n, runs in enumerate(lines):
        at = next((i for i, (_, t) in enumerate(runs) if _PIN[county].search(t)), None)
        if at is None:
            continue
        x, text = runs[at]
        m = _PIN[county].search(text)
        assert m is not None
        rest = [(x + 0.1, text[m.end() :].strip(" /*")), *runs[at + 1 :]]
        if (county, day) in _TWO_LINES and n + 1 < len(lines):
            rest += lines[n + 1]
        rest = [(at_x, t) for at_x, t in rest if t]
        cut = next((i for i, (_, t) in enumerate(rest) if _PRICE.match(t)), None)
        if cut is not None:  # a row with no price was taken off before the list was printed
            lead = " ".join([*(t for _, t in runs[:at]), text[: m.start()]]).strip()
            tail = " ".join(t for _, t in rest[cut:])
            found.append((parcel_key(county, m[0]), lead, rest[:cut], tail))
    full = [cells for _, _, cells, _ in found if len(cells) == len(after)]
    usual = [median(cells[i][0] for cells in full) for i in range(len(after))] if full else []
    rows: list[dict[str, str]] = []
    for pin, lead, cells, tail in found:
        money = re.match(rf"\$?\s*({_MONEY})\d*(.*)", tail)
        if money is None:
            continue
        row = {"municipality": "", "owner": "", "situs": ""}
        for i, (x, text) in enumerate(cells):
            if len(cells) != len(after) and usual:
                i = min(range(len(after)), key=lambda j: abs(usual[j] - x))
            name = after[min(i, len(after) - 1)]
            row[name] = f"{row[name]} {text}".strip()
        number = _SALE_NO.match(lead)
        assert number is not None
        row[before] = number[2].strip(" *")
        row["situs"] = _DEED.sub("", row["situs"])
        printed = money[2].strip(" *")
        bought = re.match(rf"\$ ({_MONEY}) (.+)", printed) if (county, day) in _BUYER else None
        if bought is not None:
            status, bid = "sold", bought[1]
            buyer = re.sub(r" Upset Sale \d+$", "", bought[2])
            printed = ""  # it is the buyer's name, kept once, as buyer
        else:
            (status, bid), buyer = outcome(printed, money[1]), ""
        rows.append({
            "sale_key": f"{kind}-{day}-{pin}",
            "sale_no": number[1] or "",
            "sale_date": day,
            "parcel_id": pin,
            **row,
            "upset_price": money[1],
            "bid": bid,
            "buyer": buyer,
            "result_printed": printed,
            "result": f"{KINDS[kind]}, {status}",
        })  # fmt: skip
    if not rows:
        raise SiteChanged(f"{county} {day}: no rows read")
    return rows


def _config(county: str, sid: str, fips: str, creditor: str, page: str, robots: str) -> LienConfig:
    return LienConfig({
        "source_id": sid,
        "state": "PA",
        "county_fips": fips,
        "api": "csv",
        "url": page,
        "date_field": "sale_date",
        "single_partition": True,
        "uid": ["sale_key"],
        "doc_type": "TAX_LIEN_STATE",
        "doc_type_raw": {"field": "result"},
        "amount": "upset_price",
        "consideration": "bid",
        "parties": [
            {"role": "debtor", "name": "owner"},
            {"role": "creditor", "const": creditor, "person_names": False},
            {"role": "other", "name": "buyer"},
        ],
        "parcel": {"kind": "pin", "field": "parcel_id", "county_fips": fips}
        | ({"strip": "-"} if county == "luzerne" else {}),
        "property_address": {"line1": "situs", "state_const": "PA", "address_row": False},
        "tax_sale_events": [
            {"stage": "deed_sale", "date": "sale_date", "amount": "bid",
             "when": {"result": ".*, sold$"}},
            {"stage": "offered", "date": "sale_date", "amount": "upset_price",
             "when": {"result": ".*, no bid$"}},
        ],
        "terms": {
            "url": page,
            "summary": (
                "Tax sale results published by Elite Revenue Solutions, the tax claim agent, on "
                "its own sites and file hosts; public, no login, CAPTCHA or fee. The sites carry "
                "a copyright line and no terms of use, so no automated-access or copying clause "
                f"was found (read 2026-12-23). robots.txt: {robots}"
            ),
            "checked_on": "2026-12-23",
            "robots_checked_on": "2026-12-23",
            "cost_model": "free",
        },
    })  # fmt: skip


_ELITE_ROBOTS = (
    "www.eliterevenue.com allows every path; its file hosts (wixstatic.com, filesusr.com, "
    "usrfiles.com) answer 403, no rules"
)
CONFIGS = {
    "luzerne": _config(
        "luzerne", "pa.luzerne.tax_sale_results", "42079", "Luzerne County Tax Claim Bureau",
        "https://luzernecountytaxclaim.com/",
        f"luzernecountytaxclaim.com bars only /wp-admin/; {_ELITE_ROBOTS}.",
    ),
    "lehigh": _config(
        "lehigh", "pa.lehigh.tax_sale_results", "42077", "Lehigh County Tax Claim Bureau",
        "https://lehighcountytaxclaim.com/",
        f"lehighcountytaxclaim.com bars its system folders, not /images/; {_ELITE_ROBOTS}.",
    ),
    "schuylkill": _config(
        "schuylkill", "pa.schuylkill.tax_sale_results", "42107",
        "Schuylkill County Tax Claim Bureau", "https://schuylkillcountytaxclaim.com/",
        f"schuylkillcountytaxclaim.com bars only /wp-admin/; {_ELITE_ROBOTS}. The county's own "
        "website bars all robots and is not read.",
    ),
    "scranton": _config(
        "scranton", "pa.scranton.treasurer_sale_results", "42069", "City of Scranton Treasurer",
        "https://www.eliterevenue.com/", f"{_ELITE_ROBOTS}.",
    ),
}  # fmt: skip


class EliteTaxSaleResults(LienAdapter):
    """One county's sale results, one partition per sale."""

    county = ""

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client or PoliteClient(min_interval_s=3.0, timeout_s=120.0))

    def partitions(self) -> Iterator[dict[str, str]]:
        for kind, day in SALES[self.county]:
            yield {"kind": kind, "day": day}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: kind and day of one sale; limit (rows), for fixtures."""
        now = datetime.now(UTC)
        newest = next(reversed(SALES[self.county]))
        kind = str(request.params.get("kind") or newest[0])
        day = str(request.params.get("day") or newest[1])
        url = SALES[self.county][kind, day]
        r = self.client.get(url)
        if r.status != 200 or not r.content.startswith(b"%PDF"):
            raise SiteChanged(f"{url}: HTTP {r.status}, not a PDF")
        rows = result_rows(r.content, self.county, kind, day)
        limit = int(request.params.get("limit") or 0) or None
        body = canonical_json({"url": url, "rows": rows[:limit]})
        return Fetched(self.source_id, url, now, 200, body, "application/json")

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            self.fetch(FetchRequest({}))
        except (SiteChanged, OSError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"ok: {len(SALES[self.county])} sales")


def elite_tax_sale_adapters() -> list[type[EliteTaxSaleResults]]:
    return [
        type(
            f"{county.title()}TaxSaleResults",
            (EliteTaxSaleResults,),
            {
                "county": county,
                "source_id": str(config["source_id"]),
                "config": config,
                "pii_fields": config.pii_fields,
            },
        )
        for county, config in CONFIGS.items()
    ]
