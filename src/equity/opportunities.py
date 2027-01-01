"""Opportunity categories: tag records, parties and parcels of the search index with the 18
categories in config/opportunity_categories.yaml, each tag naming the selector rule that put
the record there. Fixed rules over stored records only: no score, no model, no guessed value.

    uv run python -m equity.search --category tax_deeds --state OH --limit 20
    uv run python -m equity.search --categories                     # the category list
    uv run python -m equity.opportunities --coverage > docs/categories.md
    uv run python -m equity.opportunities --check                   # validate the config

--show <ref> and --parcel <id> carry a `categories` field (entity_categories,
parcel_categories); the equity-tools MCP server's `category` tool returns category_rows.

Every selector is a SELECT over the index that yields one uniform row per record (ROW_COLS):
the record's source and party (ref source_id:party_id; a business is
source_id:business:<sos_id>), state, parcel_uid, instrument_uid, case_uid, a date, an amount
and what the record says (detail). A selector whose owner parameter is null in the config is
not run: it is reported under `skipped` as "parameter not set". Restricted debt kinds
(config/debt_kinds.yaml restricted_kinds) never come back, as in every search across people.

The coverage page (docs/categories.md) is built from the config, the adapter registry and the
other configs only (no index needed), like equity.gaps, and is rebuilt after each merge
(`make pages`).
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity import restricted_docs
from equity.config import CONFIG_DIR, _load
from equity.schema.enums import DOC_TYPES

CONFIG = CONFIG_DIR / "opportunity_categories.yaml"
ROW_COLS = ("source_id", "party_id", "raw_name", "name_key", "state", "parcel_uid",
            "instrument_uid", "case_uid", "on_date", "amount", "detail")  # fmt: skip
KINDS = ("source_records", "doc_type", "judgment", "docket_text", "bankruptcy", "gate_block",
         "death_flag", "transfer_flag", "lead_column", "open_mortgage_age", "land_use",
         "tax_delinquency_listed", "owner_type", "owner_name", "assessment_ratio")  # fmt: skip
# Parameters each kind may carry (beyond rule, kind, params, feeds, feeds_doc_types).
KIND_KEYS: dict[str, frozenset[str]] = {
    "source_records": frozenset({"sources", "debt_kinds"}),
    "doc_type": frozenset({"doc_types", "open_only"}),
    "judgment": frozenset({"judgment_types"}),
    "docket_text": frozenset({"pattern"}),
    "bankruptcy": frozenset({"asset_case"}),
    "gate_block": frozenset({"blocks", "sol_renewable"}),
    "death_flag": frozenset(),
    "transfer_flag": frozenset(),
    "lead_column": frozenset({"column", "op", "value"}),
    "open_mortgage_age": frozenset(),
    "land_use": frozenset({"pattern"}),
    "tax_delinquency_listed": frozenset(),
    "owner_type": frozenset({"pattern"}),
    "owner_name": frozenset({"pattern"}),
    "assessment_ratio": frozenset(),
}
# Owner parameters a kind reads from `params` (null until the owner sets them).
KIND_PARAMS: dict[str, frozenset[str]] = {
    "open_mortgage_age": frozenset({"min_years"}),
    "assessment_ratio": frozenset({"min_gap_points"}),
}
OPS = (">", ">=", "=", "<", "<=")
FEED_TOKENS = ("@runs", "@run_deeds", "@run_mortgages", "@death_lists", "@parcel_rolls")
ROLL_SUFFIXES = (".parcels", ".owners")  # @parcel_rolls: every parcel or owner roll
COMMON_KEYS = frozenset({"rule", "kind", "params", "feeds", "feeds_doc_types"})
PER_ENTITY = 5  # records shown per rule on --show and --parcel


@dataclass(frozen=True)
class Selector:
    rule: str
    kind: str
    spec: Mapping[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        return self.spec.get(key, default)

    @property
    def params(self) -> dict[str, Any]:
        return dict(self.spec.get("params") or {})

    def unset(self) -> list[str]:
        """Owner parameters this selector needs that are still null."""
        need = KIND_PARAMS.get(self.kind, frozenset())
        return sorted(k for k in need if self.params.get(k) is None)


@dataclass(frozen=True)
class Category:
    id: str
    label: str
    definition: str
    selectors: tuple[Selector, ...]
    note: str | None = None


@dataclass
class Config:
    status: str
    exclude_roles: tuple[str, ...]
    categories: tuple[Category, ...]
    path: Path = CONFIG

    def category(self, cid: str) -> Category:
        for c in self.categories:
            if c.id == cid:
                return c
        raise LookupError(f"no category {cid!r}; known: {', '.join(self.ids())}")

    def ids(self) -> list[str]:
        return [c.id for c in self.categories]


@lru_cache(maxsize=8)
def _yaml(path: Path, _changed: int) -> dict[str, Any]:
    """A config file, read again only when it changed (every --show reads two of them)."""
    return dict(yaml.safe_load(path.read_text()) or {})


def _read(path: Path) -> dict[str, Any]:
    return _yaml(path, path.stat().st_mtime_ns)


def load(path: Path | None = None) -> Config:
    p = path or CONFIG
    data = _read(p)
    cats = []
    for c in data.get("categories") or []:
        sels = tuple(Selector(str(s["rule"]), str(s["kind"]), s) for s in c.get("selectors") or [])
        cats.append(Category(str(c["id"]), str(c["label"]), str(c["definition"]), sels,
                             c.get("note")))  # fmt: skip
    roles = tuple(str(r) for r in data.get("exclude_roles") or [])
    return Config(str(data.get("status") or "draft"), roles, tuple(cats), p)


def debt_kinds_map() -> dict[str, str]:
    """source_id -> debt kind (config/debt_kinds.yaml; EQUITY_DEBT_KINDS overrides the path,
    as for restricted kinds)."""
    p = Path(os.environ.get("EQUITY_DEBT_KINDS") or CONFIG_DIR / "debt_kinds.yaml")
    data = _read(p)
    return {str(k): str(v) for k, v in (data.get("sources") or {}).items()}


def renewable_states(config_dir: Path | None = None) -> frozenset[str]:
    """States whose config/sol.yaml entry says renewable: true (confirmed values only)."""
    states = _load("sol.yaml", config_dir).get("states") or {}
    return frozenset(str(s) for s, v in states.items() if (v or {}).get("renewable") is True)


def validate(cfg: Config, kinds: Mapping[str, str] | None = None) -> list[str]:
    """Every problem in the config: unknown kinds, doc types, debt kinds, gate blocks, ops,
    keys or parameters, bad patterns, duplicate ids. Empty when it is sound."""
    from equity.matching.gate import BLOCKS

    known_kinds = set((kinds if kinds is not None else debt_kinds_map()).values())
    errs: list[str] = []
    seen: set[str] = set()
    for c in cfg.categories:
        if c.id in seen:
            errs.append(f"duplicate category {c.id}")
        seen.add(c.id)
        if not c.selectors:
            errs.append(f"{c.id}: no selectors")
        rules: set[str] = set()
        for s in c.selectors:
            where = f"{c.id}.{s.rule}"
            if s.rule in rules:
                errs.append(f"{where}: duplicate rule in category")
            rules.add(s.rule)
            if s.kind not in KINDS:
                errs.append(f"{where}: unknown kind {s.kind}")
                continue
            extra = set(s.spec) - COMMON_KEYS - KIND_KEYS[s.kind]
            if extra:
                errs.append(f"{where}: unknown keys {sorted(extra)}")
            bad_params = set(s.params) - KIND_PARAMS.get(s.kind, frozenset())
            if bad_params:
                errs.append(f"{where}: unknown params {sorted(bad_params)}")
            for k in KIND_PARAMS.get(s.kind, frozenset()):
                if k not in s.params:
                    errs.append(f"{where}: params.{k} missing (null until the owner sets it)")
                v = s.params.get(k)
                if v is not None and not isinstance(v, int | float):
                    errs.append(f"{where}: params.{k} must be a number or null")
            for t in list(s.get("doc_types") or []) + list(s.get("feeds_doc_types") or []):
                if t not in DOC_TYPES:
                    errs.append(f"{where}: unknown doc type {t}")
            for k in s.get("debt_kinds") or []:
                if k not in known_kinds:
                    errs.append(f"{where}: debt kind {k} is no source's kind")
            for b in s.get("blocks") or []:
                if b not in BLOCKS:
                    errs.append(f"{where}: unknown gate block {b}")
            if s.kind == "lead_column":
                if not re.fullmatch(r"[a-z_]+", str(s.get("column") or "")):
                    errs.append(f"{where}: column must be a leads column name")
                if s.get("op") not in OPS:
                    errs.append(f"{where}: op must be one of {OPS}")
                if not isinstance(s.get("value"), int | float):
                    errs.append(f"{where}: value must be a number")
            if s.kind in ("docket_text", "land_use", "owner_type", "owner_name"):
                try:
                    re.compile(str(s.get("pattern") or ""))
                except re.error as e:
                    errs.append(f"{where}: bad pattern ({e})")
                if not s.get("pattern"):
                    errs.append(f"{where}: pattern missing")
            if s.kind == "source_records" and not (s.get("sources") or s.get("debt_kinds")):
                errs.append(f"{where}: give sources or debt_kinds")
            for f in s.get("feeds") or []:
                if str(f).startswith("@") and f not in FEED_TOKENS:
                    errs.append(f"{where}: unknown feed {f}")
    return errs


# -- SQL per selector ----------------------------------------------------------------------------


def _lit(values: Iterable[str]) -> str:
    vals = sorted(set(values))
    if not vals:
        return "(NULL)"
    return "(" + ", ".join("'" + v.replace("'", "''") + "'" for v in vals) + ")"


def _has(con: duckdb.DuckDBPyConnection, table: str) -> bool:
    row = con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = ?", [table])
    one = row.fetchone()
    return bool(one and one[0])


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    return {str(r[0]) for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]
    ).fetchall()}  # fmt: skip


def _state(src: str, addr: str) -> str:
    """A record's state: its source's, or for a national (US) source the party's address."""
    return f"CASE WHEN {src}.state = 'US' THEN coalesce({addr}.state, 'US') ELSE {src}.state END"


