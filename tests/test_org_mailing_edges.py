"""Edge cases of person_at_org_owner_mailing: shared first names, STE streets, initials.

Invented names only. Left out on purpose: a name whose words are all first names (JOHN THOMAS)
keeps them all as shareable, a known trade-off left for the owner.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.matching.resolve import run

from .test_resolve import _addr, _write

RULE = "person_at_org_owner_mailing"


def _mail(
    tmp_path: Path, debtors: dict[str, tuple[str, str]], owners: dict[str, tuple[str, str]]
) -> set[tuple[str, str, str]]:
    """As tests/test_pr357_review._mail, but returns every (debtor, owner, rule) row."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(
        d / "address" / "0.parquet", [_addr(f"a{k}", a, "10001") for k, (_, a) in debtors.items()]
    )
    _write(
        d / "party" / "0.parquet",
        [
            {
                "party_id": k,
                "raw_name": n,
                "party_kind": "unknown",
                "org_name_norm": None,
                "address_id": f"a{k}",
            }
            for k, (n, _) in debtors.items()
        ],
    )
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in debtors],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": f"i{k}",
                "source_id": "zz.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2026-01-01",
                "principal_amount": 10.0,
            }
            for k in debtors
        ],
    )
    _write(
        o / "address" / "0.parquet",
        [
            *[_addr(f"m{k}", a, "10001") for k, (_, a) in owners.items()],
            *[_addr(f"s{k}", f"{i + 900} LOT TEST ST", "10001") for i, k in enumerate(owners)],
        ],
    )
    _write(
        o / "parcel" / "0.parquet",
        [{"parcel_uid": f"p{k}", "situs_address_id": f"s{k}"} for k in owners],
    )
    _write(
        o / "party" / "0.parquet",
        [
            {
                "party_id": k,
                "raw_name": n,
                "party_kind": "org",
                "org_name_norm": n,
                "address_id": f"m{k}",
            }
            for k, (n, _) in owners.items()
        ],
    )
    _write(
        o / "owner_snapshot" / "0.parquet", [{"parcel_uid": f"p{k}", "party_id": k} for k in owners]
    )
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    return set(
        duckdb.connect()
        .execute(
            "SELECT debtor_party_id, owner_party_id, rule_id "
            f"FROM '{(tmp_path / 'out').as_posix()}/matches.parquet'"
        )
        .fetchall()
    )


def test_control_another_familys_trust_sharing_a_first_name_is_dropped(tmp_path: Path) -> None:
    m = _mail(
        tmp_path,
        {"d1": ("MIRA ZORBLE", "4 ELM TEST ST")},
        {"o1": ("MIRA QUIMBY FAMILY TRUST", "4 ELM TEST ST")},
    )
    assert ("d1", "o1", RULE) not in m


def test_a_two_letter_surname_lets_a_shared_first_name_through(tmp_path: Path) -> None:
    """MIRA NG: NG can be the surname, but the length >= 3 filter drops it before the 'is every
    word a first name?' test, so MIRA alone is left, counts as the surname, and another family's
    trust that shares only MIRA passes."""
    m = _mail(
        tmp_path,
        {"d1": ("MIRA NG", "4 ELM TEST ST")},
        {"o1": ("MIRA QUIMBY FAMILY TRUST", "4 ELM TEST ST")},
    )
    assert ("d1", "o1", RULE) not in m


def test_a_trade_word_surname_lets_a_shared_first_name_through(tmp_path: Path) -> None:
    """MIRA SALON: SALON is a trade word, so the debtor is a business and MIRA, its only word
    left, is shared with another family's trust."""
    m = _mail(
        tmp_path,
        {"d1": ("MIRA SALON", "4 ELM TEST ST")},
        {"o1": ("MIRA QUIMBY FAMILY TRUST", "4 ELM TEST ST")},
    )
    assert ("d1", "o1", RULE) not in m


SIX = ["QAN ZEL", "QBO YEL", "QCY XEL", "QDE WEL", "QED VEL", "QFA UEL"]


def test_two_streets_named_ste_are_not_one_building(tmp_path: Path) -> None:
    """'123 STE GENEVIEVE TEST AVE' and '123 STE MARIE TEST RD' (Sainte ...): MAILBOX_UNIT
    reads the STE of the street name as a suite and cuts everything after it, so both become
    building '123|10001'. Three people at each (six in all) make both a mail drop."""
    debtors = {
        f"d{i}": (n, "123 STE GENEVIEVE TEST AVE" if i < 3 else "123 STE MARIE TEST RD")
        for i, n in enumerate(SIX)
    }
    m = _mail(tmp_path, debtors, {"o1": ("QUOLL SKY LLC", "123 STE GENEVIEVE TEST AVE")})
    assert ("d0", "o1", RULE) in m


def test_initial_only_first_names_count_as_one_person(tmp_path: Path) -> None:
    """heads drops 1-letter words, so A ZEL .. F ZEL (six people printed with an initial) are
    one 'person' ZEL; a home with six such debtors is not counted as a mail drop. Expected per
    the docstring: more than DEBTORS_SHARED_MAX people -> no link."""
    debtors = {f"d{i}": (f"{c} ZEL", "30 AGENT TEST ST") for i, c in enumerate("ABCDEF")}
    m = _mail(tmp_path, debtors, {"o1": ("QUOLL SKY LLC", "30 AGENT TEST ST")})
    assert not [r for r in m if r[2] == RULE]


def test_control_two_streets_without_ste_keep_the_lead(tmp_path: Path) -> None:
    debtors = {
        f"d{i}": (n, "123 GENEVIEVE TEST AVE" if i < 3 else "123 MARIE TEST RD")
        for i, n in enumerate(SIX)
    }
    m = _mail(tmp_path, debtors, {"o1": ("QUOLL SKY LLC", "123 GENEVIEVE TEST AVE")})
    assert ("d0", "o1", RULE) in m


def test_control_six_full_names_at_one_address_are_a_mail_drop(tmp_path: Path) -> None:
    debtors = {f"d{i}": (f"{c}ANN ZEL", "30 AGENT TEST ST") for i, c in enumerate("ABCDEF")}
    m = _mail(tmp_path, debtors, {"o1": ("QUOLL SKY LLC", "30 AGENT TEST ST")})
    assert not [r for r in m if r[2] == RULE]
