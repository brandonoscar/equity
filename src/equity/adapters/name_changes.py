"""Dated business name changes from two state registries' open-data filing histories, stored
as printed (old name when the record prints it, new name, date, filing id).

  co.sos.name_changes  Colorado Department of State, "Business Entity Transaction History"
                       (data.colorado.gov casm-dbbj, Public Domain): every filing an entity
                       made with the Secretary of State. Kept: the filings that change or
                       correct the entity name, i.e. the filing type (`historydes`) is one of
                       CO_NAME_FILINGS, or the comment says "change of entity name", "changed
                       entity name" or "correction of entity name". The new name is the
                       filing's `name` (the name the filing printed, after it). The old name
                       is printed on 'Entity Name Change' rows (the comment) and in comments
                       reading "Change of entity name from <old>"; elsewhere it is not
                       printed. Filing id: `transactionid` ("Not Indexed" on some old rows).
                       Date: `effectivedate`, else `receiveddate`; filed: `receiveddate`.
  ct.sos.name_changes  Connecticut Business Registry - Name Change History (data.ct.gov
                       enwv-52we, Public Domain): `unique_key` (the Business Master id, the
                       key of ct.sos.business), `business_name_old`, `business_name_new` and
                       `name_change_date` (when the new name went into effect). No filing id.

The entity id (`sos_id`) is the registry's own, the same as co.sos.business and
ct.sos.business, so a name joins the entity. Rows per entity, its changes in date order
(then filing date, filing id):

  business   status 'name change: new name': name = the new name as printed, valid_from = the
             change date, status_date = the filing date (CT: the change date), valid_to and
             formed_on empty. One per entity and day (the table's key): of several changes
             filed for one day the last in filing order is kept, the others are data issues.
  business   status 'name change: old name', for the entity's earliest change only and only
             when that change prints the old name: name = the old name as printed,
             valid_to = the change date, valid_from = the entity's formation date as the
             state's master registry prints it (CO 4ykn-tg5h `entityformdate`, CT n7gp-d28j
             `date_registration`, read for the same ids), i.e. the name before the earliest
             change listed is read as the name from formation. No row when the master prints
             no formation date or one on or after the change.
  data_issue name_change_missing_fields (no id, new name or date), name_change_after_read (a
             change dated after the day it was read: a future effective date), name_change_
             same_day (a change superseded by a later one of the same day; detail holds its
             names), name_change_old_name_differs (a later change prints an old name other than
             the previous change's new name; detail holds both, as printed).

A later change's printed old name is the previous change's new name (or a data issue says
otherwise), so the name history is the entity's name rows ordered by valid_from. Nothing is
inferred about why a name changed. Partitions are ranges of the entity id (keyset paging over
the distinct ids of the filtered rows, PLAN_KEYS ids each), so an entity's changes are read
together.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.socrata import SocrataQuery, fetch_all, quote
from equity.matching.orgs import classify

PLAN_KEYS = 25_000
MASTER_BATCH = 300
NEW = "name change: new name"
OLD = "name change: old name"
STATUSES = (NEW, OLD)

CO_NAME_FILINGS = (
    "Entity Name Change",
    "Statement of Change Changing the Entity Name",
    "Statement of Change Changing the True Name",
    "Statement of Correction Correcting the Entity Name",
    "Statement of Correction Correcting the True Name",
)
CO_COMMENT_PHRASES = ("CHANGE OF ENTITY NAME", "CHANGED ENTITY NAME", "CORRECTION OF ENTITY NAME")
CO_FROM = re.compile(r"change of entity name from\s+(.+)$", re.IGNORECASE)


def _text(value: Any) -> str | None:
    if value is None:
        return None
    s = " ".join(str(value).split())
    return s or None


def _day(value: Any) -> date | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def co_old_name(row: Mapping[str, Any]) -> str | None:
    """The old name a Colorado filing prints: an 'Entity Name Change' row's comment, or the
    text after 'Change of entity name from' in any comment; trailing semicolons dropped."""
    comment = _text(row.get("comment"))
    if comment is None:
        return None
    if _text(row.get("historydes")) == "Entity Name Change":
        old = comment
    elif m := CO_FROM.search(comment):
        old = m.group(1)
    else:
        return None
    return _text(old.rstrip("; ")) or None


def ct_old_name(row: Mapping[str, Any]) -> str | None:
    return _text(row.get("business_name_old"))


@dataclass(frozen=True)
class NameChangeSpec:
    source_id: str
    state: str
    jurisdiction: str
    portal: str
    dataset: str
    key: str  # the entity id column (the registry's id)
    new_name: str
    old_name: Callable[[Mapping[str, Any]], str | None]
    date: str  # the date the name took effect
    filed: str | None  # the filing date (status_date); None: the change date
    filing_id: str | None
    filter: str  # SoQL: the rows that are name changes
    master_dataset: str
    master_key: str
    master_key_is_number: bool
    master_formed: str
    terms_url: str
    terms_summary: str
    checked_on: str
    record_type: str


CO = NameChangeSpec(
    source_id="co.sos.name_changes", state="CO", jurisdiction="08",
    portal="https://data.colorado.gov", dataset="casm-dbbj", key="entityid", new_name="name",
    old_name=co_old_name, date="effectivedate", filed="receiveddate", filing_id="transactionid",
    filter="(historydes in (" + ", ".join(quote(t) for t in CO_NAME_FILINGS) + ") OR "
    + " OR ".join(f"upper(comment) like '%{p}%'" for p in CO_COMMENT_PHRASES) + ")",
    master_dataset="4ykn-tg5h", master_key="entityid", master_key_is_number=True,
    master_formed="entityformdate",
    terms_url="https://data.colorado.gov/Business/Business-Entity-Transaction-History/casm-dbbj",
    terms_summary="Public Domain (dataset license field).", checked_on="2026-12-15",
    record_type="co_name_filing",
)  # fmt: skip
CT = NameChangeSpec(
    source_id="ct.sos.name_changes", state="CT", jurisdiction="09",
    portal="https://data.ct.gov", dataset="enwv-52we", key="unique_key",
    new_name="business_name_new", old_name=ct_old_name, date="name_change_date", filed=None,
    filing_id=None, filter="unique_key IS NOT NULL", master_dataset="n7gp-d28j",
    master_key="id", master_key_is_number=False, master_formed="date_registration",
    terms_url="https://data.ct.gov/Business/Connecticut-Business-Registry-Name-Change-History/enwv-52we",
    terms_summary="Public Domain (dataset license field).", checked_on="2026-12-15",
    record_type="ct_name_change",
)  # fmt: skip


@dataclass(frozen=True)
class Change:
    row: dict[str, Any]
    new_name: str | None
    old_name: str | None
    on: date | None
    filed: date | None
    filing_id: str | None


def _order(c: Change) -> tuple[date, date, str, bytes]:
    """Date order: change date, filing date, filing id, then the row itself."""
    return (c.on or date.min, c.filed or date.min, c.filing_id or "", canonical_json(c.row))


class NameChangesAdapter(Adapter):
    access_method: ClassVar[str] = "api"
    adapter_version: ClassVar[str] = "1"
    spec: ClassVar[NameChangeSpec]
    pii_fields: ClassVar[tuple[str, ...]] = ()

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        s = self.spec
        return {
            "source_id": s.source_id,
            "kind": "sos",
            "jurisdiction": s.jurisdiction,
            "access_method": self.access_method,
            "base_url": f"{s.portal}/resource/{s.dataset}.json",
            "terms_url": s.terms_url,
            "terms_summary": s.terms_summary,
            "terms_checked_on": s.checked_on,
            "robots_checked_on": s.checked_on,
            "cost_model": "free",
        }

    @classmethod
    def change_targets(cls) -> tuple[tuple[str, str], ...] | None:
        s = cls.spec
        return (("socrata", f"{s.portal}/api/views/{s.dataset}.json"),
                ("socrata", f"{s.portal}/api/views/{s.master_dataset}.json"))  # fmt: skip

    def partitions(self) -> Iterator[dict[str, str]]:
        """Keyset paging over the sorted distinct entity ids of the name-change rows."""
        s = self.spec
        firsts: list[str] = []
        last: str | None = None
        while True:
            where = s.filter + (f" AND {s.key} > {quote(last)}" if last is not None else "")
            q = SocrataQuery(s.portal, s.dataset, where, (s.key,), PLAN_KEYS,
                             select=(f"distinct {s.key} as k",))  # fmt: skip
            rows, _ = fetch_all(self.client, q, max_pages=1, sample=True)
            keys = [str(r["k"]) for r in rows if r.get("k") is not None]
            if not keys:
                break
            firsts.append(keys[0])
            last = keys[-1]
            if len(keys) < PLAN_KEYS:
                break
        for i, lo in enumerate(firsts):
            yield {"lo": lo, "hi": firsts[i + 1] if i + 1 < len(firsts) else ""}

    def _master(self, keys: list[str]) -> list[dict[str, Any]]:
        s = self.spec
        if s.master_key_is_number:
            keys = [k for k in keys if k.isdigit()]
        out: list[dict[str, Any]] = []
        for i in range(0, len(keys), MASTER_BATCH):
            chunk = keys[i : i + MASTER_BATCH]
            ids = ",".join(k if s.master_key_is_number else quote(k) for k in chunk)
            q = SocrataQuery(s.portal, s.master_dataset, f"{s.master_key} in ({ids})",
                             (s.master_key,), MASTER_BATCH * 2,
                             select=(s.master_key, s.master_formed))  # fmt: skip
            rows, _ = fetch_all(self.client, q)
            out += rows
        return out

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: lo, hi (entity id range; empty hi = open end); limit (fixtures)."""
        s = self.spec
        p = request.params
        limit = int(p["limit"]) if "limit" in p else None
        where = f"{s.filter} AND {s.key} >= {quote(p['lo'])}"
        if p.get("hi"):
            where += f" AND {s.key} < {quote(p['hi'])}"
        q = SocrataQuery(s.portal, s.dataset, where, (s.key, ":id"), limit or 50_000)
        rows, resp = fetch_all(self.client, q, max_pages=1 if limit else 10_000,
                               sample=limit is not None)  # fmt: skip
        keys = sorted({str(r[s.key]).strip() for r in rows if _text(r.get(s.key))})
        body = {"where": where, "rows": rows, "master": self._master(keys)}
        return Fetched(s.source_id, f"{q.url}?$where={where}", resp[-1].retrieved_at, 200,
                       canonical_json(body), "application/json")  # fmt: skip

    def _change(self, row: dict[str, Any]) -> Change:
        s = self.spec
        filed = _day(row.get(s.filed)) if s.filed else None
        on = _day(row.get(s.date)) or filed
        return Change(row, _text(row.get(s.new_name)), s.old_name(row), on, filed or on,
                      _text(row.get(s.filing_id)) if s.filing_id else None)  # fmt: skip

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        s = self.spec
        data = json.loads(fetched.content)
        read_on = fetched.retrieved_at.astimezone(UTC).date()
        by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in data.get("rows") or []:
            if _text(r.get(s.key)):
                by_key[str(r[s.key]).strip()].append(r)
        formed: dict[str, tuple[date, dict[str, Any]]] = {}
        for m in sorted(data.get("master") or [], key=canonical_json):
            k, d = _text(m.get(s.master_key)), _day(m.get(s.master_formed))
            if k and d and k not in formed:
                formed[k] = (d, m)
        for key in sorted(by_key):
            yield from self._entity(fetched, read_on, key, by_key[key], formed.get(key))

    def _entity(
        self,
        fetched: Fetched,
        read_on: date,
        key: str,
        rows: list[dict[str, Any]],
        formed: tuple[date, dict[str, Any]] | None,
    ) -> Iterator[NormalizedRow]:
        s = self.spec
        changes = sorted((self._change(r) for r in rows), key=_order)
        used: dict[str, int] = {}
        ctxs: list[tuple[Change, RecordContext]] = []
        for c in changes:
            base = f"{key}@{c.filing_id if c.filing_id and c.filing_id.isdigit() else c.on}"
            used[base] = used.get(base, 0) + 1
            rk = base if used[base] == 1 else f"{base}#{used[base]}"
            ctx = RecordContext(fetched, s.jurisdiction, rk, s.record_type, c.row)
            yield ctx.source_record()
            if c.new_name is None or c.on is None:
                day = None if c.on is None else c.on.isoformat()
                yield ctx.fact("data_issue", issue_code="name_change_missing_fields",
                               target_table="business",
                               detail={"sos_id": key, "new_name": c.new_name is not None,
                                       "date": day})  # fmt: skip
            elif c.on > read_on:
                yield ctx.fact("data_issue", issue_code="name_change_after_read",
                               target_table="business",
                               detail={"sos_id": key, "date": c.on.isoformat()})  # fmt: skip
            else:
                ctxs.append((c, ctx))
        if not ctxs:
            return
        first, first_ctx = ctxs[0]
        if first.old_name and first.on is not None and formed and formed[0] < first.on \
                and first.old_name != first.new_name:  # fmt: skip
            octx = RecordContext(fetched, s.jurisdiction, f"{first_ctx.record_key}#old",
                                 f"{s.record_type}_old_name",
                                 {"change": first.row, "registry": formed[1]})  # fmt: skip
            yield octx.source_record()
            yield octx.fact(
                "business", sos_id=key, name=first.old_name,
                org_form=classify(first.old_name).org_form, status=OLD, formed_on=None,
                status_date=first.on, principal_address_id=None, mailing_address_id=None,
                valid_from=formed[0], valid_to=first.on,
            )  # fmt: skip
        prev: Change | None = None
        for i, (c, ctx) in enumerate(ctxs):
            assert c.new_name is not None
            assert c.on is not None
            later = ctxs[i + 1][0] if i + 1 < len(ctxs) else None
            if prev is not None and c.old_name and prev.new_name \
                    and c.old_name.casefold() != prev.new_name.casefold():  # fmt: skip
                yield ctx.fact("data_issue", issue_code="name_change_old_name_differs",
                               target_table="business",
                               detail={"sos_id": key, "date": c.on.isoformat(),
                                       "old_name": c.old_name,
                                       "previous_new_name": prev.new_name})  # fmt: skip
            prev = c
            if later is not None and later.on == c.on:
                yield ctx.fact("data_issue", issue_code="name_change_same_day",
                               target_table="business",
                               detail={"sos_id": key, "date": c.on.isoformat(),
                                       "new_name": c.new_name, "old_name": c.old_name})  # fmt: skip
                continue
            yield ctx.fact(
                "business", sos_id=key, name=c.new_name, org_form=classify(c.new_name).org_form,
                status=NEW, formed_on=None, status_date=c.filed, principal_address_id=None,
                mailing_address_id=None, valid_from=c.on, valid_to=None,
            )  # fmt: skip

    def health(self) -> HealthReport:
        """The dataset's column list names the fields read (Socrata drops nulls from rows)."""
        s = self.spec
        try:
            view = json.loads(self.client.get(f"{s.portal}/api/views/{s.dataset}.json").content)
        except (ValueError, OSError) as exc:
            return HealthReport(s.source_id, False, datetime.now(UTC), repr(exc))
        shape = tuple(sorted(str(c["fieldName"]) for c in view.get("columns") or []
                             if not str(c["fieldName"]).startswith(":")))  # fmt: skip
        need = {s.key, s.new_name, s.date, *(f for f in (s.filed, s.filing_id) if f)}
        ok = need <= set(shape)
        return HealthReport(s.source_id, ok, datetime.now(UTC), "ok" if ok else "fields", shape)


