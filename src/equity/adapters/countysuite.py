"""Pennsylvania prothonotaries on CountySuite (Teleosoft): judgments by the day their case opened.

A county's CountySuite public case search (config/courts_state/pa.<county>.civil_judgments.yaml,
platform countysuite) answers its own page's JSON API without a login, key or CAPTCHA:

    POST <base>api/v2/Case/Search   {"StartDate": day, "EndDate": day, "OnlyWithJudgments": true,
                                     "SearchText": "", "MaxRows": ..., "StartRow": ...}

returns every unsealed case opened that day that has a judgment entered on it, with its number,
caption, category (the county's own case type words), opened time, parties (plaintiff,
defendant) and judgments: the amount, debtors, creditors and disposition (e.g. "S - Satisfied")
with its date. Two answer shapes are read: v2 (Lancaster, Dauphin, Butler: judgment "Debtors" and
"Creditors" lists) and v1 (York: one "DebtorName" and "CreditorName" with counts). The search
reports at most SEARCH_CAP cases and ignores times, so a day at the cap (York 2026-04-21: one
bulk filing of municipal tax claims) is searched again with SearchText set to each case-number
stem seen ("2026-MT-"), then that stem plus one more digit, until every search is under the cap.
A number stem not among the first SEARCH_CAP cases is not searched; a prefix still at the cap
after its last digit is a data_issue 'search_capped'.

Some counties run the vendor's older civil portal instead (platform countysuite_portal: Centre,
Lebanon; class CountySuitePortal), whose own page asks

    POST <base>CaseSearch/Search                      cases opened that day, one row per judgment
    POST <base>CivilCourt/Redirect/Case/Judgments     {"CaseIds": [...]}: those cases' judgments

The second answer carries each contact's whole record (address, and identity number fields that
were blank in every record checked, 2026-12-23). Names, sides, filing date, amount, disposition and
each debtor's address (below) are taken from it, in memory: the rest is never written. Judgments
the counties brought over from an older system (Centre and Lebanon before about 2022) often name no
creditor, or no debtor: the case's plaintiff stands for a missing creditor (flagged, as below), and
in the categories a config marks debtor_from_defendant its defendant stands for the debtor of a
money judgment (flagged judgment_debtor_from_defendant); any other missing debtor stays missing.

When the judgment was entered is not in the search answer. A case whose category is itself the
judgment filing (config opens_with_judgment: an MDJ transcript, a confession, a certified copy of
a judgment or lien) gets its judgment the moment it opens, so the case's opened date is the
judgment's. The judgments' own records come from the call the search page itself makes,
POST <base>api/Case/Judgments {"CaseIds": [...]} (PORTAL_BATCH cases a call). For a case not in
an opens_with_judgment category only each record's FilingDate, Amount and disposition are kept.
A site that does not answer that call (HTTP 404) is read one judgment at a time,
GET <base>api/Case/<case>/Judgment/<judgment>, as before, and gives no addresses.

Debtor addresses (all three platforms): the records name each debtor's contact with its
addresses. Of a debtor whose contact is not private, the first current, public address (a
mailing address first, then the primary one) is kept as its street, city, state and ZIP, under
the case's DebtorAddresses, and becomes the debtor party's address. Nothing else of the contact
is kept: no phone, e-mail, identity number or birth date (those fields were blank in every record
checked, 2026-12-31), and no creditor's or other participant's address.

Partitions: one per day the cases opened, first_day through index_lag_days ago. A judgment
entered later on a case opened earlier appears in the earlier day's partition when that
partition is fetched again (a refresh), not before.

Left out (config): domestic relations (divorce, custody, support, protection from abuse;
repo policy), criminal cost and fine judgments (TODO(Brandon), as in.hamilton), sealed cases and
participants marked private.

Rows per kept case: court_case (court pa.<county>.ccp; case_type the county's category,
nature_of_suit its subcategory), party and case_party (plaintiffs, defendants, and each
judgment's debtors and creditors), and per judgment: judgment (principal: the amount), judgment_
detail (court level and entry method by category), judgment_obligor (each debtor),
claim_holder (each creditor: the judgment's own creditors; when it names none, the case's
plaintiffs, with a data_issue 'judgment_creditor_from_plaintiff'), judgment_lien_filing (in the
county's judgment index: 42 Pa.C.S. 4303(a), a judgment of the Court of Common Pleas is a lien
on the debtor's real property in the county once entered and indexed; the filing kind by
category: an MDJ judgment arrives as a transcript, a judgment of another court or agency as a
certified copy) and judgment_event for a disposition the config maps (satisfied, vacated);
a disposition mapped to 'ignore' is a docket step, not an end of the judgment (Butler prints
'JUDGMENT' and 'WRIT OF EXECUTION' there).
"""

from __future__ import annotations

