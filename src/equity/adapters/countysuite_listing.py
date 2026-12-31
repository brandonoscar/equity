"""Pennsylvania prothonotaries on the older CountySuite public search (Teleosoft, ASP.NET pages):
judgments by case-number block.

The search page (config/courts_state/pa.<county>.*.yaml, platform countysuite_listing) has no
date search a plain HTTP client can fill in (its date boxes are read only from a script control),
and its JSON case search is not open. It does answer a case-number prefix without a name, login or
CAPTCHA: "Search by Case Number" for "2018-07" with "Only Cases with Judgments" lists every
judgment of the cases numbered C-48-CV-2018-07000 to -07999, one row per debtor and creditor, with
the case category, amount, the judgment's disposition and its date ("$950.10 (S - Satisfied -
10/30/2023)"), the day the case opened and whether it is open. The page shows at most ROW_CAP
cases a search; a block at the cap is searched again one digit longer. So is a search the server
never answers (in Northampton one case numbered 2021-0705x hangs every search that includes it), in
a new session. A single number that is still not answered is left out and named in a data_issue
'search_unanswered'; more than MAX_UNREAD of them is an outage and fails the block.

The anonymous session is part of the page's address ((S(...)), printed in data-root-url); each
block starts from the entry page and posts to that address, as a browser does.

A row is not one judgment: the page prints every debtor of a case against every amount entered on
it, a garnishee bank and a writ's amount included, and no entry date. So:

  A case with one amount and one disposition, in a category that is itself the judgment's filing
    (config opens_with_judgment: a district justice transcript, a tax lien, a confession), is read
    from the listing: one judgment, entered the day the case opened. With config
    open_for_addresses it is opened as well, but only for its debtors' addresses (below); its
    entries are not read as its judgments.
  Any other case (several amounts, or a lawsuit) is opened from its row, as a visitor does, to
    learn its id, and the case page's own call POST api/Case/Judgments {"CaseIds": [...]} gives
    each entry's filing date, amount, note, debtor with the debtor's role, creditor and
    disposition. Only ids learned from the public listing are asked for; of the answer the contact
    details are not stored, except each debtor's address as countysuite.py keeps it (a case read
    from the listing alone names no address). Entries against a garnishee, and entries whose note
    is a step on an earlier judgment (config not_judgment_notes: a writ of execution or scire
    facias), are kept in the raw record but are not judgments. The rest, grouped by filing day and
    amount, are the case's judgments. A lien claim and the later default judgment on it are two
    entries and stay two judgments. A lawsuit whose every amount is $0.00 is not opened (data_issue
    'judgment_date_missing').

An entry without its own disposition has the case's, which only the listing prints. Judgments are
known by filing day and amount ("...:J2018-01-26:1589.57"). Categories in `elsewhere` are left to
the county's other source: lawsuits are apart because every one of them has to be opened.

Each case becomes the record countysuite.py reads (Participants, Judgments), and its normalizer
writes the rows. When one judgment's debtors print different dispositions it gets no event but a
data_issue 'judgment_disposition_unmapped' naming them. The participants column prints the first
plaintiff and the first defendant only.

Partitions: one per case year and block of 1,000 numbers, newest year first.
"""

from __future__ import annotations

import html
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Fetched, FetchRequest, HealthReport
from equity.adapters.countysuite import (
    COURTS_DIR,
    CountySuite,
    CountySuiteConfig,
    config_paths,
    day_of,
    debtor_addresses,
    key,
    load_config,
    merge_addresses,
    money,
    text,
)
from equity.adapters.http import PoliteClient, urllib_post_transport
from equity.adapters.rows import canonical_json
from equity.config import source_params

PLATFORM = "countysuite_listing"
ROW_CAP = 2000  # "Returned 2000 of  Cases": the page lists no more cases than this
IDS_PER_CALL = 50
SEARCH_TIMEOUT_S = 90.0  # a full page of results takes about 30 s
MAX_UNREAD = 5
# Opening a case posts the results page's state back. Above this many characters the 100 numbers
# around the case are searched again first, so the county is not sent a megabyte per case.
BIG_STATE = 400_000
P = "ctl00$MainContent$"
HEADERS = ("Case Number", "Case Participants", "Case Category", "Creditor", "Debtor",
           "Judgment Amount", "Opened", "Status")  # fmt: skip
