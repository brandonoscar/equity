"""Volusia County (FL) Clerk of the Circuit Court: the Official Records index
(https://app02.clerk.org/or_m/), an ASP.NET WebForms site. No login, no CAPTCHA, robots.txt 404,
and a click-through disclaimer whose no-redistribution clause the owner cleared on 2026-12-22
(docs/sources/access-rulings.md).

One partition is one calendar month of one group of document types (`groups:` in
config/recorders/fl.volusia.recorder_index.yaml); the judgment group comes first, for every
month, so judgments are whole long before deeds are:

    GET  .               the disclaimer
    POST .               its Accept button. The answer is a blank page whose Refresh header
                         leads to inquiry.aspx (a browser follows it; so does this adapter)
    GET  inquiry.aspx    the search form
    POST inquiry.aspx    a date range and one document type, no name: the first 25 rows
    POST inquiry.aspx    MaxRows=500, then the grid's Next link until there is none

A row is one party of one document: instrument number, recording date, book / page, type,
name, legal description, status and direction (DIRECT or REVERSE). DIRECT is the creditor, the
plaintiff, the grantor or the borrower. Rows become documents by instrument number. The grid
prints a total only when one page holds everything ("Records found 317"); otherwise each page
says "Viewing 501 To 1000". Either is checked against the rows read, so no page is skipped.
Every type is searched in a session of its own: the site keeps MaxRows for the session, and a
new search under MaxRows=500 reads 25 rows and calls them all ("Records found 25"). An answer to
a search that does not show 25 as its page size is refused for that reason.

Left out before anything is stored:
  - document types not in `codes:` (a judgment search also answers injunctions for minors);
  - documents the clerk marks VOIDED;
  - documents whose DIRECT party matches a `drop_direct` pattern of their type: a judgment for
    the state, a city, the county, the clerk or the Department of Revenue is mostly a criminal
    fine, court costs or child support;
  - judgments with no organisation on the DIRECT side (`org_direct_only`): a few are family
    cases, and only the detail page (view_details.aspx, one request per document) prints the
    case number that tells.
Each part's response counts what was left out, by reason; a month's judgments with no
organisation are also a judgment_kind_unread data_issue.

The index has no judgment amount. The detail page prints the case number, the parcel number, a
deed's price, a mortgage's amount and the related instruments; it is not read yet.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from typing import Any, ClassVar

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.burlington_press import month_partitions
from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.edoctec_webforms import form_state
from equity.adapters.recorder_platform import platform_configs, us_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import classify

PLATFORM = "volusia_or"
PAGE_SIZE = 500
# Far more than a month of the busiest type (deeds: about 50 pages).
MAX_PAGES = 400

_P = "ctl00$ContentPlaceHolder1$"
_ACCEPT = _P + "accept"
_ROW = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_TAG = re.compile(r"<[^>]+>")
_TYPE = re.compile(r'id="HyperLink1"[^>]*data-content="([^"]*)"')
_BADGES = re.compile(r'id="lblResults"[^>]*>(.*?)</b>', re.S)
_NEXT = re.compile(r"__doPostBack\(&#39;([^&]+)&#39;,&#39;&#39;\)\"[^>]*>\s*Next\s*<")
_MAX_ROWS = re.compile(r'<select name="([^"]*\$MaxRows)"')
_FIRST_SIZE = re.compile(r'<option selected="selected" value="(\d+)"')
_NONE = "No Data Was Returned"
_COLUMNS = 9


@dataclass(frozen=True)
class Rules:
    """What the config adds to a day-index one."""

    # group name -> the search form's document types
    groups: Mapping[str, tuple[str, ...]]
    # type name -> a document is dropped when a DIRECT party matches
    drop_direct: Mapping[str, re.Pattern[str]]
    # type names kept only with an organisation on the DIRECT side
    org_direct_only: frozenset[str]


def load_rules(d: Mapping[str, Any]) -> Rules:
    groups = {str(k): tuple(str(t) for t in v) for k, v in d["groups"].items()}
    flat = [t for g in groups.values() for t in g]
    if len(flat) != len(set(flat)):
        raise ValueError(f"{d['source_id']}: a document type is in two groups")
    unmapped = {*d["drop_direct"], *d["org_direct_only"]} - set(d["codes"])
    if unmapped:
        raise ValueError(f"{d['source_id']}: rules name unmapped types {sorted(unmapped)}")
    return Rules(
        groups=groups,
        drop_direct={str(k): re.compile("|".join(v)) for k, v in d["drop_direct"].items()},
        org_direct_only=frozenset(str(t) for t in d["org_direct_only"]),
    )


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def parse_rows(page: str) -> list[dict[str, str]] | None:
    """The grid's party rows, [] when the search found nothing, None when the page is neither."""
    at = page.find('id="Grid"')
    if at < 0:
        return [] if _NONE in page else None
    rows = []
    for tr in _ROW.findall(page[at : page.find("</table>", at)]):
        cells = _CELL.findall(tr)
        kind = _TYPE.search(tr)
        if len(cells) != _COLUMNS or kind is None:
            continue
        c = [_text(x) for x in cells]
        book, _, page_no = c[3].partition("/")
        rows.append({
            "number": c[1], "filed": c[2], "book": book.strip(), "page": page_no.strip(),
            "code": " ".join(html.unescape(kind.group(1)).upper().split()), "name": c[5],
            "legal": c[6], "status": c[7].upper(), "side": c[8].upper(),
        })  # fmt: skip
    return rows


