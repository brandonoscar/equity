"""FMCSA Licensing and Insurance (equity.adapters.federal.fmcsa_li)."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.federal.fmcsa_li import (
    DATASETS,
    PREFIXES,
    SHORT,
    FMCSALicensingInsurance,
    partition_where,
)
from equity.adapters.http import PoliteClient
from equity.adapters.rows import canonical_json

AT = datetime(2026, 12, 15, tzinfo=UTC)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "adapters" / FMCSALicensingInsurance.source_id
CARRIER = {
    "docket_number": "MC200649", "usdot_number": "9241", "op_auth_status": "Active",
    "op_auth_type": "Motor Carrier of Property (Except Household Goods)",
    "legal_name": "GREEN MOUNTAIN HAULING INC", "dba_name": "GMH", "bipd_file": "750000",
    "bus_street_po": "1 MAIN ST", "bus_city": "PITTSFORD", "bus_state_code": "VT",
    "bus_ctry_code": "US", "bus_zip_code": "05763", "mail_street_po": "PO BOX 9",
    "mail_city": "RUTLAND", "mail_state_code": "VT", "mail_ctry_code": "US",
    "mail_zip_code": "05701-0009",
}  # fmt: skip
BROKER = {**CARRIER, "docket_number": "MC300001", "op_auth_status": "Inactive",
          "op_auth_type": "Broker"}  # fmt: skip
MEXICO = {
    "docket_number": "MX77", "usdot_number": "77", "op_auth_status": "Pending",
    "legal_name": "TRANSPORTES DEL NORTE SA DE CV", "bus_street_po": "CALLE 1",
    "bus_city": "TIJUANA", "bus_state_code": "BC", "bus_ctry_code": "MX",
}  # fmt: skip
POLICY = {"docket_number": "MC200649", "usdot_number": "9241", "ins_form_code": "BMC-91X",
          "policy_no": "P-1", "insurance_company_name": "EXAMPLE CASUALTY CO",
          "max_cov_amount": "750000.00", "effective_date": "20260501"}  # fmt: skip
OLD_POLICY = {**POLICY, "policy_no": "P-0", "filing_status_reason": "CANCEL",
              "cancl_effective_date": "20260430"}  # fmt: skip
GRANTED = {"docket_number": "MC200649", "usdot_number": "9241", "reason": "GRANTED",
           "op_auth_status": "Active", "status_change_date": "19810325"}  # fmt: skip
FUTURE = {**GRANTED, "docket_number": "MC300001", "status_change_date": "20991231"}
ORDER = {"docket_number": "MC300001", "usdot_number": "9241",
         "order1_type_desc": "Operating Authority Involuntary Suspension Notice",
         "order1_serve_date": "20260704"}  # fmt: skip


def _fetched(body: dict[str, Any]) -> Fetched:
    return Fetched(FMCSALicensingInsurance.source_id, "https://data.transportation.gov/r", AT,
                   200, canonical_json(body), "application/json")  # fmt: skip


def test_one_record_per_usdot_number_with_its_policies_and_history() -> None:
    body = {"carriers": [CARRIER, BROKER, MEXICO], "insurance": [POLICY],
            "insurance_history": [OLD_POLICY, {**POLICY, "usdot_number": "5"}],
            "authority_history": [GRANTED, FUTURE], "revocations": [ORDER]}  # fmt: skip
    out = [(r.table, dict(r.row)) for r in FMCSALicensingInsurance().normalize(_fetched(body))]
    records = [r for t, r in out if t == "source_record"]
    assert sorted(r["record_key"] for r in records) == ["77", "9241"]  # USDOT 5: no carrier row
    assert {r["record_type"] for r in records} == {"operating_authority"}
    biz = {r["sos_id"]: r for t, r in out if t == "business"}
    hauling = biz["USDOT:9241"]
    assert hauling["name"] == "GREEN MOUNTAIN HAULING INC"
    assert hauling["status"] is None  # Active and Inactive dockets: no single status
    assert hauling["valid_from"] == date(1981, 3, 25)  # the earliest action, not the future one
    assert hauling["jurisdiction"] == "50"
    addrs = {r["address_id"]: r for t, r in out if t == "address"}
    assert addrs[hauling["principal_address_id"]]["line1"] == "1 MAIN ST"
    assert addrs[hauling["mailing_address_id"]]["zip5"] == "05701"
    mx = biz["USDOT:77"]
    assert (mx["status"], mx["principal_address_id"], mx["jurisdiction"]) == ("pending", None, "US")
    assert mx["valid_from"] == AT.date()
    ids = sorted((r["sos_id"], r["id_type"], r["id_value"], r["issuer"])
                 for t, r in out if t == "party_identifier")  # fmt: skip
    assert ids == [("USDOT:77", "usdot", "77", "FMCSA"), ("USDOT:9241", "usdot", "9241", "FMCSA")]
    assert not [r for t, r in out if t in ("party", "business_role")]


def test_the_record_hash_covers_policies_and_orders() -> None:
    """A new policy or order changes the raw record, so a rebuild supersedes the facts."""
    base = {"carriers": [CARRIER], "insurance": [POLICY]}

    def digest(body: dict[str, Any]) -> str:
        rows = FMCSALicensingInsurance().normalize(_fetched(body))
        return str(next(r.row["content_sha256"] for r in rows if r.table == "business"))

    assert digest(base) != digest({**base, "revocations": [ORDER]})
    assert digest(base) != digest({**base, "insurance": [{**POLICY, "policy_no": "P-2"}]})


def test_partition_where() -> None:
    assert partition_where("31") == "starts_with(usdot_number, '31')"
    assert partition_where(SHORT).startswith("usdot_number IN ('1', '2'")
    with pytest.raises(ValueError, match="unknown partition"):
        partition_where("3' OR 1=1")
    parts = list(FMCSALicensingInsurance().partitions())
    assert len(parts) == len(PREFIXES) + 1 == 91 and parts[-1] == {"prefix": SHORT}


def test_scrub_hides_names_streets_and_lookup_numbers_consistently() -> None:
    body = canonical_json({"carriers": [CARRIER], "insurance": [POLICY]})
    data = json.loads(FMCSALicensingInsurance.scrub_fixture(body))
    (c,), (p,) = data["carriers"], data["insurance"]
    assert c["legal_name"].startswith("TESTOWNER") and c["legal_name"].endswith(" INC")
    assert c["bus_street_po"].endswith(" TEST ST") and c["bus_city"] == "PITTSFORD"
    assert c["usdot_number"].startswith("0") and c["usdot_number"] == p["usdot_number"]
    assert c["docket_number"].startswith("MC0") and c["docket_number"] == p["docket_number"]
    assert p["policy_no"] != "P-1" and p["insurance_company_name"] == "EXAMPLE CASUALTY CO"


def test_recorded_fixture_is_pseudonymized() -> None:
    paths = sorted(FIXTURES.glob("*.json"))
    assert paths
    for path in paths:
        data = json.loads(path.read_text())
        for key in DATASETS:
            for r in data[key]:
                assert r["usdot_number"].startswith("0")
                assert "bus_telno" not in r
                for k in FMCSALicensingInsurance.pii_fields:
                    v = r.get(k)
                    assert not v or v.startswith("TESTOWNER") or v.endswith(" TEST ST"), k


class _Soda:
    """A fake SODA endpoint serving each dataset's rows."""

    def __init__(self, rows: Mapping[str, list[dict[str, Any]]]) -> None:
        self.rows = rows
        self.queries: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: Mapping[str, str], timeout: float
                 ) -> tuple[int, bytes, str]:  # fmt: skip
        base, _, qs = url.partition("?")
        if base.endswith("/robots.txt"):
            return 200, b"User-agent: *\nCrawl-delay: 1\n", "text/plain"
        dataset = base.rsplit("/", 1)[-1].removesuffix(".json")
        q = dict(urllib.parse.parse_qsl(qs))
        self.queries.append((dataset, q))
        key = next(k for k, (d, _) in DATASETS.items() if d == dataset)
        body = self.rows.get(key, [])[: int(q.get("$limit", "50000"))]
        return 200, json.dumps(body).encode(), "application/json"