SIDES = {"PLA:": "Plaintiff", "DEF:": "Defendant"}
AMOUNT = re.compile(r"^\$([\d,]+\.\d\d)(?: \((.+) - (\d\d/\d\d/\d{4})\))?$")


@dataclass(frozen=True)
class ListingConfig(CountySuiteConfig):
    case_prefix: str  # "C-48-CV"
    blocks: int  # blocks of 1,000 numbers searched per case year
    not_judgment_notes: tuple[str, ...]
    request_categories: tuple[int, ...]  # the page's category ids; (0,) is every category
    elsewhere: tuple[str, ...]  # categories another source reads
    # Open a plain case too, for its debtors' addresses only (its judgment is still the listing's).
    open_for_addresses: bool = False


def load_listing_config(path: Path) -> ListingConfig:
    base = load_config(path, PLATFORM)
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    blocks = int(d["blocks"])
    if not 1 <= blocks <= 100:
        raise ValueError(f"{path}: blocks is 1 to 100")
    return ListingConfig(
        **vars(base), case_prefix=str(d["case_prefix"]), blocks=blocks,
        not_judgment_notes=tuple(key(x) for x in d.get("not_judgment_notes") or ()),
        request_categories=tuple(int(x) for x in d.get("request_categories") or (0,)),
        elsewhere=tuple(key(x) for x in d.get("elsewhere") or ()),
        open_for_addresses=bool(d.get("open_for_addresses", False)),
    )  # fmt: skip


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def post_no_redirect(url: str, headers: Mapping[str, str], body: bytes,
                     timeout: float) -> tuple[int, bytes, str]:  # fmt: skip
    """POST; a redirect comes back as its status with the Location as the body (opening a case
    answers with a redirect to Case.aspx?CaseID=..., the only place its id is printed)."""
    if headers.get("Content-Type"):
        return urllib_post_transport(url, headers, body, timeout)
    req = urllib.request.Request(url, data=body, headers=dict(headers))  # noqa: S310 - https
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(), str(resp.headers.get("Content-Type", ""))
    except urllib.error.HTTPError as err:
        if err.code in (301, 302, 303):
            return int(err.code), str(err.headers.get("Location", "")).encode(), "text/plain"
        return int(err.code), err.read(), str(err.headers.get("Content-Type", ""))


# -- page ---------------------------------------------------------------------------------
def cell(fragment: str) -> str:
    return text(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).replace("\xa0", " "))


def form_fields(page: str) -> dict[str, str]:
    """The form as a browser would post it untouched: hidden and text inputs, chosen options."""
    out: dict[str, str] = {}
    for tag in re.findall(r"<input[^>]*>", page):
        a = {
            k.lower(): html.unescape(v or w)
            for k, v, w in re.findall(r"""([\w-]+)=(?:"([^"]*)"|'([^']*)')""", tag)
        }
        if a.get("name") and a.get("type", "text") in ("hidden", "text"):
            out[a["name"]] = a.get("value", "")
    for name, body in re.findall(r'(?s)<select name="([^"]+)"[^>]*>(.*?)</select>', page):
        m = re.search(r'<option selected="selected" value="([^"]*)"', body) or re.search(
            r'<option value="([^"]*)"', body
        )
        out[html.unescape(name)] = html.unescape(m.group(1)) if m else ""
    return out


def us_day(v: str) -> str | None:
    m = re.match(r"^(\d\d)/(\d\d)/(\d{4})\b", v)
    if m is None:
        return None
    try:
        return date(int(m[3]), int(m[1]), int(m[2])).isoformat() + "T00:00:00"
    except ValueError:
        return None


