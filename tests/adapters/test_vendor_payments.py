"""Government payee lists on Socrata (equity.adapters.vendor_payments)."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from equity.adapters.base import Fetched, FetchRequest
from equity.adapters.http import Response
from equity.adapters.rows import canonical_json
from equity.adapters.vendor_payments import (
    PAYMENTS_DIR,
    RECORD_TYPE,
    VendorPaymentsAdapter,
    VendorPaymentsConfigError,
    adapter_class,
    all_vendor_payment_adapters,
    load_payments,
    months_between,
)

from ..test_adapter_contract import ADAPTER_FIXTURES, check_contract
from ..test_fixture_privacy import _placeholders, _walk

AT = datetime(2026, 12, 9, tzinfo=UTC)
BASE: dict[str, Any] = {
    "source_id": "zz.test.payments", "state": "ZZ", "jurisdiction": "99", "portal":
    "https://x.test", "dataset": "aaaa-1111", "id_prefix": "ZZ:",
    "payee": {"name": "vendor", "id": "vid", "address": {"city": "city", "zip": "zip"}},
    "amount": "amt", "date": "paid", "partition": {"by": "month", "field": "paid"},
    "keep": ["dept"], "flags": ["flag"], "skip_names": ["Undisclosed"],
    "skip_pattern": "^PRIVACY-", "pii_fields": ["vendor"],
    "terms": {"url": "https://x.test/t", "summary": "test", "checked_on": date(2026, 12, 9)},
}  # fmt: skip


def _adapter(tmp_path: Path, **over: Any) -> type[VendorPaymentsAdapter]:
    data = {**BASE, **over}
    path = tmp_path / f"{data['source_id']}.yaml"
    path.write_text(yaml.safe_dump(data))
    return adapter_class(load_payments(path))


def _norm(cls: type[VendorPaymentsAdapter], body: dict[str, Any]) -> list[tuple[str, Any]]:
    f = Fetched(cls.source_id, "https://x.test", AT, 200, canonical_json(body), "")
    return [(r.table, dict(r.row)) for r in cls().normalize(f)]


class FakeSocrata:
    retries = 0
    backoff_s = 0.0

    def __init__(self, answers: list[list[dict[str, Any]]]) -> None:
        self.answers = answers
        self.queries: list[dict[str, str]] = []

    def sleep(self, s: float) -> None:
        pass

    def get(self, url: str, params: dict[str, str] | None = None) -> Response:
        self.queries.append(dict(params or {}))
        rows = self.answers.pop(0) if self.answers else []
        return Response(url, 200, json.dumps(rows).encode(), "application/json", AT)


def test_every_config_loads_with_unique_prefixes() -> None:
    adapters = all_vendor_payment_adapters()
    assert len(adapters) == len(sorted(PAYMENTS_DIR.glob("*.yaml"))) == 17
    assert max(Counter(c.config.id_prefix for c in adapters).values()) == 1
    for cls in adapters:
        c = cls.config
        assert c.pii_fields and c.name in c.pii_fields, cls.source_id
        assert c.state == cls.source_id.split(".")[0].upper()
        assert "tx.dallas" not in cls.source_id  # the owner excluded the Dallas checkbook
        assert c.checked_on == date(2026, 12, 9) and c.robots_checked_on == date(2026, 12, 9)
        text = (PAYMENTS_DIR / f"{cls.source_id}.yaml").read_text()
        assert "individuals as payees" in text, cls.source_id  # recorded per dataset


def test_config_errors(tmp_path: Path) -> None:
    for over, msg in (({"partition": {"by": "week", "field": "x"}}, "partition.by"),
                      ({"partition": {"by": "year_text", "field": "x"}}, "first_year"),
                      ({"partition": {"by": "value", "field": "x", "first": "2020-01"}}, "first"),
                      ({"bogus": 1}, "unknown keys"),
                      ({"payee": {"name": "v", "who": "x"}}, "unknown payee keys")):  # fmt: skip
        with pytest.raises(VendorPaymentsConfigError, match=msg):
            _adapter(tmp_path, **over)


def test_month_partitions_and_where(tmp_path: Path) -> None:
    cls = _adapter(tmp_path, where="kind != 'PAYROLL'")
    fake = FakeSocrata([[{"lo": "2024-11-03T00:00:00.000", "hi": "2025-02-01T00:00:00.000"}]])
    parts = list(cls(fake).partitions())  # type: ignore[arg-type]
    assert parts == [{"month": m} for m in ("2024-11", "2024-12", "2025-01", "2025-02")] + [
        {"rest": "1"}]  # fmt: skip
    assert fake.queries[0]["$where"] == "kind != 'PAYROLL'"
    a = cls()
    assert a.part_where({"month": "2024-12"}) == ("2024-12", (
        "(paid >= '2024-12-01T00:00:00' AND paid < '2025-01-01T00:00:00') "
        "AND (kind != 'PAYROLL')"))  # fmt: skip
    assert a.part_where({"rest": "1"})[1] == "(paid IS NULL) AND (kind != 'PAYROLL')"
    first = _adapter(tmp_path, source_id="zz.test.first",
                     partition={"by": "month", "field": "paid", "first": "2025-01"})  # fmt: skip
    fake = FakeSocrata([[{"lo": "1901-01-01T00:00:00.000", "hi": "2025-02-01T00:00:00.000"}]])
    assert list(first(fake).partitions())[:2] == [{"month": "2025-01"}, {"month": "2025-02"}]  # type: ignore[arg-type]
    assert first().part_where({"rest": "1"})[1] == ("paid IS NULL OR paid < '2025-01-01T00:00:00'")
    assert months_between(date(2024, 12, 5), date(2024, 12, 6)) == ["2024-12"]


def test_value_year_and_single_partitions(tmp_path: Path) -> None:
    cls = _adapter(tmp_path, partition={"by": "value", "field": "fy", "numeric": True})
    fake = FakeSocrata([[{"v": "2025", "n": "3"}, {"n": "1"}, {"v": "2024", "n": "9"}]])
    assert list(cls(fake).partitions()) == [{"value": "2024"}, {"value": "2025"}, {"rest": "1"}]  # type: ignore[arg-type]
    assert fake.queries[0]["$group"] == "fy"
    assert cls().part_where({"value": "2024"}) == ("V-2024", "fy = 2024")
    with pytest.raises(ValueError, match="not a number"):
        cls().part_where({"value": "1 OR 1=1"})
    text = _adapter(tmp_path, source_id="zz.test.q", partition={"by": "value", "field": "q"})
    assert text().part_where({"value": "2026-06-30T00:00:00.000"}) == (
        "V-2026-06-30",
        "q = '2026-06-30T00:00:00.000'",
    )
    assert text().window({"value": "2026-06-30T00:00:00.000"}) == (None, date(2026, 6, 30))
    yr = _adapter(tmp_path, source_id="zz.test.y",
                  partition={"by": "year_text", "field": "d", "first_year": 2024})  # fmt: skip
    parts = list(yr().partitions())
    assert parts[0] == {"year": "2024"} and parts[-1] == {"rest": "1"}
    assert yr().part_where({"year": "2025"}) == ("Y2025", "d like '%2025'")
    assert yr().part_where({"rest": "1"})[1].startswith("d IS NULL OR NOT (d like '%2024' OR")
    one = _adapter(tmp_path, source_id="zz.test.one", partition={"by": "none"})
    assert list(one().partitions()) == [{"all": "1"}]
    fake = FakeSocrata([[{"vendor": "ACME INC", "amt": "1"}]])
    body = json.loads(one(fake).fetch(FetchRequest({"all": "1", "limit": "5"})).content)  # type: ignore[arg-type]
    assert body["label"] == "ALL" and len(body["rows"]) == 1
    assert fake.queries[0]["$select"] == "vendor,vid,city,zip,amt,paid,dept,flag"
    assert fake.queries[0]["$limit"] == "5"


def test_rows_group_into_one_payee_record_and_placeholders_are_skipped(tmp_path: Path) -> None:
    cls = _adapter(tmp_path)
    rows = [
        {"vendor": "ACME INC", "vid": "7", "amt": "10", "paid": "2024-12-02T00:00:00.000",
         "city": "OLDTOWN", "zip": "11111"},
        {"vendor": "ACME INCORPORATED", "vid": "7", "amt": "5", "paid": "2024-12-20T00:00:00.000",
         "city": "NEWTOWN", "zip": "22222", "flag": "Settlement/Judgment"},
        {"vendor": "ACME INC", "vid": "7", "amt": "1", "paid": "2024-12-03T00:00:00.000"},
        {"vendor": "JANE ROE", "amt": "3", "paid": "2024-12-04T00:00:00.000"},
        {"vendor": "Undisclosed", "amt": "1"},
        {"vendor": "PRIVACY-FIRE", "amt": "1"},
        {"vendor": "2307612995", "amt": "1"},
        {"amt": "1"},
    ]  # fmt: skip
    out = _norm(cls, {"label": "2024-12", "part": {"month": "2024-12"}, "rows": rows})
    recs = [r for t, r in out if t == "source_record"]
    assert {r["record_type"] for r in recs} == {RECORD_TYPE}
    assert len(recs) == 2 and recs[0]["record_key"].startswith("2024-12/")
    biz = {r["sos_id"]: r for t, r in out if t == "business"}
    acme = biz["ZZ:2024-12/ID-7"]
    assert acme["name"] == "ACME INC"  # the most frequent spelling
    assert acme["valid_from"] == date(2024, 12, 2) and acme["valid_to"] == date(2024, 12, 31)
    assert acme["status_date"] == date(2024, 12, 20)
    addr = {r["address_id"]: r for t, r in out if t == "address"}
    assert addr[acme["principal_address_id"]]["zip5"] == "22222"  # the latest row's address
    roles = {r["sos_id"]: r for t, r in out if t == "business_role"}
    assert roles["ZZ:2024-12/ID-7"]["title"] == "PAYEE: SETTLEMENT/JUDGMENT"
    roe = next(s for s in biz if s != "ZZ:2024-12/ID-7")
    assert roe.startswith("ZZ:2024-12/H-") and roles[roe]["title"] == "PAYEE"
    parties = sorted(r["raw_name"] for t, r in out if t == "party")
    assert parties == ["ACME INC", "JANE ROE"]


def test_open_window_and_no_dates(tmp_path: Path) -> None:
    cls = _adapter(tmp_path, date=None, partition={"by": "value", "field": "fy"})
    out = _norm(cls, {"label": "V-2026", "part": {"value": "2026"}, "rows": [
        {"vendor": "ACME INC", "amt": "1"}]})  # fmt: skip
    biz = next(r for t, r in out if t == "business")
    assert biz["valid_from"] == AT.date() and biz["valid_to"] is None
    assert biz["status_date"] is None and biz["principal_address_id"] is None


def test_health_and_source_row(tmp_path: Path) -> None:
    cls = _adapter(tmp_path)
    assert cls(FakeSocrata([[{"vendor": "X"}]])).health().ok  # type: ignore[arg-type]
    assert not cls(FakeSocrata([[]])).health().ok  # type: ignore[arg-type]
    row = cls().source_row()
    assert row["kind"] == "sos" and row["base_url"] == "https://x.test/resource/aaaa-1111.json"
    assert row["robots_checked_on"] == date(2026, 12, 9) and row["cost_model"] == "free"


def test_fixtures_normalize_to_payees_and_are_pseudonymized(empty_db: Any) -> None:
    con = empty_db
    for cls in all_vendor_payment_adapters():
        files = sorted((ADAPTER_FIXTURES / cls.source_id).glob("*.json"))
        check_contract(cls, files, con)
        for path in files:
            f = Fetched(cls.source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
            tables = Counter(r.table for r in cls().normalize(f))
            assert tables["business"] > 0 and tables["party"] == tables["business"], path
            assert _walk(json.loads(path.read_text()), cls.pii_fields, _placeholders(cls)) == []
