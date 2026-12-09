"""Action-eligibility gate: one golden case per block, and unknowns never pass."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import duckdb
import pytest
import yaml

from equity.config import CONFIG_DIR
from equity.matching import gate
from equity.matching.gate import BLOCKS, Candidate, Rules, check, identifiers
from equity.matching.resolve import EVIDENCE_KIND, RULES
from equity.suppression import Suppression

AS_OF = dt.date(2026, 12, 1)
SEEN = dt.datetime(2026, 11, 20, tzinfo=dt.UTC)
# Every input decided and every check passed: the row is eligible.
RULES_OK = Rules(min_identifiers=2, max_age_days=30, licensing="licensed", judgment_years=10,
                 homestead_blocks_lien=False, exemption_kind="capped",
                 exemption_cap_usd=50_000.0)  # fmt: skip
CLEAN = Candidate(
    rule_ids=("person_name_address",),
    decision="auto",
    debt_kind="court_judgment",
    debt_date=dt.date(2020, 1, 1),
    last_verified_at=SEEN,
    bankruptcy_checked=True,
    equity_est=200_000.0,
    homestead=True,
    death_checked=True,
    suppression_checked=True,
    terminators_covered=True,
)


def _with(**kw: object) -> Candidate:
    return Candidate(**{**CLEAN.__dict__, **kw})


def _rules(**kw: object) -> Rules:
    return Rules(**{**RULES_OK.__dict__, **kw})


def test_clean_row_is_eligible() -> None:
    assert check(CLEAN, RULES_OK, AS_OF) == ()


# (block, candidate changes, rule changes): each case sets off exactly that block.
GOLDEN: list[tuple[str, dict[str, object], dict[str, object]]] = [
    ("not_auto", {"decision": "review"}, {}),
    ("one_identifier", {"rule_ids": ("person_name_zip",)}, {}),
    ("never_verified", {"last_verified_at": None}, {}),
    ("freshness_rule_missing", {}, {"max_age_days": None}),
    ("stale", {"last_verified_at": dt.datetime(2026, 9, 1, tzinfo=dt.UTC)}, {}),
    ("bankruptcy_not_checked", {"bankruptcy_checked": False}, {}),
    ("bankruptcy_open", {"bankruptcy_statuses": ("open",)}, {}),
    ("bankruptcy_discharged", {"bankruptcy_statuses": ("discharged", "dismissed")}, {}),
    ("bankruptcy_closed", {"bankruptcy_statuses": ("closed",)}, {}),
    ("expiry_rule_missing", {}, {"judgment_years": None}),
    ("expiry_rule_missing", {"debt_kind": "tax_lien"}, {}),
    ("debt_date_unknown", {"debt_date": None}, {}),
    ("expired", {"debt_date": dt.date(2016, 11, 30)}, {}),
    # Renewed, but the renewal itself has run out under the confirmed renewal length.
    (
        "expired",
        {"debt_date": dt.date(2006, 1, 1), "renewed_on": dt.date(2016, 1, 1)},
        {"renewal_years": 10},
    ),
    # Renewed, and the state has no confirmed renewal length: no length is assumed.
    ("renewal_seen", {"debt_date": dt.date(2016, 11, 30), "renewed_on": dt.date(2016, 6, 1)}, {}),
    ("released", {"release_basis": "docket"}, {}),
    ("released", {"release_basis": "recorded", "terminators_covered": False}, {}),
    ("release_unknown", {"terminators_covered": False}, {}),
    ("assigned", {"assigned_basis": "docket"}, {}),
    ("assigned", {"assigned_basis": "recorded"}, {}),
    ("equity_unknown", {"equity_est": None}, {}),
    ("homestead_unknown", {"homestead": None}, {}),
    ("homestead_blocks_lien", {}, {"homestead_blocks_lien": True}),
    ("homestead_blocks_lien", {}, {"exemption_kind": "unlimited", "exemption_cap_usd": None}),
    ("exemption_unconfirmed", {}, {"exemption_kind": None, "exemption_cap_usd": None}),
    ("no_equity", {"equity_est": 50_000.0}, {}),
    ("no_equity", {"equity_est": -1.0, "homestead": False}, {}),
    ("death_not_checked", {"death_checked": False}, {}),
    ("deceased_flag", {"deceased": True}, {}),
    ("suppression_not_checked", {"suppression_checked": False}, {}),
    ("protected_person", {"protected": True}, {}),
    ("use_restricted", {"tags": ("no_redistribution", "not_for_collection_or_enforcement")}, {}),
    ("licensing_unknown", {}, {"licensing": None}),
    ("licensing_required", {}, {"licensing": "required_unlicensed"}),
]


@pytest.mark.parametrize(("block", "cand", "rules"), GOLDEN)
def test_each_block_alone(block: str, cand: dict[str, object], rules: dict[str, object]) -> None:
    assert check(_with(**cand), _rules(**rules), AS_OF) == (block,)


def test_every_block_has_a_golden_case() -> None:
    assert {b for b, _, _ in GOLDEN} == set(BLOCKS)


def test_boundaries() -> None:
    # 30 days old with a 30-day limit is fresh; the limit's last day is still in time.
    assert check(_with(last_verified_at=dt.datetime(2026, 11, 1, tzinfo=dt.UTC)), RULES_OK,
                 AS_OF) == ()  # fmt: skip
    assert check(_with(debt_date=dt.date(2016, 12, 1)), RULES_OK, AS_OF) == ()
    # Leap day: 2016-02-29 + 10 years is 2026-02-28.
    assert check(_with(debt_date=dt.date(2016, 2, 29)), RULES_OK, AS_OF) == ("expired",)
    # A renewal within the confirmed length keeps an old judgment alive; its last day counts.
    old = _with(debt_date=dt.date(2006, 1, 1), renewed_on=dt.date(2016, 12, 1))
    assert check(old, _rules(renewal_years=10), AS_OF) == ()
    assert check(_with(debt_date=dt.date(2006, 1, 1), renewed_on=dt.date(2016, 11, 30)),
                 _rules(renewal_years=10), AS_OF) == ("expired",)  # fmt: skip
    # A renewal of a judgment still inside its first limit changes nothing.
    assert check(_with(renewed_on=dt.date(2021, 1, 1)), RULES_OK, AS_OF) == ()
    # A renewal with no date cannot be weighed against the renewal length.
    undated = _with(debt_date=dt.date(2006, 1, 1), renewed=True)
    assert check(undated, _rules(renewal_years=10), AS_OF) == ("renewal_seen",)
    # No judgment limit: the renewal cannot be weighed either.
    assert check(old, _rules(judgment_years=None), AS_OF) == ("expiry_rule_missing",)
    # A dismissed case does not block; a non-homestead parcel needs no exemption.
    assert check(_with(bankruptcy_statuses=("dismissed",)), RULES_OK, AS_OF) == ()
    assert check(_with(homestead=False), _rules(exemption_kind=None), AS_OF) == ()
    # A current delinquency list: being on it means unpaid, no terminator search needed.
    assert check(_with(terminators_covered=False, debt_kind="tax_delinquency"),
                 _rules(), AS_OF) == ("expiry_rule_missing",)  # fmt: skip
    # Redistribution and attribution tags concern sharing, not acting: they do not block.
    assert check(_with(tags=("attribution_required", "no_redistribution")), RULES_OK, AS_OF) == ()
    # A state with no homestead exemption against judgment creditors nets nothing off.
    assert check(_with(equity_est=10.0), _rules(exemption_kind="none"), AS_OF) == ()


def test_identifiers_union_across_rules_and_corroboration() -> None:
    parcel_only = _with(rule_ids=("lien_names_parcel",))
    assert identifiers(parcel_only) == {"parcel"}
    assert check(parcel_only, RULES_OK, AS_OF) == ("one_identifier",)
    both = _with(rule_ids=("lien_names_parcel", "person_name_zip"))
    assert identifiers(both) == {"name", "parcel"}
    assert check(both, RULES_OK, AS_OF) == ()
    # A fuzzy name at the same address, corroborated by a former address: still one counted
    # identifier (address), since a fuzzy name is not the name.
    fuzzy = _with(rule_ids=("person_nickname_address",), corroborated_by=("former_address",))
    assert identifiers(fuzzy) == {"address"}
    zip_moved = _with(rule_ids=("person_name_zip",), corroborated_by=("former_address",))
    assert identifiers(zip_moved) == {"name", "address"}


def test_every_match_rule_and_evidence_kind_is_classified() -> None:
    assert set(gate.IDENTIFIERS) == {r for r, _, _ in RULES}
    assert set(gate.CORROBORATION) == set(EVIDENCE_KIND)
    with pytest.raises(ValueError, match="no identifier entry"):
        identifiers(_with(rule_ids=("made_up_rule",)))


def test_unknowns_never_pass() -> None:
    """A row with nothing known is blocked by every check that can fire on unknowns."""
    bare = Candidate(rule_ids=("person_name_address",), decision="auto")
    undecided = Rules(min_identifiers=2, max_age_days=None, licensing=None, judgment_years=None,
                      homestead_blocks_lien=None, exemption_kind=None,
                      exemption_cap_usd=None)  # fmt: skip
    assert check(bare, undecided, AS_OF) == (
        "never_verified", "freshness_rule_missing", "bankruptcy_not_checked",
        "expiry_rule_missing", "release_unknown", "equity_unknown", "homestead_unknown",
        "death_not_checked", "suppression_not_checked", "licensing_unknown",
    )  # fmt: skip


def test_freshness_check_can_be_turned_off(tmp_path: Path) -> None:
    off = _rules(freshness_check=False, max_age_days=None)
    old = _with(last_verified_at=None)
    assert check(old, off, AS_OF) == ()
    assert check(old, _rules(), AS_OF) == ("never_verified",)
    for name in ("sol.yaml", "exemptions_proposed.yaml"):
        (tmp_path / name).write_text("states: {}\n")
    (tmp_path / "action_gate.yaml").write_text("min_identifiers: 2\nfreshness: {check: maybe}\n")
    with pytest.raises(ValueError, match=r"freshness\.check"):
        gate.load_rules("NY", tmp_path)
    assert gate.load_rules("NY").freshness_check is False  # Brandon, 2026-12-02


def test_shipped_config_is_undecided_and_unverified_values_are_ignored() -> None:
    """The repo's config leaves the gate's own owner decisions null, so nothing is eligible;
    a state's judgment limit feeds the gate only where sol.yaml cites the statute and names
    who confirmed it (the owner promoted some states' research that way), and the research
    drafts (sol_proposed, unverified exemptions) never feed it."""
    data = yaml.safe_load((CONFIG_DIR / "action_gate.yaml").read_text())
    assert data["freshness"]["max_age_days"] is None
    sol = yaml.safe_load((CONFIG_DIR / "sol.yaml").read_text())["states"]
    assert set(data["licensing"]) == set(sol)
    exemptions = yaml.safe_load(
        (CONFIG_DIR / "exemptions_proposed.yaml").read_text()).get("states") or {}  # fmt: skip
    for st, entry in sol.items():
        entry = entry or {}
        confirmed = bool(entry.get("statute") and entry.get("confirmed_by"))
        r = gate.load_rules(st)
        assert r.licensing is None and r.max_age_days is None
        assert r.judgment_years == (entry.get("judgment_enforceable_years") if confirmed else None)
        assert r.homestead_blocks_lien == (entry.get("homestead_blocks_lien") if confirmed
                                           else None)  # fmt: skip
        if (exemptions.get(st) or {}).get("verified") is not True:
            assert r.exemption_kind is None and r.exemption_cap_usd is None


def test_load_rules_reads_only_confirmed_values(tmp_path: Path) -> None:
    (tmp_path / "action_gate.yaml").write_text(
        "min_identifiers: 2\nfreshness: {max_age_days: 45}\nlicensing: {NY: licensed}\n"
    )
    (tmp_path / "sol.yaml").write_text(
        yaml.safe_dump(
            {
                "states": {
                    "NY": {
                        "judgment_enforceable_years": 20,
                        "statute": "CPLR 211(b)",
                        "confirmed_by": "test 2026-12-01",
                        "renewable": True,
                        "renewal_years": 10,
                    },
                    "TX": {
                        "judgment_enforceable_years": 10,
                        "statute": None,
                        "confirmed_by": None,
                        "renewable": True,
                        "renewal_years": 10,
                    },
                }
            }
        )
    )
    (tmp_path / "exemptions_proposed.yaml").write_text(
        yaml.safe_dump(
            {
                "states": {
                    "NY": {"kind": "capped", "cap_usd": 1000, "verified": True},
                    "TX": {"kind": "unlimited", "cap_usd": None, "verified": False},
                }
            }
        )
    )
    ny = gate.load_rules("NY", tmp_path)
    assert (ny.judgment_years, ny.exemption_kind, ny.exemption_cap_usd) == (20, "capped", 1000)
    assert (ny.max_age_days, ny.licensing) == (45, "licensed")
    tx = gate.load_rules("TX", tmp_path)  # no citation, unverified: ignored
    assert (tx.judgment_years, tx.exemption_kind, tx.licensing) == (None, None, None)
    assert (ny.renewal_years, tx.renewal_years) == (10, None)
    (tmp_path / "action_gate.yaml").write_text("min_identifiers: 2\nlicensing: {NY: maybe}\n")
    with pytest.raises(ValueError, match="licensing"):
        gate.load_rules("NY", tmp_path)


def test_candidates_read_a_run(tmp_path: Path) -> None:
    """Rows group by (debtor, debt, parcel), with the debt's date, retrieval and kind."""
    derived, lake = tmp_path / "derived", tmp_path / "lake"
    derived.mkdir()
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT * FROM (VALUES
        ('p1', 'i1', 'o1', '36001000001', 'person_name_zip', 'review', 'K'),
        ('p1', 'i1', NULL, '36001000001', 'lien_names_parcel', 'auto', NULL),
        ('p2', 'j1', 'o2', '36001000002', 'person_name_address', 'auto', 'K'))
        t(debtor_party_id, instrument_uid, owner_party_id, parcel_uid, rule_id, decision, key))
        TO '{(derived / "matches.parquet").as_posix()}' (FORMAT PARQUET)""")
    con.execute(f"""COPY (SELECT 'p2' AS debtor_party_id, 'open' AS status)
        TO '{(derived / "bankruptcy_flags.parquet").as_posix()}' (FORMAT PARQUET)""")
    for sid, table, uid, day in (
        ("xx.test.liens", "instrument", "instrument_uid", "recorded_on"),
        ("xx.test.court", "judgment", "judgment_uid", "entered_on"),
    ):
        d = lake / sid / table
        d.mkdir(parents=True)
        u = "i1" if table == "instrument" else "j1"
        con.execute(f"""COPY (SELECT '{u}' AS {uid}, '{sid}' AS source_id,
            DATE '2020-05-01' AS {day}, TIMESTAMPTZ '2026-11-20 00:00:00+00' AS retrieved_at)
            TO '{(d / "part.parquet").as_posix()}' (FORMAT PARQUET)""")
    ev = lake / "xx.test.court" / "judgment_event"
    ev.mkdir(parents=True)
    con.execute(f"""COPY (SELECT * FROM (VALUES ('j1', 'satisfied'), ('j1', 'assigned'))
        t(judgment_uid, event)) TO '{(ev / "part.parquet").as_posix()}' (FORMAT PARQUET)""")
    clock = lake / "xx.test.court" / "clock_event"
    clock.mkdir(parents=True)
    con.execute(f"""COPY (SELECT * FROM (VALUES ('j1', 'renewal_motion_filed', DATE '2021-01-04'),
        ('j1', 'renewal_granted', DATE '2021-02-01')) t(judgment_uid, event, event_date))
        TO '{(clock / "part.parquet").as_posix()}' (FORMAT PARQUET)""")
    kinds = {"xx.test.liens": "tax_lien", "xx.test.court": "court_judgment"}
    con.execute(f"""COPY (SELECT * FROM (VALUES ('p2', 'DOE, JANE Q', 1000.0))
        t(debtor_party_id, debtor_name, equity_est))
        TO '{(derived / "debtor_summary.parquet").as_posix()}' (FORMAT PARQUET)""")
    snap = lake / "xx.test.parcels" / "owner_snapshot"
    snap.mkdir(parents=True)
    con.execute(f"""COPY (SELECT '36001000001' AS parcel_uid, 'o1' AS party_id)
        TO '{(snap / "part.parquet").as_posix()}' (FORMAT PARQUET)""")
    tags = {
        "xx.test.liens": frozenset({"no_resale"}),
        "xx.test.parcels": frozenset({"no_mailing_list"}),
    }
    sup = Suppression(
        {"protected_person": ("Jane Doe",), "do_not_contact": (), "deletion_request": ()}
    )
    rows = gate.candidates(
        derived, lake, ["xx.test.court", "xx.test.liens"], ["xx.test.parcels"], kinds, tags, sup
    )
    by = {k["debtor_party_id"]: (k, c) for k, c in rows}
    k1, c1 = by["p1"]
    assert c1.rule_ids == ("lien_names_parcel", "person_name_zip") and c1.decision == "auto"
    assert (c1.debt_kind, c1.debt_date, k1["source_id"]) == (
        "tax_lien",
        dt.date(2020, 5, 1),
        "xx.test.liens",
    )
    assert c1.last_verified_at is not None and c1.bankruptcy_checked
    _, c2 = by["p2"]
    assert c2.debt_kind == "court_judgment" and c2.bankruptcy_statuses == ("open",)
    assert c2.homestead is None and c2.equity_est == 1000.0
    assert c2.release_basis == "docket" and c1.release_basis is None
    # The docket's assignment and granted renewal (a motion alone is not a renewal).
    assert c2.assigned_basis == "docket" and c1.assigned_basis is None
    assert c2.renewed and c2.renewed_on == dt.date(2021, 2, 1)
    assert not c1.renewed and c1.renewed_on is None
    assert not c1.terminators_covered
    # Tags carried from the debt source and the owner roll naming the parcel; the debtor's
    # name (middle initial dropped) is on a suppression list.
    assert c1.tags == ("no_mailing_list", "no_resale") and not c1.protected
    assert c2.tags == () and c2.protected and c1.suppression_checked
    assert "use_restricted" in check(c1, RULES_OK, AS_OF)
    assert "protected_person" in check(c2, RULES_OK, AS_OF)


def test_load_rules_rejects_bad_numbers(tmp_path: Path) -> None:
    for name in ("sol.yaml", "exemptions_proposed.yaml"):
        (tmp_path / name).write_text("states: {}\n")
    (tmp_path / "action_gate.yaml").write_text("min_identifiers: 0\n")
    with pytest.raises(ValueError, match="min_identifiers"):
        gate.load_rules("NY", tmp_path)
    (tmp_path / "action_gate.yaml").write_text(
        "min_identifiers: 2\nfreshness: {max_age_days: -1}\n"
    )
    with pytest.raises(ValueError, match="max_age_days"):
        gate.load_rules("NY", tmp_path)


def test_build_and_main_write_the_gate_table(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from equity.matching import resolve

    derived, lake = tmp_path / "derived", tmp_path / "lake"
    (derived / "xx").mkdir(parents=True)
    (derived / "xx" / "summary.json").write_text('{"matches": 2}')
    con = duckdb.connect()
    con.execute(f"""COPY (SELECT * FROM (VALUES
        ('p1', 'i1', 'o1', '36001000001', 'person_name_address', 'auto', 'K'),
        ('p2', 'i2', 'o2', '36001000002', 'person_name_zip', 'review', 'K'))
        t(debtor_party_id, instrument_uid, owner_party_id, parcel_uid, rule_id, decision, key))
        TO '{(derived / "xx" / "matches.parquet").as_posix()}' (FORMAT PARQUET)""")
    monkeypatch.setitem(resolve.STATES, "XX", {"debtors": ["xx.test.liens"], "owners": []})
    monkeypatch.setattr(resolve, "DERIVED", derived)
    monkeypatch.setattr(resolve, "LAKE", lake)
    res = gate.build("XX", AS_OF)
    assert res["rows"] == 2 and res["eligible"] == 0
    assert res["blocked_by"]["not_auto"] == 1 and res["blocked_by"]["licensing_unknown"] == 2
    out = duckdb.sql(f"SELECT debtor_party_id, eligible, list_contains(blocks, 'one_identifier') "
                     f"FROM '{(derived / 'xx' / 'action_gate.parquet').as_posix()}' "
                     "ORDER BY 1").fetchall()  # fmt: skip
    assert out == [("p1", False, False), ("p2", False, True)]
    import json

    summary = json.loads((derived / "xx" / "summary.json").read_text())
    assert summary["matches"] == 2 and summary["action_gate"]["as_of"] == "2026-12-01"
    assert gate.main(["--state", "XX", "--as-of", "2026-12-01"]) == 0
    assert '"rows": 2' in capsys.readouterr().out


def test_summarize_counts_only() -> None:
    assert gate.summarize([(), ("not_auto",), ("not_auto", "stale")]) == {
        "rows": 3,
        "eligible": 1,
        "blocked_by": {"not_auto": 2, "stale": 1},
    }