def viewing(page: str) -> tuple[int, int] | None:
    """The first and last row number the grid says it shows: "Viewing 501 To 1000" (the last
    page puts its own row count first), or "Records found 317" when one page holds all."""
    m = _BADGES.search(page)
    if m is None:
        return None
    n = [int(x) for x in re.findall(r">(\d+)<", m.group(1))]
    if len(n) == 1:
        return 1, n[0]
    return (n[-2], n[-1]) if n else None


def merge_rows(rows: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Documents from party rows, in the order the grid lists them."""
    docs: dict[str, dict[str, Any]] = {}
    for r in rows:
        doc = docs.setdefault(r["number"], {
            "number": r["number"], "filed": r["filed"], "code": r["code"], "book_type": "OR",
            "book": r["book"] or None, "page": r["page"] or None, "legal": [],
            "grantors": [], "grantees": [], "status": r["status"],
        })  # fmt: skip
        side = {"D": "grantors", "R": "grantees"}.get(r["side"])
        # A voided instrument is one row with neither a name nor a direction.
        if side is None and (r["side"] or r["name"]):
            raise SearchRefused(f"a row's direction is {r['side']!r}, not D or R")
        if side is not None and r["name"] and r["name"] not in doc[side]:
            doc[side].append(r["name"])
        if r["legal"] and r["legal"] not in doc["legal"]:
            doc["legal"].append(r["legal"])
    return list(docs.values())


class VolusiaOr(DayIndexAdapter):
    """Base class: volusia_or_adapters() makes the one county's class."""

    source_id: ClassVar[str] = PLATFORM
    rules: ClassVar[Rules]

    @property
    def search_url(self) -> str:
        return self.config.base_url + "inquiry.aspx"

    def partitions(self) -> Iterator[dict[str, str]]:
        cfg = self.config
        if cfg.first_day is None:
            raise RuntimeError(f"{self.source_id}: first_day is not set")
        last = self.client.now().astimezone(UTC).date() - timedelta(days=cfg.index_lag_days)
        for group in self.rules.groups:
            for p in month_partitions(cfg.first_day, last):
                yield {"group": group, **p}

    def open_form(self) -> str:
        """The search form, past the disclaimer's Accept button."""
        home = self.config.base_url
        fields = form_state(self.page(home, self.client.get(home)))
        fields[_ACCEPT] = "Accept"
        self.page(home, self.client.post_form(home, fields))
        form = self.page(self.search_url, self.client.get(self.search_url))
        if _P + "fromDateTxt" not in form_state(form):
            raise SearchRefused(f"{self.source_id}: no search form after the disclaimer")
        return form

    def _post(self, page: str, target: str, asked: Mapping[str, str]) -> str:
        fields = form_state(page)
        fields.update(asked)
        fields.update({"__EVENTTARGET": target, "__EVENTARGUMENT": ""})
        return self.page(self.search_url, self.client.post_form(self.search_url, fields))

    def type_rows(
        self, form: str, kind: str, first: date, last: date, all_pages: bool
    ) -> tuple[list[dict[str, str]], int]:
        """Every row of one document type recorded in [first, last], and the pages read."""
        where = f"{self.source_id}: {kind} {first}..{last}"
        # The form's type values are padded to 20 characters.
        asked = {_P + "fromDateTxt": first.strftime("%m/%d/%Y"),
                 _P + "toDateTxt": last.strftime("%m/%d/%Y"),
                 _P + "doctype": kind.ljust(20), _P + "nameType": "BOTH"}  # fmt: skip
        page = self._post(form, _P + "search", asked)
        pages = 1
        size = _MAX_ROWS.search(page)
        if size is not None:
            shown = _FIRST_SIZE.search(page, size.end(), page.find("</select>", size.end()))
            if shown is None or shown.group(1) != "25":
                raise SearchRefused(f"{where}: the session kept another search's page size")
        if all_pages and size is not None and _NEXT.search(page):
            asked[html.unescape(size.group(1))] = str(PAGE_SIZE)
            page = self._post(page, html.unescape(size.group(1)), asked)
        rows: list[dict[str, str]] = []
        while True:
            got = parse_rows(page)
            if got is None:
                raise SearchRefused(f"{where}: page {pages} is not a results page")
            if got and viewing(page) != (len(rows) + 1, len(rows) + len(got)):
                raise SearchRefused(f"{where}: page {pages} shows rows {viewing(page)}, not the "
                                    f"{len(got)} after {len(rows)}")  # fmt: skip
            for r in got:
                day = us_date(r["filed"])
                if day is None or not first <= day <= last:
                    raise SearchRefused(f"{where}: page {pages} has a row of another day")
            rows += got
            target = _NEXT.search(page)
            if not all_pages or target is None:
                return rows, pages
            if not got or pages >= MAX_PAGES:
                raise SearchRefused(f"{where} does not end after {pages} pages")
            page = self._post(page, html.unescape(target.group(1)), asked)
            pages += 1

    def search_group(self, group: str, first: date, last: date, all_pages: bool = True
                     ) -> DaySearch:  # fmt: skip
        docs: dict[str, dict[str, Any]] = {}
        read = pages = 0
        for kind in self.rules.groups[group]:
            self.new_session()
            rows, n = self.type_rows(self.open_form(), kind, first, last, all_pages)
            read += len(rows)
            pages += n
            for d in merge_rows(rows):
                docs.setdefault(d["number"], d)
        return DaySearch(total=read, unit="party rows", read=read, cap=None, pages=pages,
                         docs=list(docs.values()))  # fmt: skip

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        return self.search_group(next(iter(self.rules.groups)), day, day, all_pages)

    def left_out(self, d: Mapping[str, Any]) -> str | None:
        """Why a document is not stored, or None when it is."""
        r = self.rules
        if d["code"] not in self.config.codes:
            return "other_type"
        if d["status"] == "VOIDED":
            return "voided"
        direct = [n.upper() for n in d["grantors"]]
        pattern = r.drop_direct.get(d["code"])
        if pattern is not None and any(pattern.search(n) for n in direct):
            return "government_creditor"
        if d["code"] in r.org_direct_only and not any(
            classify(n).party_kind == "org" for n in direct
        ):
            return "judgment_kind_unread"
        return None

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: group and month (YYYY-MM) or day (YYYY-MM-DD); limit (fixtures): read only
        the first page of each type and keep at most N documents of each type."""
        p, cfg = request.params, self.config
        group = p["group"]
        if "month" in p:
            first = date.fromisoformat(p["month"] + "-01")
            last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            if cfg.first_day is not None:
                first = max(first, cfg.first_day)
        else:
            first = last = date.fromisoformat(p["day"])
        limit = p.get("limit")
        found = self.search_group(group, first, last, all_pages=limit is None)
        out: dict[str, int] = {}
        seen: dict[str, int] = {}
        kept = []
        for d in found.docs:
            why = self.left_out(d)
            if why is not None:
                out[why] = out.get(why, 0) + 1
                continue
            seen[d["code"]] = seen.get(d["code"], 0) + 1
            if limit is None or seen[d["code"]] <= int(limit):
                kept.append(d)
        body = {"day": first.isoformat(), "last": last.isoformat(), "group": group,
                "total": found.total, "unit": found.unit, "read": found.read,
                "cap": found.cap, "pages": found.pages, "partial": limit is not None,
                "left_out": out, "docs": kept}  # fmt: skip
        return Fetched(
            source_id=self.source_id,
            request=f"{self.search_url}#group={group}&from={first}&to={last}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        yield from super().normalize(fetched)
        data = json.loads(fetched.content)
        unread = data["left_out"].get("judgment_kind_unread", 0)
        if unread:
            detail = {"day": data["day"], "last": data["last"], "group": data["group"],
                      "documents": unread}  # fmt: skip
            ctx = RecordContext(fetched, self.config.county_fips,
                                f"left-out-{data['group']}-{data['day']}", "search",
                                detail)  # fmt: skip
            yield ctx.source_record()
            yield ctx.fact("data_issue", issue_code="judgment_kind_unread",
                           target_table="instrument", detail=detail)  # fmt: skip


def volusia_or_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """The adapter class of config/recorders/fl.volusia.recorder_index.yaml."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        attrs = {"source_id": cfg.source_id, "config": cfg, "rules": load_rules(d)}
        out.append(type("VolusiaOr_" + cfg.source_id.replace(".", "_"), (VolusiaOr,), attrs))
    return tuple(out)