import html
import json
import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient, Response
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PLATFORM = "countysuite"
PORTAL = "countysuite_portal"
COURTS_DIR = CONFIG_DIR / "courts_state"
PAGE_SIZE = 500
# The case search reports at most this many cases ("Total" stops there and later rows come back
# empty), and it filters by date only (times are ignored). A day at the cap is searched again by
# case-number prefix ("2026-MT-", then "2026-MT-0", ...) until every search is under it.
SEARCH_CAP = 2000
NUMBER_STEM = re.compile(r"^(.*?-)\d")
HEALTH_DAY = date(2026, 12, 1)
# The portal's search stops near 2,000 rows without saying so (a year's search: 1,999 rows in
# Centre, 1,998 in Lebanon, 2026-12-23) and wants some search text: "%" matches every case.
PORTAL_CAP = 1900
PORTAL_BATCH = 50
_BREAK = re.compile(r"<[^>]+>")
# The parts of a debtor's address that are kept; the rest of a contact record never is.
ADDRESS_FIELDS = ("Address1", "Address2", "City", "State", "PostalCode")
_ZIP = re.compile(r"^(\d{5})(?:[- ]?\d{4})?$")
# judgment_detail and judgment_lien_filing values a category may set (V0025/V0026 CHECKs).
COURT_LEVELS = ("small_claims", "justice", "municipal", "county", "district", "circuit",
                "superior", "administrative", "other")  # fmt: skip
ENTRY_METHODS = ("default", "consent", "agreed", "summary", "trial", "arbitration_award",
                 "confession", "other", "unknown")  # fmt: skip
FILING_KINDS = ("docketed", "certified_copy", "transcript", "revival")
JUDGMENT_TYPES = ("money", "deficiency", "default", "consent", "other")
EVENTS = ("satisfied", "vacated", "partial_satisfaction", "ignore")
# Participant categories -> case_party.role. "Appellant as Plaintiff" and the like (an MDJ
# appeal) keep the side they stand on.
ROLE_WORDS = (("plaintiff", "plaintiff"), ("defendant", "defendant"))


@dataclass(frozen=True)
class Category:
    """How one of the county's case categories is read."""

    opens_with_judgment: bool = False
    court_level: str = "other"
    entry_method: str = "unknown"
    filing_kind: str = "docketed"
    judgment_type: str = "money"
    # The case's defendant stands for a money judgment's debtor when its record names none
    # (flagged 'judgment_debtor_from_defendant'). Only for categories that are about a debt.
    debtor_from_defendant: bool = False


@dataclass(frozen=True)
class CountySuiteConfig:
    path: Path
    platform: str
    source_id: str
    county: str
    fips: str
    base_url: str
    first_day: date
    index_lag_days: int
    categories: Mapping[str, Category]
    excluded: tuple[str, ...]
    excluded_words: tuple[str, ...]
    excluded_plaintiffs: tuple[str, ...]
    dispositions: Mapping[str, str]
    terms: Mapping[str, Any]


def load_config(path: Path, platform: str = PLATFORM) -> CountySuiteConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    accepted = (PLATFORM, PORTAL) if platform == PLATFORM else (platform,)
    if d.get("platform") not in accepted:
        raise ValueError(f"{path}: platform is not {' or '.join(accepted)}")
    cats: dict[str, Category] = {}
    for name, spec in (d.get("categories") or {}).items():
        c = Category(**(spec or {}))
        if c.court_level not in COURT_LEVELS or c.entry_method not in ENTRY_METHODS:
            raise ValueError(f"{path}: {name!r}: unknown court_level or entry_method")
        if c.filing_kind not in FILING_KINDS or c.judgment_type not in JUDGMENT_TYPES:
            raise ValueError(f"{path}: {name!r}: unknown filing_kind or judgment_type")
        cats[" ".join(str(name).split()).upper()] = c
    disp = {
        " ".join(str(k).split()).upper(): str(v) for k, v in (d.get("dispositions") or {}).items()
    }
    if any(v not in EVENTS for v in disp.values()):
        raise ValueError(f"{path}: dispositions map to {EVENTS}")
    fips = str(d["fips"])
    if not re.fullmatch(r"42\d{3}", fips):
        raise ValueError(f"{path}: fips is a Pennsylvania county code")
    return CountySuiteConfig(
        path=path, platform=str(d["platform"]), source_id=str(d["source_id"]),
        county=str(d["county"]), fips=fips,
        base_url=str(d["base_url"]), first_day=date.fromisoformat(str(d["first_day"])),
        index_lag_days=int(d["index_lag_days"]), categories=cats,
        excluded=tuple(" ".join(str(x).split()).upper() for x in d.get("excluded") or ()),
        excluded_words=tuple(str(x).upper() for x in d.get("excluded_words") or ()),
        excluded_plaintiffs=tuple(str(x).upper() for x in d.get("excluded_plaintiffs") or ()),
        dispositions=disp, terms=d["terms"],
    )  # fmt: skip


def config_paths(directory: Path = COURTS_DIR, platform: str = PLATFORM) -> list[Path]:
    accepted = f"({PLATFORM}|{PORTAL})" if platform == PLATFORM else platform
    rx = re.compile(rf"^platform:\s*{accepted}\s*$", re.MULTILINE)
    return sorted(p for p in directory.glob("*.yaml") if rx.search(p.read_text(encoding="utf-8")))


