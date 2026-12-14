"""New Jersey SR-1A sales files: every deed the county boards of taxation recorded a Realty
Transfer Fee (SR-1A) statement for, statewide, one fixed-width file per year (2020 on) plus a
year-to-date file, from the Division of Taxation's Local Property Tax statistics page.

Each statement becomes one DEED instrument with the reported sales price (consideration), the
deed book and page, the deed date (executed_on) and the recording date, and an
instrument_parcel link to its main lot and up to five additional lots. Lots are keyed as
nj.statewide.parcels keys them: '<county FIPS>-<PAMS_PIN>', PAMS_PIN
'<municipality>_<block>[.<suffix>]_<lot>[.<suffix>][_<qualifier>]' (block and lot without
leading zeros), checked against the NJOGIS layer on 2026-12-13 for seven sample statements
(plain lots, block and lot suffixes, condominium qualifiers).

The grantor and grantee name and address fields are in the layout but blank in every row of
the published files (Daniel's Law redaction), so no parties are loaded; a name would need an
OPRA request. The layout has no deed type: every statement is a DEED (doc_type_raw gives the
non-usable sale code SR-NU-CODE when there is one).

Source: https://www.nj.gov/treasury/taxation/lpt/statdata.shtml (zips under statdata/; layout
https://www.nj.gov/treasury/taxation/pdf/lpt/SR1Afilelayout.pdf). Free, no login. The NJ
Legal Statement: "anyone may view, copy or distribute State information found here without
obligation to the State, unless otherwise stated". www.nj.gov robots.txt (read 2026-12-13)
disallows /treasury/treasdocuments/, not /treasury/taxation/.
"""

from __future__ import annotations

import json
import re
import urllib.parse
import zipfile
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_zip import DownloadClient, file_time, locate_zip, member_lines
from equity.adapters.rows import RecordContext, canonical_json
from equity.schema.ids import stable_id

PAGE = "https://www.nj.gov/treasury/taxation/lpt/statdata.shtml"
CHECKED_ON = "2026-12-13"
# Partition -> the link on PAGE. Year files from 2020; 'YTD' is the year-to-date file
# (YTDSR1A<tax year>.zip).
FILES = {**{f"Sales{y}": rf"Sales{y}\.zip$" for y in range(2020, 2027)},
         "YTD": r"YTDSR1A\d{4}\.zip$"}  # fmt: skip
COUNTIES = tuple(f"{n:02d}" for n in range(1, 22))  # NJ county codes, 01 Atlantic .. 21 Warren
# (name, start, end): 1-based inclusive columns from the SR-1A extract layout.
LAYOUT = (
    ("county", 1, 2), ("district", 3, 4), ("nu_code", 35, 37), ("reported_price", 38, 46),
    ("verified_price", 47, 55), ("serial", 99, 105),
    ("deed_book", 329, 333), ("deed_page", 334, 338), ("deed_date", 339, 344),
    ("recorded", 345, 350), ("block", 351, 355), ("block_suffix", 356, 359),
    ("lot", 360, 364), ("lot_suffix", 365, 368), ("qualifier", 620, 624),
    ("property_class", 627, 629),
    *((f"addl_block_{i}", 370 + 50 * (i - 1), 378 + 50 * (i - 1)) for i in range(1, 6)),
    *((f"addl_lot_{i}", 379 + 50 * (i - 1), 387 + 50 * (i - 1)) for i in range(1, 6)),
    *((f"addl_qual_{i}", 388 + 50 * (i - 1), 392 + 50 * (i - 1)) for i in range(1, 6)),
)  # fmt: skip


def fields(line: str) -> dict[str, str]:
    return {name: line[a - 1 : b].strip() for name, a, b in LAYOUT}


def fips(county: str) -> str:
    """NJ county code '01'..'21' (alphabetical) -> FIPS '34001'..'34041'."""
    return f"34{2 * int(county) - 1:03d}"


def _part(number: str, suffix: str) -> str | None:
    """'00096', '02' -> '96.02'; '00001', '' -> '1'; blank -> None."""
    n = number.strip().lstrip("0") or ("0" if number.strip() else "")
    if not n:
        return None
    s = suffix.strip()
    return f"{n}.{s}" if s else n


