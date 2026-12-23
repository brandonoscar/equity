"""Fayette County (Uniontown) PA Recorder of Deeds weekly property transfers, 2023 on.

The Recorder publishes a report of each week's transfers (grantor, grantee, recorded date,
consideration, municipality) and an online archive of them "for public or newspaper use". The
archive page reads static JSON, with no login and no CAPTCHA:
    GET /weekly-property-transfers/                         the page, whose script holds the rows
                                                            the office corrected by hand
    GET /wp-content/uploads/fcrd-transfer-search-v1/manifest.json   the batches and their counts
    GET .../batch-<n>.json                                  `reports` and `rows`
Every batch must hold as many rows as the manifest says, or the read fails.

The page's own rules are followed (`released`): a week with entries still to be reviewed by staff
is withheld there, so its rows are not loaded; a week the office corrected is read from the
corrections, not from the first extraction; a week listed twice is read from the better report.

It is not every deed: no row is under $50, so transfers for a nominal price are left out, and no
instrument number, book and page or parcel id is printed. A row is one DEED with its price,
keyed by what it prints (a transfer printed twice in one report is two). The municipality is kept
in legal_desc_raw. Dates are loaded as printed: a few carry an earlier year than their report, and
those before the data window are dropped.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from typing import Any

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.http import PoliteClient
from equity.adapters.liens import LienAdapter, LienConfig, us_date
from equity.adapters.rows import canonical_json
from equity.schema.ids import stable_id

HOST = "https://fayettecorecorderpa.gov"
PAGE = f"{HOST}/weekly-property-transfers/"
INDEX = f"{HOST}/wp-content/uploads/fcrd-transfer-search-v1/"
MIN_INTERVAL_S = 2.0
FIRST_DAY = date(2016, 12, 11)

_BATCH = re.compile(r"batch-\d+\.json")
_CORRECTIONS = re.compile(r"const SOURCE_VERIFIED_OVERRIDES_\w+\s*=\s*(?=\{)")
# A report the page itself names as wrong unless its corrections are present.
_KNOWN_BAD = re.compile(r"Fayette_County_Property_Transfers_Nov_02-06_2026", re.I)


class SiteChanged(RuntimeError):
    """The site answered something other than the archive the adapter knows."""


def corrections(page: str) -> dict[str, dict[str, Any]]:
    """{report file: {year, week, rows: [[page, grantor, grantee, date, price, place]]}}: the
    office's corrected weeks, held in the page's script. None there: no corrections."""
    m = _CORRECTIONS.search(page)
    if m is None:
        return {}
    found: dict[str, dict[str, Any]] = json.JSONDecoder().raw_decode(page, m.end())[0]
    return found


def withheld(report: Mapping[str, Any]) -> bool:
    """The page's reviewReason: entries missing or uncertain, so no records are released."""
    good = int(report.get("verified_rows") or 0)
    return (
        good == 0
        or int(report.get("uncertain") or 0) > 0
        or good < int(report.get("date_amount_rows") or 0)
        or bool(_KNOWN_BAD.search(str(report["relative"])))
    )


def released(
    batches: list[dict[str, Any]], corrected: Mapping[str, Mapping[str, Any]]
) -> tuple[list[dict[str, str]], int]:
    """(the rows the page releases, reports withheld)."""
    best: dict[tuple[int, str], tuple[int, str, bool]] = {}
    for report in (r for b in batches for r in b["reports"]):
        path = str(report["relative"])
        if path in corrected:
            held, good, doubt = False, len(corrected[path]["rows"]), 0
        else:
            held = withheld(report)
            good, doubt = int(report["verified_rows"] or 0), int(report["uncertain"] or 0)
        period = (int(report["year"]), re.sub(r"[^A-Z0-9]+", "", str(report["label"]).upper()))
        quality = (0 if held else 100000) + good - doubt * 1000
        if period not in best or quality > best[period][0]:
            best[period] = (quality, path, held)
    allowed = {path for _, path, held in best.values() if not held}
    raw = [
        (str(r["f"]), r["w"], r["g"], r["r"], r["d"], r["c"], r["m"])
        for b in batches
        for r in b["rows"]
        if r["f"] in allowed and r["f"] not in corrected
    ]
    for path, fix in corrected.items():
        if path in allowed:
            raw += [(path, fix["week"], g, r, d, c, m) for _, g, r, d, c, m in fix["rows"]]
    out: dict[str, dict[str, str]] = {}
    seen: Counter[tuple[str, ...]] = Counter()
    for path, week, *cells in raw:
        grantor, grantee, day, price, place = (" ".join(str(c or "").split()) for c in cells)
        what = (day, grantor.upper(), grantee.upper(), price, place.upper())
        seen[path, *what] += 1
        # The nth printing in a report is the nth transfer; the same one in two reports is one.
        uid = stable_id("fayette-transfer", *what, str(seen[path, *what]))
        uid = f"{us_date(day) or 'undated'}-{uid[:16]}"
        out.setdefault(uid, {
            "transfer_uid": uid, "report_week": str(week), "printed_date": day,
            "recorded_date": us_date(day) or "", "grantor": grantor, "grantee": grantee,
            "consideration": price, "municipality": place,
        })  # fmt: skip
    return list(out.values()), sum(held for _, _, held in best.values())


