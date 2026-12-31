"""Payment-odds table (equity.payoff_history) on made-up judgments."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from equity import payoff_history as ph
from equity.payoff_history import Judgment, odds_table

READ = date(2026, 12, 17)
SRC = "pa.testcounty.civil_judgments"


def _j(
    i: int,
    entered: date,
    *,
    sat: date | None = None,
    vac: date | None = None,
    creditor: str = "individual",
    principal: float | None = 2_000.0,
    sat_undated: bool = False,
    source: str = SRC,
) -> Judgment:
    return Judgment(
        source=source,
        uid=f"{source}:TEST-{i}",
        entered_on=entered,
        read_on=READ,
        kind="money",
        creditor=creditor,
        principal=principal,
        satisfied_on=sat,
        satisfied_undated=sat_undated,
        vacated_on=vac,
    )


# A judgment entered before the dense start, with both endings: it shows the source prints
# them, and is itself never in a share.
PRINTS = _j(9999, date(2010, 1, 1), sat=date(2017, 1, 1), vac=date(2017, 2, 1))


def _row(rows: list[ph.OddsRow], cohort: str = "all", **dims: str) -> ph.OddsRow:
    want = {"kind": "all", "creditor": "all", "band": "all", **dims}
    return next(
        r for r in rows if r.cohort == cohort and all(getattr(r, k) == v for k, v in want.items())
    )


# --- creditor class word list ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "kind", "cls"),
    [
        ("COMMONWEALTH OF PENNSYLVANIA DEPT OF REVENUE", "org", "government"),
        ("TESTVILLE BOROUGH", "unknown", "government"),
        ("TEST AREA SCHOOL DISTRICT", "org", "government"),
        ("Test Township Municipal Authority", "org", "government"),
        ("MIDLAND FUNDING LLC", "org", "consumer_debt_buyer"),
        ("Portfolio Recovery Associates, LLC", "org", "consumer_debt_buyer"),
        ("LVNV Funding, LLC", "unknown", "consumer_debt_buyer"),
        ("CAVALRY SPV I LLC", "org", "consumer_debt_buyer"),
        ("TEST FIRST BANK, N.A.", "org", "bank_or_lender"),
        ("TEST FEDERAL CREDIT UNION", "org", "bank_or_lender"),
        ("TEST MORTGAGE SERVICING LLC", "org", "bank_or_lender"),
        ("CAPITAL ONE BANK (USA) NA", "org", "bank_or_lender"),
        ("USA", "unknown", "government"),
        ("U.S.A.", "unknown", "government"),
        ("PAUCF", "unknown", "government"),
        ("PA DEPT OF REVENUE", "org", "government"),
        ("TEST AREA SEWER AUTHORITY", "org", "government"),
        ("CALVARY SPV I, LLC", "org", "consumer_debt_buyer"),
        ("CAPITAL ONE BANK (USA), N.A.", "org", "bank_or_lender"),
        ("TESTBANK, A TEST COMPANY", "org", "business"),  # one word, not on the list
        ("TEST MOTOR CREDIT COMPANY LLC", "org", "bank_or_lender"),
        ("TEST MUTUAL CASUALTY COMPANY", "org", "insurer"),
        ("TEST STATE INSURANCE COMPANY", "org", "insurer"),
        ("TEST VIEW NURSING LP", "org", "medical"),
        ("TEST GENERAL HOSPITAL", "org", "medical"),
        ("TEST HEALTH SYSTEM", "org", "medical"),
        ("TEST RIDGE APARTMENTS", "org", "landlord_or_housing"),
        ("TEST PLUMBING INC", "unknown", "business"),
        ("TEST SUPPLY CO", "unknown", "business"),
        ("TESTNAME HOLDINGS", "org", "business"),  # no word, but the party is an org
        ("TESTOWNER ALPHA", "person", "individual"),
        ("TESTOWNER BETA B", "unknown", "individual"),
        ("", "unknown", "unknown"),
        (None, None, "unknown"),
    ],
)
def test_creditor_class(name: str | None, kind: str | None, cls: str) -> None:
    assert ph.creditor_class(name, kind) == cls


def test_creditor_words_are_whole_words() -> None:
    # BANK inside a surname, NA inside a word, and BORO inside a word are not matches.
    assert ph.creditor_class("TESTOWNER BANKSON", "person") == "individual"
    assert ph.creditor_class("TESTOWNER NATHAN", "person") == "individual"
    assert ph.creditor_class("TESTOWNER BOROWSKI", "person") == "individual"


@pytest.mark.parametrize(
    ("case_type", "jt", "kind"),
    [
        (
            "JUDGMENT - MUNICIPAL (MUNICIPAL, FEDERAL, COMMONWEALTH OR CERTIFIED COPY)",
            "other",
            "lien_or_certified_copy",
        ),
        ("SCHOOL TAX LIEN", "other", "lien_or_certified_copy"),
        ("Liens: Sewer", "other", "lien_or_certified_copy"),
        ("Judgment: Note", "money", "confession"),
        ("WRIT-SCIRE FACIAS SUR MUNICIPAL LIEN", "money", "lien_or_certified_copy"),
        ("CONFESSION OF JUDGMENT - MONEY ONLY", "money", "confession"),
        ("JUDGMENT - MDJ", "money", "magistrate_transfer"),
        ("APPEAL - MDJ", "money", "magistrate_transfer"),
        ("FOREIGN JUDGMENT", "money", "foreign_judgment"),
        ("CERTIFICATION OF JUDGMENT FROM ANOTHER COUNTY RECEIVED", "money", "foreign_judgment"),
        (
            "TRANSCRIPT OF JUDGMENT FROM DISTRICT JUSTICE OFFICE FILED",
            "money",
            "magistrate_transfer",
        ),
        ("WRIT OF REVIVAL", "money", "revival"),
        (
            "CIVIL: REAL PROPERTY - DIVERSION MORTGAGE FORECLOSURE: RESIDENTIAL",
            "money",
            "real_property",
        ),
        ("CIVIL: CONTRACT - CREDIT CARD DIVERSION PROGRAM", "money", "contract"),
        ("CIVIL: TORT", "money", "tort"),
        ("CIVIL: MISCELLANEOUS", "money", "other_case_type"),
        (None, "money", "no_case_type_money"),
        ("", None, "no_case_type_unknown"),
    ],
)
def test_judgment_kind(case_type: str | None, jt: str | None, kind: str) -> None:
    assert ph.judgment_kind(case_type, jt) == kind


def test_first_class_takes_class_order() -> None:
    assert ph.first_class(["individual", "bank_or_lender"]) == "bank_or_lender"
    assert ph.first_class(["business", "government"]) == "government"
    assert ph.first_class([]) == "unknown"


def test_amount_bands() -> None:
    assert ph.amount_band(None) == "unknown"
    assert ph.amount_band(999.99) == "under_1k"
    assert ph.amount_band(1_000.0) == "1k_5k"
    assert ph.amount_band(24_999.0) == "5k_25k"
    assert ph.amount_band(25_000.0) == "25k_100k"
    assert ph.amount_band(2_500_000.0) == "100k_plus"


def test_dense_start_year() -> None:
    assert ph.dense_start_year(date(2016, 12, 11)) == 2017
    assert ph.dense_start_year(date(2016, 1, 1)) == 2016


def test_real_configs_give_first_day() -> None:
    for county in ("dauphin", "lancaster", "lebanon", "bradford"):
        fd = ph.source_first_day(f"pa.{county}.civil_judgments")
        assert fd is not None
        assert ph.dense_start_year(fd) == fd.year + 1


# --- censoring ------------------------------------------------------------------------------


def test_within_censors_young_judgments() -> None:
    two_years = _j(1, date(2024, 12, 1), sat=date(2025, 6, 1))
    assert ph.within(two_years, 1) == (True, True, False)
    assert ph.within(two_years, 3) is None  # not old enough: entry + 3y is after the read day
    assert ph.within(two_years, 5) is None
    late = _j(2, date(2019, 1, 1), sat=date(2021, 1, 2))
    assert ph.within(late, 1) == (True, False, False)
    assert ph.within(late, 3) == (True, True, False)


def test_two_year_old_judgment_not_in_three_year_share() -> None:
    old = [_j(i, date(2018, 3, 1), sat=date(2018, 9, 1) if i < 15 else None) for i in range(30)]
    young = [_j(100 + i, date(2024, 12, 1), sat=date(2025, 1, 1)) for i in range(30)]
    rows, _ = odds_table(old + young, {SRC: 2017})
    pooled = _row(rows)
    assert pooled.n == 60
    assert pooled.eligible == {1: 60, 3: 30, 5: 30}
    assert pooled.satisfied[1] == "0.750"  # 15 + 30 of 60
    assert pooled.satisfied[3] == "0.500"  # the 30 young judgments are not in it
    y2024 = _row(rows, cohort="2024")
    assert y2024.satisfied[1] == "1.000"
    assert y2024.satisfied[3] == ph.NOT_OLD
    assert y2024.satisfied[5] == ph.NOT_OLD


def test_fixed_cohort_uses_the_same_judgments_for_every_horizon() -> None:
    old = [_j(i, date(2018, 3, 1), sat=date(2022, 1, 1) if i < 10 else None) for i in range(30)]
    young = [_j(100 + i, date(2024, 1, 1), sat=date(2024, 2, 1)) for i in range(30)]
    rows, _ = odds_table(old + young, {SRC: 2017})
    pooled = _row(rows)
    assert (pooled.satisfied[1], pooled.satisfied[5]) == ("0.500", "0.333")  # falls: mix
    fixed = _row(rows, cohort=ph.FIXED)
    assert fixed.n == 30
    assert fixed.eligible == {1: 30, 3: 30, 5: 30}
    assert [fixed.satisfied[h] for h in ph.HORIZONS] == ["0.000", "0.000", "0.333"]


def test_feb_29_entry() -> None:
    j = _j(1, date(2020, 2, 29), sat=date(2021, 2, 28))
    assert ph.within(j, 1) == (True, True, False)


# --- dense-ending start ---------------------------------------------------------------------


def test_entries_before_dense_start_are_not_recorded() -> None:
    early = [_j(i, date(2012, 5, 1), sat=date(2017, 3, 1)) for i in range(40)]
    late = [_j(100 + i, date(2018, 5, 1)) for i in range(40)]
    rows, not_recorded = odds_table(early + late, {SRC: 2017})
    assert not_recorded == {SRC: {2012: 40}}
    assert {r.cohort for r in rows} == {"2018", "all", ph.FIXED}
    pooled = _row(rows)
    assert pooled.n == 40
    assert pooled.satisfied[5] == "0.000"  # the early, all-satisfied judgments are left out


def test_dense_start_per_source() -> None:
    other = "pa.othercounty.civil_judgments"
    js = [_j(i, date(2016, 6, 1)) for i in range(30)]
    js += [_j(100 + i, date(2016, 6, 1), source=other) for i in range(30)]
    rows, nr = odds_table(js, {SRC: 2017, other: 2016})
    assert nr == {SRC: {2016: 30}}
    assert {r.source for r in rows} == {other}


# --- too few, undated, vacated --------------------------------------------------------------


def test_too_few() -> None:
    rows, _ = odds_table([PRINTS, *(_j(i, date(2018, 1, 1)) for i in range(29))], {SRC: 2017})
    r = _row(rows)
    assert r.n == 29
    assert set(r.satisfied.values()) == {ph.TOO_FEW}
    assert set(r.vacated.values()) == {ph.TOO_FEW}


def test_too_few_on_a_horizon_only() -> None:
    old = [_j(i, date(2018, 1, 1)) for i in range(10)]
    young = [_j(100 + i, date(2025, 6, 1)) for i in range(30)]
    r = _row(odds_table([PRINTS, *old, *young], {SRC: 2017})[0])
    assert r.satisfied[1] == "0.000"  # 40 eligible
    assert r.satisfied[3] == ph.TOO_FEW  # 10 eligible


def test_source_that_prints_no_ending_is_not_zero() -> None:
    js = [_j(i, date(2018, 1, 1), sat=date(2018, 6, 1) if i < 10 else None) for i in range(40)]
    r = _row(odds_table(js, {SRC: 2017})[0])
    assert r.satisfied[1] == "0.250"
    assert set(r.vacated.values()) == {ph.NOT_PRINTED}  # no vacated ending anywhere: can't tell
    r = _row(odds_table([*js, PRINTS], {SRC: 2017})[0])
    assert r.vacated[1] == "0.000"


def test_undated_ending_out_of_horizons() -> None:
    js = [_j(i, date(2018, 1, 1), sat=date(2018, 2, 1)) for i in range(30)]
    js.append(_j(99, date(2018, 1, 1), sat_undated=True))
    r = _row(odds_table(js, {SRC: 2017})[0])
    assert r.n == 31
    assert r.undated == 1
    assert r.satisfied_ever == 31
    assert r.eligible[1] == 30
    assert r.satisfied[1] == "1.000"


def test_vacated_kept_separate() -> None:
    js = [_j(i, date(2018, 1, 1), vac=date(2018, 3, 1)) for i in range(10)]
    js += [_j(100 + i, date(2018, 1, 1), sat=date(2020, 6, 1)) for i in range(20)]
    r = _row(odds_table(js, {SRC: 2017})[0])
    assert r.vacated[1] == "0.333"
    assert r.satisfied[1] == "0.000"
    assert r.satisfied[3] == "0.667"
    assert r.vacated_ever == 10


def test_ending_before_entry_counts_within() -> None:
    js = [_j(i, date(2018, 5, 1), sat=date(2018, 4, 1)) for i in range(30)]
    r = _row(odds_table(js, {SRC: 2017})[0])
    assert r.ended_before_entry == 30
    assert r.satisfied[1] == "1.000"


def test_satisfied_on_entry_day_counted() -> None:
    js = [_j(i, date(2018, 5, 1), sat=date(2018, 5, 1) if i < 12 else None) for i in range(30)]
    r = _row(odds_table(js, {SRC: 2017})[0])
    assert r.satisfied_on_entry_day == 12
    assert r.satisfied[1] == "0.400"


def test_split_by_class_and_band() -> None:
    js = [
        _j(i, date(2018, 1, 1), creditor="consumer_debt_buyer", principal=800.0) for i in range(30)
    ]
    js += [
        _j(
            100 + i,
            date(2018, 1, 1),
            creditor="bank_or_lender",
            principal=50_000.0,
            sat=date(2018, 6, 1),
        )
        for i in range(30)
    ]
    rows, _ = odds_table(js, {SRC: 2017})
    assert _row(rows, creditor="consumer_debt_buyer").satisfied[1] == "0.000"
    assert _row(rows, creditor="bank_or_lender").satisfied[1] == "1.000"
    assert _row(rows, band="25k_100k").satisfied[1] == "1.000"
    assert _row(rows, creditor="bank_or_lender", band="25k_100k").n == 30
    assert _row(rows, kind="money", creditor="bank_or_lender", band="25k_100k").n == 30
    assert _row(rows).satisfied[1] == "0.500"
    hit = ph.like(rows, js[-1])
    assert (hit[0].kind, hit[0].creditor, hit[0].band) == ("money", "bank_or_lender", "25k_100k")
    assert (hit[-1].kind, hit[-1].creditor, hit[-1].band) == ("all", "all", "all")


def test_deterministic() -> None:
    js = [
        _j(i, date(2018 + i % 5, 1 + i % 12, 1), sat=date(2024, 1, 1) if i % 3 else None)
        for i in range(200)
    ]
    a = odds_table(js, {SRC: 2017})
    b = odds_table(list(reversed(js)), {SRC: 2017})
    assert a == b


# --- lake reading and the CLI ---------------------------------------------------------------


def _write(path: Path, sql: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    duckdb.execute(f"COPY ({sql}) TO '{path / 'part-0.parquet'}' (FORMAT parquet)")


def _lake(tmp_path: Path) -> Path:
    lake = tmp_path / "lake"
    base = lake / SRC
    ts = datetime(2026, 12, 17, tzinfo=UTC).isoformat()
    rows = []
    for i in range(40):
        entered = "2012-03-01" if i < 5 else "2018-03-01"
        rows.append(
            f"('{SRC}:C{i}:J{i}', '{SRC}:C{i}', DATE '{entered}', {1000 + i}.0, 'money',"
            f" TIMESTAMPTZ '{ts}', NULL::TIMESTAMPTZ)"
        )
    rows.append(
        f"('{SRC}:C0:J0', '{SRC}:C0', DATE '2018-03-01', 1.0, 'money', "
        f"TIMESTAMPTZ '2026-01-01', TIMESTAMPTZ '{ts}')"
    )  # superseded, ignored
    _write(
        base / "judgment",
        "SELECT * FROM (VALUES " + ", ".join(rows) + ") t(judgment_uid, case_uid, entered_on,"
        " principal, judgment_type, retrieved_at, superseded_at)",
    )
    ev = [
        f"('{SRC}:C{i}:J{i}', 'satisfied', DATE '2018-09-01', NULL::TIMESTAMPTZ)"
        for i in range(5, 20)
    ]
    ev.append(f"('{SRC}:C39:J39', 'vacated', NULL::DATE, NULL::TIMESTAMPTZ)")
    _write(
        base / "judgment_event",
        "SELECT * FROM (VALUES " + ", ".join(ev) + ") t(judgment_uid, event, event_date,"
        " superseded_at)",
    )
    _write(
        base / "party",
        "SELECT * FROM (VALUES ('P1', 'MIDLAND FUNDING LLC', 'org'),"
        " ('P2', 'TESTOWNER GAMMA', 'unknown')) t(party_id, raw_name, party_kind)",
    )
    hold = ", ".join(f"('{SRC}:C{i}:J{i}', 'judgment', 'P1', 'original')" for i in range(5, 25))
    _write(
        base / "claim_holder",
        f"SELECT * FROM (VALUES {hold}) t(claim_uid, claim_kind, holder_party_id, via)",
    )
    cases = ", ".join(
        f"('{SRC}:C{i}', 'CIVIL: CONTRACT', TIMESTAMPTZ '{ts}')" for i in range(0, 30)
    )
    _write(
        base / "court_case",
        f"SELECT * FROM (VALUES {cases}) t(case_uid, case_type, retrieved_at)",
    )
    cp = ", ".join(f"('{SRC}:C{i}', 'P2', 'plaintiff')" for i in range(25, 40))
    _write(base / "case_party", f"SELECT * FROM (VALUES {cp}) t(case_uid, party_id, role)")
    return lake


def test_load_source(tmp_path: Path) -> None:
    js = {j.uid: j for j in ph.load_source(_lake(tmp_path), SRC)}
    assert len(js) == 40
    assert js[f"{SRC}:C0:J0"].principal == 1000.0  # the current row, not the superseded one
    assert js[f"{SRC}:C5:J5"].satisfied_on == date(2018, 9, 1)
    assert js[f"{SRC}:C5:J5"].creditor == "consumer_debt_buyer"
    assert js[f"{SRC}:C30:J30"].creditor == "individual"  # from the case's plaintiff
    assert js[f"{SRC}:C1:J1"].creditor == "unknown"
    assert js[f"{SRC}:C39:J39"].vacated_undated
    assert js[f"{SRC}:C0:J0"].read_on == READ
    assert js[f"{SRC}:C5:J5"].kind == "contract"
    assert js[f"{SRC}:C35:J35"].kind == "no_case_type_money"


def test_cli_table_and_like(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    lake, out = _lake(tmp_path), tmp_path / "out"
    args = ["--lake", str(lake), "--out", str(out), "--dense-start", f"{SRC}=2017"]
    assert ph.main(["table", SRC, *args]) == 0
    text = capsys.readouterr().out
    assert "not a prediction" in text and "FCRA" in text
    assert "5 earlier entries not recorded" in text
    doc = (out / "payment_odds.json").read_text()
    assert '"2012": 5' in doc
    assert (out / "payment_odds.csv").read_text().startswith("source,kind,creditor_class")
    assert ph.main(["like", SRC, f"{SRC}:C6:J6", *args]) == 0
    assert "creditor_class=consumer_debt_buyer" in capsys.readouterr().out
    assert ph.main(["like", SRC, f"{SRC}:C1:J1", *args]) == 0
    assert "not recorded" in capsys.readouterr().out
    assert ph.main(["like", SRC, "nope", *args]) == 1