@dataclass
class Ctx:
    """What the SQL builders read besides the selector: the creditor roles to leave out, the
    index's source ids, the debt-kind map, the renewable states and the as-of date."""

    exclude_roles: tuple[str, ...]
    sources: list[str]
    kinds: Mapping[str, str]
    renewable: frozenset[str]
    as_of: date
    states: Mapping[str, str] = field(default_factory=dict)  # source_id -> its state
    state: str | None = None  # the state asked for (two letters), when one was
    tables: set[str] = field(default_factory=set)
    cols: dict[str, set[str]] = field(default_factory=dict)
    placed: set[str] = field(default_factory=set)  # national sources read into _here (_in_state)
    withheld: str = ""  # the condition leaving out child-support and medical liens

    def table_cols(self, table: str) -> set[str]:
        return self.cols.get(table, set())

    def within(self, ids: list[str] | None, national: bool = True) -> list[str] | None:
        """ids (None: every source) cut to those that can hold a record of the state asked for:
        its own sources and, when the rule reads a party's address for it, the national ones."""
        if self.state is None:
            return ids
        ok = {self.state} | ({"US"} if national else set())
        return [s for s in (self.sources if ids is None else ids) if self.states.get(s) in ok]

    def local(self, ids: list[str] | None) -> bool:
        """No national source among ids: a record's state is its source's, no address needed."""
        return ids is not None and all(self.states.get(s) != "US" for s in ids)


@dataclass(frozen=True)
class Part:
    """One SELECT (ROW_COLS) of a selector. When its rows are dated by a record it starts from,
    base says which: ("instruments" or "cases", the condition on them), or ("parcels", a SELECT
    of the parcel_uid, base_source, on_date, amount and detail its rows are built from). The
    people or registered businesses of a list: ("listed" or "businesses", its sources). For the
    owners of some name or type: ("owner_name", the condition on names n) or ("owner_type",
    the condition on owner_types o); on: the only sources they can be of (None: any)."""

    sql: str
    base: tuple[str, str] | None = None
    on: list[str] | None = None


def _party_rows(ids: list[str] | None, excl: str, table: str, key: str) -> str:
    """Parties of instruments or cases (table instrument_parties / case_parties, key column)
    outside the creditor roles and not flagged as a government name; ids: only these
    sources (None: any). Where a court names the debtor, its defendants are not listed: some
    courts print each person as both, and a defendant who is not a debtor owes nothing."""
    # both sides by source: names is the country's, and the join reads all that is not cut
    only = f"ip.source_id IN {_lit(ids)} AND n.source_id IN {_lit(ids)} AND " if (
        ids is not None) else ""  # fmt: skip
    more = (
        ""
        if table != "case_parties"
        else """
          AND NOT (ip.role = 'defendant' AND EXISTS (
              SELECT 1 FROM case_parties d WHERE d.source_id = ip.source_id
              AND d.case_uid = ip.case_uid AND d.role = 'debtor'))"""
    )
    return f"""
        SELECT ip.source_id, ip.{key}, ip.party_id, n.raw_name, n.name_key, n.address_id
        FROM {table} ip JOIN names n USING (source_id, party_id)
        WHERE {only}ip.role NOT IN {excl} AND n.name_flag IS DISTINCT FROM 'government'{more}
    """  # noqa: S608


def _place(ids: list[str] | None, ctx: Ctx, addr: str) -> tuple[str, str]:
    """The state column of records of these sources, and the join to addresses it needs."""
    if ctx.local(ids):
        return "s.state", ""
    return _state("s", "a"), f"LEFT JOIN addresses a ON a.address_id = {addr}"


def _inst_rows(where: str, ids: list[str] | None, excl: str, ctx: Ctx,
               open_only: bool = False) -> Part:  # fmt: skip
    """One row per instrument x parcel x non-creditor party (NULL party when it names none:
    a list keyed by parcel only)."""
    ids = ctx.within(ids)
    if ids is not None:
        where = f"i.source_id IN {_lit(ids)} AND {where}"
    where += ctx.withheld
    state, addresses = _place(ids, ctx, "pn.address_id")
    parcels = "" if ids is None else f" AND x.source_id IN {_lit(ids)}"
    released = (
        """
        AND NOT EXISTS (SELECT 1 FROM instrument_refs r WHERE r.source_id = i.source_id
            AND r.to_uid = i.instrument_uid AND r.ref_type IN ('releases', 'satisfies_judgment'))
        AND coalesce(i.doc_type_raw, '') NOT LIKE '%(satisfied)'"""
        if open_only
        else ""
    )
    sql = f"""
        SELECT i.source_id, pn.party_id, pn.raw_name, pn.name_key, {state} AS state,
               x.parcel_uid, i.instrument_uid, NULL::VARCHAR AS case_uid,
               i.recorded_on AS on_date, i.amount,
               i.doc_type || coalesce(': ' || i.doc_type_raw, '') AS detail
        FROM instruments i JOIN sources s USING (source_id)
        LEFT JOIN instrument_parcels x
          ON x.source_id = i.source_id AND x.instrument_uid = i.instrument_uid{parcels}
        LEFT JOIN ({_party_rows(ids, excl, "instrument_parties", "instrument_uid")}) pn
          ON pn.source_id = i.source_id AND pn.instrument_uid = i.instrument_uid
        {addresses}
        WHERE {where}{released}
    """  # noqa: S608
    return Part(sql, ("instruments", where))


# a dismissed case with no judgment entered: nobody was awarded anything
NOT_DISMISSED = """ AND NOT (coalesce(c.status, '') ILIKE '%dismiss%' AND NOT EXISTS (
    SELECT 1 FROM judgments jd WHERE jd.source_id = c.source_id AND jd.case_uid = c.case_uid))"""


def _case_rows(where: str, ids: list[str] | None, excl: str, ctx: Ctx) -> Part:
    """One row per court case x non-creditor party; dated by its judgment, else its filing."""
    ids = ctx.within(ids)
    if ids is not None:
        where = f"c.source_id IN {_lit(ids)} AND {where}"
    state, addresses = _place(ids, ctx, "pn.address_id")
    sql = f"""
        SELECT c.source_id, pn.party_id, pn.raw_name, pn.name_key, {state} AS state,
               NULL::VARCHAR AS parcel_uid, NULL::VARCHAR AS instrument_uid, c.case_uid,
               coalesce(j.entered_on, c.filed_on) AS on_date, j.principal AS amount,
               'case ' || coalesce(c.case_number, c.case_uid)
                 || coalesce(' (' || c.case_type || ')', '')
                 || coalesce(', judgment ' || j.judgment_type, '') AS detail
        FROM cases c JOIN sources s USING (source_id)
        LEFT JOIN (SELECT source_id, case_uid, max(entered_on) AS entered_on,
                          sum(principal) AS principal,
                          string_agg(DISTINCT judgment_type, ', ' ORDER BY judgment_type)
                            AS judgment_type
                   FROM judgments GROUP BY source_id, case_uid) j
          ON j.source_id = c.source_id AND j.case_uid = c.case_uid
        LEFT JOIN ({_party_rows(ids, excl, "case_parties", "case_uid")}) pn
          ON pn.source_id = c.source_id AND pn.case_uid = c.case_uid
        {addresses}
        WHERE {where}
    """  # noqa: S608
    return Part(sql, ("cases", where))


def _parcel_part(base: str) -> Part:
    return Part(_parcel_rows(base), ("parcels", base))


def _parcel_rows(base: str) -> str:
    """Rows for parcel-level selectors: base yields (parcel_uid, base_source, on_date, amount,
    detail); each owner of record of the parcel becomes a row (none: one row, no party)."""
    return f"""
        SELECT coalesce(o.source_id, b.base_source) AS source_id, o.party_id, n.raw_name,
               n.name_key, coalesce(so.state, sb.state) AS state, b.parcel_uid,
               NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS case_uid, b.on_date,
               b.amount, b.detail
        FROM ({base}) b
        LEFT JOIN owners o ON o.parcel_uid = b.parcel_uid
        LEFT JOIN names n ON n.source_id = o.source_id AND n.party_id = o.party_id
        LEFT JOIN sources so ON so.source_id = o.source_id
        LEFT JOIN sources sb ON sb.source_id = b.base_source
    """  # noqa: S608


def _matcher_rows(table: str, party: str, cols: str, where: str) -> str:
    """Rows from a matcher table (m_*), keyed by the debtor's party id, named from names."""
    return f"""
        SELECT n.source_id, t.{party} AS party_id, n.raw_name, n.name_key, {cols}
        FROM {table} t LEFT JOIN names n ON n.party_id = t.{party}
        WHERE {where}
    """  # noqa: S608


def selector_ids(sel: Selector, ctx: Ctx) -> list[str]:
    """The index's source ids a source_records selector reads: its globs and debt kinds."""
    globs = [str(g) for g in sel.get("sources") or []]
    kinds = {str(k) for k in sel.get("debt_kinds") or []}
    return sorted(
        s for s in ctx.sources if any(fnmatchcase(s, g) for g in globs) or ctx.kinds.get(s) in kinds
    )


def build_sql(sel: Selector, ctx: Ctx) -> str | None:
    """The selector's SELECT (ROW_COLS), or None when the index lacks what it reads."""
    parts = build_parts(sel, ctx)
    return None if parts is None else " UNION ALL ".join(p.sql for p in parts)


