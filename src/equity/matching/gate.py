"""Action-eligibility gate: may anything be done about one debt and one parcel? Exact rules.

A match says a debt's debtor owns a parcel. Acting on it (buying the judgment, contacting
anyone, filing anything) needs more than a match. This gate lists every reason not to act yet
on one (debtor, debt, parcel) row. A row with no block is eligible; nothing here acts, and an
eligible row is still only a candidate for the owner. Every check whose input or rule is
missing blocks: an unknown is never read as a pass. The checks, in order:

  not_auto                the match is review-only (decision 'review')
  one_identifier          fewer than config min_identifiers independent identifiers tie the
                          debtor to the parcel, across every rule that linked them
                          (IDENTIFIERS: an exact name, an address, the parcel number on the
                          lien; a ZIP or county is an area, not an identifier, and a fuzzy
                          name does not count as the name). A tax lien that only names its
                          parcel has one identifier and stays blocked.
  never_verified          no retrieval time for the debt record (these three only while
                          action_gate.yaml freshness.check is true)
  freshness_rule_missing  config freshness.max_age_days is null (an owner decision)
  stale                   the debt record was last retrieved more than max_age_days before as_of
  bankruptcy_not_checked  the run has no bankruptcy screen (no feed for the state)
  bankruptcy_open         a bankruptcy flag on the debtor with status 'open' (automatic stay)
  bankruptcy_discharged   a flag with status 'discharged' (the debt may be wiped out)
  bankruptcy_closed       a flag with status 'closed': the case ended and the data does not
                          say how (CourtListener dockets carry a termination date only), so
                          it may have ended in a discharge
  expiry_rule_missing     no confirmed time limit for this kind of debt in this state
                          (config/sol.yaml judgment_enforceable_years for court and recorded
                          judgments; other kinds: equity.rules.expiry covers mechanics and
                          state and federal tax liens, but the debt kinds do not yet say
                          which tax lien a list holds, so they stay here)
  debt_date_unknown       a limit exists but the debt has no entry or recording date
  expired                 entry or recording date + the limit is before as_of, and no renewal
                          or revival was seen; or one was seen and its date + the state's
                          confirmed renewal_years (config/sol.yaml, renewable: true) is also
                          before as_of
  renewal_seen            the limit has passed but a renewal or revival was seen, and the
                          state has no confirmed renewal length, or the renewal has no date:
                          whether it is still alive cannot be told (no length is assumed)
  released                a terminator was seen: the docket says satisfied or vacated
                          (judgment_event, a court judgment_lien_filing) or a recorded release
                          (an instrument_ref 'releases', a recorded document whose index cites
                          it, config/claim_citations.yaml, a land-records judgment_lien_filing,
                          or a doc type marked satisfied); release_basis records which
                          (equity.matching.claim_events reads them all)
  release_unknown         no terminator seen, and the source is not known to publish them,
                          so "not released" cannot be told from "release not loaded".
                          Covered: lists of current amounts owed (CURRENT_KINDS: a paid
                          delinquency drops off the list) and TERMINATOR_SOURCES (recorder
                          indexes that carry every satisfaction)
  assigned                the claim was assigned to a new holder (judgment_event 'assigned',
                          an assignment judgment_lien_filing, an instrument_ref 'assigns' or a
                          recorded assignment citing it): it was already sold, and whoever
                          holds it now is not the creditor of record; assigned_basis records
                          docket or recorded
  equity_unknown          the debtor's equity was not estimated (mortgages not checked)
  homestead_unknown       the parcel's roll carries no homestead flag
  homestead_blocks_lien   the state's confirmed rule: a judgment lien does not attach to a
                          homestead, or the homestead exemption has no dollar cap
  exemption_unconfirmed   a homestead parcel in a state whose exemption is not confirmed
  no_equity               equity after the confirmed homestead exemption is zero or less
  death_not_checked       no death list covers the run (equity.matching.deaths.COVERAGE)
  deceased_flag           the debtor's name is on a death list (death_flags.parquet)
  suppression_not_checked no protected-person list was applied
  protected_person        the debtor is on a suppression list (protected person, do not
                          contact, deletion request: equity.suppression)
  use_restricted          a source behind the row (the debt's, or an owner roll naming the
                          parcel) carries a use tag that bars acting on it
                          (equity.suppression.ACTION_TAGS: not for collection, research only,
                          no mailing or commercial name lists, voter or motor vehicle data)
  licensing_unknown       config licensing for the state is null (an owner decision)
  licensing_required      licensing says a licence is required and not held

Inputs are fixed files: config/action_gate.yaml (owner decisions, null until filled),
config/sol.yaml (judgment limits and homestead_blocks_lien, confirmed values only) and
config/exemptions_proposed.yaml (only states marked verified: true). The proposal files'
unverified values are never used.

    uv run python -m equity.matching.gate --state NY [--as-of 2026-12-01]

Output action_gate.parquet in the state's derived folder (git-ignored: it names people), and
counts by block in summary.json under "action_gate" (no names).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.suppression import ACTION_TAGS, Suppression, listed_keys, name_keys, tags_for

GATE_CONFIG = CONFIG_DIR / "action_gate.yaml"

# Identifiers each match rule uses (resolve.RULES). Counted: name (the exact name key or
# org name), address (street line with ZIP, town or city, or a known former address), parcel
# (the parcel number on the lien). Not counted: area (ZIP, county), fuzzy_name.
IDENTIFIERS: dict[str, tuple[str, ...]] = {
    "lien_names_parcel": ("parcel",),
    "person_name_address": ("name", "address"),
    "org_name_address": ("name", "address"),
    "person_name_address_unit": ("name", "address"),
    "org_name_address_unit": ("name", "address"),
    "org_name_zip": ("name", "area"),
    "person_name_zip": ("name", "area"),
    "person_name_street_town": ("name", "address"),
    "org_name_street_town": ("name", "address"),
    "org_name_county": ("name", "area"),
    "person_name_initial_address": ("fuzzy_name", "address"),
    "person_nickname_address": ("fuzzy_name", "address"),
    "person_name_typo_address": ("fuzzy_name", "address"),
    "person_middle_name_address": ("fuzzy_name", "address"),
    "person_name_spacing_address": ("fuzzy_name", "address"),
    "person_at_owner_occupied_property": ("address",),
    "person_at_property": ("address",),
    "person_at_org_owner_mailing": ("address",),
    "org_name_loose_address": ("fuzzy_name", "address"),
    "org_name_loose_zip": ("fuzzy_name", "area"),
    "person_name_street_city": ("name", "address"),
    "org_name_street_city": ("name", "address"),
    "person_name_former_address": ("name", "address"),
    "person_loose_name_address": ("fuzzy_name", "address"),
    "person_name_change_address": ("fuzzy_name", "address"),
    "person_owned_at_lien_address": ("name", "address"),
    "person_owned_at_lien_zip": ("name", "area"),
}
COUNTED = frozenset({"name", "address", "parcel"})
# Corroborating evidence kinds on a match (resolve.EVIDENCE_KIND): what each adds.
CORROBORATION: dict[str, tuple[str, ...]] = {
    "place": (),
    "former_address": ("address",),
    "company_mailing": ("address",),
}
# Debt kinds whose time limit is the state's judgment limit (config/sol.yaml).
JUDGMENT_KINDS = frozenset({"court_judgment", "recorded_judgment_or_lien"})
LICENSING = frozenset({"not_required", "licensed", "required_unlicensed"})
# Debt lists of amounts owed now: a paid debt drops off, so being listed means open.
CURRENT_KINDS = frozenset({"tax_delinquency"})
# Debt sources that carry every satisfaction or release of their own records.
TERMINATOR_SOURCES = frozenset({"ny.nyc.acris.real", "ny.nyc.acris.personal"})
BLOCKS = (
    "not_auto", "one_identifier", "never_verified", "freshness_rule_missing", "stale",
    "bankruptcy_not_checked", "bankruptcy_open", "bankruptcy_discharged", "bankruptcy_closed",
    "expiry_rule_missing", "debt_date_unknown", "expired", "renewal_seen", "released",
    "release_unknown", "assigned", "equity_unknown",
    "homestead_unknown", "homestead_blocks_lien", "exemption_unconfirmed", "no_equity",
    "death_not_checked", "deceased_flag", "suppression_not_checked", "protected_person",
    "use_restricted", "licensing_unknown", "licensing_required",
)  # fmt: skip


@dataclass(frozen=True)
class Rules:
    """Confirmed inputs for one state. None means not decided or not confirmed."""

    min_identifiers: int
    max_age_days: int | None
    licensing: str | None
    judgment_years: int | None
    homestead_blocks_lien: bool | None
    exemption_kind: str | None  # capped / unlimited / none, from a verified entry only
    exemption_cap_usd: float | None
    freshness_check: bool = True  # action_gate.yaml freshness.check
    renewal_years: int | None = None  # sol.yaml, confirmed and renewable: true only


@dataclass(frozen=True)
class Candidate:
    """One (debtor, debt, parcel) row and what is known about it: every match rule that
    linked the three (rule_ids), and 'auto' if any of those matches is automatic."""

    rule_ids: tuple[str, ...]
    decision: str
    corroborated_by: tuple[str, ...] = ()
    debt_kind: str | None = None
    debt_date: dt.date | None = None
    last_verified_at: dt.datetime | None = None
    bankruptcy_checked: bool = False
    bankruptcy_statuses: tuple[str, ...] = ()
    equity_est: float | None = None
    homestead: bool | None = None
    death_checked: bool = False
    deceased: bool = False
    suppression_checked: bool = False
    protected: bool = False
    tags: tuple[str, ...] = ()  # use tags of the sources behind the row
    release_basis: str | None = None  # 'docket' or 'recorded': the terminator seen
    terminators_covered: bool = False  # the source publishes releases / drops paid debts
    renewed: bool = False  # a renewal or revival was seen (dated or not)
    renewed_on: dt.date | None = None  # the latest dated renewal or revival
    assigned_basis: str | None = None  # 'docket' or 'recorded': an assignment seen
    extra_identifiers: tuple[str, ...] = field(default=())


def identifiers(c: Candidate) -> frozenset[str]:
    """The counted identifiers behind a row: its rules', its corroboration's and extras."""
    found = set(c.extra_identifiers)
    for rule in c.rule_ids:
        if rule not in IDENTIFIERS:
            raise ValueError(f"no identifier entry for match rule {rule!r}")
        found |= set(IDENTIFIERS[rule])
    for kind in c.corroborated_by:
        found |= set(CORROBORATION[kind])
    return frozenset(found & COUNTED)


def _add_years(day: dt.date, years: int) -> dt.date:
    try:
        return day.replace(year=day.year + years)
    except ValueError:  # 29 February
        return day.replace(year=day.year + years, day=28)


def check(c: Candidate, r: Rules, as_of: dt.date) -> tuple[str, ...]:
    """Every block on a row, in BLOCKS order; empty when nothing blocks."""
    out: list[str] = []
    if c.decision != "auto":
        out.append("not_auto")
    if len(identifiers(c)) < r.min_identifiers:
        out.append("one_identifier")
    if r.freshness_check:
        if c.last_verified_at is None:
            out.append("never_verified")
        if r.max_age_days is None:
            out.append("freshness_rule_missing")
        elif (
            c.last_verified_at is not None
            and (as_of - c.last_verified_at.date()).days > r.max_age_days
        ):
            out.append("stale")
    if not c.bankruptcy_checked:
        out.append("bankruptcy_not_checked")
    if "open" in c.bankruptcy_statuses:
        out.append("bankruptcy_open")
    if "discharged" in c.bankruptcy_statuses:
        out.append("bankruptcy_discharged")
    if "closed" in c.bankruptcy_statuses:
        out.append("bankruptcy_closed")
    years = r.judgment_years if c.debt_kind in JUDGMENT_KINDS else None
    if years is None:
        out.append("expiry_rule_missing")
    elif c.debt_date is None:
        out.append("debt_date_unknown")
    elif _add_years(c.debt_date, years) < as_of:
        if not c.renewed and c.renewed_on is None:
            out.append("expired")
        elif r.renewal_years is None or c.renewed_on is None:
            out.append("renewal_seen")
        elif _add_years(c.renewed_on, r.renewal_years) < as_of:
            out.append("expired")
    if c.release_basis is not None:
        out.append("released")
    elif not c.terminators_covered and c.debt_kind not in CURRENT_KINDS:
        out.append("release_unknown")
    if c.assigned_basis is not None:
        out.append("assigned")
    net: float | None = c.equity_est
    if c.equity_est is None:
        out.append("equity_unknown")
    if c.homestead is None:
        out.append("homestead_unknown")
        net = None
    elif c.homestead:
        if r.homestead_blocks_lien or r.exemption_kind == "unlimited":
            out.append("homestead_blocks_lien")
            net = None
        elif r.exemption_kind == "capped" and r.exemption_cap_usd is not None:
            net = None if net is None else net - r.exemption_cap_usd
        elif r.exemption_kind != "none":
            out.append("exemption_unconfirmed")
            net = None
    if net is not None and net <= 0:
        out.append("no_equity")
    if not c.death_checked:
        out.append("death_not_checked")
    if c.deceased:
        out.append("deceased_flag")
    if not c.suppression_checked:
        out.append("suppression_not_checked")
    if c.protected:
        out.append("protected_person")
    if ACTION_TAGS & set(c.tags):
        out.append("use_restricted")
    if r.licensing is None:
        out.append("licensing_unknown")
    elif r.licensing == "required_unlicensed":
        out.append("licensing_required")
    return tuple(out)


def load_rules(state: str, config_dir: Path = CONFIG_DIR) -> Rules:
    """The confirmed inputs for a two-letter state, from the three config files."""
    st = state.upper()
    gate = yaml.safe_load((config_dir / "action_gate.yaml").read_text())
    sol = yaml.safe_load((config_dir / "sol.yaml").read_text())["states"].get(st) or {}
    ex = yaml.safe_load((config_dir / "exemptions_proposed.yaml").read_text())["states"]
    ex_st = ex.get(st) or {}
    lic = (gate.get("licensing") or {}).get(st)
    if lic is not None and lic not in LICENSING:
        raise ValueError(f"action_gate.yaml: licensing for {st} must be one of {sorted(LICENSING)}")
    min_ids = gate["min_identifiers"]
    if not isinstance(min_ids, int) or min_ids < 1:
        raise ValueError("action_gate.yaml: min_identifiers must be a positive integer")
    fresh = gate.get("freshness") or {}
    check = fresh.get("check", True)
    if not isinstance(check, bool):
        raise ValueError("action_gate.yaml: freshness.check must be true or false")
    age = fresh.get("max_age_days")
    if age is not None and (not isinstance(age, int) or age < 0):
        raise ValueError("action_gate.yaml: freshness.max_age_days must be a whole number")
    # A judgment limit counts only with its citation and confirmer (as tests/test_config.py
    # requires of sol.yaml).
    confirmed = bool(sol.get("statute") and sol.get("confirmed_by"))
    verified = ex_st.get("verified") is True
    return Rules(
        min_identifiers=min_ids,
        max_age_days=age,
        licensing=lic,
        judgment_years=sol.get("judgment_enforceable_years") if confirmed else None,
        homestead_blocks_lien=sol.get("homestead_blocks_lien") if confirmed else None,
        exemption_kind=ex_st.get("kind") if verified else None,
        exemption_cap_usd=ex_st.get("cap_usd") if verified else None,
        freshness_check=check,
        renewal_years=(
            sol.get("renewal_years") if confirmed and sol.get("renewable") is True else None
        ),
    )


def summarize(blocks: Iterable[tuple[str, ...]]) -> dict[str, Any]:
    """Counts only: rows, eligible rows, and rows per block."""
    rows = list(blocks)
    per = Counter(b for bs in rows for b in bs)
    return {"rows": len(rows), "eligible": sum(1 for bs in rows if not bs),
            "blocked_by": {b: per[b] for b in BLOCKS if per[b]}}  # fmt: skip


# --- reading a run's outputs -------------------------------------------------------------


def _cols(con: duckdb.DuckDBPyConnection, path: Path) -> set[str]:
    rows = con.execute(f"DESCRIBE SELECT * FROM read_parquet('{path.as_posix()}')").fetchall()  # noqa: S608
    return {r[0] for r in rows}


DEBT_SQL = """
CREATE TEMP TABLE g_debt AS
SELECT uid, any_value(source_id) AS source_id, min(debt_date) AS debt_date,
       max(retrieved_at) AS retrieved_at
