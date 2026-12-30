"""Judgments are not closed (called paid) by a satisfaction the records do not tie to them:
one from another county, one that a second judgment of the same parties could own, a JR/SR
name clash, a partial or state-tax satisfaction, or a vague satisfaction forcing another onto a
second judgment. Synthetic, pseudonymized records."""

from __future__ import annotations

import pytest

from equity.matching import judgment_releases as jr
from equity.matching import release_links

CRED = "ALPHA COLLECTIONS LLC"
PAID = ("paid_parties", "maybe_paid")


def lake_tables(docs, parties, refs=(), judgments="true"):
    """build_inputs + link on lake-shaped tables. docs: (uid, doc_type, raw, recorded_on,
    source_id); parties: (uid, party_id, role, raw_name)."""
    con = release_links.connect()
    con.execute(
        "CREATE TABLE inst (instrument_uid VARCHAR, doc_type VARCHAR, doc_type_raw VARCHAR, "
        "recorded_on DATE, source_id VARCHAR)"
    )
    con.execute("CREATE TABLE ip (instrument_uid VARCHAR, party_id VARCHAR, role VARCHAR)")
    con.execute("CREATE TABLE party (party_id VARCHAR, raw_name VARCHAR)")
    con.execute("CREATE TABLE ref (from_uid VARCHAR, to_uid VARCHAR, ref_type VARCHAR)")
    con.executemany("INSERT INTO inst VALUES (?, ?, ?, ?, ?)", docs)
    con.executemany("INSERT INTO ip VALUES (?, ?, ?)", [p[:3] for p in parties])
    con.executemany("INSERT INTO party VALUES (?, ?)", sorted({(p[1], p[3]) for p in parties}))
    if refs:
        con.executemany("INSERT INTO ref VALUES (?, ?, ?)", refs)
    jr.build_inputs(con, "inst", "ip", "party", "ref", judgments=judgments)
    jr.link(con)
    return {r[0]: r[1:] for r in con.execute("SELECT * FROM jr_link").fetchall()}


def status(out, uid):
    return out.get(uid, (None,))[0]


# 1. one county's records only


def test_weekly_inputs_do_not_pair_a_satisfaction_from_another_county():
    out = lake_tables(
        [("a:J1", "ABSTRACT_OF_JUDGMENT", "ABSTRACT OF JUDGMENT", "2019-01-02", "tx.county_a"),
         ("b:S1", "RELEASE", "RELEASE OF JUDGMENT", "2021-05-01", "tx.county_b")],
        [("a:J1", "a:p1", "debtor", "TESTOWNER ONE"), ("a:J1", "a:p2", "creditor", CRED),
         ("b:S1", "b:p1", "debtor", "TESTOWNER ONE"), ("b:S1", "b:p2", "creditor", CRED)],
    )  # fmt: skip
    assert status(out, "a:J1") not in PAID, out


def test_weekly_inputs_still_pair_within_one_county():
    out = lake_tables(
        [("a:J1", "ABSTRACT_OF_JUDGMENT", "ABSTRACT OF JUDGMENT", "2019-01-02", "tx.county_a"),
         ("a:S1", "RELEASE", "RELEASE OF JUDGMENT", "2021-05-01", "tx.county_a")],
        [("a:J1", "a:p1", "debtor", "TESTOWNER ONE"), ("a:J1", "a:p2", "creditor", CRED),
         ("a:S1", "a:p1", "debtor", "TESTOWNER ONE"), ("a:S1", "a:p2", "creditor", CRED)],
    )  # fmt: skip
    assert out == {"a:J1": ("paid_parties", "a:S1", "creditor", 1, 1)}


def test_lien_stack_does_not_pair_a_satisfaction_from_another_county():
    out = jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "ABSTRACT OF JUDGMENT", "tx.county_a"),
         ("S1", "RELEASE", "2021-05-01", "RELEASE OF JUDGMENT", "tx.county_b")],
        [("J1", "debtor", "TESTOWNER ONE"), ("J1", "creditor", CRED),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", CRED)],
        [], [],
    )  # fmt: skip
    assert status(out, "J1") not in PAID, out


def test_a_mortgage_in_another_county_does_not_make_a_satisfaction_unclear():
    # the other-lien reading is also one county's: a lender's mortgage elsewhere is not paid here
    out = jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "JUDGMENT", "x.a"),
         ("M1", "LIEN", "2018-01-02", "MORTGAGE", "x.b"),
         ("S1", "RELEASE", "2021-05-01", "SATISFACTION", "x.a")],
        [("J1", "debtor", "TESTOWNER ONE"), ("J1", "creditor", "OMEGA BANK NA"),
         ("M1", "debtor", "TESTOWNER ONE"), ("M1", "creditor", "OMEGA BANK NA"),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", "OMEGA BANK NA")],
        [], [],
    )  # fmt: skip
    assert status(out, "J1") == "paid_parties", out


# 2. the weekly filter picks debtor names, not the competing judgments


