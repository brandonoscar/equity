"""More edges of the matcher's hidden debt types (resolve.hidden_type_filter), checked against
the index's own rule (restricted_docs.sync), which the filter is meant to mirror. The filter is
called directly on d_inst / d_ref views over small in-memory tables. Names are invented."""

from __future__ import annotations

from typing import Any, cast

import duckdb
import pytest

from equity import restricted_docs
from equity.matching.resolve import hidden_type_filter

FL = "fl.hillsborough.or"
# Two sources of one recorder that name a document by the same instrument_uid
# (ky.fayette.recorder:<number>, equity.adapters.ky.fayette).
KY_INDEX = "ky.fayette.recorder_index"
KY_NOTEBOOK = "ky.fayette.recorder_daily_notebook"

Inst = tuple[str, str | None, str | None, str | None]  # uid, source_id, doc_type, doc_type_raw
Ref = tuple[str | None, str | None, str | None]  # source_id, from_uid, to_uid


def _con(inst: list[Inst], refs: list[Ref]) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("CREATE TABLE instruments (instrument_uid VARCHAR, source_id VARCHAR, "
                "doc_type VARCHAR, doc_type_raw VARCHAR)")  # fmt: skip
    con.execute("CREATE TABLE instrument_refs (source_id VARCHAR, from_uid VARCHAR, "
                "to_uid VARCHAR, ref_type VARCHAR)")  # fmt: skip
    con.executemany("INSERT INTO instruments VALUES (?, ?, ?, ?)", inst)
    if refs:
        con.executemany("INSERT INTO instrument_refs VALUES (?, ?, ?, 'releases')", refs)
    # the matcher's views, with the columns resolve.COLUMNS gives them
    con.execute("CREATE TEMP VIEW d_inst AS FROM instruments")
    cols = "from_uid, to_uid, ref_type, source_id"
    con.execute(f"CREATE TEMP VIEW d_ref AS SELECT {cols} FROM instrument_refs")
    return con


class _Rounds:
    """A connection that fails after too many rounds of the filter's loop instead of hanging."""

    def __init__(self, con: duckdb.DuckDBPyConnection, limit: int = 25) -> None:
        self.con, self.limit, self.rounds = con, limit, 0

    def execute(self, sql: str, *args: Any) -> Any:
        if "INSERT INTO hidden_debt_docs" in sql:
            self.rounds += 1
            if self.rounds > self.limit:
                n = self.con.execute("SELECT count(*) FROM hidden_debt_docs").fetchone()
                pytest.fail(f"loop still adding after {self.limit} rounds ({n} rows)")
        return self.con.execute(sql, *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.con, name)


def _both(inst: list[Inst], refs: list[Ref]) -> tuple[set[tuple[Any, ...]], set[tuple[Any, ...]]]:
    """(what the matcher hides, what the index hides) for the same documents."""
    con = _con(inst, refs)
    frag = hidden_type_filter(cast(duckdb.DuckDBPyConnection, _Rounds(con)))
    matcher = set(con.execute("FROM hidden_debt_docs").fetchall()) if frag else set()
    restricted_docs.sync(con)
    index = set(con.execute("FROM restricted_documents").fetchall())
    return matcher, index


def test_the_loop_ends_when_a_citing_paper_has_no_source_id() -> None:
    """d_inst reads source_id as NULL for a lake file without the column (resolve._view). A
    release with no source_id that cites only a hospital lien is inserted as (NULL, uid); the
    NOT EXISTS guard compares d.source_id = i.source_id, which is never true for NULL, so the
    same row is inserted again every round and the people run never finishes. The index's rule
    (sync) stops after one pass."""
    inst: list[Inst] = [("h1", FL, "STATUTORY_LIEN", "HOSPITAL LIEN"),
                        ("s1", None, "RELEASE", "SATISFACTION")]  # fmt: skip
    con = _con(inst, [(FL, "s1", "h1")])
    hidden_type_filter(cast(duckdb.DuckDBPyConnection, _Rounds(con)))
    rows = con.execute("SELECT count(*) FROM hidden_debt_docs").fetchone()
    assert rows is not None and rows[0] <= 2


def test_a_release_whose_other_source_copy_cites_more_is_still_hidden() -> None:
    """One satisfaction is in both Fayette sources under one instrument_uid. The index's copy
    cites only a hospital lien; the notebook's copy also cites an instrument that is in neither
    source. sync hides the index's copy (its own references cite only the hidden lien); the
    filter pools the references of both copies by from_uid alone, finds an ordinary citation
    and hides neither, so the index copy's debtor comes back in a people run."""
    h, s, q = (f"ky.fayette.recorder:{n}" for n in ("202401020001", "202402030001", "19990101"))
    matcher, index = _both(
        [(h, KY_INDEX, "STATUTORY_LIEN", "HOSPITAL LIEN"),
         (s, KY_INDEX, "RELEASE", "RELEASE"),
         (s, KY_NOTEBOOK, "RELEASE", "RELEASE")],
        [(KY_INDEX, s, h), (KY_NOTEBOOK, s, h), (KY_NOTEBOOK, s, q)],
    )  # fmt: skip
    assert (KY_INDEX, s) in index
    assert (KY_INDEX, s) in matcher


def test_a_release_is_not_hidden_for_a_lien_of_the_same_number_in_another_source() -> None:
    """The filter matches a citation to hidden_debt_docs by instrument_uid alone (d_ref has no
    source_id). A release in Hillsborough of an ordinary mortgage whose uid a Fayette hospital
    lien also has is hidden by the matcher, while sync (same source only) keeps it."""
    matcher, index = _both(
        [("u1", KY_INDEX, "STATUTORY_LIEN", "HOSPITAL LIEN"),
         ("u1", FL, "MORTGAGE", "MORTGAGE"),
         ("r1", FL, "RELEASE", "RELEASE")],
        [(FL, "r1", "u1")],
    )  # fmt: skip
    assert (FL, "r1") not in index
    assert matcher == index


def test_a_notebook_release_of_an_index_lien_is_hidden_the_same_way_in_both() -> None:
    """A release in the daily notebook cites a hospital lien held only by the recorder index
    (a cross-reference from either source resolves to the shared uid). The filter hides the
    release; sync does not, since it looks for the lien in the release's own source. The two
    rules disagree, so the people run and the index show different people (here the gap is
    arguably in sync: the index keeps naming the release's party)."""
    h, s = "ky.fayette.recorder:202401020001", "ky.fayette.recorder:202612300001"
    matcher, index = _both(
        [(h, KY_INDEX, "STATUTORY_LIEN", "HOSPITAL LIEN"),
         (s, KY_NOTEBOOK, "RELEASE", "RELEASE")],
        [(KY_NOTEBOOK, s, h)],
    )  # fmt: skip
    assert matcher == index
