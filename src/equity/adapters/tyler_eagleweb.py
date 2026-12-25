"""Tyler Technologies EagleWeb recorder search (the older Tyler platform, e.g. version 2021.1):
one generic adapter, one config per county (config/recorders/*.yaml with
`platform: tyler_eagleweb`). One partition is one recording day:

    GET  {base}web/splash.jsp                    the disclaimer (CAPTCHA check)
    GET  {base}web/login.jsp                     the login page: a "Public Login" button
    POST {base}web/loginPOST.jsp;jsessionid=...  guest=true (no user id or password: the owner
                                                 allowed this credential-free public login
                                                 on 2026-12-17); lands on the search form
    POST {base}eagleweb/docSearchPOST.jsp        Recording Date = the day, all document types:
                                                 result page 1 ("*N results")
    GET  {base}eagleweb/docSearchResults.jsp?searchId=S&page=N
                                                 100 rows a page

A session numbers its searches, so later pages are asked for by the searchId the first page
names: page 2 of searchId=0 is page 2 of the session's first day.

A result row gives the document type description, document number, recording time, the book
and page of every page of the document, the book and page of related documents (a
satisfaction's mortgage), grantor and grantee names and one location line (municipality and
parcel UPI). Names of one side are joined with ", " and every person is "LAST, FIRST": the
list is split back into names by split_names (a recognized company name stands alone, any
other name takes the next part as its first name); a part left without a partner is kept as
a name and the row gets a party_list_split_ambiguous data_issue. The 2026 version (Muscogee GA)
prints the same fields with a labelled legal description and the related documents' book and
page in the Related column. A county whose older rows write "SMITH JOHN, DOE JANE" gives the
day that stopped as plain_names_before: until then every comma separates two parties.

A session numbers its searches, so later pages are asked for by the searchId the first page
names: page 2 of searchId=0 is page 2 of the session's first day.

Instruments are <source_id>:V<book>-<first page>, the key the related-document column uses, so
a satisfaction or assignment links to its mortgage by book and page. Parsing, roles, excluded
types and challenge handling otherwise follow tyler_selfservice: a page with an active CAPTCHA
or bot challenge raises CaptchaRequired, and the adapter never tries to pass one.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.tyler_selfservice import (
    HEALTH_DAY,
    RECORDERS_DIR,
    SearchRefused,
    TylerClient,
    TylerConfig,
    TylerIndexBase,
    book_page,
    config_paths,
    load_config,
    norm_desc,
)
from equity.matching.orgs import classify, clean

PLATFORM = "tyler_eagleweb"
PAGE_SIZE = 100

_LOGIN_ACTION = re.compile(r'action="\.\./web/(loginPOST\.jsp[^"]*)"')
_HIDDEN = re.compile(r"<input[^>]*>")
_FORM = re.compile(r"<form[^>]*docSearchPOST[^>]*>(.*?)</form>", re.S)
_TOTAL = re.compile(r">\*?\s*([\d,]+) results?\s*<")
_ROW_START = re.compile(r'<tr class="(?:odd|even)">')
_TYPE_NUMBER = re.compile(
    r"<strong>(?:<a [^>]*>)?([^<]*)<br\s*/?>\s*([^<]*)(?:</a>)?</strong>", re.S
)
_NODE = re.compile(r"viewDoc\.jsp\?node=(\w+)")
_FIELD = {
    "recorded": re.compile(r"<b>\s*Rec\.? Date:\s*</b>([^<]*)"),
    "book_page": re.compile(r"<b>\s*Book ?Page:\s*</b>([^<]*)"),
    "related": re.compile(r"<b>\s*Related:\s*</b>([^<]*)"),
    "rel_book_page": re.compile(r"<b>\s*Rel Book Page:\s*</b>([^<]*)"),
}
_GRANTOR = re.compile(r"<b>\s*Grantor:\s*</b>(.*?)</td>\s*<td[^>]*>(.*?)</td>", re.S)
_GRANTEE = re.compile(r"<b>\s*Grantee:\s*</b>(.*?)</td>", re.S)
_LEGAL = re.compile(r"<b>\s*Legal:\s*</b>(.*?)</td>", re.S)
_BP = re.compile(r"B:\s*(\w+)\s*P:\s*(\w+)")
_SEARCH_ID = re.compile(r"docSearchResults\.jsp\?searchId=(\d+)")
_TAG = re.compile(r"<[^>]+>")

# Parts that end the name before them instead of starting a new one.
ORG_TAILS = frozenset(
    {
        "INC",
        "LLC",
        "LLP",
        "LP",
        "LTD",
        "NA",
        "N A",
        "CO",
        "CORP",
        "PC",
        "PLLC",
        "FSB",
        "FA",
        "PA",
        "INCORPORATED",
        "COMPANY",
        "CORPORATION",
        "LIMITED",
    }
)
# One-word company names the index lists alone (MERS: Mortgage Electronic Registration Systems).
ORG_WORDS = frozenset({"MERS"})
PERSON_TAILS = frozenset({"JR", "SR", "II", "III", "IV", "ET AL", "ETAL", "ET UX", "ET VIR"})


def _text(fragment: str) -> str:
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).replace("\xa0", " ").split())


def _is_org(part: str) -> bool:
    return clean(part) in ORG_WORDS or classify(part).party_kind == "org"


def split_names(joined: str) -> tuple[list[str], bool]:
    """'SMITH, JOHN A, SMITH, MARY B, ACME BANK, N.A.' -> the names, and whether a part was
    left without a partner (the split is then a guess)."""
    parts = [p.strip() for p in joined.split(",") if p.strip()]
    names: list[str] = []
    ambiguous = False
    i = 0
    while i < len(parts):
        part = parts[i]
        if _is_org(part):
            name, i = part, i + 1
            while i < len(parts) and clean(parts[i]) in ORG_TAILS:
                name, i = f"{name}, {parts[i]}", i + 1
            names.append(name)
            continue
        if (
            i + 1 < len(parts)
            and not _is_org(parts[i + 1])
            and clean(parts[i + 1]) not in ORG_TAILS | PERSON_TAILS
        ):
            name, i = f"{part}, {parts[i + 1]}", i + 2
            while i < len(parts) and clean(parts[i]) in PERSON_TAILS | ORG_TAILS:
                name, i = f"{name}, {parts[i]}", i + 1
            names.append(name)
            continue
        names.append(part)
        ambiguous = True
        i += 1
    return names, ambiguous


def plain_names(joined: str) -> tuple[list[str], bool]:
    """'SMITH JOHN A, ACME BANK, N.A.' -> the names; only a company's tail is joined back."""
    names: list[str] = []
    for part in (p.strip() for p in joined.split(",")):
        if names and clean(part) in ORG_TAILS:
            names[-1] = f"{names[-1]}, {part}"
        elif part:
            names.append(part)
    return names, False


