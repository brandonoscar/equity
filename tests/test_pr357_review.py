"""Independent review tests for PR 357 (person_at_org_owner_mailing, person_name_change_address).

Invented names only. Each test states what the PR's own docstrings and tests say the rule
should do; a failure is a case where the code does something else.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from equity.matching.resolve import run
from tests.test_resolve import _addr, _write


def _mail(
    tmp_path: Path, debtors: dict[str, tuple[str, str]], owners: dict[str, tuple[str, str]]
) -> dict[str, str]:
    """Same set-up as the PR's _mail_run (copied so it runs on main too): person debtors
    {id: (name, street)} and company owners {id: (name, street the bill goes to)}, each
    owning one lot elsewhere. Returns {"debtor>owner": rule}."""
    lk = tmp_path / "lake"
    d, o = lk / "zz.debts", lk / "zz.parcels"
    _write(d / "address" / "0.parquet",
           [_addr(f"a{k}", a, "10001") for k, (_, a) in debtors.items()])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": f"a{k}"} for k, (n, _) in debtors.items()])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k in debtors],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{k}", "source_id": "zz.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2026-01-01", "principal_amount": 10.0} for k in debtors])  # fmt: skip
    _write(
        o / "address" / "0.parquet",
        [
            *[_addr(f"m{k}", a, "10001") for k, (_, a) in owners.items()],
            *[_addr(f"s{k}", f"{i + 900} LOT TEST ST", "10001") for i, k in enumerate(owners)],
        ],
    )
    _write(o / "parcel" / "0.parquet",
           [{"parcel_uid": f"p{k}", "situs_address_id": f"s{k}"} for k in owners])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "org", "org_name_norm": n,
         "address_id": f"m{k}"} for k, (n, _) in owners.items()])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": f"p{k}", "party_id": k} for k in owners])  # fmt: skip
    run(lk, tmp_path / "out", ["zz.debts"], ["zz.parcels"])
    return {f"{a}>{b}": rule for a, b, rule in duckdb.connect().execute(
        f"SELECT debtor_party_id, owner_party_id, rule_id "
        f"FROM '{(tmp_path / 'out').as_posix()}/matches.parquet'").fetchall()}  # fmt: skip


SIX = ["QAN ZEL", "QBO YEL", "QCY XEL", "QDE WEL", "QED VEL", "QFA UEL"]


def test_pmb_mail_drop_is_a_mail_drop_like_a_suite(tmp_path: Path) -> None:
    """The PR's own mail-drop test with STE 1..6 drops every link; the same six debtors at
    PMB 1..6 (the usual way a mailbox store prints a box) must drop them too. unit_strip has
    no PMB, so each PMB is its own 'building' and the crowded check never sees six."""
    m = _mail(
        tmp_path,
        {f"d{i}": (n, f"30 AGENT TEST ST PMB {i + 1}") for i, n in enumerate(SIX)},
        {"o1": ("QUOLL SKY LLC", "30 AGENT TEST ST PMB 2")},
    )
    assert m == {}


def test_hash_unit_mail_drop_is_a_mail_drop_like_a_suite(tmp_path: Path) -> None:
    """Same with '#1'..'#6': street_norm turns '#' into a space, so the address carries no
    STE / SUITE / PMB word and the building-wide count skips it."""
    m = _mail(
        tmp_path,
        {f"d{i}": (n, f"30 AGENT TEST ST #{i + 1}") for i, n in enumerate(SIX)},
        {"o1": ("QUOLL SKY LLC", "30 AGENT TEST ST #2")},
    )
    assert m == {}


def test_two_people_with_name_spellings_are_not_a_mail_drop(tmp_path: Path) -> None:
    """Two people at one home, on liens printed with and without a middle initial, and
    jointly. DEBTORS_SHARED_MAX counts distinct name keys, and each joint string adds its
    whole string as a key of its own, so two people count as six and the home is called a
    mail drop: their own company's lead is lost. The PR's test says 'Two people at one home
    still lead to its company'."""
    home = "1 HOME TEST ST"
    m = _mail(
        tmp_path,
        {"d1": ("QUAX ZORBLE", home), "d2": ("QUAX B ZORBLE", home),
         "d3": ("MIRA ZORBLE", home), "d4": ("MIRA C ZORBLE", home),
         "d5": ("ZORBLE QUAX & MIRA", home), "d6": ("ZORBLE QUAX B & MIRA C", home)},
        {"o1": ("ZORBLE RENTALS LLC", home)},
    )  # fmt: skip
    assert m.get("d1>o1") == "person_at_org_owner_mailing"


