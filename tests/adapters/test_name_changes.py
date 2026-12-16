"""CO and CT business name changes (equity.adapters.name_changes): as printed, offline."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from equity.adapters.base import Fetched
from equity.adapters.name_changes import (
    NEW,
    OLD,
    ColoradoNameChanges,
    ConnecticutNameChanges,
    co_old_name,
)
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json

FIX = Path(__file__).parents[1] / "fixtures" / "adapters"
AT = datetime(2026, 12, 15, tzinfo=UTC)


def _rows(source_id: str, body: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    f = Fetched(source_id, "https://x.test", AT, 200, canonical_json(body), "")
    return [(r.table, dict(r.row)) for r in by_source_id(source_id)().normalize(f)]  # type: ignore[abstract]


def _fixture(source_id: str) -> list[tuple[str, dict[str, Any]]]:
    path = next((FIX / source_id).resolve().glob("*.json"))
    f = Fetched(source_id, path.as_uri(), AT, 200, path.read_bytes(), "")
    return [(r.table, dict(r.row)) for r in by_source_id(source_id)().normalize(f)]  # type: ignore[abstract]


def _biz(rows: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, str, str, date, Any]]:
    return sorted((r["sos_id"], r["status"], r["name"], r["valid_from"], r["valid_to"])
                  for t, r in rows if t == "business")  # fmt: skip


def test_registered_with_terms() -> None:
    for cls, state in ((ColoradoNameChanges, "08"), (ConnecticutNameChanges, "09")):
        assert by_source_id(cls.source_id) is cls
        row = cls().source_row()  # type: ignore[abstract]
        assert row["jurisdiction"] == state and row["cost_model"] == "free"
        assert "Public Domain" in row["terms_summary"]


def test_co_old_name_is_read_only_where_printed() -> None:
    assert co_old_name({"historydes": "Entity Name Change", "comment": "OLD CO;"}) == "OLD CO"
    assert co_old_name({"historydes": "Statement Curing Delinquency",
                        "comment": "Change in registered agent information, Change of entity "
                                   "name from OLD CO, Delinquent May 1, 2024"}) == (
        "OLD CO, Delinquent May 1, 2024")  # fmt: skip
    assert co_old_name({"historydes": "Amendment", "comment": "Change of entity name"}) is None
    assert co_old_name({"historydes": "Amendment", "comment": "Change of entity name from"}) is None
    assert co_old_name({"historydes": "Entity Name Change"}) is None


def test_co_fixture_rows() -> None:
    rows = _fixture("co.sos.name_changes")
    t = Counter(table for table, _ in rows)
    assert t["business"] > 0 and t["source_record"] >= t["business"]
    biz = [r for tb, r in rows if tb == "business"]
    assert {r["status"] for r in biz} == {NEW, OLD}
    assert all(r["name"].startswith("TESTOWNER") for r in biz)
    for r in biz:  # old names end on the change; new names start on it, open-ended
        if r["status"] == OLD:
            assert r["valid_to"] == r["status_date"] and r["valid_from"] < r["valid_to"]
        else:
            assert r["valid_to"] is None and r["formed_on"] is None
    # one entity: its earliest change printed the old name (from formation), then four names
    names = sorted((f.isoformat(), s) for k, s, _n, f, _t in _biz(rows) if k == "19961139384")
    assert names == [("1996-10-25", OLD), ("2002-03-07", NEW), ("2015-01-06", NEW),
                     ("2017-05-01", NEW), ("2024-04-05", NEW)]  # fmt: skip
    keys = [r["record_key"] for tb, r in rows if tb == "business" and r["sos_id"] == "19961139384"]
    assert "19961139384@20241396946" in keys  # the filing id
    # formed and renamed the same day: no old-name row (no earlier day to date it from)
    assert [s for k, s, *_ in _biz(rows) if k == "19961139407"] == [NEW]


def test_ct_fixture_rows() -> None:
    rows = _fixture("ct.sos.name_changes")
    biz = _biz(rows)
    assert biz and {s for _, s, *_ in biz} == {NEW, OLD}
    mine = [(s, n, f.isoformat(), t) for k, s, n, f, t in biz if k == "0018y000008aR27AAE"]
    old = [m for m in mine if m[0] == OLD]
    assert old == [(OLD, "TESTOWNER CA184D INC", "2023-02-27", date(2025, 8, 25))]
    assert sorted(f for s, _n, f, _t in mine if s == NEW) == [
        "2025-08-25", "2026-03-05", "2026-04-02", "2026-05-05"]  # fmt: skip
    assert not [r for t, r in rows if t == "data_issue"]  # the chain is consistent


def test_ct_same_day_future_missing_and_differing_old_names() -> None:
    body = {"rows": [
        {"unique_key": "K1", "business_name_old": "TESTOWNER A LLC",
         "business_name_new": "TESTOWNER B LLC", "name_change_date": "2020-01-02T00:00:00.000"},
        {"unique_key": "K1", "business_name_old": "TESTOWNER B LLC",
         "business_name_new": "TESTOWNER C LLC", "name_change_date": "2020-01-02T00:00:00.000"},
        {"unique_key": "K1", "business_name_old": "TESTOWNER Z LLC",
         "business_name_new": "TESTOWNER D LLC", "name_change_date": "2021-05-06T00:00:00.000"},
        {"unique_key": "K1", "business_name_old": "TESTOWNER D LLC",
         "business_name_new": "TESTOWNER E LLC", "name_change_date": "2027-01-01T00:00:00.000"},
        {"unique_key": "K2", "business_name_old": "TESTOWNER X INC",
         "business_name_new": "TESTOWNER Y INC"},
    ], "master": [{"id": "K1", "date_registration": "2019-03-04T00:00:00.000"},
                  {"id": "K2", "date_registration": "2019-03-04T00:00:00.000"}]}  # fmt: skip
    rows = _rows("ct.sos.name_changes", body)
    assert _biz(rows) == [
        ("K1", NEW, "TESTOWNER C LLC", date(2020, 1, 2), None),
        ("K1", NEW, "TESTOWNER D LLC", date(2021, 5, 6), None),
        ("K1", OLD, "TESTOWNER A LLC", date(2019, 3, 4), date(2020, 1, 2)),
    ]
    issues = Counter(r["issue_code"] for t, r in rows if t == "data_issue")
    assert issues == {"name_change_same_day": 1, "name_change_old_name_differs": 1,
                      "name_change_after_read": 1, "name_change_missing_fields": 1}  # fmt: skip
    differs = next(r for t, r in rows if t == "data_issue"
                   and r["issue_code"] == "name_change_old_name_differs")  # fmt: skip
    assert differs["detail"] == {"sos_id": "K1", "date": "2021-05-06",
                                 "old_name": "TESTOWNER Z LLC",
                                 "previous_new_name": "TESTOWNER C LLC"}  # fmt: skip
    # every source record key is unique (two changes on one day get #2)
    keys = [r["record_key"] for t, r in rows if t == "source_record"]
    assert len(keys) == len(set(keys)) and "K1@2020-01-02#2" in keys


def test_no_master_date_no_old_name_row() -> None:
    body = {"rows": [{"unique_key": "K1", "business_name_old": "TESTOWNER A LLC",
                      "business_name_new": "TESTOWNER B LLC",
                      "name_change_date": "2020-01-02T00:00:00.000"}], "master": []}  # fmt: skip
    assert [s for _, s, *_ in _biz(_rows("ct.sos.name_changes", body))] == [NEW]


def test_co_scrub_keeps_one_pseudonym_per_name() -> None:
    raw = {"rows": [
        {"entityid": "1", "historydes": "Entity Name Change", "comment": "ACME LLC;",
         "name": "ACME TWO LLC"},
        {"entityid": "1", "historydes": "Amendment", "name": "ACME THREE LLC",
         "comment": "Change of entity name from ACME TWO LLC"},
        {"entityid": "1", "historydes": "Amendment", "comment": "Change of entity name",
         "name": "ACME FOUR LLC"},
    ], "master": []}  # fmt: skip
    out = __import__("json").loads(ColoradoNameChanges.scrub_fixture(canonical_json(raw)))
    r0, r1, r2 = out["rows"]
    assert r0["comment"].startswith("TESTOWNER") and r0["name"].startswith("TESTOWNER")
    assert r1["comment"] == "Change of entity name from " + r0["name"]
    assert r2["comment"] == "Change of entity name"


class FakeSocrata:
    """Answers the planner (distinct ids after a key), the row and master queries, and the
    dataset's column list, from canned rows."""

    retries = 0
    backoff_s = 0.0

    def __init__(self, rows: list[dict[str, Any]], master: list[dict[str, Any]],
                 columns: list[str]) -> None:  # fmt: skip
        self.rows, self.master, self.columns = rows, master, columns
        self.queries: list[tuple[str, dict[str, str]]] = []

    def sleep(self, s: float) -> None:
        pass

    def get(self, url: str, params: dict[str, str] | None = None) -> Any:
        from equity.adapters.http import Response

        p = dict(params or {})
        self.queries.append((url, p))
        if "/api/views/" in url:
            body: Any = {"columns": [{"fieldName": c} for c in self.columns]}
        elif "enwv-52we" in url and p.get("$select", "").startswith("distinct"):
            w = p["$where"]
            last = w.split("> '")[1].rstrip("'") if "> '" in w else None
            keys = sorted({r["unique_key"] for r in self.rows})
            body = [{"k": k} for k in keys if last is None or k > last][: int(p["$limit"])]
        elif "enwv-52we" in url:
            body = self.rows
        else:
            body = self.master
        return Response(url, 200, __import__("json").dumps(body).encode(),
                        "application/json", AT)  # fmt: skip


