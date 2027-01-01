"""Hidden parties: everyone the records tie to a debt, name, parcel, case or document.

    uv run python -m equity.connections <ref>                     # two steps out, strongest first
    uv run python -m equity.connections --name "NAME" --state OH
    uv run python -m equity.connections <ref> --json | --store     # the links as data

A ref is source_id:party_id, source_id:instrument_uid, source_id:case_uid, a parcel_uid or
source_id:business:<sos_id>; `party:`, `doc:`, `case:`, `parcel:` or `business:` in front says
which when one id could be two of them.

Every link is one row (LINK_COLUMNS), like a step in a chain of title: from, to, type,
strength, the document that shows it, its date and both roles. `find_again` looks a stored
link up from its reference alone. The rules are config/link_rules.yaml: five fixed strengths
(1 owes, 2 same record, 3 same identity, 4 review, 5 lead only), and a path is as strong as
its weakest link; "owes" needs one debt all the way along it. Nothing here says that anyone is
liable, and nothing is scored.

A step goes from one name to the next through a record. Another record of the same person
(the matcher's grade A or B, search.grade_pair) is not a step of its own, so "debtor, their
registry record, the company, its other member" is two steps. Leads (a shared name or
address), registered agents, lenders, creditors, plaintiffs and trustees, and anything tied to
more than limits.max_records records are listed and never followed (the hub rule of
equity.matching.graph). `cut` and `hubs` say what was left out, so a cut is never silent.

Restricted debt kinds and names on a suppression list are left out, as in every search.
"""

# ruff: noqa: S608 - every value in SQL text here is quoted by search._in() or is a constant
from __future__ import annotations

import argparse
import json
import math
import re
import threading
import time
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, TypeGuard

import duckdb
import yaml

from equity import search_index
from equity.forensic import org_records
from equity.matching.names import owner_name_variants
from equity.search import (
    HUB_ROLES,
    MAX_SAME_NAME,
    _doc_table,
    _has,
    _in,
    _named,
    _rows,
    grade_pair,
    pair_names,
    suppressed,
    suppression_keys,
)
from equity.search_index import DEFAULT_DB, connect, restricted_sources

RULES = Path(__file__).resolve().parents[2] / "config" / "link_rules.yaml"
STORE = Path("data/derived/connections")
LINK_COLUMNS = {
    "from_node": "VARCHAR",
    "from_name": "VARCHAR",
    "to_node": "VARCHAR",
    "to_name": "VARCHAR",
    "type": "VARCHAR",
    "strength": "INTEGER",
    "via": "VARCHAR",
    "document": "VARCHAR",
    "dated": "DATE",
    "from_role": "VARCHAR",
    "to_role": "VARCHAR",
    "note": "VARCHAR",
    "step": "INTEGER",
    "path_strength": "INTEGER",
}
Pair = tuple[str, str]  # (source_id, id)


@lru_cache(maxsize=4)
def rules(path: Path = RULES) -> dict[str, Any]:
    """config/link_rules.yaml, checked: every type has one of the five strengths, and a lead
    is never followed."""
    cfg: dict[str, Any] = yaml.safe_load(path.read_text())
    if sorted(cfg["strengths"]) != [1, 2, 3, 4, 5]:
        raise ValueError("link_rules.yaml: strengths must be 1 to 5")
    for name, t in cfg["link_types"].items():
        if t["strength"] not in cfg["strengths"]:
            raise ValueError(f"link_rules.yaml: {name} has no such strength {t['strength']}")
        if t["strength"] == 5 and t["follow"]:
            raise ValueError(f"link_rules.yaml: {name} is a lead and cannot be followed")
    return cfg


@dataclass(frozen=True)
class Link:
    """One link between two nodes, with the record that shows it. A node is `party:`, `business:`,
    `doc:`, `case:`, `parcel:` or `address:` and the record's own ref; a second name printed
    inside a party's name is that party's node with `#<name>` after it."""

    src: str
    dst: str
    type: str
    via: str  # the kind of record: document, case, judgment, parcel, registry, name, address
    document: str
    dated: date | None = None
    src_role: str | None = None
    dst_role: str | None = None
    note: str = ""

    @property
    def strength(self) -> int:
        return int(rules()["link_types"][self.type]["strength"])

    @property
    def follow(self) -> bool:
        return bool(rules()["link_types"][self.type]["follow"])


@dataclass
class Reach:
    """The best path found to a node: its weakest link, its steps and the links themselves."""

    strength: int
    step: int
    path: tuple[Link, ...]
    root: str  # the record this one is the same identity as (itself when none)
    follow: bool = True

    @property
    def rank(self) -> tuple[int, bool, int, int, int]:
        """Strongest, then followed, then nearest, then in the order link_rules.yaml lists types."""
        types = list(rules()["link_types"])
        return (
            self.strength,
            not self.follow,
            self.step,
            len(self.path),
            types.index(self.path[-1].type) if self.path else -1,
        )


@dataclass
class Walk:
    start: list[str]
    best: dict[str, Reach] = field(default_factory=dict)
    links: list[Link] = field(default_factory=list)
    names: dict[str, dict[str, Any]] = field(default_factory=dict)
    hubs: dict[str, dict[str, Any]] = field(default_factory=dict)
    cut: list[str] = field(default_factory=list)
    grades: int = 0
    debt_dates: dict[str, set[date]] = field(default_factory=lambda: defaultdict(set))
    deadline: float = math.inf

    def check_time(self) -> None:
        if time.monotonic() > self.deadline:
            raise TimeoutError


def _node(kind: str, src: str, ident: str) -> str:
    return f"{kind}:{src}:{ident}"


def _pair(node: str) -> Pair:
    """(source_id, id) of a party, business, doc or case node."""
    _kind, src, ident = node.split(":", 2)
    return src, ident


def _ref(node: str) -> str:
    """The node as the rest of the tooling cites it."""
    kind, rest = node.split(":", 1)
    if kind == "business":
        src, ident = rest.split(":", 1)
        return f"{src}:business:{ident}"
    return rest


def _limit(name: str) -> int:
    return int(rules()["limits"][name])


def _chunks(rows: list[dict[str, Any]], key: str) -> dict[Any, list[dict[str, Any]]]:
    out: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        out[(r["source_id"], r[key])].append(r)
    return out


def _at(con: duckdb.DuckDBPyConnection, table: str, col: str, values: Iterable[str | None]) -> str:
    """The SQL condition "col is one of values": by row position when the index stores locators
    (search_index.by_key, pull request 320), else by literal keys, which is a scan unless the
    table is sorted by col."""
    keys = {str(v) for v in values if v is not None}
    by_key = getattr(search_index, "by_key", None)
    return str(by_key(con, table, col, keys)) if by_key and keys else f"{col} IN {_in(keys)}"


def _fetch(
    con: duckdb.DuckDBPyConnection, table: str, cols: str, key: str, pairs: Iterable[Pair]
) -> list[dict[str, Any]]:
    """Rows of `table` for these (source_id, key) pairs, without restricted sources."""
    want, hidden = set(pairs), restricted_sources()
    if not want or not _has(con, table):
        return []
    sql = (
        f"SELECT source_id, {cols} FROM {table} WHERE {_at(con, table, key, (i for _s, i in want))}"
    )
    return [
        r
        for r in _rows(con, sql, [])
        if (r["source_id"], r[key]) in want and r["source_id"] not in hidden
    ]


# -- what one record says ------------------------------------------------------------------------


def _doc_type(d: dict[str, Any], a: str, b: str, dates: Iterable[date]) -> tuple[str, str]:
    """(link type, note) between two parties on one document, from its type and their roles."""
    cfg = rules()
    quiet, owing = cfg["not_followed_roles"], cfg["owing_roles"]
    if b == "trustee":
        return "trustee", ""
    if a in quiet or b in quiet:
        return ("not_followed_party" if b in quiet else "named_with_it"), ""
    kind = d["doc_type"]
    if kind in cfg["debt_doc_types"] or kind in cfg["loan_doc_types"]:
        if a in owing and b in owing:
            return ("co_debtor" if kind in cfg["debt_doc_types"] else "co_borrower"), ""
        if {a, b} <= {*owing, "grantor"}:
            return "co_signer", ""
    if kind == "DEED":
        if a == b == "grantee":
            return "co_grantee", ""
        if a == b == "grantor":
            return "co_grantor", ""
        if a == "grantor" and b == "grantee":
            near = _near_debt(d["recorded_on"], dates)
            if near is not None:
                return "got_land", f"{abs(near)} days {'before' if near < 0 else 'after'} a debt"
        if {a, b} == {"grantor", "grantee"}:
            return "deed_other_side", ""
    return "same_document", ""


def _near_debt(on: date | None, dates: Iterable[date]) -> int | None:
    """Days from the closest debt whose window the deed falls in, or None."""
    lo, hi = -_limit("transfer_days_before"), _limit("transfer_days_after")
    days = [(on - d).days for d in dates if on is not None and lo <= (on - d).days <= hi]
    return min(days, key=lambda n: (abs(n), n)) if days else None


def _case_type(a: str, b: str, bankrupt: bool) -> str:
    quiet = rules()["not_followed_roles"]
    if b == "trustee":
        return "trustee"
    if a in quiet or b in quiet:
        return "not_followed_party" if b in quiet else "named_with_it"
    return "joint_bankruptcy" if bankrupt and a == b == "debtor" else "same_case"


DOC_COLS = "instrument_uid, doc_type, doc_type_raw, recorded_on"


def _docs(con: duckdb.DuckDBPyConnection, pairs: Iterable[Pair]) -> dict[Pair, dict[str, Any]]:
    rows = _fetch(con, "instruments", DOC_COLS, "instrument_uid", pairs)
    return {(r["source_id"], r["instrument_uid"]): r for r in rows}


