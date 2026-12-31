"""Watchlists: after each index build, what is new on the names, records and parcels you watch.

    uv run python -m equity.watch                  # check config/private/watchlist.yaml
    uv run python -m equity.watch --list FILE.yaml
    uv run python -m equity.watch recheck <claim_uid | lead_id> [--since YYYY-MM-DD] [--json]

A watchlist (git-ignored: it names people; template docs/watchlist-template.yaml) holds
entries of three kinds:

    - name: "JOHN A SMITH"     # every record with this exact name_key in the state
      state: OH
    - ref: oh.cuyahoga.liens:<party_id>
    - parcel: 39049-010-001234

and, optionally, an `auto` block that watches open claims without hand-adding each one
(auto_entries): every claim whose latest contact-log line (equity.lead_export log) is not
`closed`, and every claim in the latest leads export of the listed runs. Each claim becomes
one `ref` entry per debtor party and one `parcel` entry per auto-matched parcel:

    auto:
      contact_log: true
      exports: [NY]

For each entry the check collects what the index now holds (documents and their type and
date, court cases and judgments, bankruptcy cases, and for a parcel its owners and the
documents recorded against it), compares it with the snapshot from the last check
(data/derived/watch/state.json) and reports what is new. Each item has a kind (its key's
first part):

  doc, case, owner, owns, taxdelinq   documents, cases, owners, owned parcels, tax delinquency
                                      listings (a row of a forced-sale, surplus or payee list
                                      says which list in its text)
  sale       forced-sale rows (config/watch.yaml): the tax-sale stages (tax_sale_events) of a
             watched parcel or of a watched record's parcels, and the rows of forced-sale
             lists recorded against those parcels
  surplus    rows of surplus-funds lists on those parcels
  payee      government payee records (checkbooks, vendor payments, federal awards: the
             government_receivables category's sources)
  ucc        UCC filings (config/watch.yaml ucc_doc_types)

A watched record's parcels are those it is the listed owner of and those the matcher linked
to it automatically (m_matches decision auto). For a `ref` entry, payee, ucc, surplus and
sale rows of *other* records with the same name in the state are also reported, each with the
identity grade equity.search.grade_pair gives the pair (C name_only is a lead, never proof;
rejected pairs are left out). A `name` entry already watches every record of the name.

The first check of an entry records a baseline and reports nothing; so does the first check
of a kind an older snapshot did not hold. Alerts are written to
data/derived/watch/alerts-<date>.md. Deterministic: set differences, no scoring.

Each change says what it does to the records already held: "adds" a new record, "changes" one we
have, or "both" (a release is a new document that ends an older one). The report ends with one
line per source behind it, "checked through DATE" or "not checked since DATE", counted from the
last check (equity.source_dates): an entry with no news in a county nobody has read since then
is listed as not known, never as unchanged.

`recheck` (equity.lead_recheck) lists what changed on one lead since it was exported or first
logged.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import source_dates
from equity.config import CONFIG_DIR
from equity.search import _in, _rows, grade_pair, pair_names
from equity.search_index import DEFAULT_DB, connect, not_restricted, restricted_ref

WATCHLIST = Path("config") / "private" / "watchlist.yaml"
WATCH_CONFIG = CONFIG_DIR / "watch.yaml"
OUT = Path("data") / "derived" / "watch"
DERIVED = Path("data") / "derived"
CONTACT_LOG = DERIVED / "contact_log.jsonl"  # equity.lead_export.CONTACT_LOG
MAX_NAME_RECORDS = 200  # a name held by more records than this is too common to watch
CLOSED = "closed"  # a contact-log channel that closes a claim for the auto watch
STATE_KINDS = "__kinds__"  # the item kinds a snapshot holds (state.json)
STATE_CHECKED = "__checked_at__"  # when a snapshot was taken (state.json)
OLD_KINDS = ("doc", "case", "owner", "owns", "taxdelinq")  # before the P20 kinds
KINDS = (*OLD_KINDS, "sale", "surplus", "payee", "ucc")
EFFECT_TEXT = {"adds": "adds a record", "changes": "changes a record we hold",
               "both": "adds a record and changes one we hold"}  # fmt: skip
LABELS = {"sale": "forced-sale list", "surplus": "surplus funds list",
          "payee": "government payee list"}  # fmt: skip


@dataclass(frozen=True)
class Kinds:
    """Which sources are forced-sale, surplus and payee lists (config/watch.yaml and the
    opportunity categories it names), the UCC document types, and the creditor-side roles a
    same-name row is never reported in."""

    lists: Mapping[str, tuple[tuple[str, ...], frozenset[str]]]  # kind -> (globs, debt kinds)
    ucc_doc_types: tuple[str, ...]
    exclude_roles: tuple[str, ...]
    debt_kinds: Mapping[str, str]

    def of(self, source_id: str) -> str | None:
        """'surplus', 'payee' or 'sale' when the source is such a list, else None."""
        kind = self.debt_kinds.get(source_id)
        for name in ("surplus", "payee", "sale"):
            globs, kinds = self.lists.get(name, ((), frozenset()))
            if any(fnmatchcase(source_id, g) for g in globs) or (kind and kind in kinds):
                return name
        return None

    def label(self, source_id: str) -> str:
        kind = self.of(source_id)
        return f"{LABELS[kind]} {source_id}: " if kind else ""


def load_kinds(path: Path = WATCH_CONFIG, categories: Path | None = None) -> Kinds:
    from equity import opportunities

    data = yaml.safe_load(path.read_text()) or {}
    cfg = opportunities.load(categories)

    def gather(ids: Iterable[str]) -> tuple[tuple[str, ...], frozenset[str]]:
        globs: set[str] = set()
        kinds: set[str] = set()
        for cid in ids:
            for sel in cfg.category(str(cid)).selectors:
                if sel.kind == "source_records":
                    globs |= {str(g) for g in sel.get("sources") or []}
                    kinds |= {str(k) for k in sel.get("debt_kinds") or []}
        return tuple(sorted(globs)), frozenset(kinds)

    lists = {
        "sale": (tuple(str(g) for g in data.get("forced_sale_sources") or []), frozenset()),
        "surplus": gather(data.get("surplus_categories") or []),
        "payee": gather(data.get("payee_categories") or []),
    }
    return Kinds(lists, tuple(str(t) for t in data.get("ucc_doc_types") or []),
                 cfg.exclude_roles, opportunities.debt_kinds_map())  # fmt: skip


def load(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text()) or []
    entries = data.get("watch", []) if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ValueError(f"{path}: expected a list of entries (or watch: [...])")
    return [e for e in entries if isinstance(e, dict)]


def load_auto(path: Path) -> dict[str, Any]:
    """The watchlist's `auto` block ({} when it has none)."""
    data = yaml.safe_load(path.read_text()) or []
    auto = data.get("auto") if isinstance(data, dict) else None
    if auto is None:
        return {}
    if not isinstance(auto, dict) or set(auto) - {"contact_log", "exports"}:
        raise ValueError(f"{path}: auto takes contact_log (true/false) and exports (runs)")
    return auto