def listing_rows(page: str) -> tuple[list[dict[str, Any]], bool]:
    """(rows, at the cap). A page without the result count is an error, not an empty block."""
    count = re.search(r"searchResultCount\"[^>]*>\s*Returned (\d+)( of)?", page)
    if count is None:
        raise RuntimeError("no result count on the page")
    trs = re.findall(r'(?s)<tr title="Click to View".*?</tr>', page)
    if trs:
        heads = [cell(h) for h in re.findall(r"(?s)<th[^>]*>(.*?)</th>", page)]
        if tuple(heads[: len(HEADERS)]) != HEADERS:
            raise RuntimeError(f"result columns changed: {heads}")
    rows: list[dict[str, Any]] = []
    for tr in trs:
        tds = re.findall(r"(?s)<td[^>]*>(.*?)</td>", tr)
        view = re.search(r"__doPostBack\(&#39;([^&]*btnViewCase)&#39;", tr)
        if len(tds) != len(HEADERS) + 1 or view is None:
            raise RuntimeError(f"a result row has {len(tds)} cells")
        parties = []
        for part in re.split(r"(?i)<br\s*/?>", tds[1]):
            words = cell(part)
            if words[:4] in SIDES and words[4:].strip():
                parties.append({"Name": words[4:].strip(), "Category": SIDES[words[:4]]})
        cat = [cell(x) for x in re.split(r"(?i)<br\s*/?>", tds[2])]
        rows.append(
            {"number": cell(tds[0]), "parties": parties, "category": cat[0],
             "sub": cat[1] if len(cat) > 1 else "", "creditor": cell(tds[3]),
             "debtor": cell(tds[4]), "amount": cell(tds[5]), "opened": us_day(cell(tds[6])),
             "status": cell(tds[7]).upper(), "view": view.group(1)}
        )  # fmt: skip
    return rows, count.group(2) is not None or int(count.group(1)) >= ROW_CAP


def split_amount(v: str) -> tuple[str, str, str | None]:
    """'$950.10 (S - Satisfied - 10/30/2023)' -> ('950.10', 'S - Satisfied', '2023-10-30T...')."""
    m = AMOUNT.match(v)
    if m is None:
        return "", "", None
    return m.group(1).replace(",", ""), m.group(2) or "", us_day(m.group(3)) if m.group(3) else None


def is_plain(group: list[dict[str, Any]]) -> bool:
    """One amount and one disposition on the case: nothing was entered on it after its opening."""
    return len({r["amount"] for r in group}) == 1


def _judgment(filed: str | None, amount: str, debtors: list[str], creditors: list[str],
              labels: set[tuple[str, str | None]]) -> dict[str, Any]:  # fmt: skip
    if len(labels) == 1:
        label, when = next(iter(labels))
    else:
        when = None
        label = "Differs by debtor: " + "; ".join(
            f"{a or 'none'}{' ' + d[:10] if d else ''}"
            for a, d in sorted(labels, key=lambda x: (x[0], x[1] or ""))
        )
    return {
        "CaseJudgmentId": f"{(filed or '')[:10]}:{amount}", "Amount": amount or None,
        "Debtors": [{"Name": n} for n in dict.fromkeys(debtors) if n],
        "Creditors": [{"Name": n} for n in dict.fromkeys(creditors) if n],
        "DispositionCategoryName": label or None, "DispositionDate": when,
    }  # fmt: skip


def judgments_from_rows(group: list[dict[str, Any]]) -> list[dict[str, Any]]:
    amounts = list(dict.fromkeys(split_amount(r["amount"])[0] for r in group))
    return [
        _judgment(group[0]["opened"], a, [r["debtor"] for r in group],
                  [r["creditor"] for r in group],
                  {split_amount(r["amount"])[1:] for r in group
                   if split_amount(r["amount"])[0] == a})
        for a in amounts
    ]  # fmt: skip


def judgments_from_entries(group: list[dict[str, Any]], entries: list[dict[str, Any]],
                           not_notes: tuple[str, ...]) -> list[dict[str, Any]]:  # fmt: skip
    """The case page's entries -> judgments: not a garnishee's, not a writ on an earlier one."""
    printed: dict[str, set[tuple[str, str | None]]] = {}
    for r in group:
        a, label, when = split_amount(r["amount"])
        printed.setdefault(a, set()).add((label, when))
    own: dict[str, set[tuple[str, str | None]]] = {}
    for e in entries:
        if e["disposition"]:
            own.setdefault(e["amount"], set()).add((e["disposition"], e["disposition_date"]))
    found: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for e in entries:
        note = key(e["note"])
        if "GARNISHEE" in key(e["debtor_role"]) or any(w in note for w in not_notes):
            continue
        found.setdefault((e["filed"], e["amount"]), []).append(e)
    out = []
    for (filed, amount), es in sorted(found.items()):
        labels: set[tuple[str, str | None]] = set()
        for e in es:
            if e["disposition"]:
                labels.add((e["disposition"], e["disposition_date"]))
            else:  # the case's, printed beside this amount
                labels |= printed.get(amount, set()) - own.get(amount, set()) or {("", None)}
        j = _judgment(filed, amount, [e["debtor"] for e in es], [e["creditor"] for e in es], labels)
        out.append({**j, "Record": {"FilingDate": filed}})
    return out