def pams_pin(mun: str, block: str, block_suffix: str, lot: str, lot_suffix: str,
             qualifier: str) -> str | None:  # fmt: skip
    b, lt = _part(block, block_suffix), _part(lot, lot_suffix)
    if b is None or lt is None:
        return None
    q = qualifier.strip()
    return f"{mun}_{b}_{lt}" + (f"_{q}" if q else "")


def lots(r: Mapping[str, str]) -> list[str]:
    """parcel_uids of the statement's main lot and its additional lots (block X(9) and lot
    X(9) are a 5-character number and a 4-character suffix, as on the main lot)."""
    mun = r["county"] + r["district"]
    out = [pams_pin(mun, r["block"], r["block_suffix"], r["lot"], r["lot_suffix"],
                    r["qualifier"])]  # fmt: skip
    for i in range(1, 6):
        blk, lot = r.get(f"addl_block_{i}", ""), r.get(f"addl_lot_{i}", "")
        if blk.strip() and lot.strip():
            out.append(pams_pin(mun, blk[:5], blk[5:], lot[:5], lot[5:],
                                r.get(f"addl_qual_{i}", "")))  # fmt: skip
    return sorted({f"{fips(r['county'])}-{p}" for p in out if p})


def yymmdd(value: str, today: date) -> date | None:
    """'260819' -> 2026-08-19 (a two-digit year past this year's is the 1900s); blank,
    zeros, impossible or future dates -> None."""
    s = value.strip()
    if not re.fullmatch(r"\d{6}", s) or s == "000000":
        return None
    yy = int(s[:2])
    year = 2000 + yy if 2000 + yy <= today.year else 1900 + yy
    try:
        d = date(year, int(s[2:4]), int(s[4:6]))
    except ValueError:
        return None
    return d if d <= today else None


def price(value: str) -> str | None:
    """Whole dollars in the file ('000135000') -> '135000.00'; zero or blank -> None."""
    s = value.strip()
    return f"{int(s)}.00" if s.isdigit() and int(s) > 0 else None