def test_co_trustees_trust_is_still_another_familys_trust(tmp_path: Path) -> None:
    """The PR drops HART FAMILY TRUST at DEE FOX's address (another family's trust). Printed
    with CO-TRUSTEES (or CO TTEES) the same trust passes, because COMPANY_FORM's \\bCO\\b
    reads the CO of CO-TRUSTEES as a company form, so is_trust is false."""
    m = _mail(
        tmp_path,
        {"d1": ("QDEE FOXLY", "4 ELM TEST ST"), "d2": ("QEVE FOXLY", "5 ELM TEST ST")},
        {"o1": ("QUIMBY FAMILY TRUST CO-TRUSTEES", "4 ELM TEST ST"),
         "o2": ("QUIMBY FAMILY TRUST CO TTEES", "5 ELM TEST ST")},
    )  # fmt: skip
    assert m == {}


def test_another_familys_trust_sharing_only_a_first_name_is_not_the_debtors(
    tmp_path: Path,
) -> None:
    """A trust named for another family is dropped unless 'the two names share a word'; any
    word of 3+ letters counted, so a shared first name (MIRA) let another family's trust
    through as a company-mailing link, though the surnames differ. What is left is the
    name-change rule's review lead from the trust's settlor name (same address, same first
    name, another surname: a marriage), which that rule asks a person to read."""
    m = _mail(
        tmp_path,
        {"d1": ("MIRA ZORBLE", "4 ELM TEST ST")},
        {"o1": ("MIRA QUIMBY REVOCABLE TRUST", "4 ELM TEST ST")},
    )
    assert m == {"d1>o1": "person_name_change_address"}


def test_another_tenants_company_sharing_only_a_first_name_is_not_the_debtors(
    tmp_path: Path,
) -> None:
    """Debtor prints no unit, the company's bill goes to unit 12 of the building: another
    tenant unless the names share a word. JAMES in ST JAMES PLACE LLC is not the debtor's
    surname."""
    m = _mail(
        tmp_path,
        {"d1": ("JAMES ZORBLE", "5 TOWER TEST ST")},
        {"o1": ("ST JAMES PLACE LLC", "5 TOWER TEST ST APT 12")},
    )
    assert m == {}


def test_a_surname_on_the_trade_word_list_is_still_a_person(tmp_path: Path) -> None:
    """LODGE (also CENTER, MARKET, STORE, TOWN, BANK...) is on NOT_A_PERSON, so a person
    surnamed LODGE is read as a business, and LODGE is also struck from the words the names
    may share: the debtor's own company at the debtor's own address, same unit, is lost."""
    m = _mail(
        tmp_path,
        {"d1": ("QUAX LODGE", "8 HOME TEST ST")},
        {"o1": ("LODGE FAMILY HOLDINGS LLC", "8 HOME TEST ST")},
    )
    assert m.get("d1>o1") == "person_at_org_owner_mailing"


def test_a_commonwealth_is_a_public_owner_like_a_state(tmp_path: Path) -> None:
    """PUBLIC_OWNER drops CITY OF / STATE OF owners; PA, KY, MA and VA print themselves as
    COMMONWEALTH OF, which the pattern does not name."""
    m = _mail(
        tmp_path,
        {"d1": ("QCY DOEL", "3 ELM TEST ST")},
        {"o1": ("COMMONWEALTH OF PENNSYLVANIA", "3 ELM TEST ST")},
    )
    assert m == {}
