"""Government payee lists (checkbooks, vendor payments, authority procurement reports)
published on Socrata, one YAML per dataset in config/vendor_payments/<st>.<publisher>.<name>.yaml.
One adapter class per file, generated at import.

A row is one payment (or one contract, or one year-to-date total) a state, county, city or
public authority made or owes to a payee. Payees are modelled the way us.usaspending.recipients
models federal award recipients: the payee's rows within one partition are one record, so no
schema is added:

  source_record  the payee's rows in the partition (record_type government_payment): amounts,
                 dates, agency, contract / PO / voucher ids, exactly as fetched
  business       the payee: sos_id `id_prefix` + record key, name, principal address = the
                 address on its latest row, valid over the partition's window
  party          the payee as printed, with that address
  business_role  payee -> 'other', title from config (PAYEE, VENDOR, CONTRACTOR) plus any
                 non-empty `flags` column values (e.g. LA's SETTLEMENT/JUDGMENT)
  address        the normalized payee address (street, city, state, ZIP: what is published)

A payment is not proof money is still owed (NY authority reports publish the outstanding
balance of each contract; the checkbooks show money paid). Payments are large, so partitions
are windows of the payment date and only the configured columns are fetched ($select):

  month       `partition.field` is a date: one partition per calendar month from the
              dataset's first month (or `partition.first`, 'YYYY-MM') to its last, plus a
              `rest` partition (a null date, or before `first`)
  year_text   `partition.field` is text ending in the year ('03/02/2022' or '2009'): one
              partition per year from `partition.first_year` to this year, plus `rest`
  value       one partition per distinct value of `partition.field` (a fiscal year, a quarter
              end), plus `rest` for nulls; `partition.numeric: true` compares unquoted
  none        one partition (a small single-year file)

The record key is <partition>/<payee key>, the payee key ID-<payee id column> when the
dataset publishes one, else a hash of the payee's cleaned name and ZIP. `where` (SoQL) drops
rows the publisher marks as not a payee (payroll lines) before they are fetched; `skip_names`
(exact, case-insensitive) and `skip_pattern` (regex) drop placeholder payees ('Undisclosed',
'PRIVACY-<department>', 'ONE TIME PAY VENDOR - ...').

Config keys: source_id, state, jurisdiction, portal, dataset, id_prefix, payee {name, id,
address (as in config/licenses), title}, amount, date, partition {by, field, first,
first_year, numeric}, where, keep (more columns: agency, contract, PO), flags, skip_names,
skip_pattern, pii_fields, terms {url, summary, checked_on, robots_checked_on, cost_model,
use_restrictions}.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.licenses import AddressSpec, _text, address_of, names_someone, parse_date
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.socrata import SocrataQuery, fetch_all, quote
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PAYMENTS_DIR = CONFIG_DIR / "vendor_payments"
RECORD_TYPE = "government_payment"
PAGE = 50_000
BY = frozenset({"month", "year_text", "value", "none"})
PART_KEYS = ("month", "year", "value", "rest", "all")
COST_MODELS = frozenset({"free", "fee", "paid"})
_TOP = {"source_id", "state", "jurisdiction", "portal", "dataset", "id_prefix", "payee",
        "amount", "date", "partition", "where", "keep", "flags", "skip_names", "skip_pattern",
        "pii_fields", "terms"}  # fmt: skip
_PAYEE = {"name", "id", "address", "title"}
_PARTITION = {"by", "field", "first", "first_year", "numeric"}
_TERMS = {"url", "summary", "checked_on", "robots_checked_on", "cost_model", "use_restrictions"}
_MONTH = re.compile(r"^\d{4}-\d{2}$")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


class VendorPaymentsConfigError(ValueError):
    pass


@dataclass(frozen=True)
class PaymentsConfig:
    source_id: str
    state: str
    jurisdiction: str
    portal: str
    dataset: str
    id_prefix: str
    name: str
    payee_id: str | None
    address: AddressSpec | None
    title: str
    amount: str
    date_field: str | None
    by: str
    field: str | None
    first: str | None
    first_year: int | None
    numeric: bool
    where: str | None
    keep: tuple[str, ...]
    flags: tuple[str, ...]
    skip_names: frozenset[str]
    skip_pattern: re.Pattern[str] | None
    pii_fields: tuple[str, ...]
    terms_url: str
    terms_summary: str
    checked_on: date
    robots_checked_on: date | None
    cost_model: str
    use_restrictions: tuple[str, ...]

    @property
    def base_url(self) -> str:
        return f"{self.portal}/resource/{self.dataset}.json"

    @property
    def columns(self) -> tuple[str, ...]:
        """Every column the adapter reads, in a fixed order ($select)."""
        a = self.address
        addr = () if a is None else (*a.street, a.city, a.state, a.zip, a.city_state_zip, a.line)
        cols = (self.name, self.payee_id, *addr, self.amount, self.date_field, self.field,
                *self.keep, *self.flags)  # fmt: skip
        return tuple(dict.fromkeys(c for c in cols if c))

    def get(self, name: str, default: Any = None) -> Any:
        """Read by the fixture recorder and privacy test (placeholder payees stay as printed)."""
        if name == "skip_names":
            return sorted(self.skip_names)
        return getattr(self, name, default)


def _cols(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    return (value,) if isinstance(value, str) else tuple(str(v) for v in value)


def load_payments(path: Path) -> PaymentsConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    name = path.name
    if unknown := set(d) - _TOP:
        raise VendorPaymentsConfigError(f"{name}: unknown keys {sorted(unknown)}")
    if path.stem != d.get("source_id"):
        raise VendorPaymentsConfigError(f"{name}: file must be named <source_id>.yaml")
    for k in ("state", "jurisdiction", "portal", "dataset", "id_prefix", "payee", "amount",
              "partition", "terms"):  # fmt: skip
        if not d.get(k):
            raise VendorPaymentsConfigError(f"{name}: {k} is required")
    payee, part, terms = dict(d["payee"]), dict(d["partition"]), dict(d["terms"])
    for label, got, allowed in (("payee", payee, _PAYEE), ("partition", part, _PARTITION),
                                ("terms", terms, _TERMS)):  # fmt: skip
        if unknown := set(got) - allowed:
            raise VendorPaymentsConfigError(f"{name}: unknown {label} keys {sorted(unknown)}")
    if not payee.get("name"):
        raise VendorPaymentsConfigError(f"{name}: payee.name is required")
    by = str(part.get("by"))
    if by not in BY:
        raise VendorPaymentsConfigError(f"{name}: partition.by must be one of {sorted(BY)}")
    if by != "none" and not part.get("field"):
        raise VendorPaymentsConfigError(f"{name}: partition.field is required for {by}")
    if by == "year_text" and not part.get("first_year"):
        raise VendorPaymentsConfigError(f"{name}: year_text needs partition.first_year")
    first = str(part["first"]) if part.get("first") else None
    if first is not None and (by != "month" or not _MONTH.match(first)):
        raise VendorPaymentsConfigError(f"{name}: partition.first is 'YYYY-MM', month only")
    for k in ("url", "summary", "checked_on"):
        if not terms.get(k):
            raise VendorPaymentsConfigError(f"{name}: terms.{k} is required")
    cost = str(terms.get("cost_model", "free"))
    if cost not in COST_MODELS:
        raise VendorPaymentsConfigError(f"{name}: cost_model must be one of {sorted(COST_MODELS)}")
    pattern = d.get("skip_pattern")
    return PaymentsConfig(
        source_id=d["source_id"], state=str(d["state"]), jurisdiction=str(d["jurisdiction"]),
        portal=str(d["portal"]).rstrip("/"), dataset=str(d["dataset"]),
        id_prefix=str(d["id_prefix"]), name=str(payee["name"]),
        payee_id=str(payee["id"]) if payee.get("id") else None,
        address=AddressSpec.parse(payee.get("address")),
        title=str(payee.get("title") or "PAYEE"), amount=str(d["amount"]),
        date_field=str(d["date"]) if d.get("date") else None, by=by,
        field=str(part["field"]) if part.get("field") else None, first=first,
        first_year=int(part["first_year"]) if part.get("first_year") else None,
        numeric=bool(part.get("numeric", False)),
        where=str(d["where"]) if d.get("where") else None, keep=_cols(d.get("keep")),
        flags=_cols(d.get("flags")),
        skip_names=frozenset(str(s).strip().upper() for s in d.get("skip_names") or ()),
        skip_pattern=re.compile(str(pattern), re.I) if pattern else None,
        pii_fields=_cols(d.get("pii_fields")), terms_url=str(terms["url"]),
        terms_summary=str(terms["summary"]), checked_on=terms["checked_on"],
        robots_checked_on=terms.get("robots_checked_on"), cost_model=cost,
        use_restrictions=tuple(sorted(_cols(terms.get("use_restrictions")))),
    )  # fmt: skip


def _ts(day: date) -> str:
    """A SoQL floating timestamp literal (compares with calendar and fixed timestamps)."""
    return quote(f"{day.isoformat()}T00:00:00")


def month_window(month: str) -> tuple[date, date]:
    y, m = (int(x) for x in month.split("-"))
    first = date(y, m, 1)
    nxt = date(y + (m == 12), m % 12 + 1, 1)
    return first, nxt - timedelta(days=1)


def months_between(lo: date, hi: date) -> list[str]:
    out, y, m = [], lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = y + (m == 12), m % 12 + 1
    return out


class VendorPaymentsAdapter(Adapter):
    access_method: ClassVar[str] = "api"
    adapter_version: ClassVar[str] = "1"
    config: ClassVar[PaymentsConfig]
    pii_fields: ClassVar[tuple[str, ...]] = ()

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=1.0, timeout_s=300.0)

    def source_row(self) -> Mapping[str, Any]:
        c = self.config
        restricted = f"RESTRICTED[{','.join(c.use_restrictions)}] " if c.use_restrictions else ""
        return {
            "source_id": c.source_id,
            # No 'payments' source kind exists (adding one needs a migration); 'sos' is the
            # nearest, as for licenses: a government list of named payees with addresses.
            "kind": "sos",
            "jurisdiction": c.jurisdiction,
            "access_method": "api",
            "base_url": c.base_url,
            "terms_url": c.terms_url,
            "terms_summary": restricted + c.terms_summary,
            "terms_checked_on": c.checked_on,
            "robots_checked_on": c.robots_checked_on or c.checked_on,
            "cost_model": c.cost_model,
        }

    # planning ----------------------------------------------------------------------------

    def _query(self, select: str, where: str, group: str | None = None) -> list[dict[str, Any]]:
        c = self.config
        q = SocrataQuery(c.portal, c.dataset, where, (group or ":id",), PAGE, select=(select,))
        params = q.params(0)
        if group:
            params["$group"] = group
        else:  # an aggregate over every row: no order (':id' is not in a group by)
            del params["$order"]
        resp = self.client.get(q.url, params)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {q.url}: {resp.content[:200]!r}")
        rows = json.loads(resp.content)
        if not isinstance(rows, list):
            raise RuntimeError(f"{q.url}: unexpected answer {str(rows)[:200]}")
        return rows

    def partitions(self) -> Iterator[dict[str, str]]:
        c = self.config
        base = c.where or "1=1"
        if c.by == "none":
            yield {"all": "1"}
            return
        assert c.field is not None
        if c.by == "month":
            got = self._query(f"min({c.field}) as lo, max({c.field}) as hi", base)
            lo, hi = (parse_date(got[0].get(k)) if got else None for k in ("lo", "hi"))
            if lo is not None and hi is not None:
                if c.first is not None:
                    lo = max(lo, month_window(c.first)[0])
                for m in months_between(lo, hi):
                    yield {"month": m}
            yield {"rest": "1"}
            return
        if c.by == "year_text":
            assert c.first_year is not None
            for y in range(c.first_year, datetime.now(UTC).year + 1):
                yield {"year": str(y)}
            yield {"rest": "1"}
            return
        rows = self._query(f"{c.field} as v, count(*) as n", base, group=c.field)
        values = sorted(str(r["v"]) for r in rows if r.get("v") is not None)
        yield from ({"value": v} for v in values)
        if any(r.get("v") is None for r in rows):
            yield {"rest": "1"}

    def _years(self) -> list[int]:
        assert self.config.first_year is not None
        return list(range(self.config.first_year, datetime.now(UTC).year + 1))

    def part_where(self, params: Mapping[str, str]) -> tuple[str, str]:
        """(label, SoQL where) of one partition."""
        c = self.config
        f = c.field
        if "all" in params:
            label, where = "ALL", "1=1"
        elif "month" in params:
            first, last = month_window(params["month"])
            label = params["month"]
            where = f"{f} >= {_ts(first)} AND {f} < {_ts(last + timedelta(days=1))}"
        elif "year" in params:
            y = int(params["year"])
            label, where = f"Y{y}", f"{f} like {quote(f'%{y}')}"
        elif "value" in params:
            v = params["value"]
            if c.numeric and not _NUMBER.match(v):
                raise ValueError(f"{c.source_id}: {v!r} is not a number")
            day = parse_date(v)
            label = f"V-{day.isoformat() if day else v}"
            where = f"{f} = {v if c.numeric else quote(v)}"
        elif "rest" in params:
            label = "REST"
            if c.by == "month" and c.first is not None:
                where = f"{f} IS NULL OR {f} < {_ts(month_window(c.first)[0])}"
            elif c.by == "year_text":
                years = " OR ".join(f"{f} like {quote(f'%{y}')}" for y in self._years())
                where = f"{f} IS NULL OR NOT ({years})"
            else:
                where = f"{f} IS NULL"
        else:
            raise ValueError(f"{c.source_id}: a partition needs one of {PART_KEYS}")
        return label, (f"({where}) AND ({c.where})" if c.where else where)

    def window(self, params: Mapping[str, str]) -> tuple[date | None, date | None]:
        if "month" in params:
            return month_window(params["month"])
        if "year" in params:
            y = int(params["year"])
            return date(y, 1, 1), date(y, 12, 31)
        if "value" in params and (day := parse_date(params["value"])) is not None:
            return None, day  # a quarter end or fiscal year end
        return None, None

    # fetching ----------------------------------------------------------------------------

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: one of month (YYYY-MM), year, value, rest, all (as partitions() plans);
        limit (fixtures: the first rows only)."""
        c = self.config
        p = request.params
        label, where = self.part_where(p)
        limit = int(p["limit"]) if "limit" in p else None
        q = SocrataQuery(c.portal, c.dataset, where, (":id",), limit or PAGE, select=c.columns)
        rows, _ = fetch_all(self.client, q, max_pages=1 if limit else 10_000, sample=bool(limit))
        part = {k: p[k] for k in PART_KEYS if k in p}
        body = {"portal": c.portal, "dataset": c.dataset, "where": where, "label": label,
                "part": part, "rows": rows}  # fmt: skip
        return Fetched(
            source_id=c.source_id,
            request=f"{q.url}?$where={where}",
            retrieved_at=datetime.now(UTC),
            http_status=200,
            content=canonical_json(body),
            content_type="application/json",
        )

    # normalizing -------------------------------------------------------------------------

    def skipped(self, name: str) -> bool:
        c = self.config
        if not names_someone(name) or name.strip().upper() in c.skip_names:
            return True
        return c.skip_pattern is not None and c.skip_pattern.search(name) is not None

    def payee_key(self, row: Mapping[str, Any], name: str) -> str:
        c = self.config
        if c.payee_id and (pid := _text(row.get(c.payee_id))):
            return f"ID-{pid}"
        addr = address_of(row, c.address)
        zip5 = addr["zip5"] if addr else None
        return "H-" + stable_id(c.source_id, clean(name), zip5 or "")[:20]

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        c = self.config
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        label = str(data["label"])
        start, end = self.window(data.get("part") or {})
        groups: dict[str, list[dict[str, Any]]] = {}
        for r in data.get("rows") or []:
            name = _text(r.get(c.name))
            if name is None or self.skipped(name):
                continue
            groups.setdefault(self.payee_key(r, name), []).append(r)
        for key in sorted(groups):
            rows = sorted(groups[key], key=canonical_json)
            yield from self._payee(fetched, observed, f"{label}/{key}", rows, start, end)

    def _payee(
        self,
        fetched: Fetched,
        observed: date,
        record_key: str,
        rows: list[dict[str, Any]],
        start: date | None,
        end: date | None,
    ) -> Iterator[NormalizedRow]:
        c = self.config
        ctx = RecordContext(fetched, c.jurisdiction, record_key, RECORD_TYPE, {"rows": rows})
        yield ctx.source_record()
        names = Counter(n for r in rows if (n := _text(r.get(c.name))))
        name = min(names, key=lambda n: (-names[n], n))
        when = c.date_field
        days = sorted(d for r in rows if when and (d := parse_date(r.get(when))) is not None
                      and d <= observed)  # fmt: skip
        rep = max(rows, key=lambda r: ((parse_date(r.get(c.date_field)) if c.date_field else None)
                                       or date.min,
                                       address_of(r, c.address) is not None,
                                       canonical_json(r)))  # fmt: skip
        addr = address_of(rep, c.address)
        if addr is not None:
            yield NormalizedRow("address", addr)
        valid_from = days[0] if days else (start if start and start <= observed else observed)
        valid_to = end if end is not None and end < observed and end >= valid_from else None
        sos_id = c.id_prefix + record_key
        nc = classify(name)
        yield ctx.fact(
            "business", sos_id=sos_id, name=name, org_form=nc.org_form, status=None,
            formed_on=None, status_date=days[-1] if days else None,
            principal_address_id=None if addr is None else addr["address_id"],
            mailing_address_id=None, valid_from=valid_from, valid_to=valid_to,
        )  # fmt: skip
        party_id = stable_id(c.source_id, record_key, "payee", clean(name))
        yield ctx.fact(
            "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
            org_form=nc.org_form, org_name_norm=nc.org_name_norm,
            address_id=None if addr is None else addr["address_id"],
        )  # fmt: skip
        flags = sorted({v.upper() for r in rows for f in c.flags if (v := _text(r.get(f)))})
        title = ": ".join((c.title, *flags)) if flags else c.title
        yield ctx.fact("business_role", sos_id=sos_id, party_id=party_id, role="other",
                       title=title, valid_from=valid_from, valid_to=valid_to)  # fmt: skip

    def health(self) -> HealthReport:
        c = self.config
        now = datetime.now(UTC)
        q = SocrataQuery(c.portal, c.dataset, f"{c.name} IS NOT NULL", (":id",), 1,
                         select=c.columns)  # fmt: skip
        try:
            resp = self.client.get(q.url, q.params(0))
            rows = json.loads(resp.content) if resp.status == 200 else []
        except (OSError, ValueError) as exc:
            return HealthReport(c.source_id, False, now, repr(exc)[:200])
        ok = isinstance(rows, list) and bool(rows) and c.name in rows[0]
        shape = tuple(sorted(rows[0])) if ok else ()
        return HealthReport(c.source_id, ok, now, "ok" if ok else f"status={resp.status}", shape)


def adapter_class(cfg: PaymentsConfig) -> type[VendorPaymentsAdapter]:
    return type(
        f"Payments_{cfg.source_id.replace('.', '_')}",
        (VendorPaymentsAdapter,),
        {"source_id": cfg.source_id, "config": cfg, "pii_fields": cfg.pii_fields},
    )


@cache
def all_vendor_payment_adapters() -> tuple[type[VendorPaymentsAdapter], ...]:
    return tuple(adapter_class(load_payments(p)) for p in sorted(PAYMENTS_DIR.glob("*.yaml")))