def test_fetch_with_limit_reads_the_other_datasets_for_the_kept_numbers() -> None:
    api = _Soda({"carriers": [{**CARRIER, "bus_telno": "8025551212"}, MEXICO],
                 "insurance": [POLICY], "authority_history": [GRANTED]})  # fmt: skip
    client = PoliteClient(transport=api, sleep=lambda s: None, now=lambda: AT)
    fetched = FMCSALicensingInsurance(client).fetch(FetchRequest({"prefix": "92", "limit": "1"}))
    body = json.loads(fetched.content)
    assert [r["usdot_number"] for r in body["carriers"]] == ["9241"]
    assert "bus_telno" not in body["carriers"][0]
    assert body["insurance"] == [POLICY] and body["revocations"] == []
    first, *rest = api.queries
    assert first[0] == "inys-ebih" and first[1]["$where"] == "starts_with(usdot_number, '92')"
    assert first[1]["$limit"] == "1" and "bus_telno" not in first[1]["$select"]
    assert sorted(d for d, _ in rest) == sorted(d for k, (d, _) in DATASETS.items()
                                                if k != "carriers")  # fmt: skip
    assert {q["$where"] for _, q in rest} == {"usdot_number IN ('9241')"}


def test_recorded_fixture_passes_the_adapter_contract(empty_db) -> None:  # type: ignore[no-untyped-def]
    from ..test_adapter_contract import check_contract

    check_contract(FMCSALicensingInsurance, sorted(FIXTURES.glob("*.json")), empty_db)
