"""Identity graph: chains of links across steps, auto vs review, hubs not crossed."""

from __future__ import annotations

import itertools
from pathlib import Path

import duckdb
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from equity.matching import graph
from equity.matching.resolve import run

from .test_resolve import _addr, _write


def _lake(tmp_path: Path, n_hub_clients: int = 0) -> Path:
    """ANN LEE (d1) is an officer of LEE VENTURES (registry B1), which owns p1 (owner o1):
    a chain debtor -> company -> owner -> parcel. BO RAY (d2) matches owner o2 by name and
    ZIP only (review). Registry B9 is a registered agent that also serves CLIENT companies."""
    lk = tmp_path / "lake"
    d, o, r = lk / "s.debts", lk / "s.parcels", lk / "s.sos"
    _write(d / "address" / "0.parquet", [_addr("da", "5 OAK LN", "10001"),
                                         _addr("db", "6 ELM ST", "10001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "ANN LEE", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "da"},
        {"party_id": "d2", "raw_name": "BO RAY", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "db"}])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "s.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    owners = [
        ("o1", "LEE VENTURES INC", "org", "LEE VENTURES", None, "p1"),
        ("o2", "RAY BO", "unknown", None, "m2", "p2"),
    ]
    owners += [(f"c{i}", f"CLIENT {i} LLC", "org", f"CLIENT {i}", None, f"q{i}")
               for i in range(n_hub_clients)]  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("m2", "9 MAIL RD", "10001")])
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in owners])
    biz = [{"sos_id": "B1", "name": "Lee Ventures, Inc.", "status": "Active"}]
    biz += [{"sos_id": f"C{i}", "name": f"Client {i} LLC", "status": "Active"}
            for i in range(n_hub_clients)]  # fmt: skip
    _write(r / "business" / "0.parquet", biz)
    _write(r / "party" / "0.parquet", [
        {"party_id": "h1", "raw_name": "ANN LEE", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "ha"},
        {"party_id": "h9", "raw_name": "AGENT SERVICES", "party_kind": "unknown",
         "org_name_norm": None, "address_id": None}])  # fmt: skip
    _write(
        r / "address" / "0.parquet",
        [{"address_id": "ha", "line1": "5 OAK LN", "city": "X", "state": "NY", "zip5": "10001"}],
    )
    roles = [
        {"sos_id": "B1", "party_id": "h1", "role": "officer", "title": "PRESIDENT"},
        {"sos_id": "B1", "party_id": "h9", "role": "agent", "title": "AGENT"},
    ]
    roles += [{"sos_id": f"C{i}", "party_id": "h9", "role": "agent", "title": "AGENT"}
              for i in range(n_hub_clients)]  # fmt: skip
    _write(r / "business_role" / "0.parquet", roles)
    return lk


def test_chains_across_steps_reach_parcels(tmp_path: Path) -> None:
    out = tmp_path / "out"
    result = run(_lake(tmp_path), out, ["s.debts"], ["s.parcels"], registry_sources=["s.sos"])
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    person = dict(q("SELECT party_id, person_id FROM 'OUT/person_of.parquet'"))
    reach = {
        (r[0], r[1]): r[2:]
        for r in q("SELECT person_id, parcel_uid, strength, direct FROM 'OUT/person_reach.parquet'")
    }
    # ANN LEE -> officer of B1 -> B1 is owner o1 -> p1: every step automatic, no direct match.
    assert reach[(person["d1"], "p1")] == ("auto", False)
    # BO RAY's only link is name + ZIP: p2 is a review lead, not an automatic reach.
    assert reach[(person["d2"], "p2")] == ("review", False)
    assert (person["d1"], "p2") not in reach and (person["d2"], "p1") not in reach
    edges = set(q("SELECT link FROM 'OUT/graph_edges.parquet'"))
    assert {("debtor_company",), ("owner_company",), ("owns",), ("same_person",),
            ("debtor_owner",), ("role_holder",)} <= edges  # fmt: skip
    g = result["graph"]
    assert isinstance(g, dict)
    assert g["people_reaching_parcels_by_chain_auto"] == 1 and g["hubs"] == 0