class NewJerseySR1A(Adapter):
    source_id: ClassVar[str] = "nj.treasury.sr1a_sales"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    # The name and address fields are blank in the published files and are not read; nor is
    # the property location (the parcel key is enough).
    pii_fields: ClassVar[tuple[str, ...]] = ()
    max_age_s: ClassVar[float] = 6 * 24 * 3600.0  # one build reads one download per file

    def __init__(self, client: DownloadClient | None = None) -> None:
        self.client = client or DownloadClient(min_interval_s=2.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": "NJ",
            "access_method": self.access_method,
            "base_url": PAGE,
            "terms_url": "https://www.nj.gov/nj/legal.shtml",
            "terms_summary": (
                "NJ Division of Taxation SR-1A sales files (statdata/Sales<year>.zip and the "
                "year-to-date YTDSR1A<year>.zip), free, no login. NJ Legal Statement: anyone "
                "may view, copy or distribute State information found here without obligation "
                "to the State. Grantor and grantee fields are blank in the files (Daniel's "
                "Law). www.nj.gov robots.txt allows /treasury/taxation/."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for name in FILES:
            for county in COUNTIES:
                yield {"file": name, "county": county}

    def file_url(self, name: str) -> str:
        page = self.client.get(PAGE)
        if page.status != 200:
            raise RuntimeError(f"HTTP {page.status} from {PAGE}")
        text = page.content.decode("utf-8", errors="replace")
        for href in re.findall(r"""href\s*=\s*["']([^"']+)["']""", text):
            if re.search(FILES[name], str(href)):
                return str(urllib.parse.urljoin(PAGE, str(href)))
        raise RuntimeError(f"no {name} file linked on {PAGE}")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file (a FILES key), county ('01'..'21'); limit (fixtures: the first
        `limit` statements of the county); path (a hand-saved zip, read instead of
        downloading)."""
        p = request.params
        name, county = p.get("file", ""), p.get("county", "")
        if name not in FILES or county not in COUNTIES:
            raise ValueError(f"unknown partition {name!r}/{county!r}")
        limit = int(p["limit"]) if "limit" in p else None
        url = PAGE if p.get("path") else self.file_url(name)
        path, url, status = locate_zip(self.client, self.source_id, url, p, self.max_age_s)
        rows = []
        member = _member(path)
        for line in member_lines(path, member, encoding="latin-1"):
            if line[:2] != county or len(line.rstrip("\r\n")) < 600:
                continue
            rows.append(fields(line))
            if limit is not None and len(rows) >= limit:
                break
        body = {"url": url, "file": name, "county": county, "rows": rows}
        return Fetched(self.source_id, f"{url}#county={county}", file_time(path), status,
                       canonical_json(body), "application/json")  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        today = fetched.retrieved_at.astimezone(UTC).date()
        groups: dict[str, list[dict[str, str]]] = {}
        for r in data.get("rows") or []:
            key = sale_key(r)
            if key is not None and yymmdd(r.get("recorded", ""), today) is not None:
                groups.setdefault(key, []).append(r)
        for key in sorted(groups):
            group = sorted(groups[key], key=canonical_json)
            first = group[0]
            county = fips(first["county"])
            ctx = RecordContext(fetched, county, key, "sr1a_sale",
                                first if len(group) == 1 else {"rows": group})  # fmt: skip
            uid = stable_id(self.source_id, key)
            book, page = first["deed_book"].lstrip("0"), first["deed_page"].lstrip("0")
            has_book = bool(book and page)
            nu = first.get("nu_code") or ""
            yield ctx.source_record()
            yield ctx.fact(
                "instrument", instrument_uid=uid,
                instrument_number=None if has_book else key,
                book_type="DEED" if has_book else None, book=book if has_book else None,
                page=page if has_book else None,
                doc_type_raw="SR-1A sale" + (f" NU {nu}" if nu else ""), doc_type="DEED",
                recorded_on=min(d for d in (yymmdd(r["recorded"], today) for r in group) if d),
                recorded_seq=None, executed_on=yymmdd(first.get("deed_date", ""), today),
                consideration=price(first.get("reported_price", "")), principal_amount=None,
                max_secured_amount=None, maturity_date=None,
                amount_source="index" if price(first.get("reported_price", "")) else None,
                legal_desc_raw=None,
            )  # fmt: skip
            for parcel_uid in sorted({u for r in group for u in lots(r)}):
                yield ctx.fact(
                    "instrument_parcel",
                    instrument_uid=uid,
                    parcel_uid=parcel_uid,
                    method="index_parcel_id",
                    evidence={
                        "source_fields": [
                            "COUNTY-CODE",
                            "DISTRICT-CODE",
                            "BLOCK",
                            "LOT",
                            "QUALIFICATION",
                        ]
                    },
                )

    def health(self) -> HealthReport:
        """The statistics page links the year-to-date file."""
        now = datetime.now(UTC)
        try:
            self.file_url("YTD")
        except (OSError, RuntimeError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        return HealthReport(self.source_id, True, now, "YTD file listed")


def sale_key(r: Mapping[str, str]) -> str | None:
    """One recorded deed: municipality, deed book and page; a statement with no book and page
    stands alone by its serial number."""
    mun = r.get("county", "") + r.get("district", "")
    if len(mun) != 4 or not mun.isdigit():
        return None
    book, page = r.get("deed_book", "").lstrip("0"), r.get("deed_page", "").lstrip("0")
    if book and page:
        return f"{mun}:{book}:{page}"
    serial = r.get("serial", "").lstrip("0")
    return f"{mun}:sr{serial}" if serial else None


def _member(path: Path) -> str:
    with zipfile.ZipFile(path) as zf:
        names = [i.filename for i in zf.infolist() if i.filename.lower().endswith(".txt")]
    if len(names) != 1:
        raise RuntimeError(f"{path}: expected one .txt member, found {names}")
    return str(names[0]).rsplit("/", 1)[-1]