# -- fields -------------------------------------------------------------------------------
def text(v: Any) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def key(v: Any) -> str:
    return text(v).upper()


def day_of(v: Any) -> date | None:
    """'2026-12-01T16:10:00.0000000' -> date(2026, 12, 1); anything else -> None."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T", text(v))
    if m is None:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def money(v: Any) -> Decimal | None:
    """A JSON amount as cents; missing or negative -> None."""
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


def role_of(category: str) -> str:
    low = category.lower()
    for word, role in ROLE_WORDS:
        if word in low:
            return role
    return "other"


def cut_record(d: Mapping[str, Any]) -> dict[str, Any]:
    """A judgment's own record cut to the four fields stored for its date and end."""
    return {k: d.get(k) for k in ("FilingDate", "Amount", "DispositionCategoryName",
                                  "DispositionDate")}  # fmt: skip


def judgment_names(j: Mapping[str, Any]) -> tuple[list[str], list[str], bool]:
    """(debtors, creditors, cut): v2 lists, else v1 single names; cut when a v1 count says more
    names exist than the answer prints."""
    if "Debtors" in j or "Creditors" in j:
        debtors = [text(x.get("Name")) for x in j.get("Debtors") or [] if text(x.get("Name"))]
        creditors = [text(x.get("Name")) for x in j.get("Creditors") or [] if text(x.get("Name"))]
        return debtors, creditors, False
    debtors = [text(j.get("DebtorName"))] if text(j.get("DebtorName")) else []
    creditors = [text(j.get("CreditorName"))] if text(j.get("CreditorName")) else []
    cut = int(j.get("DebtorCount") or 0) > len(debtors) or int(j.get("CreditorCount") or 0) > len(
        creditors
    )
    return debtors, creditors, cut


def _number(v: Any) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _private(*records: Any) -> bool:
    return any(isinstance(r, dict) and r.get("IsPrivate") for r in records)


def contact_address(contact: Any, wrapper: Any = None) -> dict[str, str | None] | None:
    """A case contact's first current, public address (mailing, then primary), cut to
    ADDRESS_FIELDS; None for a contact marked private at any level (its wrapper, the case
    contact, the contact) or one with no such address."""
    c = contact.get("Contact") if isinstance(contact, dict) else None
    if not isinstance(c, dict) or _private(wrapper, contact, c):
        return None
    usable = [a for a in c.get("ContactAddresses") or [] if isinstance(a, dict)
              and not a.get("EndDate") and isinstance(a.get("Address"), dict)
              and not _private(a, a["Address"])]  # fmt: skip
    usable.sort(
        key=lambda a: (
            not a.get("IsMailing"),
            not a.get("IsPrimary"),
            _number(a.get("Sequence")),
            _number(a.get("ContactAddressId")),
        )
    )
    for a in usable:
        got = {k: text(a["Address"].get(k)) or None for k in ADDRESS_FIELDS}
        if got["Address1"] or got["City"] or got["PostalCode"]:
            return got
    return None