def test_a_set_too_big_lists_its_automatic_reach_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Over the limit, BO RAY's review reach (p2) is not listed; ANN LEE's automatic one (p1)
    is, and the summary counts the sets cut."""
    monkeypatch.setattr(graph, "REACH_PAIRS_MAX", 0)
    out = tmp_path / "out"
    result = run(_lake(tmp_path), out, ["s.debts"], ["s.parcels"], registry_sources=["s.sos"])
    sql = f"SELECT parcel_uid, strength FROM '{(out / 'person_reach.parquet').as_posix()}'"
    assert duckdb.connect().execute(sql).fetchall() == [("p1", "auto")]
    g = result["graph"]
    assert isinstance(g, dict)
    assert g["sets_with_review_reach_not_listed"] == 2


def test_a_hub_is_not_a_chain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The registered agent serves B1 and four CLIENT companies. Above the hub limit, ANN
    LEE's chain through B1 does not run on through the agent to the clients' parcels."""
    monkeypatch.setattr(graph, "HUB_MAX_DEGREE", 4)  # B1 has 4 links
    out = tmp_path / "out"
    run(_lake(tmp_path, n_hub_clients=4), out, ["s.debts"], ["s.parcels"],
        registry_sources=["s.sos"])  # fmt: skip
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    assert q("SELECT node FROM 'OUT/graph_nodes.parquet' WHERE hub") == [("officer:h9",)]
    person = dict(q("SELECT party_id, person_id FROM 'OUT/person_of.parquet'"))
    lots = {r[0] for r in q(f"SELECT parcel_uid FROM 'OUT/person_reach.parquet' "
                            f"WHERE person_id = '{person['d1']}'")}  # fmt: skip
    assert lots == {"p1"}  # not q0..q3


def test_one_owners_parcels_are_reached_together(tmp_path: Path) -> None:
    """JOHN KING (d1) matches his home p1 (situs and mailing 1 ELM ST). His rental p2 mails
    to 1 ELM ST APT 2 (his building) and p3 to a PO box that p2 also uses as its other
    record's address: one owner across p1-p3 (auto). Another JOHN KING in the same ZIP at
    another address (p4) is only a review lead; KING CO LLC (an organization, d2) reaches every
    parcel recorded under its name."""
    lk = tmp_path / "lake"
    d, o = lk / "s.debts", lk / "s.parcels"
    _write(d / "address" / "0.parquet", [_addr("da", "1 ELM ST", "10001"),
                                         _addr("db", "50 MAIN ST", "10001")])  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "JOHN KING", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "da"},
        {"party_id": "d2", "raw_name": "KING CO LLC", "party_kind": "org",
         "org_name_norm": "KING CO", "address_id": "db"}])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "s.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    _write(o / "address" / "0.parquet", [
        _addr("h", "1 ELM ST", "10001"), _addr("h2", "1 ELM ST APT 2", "10001"),
        _addr("r2", "7 OAK ST", "10001"), _addr("box", "PO BOX 9", "10001"),
        _addr("r3", "8 OAK ST", "10001"), _addr("x", "99 FAR RD", "10001"),
        _addr("c", "50 MAIN ST", "10001"), _addr("c2", "60 WEST AVE", "10002")])  # fmt: skip
    # (record, name, kind, norm, mailing, parcel, situs)
    rows = [("o1", "KING JOHN", "unknown", None, "h", "p1", "h"),
            ("o2", "KING JOHN", "unknown", None, "h2", "p2", "r2"),
            ("o2b", "KING JOHN", "unknown", None, "box", "p2", "r2"),
            ("o3", "KING JOHN", "unknown", None, "box", "p3", "r3"),
            ("o4", "KING JOHN", "unknown", None, "x", "p4", "x"),
            ("o5", "KING CO LLC", "org", "KING CO", "c", "p5", "c"),
            ("o6", "KING CO LLC", "org", "KING CO", "c2", "p6", "c2")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": m} for k, n, kind, norm, m, _, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u, _ in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [
        {"parcel_uid": u, "situs_address_id": s} for u, s in
        sorted({(r[5], r[6]) for r in rows})])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["s.debts"], ["s.parcels"])
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    person = dict(q("SELECT party_id, person_id FROM 'OUT/person_of.parquet'"))
    reach = {
        (r[0], r[1]): r[2]
        for r in q("SELECT person_id, parcel_uid, strength FROM 'OUT/person_reach.parquet'")
    }
    john = {u: s for (pid, u), s in reach.items() if pid == person["d1"]}
    assert john == {"p1": "auto", "p2": "auto", "p3": "auto", "p4": "review"}
    king_co = {u for (pid, u), s in reach.items() if pid == person["d2"] and s == "auto"}
    assert king_co == {"p5", "p6"}


