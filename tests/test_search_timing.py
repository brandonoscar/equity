"""The lookup timer: same questions each run, answers compared by fingerprint."""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pytest

from equity import search, search_timing
from equity.search_index import connect
from equity.search_timing import KINDS, differing, drop_file_cache, fingerprint, main, pick, run


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "i.duckdb"
    con = connect(path)
    con.execute("INSERT INTO sources VALUES ('oh.t.parcels', 'OH', '1', now(), '{}')")
    # pick() samples by hash: enough rows that some land in each sample
    con.execute("""
        INSERT INTO names SELECT 'oh.t.parcels', 'p' || i, 'TESTOWNER WORD' || i, 'person', NULL,
            name_key('TESTOWNER WORD' || i), '39049', 'a' || i, NULL FROM range(6000) t(i)""")
    con.execute("""
        INSERT INTO addresses SELECT 'a' || i, i || ' TEST ST', 'X', 'OH', '43215',
            i || ' TEST ST' FROM range(6000) t(i)""")
    con.execute("INSERT INTO parcels (source_id, parcel_uid) "
                "SELECT 'oh.t.parcels', '39049-' || i FROM range(6000) t(i)")  # fmt: skip
    con.execute("CREATE TABLE leads (lead_id INTEGER, state VARCHAR, grade VARCHAR, "
                "debtor_name VARCHAR, debtor_refs VARCHAR[], parcel_uids VARCHAR[], "
                "net_equity_known DOUBLE, debt_amount DOUBLE)")  # fmt: skip
    con.execute("INSERT INTO leads VALUES (1, 'OH', 'A', 'TESTOWNER WORD1', "
                "['oh.t.parcels:p1'], ['39049-1'], 1, 1)")  # fmt: skip
    con.close()
    return path


def test_times_and_compares(db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str],
                            monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(search_timing, "drop_file_cache", lambda: False)
    con = connect(db, read_only=True)
    q = pick(con, 2)
    assert q == pick(con, 2) and set(q) == set(KINDS) and q["facts"] == [1]
    empty = {"judgments", "judgment", "business"}  # this index holds none to ask for
    assert {k for k, v in q.items() if not v} == empty and len(q["name"]) == 2
    assert sorted({st for _c, st in q["category"]}, key=str) == [None, "OH"]
    con.close()

    kinds = ["name", "typo", "address", "show", "parcel", "leads"]
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    base = ["--db", str(db), "--kinds", *kinds]
    assert main([*base, "--n", "2", "--out", str(a)]) == 0
    assert main([*base, "--out", str(b), "--against", str(a)]) == 0
    assert "0 answers differ" in capsys.readouterr().out
    was = json.loads(a.read_text())
    assert set(was["kinds"]) == set(kinds) and "unstable" not in str(was["answers"])
    assert set(was["kinds"]["name"]) == {"n", "cold", "warm", "each"}

    con = connect(db)
    con.execute("UPDATE names SET raw_name = 'TESTOWNER CHANGED'")
    con.close()
    assert main([*base, "--out", str(b), "--against", str(a)]) == 1
    assert "DIFFERS show" in capsys.readouterr().out


def test_facts_are_asked_and_an_unstable_answer_is_reported(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity import facts

    seen = iter(range(10))
    monkeypatch.setattr(
        facts, "fact_sheet", lambda _c, lead, as_of: {"lead": lead, "n": next(seen)}
    )
    out = run(db, {"facts": [1]}, drop=lambda: True)
    assert out["cold_cache"] is True and out["answers"] == {"facts": ["unstable"]}
    assert differing(out, out) == [("facts", 1)]


def test_judgments_businesses_and_a_refused_lookup(
    db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from equity import collect, opportunities, search

    con = connect(db)
    con.execute("CREATE TABLE judgments_ranked AS SELECT 'oh.t.parcels:i1' AS judgment_ref, "
                "'OH' AS state, 'judgment_lien' AS debt_kind")  # fmt: skip
    con.execute("INSERT INTO businesses SELECT 'oh.t.parcels' AS source_id, 'b' || i AS sos_id, "
                "NULL, NULL, NULL, NULL, NULL FROM range(6000) t(i)")  # fmt: skip
    q = pick(con, 1)
    con.close()
    assert q["judgments"] == [["OH", None], [None, "judgment_lien"]]
    assert q["judgment"] == ["oh.t.parcels:i1"] and ":business:b" in q["business"][0]

    def full(*_a: object, **_k: object) -> None:
        raise duckdb.OutOfMemoryException("no room")

    for mod, name in ((search, "judgments"), (collect, "judgment_sheet"),
                      (search, "show_business")):  # fmt: skip
        monkeypatch.setattr(mod, name, lambda *a, **_k: a[1])
    monkeypatch.setattr(opportunities, "category_rows", full)
    asked = {k: q[k][:1] for k in ("judgments", "judgment", "business", "category")}
    out = run(db, asked, drop=lambda: True)
    assert out["answers"]["judgment"] == [fingerprint("oh.t.parcels:i1")]
    assert out["answers"]["category"] == ["error: OutOfMemoryException"]
    assert differing(out, out) == [("category", q["category"][0])]  # an error matches nothing


def test_fingerprint_ignores_order_of_sets_and_the_cache_drop_can_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fingerprint({"a": {"x", "y"}}) == fingerprint({"a": {"y", "x"}})
    assert fingerprint([1, 2]) != fingerprint([2, 1])
    monkeypatch.setattr(search_timing, "DROP_CACHES", tmp_path / "no" / "drop")
    assert drop_file_cache() is False
    monkeypatch.setattr(search_timing, "DROP_CACHES", tmp_path / "drop")
    assert drop_file_cache() is True


def test_a_capped_search_gives_the_same_names_every_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    con = connect(tmp_path / "c.duckdb")
    con.execute("""
        INSERT INTO names SELECT 'oh.t.parcels', 'p' || i, n, 'person', NULL, name_key(n), '39049',
            NULL, NULL FROM (SELECT i, 'TESTOWNER ' || chr(65 + i // 25) || chr(65 + i % 25)
                || 'XQ' AS n FROM (SELECT i::INTEGER AS i FROM range(300) r(i)))""")
    con.execute("""
        CREATE OR REPLACE TABLE name_words AS SELECT DISTINCT unnest(string_split(name_key, ' '))
            AS word, name_key, source_id FROM names""")
    monkeypatch.setattr(search, "_CAPPED", search._CAPPED.replace(str(search.MAX_CANDIDATES), "20"))
    want = search.candidate_keys(con, "TESTOWNER ZZTOP")
    con.execute("CREATE OR REPLACE TABLE name_words AS SELECT * FROM name_words ORDER BY random()")
    assert search.candidate_keys(con, "TESTOWNER ZZTOP") == want
    assert len(want) == 21  # the cut, and the name searched for