def debtor_addresses(r: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One api/Case/Judgments record's debtors that have an address: ContactId, Name and the
    ADDRESS_FIELDS of each, nothing else. A garnishee (the debtor's bank or employer, which the
    record files under the debtor's side) is not a debtor."""
    contacts: list[tuple[Any, Any]] = [(r.get("DebtorContact"), None)]
    for x in r.get("Participants") or []:
        if isinstance(x, dict) and key(x.get("Role")) == "DEBTOR":
            contacts.append((x.get("CaseContact"), x))
    out: list[dict[str, Any]] = []
    for contact, wrapper in contacts:
        if not isinstance(contact, dict):
            continue
        if any("GARNISHEE" in key(c.get("CaseContactCategoryName"))
               for c in (contact, wrapper) if isinstance(c, dict)):  # fmt: skip
            continue
        name, addr = portal_name(contact), contact_address(contact, wrapper)
        if name and addr:
            cid = contact.get("ContactId") or (contact.get("Contact") or {}).get("ContactId")
            entry = {"ContactId": cid, "Name": name, **addr}
            if entry not in out:
                out.append(entry)
    return out


def merge_addresses(into: list[dict[str, Any]], more: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A case's DebtorAddresses with more added, each entry once, in a fixed order."""
    seen = {canonical_json(e) for e in into}
    out = list(into) + [e for e in more if canonical_json(e) not in seen]
    return sorted(out, key=canonical_json)


def address_row(entry: Mapping[str, Any]) -> dict[str, Any] | None:
    """A DebtorAddresses entry as an address row: Address2 joins a street line Address1 starts
    (alone it names no street); a state that is not a two-letter code is left out."""
    line1 = text(entry.get("Address1"))
    street = " ".join(x for x in (line1, text(entry.get("Address2"))) if x) if line1 else ""
    m = _ZIP.match(text(entry.get("PostalCode")))
    state = text(entry.get("State")).upper()
    return normalized_address(street or None, text(entry.get("City")) or None,
                              state if re.fullmatch(r"[A-Z]{2}", state) else None,
                              m.group(1) if m else None)  # fmt: skip


class CountySuite(Adapter):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "countysuite.base"
    # 2: debtor addresses (2026-12-31).
    adapter_version: ClassVar[str] = "2"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = ("Name", "CompanyName", "CaseCaption", "DebtorName",
                                             "CreditorName", "Address1", "Address2")  # fmt: skip
    config: ClassVar[CountySuiteConfig]

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=120.0, retries=4,
            backoff_s=10.0,
        )  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": self.config.fips,
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def partitions(self) -> Iterator[dict[str, str]]:
        """One partition per day cases opened, first_day through index_lag_days ago."""
        last = self.client.now().astimezone(UTC).date() - timedelta(days=self.config.index_lag_days)
        day = self.config.first_day
        while day <= last:
            yield {"day": day.isoformat()}
            day += timedelta(days=1)

    def _post(self, url: str, body: Mapping[str, Any]) -> Response:
        data = json.dumps(body, sort_keys=True).encode()
        return self.client._send(
            url, lambda h: self.client.post_transport(
                url, {**h, "Content-Type": "application/json"}, data, self.client.timeout_s),
        )  # fmt: skip

    def search(self, day: date, start: int, text: str = "") -> dict[str, Any]:
        stamp = day.isoformat()
        body = {
            "SearchText": text, "SearchType": "Auto", "StartDate": f"{stamp}T00:00:00",
            "EndDate": f"{stamp}T23:59:59", "RequestCategoryId": None, "ContactCategoryId": None,
            "OnlyWithJudgments": True, "IncludeAttorneys": False, "UseLeadingWildcard": True,
            "LimitToMostRecent": False, "MaxRows": PAGE_SIZE, "StartRow": start,
        }  # fmt: skip
        resp = self._post(self.config.base_url + "api/v2/Case/Search", body)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} searching {stamp}")
        try:
            data = json.loads(resp.content)
        except ValueError as exc:
            raise RuntimeError(f"{self.source_id}: search {stamp} is not JSON") from exc
        if not isinstance(data, dict) or not isinstance(data.get("Items"), list):
            raise RuntimeError(f"{self.source_id}: search {stamp} has no Items")
        return data

    def _listing(self, day: date, prefix: str,
                 limit: int | None) -> tuple[int, int, list[dict[str, Any]]]:  # fmt: skip
        """Every page of one search: (reported total, pages read, items)."""
        first = self.search(day, 0, prefix)
        total = int(first.get("TotalAvailable") or first.get("Total") or 0)
        items: list[dict[str, Any]] = list(first["Items"])
        pages = 1
        for page in range(1, math.ceil(min(total, SEARCH_CAP) / PAGE_SIZE)):
            if limit is not None and len(items) >= limit:
                break
            more = self.search(day, page * PAGE_SIZE, prefix)["Items"]
            pages += 1
            items.extend(more)
            if not more:
                break
        return total, pages, items

    def judgment_record(self, case_id: Any, judgment_id: Any) -> dict[str, Any]:
        """A judgment's own record, cut to its filing date, amount and disposition."""
        url = f"{self.config.base_url}api/Case/{int(case_id)}/Judgment/{int(judgment_id)}"
        resp = self.client.get(url)
        if resp.status != 200:
            return {"error": f"HTTP {resp.status}"}
        try:
            d = json.loads(resp.content)
        except ValueError:
            return {"error": "not JSON"}
        return cut_record(d)

    def case_judgments(self, case_ids: list[int]) -> list[dict[str, Any]] | None:
        """Every judgment record of these cases, by the search page's own call (PORTAL_BATCH
        cases a call); None when the site does not answer that call (HTTP 404) for any of them."""
        out: list[dict[str, Any]] = []
        for i in range(0, len(case_ids), PORTAL_BATCH):
            resp = self._post(self.config.base_url + "api/Case/Judgments",
                              {"CaseIds": case_ids[i : i + PORTAL_BATCH]})  # fmt: skip
            if resp.status == 404:
                return None  # the whole day is read one judgment at a time
            if resp.status != 200:
                raise RuntimeError(f"{self.source_id}: HTTP {resp.status} reading judgments")
            try:
                data = json.loads(resp.content)
            except ValueError as exc:
                raise RuntimeError(f"{self.source_id}: judgments answer is not JSON") from exc
            if not isinstance(data, dict) or not isinstance(data.get("CaseJudgments"), list):
                raise RuntimeError(f"{self.source_id}: judgments answer has no CaseJudgments")
            out.extend(r for r in data["CaseJudgments"] if isinstance(r, dict))
        return out

    def excluded(self, category: str) -> bool:
        k = key(category)
        return k in self.config.excluded or any(w in k for w in self.config.excluded_words)

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: day (cases opened that day); limit (fixtures: the first N kept cases)."""
        p = request.params
        day = date.fromisoformat(p["day"])
        limit = int(p["limit"]) if p.get("limit") else None
        total, pages, items = self._listing(day, "", limit)
        capped: list[str] = []
        if total >= SEARCH_CAP and limit is None:
            found = {it.get("CaseId"): it for it in items}
            longest = max((len(text(it.get("CaseNumber"))) for it in items), default=0)
            todo = sorted({m.group(1) for it in items
                           if (m := NUMBER_STEM.match(text(it.get("CaseNumber"))))})  # fmt: skip
            while todo:
                prefix = todo.pop(0)
                n, more_pages, more = self._listing(day, prefix, None)
                pages += more_pages
                found.update((it.get("CaseId"), it) for it in more)
                if n >= SEARCH_CAP:
                    if len(prefix) < longest:
                        todo.extend(prefix + d for d in "0123456789")
                    else:
                        capped.append(prefix)
            items = list(found.values())
        kept: list[dict[str, Any]] = []
        hidden: dict[int, set[Any]] = {}  # case -> contact ids the search marks private
        for it in sorted(
            items, key=lambda i: (text(i.get("CaseNumber")), int(i.get("CaseId") or 0))
        ):
            if it.get("IsSealed") or self.excluded(text(it.get("CategoryName"))):
                continue
            hidden[int(it.get("CaseId") or 0)] = {
                x.get("ContactId") for x in it.get("Participants") or [] if x.get("IsPrivate")
            }
            it = {**it, "Participants": [x for x in it.get("Participants") or []
                                         if not x.get("IsPrivate")]}  # fmt: skip
            kept.append(it)
        if limit is not None:
            kept = kept[:limit]
        ids = [int(it["CaseId"]) for it in kept
               if it.get("Judgments") and it.get("CaseId") is not None]  # fmt: skip
        answer = self.case_judgments(ids) if ids else []
        by_judgment = {str(r.get("CaseJudgmentId")): r for r in answer or []}
        by_case: dict[int, list[dict[str, Any]]] = {}
        for r in answer or []:
            if r.get("CaseId") is not None:
                by_case.setdefault(int(r["CaseId"]), []).append(r)
        records: dict[str, dict[str, Any]] = {}
        for n, it in enumerate(kept):
            places: list[dict[str, Any]] = []
            case_id = int(it.get("CaseId") or 0)
            for r in by_case.get(case_id, []):
                shown = [
                    e
                    for e in debtor_addresses(r)
                    if e["ContactId"] is None or e["ContactId"] not in hidden[case_id]
                ]
                places = merge_addresses(places, shown)
            if places:
                kept[n] = it = {**it, "DebtorAddresses": places}
            cat = self.config.categories.get(key(it.get("CategoryName")), Category())
            if cat.opens_with_judgment:
                continue
            for j in it.get("Judgments") or []:
                jid = j.get("CaseJudgmentId")
                if jid is None:
                    continue
                if answer is not None and str(jid) in by_judgment:
                    records[str(jid)] = cut_record(by_judgment[str(jid)])
                else:  # no batch call, or a judgment its answer left out
                    records[str(jid)] = self.judgment_record(it["CaseId"], jid)
        url = f"{self.config.base_url}api/v2/Case/Search?day={day.isoformat()}"
        if limit is not None:
            url += f"&limit={limit}"
        body = {"day": day.isoformat(), "total": total, "pages": pages, "listed": len(items),
                "capped": capped, "cases": kept, "judgment_records": records}  # fmt: skip
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for it in data.get("cases") or []:
            names: dict[str, str] = {}

            def swap(v: Any, names: dict[str, str] = names) -> Any:
                if not isinstance(v, str) or not v.strip():
                    return v
                names.setdefault(v, pseudonym("name", v))
                return names[v]

            for x in it.get("Participants") or []:
                x["Name"], x["CompanyName"] = swap(x.get("Name")), swap(x.get("CompanyName"))
            for j in it.get("Judgments") or []:
                for side in ("Debtors", "Creditors"):
                    for x in j.get(side) or []:
                        x["Name"] = swap(x.get("Name"))
                for f in ("DebtorName", "CreditorName"):
                    if f in j:
                        j[f] = swap(j.get(f))
            for e in it.get("DebtorAddresses") or []:
                e["Name"] = swap(e.get("Name"))
                if e.get("Address1"):
                    e["Address1"] = pseudonym("address", e["Address1"])
                if e.get("Address2"):
                    e["Address2"] = None
                if e.get("City"):
                    e["City"] = "TESTVILLE"
                if e.get("PostalCode"):
                    e["PostalCode"] = "00000"
            it["CaseCaption"] = "TESTOWNER V TESTOWNER"
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            data = self.search(HEALTH_DAY, 0)
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        n = len(data["Items"])
        shape = tuple(sorted(data["Items"][0])) if n else ()
        return HealthReport(self.source_id, n > 0, self.client.now(),
                            f"{n} judgment cases opened {HEALTH_DAY}", shape)  # fmt: skip

    # -- normalizing ----------------------------------------------------------------------
    def case_uid(self, number: str) -> str:
        return f"pa.{self.config.county.lower()}:{number}"

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        records: Mapping[str, Mapping[str, Any]] = data.get("judgment_records") or {}
        gaps = {"capped": "search_capped", "unread": "search_unanswered",
                "addresses_unread": "debtor_addresses_unread"}  # fmt: skip
        day = {"day": data.get("day")} | {k: data[k] for k in gaps if data.get(k)}
        if len(day) > 1:
            ctx = RecordContext(fetched, self.config.fips, f"day-{data.get('day')}",
                                "countysuite_day", day)  # fmt: skip
            yield ctx.source_record()
            for k in (k for k in gaps if k in day):
                yield ctx.fact("data_issue", issue_code=gaps[k], target_table="court_case",
                               detail={"day": day["day"], k: day[k]})  # fmt: skip
        for it in data.get("cases") or []:
            number = text(it.get("CaseNumber"))
            if number:
                yield from self._case(fetched, it, number, records)

    def _case(self, fetched: Fetched, it: Mapping[str, Any], number: str,
              records: Mapping[str, Mapping[str, Any]]) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        uid = self.case_uid(number)
        category = text(it.get("CategoryName"))
        cat = cfg.categories.get(key(category), Category())
        opened = day_of(it.get("EnteredDate"))
        ctx = RecordContext(fetched, cfg.fips, number, "countysuite_case", it)
        yield ctx.source_record()
        yield ctx.fact(
            "court_case", case_uid=uid, court_id=f"pa.{cfg.county.lower()}.ccp",
            case_number_raw=number, case_number_norm=number, case_type=category or None,
            nature_of_suit=text(it.get("SubCategoryName")) or None, filed_on=opened,
            closed_on=None, status=("open" if it.get("IsOpen") else "closed"),
        )  # fmt: skip
        if key(category) not in cfg.categories:
            yield ctx.fact("data_issue", issue_code="case_category_unmapped",
                           target_table="court_case",
                           detail={"case_uid": uid, "category": category})  # fmt: skip
        parties: dict[tuple[str, str], str] = {}
        plaintiffs: list[str] = []
        defendants: list[str] = []
        for x in it.get("Participants") or []:
            name = text(x.get("Name"))
            role = role_of(text(x.get("Category")))
            if name and clean(name) and not x.get("IsWithdrawn"):
                parties.setdefault((role, clean(name)), name)
                if role == "plaintiff":
                    plaintiffs.append(name)
                elif role == "defendant":
                    defendants.append(name)
        judgments: list[tuple[Mapping[str, Any], list[str], list[str], bool, bool]] = []
        for j in it.get("Judgments") or []:
            debtors, creditors, cut = judgment_names(j)
            if not debtors and cat.debtor_from_defendant and money(j.get("Amount")):
                debtors = list(dict.fromkeys(defendants))
                if debtors:
                    detail = {"judgment_uid": f"{uid}:J{j.get('CaseJudgmentId')}"}
                    yield ctx.fact("data_issue", issue_code="judgment_debtor_from_defendant",
                                   target_table="judgment_obligor", detail=detail)  # fmt: skip
            from_plaintiff = not creditors
            if from_plaintiff:
                creditors = list(dict.fromkeys(plaintiffs))
            for n in debtors:
                parties.setdefault(("debtor", clean(n)), n)
            for n in creditors:
                parties.setdefault(("creditor", clean(n)), n)
            judgments.append((j, debtors, creditors, cut, from_plaintiff))
        places = self._debtor_places(it, judgments)
        for (role, ck), name in sorted(parties.items()):
            if ck:
                yield from self._party(
                    ctx, uid, role, name, places.get(ck) if role == "debtor" else None
                )
        for j, debtors, creditors, cut, from_plaintiff in judgments:
            yield from self._judgment(ctx, uid, cat, opened, j, debtors, creditors, cut,
                                      from_plaintiff, records)  # fmt: skip

    def _judgment(self, ctx: RecordContext, uid: str, cat: Category, opened: date | None,
                  j: Mapping[str, Any], debtors: list[str], creditors: list[str], cut: bool,
                  from_plaintiff: bool,
                  records: Mapping[str, Mapping[str, Any]]) -> Iterator[NormalizedRow]:  # fmt: skip
        cfg = self.config
        jid_raw = j.get("CaseJudgmentId")
        if jid_raw is None:
            return
        jid = f"{uid}:J{jid_raw}"
        # countysuite_listing.py carries a judgment's record inside it, with its own filing date.
        rec = j.get("Record") or records.get(str(jid_raw)) or {}
        amount = money(rec.get("Amount")) if "Amount" in rec else money(j.get("Amount"))
        own_date = not cat.opens_with_judgment or j.get("Record") is not None
        entered = day_of(rec.get("FilingDate")) if own_date else opened
        if entered is None:
            yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                           target_table="judgment",
                           detail={"judgment_uid": jid, "record": rec.get("error")})  # fmt: skip
            return
        if cut:
            yield ctx.fact("data_issue", issue_code="judgment_names_cut", target_table="party",
                           detail={"judgment_uid": jid})  # fmt: skip
        if from_plaintiff and creditors:
            yield ctx.fact("data_issue", issue_code="judgment_creditor_from_plaintiff",
                           target_table="claim_holder", detail={"judgment_uid": jid})  # fmt: skip
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
            principal=amount or None, interest=None, costs=None, rate=None,
            judgment_type=cat.judgment_type, lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=cat.entry_method,
            court_level=cat.court_level, service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for name in sorted({clean(n): n for n in debtors if clean(n)}.values()):
            yield ctx.fact("judgment_obligor", judgment_uid=jid,
                           party_id=stable_id(self.source_id, uid, "debtor", clean(name)),
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for name in sorted({clean(n): n for n in creditors if clean(n)}.values()):
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment",
                holder_party_id=stable_id(self.source_id, uid, "creditor", clean(name)),
                holder_type="original_creditor", held_from=entered, via="original",
                via_uid=None, attorney_party_id=None,
            )  # fmt: skip
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=cfg.fips, venue="court",
            filing_kind=cat.filing_kind, filed_on=entered, instrument_uid=None,
            index_reference=f"{cfg.county} County Prothonotary {uid.split(':', 1)[1]}",
        )  # fmt: skip
        label = text(rec.get("DispositionCategoryName") if "DispositionCategoryName" in rec
                     else j.get("DispositionCategoryName"))  # fmt: skip
        when = day_of(rec.get("DispositionDate") if "DispositionDate" in rec
                      else j.get("DispositionDate"))  # fmt: skip
        if label:
            event = cfg.dispositions.get(label.upper())
            if event == "ignore":
                return
            if event is None or when is None:
                yield ctx.fact("data_issue", issue_code="judgment_disposition_unmapped",
                               target_table="judgment_event",
                               detail={"judgment_uid": jid, "disposition": label,
                                       "dated": when is not None})  # fmt: skip
            else:
                yield ctx.fact("judgment_event", judgment_uid=jid, event=event, event_date=when,
                               amount=None)  # fmt: skip

    @staticmethod
    def _debtor_places(
        it: Mapping[str, Any],
        judgments: list[tuple[Mapping[str, Any], list[str], list[str], bool, bool]],
    ) -> dict[str, Mapping[str, Any]]:
        """clean(debtor name) -> its DebtorAddresses entry: by the contact id the judgment
        names it with, else by its name."""
        known = [e for e in it.get("DebtorAddresses") or [] if isinstance(e, dict)]
        by_id = {e["ContactId"]: e for e in known if e.get("ContactId") is not None}
        by_name = {clean(text(e.get("Name"))): e for e in known if clean(text(e.get("Name")))}
        out: dict[str, Mapping[str, Any]] = {}
        for j, debtors, _, _, _ in judgments:
            pairs = [(x.get("ContactId"), text(x.get("Name"))) for x in j.get("Debtors") or []
                     if isinstance(x, dict)]  # fmt: skip
            pairs.append((j.get("DebtorContactId"), text(j.get("DebtorName"))))
            named = {clean(n) for cid, n in pairs if n and cid is not None}
            for cid, name in pairs:
                if name and clean(name) and cid is not None and cid in by_id:
                    out.setdefault(clean(name), by_id[cid])
            # A debtor the judgment names by contact id is matched by that id only.
            for name in debtors:
                if clean(name) not in named and clean(name) in by_name:
                    out.setdefault(clean(name), by_name[clean(name)])
        return out

    def _party(self, ctx: RecordContext, uid: str, role: str, name: str,
               place: Mapping[str, Any] | None = None) -> Iterator[NormalizedRow]:  # fmt: skip
        nc = classify(name)
        party_id = stable_id(self.source_id, uid, role, clean(name))
        addr = address_row(place) if place is not None else None
        if addr is not None:
            yield NormalizedRow("address", addr)
        yield ctx.fact(
            "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=None if addr is None else addr["address_id"],
        )  # fmt: skip
        yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)


def portal_day(v: Any) -> str | None:
    """'11/02/2026' -> '2026-11-02T00:00:00' (the shape day_of reads); anything else -> None."""
    m = re.match(r"^(\d{2})/(\d{2})/(\d{4})", text(v))
    return f"{m.group(3)}-{m.group(1)}-{m.group(2)}T00:00:00" if m else None


def portal_name(contact: Any) -> str:
    """'SMITH, JOHN A' or a company's name ('ACME LLC,' in the portal) from a contact record."""
    c = contact.get("Contact") if isinstance(contact, dict) else None
    if not isinstance(c, dict) or contact.get("IsPrivate"):
        return ""
    return text(c.get("LastNameFirstFullName") or c.get("FullName")).strip(" ,")


def portal_participants(v: Any) -> list[dict[str, str]]:
    """'Pla: ACME LLC,</br>Def: SMITH, JOHN' -> the two sides, as the public search names them."""
    out = []
    for part in _BREAK.split(str(v or "")):
        side, _, name = part.partition(":")
        category = {"PLA": "Plaintiff", "DEF": "Defendant"}.get(side.strip().upper())
        if category and text(name).strip(" ,"):
            out.append({"Name": html.unescape(text(name)).strip(" ,"), "Category": category})
    return out


def portal_judgment(r: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """A judgment's record cut to (its search shape, its own record's shape)."""
    names: dict[str, list[dict[str, str]]] = {"DEBTOR": [], "CREDITOR": []}
    firsts = (("DEBTOR", r.get("DebtorContact")), ("CREDITOR", r.get("CreditorContact")))
    others = ((key(x.get("Role")), x.get("CaseContact")) for x in r.get("Participants") or [])
    for role, contact in (*firsts, *others):
        name = portal_name(contact)
        if role in names and name and {"Name": name} not in names[role]:
            names[role].append({"Name": name})
    short = {"CaseJudgmentId": r.get("CaseJudgmentId"), "Amount": r.get("Amount"),
             "Debtors": names["DEBTOR"], "Creditors": names["CREDITOR"]}  # fmt: skip
    return short, {k: r.get(k) for k in ("FilingDate", "Amount", "DispositionCategoryName",
                                         "DispositionDate")}  # fmt: skip


class CountySuitePortal(CountySuite):
    """The older civil portal: fetch() turns its two answers into the public search's shape."""

    def _ask(self, path: str, body: Mapping[str, Any], field: str) -> list[dict[str, Any]]:
        resp = self._post(self.config.base_url + path, body)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} from {path}")
        try:
            data = json.loads(resp.content)
        except ValueError as exc:
            raise RuntimeError(f"{self.source_id}: {path} is not JSON") from exc
        if not isinstance(data, dict) or not isinstance(data.get(field), list):
            raise RuntimeError(f"{self.source_id}: {path} has no {field}")
        return list(data[field])

    def search(self, day: date, start: int = 0, text: str = "%") -> dict[str, Any]:
        rows = self._ask("CaseSearch/Search", {
            "caseSearchType": "CaseNumber", "userSearchString": text, "isJudgments": True,
            "startDate": day.isoformat(), "endDate": day.isoformat(), "requestCategories": [],
            "caseContactCategories": [], "includeAttorneysInSearch": False,
        }, "caseSearchDTOs")  # fmt: skip
        return {"Items": rows}

    def fetch(self, request: FetchRequest) -> Fetched:
        p = request.params
        day = date.fromisoformat(p["day"])
        limit = int(p["limit"]) if p.get("limit") else None
        rows = self.search(day)["Items"]
        cases: dict[int, dict[str, Any]] = {}
        for r in sorted(rows, key=lambda r: (text(r.get("caseNumber")), int(r["caseId"]))):
            names = [text(html.unescape(x)) for x in _BREAK.split(str(r["caseCategoryName"] or ""))]
            category, subs = names[0], [x for x in names[1:] if x]
            if (
                int(r["caseId"]) in cases
                or self.excluded(" ".join(names))
                or self.excluded(category)
            ):
                continue
            sides = portal_participants(r.get("caseParticipants"))
            if any(w in key(x["Name"]) for x in sides if x["Category"] == "Plaintiff"
                   for w in self.config.excluded_plaintiffs):  # fmt: skip
                continue
            cases[int(r["caseId"])] = {
                "CaseId": int(r["caseId"]), "CaseNumber": r.get("caseNumber"),
                "CategoryName": category, "SubCategoryName": subs[0] if subs else None,
                "EnteredDate": portal_day(r.get("opened")),
                "IsOpen": key(r.get("status")).startswith("OPEN"),
                "Participants": sides, "Judgments": [],
            }  # fmt: skip
        ids = list(cases)[:limit]
        records: dict[str, dict[str, Any]] = {}
        for i in range(0, len(ids), PORTAL_BATCH):
            batch = {"CaseIds": ids[i : i + PORTAL_BATCH]}
            for r in self._ask("CivilCourt/Redirect/Case/Judgments", batch, "CaseJudgments"):
                short, record = portal_judgment(r)
                case = cases[int(r["CaseId"])]
                case["Judgments"].append(short)
                records[str(short["CaseJudgmentId"])] = record
                if found := debtor_addresses(r):
                    case["DebtorAddresses"] = merge_addresses(case.get("DebtorAddresses") or [],
                                                              found)  # fmt: skip
        if empty := [cases[i]["CaseNumber"] for i in ids if not cases[i]["Judgments"]]:
            raise RuntimeError(f"{self.source_id}: {day}: no judgment record for {empty}")
        url = f"{self.config.base_url}CaseSearch/Search?day={day.isoformat()}"
        if limit is not None:
            url += f"&limit={limit}"
        body = {"day": day.isoformat(), "total": len(rows), "pages": 1,
                "listed": len({r["caseId"] for r in rows}),
                "capped": ["%"] if len(rows) >= PORTAL_CAP else [],
                "cases": [cases[i] for i in ids], "judgment_records": records}  # fmt: skip
        return Fetched(self.source_id, url, self.client.now(), 200, canonical_json(body),
                       "application/json")  # fmt: skip


def adapter_for(cfg: CountySuiteConfig) -> type[CountySuite]:
    return type(
        "CountySuite_" + cfg.source_id.replace(".", "_"),
        (CountySuitePortal if cfg.platform == PORTAL else CountySuite,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )


def all_countysuite_adapters(directory: Path = COURTS_DIR) -> list[type[CountySuite]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
