"""Judgment party-side inference: the name classifier, the per-instrument rule, and the lake
pass with its validation (synthetic, pseudonymized)."""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from equity.quality import party_sides as ps


@pytest.mark.parametrize(
    ("raw", "kind", "expected"),
    [
        ("TESTOWNER ANN", "unknown", ps.PERSON),
        ("TESTOWNER ANN", None, ps.PERSON),
        ("FIRST TEST BANK NA", "org", ps.FINANCIAL),
        ("TEST CREDIT UNION", "org", ps.FINANCIAL),
        ("TESTVILLE MORTGAGE COMPANY", None, ps.FINANCIAL),
        ("TEST COUNTY TREASURER", "org", ps.GOVERNMENT),
        ("STATE OF TESTLAND", "org", ps.GOVERNMENT),
        ("CITY OF TESTVILLE", None, ps.GOVERNMENT),
        ("TESTCO LANDSCAPING LLC", "org", ps.BUSINESS),
        ("TEST WIDGETS INC", None, ps.BUSINESS),
    ],
)
def test_classify_party(raw: str, kind: str | None, expected: str) -> None:
    assert ps.classify_party(raw, kind) == expected


def test_propose_person_vs_bank_is_strong() -> None:
    out = ps.propose_instrument(
        [("d", "TESTOWNER ANN", "unknown"), ("c", "FIRST TEST BANK NA", "org")]
    )
    side = {p.party_id: (p.side, p.confidence) for p in out}
    assert side["d"] == (ps.DEBTOR, "strong")
    assert side["c"] == (ps.CREDITOR, "strong")


def test_propose_person_vs_government_is_strong() -> None:
    out = ps.propose_instrument(
        [("d", "TESTOWNER BEN", "unknown"), ("c", "TEST COUNTY TREASURER", "org")]
    )
    assert {p.party_id: p.side for p in out} == {"d": ps.DEBTOR, "c": ps.CREDITOR}


def test_propose_person_vs_business_is_weak() -> None:
    out = ps.propose_instrument(
        [("d", "TESTOWNER ANN", "unknown"), ("c", "TESTCO LANDSCAPING LLC", "org")]
    )
    assert all(p.confidence == "weak" for p in out)
    assert {p.party_id: p.side for p in out} == {"d": ps.DEBTOR, "c": ps.CREDITOR}


def test_propose_all_persons_is_unclear() -> None:
    out = ps.propose_instrument(
        [("a", "TESTOWNER ANN", "unknown"), ("b", "TESTOWNER BEN", "unknown")]
    )
    assert all(p.side == ps.UNCLEAR for p in out)


def test_propose_all_orgs_is_unclear() -> None:
    out = ps.propose_instrument(
        [("a", "FIRST TEST BANK NA", "org"), ("b", "TEST COUNTY TREASURER", "org")]
    )
    assert all(p.side == ps.UNCLEAR for p in out)


# -- synthetic lake --------------------------------------------------------------------------


def _write_lake(root: Path) -> None:
    """A one-source lake: 3 judgment instruments (person+bank, person+person, labeled)."""
    src = root / "zz.test.recorder_index"
    con = duckdb.connect()
    rows_i = [
        ("u1", "JUDGMENT_LIEN", "JDG"),
        ("u2", "JUDGMENT_LIEN", "JDG"),
        ("u3", "JUDGMENT_LIEN", "JDG"),
        ("u4", "DEED", "WD"),  # not a judgment: must be ignored
    ]
    rows_p = [
        ("p1", "TESTOWNER ANN", "unknown"),
        ("p2", "FIRST TEST BANK NA", "org"),
        ("p3", "TESTOWNER BEN", "unknown"),
        ("p4", "TESTOWNER CAM", "unknown"),
        ("p5", "TEST COUNTY TREASURER", "org"),
        ("p6", "TESTOWNER DEE", "unknown"),
    ]
    # u1 person+bank (sided strong), u2 person+person (unclear),
    # u3 labeled debtor(person)+creditor(gov) for validation, u4 deed ignored.
    rows_ip = [
        ("u1", "p1", "other", 1),
        ("u1", "p2", "other", 2),
        ("u2", "p3", "other", 1),
        ("u2", "p4", "other", 2),
        ("u3", "p5", "creditor", 1),
        ("u3", "p6", "debtor", 2),
        ("u4", "p1", "grantee", 1),
    ]
    for table, rows, cols in [
        ("instrument", rows_i, "instrument_uid VARCHAR, doc_type VARCHAR, doc_type_raw VARCHAR"),
        ("party", rows_p, "party_id VARCHAR, raw_name VARCHAR, party_kind VARCHAR"),
        (
            "instrument_party",
            rows_ip,
            "instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR, seq INTEGER",
        ),
    ]:
        (src / table).mkdir(parents=True)
        con.execute(f"CREATE TABLE t ({cols}, superseded_at TIMESTAMP)")
        con.executemany(f"INSERT INTO t VALUES ({', '.join('?' for _ in rows[0])}, NULL)", rows)
        con.execute(f"COPY t TO '{src / table / 'part.parquet'}' (FORMAT parquet)")
        con.execute("DROP TABLE t")


def test_report_and_validate_over_lake(tmp_path: Path) -> None:
    _write_lake(tmp_path)
    assert ps.discover_sources(tmp_path) == ["zz.test.recorder_index"]
    con = duckdb.connect()
    reports = ps.report_source(con, tmp_path, "zz.test.recorder_index")
    assert len(reports) == 1
    rep = reports[0]
    assert rep.doc_type_raw == "JDG"
    assert rep.instruments == 3  # the DEED is excluded
    # u1 strong, u2 unclear, u3 strong (person+gov)
    assert rep.instrument_outcome["strong"] == 2
    assert rep.instrument_outcome["unclear"] == 1
    assert rep.proposed == 2

    val = ps.validate_against_labeled(con, tmp_path, "zz.test.recorder_index")
    assert val is not None
    # u3: creditor=TEST COUNTY TREASURER (gov->creditor), debtor=TESTOWNER DEE (person->debtor)
    assert val["labeled_parties"] == 2
    assert val["name_rule_agreement"] == 1.0


def test_proposed_config_shape(tmp_path: Path) -> None:
    _write_lake(tmp_path)
    result = ps.run(tmp_path)
    cfg = ps.proposed_config(result)
    assert "_note" in cfg and "PROPOSED" in str(cfg["_note"])
    sources = cfg["sources"]
    assert isinstance(sources, dict)
    jdg = sources["zz.test.recorder_index"]["JDG"]
    assert jdg["instruments"] == 3
    assert jdg["sided"] == 2
    assert jdg["coverage"] == round(2 / 3, 3)
