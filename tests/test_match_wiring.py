"""County judgment indexes in the weekly match (src/equity/match_wiring.py): every index no run
reads has a written verdict, the run files say what the verdicts say, and the sample checks
catch the stored data that would make a wrong debtor."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from equity import match_wiring as w
from equity.matching.resolve import STATES

VERDICTS = w.load_verdicts()


def test_every_unread_index_has_a_verdict() -> None:
    missing = w.unwired(STATES, VERDICTS)
    assert not missing, (
        "county judgment indexes no run reads and config/match_sources/judgment_indexes.yaml "
        f"does not name: {missing}. Run `python -m equity.match_wiring measure --only ...` "
        "or add a hold with the reason."
    )


def test_every_verdict_says_what_it_does() -> None:
    for source, v in VERDICTS.items():
        kinds = [k for k in ("run", "out", "hold") if v.get(k)]
        assert len(kinds) == 1, f"{source}: needs exactly one of run, out, hold ({kinds})"
        if v.get("run"):
            assert v["run"] in STATES, f"{source}: {v['run']} is not a run"
            assert v.get("types"), f"{source}: a wired index names its debt types"
            assert set(v["types"]) <= set(w.DEBT_TYPES), f"{source}: {v['types']}"
            assert w.debtor_side_problem(v["sample"]) is None, source
        else:
            assert str(v.get("out") or v.get("hold")).strip(), f"{source}: empty reason"


def test_every_verdict_names_an_index() -> None:
    stray = sorted(set(VERDICTS) - w.index_sources())
    assert not stray, f"verdicts for sources that are not judgment indexes: {stray}"


def test_a_wired_index_reads_an_owner_list_of_its_county() -> None:
    for source, v in VERDICTS.items():
        if v.get("run"):
            assert w.choose_run(source, STATES) == v["run"], source


def test_run_files_match_the_verdicts() -> None:
    stale = [p.name for p, text in w.planned_files(VERDICTS).items()
             if (p.read_text() if p.exists() else None) != text]  # fmt: skip
    assert not stale, f"run `python -m equity.match_wiring write`: {stale}"


def test_wired_indexes_have_a_debt_kind() -> None:
    kinds = w.debt_kinds()
    assert [s for s, v in VERDICTS.items() if v.get("run") and s not in kinds] == []


def test_no_index_is_read_twice() -> None:
    by_hand = w.read_by_hand(STATES, VERDICTS)
    assert sorted(s for s, v in VERDICTS.items() if v.get("run") and s in by_hand) == []


# --- choose_run -------------------------------------------------------------------------------

STATES_FIXTURE: dict[str, dict[str, Any]] = {
    "ZZ": {"owners": ["zz.statewide.parcels", "zz.alpha.parcels", "zz.beta.parcels"]},
    "ZZ-ALPHA": {"owners": ["zz.alpha.parcels"]},
    "ZZ-CITYLIST": {"owners": ["zz.statewide.parcels"]},
    "YY-ONE": {"owners": ["yy.statewide.parcels", "yy.one.parcels"]},
    "YY-TWO": {"owners": ["yy.statewide.parcels"]},
}


@pytest.mark.parametrize(("source", "run"), [
    ("zz.alpha.recorder_index", "ZZ"),  # the state's own run before a smaller county run
    ("zz.gamma.recorder_index", "ZZ"),  # statewide: the state's run, not the city list's
    ("yy.one.recorder_index", "YY-ONE"),  # the county's owners
    ("yy.three.recorder_index", "YY-TWO"),  # statewide, no state-named run: fewest owner lists
    ("xx.any.recorder_index", None),  # no owner list at all
])  # fmt: skip
def test_choose_run(source: str, run: str | None) -> None:
    assert w.choose_run(source, STATES_FIXTURE) == run


# --- the sample checks ------------------------------------------------------------------------


def sample(rows: Iterable[tuple[str, str, list[tuple[str, str, str]]]]) -> dict[str, Any]:
    """rows: (instrument_uid, doc_type, [(role, name, party_kind)])."""
    con = duckdb.connect()
    con.execute("CREATE TABLE i (instrument_uid VARCHAR, doc_type VARCHAR)")
    con.execute("CREATE TABLE x (instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR)")
    con.execute("CREATE TABLE p (party_id VARCHAR, raw_name VARCHAR, party_kind VARCHAR)")
    for uid, doc_type, parties in rows:
        con.execute("INSERT INTO i VALUES (?, ?)", [uid, doc_type])
        for n, (role, name, kind) in enumerate(parties):
            pid = f"{uid}-{n}"
            con.execute("INSERT INTO x VALUES (?, ?, ?)", [uid, pid, role])
            con.execute("INSERT INTO p VALUES (?, ?, ?)", [pid, name, kind])
    return w.sample_facts(con)


def judgment(
    n: int,
    debtor: str = "TESTOWNER ALPHA",
    kind: str = "person",
    creditor: str = "TESTCREDITOR BANK",
    doc_type: str = "JUDGMENT_LIEN",
    extra: list[tuple[str, str, str]] | None = None,
) -> tuple[str, str, list[Any]]:
    return (
        f"j{n}",
        doc_type,
        [("debtor", f"{debtor} {n}", kind), ("creditor", creditor, "org"), *(extra or [])],
    )


def test_a_clean_index_passes() -> None:
    facts = sample(
        [judgment(n) for n in range(20)] + [("d1", "DEED", [("grantor", "STATE OF ZZ", "org")])]
    )
    assert facts["debts"] == 20
    assert facts["debt_types"] == {"JUDGMENT_LIEN": 20}
    assert w.debtor_side_problem(facts) is None


def test_deeds_and_releases_are_not_counted() -> None:
    facts = sample(
        [
            ("r1", "RELEASE", [("debtor", "TESTOWNER A", "person")]),
            ("d1", "DEED_OF_TRUST", [("debtor", "TESTOWNER B", "person")]),
        ]
    )
    assert facts["debt_types"] == {}
    assert w.debtor_side_problem(facts) == "no debt records in the sample"


def test_debt_records_with_no_debtor_fail() -> None:
    rows = [
        (f"j{n}", "TAX_LIEN_FEDERAL", [("other", f"TESTOWNER {n}", "person")]) for n in range(10)
    ]
    assert "name a debtor" in str(w.debtor_side_problem(sample(rows)))


def test_names_stored_twice_fail() -> None:
    rows = [judgment(n, debtor="ACME TEST LLC ACME TEST LLC", kind="org") for n in range(10)]
    facts = sample(
        [(u, t, [("debtor", "ACME TEST LLC ACME TEST LLC", "org"), *p[1:]]) for u, t, p in rows]
    )
    assert "stored twice" in str(w.debtor_side_problem(facts))


def test_the_creditor_stored_as_the_debtor_fails() -> None:
    rows = [
        (
            f"j{n}",
            "TAX_LIEN_STATE",
            [
                ("debtor", "STATE OF ZZ DEPARTMENT OF REVENUE", "org"),
                ("creditor", f"TESTOWNER {n}", "person"),
            ],
        )
        for n in range(12)
    ]
    assert "government" in str(w.debtor_side_problem(sample(rows)))


def test_every_defendant_listed_fails() -> None:
    extra = [("debtor", "TESTOWNER BETA", "person"), ("debtor", "TESTOWNER GAMMA", "person")]
    rows = [judgment(n, extra=extra) for n in range(10)]
    assert "three or more" in str(w.debtor_side_problem(sample(rows)))


def test_companies_that_share_a_record_with_a_person_fail() -> None:
    extra = [("debtor", "TESTOWNER PERSON", "person")]
    rows = [judgment(n, debtor="TESTEMPLOYER INC", kind="org", extra=extra) for n in range(8)]
    assert "also name a person" in str(w.debtor_side_problem(sample(rows)))


# --- render -----------------------------------------------------------------------------------


def test_render_keeps_hand_written_entries() -> None:
    text = "# hand\nsources:\n  zz.a.delinquent_taxes: all\n"
    out = w.render(text, "ZZ", {"zz.b.recorder_index": ["JUDGMENT_LIEN"]})
    assert out is not None
    data = yaml.safe_load(out)["sources"]
    assert data == {"zz.a.delinquent_taxes": "all", "zz.b.recorder_index": ["JUDGMENT_LIEN"]}
    again = w.render(out, "ZZ", {"zz.c.recorder_index": ["TAX_LIEN_STATE"]})
    assert again is not None
    assert "zz.b.recorder_index" not in again
    assert w.render(again, "ZZ", {}) == text
    new = w.render(None, "ZZ", {"zz.b.recorder_index": ["JUDGMENT_LIEN"]})
    assert w.render(new, "ZZ", {}) is None


# --- the load state ---------------------------------------------------------------------------


class FakeStore:
    """Stored files as {key: text}."""

    def __init__(self, files: dict[str, str]) -> None:
        self.files = files

    def list_dir(self, prefix: str) -> tuple[dict[str, int], list[str]]:
        under = [k[len(prefix) :] for k in self.files if k.startswith(prefix)]
        dirs = sorted({k.split("/")[0] for k in under if "/" in k})
        return {k: 1 for k in under if "/" not in k}, dirs

    def download(self, key: str) -> bytes:
        return self.files[key].encode()


def _stored(
    parts: int, beside: int = 0, finished: bool = False, old_counts: bool = False
) -> FakeStore:
    """An index planned in four parts: `parts` markers named by the state file, `beside` stored
    beside it by a push that was stopped before the state."""
    plan = json.dumps([{"day": str(n)} for n in range(4)])
    marker = json.dumps({"counts": {"instrument": 1}})
    state = {"_plan.json": plan, **{f"_parts/{n:05d}.json": marker for n in range(parts)}}
    if finished:
        state["_counts.json"] = "{}"
    files = {"zz.a.recorder_index/_state.json": json.dumps(state)}
    for n in range(parts + beside):
        files[f"zz.a.recorder_index/_parts/{n:05d}.json"] = marker
        files[f"zz.a.recorder_index/instrument/{n:05d}.parquet"] = "x"
    if finished or old_counts:
        files["zz.a.recorder_index/_counts.json"] = "{}"
    return FakeStore(files)


@pytest.mark.parametrize(("store", "ok", "says"), [
    (_stored(2), False, "load unfinished (2 of 4 parts stored)"),
    # Markers a stopped push left beside the state count too.
    (_stored(2, beside=1), False, "load unfinished (3 of 4 parts stored)"),
    # Every part, but no _counts.json: the matcher itself calls that source missing.
    (_stored(2, beside=2), False, "load unfinished (4 of 4 parts stored)"),
    (_stored(3, finished=True), True, "finished"),
    # A build opened again leaves the last one's _counts.json lying beside the new state.
    (_stored(2, old_counts=True), False, "load unfinished (2 of 4 parts stored)"),
    (FakeStore({}), False, "not stored"),
    (FakeStore({"zz.a.recorder_index/instrument_year/00000.parquet": "x"}), False,
     "dated by year only (instrument_year), which the match does not read"),
])  # fmt: skip
def test_load_state(store: FakeStore, ok: bool, says: str) -> None:
    assert w._load_state(store, "zz.a.recorder_index") == (ok, says)


# --- the lists that wait to be registered -----------------------------------------------------


def test_waiting_lists_are_read_by_no_run_and_name_a_run() -> None:
    kinds = w.debt_kinds()
    runs = yaml.safe_load(w.WAITING.read_text())["runs"] or {}
    for run, sources in runs.items():
        assert run in STATES
        read = w._run_sources(STATES[run])
        for source, types in sources.items():
            assert types == ["TAX_LIEN_STATE"], source
            # Once registered, `python -m equity.match_wiring promote` moves it; until then a
            # run must not name it (it would read as empty).
            assert source in kinds or source not in read, source


def test_a_list_that_names_no_debtor_is_read_by_a_run_that_matches_by_parcel() -> None:
    """Read by any other run, it could match nothing."""
    for path in sorted((w.WAITING.parent / "debtors").glob("*.yaml")):
        silent = re.findall(r"^  ([a-z0-9_.]+):.*# .*named 0\b", path.read_text(), re.MULTILINE)
        assert not silent or STATES[path.stem].get("parcel_on_lien"), (path.stem, silent)


def test_promote_moves_the_registered_lists(tmp_path: Path) -> None:
    waiting = tmp_path / "waiting.yaml"
    waiting.write_text(
        "# head\nruns:\n  ZZ:\n    zz.a.tax_sale: [TAX_LIEN_STATE]  # 3 debts\n"
        "    zz.b.tax_sale: [TAX_LIEN_STATE]  # 4 debts\n"
        "    zz.c.tax_sale: [TAX_LIEN_STATE]  # 6 debts\n"
        "  YY:\n    yy.a.tax_sale: [TAX_LIEN_STATE]  # 5 debts\n"
    )
    folder = tmp_path / "debtors"
    folder.mkdir()
    (folder / "ZZ.yaml").write_text(
        "sources:\n  zz.old.tax_sale: all\n"
        + w.BEGIN + "\n  zz.b.recorder_index: [JUDGMENT_LIEN]\n" + w.END + "\n"
    )  # fmt: skip
    kinds = {"zz.a.tax_sale": "tax_lien", "zz.c.tax_sale": "tax_lien", "yy.a.tax_sale": "tax_lien"}
    read = {"ZZ": ["zz.c.tax_sale"]}  # the run's own code names this one by now
    assert w.promote(waiting, folder, kinds, read) == (
        ["zz.a.tax_sale", "zz.c.tax_sale", "yy.a.tax_sale"], ["zz.b.tax_sale"])  # fmt: skip
    text = (folder / "ZZ.yaml").read_text()
    assert yaml.safe_load(text)["sources"] == {
        "zz.old.tax_sale": "all",
        "zz.a.tax_sale": ["TAX_LIEN_STATE"],
        "zz.b.recorder_index": ["JUDGMENT_LIEN"],
    }
    assert text.index("zz.a.tax_sale") < text.index(w.BEGIN)  # `write` replaces what is after it
    assert yaml.safe_load((folder / "YY.yaml").read_text())["sources"] == {
        "yy.a.tax_sale": ["TAX_LIEN_STATE"]
    }
    assert yaml.safe_load(waiting.read_text()) == {
        "runs": {"ZZ": {"zz.b.tax_sale": ["TAX_LIEN_STATE"]}}
    }
    assert w.promote(waiting, folder, kinds, read) == ([], ["zz.b.tax_sale"])