def book_pages(text: str) -> list[tuple[str, str]]:
    """'B: 11691 P: 1207, B: 11691 P: 1208' -> [('11691', '1207'), ('11691', '1208')]."""
    return [(b, p) for b, p in _BP.findall(text or "") if b.strip("0") and p.strip("0")]


def parse_results(page: str, plain: bool = False) -> list[dict[str, Any]]:
    """Rows of one result page, in the tyler_selfservice row shape (number, volref, desc,
    stamp, cols) plus the raw name lists, the split flag and related book/pages."""
    rows: list[dict[str, Any]] = []
    for chunk in _ROW_START.split(page)[1:]:
        chunk = chunk.split("Num Pages:", 1)[0]
        tn = _TYPE_NUMBER.search(chunk)
        if tn is None:
            continue
        fields = {
            k: _text(m.group(1)) if (m := pat.search(chunk)) else "" for k, pat in _FIELD.items()
        }
        g = _GRANTOR.search(chunk)
        e = _GRANTEE.search(chunk)
        grantor_raw = _text(g.group(1)) if g else ""
        legal = _LEGAL.search(chunk)
        location = _text(legal.group(1)) if legal else _text(g.group(2)) if g else ""
        grantee_raw = _text(e.group(1)) if e else ""
        split = plain_names if plain else split_names
        grantors, amb_g = split(grantor_raw)
        grantees, amb_e = split(grantee_raw)
        pages = book_pages(fields["book_page"])
        node = _NODE.search(chunk)
        rows.append(
            {
                "docid": node.group(1) if node else None,
                "number": _text(tn.group(2)) or None,
                "volref": f"V: {pages[0][0]} P: {pages[0][1]}" if pages else None,
                "desc": _text(tn.group(1)) or None,
                "stamp": fields["recorded"] or None,
                "cols": {
                    "Grantor": {"count": len(grantors), "values": grantors},
                    "Grantee": {"count": len(grantees), "values": grantees},
                    "Legal Description": {
                        "count": 1 if location else 0,
                        "values": [location] if location else [],
                    },
                    "Recording Date": {"count": 1, "values": [fields["recorded"]]},
                },
                "grantor_raw": grantor_raw,
                "grantee_raw": grantee_raw,
                "split_ambiguous": amb_g or amb_e,
                "related_numbers": fields["related"] or None,
                "related_book_pages": [
                    list(bp) for bp in book_pages(fields["rel_book_page"] or fields["related"])
                ],
            }
        )
    return rows