def entry_key(e: dict[str, Any]) -> str:
    if e.get("parcel"):
        return f"parcel:{e['parcel']}"
    if e.get("ref"):
        return f"ref:{e['ref']}"
    if e.get("claim") and not e.get("name"):
        return f"claim:{e['claim']}"
    return f"name:{str(e.get('state', '')).upper()}:{e.get('name', '')}"


def merge(entries: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Entries with one key once, in first-seen order; labels of repeats joined."""
    out: dict[str, dict[str, Any]] = {}
    for e in entries:
        key = entry_key(e)
        if key not in out:
            out[key] = dict(e)
            continue
        labels = [x for x in str(out[key].get("label") or "").split("; ") if x]
        new = str(e.get("label") or "")
        if new and new not in labels:
            out[key]["label"] = "; ".join([*labels, new])
    return list(out.values())


# -- auto watch: open claims from the contact log and the latest exports -------------------------


def open_claims(log_rows: Iterable[Mapping[str, Any]]) -> tuple[list[str], set[str]]:
    """(claims whose latest contact-log line is not `closed`, claims closed)."""
    last: dict[str, str] = {}
    for r in log_rows:
        if r.get("claim_uid"):
            last[str(r["claim_uid"])] = str(r.get("channel") or "").strip().lower()
    closed = {u for u, ch in last.items() if ch == CLOSED}
    return sorted(set(last) - closed), closed


def latest_export(derived: Path, run: str) -> Path | None:
    """The run's latest leads export (data/derived/<run>/exports/leads_<date>.csv)."""
    files = sorted((derived / run.lower() / "exports").glob("leads_*.csv"))
    return files[-1] if files else None


def export_claims(path: Path) -> list[str]:
    with path.open(newline="") as f:
        return [r["claim_uid"] for r in csv.DictReader(f) if r.get("claim_uid")]


def resolve_claims(derived: Path, uids: Iterable[str]) -> dict[str, dict[str, Any]]:
    """claim_uid -> {run, source_id, debtor_party_ids, parcels} from the match runs' files
    (data/derived/<run>/claims.parquet; parcels: matches.parquet, decision auto). A claim in
    several runs takes its parties from the first run (by name) and parcels from all."""
    want = sorted(set(uids))
    out: dict[str, dict[str, Any]] = {}
    if not want:
        return out
    con = duckdb.connect()
    try:
        for f in sorted(derived.glob("*/claims.parquet")):
            have = {r[0] for r in con.execute(
                "DESCRIBE SELECT * FROM read_parquet(?)", [f.as_posix()]).fetchall()}  # fmt: skip
            if not {"claim_uid", "source_id", "debtor_party_ids"} <= have:
                continue
            for uid, src, parties in con.execute(
                "SELECT claim_uid, source_id, debtor_party_ids FROM read_parquet(?) "
                "WHERE list_contains(?::VARCHAR[], claim_uid) ORDER BY claim_uid",
                [f.as_posix(), want]).fetchall():  # fmt: skip
                out.setdefault(str(uid), {"run": f.parent.name, "source_id": str(src),
                                          "debtor_party_ids": sorted(parties or []),
                                          "parcels": set()})  # fmt: skip
            m = f.parent / "matches.parquet"
            if not m.exists():
                continue
            cols = {r[0] for r in con.execute(
                "DESCRIBE SELECT * FROM read_parquet(?)", [m.as_posix()]).fetchall()}  # fmt: skip
            if not {"instrument_uid", "parcel_uid", "decision"} <= cols:
                continue
            for uid, parcel in con.execute(
                "SELECT DISTINCT instrument_uid, parcel_uid FROM read_parquet(?) "
                "WHERE decision = 'auto' AND parcel_uid IS NOT NULL "
                "AND list_contains(?::VARCHAR[], instrument_uid)",
                [m.as_posix(), want]).fetchall():  # fmt: skip
                if str(uid) in out:
                    out[str(uid)]["parcels"].add(str(parcel))
    finally:
        con.close()
    for c in out.values():
        c["parcels"] = sorted(c["parcels"])
    return out


def party_refs(con: duckdb.DuckDBPyConnection, claim: Mapping[str, Any]) -> list[str]:
    """A resolved claim's debtor parties as index refs (source_id:party_id): the records the
    index holds under those party ids, else the claim's own source."""
    pids = [str(p) for p in claim["debtor_party_ids"]]
    if not pids:
        return []
    found: dict[str, list[str]] = {}
    for src, pid in con.execute(
        f"SELECT DISTINCT source_id, party_id FROM names WHERE party_id IN {_in(pids)} "  # noqa: S608
        "ORDER BY ALL").fetchall():  # fmt: skip
        found.setdefault(str(pid), []).append(str(src))
    return [f"{s}:{p}" for p in pids for s in found.get(p, [str(claim["source_id"])])]


def auto_entries(
    con: duckdb.DuckDBPyConnection, auto: Mapping[str, Any], derived: Path = DERIVED,
    contact_log: Path = CONTACT_LOG,
) -> list[dict[str, Any]]:  # fmt: skip
    """Watch entries for every open claim (module doc): one `ref` per debtor party and one
    `parcel` per auto-matched parcel, labelled with the claim; a claim no run holds becomes
    an entry that only carries that note."""
    from equity.lead_export import read_log

    opened, closed = open_claims(read_log(contact_log))
    wanted = set(opened) if auto.get("contact_log") else set()
    notes: list[dict[str, Any]] = []
    for run in auto.get("exports") or []:
        path = latest_export(derived, str(run))
        if path is None:
            where = derived / str(run).lower() / "exports"
            notes.append({"claim": f"export:{run}", "label": f"exports of run {run}",
                          "note": f"no leads export under {where}"})  # fmt: skip
            continue
        wanted |= {u for u in export_claims(path) if u not in closed}
    claims = resolve_claims(derived, wanted)
    out: list[dict[str, Any]] = []
    for uid in sorted(wanted):
        label = f"claim {uid}"
        c = claims.get(uid)
        if c is None:
            out.append({"claim": uid, "label": label,
                        "note": "claim not found in any run's claims.parquet"})  # fmt: skip
            continue
        out += [{"ref": r, "label": label, "claim": uid} for r in party_refs(con, c)]
        out += [{"parcel": p, "label": label, "claim": uid} for p in c["parcels"]]
    return out + notes


# -- what the index holds for one entry ---------------------------------------------------------


def _parties(
    con: duckdb.DuckDBPyConnection, e: dict[str, Any]
) -> tuple[list[tuple[str, str]], str]:
    if e.get("ref"):
        if restricted_ref(str(e["ref"])):
            return [], "a restricted record (debt_kinds.yaml restricted_kinds): not watched"
        src, _, pid = str(e["ref"]).partition(":")
        return [(src, pid)], ""
    state = str(e.get("state", "")).upper()
    rows = con.execute(f"""
        SELECT n.source_id, n.party_id FROM names n JOIN sources s USING (source_id)
        WHERE n.name_key = name_key(?) AND s.state = ? {not_restricted("n.source_id")}
    """, [str(e.get("name", "")), state]).fetchall()  # noqa: S608  # fmt: skip
    if len(rows) > MAX_NAME_RECORDS:
        return [], f"{len(rows)} records hold this name in {state}: too common to watch"
    return [(str(a), str(b)) for a, b in rows], ""


def _money(amount: Any, sep: str = " ") -> str:
    return f"{sep}${float(amount):,.0f}" if amount is not None else ""


def tax_sales(con: duckdb.DuckDBPyConnection, parcels: Iterable[str], why: str = ""
              ) -> dict[str, str]:  # fmt: skip
    """The tax-sale stages (tax_sale_events) of these parcels, as sale items. The key leaves
    the date out, so a list re-read with a new date is not new. A record's later stages of one
    event (New York City's lien sale notices, one debt) are each their own item, by status."""
    uids = sorted(set(parcels))
    items: dict[str, str] = {}
    first: dict[str, str] = {}
    if not uids:
        return items
    for r in _rows(con, f"""
        SELECT source_id, parcel_uid, record_key, event, event_date, tax_year, amount,
               certificate_no, status_raw FROM tax_sale_events
        WHERE parcel_uid IN {_in(uids)}
        ORDER BY event_date NULLS FIRST, status_raw""", []):  # noqa: S608  # fmt: skip
        extra = [x for x in (f"tax year {r['tax_year']}" if r["tax_year"] else "",
                             f"certificate {r['certificate_no']}" if r["certificate_no"] else "",
                             f"'{r['status_raw']}'" if r["status_raw"] else "") if x]  # fmt: skip
        key = f"sale:tse:{r['source_id']}:{r['parcel_uid']}:{r['record_key']}:{r['event']}"
        status = str(r["status_raw"] or "")
        if first.setdefault(key, status) != status:
            key += f":{status}"
        items[key] = (
            f"{LABELS['sale']} {r['source_id']}: tax sale {r['event']} {r['event_date']} on "
            f"{r['parcel_uid']}{_money(r['amount'])}"
            + (f" ({', '.join(extra)})" if extra else "")
            + f" [{r['source_id']}:{r['record_key']}]{why}"
        )
    return items


def debtor_parcels(
    con: duckdb.DuckDBPyConnection, parties: list[tuple[str, str]]
) -> dict[str, str]:
    """parcel_uid -> how it is the watched records': 'owned' (listed owner) or 'matched' (the
    matcher's auto link, m_matches)."""
    mine = set(parties)
    ids = {p for _s, p in parties}
    out: dict[str, str] = {}
    if not ids:
        return out
    for src, pid, uid in con.execute(f"""
        SELECT source_id, party_id, parcel_uid FROM owners
        WHERE party_id IN {_in(ids)}""").fetchall():  # noqa: S608  # fmt: skip
        if (str(src), str(pid)) in mine and uid:
            out[str(uid)] = "owned"
    for (uid,) in con.execute(f"""
        SELECT DISTINCT parcel_uid FROM m_matches WHERE debtor_party_id IN {_in(ids)}
          AND decision = 'auto' AND parcel_uid IS NOT NULL""").fetchall():  # noqa: S608  # fmt: skip
        out.setdefault(str(uid), "matched")
    return out


def parcel_rows(
    con: duckdb.DuckDBPyConnection, parcels: Mapping[str, str], k: Kinds,
    skip: Iterable[str] = (),
) -> dict[str, str]:  # fmt: skip
    """Forced-sale and surplus rows on a watched record's parcels: list documents recorded
    against them (not already items, `skip`) and their tax-sale stages."""
    items: dict[str, str] = {}
    if not parcels:
        return items
    seen = set(skip)
    why = {"owned": "a parcel the watched record owns",
           "matched": "a parcel the matcher linked to the watched record"}  # fmt: skip
    for r in _rows(con, f"""
        SELECT x.parcel_uid, i.source_id, i.instrument_uid, i.doc_type, i.doc_type_raw,
               i.recorded_on, i.amount
        FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
        WHERE x.parcel_uid IN {_in(parcels)}""", []):  # noqa: S608  # fmt: skip
        kind = k.of(r["source_id"])
        if kind not in ("sale", "surplus") or f"doc:{r['source_id']}:{r['instrument_uid']}" in seen:
            continue
        items[f"{kind}:{r['source_id']}:{r['instrument_uid']}"] = (
            f"{k.label(r['source_id'])}{r['doc_type_raw'] or r['doc_type']} recorded "
            f"{r['recorded_on']} against {r['parcel_uid']}{_money(r['amount'])} "
            f"[{r['source_id']}:{r['instrument_uid']}] ({why[parcels[r['parcel_uid']]]})"
        )
    for p, how in sorted(parcels.items()):
        items.update(tax_sales(con, [p], f" ({why[how]})"))
    return items


def payees(
    con: duckdb.DuckDBPyConnection, parties: Iterable[tuple[str, str]], k: Kinds,
    suffix: Mapping[tuple[str, str], str] | None = None,
) -> dict[str, str]:  # fmt: skip
    """Payee items for the records on a payee list: one per payee business (a payee's rows in
    one partition of the list, equity.adapters.vendor_payments), or the record itself."""
    pay = {(s, p) for s, p in parties if k.of(s) == "payee"}
    items: dict[str, str] = {}
    if not pay:
        return items
    ids = {p for _s, p in pay}
    names = {(str(s), str(p)): str(n) for s, p, n in con.execute(
        f"SELECT source_id, party_id, raw_name FROM names WHERE party_id IN {_in(ids)}"  # noqa: S608
    ).fetchall()}  # fmt: skip
    found: set[tuple[str, str]] = set()
    for r in _rows(con, f"""
        SELECT r.source_id, r.party_id, r.sos_id, r.title, b.name, b.formed_on
        FROM business_roles r LEFT JOIN businesses b USING (source_id, sos_id)
        WHERE r.party_id IN {_in(ids)}""", []):  # noqa: S608  # fmt: skip
        key = (r["source_id"], r["party_id"])
        if key not in pay:
            continue
        found.add(key)
        items[f"payee:{r['source_id']}:{r['sos_id']}"] = (
            f"{k.label(r['source_id'])}{r['name'] or names.get(key, '')} "
            f"[{r['source_id']}:{r['sos_id']}]"
            + (f" ({r['title']})" if r["title"] else "")
            + (f", from {r['formed_on']}" if r["formed_on"] else "")
            + (suffix or {}).get(key, "")
        )
    for key in sorted(pay - found):
        items[f"payee:{key[0]}:{key[1]}"] = (
            f"{k.label(key[0])}{names.get(key, '')} [{key[0]}:{key[1]}]"
            + (suffix or {}).get(key, "")
        )
    return items


def _state_of(src_state: Any, addr_state: Any) -> str:
    return str(addr_state or "US") if src_state == "US" else str(src_state or "")


def same_name(con: duckdb.DuckDBPyConnection, ref: str, k: Kinds) -> tuple[dict[str, str], str]:
    """Payee, ucc, surplus and sale items of other records with the watched record's name in
    its state, each graded against it (grade_pair; rejected pairs left out), and a note."""
    src, _, pid = ref.partition(":")
    me = _rows(con, """
        SELECT n.name_key, n.name_flag, s.state AS s_state, a.state AS a_state
        FROM names n JOIN sources s USING (source_id)
        LEFT JOIN addresses a ON a.address_id = n.address_id
        WHERE n.source_id = ? AND n.party_id = ?""", [src, pid])  # fmt: skip
    if not me or not me[0]["name_key"] or me[0]["name_flag"]:
        return {}, ""
    state = _state_of(me[0]["s_state"], me[0]["a_state"])
    rows = _rows(con, f"""
        SELECT n.source_id, n.party_id, n.raw_name, s.state AS s_state, a.state AS a_state
        FROM names n JOIN sources s USING (source_id)
        LEFT JOIN addresses a ON a.address_id = n.address_id
        WHERE n.name_key = ? {not_restricted("n.source_id")}""", [me[0]["name_key"]])  # noqa: S608  # fmt: skip
    kin = {(r["source_id"], r["party_id"]): r["raw_name"] for r in rows
           if (r["source_id"], r["party_id"]) != (src, pid)
           and _state_of(r["s_state"], r["a_state"]) == state}  # fmt: skip
    if len(kin) > MAX_NAME_RECORDS:
        return {}, f"{len(kin)} other records share this name in {state}: not watched by name"
    if not kin:
        return {}, ""
    ids = {p for _s, p in kin}
    excl = set(k.exclude_roles)
    found: dict[str, tuple[tuple[str, str], str]] = {}  # item key -> (kin record, text)
    for r in _rows(con, f"""
        SELECT ip.source_id, ip.party_id, ip.role, i.instrument_uid, i.doc_type, i.doc_type_raw,
               i.recorded_on, i.amount
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)}""", []):  # noqa: S608  # fmt: skip
        key = (r["source_id"], r["party_id"])
        if key not in kin or r["role"] in excl:
            continue
        ref_ = f"[{r['source_id']}:{r['instrument_uid']}]"
        doc = r["doc_type_raw"] or r["doc_type"]
        kind = k.of(r["source_id"])
        if r["doc_type"] in k.ucc_doc_types:
            found[f"ucc:{r['source_id']}:{r['instrument_uid']}"] = (key, (
                f"UCC filing {doc} recorded {r['recorded_on']} ({r['role']})"
                f"{_money(r['amount'])} {ref_}"))  # fmt: skip
        elif kind in ("sale", "surplus"):
            found[f"{kind}:{r['source_id']}:{r['instrument_uid']}"] = (key, (
                f"{k.label(r['source_id'])}{doc} recorded {r['recorded_on']} ({r['role']})"
                f"{_money(r['amount'])} {ref_}"))  # fmt: skip
    for r in _rows(con, f"""
        SELECT cp.source_id, cp.party_id, cp.role, c.case_uid, c.case_number, c.filed_on
        FROM case_parties cp JOIN cases c USING (source_id, case_uid)
        WHERE cp.party_id IN {_in(ids)}""", []):  # noqa: S608  # fmt: skip
        key = (r["source_id"], r["party_id"])
        if key in kin and r["role"] not in excl and k.of(r["source_id"]) == "sale":
            found[f"sale:{r['source_id']}:{r['case_uid']}"] = (key, (
                f"{k.label(r['source_id'])}case {r['case_number']} filed {r['filed_on']} "
                f"({r['role']}) [{r['source_id']}:{r['case_uid']}]"))  # fmt: skip
    named = {key for key, _t in found.values()}
    for key in sorted(kin):  # on a surplus or sale list with nothing recorded under the name
        kind = k.of(key[0])
        if kind in ("sale", "surplus") and key not in named:
            found[f"{kind}:{key[0]}:{key[1]}"] = (key, f"{k.label(key[0])}named "
                                                       f"[{key[0]}:{key[1]}]")  # fmt: skip
    pay = {key for key in kin if k.of(key[0]) == "payee"}
    graded = {key for key, _t in found.values()} | pay
    if not graded:
        return {}, ""
    refs = [f"{s}:{p}" for s, p in sorted(graded)]
    names = pair_names(con, [ref, *refs])
    suffix: dict[tuple[str, str], str] = {}
    for key in sorted(graded):
        g = grade_pair(con, ref, f"{key[0]}:{key[1]}", names)
        if g["grade"] != "reject":
            suffix[key] = (f"; same name as the watched record: {kin[key]} [{key[0]}:{key[1]}], "
                           f"grade {g['grade']} ({g['rule']})")  # fmt: skip
    items = {item: text + suffix[key] for item, (key, text) in found.items() if key in suffix}
    items.update(payees(con, [x for x in pay if x in suffix], k, suffix))
    return items, ""


def observe(
    con: duckdb.DuckDBPyConnection, e: dict[str, Any], kinds: Kinds | None = None
) -> dict[str, Any]:
    """What the index holds now for one entry: {item id: description}, plus a note."""
    k = kinds or load_kinds()
    items: dict[str, str] = {}
    if e.get("parcel"):
        uid = str(e["parcel"])
        for r in _rows(con, """
            SELECT i.source_id, i.instrument_uid, i.doc_type, i.recorded_on, i.amount
            FROM instrument_parcels x JOIN instruments i USING (source_id, instrument_uid)
            WHERE x.parcel_uid = ?""", [uid]):  # fmt: skip
            items[f"doc:{r['source_id']}:{r['instrument_uid']}"] = (
                k.label(r["source_id"])
                + ("UCC filing " if r["doc_type"] in k.ucc_doc_types else "")
                + f"{r['doc_type']} recorded {r['recorded_on']} against {uid}"
                + (f" (${float(r['amount']):,.0f})" if r["amount"] is not None else "")
            )
        for r in _rows(con, """
            SELECT o.source_id, o.party_id, n.raw_name FROM owners o
            JOIN names n USING (source_id, party_id) WHERE o.parcel_uid = ?""", [uid]):  # fmt: skip
            items[f"owner:{r['source_id']}:{r['party_id']}"] = (
                f"{k.label(r['source_id'])}owner of {uid}: {r['raw_name']}"
            )
        for r in _rows(con, "SELECT * FROM tax_delinquencies WHERE parcel_uid = ?", [uid]):
            items[f"taxdelinq:{r['source_id']}:{r['certificate_no']}"] = (
                f"tax delinquency listing {r['status_raw']} (observed {r['observed_on']}) on {uid}"
            )
        items.update(tax_sales(con, [uid]))
        return {"items": items, "note": ""}
    if not (e.get("ref") or e.get("name")):
        return {"items": items, "note": str(e.get("note") or "nothing to watch")}
    parties, note = _parties(con, e)
    if not parties:
        return {"items": items, "note": note or "no record found"}
    ids = {p for _s, p in parties}
    mine = set(parties)
    for r in _rows(con, f"""
        SELECT ip.source_id, ip.party_id, ip.role, i.instrument_uid, i.doc_type, i.recorded_on,
               i.amount
        FROM instrument_parties ip JOIN instruments i USING (source_id, instrument_uid)
        WHERE ip.party_id IN {_in(ids)}""", []):  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) in mine:
            items[f"doc:{r['source_id']}:{r['instrument_uid']}"] = (
                k.label(r["source_id"])
                + ("UCC filing " if r["doc_type"] in k.ucc_doc_types else "")
                + f"{r['doc_type']} recorded {r['recorded_on']} ({r['role']})"
                + (f" ${float(r['amount']):,.0f}" if r["amount"] is not None else "")
            )
    for r in _rows(con, f"""
        SELECT cp.source_id, cp.party_id, cp.role, c.case_uid, c.case_number, c.filed_on,
               j.entered_on, b.chapter, b.discharge_on, b.dismissed_on
        FROM case_parties cp JOIN cases c USING (source_id, case_uid)
        LEFT JOIN judgments j USING (source_id, case_uid)
        LEFT JOIN bankruptcies b USING (source_id, case_uid)
        WHERE cp.party_id IN {_in(ids)}""", []):  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) not in mine:
            continue
        key = f"case:{r['source_id']}:{r['case_uid']}"
        items[key] = (f"{k.label(r['source_id'])}case {r['case_number']} filed {r['filed_on']} "
                      f"({r['role']})")  # fmt: skip
        if r["entered_on"]:
            items[key + ":judgment"] = f"judgment entered {r['entered_on']} in {r['case_number']}"
        if r["chapter"]:
            items[key + ":bk"] = f"bankruptcy chapter {r['chapter']} ({r['case_number']})"
        if r["discharge_on"]:
            items[key + ":discharge"] = f"bankruptcy discharge {r['discharge_on']}"
        if r["dismissed_on"]:
            items[key + ":dismissed"] = f"bankruptcy dismissed {r['dismissed_on']}"
    for r in _rows(con, f"""
        SELECT o.source_id, o.party_id, o.parcel_uid FROM owners o
        WHERE o.party_id IN {_in(ids)}""", []):  # noqa: S608  # fmt: skip
        if (r["source_id"], r["party_id"]) in mine:
            items[f"owns:{r['source_id']}:{r['parcel_uid']}"] = f"listed owner of {r['parcel_uid']}"
    items.update(payees(con, parties, k))
    items.update(parcel_rows(con, debtor_parcels(con, parties), k, skip=items))
    if e.get("ref"):
        more, kin_note = same_name(con, str(e["ref"]), k)
        items.update({x: t for x, t in more.items() if x not in items})
        note = "; ".join(x for x in (note, kin_note) if x)
    return {"items": items, "note": note}