def build_parts(sel: Selector, ctx: Ctx) -> list[Part] | None:
    """The SELECTs whose rows together are the selector's, or None when the index lacks what
    it reads."""
    excl = _lit(ctx.exclude_roles)
    k = sel.kind
    if k == "source_records":
        ids = selector_ids(sel, ctx)
        if not ids:
            return None
        here = ctx.within(ids) or []
        own = _lit(here)
        state, addresses = _place(here, ctx, "ba.principal_address_id")
        at, home = _place(here, ctx, "n.address_id")
        biz = f"""
            SELECT b.source_id, 'business:' || b.sos_id AS party_id, b.name AS raw_name,
                   b.name_key, {state} AS state, NULL::VARCHAR AS parcel_uid,
                   NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS case_uid,
                   b.formed_on AS on_date, NULL::DOUBLE AS amount,
                   'registered business' || coalesce(' (' || b.status || ')', '') AS detail
            FROM businesses b JOIN sources s USING (source_id)
            LEFT JOIN business_addresses ba ON ba.source_id = b.source_id AND ba.sos_id = b.sos_id
            {addresses}
            WHERE b.source_id IN {own}
        """  # noqa: S608
        listed = f"""
            SELECT n.source_id, n.party_id, n.raw_name, n.name_key, {at} AS state,
                   o.parcel_uid, NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS case_uid,
                   o.observed_on AS on_date, NULL::DOUBLE AS amount,
                   CASE WHEN o.parcel_uid IS NULL THEN 'named on the list'
                        ELSE 'owner of record' END AS detail
            FROM names n JOIN sources s USING (source_id)
            {home}
            LEFT JOIN owners o ON o.source_id = n.source_id AND o.party_id = n.party_id
              AND o.source_id IN {own}
            WHERE {_unlinked(own)}
        """  # noqa: S608
        return [_inst_rows("TRUE", ids, excl, ctx),
                _case_rows("TRUE" + NOT_DISMISSED, ids, excl, ctx),
                Part(listed, ("listed", own)), Part(biz, ("businesses", own))]  # fmt: skip
    if k == "doc_type":
        where = f"i.doc_type IN {_lit(str(t) for t in sel.get('doc_types') or [])}"
        return [_inst_rows(where, None, excl, ctx, bool(sel.get("open_only")))]
    if k == "judgment":
        types = [str(t) for t in sel.get("judgment_types") or []]
        cond = f" AND jj.judgment_type IN {_lit(types)}" if types else ""
        return [_case_rows(f"EXISTS (SELECT 1 FROM judgments jj WHERE jj.source_id = c.source_id "  # noqa: S608
                           f"AND jj.case_uid = c.case_uid{cond})", None, excl, ctx)]  # fmt: skip
    if k == "docket_text":
        pat = str(sel.get("pattern")).replace("'", "''")
        return [_case_rows(f"EXISTS (SELECT 1 FROM docket_entries d WHERE d.source_id = "  # noqa: S608
                           f"c.source_id AND d.case_uid = c.case_uid AND "
                           f"regexp_matches(d.text, '{pat}', 'i'))", None, excl, ctx)]  # fmt: skip
    if k == "bankruptcy":
        cond = " AND b.asset_case" if sel.get("asset_case") is True else ""
        return [_case_rows(f"EXISTS (SELECT 1 FROM bankruptcies b WHERE b.source_id = c.source_id "  # noqa: S608
                           f"AND b.case_uid = c.case_uid{cond})", None, excl, ctx)]  # fmt: skip
    if k == "gate_block":
        if "m_action_gate" not in ctx.tables:
            return None
        blocks = "[" + ", ".join(f"'{b}'" for b in sel.get("blocks") or []) + "]"
        where = f"list_has_any(t.blocks, {blocks})"
        if sel.get("sol_renewable") is True:
            where += f" AND split_part(t.state, '-', 1) IN {_lit(ctx.renewable)}"
        cols = ("split_part(t.state, '-', 1) AS state, t.parcel_uid, t.instrument_uid, "
                "NULL::VARCHAR AS case_uid, t.as_of AS on_date, NULL::DOUBLE AS amount, "
                f"'gate: ' || array_to_string(list_intersect(t.blocks, {blocks}), ', ') "
                "AS detail")  # fmt: skip
        return [Part(_matcher_rows("m_action_gate", "debtor_party_id", cols, where))]
    if k == "death_flag":
        if "m_death_flags" not in ctx.tables:
            return None
        cols = ("split_part(t.state, '-', 1) AS state, NULL::VARCHAR AS parcel_uid, "
                "NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS case_uid, "
                "t.death_date AS on_date, NULL::DOUBLE AS amount, "
                "'name on death list ' || coalesce(t.source_id, '') AS detail")  # fmt: skip
        return [Part(_matcher_rows("m_death_flags", "debtor_party_id", cols, "TRUE"))]
    if k == "transfer_flag":
        need = {"debtor_party_id", "debt_uid", "deed_uid", "deed_on", "parcel_uid"}
        if not need <= ctx.table_cols("m_transfer_flags"):
            return None
        cols = ("split_part(t.state, '-', 1) AS state, t.parcel_uid, t.deed_uid AS instrument_uid, "
                "NULL::VARCHAR AS case_uid, t.deed_on AS on_date, "
                + ("t.consideration" if "consideration" in ctx.table_cols("m_transfer_flags")
                   else "NULL::DOUBLE") + " AS amount, "
                "'deed after debt ' || coalesce(t.debt_uid, '') AS detail")  # fmt: skip
        return [Part(_matcher_rows("m_transfer_flags", "debtor_party_id", cols, "TRUE"))]
    if k == "lead_column":
        col = str(sel.get("column"))
        if col not in ctx.table_cols("leads"):
            return None
        op, val = str(sel.get("op")), float(sel.get("value"))
        return [
            Part(f"""
            SELECT split_part(r, ':', 1) AS source_id,
                   r[length(split_part(r, ':', 1)) + 2:] AS party_id, l.debtor_name AS raw_name,
                   l.name_key, l.state, NULL::VARCHAR AS parcel_uid,
                   NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS case_uid,
                   l.first_debt_on AS on_date, l.debt_amount AS amount,
                   'lead ' || l.lead_id || ': {col} = ' || l.{col} AS detail
            FROM (SELECT *, unnest(debtor_refs) AS r FROM leads WHERE {col} {op} {val}
                  AND grade <> 'reject') l
        """)  # noqa: S608
        ]
    if k == "open_mortgage_age":
        years = int(sel.params["min_years"])
        table = "parcel_equity" if "parcel_equity" in ctx.tables else "v_parcel_equity"
        cutoff = date(ctx.as_of.year - years, ctx.as_of.month,
                      min(ctx.as_of.day, 28)).isoformat()  # fmt: skip
        return [
            _parcel_part(f"""
            SELECT parcel_uid, NULL::VARCHAR AS base_source, oldest_open_on AS on_date,
                   open_principal AS amount,
                   'open mortgages ' || open_mortgages || ', oldest recorded '
                     || oldest_open_on AS detail
            FROM {table} WHERE open_mortgages > 0 AND oldest_open_on <= DATE '{cutoff}'
        """)  # noqa: S608
        ]
    if k == "land_use":
        pat = str(sel.get("pattern")).replace("'", "''")
        return [
            _parcel_part(f"""
            SELECT parcel_uid, source_id AS base_source, NULL::DATE AS on_date,
                   NULL::DOUBLE AS amount, 'land use: ' || land_use_desc AS detail
            FROM parcels WHERE regexp_matches(land_use_desc, '{pat}', 'i')
        """)  # noqa: S608
        ]
    if k == "tax_delinquency_listed":
        return [
            _parcel_part("""
            SELECT parcel_uid, source_id AS base_source, observed_on AS on_date,
                   NULL::DOUBLE AS amount,
                   'delinquent-tax listing' || coalesce(' (' || status_raw || ')', '')
                     || coalesce(', listed ' || times_listed || ' times', '') AS detail
            FROM tax_delinquencies
        """)
        ]
    if k in ("owner_type", "owner_name"):
        pat = str(sel.get("pattern")).replace("'", "''")
        if k == "owner_type":
            frm = "owner_types o"
            cond = f"regexp_matches(o.owner_type, '{pat}', 'i')"
            detail, day = "'owner type: ' || o.owner_type", "NULL::DATE"
        else:
            frm = "owners o"
            cond = f"regexp_matches(upper(n.raw_name), '{pat}')"
            detail, day = "'owner of record named ' || n.raw_name", "o.observed_on"
        fits = cond  # _owners reads it for a few sources at a time, never with a second filter
        # on the source: with two, the pattern is tried on every source's names (9 s, not 1)
        only = ctx.within(None, national=False)  # these rows take their source's state
        if only is not None:
            cond += f" AND o.source_id IN {_lit(only)} AND n.source_id IN {_lit(only)}"
        return [
            Part(
                f"""
            SELECT o.source_id, o.party_id, n.raw_name, n.name_key, s.state, o.parcel_uid,
                   NULL::VARCHAR AS instrument_uid, NULL::VARCHAR AS case_uid, {day} AS on_date,
                   NULL::DOUBLE AS amount, {detail} AS detail
            FROM {frm} JOIN names n USING (source_id, party_id) JOIN sources s USING (source_id)
            WHERE {cond}
        """,  # noqa: S608
                (k, fits),
                only,
            )  # noqa: RUF100, S608
        ]
    if k == "assessment_ratio":
        gap = float(sel.params["min_gap_points"])
        mine = ""
        if ctx.state not in (None, "NY", "CT"):  # rows of another state: its owners' parcels
            mine = ("AND v.parcel_uid IN (SELECT parcel_uid FROM owners WHERE source_id IN "  # noqa: S608
                    f"{_lit(ctx.within(None, national=False) or [])})")  # fmt: skip
        return [
            _parcel_part(f"""
            WITH pv AS (
                SELECT v.source_id, v.parcel_uid, v.tax_year,
                       v.assessed_value / v.appraised_total * 100 AS own_pct,
                       split_part(v.source_id, '.', 1) AS st, upper(trim(a.city)) AS city
                FROM parcel_values v JOIN parcels p USING (source_id, parcel_uid)
                JOIN addresses a ON a.address_id = p.situs_address_id
                WHERE split_part(v.source_id, '.', 1) IN ('ny', 'ct')
                  AND v.assessed_value > 0 AND v.appraised_total > 0 {mine}
            ), r AS (
                SELECT split_part(source_id, '.', 1) AS st, upper(trim(geo_name)) AS city, year,
                       max(ratio_pct) AS ratio_pct
                FROM assessment_ratios
                WHERE ratio_kind IN ('residential_assessment_ratio', 'equalized_ratio')
                  AND property_class IN ('residential', 'all')
                GROUP BY ALL
            )
            SELECT pv.parcel_uid, pv.source_id AS base_source, NULL::DATE AS on_date,
                   NULL::DOUBLE AS amount,
                   'assessed at ' || round(pv.own_pct, 1) || '% of appraised; town ratio '
                     || r.ratio_pct || '% (' || r.year || ')' AS detail
            FROM pv JOIN r ON r.st = pv.st AND r.city = pv.city AND r.year = pv.tax_year
            WHERE pv.own_pct - r.ratio_pct >= {gap}
        """)  # noqa: S608
        ]
    raise ValueError(f"unknown selector kind {k}")