def entry_of(j: Mapping[str, Any]) -> dict[str, Any]:
    """One api/Case/Judgments entry cut to what is stored: no contact details or addresses (the
    debtors' addresses are kept apart, as the case's DebtorAddresses)."""
    side: dict[str, tuple[str, str]] = {}
    for k in ("DebtorContact", "CreditorContact"):
        c = j.get(k) or {}
        name = "" if c.get("IsPrivate") else text((c.get("Contact") or {}).get(
            "LastNameFirstFullName") or (c.get("Contact") or {}).get("FullName"))  # fmt: skip
        side[k] = (name, text(c.get("CaseContactCategoryName")))
    amount = money(j.get("Amount"))
    when = day_of(j.get("DispositionDate"))
    return {
        "filed": text(j.get("FilingDate"))[:10] + "T00:00:00",
        "amount": "" if amount is None else str(amount), "note": text(j.get("Notes")),
        "debtor": side["DebtorContact"][0], "debtor_role": side["DebtorContact"][1],
        "creditor": side["CreditorContact"][0],
        "disposition": text(j.get("DispositionCategoryName")),
        "disposition_date": when.isoformat() + "T00:00:00" if when else None,
    }  # fmt: skip


def case_record(group: list[dict[str, Any]], entries: list[dict[str, Any]] | None,
                not_notes: tuple[str, ...]) -> dict[str, Any]:  # fmt: skip
    """One case's listing rows (and its entries, when it was opened) -> countysuite.py's shape."""
    first = group[0]
    judgments = (judgments_from_rows(group) if entries is None
                 else judgments_from_entries(group, entries, not_notes))  # fmt: skip
    parties = [p for i, p in enumerate(first["parties"]) if p not in first["parties"][:i]]
    out = {
        "CaseId": None, "CaseNumber": first["number"], "CategoryName": first["category"],
        "SubCategoryName": first["sub"] or None, "EnteredDate": first["opened"],
        "IsOpen": first["status"] == "OPEN",
        "Participants": parties, "Judgments": judgments,
    }  # fmt: skip
    if entries is not None:
        out["Entries"] = entries
    return out


