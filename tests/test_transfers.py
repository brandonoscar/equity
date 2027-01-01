"""Transfers after a debt and nominee LLCs (equity.matching.transfers)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity.matching import transfers
from equity.matching.resolve import run

from .test_resolve import _addr, _write, lake  # noqa: F401 (the lake fixture)


def _deed(uid: str, on: str, price: float | None, parcel: str) -> dict[str, object]:
    return {"instrument_uid": uid, "source_id": "zz.deeds", "doc_type": "DEED",
            "recorded_on": on, "consideration": price, "parcel": parcel}  # fmt: skip


def _add_deeds(lake: Path) -> None:  # noqa: F811 (the fixture lake, passed in)
    """Deeds out on the fixture lake: d1 JOHN A SMITH owes i1 (2025-01-01) and is auto-matched
    to p1; d3 MARY JONES owes i3 in county 36001 (jurisdiction) and matches nothing
    automatically."""
    inst = lake / "zz.debts" / "instrument" / "0.parquet"
    rows = duckdb.connect().execute(f"SELECT * FROM '{inst.as_posix()}'").fetchall()
    cols = [c[0] for c in duckdb.connect().execute(f"DESCRIBE SELECT * FROM '{inst}'").fetchall()]
    debts = [dict(zip(cols, r, strict=True)) for r in rows]
    for d in debts:
        d["recorded_on"] = str(d["recorded_on"])
        d["jurisdiction"] = "36001" if d["instrument_uid"] == "i3" else None
    _write(inst, debts)
    deeds = lake / "zz.deeds"
    rows_d = [_deed("k1", "2025-06-01", 10.0, "p1"),        # after the debt, nominal, to an LLC
              _deed("k0", "2024-06-01", 300000.0, "p1"),    # before the debt: not flagged
              _deed("k3", "2025-03-01", 250000.0, "36001-77"),  # same county, no parcel match
              _deed("k4", "2025-03-01", 1.0, "99999-1")]  # elsewhere: not flagged  # fmt: skip
    _write(deeds / "instrument" / "0.parquet",
           [{k: v for k, v in r.items() if k != "parcel"} for r in rows_d])  # fmt: skip
    _write(
        deeds / "instrument_parcel" / "0.parquet",
        [{"instrument_uid": r["instrument_uid"], "parcel_uid": r["parcel"]} for r in rows_d],
    )
    _write(deeds / "party" / "0.parquet", [
        {"party_id": "g1", "raw_name": "SMITH JOHN A", "party_kind": "person",
         "org_name_norm": None, "address_id": None},
        {"party_id": "g2", "raw_name": "SMITH HOLDINGS LLC", "party_kind": "org",
         "org_name_norm": "SMITH HOLDINGS", "address_id": None},
        {"party_id": "g3", "raw_name": "JONES MARY", "party_kind": "person",
         "org_name_norm": None, "address_id": None},
        {"party_id": "g4", "raw_name": "ROE RICHARD", "party_kind": "person",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    _write(deeds / "instrument_party" / "0.parquet", [
        {"instrument_uid": "k1", "party_id": "g1", "role": "grantor"},
        {"instrument_uid": "k1", "party_id": "g2", "role": "grantee"},
        {"instrument_uid": "k0", "party_id": "g1", "role": "grantor"},
        {"instrument_uid": "k3", "party_id": "g3", "role": "grantor"},
        {"instrument_uid": "k3", "party_id": "g4", "role": "grantee"},
        {"instrument_uid": "k4", "party_id": "g1", "role": "grantor"}])  # fmt: skip


def test_deeds_after_a_debt_are_flagged_with_nominee_companies(
    lake: Path,  # noqa: F811 (the pytest fixture from test_resolve)
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(transfers, "nominal_max", lambda config_dir=None: 100.0)
    _add_deeds(lake)
    reg = lake / "zz.sos"
    _write(
        reg / "business" / "0.parquet",
        [{"sos_id": "B9", "name": "Smith Holdings, LLC", "status": "Active"}],
    )
    _write(reg / "party" / "0.parquet", [
        {"party_id": "h9", "raw_name": "JOHN A SMITH", "party_kind": "person",
         "org_name_norm": None, "address_id": "ha9"}])  # fmt: skip
    _write(reg / "address" / "0.parquet", [_addr("ha9", "1 ELM ST", "10009")])
    _write(
        reg / "business_role" / "0.parquet",
        [{"sos_id": "B9", "party_id": "h9", "role": "manager", "title": "MANAGER"}],
    )
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], registry_sources=["zz.sos"],
                 deed_sources=["zz.deeds"])  # fmt: skip
    got = {r[0]: r[1:] for r in duckdb.connect().execute(
        "SELECT deed_uid, debtor_party_id, parcel_uid, nominal, grantee_org, nominee_llc, "
        f"nominee_sos_id, rule_id, decision FROM '{out.as_posix()}/transfer_flags.parquet'"
    ).fetchall()}  # fmt: skip
    assert got["k1"] == ("d1", "p1", True, True, True, "B9", "on_matched_parcel", "auto")
    assert got["k3"] == ("d3", "36001-77", False, False, False, None, "same_county", "review")
    assert "k0" not in got and "k4" not in got
    # every run writes its claims' assignments of record (none loaded here)
    n = duckdb.connect().execute(
        f"SELECT count(*) FROM '{out.as_posix()}/claim_assignment.parquet'").fetchone()  # fmt: skip
    assert n == (0,)
    t = result["transfers"]
    assert isinstance(t, dict)
    assert (t["deeds"], t["nominee_llc"], t["debtors_with_transfers_auto"]) == (4, 1, 1)


def test_the_nominal_flag_stays_unknown_while_the_threshold_is_unset(tmp_path: Path) -> None:
    (tmp_path / "rules.yaml").write_text("transfer_flags:\n  nominal_consideration_max: null\n")
    assert transfers.nominal_max(tmp_path) is None
    (tmp_path / "rules.yaml").write_text("transfer_flags:\n  nominal_consideration_max: 100\n")
    assert transfers.nominal_max(tmp_path) == 100.0
    assert transfers.nominal_max() == 100.0  # the repo's rules.yaml: Brandon set it 2026-11-28


def test_a_deed_out_shortly_before_the_debtors_petition_is_badged(
    lake: Path,  # noqa: F811 (the pytest fixture from test_resolve)
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(transfers, "nominal_max", lambda config_dir=None: 100.0)
    _add_deeds(lake)
    # JOHN A SMITH files two petitions: one before his deed k1 (2025-06-01), which does not
    # count, and one 92 days after it. MARY JONES files none.
    bk = lake / "us.zzb.rss"
    _write(bk / "court_case" / "0.parquet", [
        {"case_uid": "zzb:1", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 7", "filed_on": "2025-09-01"},
        {"case_uid": "zzb:0", "court_id": "zzb", "case_type": "bk",
         "nature_of_suit": "chapter 13", "filed_on": "2025-02-01"}])  # fmt: skip
    _write(bk / "party" / "0.parquet", [
        {"party_id": "b1", "raw_name": "Smith John A", "party_kind": "person",
         "org_name_norm": None}])  # fmt: skip
    _write(bk / "case_party" / "0.parquet", [
        {"case_uid": "zzb:1", "party_id": "b1", "role": "debtor"},
        {"case_uid": "zzb:0", "party_id": "b1", "role": "debtor"}])  # fmt: skip

    def flags(lookback: int | None) -> dict[str, tuple[object, ...]]:
        monkeypatch.setattr(transfers, "petition_lookback_days",
                            lambda config_dir=None: lookback)  # fmt: skip
        out = tmp_path / f"out{lookback}"
        run(lake, out, ["zz.debts"], ["zz.parcels"], deed_sources=["zz.deeds"],
            bankruptcy_sources=["us.zzb.rss"])  # fmt: skip
        return {r[0]: r[1:] for r in duckdb.connect().execute(
            "SELECT deed_uid, days_before_petition, petition_case_uid, before_petition "
            f"FROM '{out.as_posix()}/transfer_flags.parquet'").fetchall()}  # fmt: skip

    # 2025-06-01 to 2025-09-01 is 92 days.
    assert flags(730) == {"k1": (92, "zzb:1", True), "k3": (None, None, False)}
    assert flags(90) == {"k1": (92, "zzb:1", False), "k3": (None, None, False)}
    # Unset: the days are still given, the badge is unknown, never a default.
    assert flags(None) == {"k1": (92, "zzb:1", None), "k3": (None, None, None)}


def test_no_bankruptcy_source_leaves_the_petition_badge_unknown(
    lake: Path,  # noqa: F811 (the pytest fixture from test_resolve)
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(transfers, "petition_lookback_days", lambda config_dir=None: 730)
    _add_deeds(lake)
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], deed_sources=["zz.deeds"])
    got = duckdb.connect().execute(
        "SELECT DISTINCT days_before_petition, petition_case_uid, before_petition "
        f"FROM '{out.as_posix()}/transfer_flags.parquet'").fetchall()  # fmt: skip
    assert got == [(None, None, None)]


def test_the_petition_lookback_is_unset_until_the_owner_adds_it(tmp_path: Path) -> None:
    (tmp_path / "rules.yaml").write_text("transfer_flags:\n  nominal_consideration_max: 100\n")
    assert transfers.petition_lookback_days(tmp_path) is None  # absent counts as unset
    (tmp_path / "rules.yaml").write_text("transfer_flags:\n  petition_lookback_days: 730\n")
    assert transfers.petition_lookback_days(tmp_path) == 730


def _rows(table: Path) -> list[dict[str, object]]:
    cur = duckdb.connect().execute(f"SELECT * FROM '{(table / '0.parquet').as_posix()}'")
    cols = [c[0] for c in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


def _sold_before(out: Path) -> dict[str, tuple[object, ...]]:
    return {r[0]: r[1:] for r in duckdb.connect().execute(
        "SELECT deed_uid, debtor_party_id, debt_uid, parcel_uid, days_before_debt, "
        "grantee_same_name, match_rule_id, match_decision "
        f"FROM '{out.as_posix()}/sold_before_debt.parquet'").fetchall()}  # fmt: skip


def test_a_sale_before_the_debt_is_flagged_and_the_match_kept(
    lake: Path,  # noqa: F811 (the pytest fixture from test_resolve)
    tmp_path: Path,
) -> None:
    """JOHN A SMITH sold p1 (deed k0, 2024-06-01) seven months before his debt i1 (2025-01-01),
    yet the owner roll still names him, so the run matches him to p1 automatically. The match
    stays, at its grade; sold_before_debt says the roll predates the sale. His deed k1 after
    the debt is a transfer flag, not this; k4 is on a parcel he is not matched to."""
    _add_deeds(lake)
    out = tmp_path / "out"
    result = run(lake, out, ["zz.debts"], ["zz.parcels"], deed_sources=["zz.deeds"])
    got = _sold_before(out)
    assert list(got) == ["k0"]
    deed, debt, parcel, days, same_name, rule, decision = got["k0"][:7]
    assert (deed, debt, parcel, days, same_name, decision) == ("d1", "i1", "p1", 214, False,
                                                                "auto")  # fmt: skip
    kept = duckdb.connect().execute(
        "SELECT DISTINCT rule_id, decision FROM "
        f"'{out.as_posix()}/matches.parquet' WHERE debtor_party_id = 'd1' AND parcel_uid = 'p1'"
    ).fetchall()  # fmt: skip
    assert (rule, decision) in kept and ("auto" in {d for _, d in kept})
    t = result["transfers"]
    assert isinstance(t, dict)
    assert (t["sold_before_debt"], t["debtors_sold_before_debt_auto"]) == (1, 1)


def test_a_parcel_bought_back_before_the_debt_is_not_flagged(
    lake: Path,  # noqa: F811 (the pytest fixture from test_resolve)
    tmp_path: Path,
) -> None:
    """A later deed names the debtor as grantee of p1 again (2024-09-01): he owns it once more
    when the debt arises, so the earlier sale k0 is no warning."""
    _add_deeds(lake)
    deeds = lake / "zz.deeds"
    rows = [{**r, "recorded_on": str(r["recorded_on"])} for r in _rows(deeds / "instrument")]
    rows.append({"instrument_uid": "k5", "source_id": "zz.deeds", "doc_type": "DEED",
                 "recorded_on": "2024-09-01", "consideration": 280000.0})  # fmt: skip
    _write(deeds / "instrument" / "0.parquet", rows)
    _write(
        deeds / "instrument_parcel" / "0.parquet",
        [*_rows(deeds / "instrument_parcel"), {"instrument_uid": "k5", "parcel_uid": "p1"}],
    )
    parties = _rows(deeds / "instrument_party")
    _write(deeds / "instrument_party" / "0.parquet", [
        *parties, {"instrument_uid": "k5", "party_id": "g4", "role": "grantor"},
        {"instrument_uid": "k5", "party_id": "g1", "role": "grantee"}])  # fmt: skip
    out = tmp_path / "out"
    run(lake, out, ["zz.debts"], ["zz.parcels"], deed_sources=["zz.deeds"])
    assert _sold_before(out) == {}