def _prepare(con: duckdb.DuckDBPyConnection, cfg: Config, as_of: date | None,
             state: str | None = None) -> Ctx:  # fmt: skip
    tables = {str(r[0]) for r in con.execute(
        "SELECT table_name FROM duckdb_tables() UNION SELECT view_name FROM duckdb_views()"
    ).fetchall()}  # fmt: skip
    cols: dict[str, set[str]] = {
        t: _columns(con, t) for t in ("m_transfer_flags", "leads") if t in tables
    }
    states = {str(a): str(b) for a, b in con.execute(
        "SELECT source_id, state FROM sources").fetchall()}  # fmt: skip
    return Ctx(cfg.exclude_roles, list(states), debt_kinds_map(), renewable_states(),
               as_of or _today(), states, state.upper() if state else None, tables,
               cols, withheld=restricted_docs.not_hidden(con, "i"))  # fmt: skip


def _today() -> date:
    return datetime.now(UTC).date()


def _restricted() -> str:
    from equity.search_index import restricted_sources

    rs = restricted_sources()
    return f" AND coalesce(source_id, '') NOT IN {_lit(rs)}" if rs else ""


SCOPE_MAX = 5_000  # more documents, cases or parties than this: read the whole tables


def _scope(con: duckdb.DuckDBPyConnection, party: tuple[str, str] | None,
           uids: list[str]) -> str:  # fmt: skip
    """A WITH clause that puts, in place of the index's big tables, only their rows a rule can
    need to tag one party (source_id, party_id) or these parcels: the documents on the parcels
    and the party's own, its cases, everyone named on them, and the parcels' owners. The rules'
    SQL then reads a few rows where it read (and hashed) every name in the country, and gives
    the same records, since _tag keeps only those of the party or the parcels. Rows are copied
    to TEMP tables by keyed lookups (search_index.by_key). Empty, so the rules read the whole
    tables, for a party on too many records (SCOPE_MAX)."""
    from equity.search_index import by_key

    def col(table: str, want: str, key: str, values: Iterable[str]) -> set[str]:
        vals = list(values)
        if not vals:
            return set()
        sql = f"SELECT DISTINCT {want} FROM main.{table} WHERE {by_key(con, table, key, vals)}"  # noqa: S608
        return {str(r[0]) for r in con.execute(sql).fetchall() if r[0] is not None}

    me = {party[1]} if party else set()
    firms = {p.removeprefix("business:") for p in me if p.startswith("business:")}
    docs = col("instrument_parcels", "instrument_uid", "parcel_uid", uids)
    docs |= col("instrument_parties", "instrument_uid", "party_id", me)
    cases = col("case_parties", "case_uid", "party_id", me)
    if len(docs) + len(cases) > SCOPE_MAX:
        return ""
    # who: named from `names`; mine: whose own absence from documents a rule asks about
    mine = me | col("owners", "party_id", "parcel_uid", uids)
    who = mine | col("instrument_parties", "party_id", "instrument_uid", docs)
    who |= col("case_parties", "party_id", "case_uid", cases)
    who |= col("owner_types", "party_id", "parcel_uid", uids)
    for t in ("m_action_gate", "m_transfer_flags"):
        if {"parcel_uid", "debtor_party_id"} <= _columns(con, t):
            who |= col(t, "debtor_party_id", "parcel_uid", uids)
    if len(who) > SCOPE_MAX:
        return ""
    keep: dict[str, list[tuple[str, set[str]]]] = {
        "names": [("party_id", who)],
        "owners": [("parcel_uid", set(uids)), ("party_id", mine)],
        "owner_types": [("parcel_uid", set(uids)), ("party_id", me)],
        "instruments": [("instrument_uid", docs)],
        "instrument_parcels": [("instrument_uid", docs)],
        "instrument_parties": [("instrument_uid", docs), ("party_id", mine)],
        "instrument_refs": [("to_uid", docs)],
        "cases": [("case_uid", cases)],
        "case_parties": [("case_uid", cases), ("party_id", mine)],
        "judgments": [("case_uid", cases)],
        "docket_entries": [("case_uid", cases)],
        "bankruptcies": [("case_uid", cases)],
        "businesses": [("sos_id", firms)],
        "business_addresses": [("sos_id", firms)],
        "parcels": [("parcel_uid", set(uids))],
        "parcel_values": [("parcel_uid", set(uids))],
        "tax_delinquencies": [("parcel_uid", set(uids))],
    }
    for table, keys in keep.items():
        rows = [f"SELECT * FROM main.{table} WHERE {by_key(con, table, *keys[0])}"]  # noqa: S608
        for key, vals in keys[1:]:  # the rows the first key did not already give
            had = f"({keys[0][0]} IN {_lit(keys[0][1])}) IS NOT TRUE"
            rows.append(f"SELECT * FROM main.{table} "  # noqa: S608
                        f"WHERE {by_key(con, table, key, vals)} AND {had}")  # fmt: skip
        con.execute(f"CREATE OR REPLACE TEMP TABLE _scope_{table} AS {' UNION ALL '.join(rows)}")
    at = {
        str(r[0])
        for r in con.execute("""
        SELECT address_id FROM _scope_names UNION SELECT situs_address_id FROM _scope_parcels
        UNION SELECT principal_address_id FROM _scope_business_addresses""").fetchall()
        if r[0]
    }
    con.execute("CREATE OR REPLACE TEMP TABLE _scope_addresses AS SELECT * FROM main.addresses "  # noqa: S608
                f"WHERE {by_key(con, 'addresses', 'address_id', at)}")  # fmt: skip
    return "WITH " + ", ".join(f"{t} AS (SELECT * FROM _scope_{t})"  # noqa: S608
                               for t in (*keep, "addresses")) + " "  # fmt: skip


# The order rows are shown in, newest first; the last three only settle rows alike in the rest.
ORDER = ("source_id", "party_id", "instrument_uid", "case_uid", "parcel_uid", "detail",
         "raw_name", "state", "amount")  # fmt: skip
Row = tuple[Any, ...]


def _run(con: duckdb.DuckDBPyConnection, sql: str, where: str, params: list[Any],
         limit: int, scope: str = "") -> list[dict[str, Any]]:  # fmt: skip
    return _with_status(con, [_shape(dict(zip(ROW_COLS, r, strict=True)))
                              for r in _rows(con, sql, where, params, limit, scope)])  # fmt: skip


def _rows(con: duckdb.DuckDBPyConnection, sql: str, where: str, params: list[Any],
          limit: int, scope: str = "") -> list[Row]:  # fmt: skip
    q = (
        f"{scope}SELECT DISTINCT {', '.join(ROW_COLS)} FROM ({sql}) q "  # noqa: S608
        f"WHERE TRUE{_restricted()}{where} ORDER BY on_date DESC NULLS LAST, "
        f"{', '.join(f'{c} NULLS LAST' for c in ORDER)} LIMIT {int(limit)}"
    )
    return con.execute(q, params).fetchall()


def _newest_first(r: Row) -> tuple[Any, ...]:
    """The sort key of ORDER BY in _rows, to merge the parts of one rule."""
    v = dict(zip(ROW_COLS, r, strict=True))
    day = v["on_date"]
    return (day is None, -day.toordinal() if day else 0,
            *((v[c] is None, "" if v[c] is None else v[c]) for c in ORDER))  # fmt: skip


PAGES = (2, 12, 120)  # records read first, per row asked for; then all of them
FIRST_OWNERS = 500_000  # owner rows of the sources read first; then eight times as many, ...
FEW = 1_000  # national records whose parties are looked up; more: one pass over the names
LITERALS = 10_000  # more keys than this: join a table of them, not a list in the SQL
# kind of Part.base: its key, the table naming its parties, and its records with their dates
_BASE = {
    "instruments": ("instrument_uid", "instrument_parties",
                    "SELECT i.source_id, i.instrument_uid AS uid, i.recorded_on AS day "
                    "FROM instruments i WHERE "),
    "cases": ("case_uid", "case_parties",
              "SELECT c.source_id, c.case_uid AS uid, coalesce(j.day, c.filed_on) AS day "
              "FROM cases c LEFT JOIN (SELECT source_id, case_uid, max(entered_on) AS day "
              "FROM judgments GROUP BY ALL) j USING (source_id, case_uid) WHERE "),
    "parcels": ("parcel_uid", "owners",
                "SELECT base_source AS source_id, parcel_uid AS uid, on_date AS day "
                "FROM _page_base WHERE "),
}  # fmt: skip