def test_a_shared_parcel_does_not_join_its_co_owners(tmp_path: Path) -> None:
    """ANN LEE (d1) co-owns p1 with BO RAY (d2), whose own p2 mails to the same house: BO RAY
    reaches p1 and p2, ANN only p1 (the house she shares does not make her BO RAY)."""
    lk = tmp_path / "lake"
    d, o = lk / "s.debts", lk / "s.parcels"
    _write(d / "address" / "0.parquet", [_addr("da", "1 ELM ST", "10001")])
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "ANN LEE", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "da"},
        {"party_id": "d2", "raw_name": "BO RAY", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "da"}])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{n}", "party_id": f"d{n}", "role": "debtor"} for n in (1, 2)],
    )
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": f"i{n}", "source_id": "s.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0} for n in (1, 2)])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("h", "1 ELM ST", "10001")])
    rows = [("o1", "LEE ANN", "h", "p1"), ("o2", "RAY BO", "h", "p1"), ("o3", "RAY BO", "h", "p2")]
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": m} for k, n, m, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, _, _, u in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p1"}, {"parcel_uid": "p2"}])
    out = tmp_path / "out"
    run(lk, out, ["s.debts"], ["s.parcels"])
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    person = dict(q("SELECT party_id, person_id FROM 'OUT/person_of.parquet'"))

    def lots(d: str) -> set[str]:
        sql = f"SELECT parcel_uid FROM 'OUT/person_reach.parquet' WHERE person_id = '{person[d]}'"
        return {r[0] for r in q(sql)}

    assert lots("d2") == {"p1", "p2"}
    assert lots("d1") == {"p1"}


def test_a_household_member_is_linked_but_never_reached(tmp_path: Path) -> None:
    """JOHN SMITH (d1) owns p1 at 1 ELM ST; MARY SMITH owns p2 there too: a household link
    (a spouse or relative), not a parcel John reaches. A different surname is no household."""
    lk = tmp_path / "lake"
    d, o = lk / "s.debts", lk / "s.parcels"
    _write(d / "address" / "0.parquet", [_addr("da", "1 ELM ST", "10001")])
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "JOHN SMITH", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "da"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "s.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("h", "1 ELM ST", "10001")])
    rows = [("o1", "SMITH JOHN", "p1"), ("o2", "SMITH MARY", "p2"), ("o3", "JONES MARY", "p3")]
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": "unknown", "org_name_norm": None,
         "address_id": "h"} for k, n, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, _, u in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in rows])
    out = tmp_path / "out"
    result = run(lk, out, ["s.debts"], ["s.parcels"])
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    assert q("SELECT owner_party_id, parcel_uid, surname FROM 'OUT/households.parquet'") == [
        ("o2", "p2", "SMITH")]  # fmt: skip
    assert {r[0] for r in q("SELECT parcel_uid FROM 'OUT/person_reach.parquet'")} == {"p1"}
    g = result["graph"]
    assert isinstance(g, dict) and g["household_links"] == 1


