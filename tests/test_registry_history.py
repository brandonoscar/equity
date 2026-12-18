"""Registry role history: roles an earlier registry snapshot listed and the latest does not,
with the last day a snapshot listed them (equity.registry_history). Offline."""

from __future__ import annotations

import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from equity import refresh, registry_history
from equity.adapters.base import Fetched
from equity.adapters.registry import by_source_id
from equity.adapters.rows import canonical_json
from equity.schema.bulk import load_bulk
from equity.schema.clock import fixed_clock
from equity.schema.migrate import migrate

SID = "co.sos.business"
T1 = datetime(2026, 10, 1, 6, tzinfo=UTC)
T2 = datetime(2026, 11, 2, 6, tzinfo=UTC)


def _entity(eid: str, agent_last: str) -> dict[str, Any]:
    return {"entityid": eid, "entityname": f"TESTOWNER CO {eid} LLC",
            "entityformdate": "2019-05-06T00:00:00.000", "agentfirstname": "TESTOWNER",
            "agentlastname": agent_last, "agentprincipaladdress1": "1 TEST ST",
            "agentprincipalcity": "DENVER", "agentprincipalstate": "CO",
            "agentprincipalzipcode": "80202"}  # fmt: skip


def _build(src: Path, at: datetime, entities: list[dict[str, Any]]) -> None:
    """The source's business_role and party Parquet as one registry build leaves them."""
    f = Fetched(SID, f"https://x.test/{at.date()}", at, 200,
                canonical_json({"entities": entities}), "")  # fmt: skip
    by_table: dict[str, list[dict[str, Any]]] = {}
    for r in by_source_id(SID)().normalize(f):  # type: ignore[abstract]
        by_table.setdefault(r.table, []).append(dict(r.row))
    con = duckdb.connect()
    migrate(con, fixed_clock(at))
    for t in ("business_role", "party"):
        load_bulk(con, t, by_table[t], fixed_clock(at))
        shutil.rmtree(src / t, ignore_errors=True)
        (src / t).mkdir(parents=True)
        con.execute(f"COPY {t} TO '{src / t / '00000.parquet'}' (FORMAT PARQUET)")
    con.close()


def _history(src: Path) -> list[tuple[Any, ...]]:
    return duckdb.sql(
        f"SELECT r.sos_id, p.raw_name, r.role, r.valid_from, r.valid_to "
        f"FROM read_parquet('{src / 'business_role' / registry_history.LAKE_FILE}') r "
        f"LEFT JOIN read_parquet('{src / 'party' / registry_history.LAKE_FILE}') p "
        "USING (party_id) ORDER BY ALL").fetchall()  # fmt: skip


def test_registry_sources() -> None:
    ids = registry_history.registry_sources()
    assert {"co.sos.business", "ct.sos.business", "dc.dlcp.business"} <= ids
    assert "co.sos.name_changes" not in ids and "us.fmcsa.carriers" not in ids


def test_one_snapshot_derives_nothing(tmp_path: Path) -> None:
    src = tmp_path / SID
    _build(src, T1, [_entity("1", "ALPHA")])
    assert registry_history.snapshot(src, "2026-10-01") is not None
    logged: list[str] = []
    out = registry_history.run(tmp_path, log=logged.append)
    assert out == {SID: {"snapshots": 1, "roles_last_seen": 0, "parties": 0}}
    assert logged == [f"{SID}: 1 snapshot(s), nothing derived"]
    assert not (src / "business_role" / registry_history.LAKE_FILE).exists()


def test_role_absent_from_the_next_snapshot_gets_last_seen(tmp_path: Path) -> None:
    src = tmp_path / SID
    _build(src, T1, [_entity("1", "ALPHA"), _entity("2", "BETA")])
    registry_history.snapshot(src, "2026-10-01")
    _build(src, T2, [_entity("1", "GAMMA"), _entity("2", "BETA")])  # entity 1's agent changed
    registry_history.snapshot(src, "2026-11-02")
    res = registry_history.write_lake(src)
    assert res == {"snapshots": 2, "roles_last_seen": 1, "parties": 1}
    # the last snapshot listing ALPHA was read on T1: that is the last day it was seen
    assert _history(src) == [("1", "TESTOWNER ALPHA", "registered_agent", date(2019, 5, 6),
                              date(2026, 10, 1))]  # fmt: skip
    # the next snapshot leaves the history file out of the copy; a re-run is identical
    registry_history.snapshot(src, "2026-11-03")
    n = duckdb.sql(f"SELECT count(*) FROM read_parquet('{src}/_snapshots/2026-11-03/"
                   f"{registry_history.ROLES}')").fetchall()  # fmt: skip
    assert n == [(2,)]
    before = (src / "business_role" / registry_history.LAKE_FILE).read_bytes()
    assert registry_history.write_lake(src)["roles_last_seen"] == 1
    assert (src / "business_role" / registry_history.LAKE_FILE).read_bytes() == before
    # listed again later: no longer a role the latest snapshot lacks
    _build(src, T2 + timedelta(days=30), [_entity("1", "ALPHA"), _entity("2", "BETA")])
    registry_history.snapshot(src, "2026-12-02")
    assert registry_history.write_lake(src)["roles_last_seen"] == 1  # now GAMMA
    assert [r[1] for r in _history(src)] == ["TESTOWNER GAMMA"]


def test_refresh_finish_snapshots_a_registry(tmp_path: Path) -> None:
    rule = refresh.Rule((SID,), (), timedelta(days=30), "rebuild")
    src = tmp_path / SID
    (src / "_parts").mkdir(parents=True)
    (src / "_counts.json").write_text('{"business_role": 1}')
    _build(src, T1, [_entity("1", "ALPHA")])
    refresh.finish(SID, tmp_path, T1, rule)
    _build(src, T2, [_entity("1", "GAMMA")])
    refresh.finish(SID, tmp_path, T2, rule)
    assert registry_history.snapshot_days(src) == ["2026-10-01", "2026-11-02"]
    assert [r[1] for r in _history(src)] == ["TESTOWNER ALPHA"]
    assert registry_history.status(tmp_path)[SID]["roles_last_seen"] == 1


def test_cli_snapshot_lake_and_status(tmp_path: Path, capsys: Any) -> None:
    src = tmp_path / SID
    _build(src, T1, [_entity("1", "ALPHA")])
    lake = ["--lake", str(tmp_path)]
    assert registry_history.main([*lake, "snapshot", SID, "us.fmcsa.carriers",
                                  "--day", "2026-10-01"]) == 0  # fmt: skip
    _build(src, T2, [_entity("1", "GAMMA")])
    assert registry_history.main([*lake, "snapshot", SID, "--day", "2026-11-02"]) == 0
    assert registry_history.main([*lake, "lake"]) == 0
    assert registry_history.main([*lake, "status"]) == 0
    out = capsys.readouterr()
    assert "not a business registry source" in out.err
    assert '"roles_last_seen": 1' in out.out
    assert registry_history.snapshot(tmp_path / "dc.dlcp.business", "2026-11-02") is None
