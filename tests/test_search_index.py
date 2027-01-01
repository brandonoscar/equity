"""Search index and search, on a tiny synthetic lake written as Parquet (no network)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity.search import address_search, query_key, search, show
from equity.search_index import FileSource, build, compact, connect, status

T = "TIMESTAMPTZ '2026-01-01 00:00:00+00'"


def _write(lake: Path, source_id: str, table: str, rows: list[dict[str, Any]]) -> None:
    out = lake / source_id / table
    out.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM read_json_auto(?)", [_json(lake, rows)])
    con.execute(f"COPY t TO '{out / '00000.parquet'}' (FORMAT parquet)")


def _json(lake: Path, rows: list[dict[str, Any]]) -> str:
    p = lake / f"_rows_{abs(hash(json.dumps(rows, sort_keys=True)))}.json"
    p.write_text("\n".join(json.dumps(r) for r in rows))
    return str(p)


def _finish(lake: Path, source_id: str, counts: dict[str, int]) -> None:
    (lake / source_id / "_counts.json").write_text(json.dumps(counts))


class MemStore:
    """An object store in memory, with the calls equity.search_index makes of a real one."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def upload(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    def download(self, key: str) -> bytes:
        return self.objects[key]

    def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
        rest = {k[len(prefix) :]: len(v) for k, v in self.objects.items() if k.startswith(prefix)}
        return ({k: n for k, n in rest.items() if "/" not in k},
                sorted({k.split("/")[0] for k in rest if "/" in k}))  # fmt: skip


def _party(pid: str, name: str, kind: str, sid: str, addr: str | None = None) -> dict[str, Any]:
    return {"party_id": pid, "raw_name": name, "party_kind": kind, "org_form": None,
            "address_id": addr, "source_id": sid, "jurisdiction": "39049",
            "superseded_at": None}  # fmt: skip