def parse_total(page: str) -> int | None:
    m = _TOTAL.search(page)
    return None if m is None else int(m.group(1).replace(",", ""))


class TylerEagleWeb(TylerIndexBase):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id = "tyler_eagleweb.base"

    def __init__(self, client: TylerClient | None = None) -> None:
        super().__init__(client)
        self._hidden: list[tuple[str, str]] = []

    def _handshake(self) -> None:
        """Open the disclaimer, press Public Login (guest, no credentials), check the form."""
        splash = self._url("web/splash.jsp")
        self._checked(self.client.get_with(splash, {}), splash)
        login = self._url("web/login.jsp")
        page = self._checked(self.client.get_with(login, {}), login)
        action = _LOGIN_ACTION.search(page)
        if action is None:
            raise SearchRefused(f"{login}: no public login form")
        url = self._url("web/" + html.unescape(action.group(1)))
        fields = [("submit", "Public Login"), ("guest", "true")]
        form = self._checked(self.client.post_with(url, fields, {}), url)
        if 'name="RecordingDateIDStart"' not in form:
            raise SearchRefused(f"{url}: the public login did not open the document search")
        m = _FORM.search(form)
        hidden: list[tuple[str, str]] = []
        for tag in _HIDDEN.findall(m.group(1) if m else ""):
            name = re.search(r'name="([^"]+)"', tag)
            kind = re.search(r'type="([^"]+)"', tag)
            value = re.search(r'value="([^"]*)"', tag)
            if name and kind and kind.group(1) == "hidden":
                hidden.append((name.group(1), html.unescape(value.group(1)) if value else ""))
        self._hidden = hidden
        self._ready = True

    def _first_page(self, day: date) -> str:
        url = self._url("eagleweb/docSearchPOST.jsp")
        stamp = day.strftime("%m/%d/%Y")
        for attempt in (0, 1):
            if not self._ready:
                self._handshake()
            fields = [
                ("RecordingDateIDStart", stamp),
                ("RecordingDateIDEnd", stamp),
                ("AllDocuments", "ALL"),
                *self._hidden,
            ]
            page = self._checked(self.client.post_with(url, fields, {}), url)
            if "docSearchResults" in page or parse_total(page) is not None:
                return page
            # Back on the login or search page: the session expired. Log in again once.
            self._ready = False
            if attempt:
                raise SearchRefused(f"{url}: no result page for {day}")
        raise AssertionError("unreachable")

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (YYYY-MM-DD); limit (fixtures): keep at most N rows of each type."""
        cfg = self.cfg
        day = date.fromisoformat(request.params["day"])
        plain = cfg.plain_names_before is not None and day < cfg.plain_names_before
        first = self._first_page(day)
        total = parse_total(first)
        rows = parse_results(first, plain)
        pages = 1 if total is None else max(1, -(-total // PAGE_SIZE))
        # Searches of the same session stay listed on the page: this one has the highest number.
        search_id = max((int(s) for s in _SEARCH_ID.findall(first)), default=None)
        if pages > 1 and search_id is None:
            raise SearchRefused(f"{self.source_id}: {day} has {pages} pages but no searchId")
        for n in range(2, pages + 1):
            url = self._url(f"eagleweb/docSearchResults.jsp?searchId={search_id}&page={n}")
            rows.extend(parse_results(self._checked(self.client.get_with(url, {}), url), plain))
        listed = len(rows)
        kept = [r for r in rows if norm_desc(r.get("desc") or "") not in cfg.excluded_desc]
        limit = request.params.get("limit")
        if limit is not None:
            seen: dict[str, int] = {}
            limited = []
            for r in kept:
                k = norm_desc(r.get("desc") or "")
                seen[k] = seen.get(k, 0) + 1
                if seen[k] <= int(limit):
                    limited.append(r)
            kept = limited
        body = {
            "day": day.isoformat(),
            "pages": pages,
            "total": total,
            "listed": listed,
            "limited": limit is not None,
            "rows": kept,
        }
        search = self._url("eagleweb/docSearchPOST.jsp")
        return Fetched(
            source_id=self.source_id,
            request=f"{search}?RecordingDateID={day.isoformat()}",
            retrieved_at=self.client.now(),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Names become pseudonyms; the location line becomes a test municipality and UPI."""
        import json

        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        for r in data["rows"]:
            for side in ("Grantor", "Grantee"):
                col = r["cols"][side]
                col["values"] = [pseudonym("name", v) for v in col["values"]]
            r["grantor_raw"] = ", ".join(r["cols"]["Grantor"]["values"])
            r["grantee_raw"] = ", ".join(r["cols"]["Grantee"]["values"])
            legal = r["cols"]["Legal Description"]
            legal["values"] = ["TEST TOWNSHIP 1-1-1" for _ in legal["values"]]
        return canonical_json(data)

    def instrument_uid(
        self, number: str | None, book: tuple[str | None, str | None, str | None], docid: str | None
    ) -> str:
        """Book and first page (what related documents cite); the number only without them."""
        _, vol, page = book
        if vol and page:
            return f"{self.source_id}:V{vol}-{page}"
        return super().instrument_uid(number, book, docid)

    def _row(
        self,
        fetched: Fetched,
        day: date,
        today: date,
        key: str,
        r: Mapping[str, Any],
        doc: list[Mapping[str, Any]] | None = None,
    ) -> Iterator[NormalizedRow]:
        spec = self.cfg.by_desc.get(norm_desc(r.get("desc") or ""))
        # The base class reads Related Documents pages; here refs come from the row's own
        # related book/pages, so its ref handling is skipped and done below.
        base = dict(r, related=[])
        for out in super()._row(fetched, day, today, key, base, doc):
            if out.table == "data_issue" and out.row.get("issue_code") == "ref_target_not_found":
                continue
            yield out
        ctx = RecordContext(fetched, self.cfg.fips, key, "recorder_entry", dict(base))
        if r.get("split_ambiguous"):
            yield ctx.fact(
                "data_issue",
                issue_code="party_list_split_ambiguous",
                target_table="instrument_party",
                detail={"document": key},
            )
        if spec is None or spec.ref is None:
            return
        uid = self.instrument_uid(r.get("number"), book_page(r), r.get("docid"))
        targets = []
        for vol, page in r.get("related_book_pages") or []:
            to_uid = f"{self.source_id}:V{vol}-{page}"
            if to_uid != uid and to_uid not in targets:
                targets.append(to_uid)
        if not targets:
            yield ctx.fact(
                "data_issue",
                issue_code="ref_target_not_found",
                target_table="instrument_ref",
                detail={"document": key, "desc": r.get("desc")},
            )
        for to_uid in targets:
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
            page = self._first_page(HEALTH_DAY)
            rows = parse_results(page)
            shape = tuple(sorted({label for r in rows for label in r["cols"]}))
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        return HealthReport(
            self.source_id, True, datetime.now(UTC), f"ok ({parse_total(page)} results)", shape
        )


def adapter_for(cfg: TylerConfig) -> type[TylerEagleWeb]:
    sid = cfg.source_id
    return type(
        "EagleWeb_" + sid.replace(".", "_"),
        (TylerEagleWeb,),
        {"config": cfg, "source_id": sid, "__module__": __name__},
    )


def all_tyler_eagleweb_adapters(directory: Path = RECORDERS_DIR) -> list[type[TylerEagleWeb]]:
    return [adapter_for(load_config(p, PLATFORM)) for p in config_paths(directory, PLATFORM)]
