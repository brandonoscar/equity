"""Reading many owner names at once: the answers do not depend on how many cores share the work.

Names are invented. Speed itself is not tested here (a busy machine would fail it for nothing);
what is held is that remembering and sharing change nothing that comes out."""

from __future__ import annotations

import duckdb
import pytest

from equity.matching import names, orgs
from equity.matching.names import debtor_name_variants, variant_rows, variant_rows_all
from equity.matching.resolve import name_variant_table

SHAPES = (
    "TESTOWNER{n} JOHN A & JANE B",
    "JOHN A TESTOWNER{n} REVOCABLE TRUST",
    "ESTATE OF MARY TESTOWNER{n}",
    'TESTOWNER{n} "JACK" JOHN DBA TESTOWNER{n} PLUMBING LLC',
    "TESTOWNER{n} PROPERTIES LLC",
    "TESTOWNER{n} JOHN",
    "TESTOWNER{n}, JOHN & MARY ET UX",
    "TESTOWNER{n} JOHN AIF FOR TESTOWNER{n} RUTH",
)


def letters(n: int) -> str:
    return "".join(chr(65 + int(d)) for d in str(n))


RAWS = [s.format(n=letters(n)) for n in range(60) for s in SHAPES]


def forget() -> None:
    for f in (names._clean, names._undouble, names._role_spans, names.is_company,
              orgs.classify, orgs.company_form):  # fmt: skip
        f.cache_clear()


def test_rows_say_what_each_name_is() -> None:
    rows = variant_rows(["TESTOWNER JOHN DBA QUARRY PLUMBING LLC", "TESTOWNER JOHN"])
    assert rows == [
        ("TESTOWNER JOHN DBA QUARRY PLUMBING LLC", "TESTOWNER JOHN", "alias", "person", ""),
        ("TESTOWNER JOHN DBA QUARRY PLUMBING LLC", "QUARRY PLUMBING LLC", "alias", "org",
         "QUARRY PLUMBING"),
    ]  # fmt: skip


def test_a_name_reads_the_same_first_or_after_many_others() -> None:
    alone = []
    for raw in RAWS:
        forget()
        alone.append(debtor_name_variants(raw))
    assert [debtor_name_variants(raw) for raw in RAWS] == alone
    assert [debtor_name_variants(raw) for raw in reversed(RAWS)] == alone[::-1]
    assert sum(map(bool, alone)) > len(RAWS) / 2


def test_sharing_gives_the_same_rows_in_the_same_order(monkeypatch: pytest.MonkeyPatch) -> None:
    alone = variant_rows(RAWS)
    monkeypatch.setattr(names, "SHARE_FROM", 1)
    monkeypatch.setattr(names, "SHARE", 37)  # pieces that cut across the shapes
    assert list(variant_rows_all(RAWS, workers=3)) == alone
    assert list(variant_rows_all(RAWS, workers=1)) == alone


def test_a_short_list_starts_no_other_process(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("started a process for a short list")

    monkeypatch.setattr(names, "ProcessPoolExecutor", refuse)
    assert list(variant_rows_all(RAWS, workers=4)) == variant_rows(RAWS)
    assert list(variant_rows_all([], workers=4)) == []


def test_a_failure_in_a_shared_piece_is_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(names, "SHARE_FROM", 1)
    with pytest.raises(AttributeError):
        list(variant_rows_all([*RAWS, 7], workers=2))  # type: ignore[list-item]


def test_the_matcher_table_is_the_same_shared_or_not(monkeypatch: pytest.MonkeyPatch) -> None:
    con = duckdb.connect()
    con.execute("CREATE TABLE raws (raw VARCHAR)")
    con.executemany("INSERT INTO raws VALUES (?)", [(r,) for r in RAWS])
    name_variant_table(con, "alone", "SELECT raw FROM raws")
    monkeypatch.setattr(names, "SHARE_FROM", 1)
    monkeypatch.setattr(names, "SHARE", 50)
    monkeypatch.setattr("os.cpu_count", lambda: 3)
    name_variant_table(con, "shared", "SELECT raw FROM raws")
    a, b = (con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in ("alone", "shared"))
    assert a and a == b
    assert any('"JACK"' in r[0] for r in a)  # a quote inside a name survives the trip
