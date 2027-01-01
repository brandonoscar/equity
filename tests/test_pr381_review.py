"""Review probes for PR #381 (equity.matching.identity). Every name is invented; every street
ends in TEST ST. Runs on the PR head and on the pre-PR code (claude/weak-pair-rules): on the
pre-PR code same_name.parquet does not exist and is read as empty."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import duckdb
import pytest

from equity.matching.resolve import run
from tests.test_resolve import _addr, _write


def _place(aid: str, line1: str | None, where: str | None) -> dict[str, Any]:
    """`where` is a ZIP, or "TOWN, ST"."""
    city, _, state = (where or "").partition(", ")
    zip5, city = (None, city) if state else (where, "")
    return {"address_id": aid, "line1": line1, "city": city or None, "state": state or None,
            "zip5": zip5}  # fmt: skip


def _run(
    tmp_path: Path,
    debts: list[dict[str, Any]],
    cases: dict[str, tuple[str, str, str]] | None = None,
    shuffle: int | None = None,
) -> tuple[dict[str, str], list[dict[str, Any]]]:
    """debts: {p: party, n: name, a: (line1, where) or None, i: instrument, q: [parcels],
    v: amount, k: party_kind (optional)}. cases: instrument -> (case_uid, court_id, number);
    those instruments are court judgments. Returns party -> person and same_name rows."""
    cases = cases or {}
    lk, out = tmp_path / "lake", tmp_path / "out"
    d, o, c = lk / "zz.debts", lk / "zz.parcels", lk / "zz.court"
    rng = random.Random(shuffle)  # noqa: S311

    def order(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = list(rows)
        if shuffle is not None:
            rng.shuffle(rows)
        return rows

    def kind(x: dict[str, Any]) -> str:
        return str(x.get("k") or ("org" if x["n"].endswith("LLC") else "person"))

    liens = [x for x in debts if x["i"] not in cases]
    judgs = [x for x in debts if x["i"] in cases]
    for folder, mine in ((d, liens), (c, judgs)):
        _write(folder / "address" / "0.parquet", order([
            _place("none", None, None),
            *[_place(f"a{x['p']}", *x["a"]) for x in mine if x["a"]]]))  # fmt: skip
        _write(folder / "party" / "0.parquet", order([
            {"party_id": x["p"], "raw_name": x["n"], "party_kind": kind(x),
             "org_name_norm": x.get("o") or (x["n"] if kind(x) == "org" else None),
             "address_id": f"a{x['p']}" if x["a"] else None}
            for x in [*mine, {"p": "zz", "n": "TESTOWNER NOBODY", "a": None}]]))  # fmt: skip
    _write(d / "instrument_party" / "0.parquet", order([
        {"instrument_uid": x["i"], "party_id": x["p"], "role": "debtor"} for x in liens
    ]) or [{"instrument_uid": "zz", "party_id": "zz", "role": "other"}])  # fmt: skip
    _write(
        d / "instrument" / "0.parquet",
        order(
            list(
                {
                    x["i"]: {
                        "instrument_uid": x["i"],
                        "source_id": "zz.debts",
                        "doc_type": "JUDGMENT_LIEN",
                        "recorded_on": "2026-01-01",
                        "principal_amount": x.get("v", 1.0),
                        "jurisdiction": "99001",
                    }
                    for x in liens
                }.values()
            )
        )
        or [
            {
                "instrument_uid": "zz",
                "source_id": "zz.debts",
                "doc_type": "JUDGMENT_LIEN",
                "recorded_on": "2026-01-01",
                "principal_amount": 1.0,
                "jurisdiction": "99001",
            }
        ],
    )
    _write(d / "instrument_parcel" / "0.parquet", order([
        {"instrument_uid": x["i"], "parcel_uid": q} for x in liens for q in x.get("q", [])
    ]) or [{"instrument_uid": "zz", "parcel_uid": "99001-0"}])  # fmt: skip
    if cases:
        _write(c / "case_party" / "0.parquet", order([
            {"case_uid": cases[x["i"]][0], "party_id": x["p"], "role": "debtor"}
            for x in judgs]))  # fmt: skip
        _write(c / "judgment" / "0.parquet", order(list({x["i"]: {
            "judgment_uid": x["i"], "case_uid": cases[x["i"]][0], "source_id": "zz.court",
            "entered_on": "2026-01-01", "principal": x.get("v", 1.0), "jurisdiction": "99001",
            "judgment_type": "money"} for x in judgs}.values())))  # fmt: skip
        _write(
            c / "court_case" / "0.parquet",
            order(
                list(
                    {
                        u: {
                            "case_uid": u,
                            "source_id": "zz.court",
                            "court_id": court,
                            "case_number_norm": num,
                        }
                        for u, court, num in cases.values()
                    }.values()
                )
            ),
        )
    _write(o / "address" / "0.parquet", [_addr("s1", "900 LOT TEST ST", "10009")])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "99001-9", "situs_address_id": "s1"}])
    _write(o / "party" / "0.parquet", [
        {"party_id": "o9", "raw_name": "TESTOWNER ZED", "party_kind": "person",
         "org_name_norm": None, "address_id": "s1"}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "99001-9", "party_id": "o9"}])
    run(lk, out, ["zz.debts"], ["zz.parcels"], court_sources=["zz.court"] if cases else None)
    con = duckdb.connect()
    person = dict(con.execute(
        f"SELECT party_id, person_id FROM '{out.as_posix()}/person_of.parquet'"
    ).fetchall())  # fmt: skip
    same: list[dict[str, Any]] = []
    if (out / "same_name.parquet").exists():
        cur = con.execute(f"SELECT * FROM '{out.as_posix()}/same_name.parquet' ORDER BY ALL")
        cols = [x[0] for x in cur.description or []]
        same = [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]
    return person, same


def D(
    p: str,
    n: str,
    a: tuple[str | None, str | None] | None,
    i: str,
    q: list[str] | None = None,
    v: float = 1.0,
    k: str | None = None,
) -> dict[str, Any]:
    return {"p": p, "n": n, "a": a, "i": i, "q": q or [], "v": v, "k": k}


def _groups(person: dict[str, str]) -> list[list[str]]:
    by: dict[str, list[str]] = {}
    for p, g in sorted(person.items()):
        by.setdefault(g, []).append(p)
    return sorted(by.values())


# --- 1. Label propagation stops after 12 passes: a long chain of evidence is cut ----------


def test_a_long_chain_of_shared_parcels_is_one_person(tmp_path: Path) -> None:
    """20 liens of one name, no address; lien k names parcels k and k+1, so each lien shares
    a parcel with the next ("a parcel their debts name"). All 20 are connected by evidence."""
    n = 20
    debts = [D(f"d{k:02d}", "TESTOWNER ALPHA SMITH", None, f"i{k:02d}",
               [f"99001-{k:03d}", f"99001-{k + 1:03d}"]) for k in range(1, n + 1)]  # fmt: skip
    person, _ = _run(tmp_path, debts)
    assert len(set(person.values())) == 1, _groups(person)


def test_every_person_id_is_its_own_person(tmp_path: Path) -> None:
    """A person_id is the smallest party of its group, so it must map to itself."""
    n = 20
    debts = [D(f"d{k:02d}", "TESTOWNER ALPHA SMITH", None, f"i{k:02d}",
               [f"99001-{k:03d}", f"99001-{k + 1:03d}"]) for k in range(1, n + 1)]  # fmt: skip
    person, _ = _run(tmp_path, debts)
    bad = {pid: person[pid] for pid in set(person.values()) if person.get(pid) != pid}
    assert bad == {}


# --- 2. A no-suffix record far from the clash is dropped -----------------------------------


def test_no_suffix_record_with_only_the_son_joins_the_son(tmp_path: Path) -> None:
    """SR and JR at 1 ELM TEST ST; JR's two liens name one parcel, the second at 2 OAK TEST ST;
    a record with no suffix at 2 OAK TEST ST, where only the son lives. By the PR's own rule
    (one suffix and none at one address are one person) it joins the son."""
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH SR", ("1 ELM TEST ST", "10001"), "i1"),
        D("d2", "TESTOWNER ALPHA SMITH JR", ("1 ELM TEST ST", "10001"), "i2", ["99001-7"]),
        D("d5", "TESTOWNER ALPHA SMITH JR", ("2 OAK TEST ST", "10002"), "i5", ["99001-7"]),
        D("d6", "TESTOWNER ALPHA SMITH", ("2 OAK TEST ST", "10002"), "i6")])  # fmt: skip
    assert person["d1"] != person["d2"]
    assert person["d2"] == person["d5"]
    assert person["d6"] == person["d5"]


def test_no_suffix_records_at_the_sons_address_after_a_joint_case(tmp_path: Path) -> None:
    """SR (1 ELM TEST ST) and JR (2 OAK TEST ST) are co-defendants in one case; two liens with
    no suffix at 2 OAK TEST ST, where only the son is recorded. They share name and street
    address with each other and with the son."""
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH SR", ("1 ELM TEST ST", "10001"), "j1"),
        D("d2", "TESTOWNER ALPHA SMITH JR", ("2 OAK TEST ST", "10002"), "j1"),
        D("d3", "TESTOWNER ALPHA SMITH", ("2 OAK TEST ST", "10002"), "i3"),
        D("d4", "TESTOWNER ALPHA SMITH", ("2 OAK TEST ST", "10002"), "i4")],
        cases={"j1": ("c1", "zz.superior", "26-1")})  # fmt: skip
    assert person["d1"] != person["d2"]
    assert person["d3"] == person["d4"], _groups(person)
    assert person["d3"] == person["d2"], _groups(person)


# --- 3. Suffix spellings -------------------------------------------------------------------


def test_ii_and_2nd_are_one_suffix(tmp_path: Path) -> None:
    home = ("1 ELM TEST ST", "10001")
    person, same = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH II", home, "i1"),
        D("d2", "TESTOWNER ALPHA SMITH 2ND", home, "i2")])  # fmt: skip
    assert person["d1"] == person["d2"], same


# --- 4. Probes expected to pass (guards) ---------------------------------------------------


def test_same_case_number_at_two_courts_is_two_cases(tmp_path: Path) -> None:
    person, _ = _run(
        tmp_path,
        [
            D("d1", "TESTOWNER ALPHA SMITH", None, "j1"),
            D("d2", "TESTOWNER ALPHA SMITH", None, "j2"),
        ],
        cases={"j1": ("c1", "zz.superior", "26-1"), "j2": ("c2", "zz.district", "26-1")},
    )
    assert person["d1"] != person["d2"]


def test_a_parcel_named_by_one_debt_merges_no_one(tmp_path: Path) -> None:
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH", None, "i1", ["99001-7"]),
        D("d2", "TESTOWNER ALPHA SMITH", None, "i2", ["99001-8"])])  # fmt: skip
    assert person["d1"] != person["d2"]


def test_transitive_address_then_case(tmp_path: Path) -> None:
    """A~B at one address, B~C in one case: A, B, C are one person (union-find)."""
    person, _ = _run(
        tmp_path,
        [
            D("d1", "TESTOWNER ALPHA SMITH", ("1 ELM TEST ST", "10001"), "i1"),
            D("d2", "TESTOWNER ALPHA SMITH", ("1 ELM TEST ST", "10001"), "j2"),
            D("d3", "TESTOWNER ALPHA SMITH", None, "j3"),
        ],
        cases={"j2": ("c2", "zz.superior", "26-5"), "j3": ("c3", "zz.superior", "26-5")},
    )
    assert person["d1"] == person["d2"] == person["d3"]


def test_unit_and_building_case_and_space(tmp_path: Path) -> None:
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH", ("1 Elm Test St  Apt 3", "10001"), "i1"),
        D("d2", "testowner alpha smith", ("1 ELM TEST ST", "10001"), "i2")])  # fmt: skip
    assert person["d1"] == person["d2"]


def test_blank_street_and_zip_only_merge_no_one(tmp_path: Path) -> None:
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH", ("  ", "10001"), "i1"),
        D("d2", "TESTOWNER ALPHA SMITH", ("", "10001"), "i2"),
        D("d3", "TESTOWNER ALPHA SMITH", ("  ", "SPRINGFIELD, IL"), "i3"),
        D("d4", "TESTOWNER ALPHA SMITH", ("  ", "SPRINGFIELD, IL"), "i4")])  # fmt: skip
    assert len(set(person.values())) == 4


def test_person_and_company_of_one_name_stay_apart(tmp_path: Path) -> None:
    home = ("1 ELM TEST ST", "10001")
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH", home, "i1"),
        D("d2", "TESTOWNER ALPHA SMITH", home, "i2", k="org")])  # fmt: skip
    assert person["d1"] != person["d2"]


def test_three_suffixes_at_one_address(tmp_path: Path) -> None:
    home = ("1 ELM TEST ST", "10001")
    person, _ = _run(tmp_path, [
        D("d1", "TESTOWNER ALPHA SMITH SR", home, "i1"),
        D("d2", "TESTOWNER ALPHA SMITH JR", home, "i2"),
        D("d3", "TESTOWNER ALPHA SMITH III", home, "i3"),
        D("d4", "TESTOWNER ALPHA SMITH III", home, "i4")])  # fmt: skip
    assert len({person["d1"], person["d2"], person["d3"]}) == 3
    assert person["d3"] == person["d4"]


def test_same_output_for_shuffled_input(tmp_path: Path) -> None:
    debts = [
        D("d1", "TESTOWNER ALPHA SMITH SR", ("1 ELM TEST ST", "10001"), "i1"),
        D("d2", "TESTOWNER ALPHA SMITH", ("1 ELM TEST ST", "10001"), "i2", ["99001-7"]),
        D("d3", "TESTOWNER ALPHA SMITH", ("2 OAK TEST ST", "10002"), "i3", ["99001-7"]),
        D("d4", "TESTOWNER ALPHA SMITH JR", ("2 OAK TEST ST", "10002"), "i4"),
        D("d5", "TESTOWNER ALPHA SMITH", None, "i5"),
        D("d6", "TESTOWNER BETA SMITH", ("1 ELM TEST ST", "10001"), "i6"),
    ]
    first = _run(tmp_path / "a", debts)
    for seed in (1, 2, 3):
        assert _run(tmp_path / f"s{seed}", debts, shuffle=seed) == first


@pytest.mark.parametrize("n", [6, 8])
def test_chain_within_pass_limit_is_one_person(tmp_path: Path, n: int) -> None:
    debts = [D(f"d{k:02d}", "TESTOWNER ALPHA SMITH", None, f"i{k:02d}",
               [f"99001-{k:03d}", f"99001-{k + 1:03d}"]) for k in range(1, n + 1)]  # fmt: skip
    person, _ = _run(tmp_path, debts)
    assert len(set(person.values())) == 1


# --- 5. Same record: a father and son listed as two debtors ---------------------------------


def test_father_and_son_listed_on_one_record_at_two_addresses_are_two_people(
    tmp_path: Path,
) -> None:
    """One judgment names two debtors, ANN with no suffix at 1 ELM TEST ST and ANN JR at
    2 OAK TEST ST: two parties, two addresses, one of them a son. The record rule makes them
    one person, who owes both and is matched at both homes."""
    person, _ = _run(
        tmp_path,
        [
            D("d1", "TESTOWNER ALPHA SMITH", ("1 ELM TEST ST", "10001"), "i1", v=50000.0),
            D("d2", "TESTOWNER ALPHA SMITH JR", ("2 OAK TEST ST", "10002"), "i1", v=50000.0),
            D("d3", "TESTOWNER ALPHA SMITH JR", ("2 OAK TEST ST", "10002"), "i3", v=9000.0),
        ],
    )
    assert person["d1"] != person["d2"], _groups(person)


# --- 6. A company is split by its owners' suffixes -------------------------------------------


def test_a_company_at_one_address_is_not_split_by_a_father_and_son(tmp_path: Path) -> None:
    """SR and JR at 1 ELM TEST ST; the son trades as TESTOWNER PLUMBING LLC; the company has
    two liens at that address. The company is one company."""
    home = ("1 ELM TEST ST", "10001")
    person, _ = _run(
        tmp_path,
        [
            D("d1", "TESTOWNER ALPHA SMITH SR", home, "i1"),
            D("d2", "TESTOWNER ALPHA SMITH JR DBA TESTOWNER PLUMBING LLC", home, "i2", k="person"),
            {**D("d3", "TESTOWNER PLUMBING LLC", home, "i3"), "o": "TESTOWNER PLUMBING"},
            {**D("d4", "TESTOWNER PLUMBING LLC", home, "i4"), "o": "TESTOWNER PLUMBING"},
        ],
    )
    assert person["d1"] != person["d2"]
    assert person["d3"] == person["d4"], _groups(person)


@pytest.mark.parametrize("k", [3, 4, 5, 6, 8])
def test_a_landlord_with_moving_addresses_is_one_person(tmp_path: Path, k: int) -> None:
    """One name; k mailing addresses over the years, two liens at each; the second lien at
    each address and the first at the next name one parcel. Every link is a shared street
    address or a parcel their debts name."""
    debts = []
    for a in range(k):
        where = (f"{a + 1} ELM TEST ST", f"1{a:04d}")
        debts.append(
            D(
                f"d{a:02d}a",
                "TESTOWNER ALPHA SMITH",
                where,
                f"i{a:02d}a",
                [f"99001-{a:03d}"] if a else [],
            )
        )
        debts.append(
            D(
                f"d{a:02d}b",
                "TESTOWNER ALPHA SMITH",
                where,
                f"i{a:02d}b",
                [f"99001-{a + 1:03d}"] if a < k - 1 else [],
            )
        )
    person, _ = _run(tmp_path, debts)
    assert len(set(person.values())) == 1, _groups(person)
