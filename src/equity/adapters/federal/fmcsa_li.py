"""FMCSA Licensing and Insurance: operating authority, insurance on file and their history for
every carrier, broker and freight forwarder with an MC/MX/FF docket, as FMCSA publishes them
on DOT's Socrata portal (data.transportation.gov, the "Motus" All With History datasets that
replaced the legacy L&I files after their last refresh on 2026-05-14):

- inys-ebih  Motus Carrier - All With History: one row per docket and authority type: docket
             and USDOT numbers, authority type and status (Active, Inactive, Pending,
             Withdrawn), required and filed coverage (BIPD amount on file, cargo and bond on
             file flags), legal and DBA names, business and mailing addresses, the Mexican RFC
             number. The business telephone is not kept.
- c5y8-a4uz  Motus Insur - All With History: insurance policies active or pending: form
             (BMC-91X, BMC-34, BMC-84...), type and class codes, policy number, coverage
             amounts, effective and transaction dates, insurance company name.
- 3uet-3z4i  Motus InsHist - All With History: earlier policies, with the filing status reason
             (CANCEL, TERM/REPL, NAMECHG, TERM/CANCL), type, policy number, coverage, effective
             and cancellation dates, insurance company name.
- yu5v-wbh6  Motus AuthHist - All With History: each authority action (GRANTED, revoked,
             reinstated...) with its date.
- wb4f-neki  Motus RevokeSuspend - All With History: suspension and revocation orders (type,
             served and effective dates).

What is emitted, from existing tables only:

- source_record: one per USDOT number (record_type operating_authority). The hashed raw record
  holds every row of the five datasets for that number, as printed (policies, insurers,
  coverage, dates, authority actions and orders stay there: no table holds them yet).
- business: sos_id USDOT:<number> (the id us.fmcsa.carrier_census uses, so both sources name
  one company), the legal name, status = the authority status when every docket of the number
  prints the same one (lower case), else none; principal address = the business address and
  mailing address = the mailing address (U.S. only); valid from the earliest authority action
  date (a convention: the first date the record prints), else the retrieval date.
- party_identifier: the USDOT number (id_type usdot, issuer FMCSA) on that business.
- address: the U.S. business and mailing addresses.

A USDOT number that no Carrier row names (an insurance or history row whose carrier left the
file) gives no business: the record would have no name.

Partitions: the first two digits of the USDOT number ("10" to "99"; numbers are text in these
datasets) and "short" for one-digit numbers. Each partition reads the five datasets for its
numbers (about 2,500 carriers each). `limit` (fixtures) keeps the first `limit` Carrier rows
of the partition and the other datasets' rows for their USDOT numbers.

Source: https://data.transportation.gov (U.S. DOT open data, public domain U.S. government
data, free, no login, anonymous SODA API). robots.txt (read 2026-12-15) allows /resource/ and
/api/views/ with Crawl-delay: 1, which PoliteClient honors.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Any, ClassVar

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.federal.bulk_files import (
    address,
    emit_business,
    jurisdiction,
    scrub_json,
    text,
)
from equity.adapters.federal.cms_nppes import pseudo_digits
from equity.adapters.federal.fcc_uls import MILITARY, us_states
from equity.adapters.federal.fmcsa import parse_day
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.socrata import SocrataError, SocrataQuery, fetch_all, parse_rows, quote

PORTAL = "https://data.transportation.gov"
CHECKED_ON = "2026-12-15"
PAGE_SIZE = 50_000
SHORT = "short"
PREFIXES = tuple(str(n) for n in range(10, 100))
DATASETS = {  # body key -> (Socrata id, kept columns)
    "carriers": ("inys-ebih", (
        "docket_number", "usdot_number", "rfc_number", "op_auth_type", "op_auth_status",
        "min_cov_amount", "cargo_req", "bond_req", "bipd_file", "cargo_file", "bond_file",
        "bus_undeliverable_mail", "mail_undeliverable_mail", "dba_name", "legal_name",
        "bus_street_po", "bus_colonia", "bus_city", "bus_state_code", "bus_ctry_code",
        "bus_zip_code", "mail_street_po", "mail_colonia", "mail_city", "mail_state_code",
        "mail_ctry_code", "mail_zip_code")),
    "insurance": ("c5y8-a4uz", (
        "docket_number", "usdot_number", "ins_form_code", "ins_type_code", "ins_class_code",
        "max_cov_amount", "underl_lim_amount", "policy_no", "effective_date",
        "insurance_company_name", "trans_date")),
    "insurance_history": ("3uet-3z4i", (
        "docket_number", "usdot_number", "ins_form_code", "filing_status_reason",
        "ins_type_code", "ins_type_ind", "policy_no", "ins_type_desc", "min_cov_amount",
        "ins_class_code", "effective_date", "underl_lim_amount", "max_cov_amount",
        "cancl_effective_date", "insurance_company_name")),
    "authority_history": ("yu5v-wbh6", (
        "docket_number", "usdot_number", "op_auth_type", "op_auth_status", "reason",
        "status_change_date")),
    "revocations": ("wb4f-neki", (
        "docket_number", "usdot_number", "op_auth_type", "order1_serve_date", "order1_type_desc",
        "order1_effective_date")),
}  # fmt: skip
CARRIER_PAGE = f"{PORTAL}/Trucking-and-Motorcoaches/Motus-Carrier-All-With-History/inys-ebih"
NAMES = ("legal_name", "dba_name")
STREETS = ("bus_street_po", "mail_street_po")
IDS = (("usdot_number", 8), ("docket_number", 7), ("rfc_number", 12), ("policy_no", 10))


def partition_where(prefix: str) -> str:
    """The SoQL filter for a partition: a two-digit USDOT prefix, or 'short' (one digit)."""
    if prefix == SHORT:
        return "usdot_number IN (" + ", ".join(quote(str(d)) for d in range(1, 10)) + ")"
    if prefix not in PREFIXES:
        raise ValueError(f"unknown partition {prefix!r}")
    return f"starts_with(usdot_number, {quote(prefix)})"


def dot_of(row: Mapping[str, Any]) -> str:
    return "".join(ch for ch in str(row.get("usdot_number") or "") if ch.isdigit())


def is_us(country: Any) -> bool:
    return (text(country) or "US").upper() in {"US", "USA"}


class FMCSALicensingInsurance(Adapter):
    source_id: ClassVar[str] = "us.fmcsa.licensing_insurance"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "api"
    pii_fields: ClassVar[tuple[str, ...]] = (*NAMES, *STREETS)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(min_interval_s=2.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "sos",  # nearest kind: a federal registry of companies (as the census)
            "jurisdiction": "US",
            "access_method": self.access_method,
            "base_url": CARRIER_PAGE,
            "terms_url": CARRIER_PAGE,
            "terms_summary": (
                "FMCSA Licensing and Insurance, data.transportation.gov Socrata datasets "
                "inys-ebih (Motus Carrier), c5y8-a4uz (Motus Insur), 3uet-3z4i (Motus "
                "InsHist), yu5v-wbh6 (Motus AuthHist), wb4f-neki (Motus RevokeSuspend), all "
                "'All With History', refreshed daily; U.S. DOT open data (public domain), "
                "free, no login, anonymous SODA API. robots.txt allows /resource/ "
                "(Crawl-delay 1). The business telephone is not kept."
            ),
            "terms_checked_on": CHECKED_ON,
            "robots_checked_on": CHECKED_ON,
            "cost_model": "free",
        }

    def partitions(self) -> Iterator[dict[str, str]]:
        for prefix in (*PREFIXES, SHORT):
            yield {"prefix": prefix}

    def _query(self, key: str, where: str, page_size: int = PAGE_SIZE) -> SocrataQuery:
        dataset, keep = DATASETS[key]
        return SocrataQuery(PORTAL, dataset, where, order_by=("usdot_number", ":id"),
                            page_size=page_size, select=keep)  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: prefix (a partition); limit (fixtures: the first `limit` Carrier rows and
        the other datasets' rows for their USDOT numbers)."""
        p = request.params
        prefix = p.get("prefix", "")
        where = partition_where(prefix)
        limit = int(p["limit"]) if "limit" in p else None
        body: dict[str, Any] = {"prefix": prefix, "where": where}
        query = self._query("carriers", where, limit or PAGE_SIZE)
        rows, responses = fetch_all(self.client, query, max_pages=1 if limit else 100,
                                    sample=limit is not None)  # fmt: skip
        body["carriers"] = rows
        other_where: str | None = where
        if limit is not None:
            dots = sorted({d for r in rows if (d := dot_of(r))})
            other_where = ("usdot_number IN (" + ", ".join(quote(d) for d in dots) + ")"
                           if dots else None)  # fmt: skip
        for key in DATASETS:
            if key != "carriers":
                body[key] = (
                    []
                    if other_where is None
                    else fetch_all(self.client, self._query(key, other_where), max_pages=100)[0]
                )
        keep_all = {k: DATASETS[k][1] for k in DATASETS}
        for key, keep in keep_all.items():
            body[key] = [{k: v for k in keep if (v := text(r.get(k))) is not None}
                         for r in body[key]]  # fmt: skip
        return Fetched(self.source_id, f"{query.url}?$where={where}", responses[0].retrieved_at,
                       200, canonical_json(body), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Names and streets pseudonymized; USDOT, docket, RFC and policy numbers too (public
        lookup keys that would undo the name pseudonyms)."""
        data = json.loads(scrub_json(content, NAMES, STREETS))
        for key in DATASETS:
            for r in data.get(key) or []:
                for k, n in IDS:
                    if r.get(k) and str(r[k]).strip("0"):
                        prefix = (
                            "".join(ch for ch in r[k] if ch.isalpha())
                            if k == "docket_number"
                            else ""
                        )
                        r[k] = prefix + pseudo_digits(k, r[k], n)
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        data = json.loads(fetched.content)
        observed = fetched.retrieved_at.astimezone(UTC).date()
        by_dot: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: {k: [] for k in DATASETS}
        )
        for key in DATASETS:
            for r in data.get(key) or []:
                if dot := dot_of(r):
                    by_dot[dot][key].append(r)
        for dot in sorted(by_dot):
            group = {k: sorted(v, key=canonical_json) for k, v in by_dot[dot].items()}
            carriers = [r for r in group["carriers"] if text(r.get("legal_name"))]
            name = text(carriers[0].get("legal_name")) if carriers else None
            if name is None:  # no Carrier row names this number
                continue
            first = carriers[0]
            ctx = RecordContext(fetched, self.jurisdiction(first), dot, "operating_authority",
                                group)  # fmt: skip
            yield ctx.source_record()
            principal, mailing = self.place(first, "bus"), self.place(first, "mail")
            statuses = {(text(r.get("op_auth_status")) or "").lower() for r in carriers}
            status = statuses.pop() if len(statuses) == 1 else None
            yield from emit_business(
                ctx, source_id=self.source_id, sos_id=f"USDOT:{dot}", name=name,
                valid_from=self.valid_from(group["authority_history"], observed),
                status=status or None, principal=principal, mailing=mailing,
            )  # fmt: skip
            yield ctx.fact("party_identifier", party_id=None, sos_id=f"USDOT:{dot}",
                           id_type="usdot", id_value=dot, issuer="FMCSA")  # fmt: skip

    @staticmethod
    def place(r: Mapping[str, Any], pre: str) -> dict[str, Any] | None:
        """The business ('bus') or mailing ('mail') address, U.S. only."""
        if not is_us(r.get(f"{pre}_ctry_code")):
            return None
        return address(r.get(f"{pre}_street_po"), r.get(f"{pre}_city"),
                       r.get(f"{pre}_state_code"), r.get(f"{pre}_zip_code"))  # fmt: skip

    @staticmethod
    def valid_from(history: Sequence[Mapping[str, Any]], observed: date) -> date:
        """The earliest authority action date the record prints (not after retrieval)."""
        days = [d for r in history if (d := parse_day(r.get("status_change_date")))]
        days = [d for d in days if d <= observed]
        return min(days) if days else observed

    @staticmethod
    def jurisdiction(r: Mapping[str, Any]) -> str:
        st = (text(r.get("bus_state_code")) or "").upper()
        if not is_us(r.get("bus_ctry_code")) or st not in us_states() or st in MILITARY:
            return "US"
        return jurisdiction(st)

    def health(self) -> HealthReport:
        now = datetime.now(UTC)
        dataset = DATASETS["carriers"][0]
        url = f"{PORTAL}/resource/{dataset}.json"
        try:
            resp = self.client.get(url, {"$limit": "1", "$order": "usdot_number"})
            count = self.client.get(url, {"$select": "count(*) AS n"})
            if resp.status != 200 or count.status != 200:
                raise SocrataError(f"HTTP {resp.status}/{count.status} from {url}")
            rows, n_rows = parse_rows(resp.content), parse_rows(count.content)
        except (OSError, RuntimeError, ValueError) as exc:
            return HealthReport(self.source_id, False, now, repr(exc))
        shape = tuple(sorted(rows[0])) if rows else ()
        n = int(n_rows[0]["n"]) if n_rows else None
        ok = bool(rows) and {"usdot_number", "legal_name"} <= set(shape)
        return HealthReport(self.source_id, ok, now, f"rows={n}", shape, rows=n)