FROM ({parts}) GROUP BY uid
"""


def _debt_part(lake: Path, sources: list[str], table: str, uid: str, day: str) -> str | None:
    from equity.matching.resolve import _glob

    files = _glob(lake, sources, table)
    if files is None:
        return None
    return (f"SELECT TRY_CAST({uid} AS VARCHAR) AS uid, TRY_CAST(source_id AS VARCHAR) AS "  # noqa: S608
            f"source_id, TRY_CAST({day} AS DATE) AS debt_date, "
            f"TRY_CAST(retrieved_at AS TIMESTAMPTZ) AS retrieved_at "
            f"FROM read_parquet({files}, union_by_name=true)")  # fmt: skip


def candidates(
    derived: Path, lake: Path, debt_sources: list[str], owner_sources: list[str],
    kinds: Mapping[str, str], tags: Mapping[str, frozenset[str]] | None = None,
    suppression: Suppression | None = None,
) -> list[tuple[dict[str, Any], Candidate]]:  # fmt: skip
    """One Candidate per distinct match row, with the row's keys. tags: source_id -> use
    tags (the row carries its debt source's and those of every owner roll naming its parcel);
    suppression: the lists checked against the debtor's name (None: not checked)."""
    from equity.matching.resolve import _glob, _view

    tags = tags or {}
    listed = listed_keys(suppression) if suppression is not None else frozenset()

    con = duckdb.connect()
    mpath = derived / "matches.parquet"
    corro = "corroborated_by" in _cols(con, mpath)
    corr_sql = ("list_sort(list_distinct(flatten(list(coalesce(corroborated_by, [])))))"
                if corro else "NULL::VARCHAR[]")  # fmt: skip
    con.execute(
        "CREATE TEMP TABLE g_m AS SELECT debtor_party_id, instrument_uid, parcel_uid, "  # noqa: S608
        "list_sort(list(DISTINCT rule_id)) AS rule_ids, "
        "CASE WHEN bool_or(decision = 'auto') THEN 'auto' ELSE 'review' END AS decision, "
        f"{corr_sql} AS corroborated_by FROM read_parquet('{mpath.as_posix()}') GROUP BY ALL"
    )
    parts = [p for p in (_debt_part(lake, debt_sources, "instrument", "instrument_uid",
                                    "recorded_on"),
                         _debt_part(lake, debt_sources, "judgment", "judgment_uid",
                                    "entered_on")) if p]  # fmt: skip
    from equity.matching import claim_events

    claim_events.build(con, lake, debt_sources, "g_claim")
    con.execute("""
        CREATE TEMP TABLE g_term AS
        SELECT uid,
               CASE WHEN bool_or(basis = 'docket') FILTER (WHERE kind = 'released')
                    THEN 'docket'
                    WHEN bool_or(kind = 'released') THEN 'recorded' END AS basis,
               CASE WHEN bool_or(basis = 'docket') FILTER (WHERE kind = 'assigned')
                    THEN 'docket'
                    WHEN bool_or(kind = 'assigned') THEN 'recorded' END AS assigned,
               bool_or(kind = 'renewed') AS renewed,
               max(event_on) FILTER (WHERE kind = 'renewed') AS renewed_on
        FROM g_claim GROUP BY uid
    """)
    if parts:
        con.execute(DEBT_SQL.format(parts=" UNION ALL ".join(parts)))
    else:
        con.execute("CREATE TEMP TABLE g_debt (uid VARCHAR, source_id VARCHAR, "
                    "debt_date DATE, retrieved_at TIMESTAMPTZ)")  # fmt: skip
    spath = derived / "debtor_summary.parquet"
    eq = "equity_est" in _cols(con, spath) if spath.exists() else False
    con.execute(
        "CREATE TEMP TABLE g_eq AS SELECT debtor_party_id, any_value(debtor_name) AS "  # noqa: S608
        f"debtor_name, any_value({'equity_est' if eq else 'NULL::DOUBLE'}) AS equity_est "
        f"FROM read_parquet('{spath.as_posix()}') GROUP BY 1"
        if spath.exists() else
        "CREATE TEMP TABLE g_eq (debtor_party_id VARCHAR, debtor_name VARCHAR, "
        "equity_est DOUBLE)"
    )  # fmt: skip
    bpath = derived / "bankruptcy_flags.parquet"
    bk_checked = bpath.exists()
    con.execute(
        "CREATE TEMP TABLE g_bk AS SELECT debtor_party_id, list(DISTINCT status) AS st "  # noqa: S608
        f"FROM read_parquet('{bpath.as_posix()}') GROUP BY 1"
        if bk_checked
        else "CREATE TEMP TABLE g_bk (debtor_party_id VARCHAR, st VARCHAR[])"
    )
    _view(con, "g_assess", lake, owner_sources, "parcel_assessment")
    con.execute("CREATE TEMP TABLE g_home AS SELECT parcel_uid, "
                "arg_max(homestead, tax_year) AS homestead FROM g_assess "
                "WHERE homestead IS NOT NULL GROUP BY 1")  # fmt: skip
    dpath = derived / "death_flags.parquet"  # equity.matching.deaths; absent: not checked
    death_checked = dpath.exists()
    dead = {r[0] for r in con.execute(
        f"SELECT DISTINCT debtor_party_id FROM read_parquet('{dpath.as_posix()}')"  # noqa: S608
    ).fetchall()} if death_checked else set()  # fmt: skip
    snaps = _glob(lake, owner_sources, "owner_snapshot")
    con.execute(
        "CREATE TEMP TABLE g_osrc AS SELECT TRY_CAST(parcel_uid AS VARCHAR) AS parcel_uid, "  # noqa: S608
        "list(DISTINCT regexp_extract(filename, '([^/\\\\]+)[/\\\\]owner_snapshot[/\\\\]', 1)) "
        f"AS srcs FROM read_parquet({snaps}, union_by_name=true, filename=true) GROUP BY 1"
        if snaps
        else "CREATE TEMP TABLE g_osrc (parcel_uid VARCHAR, srcs VARCHAR[])"
    )
    rows = con.execute("""
        SELECT m.debtor_party_id, m.instrument_uid, m.parcel_uid, m.rule_ids, m.decision,
               m.corroborated_by, d.source_id, d.debt_date, d.retrieved_at, e.equity_est,
               h.homestead, b.st, e.debtor_name, o.srcs, t.basis, t.assigned, t.renewed,
               t.renewed_on
        FROM g_m m LEFT JOIN g_debt d ON d.uid = m.instrument_uid
        LEFT JOIN g_term t ON t.uid = m.instrument_uid
        LEFT JOIN g_osrc o USING (parcel_uid)
        LEFT JOIN g_eq e USING (debtor_party_id)
        LEFT JOIN g_home h USING (parcel_uid)
        LEFT JOIN g_bk b USING (debtor_party_id)
        ORDER BY m.debtor_party_id, m.instrument_uid, m.parcel_uid
    """).fetchall()
    out = []
    for (debtor, inst, parcel, rules, decision, corr, sid, day, seen, equity, home,
         st, name, osrcs, basis, assigned, renewed, renewed_on) in rows:  # fmt: skip
        row_tags = set(tags_for(sid, tags)) if sid else set()
        for o in osrcs or ():
            row_tags |= tags_for(o, tags)
        keys = {"debtor_party_id": debtor, "instrument_uid": inst, "parcel_uid": parcel,
                "rule_ids": list(rules), "decision": decision, "source_id": sid}  # fmt: skip
        out.append(
            (
                keys,
                Candidate(
                    rule_ids=tuple(rules),
                    decision=decision,
                    corroborated_by=tuple(corr or ()),
                    debt_kind=kinds.get(sid) if sid else None,
                    debt_date=day,
                    last_verified_at=seen,
                    bankruptcy_checked=bk_checked,
                    bankruptcy_statuses=tuple(st or ()),
                    equity_est=equity,
                    homestead=home,
                    death_checked=death_checked,
                    deceased=debtor in dead,
                    release_basis=basis,
                    terminators_covered=sid in TERMINATOR_SOURCES,
                    renewed=bool(renewed),
                    renewed_on=renewed_on,
                    assigned_basis=assigned,
                    suppression_checked=suppression is not None,
                    protected=bool(listed & name_keys(name)),
                    tags=tuple(sorted(row_tags)),
                ),
            )
        )
    return out


def build(state: str, as_of: dt.date, derived_root: Path | None = None,
          lake: Path | None = None) -> dict[str, Any]:  # fmt: skip
    """Gate every match of one run; write action_gate.parquet and its counts."""
    from equity.matching.resolve import DERIVED, LAKE, STATES, debt_kinds

    spec = STATES[state.upper()]
    derived = (derived_root or DERIVED) / state.lower()
    sources = sorted({*spec["debtors"], *(spec.get("courts") or [])})
    rules = load_rules(state.split("-", 1)[0])
    from equity.adapters.registry import REGISTRY
    from equity.suppression import load, source_tags

    tags = source_tags(source_ids=[c.source_id for c in REGISTRY])
    rows = candidates(derived, lake or LAKE, sources, list(spec["owners"]), debt_kinds(),
                      tags, load())  # fmt: skip
    con = duckdb.connect()
    con.execute("CREATE TEMP TABLE action_gate (debtor_party_id VARCHAR, instrument_uid "
                "VARCHAR, parcel_uid VARCHAR, rule_ids VARCHAR[], decision VARCHAR, source_id "
                "VARCHAR, release_basis VARCHAR, assigned_basis VARCHAR, renewed_on DATE, "
                "identifiers VARCHAR[], tags VARCHAR[], blocks VARCHAR[], eligible BOOLEAN, "
                "as_of DATE)")  # fmt: skip
    checked = []
    for keys, cand in rows:
        blocks = check(cand, rules, as_of)
        checked.append(blocks)
        con.execute("INSERT INTO action_gate VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    [keys["debtor_party_id"], keys["instrument_uid"], keys["parcel_uid"],
                     keys["rule_ids"], keys["decision"], keys["source_id"], cand.release_basis,
                     cand.assigned_basis, cand.renewed_on, sorted(identifiers(cand)),
                     list(cand.tags), list(blocks), not blocks, as_of])  # fmt: skip
    derived.mkdir(parents=True, exist_ok=True)
    con.execute(f"COPY action_gate TO '{(derived / 'action_gate.parquet').as_posix()}' "
                "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    result = summarize(checked)
    spath = derived / "summary.json"
    data = json.loads(spath.read_text()) if spath.exists() else {}
    data["action_gate"] = result | {"as_of": as_of.isoformat()}
    spath.write_text(json.dumps(data, indent=2, default=str))
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.matching.gate")
    ap.add_argument("--state", required=True, help="a run name (resolve.STATES), e.g. NY")
    ap.add_argument("--as-of", type=dt.date.fromisoformat, default=dt.datetime.now(dt.UTC).date())
    args = ap.parse_args(argv)
    print(json.dumps(build(args.state, args.as_of), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