def _kind(item: str) -> str:
    return item.split(":", 1)[0]


def effect_of(item: str, text: str, held: Iterable[str]) -> str:
    """What a new item does to the records held before: "adds" one, "changes" one, or "both"."""
    base, _, last = item.rpartition(":")
    if item.startswith("case:") and last in ("judgment", "bk", "discharge", "dismissed"):
        return "changes" if base in held else "adds"
    if item.startswith("doc:") and re.search(r"\b(\w*RELEASE|SATISFACTION|ASSIGNMENT)", text):
        return "both"  # a new document that ends or moves an older one
    return "adds"


def sources_behind(
    con: duckdb.DuckDBPyConnection, e: dict[str, Any]
) -> tuple[list[str], list[str]]:
    """The sources one entry's answer rests on (equity.source_dates.behind)."""
    if e.get("parcel"):
        return source_dates.behind(con, [], [str(e["parcel"])])
    if not (e.get("ref") or e.get("name")):
        return [], []
    parties, _note = _parties(con, e)
    parcels = debtor_parcels(con, parties) if parties else {}
    return source_dates.behind(con, [f"{s}:{p}" for s, p in parties], parcels)


def last_checked(state_file: Path) -> date | None:
    if not state_file.exists():
        return None
    at = json.loads(state_file.read_text()).get(STATE_CHECKED)
    if at:
        return datetime.fromisoformat(at).date()
    return datetime.fromtimestamp(state_file.stat().st_mtime, UTC).date()