def test_weekly_predicate_does_not_hide_a_competing_judgment():
    out = lake_tables(
        [("s:J1", "JUDGMENT_LIEN", "JUDGMENT", "2018-01-02", "s"),
         ("s:J2", "JUDGMENT_LIEN", "JUDGMENT", "2019-01-02", "s"),
         ("s:S1", "RELEASE", "SATISFACTION", "2021-05-01", "s")],
        [("s:J1", "s:p1", "debtor", "TESTOWNER ONE"), ("s:J1", "s:p2", "creditor", CRED),
         ("s:J2", "s:p1", "defendant", "TESTOWNER ONE"), ("s:J2", "s:p2", "creditor", CRED),
         ("s:S1", "s:p1", "debtor", "TESTOWNER ONE"), ("s:S1", "s:p2", "creditor", CRED)],
        judgments="instrument_uid = 's:J1'",
    )  # fmt: skip
    assert status(out, "s:J1") == "one_of_n", out


def test_weekly_predicate_reads_no_judgment_of_other_debtors():
    out = lake_tables(
        [("s:J1", "JUDGMENT_LIEN", "JUDGMENT", "2018-01-02", "s"),
         ("s:J9", "JUDGMENT_LIEN", "JUDGMENT", "2019-01-02", "s"),
         ("s:S1", "RELEASE", "SATISFACTION", "2021-05-01", "s")],
        [("s:J1", "s:p1", "debtor", "TESTOWNER ONE"), ("s:J1", "s:p2", "creditor", CRED),
         ("s:J9", "s:p9", "debtor", "TESTOWNER NINE"), ("s:J9", "s:p2", "creditor", CRED),
         ("s:S1", "s:p1", "debtor", "TESTOWNER ONE"), ("s:S1", "s:p2", "creditor", CRED)],
        judgments="instrument_uid = 's:J1'",
    )  # fmt: skip
    assert out == {"s:J1": ("paid_parties", "s:S1", "creditor", 1, 1)}


# 3. JR and SR are two people


def test_a_senior_satisfaction_does_not_pay_the_juniors_judgment():
    out = jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "ABSTRACT OF JUDGMENT"),
         ("S1", "RELEASE", "2021-05-01", "RELEASE OF JUDGMENT")],
        [("J1", "debtor", "TESTOWNER ONE JR"), ("J1", "creditor", CRED),
         ("S1", "debtor", "TESTOWNER ONE SR"), ("S1", "creditor", CRED)],
        [], [],
    )  # fmt: skip
    assert status(out, "J1") not in PAID, out


def test_weekly_inputs_keep_jr_and_sr_apart():
    out = lake_tables(
        [("s:J1", "JUDGMENT_LIEN", "JUDGMENT", "2019-01-02", "s"),
         ("s:S1", "RELEASE", "SATISFACTION", "2021-05-01", "s")],
        [("s:J1", "s:p1", "debtor", "TESTOWNER ONE III"), ("s:J1", "s:p2", "creditor", CRED),
         ("s:S1", "s:p3", "debtor", "TESTOWNER ONE II"), ("s:S1", "s:p2", "creditor", CRED)],
    )  # fmt: skip
    assert status(out, "s:J1") not in PAID, out


def test_a_suffix_on_one_side_only_still_pays():
    out = jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "JUDGMENT"),
         ("S1", "RELEASE", "2021-05-01", "SATISFACTION")],
        [("J1", "debtor", "TESTOWNER ONE JR"), ("J1", "creditor", CRED),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", CRED)],
        [], [],
    )  # fmt: skip
    assert status(out, "J1") == "paid_parties", out


# 4. a partial satisfaction, and a state tax release, leave the judgment open


def test_a_partial_satisfaction_does_not_pay_the_judgment():
    out = jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "JUDGMENT"),
         ("S1", "RELEASE", "2021-05-01", "PARTIAL SATISFACTION OF JUDGMENT")],
        [("J1", "debtor", "TESTOWNER ONE"), ("J1", "creditor", CRED),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", CRED)],
        [], [],
    )  # fmt: skip
    assert status(out, "J1") not in PAID, out


def test_a_state_tax_release_does_not_pay_the_judgment():
    out = jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "JUDGMENT"),
         ("S1", "RELEASE", "2021-05-01", "STATE TAX RELEASE")],
        [("J1", "debtor", "TESTOWNER ONE"), ("J1", "creditor", "TEST STATE TAX DEPARTMENT"),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", "TEST STATE TAX DEPARTMENT")],
        [], [],
    )  # fmt: skip
    assert status(out, "J1") not in PAID, out


# 5. a vague satisfaction does not force another onto a second judgment