def _temp(con: duckdb.DuckDBPyConnection, name: str, sql: str) -> int:
    """Make TEMP table `name` of a SELECT; how many rows."""
    con.execute(f"CREATE OR REPLACE TEMP TABLE {name} AS {sql}")
    row = con.execute(f"SELECT count(*) FROM {name}").fetchone()  # noqa: S608
    return int(row[0]) if row else 0


def _cut(con: duckdb.DuckDBPyConnection, table: str, key: str, ids: str, more: str = "") -> str:
    """Copy to _page_<table> the rows of a big table whose key is among ids (a SELECT of one
    column): by keyed lookup when they are few, else by one pass over the table. Returns the
    table's name."""
    from equity.search_index import by_key

    n = _temp(con, "_page_keys", f"SELECT DISTINCT * FROM ({ids}) t(k) WHERE k IS NOT NULL")  # noqa: S608
    if n <= LITERALS:
        keys = [str(r[0]) for r in con.execute("SELECT k FROM _page_keys").fetchall()]
        cond = by_key(con, table, key, keys)
    else:
        cond = f"{key} IN (SELECT k FROM _page_keys)"  # noqa: S608
    _temp(con, f"_page_{table}", f"SELECT * FROM main.{table} WHERE {cond}{more}")  # noqa: S608
    return table


def _with(tables: Iterable[str]) -> str:
    return "WITH " + ", ".join(f"{t} AS (SELECT * FROM temp._page_{t})" for t in tables) + " "  # noqa: S608


def _page(con: duckdb.DuckDBPyConnection, kind: str, uids: str) -> str:
    """A WITH clause that cuts the big tables to these instruments, cases or parcels (a SELECT
    of their ids) and everyone named on them, as _scope does for one party."""
    key, parties, _dated = _BASE[kind]
    if kind == "instruments":
        cuts = [_cut(con, t, key, uids) for t in ("instruments", "instrument_parcels", parties)]
        cuts.append(_cut(con, "instrument_refs", "to_uid", uids))
    elif kind == "cases":
        cuts = [_cut(con, t, key, uids) for t in ("cases", "judgments", parties)]
    else:
        cuts = [_cut(con, parties, key, uids)]
    cuts.append(_cut(con, "names", "party_id", f"SELECT party_id FROM _page_{parties}"))  # noqa: S608
    if kind == "parcels":
        _temp(con, "_page_based", f"SELECT * FROM _page_base WHERE parcel_uid IN ({uids})")  # noqa: S608
        return _with([*cuts, "based"])
    cuts.append(_cut(con, "addresses", "address_id", "SELECT address_id FROM _page_names"))
    return _with(cuts)


def _in_state(con: duckdb.DuckDBPyConnection, kind: str, ctx: Ctx) -> None:
    """Drop from _page_all the records that can have no row in the state asked for: a parcel
    no source of the state lists, and a national source's record that names nobody with an
    address in it (such a record's state is its party's address)."""
    local = _lit(ctx.within(None, national=False) or [])
    if kind == "parcels":
        con.execute(f"""
            DELETE FROM _page_all WHERE (source_id IN {local}) IS NOT TRUE AND uid NOT IN (
                SELECT parcel_uid FROM owners WHERE source_id IN {local}
                AND parcel_uid IN (SELECT uid FROM _page_all))""")  # noqa: S608
        return
    key, parties, _dated = _BASE[kind]
    far = f"SELECT source_id, uid FROM _page_all WHERE source_id NOT IN {local}"  # noqa: S608
    st = _lit([str(ctx.state)])[1:-1]
    if ctx.state == "US" or not (n := _temp(con, "_far", far)):
        return
    if n <= FEW:  # look them up; else one pass finds everyone in the state, for every rule
        _cut(con, parties, key, "SELECT uid FROM _far")
        _cut(con, "names", "party_id", f"SELECT party_id FROM _page_{parties}")  # noqa: S608
        _cut(con, "addresses", "address_id", "SELECT address_id FROM _page_names")
        _temp(
            con,
            "_far_here",
            f"""
            SELECT p.source_id, p.{key} AS uid FROM _page_{parties} p
            JOIN _page_names n USING (source_id, party_id)
            JOIN _page_addresses a USING (address_id) WHERE a.state = {st}""",  # noqa: S608
        )
    else:
        nat = {str(r[0]) for r in con.execute("SELECT DISTINCT source_id FROM _far").fetchall()}
        if new := nat - ctx.placed:
            if not ctx.placed:
                _temp(con, "_here", "SELECT source_id, party_id FROM names WHERE false")
            _put_here(con, _lit(new), st)
            ctx.placed |= new
        _temp(
            con,
            "_far_here",
            f"""
            SELECT source_id, {key} AS uid FROM {parties} WHERE source_id IN {_lit(nat)}
            AND (source_id, party_id) IN (SELECT (source_id, party_id) FROM _here)""",  # noqa: S608
        )
    con.execute(f"""
        DELETE FROM _page_all WHERE source_id NOT IN {local}
        AND (source_id, uid) NOT IN (SELECT (source_id, uid) FROM _far_here)""")  # noqa: S608


def _put_here(con: duckdb.DuckDBPyConnection, sources: str, state: str) -> None:
    """Add the parties of these sources whose address is in the state to _here. Most national
    records print no address, so their few addresses are looked up; else one pass over both."""
    from equity.search_index import by_key

    n = _temp(con, "_at_nat", f"""
        SELECT rowid AS pos, address_id FROM names
        WHERE source_id IN {sources} AND address_id IS NOT NULL""")  # noqa: S608  # fmt: skip
    if n > LITERALS:
        con.execute(f"""
            INSERT INTO _here SELECT source_id, party_id FROM names
            WHERE source_id IN {sources} AND address_id IN (
                SELECT address_id FROM addresses WHERE state = {state})""")  # noqa: S608
        return
    ids = [str(r[0]) for r in con.execute("SELECT DISTINCT address_id FROM _at_nat").fetchall()]
    _temp(con, "_nat_addr", f"""
        SELECT address_id FROM addresses
        WHERE {by_key(con, "addresses", "address_id", ids)} AND state = {state}""")  # noqa: S608  # fmt: skip
    at = con.execute("SELECT pos FROM _at_nat SEMI JOIN _nat_addr USING (address_id)").fetchall()
    if at:
        con.execute(f"""
            INSERT INTO _here SELECT source_id, party_id FROM names
            WHERE rowid IN ({", ".join(str(r[0]) for r in at)})""")  # noqa: S608


def _newest(con: duckdb.DuckDBPyConnection, part: Part, where: str, params: list[Any],
            limit: int, ctx: Ctx, named: bool = False) -> list[Row]:  # fmt: skip
    """The first `limit` rows of a part, as _rows over the whole index gives them, reading only
    its newest records when those are enough. A row carries the date of the record it is built
    from, so once the records after a day give `limit` rows, no older one can come before them;
    undated ones come last. With named, only the records of the parties in _named are read. The
    big tables are cut to the records' own rows first, one at a time: joined whole, they fill
    the memory and then the disk."""
    if part.base is None:
        return _rows(con, part.sql, where, params, limit)
    kind, cond = part.base
    if kind in ("owner_name", "owner_type"):
        return _owners(con, part, where, params, limit, named)
    if kind in ("listed", "businesses"):
        return _listed(con, part, where, params, limit, named)
    key, parties, day = _BASE[kind]
    sql = part.sql
    if kind == "parcels":
        _temp(con, "_page_base", cond)
        cond, sql = "TRUE", _parcel_rows("SELECT * FROM based")
    if named:
        cut = _cut(con, parties, "party_id", "SELECT party_id FROM _named")
        cond += f" AND {key} IN (SELECT {key} FROM _page_{cut})"  # noqa: S608
    _temp(con, "_page_all", day + cond)
    if ctx.state is not None:
        _in_state(con, kind, ctx)
    got = con.execute("SELECT uid, day FROM _page_all ORDER BY day DESC NULLS LAST "  # noqa: S608
                      f"LIMIT {limit * PAGES[-1] + 1}").fetchall()  # fmt: skip
    at = ROW_COLS.index(key)
    tied: tuple[Any] | None = None  # the day whose records' parties are in _page_who
    for n in (limit * page for page in PAGES):
        if len(got) <= n:
            break
        floor = got[n][1]
        uids = {str(u) for u, d in got[:n] if d is not None and (floor is None or d > floor)}
        after: tuple[Any, ...] | None = ()  # the first party of that day left out
        if len(uids) < n / 2:  # a list dated one day, or not at all: its first parties
            on = f"day IS NOT DISTINCT FROM {_day(floor)}"
            who = None if tied == (floor,) else _who_first(con, kind, on, ctx, n + 1)
            if who is None:
                if tied != (floor,):
                    _who(con, kind, on, ctx)
                    tied = (floor,)
                who = con.execute(f"""SELECT * FROM _page_who
                    ORDER BY source_id, party_id NULLS LAST, uid LIMIT {n + 1}""").fetchall()  # noqa: S608
            after = _place_of(who[n]) if len(who) > n else None
            uids |= {str(u) for *w, u in who if after is None or _place_of((*w, u)) < after}
        some = f"SELECT unnest([{_lit(uids)[1:-1]}]::VARCHAR[])"
        rows = _rows(con, sql, where, params, limit, _page(con, kind, some))
        if floor is None and after is None:
            return rows  # that was all of them
        if len(rows) < limit:
            continue
        day_ = rows[-1][_ON]
        if day_ == floor:
            if after is None or _place_of((*rows[-1][:2], rows[-1][at])) < after:
                return rows
        elif day_ is not None and (floor is None or day_ > floor):
            return rows
    if not got:
        return []
    return _rows(con, sql, where, params, limit, _page(con, kind, "SELECT uid FROM _page_all"))