def add_dates(
    con: duckdb.DuckDBPyConnection, entries: list[dict[str, Any]], results: list[dict[str, Any]],
    since: date | None, read: source_dates.StateReader,
) -> None:  # fmt: skip
    """Give each result with an earlier snapshot the read dates of the sources behind it."""
    for e, r in zip(entries, results, strict=True):
        if r["baseline"] or since is None:
            continue
        sources, missing = sources_behind(con, e)
        if sources or missing:
            rows = source_dates.checked(con, sources, since, read)
            r["checked"] = any(c.covers for c in rows)
            r["sources"] = source_dates.summary(rows, missing, since)


def check(
    con: duckdb.DuckDBPyConnection, entries: list[dict[str, Any]], state_file: Path,
    kinds: Kinds | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """Compare each entry with its last snapshot; save the new snapshot. Returns one result per
    entry: {key, label, baseline, new: [descriptions], gone: [...], note}. Items of a kind the
    last snapshot did not hold (one written before the kind existed) are a baseline too."""
    previous = json.loads(state_file.read_text()) if state_file.exists() else {}
    known = set(previous.get(STATE_KINDS, OLD_KINDS))
    k = kinds or load_kinds()
    current: dict[str, Any] = {STATE_KINDS: list(KINDS),
                               STATE_CHECKED: datetime.now(UTC).isoformat()}  # fmt: skip
    results = []
    for e in entries:
        key = entry_key(e)
        seen = observe(con, e, k)
        before = previous.get(key)
        now = seen["items"]
        current[key] = now
        if before is None:
            results.append({"key": key, "label": e.get("label", ""), "baseline": True,
                            "new": [], "gone": [], "note": seen["note"],
                            "items": len(now)})  # fmt: skip
            continue
        fresh = [x for x in sorted(set(now) - set(before)) if _kind(x) in known]
        results.append({
            "key": key, "label": e.get("label", ""), "baseline": False,
            "new": [now[x] for x in fresh],
            "effects": [effect_of(x, now[x], before) for x in fresh],
            "gone": [before[x] for x in sorted(set(before) - set(now))],
            "note": seen["note"], "items": len(now),
        })  # fmt: skip
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(current, indent=1, sort_keys=True))
    return results