CONFIG = LienConfig({
    "source_id": "pa.fayette.property_transfers",
    "state": "PA",
    "county_fips": "42051",
    "api": "csv",
    "url": PAGE,
    "date_field": "recorded_date",
    "single_partition": True,
    "uid": "transfer_uid",
    "doc_type": "DEED",
    "doc_type_raw": "Fayette County PA weekly property transfer",
    "consideration": "consideration",
    "parties": [
        {"role": "grantor", "name": "grantor", "split": " / "},
        {"role": "grantee", "name": "grantee", "split": " / "},
    ],
    "property_address": {"line1": "municipality", "state_const": "PA", "address_row": False},
    "terms": {
        "url": f"{HOST}/privacy-policy/",
        "summary": (
            "Fayette County PA Recorder of Deeds weekly property transfers, public, no login, "
            "CAPTCHA or fee; the page offers them 'for public or newspaper use'. The site's one "
            "policy page (last updated 2026-11-21, read 2026-12-23) says it 'does not impose "
            "restrictions on the lawful use' of public records and has no automated-access or "
            "copying clause. robots.txt bars only /wp-admin/ and names no Claude crawler."
        ),
        "checked_on": "2026-12-23",
        "robots_checked_on": "2026-12-23",
        "cost_model": "free",
    },
})  # fmt: skip


class FayettePropertyTransfers(LienAdapter):
    source_id = str(CONFIG["source_id"])
    config = CONFIG
    pii_fields = CONFIG.pii_fields

    def __init__(self, client: PoliteClient | None = None) -> None:
        super().__init__(client or PoliteClient(min_interval_s=MIN_INTERVAL_S, timeout_s=120.0))

    def _get(self, url: str) -> bytes:
        r = self.client.get(url)
        if r.status != 200:
            raise SiteChanged(f"{url}: HTTP {r.status}")
        return r.content

    def _batches(self) -> list[tuple[str, int]]:
        manifest = json.loads(self._get(INDEX + "manifest.json"))
        out = [(str(c["file"]), int(c["records"])) for c in manifest["chunks"]]
        if not out or any(not _BATCH.fullmatch(f) for f, _ in out):
            raise SiteChanged("the manifest does not list the batches")
        if sum(n for _, n in out) != int(manifest["indexed_rows"]):
            raise SiteChanged("the batch counts do not add up to the manifest's rows")
        return out

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"list": "all"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: limit (rows), for fixtures."""
        now = datetime.now(UTC)
        fixes = corrections(self._get(PAGE).decode("utf-8", "replace"))
        batches = []
        for name, count in self._batches():
            batch = json.loads(self._get(INDEX + name))
            if len(batch["rows"]) != count:
                raise SiteChanged(f"{name}: {len(batch['rows'])} of {count} rows")
            batches.append(batch)
        rows, held = released(batches, fixes)
        rows = [r for r in rows if r["recorded_date"] >= FIRST_DAY.isoformat()]
        if request.params.get("limit"):
            rows = rows[: int(request.params["limit"])]
        body = canonical_json({"url": PAGE, "reports_withheld": held, "rows": rows})
        return Fetched(self.source_id, PAGE, now, 200, body, "application/json")

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        try:
            total = sum(n for _, n in self._batches())
        except (SiteChanged, OSError, KeyError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, str(exc))
        return HealthReport(self.source_id, True, now, f"ok: {total} rows")