class CountySuiteListing(CountySuite):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "countysuite_listing.base"
    # 2: debtor addresses of the cases opened (2026-12-31).
    adapter_version: ClassVar[str] = "2"
    access_method: ClassVar[str] = "html"
    config: ClassVar[ListingConfig]

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        super().__init__(client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=180.0, retries=4,
            backoff_s=10.0, post_transport=post_no_redirect,
        ))  # fmt: skip

    def partitions(self) -> Iterator[dict[str, str]]:
        """One per case year (newest first) and block of 1,000 case numbers."""
        for year in range(self.client.now().year, self.config.first_day.year - 1, -1):
            for block in range(self.config.blocks):
                yield {"year": str(year), "block": f"{block:02d}"}

    # -- fetching -------------------------------------------------------------------------
    def _entry(self) -> tuple[str, dict[str, str]]:
        """(the session's address, the search form) from the entry page."""
        resp = self.client.get(self.config.base_url + "Default.aspx")
        page = resp.content.decode("utf-8", errors="replace")
        root = re.search(r'data-root-url="([^"]+)"', page)
        if resp.status != 200 or root is None or not root.group(1).startswith(self.config.base_url):
            raise RuntimeError(f"{self.source_id}: entry page HTTP {resp.status}, no session")
        return root.group(1), form_fields(page)

    def _search(self, root: str, form: Mapping[str, str], prefix: str,
                category: int) -> tuple[str, list[dict[str, Any]], bool]:  # fmt: skip
        fields = {
            **form, P + "txtShowAdvanced": "1", P + "ddlSearchFilter": "CASE_NUMBER",
            P + "txtSearchText": prefix, P + "ddlRequestCategory": str(category),
            P + "chkJudgmentOnly": "on", "__EVENTTARGET": "", "__EVENTARGUMENT": "",
            P + "btnSearch.x": "8", P + "btnSearch.y": "8",
        }  # fmt: skip
        client = self.client
        usual = client.retries, client.timeout_s
        client.retries, client.timeout_s = min(1, usual[0]), min(SEARCH_TIMEOUT_S, usual[1])
        try:
            resp = client.post_form(root + "Default.aspx", fields)
        finally:
            client.retries, client.timeout_s = usual
        page = resp.content.decode("utf-8", errors="replace")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} searching {prefix}")
        try:
            rows, capped = listing_rows(page)
        except RuntimeError as exc:
            raise RuntimeError(f"{self.source_id}: search {prefix}: {exc}") from exc
        want = f"{self.config.case_prefix}-{prefix}"
        return page, [r for r in rows if r["number"].startswith(want)], capped

    def _case_id(self, root: str, page_form: Mapping[str, str], target: str, number: str) -> int:
        resp = self.client.post_form(
            root + "Default.aspx", {**page_form, "__EVENTTARGET": target, "__EVENTARGUMENT": ""}
        )
        where = urllib.parse.parse_qs(
            urllib.parse.urlsplit(resp.content.decode("utf-8", errors="replace")).query
        ) if resp.status in (301, 302, 303) else {}  # fmt: skip
        if where.get("CaseNumber") != [number] or not where.get("CaseID", [""])[0].isdigit():
            raise RuntimeError(f"{self.source_id}: opening {number}: HTTP {resp.status}, no id")
        return int(where["CaseID"][0])

    def _entries(self, root: str, ids: Mapping[int, str]) -> dict[str, list[dict[str, Any]]]:
        """Case number -> its judgment entries, in the case page's own call; the debtors'
        addresses it names go to self._places (case number -> DebtorAddresses)."""
        out: dict[str, list[dict[str, Any]]] = {n: [] for n in ids.values()}
        order = sorted(ids)
        for i in range(0, len(order), IDS_PER_CALL):
            body = json.dumps({"CaseIds": order[i : i + IDS_PER_CALL]}).encode()
            resp = self.client.post_bytes(root + "api/Case/Judgments", body,
                                          {"Content-Type": "application/json"})  # fmt: skip
            if resp.status != 200:
                raise RuntimeError(f"{self.source_id}: HTTP {resp.status} reading judgments")
            for j in json.loads(resp.content)["CaseJudgments"]:
                if j.get("CaseId") in ids:
                    number = ids[j["CaseId"]]
                    out[number].append(entry_of(j))
                    if found := debtor_addresses(j):
                        self._places[number] = merge_addresses(self._places.get(number, []),
                                                               found)  # fmt: skip
        for entries in out.values():
            entries.sort(key=canonical_json)
        return out

    def _open(self, root: str, form: Mapping[str, str], page: str,
              targets: Mapping[str, str]) -> dict[int, str]:  # fmt: skip
        """Case id -> number for the rows to open ({number: the row's link})."""
        if not targets:
            return {}
        state = form_fields(page)
        if len(state.get("__VIEWSTATE", "")) <= BIG_STATE:
            return {self._case_id(root, state, t, n): n for n, t in sorted(targets.items())}
        skip = len(self.config.case_prefix) + 1
        ids: dict[int, str] = {}
        for near in sorted({n[skip:-2] for n in targets}):  # "2018-007": numbers 00700-00799
            near_page, rows, _ = self._search(root, form, near, 0)
            state = form_fields(near_page)
            links = {r["number"]: r["view"] for r in reversed(rows)}
            for n in sorted(t for t in targets if t[skip:-2] == near):
                if n in links:
                    ids[self._case_id(root, state, links[n], n)] = n
        return ids

    def _to_open(self, group: list[dict[str, Any]]) -> bool:
        cat = self.config.categories.get(key(group[0]["category"]))
        if cat is not None and cat.opens_with_judgment:
            return not is_plain(group)
        return self._owed(group)

    @staticmethod
    def _owed(group: list[dict[str, Any]]) -> bool:
        """Some amount on the case is not $0.00."""
        return any(split_amount(r["amount"])[0] not in ("", "0.00") for r in group)

    def _kept(self, category: str) -> bool:
        return not self.excluded(category) and key(category) not in self.config.elsewhere

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: year, block ("07": numbers 07000 to 07999); limit (fixtures: first N cases)."""
        p = request.params
        limit = int(p["limit"]) if p.get("limit") else None
        stem = f"{int(p['year'])}-{p['block']}"
        root, form = self._entry()
        self._places: dict[str, list[dict[str, Any]]] = {}
        cases: dict[str, dict[str, Any]] = {}
        capped: list[str] = []
        unread: list[str] = []
        searches = opened = for_addresses = 0
        no_address: list[str] = []
        for category in self.config.request_categories:
            todo = [stem]
            while todo:
                prefix = todo.pop(0)
                searches += 1
                try:
                    page, rows, full = self._search(root, form, prefix, category)
                except TimeoutError:
                    if len(prefix) < len(stem) + 3:
                        todo.extend(prefix + d for d in "0123456789")
                    else:
                        unread.append(prefix)
                    if len(unread) > MAX_UNREAD:
                        raise
                    root, form = self._entry()  # the unanswered search holds the old session
                    continue
                if full and len(prefix) < len(stem) + 3:
                    todo.extend(prefix + d for d in "0123456789")
                    continue
                if full:
                    capped.append(prefix)
                groups: dict[str, list[dict[str, Any]]] = {}
                for r in rows:
                    old = (r["opened"] or "9999") < self.config.first_day.isoformat()
                    if self._kept(r["category"]) and not old:
                        groups.setdefault(r["number"], []).append(r)
                if limit is not None:
                    groups = dict(sorted(groups.items())[:limit])
                targets = {n: g[0]["view"] for n, g in groups.items() if self._to_open(g)}
                # A plain case is opened too, for its debtors' addresses only: its judgment is
                # still read from the listing.
                plain = {n: g[0]["view"] for n, g in groups.items()
                         if self.config.open_for_addresses and n not in targets
                         and self._owed(g)}  # fmt: skip
                entries = self._entries(root, self._open(root, form, page, targets))
                opened += len(entries)
                if plain:
                    try:
                        found = self._entries(root, self._open(root, form, page, plain))
                        for_addresses += len(found)
                    except (RuntimeError, OSError) as exc:  # TimeoutError is an OSError
                        # Only these cases' addresses are lost: their judgments are the listing's.
                        print(f"{self.source_id}: {prefix}: addresses not read ({exc!r})")
                        no_address.extend(sorted(plain))
                        root, form = self._entry()
                for n, g in groups.items():
                    own = entries.get(n) if n in targets else None
                    cases[n] = case_record(g, own, self.config.not_judgment_notes)
                    if n in self._places:
                        cases[n]["DebtorAddresses"] = self._places[n]
        body = {"day": stem, "searches": searches, "opened": opened, "capped": capped,
                "unread": unread, "cases": [cases[n] for n in sorted(cases)]}  # fmt: skip
        if self.config.open_for_addresses:
            body |= {"opened_for_addresses": for_addresses, "addresses_unread": no_address}
        url = f"{self.config.base_url}Default.aspx?CaseNumber={self.config.case_prefix}-{stem}"
        if limit is not None:
            url += f"&limit={limit}"
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(super().scrub_fixture(content))
        for c in data["cases"]:
            for e in c.get("Entries") or []:
                for side in ("debtor", "creditor"):
                    e[side] = pseudonym("name", e[side]) if e[side] else ""
        return canonical_json(data)

    def health(self) -> HealthReport:
        year = self.client.now().year - 1
        try:
            root, form = self._entry()
            category = self.config.request_categories[0]
            _, rows, _ = self._search(root, form, f"{year}-010", category)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, bool(rows), self.client.now(),
                            f"{len(rows)} judgment rows for {year}-010xx",
                            HEADERS if rows else ())  # fmt: skip


def adapter_for(cfg: ListingConfig) -> type[CountySuiteListing]:
    return type(
        "CountySuiteListing_" + cfg.source_id.replace(".", "_"),
        (CountySuiteListing,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_countysuite_listing_adapters(
    directory: Path = COURTS_DIR,
) -> list[type[CountySuiteListing]]:
    return [adapter_for(load_listing_config(p)) for p in config_paths(directory, PLATFORM)]