_ON = ROW_COLS.index("on_date")


def _owners(con: duckdb.DuckDBPyConnection, part: Part, where: str, params: list[Any],
            limit: int, named: bool) -> list[Row]:  # fmt: skip
    """The first `limit` owners of a name or a type. Rows sort by day, then source, then party,
    so whole sources are read in that order (a few, then more) until they give enough rows, and
    of each only the first parties, whose names are looked up last."""
    from equity.search_index import by_key

    kind, cond = part.base or ("", "")
    table, day = ("owners", "observed_on") if kind == "owner_name" else (
        "owner_types", "NULL::DATE")  # fmt: skip
    only = "" if part.on is None else f" WHERE source_id IN {_lit(part.on)}"
    groups = con.execute(
        f"SELECT {day} AS day, source_id, count(*) FROM {table}{only} GROUP BY ALL "  # noqa: S608
        "ORDER BY day DESC NULLS LAST, source_id").fetchall()  # fmt: skip
    out: list[Row] = []
    at, size = 0, FIRST_OWNERS
    mine = " AND party_id IN (SELECT party_id FROM _named)" if named else ""
    while at < len(groups) and len(out) < limit:
        batch: list[tuple[Any, ...]] = []
        rows = 0
        while at < len(groups) and (not batch or rows < size or named):
            batch.append(groups[at])
            rows += int(groups[at][2])
            at += 1
        size *= 8
        some = _lit({str(src) for _d, src, _n in batch})
        # through sources, so that the pattern is tried on these sources' rows, not on all
        these = f"source_id IN (SELECT source_id FROM sources WHERE source_id IN {some})"  # noqa: S608
        pairs = ", ".join(f"({_day(d)}, {_lit([str(src)])[1:-1]})" for d, src, _n in batch)
        if kind == "owner_name":
            fits = f"SELECT source_id, party_id FROM names n WHERE n.{these} AND {cond}{mine}"  # noqa: S608
            if not (n := _temp(con, "_page_fits", fits)):
                continue
            of = "(source_id, party_id) IN (SELECT (source_id, party_id) FROM _page_fits)"
            if n <= LITERALS:
                found = con.execute("SELECT DISTINCT party_id FROM _page_fits").fetchall()
                of += f" AND o.{by_key(con, table, 'party_id', (str(x[0]) for x in found))}"
        else:
            of = f"{cond}{mine}"
        _temp(
            con,
            "_page_all",
            f"""
            SELECT o.* FROM {table} o JOIN (VALUES {pairs}) g(day, src)
              ON g.src = o.source_id AND g.day IS NOT DISTINCT FROM {day}
            WHERE o.{these} AND {of}""",  # noqa: S608
        )
        out += _first_owners(con, part, table, day, where, params, limit - len(out))
    return out


def _first_owners(con: duckdb.DuckDBPyConnection, part: Part, table: str, day: str, where: str,
                  params: list[Any], limit: int) -> list[Row]:  # fmt: skip
    """The first `limit` rows of the owners in _page_all: of the first parties, then of more."""
    order = f"{day} DESC NULLS LAST, source_id, party_id NULLS LAST"
    for n in (*(limit * page for page in PAGES), None):
        cap = "" if n is None else f" LIMIT {n + 1}"
        got = _temp(con, f"_page_{table}", f"SELECT * FROM _page_all ORDER BY {order}{cap}")  # noqa: S608
        cut = n is not None and got > n
        if cut:  # the last party read may have more rows: leave it out
            con.execute(f"""
                DELETE FROM _page_{table} WHERE ({day} IS NOT DISTINCT FROM (SELECT {day} FROM
                    _page_{table} ORDER BY {order} LIMIT 1 OFFSET {n})) AND (source_id, party_id) IN
                    (SELECT (source_id, party_id) FROM _page_{table} ORDER BY {order}
                     LIMIT 1 OFFSET {n})""")  # noqa: S608
        _cut(con, "names", "party_id", f"SELECT party_id FROM _page_{table}")  # noqa: S608
        rows = _rows(con, part.sql, where, params, limit, _with([table, "names"]))
        if len(rows) >= limit or not cut:
            return rows
    return []


def _who_first(con: duckdb.DuckDBPyConnection, kind: str, on: str, ctx: Ctx,
               n: int) -> list[tuple[Any, ...]] | None:  # fmt: skip
    """The first n rows of _page_who (source, party, record), without making it, when the first
    source has that many among its first parties: a record that names nobody comes after all of
    its source's parties, and any other source after both. None: it has not that many."""
    if kind == "parcels":  # a row's source is its owner's, which only _who can tell
        return None
    key, parties, _dated = _BASE[kind]
    of = con.execute(f"SELECT min(source_id) FROM _page_all WHERE {on}").fetchone()  # noqa: S608
    if of is None or of[0] is None:
        return None
    src = _lit([str(of[0])])[1:-1]
    mine = f"source_id = {src} AND role NOT IN {_lit(ctx.exclude_roles)}"
    for window in (10 * n, 100 * n):  # its first parties, then those of them on these records
        last = con.execute(f"""
            SELECT count(*), max(party_id) FROM (SELECT party_id FROM {parties}
                WHERE {mine} ORDER BY party_id LIMIT {window})""").fetchone()  # noqa: S608
        if last is None or last[1] is None:
            return None
        rows = con.execute(f"""
            SELECT DISTINCT source_id, party_id, {key} FROM {parties}
            WHERE {mine} AND party_id <= {_lit([str(last[1])])[1:-1]} AND {key} IN (
                SELECT uid FROM _page_all WHERE {on} AND source_id = {src})
            ORDER BY party_id, {key} LIMIT {2 * n}""").fetchall()  # noqa: S608
        if rows:
            ids = _lit({str(x[1]) for x in rows})[1:-1]
            _cut(con, "names", "party_id", f"SELECT unnest([{ids}])")
            public = {(s, p) for s, p in con.execute(
                "SELECT source_id, party_id FROM _page_names WHERE name_flag = 'government'"
            ).fetchall()}  # fmt: skip
            rows = [x for x in rows if (x[0], x[1]) not in public]
        if len(rows) >= n:
            return rows[:n]
        if last[0] < window:
            break
    return None


def _who(con: duckdb.DuckDBPyConnection, kind: str, on: str, ctx: Ctx) -> None:
    """Put in _page_who every (source, party, record) of the records of one day in _page_all.
    A record that names nobody has a row too, after its source's parties: so has one that names
    only creditors or governments, which the rules leave out (_party_rows)."""
    key, parties, _dated = _BASE[kind]
    role = "" if kind == "parcels" else ", role"
    _temp(con, "_page_on", f"SELECT source_id, party_id, {key} AS uid{role} FROM {parties} "  # noqa: S608
                           f"WHERE {key} IN (SELECT uid FROM _page_all WHERE {on})")  # fmt: skip
    same = ""
    if kind != "parcels":
        same = " AND p.source_id = a.source_id"
        con.execute(f"DELETE FROM _page_on WHERE role IN {_lit(ctx.exclude_roles)}")  # noqa: S608
        con.execute(f"""
            DELETE FROM _page_on WHERE (source_id, party_id) IN (
                SELECT (source_id, party_id) FROM names WHERE name_flag = 'government'
                AND source_id IN (SELECT DISTINCT source_id FROM _page_all WHERE {on}))""")  # noqa: S608
    _temp(
        con,
        "_page_who",
        f"""
        SELECT coalesce(p.source_id, a.source_id) AS source_id, p.party_id, a.uid
        FROM _page_all a LEFT JOIN _page_on p ON p.uid = a.uid{same} WHERE a.{on}""",  # noqa: S608
    )  # noqa: RUF100, S608


def _place_of(who: Sequence[Any]) -> tuple[Any, ...]:
    """Where a source_id, party_id and record id stand in ORDER: no source or party comes last (a
    mortgage on a parcel no owner is held for has neither). (Of the three kinds of id only the
    record's own kind differs between its rows.)"""
    return (who[0] is None, who[0] or "", who[1] is None, who[1] or "", who[2])


def _day(day: date | None) -> str:
    return "NULL" if day is None else f"DATE '{day.isoformat()}'"


def _listed(con: duckdb.DuckDBPyConnection, part: Part, where: str, params: list[Any],
            limit: int, named: bool) -> list[Row]:  # fmt: skip
    """The rows of the people a list names outside any document or case, or of a list's
    registered businesses: those first, then what the index holds on just them."""
    from equity.search_index import unlinked_sources

    kind, own = part.base or ("", "")
    if kind == "businesses":
        some = con.execute(f"SELECT 1 FROM businesses WHERE source_id IN {own} LIMIT 1")  # noqa: S608
        return _rows(con, part.sql, where, params, limit) if some.fetchone() else []
    only = " AND n.party_id IN (SELECT party_id FROM _named)" if named else ""
    if (unlinked := unlinked_sources(con)) is not None:
        mine = con.execute(f"SELECT source_id FROM sources WHERE source_id IN {own}").fetchall()  # noqa: S608
        if not (some_of := unlinked & {str(r[0]) for r in mine}):
            return []
        own = _lit(some_of)
    if not _temp(con, "_page_names", f"SELECT * FROM names n WHERE {_unlinked(own)}{only}"):  # noqa: S608
        return []
    who = "SELECT party_id FROM _page_names"
    cuts = [_cut(con, "owners", "party_id", who, f" AND source_id IN {own}"),
            _cut(con, "addresses", "address_id", "SELECT address_id FROM _page_names")]  # fmt: skip
    for t in ("instrument_parties", "case_parties"):  # they are on none
        _temp(con, f"_page_{t}", f"SELECT * FROM main.{t} WHERE false")  # noqa: S608
        cuts.append(t)
    return _rows(con, part.sql, where, params, limit, _with(["names", *cuts]))