def _on_docs(
    con: duckdb.DuckDBPyConnection, pairs: Iterable[Pair]
) -> dict[Pair, list[dict[str, Any]]]:
    return _chunks(
        _fetch(con, _doc_table(con), "instrument_uid, party_id, role", "instrument_uid", pairs),
        "instrument_uid",
    )


def _too_many(w: Walk, node: str, n: int, what: str) -> bool:
    """Whether a record names more than max_records: then it is listed as a hub instead."""
    if n <= _limit("max_records"):
        return False
    w.hubs[node] = {"ref": _ref(node), "records": n, "what": what}
    return True


def _by_document(
    con: duckdb.DuckDBPyConnection,
    w: Walk,
    parties: set[str],
    mine: dict[str, list[dict[str, Any]]],
) -> Iterator[Link]:
    keys = {(r["source_id"], r["instrument_uid"]) for rs in mine.values() for r in rs}
    docs, on = _docs(con, keys), _on_docs(con, keys)
    for p in parties:
        dates = w.debt_dates[w.best[p].root]
        for r in mine.get(p, []):
            key = (r["source_id"], r["instrument_uid"])
            d = docs.get(key)
            if d is None or _too_many(w, _node("doc", *key), len(on[key]), "names on a document"):
                continue
            for q in on[key]:
                other = _node("party", q["source_id"], q["party_id"])
                if other != p:
                    kind, note = _doc_type(d, r["role"], q["role"], dates)
                    yield Link(
                        p,
                        other,
                        kind,
                        "document",
                        ":".join(key),
                        d["recorded_on"],
                        r["role"],
                        q["role"],
                        note,
                    )


def _obligors(
    con: duckdb.DuckDBPyConnection, uids: Iterable[Pair]
) -> dict[Pair, list[dict[str, Any]]]:
    return _chunks(
        _fetch(
            con,
            "judgment_obligors",
            "judgment_uid, party_id, role, liability",
            "judgment_uid",
            uids,
        ),
        "judgment_uid",
    )


def _judgment_ids(
    con: duckdb.DuckDBPyConnection, key: str, pairs: Iterable[Pair]
) -> dict[Pair, dict[str, Any]]:
    rows = _fetch(con, "judgment_ids", "case_uid, judgment_uid, entered_on", key, pairs)
    return {(r["source_id"], r["judgment_uid"]): r for r in rows}


def _by_case(con: duckdb.DuckDBPyConnection, w: Walk, parties: set[str]) -> Iterator[Link]:
    owed = _fetch(
        con, "judgment_obligors", "judgment_uid, party_id, role", "party_id", map(_pair, parties)
    )
    uids = {(r["source_id"], r["judgment_uid"]) for r in owed}
    ids, obligors = _judgment_ids(con, "judgment_uid", uids), _obligors(con, uids)
    for r in owed:
        key, p = (r["source_id"], r["judgment_uid"]), _node("party", r["source_id"], r["party_id"])
        for q in obligors[key]:
            other = _node("party", q["source_id"], q["party_id"])
            if other != p:
                yield Link(
                    p,
                    other,
                    "co_obligor",
                    "judgment",
                    ":".join(key),
                    ids.get(key, {}).get("entered_on"),
                    r["role"],
                    q["role"],
                    "" if q["liability"] in (None, "unknown") else q["liability"],
                )
    mine = _fetch(con, "case_parties", "case_uid, party_id, role", "party_id", map(_pair, parties))
    cases = {(r["source_id"], r["case_uid"]) for r in mine}
    on = _chunks(
        _fetch(con, "case_parties", "case_uid, party_id, role", "case_uid", cases), "case_uid"
    )
    filed = {
        (r["source_id"], r["case_uid"]): r["filed_on"]
        for r in _fetch(con, "cases", "case_uid, filed_on", "case_uid", cases)
    }
    bankrupt = {
        (r["source_id"], r["case_uid"])
        for r in _fetch(con, "bankruptcies", "case_uid", "case_uid", cases)
    }
    for r in mine:
        key, p = (r["source_id"], r["case_uid"]), _node("party", r["source_id"], r["party_id"])
        if _too_many(w, _node("case", *key), len(on[key]), "names in a case"):
            continue
        for q in on[key]:
            other = _node("party", q["source_id"], q["party_id"])
            if other != p:
                yield Link(
                    p,
                    other,
                    _case_type(r["role"], q["role"], key in bankrupt),
                    "case",
                    ":".join(key),
                    filed.get(key),
                    r["role"],
                    q["role"],
                )


def _owners_of(
    con: duckdb.DuckDBPyConnection, uids: Iterable[str]
) -> dict[str, list[dict[str, Any]]]:
    uids, hidden = set(uids), restricted_sources()
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    sql = "SELECT source_id, party_id, parcel_uid, observed_on FROM owners WHERE "
    for r in _rows(con, sql + _at(con, "owners", "parcel_uid", uids), []) if uids else []:
        if r["source_id"] not in hidden:
            out[r["parcel_uid"]].append(r)
    return out


def _docs_on(con: duckdb.DuckDBPyConnection, uids: Iterable[str]) -> dict[str, set[Pair]]:
    uids, hidden = set(uids), restricted_sources()
    out: dict[str, set[Pair]] = defaultdict(set)
    sql = "SELECT source_id, instrument_uid, parcel_uid FROM instrument_parcels WHERE "
    for r in (
        _rows(con, sql + _at(con, "instrument_parcels", "parcel_uid", uids), []) if uids else []
    ):
        if r["source_id"] not in hidden:
            out[r["parcel_uid"]].add((r["source_id"], r["instrument_uid"]))
    return out


def _by_parcel(
    con: duckdb.DuckDBPyConnection,
    w: Walk,
    parties: set[str],
    mine: dict[str, list[dict[str, Any]]],
) -> Iterator[Link]:
    """Co-owners of a parcel, everyone on the documents recorded against it, and the owners of
    a parcel one of the party's debts names."""
    owns = _fetch(
        con, "owners", "party_id, parcel_uid, observed_on", "party_id", map(_pair, parties)
    )
    held: dict[str, set[str]] = defaultdict(set)
    for r in owns:
        held[_node("party", r["source_id"], r["party_id"])].add(r["parcel_uid"])
    held = {p: u for p, u in held.items() if not _too_many(w, p, len(u), "parcels owned")}
    uids = {u for us in held.values() for u in us}
    owners, docs_on = _owners_of(con, uids), _docs_on(con, uids)
    keys = {k for ks in docs_on.values() for k in ks}
    docs, on = _docs(con, keys), _on_docs(con, keys)
    for p, us in held.items():
        own_docs = {(r["source_id"], r["instrument_uid"]) for r in mine.get(p, [])}
        for u in us:
            node = f"parcel:{u}"
            if not _too_many(w, node, len(owners[u]), "owner records of a parcel"):
                for o in owners[u]:
                    other = _node("party", o["source_id"], o["party_id"])
                    if other != p:
                        same = o["source_id"] == _pair(p)[0]
                        yield Link(
                            p,
                            other,
                            "co_owner" if same else "other_owner_record",
                            "parcel",
                            u,
                            o["observed_on"],
                            "owner",
                            "owner",
                        )
            if _too_many(w, node, len(docs_on[u]), "documents against a parcel"):
                continue
            for key in docs_on[u] - own_docs:
                if key not in docs or len(on[key]) > _limit("max_records"):
                    continue
                for q in on[key]:
                    yield Link(
                        p,
                        _node("party", q["source_id"], q["party_id"]),
                        "on_parcel_document",
                        "document",
                        ":".join(key),
                        docs[key]["recorded_on"],
                        "owner",
                        q["role"],
                        f"{docs[key]['doc_type']} against {u}",
                    )
    owing = {
        (r["source_id"], r["instrument_uid"]): p
        for p in parties
        for r in mine.get(p, [])
        if r["role"] in rules()["owing_roles"]
    }
    yield from _liened_owners(con, w, owing)


def _liened_owners(
    con: duckdb.DuckDBPyConnection, w: Walk, owing: dict[Pair, str]
) -> Iterator[Link]:
    """Owners of record of a parcel that a debt document names, from the party that owes it."""
    lots = _fetch(con, "instrument_parcels", "instrument_uid, parcel_uid", "instrument_uid", owing)
    docs = _docs(con, owing)
    owners = _owners_of(con, {r["parcel_uid"] for r in lots})
    debts = {*rules()["debt_doc_types"], *rules()["loan_doc_types"]}
    for r in lots:
        key = (r["source_id"], r["instrument_uid"])
        if key not in docs or docs[key]["doc_type"] not in debts:
            continue
        who = owners[r["parcel_uid"]]
        if _too_many(w, f"parcel:{r['parcel_uid']}", len(who), "owner records of a parcel"):
            continue
        for o in who:
            other = _node("party", o["source_id"], o["party_id"])
            if other != owing[key]:
                yield Link(
                    owing[key],
                    other,
                    "owner_of_liened_parcel",
                    "document",
                    ":".join(key),
                    docs[key]["recorded_on"],
                    "debtor",
                    "owner",
                    r["parcel_uid"],
                )


ROLE_COLS = "sos_id, party_id, role"