def two_judgments_one_satisfaction(extra_docs, extra_names):
    return jr.for_records(
        [("J1", "JUDGMENT", "2017-01-02", "JUDGMENT"),
         ("J2", "JUDGMENT", "2019-01-02", "JUDGMENT"),
         ("S1", "RELEASE", "2021-05-01", "SATISFACTION"), *extra_docs],
        [("J1", "debtor", "TESTOWNER ONE"), ("J1", "creditor", CRED),
         ("J2", "debtor", "TESTOWNER ONE"), ("J2", "creditor", CRED),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", CRED), *extra_names],
        [], [],
    )  # fmt: skip


def test_a_satisfaction_naming_no_creditor_does_not_close_both_judgments():
    out = two_judgments_one_satisfaction(
        [("S2", "RELEASE", "2021-08-01", "SATISFACTION")], [("S2", "debtor", "TESTOWNER ONE")]
    )
    assert status(out, "J1") == "one_of_n", out
    assert status(out, "J2") == "one_of_n", out
    assert out["J2"][3:] == (2, 2), out  # the vague satisfaction stays in the group


def test_a_doubt_creditor_satisfaction_does_not_close_both_judgments():
    # shares only a distinctive word with the creditor: a doubt tie
    out = two_judgments_one_satisfaction(
        [("S2", "RELEASE", "2021-08-01", "SATISFACTION")],
        [("S2", "debtor", "TESTOWNER ONE"), ("S2", "creditor", "ALPHA RECOVERY GROUP")],
    )
    assert status(out, "J1") not in PAID, out
    assert status(out, "J2") not in PAID, out


def test_resolve_counts_only_strong_satisfactions_toward_the_pairing():
    rows = jr.resolve([("S1", "J1", 1), ("S1", "J2", 1), ("S2", "J1", 4), ("S2", "J2", 4)])
    assert rows == [
        ("J1", "one_of_n", None, "creditor", 2, 2),
        ("J2", "one_of_n", None, "creditor", 2, 2),
    ]


def test_two_creditor_satisfactions_still_close_two_judgments():
    out = two_judgments_one_satisfaction(
        [("S2", "RELEASE", "2021-08-01", "SATISFACTION")],
        [("S2", "debtor", "TESTOWNER ONE"), ("S2", "creditor", CRED)],
    )
    assert status(out, "J1") == "paid_parties", out
    assert status(out, "J2") == "paid_parties", out


# 2b. the filter follows co-debtors: a satisfaction naming the chosen debtor and a co-debtor
# may pay the co-debtor's judgment, so the filtered run reads what the full run reads


def codebtor_records(judgments):
    return lake_tables(
        [("s:J1", "JUDGMENT_LIEN", "JUDGMENT", "2018-01-02", "s"),
         ("s:J3", "JUDGMENT_LIEN", "JUDGMENT", "2019-01-02", "s"),
         ("s:S1", "RELEASE", "SATISFACTION", "2021-05-01", "s")],
        [("s:J1", "s:p1", "debtor", "TESTOWNER ONE"), ("s:J1", "s:c", "creditor", CRED),
         ("s:J3", "s:p2", "debtor", "TESTOWNER TWO"), ("s:J3", "s:c", "creditor", CRED),
         ("s:S1", "s:p1", "debtor", "TESTOWNER ONE"), ("s:S1", "s:p2", "debtor", "TESTOWNER TWO"),
         ("s:S1", "s:c", "creditor", CRED)],
        judgments=judgments,
    )  # fmt: skip


def test_the_full_run_reads_a_co_debtors_judgment_as_a_competitor():
    assert status(codebtor_records("true"), "s:J1") == "one_of_n"


def test_the_weekly_filter_reads_a_co_debtors_judgment_as_a_competitor():
    out = codebtor_records("instrument_uid = 's:J1'")
    assert status(out, "s:J1") == "one_of_n", out


# 4b. partial wording in short forms, as whole words only


def one_satisfaction(raw):
    return jr.for_records(
        [("J1", "JUDGMENT", "2019-01-02", "JUDGMENT"), ("S1", "RELEASE", "2021-05-01", raw)],
        [("J1", "debtor", "TESTOWNER ONE"), ("J1", "creditor", CRED),
         ("S1", "debtor", "TESTOWNER ONE"), ("S1", "creditor", CRED)],
        [], [],
    )  # fmt: skip


@pytest.mark.parametrize(
    "raw",
    ["PART SATISFACTION OF JUDGMENT", "PT SAT JDGMT", "PTL SAT", "PARTL REL OF JUDGMENT",
     "PRTL SATISFACTION", "SATISFACTION IN PART"],
)  # fmt: skip
def test_a_short_partial_wording_does_not_pay_the_judgment(raw):
    out = one_satisfaction(raw)
    assert status(out, "J1") not in PAID, out


@pytest.mark.parametrize("raw", ["SATISFACTION THIRD PARTY", "RELEASE APARTMENT JUDGMENT"])
def test_party_and_apartment_are_not_partial_wording(raw):
    assert status(one_satisfaction(raw), "J1") == "paid_parties"


# 5b. the second pairing runs only where a vague satisfaction sits; a dense group stays fast


def test_a_dense_group_without_vague_satisfactions_resolves_once(monkeypatch):
    calls = []
    real = release_links.resolve

    def counted(pairs, basis=None):
        calls.append(1)
        return real(pairs, basis)

    monkeypatch.setattr(release_links, "resolve", counted)
    rows = jr.resolve([(f"S{s}", f"J{j}", 1) for s in range(6) for j in range(9)])
    assert len(calls) == 1
    assert {r[1] for r in rows} == {"one_of_n"}