def test_plan_fetch_and_health_offline(monkeypatch: Any) -> None:
    import equity.adapters.name_changes as nc
    from equity.adapters.base import FetchRequest

    rows = [{"unique_key": k, "business_name_old": "TESTOWNER A LLC",
             "business_name_new": "TESTOWNER B LLC", "name_change_date": "2024-01-02T00:00:00"}
            for k in ("K1", "K2", "K3")]  # fmt: skip
    master = [{"id": "K1", "date_registration": "2020-01-01T00:00:00"}]
    fake = FakeSocrata(rows, master, ["unique_key", "business_name_old", "business_name_new",
                                      "name_change_date"])  # fmt: skip
    monkeypatch.setattr(nc, "PLAN_KEYS", 2)
    a = ConnecticutNameChanges(client=fake)  # type: ignore[arg-type]
    assert list(a.partitions()) == [{"lo": "K1", "hi": "K3"}, {"lo": "K3", "hi": ""}]
    f = a.fetch(FetchRequest({"lo": "K1", "hi": "K3", "limit": "10"}))
    body = __import__("json").loads(f.content)
    assert body["master"] == master and len(body["rows"]) == 3
    assert "unique_key >= 'K1' AND unique_key < 'K3'" in body["where"]
    master_q = [p for u, p in fake.queries if "n7gp-d28j" in u]
    assert master_q and master_q[0]["$where"] == "id in ('K1','K2','K3')"
    assert a.health().ok
    fake.columns = ["unique_key"]
    assert not a.health().ok


def test_co_master_ids_are_numbers() -> None:
    fake = FakeSocrata([], [], [])
    a = ColoradoNameChanges(client=fake)  # type: ignore[arg-type]
    assert a._master(["123", "Not Indexed", "456"]) == []
    assert fake.queries[0][1]["$where"] == "entityid in (123,456)"
    assert a.change_targets() == (
        ("socrata", "https://data.colorado.gov/api/views/casm-dbbj.json"),
        ("socrata", "https://data.colorado.gov/api/views/4ykn-tg5h.json"))  # fmt: skip