def _by_company(
    con: duckdb.DuckDBPyConnection, w: Walk, parties: set[str], firms: set[str]
) -> Iterator[Link]:
    """Companies a party has a role in, and a company's own officers. A registered agent is
    listed and never followed, from either side."""
    roles = _fetch(con, "business_roles", ROLE_COLS, "party_id", map(_pair, parties))
    staff = _fetch(con, "business_roles", ROLE_COLS, "sos_id", map(_pair, firms))
    firm_keys = {(r["source_id"], r["sos_id"]) for r in roles + staff}
    formed = {
        (r["source_id"], r["sos_id"]): r["formed_on"]
        for r in _fetch(con, "businesses", "sos_id, formed_on", "sos_id", firm_keys)
    }
    for r in _strongest_role(roles):
        key, p = (r["source_id"], r["sos_id"]), _node("party", r["source_id"], r["party_id"])
        kind, note, on = "runs_company", "", formed.get(key)
        debts, owed, firm = w.debt_dates[w.best[p].root], set(), ""
        if r["role"] in rules()["running_roles"] and (firm := _runs(w, p)) in w.best:
            mine = w.best.get(_node("business", *key))
            if _node("business", *key) != firm and (mine is None or mine.root != w.best[firm].root):
                owed = w.debt_dates[w.best[firm].root]
        if r["role"] == "registered_agent":
            kind = "registered_agent"
        elif on is not None and debts and on > min(debts):
            kind, note = "later_company", f"formed {(on - min(debts)).days} days after the debt"
        elif on is not None and owed and on > min(owed):
            kind = "successor_company"
            note = f"formed {(on - min(owed)).days} days after a debt of {_name(w, firm)}"
        yield Link(
            p,
            _node("business", *key),
            kind,
            "registry",
            _ref(_node("business", *key)),
            on,
            r["role"],
            "company",
            note,
        )
    for r in _strongest_role(staff):
        key, b = (r["source_id"], r["sos_id"]), _node("business", r["source_id"], r["sos_id"])
        kind = "registered_agent" if r["role"] == "registered_agent" else "company_officer"
        yield Link(
            b,
            _node("party", r["source_id"], r["party_id"]),
            kind,
            "registry",
            _ref(b),
            formed.get(key),
            "company",
            r["role"],
        )


def _runs(w: Walk, party: str) -> str:
    """The company this party was reached as running (itself or by a graded record of the same
    person), or "". An organizer, an incorporator or a role printed as "other" is not shown to
    run it: registries list who filed the papers and where process is served that way."""
    for x in reversed(w.best[party].path):
        if x.type == "company_officer":
            return x.src if x.dst_role in rules()["running_roles"] else ""
        if x.type not in IDENTITY:
            break
    return ""