@pytest.fixture
def lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    p = "oh.franklin.parcels"
    _write(lake, p, "party", [
        _party("o1", "SMITH, JOHN A", "unknown", p, "a1"),
        _party("o2", "ACME HOLDINGS LLC", "org", p),
        _party("o3", "SMYTH JOHN A", "unknown", p),
        _party("o4", "LUCAS JOHN S", "unknown", p),
        _party("o5", "old name", "unknown", p) | {"superseded_at": "2026-02-01T00:00:00Z"},
    ])  # fmt: skip
    _write(lake, p, "owner_snapshot", [
        {"party_id": "o1", "parcel_uid": "39049-010-1", "observed_on": "2026-11-01",
         "source_id": p, "superseded_at": None},
        {"party_id": "o2", "parcel_uid": "39049-010-2", "observed_on": "2026-11-01",
         "source_id": p, "superseded_at": None},
    ])  # fmt: skip
    _write(lake, p, "parcel", [
        {"parcel_uid": "39049-010-1", "jurisdiction": "39049", "parid_raw": "010-1",
         "situs_address_id": "a1", "land_use_code": "510", "source_id": p,
         "superseded_at": None},
        {"parcel_uid": "39049-010-2", "jurisdiction": "39049", "parid_raw": "010-2",
         "situs_address_id": None, "land_use_code": "400", "source_id": p,
         "superseded_at": None},
    ])  # fmt: skip
    _write(lake, p, "parcel_assessment", [
        {"parcel_uid": "39049-010-1", "tax_year": 2024, "appraised_total": 150000.0,
         "assessed_value": 52500.0, "valid_from": "2024-01-01", "source_id": p,
         "superseded_at": None},
        {"parcel_uid": "39049-010-1", "tax_year": 2025, "appraised_total": 180000.0,
         "assessed_value": 63000.0, "valid_from": "2025-01-01", "source_id": p,
         "superseded_at": None},
    ])  # fmt: skip
    _write(lake, p, "address", [
        {"address_id": "a1", "line1": "123 MAIN STREET", "city": "COLUMBUS", "state": "OH",
         "zip5": "43215"},
    ])  # fmt: skip
    _finish(lake, p, {"party": 4, "parcel": 2})
    d = "oh.cuyahoga.liens"
    _write(lake, d, "party", [_party("d1", "John A. Smith", "unknown", d, "a1")])
    _write(lake, d, "instrument", [
        {"instrument_uid": "i1", "doc_type": "JUDGMENT_LIEN", "doc_type_raw": "JL",
         "recorded_on": "2025-06-01", "principal_amount": 12500.0, "source_id": d,
         "superseded_at": None},
    ])  # fmt: skip
    _write(lake, d, "instrument_parcel", [
        {"instrument_uid": "i1", "parcel_uid": "39049-010-1", "method": "index_parcel_id",
         "source_id": d, "superseded_at": None},
    ])  # fmt: skip
    _write(lake, d, "instrument_party", [
        {"instrument_uid": "i1", "party_id": "d1", "role": "debtor", "source_id": d,
         "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, d, {"party": 1, "instrument": 1})
    b = "oh.sos.business"
    _write(lake, b, "business", [
        {"sos_id": "B7", "name": "Acme Holdings, L.L.C.", "org_form": "LLC", "status": "Active",
         "formed_on": "2019-03-01", "source_id": b, "superseded_at": None},
    ])  # fmt: skip
    _write(lake, b, "party", [_party("m1", "JOHN A SMITH", "unknown", b)])
    _write(lake, b, "business_role", [
        {"sos_id": "B7", "party_id": "m1", "role": "member", "title": "Managing member",
         "source_id": b, "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, b, {"business": 1, "party": 1})
    return lake


@pytest.fixture
def cat(lake: Path, tmp_path: Path) -> duckdb.DuckDBPyConnection:
    con = connect(tmp_path / "c.duckdb")
    assert build(con, FileSource(lake), log=lambda _m: None) == [
        "oh.cuyahoga.liens", "oh.franklin.parcels", "oh.sos.business"]  # fmt: skip
    return con


def test_query_key_ignores_order_punctuation_and_suffixes(cat: duckdb.DuckDBPyConnection) -> None:
    assert query_key(cat, "Smith, John A. Jr") == query_key(cat, "JOHN A SMITH") == "A JOHN SMITH"


def test_exact_hits_carry_their_links(cat: duckdb.DuckDBPyConnection) -> None:
    hits = search(cat, "john a smith")
    top = [(h.source_id, h.rule, h.score) for h in hits if h.rule == "exact"]
    assert top == [("oh.sos.business", "exact", 1.0), ("oh.cuyahoga.liens", "exact", 1.0),
                   ("oh.franklin.parcels", "exact", 1.0)]  # fmt: skip
    debtor = next(h for h in hits if h.source_id == "oh.cuyahoga.liens")
    assert (debtor.debts, debtor.debt_amount, debtor.documents) == (1, 12500.0, 1)
    assert debtor.address == "123 MAIN STREET, COLUMBUS, OH 43215"
    owner = next(h for h in hits if h.source_id == "oh.franklin.parcels" and h.rule == "exact")
    assert (owner.parcels, owner.parcel_value) == (1, 180000.0)  # latest assessment only


def test_rules_rank_partial_and_similar_names(cat: duckdb.DuckDBPyConnection) -> None:
    rules = {h.raw_name: h.rule for h in search(cat, "JOHN SMITH")}
    assert rules["SMITH, JOHN A"] == "all_words"
    assert rules["SMYTH JOHN A"] == "sounds_like"
    assert "LUCAS JOHN S" not in rules  # two initials would be needed: not a match
    assert search(cat, "nobody here") == []
    assert search(cat, "") == []


def test_filters_and_superseded_rows(cat: duckdb.DuckDBPyConnection) -> None:
    assert {h.state for h in search(cat, "john a smith", state="oh")} == {"OH"}
    assert search(cat, "john a smith", state="TX") == []
    assert [h.raw_name for h in search(cat, "acme holdings", kind="org")] == [
        "ACME HOLDINGS LLC", "Acme Holdings, L.L.C."]  # fmt: skip
    assert [h.party_kind for h in search(cat, "acme holdings", kind="business")] == ["business"]
    assert search(cat, "old name") == []  # superseded in the lake


def test_show_lists_parcels_documents_and_same_name(cat: duckdb.DuckDBPyConnection) -> None:
    e = show(cat, "oh.franklin.parcels:o1")
    assert e is not None
    assert [(p["parcel_uid"], p["tax_year"], p["situs_line1"]) for p in e.parcels] == [
        ("39049-010-1", 2025, "123 MAIN STREET")]  # fmt: skip
    assert [s["ref"] for s in e.same_name] == ["oh.cuyahoga.liens:d1", "oh.sos.business:m1"]
    d = show(cat, "oh.cuyahoga.liens:d1")
    assert d is not None and [x["doc_type"] for x in d.documents] == ["JUDGMENT_LIEN"]
    assert show(cat, "oh.franklin.parcels:nope") is None


def test_show_lists_records_a_same_name_party_is_owed(cat: duckdb.DuckDBPyConnection) -> None:
    # A lien elsewhere names a JOHN A SMITH as its creditor: a receivable lead for o1.
    s = "oh.cuyahoga.liens"
    cat.execute(f"INSERT INTO names BY NAME SELECT '{s}' AS source_id, 'c9' AS party_id, "
                "'JOHN A SMITH' AS raw_name, 'unknown' AS party_kind, "
                "name_key('JOHN A SMITH') AS name_key")  # fmt: skip
    cat.execute(f"INSERT INTO instruments BY NAME SELECT '{s}' AS source_id, "
                "'i2' AS instrument_uid, 'JUDGMENT_LIEN' AS doc_type, "
                "DATE '2024-01-02' AS recorded_on, 5000.0 AS amount")  # fmt: skip
    cat.execute(f"INSERT INTO instrument_parties BY NAME SELECT '{s}' AS source_id, "
                "'i2' AS instrument_uid, 'c9' AS party_id, 'creditor' AS role")  # fmt: skip
    e = show(cat, "oh.franklin.parcels:o1")
    assert e is not None
    assert [(h["kind"], h["ref"], h["role"], h["record_uid"], h["amount"])
            for h in e.held_as_creditor] == [
        ("document", "oh.cuyahoga.liens:c9", "creditor", "i2", 5000.0)]  # fmt: skip


def test_address_search_normalizes_the_street(cat: duckdb.DuckDBPyConnection) -> None:
    found = address_search(cat, "123 Main St.", zip5="43215")
    assert [p["parcel_uid"] for p in found["parcels"]] == ["39049-010-1"]
    assert sorted(p["ref"] for p in found["parties"]) == [
        "oh.cuyahoga.liens:d1", "oh.franklin.parcels:o1"]  # fmt: skip
    assert address_search(cat, "999 Elm St", zip5="43215") == {"parcels": [], "parties": []}


def test_rebuild_only_reindexes_changed_sources(cat: duckdb.DuckDBPyConnection, lake: Path) -> None:
    src = FileSource(lake)
    assert build(cat, src, log=lambda _m: None) == []
    _finish(lake, "oh.cuyahoga.liens", {"party": 1, "instrument": 1, "x": 1})
    assert build(cat, src, log=lambda _m: None) == ["oh.cuyahoga.liens"]
    assert cat.execute("SELECT count(*) FROM names WHERE source_id = 'oh.cuyahoga.liens'"
                       ).fetchone() == (1,)  # fmt: skip
    shutil.rmtree(lake / "oh.cuyahoga.liens")
    logs: list[str] = []
    build(cat, src, log=logs.append)
    assert logs[0].startswith("dropped oh.cuyahoga.liens (no longer in the lake)")
    assert {h.source_id for h in search(cat, "john a smith")} == {
        "oh.franklin.parcels", "oh.sos.business"}  # fmt: skip


def test_compact_and_status(cat: duckdb.DuckDBPyConnection) -> None:
    compact(cat)
    assert cat.execute("SELECT debtor_refs FROM debtor_owner_candidates").fetchall() == [
        (["oh.cuyahoga.liens:d1"],)]  # fmt: skip
    text = status(cat)
    assert text.startswith("3 sources indexed")
    assert "names" in text and search(cat, "john a smith")


def test_read_only_catalog_searches(cat: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    cat.close()
    ro = connect(tmp_path / "c.duckdb", read_only=True)
    assert search(ro, "john a smith")
    assert address_search(ro, "123 main street")["parcels"]


def test_remote_source_lists_built_sources_and_part_urls() -> None:
    from equity.lake_sync import Store
    from equity.search_index import RemoteSource

    bundles = {"a.b.parcels": {"_counts.json": "{}"}, "a.c.parcels": {"_plan.json": "[]"}}

    def transport(method: str, url: str, data: bytes | None, headers: dict[str, str]) -> bytes:
        if url.endswith("/object/list/lake"):
            prefix = json.loads(data or b"{}")["prefix"]
            if prefix == "derived/":
                dirs = [{"name": n, "metadata": None} for n in ("oh", "sale_listings")]
                return json.dumps(dirs).encode()
            if prefix == "derived/oh/":
                files = [{"name": "matches.parquet", "metadata": {"size": 5}},
                         {"name": "summary.json", "metadata": {"size": 9}}]  # fmt: skip
                return json.dumps(files).encode()
            if prefix == "":
                return json.dumps([{"name": k, "metadata": None} for k in
                                   (*bundles, "archive")]).encode()  # fmt: skip
            return json.dumps([{"name": "00000.parquet", "metadata": {"size": 1}},
                               {"name": "_x.json", "metadata": {"size": 1}}]).encode()  # fmt: skip
        sid = url.split("/object/lake/")[1].split("/")[0]
        if sid not in bundles:
            raise OSError("404")
        return json.dumps(bundles[sid]).encode()

    store = Store(base_url="https://x.test/storage/v1", transport=transport,
                  sleep=lambda _s: None, log=lambda _m: None)  # fmt: skip
    src = RemoteSource(store)
    assert src.sources() == ["a.b.parcels"]  # unfinished and non-source folders skipped
    assert src.sources(["a.b.parcels", "zz.none"]) == ["a.b.parcels"]
    assert len(src.version("a.b.parcels")) == 16
    assert src.derived() == {"OH": {
        "matches": "https://x.test/storage/v1/object/lake/derived/oh/matches.parquet"}}  # fmt: skip
    assert len(src.derived_version("OH", {})) == 16
    assert src.files("a.b.parcels", "party") == [
        "https://x.test/storage/v1/object/lake/a.b.parcels/party/00000.parquet"]  # fmt: skip


def test_states_filter_force_and_city_address(lake: Path, tmp_path: Path) -> None:
    con = connect(tmp_path / "s.duckdb")
    assert build(con, FileSource(lake), states=["oh"], log=lambda _m: None) == [
        "oh.cuyahoga.liens", "oh.franklin.parcels", "oh.sos.business"]  # fmt: skip
    assert build(con, FileSource(lake), states=["TX"], log=lambda _m: None) == []
    assert build(con, FileSource(lake), only=["oh.cuyahoga.liens"], force=True,
                 log=lambda _m: None) == ["oh.cuyahoga.liens"]  # fmt: skip
    hits = address_search(con, "123 main street", city="Columbus")
    assert [p["parcel_uid"] for p in hits["parcels"]] == ["39049-010-1"]
    assert address_search(con, "   ") == {"parcels": [], "parties": []}


def test_views_and_saved_macros_for_sql_clients(
    cat: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    q = ("SELECT state, debts, debt_amount, parcels, parcel_value, debtor_refs, owner_refs, "
         "parcel_uids FROM v_debtor_owner_candidates")  # fmt: skip
    rows = cat.execute(q).fetchall()
    assert rows == [("OH", 1, 12500.0, 1, 180000.0, ["oh.cuyahoga.liens:d1"],
                     ["oh.franklin.parcels:o1"], ["39049-010-1"])]  # fmt: skip
    cat.close()
    plain = duckdb.connect(str(tmp_path / "c.duckdb"), read_only=True)  # no helper macros
    assert plain.execute("SELECT name_key('Smith, John A.')").fetchone() == ("A JOHN SMITH",)
    assert plain.execute("SELECT count(*) FROM v_owner_parcels").fetchone() == (2,)


def test_sounds_like_survives_a_typo_in_every_word(cat: duckdb.DuckDBPyConnection) -> None:
    hits = {h.raw_name: h.rule for h in search(cat, "JON SMYTHE")}
    assert hits["SMITH, JOHN A"] == "sounds_like"  # JON~JOHN, SMYTHE~SMITH (Soundex)
    assert cat.execute("SELECT soundex('ASHCRAFT'), soundex('TYMCZAK'), soundex('42')"
                       ).fetchone() == ("A261", "T522", "42")  # fmt: skip


def test_business_hit_and_its_people(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search import show_business

    firm = next(h for h in search(cat, "Acme Holdings") if h.party_kind == "business")
    assert (firm.ref, firm.officers) == ("oh.sos.business:business:B7", 1)
    member = next(h for h in search(cat, "john a smith") if h.source_id == "oh.sos.business")
    assert member.businesses == 1
    b = show_business(cat, firm.ref)
    assert b is not None and b["status"] == "Active"
    assert [(p["role"], p["raw_name"], p["parcels_under_same_name"]) for p in b["people"]] == [
        ("member", "JOHN A SMITH", 1)]  # fmt: skip
    assert show_business(cat, "oh.sos.business:business:none") is None


def test_role_last_seen_shows_beside_the_role(cat: duckdb.DuckDBPyConnection) -> None:
    from datetime import date

    from equity.search import show, show_business

    ref = "oh.sos.business:business:B7"
    b = show_business(cat, ref)
    assert b is not None and [p["role_valid_to"] for p in b["people"]] == [None]
    row = cat.execute("SELECT party_id FROM business_roles WHERE sos_id = 'B7'").fetchone()
    assert row is not None
    cat.execute("INSERT INTO role_last_seen VALUES ('oh.sos.business', 'B7', ?, 'member', "
                "DATE '2026-10-01')", [row[0]])  # fmt: skip
    b = show_business(cat, ref)
    assert b is not None and [p["role_valid_to"] for p in b["people"]] == [date(2026, 10, 1)]
    e = show(cat, f"oh.sos.business:{row[0]}")
    assert e is not None and [x["role_valid_to"] for x in e.businesses] == [date(2026, 10, 1)]


def test_network_walks_parcels_documents_names_and_addresses(
    cat: duckdb.DuckDBPyConnection,
) -> None:
    from equity.search import network

    g = network(cat, "oh.cuyahoga.liens:d1", hops=2)
    ids = {n["id"] for n in g["nodes"]}
    assert {"party:oh.cuyahoga.liens:d1", "doc:oh.cuyahoga.liens:i1",
            "party:oh.franklin.parcels:o1", "parcel:39049-010-1",
            "business:oh.sos.business:B7"} <= ids  # fmt: skip
    kinds = {(e["from"], e["to"], e["kind"]) for e in g["edges"]}
    assert ("party:oh.cuyahoga.liens:d1", "doc:oh.cuyahoga.liens:i1", "party_to:debtor") in kinds
    assert ("party:oh.cuyahoga.liens:d1", "party:oh.franklin.parcels:o1", "same_address") in kinds
    assert ("party:oh.franklin.parcels:o1", "parcel:39049-010-1", "owns") in kinds
    one = network(cat, "oh.cuyahoga.liens:d1", hops=1)
    assert "business:oh.sos.business:B7" not in {n["id"] for n in one["nodes"]}  # 2 hops away


def test_an_old_word_index_is_rebuilt(lake: Path, tmp_path: Path) -> None:
    db = tmp_path / "old.duckdb"
    con = connect(db)
    build(con, FileSource(lake), log=lambda _m: None)
    con.execute("CREATE OR REPLACE TABLE name_words AS "
                "SELECT 'X' AS word, 'oh.x' AS source_id, 'p' AS party_id")  # fmt: skip
    con.execute("DROP TABLE word_sounds")
    con.close()
    con = connect(db)  # migrates
    assert search(con, "john a smith")[0].rule == "exact"
    assert con.execute("SELECT count(*) > 0 FROM word_sounds").fetchone() == (True,)


def test_parallel_build_matches_the_serial_one(lake: Path, tmp_path: Path) -> None:
    serial = connect(tmp_path / "a.duckdb")
    build(serial, FileSource(lake), log=lambda _m: None)
    par = connect(tmp_path / "b.duckdb")
    got = build(par, FileSource(lake), log=lambda _m: None, workers=3,
                scratch=tmp_path / "scratch")  # fmt: skip
    assert got == ["oh.cuyahoga.liens", "oh.franklin.parcels", "oh.sos.business"]
    for t in ("names", "owners", "parcel_values", "instruments", "businesses", "name_words"):
        q = f"SELECT * FROM {t} ORDER BY ALL"
        assert serial.execute(q).fetchall() == par.execute(q).fetchall(), t
    assert not any((tmp_path / "scratch").glob("*/_counts.json"))  # scratch cleaned up


def test_benchmark_reports_recall_and_latency(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search import benchmark

    b = benchmark(cat, n=10, top=10)
    assert b["queries"] >= 3
    assert b["as_written"]["name_recall"] == 1.0
    assert 0 <= b["one_typo"]["record_recall"] <= b["one_typo"]["name_recall"] <= 1
    assert b["as_written"]["p95_s"] >= b["as_written"]["p50_s"] >= 0


def test_export_and_pull_round_trip(cat: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    from equity.search_index import export, pull

    store = MemStore()
    sent = export(cat, store, tmp_path / "exp", log=lambda _m: None)
    assert sent == len(store.objects) and "_search_index/manifest.json" in store.objects
    assert all(len(v) < 40_000_000 for v in store.objects.values())
    n = pull(store, tmp_path / "pulled.duckdb", tmp_path / "pull", log=lambda _m: None)
    assert n == 3
    other = connect(tmp_path / "pulled.duckdb", read_only=True)
    assert [h.ref for h in search(other, "john a smith")] == [
        h.ref for h in search(cat, "john a smith")
    ]
    assert other.execute("SELECT count(*) FROM v_debtor_owner_candidates").fetchone() == (1,)


def test_pull_skips_a_current_index_and_reuses_cached_parts(cat: duckdb.DuckDBPyConnection,
                                                            tmp_path: Path) -> None:  # fmt: skip
    """Bandwidth is billed: a second pull of the same export downloads only the manifest,
    and a pull with a part cache downloads only parts whose hash changed."""
    import json
    import os

    from equity.search_index import SHARE_PREFIX, export, manifest_path, pull

    class CountingStore(MemStore):
        def __init__(self) -> None:
            super().__init__()
            self.downloads: list[str] = []

        def download(self, key: str) -> bytes:
            self.downloads.append(key)
            return self.objects[key]

    store = CountingStore()
    export(cat, store, tmp_path / "exp", log=lambda _m: None)
    manifest = json.loads(store.objects[f"{SHARE_PREFIX}/manifest.json"])
    parts = sum(len(f) for f in manifest["tables"].values())
    assert len(manifest["sha256"]) == parts
    db, cache = tmp_path / "pulled.duckdb", tmp_path / "parts"
    assert pull(store, db, tmp_path / "w", log=lambda _m: None, cache=cache) == 3
    assert len(store.downloads) == parts + 1 and manifest_path(db).exists()

    store.downloads.clear()  # same export again: only the manifest
    assert pull(store, db, tmp_path / "w", log=lambda _m: None, cache=cache) == 3
    assert store.downloads == [f"{SHARE_PREFIX}/manifest.json"]

    store.downloads.clear()  # forced: every part is in the cache with its hash
    pull(store, db, tmp_path / "w", log=lambda _m: None, cache=cache, force=True)
    assert store.downloads == [f"{SHARE_PREFIX}/manifest.json"]

    store.downloads.clear()  # a local write after the pull makes it not current
    os.utime(db, (manifest_path(db).stat().st_mtime + 5,) * 2)
    pull(store, db, tmp_path / "w", log=lambda _m: None)
    assert len(store.downloads) == parts + 1  # no cache given: everything


def test_an_interrupted_pull_goes_on_where_it_stopped(
    cat: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Bandwidth is billed: a pull killed part-way (in a download, then in a stored view)
    downloads no part twice, and one of another export starts again."""
    import json

    from equity import search_index
    from equity.search_index import SHARE_PREFIX, export, pull

    class FailingStore(MemStore):
        def __init__(self) -> None:
            super().__init__()
            self.downloads: list[str] = []
            self.fail = ""

        def download(self, key: str) -> bytes:
            if self.fail and key.startswith(self.fail):
                raise OSError("cut off")
            self.downloads.append(key)
            return self.objects[key]

    store = FailingStore()
    export(cat, store, tmp_path / "exp", log=lambda _m: None)
    manifest = json.loads(store.objects[f"{SHARE_PREFIX}/manifest.json"])
    parts = sum(len(f) for f in manifest["tables"].values())
    db, work = tmp_path / "pulled.duckdb", tmp_path / "w"

    store.fail = f"{SHARE_PREFIX}/{manifest['folder']}/owners/"
    with pytest.raises(OSError, match="cut off"):
        pull(store, db, work, log=lambda _m: None)
    store.fail = ""
    real = search_index.store_leads
    with monkeypatch.context() as m:
        m.setattr(search_index, "store_leads", lambda *_a, **_k: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            pull(store, db, work, log=lambda _m: None)
    assert search_index.store_leads is real and not db.exists()
    got = [k for k in store.downloads if not k.endswith("manifest.json")]
    assert len(got) == len(set(got)) == parts

    said: list[str] = []
    assert pull(store, db, work, log=said.append) == 3
    assert any("resuming" in x for x in said) and "0 parts downloaded" in said
    other = connect(db, read_only=True)
    tables = {r[0] for r in other.execute("SELECT table_name FROM duckdb_tables()").fetchall()}
    assert "_pull_state" not in tables
    for t, same in (("names", "names"), ("owners", "owners"),
                    ("leads", "v_debtor_owner_candidates")):  # fmt: skip
        assert other.execute(f"SELECT count(*) FROM {t}").fetchone() == cat.execute(
            f"SELECT count(*) FROM {same}").fetchone()  # fmt: skip
    other.close()

    # a half-loaded file of an older export is not gone on with
    half = connect(db.with_suffix(".pull.duckdb"))
    half.execute("CREATE TABLE _pull_state AS SELECT 'export old' AS step")
    half.close()
    store.downloads.clear()
    assert pull(store, db, work, log=lambda _m: None, force=True) == 3
    assert len(store.downloads) == parts + 1


def test_pull_adds_columns_the_export_carries(cat: duckdb.DuckDBPyConnection,
                                              tmp_path: Path) -> None:  # fmt: skip
    """An exported table whose Parquet has a column the local SCHEMA lacks (matcher output
    such as m_bankruptcy_flags.person_name) still pulls, with the column added."""
    import json

    from equity.search_index import SHARE_PREFIX, export, pull

    store = MemStore()
    export(cat, store, tmp_path / "exp", log=lambda _m: None)
    manifest = json.loads(store.objects[f"{SHARE_PREFIX}/manifest.json"])
    part = manifest["tables"]["names"][0]
    key = f"{SHARE_PREFIX}/{manifest['folder']}/names/{part}"
    src, out = tmp_path / "in.parquet", tmp_path / "out.parquet"
    src.write_bytes(store.objects[key])
    duckdb.execute(f"COPY (SELECT *, 'extra' AS person_name FROM read_parquet('{src}')) "
                   f"TO '{out}' (FORMAT parquet)")  # fmt: skip
    store.objects[key] = out.read_bytes()
    manifest["sha256"][f"names/{part}"] = hashlib.sha256(out.read_bytes()).hexdigest()
    store.objects[f"{SHARE_PREFIX}/manifest.json"] = json.dumps(manifest).encode()
    pull(store, tmp_path / "pulled.duckdb", tmp_path / "pull", log=lambda _m: None)
    other = connect(tmp_path / "pulled.duckdb", read_only=True)
    row = other.execute("SELECT count(*) FILTER (WHERE person_name = 'extra') FROM names"
                        ).fetchone()  # fmt: skip
    assert row is not None and row[0] > 0
    assert [h.ref for h in search(other, "john a smith")] == [
        h.ref for h in search(cat, "john a smith")
    ]


def test_parcel_view_and_document_edges(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search import network, show_parcel

    (p,) = [r for r in show_parcel(cat, "010-1") if r["source_id"] == "oh.franklin.parcels"]
    assert (p["parcel_uid"], p["appraised_total"], p["situs_line1"]) == (
        "39049-010-1", 180000.0, "123 MAIN STREET")  # fmt: skip
    assert [o["raw_name"] for o in p["owners"]] == ["SMITH, JOHN A"]
    assert [(d["doc_type"], d["parties"]) for d in p["documents"]] == [
        ("JUDGMENT_LIEN", ["John A. Smith (debtor)"])]  # fmt: skip
    assert show_parcel(cat, "nope") == []
    d = show(cat, "oh.cuyahoga.liens:d1")
    assert d is not None and d.documents[0]["parcels"] == ["39049-010-1"]
    g = network(cat, "oh.cuyahoga.liens:d1", hops=1)
    assert {"from": "doc:oh.cuyahoga.liens:i1", "to": "parcel:39049-010-1",
            "kind": "recorded_against"} in g["edges"]  # fmt: skip


def test_placeholder_names_are_not_word_indexed(lake: Path, tmp_path: Path) -> None:
    p = "oh.statewide.parcels"
    _write(lake, p, "party", [_party("z1", "39005 | A01-001-0-0001-00", "unknown", p)])
    _finish(lake, p, {"party": 1})
    con = connect(tmp_path / "z.duckdb")
    build(con, FileSource(lake), log=lambda _m: None)
    assert con.execute("SELECT count(*) FROM name_words WHERE source_id = ?", [p]
                       ).fetchone() == (0,)  # fmt: skip
    assert con.execute("SELECT count(*) FROM names WHERE source_id = ?", [p]).fetchone() == (1,)


def test_initial_rule_does_not_reuse_a_query_initial(cat: duckdb.DuckDBPyConnection) -> None:
    # "JOHN A SMOTH": SMOTH may not be explained by the name's initial A, which the query's
    # own A already matches; the closer spelling decides the order instead.
    rules = {h.raw_name: h.rule for h in search(cat, "JOHN A SMOTH")}
    assert rules.get("SMITH, JOHN A") == "typo"  # SMOTH is one letter from SMITH
    assert rules.get("SMYTH JOHN A") == "typo"


def test_network_does_not_walk_through_creditors(lake: Path, tmp_path: Path) -> None:
    from equity.search import network

    d = "oh.cuyahoga.liens"
    _write(lake, d, "party", [_party("d1", "John A. Smith", "unknown", d, "a1"),
                              _party("c1", "COUNTY TREASURER", "org", d),
                              _party("d2", "MARY Q PUBLIC", "unknown", d)])  # fmt: skip
    _write(lake, d, "instrument_party", [
        {"instrument_uid": "i1", "party_id": "d1", "role": "debtor", "source_id": d,
         "superseded_at": None},
        {"instrument_uid": "i1", "party_id": "c1", "role": "creditor", "source_id": d,
         "superseded_at": None},
        {"instrument_uid": "i2", "party_id": "c1", "role": "creditor", "source_id": d,
         "superseded_at": None},
        {"instrument_uid": "i2", "party_id": "d2", "role": "debtor", "source_id": d,
         "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, d, {"party": 3, "v": 2})
    con = connect(tmp_path / "n.duckdb")
    build(con, FileSource(lake), log=lambda _m: None)
    ids = {n["id"] for n in network(con, f"{d}:d1", hops=3)["nodes"]}
    assert f"party:{d}:c1" in ids  # the creditor is shown
    assert f"party:{d}:d2" not in ids  # but not walked through to its other debtors


# --- matcher output, history, equity, nicknames, flags, aliases -------------------------


@pytest.fixture
def rich(lake: Path, tmp_path: Path) -> duckdb.DuckDBPyConnection:
    p = "oh.franklin.parcels"
    _write(lake, p, "party", [
        _party("o1", "SMITH, JOHN A", "unknown", p, "a1"),
        _party("o2", "ACME HOLDINGS LLC", "org", p),
        _party("o6", "DOE, JANE", "unknown", p),
        _party("o7", "SMITH, ROBERT", "unknown", p),
        _party("o8", "CITY OF COLUMBUS", "org", p),
    ])  # fmt: skip
    _write(lake, p, "owner_snapshot", [
        {"party_id": "o1", "parcel_uid": "39049-010-1", "observed_on": "2026-11-01",
         "source_id": p, "superseded_at": None},
        {"party_id": "o6", "parcel_uid": "39049-010-1", "observed_on": "2025-01-01",
         "source_id": p, "superseded_at": "2026-01-01T00:00:00Z"},
        {"party_id": "o8", "parcel_uid": "39049-010-2", "observed_on": "2026-11-01",
         "source_id": p, "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, p, {"party": 5, "v": 2})
    r = "oh.franklin.recorder"
    _write(lake, r, "party", [_party("g1", "SMITH, JOHN A", "unknown", r)])
    _write(lake, r, "instrument", [
        {"instrument_uid": "m1", "doc_type": "MORTGAGE", "doc_type_raw": "MTG",
         "recorded_on": "2020-05-01", "principal_amount": 100000.0, "source_id": r,
         "superseded_at": None},
        {"instrument_uid": "m2", "doc_type": "MORTGAGE", "doc_type_raw": "MTG",
         "recorded_on": "2010-05-01", "principal_amount": 50000.0, "source_id": r,
         "superseded_at": None},
        {"instrument_uid": "r1", "doc_type": "RELEASE", "doc_type_raw": "SAT",
         "recorded_on": "2019-01-01", "principal_amount": None, "source_id": r,
         "superseded_at": None},
        {"instrument_uid": "d9", "doc_type": "DEED", "doc_type_raw": "DEED",
         "recorded_on": "2025-06-01", "principal_amount": None, "source_id": r,
         "superseded_at": None},
    ])  # fmt: skip
    _write(lake, r, "instrument_parcel", [
        {"instrument_uid": u, "parcel_uid": "39049-010-1", "method": "index_parcel_id",
         "source_id": r, "superseded_at": None} for u in ("m1", "m2", "r1", "d9")
    ])  # fmt: skip
    _write(lake, r, "instrument_ref", [
        {"from_uid": "r1", "to_uid": "m2", "ref_type": "releases", "source_id": r,
         "superseded_at": None},
    ])  # fmt: skip
    _write(lake, r, "instrument_party", [
        {"instrument_uid": "d9", "party_id": "g1", "role": "grantee", "source_id": r,
         "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, r, {"instrument": 4})
    h = "oh.sos.name_history"
    _write(lake, h, "business", [
        {"sos_id": "B7", "name": "OLD ACME LLC", "org_form": "LLC", "status": "former name",
         "formed_on": "2015-01-01", "source_id": h, "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, h, {"business": 1})
    derived = lake.parent / "derived" / "oh"
    derived.mkdir(parents=True)
    c = duckdb.connect()
    c.execute(f"""COPY (SELECT 'd1' AS debtor_party_id, 'i1' AS instrument_uid,
        'o1' AS owner_party_id, '39049-010-1' AS parcel_uid, 'lien_names_parcel' AS rule_id,
        'auto' AS decision, '39049-010-1' AS key) TO '{derived / "matches.parquet"}'""")
    c.execute(f"""COPY (SELECT 'd1' AS debtor_party_id, 'John A. Smith' AS debtor_name,
        1::BIGINT AS liens, 12500.0 AS open_amount, 1::BIGINT AS parcels,
        180000.0 AS parcel_value, true AS has_auto, 70000.0 AS equity_est)
        TO '{derived / "debtor_summary.parquet"}'""")
    c.execute(f"""COPY (SELECT * FROM (VALUES ('d1', 'P1'), ('o1', 'P1')) t(party_id, person_id))
        TO '{derived / "person_of.parquet"}'""")
    c.execute(f"""COPY (SELECT 'P1' AS person_id, 'JOHN A SMITH' AS name, 12500.0 AS open_amount,
        1::BIGINT AS parcels, 180000.0 AS parcel_value) TO '{derived / "people.parquet"}'""")
    con = connect(tmp_path / "rich.duckdb")
    build(con, FileSource(lake), log=lambda _m: None)
    from equity.search_index import index_matcher

    assert index_matcher(con, FileSource(lake), log=lambda _m: None) == ["OH"]
    assert index_matcher(con, FileSource(lake), log=lambda _m: None) == []  # unchanged
    compact(con)
    return con


def test_matcher_grade_person_and_equity_on_hits(rich: duckdb.DuckDBPyConnection) -> None:
    hits = {h.ref: h for h in search(rich, "john a smith")}
    debtor, owner = hits["oh.cuyahoga.liens:d1"], hits["oh.franklin.parcels:o1"]
    assert (debtor.matcher, debtor.person_id) == ("auto lien_names_parcel", "P1")
    assert (owner.matcher, owner.person_id) == ("auto lien_names_parcel", "P1")
    m = show(rich, "oh.cuyahoga.liens:d1").matcher  # type: ignore[union-attr]
    assert m["as_debtor"][0]["parcel_uid"] == "39049-010-1"
    assert m["summary"][0]["equity_est"] == 70000.0  # columns beyond the core ones are kept
    assert m["person"][0]["name"] == "JOHN A SMITH"
    assert rich.execute("SELECT matcher_auto_debtors, matcher_rules FROM debtor_owner_candidates"
                        ).fetchall() == [(1, ["lien_names_parcel"])]  # fmt: skip


def test_net_equity_pairs_mortgages_with_releases(rich: duckdb.DuckDBPyConnection) -> None:
    from equity.search import show_parcel

    (p,) = [r for r in show_parcel(rich, "39049-010-1") if r["source_id"] == "oh.franklin.parcels"]
    eq = p["equity"]
    assert (eq["value"], eq["mortgages"], eq["open_mortgages"], eq["open_principal"],
            eq["equity_est"]) == (180000.0, 2, 1, 100000.0, 80000.0)  # fmt: skip
    released = {d["instrument_uid"]: d["released"] for d in p["documents"]}
    assert released["m2"] is True and released["m1"] is False
    # no value for 39049-010-2, so no equity row; and only counties with recorder data get rows
    assert show_parcel(rich, "39049-010-2")[0]["equity"] is None
    assert rich.execute("SELECT count(*) FROM parcel_equity WHERE left(parcel_uid, 5) <> '39049'"
                        ).fetchone() == (0,)  # fmt: skip


def test_parcel_facts_by_state_are_the_views(rich: duckdb.DuckDBPyConnection) -> None:
    """The per-state macro the stored table is built from answers as the view does."""
    fips = [r[0] for r in rich.execute(
        "SELECT DISTINCT left(parcel_uid, 2) FROM parcels ORDER BY 1").fetchall()]  # fmt: skip
    view = rich.execute("SELECT * FROM v_parcel_facts ORDER BY ALL").fetchall()
    by_state = [r for f in fips for r in rich.execute(
        "SELECT * FROM parcel_facts_for(?) ORDER BY ALL", [f]).fetchall()]  # fmt: skip
    assert view and by_state == view


def test_parcel_facts_compare_owner_mailing_with_situs(rich: duckdb.DuckDBPyConnection) -> None:
    from equity.search import show_parcel

    (p,) = [r for r in show_parcel(rich, "39049-010-1") if r["source_id"] == "oh.franklin.parcels"]
    assert p["parcel_facts"] == {"owner_mailing_is_situs": True, "owner_mailing_in_state": True,
                                 "deeds_loaded": 1, "last_deed_on": date(2025, 6, 1)}  # fmt: skip
    # an owner who mails to another state, on a parcel with a known situs: both facts say no
    rich.execute("INSERT INTO addresses VALUES ('a-situs-9', '9 ELM ST', 'COLUMBUS', 'OH', "
                 "'43215', '9 ELM ST'), ('a-mail-9', '1 BAY RD', 'MIAMI', 'FL', '33101', "
                 "'1 BAY RD')")  # fmt: skip
    rich.execute("INSERT INTO parcels VALUES ('oh.franklin.parcels', '39049-010-9', '39049', "
                 "'010-9', 'a-situs-9', NULL, NULL)")  # fmt: skip
    rich.execute(
        "INSERT INTO names (source_id, party_id, raw_name, party_kind, address_id) "
        "VALUES ('oh.franklin.parcels', 'o9', 'TESTOWNER NINE', 'person', 'a-mail-9')"
    )
    rich.execute("INSERT INTO owners VALUES ('oh.franklin.parcels', 'o9', '39049-010-9', NULL)")
    rows = rich.execute("SELECT * FROM v_parcel_facts WHERE parcel_uid = '39049-010-9'").fetchall()
    assert rows == [("39049-010-9", False, False, 0, None)]
    # a parcel with no situs and an owner with no address: unknown, not no
    assert show_parcel(rich, "39049-010-2")[0]["parcel_facts"] == {
        "owner_mailing_is_situs": None, "owner_mailing_in_state": None, "deeds_loaded": 0,
        "last_deed_on": None}  # fmt: skip


def test_owners_as_of_a_date_and_value_history(rich: duckdb.DuckDBPyConnection) -> None:
    from datetime import date

    from equity.search import show_parcel

    def owner(when: str) -> dict[str, Any]:
        (p,) = [r for r in show_parcel(rich, "39049-010-1", date.fromisoformat(when))
                if r["source_id"] == "oh.franklin.parcels"]  # fmt: skip
        out: dict[str, Any] = p["as_of"]
        return out

    early = owner("2025-03-01")
    assert [o["raw_name"] for o in early["snapshot_owners"]] == ["DOE, JANE"]
    assert "last_deed" not in early
    later = owner("2025-07-01")
    assert later["last_deed"]["grantees"] == ["SMITH, JOHN A"]
    assert owner("2024-01-01") == {"date": "2024-01-01"}  # nothing known then: no guess
    (p,) = [r for r in show_parcel(rich, "39049-010-1") if r["source_id"] == "oh.franklin.parcels"]
    assert [v["tax_year"] for v in p["value_history"]] == [2025, 2024]


def test_nicknames_flags_and_aliases(rich: duckdb.DuckDBPyConnection) -> None:
    from equity.search import show_business

    rules = {h.raw_name: h.rule for h in search(rich, "BOB SMITH")}
    assert rules["SMITH, ROBERT"] == "nickname"
    city = [h for h in search(rich, "City of Columbus")]
    assert city[0].name_flag == "government"
    assert rich.execute("SELECT count(*) FROM debtor_owner_candidates "
                        "WHERE debtor_name ILIKE 'city%'").fetchone() == (0,)  # fmt: skip
    b = show_business(rich, "oh.sos.business:business:B7")
    assert b is not None and [(a["name"], a["status"]) for a in b["aka"]] == [
        ("OLD ACME LLC", "former name")]  # fmt: skip


def test_grade_pair_follows_the_matcher_rules(rich: duckdb.DuckDBPyConnection) -> None:
    from equity.search import grade_pair

    g = grade_pair(rich, "oh.cuyahoga.liens:d1", "oh.franklin.parcels:o1")
    assert (g["grade"], g["rule"]) == ("A", "lien_names_parcel")  # the lien names o1's parcel
    assert grade_pair(rich, "oh.cuyahoga.liens:d1", "oh.franklin.parcels:o7")["grade"] == "reject"
    assert grade_pair(rich, "oh.cuyahoga.liens:d1", "oh.franklin.parcels:o8")["rule"] == (
        "flag_government")  # fmt: skip
    assert grade_pair(rich, "x:y", "oh.franklin.parcels:o1")["rule"] == "not_found"


def test_grade_pair_name_rules(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search import grade_pair

    # same name and address, no lien on the parcel (the business-registry record)
    g = grade_pair(cat, "oh.cuyahoga.liens:d1", "oh.franklin.parcels:o1")
    assert g["grade"] == "A"
    assert grade_pair(cat, "oh.sos.business:m1", "oh.franklin.parcels:o1")["rule"] == "name_only"


def test_golden_harness_scores_cases(rich: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    from equity.search_golden import load_cases, report, run

    (tmp_path / "c.yaml").write_text(yaml.safe_dump([
        {"id": "good", "query": "Smith, John A", "state": "OH",
         "expect": {"refs": ["oh.franklin.parcels:o1"], "not_refs": ["oh.franklin.parcels:o7"],
                    "pairs": [{"debtor": "oh.cuyahoga.liens:d1",
                               "owner": "oh.franklin.parcels:o1", "grade": "A"}]}},
        {"id": "bad", "query": "Smith, John A",
         "expect": {"refs": ["oh.nowhere:zz"],
                    "pairs": [{"debtor": "oh.cuyahoga.liens:d1",
                               "owner": "oh.franklin.parcels:o1", "grade": "C"}]}},
    ]))  # fmt: skip
    results = run(rich, load_cases(tmp_path))
    assert [(r.case_id, r.ok, r.checks) for r in results] == [("good", True, 3), ("bad", False, 2)]
    text = report(results)
    assert text.startswith("2 cases, 5 checks, 3 passed, 2 failed")
    assert "grade A (lien_names_parcel), expected C" in text
    (tmp_path / "bad.yaml").write_text(yaml.safe_dump({"query": "x"}))
    with pytest.raises(ValueError, match="needs an id"):
        load_cases(tmp_path)


def test_one_edit_neighbours() -> None:
    from equity.search import _one_edit

    assert [_one_edit("MARIA", w) for w in ("MAIA", "MARIAS", "MARTA", "MAIRA", "MRAIA")] == [
        True, True, True, True, True]  # fmt: skip
    assert not _one_edit("MARIA", "MIRA") and not _one_edit("MARIA", "MARIA S")


def test_extra_word_ranks_below_the_sound_alike(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search import rank, strict_keys

    rows = rank(cat, "JOHNSN MARY", ["JOHNSON MARY", "ADAM JOHNSON MARY"])
    assert [(r[0], r[1]) for r in rows] == [("JOHNSON MARY", "typo"),
                                            ("ADAM JOHNSON MARY", "sounds_like")]  # fmt: skip
    assert rows[0][3] > rows[1][3]
    # every query word in some form (here a dropped letter in each): no cap, no rare-word luck
    assert "A JOHN SMITH" in strict_keys(cat, "JOHN SMTH")
    # one edit finds a word even when the dropped letter changes its Soundex code
    assert "A JOHN SMITH" in strict_keys(cat, "JOHN SITH")
    assert strict_keys(cat, "JOHN") == set()  # one word: the capped lists handle it


def test_sort_table_in_chunks_keeps_every_row_in_order(
    cat: duckdb.DuckDBPyConnection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import equity.search_index as si

    cat.execute("CREATE TABLE t AS SELECT * FROM (VALUES ('BB', 1), ('AA', 2), (NULL, 3), "
                "('AB', 4), ('BA', 5), ('AA', 6)) v(k, n)")  # fmt: skip
    monkeypatch.setattr(si, "SORT_CHUNK_ROWS", 2)  # several chunks of two-letter prefixes
    si.sort_table(cat, "t", "k", tmp_path / "sort")
    keys = [r[0] for r in cat.execute("SELECT k FROM t").fetchall()]
    assert keys == ["AA", "AA", "AB", "BA", "BB", None]
    assert not (tmp_path / "sort").exists()


def test_supplements_load_by_their_own_version(lake: Path, tmp_path: Path) -> None:
    from equity.search_index import index_supplements

    bk = "us.ohnb.rss"
    _write(lake, bk, "bankruptcy", [
        {"case_uid": "ohnb:1:25-bk-1", "chapter": "7", "petition_on": "2025-02-01",
         "discharge_on": None, "dismissed_on": None, "converted_on": None,
         "trustee_party_id": None, "asset_case": False, "source_id": bk, "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, bk, {"bankruptcy": 1})
    ct = "ct.opm.equalized_grand_list"
    _write(lake, ct, "assessment_ratio", [
        {"geo_level": "town", "geo_id": "09001-01", "geo_name": "TESTTOWN", "year": 2024,
         "property_class": "residential", "ratio_kind": "sales", "ratio_pct": 70.0,
         "source_id": ct, "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, ct, {"assessment_ratio": 1})
    fl = "fl.testcounty.civil"
    _write(lake, fl, "judgment", [
        {"judgment_uid": "j1", "case_uid": "flx:1", "entered_on": "2024-01-02",
         "principal": None, "interest": 120.5, "costs": None, "rate": 0.0912,
         "judgment_type": "money", "lien_instrument_uid": None, "source_id": fl,
         "superseded_at": None},
        {"judgment_uid": "j2", "case_uid": "flx:2", "entered_on": "2024-01-03",
         "principal": None, "interest": None, "costs": None, "rate": None,
         "judgment_type": "money", "lien_instrument_uid": None, "source_id": fl,
         "superseded_at": None},  # nothing worth keeping
    ])  # fmt: skip
    _write(lake, fl, "instrument_fact", [
        {"instrument_uid": "flx:i1", "fact": "outstanding_mortgage", "value_num": 182500.0,
         "value_date": None, "value_text": None, "source_field": "line_15",
         "source_id": fl, "superseded_at": None},
    ])  # fmt: skip
    _finish(lake, fl, {"judgment": 2, "instrument_fact": 1})
    con = connect(tmp_path / "s.duckdb")
    src = FileSource(lake)
    loaded = index_supplements(con, src, log=lambda _m: None)
    assert {bk, ct, fl} <= set(loaded)
    assert con.execute("SELECT chapter, petition_on::VARCHAR FROM bankruptcies").fetchall() == [
        ("7", "2025-02-01")]  # fmt: skip
    assert con.execute("SELECT ratio_pct FROM assessment_ratios").fetchall() == [(70.0,)]
    assert con.execute("SELECT judgment_uid, rate::DOUBLE FROM judgment_terms").fetchall() == [
        ("j1", 0.0912)]  # fmt: skip
    assert con.execute("SELECT instrument_uid, fact, value_num::DOUBLE FROM instrument_facts"
                       ).fetchall() == [("flx:i1", "outstanding_mortgage", 182500.0)]  # fmt: skip
    assert index_supplements(con, src, log=lambda _m: None) == []  # unchanged: nothing to do
    import equity.search_index as si

    bumped = {**si.SUPPLEMENT_VERSIONS, "bankruptcies": "2"}
    logs: list[str] = []
    old = si.SUPPLEMENT_VERSIONS
    si.SUPPLEMENT_VERSIONS = bumped
    try:  # one table's version changed: every source reloads that table only
        assert set(index_supplements(con, src, log=logs.append)) >= {bk, ct, fl}
    finally:
        si.SUPPLEMENT_VERSIONS = old
    assert logs == [f"supplements {bk}: bankruptcies 1"]
    assert con.execute("SELECT count(*) FROM assessment_ratios").fetchone() == (1,)  # kept
    assert index_supplements(con, src, states=["OH"], force=True, log=lambda _m: None) == [
        "oh.cuyahoga.liens", "oh.franklin.parcels", "oh.sos.business", bk]  # fmt: skip


def test_rule_outputs_reload_when_their_files_change(lake: Path, tmp_path: Path) -> None:
    """instrument_case and court_land rows are written after a source's build (not in its
    _counts.json or version): they load with the supplements, take the folder's source when
    the rule writes none, keep only court_land files and rules, and reload when a rule rewrites
    their files."""
    from equity.search_index import index_supplements

    rec, court = "fl.testcounty.recorder", "fl.testcounty.court"
    _write(lake, rec, "instrument", [
        {"instrument_uid": "R1", "doc_type": "ABSTRACT_OF_JUDGMENT", "recorded_on": "2024-07-01",
         "source_id": rec, "superseded_at": None}])  # fmt: skip
    _finish(lake, rec, {"instrument": 1})
    _write(lake, court, "judgment", [
        {"judgment_uid": "j1", "case_uid": "c1", "entered_on": "2024-06-01", "principal": 1.0,
         "source_id": court, "superseded_at": None}])  # fmt: skip
    _finish(lake, court, {"judgment": 1})
    con = connect(tmp_path / "s.duckdb")
    src = FileSource(lake)
    index_supplements(con, src, log=lambda _m: None)
    assert con.execute("SELECT count(*) FROM instrument_cases").fetchone() == (0,)
    _write(lake, rec, "instrument_case", [
        {"row_id": "ic1", "rule_version": "3", "instrument_uid": "R1", "recorded_on": "2024-07-01",
         "case_number_norm": "2024-CA-1", "case_uid": "c1", "case_source_id": court,
         "court_id": "fl.test.civil", "case_filed_on": None}])  # fmt: skip
    out = lake / court / "rule_output"
    out.mkdir(parents=True)
    con.execute("COPY (SELECT * FROM (VALUES ('r1', 'court_land.satisfaction_dates', '1', "
                "'j1', '{}', '[]'), ('r2', 'other.rule', '1', 'j1', '{}', '[]')) "
                "t(row_id, rule_id, rule_version, subject_id, result, citations)) "
                f"TO '{out / 'court_land.parquet'}' (FORMAT parquet)")  # fmt: skip
    con.execute(f"COPY (SELECT 'x' AS row_id, 'substation.rule' AS rule_id) "
                f"TO '{out / 'substation-12017.parquet'}' (FORMAT parquet)")  # fmt: skip
    assert set(index_supplements(con, src, log=lambda _m: None)) == {rec, court}
    assert con.execute("SELECT source_id, instrument_uid, case_uid FROM instrument_cases"
                       ).fetchall() == [(rec, "R1", "c1")]  # fmt: skip
    assert con.execute("SELECT source_id, row_id, subject_id FROM court_land").fetchall() == [
        (court, "r1", "j1")]  # fmt: skip
    assert index_supplements(con, src, log=lambda _m: None) == []  # unchanged
    (out / "court_land.parquet").unlink()  # the rule's rerun wrote no rows
    assert index_supplements(con, src, log=lambda _m: None) == [court]
    assert con.execute("SELECT count(*) FROM court_land").fetchone() == (0,)


def test_parcel_shows_supplements(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search import show_parcel

    cat.execute(
        "INSERT INTO house_prices VALUES ('us.fhfa.hpi_zip5', 'zip5', '43215', 2020, "
        "0, 200.0, NULL), ('us.fhfa.hpi_zip5', 'zip5', '43215', 2025, 0, 260.0, 4.1)"
    )
    cat.execute("INSERT INTO tax_delinquencies VALUES ('wv.statewide.delinquent', '39049-010-1',"
                " 'C-1', 'certified', 2, DATE '2025-06-01')")  # fmt: skip
    cat.execute("INSERT INTO value_parts VALUES ('oh.franklin.parcels', '39049-010-1', 2024, "
                "40000, 140000, 'R')")  # fmt: skip
    cat.execute("INSERT INTO assessment_ratios VALUES ('ny.orpts.residential_assessment_ratios',"
                " 'ny_swis', '010100', 'TESTTOWN', 2024, 'residential',"
                " 'residential_assessment_ratio', 85.71)")  # fmt: skip
    cat.execute(
        "INSERT INTO instrument_facts VALUES ('oh.cuyahoga.liens', 'i1', "
        "'sale_validity', NULL, 'H-UNQUALIFIED - FORCED SALE', 'SALE_VALIDITY'), "
        "('oh.cuyahoga.liens', 'i1', 'parcels_in_sale', 2, NULL, 'NUMBER_OF_PARCELS')"
    )
    cat.execute("INSERT INTO lender_listings VALUES ('oh.franklin.parcels', '39049-010-1', "
                "'LERETA', NULL, 'tax_service', 2024, DATE '2025-06-01')")  # fmt: skip
    p = show_parcel(cat, "39049-010-1")[0]
    # an instrument's published facts ride on the document, as the source gives them
    assert [d["facts"] for d in p["documents"]] == [
        {"parcels_in_sale": 2, "sale_validity": "H-UNQUALIFIED - FORCED SALE"}]  # fmt: skip
    # the index and the ratio stay reference rows; neither is applied to the parcel's value
    # (the buyer's answers Q16: show a value as the source gives it)
    assert "house_price_index" not in p and "assessment_ratio" not in p
    assert [(x["listed_as"], x["listing_kind"]) for x in p["lender_listing"]] == [
        ("LERETA", "tax_service")]  # fmt: skip
    assert [d["status_raw"] for d in p["tax_delinquency"]] == ["certified"]
    assert [(v["appraised_land"], v["appraised_bldg"]) for v in p["value_parts"]] == [
        (40000, 140000)]  # fmt: skip
    assert p["parcel_links"] == [] and p["owner_types"] == []


def test_leads_table_grades_and_ranks(cat: duckdb.DuckDBPyConnection) -> None:
    compact(cat)
    rows = cat.execute("""
        SELECT state, grade, grade_rule, debts, debt_amount, owned_parcels, homestead_any,
               deeds_after_debt, same_name_bankruptcies, first_debt_age_days > 0
        FROM leads""").fetchall()  # fmt: skip
    assert len(rows) == 1
    state, grade, rule, debts, amount, owned, homestead, deeds, bk, aged = rows[0]
    assert (state, debts, amount, owned, deeds, bk, aged) == ("OH", 1, 12500.0, 1, 0, 0, True)
    from equity.search import grade_pair

    pair = grade_pair(cat, "oh.cuyahoga.liens:d1", "oh.franklin.parcels:o1")
    assert (grade, rule) == (pair["grade"], pair["rule"]) == ("A", "lien_names_parcel")
    assert homestead in (True, False)


def test_leads_count_only_the_graded_owners_value(cat: duckdb.DuckDBPyConnection) -> None:
    compact(cat)
    row = cat.execute("""SELECT parcels, parcel_value, same_name_parcels, same_name_parcel_value,
                                graded_owner_refs, owner_refs FROM leads""").fetchone()  # fmt: skip
    assert row is not None
    parcels, value, sn_parcels, sn_value, graded, owners = row
    assert graded and set(graded) <= set(owners)
    assert parcels <= sn_parcels and (value or 0) <= (sn_value or 0)


def test_a_leads_build_of_older_columns_is_not_resumed(cat: duckdb.DuckDBPyConnection) -> None:
    from equity.search_index import store_leads

    compact(cat)
    want = cat.execute("SELECT * FROM leads ORDER BY lead_id").fetchall()
    # an interrupted run of an older LEADS_SQL: other columns, one chunk marked done
    cat.execute("CREATE TABLE _leads_new AS SELECT lead_id, state FROM leads WHERE false")
    cat.execute("CREATE TABLE _leads_done AS SELECT 'OH' AS state, 0 AS bucket, 1 AS buckets")
    store_leads(cat)
    assert cat.execute("SELECT * FROM leads ORDER BY lead_id").fetchall() == want


def test_fact_sheet_for_a_lead(cat: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    from datetime import date

    from equity.facts import fact_sheet

    compact(cat)
    lead_id = cat.execute("SELECT lead_id FROM leads").fetchone()[0]  # type: ignore[index]
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "sol.yaml").write_text("states:\n  OH: {judgment_enforceable_years: null}\n")
    sheet = fact_sheet(cat, lead_id, config_dir=cfg, as_of=date(2026, 1, 1))
    assert sheet is not None and sheet["as_of"] == "2026-01-01"
    assert sheet["identity"][0]["grade"] == "A"
    assert [d["instrument_uid"] for d in sheet["debts"]] and all(
        d["debtor_ref"] == "oh.cuyahoga.liens:d1" for d in sheet["debts"])  # fmt: skip
    assert sheet["factors"]["open_amount"] == 12500.0
    assert sheet["factors"]["charged_off_loan"] is None  # unknown here, not zero
    assert any("not confirmed in config/sol.yaml" in g for g in sheet["gaps"])
    assert [p["parcel_uid"] for p in sheet["parcels"]] == ["39049-010-1"]
    assert sheet["factors"]["sol_years_left"] is None
    assert fact_sheet(cat, 10**9, config_dir=cfg) is None
    again = fact_sheet(cat, lead_id, config_dir=cfg, as_of=date(2026, 1, 1))
    assert again is not None and again["sheet_sha256"] == sheet["sheet_sha256"]  # repeatable
    (cfg / "sol.yaml").write_text(
        "states:\n  OH: {judgment_enforceable_years: 5, statute: X, confirmed_by: Y}\n"
    )
    timed = fact_sheet(cat, lead_id, config_dir=cfg, as_of=date(2026, 1, 1))
    # first debt 2025-06-01; 5 years from it, counted to 2026-01-01
    assert timed is not None and timed["factors"]["sol_years_left"] == 4.41


def test_fact_sheet_names_a_roll_lender_with_no_open_mortgage(
    cat: duckdb.DuckDBPyConnection,
) -> None:
    from equity.facts import fact_sheet

    compact(cat)
    lead_id = cat.execute("SELECT lead_id FROM leads").fetchone()[0]  # type: ignore[index]
    plain = fact_sheet(cat, lead_id)
    assert plain is not None and "lender_listing" not in plain["parcels"][0]
    assert not any("the tax roll names" in g for g in plain["gaps"])
    cat.execute("INSERT INTO lender_listings VALUES ('oh.franklin.parcels', '39049-010-1', "
                "'NO LENDER', NULL, 'none_stated', 2024, DATE '2025-06-01')")  # fmt: skip
    none = fact_sheet(cat, lead_id)
    assert none is not None and none["parcels"][0]["lender_listing"][0]["listed_as"] == "NO LENDER"
    assert not any("the tax roll names" in g for g in none["gaps"])
    cat.execute("UPDATE lender_listings SET listed_as = 'LERETA', listing_kind = 'tax_service'")
    named = fact_sheet(cat, lead_id)
    assert named is not None
    assert not (named["parcels"][0]["equity"] or {}).get("open_mortgages")
    # a gap to look into, never a deduction: equity is unchanged
    assert any("the tax roll names" in g for g in named["gaps"])
    assert named["parcels"][0]["equity"] == plain["parcels"][0]["equity"]


def test_watchlist_reports_what_is_new(cat: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from equity import watch

    entries = [{"parcel": "39049-010-1", "label": "a parcel"},
               {"name": "John A. Smith", "state": "OH"},
               {"ref": "oh.cuyahoga.liens:d1"}]  # fmt: skip
    state = tmp_path / "watch" / "state.json"
    first = watch.check(cat, entries, state)
    assert [r["baseline"] for r in first] == [True, True, True] and first[0]["items"] >= 1
    assert all(not r["new"] for r in first)
    assert [r["new"] for r in watch.check(cat, entries, state)] == [[], [], []]  # no change
    cat.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, doc_type_raw, "
                "recorded_on, amount) VALUES ('oh.cuyahoga.liens', 'new-1', 'LIS_PENDENS', "
                "'LP', DATE '2026-05-01', 90000)")  # fmt: skip
    cat.execute(
        "INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
        "VALUES ('oh.cuyahoga.liens', 'new-1', '39049-010-1')"
    )
    cat.execute(
        "INSERT INTO instrument_parties (source_id, instrument_uid, party_id, role) "
        "VALUES ('oh.cuyahoga.liens', 'new-1', 'd1', 'debtor')"
    )
    again = watch.check(cat, entries, state)
    assert again[0]["new"] == ["LIS_PENDENS recorded 2026-05-01 against 39049-010-1 ($90,000)"]
    assert again[2]["new"] == ["LIS_PENDENS recorded 2026-05-01 (debtor) $90,000"]
    assert "NEW: LIS_PENDENS" in watch.report(again, datetime(2026, 5, 2, tzinfo=UTC))
    many = watch.observe(cat, {"name": "NOBODY HERE", "state": "OH"})
    assert many["items"] == {} and many["note"] == "no record found"


def test_mcp_server_speaks_json_rpc_and_runs_tools(
    cat: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    import io

    from equity.mcp_server import serve

    compact(cat)
    cat.close()  # the server opens the file read-only per call
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26", "capabilities": {}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "search", "arguments": {"name": "john a smith", "state": "OH"}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "leads", "arguments": {"state": "oh", "grades": ["A"]}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "grade", "arguments": {"debtor_ref": "oh.cuyahoga.liens:d1",
                                                   "owner_ref": "oh.franklin.parcels:o1"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
         "params": {"name": "nope", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 7, "method": "bogus"},
    ]  # fmt: skip
    out = io.StringIO()
    serve(io.StringIO("\n".join(json.dumps(m) for m in msgs) + "\nnot json\n"), out,
          tmp_path / "c.duckdb")  # fmt: skip
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [r["id"] for r in replies] == [1, 2, 3, 4, 5, 6, 7, None]  # no reply to the notice
    assert replies[0]["result"]["protocolVersion"] == "2025-03-26"
    names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert {
        "search",
        "show",
        "parcel",
        "grade",
        "network",
        "leads",
        "facts",
        "lien_stack",
        "transfer_badges",
        "entity_ring",
        "timeline",
        "household",
        "creditor_portfolios",
    } <= names
    hits = json.loads(replies[2]["result"]["content"][0]["text"])
    assert "oh.franklin.parcels:o1" in {h["ref"] for h in hits}
    assert len(json.loads(replies[3]["result"]["content"][0]["text"])) == 1
    assert json.loads(replies[4]["result"]["content"][0]["text"])["grade"] == "A"
    assert replies[5]["result"]["isError"] is True
    assert replies[6]["error"]["code"] == -32601 and replies[7]["error"]["code"] == -32700


@pytest.fixture
def forensic(cat: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    """cat plus a senior and a junior mortgage on the liened parcel, a quitclaim from the
    debtor's name to the LLC the debtor's name is a member of, and a creditor on the lien."""
    d, p = "oh.cuyahoga.liens", "oh.franklin.parcels"
    cat.execute(
        """INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 'm0', 'MORTGAGE', 'MTG', DATE '2020-03-01', 100000, NULL),
        (?, 'm2', 'MORTGAGE', 'MTG', DATE '2026-01-15', 30000, NULL),
        (?, 'dd1', 'DEED', 'QUIT CLAIM DEED', DATE '2025-09-01', NULL, NULL)""",
        [d, d, d],
    )
    cat.execute("""INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) VALUES
        (?, 'm0', '39049-010-1'), (?, 'm2', '39049-010-1'), (?, 'dd1', '39049-010-1')""",
                [d, d, d])  # fmt: skip
    cat.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) VALUES "
                "(?, 'g1', 'SMITH, JOHN A', 'unknown', name_key('SMITH, JOHN A')), "
                "(?, 'g2', 'ACME HOLDINGS LLC', 'org', name_key('ACME HOLDINGS LLC')), "
                "(?, 'c1', 'TESTCREDITOR FUNDING LLC', 'org', "
                "name_key('TESTCREDITOR FUNDING LLC'))", [d, d, d])  # fmt: skip
    cat.execute("""INSERT INTO instrument_parties VALUES
        (?, 'dd1', 'g1', 'grantor'), (?, 'dd1', 'g2', 'grantee'), (?, 'i1', 'c1', 'creditor')""",
                [d, d, d])  # fmt: skip
    del p
    return cat


def test_priority_stack_ranks_the_lien(forensic: duckdb.DuckDBPyConnection) -> None:
    from equity.forensic import priority_stack

    s = priority_stack(forensic, "39049-010-1", "i1")
    assert [e["instrument_uid"] for e in s["encumbrances"]] == ["m0", "i1", "m2"]
    pos = s["position"]
    assert (pos["rank"], pos["senior"], pos["junior"]) == (2, ["m0"], ["m2"])
    assert pos["equity_behind_lien"] == 80000.0  # 180,000 value - the 100,000 senior mortgage
    assert pos["junior_mortgages_after_lien"] == ["m2"]
    assert "error" in priority_stack(forensic, "39049-010-1", "nope")["position"]


def test_priority_stack_positions_tax_delinquency_share_and_csv(
    forensic: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    from equity.forensic import priority_stack, write_stack_csv

    s = priority_stack(forensic, "39049-010-1")
    assert (s["owners_of_record"], s["owner_share"], s["owner_share_basis"]) == (
        1, 1.0, "equal_split_assumed")  # fmt: skip
    got = [(p["instrument_uid"], p["rank"], p["amount_ahead_known"], p["equity_behind"])
           for p in s["positions"]]  # fmt: skip
    assert got == [("m0", 1, 0.0, 180000.0), ("i1", 2, 100000.0, 80000.0),
                   ("m2", 3, 112500.0, 67500.0)]  # fmt: skip
    # A second owner of record halves the share behind the lien.
    forensic.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                     "VALUES ('oh.franklin.parcels', 'o9', 'DOE JANE', 'unknown', "
                     "name_key('DOE JANE'))")  # fmt: skip
    forensic.execute("INSERT INTO owners VALUES ('oh.franklin.parcels', 'o9', '39049-010-1', "
                     "DATE '2026-11-01')")  # fmt: skip
    assert priority_stack(forensic, "39049-010-1", "i1")["position"][
        "equity_share_behind_lien"] == 40000.0  # fmt: skip
    # Delinquent property tax: ahead of every lien at an unknown amount, so no equity figure.
    forensic.execute("INSERT INTO tax_delinquencies VALUES ('oh.franklin.delinquent', "
                     "'39049-010-1', 'C-7', 'DELINQUENT', 2, DATE '2026-10-01')")  # fmt: skip
    s = priority_stack(forensic, "39049-010-1", "i1")
    assert s["position"]["rank"] == 3
    assert s["position"]["senior_amount_unknown"] == ["oh.franklin.delinquent:C-7"]
    assert s["position"]["equity_behind_lien"] is None
    out = tmp_path / "stack.csv"
    assert write_stack_csv(s, out) == 3
    rows = out.read_text().splitlines()
    assert rows[0].startswith("parcel_uid,value,value_tax_year,owners_of_record,owner_share")
    assert rows[2].split(",")[6:9] == ["3", "i1", "JUDGMENT_LIEN"]


def test_priority_stack_lists_each_mortgages_assignment_chain(
    forensic: duckdb.DuckDBPyConnection,
) -> None:
    from equity.forensic import priority_stack

    d = "oh.cuyahoga.liens"
    forensic.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 'a1', 'ASSIGNMENT', 'ASGN', DATE '2021-01-10', NULL, NULL),
        (?, 'a2', 'ASSIGNMENT', 'ASGN', DATE '2022-05-01', NULL, NULL)""", [d, d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_refs VALUES (?, 'a2', 'm0', 'assigns'), "
                     "(?, 'a1', 'm0', 'assigns')", [d, d])  # fmt: skip
    forensic.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                     "VALUES (?, 'b1', 'TESTBANK ONE NA', 'org', name_key('TESTBANK ONE NA')), "
                     "(?, 'b2', 'TESTBANK TWO NA', 'org', name_key('TESTBANK TWO NA'))",
                     [d, d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_parties VALUES (?, 'a1', 'b1', 'assignor'), "
                     "(?, 'a1', 'b2', 'assignee'), (?, 'a2', 'b2', 'assignor')",
                     [d, d, d])  # fmt: skip
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, "39049-010-1")["encumbrances"]}
    assert [(a["instrument_uid"], a["assignors"], a["assignees"])
            for a in docs["m0"]["assignments"]] == [
        ("a1", ["TESTBANK ONE NA"], ["TESTBANK TWO NA"]),
        ("a2", ["TESTBANK TWO NA"], [])]  # fmt: skip
    assert docs["m2"]["assignments"] == []


def test_priority_stack_ties_an_uncited_release_like_the_weekly_match(
    forensic: duckdb.DuckDBPyConnection,
) -> None:
    """A release that cites nothing closes a mortgage by equity.matching.release_links: the
    old loan its lender released, not the newest; with two loans from one lender, one release
    leaves both open as one_of_n. With as_of before the release, nothing is released."""
    from equity.forensic import priority_stack

    d, parcel = "oh.cuyahoga.liens", "39049-010-1"
    forensic.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 'r1', 'RELEASE', 'SAT', DATE '2026-03-01', NULL, NULL)""", [d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                     "VALUES (?, 'r1', ?)", [d, parcel])  # fmt: skip
    forensic.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                     "VALUES (?, 'o1', 'TESTOWNER BORROWER', 'unknown', "
                     "name_key('TESTOWNER BORROWER')), (?, 'l1', 'TESTBANK ALPHA', 'org', "
                     "name_key('TESTBANK ALPHA')), (?, 'l2', 'TESTCREDIT OMEGA', 'org', "
                     "name_key('TESTCREDIT OMEGA'))", [d, d, d])  # fmt: skip
    forensic.execute("""INSERT INTO instrument_parties VALUES
        (?, 'm0', 'o1', 'borrower'), (?, 'm2', 'o1', 'borrower'), (?, 'r1', 'o1', 'borrower'),
        (?, 'm0', 'l1', 'lender'), (?, 'm2', 'l2', 'lender'), (?, 'r1', 'l1', 'lender')""",
                     [d] * 6)  # fmt: skip
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert docs["m0"]["released"] and docs["m0"]["release_status"] == "released_by_parties"
    assert docs["m0"]["release_link"] == {
        "status": "released_parties",
        "release_uid": "r1",
        "basis": "lender",
        "candidates": 1,
        "releases": 1,
    }
    assert not docs["m2"]["released"] and docs["m2"]["release_link"] is None
    past = {x["instrument_uid"]: x for x in priority_stack(
        forensic, parcel, as_of=date(2026, 2, 1))["encumbrances"]}  # fmt: skip
    assert not past["m0"]["released"] and past["m0"]["release_link"] is None
    # the same lender on both loans, the newer one weeks old: a refinance, the older one is paid
    forensic.execute(
        "UPDATE instrument_parties SET party_id = 'l1' "
        "WHERE instrument_uid = 'm2' AND role = 'lender'"
    )
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert docs["m0"]["released"] and not docs["m2"]["released"]
    # a year after the newer loan the release pays one of the two, which one is unknown
    forensic.execute(
        "UPDATE instruments SET recorded_on = DATE '2027-03-01' WHERE instrument_uid = 'r1'"
    )
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert not docs["m0"]["released"] and not docs["m2"]["released"]
    assert docs["m0"]["release_link"]["status"] == "one_of_n"
    assert docs["m0"]["release_link"]["candidates"] == 2


def test_priority_stack_reads_the_matchs_county_payoffs(
    forensic: duckdb.DuckDBPyConnection,
) -> None:
    """In a county of config/county_payoffs.yaml a payoff prints no lot, so the stack takes the
    weekly match's answer (m_mortgage_status); before the payoff's date nothing is released."""
    from equity.forensic import priority_stack

    d, parcel = "fl.hernando.or", "39049-010-1"
    for table in ("instruments", "instrument_parcels", "instrument_parties"):
        forensic.execute(f"UPDATE {table} SET source_id = ? WHERE instrument_uid IN ('m0', 'm2')",
                         [d])  # fmt: skip
    forensic.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 'r1', 'RELEASE', 'SATISFACTION', DATE '2026-03-01', NULL, NULL)""", [d])  # fmt: skip
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert docs["m0"]["release_link"] is None  # a match run before this rule: no such columns
    forensic.execute("DROP TABLE IF EXISTS m_mortgage_status")
    forensic.execute("""CREATE TABLE m_mortgage_status AS SELECT * FROM (VALUES
        ('FL', 'm0', 'released_parties', NULL, 'county_lender', 1, 1, 'r1'),
        ('FL', 'm2', 'open', 'maybe_older', 'county_older_loan', 1, 1, NULL))
        t(state, instrument_uid, status, release_note, release_basis, release_candidates,
          release_group_releases, party_release_uid)""")
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert docs["m0"]["released"] and docs["m0"]["release_status"] == "released_by_parties"
    assert docs["m0"]["release_link"] == {
        "status": "released_parties",
        "release_uid": "r1",
        "basis": "county_lender",
        "candidates": 1,
        "releases": 1,
    }
    assert not docs["m2"]["released"] and docs["m2"]["release_link"]["status"] == "maybe_older"
    past = {x["instrument_uid"]: x for x in priority_stack(
        forensic, parcel, as_of=date(2026, 2, 1))["encumbrances"]}  # fmt: skip
    assert not past["m0"]["released"] and past["m0"]["release_link"] is None


def test_priority_stack_lists_a_land_contract_with_vendor_and_vendee(
    forensic: duckdb.DuckDBPyConnection,
) -> None:
    """A recorded land contract is kind land_contract: its vendor (grantor) the secured party,
    its vendee (grantee) the debtor side. With no stated amount it is listed ahead of later
    liens and leaves their equity as it was; with a stated amount it is subtracted like a
    mortgage at its principal."""
    from equity.forensic import priority_stack

    d = "oh.cuyahoga.liens"
    forensic.execute("INSERT INTO instruments (source_id, instrument_uid, doc_type, doc_type_raw, "
                     "recorded_on, amount, consideration) VALUES (?, 'lc1', 'LAND_CONTRACT', "
                     "'LAND CONTRACT', DATE '2024-02-01', NULL, NULL)", [d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_parcels (source_id, instrument_uid, parcel_uid) "
                     "VALUES (?, 'lc1', '39049-010-1')", [d])  # fmt: skip
    forensic.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                     "VALUES (?, 'v1', 'TESTOWNER VENDOR', 'unknown', "
                     "name_key('TESTOWNER VENDOR')), (?, 'v2', 'TESTOWNER VENDEE', 'unknown', "
                     "name_key('TESTOWNER VENDEE'))", [d, d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_parties VALUES (?, 'lc1', 'v1', 'grantor'), "
                     "(?, 'lc1', 'v2', 'grantee')", [d, d])  # fmt: skip
    s = priority_stack(forensic, "39049-010-1", "i1")
    docs = {x["instrument_uid"]: x for x in s["encumbrances"]}
    assert [x["instrument_uid"] for x in s["encumbrances"]] == ["m0", "lc1", "i1", "m2"]
    assert (docs["lc1"]["kind"], docs["m0"]["kind"], docs["i1"]["kind"]) == (
        "land_contract", "mortgage", "debt")  # fmt: skip
    assert (docs["lc1"]["secured_party"], docs["lc1"]["debtor_side"]) == (
        ["TESTOWNER VENDOR"], ["TESTOWNER VENDEE"])  # fmt: skip
    assert "secured_party" not in docs["m0"]
    pos = s["position"]
    assert (pos["rank"], pos["senior"]) == (3, ["m0", "lc1"])
    assert pos["senior_amount_unknown"] == []
    assert pos["senior_land_contracts_amount_unstated"] == ["lc1"]
    assert pos["equity_behind_lien"] == 80000.0  # unchanged: no balance is guessed
    # A stated amount is subtracted like a mortgage's principal.
    forensic.execute("UPDATE instruments SET amount = 25000 WHERE instrument_uid = 'lc1'")
    pos = priority_stack(forensic, "39049-010-1", "i1")["position"]
    assert pos["senior_land_contracts_amount_unstated"] == []
    assert (pos["senior_amount_known"], pos["equity_behind_lien"]) == (125000.0, 55000.0)


def test_stack_csv_holder_vesting_release_and_renewal(
    forensic: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    """The stack CSV's holder of record (latest assignment's assignee), vesting by the deed
    chain on each recording date, release status and renewal links: what the records state,
    blank where none is loaded."""
    import csv

    from equity.forensic import priority_stack, write_stack_csv

    d = "oh.cuyahoga.liens"
    out = tmp_path / "stack.csv"
    write_stack_csv(priority_stack(forensic, "39049-010-1"), out)
    with out.open() as f:
        rows = {r["instrument_uid"]: r for r in csv.DictReader(f)}
    # nothing assigned, renewed or released yet; this source links no release to anything
    assert {r["holder_of_record"] for r in rows.values()} == {""}
    assert {r["release_status"] for r in rows.values()} == {"source_links_no_releases"}
    assert rows["m2"]["vesting_at_recording"] == "ACME HOLDINGS LLC"  # deed dd1 of 2025-09-01
    assert rows["i1"]["vesting_at_recording"] == ""  # recorded before the first deed loaded
    forensic.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 'a1', 'ASSIGNMENT', 'ASGN', DATE '2021-01-10', NULL, NULL),
        (?, 'a2', 'ASSIGNMENT', 'ASGN', DATE '2022-05-01', NULL, NULL),
        (?, 'rr1', 'JUDGMENT_LIEN', 'RE-RECORDED JL', DATE '2026-02-01', NULL, NULL),
        (?, 'pr1', 'RELEASE', 'PARTIAL REL', DATE '2026-03-01', NULL, NULL)""",
                     [d, d, d, d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_refs VALUES (?, 'a1', 'm0', 'assigns'), "
                     "(?, 'a2', 'm2', 'assigns'), (?, 'rr1', 'i1', 're_records'), "
                     "(?, 'pr1', 'm2', 'partial_release')", [d, d, d, d])  # fmt: skip
    forensic.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                     "VALUES (?, 'b1', 'TESTBANK ONE NA', 'org', name_key('TESTBANK ONE NA')), "
                     "(?, 'b2', 'TESTBANK TWO NA', 'org', name_key('TESTBANK TWO NA'))",
                     [d, d])  # fmt: skip
    forensic.execute("INSERT INTO instrument_parties VALUES (?, 'a1', 'b1', 'assignor'), "
                     "(?, 'a1', 'b2', 'assignee'), (?, 'a2', 'b1', 'assignor')",
                     [d, d, d])  # fmt: skip
    write_stack_csv(priority_stack(forensic, "39049-010-1"), out)
    with out.open() as f:
        rows = {r["instrument_uid"]: r for r in csv.DictReader(f)}
    got = {u: (r["holder_of_record"], r["assignments"], r["release_status"],
               r["partial_releases"], r["renewal_links"]) for u, r in rows.items()}  # fmt: skip
    assert got == {
        "m0": ("TESTBANK TWO NA", "1", "no_release_linked", "", ""),
        # the latest assignment names no assignee: blank, never the lender of record
        "m2": ("", "1", "partial_release_recorded", "pr1", ""),
        "i1": ("", "0", "no_release_linked", "", "by re_records rr1 2026-02-01"),
    }
    assert "TESTCREDITOR FUNDING LLC (creditor)" in rows["i1"]["parties"]


def test_transfer_badges_and_entity_ring(
    forensic: duckdb.DuckDBPyConnection, tmp_path: Path
) -> None:
    from equity.forensic import entity_ring, transfer_badges

    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "rules.yaml").write_text("transfer_flags:\n  nominal_consideration_max: null\n")
    b = transfer_badges(forensic, "oh.cuyahoga.liens:d1", config_dir=cfg)
    assert str(b["first_debt_on"]) == "2025-06-01" and len(b["deeds"]) == 1
    deed = b["deeds"][0]
    assert deed["days_after_first_debt"] == 92
    assert set(deed["badges"]) == {
        "grantee_org",
        "grantee_run_by_debtor",
        "no_consideration",
        "quitclaim",
        "debtor_still_listed",
        "within_year_of_debt",
    }
    assert b["nominal_threshold"] is None and "unset" in b["note"]
    (cfg / "rules.yaml").write_text("transfer_flags:\n  nominal_consideration_max: 100\n")
    forensic.execute("UPDATE instruments SET consideration = 10 WHERE instrument_uid = 'dd1'")
    priced = transfer_badges(forensic, "oh.cuyahoga.liens:d1", config_dir=cfg)["deeds"][0]
    assert "nominal" in priced["badges"] and "no_consideration" not in priced["badges"]
    ring = entity_ring(forensic, "oh.cuyahoga.liens:d1")["businesses"]
    assert [(r["name"], r["debtor_role"], r["formed_after_first_debt"]) for r in ring] == [
        ("Acme Holdings, L.L.C.", "member", False)]  # fmt: skip
    assert [x["parcel_uid"] for x in ring[0]["parcels"]] == ["39049-010-2"]
    assert [x["deed"] for x in ring[0]["deeds_from_debtor"]] == ["oh.cuyahoga.liens:dd1"]
    assert ring[0]["registered_at_debtor_address"] is False
    forensic.execute("INSERT INTO business_addresses VALUES ('oh.sos.business', 'B7', 'a1', NULL)")
    again = entity_ring(forensic, "oh.cuyahoga.liens:d1")["businesses"][0]
    assert again["registered_at_debtor_address"] is True  # principal office = the debtor's


def test_timeline_household_and_portfolios(forensic: duckdb.DuckDBPyConnection) -> None:
    from equity.forensic import creditor_portfolios, household, timeline

    kinds = [e["kind"] for e in timeline(forensic, "oh.cuyahoga.liens:d1")["events"]]
    assert kinds.index("BUSINESS_FORMED") < kinds.index("JUDGMENT_LIEN") < kinds.index("DEED")
    assert "MORTGAGE_ON_OWNED_PARCEL" in kinds
    h = household(forensic, "oh.cuyahoga.liens:d1")
    assert {(x["link"], x.get("parcel_uid")) for x in h["leads"]} >= {
        ("parcel_at_debtor_address", "39049-010-1")}  # fmt: skip
    compact(forensic)
    rows = creditor_portfolios(forensic, "OH", min_leads=1)
    assert [(r["creditor"], r["leads"], r["judgments"]) for r in rows] == [
        ("TESTCREDITOR FUNDING LLC", 1, 1)]  # fmt: skip


def test_leads_carry_equity_behind_the_lien(forensic: duckdb.DuckDBPyConnection) -> None:
    from equity.search import DEBT_TYPES as SEARCH_DEBT
    from equity.search_index import DEBT_TYPES

    assert DEBT_TYPES == SEARCH_DEBT  # one list, two homes
    compact(forensic)
    row = forensic.execute("SELECT liens_on_owned_parcels, equity_behind_lien, "
                           "open_mortgage_principal FROM leads").fetchone()  # fmt: skip
    # The 2026 mortgage is junior to the 2025 lien: only the 2020 mortgage counts against it.
    assert row is not None and (row[0], row[1]) == (1, 80000.0)
    # the owner record o1 is mailed at a1, the parcel's own situs address
    assert forensic.execute("SELECT owner_occupied_any FROM leads").fetchone() == (True,)


def test_refresh_builds_compacts_and_exports_only_when_changed(lake: Path, tmp_path: Path) -> None:
    from equity.search_index import refresh

    store, db, logs = MemStore(), tmp_path / "r.duckdb", []
    assert refresh(db, workers=1, min_free_gb=0, log=logs.append,
                   source=FileSource(lake), store=store) == 0  # fmt: skip
    assert "_search_index/manifest.json" in store.objects  # changed: compacted and exported
    con = connect(db, read_only=True)
    assert con.execute("SELECT count(*) FROM leads").fetchone() == (1,)
    con.close()
    store.objects.clear()
    assert refresh(db, workers=1, min_free_gb=0, log=logs.append,
                   source=FileSource(lake), store=store) == 0  # fmt: skip
    assert store.objects == {}  # nothing changed: no compact, no export
    assert refresh(db, min_free_gb=10**9, log=logs.append, source=FileSource(lake)) == 1
    assert "refresh stopped before build" in logs[-1]


def test_org_key_drops_written_out_legal_forms() -> None:
    """Written-out legal forms (fingerprints' company-type table, MIT) compare equal to their
    abbreviations; "unlimited" stays a name word."""
    con = connect(":memory:")
    key = lambda n: con.execute("SELECT org_key(?)", [n]).fetchone()[0]  # noqa: E731
    assert key("Testowner Holdings Limited Liability Company") == key("TESTOWNER HOLDINGS, L.L.C.")
    assert key("Testowner Bank, National Association") == key("TESTOWNER BANK NA")
    assert key("Testowner Partners Limited Partnership") == key("TESTOWNER PARTNERS, L.P.")
    assert key("Testowner Ltd. Co.") == key("TESTOWNER")
    assert key("Unlimited Testowner Sales Inc") == "SALES TESTOWNER UNLIMITED"
    # a form inside a longer word is not a form
    assert key("Testowner Coastal Inc") == "COASTAL TESTOWNER"


def test_company_forms_ship_with_their_license() -> None:
    from equity.search_index import COMPANY_FORMS, company_forms

    words, phrases = company_forms()
    assert "LLC" in words and "LIMITED LIABILITY COMPANY" in phrases
    assert list(phrases) == sorted(phrases, key=lambda f: (-len(f), f))
    lic = COMPANY_FORMS.parent / "licenses" / "fingerprints-LICENSE.txt"
    assert "MIT License" in lic.read_text() and "fingerprints" in COMPANY_FORMS.read_text()


def test_first_letter_sound_rules_match_in_python_and_sql() -> None:
    """phon_initial (Python) and the SQL macro agree; CH, CE/CI/CY keep their own sound."""
    from equity.search import phon_initial, spellings

    con = connect(":memory:")
    cases = {"PHLOYD": "FLOYD", "CHRISTINE": "KRISTINE", "CARTER": "KARTER", "WRIGHT": "RIGHT",
             "KNIGHT": "NIGHT", "QUINN": "KUINN", "XAVIER": "ZAVIER", "CHARLES": "CHARLES",
             "CELIA": "CELIA", "CYRUS": "CYRUS", "SMITH": "SMITH"}  # fmt: skip
    for word, sound in cases.items():
        assert phon_initial(word) == sound
        assert con.execute("SELECT phon_initial(?)", [word]).fetchone() == (sound,)
    assert {"FLOYD", "PHLOYD"} <= spellings("PHLOYD")
    assert {"CHRISTINE", "KRISTINE"} <= spellings("KRISTINE")
    assert spellings("CHARLES") == {"CHARLES"}
    key = lambda w: con.execute("SELECT sound_key(?)", [w]).fetchone()[0]  # noqa: E731
    assert key("PHRAZIER") == key("FRAZIER") and key("KARTER") == key("CARTER")
    assert key("CHARLES") != key("KARLES")


def test_judgment_creditor_government_pattern() -> None:
    """The judgments table calls a creditor government by the name_flag pattern plus taxing
    units (Harris County's tax judgments name "Harris County taxing units")."""
    import re

    from equity.search_index import JUDGMENTS_SQL

    pat = re.search(r"regexp_matches\(upper\(n\.raw_name\), '([^']+)'\)", JUDGMENTS_SQL)
    assert pat
    con = connect(":memory:")
    sql = "SELECT regexp_matches(upper(?), ?)"

    def gov(name: str) -> bool:
        return bool(con.execute(sql, [name, pat.group(1)]).fetchone()[0])  # type: ignore[index]

    assert gov("Harris County taxing units") and gov("COUNTY OF TESTVILLE")
    assert not gov("TESTOWNER CREDIT LLC") and not gov("STATE FARM TESTOWNER")


def test_title_report_of_a_parcel(forensic: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    from datetime import date

    from equity import title_report

    r = title_report.report(forensic, "39049-010-1", date(2026, 12, 1))
    assert r is not None
    assert [(d["ref"], d["grantors"], d["grantees"], d["held_to"]) for d in r["chain"]] == [
        ("oh.cuyahoga.liens:dd1", ["SMITH, JOHN A"], ["ACME HOLDINGS LLC"], None)
    ]
    assert r["vesting"]["on_as_of"]["last_deed"]["instrument_uid"] == "dd1"
    assert [e["instrument_uid"] for e in r["encumbrances"]] == ["m0", "i1", "m2"]
    # SMITH, JOHN A granted the parcel away on 2025-09-01; i1 (2025-06-01) is before that.
    # As owner of record (snapshot) the holding's dates are not in the records.
    assert {(j["holder"], j["via"], j["judgment_ref"], j["period"])
            for j in r["judgments_by_holder"]} == {
        ("SMITH, JOHN A", "oh.cuyahoga.liens:dd1", "oh.cuyahoga.liens:i1",
         "before the holding ended (start unknown)"),
        ("SMITH, JOHN A", "oh.franklin.parcels:o1", "oh.cuyahoga.liens:i1",
         "holding dates unknown")}  # fmt: skip
    assert r["gaps"] == ["can't tell whether these judgment liens lapsed: the state's lien term is "
                         "not confirmed (config/sol.yaml): oh.cuyahoga.liens:i1",
                         "documents recorded after each source's last load, and in sources "
                         "not loaded, are not in this report"]  # fmt: skip
    md = title_report.write(r, tmp_path).read_text()
    # each cited ref carries the date its source was last read (equity.freshness); the rest of
    # the report is checked with those dates taken out
    assert "`oh.cuyahoga.liens:dd1` [read on or before " in md and "## Data dates" in md
    md = re.sub(r" \[(read |source not known)[^\]]*\]", "", md)
    assert md.startswith("# Title report: 39049-010-1")
    assert "| 2025-09-01 | `oh.cuyahoga.liens:dd1` QUIT CLAIM DEED |" in md
    assert title_report.report(forensic, "no-such-parcel") is None


def test_priority_stack_ties_a_satisfaction_that_cites_nothing_to_its_judgment(
    forensic: duckdb.DuckDBPyConnection,
) -> None:
    """A satisfaction in the judgment's county records that cites nothing, by its creditor
    against its debtor, pays it by equity.matching.judgment_releases: "paid, by matching
    parties". It carries no parcel: it is found by the debtor's name. With as_of before it,
    nothing is paid; a second judgment of that creditor leaves both one of two."""
    from equity.forensic import priority_stack

    d, parcel = "oh.cuyahoga.liens", "39049-010-1"
    forensic.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 's1', 'RELEASE', 'SATISFACTION', DATE '2026-06-01', NULL, NULL)""", [d])  # fmt: skip
    forensic.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, name_key) "
                     "VALUES (?, 'sd', 'SMITH JOHN A', 'unknown', name_key('SMITH JOHN A'))",
                     [d])  # fmt: skip
    forensic.execute("""INSERT INTO instrument_parties VALUES
        (?, 's1', 'sd', 'debtor'), (?, 's1', 'c1', 'creditor')""", [d, d])  # fmt: skip
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert docs["i1"]["released"] and docs["i1"]["release_status"] == "released_by_parties"
    assert docs["i1"]["judgment_release_link"] == {
        "status": "paid_parties",
        "release_uid": "s1",
        "basis": "creditor",
        "candidates": 1,
        "releases": 1,
        "label": "paid, by matching parties",
    }
    past = {x["instrument_uid"]: x for x in priority_stack(
        forensic, parcel, as_of=date(2026, 5, 1))["encumbrances"]}  # fmt: skip
    assert not past["i1"]["released"] and past["i1"]["judgment_release_link"] is None
    # a second judgment by the same creditor against the same debtor: one of two is paid
    forensic.execute("""INSERT INTO instruments (source_id, instrument_uid, doc_type,
        doc_type_raw, recorded_on, amount, consideration) VALUES
        (?, 'j2', 'JUDGMENT_LIEN', 'JL', DATE '2024-01-01', 5000, NULL)""", [d])  # fmt: skip
    forensic.execute("""INSERT INTO instrument_parties VALUES
        (?, 'j2', 'sd', 'debtor'), (?, 'j2', 'c1', 'creditor')""", [d, d])  # fmt: skip
    docs = {x["instrument_uid"]: x for x in priority_stack(forensic, parcel)["encumbrances"]}
    assert not docs["i1"]["released"]
    assert docs["i1"]["judgment_release_link"]["status"] == "one_of_n"
    assert docs["i1"]["judgment_release_link"]["candidates"] == 2


def test_locators_find_the_same_rows_as_a_scan(
    cat: duckdb.DuckDBPyConnection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """by_key names row positions only while they fit the table, and never changes the answer:
    with no locator, one for other rows, another DuckDB's hash, or too many rows, it scans."""
    from equity import search_index
    from equity.search_index import LOCATED, build_locators, by_key, drop_locators

    def rows(table: str, col: str, values: list[Any]) -> tuple[str, list[Any]]:
        cond = by_key(cat, table, col, values, "t")
        return cond, cat.execute(f"SELECT * FROM {table} t WHERE {cond}").fetchall()

    def ask() -> dict[tuple[str, str], tuple[str, list[Any]]]:
        out = {}
        for table, col in LOCATED:
            have = cat.execute(f"SELECT DISTINCT {col} FROM {table} ORDER BY 1").fetchall()
            out[(table, col)] = rows(table, col, [r[0] for r in have] + ["o'none"])
        return out

    drop_locators(cat)
    scan = ask()
    assert not any("rowid" in cond for cond, _r in scan.values())
    assert build_locators(cat) == len(LOCATED) + 1
    found = ask()
    assert all("rowid" in cond for (_t, _c), (cond, r) in found.items() if r)
    assert {k: r for k, (_c, r) in found.items()} == {k: r for k, (_c, r) in scan.items()}
    assert rows("names", "party_id", ["nobody"])[1] == []
    assert rows("names", "party_id", [None]) == ("t.party_id IN (NULL)", [])

    with monkeypatch.context() as m:
        m.setattr(search_index, "LOCATOR_MAX", 0)
        assert "rowid" not in rows("names", "party_id", ["o1"])[0]
    cat.execute("UPDATE locators SET probe = 'another hash'")
    assert "rowid" not in rows("names", "party_id", ["o1"])[0]
    build_locators(cat)
    cat.execute("INSERT INTO names (source_id, party_id) VALUES ('x', 'o1')")  # not by a build
    cond, got = rows("names", "party_id", ["o1"])
    assert "rowid" not in cond and len(got) == 2


def test_the_sources_that_name_someone_outside_their_documents(
    cat: duckdb.DuckDBPyConnection,
) -> None:
    """unlinked_sources: right by the plain query, and not used once the names have changed."""
    from equity.search_index import build_locators, drop_locators, unlinked_sources

    cat.execute("INSERT INTO names (source_id, party_id, raw_name, name_flag) VALUES "
                "('x.linked', 'a', 'TESTOWNER A', NULL), ('x.linked', 'b', 'TESTOWNER B', NULL), "
                "('x.linked', 'c', 'TEST CITY', 'government'), "
                "('x.not', 'a', 'TESTOWNER A', NULL), ('x.not', 'c', 'TESTOWNER C', NULL), "
                "('x.list', 'a', 'TESTOWNER A', NULL)")  # fmt: skip
    cat.execute("INSERT INTO instrument_parties (source_id, party_id) VALUES "
                "('x.linked', 'a'), ('x.not', 'a')")  # fmt: skip
    cat.execute("INSERT INTO case_parties (source_id, party_id) VALUES ('x.linked', 'b')")
    drop_locators(cat)
    assert unlinked_sources(cat) is None
    build_locators(cat)
    got = unlinked_sources(cat)
    assert got is not None and {"x.not", "x.list"} <= got and "x.linked" not in got
    want = cat.execute("""
        SELECT DISTINCT source_id FROM names n WHERE name_flag IS DISTINCT FROM 'government'
        AND NOT EXISTS (SELECT 1 FROM instrument_parties p
                        WHERE p.source_id = n.source_id AND p.party_id = n.party_id)
        AND NOT EXISTS (SELECT 1 FROM case_parties p
                        WHERE p.source_id = n.source_id AND p.party_id = n.party_id)""")
    # (a source of nothing but governments may be named too: that only costs a read)
    assert {str(r[0]) for r in want.fetchall()} <= got
    cat.execute("INSERT INTO names (source_id, party_id) VALUES ('x.linked', 'z')")
    assert unlinked_sources(cat) is None


def test_address_search_answers_the_same_from_locators(cat: duckdb.DuckDBPyConnection) -> None:
    """A split address, one kept as a single unsplit line (found by its start), a street of one
    word and a miss: the same answer from locators as from scans."""
    from equity.search_index import build_locators, drop_locators

    cat.execute("INSERT INTO addresses (address_id, line1, street_key) VALUES "
                "('u1', '123 MAIN ST COLUMBUS OH 43215', '123 MAIN ST COLUMBUS OH 43215'), "
                "('u2', '123 MAIN STREAM RD', '123 MAIN STREAM RD')")  # fmt: skip
    cat.execute("INSERT INTO names (source_id, party_id, raw_name, party_kind, address_id) VALUES "
                "('x.test', 'p1', 'TESTOWNER UNSPLIT', 'person', 'u1'), "
                "('x.test', 'p2', 'TESTOWNER OTHER', 'person', 'u2')")  # fmt: skip
    asks: list[tuple[Any, ...]] = [
        ("123 Main St", "43215"), ("123 Main St",), ("123 Main St", None, "Columbus"),
        ("123",), ("123 Main St", "99999"), ("999 Elm St", "43215")]  # fmt: skip
    drop_locators(cat)
    scan = [address_search(cat, *a) for a in asks]
    build_locators(cat)
    assert [address_search(cat, *a) for a in asks] == scan
    assert "TESTOWNER UNSPLIT" in {p["raw_name"] for p in scan[0]["parties"]}
    assert "TESTOWNER OTHER" not in {p["raw_name"] for p in scan[1]["parties"]}
    assert scan[0]["parcels"] and not scan[5]["parties"]


def test_a_build_drops_locators_and_compact_stores_them(cat: duckdb.DuckDBPyConnection,
                                                        lake: Path) -> None:  # fmt: skip
    def located() -> int:
        row = cat.execute("SELECT count(*) FROM duckdb_tables() "
                          "WHERE starts_with(table_name, 'at_') OR table_name = 'locators'"
                          ).fetchone()  # fmt: skip
        return int(row[0]) if row else 0

    from equity.search_index import LOCATED

    compact(cat, only=["locators"])
    assert located() == len(LOCATED) + 3  # the unsplit addresses, unlinked sources, the list
    compact(cat, only=["parcel_values"])  # not a located table: kept
    assert located() == len(LOCATED) + 3  # the unsplit addresses, unlinked sources, the list
    build(cat, FileSource(lake), only=["oh.franklin.parcels"], force=True, log=lambda _m: None)
    assert located() == 0
    compact(cat, only=["owners"])
    assert located() == len(LOCATED) + 3  # the unsplit addresses, unlinked sources, the list


def test_a_recorded_judgment_shows_what_its_entry_says_it_is(tmp_path: Path) -> None:
    from equity.search import judgment_classes
    from equity.search_index import index_supplements

    lake, wv = tmp_path / "lake", "wv.testcounty.recorder_index"
    row = {"filing_kind": "docketed", "source_id": wv, "superseded_at": None}
    _write(lake, wv, "judgment_lien_filing", [
        {**row, "instrument_uid": "i1", "judgment_class": "state_money_judgment"},
        {**row, "instrument_uid": "i2", "judgment_class": "unclear"},
        {**row, "instrument_uid": "i3", "judgment_class": None},  # no labelling rule
    ])  # fmt: skip
    _finish(lake, wv, {"instrument": 3})  # the filings come from a backfill, after the build
    con = connect(tmp_path / "s.duckdb")
    index_supplements(con, FileSource(lake), log=lambda _m: None)
    docs = [(wv, "i1"), (wv, "i2"), (wv, "i3"), ("other", "i1")]
    assert judgment_classes(con, docs) == {(wv, "i1"): "state_money_judgment",
                                           (wv, "i2"): "unclear"}  # fmt: skip
    assert judgment_classes(con, []) == {}


def test_grade_pair_reads_an_address_spelled_two_ways_as_one(
    rich: duckdb.DuckDBPyConnection,
) -> None:
    """The matcher's address key is street_norm(street) + ZIP: FOURTH ST and 4TH ST, or a street
    with and without its city, are one address (the hand check of 2026-12-28 found such pairs
    graded B)."""
    from equity.search import grade_pair

    rich.execute("INSERT INTO addresses VALUES "
                 "('a-d-4', '412 FOURTH STREET', 'COLUMBUS', 'OH', '43215', '412 FOURTH STREET'), "
                 "('a-o-4', '412 4TH ST', NULL, 'OH', '43215', '412 4TH ST'), "
                 "('a-s-4', '77 W 4 AVE', 'COLUMBUS', 'OH', '43215', '77 W 4 AVE'), "
                 "('a-o-9', '9 OAK RD', 'COLUMBUS', 'OH', '43215', '9 OAK RD'), "
                 "('a-d-9', '77 WEST FOURTH AVENUE', 'COLUMBUS', 'OH', '43215', "
                 "'77 WEST FOURTH AVENUE'), "
                 "('a-x-4', '412 FOURTH STREET', 'COLUMBUS', 'OH', '43216', "
                 "'412 FOURTH STREET')")  # fmt: skip
    rich.execute("INSERT INTO parcels VALUES ('oh.franklin.parcels', '39049-010-4', '39049', "
                 "'010-4', 'a-s-4', NULL, NULL)")  # fmt: skip
    rich.execute(
        "INSERT INTO names (source_id, party_id, raw_name, party_kind, address_id) VALUES "
        "('oh.cuyahoga.liens', 'd4', 'TESTOWNER FOUR', 'person', 'a-d-4'), "
        "('oh.franklin.parcels', 'o4', 'TESTOWNER FOUR', 'person', 'a-o-4'), "
        "('oh.cuyahoga.liens', 'd9', 'TESTOWNER NINE', 'person', 'a-d-9'), "
        "('oh.franklin.parcels', 'o9', 'TESTOWNER NINE', 'person', 'a-o-9'), "
        "('oh.cuyahoga.liens', 'dx', 'TESTOWNER FOUR', 'person', 'a-x-4')"
    )
    rich.execute("INSERT INTO owners VALUES ('oh.franklin.parcels', 'o4', '39049-010-1', NULL), "
                 "('oh.franklin.parcels', 'o9', '39049-010-4', NULL)")  # fmt: skip
    # mailing address: FOURTH STREET, COLUMBUS = 4TH ST with no city
    g = grade_pair(rich, "oh.cuyahoga.liens:d4", "oh.franklin.parcels:o4")
    assert (g["grade"], g["rule"]) == ("A", "name_address")
    assert "owner's mailing address (a-o-4) spelled another way" in g["evidence"][0]
    assert "'412 4 ST|43215'" in g["evidence"][0]
    # property address: WEST FOURTH AVENUE = W 4 AVE
    g = grade_pair(rich, "oh.cuyahoga.liens:d9", "oh.franklin.parcels:o9")
    assert (g["grade"], g["rule"]) == ("A", "name_address")
    assert "owner's property address (a-s-4)" in g["evidence"][0]
    # the same street in another ZIP is not the same address
    assert grade_pair(rich, "oh.cuyahoga.liens:dx", "oh.franklin.parcels:o4")["grade"] == "C"


def test_search_index_street_norm_is_the_matchers(rich: duckdb.DuckDBPyConnection) -> None:
    from equity.matching.review import street_macro

    matcher = duckdb.connect()
    street_macro(matcher)
    for s in ("412 FOURTH STREET", "412 4TH ST", "P.O. BOX 12", "77 West Fourth Avenue Apt 2"):
        assert rich.execute("SELECT street_norm(?)", [s]).fetchone() == matcher.execute(
            "SELECT street_norm(?)", [s]).fetchone()  # fmt: skip
    assert rich.execute("SELECT street_norm('412 FOURTH STREET')").fetchone() == ("412 4 ST",)


def test_leads_grade_an_address_spelled_two_ways_as_one(cat: duckdb.DuckDBPyConnection) -> None:
    """The stored leads table grades like grade_pair: with no lien on the parcel, the debtor's
    123 MAIN STREET, COLUMBUS 43215 is the owner's 123 MAIN ST with no city: name_address."""
    from equity.search_index import store_leads

    compact(cat)
    (d_addr,) = cat.execute("SELECT address_id FROM names WHERE source_id = 'oh.cuyahoga.liens' "
                            "AND party_id = 'd1'").fetchone()  # fmt: skip
    (zip5,) = cat.execute("SELECT zip5 FROM addresses WHERE address_id = ?", [d_addr]).fetchone()
    cat.execute("DELETE FROM instrument_parcels")  # no lien names the parcel
    cat.execute("UPDATE parcels SET situs_address_id = NULL")
    cat.execute("INSERT INTO addresses (address_id, line1, city, state, zip5) VALUES "
                "('a-o-two', '123 MAIN ST', NULL, 'OH', ?), "
                "('a-o-far', '123 MAIN ST', NULL, 'OH', '99999')", [zip5])  # fmt: skip
    cat.execute("UPDATE names SET address_id = 'a-o-two' WHERE source_id = 'oh.franklin.parcels' "
                "AND party_id = 'o1'")  # fmt: skip
    store_leads(cat)
    assert cat.execute("SELECT grade, grade_rule FROM leads").fetchall() == [("A", "name_address")]
    cat.execute("UPDATE names SET address_id = 'a-o-far' WHERE source_id = 'oh.franklin.parcels' "
                "AND party_id = 'o1'")  # fmt: skip
    store_leads(cat)
    assert cat.execute("SELECT grade FROM leads").fetchall() != [("A",)]  # another ZIP: not A