def _unlinked(own: str) -> str:
    """names n of these sources, no government, on none of their documents and cases."""
    return f"""n.source_id IN {own} AND n.name_flag IS DISTINCT FROM 'government'
              AND NOT EXISTS (SELECT 1 FROM instrument_parties ip
                              WHERE ip.source_id = n.source_id AND ip.party_id = n.party_id
                                AND ip.source_id IN {own})
              AND NOT EXISTS (SELECT 1 FROM case_parties cp
                              WHERE cp.source_id = n.source_id AND cp.party_id = n.party_id
                                AND cp.source_id IN {own})"""  # noqa: S608


def _shape(r: dict[str, Any]) -> dict[str, Any]:
    return {
        "ref": f"{r['source_id']}:{r['party_id']}" if r["party_id"] and r["source_id"] else None,
        "name": r["raw_name"], "state": r["state"], "source_id": r["source_id"],
        "parcel_uid": r["parcel_uid"], "instrument_uid": r["instrument_uid"],
        "case_uid": r["case_uid"], "date": r["on_date"], "amount": r["amount"],
        "debt_status": None, "detail": r["detail"],
    }  # fmt: skip


_FACTS = ("amount", "debt_status", "satisfied_on", "vacated_on", "partial_satisfied_on",
          "amount_basis")  # fmt: skip


def _with_status(con: duckdb.DuckDBPyConnection, rows: list[dict[str, Any]]
                 ) -> list[dict[str, Any]]:  # fmt: skip
    """Rows of a court case that has a judgment, with what the judgment list
    (equity.court_judgments) says of that party: the amount they owe and whether it is open,
    paid or vacated. A row it does not list (a one-word name, a case that names nobody) keeps
    the case's total, and says that is what it is."""
    due = [r for r in rows if r["case_uid"]]
    if not due:
        return rows
    known: dict[tuple[str, str], tuple[Any, ...]] = {}
    if {"judgment_ref", "debtor_ref", *_FACTS} <= _columns(con, "court_judgments"):
        cases = _lit(f"{r['source_id']}:{r['case_uid']}" for r in due)
        cols = ", ".join(f"any_value({c})" for c in _FACTS)
        sql = f"""SELECT judgment_ref, debtor_ref, {cols} FROM court_judgments
                  WHERE judgment_ref IN {cases} GROUP BY judgment_ref, debtor_ref"""  # noqa: S608
        known = {(str(j), str(d)): tuple(f) for j, d, *f in con.execute(sql).fetchall()}
    for r in due:
        facts = known.get((f"{r['source_id']}:{r['case_uid']}", str(r["ref"])))
        says = []
        if facts is None:
            if r["amount"] is not None:
                says.append("the amount is the whole case's, and paid or not is not known")
        else:
            r["amount"], r["debt_status"], paid, vacated, partly, basis = facts
            status = r["debt_status"]
            if status and status != "open":
                day = {"paid": paid, "vacated": vacated}.get(str(status))
                says.append(f"{status} {day}" if day else str(status))
            elif partly:
                says.append(f"partly paid, or paid for one debtor, {partly}")
            if r["amount"] is not None and basis not in (None, "judgment"):
                says.append(f"amount from {str(basis).replace('_', ' ')}")
        r["detail"] = "; ".join(x for x in (r["detail"], *says) if x) or None
    return rows


def _skip_reason(sel: Selector, cfg: Config) -> str | None:
    unset = sel.unset()
    if unset:
        return (f"parameter not set: {', '.join(unset)} (TODO(Brandon) in "
                f"config/{cfg.path.name})")  # fmt: skip
    return None


def list_categories(cfg: Config | None = None) -> list[dict[str, Any]]:
    cfg = cfg or load()
    return [{"id": c.id, "label": c.label, "definition": c.definition,
             "rules": [s.rule for s in c.selectors], "status": cfg.status}
            for c in cfg.categories]  # fmt: skip