def _strongest_role(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One row per person and company: a role that runs it, then any other, then its agent."""
    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    runs = rules()["running_roles"]
    for r in sorted(rows, key=lambda r: (r["role"] == "registered_agent", r["role"] not in runs,
                                         str(r["role"]))):  # fmt: skip
        best.setdefault((r["source_id"], r["sos_id"], r["party_id"]), r)
    return list(best.values())


def _by_address(con: duckdb.DuckDBPyConnection, w: Walk, parties: set[str]) -> Iterator[Link]:
    """Other names and companies at a party's street address and ZIP: leads, never followed."""
    ids = {w.names[p]["address_id"]: p for p in parties if w.names.get(p, {}).get("address_id")}
    cols = "address_id, street_key, zip5"
    place = (
        {
            r["address_id"]: (r["street_key"], r["zip5"])
            for r in _rows(
                con,
                f"SELECT {cols} FROM addresses WHERE {_at(con, 'addresses', 'address_id', ids)}",
                [],
            )
            if r["street_key"] and r["zip5"]
        }
        if ids
        else {}
    )
    if not place:
        return
    same: dict[Pair, set[str]] = defaultdict(set)
    streets = _at(con, "addresses", "street_key", (s for s, _z in place.values()))
    for r in _rows(con, f"SELECT {cols} FROM addresses WHERE {streets}", []):
        same[(r["street_key"], r["zip5"])].add(r["address_id"])
    every = {a for k in set(place.values()) for a in same[k]}
    hidden = restricted_sources()
    people: dict[str, list[str]] = defaultdict(list)
    there = _at(con, "names", "address_id", every)
    for r in _rows(con, f"SELECT source_id, party_id, address_id FROM names WHERE {there}", []):
        if r["source_id"] not in hidden:
            people[r["address_id"]].append(_node("party", r["source_id"], r["party_id"]))
    firms: dict[str, list[str]] = defaultdict(list)
    if _has(con, "business_addresses"):
        for r in _rows(
            con,
            f"""SELECT source_id, sos_id, principal_address_id AS p,
                mailing_address_id AS m FROM business_addresses
                WHERE principal_address_id IN {_in(every)} OR mailing_address_id IN {_in(every)}
                """,
            [],
        ):
            for a in {r["p"], r["m"]} & every:
                firms[a].append(_node("business", r["source_id"], r["sos_id"]))
    for p in parties:
        aid = w.names.get(p, {}).get("address_id")
        if aid not in place:
            continue
        here = same[place[aid]]
        at = {q for a in here for q in people[a]} | {b for a in here for b in firms[a]}
        if _too_many(w, f"address:{aid}", len(at), "names at an address"):
            continue
        for q in at - {p}:
            kind = "same_address" if q.startswith("party:") else "company_at_address"
            yield Link(p, q, kind, "address", str(aid))


def _joint_names(w: Walk, parties: set[str]) -> Iterator[Link]:
    """The other people printed inside one owner or debtor name ("SMITH JOHN A & JANE B")."""
    for p in parties:
        raw = w.names.get(p, {}).get("raw_name")
        found = [n for n, kind in owner_name_variants(raw) if kind == "joint"]
        for n in found[1:]:
            yield Link(p, f"{p}#{n}", "joint_name", "name", _ref(p))


def _relations(
    con: duckdb.DuckDBPyConnection, w: Walk, nodes: set[str], leads: bool
) -> Iterator[Link]:
    parties = {n for n in nodes if n.startswith("party:") and "#" not in n}
    firms = {n for n in nodes if n.startswith("business:")}
    if parties:
        yield from _joint_names(w, parties)
        rows = _fetch(
            con,
            "instrument_parties",
            "party_id, instrument_uid, role",
            "party_id",
            map(_pair, parties),
        )
        mine: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            mine[_node("party", r["source_id"], r["party_id"])].append(r)
        keep = _newest(con, w, mine)
        for step in (
            _by_document(con, w, parties, keep),
            _by_case(con, w, parties),
            _by_parcel(con, w, parties, keep),
        ):
            w.check_time()
            yield from step
    w.check_time()
    yield from _by_company(con, w, parties, firms)
    if parties and leads:
        w.check_time()
        yield from _by_address(con, w, parties)


def _newest(
    con: duckdb.DuckDBPyConnection, w: Walk, mine: dict[str, list[dict[str, Any]]]
) -> dict[str, list[dict[str, Any]]]:
    """At most max_records documents per party, newest first; a cut is recorded."""
    most, out = _limit("max_records"), dict(mine)
    for p, rows in mine.items():
        if len(rows) > most:
            docs = _docs(con, {(r["source_id"], r["instrument_uid"]) for r in rows})
            on = {k: d["recorded_on"] or date.min for k, d in docs.items()}
            out[p] = sorted(
                rows,
                key=lambda r: (
                    on.get((r["source_id"], r["instrument_uid"]), date.min),
                    r["instrument_uid"],
                ),
                reverse=True,
            )[:most]
            w.cut.append(f"{_ref(p)}: newest {most} of {len(rows)} documents read")
    return out


# -- one identity --------------------------------------------------------------------------------


def _identities(
    con: duckdb.DuckDBPyConnection, w: Walk, nodes: set[str], leads: bool
) -> Iterator[Link]:
    """Other records of the same person (grade_pair's A or B, else a name-only lead) and a
    company's records under its registered name."""
    parties = {n for n in nodes if n.startswith("party:") and "#" not in n}
    for p in sorted(nodes):
        kind = w.names.get(p, {}).get("party_kind")
        if p.startswith("business:") or (p in parties and kind == "org"):
            w.check_time()
            yield from _company_records(con, w, p)
    keys = {str(w.names[p]["name_key"]) for p in parties if _usable(w.names.get(p))}
    if not keys:
        return
    same: dict[str, list[Pair]] = defaultdict(list)
    hidden, most = restricted_sources(), _limit("max_records")
    for r in _rows(
        con,
        "SELECT source_id, party_id, name_key FROM names "
        f"WHERE name_key IN {_in(keys)} ORDER BY source_id, party_id",
        [],
    ):
        if r["source_id"] not in hidden:
            same[r["name_key"]].append((r["source_id"], r["party_id"]))
    matched = _matcher_pairs(con, parties)
    refs = {":".join(x) for xs in same.values() if len(xs) <= most for x in xs}
    refs |= {_ref(n) for pair in matched for n in pair}
    names = pair_names(con, refs)
    for p in sorted(parties):
        me = w.names.get(p)
        mates = {_node("party", *x) for x in same[str(me["name_key"])]} if _usable(me) else set()
        if me and len(mates) > most:
            w.hubs[f"name:{me['name_key']}"] = {
                "ref": _ref(p),
                "records": len(mates),
                "what": "records with this exact name",
            }
            mates = set()
        mates |= {b if a == p else a for a, b in matched if p in (a, b)}
        for q in sorted(mates - {p}):
            w.check_time()
            if w.grades >= _limit("max_grades"):
                w.cut.append(f"{_ref(p)}: more same-name records than were graded")
                break
            w.grades += 1
            g = min(
                (grade_pair(con, _ref(a), _ref(b), names) for a, b in ((p, q), (q, p))),
                key=lambda g: g["grade"],
            )  # A < B < C < reject
            kind = {"A": "same_identity", "B": "same_identity_review", "C": "same_name"}.get(
                g["grade"]
            )
            if kind and (leads or kind != "same_name"):
                yield Link(p, q, kind, "name", f"{_ref(p)} = {_ref(q)}", note=g["rule"])


def _matcher_pairs(con: duckdb.DuckDBPyConnection, parties: set[str]) -> set[tuple[str, str]]:
    """Debtor and owner records the matcher linked (the names may be printed differently).
    Its table has no source_id, so a party id that two sources use is left to grade_pair."""
    ids = _in(_pair(p)[1] for p in parties)
    rows = con.execute(f"""SELECT DISTINCT debtor_party_id, owner_party_id FROM m_matches
        WHERE owner_party_id IS NOT NULL
          AND (debtor_party_id IN {ids} OR owner_party_id IN {ids})""").fetchall()
    if not rows:
        return set()
    where: dict[str, list[str]] = defaultdict(list)
    for r in _rows(
        con,
        "SELECT source_id, party_id FROM names WHERE "
        + _at(con, "names", "party_id", (str(x) for pair in rows for x in pair)),
        [],
    ):
        where[r["party_id"]].append(_node("party", r["source_id"], r["party_id"]))
    return {
        (a[0], b[0])
        for d, o in rows
        if len(a := where[str(d)]) == 1 and len(b := where[str(o)]) == 1
    }


def _usable(n: dict[str, Any] | None) -> TypeGuard[dict[str, Any]]:
    """A name that can be compared: two or more words, and not a flagged placeholder."""
    return n is not None and not n.get("name_flag") and " " in str(n.get("name_key") or "")


def _company_records(con: duckdb.DuckDBPyConnection, w: Walk, node: str) -> Iterator[Link]:
    """A company's other records in its state by registered name (org_key). A registered name is
    unique within a state, so one registry entity is an identity and several are a review."""
    n = w.names.get(node)
    if not n or n.get("name_flag") in ("placeholder", "withheld", "government"):
        return
    state = con.execute("SELECT state FROM sources WHERE source_id = ?", [_pair(node)[0]])
    where = str((state.fetchone() or [""])[0])
    parties, firms = org_records(con, str(n["raw_name"]), where)
    hidden = restricted_sources()
    found = {_node("party", *x) for x in parties if x[0] not in hidden}
    entities = {_node("business", *x) for x in firms}
    if not entities or _too_many(w, node, len(found) + len(entities), "records of a company name"):
        return
    kind = "company_record" if len(entities) == 1 else "company_record_review"
    for q in sorted((found | entities) - {node}):
        yield Link(
            node,
            q,
            kind,
            "name",
            f"{_ref(node)} = {_ref(q)}",
            note=f"{len(entities)} registered under this name in {where}",
        )


# -- where a walk starts -------------------------------------------------------------------------


def _start_links(con: duckdb.DuckDBPyConnection, w: Walk, node: str) -> Iterator[Link]:
    """The names on the record a walk starts from."""
    if node.startswith("doc:"):
        yield from _document_names(con, w, node)
    elif node.startswith("case:"):
        yield from _case_names(con, w, node, node)
        linked = _linked(con, "case_source_id", "case_uid", _pair(node))
        yield from _related_names(con, node, linked)
    elif node.startswith("parcel:"):
        uid = node.split(":", 1)[1]
        for o in _owners_of(con, [uid])[uid]:
            yield Link(
                node,
                _node("party", o["source_id"], o["party_id"]),
                "on_this_record",
                "parcel",
                uid,
                o["observed_on"],
                "parcel",
                "owner",
            )
        keys = _docs_on(con, [uid])[uid]
        if _too_many(w, node, len(keys), "documents against a parcel"):
            return
        docs, on = _docs(con, keys), _on_docs(con, keys)
        for key, d in docs.items():
            if not _too_many(w, _node("doc", *key), len(on[key]), "names on a document"):
                for q in on[key]:
                    yield Link(
                        node,
                        _node("party", q["source_id"], q["party_id"]),
                        "on_parcel_document",
                        "document",
                        ":".join(key),
                        d["recorded_on"],
                        "parcel",
                        q["role"],
                        str(d["doc_type"]),
                    )


def _document_names(con: duckdb.DuckDBPyConnection, w: Walk, node: str) -> Iterator[Link]:
    cfg, key = rules(), _pair(node)
    d, on = _docs(con, [key]).get(key), _on_docs(con, [key])[key]
    if d is None or _too_many(w, node, len(on), "names on a document"):
        return
    debt = d["doc_type"] in cfg["debt_doc_types"] or d["doc_type"] in cfg["loan_doc_types"]
    for q in on:
        kind = "on_this_record"
        if q["role"] in cfg["not_followed_roles"]:
            kind = "trustee" if q["role"] == "trustee" else "not_followed_party"
        elif debt and q["role"] in cfg["owing_roles"]:
            kind = "on_this_debt"
        yield Link(
            node,
            _node("party", q["source_id"], q["party_id"]),
            kind,
            "document",
            _ref(node),
            d["recorded_on"],
            "document",
            q["role"],
            str(d["doc_type"]),
        )
    refs = {
        (r["source_id"], r[b])
        for a, b in (("from_uid", "to_uid"), ("to_uid", "from_uid"))
        for r in _fetch(con, "instrument_refs", "from_uid, to_uid", a, [key])
        if r[b]  # a payoff whose paper is unknown (equity.matching.payoff_links)
    }
    yield from _related_names(con, node, refs - {key})
    cases = _linked(con, "source_id", "instrument_uid", key)
    cases |= {
        (r["source_id"], r["case_uid"])
        for r in _fetch(
            con, "judgment_terms", "case_uid, lien_instrument_uid", "lien_instrument_uid", [key]
        )
    }
    for case in sorted(cases):
        yield from _case_names(con, w, node, _node("case", *case))


def _linked(con: duckdb.DuckDBPyConnection, source: str, col: str, key: Pair) -> set[Pair]:
    """The court cases of a recorded document, or the recorded documents of a court case, by
    the case number the recorder's index prints (equity.case_links)."""
    if not _has(con, "instrument_cases"):
        return set()
    other = "case_source_id, case_uid" if col == "instrument_uid" else "source_id, instrument_uid"
    rows = con.execute(
        f"SELECT {other} FROM instrument_cases WHERE {source} = ? AND {col} = ?", list(key)
    ).fetchall()
    hidden = restricted_sources()
    return {(str(a), str(b)) for a, b in rows if a and b and a not in hidden}


def _case_names(con: duckdb.DuckDBPyConnection, w: Walk, start: str, node: str) -> Iterator[Link]:
    """Everyone in a case: who a judgment in it is printed against, then the other names."""
    key = _pair(node)
    ids = _judgment_ids(con, "case_uid", [key])
    for uid, owed in _obligors(con, ids).items():
        for q in owed:
            yield Link(
                start,
                _node("party", q["source_id"], q["party_id"]),
                "on_this_debt",
                "judgment",
                ":".join(uid),
                ids[uid]["entered_on"],
                "judgment",
                q["role"],
                "" if q["liability"] in (None, "unknown") else q["liability"],
            )
    rows = _fetch(con, "case_parties", "case_uid, party_id, role", "case_uid", [key])
    if _too_many(w, node, len(rows), "names in a case"):
        return
    filed = [r["filed_on"] for r in _fetch(con, "cases", "case_uid, filed_on", "case_uid", [key])]
    quiet = rules()["not_followed_roles"]
    for q in rows:
        kind = (
            "trustee"
            if q["role"] == "trustee"
            else "not_followed_party"
            if q["role"] in quiet
            else "on_this_record"
        )
        yield Link(
            start,
            _node("party", q["source_id"], q["party_id"]),
            kind,
            "case",
            ":".join(key),
            filed[0] if filed else None,
            "case",
            q["role"],
        )


def _related_names(
    con: duckdb.DuckDBPyConnection, node: str, keys: Iterable[Pair]
) -> Iterator[Link]:
    """Names on the documents that cite, or are cited by, the starting record (a release, an
    assignment, a renewal): listed, not followed."""
    keys = set(keys)
    docs, on = _docs(con, keys), _on_docs(con, keys)
    for key, d in docs.items():
        for q in on[key][: _limit("max_records")]:
            yield Link(
                node,
                _node("party", q["source_id"], q["party_id"]),
                "related_document",
                "document",
                ":".join(key),
                d["recorded_on"],
                "document",
                q["role"],
                str(d["doc_type"]),
            )


def resolve(con: duckdb.DuckDBPyConnection, ref: str) -> str:
    """The node a ref names. A `party:`, `doc:`, `case:`, `parcel:` or `business:` prefix
    says which kind; otherwise a document, a case, then a party with that id. A ref the index
    does not hold is a LookupError: no links would read as "tied to no one"."""
    kinds = {
        "doc": ("instruments", "instrument_uid"),
        "case": ("cases", "case_uid"),
        "party": ("names", "party_id"),
        "business": ("businesses", "sos_id"),
    }
    if ":business:" in ref:
        ref = "business:" + ref.replace(":business:", ":", 1)
    said, _, rest = ref.partition(":")
    if said in kinds:
        src, _, ident = rest.partition(":")
        table, col = kinds[said]
        # a mentions walk numbers a party's records "#1", "#2"; a court prints # in case ids
        whole = [(src, ident), *([(src, ident.partition("#")[0])] if said == "party" else [])]
        if _fetch(con, table, col, col, whole):
            return ref
        raise LookupError(f"no {said} {rest} in this index")
    if said == "parcel":
        ref = rest
    src, sep, ident = ref.partition(":")
    if not sep or said == "parcel":
        row = con.execute(
            "SELECT parcel_uid FROM parcels WHERE parcel_uid = ? OR parid_raw = ? "
            "ORDER BY parcel_uid = ? DESC LIMIT 1",
            [ref] * 3,
        ).fetchone()
        if row:
            return f"parcel:{row[0]}"
        raise LookupError(f"no parcel {ref}")
    for kind in ("doc", "case", "party"):
        table, col = kinds[kind]
        if _fetch(con, table, col, col, [(src, ident)]):
            return _node(kind, src, ident)
    raise LookupError(f"no record {ref}")


def named(con: duckdb.DuckDBPyConnection, name: str, state: str | None = None) -> list[str]:
    """Every record printed with this name (exact name key) as its own start: they may be
    different people, so each keeps its own links."""
    most, hidden = _limit("max_records"), restricted_sources()
    rows = con.execute(
        """SELECT n.source_id, n.party_id FROM names n
        JOIN sources s USING (source_id)
        WHERE n.name_key = name_key(?) AND n.name_key <> '' AND (? IS NULL OR s.state = ?)
        ORDER BY ALL""",
        [name, state, state and state.upper()],
    ).fetchall()
    nodes = [_node("party", str(a), str(b)) for a, b in rows if a not in hidden]
    if not nodes:
        raise LookupError("no record with this name")
    if len(nodes) > most:
        raise LookupError(f"{len(nodes)} records have this name; start from one of them")
    return nodes


# -- the walk ------------------------------------------------------------------------------------


def _annotate(con: duckdb.DuckDBPyConnection, w: Walk, nodes: Iterable[str]) -> None:
    """Printed names of nodes not seen yet, in one lookup per kind."""
    new = {n for n in nodes if n not in w.names}
    for n in {n for n in new if "#" in n}:
        w.names[n] = {
            "raw_name": n.split("#", 1)[1],
            "name_key": n.split("#", 1)[1],
            "party_kind": "person",
        }
    parties = {_pair(n) for n in new if n.startswith("party:") and "#" not in n}
    cols = (
        "source_id, party_id, raw_name, name_key, party_kind, address_id, name_flag, "
        "name_suffix(raw_name) AS suffix"
    )
    for r in _named(con, parties, cols) if parties else []:
        w.names[_node("party", r["source_id"], r["party_id"])] = r
    firms = {_pair(n) for n in new if n.startswith("business:")}
    for r in _fetch(con, "businesses", "sos_id, name AS raw_name, name_key", "sos_id", firms):
        w.names[_node("business", r["source_id"], r["sos_id"])] = r | {"party_kind": "org"}


IDENTITY = frozenset(
    {
        "same_identity",
        "same_identity_review",
        "company_record",
        "company_record_review",
        "same_name",
        "joint_name",
    }
)


def _same_printed(a: dict[str, Any] | None, b: dict[str, Any]) -> bool:
    """One printed name on both sides, with no JR against SR: one person listed twice, which
    the identity step answers, not a link to someone else."""
    if not a or not a.get("name_key") or a["name_key"] != b.get("name_key"):
        return False
    return not (a.get("suffix") and b.get("suffix") and a["suffix"] != b["suffix"])


def _path_strength(path: tuple[Link, ...]) -> int:
    """The path's weakest link. "Owes" also needs one debt all the way: the debtor's
    co-borrower on another loan is tied to this debt by record, and is not shown to owe it."""
    weakest = max(x.strength for x in path)
    return 2 if weakest == 1 and len({x.document for x in path}) > 1 else weakest


def _accept(w: Walk, links: list[Link], step: int, listed: frozenset[str] | None) -> set[str]:
    """Keep the links whose other name may be shown, and each node's best path."""
    new = set()
    for x in dict.fromkeys(links):
        n = w.names.get(x.dst)
        if n is None or n.get("name_flag") in ("placeholder", "withheld"):
            continue
        if suppressed(n["raw_name"], listed) or (
            x.type not in IDENTITY and _same_printed(w.names.get(x.src), n)
        ):
            continue
        w.links.append(x)
        base = w.best.get(x.src) or Reach(1, 0, (), x.src)
        if x.dst in w.start or any(x.dst == y.src for y in base.path):
            continue
        strength = _path_strength((*base.path, x))
        root = base.root if x.type in IDENTITY else x.dst
        r = Reach(
            strength,
            step,
            (*base.path, x),
            root,
            x.follow and strength < 5 and n.get("name_flag") != "government",
        )
        if x.dst not in w.best or r.rank < w.best[x.dst].rank:
            w.best[x.dst] = r
            new.add(x.dst)
    return new


def _mark_hubs(con: duckdb.DuckDBPyConnection, w: Walk, nodes: Iterable[str]) -> None:
    """Stop at a party on more than max_records records, or a company with that many roles."""
    nodes = [n for n in nodes if "#" not in n and n not in w.start]
    for table, col, kind in (
        ("instrument_parties", "party_id", "party"),
        ("case_parties", "party_id", "party"),
        ("business_roles", "party_id", "party"),
        ("owners", "party_id", "party"),
        ("business_roles", "sos_id", "business"),
    ):
        pairs = {_pair(n) for n in nodes if n.startswith(f"{kind}:")}
        for key, rows in _chunks(_fetch(con, table, col, col, pairs), col).items():
            node = _node(kind, *key)
            if _too_many(w, node, len(rows), f"rows in {table}"):
                w.best[node].follow = False


def _debt_dates(con: duckdb.DuckDBPyConnection, w: Walk, nodes: set[str]) -> None:
    """Dates of the debts each party is printed as owing, under the identity it belongs to."""
    parties = {_pair(n): w.best[n].root for n in nodes if n.startswith("party:") and "#" not in n}
    owing = [
        r
        for r in _fetch(
            con, "instrument_parties", "party_id, instrument_uid, role", "party_id", parties
        )
        if r["role"] in rules()["owing_roles"]
    ]
    docs = _docs(con, {(r["source_id"], r["instrument_uid"]) for r in owing})
    for r in owing:
        d = docs.get((r["source_id"], r["instrument_uid"]))
        if d and d["doc_type"] in rules()["debt_doc_types"] and d["recorded_on"]:
            w.debt_dates[parties[(r["source_id"], r["party_id"])]].add(d["recorded_on"])
    owed = _fetch(con, "judgment_obligors", "party_id, judgment_uid", "party_id", parties)
    ids = _judgment_ids(con, "judgment_uid", {(r["source_id"], r["judgment_uid"]) for r in owed})
    for r in owed:
        on = ids.get((r["source_id"], r["judgment_uid"]), {}).get("entered_on")
        if on:
            w.debt_dates[parties[(r["source_id"], r["party_id"])]].add(on)


def _collect(w: Walk, links: Iterator[Link]) -> tuple[list[Link], bool]:
    """The links found before time ran out, and whether it did."""
    out: list[Link] = []
    try:
        for x in links:
            out.append(x)
    except (TimeoutError, duckdb.InterruptException):
        return out, True
    return out, False


def walk(
    con: duckdb.DuckDBPyConnection,
    starts: Iterable[str],
    steps: int = 2,
    seconds: float | None = None,
) -> Walk:
    """Everyone within `steps` of the starting nodes, each by its strongest path. `seconds`
    stops the search part-way and says so in `cut`."""
    w = Walk(list(dict.fromkeys(starts)))
    timer = None
    if seconds is not None:
        w.deadline = time.monotonic() + seconds
        timer = threading.Timer(seconds, con.interrupt)
        timer.daemon = True
        timer.start()
    try:
        done = _walk(con, w, steps)
    except duckdb.InterruptException:
        done = False
    finally:
        if timer is not None:
            timer.cancel()
    if not done:
        w.cut.append(f"stopped after {seconds:g} seconds: more links may exist")
    return w


def _walk(con: duckdb.DuckDBPyConnection, w: Walk, steps: int) -> bool:
    listed = suppression_keys()
    _annotate(con, w, w.start)
    raw: list[Link] = []
    for n in list(w.start):
        if n.startswith(("party:", "business:")):
            if n not in w.names or suppressed(w.names[n]["raw_name"], listed):
                w.start.remove(n)
                continue
            w.best[n] = Reach(1, 0, (), n)
        else:
            raw += _start_links(con, w, n)
    _annotate(con, w, {x.dst for x in raw})
    _mark_hubs(con, w, _accept(w, raw, 0, listed))
    for x in raw:
        if x.type == "on_this_debt" and x.dated and x.dst in w.best:
            w.debt_dates[w.best[x.dst].root].add(x.dated)
    for step in range(steps):
        frontier = {n for n, r in w.best.items() if r.step == step and r.follow}
        todo = set(frontier)
        for _round in range(2):  # a record's other records, and theirs (a company's officer)
            links, late = _collect(w, _identities(con, w, todo, step == 0))
            _annotate(con, w, {x.dst for x in links})
            found = _accept(w, links, step, listed)
            if late:
                return False
            _mark_hubs(con, w, found)
            todo = {n for n in found if w.best[n].follow} - frontier
            frontier |= todo
        _debt_dates(con, w, frontier)
        links, late = _collect(w, _relations(con, w, frontier, step == 0))
        _annotate(con, w, {x.dst for x in links})
        found = _accept(w, links, step + 1, listed)
        if late:
            return False
        _mark_hubs(con, w, found)
    return True


# -- answers -------------------------------------------------------------------------------------


def _row(w: Walk, x: Link) -> dict[str, Any]:
    r = w.best.get(x.dst)
    on_path = r is not None and x in r.path
    return {
        "from_node": x.src,
        "from_name": w.names.get(x.src, {}).get("raw_name"),
        "to_node": x.dst,
        "to_name": w.names[x.dst]["raw_name"],
        "type": x.type,
        "strength": x.strength,
        "via": x.via,
        "document": x.document,
        "dated": x.dated,
        "from_role": x.src_role,
        "to_role": x.dst_role,
        "note": x.note,
        "step": r.step if r and on_path else None,
        "path_strength": r.strength if r and on_path else None,
    }


def answer(w: Walk) -> dict[str, Any]:
    """The walk as data: `people`, strongest first, each with its path, every link found, the
    hubs that were listed but not followed, and what was cut."""
    cfg = rules()
    people = []
    for n, r in sorted(w.best.items(), key=lambda kv: (kv[1].rank, _name(w, kv[0]), kv[0])):
        if not r.path:
            continue
        x = r.path[-1]
        people.append(
            {
                "name": _name(w, n),
                "ref": _ref(n),
                "strength": r.strength,
                "strength_label": cfg["strengths"][r.strength]["label"],
                "steps": r.step,
                "type": x.type,
                "label": cfg["link_types"][x.type]["label"],
                "document": x.document,
                "dated": x.dated,
                "followed": r.follow,
                "path": [_row(w, y) for y in r.path],
            }
        )
    return {
        "start": [_ref(n) for n in w.start],
        "note": "what the records tie together, never who is liable; strength 5 is a shared "
        "name or address and nothing else",
        "strengths": {k: f"{v['label']}: {v['means']}" for k, v in cfg["strengths"].items()},
        "people": people,
        "links": [_row(w, x) for x in w.links],
        "hubs": _hub_rows(w),
        "cut": list(dict.fromkeys(w.cut)),
    }


def _hub_rows(w: Walk) -> list[dict[str, Any]]:
    """The hubs, without any name on a suppression list."""
    listed = suppression_keys()
    rows = ({"name": w.names.get(n, {}).get("raw_name"), **h} for n, h in w.hubs.items())
    return sorted(
        (h for h in rows if not (h["name"] and suppressed(h["name"], listed))),
        key=lambda h: str(h["ref"]),
    )


def _name(w: Walk, node: str) -> str:
    return str(w.names.get(node, {}).get("raw_name") or _ref(node))


def connections(con: duckdb.DuckDBPyConnection, ref: str, steps: int = 2) -> dict[str, Any]:
    """Everyone tied to one record (resolve) within `steps`."""
    return answer(walk(con, [resolve(con, ref)], steps))


# -- the network ---------------------------------------------------------------------------------

NETWORK_NODES = 200
SAID_BY = {  # a record's table -> its key, node kind and edge kind
    "instrument_parties": ("instrument_uid", "doc", "party_to"),
    "case_parties": ("case_uid", "case", "in_case"),
    "business_roles": ("sos_id", "business", "role"),
}

LEADS = ("same_name", "same_address")
# what a network keeps first of the nodes at one distance: a debtor's 210 loan documents do not
# crowd out the land and the co-borrower
KEEP = ("parcel", "party", "business", "same_name", "case", "doc", "same_address")
NOUN = {"doc": "document", "case": "case", "business": "company"}


@dataclass
class Net:
    """The network being drawn: each node's step from the start, and the edges."""

    w: Walk
    step: dict[str, int] = field(default_factory=dict)
    edges: set[tuple[str, str, str]] = field(default_factory=set)

    def add(self, a: str, b: str, kind: str, step: int) -> None:
        self.edges.add((a, b, kind))
        for n in (a, b):
            self.step[n] = min(step, self.step.get(n, step))


def network(
    con: duckdb.DuckDBPyConnection, ref: str, hops: int = 2, max_nodes: int = NETWORK_NODES
) -> dict[str, Any]:
    """A party's links drawn as nodes and edges, nearest first, up to `hops` steps out.

    Edges, as search.network draws them: owns (party-parcel), party_to:<role> (party-document),
    in_case:<role> (party-case), role:<role> (party-business), recorded_against
    (document-parcel), co_owner, co_grantee, same_address and same_name. Three more say what
    the walk's rules (config/link_rules.yaml) read in them: co_borrower (both owe one loan),
    got_land (a deed from the first to the second near a debt of the first) and later_company
    (a company the party has a role in, formed after their first debt: a debt on the same
    record, or on one the matcher grades A or B as the same person).

    Shown and not walked through: a registered agent and the companies it serves, the other
    not_followed_roles, a name at the same address, and any party or record tied to more than
    limits.max_records others. Those last are in `hubs`, with how many. A name on a suppression
    list is neither shown nor walked through. `showing` counts the nodes and says how far out
    they go, and `cut` says why any are missing: the farthest go first, then documents (KEEP),
    and the start never does."""
    w, start = Walk([]), f"party:{ref.removeprefix('party:')}"
    if start.count(":") < 2 or not _fetch(con, "names", "party_id", "party_id", [_pair(start)]):
        raise LookupError(f"no party {ref}: network starts from a party (source_id:party_id); "
                          "connections takes a company, document, case or parcel")  # fmt: skip
    _annotate(con, w, [start])
    listed = suppression_keys()
    if suppressed(w.names[start]["raw_name"], listed):
        return _drawing(con, Net(w), [], ["the name is on a suppression list"], max_nodes, hops)
    w.start, w.best[start] = [start], Reach(1, 0, (), start)
    net, frontier, seen = Net(w, {start: 0}), {start}, set[str]()
    cut: list[str] = []
    drawn = hops
    for hop in range(1, hops + 1):
        frontier -= seen
        if frontier and hop > 1 and len(net.step) >= max_nodes:
            cut.append(f"stopped after {hop - 1} of {hops} steps: {len(net.step)} nodes already")
            drawn = hop - 1
            break
        seen |= frontier
        for n in frontier:
            w.best.setdefault(n, Reach(1, hop - 1, (), n))
        _mark_hubs(con, w, frontier)
        frontier = {n for n in frontier if w.best[n].follow}
        if not frontier:
            break
        _annotate(con, w, frontier)
        _debt_dates(con, w, frontier)
        frontier = _draw(con, net, frontier, hop)
        there = {n for n in net.step if n.startswith("party:")}
        _annotate(con, w, there)
        for n in there:
            if n not in w.names or suppressed(w.names[n]["raw_name"], listed):
                del net.step[n]
        frontier &= net.step.keys()
        net.edges = {e for e in net.edges if e[0] in net.step and e[1] in net.step}
    ties: dict[str, int] = defaultdict(lambda: len(KEEP))
    for a, b, kind in net.edges:
        for n in (a, b):
            what = kind if n.startswith("party:") and kind in LEADS else n.split(":", 1)[0]
            ties[n] = min(ties[n], KEEP.index(what))
    order = sorted(net.step, key=lambda n: (net.step[n], ties[n], n))
    return _drawing(con, net, order, [*cut, *w.cut], max_nodes, drawn)


def _drawing(con: duckdb.DuckDBPyConnection, net: Net, order: list[str], cut: list[str],
             max_nodes: int, hops: int) -> dict[str, Any]:  # fmt: skip
    keep = order[:max_nodes]
    if len(order) > len(keep):
        cut.append(f"{len(order) - len(keep)} nodes left out, the farthest first, then "
                   "documents and cases before land and names")  # fmt: skip
    there = set(keep)
    _annotate(con, net.w, [n for n in keep if n.startswith("business:")])
    nodes = []
    for n in keep:
        kind = n.split(":", 1)[0]
        name = net.w.names.get(n, {})
        row = {"id": n, "kind": kind, "step": net.step[n],
               "label": name["raw_name"] if kind in ("party", "business") and name
               else n.split(":", 1 if kind == "parcel" else 2)[-1]}  # fmt: skip
        nodes.append(row | ({"party_kind": name["party_kind"]} if kind == "party" else {}))
    away = f"{hops} step{'' if hops == 1 else 's'} out"
    return {
        "nodes": nodes,
        "edges": [{"from": a, "to": b, "kind": k} for a, b, k in sorted(net.edges)
                  if a in there and b in there],
        "hubs": _hub_rows(net.w),
        "showing": f"{len(keep)} of {len(order)} nodes, up to {away}",
        "cut": cut,
    }  # fmt: skip


def _draw(con: duckdb.DuckDBPyConnection, net: Net, parties: set[str], hop: int) -> set[str]:
    """Add one step out from these parties; returns the parties to go on from."""
    return (
        _draw_parcels(con, net, parties, hop)
        | _draw_records(con, net, parties, hop)
        | _draw_leads(con, net, parties, hop)
    )


def _draw_parcels(con: duckdb.DuckDBPyConnection, net: Net, parties: set[str], hop: int
                  ) -> set[str]:  # fmt: skip
    out: set[str] = set()
    held: dict[str, set[str]] = defaultdict(set)
    for r in _fetch(con, "owners", "party_id, parcel_uid", "party_id", map(_pair, parties)):
        p = _node("party", r["source_id"], r["party_id"])
        net.add(p, f"parcel:{r['parcel_uid']}", "owns", hop)
        held[r["parcel_uid"]].add(p)
    for uid, owners in _owners_of(con, held).items():
        if _too_many(net.w, f"parcel:{uid}", len(owners), "owner records of a parcel"):
            continue
        for o in {_node("party", r["source_id"], r["party_id"]) for r in owners}:
            net.add(o, f"parcel:{uid}", "owns", hop)
            out.add(o)
            for p in held[uid] - {o}:
                net.add(p, o, "co_owner", hop)
    return out


def _draw_records(con: duckdb.DuckDBPyConnection, net: Net, parties: set[str], hop: int
                  ) -> set[str]:  # fmt: skip
    w, out, agents = net.w, set[str](), set[str]()
    quiet = {*rules()["not_followed_roles"], *HUB_ROLES}
    pairs = {_pair(p) for p in parties}
    for table, (col, kind, edge) in SAID_BY.items():
        mine = _fetch(con, table, f"{col}, party_id, role", "party_id", pairs)
        keys = {(r["source_id"], r[col]) for r in mine}
        by_key = _doc_table(con) if table == "instrument_parties" else table
        on = _chunks(_fetch(con, by_key, f"{col}, party_id, role", col, keys), col)
        docs = _docs(con, keys) if kind == "doc" else {}
        for r in mine:
            key = (r["source_id"], r[col])
            p, node = _node("party", r["source_id"], r["party_id"]), _node(kind, *key)
            net.add(p, node, f"{edge}:{r['role']}", hop)
            served = r["role"] == "registered_agent"  # an agent's client is not their company
            if served or _too_many(w, node, len(on[key]), f"names on one {NOUN[kind]}"):
                continue
            for q in on[key]:
                other = _node("party", q["source_id"], q["party_id"])
                net.add(other, node, f"{edge}:{q['role']}", hop)
                if q["role"] == "registered_agent":
                    agents.add(other)
                if q["role"] not in quiet:
                    out.add(other)
                if other != p and key in docs:
                    dates = w.debt_dates[w.best[p].root]
                    said, _note = _doc_type(docs[key], r["role"], q["role"], dates)
                    if said in ("co_grantee", "co_borrower", "got_land"):
                        net.add(p, other, said, hop)
    _same_person_debts(con, w, parties)
    for x in _by_company(con, w, parties, set()):
        if x.type == "later_company":
            net.add(x.src, x.dst, x.type, hop)
    if agents:
        ids = _at(con, "business_roles", "party_id", (_pair(a)[1] for a in agents))
        for r in _rows(con, "SELECT source_id, party_id, count(*) AS n FROM business_roles "
                            f"WHERE {ids} GROUP BY ALL", []):  # fmt: skip
            if (a := _node("party", r["source_id"], r["party_id"])) in agents:
                _too_many(w, a, r["n"], "rows in business_roles")
    doc_nodes = {_pair(n) for n in net.step if n.startswith("doc:")}
    lots = _fetch(con, "instrument_parcels", "instrument_uid, parcel_uid", "instrument_uid",
                  doc_nodes)  # fmt: skip
    for r in lots:
        net.add(_node("doc", r["source_id"], r["instrument_uid"]), f"parcel:{r['parcel_uid']}",
                "recorded_against", hop)  # fmt: skip
    return out


def _same_person_debts(con: duckdb.DuckDBPyConnection, w: Walk, parties: set[str]) -> None:
    """Debts printed on another record of someone who has a role in a company. Debts and company
    registries are different sources, so the registry's own record of a person owes nothing."""
    roles = _fetch(con, "business_roles", "party_id, role", "party_id", map(_pair, parties))
    has = {_node("party", r["source_id"], r["party_id"])
           for r in roles if r["role"] != "registered_agent"}  # fmt: skip
    side = Walk([], names=w.names)  # its hubs and leads are not this network's
    also: dict[str, set[str]] = defaultdict(set)
    for x in _identities(con, side, has, False) if has else []:
        if x.type in ("same_identity", "same_identity_review"):
            also[w.best[x.src].root].add(x.dst)
    for root, records in also.items():
        side.best = {n: Reach(1, 0, (), root) for n in records}
        _debt_dates(con, side, records)
        w.debt_dates[root] |= side.debt_dates[root]
    w.cut += [c for c in side.cut if c not in w.cut]


def _draw_leads(con: duckdb.DuckDBPyConnection, net: Net, parties: set[str], hop: int
                ) -> set[str]:  # fmt: skip
    """The same name in other sources, and names at the same address. Both are leads. A name is
    walked through, as it always was, unless more than MAX_SAME_NAME records print it; an
    address never is."""
    w, out, hidden = net.w, set[str](), restricted_sources()
    for col, kind, most, what in (
        ("name_key", "same_name", MAX_SAME_NAME, "records with this exact name"),
        ("address_id", "same_address", _limit("max_records"), "names at an address"),
    ):
        mine: dict[str, set[str]] = defaultdict(set)
        for p in parties:
            value = str(w.names[p].get(col) or "")
            if value and (kind == "same_address" or " " in value):
                mine[value].add(p)
        # counted before it is read: an agent's address can have millions of names
        many: dict[str, int] = defaultdict(int)
        sql = f"SELECT {col} AS k, source_id, count(*) AS n FROM names WHERE "
        for r in (
            _rows(con, sql + _at(con, "names", col, mine) + " GROUP BY ALL", []) if mine else []
        ):
            many[r["k"]] += r["n"] if r["source_id"] not in hidden else 0
        few = [v for v in mine if many[v] <= most]
        near: dict[str, set[str]] = defaultdict(set)
        sql = f"SELECT source_id, party_id, {col} AS k FROM names WHERE "
        for r in _rows(con, sql + _at(con, "names", col, few), []) if few else []:
            if r["source_id"] not in hidden:
                near[r["k"]].add(_node("party", r["source_id"], r["party_id"]))
        for value, ps in mine.items():
            if many[value] > most:
                p = min(ps)
                w.hubs[f"{col}:{value}"] = {
                    "ref": _ref(p), "name": w.names[p]["raw_name"],
                    "records": many[value], "what": what}  # fmt: skip
                continue
            for p in ps:
                for q in near[value] - {p}:
                    if kind == "same_name" and _pair(p)[0] == _pair(q)[0]:
                        continue  # two records of one source are told apart by that source
                    net.add(p, q, kind, hop)
                    if kind == "same_name":
                        out.add(q)
    return out


def tokens(text: str) -> int:
    """A high count of a text's tokens without a tokenizer: one per three letters or digits of
    each run, one per other mark."""
    return sum(math.ceil(len(t) / 3) if t.isalnum() else 1 for t in re.findall(r"[^\W_]+|\S", text))


def block(w: Walk) -> str:
    """The short "related names" block: at most block_links names, strongest first, within
    block_tokens, with a count of the rest and of what was not followed."""
    cfg = rules()
    own = {
        (w.names[n].get("name_key"))
        for n, r in w.best.items()
        if r.root in w.start and r.strength < 5 and n in w.names
    }
    groups: dict[tuple[Any, ...], tuple[str, Reach, int]] = {}
    for n, r in sorted(w.best.items(), key=lambda kv: (kv[1].rank, _name(w, kv[0]), kv[0])):
        key = w.names.get(n, {}).get("name_key")
        if not r.path or (key in own and r.strength < 5):
            continue
        g = (key or n, r.strength == 5)
        if g in groups:
            groups[g] = (*groups[g][:2], groups[g][2] + 1)
        elif (key or n, False) not in groups:
            groups[g] = (n, r, 1)
    legend = ", ".join(f"{k} {v['label']}" for k, v in cfg["strengths"].items())
    head = f"Related names (tied by records, never proof of who owes): {legend}"
    lines, total = [head], len(groups)
    rest = [r.strength for _n, r, _c in groups.values()]
    for n, r, count in groups.values():
        x = r.path[-1]
        parts = [
            f"{r.strength} {_name(w, n)[:40]}",
            cfg["link_types"][x.type]["label"],
        ]
        if len(r.path) > 1:
            parts.append(f"via {_name(w, x.src)[:30]}")
        if x.via != "name":
            parts.append(x.document + (f" {x.dated}" if x.dated else ""))
        if count > 1:
            parts.append(f"{count} records")
        line = " | ".join(parts)
        if len(lines) > _limit("block_links") or tokens("\n".join([*lines, line])) > (
            _limit("block_tokens") - 60
        ):
            break
        lines.append(line)
        rest.pop(0)
    if not total:
        lines.append("none found in the loaded records")
    foot = []
    if rest:
        by = ", ".join(f"{rest.count(s)} {cfg['strengths'][s]['label']}" for s in sorted(set(rest)))
        foot.append(f"{len(rest)} more ({by}): use connections")
    if w.hubs:
        foot.append(f"{len(w.hubs)} too common to follow")
    if w.cut:
        foot.append(
            "incomplete: " + "stopped on time"
            if any("stopped" in c for c in w.cut)
            else "incomplete: some records not read"
        )
    return "\n".join([*lines, *(["; ".join(foot)] if foot else [])])


def related(con: duckdb.DuckDBPyConnection, refs: Iterable[str], limit: int = 5) -> str:
    """The block for an answer about these refs (its first `limit`), or why there is none."""
    nodes, missing = [], 0
    for ref in dict.fromkeys(refs):
        try:
            nodes.append(resolve(con, ref))
        except LookupError:
            missing += 1
        if len(nodes) == limit:
            break
    if not nodes:
        return ""
    return block(walk(con, nodes, seconds=float(rules()["limits"]["block_seconds"])))


# -- from the mentions table (docs/mentions.md) --------------------------------------------------


def from_mentions(
    con: duckdb.DuckDBPyConnection, table: str, name: str | None = None, record: str | None = None
) -> Walk:
    """One step from a name or a record over piece 3's mentions table (`table`: value,
    value_key, kind, role, record, source, date), for `answer` and `block` like any walk. `con`
    is a search_index.connect connection that can read it.

    The table says which names share a record, and carries no party ref or per-name address,
    so nothing in it can show that two records name one person. A name's records are therefore
    separate starts and a walk never goes from one record to another: the full two steps need
    the index."""
    if (name is None) == (record is None):
        raise ValueError("give a name or a record")
    cols, hidden = "value, value_key, kind, role, record, source, date", restricted_sources()
    if record is None:
        found = con.execute(
            f"SELECT DISTINCT record FROM {table} WHERE value_key = name_key(?) "
            "AND kind IN ('name', 'business')",
            [name],
        ).fetchall()
        records = [str(r[0]) for r in found]
    else:
        records = [record]
    w = Walk([])
    if len(records) > _limit("max_records"):
        w.hubs[f"name:{name}"] = {
            "ref": str(name),
            "records": len(records),
            "what": "records with this exact name",
        }
        return w
    sql = f"SELECT DISTINCT {cols}, name_flag(value) AS name_flag FROM {table} "
    rows = [
        r
        for r in _rows(con, sql + f"WHERE record IN {_in(records)} ORDER BY ALL", [])
        if r["source"] not in hidden
    ]
    key = con.execute("SELECT name_key(?)", [name or ""]).fetchone()
    links: list[Link] = []
    for (source, rec), on in _by_record(rows).items():
        people = [r for r in on if r["kind"] in ("name", "business")]
        if _too_many(w, _node("doc", source, rec), len(people), "names on a record"):
            continue
        for r in people:
            w.names[f"mention:{source}:{rec}#{r['value_key']}"] = {
                "raw_name": r["value"],
                "name_key": r["value_key"],
                "name_flag": r["name_flag"],
            }
        links += _mention_links(w, source, rec, on, None if record else str((key or [""])[0]))
    listed = suppression_keys()
    _accept(w, links, 1 if record is None else 0, listed)
    return w


def _by_record(rows: list[dict[str, Any]]) -> dict[Pair, list[dict[str, Any]]]:
    out: dict[Pair, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        out[(r["source"], r["record"])].append(r)
    return out


def _mention_links(
    w: Walk, source: str, rec: str, on: list[dict[str, Any]], me: str | None
) -> Iterator[Link]:
    """Links between the names on one record, from the start's own role (or from the record)."""
    people = [r for r in on if r["kind"] in ("name", "business")]
    doc = next((r for r in on if r["kind"] == "document"), None)
    is_case = any(r["kind"] == "case" for r in on)
    d = {"doc_type": doc["role"].upper() if doc else "", "recorded_on": doc and doc["date"]}
    cfg, via = rules(), "case" if is_case else "document"
    start = (
        f"mention:{source}:{rec}#{me}" if me else _node("case" if is_case else "doc", source, rec)
    )
    w.start.append(start)
    for a in [r for r in people if r["value_key"] == me] if me else [{"role": via}]:
        for b in people:
            kind, note = _doc_type(d, a["role"], b["role"], ())
            if me is None:
                debt = d["doc_type"] in {*cfg["debt_doc_types"], *cfg["loan_doc_types"]}
                owes = debt and b["role"] in cfg["owing_roles"]
                if kind == "same_document":
                    kind = "on_this_debt" if owes else "on_this_record"
            elif a["role"] == b["role"] == "owner":
                kind, via = "co_owner", "parcel"
            elif is_case:
                kind = _case_type(a["role"], b["role"], False)
            dst = f"mention:{source}:{rec}#{b['value_key']}"
            document = rec if via == "parcel" else f"{source}:{rec}"
            yield Link(start, dst, kind, via, document, b["date"], a["role"], b["role"], note)


# -- links as data -------------------------------------------------------------------------------


def store(result: dict[str, Any], path: Path) -> int:
    """Write an answer's links as one Parquet table (LINK_COLUMNS). It names people: keep it
    under data/derived/."""
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    con.execute("CREATE TABLE t (" + ", ".join(f"{c} {t}" for c, t in LINK_COLUMNS.items()) + ")")
    rows = [[r[c] for c in LINK_COLUMNS] for r in result["links"]]
    if rows:
        con.executemany(f"INSERT INTO t VALUES ({', '.join('?' for _ in LINK_COLUMNS)})", rows)
    con.execute(f"COPY t TO '{path}' (FORMAT parquet)")
    con.close()
    return len(rows)


def find_again(con: duckdb.DuckDBPyConnection, row: dict[str, Any]) -> bool:
    """Whether the index still shows a stored link, looked up from its document alone."""
    a, b, via, doc = str(row["from_node"]), str(row["to_node"]), row["via"], str(row["document"])
    if via == "name":
        return _name_again(con, row, a, b)
    if via == "address":
        w = Walk([a])
        _annotate(con, w, [a])
        return any(x.dst == b for x in _by_address(con, w, {a}))
    if via == "parcel":
        on = {_node("party", o["source_id"], o["party_id"]) for o in _owners_of(con, [doc])[doc]}
    elif via == "registry":
        src, _, sos = doc.partition(":business:")
        rows = _fetch(con, "business_roles", ROLE_COLS, "sos_id", [(src, sos)])
        on = {_node("party", r["source_id"], r["party_id"]) for r in rows}
        on.add(_node("business", src, sos))
    else:
        src, _, ident = doc.partition(":")
        table, col = {
            "document": (_doc_table(con), "instrument_uid"),
            "case": ("case_parties", "case_uid"),
            "judgment": ("judgment_obligors", "judgment_uid"),
        }[via]
        rows = _fetch(con, table, f"{col}, party_id", col, [(src, ident)])
        on = {_node("party", r["source_id"], r["party_id"]) for r in rows}
        if not on & {a, b}:
            return False
        if via == "document":  # the owners of the parcels it is recorded against
            lots = {
                r["parcel_uid"]
                for r in _fetch(
                    con,
                    "instrument_parcels",
                    "instrument_uid, parcel_uid",
                    "instrument_uid",
                    [(src, ident)],
                )
            }
            on |= {
                _node("party", o["source_id"], o["party_id"])
                for os in _owners_of(con, lots).values()
                for o in os
            }
    return b in on and (a in on or a.startswith(("doc:", "case:", "parcel:")))


def _name_again(con: duckdb.DuckDBPyConnection, row: dict[str, Any], a: str, b: str) -> bool:
    if row["type"] == "joint_name":
        w = Walk([a])
        _annotate(con, w, [a])
        return any(x.dst == b for x in _joint_names(w, {a}))
    if str(row["type"]).startswith("company_record"):
        w = Walk([a])
        _annotate(con, w, [a])
        return any(x.dst == b and x.type == row["type"] for x in _company_records(con, w, a))
    grades = [grade_pair(con, _ref(x), _ref(y))["grade"] for x, y in ((a, b), (b, a))]
    want = {"same_identity": "A", "same_identity_review": "B", "same_name": "C"}[str(row["type"])]
    return bool(min(grades) == want)


# -- command line --------------------------------------------------------------------------------


def text(result: dict[str, Any]) -> str:
    out = [f"{', '.join(result['start'])}: {len(result['people'])} names", result["note"]]
    for p in result["people"]:
        out.append(f"\n{p['strength']} {p['strength_label']}: {p['name']}  [{p['ref']}]")
        for x in p["path"]:
            label = rules()["link_types"][x["type"]]["label"]
            out.append(
                f"    {x['from_name'] or x['from_node']} -> {x['to_name']}: {label}; "
                f"{x['document']} {x['dated'] or ''} {x['note']}".rstrip()
            )
    for h in result["hubs"]:
        out.append(f"\nnot followed: {h['name'] or h['ref']} ({h['records']} {h['what']})")
    return "\n".join(out + [f"\ncut: {c}" for c in result["cut"]])


def _cell(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text if text is not None else "")).replace("|", "/")


def page(result: dict[str, Any], rows: int = 40) -> str:
    """One page on one debt or record: a table per strength, each name with how it is tied and
    the document that shows it. At most `rows` names; the rest are counted."""
    out = [
        f"# Names tied to {', '.join(result['start'])}",
        "",
        result["note"].capitalize() + ".",
        "",
    ]
    left = rows
    for k, means in result["strengths"].items():
        people = [p for p in result["people"] if p["strength"] == k]
        if not people:
            continue
        out += [f"## {k}. {means}", "", "| Name | Tie | Through | Document | Date |",
                "|---|---|---|---|---|"]  # fmt: skip
        for p in people[:left]:
            through = " > ".join(_cell(x["from_name"]) for x in p["path"][1:])
            out.append(f"| {_cell(p['name'])} | {_cell(p['label'])} | {through} | "
                       f"`{_cell(p['document'])}` | {_cell(p['dated'])} |")  # fmt: skip
        if len(people) > left:
            out.append(f"\n{len(people) - left} more not shown.")
        left = max(left - len(people), 0)
        out.append("")
    if result["hubs"]:
        out += ["## Too common to follow", ""]
        out += [f"- {_cell(h['name'] or h['ref'])}: {h['records']:,} {h['what']}"
                for h in result["hubs"][:10]]  # fmt: skip
        if len(result["hubs"]) > 10:
            out.append(f"- {len(result['hubs']) - 10} more")
        out.append("")
    out += [f"Not complete: {c}." for c in result["cut"]]
    return "\n".join(out).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("ref", nargs="?", help="a party, document, case, parcel or business ref")
    ap.add_argument("--name", help="every record with this exact name, instead of a ref")
    ap.add_argument("--state")
    ap.add_argument("--steps", type=int, default=2)
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--block", action="store_true", help="the short block only")
    ap.add_argument("--store", action="store_true", help=f"write the links under {STORE}/")
    ap.add_argument("--page", action="store_true", help=f"write a one-page sheet under {STORE}/")
    a = ap.parse_args(argv)
    if bool(a.ref) == bool(a.name):
        ap.error("give a ref or --name")
    con = connect(a.db, read_only=True)
    try:
        w = walk(con, named(con, a.name, a.state) if a.name else [resolve(con, a.ref)], a.steps)
    except LookupError as exc:
        print(exc)
        return 1
    result = answer(w)
    stem = re.sub(r"[^A-Za-z0-9.]+", "-", result["start"][0])[:80]
    if a.store:
        print(f"{store(result, STORE / f'{stem}.parquet')} links -> {STORE / stem}.parquet")
    if a.page:
        STORE.mkdir(parents=True, exist_ok=True)
        (STORE / f"{stem}.md").write_text(page(result))
        print(f"page -> {STORE / stem}.md")
    if a.block:
        print(block(w))
    elif a.json:
        print(json.dumps(result, indent=1, default=str))
    elif not (a.store or a.page):
        print(text(result))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