def report(results: list[dict[str, Any]], when: datetime) -> str:
    changed = [r for r in results if r["new"] or r["gone"]]
    unknown = [r for r in results if r.get("checked") is False and r not in changed]
    lines = [f"# Watchlist check {when:%Y-%m-%d %H:%M} UTC", "",
             f"{len(results)} entries, {len(changed)} with changes, "
             f"{sum(r['baseline'] for r in results)} new baselines"
             + (f", {len(unknown)} not known: none of their sources has been read since the last "
                "check" if unknown else "") + ".", ""]  # fmt: skip
    for r in results:
        if not (r["new"] or r["gone"] or r["note"] or r in unknown):
            continue
        lines.append(f"## {r['label'] or r['key']}")
        if r["label"]:
            lines.append(f"- entry: {r['key']}")
        effects = r.get("effects") or ["adds"] * len(r["new"])
        lines += [f"- NEW: {x} ({EFFECT_TEXT[e]})" for x, e in zip(r["new"], effects, strict=True)]
        lines += [f"- gone from the index: {x} ({EFFECT_TEXT['changes']})" for x in r["gone"]]
        if r in unknown:
            lines.append("- not known: none of its sources has been read since the last check")
        if r["note"]:
            lines.append(f"- note: {r['note']}")
        lines.append("")
    dated = sorted({s for r in results for s in r.get("sources") or []
                    if not s.startswith("no source behind")})  # fmt: skip
    if dated:
        lines += ["## Sources behind this check", *(f"- {s}" for s in dated), ""]
    return "\n".join(lines)