def test_company_networks_reach_officers_homes_and_sister_companies(tmp_path: Path) -> None:
    """ACME LLC (d1) owes; its manager ANN LEE files from 5 OAK LN, where she owns her home
    (p1): the company reaches it. ANN LEE also manages BETA LLC (another filing, same
    address), which owns p2: one officer, so ACME reaches BETA's parcel too. GAMMA LLC's
    agent files from that address as well: a shared-address lead (review) to p3."""
    lk = tmp_path / "lake"
    d, o, r = lk / "s.debts", lk / "s.parcels", lk / "s.sos"
    _write(d / "address" / "0.parquet", [_addr("da", "9 WORK ST", "10001")])
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "ACME LLC", "party_kind": "org",
         "org_name_norm": "ACME", "address_id": "da"}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "s.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("h", "5 Oak Lane", "10001")])
    rows = [("o1", "LEE ANN", "unknown", None, "h", "p1"),
            ("o2", "BETA LLC", "org", "BETA", None, "p2"),
            ("o3", "GAMMA LLC", "org", "GAMMA", None, "p3")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a, _ in rows])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in rows])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in rows])
    _write(r / "business" / "0.parquet", [
        {"sos_id": "B1", "name": "Acme LLC", "status": "Active"},
        {"sos_id": "B2", "name": "Beta LLC", "status": "Active"},
        {"sos_id": "B3", "name": "Gamma LLC", "status": "Active"}])  # fmt: skip
    _write(r / "party" / "0.parquet", [
        {"party_id": "h1", "raw_name": "ANN LEE", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "ra"},
        {"party_id": "h2", "raw_name": "LEE ANN", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "ra"},
        {"party_id": "h3", "raw_name": "CY DOE", "party_kind": "unknown",
         "org_name_norm": None, "address_id": "ra"}])  # fmt: skip
    _write(
        r / "address" / "0.parquet",
        [{"address_id": "ra", "line1": "5 OAK LN", "city": "X", "state": "NY", "zip5": "10001"}],
    )
    _write(r / "business_role" / "0.parquet", [
        {"sos_id": "B1", "party_id": "h1", "role": "manager", "title": "MANAGER"},
        {"sos_id": "B2", "party_id": "h2", "role": "manager", "title": "MANAGER"},
        {"sos_id": "B3", "party_id": "h3", "role": "agent", "title": "AGENT"}])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["s.debts"], ["s.parcels"], registry_sources=["s.sos"])
    con = duckdb.connect()
    reach = dict(
        con.execute(
            f"SELECT parcel_uid, strength FROM '{out.as_posix()}/person_reach.parquet'"
        ).fetchall()
    )
    assert reach == {"p1": "auto", "p2": "auto", "p3": "review"}


def test_a_company_owned_by_a_company_is_followed_to_its_property(tmp_path: Path) -> None:
    """ACME LLC (d1) owes; its sole member is HOLDCO LLC, whose own entity (B2) owns p2 on
    the roll: ACME reaches HOLDCO's parcel through the member company."""
    lk = tmp_path / "lake"
    d, o, r = lk / "s.debts", lk / "s.parcels", lk / "s.sos"
    _write(d / "party" / "0.parquet", [
        {"party_id": "d1", "raw_name": "ACME LLC", "party_kind": "org",
         "org_name_norm": "ACME", "address_id": None}])  # fmt: skip
    _write(d / "instrument_party" / "0.parquet",
           [{"instrument_uid": "i1", "party_id": "d1", "role": "debtor"}])  # fmt: skip
    _write(d / "instrument" / "0.parquet", [
        {"instrument_uid": "i1", "source_id": "s.debts", "doc_type": "TAX_LIEN_STATE",
         "recorded_on": "2025-01-01", "principal_amount": 10.0}])  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": "o2", "raw_name": "HOLDCO LLC", "party_kind": "org",
         "org_name_norm": "HOLDCO", "address_id": None}])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet", [{"parcel_uid": "p2", "party_id": "o2"}])
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": "p2"}])
    _write(r / "business" / "0.parquet", [
        {"sos_id": "B1", "name": "Acme LLC", "status": "Active"},
        {"sos_id": "B2", "name": "Holdco, LLC", "status": "Active"}])  # fmt: skip
    _write(r / "party" / "0.parquet", [
        {"party_id": "h1", "raw_name": "HOLDCO LLC", "party_kind": "org",
         "org_name_norm": "HOLDCO", "address_id": None}])  # fmt: skip
    _write(
        r / "business_role" / "0.parquet",
        [{"sos_id": "B1", "party_id": "h1", "role": "member", "title": "MEMBER"}],
    )
    out = tmp_path / "out"
    run(lk, out, ["s.debts"], ["s.parcels"], registry_sources=["s.sos"])
    con = duckdb.connect()
    reach = dict(
        con.execute(
            f"SELECT parcel_uid, strength FROM '{out.as_posix()}/person_reach.parquet'"
        ).fetchall()
    )
    assert reach == {"p2": "auto"}


