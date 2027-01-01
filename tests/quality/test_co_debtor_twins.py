"""Who a CountySuite line is against decides whether its satisfied twin is a co-debtor's.

CountySuite lists a writ's garnishee (a bank) as a line of the judgment, with the debtor's case,
entry date, amount and creditor, and often lists the same debtor twice. A line is a co-debtor's
twin only when the two lines name no debtor in common and neither names a garnishee; a line
sharing its debtor with the satisfied one reads "same debtor's other line satisfied", never
paid; a garnishee's line reads as it did before the twin rule.

Made-up rows only (a closed-case CountySuite court), every case closed, creditor 'cr':
  cg: g1 satisfied (TESTOWNER ALPHA), g2 silent, 'TESTBANK - Garnishee'
  ch: h1 silent (TESTOWNER BETA), h2 satisfied, the garnishee's (garnishment dissolved)
  ct: t1 satisfied (TESTOWNER IOTA), t2 silent, a garnishee name cut at 50 characters
      ('... - Garnish')
  cr: r1 satisfied (TESTOWNER KAPPA), r2 silent, role 'garnishee' (no garnishee name)
  cs: s1 satisfied, s2 silent, both party pC (TESTOWNER GAMMA): the same debtor listed twice
  cn: n1 satisfied, n2 silent, two party ids with one name (TESTOWNER ZETA M / ZETA, TESTOWNER M)
  cu: u1's satisfaction superseded (withdrawn from the source), u2 silent (TESTOWNER EPSILON)
  ck: k1 satisfied (TESTOWNER THETA), k2 silent (TESTOWNER LAMBDA): a real co-debtor
  cz: z1 satisfied, z2 silent, neither has a debtor stored: not known who they are against,
      so z2 reads "a line of this judgment satisfied, whose not stored", not co-debtor
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pytest

from equity import debt_status
from equity.matching import claim_events
from equity.quality import endings

AS_OF = dt.date(2026, 12, 30)
SRC = "xx.test.civil_judgments"
GARN = "TESTBANK - Garnishee"
TRUNCATED = "TESTBANK OF THE TEST STREET SAVINGS ASSN - Garnish"
# uid, case, entered_on, principal, event, obligor party (None: no obligor row), obligor role,
# party name, the event superseded
LINES = [
    ("g1", "cg", "2019-03-01", 1262.25, "satisfied", "pA", "principal", "TESTOWNER ALPHA", False),
    ("g2", "cg", "2019-03-01", 1262.25, None, "pBank", "principal", GARN, False),
    ("h1", "ch", "2019-04-01", 1336.07, None, "pB", "principal", "TESTOWNER BETA", False),
    ("h2", "ch", "2019-04-01", 1336.07, "satisfied", "pBank", "principal", GARN, False),
    ("t1", "ct", "2019-04-15", 582.08, "satisfied", "pI", "principal", "TESTOWNER IOTA", False),
    ("t2", "ct", "2019-04-15", 582.08, None, "pCut", "principal", TRUNCATED, False),
    ("r1", "cr", "2019-04-20", 640.00, "satisfied", "pK", "principal", "TESTOWNER KAPPA", False),
    ("r2", "cr", "2019-04-20", 640.00, None, "pEmp", "garnishee", "TESTEMPLOYER INC", False),
    ("s1", "cs", "2019-05-01", 303.28, "satisfied", "pC", "principal", "TESTOWNER GAMMA", False),
    ("s2", "cs", "2019-05-01", 303.28, None, "pC", "principal", "TESTOWNER GAMMA", False),
    ("n1", "cn", "2019-05-15", 298.84, "satisfied", "pZ1", "principal", "TESTOWNER ZETA M", False),
    ("n2", "cn", "2019-05-15", 298.84, None, "pZ2", "principal", "ZETA, TESTOWNER M", False),
    ("u1", "cu", "2019-06-01", 500.00, "satisfied", "pD", "principal", "TESTOWNER DELTA", True),
    ("u2", "cu", "2019-06-01", 500.00, None, "pE", "principal", "TESTOWNER EPSILON", False),
    ("k1", "ck", "2019-07-01", 278.10, "satisfied", "pT", "principal", "TESTOWNER THETA", False),
    ("k2", "ck", "2019-07-01", 278.10, None, "pL", "principal", "TESTOWNER LAMBDA", False),
    ("z1", "cz", "2019-08-01", 410.00, "satisfied", None, None, None, False),
    ("z2", "cz", "2019-08-01", 410.00, None, None, None, None, False),
]


def _lake(lake: Path) -> None:
    tables = ("judgment", "judgment_event", "court_case", "claim_holder", "judgment_obligor",
              "party")  # fmt: skip
    for t in tables:
        (lake / SRC / t).mkdir(parents=True, exist_ok=True)
    out = {t: (lake / SRC / t / "p.parquet").as_posix() for t in tables}
    con = duckdb.connect()
    con.execute("CREATE TABLE x (uid VARCHAR, c VARCHAR, d DATE, p DECIMAL(14,2), ev VARCHAR, "
                "pid VARCHAR, role VARCHAR, nm VARCHAR, sup BOOLEAN)")  # fmt: skip
    con.executemany("INSERT INTO x VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", LINES)
    con.execute(f"""COPY (SELECT 'r-' || uid AS row_id, uid AS judgment_uid, c AS case_uid,
        d AS entered_on, p AS principal, 'money' AS judgment_type, '{SRC}' AS source_id,
        NULL::TIMESTAMP AS superseded_at FROM x) TO '{out["judgment"]}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT 'e-' || uid AS row_id, uid AS judgment_uid, ev AS event,
        DATE '2019-09-01' AS event_date, NULL::DECIMAL(14,2) AS amount, '{SRC}' AS source_id,
        CASE WHEN sup THEN TIMESTAMP '2020-01-01' END AS superseded_at
        FROM x WHERE ev IS NOT NULL) TO '{out["judgment_event"]}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT DISTINCT 'c-' || c AS row_id, c AS case_uid,
        '{SRC}' AS source_id, 'closed' AS status, NULL::TIMESTAMP AS superseded_at FROM x)
        TO '{out["court_case"]}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT 'h-' || uid AS row_id, uid AS claim_uid, 'cr' AS holder_party_id,
        '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM x)
        TO '{out["claim_holder"]}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT 'o-' || uid AS row_id, uid AS judgment_uid, pid AS party_id,
        role, '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM x
        WHERE pid IS NOT NULL) TO '{out["judgment_obligor"]}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT DISTINCT 'p-' || pid AS row_id, pid AS party_id,
        nm AS raw_name, '{SRC}' AS source_id, NULL::TIMESTAMP AS superseded_at FROM x
        WHERE pid IS NOT NULL) TO '{out["party"]}' (FORMAT PARQUET)""")
    con.close()


@pytest.fixture
def lake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(claim_events, "closed_case_sources", lambda: frozenset({SRC}))
    _lake(tmp_path / "lake")
    return tmp_path / "lake"


@pytest.fixture
def said(lake: Path) -> dict[str, set[str]]:
    con = duckdb.connect()
    claim_events.build(con, lake, [SRC])
    got: dict[str, set[str]] = {}
    for uid, reason in con.execute(
        "SELECT uid, reason FROM claim_event_statement "
        "WHERE reason IN ('co_debtor_satisfied', 'same_debtor_satisfied', "
        "'twin_satisfied_debtor_unknown')"
    ).fetchall():  # fmt: skip
        got.setdefault(uid, set()).add(reason)
    return got


def test_a_garnishee_line_is_not_a_co_debtor_line(said: dict[str, set[str]]) -> None:
    assert "g2" not in said
    assert "t2" not in said  # the name cut at 50 characters: '- Garnish'
    assert "r2" not in said  # the role says garnishee


def test_a_garnishees_satisfied_line_does_not_speak_for_the_debtor(
    said: dict[str, set[str]],
) -> None:
    assert "h1" not in said


def test_the_same_debtor_listed_twice_has_no_co_debtor(said: dict[str, set[str]]) -> None:
    assert said["s2"] == {"same_debtor_satisfied"}
    # two party ids, one name (words in another order): still the same debtor
    assert said["n2"] == {"same_debtor_satisfied"}


def test_a_superseded_satisfaction_ties_nothing(said: dict[str, set[str]]) -> None:
    assert "u2" not in said


def test_lines_with_no_debtor_stored_are_not_co_debtors(said: dict[str, set[str]]) -> None:
    assert said["z2"] == {"twin_satisfied_debtor_unknown"}  # who it is against: not known


def test_a_real_co_debtor_is_still_tied(said: dict[str, set[str]]) -> None:
    assert said["k2"] == {"co_debtor_satisfied"}
    assert set(said) == {"k2", "s2", "n2", "z2"}


def test_readings(lake: Path) -> None:
    got = endings.readings(lake, SRC, AS_OF)
    assert got["s2"] == debt_status.SAME_DEBTOR_SATISFIED
    assert got["s2"] == "same debtor's other line satisfied, this one not stated"
    assert got["n2"] == debt_status.SAME_DEBTOR_SATISFIED
    assert got["k2"] == debt_status.CO_DEBTOR_SATISFIED
    # as before the twin rule: their cases are closed, nothing on the line itself
    assert got["z2"] == debt_status.TWIN_DEBTOR_UNKNOWN
    for uid in ("g2", "t2", "r2", "h1", "u2"):
        assert got[uid] == debt_status.CASE_CLOSED, uid


def test_the_reading_order() -> None:
    r = debt_status.payment_reading
    both = r("open", True, co_debtor_satisfied=True, same_debtor_satisfied=True)
    assert both == debt_status.SAME_DEBTOR_SATISFIED
    assert r("open", True, same_debtor_satisfied=True, case_closed=True) == (
        debt_status.SAME_DEBTOR_SATISFIED)  # fmt: skip
    assert r("paid", True, same_debtor_satisfied=True) == "paid"
    assert r("open", True, co_debtor_satisfied=True, twin_debtor_unknown=True) == (
        debt_status.CO_DEBTOR_SATISFIED)  # fmt: skip
    assert r("open", True, twin_debtor_unknown=True, case_closed=True) == (
        debt_status.TWIN_DEBTOR_UNKNOWN)  # fmt: skip
    assert r("open", True, unread_disposition=True, same_debtor_satisfied=True) == (
        debt_status.DISPOSITION_NOT_READ)  # fmt: skip