def run(
    db: Path,
    watchlist: Path,
    out: Path,
    log: Any = print,
    con: duckdb.DuckDBPyConnection | None = None,
    env: Mapping[str, str] | None = None,
    derived: Path = DERIVED,
    contact_log: Path = CONTACT_LOG,
    read: source_dates.StateReader | None = None,
) -> list[dict[str, Any]] | None:
    """Check a watchlist file if there is one (None if not) and write the alerts file. Pass
    `con` to reuse an open connection (build does: one process may not open the file twice).
    The file's `auto` block adds the open claims (auto_entries, read from `derived` and
    `contact_log`). When something changed and EQUITY_NOTIFY_URL is set (in `env`, default
    the process environment), a counts-only alert is pushed (equity.notify)."""
    if not watchlist.exists():
        return None
    own = con is None
    con = con or connect(db, read_only=True)
    try:
        entries = load(watchlist)
        auto = load_auto(watchlist)
        if auto:
            entries += auto_entries(con, auto, derived, contact_log)
        merged = merge(entries)
        since = last_checked(out / "state.json")
        results = check(con, merged, out / "state.json")
        add_dates(con, merged, results, since, read or source_dates.reader())
    finally:
        if own:
            con.close()
    now = datetime.now(UTC)
    path = out / f"alerts-{now:%Y-%m-%d}.md"
    path.write_text(report(results, now))
    from equity.security import log_action

    log_action("watch_alerts", path, len(results), 0, False, "internal_review")
    changed = sum(bool(r["new"] or r["gone"]) for r in results)
    log(f"watchlist: {len(results)} entries, {changed} with changes -> {path}")
    from equity import notify  # counts per changed entry only (EQUITY_NOTIFY_URL, if set)

    event = notify.watch_event(results, now)
    if event is not None:
        notify.deliver(event, os.environ if env is None else env, log=log)
    return results


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - CLI
    args_in = sys.argv[1:] if argv is None else argv
    if args_in[:1] == ["recheck"]:
        from equity import lead_recheck

        return lead_recheck.main(args_in[1:])
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, default=DEFAULT_DB)
    ap.add_argument("--list", type=Path, default=WATCHLIST)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--derived", type=Path, default=DERIVED)
    args = ap.parse_args(args_in)
    if run(args.db, args.list, args.out, derived=args.derived,
           contact_log=args.derived / "contact_log.jsonl",
           read=source_dates.stored_reader()) is None:  # fmt: skip
        print(f"no watchlist at {args.list} (template: docs/watchlist-template.yaml)")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