class ColoradoNameChanges(NameChangesAdapter):
    source_id: ClassVar[str] = "co.sos.name_changes"
    spec: ClassVar[NameChangeSpec] = CO
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)  # comment: scrub_fixture

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Names pseudonymized, one pseudonym per name whatever field prints it (so a name
        chain stays a chain): `name`, an 'Entity Name Change' comment, and the old name in a
        'Change of entity name from' comment (the rest of a comment is boilerplate)."""
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for r in data.get("rows") or []:
            if isinstance(r.get("name"), str) and r["name"].strip():
                r["name"] = pseudonym("name", r["name"])
            comment = r.get("comment")
            if not isinstance(comment, str) or not comment.strip():
                continue
            if r.get("historydes") == "Entity Name Change":
                r["comment"] = pseudonym("name", comment.rstrip("; "))
            elif m := CO_FROM.search(comment):
                r["comment"] = comment[: m.start(1)] + pseudonym("name", m.group(1))
        return canonical_json(data)


class ConnecticutNameChanges(NameChangesAdapter):
    source_id: ClassVar[str] = "ct.sos.name_changes"
    spec: ClassVar[NameChangeSpec] = CT
    pii_fields: ClassVar[tuple[str, ...]] = ("business_name_old", "business_name_new")

    @staticmethod
    def scrub_fixture(content: bytes) -> bytes:
        """Both names pseudonymized with one pseudonym per name, so an old name that is the
        previous change's new name stays equal to it."""
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for r in data.get("rows") or []:
            for f in ("business_name_old", "business_name_new"):
                if isinstance(r.get(f), str) and r[f].strip():
                    r[f] = pseudonym("business_name", r[f])
        return canonical_json(data)
