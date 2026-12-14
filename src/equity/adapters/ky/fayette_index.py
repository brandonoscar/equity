"""Fayette County (KY, Lexington) Clerk: the land-records search, one recording day at a time.

www.fayettedeeds.com/landrecords/index.php (config/recorders/ky.fayette.recorder.yaml, `index`;
what it shares with the Daily Notebook, ky.fayette.recorder_daily_notebook, is in fayette.py):
a POST search form, no login, CAPTCHA or cookie (owner ruling 2026-12-11 allows the postback).
The adapter sends the form's default fields (as a browser does), the day as both ends of the
"Recorded Between" range, and the 3-digit code of every instrument type in the config's legend
except exclude_codes, so excluded types are never requested.

The results table has one row per instrument, <tr id="<instrument number>">: Record Info
(book/page), Rec. Date, grantor names, grantee names, Instrument Type (a label, as on the
Notebook), Prop. Description (subdivision, lot, block, map/slide, street address), Cross-
References (the referenced instrument's number and book/page) and Consideration. "Record
Count: N" counts the instruments. A search is "limited to 1000 individual records": a day whose
search reaches `cap` is searched again one group of instrument types at a time, and a group
still at the cap is loaded as returned with a search_capped data_issue. A page with a CAPTCHA,
or without the results table, stops the fetch.

A partition is one recording day, first_day through lag_days ago in the clerk's calendar
(first_day refuses to plan while null). An instrument is ky.fayette.recorder:<instrument
number>, the uid the Notebook gives it too. Consideration is principal_amount on mortgages and
consideration on deeds (`principal_doc_types`, `consideration_doc_types`); a code's `ref` turns
its cross-references into instrument_ref rows (a RELEASE releases the mortgage it names). The
description is kept as legal_desc_raw; nothing links a row to a parcel id.

Source: https://www.fayettedeeds.com/landrecords/index.php (robots.txt 404, no rules; no terms
on the host; re-read 2026-12-11). Vendor: Business Information Systems (BIS).
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.ky.fayette import (
    CONFIG,
    COUNTY,
    FayetteClerk,
    Site,
    instrument_uid,
    text,
)
from equity.adapters.rows import RecordContext, canonical_json

SOURCE_ID = "ky.fayette.recorder_index"
# Fields replaced with pseudonyms when recording fixtures (the repo is public): party names and
# the property description (it carries a street address).
PII_FIELDS: tuple[str, ...] = ("name", "description")
# The results table's column ids, in order (after an unlabeled expand column).
COLUMNS: tuple[str, ...] = (
    "rc_verify", "rc_date", "rc_grantor", "rc_grantee", "rc_type", "rc_desc", "rc_xr", "rc_con",
    "rc_image",
)  # fmt: skip
# Sample day used by health(): 2026-12-10 had 5 FED LIEN instruments (read 2026-12-11).
HEALTH_DAY = date(2026, 12, 10)
HEALTH_TYPES = ("FED LIEN",)

# The form's text fields, empty by default, in page order.
_BLANK_FIELDS = (
    "grantor_last_name", "grantor_first_name", "grantor_middle_initial", "grantee_last_name",
    "grantee_first_name", "grantee_middle_initial", "both_last_name", "both_first_name",
    "both_middle_initial", "StreetNum", "directional", "streetName", "type", "SubName", "lot",
    "block", "inst_num", "booknum", "pagenum", "suffix", "description",
)  # fmt: skip
# The clerk's instrument groups (group: its one inner box), checked by default. With
# InstGroupSelect=DocType the search filters on the instDocType codes instead.
_GROUP_BOXES = (
    ("ARTICLES", "ART"), ("DEEDS", "DEED"), ("DELINQUENT TAX", "DT"), ("FIXTURE FILING", "FIX"),
    ("LAND RECORDS", "LR"), ("LEASES", "LEASE"), ("LIENS", "LIEN"), ("MISCELLANEOUS", "MISC"),
    ("MORTGAGES", "MTG"), ("PLAT", None), ("POWER OF ATTORNEY", "POA"), ("RELEASE", "REL"),
    ("WILLS", "WILL"),
)  # fmt: skip

_RESULTS = re.compile(r"""<table\b[^>]*\bid=["']results["'][^>]*>(.*?)</table>""", re.S | re.I)
_COLUMN = re.compile(r"""<th\b[^>]*\bid=["'](rc_\w+)["']""", re.I)
_ROW = re.compile(r"""<tr\b[^>]*\bid=["'](\d+)["'][^>]*>(.*?)</tr>""", re.S | re.I)
_TD = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
_NAME_BREAK = re.compile(r"<br\s*/?>\s*<br\s*/?>", re.I)
_LINE_BREAK = re.compile(r"<br\s*/?>", re.I)
_XREF = re.compile(r"""loadDetailsScreen\(\s*["'](\d+)["']\s*\)["']?\s*>([^<]*)<""", re.I)
_COUNT = re.compile(r"Record Count:\s*(\d+)")
_IMAGE = re.compile(r"view_image\.php", re.I)
_CAPTCHA = re.compile(r"captcha", re.I)


def search_form(day: date, codes: Sequence[str]) -> list[tuple[str, str]]:
    """The fields a browser posts for a search of one recording day and these type codes."""
    mmddyyyy = day.strftime("%m/%d/%Y")
    fields = [
        ("searchType", "davidson"),
        ("show_pick_list", "off"),
        ("party_type", ""),
        ("search_type", "Both"),
    ]
    fields += [(name, "") for name in _BLANK_FIELDS]
    fields += [
        ("start_date", mmddyyyy),
        ("end_date", mmddyyyy),
        ("startamt", ""),
        ("endamt", ""),
        ("InstGroupSelect", "DocType"),
        ("instType[ALL]", "ALL"),
    ]
    for group, box in _GROUP_BOXES:
        fields.append((f"instType[{group}]", group))
        if box is not None:
            fields.append((f"instType[$k][{box}]", box))  # the form's own literal "$k"
    fields += [(f"instDocType[$k][{code}]", code) for code in codes]
    return fields


def _names(cell: str) -> list[str]:
    return [n for n in (text(part) for part in _NAME_BREAK.split(cell)) if n]


def parse_results(page: str) -> dict[str, Any]:
    """The results table: column ids, the record count, instrument rows, rows of the wrong
    shape (counted)."""
    table = _RESULTS.search(page)
    body = table.group(1) if table else ""
    rows: list[dict[str, Any]] = []
    unparsed = 0
    for number, tr in _ROW.findall(body):
        cells = _TD.findall(tr)
        if len(cells) != len(COLUMNS) + 1:
            unparsed += 1
            continue
        info = text(cells[1])
        book, _, page_no = info.partition("/")
        parties = [{"side": "grantor", "name": n} for n in _names(cells[3])]
        parties += [{"side": "grantee", "name": n} for n in _names(cells[4])]
        lines = [t for t in (text(part) for part in _LINE_BREAK.split(cells[6])) if t]
        rows.append(
            {
                "inst_num": number,
                "record_info": info,
                "book": book.strip(),
                "page": page_no.strip(),
                "recorded_date": text(cells[2]),
                "parties": parties,
                "type": text(cells[5]),
                "description": " | ".join(lines),
                "xrefs": [
                    {"inst_num": n, "label": text(label)} for n, label in _XREF.findall(cells[7])
                ],
                "consideration": text(cells[8]),
                "image": bool(_IMAGE.search(cells[9])),
            }
        )
    counts = _COUNT.findall(page)
    return {
        "table": table is not None,
        "columns": _COLUMN.findall(body),
        "count": int(counts[-1]) if counts else None,
        "rows": rows,
        "unparsed_rows": unparsed,
    }


def slash_date(value: str) -> date | None:
    """'2026/12/09' -> date."""
    parts = value.split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def money(value: str) -> Decimal | None:
    """'$200000.00' -> Decimal('200000.00'); '' or anything else -> None."""
    raw = value.replace("$", "").replace(",", "").strip()
    if not raw:
        return None
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


class FayetteRecorderIndex(FayetteClerk):
    source_id: ClassVar[str] = SOURCE_ID
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = PII_FIELDS

    def site(self) -> Site:
        ix = self.config.index
        return Site(ix.url, ix.terms)

    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per recording day, first_day through lag_days ago."""
        ix = self.config.index
        if ix.first_day is None:
            raise RuntimeError(
                f"{self.source_id}: first_day is not set in config/{CONFIG} `index` (owner "
                "decision: how far back to load); build chosen days with params day=YYYY-MM-DD"
            )
        last = self.today() - timedelta(days=ix.lag_days)
        day = ix.first_day
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def search(self, day: date, labels: Sequence[str]) -> dict[str, Any]:
        """One search POST: the day's instruments of these types, parsed."""
        url = self.config.index.url
        codes = [self.config.legend[label] for label in labels]
        resp = self.client.post_form(url, dict(search_form(day, codes)))
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {url} (search of {day})")
        page = resp.content.decode("utf-8", errors="replace")
        if _CAPTCHA.search(page):
            raise RuntimeError(
                f"{self.source_id}: a CAPTCHA appeared on {url}; stopping (a CAPTCHA is never "
                "answered or bypassed)"
            )
        parsed = parse_results(page)
        if not parsed["table"] or parsed["columns"] != list(COLUMNS) or parsed["count"] is None:
            raise RuntimeError(
                f"{self.source_id}: unexpected search page (columns {parsed['columns']}, "
                f"count {parsed['count']})"
            )
        return parsed

    def capped(self, parsed: Mapping[str, Any]) -> bool:
        cap = self.config.index.cap
        return int(parsed["count"]) >= cap or len(parsed["rows"]) >= cap

    def _summary(
        self, group: str, labels: Sequence[str], parsed: Mapping[str, Any]
    ) -> dict[str, Any]:
        return {
            "group": group,
            "types": len(labels),
            "count": parsed["count"],
            "rows": len(parsed["rows"]),
            "unparsed_rows": parsed["unparsed_rows"],
            "capped": self.capped(parsed),
        }

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N instruments of each type."""
        cfg = self.config
        day = date.fromisoformat(request.params["day"])
        labels = [label for label in cfg.legend if label not in cfg.exclude_codes]
        whole = self.search(day, labels)
        searches = [self._summary("all", labels, whole)]
        results = [whole]
        if searches[0]["capped"]:  # over the cap: one search per group of types instead
            searches[0]["split"] = True
            results = []
            for group, members in cfg.index.groups.items():
                parsed = self.search(day, members)
                searches.append(self._summary(group, members, parsed))
                results.append(parsed)
        rows: dict[str, dict[str, Any]] = {}
        for parsed in results:
            for r in parsed["rows"]:
                if r["type"] not in cfg.exclude_codes:
                    rows.setdefault(r["inst_num"], r)
        kept = [rows[n] for n in sorted(rows)]
        limit = request.params.get("limit")
        if limit is not None:
            per_type: dict[str, int] = defaultdict(int)
            few = []
            for r in kept:
                per_type[r["type"]] += 1
                if per_type[r["type"]] <= int(limit):
                    few.append(r)
            kept = few
        body = {"day": day.isoformat(), "searches": searches, "rows": kept}
        return Fetched(
            source_id=self.source_id,
            request=f"{cfg.index.url} (POST, recorded {day:%m/%d/%Y})",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Party names become pseudonyms and the property description a fake street address."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for p in r["parties"]:
                p["name"] = pseudonym("name", p["name"])
            if r["description"]:
                r["description"] = pseudonym("address", r["description"])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        day = str(data["day"])
        issues: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for s in data["searches"]:
            if s["capped"] and not s.get("split"):
                issues["search_capped"].append(s)
            if not s["capped"] and s["count"] != s["rows"] + s["unparsed_rows"]:
                issues["record_count_mismatch"].append(s)
            if s["unparsed_rows"]:
                issues["unparsed_rows"].append(s)
        if issues:
            raw = {"day": day, "searches": data["searches"]}
            ctx = RecordContext(fetched, COUNTY, f"search-{day}", "search_day", raw)
            yield ctx.source_record()
            for code, searches in sorted(issues.items()):
                yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                               detail={"day": day, "searches": searches})  # fmt: skip
        for r in data["rows"]:
            if r["type"] not in self.config.exclude_codes:
                yield from self._instrument(fetched, day, r)

    def _instrument(
        self, fetched: Fetched, day: str, r: Mapping[str, Any]
    ) -> Iterator[NormalizedRow]:
        key = str(r["inst_num"])
        ctx = RecordContext(fetched, COUNTY, key, "index_instrument", r)
        yield ctx.source_record()

        def issue(code: str, table: str, /, **detail: Any) -> NormalizedRow:
            return ctx.fact(
                "data_issue",
                issue_code=code,
                target_table=table,
                detail={"instrument": key, **detail},
            )

        label = r["type"]
        recorded_on = slash_date(r["recorded_date"])
        if not label or recorded_on is None:
            yield issue(
                "missing_doc_type_or_recorded_date",
                "instrument",
                code=label,
                recorded=r["recorded_date"],
            )
            return
        if recorded_on.isoformat() != day:  # one day's partition holds that day's instruments
            yield issue("recorded_outside_day", "instrument", recorded=r["recorded_date"], day=day)
            return
        spec, known = self.spec(label)
        if not known:
            yield issue("unknown_doc_code", "instrument", code=label)
        amount = money(r["consideration"])
        if r["consideration"] and amount is None:
            yield issue("unparsed_consideration", "instrument", consideration=r["consideration"])
        ix = self.config.index
        principal = (
            amount
            if spec.doc_type in ix.principal_doc_types and amount is not None and amount > 0
            else None
        )
        price = amount if spec.doc_type in ix.consideration_doc_types else None
        uid = instrument_uid(key)
        yield ctx.fact(
            "instrument",
            instrument_uid=uid,
            instrument_number=key,
            book_type=None,  # the search shows no book code (the Notebook does)
            book=r["book"] or None,
            page=r["page"] or None,
            doc_type_raw=label,
            doc_type=spec.doc_type,
            recorded_on=recorded_on,
            # The clerk's instrument number (YYYYMMDD + sequence) orders a day's recordings.
            recorded_seq=int(key),
            executed_on=None,
            consideration=price,
            principal_amount=principal,
            max_secured_amount=None,
            maturity_date=None,
            amount_source="index" if (price or principal) is not None else None,
            legal_desc_raw=r["description"] or None,
        )
        named = [(p["side"], p["name"]) for p in r["parties"]]
        parties = self.party_rows(ctx, uid, key, named, spec)
        yield from parties
        if not parties:
            yield issue("no_party_names", "instrument_party", code=label)
        if spec.ref is None:
            return
        targets: list[str] = []
        for x in r["xrefs"]:
            to_uid = instrument_uid(x["inst_num"])
            if to_uid == uid or to_uid in targets:
                continue
            targets.append(to_uid)
            yield ctx.fact(
                "instrument_ref",
                from_uid=uid,
                to_uid=to_uid,
                ref_type=spec.ref,
                scope_parcel_uid=None,
                method="index_xref",
            )

    def health(self) -> HealthReport:
        try:
            parsed = self.search(HEALTH_DAY, HEALTH_TYPES)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(
            self.source_id,
            True,
            datetime.now(UTC),
            "ok",
            tuple(parsed["columns"]),
            len(parsed["rows"]),
        )