def category_rows(
    con: duckdb.DuckDBPyConnection,
    category: str,
    state: str | None = None,
    name: str | None = None,
    limit: int = 25,
    cfg: Config | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Records in one category, up to `limit` per rule, each with the rule that put it there.
    `cut` names the rules that have more records than the rows shown.
    Filters: state (two letters), name (same name_key as the matcher builds it)."""
    cfg = cfg or load()
    cat = cfg.category(category)
    ctx = _prepare(con, cfg, as_of, state)
    where, params = "", []
    if state:
        where += " AND state = ?"
        params.append(state.upper())
    if name:
        where += " AND name_key = name_key(?)"
        params.append(name)
    if name:
        _temp(con, "_named", "SELECT DISTINCT party_id FROM names "  # noqa: S608
              f"WHERE name_key = name_key({_lit([name])[1:-1]})")  # fmt: skip
    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    cut: list[str] = []
    for sel in cat.selectors:
        reason = _skip_reason(sel, cfg)
        parts = None if reason else build_parts(sel, ctx)
        if parts is None:
            skipped.append({"rule": sel.rule, "reason": reason or _absent(sel)})
            continue
        # the first rows of the whole are among the first rows of its parts; one more tells
        # whether the list goes on
        got = {r for p in parts for r in _newest(con, p, where, params, limit + 1, ctx, bool(name))}
        if len(got) > limit:
            cut.append(sel.rule)
        rows += [{"rule": sel.rule, **_shape(dict(zip(ROW_COLS, r, strict=True)))}
                 for r in sorted(got, key=_newest_first)[:limit]]  # fmt: skip
    return {"category": cat.id, "label": cat.label, "definition": cat.definition,
            "status": cfg.status, "note": cat.note, "rows": _with_status(con, rows), "cut": cut,
            "limit": limit, "skipped": skipped}  # fmt: skip


def _absent(sel: Selector) -> str:
    if sel.kind == "source_records":
        return "no indexed source matches its sources or debt kinds"
    return "the index lacks the table this rule reads (built by the matcher or compact)"


def _tag(
    con: duckdb.DuckDBPyConnection, where: str, params: list[Any], cfg: Config | None,
    as_of: date | None, scope: str = "",
) -> list[dict[str, Any]]:  # fmt: skip
    cfg = cfg or load()
    ctx = _prepare(con, cfg, as_of)
    never: set[str] = set()
    if scope:  # most rules can match nothing on one party or parcel: they are not asked
        ctx.sources = [s for (s,) in con.execute(" UNION ".join(
            f"SELECT source_id FROM _scope_{t}" for t in  # noqa: S608
            ("instruments", "cases", "names", "businesses"))).fetchall() if s]  # fmt: skip
        never = _never(con)
    out = []
    for cat in cfg.categories:
        rules = []
        for sel in cat.selectors:
            if sel.kind in never or _skip_reason(sel, cfg):
                continue
            sql = build_sql(sel, ctx)
            if sql is None:
                continue
            recs = _run(con, sql, where, params, PER_ENTITY, scope)
            if recs:
                rules.append({"rule": sel.rule, "kind": sel.kind, "records": recs})
        if rules:
            out.append({"category": cat.id, "label": cat.label, "rules": rules})
    return out


def _never(con: duckdb.DuckDBPyConnection) -> set[str]:
    """The kinds of rule that start from a table with no row in the scope (_scope)."""
    starts = {"doc_type": "instruments", "judgment": "judgments", "docket_text": "docket_entries",
              "bankruptcy": "bankruptcies", "land_use": "parcels", "owner_type": "owner_types",
              "tax_delinquency_listed": "tax_delinquencies", "owner_name": "owners",
              "assessment_ratio": "parcel_values"}  # fmt: skip
    q = " UNION ALL ".join(
        f"SELECT '{k}' WHERE NOT EXISTS (SELECT 1 FROM _scope_{t})"  # noqa: S608
        for k, t in starts.items()
    )
    return {str(x) for (x,) in con.execute(q).fetchall()}


def entity_categories(
    con: duckdb.DuckDBPyConnection, ref: str, cfg: Config | None = None,
    as_of: date | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """The categories a record's own records fall in (its documents, cases, list entries,
    matcher rows) and those of the parcels it owns, each with the rule and up to PER_ENTITY
    records."""
    source_id, _, party_id = ref.partition(":")
    owned = [str(r[0]) for r in con.execute(
        "SELECT DISTINCT parcel_uid FROM owners WHERE source_id = ? AND party_id = ?",
        [source_id, party_id]).fetchall()]  # fmt: skip
    where = " AND ((party_id = ? AND (source_id = ? OR source_id IS NULL))"
    params: list[Any] = [party_id, source_id]
    if owned:
        where += f" OR parcel_uid IN {_lit(owned)}"
    return _tag(con, where + ")", params, cfg, as_of, _scope(con, (source_id, party_id), owned))


def parcel_categories(
    con: duckdb.DuckDBPyConnection, parcel_uids: Iterable[str], cfg: Config | None = None,
    as_of: date | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """The categories the records on these parcels fall in."""
    uids = sorted({u for u in parcel_uids if u})
    if not uids:
        return []
    return _tag(con, f" AND parcel_uid IN {_lit(uids)}", [], cfg, as_of, _scope(con, None, uids))


def print_rows(out: Mapping[str, Any]) -> None:
    """category_rows as text: one line per record with its rule and refs."""
    print(f"{out['category']}: {out['label']} ({out['status']})")
    for r in out["rows"]:
        refs = " ".join(f"{k}={r[k]}" for k in ("ref", "parcel_uid", "instrument_uid", "case_uid")
                        if r.get(k))  # fmt: skip
        amount = f" ${r['amount']:,.0f}" if r.get("amount") is not None else ""
        print(f"  [{r['rule']}] {r.get('name') or '-'} {r.get('state') or ''} "
              f"{r.get('date') or ''}{amount}  {r.get('detail') or ''}  {refs}")  # fmt: skip
    for rule in out.get("cut") or []:
        print(f"  [{rule}] cut: the first {out['limit']} are shown, newest first; there are more")
    for k in out["skipped"]:
        print(f"  [{k['rule']}] skipped: {k['reason']}")
    if out.get("note"):
        print(f"  note: {' '.join(str(out['note']).split())}")


# -- coverage page (no index needed) -------------------------------------------------------------


def _config_doc_types(config_dir: Path, ids: list[str]) -> dict[str, set[str]]:
    """doc type -> registered source ids whose config maps a record to it (a `doc_type: X`
    value or an `...: X` map entry), read from the YAML text of every source config."""
    out: dict[str, set[str]] = {}
    for p in sorted(config_dir.rglob("*.yaml")):
        rel = p.relative_to(config_dir).parts
        if rel[0] == "private" or p.name in ("doc_types.yaml", CONFIG.name):
            continue
        text = "\n".join(line.split("#", 1)[0] for line in p.read_text().splitlines())
        if "doc_type" not in text:
            continue
        named = set(re.findall(r"^source_id:\s*([a-z0-9_.]+)", text, re.M))
        mine = {s for s in ids if s in named} if named else {
            s for s in ids if s == p.stem or s.startswith(p.stem + ".")}  # fmt: skip
        if not mine:
            continue
        for t in DOC_TYPES:
            if re.search(rf":\s*{t}(?![A-Z_])", text):
                out.setdefault(t, set()).update(mine)
    return out


@dataclass(frozen=True)
class SelectorCoverage:
    rule: str
    kind: str
    sources: tuple[str, ...]
    states: tuple[str, ...]
    status: str  # "ok", "parameter not set: ...", "no source yet"
    every_roll: bool = False  # also reads every parcel roll (a pattern over all of them)


@dataclass(frozen=True)
class CategoryCoverage:
    id: str
    label: str
    definition: str
    selectors: tuple[SelectorCoverage, ...]
    note: str | None

    @property
    def sources(self) -> tuple[str, ...]:
        return tuple(sorted({s for x in self.selectors for s in x.sources}))

    @property
    def states(self) -> tuple[str, ...]:
        return tuple(sorted({s for x in self.selectors for s in x.states}))


def state_of(source_id: str) -> str:
    from equity.gaps import _state_of

    return _state_of(source_id)


@dataclass
class Registry:
    """What coverage reads: registered source ids, debt kinds, match runs, the deed and
    mortgage sources runs read, death-list sources, renewable states, doc types by config."""

    ids: list[str]
    kinds: Mapping[str, str]
    runs: list[str] = field(default_factory=list)
    run_deeds: list[str] = field(default_factory=list)
    run_mortgages: list[str] = field(default_factory=list)
    death_lists: list[str] = field(default_factory=list)
    renewable: frozenset[str] = frozenset()
    doc_types: Mapping[str, set[str]] = field(default_factory=dict)


def coverage(cfg: Config, reg: Registry) -> list[CategoryCoverage]:
    out = []
    for c in cfg.categories:
        sels = []
        for s in c.selectors:
            states: set[str] = set()
            srcs: set[str] = set()
            if s.kind == "source_records":
                ctx = Ctx((), reg.ids, reg.kinds, reg.renewable, _today())
                srcs |= set(selector_ids(s, ctx))
            if s.kind == "doc_type":
                for t in s.get("doc_types") or []:
                    srcs |= reg.doc_types.get(str(t), set())
            for t in s.get("feeds_doc_types") or []:
                srcs |= reg.doc_types.get(str(t), set())
            every_roll = False
            for f in s.get("feeds") or []:
                f = str(f)
                if f == "@parcel_rolls":
                    every_roll = True
                elif f == "@runs":
                    states |= {r.split("-", 1)[0] for r in reg.runs}
                elif f == "@run_deeds":
                    srcs |= set(reg.run_deeds)
                elif f == "@run_mortgages":
                    srcs |= set(reg.run_mortgages)
                elif f == "@death_lists":
                    srcs |= set(reg.death_lists)
                else:
                    srcs |= {i for i in reg.ids if fnmatchcase(i, f)}
            states |= {state_of(x) for x in srcs}
            if s.kind == "gate_block" and s.get("sol_renewable") is True:
                states &= set(reg.renewable)
            unset = s.unset()
            if unset:
                status = f"parameter not set: {', '.join(unset)}"
            elif not srcs and not states and not every_roll:
                status = "no source yet"
            else:
                status = "ok"
            sels.append(SelectorCoverage(s.rule, s.kind, tuple(sorted(srcs)),
                                         tuple(sorted(states)), status, every_roll))  # fmt: skip
        out.append(CategoryCoverage(c.id, c.label, c.definition, tuple(sels), c.note))
    return out


def _cell(values: tuple[str, ...], cap: int = 12) -> str:
    if not values:
        return "—"
    shown = ", ".join(f"`{v}`" for v in values[:cap])
    return shown + (f" and {len(values) - cap} more" if len(values) > cap else "")


def render(rows: list[CategoryCoverage], status: str = "draft") -> str:
    def fed(c: CategoryCoverage) -> str:
        if any(x.status == "ok" for x in c.selectors):
            return "yes"
        if any(x.status.startswith("parameter") for x in c.selectors):
            return "parameter not set"
        return "no source yet"

    lines = [
        "# Opportunity categories: coverage",
        "",
        "Generated by `uv run python -m equity.opportunities --coverage` from "
        "`config/opportunity_categories.yaml`, the adapter registry and the source configs "
        "(rebuilt after each merge). Do not edit by hand. Search a category with "
        "`uv run python -m equity.search --category <id> [--state XX] [--name ...]`; "
        "`--show` and `--parcel` list each record's categories with the rule. "
        f"Config status: **{status}**.",
        "",
        "Sources are the registered sources that feed a rule; states are their two-letter "
        "prefixes (`US`: a national source, searchable by the party's address state). A rule "
        "that matches a pattern over every parcel or owner roll is counted apart (`every "
        "roll`): it finds a record only where the roll prints what the pattern reads. A "
        "selector reads the search index, so a source gives rows only once it is indexed.",
        "",
        "| # | Category | Fed | Sources | States | Rules | Rules over every roll |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, c in enumerate(rows, 1):
        rolls = sum(1 for x in c.selectors if x.every_roll)
        lines.append(f"| {i} | `{c.id}` {c.label} | {fed(c)} | {len(c.sources)} | "
                     f"{len(c.states)} | {len(c.selectors)} | {rolls or '—'} |")  # fmt: skip
    gaps = [c for c in rows if fed(c) != "yes"]
    lines += ["", "## Gaps", ""]
    for c in gaps:
        lines.append(f"- `{c.id}` ({fed(c)}): {' '.join((c.note or '').split())}")
    for c in rows:
        for x in c.selectors:
            if fed(c) == "yes" and x.status != "ok":
                lines.append(f"- `{c.id}.{x.rule}` ({x.status})")
    lines += [""]
    for i, c in enumerate(rows, 1):
        lines += [f"## {i}. {c.label} (`{c.id}`)", "", c.definition, ""]
        lines += ["| Rule | Kind | Status | Sources | States |", "|---|---|---|---|---|"]
        for x in c.selectors:
            srcs = _cell(x.sources) if x.sources or not x.every_roll else ""
            if x.every_roll:
                srcs = (srcs + ", " if srcs else "") + "every parcel and owner roll"
            lines.append(f"| `{x.rule}` | {x.kind} | {x.status} | {srcs} | "
                         f"{', '.join(x.states) or '—'} |")  # fmt: skip
        if c.note:
            lines += ["", " ".join(c.note.split())]
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def registry() -> Registry:  # pragma: no cover - reads the live registry
    from equity.adapters.registry import REGISTRY
    from equity.matching.deaths import COVERAGE
    from equity.matching.resolve import STATES as RUNS
    from equity.matching.resolve import debt_kinds

    ids = sorted(c.source_id for c in REGISTRY)
    return Registry(
        ids=ids,
        kinds=debt_kinds(),
        runs=sorted(RUNS),
        run_deeds=sorted({s for spec in RUNS.values() for s in spec.get("deeds") or []}),
        run_mortgages=sorted({s for spec in RUNS.values() for s in spec.get("mortgages") or []}),
        death_lists=sorted({s for v in COVERAGE.values() for s in v}),
        renewable=renewable_states(),
        doc_types=_config_doc_types(CONFIG_DIR, ids),
    )


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.opportunities")
    ap.add_argument("--coverage", action="store_true", help="print docs/categories.md")
    ap.add_argument("--check", action="store_true", help="validate the config")
    args = ap.parse_args(argv)
    cfg = load()
    errs = validate(cfg)
    if errs:
        print("\n".join(errs), file=sys.stderr)
        return 1
    if args.coverage:
        sys.stdout.write(render(coverage(cfg, registry()), cfg.status))
    elif args.check:
        print(f"{len(cfg.categories)} categories, "
              f"{sum(len(c.selectors) for c in cfg.categories)} rules: ok")  # fmt: skip
    else:
        ap.error("give --coverage or --check")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