def _ident(folder: Path, rows: list[tuple[str, str, str]]) -> None:
    _write(folder / "party_identifier" / "0.parquet", [
        {"party_id": p, "sos_id": None, "id_type": t, "id_value": v, "issuer": None}
        for p, t, v in rows])  # fmt: skip


def test_an_identifier_joins_records_whatever_their_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ACME HOLDINGS LLC (d1) and the roll's A H L INC (o1) carry one EIN, printed two ways:
    one party, so d1 reaches p1 though no name rule meets them. BO RAY (d2) and RAY ROBERT
    (o2) share a phone: a review lead only (a household or office shares phones). An EIN
    that more than ID_MAX_SHARED records carry (o3-o5, d3) joins nothing. CY DOE (d4) has no
    identifier and still matches by name and address: an identifier never blocks a link."""
    monkeypatch.setattr(graph, "ID_MAX_SHARED", 3)
    lk = tmp_path / "lake"
    d, o = lk / "s.debts", lk / "s.parcels"
    _write(d / "address" / "0.parquet", [_addr("da", "1 ELM ST", "10001")])
    debtors = [("d1", "ACME HOLDINGS LLC", "org", "ACME HOLDINGS", None),
               ("d2", "BO RAY", "unknown", None, None),
               ("d3", "ZED CO LLC", "org", "ZED CO", None),
               ("d4", "CY DOE", "unknown", None, "da")]  # fmt: skip
    _write(d / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a in debtors])  # fmt: skip
    _write(
        d / "instrument_party" / "0.parquet",
        [{"instrument_uid": f"i{k}", "party_id": k, "role": "debtor"} for k, *_ in debtors],
    )
    _write(
        d / "instrument" / "0.parquet",
        [
            {
                "instrument_uid": f"i{k}",
                "source_id": "s.debts",
                "doc_type": "TAX_LIEN_STATE",
                "recorded_on": "2025-01-01",
                "principal_amount": 10.0,
            }
            for k, *_ in debtors
        ],
    )
    _ident(d, [("d1", "ein", "12-3456789"), ("d2", "phone", "(212) 555-0100"),
               ("d3", "ein", "99-0000001")])  # fmt: skip
    _write(o / "address" / "0.parquet", [_addr("h", "1 Elm Street", "10001")])
    owners = [("o1", "A H L INC", "org", "A H L", None, "p1"),
              ("o2", "RAY ROBERT", "unknown", None, None, "p2"),
              ("o3", "X1 LLC", "org", "X1", None, "p3"), ("o4", "X2 LLC", "org", "X2", None, "p4"),
              ("o5", "X3 LLC", "org", "X3", None, "p5"),
              ("o6", "DOE CY", "unknown", None, "h", "p6")]  # fmt: skip
    _write(o / "party" / "0.parquet", [
        {"party_id": k, "raw_name": n, "party_kind": kind, "org_name_norm": norm,
         "address_id": a} for k, n, kind, norm, a, _ in owners])  # fmt: skip
    _write(o / "owner_snapshot" / "0.parquet",
           [{"parcel_uid": u, "party_id": k} for k, *_, u in owners])  # fmt: skip
    _write(o / "parcel" / "0.parquet", [{"parcel_uid": u} for *_, u in owners])
    _ident(o, [("o1", "ein", "123456789"), ("o2", "phone", "1-212-555-0100"),
               ("o3", "ein", "990000001"), ("o4", "ein", "990000001"),
               ("o5", "ein", "990000001")])  # fmt: skip
    out = tmp_path / "out"
    run(lk, out, ["s.debts"], ["s.parcels"])
    con = duckdb.connect()
    q = lambda sql: con.execute(sql.replace("OUT", out.as_posix())).fetchall()  # noqa: E731
    person = dict(q("SELECT party_id, person_id FROM 'OUT/person_of.parquet'"))
    reach = {
        (r[0], r[1]): r[2]
        for r in q("SELECT person_id, parcel_uid, strength FROM 'OUT/person_reach.parquet'")
    }
    assert reach[(person["d1"], "p1")] == "auto"
    assert reach[(person["d2"], "p2")] == "review"
    assert not any(pid == person["d3"] for pid, _ in reach)
    assert reach[(person["d4"], "p6")] == "auto"


def _reference_components(nodes: list[str], edges: list[tuple[str, str]]) -> dict[str, str]:
    """The pass-by-pass minimum-label propagation graph.py used before the recursive query."""
    label = {n: n for n in nodes}
    adj: dict[str, set[str]] = {n: set() for n in nodes}
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    changed = True
    while changed:
        nxt = {n: min([label[n], *(label[m] for m in adj[n])]) for n in nodes}
        changed = nxt != label
        label = nxt
    return label


@settings(max_examples=60, deadline=None)
@given(st.data())
def test_recursive_components_match_label_propagation(data: st.DataObject) -> None:
    n = data.draw(st.integers(min_value=1, max_value=25))
    nodes = [f"n{i:02d}" for i in range(n)]
    pairs = data.draw(st.lists(st.tuples(st.sampled_from(nodes), st.sampled_from(nodes)),
                               max_size=40))  # fmt: skip
    kinds = data.draw(st.lists(st.sampled_from(["person", "person", "parcel"]),
                               min_size=n, max_size=n))  # fmt: skip
    hubs = data.draw(st.lists(st.booleans(), min_size=n, max_size=n))
    decisions = data.draw(st.lists(st.sampled_from(["auto", "review"]), min_size=len(pairs),
                                   max_size=len(pairs)))  # fmt: skip
    con = duckdb.connect()
    con.execute("CREATE TEMP TABLE graph_nodes (node VARCHAR, kind VARCHAR, hub BOOLEAN)")
    con.executemany("INSERT INTO graph_nodes VALUES (?, ?, ?)",
                    list(zip(nodes, kinds, hubs, strict=True)))  # fmt: skip
    con.execute("CREATE TEMP TABLE graph_edges (src VARCHAR, dst VARCHAR, decision VARCHAR)")
    if pairs:
        rows = [(a, b, d) for (a, b), d in zip(pairs, decisions, strict=True)]
        con.executemany("INSERT INTO graph_edges VALUES (?, ?, ?)", rows)
    graph._components(con, ("auto",), "comp_auto")
    graph._components(con, ("auto", "review"), "comp_any")
    got = {r[0]: (r[1], r[2]) for r in con.execute(
        "SELECT node, comp_auto, comp_any FROM graph_nodes").fetchall()}  # fmt: skip
    blocked = {nd for nd, k, h in zip(nodes, kinds, hubs, strict=True) if h or k == "parcel"}
    for col, allowed in ((0, {"auto"}), (1, {"auto", "review"})):
        edges = [(a, b) for (a, b), d in zip(pairs, decisions, strict=True)
                 if d in allowed and a not in blocked and b not in blocked]  # fmt: skip
        want = _reference_components(nodes, edges)
        assert {nd: got[nd][col] for nd in nodes} == want


def test_long_chains_have_no_cap() -> None:
    """A chain far longer than the old 200-pass cap still ends in one set."""
    con = duckdb.connect()
    nodes = [f"n{i:04d}" for i in range(500)]
    con.execute("CREATE TEMP TABLE graph_nodes (node VARCHAR, kind VARCHAR, hub BOOLEAN)")
    con.executemany("INSERT INTO graph_nodes VALUES (?, 'person', false)", [[x] for x in nodes])
    con.execute("CREATE TEMP TABLE graph_edges (src VARCHAR, dst VARCHAR, decision VARCHAR)")
    con.executemany("INSERT INTO graph_edges VALUES (?, ?, 'auto')",
                    list(itertools.pairwise(nodes)))  # fmt: skip
    graph._components(con, ("auto",), "comp_auto")
    row = con.execute(
        "SELECT count(DISTINCT comp_auto), min(comp_auto) FROM graph_nodes"
    ).fetchone()
    assert row == (1, "n0000")
