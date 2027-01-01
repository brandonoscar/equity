"""Deterministic debtor -> property-owner matching over the lake (no fuzzy scores, no AI).

    uv run python -m equity.matching.resolve --state NY

Debtors are the debtor parties of lien and judgment instruments (warrants, docketed
judgments, lien filings). Owners are the owner parties of parcel snapshots. Both sides get the
same keys, computed in SQL so every match can be re-derived:

  name_key   the set of name words (upper case, letters and digits only, suffixes and
             filler words dropped, sorted): "SMITH JOHN A" and "JOHN A SMITH" -> "A JOHN SMITH".
             A person key needs at least two words; a last name alone never matches.
             A different middle name or initial gives a different key, so it never matches.
  suffix_key generational suffixes (JR, SR, II, III, IV; 2ND is II and 3RD is III). name_key
             drops them, so a person match is refused when both names carry a suffix and the
             suffixes differ (father and son at one address). A lone V is not one: it may be
             a middle initial, so name_key keeps it and it is no suffix.
             "Person" rules cover every name not classified as an org at load (most
             loaders leave people as party_kind 'unknown').
  org_name   the organization name as normalized at load (equity.matching.orgs).
  addr_key   street line + ZIP 5 of a normalized address. The street line is compared with
             suffix and direction words spelled one way (USPS: STREET=ST, NORTH=N, ...) and
             punctuation dropped (review.street_norm; approved by the project owner
             2026-11-22), so "12 Main Street" and "12 MAIN ST." are one address; a numbered
             street's ordinal is dropped too, "88TH ST" = "88 ST" (approved 2026-11-27).
  town_key   street line + city, for states whose parcel data carries no owner ZIP (CT).

Rules, strongest first (a debtor-owner pair keeps its strongest rule):
  person_name_address   same person name_key, and the debtor's address equals the owner's
                        mailing address or the parcel's property address       -> auto
  org_name_address      same org_name and address                              -> auto
  person_name_address_unit / org_name_address_unit  the same, where one address is the
                        other without its unit ("12 MAIN ST APT 3" / "12 MAIN ST"; two
                        different units never pair)                            -> auto
  org_name_zip          same org_name and ZIP                                  -> auto
  person_name_zip       same person name_key and ZIP                           -> review
  person_name_initial_address  same address, and the names are the same except that one side
                        has one extra single-letter middle initial ("JOHN SMITH" / "SMITH JOHN
                        A"); a parent and child can share both, so -> review (approved by the
                        project owner 2026-11-22)
  person_nickname_address  same address, and the names are the same once each common
                        nickname is read as its formal name ("BOB SMITH" / "ROBERT SMITH",
                        equity.matching.nicknames; ambiguous nicknames left out) -> review
  person_name_typo_address  same address, and the names differ in one word by one letter
                        (added, dropped, changed or two swapped: SMITH / SMIHT), unless both
                        words are real first names (JOHN / JOAN: two people; 1990 Census
                        first-name lists)                                       -> review
  person_middle_name_address  same address, and one name is the other plus a full middle
                        name or second surname ("JOHN SMITH" / "JOHN MICHAEL SMITH", "MARIA
                        GARCIA" / "MARIA GARCIA LOPEZ"), or a middle initial on one side
                        and that middle name on the other ("JOHN A SMITH" / "JOHN ALAN
                        SMITH")                                                  -> review
  person_name_spacing_address  same address, and the same letters once spaces and
                        punctuation are dropped ("O'BRIEN" / "OBRIEN", "DE LA CRUZ" /
                        "DELACRUZ", "MC DONALD" / "MCDONALD")                  -> review
  person_loose_name_address  same address, and the names agree once nicknames are read as
                        formal names, middle initials are dropped and spaces ignored, all at
                        once ("BOB A SMITH" / "ROBERT SMITH", "BILL O BRIEN" / "WILLIAM
                        OBRIEN"); two different middle initials never agree      -> review
Ownership on the lien's date, from deed history: the grantee of a parcel's latest deed
recorded on or before the lien is who owned it then, even if it was sold since (a lien
recorded first can still reach it; see also .transfers):
  person_owned_at_lien_address  the debtor's name, and the lien's address is the deed
                            grantee's address or the parcel's (or its building)  -> review
  person_owned_at_lien_zip  the same with only the ZIP in common                -> review
(review, not auto: the debtor may no longer own it, so its value is not the debtor's now)
Evidence adds up: a debtor-owner pair that review rules of two or more independent kinds
support (EVIDENCE_KIND: place, former_address, company_mailing) is decision 'auto', its
kinds in matches.corroborated_by.
  person_name_change_address  same address, same first (and middle) name, another surname
                        ("JANE SMITH" / "JANE DOE": a marriage or divorce); the two
                        surnames are not both first names (that is a household) and not one
                        letter apart (that is a typo). Not when the shared word is more often a
                        surname (ZORVAN JACKSON / JACKSON ERIC: relatives)         -> review
  person_at_owner_occupied_property  a lot no source names an owner for (California rolls)
                        whose property address is the debtor's own address, and the roll's
                        latest homeowner exemption says an owner lives there       -> review
  person_at_property    the same without the exemption (owner or tenant: unknown)   -> review
                        (an address shared by several nameless lots gives no lead)
  person_at_org_owner_mailing  a company (LLC, corp) that owns a lot has its tax bill sent
                        to the debtor's own address: the debtor likely runs the company, which
                        the registries often do not say (an LLC need list no members) -> review.
                        Not when that address takes bills for more than MAIL_SHARED_MAX owner
                        names (a manager, lawyer or bank), or is the company's own property
                        (a tenant there shares the address). Not when more than
                        DEBTORS_SHARED_MAX people (not name spellings) give the address, or
                        its building for a suite, PMB or '#' box (a mail drop), or the owner
                        is a city, county, commonwealth or other public body. When only one
                        side prints a unit, the owner is a trust, or the debtor's name is a
                        business or a placeholder (NOT_A_PERSON), the two names must share a
                        word that can be the debtor's surname: not a common first name
                        (MIRA, JAMES) when the debtor's name has another word of 2+
                        letters (MIRA NG, MIRA SALON: that word is the surname).
Company names that differ only in AND / & / THE, spaces or punctuation ("SMITH AND SONS",
"SMITH & SONS", "THE SMITH SONS"; org_loose):
  org_name_loose_address    same address (or its building)                   -> auto
  org_name_loose_zip        same ZIP                                         -> review
A debtor who has moved: a record that puts the debtor's name at the lien's address and at
another one (a deed's seller at the house sold and at their mailing address, a buyer, a
mortgage's borrower, the same owner name mailed at two addresses across roll years) links
the two (addr_history); an owner of that name at the other address is a lead:
  person_name_former_address  same name, the lien's address is a known former or later
                            address of an owner at another address               -> review
An address with no ZIP (on the lien or on the roll) is compared by street and city:
  person_name_street_city / org_name_street_city   same name, street line and city -> review
With parcel_on_lien (liens recorded against a parcel id, e.g. Allegheny PINs), first; a lien
that names a parcel but no debtor gets the stand-in debtor "owner-of:<parcel_uid>":
  lien_names_parcel         the lien itself names the parcel (instrument_parcel, or the one
                            parcel at its CITED PROPERTY address, see LOTS_SQL), and
                            that parcel is in the owner source; no name match needed -> auto,
                            unless no owner on the roll now shares the debtor's name
                            (matches.debtor_on_roll false)                        -> review
                            (review too once a tax sale list says the parcel was sold on the
                            lien's date or later: matches.sold_at_tax_sale_on. A lien that
                            names no debtor either: no stand-in, today's owner is the buyer)
Any debtor whose lien or judgment names a county (and every run uses this rule):
  org_name_county           same org_name, and the debtor's county is the parcel's county
                            -> review (no address to confirm it is the same business)
With court_sources (court judgments, e.g. the federal IDB, whose parties carry a county but
no address, and whose people are surnames only), a judgment's debtors join the debtors: the
parties it names as owing it (judgment_obligor; judgment_debtor 'named'), and only for a
judgment whose source names none, the debtor parties of its case (judgment_debtor
'cant_tell': which of them it is against is not said). A docket-name source among them
(DOCKET_NAME_SOURCES: CourtListener dockets, with the full case name of a docket the IDB
names cut at about 30 characters) has no judgments of its own: its defendants join the
debtors of the judgment whose case has the same court_id and case_number_norm in another
court source ('cant_tell').
With writ_sources (e.g. Hillsborough garnishment), defendants of cases whose docket shows an
enforcement writ join the debtors as judgment debtors (amount unpublished).
With street_town (CT, approved by the project owner 2026-11-22; AZ-PIMA, 2027-01-01; others
as their STATES entry says), also:
  person_name_street_town   same person name_key, street line and town         -> auto
  org_name_street_town      same org_name, street line and town                -> auto
  (not when both addresses print a ZIP and the ZIPs differ)

A debtor that is really the creditor (a city, county, treasurer or state, or a name that is the
same debt's own creditor) is refused before matching (.refused).

Owners elsewhere: property in another state whose tax bill is mailed into this one
(owner_basis 'out_of_state'), or in this state but in a list only another run reads
('elsewhere_in_state'), from the national lookup of equity.matching.crossstate. They are
owners like any other, so every rule meets them. None is added in a county the run's own lists
cover (another list may hold the same lot under another parcel id). A run without the lookup
stops.

A parcel number the debt list prints differently from the roll also counts as the roll's, by
the checked rules of config/parcel_id_rules.yaml (.parcel_crosswalk).

Parcel id history: with link sources whose parcel_link rows say a parcel was renumbered,
split or merged, a lien or record naming the old id also names today's parcel(s).

With record_owners (and every run's deeds): owner names for parcels whose roll publishes none
(California counties, Indiana's statewide layer), from records that name a lot's owner: the
grantee of a DEED, the borrower of a MORTGAGE, or the 'owner' party of a permit,
registration or code case. Per parcel the
latest such record counts, only where the roll has no owner, matched to the roll parcel by
county and parcel number letters and digits (punctuation ignored). Matches through them carry
owner_basis ('deed:<source>' / 'record:<source>', 'roll' otherwise) and owner_seen_on; a
'record:' owner older than RECORD_OWNER_AUTO_DAYS reaches review only.

Owner strings that print several people or a trust ("SMITH JOHN A & JANE B", "JOHN A SMITH
REVOCABLE TRUST") are split into the people they name (equity.matching.names): each is an
extra owner name of the same party and parcel, so every rule above can meet it. Matches record
owner_name_variant ('joint', 'trust' or 'alias': a DBA/AKA/FKA name of the same owner); a
trust's settlor only reaches review.
Debtor strings are split the same way, plus aliases ("JOHN SMITH DBA SMITH PLUMBING", AKA,
FKA, T/A): each name is an extra debtor name of the same party and instrument, a business
alias with its org name. Matches record debtor_name_variant ('alias', 'joint' or 'trust').

Output (Parquet under data/derived/<state>/, which is git-ignored: it names people):
  matches.parquet   debtor party, its instrument, owner party, parcel, rule, decision, keys;
                    for a court judgment, judgment_debtor ('named' or 'cant_tell', above)
  debtor_summary.parquet   per matched debtor: liens, open amount, parcels, total parcel value,
                    and with recorder sources open mortgages and equity_est (see .equity);
                    the owner's stated share and equity_share_est (see SHARE_SQL)
  people.parquet    one row per debtor person or business (parties merged across liens and
                    sources, see .identity): open judgments, open amount, matched parcels.
                    A lien naming several people ("JOHN & MARY DOE") is in each one's row.
  person_of.parquet debtor party -> person (several rows for a party that names several people)
  run_debts.parquet digests of the run's debts, for the next run to compare with
                    (see .explain_changes)
  run_owners.parquet digests of the matched parcels and the owner lists holding each, for the
                    next run's gate (see .explain_changes)
  same_name.parquet people kept apart although they share a full name, because a record gives no
                    street address or the suffixes differ: "same name, not confirmed"
                    (see .identity)
  claims.parquet    one row per debt (lis pendens aside): kind, source, legal form, claim or
                    signal, date, amount, released, debtor parties and people, and the
                    creditor of record (see CREDITOR_SQL; assignments not read); for court
                    judgments, the court level, case type and nature of suit as printed and
                    the debtor parties' kinds (raw inputs of the commercial_judgments search),
                    and judgment_debtor: 'named' when the judgment names every debtor listed,
                    'cant_tell' when any is only a party of its case
  refused_debtors.parquet  each debtor refused as the creditor itself, with the reason
  mortgage_status.parquet  each mortgage on a matched lot: open, or which release closed it,
                    and a signal (sold_since) that never closes it
  lien_status.parquet      each such mortgage: released, open or unknown (releases not
                    covered), with reason, release and citations (see .lien_status)
  derived_fact.parquet     numbers, dates and yes/no values about the run's debts, deeds,
                    parcels and people, each with its rule and citations (see .derived_facts;
                    saved searches over them: equity.rules.searches)
  value_estimates.parquet  every appraised and assessed value of each auto-matched parcel, by
                    source and tax year, and with deed sources each stated sale price of a
                    one-lot deed (basis 'sale', by deed year), the latest per source marked; per
                    parcel, the latest appraisals' source count, low, high and average
                    (parcel_value, used in totals, stays the latest appraisal or assessment)
  ucc_filings.parquet  each UCC financing statement (FIXTURE_FILING) of the run's lien
                    sources, debt or not: filing and lapse dates as the filing office states
                    them, whether the lapse date is before the run's as_of, debtor and secured
                    party names, people where the debtor is one (see UCC_SQL)
  claim_assignment.parquet  each claim's assignments of record: the statement, its date,
                    basis and document, assignors and assignees as the record names them, and
                    a judgment claim's case (see .holders); the search index's holder check
  coverage.parquet  what the run's sources hold, per source, county and record type: first
                    and last dates and record count (loaded, not complete; see coverage())
  review_queue.parquet     evidence and labels for review-only matches (see .review)
  match_decision.parquet   each match as a decision: auto -> confirmed, review -> likely,
                    with its evidence and rule; match_decision_log.parquet keeps every run's
                    decisions, append-only (see .decisions)
  graph_edges / graph_nodes / person_reach.parquet  every link as one graph, its connected
                    sets and the parcels each person reaches through chains (see .graph;
                    a set with over 1,000,000 person-parcel pairs lists its automatic ones)
and a summary with counts only, printed and written to summary.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import duckdb
import yaml

from equity.config import CONFIG_DIR
from equity.geo import state_fips
from equity.matching import explain_changes, identity
from equity.matching.names import BUSINESS_WORDS

LAKE = Path("data/lake")
DERIVED = Path("data/derived")
# Disk a run leaves free when it spills: room for its own output and the machine's other work.
DISK_RESERVE_GB = 5


def _size_setting(name: str) -> str | None:
    raw = os.environ.get(name, "").strip().upper()
    if not raw:
        return None
    if not re.fullmatch(r"[0-9]+(\.[0-9]+)?\s*(KB|MB|GB|TB)", raw):
        raise ValueError(f"{name} must look like '6GB', not {raw!r}")
    return raw.replace(" ", "")


def memory_limit() -> str | None:
    """EQUITY_MEMORY_LIMIT ('6GB', '512MB'), validated; None leaves DuckDB's default."""
    return _size_setting("EQUITY_MEMORY_LIMIT")


def temp_limit() -> str:
    """The most disk a run may spill to: EQUITY_TEMP_LIMIT, else what is free where DuckDB
    spills (.tmp in the working directory) less DISK_RESERVE_GB. A fixed 30 GB failed the big
    states on a runner with room left, and would fill a smaller disk."""
    if limit := _size_setting("EQUITY_TEMP_LIMIT"):
        return limit
    free = shutil.disk_usage(".").free // 10**9
    return f"{max(free - DISK_RESERVE_GB, 1)}GB"


# What match() leaves and later steps only read: in New York 17 GB of temp space, kept as
# Parquet (spool) so the steps after it have that room.
MATCH_TABLES = (
    "addr", "addr_alias", "addr_base", "addr_names", "claim_creditor", "claims", "debtors",
    "match_subject", "matches", "o_by_addr", "owners", "parcel_value", "people", "person_of",
    "same_name", "subject_of", "subjects",
)  # fmt: skip


def spool(con: duckdb.DuckDBPyConnection, folder: Path, *tables: str) -> None:
    """Move finished tables to Parquet in folder, each read from there on through a view of the
    same name: compressed it takes a fraction of the temp space."""
    for table in tables:
        path = (folder / f"{table}.parquet").as_posix()
        con.execute(f"COPY {table} TO '{path}' (FORMAT PARQUET, COMPRESSION ZSTD)")
        con.execute(f"DROP TABLE {table}")
        con.execute(f"CREATE TEMP VIEW {table} AS SELECT * FROM read_parquet('{path}')")  # noqa: S608


def compact(con: duckdb.DuckDBPyConnection, folder: Path) -> None:
    """Give the temp files' free space back to the disk: DuckDB cannot shorten a temp file past
    the last block a live table holds, so a few small tables can pin gigabytes. Move them to a
    file and back; does nothing when nothing has gone to disk."""
    used = con.execute("SELECT coalesce(sum(size), 0) FROM duckdb_temporary_files()").fetchone()
    if used is None or not used[0]:
        return
    sql = "SELECT table_name FROM duckdb_tables() WHERE temporary ORDER BY 1"
    held = [r[0] for r in con.execute(sql).fetchall()]
    path = folder / "compact.duckdb"
    con.execute(f"ATTACH '{path.as_posix()}' AS compacting")
    for table in held:
        con.execute(f"CREATE TABLE compacting.main.{table} AS SELECT * FROM {table}")  # noqa: S608
        con.execute(f"DROP TABLE {table}")
    for table in held:
        con.execute(f"CREATE TEMP TABLE {table} AS SELECT * FROM compacting.main.{table}")  # noqa: S608
    con.execute("DETACH compacting")
    path.unlink()


def unspool(con: duckdb.DuckDBPyConnection, folder: Path, *tables: str) -> None:
    """Drop spooled tables no later step reads, and their files."""
    for table in tables:
        con.execute(f"DROP VIEW IF EXISTS {table}")
        (folder / f"{table}.parquet").unlink(missing_ok=True)


def drop_tables(con: duckdb.DuckDBPyConnection, *tables: str) -> None:
    for table in tables:
        con.execute(f"DROP TABLE IF EXISTS {table}")


@contextmanager
def step(con: duckdb.DuckDBPyConnection, name: str) -> Iterator[None]:
    """Print a step's name to stderr when it starts, and its seconds and the temporary disk
    space in use when it ends, so a run that is cut off shows where it was."""
    print(f"step {name} ...", file=sys.stderr, flush=True)
    start = time.monotonic()
    yield
    row = con.execute("SELECT coalesce(sum(size), 0) FROM duckdb_temporary_files()").fetchone()
    temp = (row[0] if row else 0) / 1e9
    took = time.monotonic() - start
    print(f"step {name}: {took:.1f}s, temp {temp:.1f} GB", file=sys.stderr, flush=True)


DEBT_KINDS = CONFIG_DIR / "debt_kinds.yaml"


def restricted_filter() -> str:
    """SQL keeping debts of a restricted kind (config/debt_kinds.yaml restricted_kinds: child
    support, medical) out of a people run: they never reach matches, people, searches or
    exports. They stay in the lake for a parcel's own lien list."""
    _attrs, restricted = kind_attributes()
    sources = sorted(s for s, k in debt_kinds().items() if k in restricted)
    if not sources:
        return ""
    return f" AND i.source_id NOT IN ({', '.join(_q(s) for s in sources)})"


def hidden_type_filter(con: duckdb.DuckDBPyConnection, view: str = "d_inst") -> str:
    """SQL keeping out of a people run the debts whose printed type is a child-support or
    hospital / medical lien (restricted_docs.hidden_types: a county recorder index with a
    config in config/recorders/, and Colorado's state lien filings co.sos.ucc, whose
    "Hospital lien" records are STATUTORY_LIEN debts). restricted_filter hides whole sources;
    these sit beside a source's other debts. They stay in the lake for a parcel's own lien list.
    A release, correction or the like that cites only such liens is left out with them, as
    the index hides it. Fills the temp tables hidden_debt_types (source_id, doc_type_raw) and
    hidden_debt_docs (source_id, instrument_uid); '' when no type is hidden. Needs d_ref."""
    from equity import restricted_docs

    printed: dict[str, list[str]] = {}
    for sid, raw in con.execute(
        f"SELECT DISTINCT source_id, doc_type_raw FROM {view} "  # noqa: S608 - internal view
        "WHERE doc_type_raw IS NOT NULL AND source_id IS NOT NULL"
    ).fetchall():
        printed.setdefault(str(sid), []).append(str(raw))
    rows = [(sid, t) for sid in sorted(printed)
            for t in restricted_docs.hidden_types(sid, printed[sid])]  # fmt: skip
    con.execute("CREATE OR REPLACE TEMP TABLE hidden_debt_types "
                "(source_id VARCHAR, doc_type_raw VARCHAR)")  # fmt: skip
    if not rows:
        return ""
    con.executemany("INSERT INTO hidden_debt_types VALUES (?, ?)", rows)
    # The documents of those types (a number shared with a document of another type is hidden
    # only when every row of it is), then, as restricted_docs.sync does for the index, the papers
    # about them (a release, correction, extension ...) that cite nothing else and whose own type
    # names no other kind of lien, and the papers about those, until none is added.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE hidden_debt_docs AS
        SELECT i.source_id, i.instrument_uid FROM {view} i
        LEFT JOIN hidden_debt_types h
          ON h.source_id = i.source_id AND h.doc_type_raw = i.doc_type_raw
        WHERE i.instrument_uid IS NOT NULL
        GROUP BY ALL HAVING bool_and(h.source_id IS NOT NULL)""")  # noqa: S608 - internal view
    # As restricted_docs.sync does, a reference is read within its own source: a paper cites
    # a document of the same source_id, never one of another source that has the same number.
    about = ", ".join(f"'{t}'" for t in restricted_docs.ABOUT)
    while True:
        got = con.execute(f"""
            INSERT INTO hidden_debt_docs
            WITH about AS (
                SELECT r.source_id, r.from_uid FROM d_ref r
                JOIN hidden_debt_docs d ON d.source_id = r.source_id
                                       AND d.instrument_uid = r.to_uid
            )
            SELECT i.source_id, i.instrument_uid FROM {view} i
            SEMI JOIN about a ON a.source_id = i.source_id AND a.from_uid = i.instrument_uid
            ANTI JOIN hidden_debt_docs d
                ON d.source_id = i.source_id AND d.instrument_uid = i.instrument_uid
            ANTI JOIN (  -- it cites an ordinary document too
                SELECT r.source_id, r.from_uid FROM d_ref r
                SEMI JOIN about USING (source_id, from_uid)
                ANTI JOIN hidden_debt_docs d
                    ON d.source_id = r.source_id AND d.instrument_uid = r.to_uid
            ) o ON o.source_id = i.source_id AND o.from_uid = i.instrument_uid
            GROUP BY ALL
            HAVING bool_and(i.doc_type IN ({about}) AND NOT regexp_matches(
                coalesce(i.doc_type_raw, ''), '{restricted_docs.OTHER_LIEN}', 'i'))""").fetchone()  # noqa: S608
        if not got or not got[0]:
            break
    return (" AND NOT EXISTS (SELECT 1 FROM hidden_debt_docs h WHERE h.source_id = i.source_id"
            " AND h.instrument_uid = i.instrument_uid)")  # fmt: skip


def debt_kinds() -> dict[str, str]:
    """source_id -> kind of debt (court_judgment, tax_lien, ...), from config/debt_kinds.yaml."""
    data = yaml.safe_load(DEBT_KINDS.read_text())
    allowed = set(data["kinds"])
    out = {str(k): str(v) for k, v in data["sources"].items()}
    bad = sorted(k for k, v in out.items() if v not in allowed)
    if bad:
        raise ValueError(f"debt_kinds.yaml: unknown kind for {bad}")
    return out


LEGAL_FORMS = ("court_judgment", "administrative_finding", "administrative_order", "tax_warrant",
               "recorded_lien", "recorded_mortgage", "municipal_charge", "compiled_list",
               "court_case", "loan_record")  # fmt: skip
# Legal forms that are pointers or signals, not claims: kept on the debtor's profile, never in
# claim totals (open_claim_count / open_claim_amount).
SIGNAL_FORMS = ("compiled_list", "loan_record", "court_case")
CREDITORS = ("private", "government", "any")
ATTACHES_TO = ("person", "property", "both")


def kind_attributes() -> tuple[dict[str, dict[str, str]], frozenset[str]]:
    """(kind -> {legal_form, creditor, attaches_to}, restricted kinds) from
    config/debt_kinds.yaml (docs/definitions.md "Debt kinds"). Every kind has all three
    attributes; a restricted kind is a privacy category, never exported."""
    data = yaml.safe_load(DEBT_KINDS.read_text())
    kinds = set(data["kinds"])
    attrs = {str(k): {str(a): str(v) for a, v in (vals or {}).items()}
             for k, vals in (data.get("attributes") or {}).items()}  # fmt: skip
    restricted = frozenset(str(k) for k in data.get("restricted_kinds") or [])
    allowed = {"legal_form": LEGAL_FORMS, "creditor": CREDITORS, "attaches_to": ATTACHES_TO}
    missing = sorted(kinds - set(attrs))
    unknown = sorted(set(attrs) - kinds) + sorted(restricted - kinds)
    bad = sorted(
        k for k, v in attrs.items()
        if set(v) != set(allowed) or any(v[a] not in ok for a, ok in allowed.items())
    )  # fmt: skip
    if missing or unknown or bad:
        raise ValueError(
            f"debt_kinds.yaml attributes: missing {missing}, unknown {unknown}, bad {bad}"
        )
    return attrs, restricted


# Words that never identify a person: suffixes, conjunctions, "et al", trustee markers.
STOP = ("JR", "SR", "II", "III", "IV", "2ND", "3RD", "AND", "OR", "ETAL", "ET", "AL", "TR",
        "TRUSTEE", "TTEE", "MR", "MRS", "MS", "DR", "THE", "OF", "C/O", "CO", "ATTN")  # fmt: skip
RULES = (
    ("lien_names_parcel", "auto", 0),
    ("person_name_address", "auto", 1),
    ("org_name_address", "auto", 2),
    ("person_name_address_unit", "auto", 3),
    ("org_name_address_unit", "auto", 4),
    ("org_name_zip", "auto", 5),
    ("person_name_zip", "review", 6),
    ("person_name_street_town", "auto", 7),
    ("org_name_street_town", "auto", 8),
    ("org_name_county", "review", 9),
    ("person_name_initial_address", "review", 10),
    ("person_nickname_address", "review", 11),
    ("person_name_typo_address", "review", 12),
    ("person_middle_name_address", "review", 13),
    ("person_name_spacing_address", "review", 14),
    ("person_at_owner_occupied_property", "review", 15),
    ("person_at_property", "review", 16),
    ("person_at_org_owner_mailing", "review", 17),
    ("org_name_loose_address", "auto", 18),
    ("org_name_loose_zip", "review", 19),
    ("person_name_street_city", "review", 20),
    ("org_name_street_city", "review", 21),
    ("person_name_former_address", "review", 22),
    ("person_loose_name_address", "review", 23),
    ("person_name_change_address", "review", 24),
    ("person_owned_at_lien_address", "review", 25),
    ("person_owned_at_lien_zip", "review", 26),
)


def _glob(lake: Path, sources: list[str], table: str) -> str | None:
    paths = [str(p) for s in sources for p in sorted((lake / s / table).glob("*.parquet"))]
    if not paths:
        return None
    return "[" + ", ".join("'" + p.replace("'", "''") + "'" for p in paths) + "]"


V = "VARCHAR"
COLUMNS: dict[str, dict[str, str]] = {
    "address": {"address_id": V, "line1": V, "city": V, "state": V, "zip5": V},
    "party": {"party_id": V, "raw_name": V, "party_kind": V, "org_name_norm": V,
              "address_id": V},
    "instrument_party": {"instrument_uid": V, "party_id": V, "role": V},
    "instrument": {"instrument_uid": V, "source_id": V, "doc_type": V, "doc_type_raw": V,
                   "recorded_on": "DATE",
                   "principal_amount": "DOUBLE", "consideration": "DOUBLE", "jurisdiction": V},
    "instrument_ref": {"from_uid": V, "to_uid": V, "ref_type": V, "source_id": V},
    "instrument_parcel": {"instrument_uid": V, "parcel_uid": V},
    "parcel_link": {"from_parcel_uid": V, "to_parcel_uid": V, "link_type": V},
    "record_coverage": {"county_fips": V, "record_class": V, "covered_from": "DATE",
                        "covered_to": "DATE", "complete": "BOOLEAN",
                        "superseded_at": "TIMESTAMPTZ"},
    "party_identifier": {"party_id": V, "sos_id": V, "id_type": V, "id_value": V,
                         "issuer": V},
    "business": {"sos_id": V, "name": V, "status": V, "jurisdiction": V},
    "business_role": {"sos_id": V, "party_id": V, "role": V, "title": V},
    "owner_snapshot": {"parcel_uid": V, "party_id": V},
    "parcel": {"parcel_uid": V, "situs_address_id": V},
    "case_party": {"case_uid": V, "party_id": V, "role": V},
    "court_case": {"case_uid": V, "source_id": V, "court_id": V, "case_number_norm": V,
                   "case_type": V, "nature_of_suit": V},
    "judgment": {"judgment_uid": V, "case_uid": V, "source_id": V, "entered_on": "DATE",
                 "principal": "DOUBLE", "jurisdiction": V, "judgment_type": V},
    "judgment_detail": {"judgment_uid": V, "entry_method": V, "court_level": V,
                        "defendant_represented": "BOOLEAN", "service_method": V,
                        "served_on": "DATE", "defendant_appeared": "BOOLEAN"},
    "claim_holder": {"claim_uid": V, "holder_party_id": V, "attorney_party_id": V},
    "judgment_event": {"judgment_uid": V, "event": V},
    "judgment_obligor": {"judgment_uid": V, "party_id": V},
    "docket_entry": {"case_uid": V, "entry_date": "DATE", "source_id": V, "jurisdiction": V},
    "parcel_assessment": {"parcel_uid": V, "tax_year": "INTEGER", "appraised_total": "DOUBLE",
                          "assessed_value": "DOUBLE", "homestead": "BOOLEAN", "source_id": V},
}  # fmt: skip


def _view(con: duckdb.DuckDBPyConnection, name: str, lake: Path, sources: list[str],
          table: str, columns: dict[str, str] | None = None) -> None:  # fmt: skip
    """A view with exactly COLUMNS[table] (or `columns`); columns a source lacks read as
    NULL."""
    cols = columns or COLUMNS[table]
    files = _glob(lake, sources, table)
    if files is None:
        sel = ", ".join(f"NULL::{t} AS {c}" for c, t in cols.items())
        con.execute(f"CREATE TEMP VIEW {name} AS SELECT {sel} FROM (SELECT 1) WHERE false")  # noqa: S608
        return
    src = f"read_parquet({files}, union_by_name=true)"
    have = {r[0] for r in con.execute(f"DESCRIBE SELECT * FROM {src}").fetchall()}  # noqa: S608
    sel = ", ".join(
        f"TRY_CAST({c} AS {t}) AS {c}" if c in have else f"NULL::{t} AS {c}"
        for c, t in cols.items()
    )
    con.execute(f"CREATE TEMP VIEW {name} AS SELECT {sel} FROM {src}")  # noqa: S608


def _q(v: str) -> str:
    return "'" + v.replace("'", "''") + "'"


def doc_type_filter(spec: list[str] | dict[str, list[str]] | None) -> str:
    """SQL limiting which instruments count as debts. A list applies to every source of the
    run; a {source: [doc types]} mapping only to the sources it names (e.g. Colorado's UCC
    system, where financing statements are not debts, beside a county tax lien list). The
    national debt lists (FEDERAL_DEBTS) always count."""
    if not spec:
        return ""
    fed = ", ".join(_q(s) for s in FEDERAL_DEBTS)
    if isinstance(spec, dict):
        named = ", ".join(_q(s) for s in sorted(spec))
        per = " OR ".join(
            f"(i.source_id = {_q(src)} AND i.doc_type IN ({', '.join(_q(t) for t in types)}))"
            for src, types in sorted(spec.items())
        )
        return f"AND (i.source_id NOT IN ({named}) OR {per})"
    types = ", ".join(_q(t) for t in spec)
    return f"AND (i.doc_type IN ({types}) OR i.source_id IN ({fed}))"


# A unit designator and its number at the end of a street line.
UNIT_MACRO = r"""
CREATE OR REPLACE MACRO unit_strip(s) AS regexp_replace(upper(coalesce(s, '')),
    '\s*(#\s*[A-Z0-9-]+|\b(APT|APARTMENT|UNIT|STE|SUITE|FL|FLOOR|RM|ROOM|SPC|SPACE|TRLR|LOT)'
    '\b\.?\s*#?\s*([A-Z]?-?[0-9][A-Z0-9-]*|[A-Z]))\s*$', '');
"""


# Parcel id history (parcel_link renumbered_to / split_into / merged_into): every parcel id an
# old one became, through chains (renumbered twice, split then merged). parcel_succ(a, b):
# b is a successor of a.
SUCCESSOR_PASSES = 20


def _parcel_successors(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    _view(con, "pl_hist", lake, sources, "parcel_link")
    con.execute("CREATE OR REPLACE TEMP TABLE parcel_succ AS SELECT DISTINCT from_parcel_uid "
                "AS a, to_parcel_uid AS b FROM pl_hist WHERE link_type IN ('renumbered_to', "
                "'split_into', 'merged_into') AND from_parcel_uid <> to_parcel_uid")  # fmt: skip
    for _ in range(SUCCESSOR_PASSES):
        before = con.execute("SELECT count(*) FROM parcel_succ").fetchone()
        con.execute("INSERT INTO parcel_succ SELECT DISTINCT s.a, n.b FROM parcel_succ s "
                    "JOIN parcel_succ n ON n.a = s.b WHERE s.a <> n.b EXCEPT "
                    "SELECT a, b FROM parcel_succ")  # fmt: skip
        after = con.execute("SELECT count(*) FROM parcel_succ").fetchone()
        if before == after:
            break


def connect(
    lake: Path,
    debtor_sources: list[str],
    owner_sources: list[str],
    parcel_on_lien: bool = False,
    court_sources: list[str] | None = None,
    writ_sources: list[str] | None = None,
    debtor_doc_types: list[str] | dict[str, list[str]] | None = None,
    record_owner_sources: list[str] | None = None,
    out_of_state: tuple[Path, str] | None = None,
    link_sources: list[str] | None = None,
) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    # Large runs (NY: ~5M debtors x ~5M owners) spill to disk; cap it so a run fails cleanly
    # instead of filling the machine's disk.
    con.execute(f"SET max_temp_directory_size = '{temp_limit()}'")
    # DuckDB takes 80% of the machine's memory by default; a container shared with other jobs
    # is killed by the kernel first. EQUITY_MEMORY_LIMIT (e.g. '6GB') caps it so it spills.
    limit = memory_limit()
    if limit:
        con.execute(f"SET memory_limit = '{limit}'")
    # Only these instrument types count as debts (e.g. liens but not UCC financing statements).
    doc_filter = doc_type_filter(debtor_doc_types) + restricted_filter()
    stop = ", ".join(f"'{w}'" for w in STOP)
    con.execute(f"""
        CREATE MACRO name_key(n) AS array_to_string(list_sort(list_distinct(list_filter(
            string_split(trim(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', 'g')), ' '),
            lambda w: length(w) >= 1 AND w NOT IN ({stop})))), ' ');
        CREATE MACRO name_words(k) AS CASE WHEN k = '' THEN 0 ELSE len(string_split(k, ' ')) END;
        -- Generational suffixes in a name (JR, SR, II, III, IV), one spelling each (2ND is
        -- II, 3RD is III), sorted; '' when none. V is kept in name_key (a middle initial?).
        CREATE MACRO suffix_key(n) AS array_to_string(list_sort(list_distinct(list_transform(
            list_filter(string_split(trim(regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+',
                ' ', 'g')), ' '), lambda w: w IN ('JR', 'SR', 'II', 'III', 'IV', '2ND', '3RD')),
            lambda w: CASE w WHEN '2ND' THEN 'II' WHEN '3RD' THEN 'III' ELSE w END))), ' ');
        -- Both names carry a suffix and they differ (JOHN SMITH JR vs JOHN SMITH SR).
        CREATE MACRO suffix_conflict(a, b) AS a <> '' AND b <> '' AND a <> b;
    """)
    both = sorted(set(debtor_sources) | set(owner_sources) | set(court_sources or [])
                  | set(writ_sources or []) | set(record_owner_sources or []))  # fmt: skip
    _view(con, "addr_all", lake, both, "address")
    _view(con, "d_party", lake, debtor_sources, "party")
    _view(con, "d_ip", lake, debtor_sources, "instrument_party")
    _view(con, "d_inst", lake, debtor_sources, "instrument")
    _view(con, "d_ref", lake, debtor_sources, "instrument_ref")
    doc_filter += hidden_type_filter(con)
    _view(con, "d_lot_raw", lake, debtor_sources, "instrument_parcel")
    _parcel_successors(con, lake, link_sources or [])
    _view(con, "o_party", lake, owner_sources, "party")
    _view(con, "o_snap", lake, owner_sources, "owner_snapshot")
    _view(con, "o_parcel", lake, owner_sources, "parcel")
    from equity.matching import refused
    from equity.matching.parcel_crosswalk import d_lot_sql

    # A lien that names an old parcel id (renumbered, split, merged) also names today's, and a
    # number the debt list prints differently from the roll also counts as the roll's
    # (config/parcel_id_rules.yaml). After o_parcel: a printed number already on the roll keeps
    # its own parcel only.
    con.execute(d_lot_sql())
    _view(con, "o_assess", lake, owner_sources, "parcel_assessment")
    from equity.matching.review import street_macro

    street_macro(con)
    con.execute(UNIT_MACRO)
    with step(con, "addresses"):
        con.execute("""
        CREATE TEMP TABLE addr AS
        SELECT DISTINCT address_id,
               CASE WHEN street_norm(line1) <> '' AND zip5 IS NOT NULL
                    THEN street_norm(line1) || '|' || zip5 END AS addr_key,
               CASE WHEN street_norm(line1) <> '' AND city IS NOT NULL
                    THEN street_norm(line1) || '|' || upper(trim(city)) END AS town_key,
               zip5,
               -- The building's address: the street line without a trailing unit
               -- ("12 MAIN ST APT 3B", "12 MAIN ST #3", "... STE 200", "... LOT 14").
               CASE WHEN len(string_split(street_norm(unit_strip(line1)), ' ')) >= 2
                         AND zip5 IS NOT NULL
                    THEN street_norm(unit_strip(line1)) || '|' || zip5 END AS base_key
        FROM addr_all;
        """)
    with step(con, "debtors"):
        con.execute(f"""
        CREATE TEMP TABLE debtors AS
        SELECT DISTINCT p.party_id, p.raw_name, p.party_kind, p.org_name_norm,
               ip.instrument_uid, i.source_id, i.doc_type, i.recorded_on, i.principal_amount,
               EXISTS (SELECT 1 FROM d_ref r WHERE r.to_uid = i.instrument_uid
                       AND r.ref_type = 'releases')
                   OR coalesce(i.doc_type_raw, '') LIKE '%(satisfied)' AS released,
               name_key(p.raw_name) AS name_key, suffix_key(p.raw_name) AS suffix_key,
               a.addr_key, a.town_key, a.zip5
        FROM d_ip ip
        JOIN d_party p ON p.party_id = ip.party_id
        JOIN d_inst i ON i.instrument_uid = ip.instrument_uid
        LEFT JOIN addr a ON a.address_id = p.address_id
        WHERE ip.role = 'debtor' {doc_filter};
        ALTER TABLE debtors ADD COLUMN county VARCHAR;
        -- A lien's county (its jurisdiction, when that is a 5-digit county FIPS).
        UPDATE debtors SET county = i.jurisdiction FROM d_inst i
        WHERE i.instrument_uid = debtors.instrument_uid
          AND regexp_full_match(coalesce(i.jurisdiction, ''), '[0-9]{{5}}');
        -- A court judgment's debtor: 'named' (the judgment names the party as owing it) or
        -- 'cant_tell' (a debtor of its case; the source does not say whom the judgment is
        -- against). NULL for every other debt. See _court_debtors.
        ALTER TABLE debtors ADD COLUMN judgment_debtor VARCHAR;
        """)  # noqa: S608 - doc types come from STATES (repo config), quoted
    with step(con, "owners"):
        con.execute("""
        CREATE TEMP TABLE owners AS
        SELECT DISTINCT p.party_id, p.raw_name, p.party_kind, p.org_name_norm, s.parcel_uid,
               name_key(p.raw_name) AS name_key, suffix_key(p.raw_name) AS suffix_key,
               ma.addr_key AS mail_key, ma.zip5 AS mail_zip,
               sa.addr_key AS situs_key, sa.zip5 AS situs_zip,
               ma.town_key AS mail_town, sa.town_key AS situs_town
        FROM o_snap s
        JOIN o_party p ON p.party_id = s.party_id
        LEFT JOIN o_parcel pc ON pc.parcel_uid = s.parcel_uid
        LEFT JOIN addr ma ON ma.address_id = p.address_id
        LEFT JOIN addr sa ON sa.address_id = pc.situs_address_id;
        ALTER TABLE owners ADD COLUMN owner_basis VARCHAR DEFAULT 'roll';
        ALTER TABLE owners ADD COLUMN owner_seen_on DATE;
        ALTER TABLE owners ADD COLUMN name_variant VARCHAR;
        """)
    if record_owner_sources:
        with step(con, "record owners"):
            _record_owners(con, lake, record_owner_sources)
    if court_sources:
        _court_debtors(con, lake, court_sources)
    if writ_sources:
        _writ_debtors(con, lake, writ_sources)
    with step(con, "refused debtors"):
        refused.refuse(con)
    if out_of_state:
        # Property in other states, and in this one but in no list this run reads: it needs every
        # debtor, and the owner name variants need it.
        from equity.matching import crossstate

        with step(con, "owners elsewhere"):
            crossstate.load(con, out_of_state[0], out_of_state[1], owner_sources)
    with step(con, "owner name variants"):
        _owner_name_variants(con)
    if parcel_on_lien:
        with step(con, "lots"):
            con.execute(LOTS_SQL)
            con.execute(SOLD_LOTS_SQL)
        # A lien that names a parcel but no debtor (Allegheny tax liens, foreclosures) is owed
        # by whoever owns that parcel: one stand-in debtor per parcel, "owner-of:<parcel_uid>".
        # debtor_doc_types limits these too: a recorder index's deeds and trust deeds name a
        # parcel and no debtor, and are not debts. Nor is a parcel sold at a tax sale since: its
        # owner now is the buyer, who owed nothing (sold_lots).
        con.execute(f"""
            INSERT INTO debtors
            SELECT DISTINCT 'owner-of:' || l.parcel_uid, NULL, 'unknown', NULL,
                   i.instrument_uid, i.source_id, i.doc_type, i.recorded_on,
                   i.principal_amount,
                   EXISTS (SELECT 1 FROM d_ref r WHERE r.to_uid = i.instrument_uid
                           AND r.ref_type = 'releases')
                       OR coalesce(i.doc_type_raw, '') LIKE '%(satisfied)',
                   '', '', NULL, NULL, NULL, NULL, NULL
            FROM d_inst i JOIN lots l ON l.instrument_uid = i.instrument_uid
            WHERE i.doc_type <> 'RELEASE' AND NOT EXISTS (
                SELECT 1 FROM d_ip ip WHERE ip.instrument_uid = i.instrument_uid
                  AND ip.role = 'debtor')
              AND NOT EXISTS (
                SELECT 1 FROM sold_lots s WHERE s.parcel_uid = l.parcel_uid
                  AND (s.instrument_uid = i.instrument_uid OR i.recorded_on <= s.sold_on))
              {doc_filter};
        """)  # noqa: S608 - doc types come from STATES (repo config), quoted
    with step(con, "debtor name variants"):
        _debtor_name_variants(con)
    return con


# Owner names from records that are not owner rolls, for parcels whose roll publishes none
# (California counties, Indiana's statewide layer): a deed's grantee, and the 'owner' party of
# a permit, landlord or rental registration or code case, and the borrower of a mortgage (who
# owned the lot when it was recorded). Per parcel only the latest dated
# record counts (all its owner names), and only where no roll owner is known, so a roll owner
# is never displaced. owner_basis says where the name came from: 'deed:<source>',
# 'mortgage:<source>' or 'record:<source>'; owner_seen_on is that record's date.
RECORD_OWNERS_SQL = """
-- Records and rolls often print one parcel number differently ('49-02-19-107-055.000-800'
-- in the roll, '490219107055000800' on a sales form): a record's lot is the roll parcel with
-- the same county and the same letters and digits.
CREATE MACRO parcel_key(u) AS split_part(u, '-', 1) || '-'
    || upper(regexp_replace(substr(u, strpos(u, '-') + 1), '[^0-9A-Za-z]', '', 'g'));
CREATE TEMP TABLE roll_lot AS
SELECT parcel_key(parcel_uid) AS k, min(parcel_uid) AS parcel_uid
FROM o_parcel GROUP BY 1 HAVING count(DISTINCT parcel_uid) = 1;
INSERT INTO owners
WITH named AS (
    SELECT rl.parcel_uid, ip.party_id, i.recorded_on, i.source_id,
           CASE WHEN ip.role = 'grantee' THEN 'deed:'
                WHEN ip.role = 'borrower' THEN 'mortgage:' ELSE 'record:' END || i.source_id
               AS basis
    FROM ro_ip ip
    JOIN ro_inst i ON i.instrument_uid = ip.instrument_uid
    JOIN ro_lot l ON l.instrument_uid = ip.instrument_uid
    JOIN roll_lot rl ON rl.k = parcel_key(l.parcel_uid)
    WHERE (ip.role = 'owner' OR (ip.role = 'grantee' AND i.doc_type = 'DEED')
           -- a mortgage's (trust deed's) borrower owned the lot when it was recorded
           OR (ip.role = 'borrower' AND i.doc_type IN ('MORTGAGE', 'DEED_OF_TRUST')))
      AND i.recorded_on IS NOT NULL
      AND rl.parcel_uid NOT IN (SELECT parcel_uid FROM o_snap)
), latest AS (
    SELECT * FROM named
    QUALIFY recorded_on = max(recorded_on) OVER (PARTITION BY parcel_uid)
)
SELECT DISTINCT p.party_id, p.raw_name, p.party_kind, p.org_name_norm, n.parcel_uid,
       name_key(p.raw_name), suffix_key(p.raw_name),
       ma.addr_key, ma.zip5, sa.addr_key, sa.zip5, ma.town_key, sa.town_key,
       n.basis, n.recorded_on, NULL
FROM latest n
JOIN ro_party p ON p.party_id = n.party_id
LEFT JOIN o_parcel pc ON pc.parcel_uid = n.parcel_uid
LEFT JOIN addr ma ON ma.address_id = p.address_id
LEFT JOIN addr sa ON sa.address_id = pc.situs_address_id;
"""
# A 'record:' or 'mortgage:' owner is who owned the lot on the record's date (a permit, a
# registration, a mortgage); the lot may have been sold since. Its matches stay 'review'
# unless the record is recent.
# TODO(Brandon): confirm the two-year window (deeds are not capped: the latest recorded
# grantee is the owner of record).
RECORD_OWNER_AUTO_DAYS = 730


def _record_owners(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    _view(con, "ro_party", lake, sources, "party")
    _view(con, "ro_ip", lake, sources, "instrument_party")
    _view(con, "ro_inst", lake, sources, "instrument")
    _view(con, "ro_lot_raw", lake, sources, "instrument_parcel")
    con.execute("CREATE TEMP VIEW ro_lot AS SELECT instrument_uid, parcel_uid FROM ro_lot_raw "
                "UNION SELECT l.instrument_uid, s.b FROM ro_lot_raw l "
                "JOIN parcel_succ s ON s.a = l.parcel_uid")  # fmt: skip
    con.execute(RECORD_OWNERS_SQL)


# Owner strings that print several people or a trust ("SMITH JOHN A & JANE B", "JOHN A
# SMITH REVOCABLE TRUST"): each person they name joins the owners as an extra name of the
# same owner party and parcel (equity.matching.names). raw_name stays the printed string;
# name_key is the person's. A joint owner's name is matched like any owner name; a trust's
# settlor or trustee (name_variant 'trust') only reaches review.
VARIANT_MARK = (r"&|\bAND\b|/|;|\bTR\b|\bTRS\b|TRUST|\bTTEES?\b|\bET ?UX\b|\bET ?VIR\b"
                r"|\bESTATE\b|\bEST\b|\bDECEASED\b|\bDECD\b|\bDEC'D\b|\bHEIRS\b")  # fmt: skip
# Alias markers ("JOHN SMITH DBA SMITH PLUMBING", AKA, FKA, NKA, T/A), read after periods
# are dropped (D.B.A. -> DBA).
ALIAS_MARK = (r"\bD ?/? ?B ?/? ?A\b|\b[AFN] ?/? ?K ?/? ?A\b|\bT ?/ ?A\b"
              r"|KNOWN AS|BUSINESS AS|TRADING AS")  # fmt: skip
NAME_MARK = VARIANT_MARK + "|" + ALIAS_MARK


def tenancy_sql(column: str) -> str:
    """SQL for the form of ownership a name column states (equity.matching.names.tenancy_tag),
    as a CASE over the same patterns, strongest first."""
    from equity.matching.names import TENANCY

    whens = " ".join(
        f"WHEN regexp_matches(upper(coalesce({column}, '')), '{pat}') THEN '{tag}'"
        for tag, pat in TENANCY
    )
    return f"(CASE {whens} END)"


def name_variant_table(con: duckdb.DuckDBPyConnection, table: str, names_sql: str) -> None:
    """CREATE TEMP TABLE <table> (raw_name, variant, kind, party_kind, org_name_norm): every
    name inside each string names_sql returns that carries a joint, trust or alias marker
    (equity.matching.names.variant_rows_all), split in Python on every core and loaded back
    through a temporary CSV. A business alias keeps its org name (orgs.classify); other names are
    people. Used for owners, debtors, bankruptcy filers, deed parties and company officers."""
    import csv

    from equity.matching.names import variant_rows_all

    names = [r[0] for r in con.execute(
        f"SELECT DISTINCT raw FROM ({names_sql}) t(raw) "  # noqa: S608 - internal SQL
        "WHERE regexp_matches(upper(replace(coalesce(raw, ''), '.', '')), ?) ORDER BY 1",
        [NAME_MARK]).fetchall()]  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "variants.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["raw_name", "variant", "kind", "party_kind", "org_name_norm"])
            w.writerows(variant_rows_all(names))
        cols = ("{'raw_name': 'VARCHAR', 'variant': 'VARCHAR', 'kind': 'VARCHAR', "
                "'party_kind': 'VARCHAR', 'org_name_norm': 'VARCHAR'}")  # fmt: skip
        sql = (f"CREATE OR REPLACE TEMP TABLE {table} AS SELECT raw_name, variant, kind, "  # noqa: S608
               "party_kind, nullif(org_name_norm, '') AS org_name_norm "
               # csv.writer doubles an embedded quote ('"CHRIS"' -> '""CHRIS""'): say so,
               # rather than let the reader guess the escape from a sample of rows.
               f"FROM read_csv(?, header=true, delim=',', quote='\"', escape='\"', "
               f"columns={cols})")  # fmt: skip
        con.execute(sql, [str(path)])


VARIANT_INSERT_SQL = """
INSERT INTO owners
SELECT DISTINCT o.party_id, o.raw_name, v.party_kind, v.org_name_norm, o.parcel_uid,
       name_key(v.variant), suffix_key(v.variant), o.mail_key, o.mail_zip, o.situs_key,
       o.situs_zip, o.mail_town, o.situs_town, o.owner_basis, o.owner_seen_on, v.kind
FROM owners o JOIN owner_name_variant v ON v.raw_name = o.raw_name
WHERE o.name_variant IS NULL
  AND (v.party_kind = 'org' OR name_words(name_key(v.variant)) >= 2);
"""


def _owner_name_variants(con: duckdb.DuckDBPyConnection) -> None:
    """Owner strings that print several people, a trust or an alias: each name is an extra
    owner row of the same party and parcel."""
    name_variant_table(con, "owner_name_variant",
                       "SELECT raw_name FROM owners WHERE name_variant IS NULL")  # fmt: skip
    con.execute(VARIANT_INSERT_SQL)


# Debtor strings that print aliases or several people ("JOHN SMITH DBA SMITH PLUMBING",
# "JOHN SMITH AKA JACK SMITH", "JOHN & JANE SMITH"): each name joins the debtors as an extra
# row of the same party and instrument (equity.matching.names.debtor_name_variants), so a
# sole proprietor's trade-name lien reaches the person's house and the business's lots. A
# business alias keeps its org name (orgs.classify), so the org rules can meet it.
DEBTOR_VARIANT_INSERT_SQL = """
INSERT INTO debtors (party_id, raw_name, party_kind, org_name_norm, instrument_uid, source_id,
                     doc_type, recorded_on, principal_amount, released, name_key, suffix_key,
                     addr_key, town_key, zip5, county, judgment_debtor, name_variant,
                     variant_name)
SELECT DISTINCT d.party_id, d.raw_name, v.party_kind, v.org_name_norm, d.instrument_uid,
       d.source_id, d.doc_type, d.recorded_on, d.principal_amount, d.released,
       name_key(v.variant), suffix_key(v.variant), d.addr_key, d.town_key, d.zip5, d.county,
       d.judgment_debtor, v.kind, v.variant
FROM debtors d JOIN debtor_name_variant v ON v.raw_name = d.raw_name
WHERE d.name_variant IS NULL
  AND (v.party_kind = 'org' OR name_words(name_key(v.variant)) >= 2);
"""


def _debtor_name_variants(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        "ALTER TABLE debtors ADD COLUMN name_variant VARCHAR;"
        "ALTER TABLE debtors ADD COLUMN variant_name VARCHAR"
    )
    name_variant_table(con, "debtor_name_variant", "SELECT raw_name FROM debtors")
    con.execute(DEBTOR_VARIANT_INSERT_SQL)


def _court_debtors(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """Debtor parties of court judgments in the owners' counties or states (the judgment's
    jurisdiction is a county FIPS when the court record names one, else a state FIPS, as in
    EPA ICIS; state-level debtors can match only by address, never by org_name_county).
    A judgment is owed by the parties it names as owing it (judgment_obligor), judgment_debtor
    'named'; a case with several debtors can hold a judgment against each. Only for a judgment
    whose source names none, its case's debtors owe it, judgment_debtor 'cant_tell': the
    source does not say which of them it is against (never read as "not against them").
    A 'satisfied' or 'vacated' judgment event releases it (a vacated judgment is owed by no one)."""
    _view(con, "c_party", lake, sources, "party")
    _view(con, "c_cp", lake, sources, "case_party")
    _view(con, "c_judg", lake, sources, "judgment")
    _view(con, "c_obl", lake, sources, "judgment_obligor")
    _view(con, "c_event", lake, sources, "judgment_event")
    _view(con, "c_jd", lake, sources, "judgment_detail")
    _view(con, "c_holder", lake, sources, "claim_holder")
    _view(con, "c_case_raw", lake, sources, "court_case")
    con.execute("""
        CREATE TEMP TABLE court_debtor AS
        SELECT DISTINCT judgment_uid, party_id, 'named' AS judgment_debtor FROM c_obl
        WHERE judgment_uid IN (SELECT judgment_uid FROM c_judg)
          -- an obligor row whose party is not in the source names no one
          AND party_id IN (SELECT party_id FROM c_party);
        INSERT INTO court_debtor
        SELECT DISTINCT j.judgment_uid, cp.party_id, 'cant_tell'
        FROM c_judg j
        JOIN c_cp cp ON cp.case_uid = j.case_uid
         AND (cp.role = 'debtor'
              -- A court that records only plaintiff/defendant: for a judgment that runs
              -- against the defendant by its type, the defendants are the debtors.
              OR (cp.role = 'defendant'
                  AND j.judgment_type IN ('default', 'money', 'deficiency', 'consent')
                  AND NOT EXISTS (SELECT 1 FROM c_cp x WHERE x.case_uid = j.case_uid
                                  AND x.role IN ('debtor', 'creditor'))))
        WHERE j.judgment_uid NOT IN (SELECT judgment_uid FROM court_debtor);
    """)
    names = sorted(set(sources) & set(DOCKET_NAME_SOURCES))
    if names:
        _view(con, "c_case", lake, sources, "court_case")
        # The same docket in a docket-name source: its defendants (full names) owe the
        # judgment too. A district court's civil docket number (office, year, number) names
        # one case, so court_id + case_number_norm is the join; the judgment's own parties
        # stay as they are. The docket does not say which defendant the judgment is against.
        con.execute(f"""
            INSERT INTO court_debtor
            SELECT DISTINCT j.judgment_uid, cp.party_id, 'cant_tell'
            FROM c_judg j
            JOIN c_case jc ON jc.case_uid = j.case_uid AND jc.source_id = j.source_id
            JOIN c_case nc ON nc.court_id = jc.court_id
             AND nc.case_number_norm = jc.case_number_norm
             AND nc.source_id IN ({", ".join(_q(s) for s in names)})
             AND nc.source_id <> j.source_id
            JOIN c_cp cp ON cp.case_uid = nc.case_uid AND cp.role IN ('defendant', 'debtor')
            WHERE j.judgment_type IN ('default', 'money', 'deficiency', 'consent');
        """)  # noqa: S608 - source ids come from DOCKET_NAME_SOURCES, quoted
    con.execute("""
        INSERT INTO debtors
        SELECT DISTINCT p.party_id, p.raw_name, p.party_kind, p.org_name_norm,
               j.judgment_uid, j.source_id, 'COURT_JUDGMENT', j.entered_on, j.principal,
               EXISTS (SELECT 1 FROM c_event e WHERE e.judgment_uid = j.judgment_uid
                       AND e.event IN ('satisfied', 'vacated')),
               name_key(p.raw_name), suffix_key(p.raw_name), a.addr_key, a.town_key, a.zip5,
               j.jurisdiction, cd.judgment_debtor
        FROM c_judg j
        JOIN (SELECT judgment_uid, party_id,  -- 'named' wins where a party is both
                     CASE WHEN bool_or(judgment_debtor = 'named') THEN 'named'
                          ELSE 'cant_tell' END AS judgment_debtor
              FROM court_debtor GROUP BY ALL) cd ON cd.judgment_uid = j.judgment_uid
        JOIN c_party p ON p.party_id = cd.party_id
        LEFT JOIN addr a ON a.address_id = p.address_id
        WHERE j.jurisdiction IN (SELECT DISTINCT left(parcel_uid, 5) FROM o_parcel)
           OR j.jurisdiction IN (SELECT DISTINCT left(parcel_uid, 2) FROM o_parcel);
        DROP TABLE court_debtor;
    """)


def _writ_debtors(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """Defendants in cases with an enforcement writ (garnishment) on the docket: a writ issues
    only on a judgment, so each such case is one judgment owed by its defendants. Its amount
    is not published (NULL) and its date is the first writ entry."""
    _view(con, "w_party", lake, sources, "party")
    _view(con, "w_cp", lake, sources, "case_party")
    _view(con, "w_entry", lake, sources, "docket_entry")
    con.execute("""
        INSERT INTO debtors
        SELECT DISTINCT p.party_id, p.raw_name, p.party_kind, p.org_name_norm,
               'writ:' || e.case_uid, e.source_id, 'COURT_JUDGMENT', e.first_on, NULL, false,
               name_key(p.raw_name), suffix_key(p.raw_name), a.addr_key, a.town_key, a.zip5,
               e.jurisdiction, NULL
        FROM (SELECT case_uid, min(source_id) AS source_id,
                     min(jurisdiction) AS jurisdiction, min(entry_date) AS first_on
              FROM w_entry GROUP BY case_uid) e
        JOIN w_cp cp ON cp.case_uid = e.case_uid AND cp.role IN ('defendant', 'debtor')
        JOIN w_party p ON p.party_id = cp.party_id
        LEFT JOIN addr a ON a.address_id = p.address_id;
    """)


# The parcels a lien names: its instrument_parcel rows, plus, for a lien whose 'CITED
# PROPERTY' party (role 'other') carries the cited property's address (code charges that
# give an address but no parcel id), the one owner parcel whose situs address has the same
# street line and ZIP, or street line and town. An address shared by several parcels
# (condos, multi-lot sites) is ambiguous and names none.
LOTS_SQL = """
CREATE TEMP TABLE lots AS
SELECT DISTINCT instrument_uid, parcel_uid FROM d_lot
UNION
SELECT instrument_uid, any_value(parcel_uid) FROM (
    -- One equality join per key: an OR of the two would compare every pair of addresses.
    WITH cited AS (
        SELECT DISTINCT ip.instrument_uid, a.addr_key, a.town_key
        FROM d_ip ip
        JOIN d_party p ON p.party_id = ip.party_id
        JOIN addr a ON a.address_id = p.address_id
        WHERE ip.role = 'other' AND p.raw_name = 'CITED PROPERTY'
    ), same_place AS (
        SELECT c.instrument_uid, sa.address_id FROM cited c JOIN addr sa ON sa.addr_key = c.addr_key
        UNION
        SELECT c.instrument_uid, sa.address_id FROM cited c JOIN addr sa ON sa.town_key = c.town_key
    )
    SELECT DISTINCT sp.instrument_uid, pc.parcel_uid
    FROM same_place sp JOIN o_parcel pc ON pc.situs_address_id = sp.address_id)
GROUP BY instrument_uid HAVING count(*) = 1;
"""
COURT_COUNTY_SQL = """
INSERT INTO candidates
SELECT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, 'org_name_county',
       d.org_name_norm
FROM debtors d JOIN owners o ON o.org_name_norm = d.org_name_norm
WHERE d.county IS NOT NULL AND d.party_kind = 'org' AND o.party_kind = 'org'
  AND d.org_name_norm <> '' AND left(o.parcel_uid, 5) = d.county;
"""
MATCH_SQL = """
CREATE TEMP TABLE candidates AS
SELECT d.party_id AS debtor_party_id, d.instrument_uid, o.party_id AS owner_party_id,
       o.parcel_uid, 'person_name_address' AS rule_id, d.name_key AS key
FROM debtors d JOIN owners o ON o.name_key = d.name_key
WHERE d.party_kind <> 'org' AND o.party_kind <> 'org' AND name_words(d.name_key) >= 2
  AND NOT suffix_conflict(d.suffix_key, o.suffix_key)
  AND d.addr_key IS NOT NULL AND d.addr_key IN (o.mail_key, o.situs_key)
UNION ALL
SELECT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, 'org_name_address', d.org_name_norm
FROM debtors d JOIN owners o ON o.org_name_norm = d.org_name_norm
WHERE d.party_kind = 'org' AND o.party_kind = 'org' AND d.org_name_norm <> ''
  AND d.addr_key IS NOT NULL AND d.addr_key IN (o.mail_key, o.situs_key)
UNION ALL
SELECT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, 'org_name_zip', d.org_name_norm
FROM debtors d JOIN owners o ON o.org_name_norm = d.org_name_norm
WHERE d.party_kind = 'org' AND o.party_kind = 'org' AND d.org_name_norm <> ''
  AND d.zip5 IS NOT NULL AND d.zip5 IN (o.mail_zip, o.situs_zip)
UNION ALL
SELECT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, 'person_name_zip', d.name_key
FROM debtors d JOIN owners o ON o.name_key = d.name_key
WHERE d.party_kind <> 'org' AND o.party_kind <> 'org' AND name_words(d.name_key) >= 2
  AND NOT suffix_conflict(d.suffix_key, o.suffix_key)
  AND d.zip5 IS NOT NULL AND d.zip5 IN (o.mail_zip, o.situs_zip);
"""
# One row per person or business behind the debtor parties: every source loads one party per
# lien, so the same debtor appears once per ticket, warrant or judgment. Which parties are one
# person is decided in equity.matching.identity. Parcel value is counted once per distinct parcel.
PEOPLE_SUMMARY_SQL = """
-- party -> person (a split party maps to each of its people).
CREATE TEMP TABLE person_of AS
SELECT DISTINCT s.party_id, so.person_id
FROM subject_of so JOIN subjects s USING (subject);
CREATE TEMP TABLE people AS
WITH j AS (
    SELECT so.person_id, d.instrument_uid, min(d.source_id) AS source_id,
           min(d.doc_type) AS doc_type, bool_or(d.released) AS released,
           min(d.principal_amount) AS amount,
           min(coalesce(s.name, d.raw_name)) AS raw_name
    FROM debtors d JOIN subjects s ON s.party_id = d.party_id
    JOIN subject_of so ON so.subject = s.subject
    GROUP BY so.person_id, d.instrument_uid
), named AS (  -- the name on most of the person's debts; a tie: the first in letter order
    SELECT person_id, arg_min(raw_name, (-n, raw_name)) AS name
    FROM (SELECT person_id, raw_name, count(*) AS n FROM j WHERE raw_name IS NOT NULL
          GROUP BY ALL)
    GROUP BY person_id
), lots AS (
    SELECT DISTINCT so.person_id, m.parcel_uid
    FROM match_subject m JOIN subject_of so ON so.subject = m.subject
    WHERE m.decision = 'auto'
)
SELECT j.person_id, min(nm.name) AS name,
       count(*) FILTER (WHERE j.doc_type <> 'LIS_PENDENS') AS judgments_and_liens,
       count(*) FILTER (WHERE j.doc_type <> 'LIS_PENDENS' AND NOT j.released) AS open_count,
       sum(CASE WHEN NOT j.released AND j.doc_type <> 'LIS_PENDENS' THEN j.amount END)
           AS open_amount,
       count(*) FILTER (WHERE j.doc_type = 'LIS_PENDENS') AS foreclosure_filings,
       -- Claims only: compiled lists, loan records and court-case filings are pointers or
       -- signals and never count toward debt totals (docs/definitions.md "Debt kinds").
       count(*) FILTER (WHERE j.doc_type <> 'LIS_PENDENS' AND NOT j.released
                        AND coalesce(f.legal_form, '') NOT IN ({signal_forms}))
           AS open_claim_count,
       sum(CASE WHEN NOT j.released AND j.doc_type <> 'LIS_PENDENS'
                     AND coalesce(f.legal_form, '') NOT IN ({signal_forms})
                THEN j.amount END) AS open_claim_amount,
       count(*) FILTER (WHERE NOT j.released AND f.legal_form IN ({signal_forms}))
           AS open_signal_count,
       list_sort(list_distinct(list(j.source_id))) AS sources,
       list_sort(list_distinct(list(coalesce(k.kind, 'unlabeled')))) AS debt_kinds,
       (SELECT count(*) FROM lots l WHERE l.person_id = j.person_id) AS parcels,
       (SELECT sum(v.value) FROM lots l JOIN parcel_value v ON v.parcel_uid = l.parcel_uid
        WHERE l.person_id = j.person_id) AS parcel_value
FROM j LEFT JOIN named nm ON nm.person_id = j.person_id
LEFT JOIN debt_kind k ON k.source_id = j.source_id
LEFT JOIN debt_form f ON f.source_id = j.source_id GROUP BY j.person_id;
"""
# One row per debt of the run (lis pendens excepted, as in the people totals): what it is, its
# date and amount, whether a release or satisfaction was found, whether it is a claim or only a
# signal (compiled list, loan record, court-case filing), and the people it names.
CLAIMS_SQL = """
CREATE TEMP TABLE claims AS
SELECT d.instrument_uid AS claim_uid,
       CASE WHEN bool_or(d.doc_type = 'COURT_JUDGMENT') THEN 'judgment' ELSE 'instrument' END
           AS claim_kind,
       min(d.source_id) AS source_id, any_value(k.kind) AS debt_kind,
       any_value(f.legal_form) AS legal_form,
       coalesce(any_value(f.legal_form), '') NOT IN ({signal_forms}) AS is_claim,
       min(d.recorded_on) AS claim_on, any_value(d.principal_amount) AS amount,
       bool_or(d.released) AS released, NULL::VARCHAR AS payoffs,  -- equity.matching.payoffs
       list(DISTINCT d.party_id ORDER BY d.party_id)
           FILTER (WHERE NOT starts_with(d.party_id, 'owner-of:')) AS debtor_party_ids,
       list(DISTINCT po.person_id ORDER BY po.person_id)
           FILTER (WHERE po.person_id IS NOT NULL) AS person_ids,
       any_value(cc.creditor_party_ids) AS creditor_party_ids,
       any_value(cc.creditor_names) AS creditor_names,
       any_value(jd.entry_method) AS entry_method,
       any_value(jd.defendant_represented) AS defendant_represented,
       any_value(jd.court_level) AS court_level,
       any_value(jd.service_method) AS service_method, any_value(jd.served_on) AS served_on,
       any_value(jd.defendant_appeared) AS defendant_appeared,
       any_value(cs.case_type) AS case_type, any_value(cs.nature_of_suit) AS nature_of_suit,
       list(DISTINCT coalesce(d.party_kind, 'unknown') ORDER BY coalesce(d.party_kind, 'unknown'))
           FILTER (WHERE NOT starts_with(d.party_id, 'owner-of:')) AS debtor_party_kinds,
       any_value(cc.creditor_has_org) AS creditor_has_org,
       any_value(ca.attorney_names) AS attorney_names,
       CASE WHEN bool_or(d.judgment_debtor = 'cant_tell') THEN 'cant_tell'
            WHEN bool_or(d.judgment_debtor = 'named') THEN 'named' END AS judgment_debtor
FROM debtors d LEFT JOIN debt_kind k ON k.source_id = d.source_id
LEFT JOIN claim_detail jd ON jd.claim_uid = d.instrument_uid
LEFT JOIN claim_case cs ON cs.claim_uid = d.instrument_uid
LEFT JOIN claim_attorney ca ON ca.claim_uid = d.instrument_uid
LEFT JOIN debt_form f ON f.source_id = d.source_id
LEFT JOIN person_of po ON po.party_id = d.party_id
LEFT JOIN (SELECT claim_uid, list(DISTINCT party_id ORDER BY party_id) AS creditor_party_ids,
                  list(DISTINCT raw_name ORDER BY raw_name)
                      FILTER (WHERE raw_name IS NOT NULL) AS creditor_names,
                  bool_or(org IS NOT NULL) AS creditor_has_org
           FROM claim_creditor GROUP BY claim_uid) cc ON cc.claim_uid = d.instrument_uid
WHERE coalesce(d.doc_type, '') <> 'LIS_PENDENS'
GROUP BY d.instrument_uid;
"""
# The creditor of record on each debt: the parties a recorded lien names as creditor; for a
# court judgment, the case's creditors, or, in a court that records only plaintiff and
# defendant, the plaintiffs of a judgment that runs against the defendant by its type (the
# same rule that makes the defendants its debtors). Assignments are not read here.
CREDITOR_SQL = """
CREATE OR REPLACE TEMP TABLE claim_creditor AS
SELECT DISTINCT ip.instrument_uid AS claim_uid, ip.party_id, p.raw_name,
       nullif(p.org_name_norm, '') AS org
FROM d_ip ip LEFT JOIN d_party p ON p.party_id = ip.party_id
WHERE ip.role = 'creditor'
  AND ip.instrument_uid IN (SELECT instrument_uid FROM debtors);
"""
COURT_CREDITOR_SQL = """
INSERT INTO claim_creditor
SELECT DISTINCT j.judgment_uid, p.party_id, p.raw_name, nullif(p.org_name_norm, '')
FROM c_judg j
JOIN c_cp cp ON cp.case_uid = j.case_uid
 AND (cp.role = 'creditor'
      OR (cp.role = 'plaintiff'
          AND j.judgment_type IN ('default', 'money', 'deficiency', 'consent')
          AND NOT EXISTS (SELECT 1 FROM c_cp x WHERE x.case_uid = j.case_uid
                          AND x.role IN ('debtor', 'creditor'))))
JOIN c_party p ON p.party_id = cp.party_id
WHERE j.judgment_uid IN (SELECT instrument_uid FROM debtors);
"""
# How a court judgment was entered (default, consent, trial ...), whether the defendant had
# a lawyer, and how and when the defendant was served and whether they appeared, where the
# court source loads judgment_detail. A service method is kept only when every row of the
# judgment states the same one; the service date is the earliest stated.
CLAIM_DETAIL_SQL = """
INSERT INTO claim_detail
SELECT judgment_uid, min(entry_method), bool_and(defendant_represented), min(court_level),
       CASE WHEN count(DISTINCT service_method) = 1 THEN min(service_method) END,
       min(served_on), bool_and(defendant_appeared)
FROM c_jd
WHERE judgment_uid IN (SELECT instrument_uid FROM debtors)
GROUP BY judgment_uid;
"""
# A court judgment's case type and nature of suit as the court source prints them (raw: the
# commercial / consumer split is a saved search over these, never a stored label).
CLAIM_CASE_SQL = """
INSERT INTO claim_case
SELECT j.judgment_uid, min(c.case_type), min(c.nature_of_suit)
FROM c_judg j JOIN c_case_raw c ON c.case_uid = j.case_uid AND c.source_id = j.source_id
WHERE j.judgment_uid IN (SELECT instrument_uid FROM debtors)
GROUP BY j.judgment_uid;
"""
# The creditor's attorney of record on a court judgment, where the court source names one
# (claim_holder.attorney_party_id).
CLAIM_ATTORNEY_SQL = """
INSERT INTO claim_attorney
SELECT h.claim_uid, list(DISTINCT p.raw_name ORDER BY p.raw_name)
FROM c_holder h JOIN c_party p ON p.party_id = h.attorney_party_id
WHERE h.claim_uid IN (SELECT instrument_uid FROM debtors) AND p.raw_name IS NOT NULL
GROUP BY h.claim_uid;
"""
WRIT_CREDITOR_SQL = """
INSERT INTO claim_creditor
SELECT DISTINCT 'writ:' || cp.case_uid, p.party_id, p.raw_name, nullif(p.org_name_norm, '')
FROM w_cp cp JOIN w_party p ON p.party_id = cp.party_id
WHERE cp.role IN ('creditor', 'plaintiff')
  AND 'writ:' || cp.case_uid IN (SELECT instrument_uid FROM debtors);
"""
# A tax sale result list prints what happened to each parcel. These two took it from the owner
# who owed the tax: "Upset tax sale, sold", "Judicial tax sale, taken by a land bank". Not
# "no bid", "not sold", "removed", "continued" or "sale fell through".
SOLD_AT_TAX_SALE = r"(?i)\btax sale, (sold|taken by a land bank)$"
SOLD_LOTS_SQL = f"""
CREATE TEMP TABLE sold_lots AS
SELECT l.parcel_uid, i.instrument_uid, i.recorded_on AS sold_on
FROM d_inst i JOIN lots l ON l.instrument_uid = i.instrument_uid
WHERE regexp_matches(coalesce(i.doc_type_raw, ''), '{SOLD_AT_TAX_SALE}');
"""  # noqa: S608 - fixed text
# After such a sale the lien's own parcel says who owed the tax, not who owns it: the sold debt's
# matches to that parcel, and those of older liens that only name the parcel, are for a person
# to check. A debtor who bought the parcel back is still found, as a review match.
SOLD_LOTS_REVIEW_SQL = """
ALTER TABLE matches ADD COLUMN sold_at_tax_sale_on DATE;
UPDATE matches SET sold_at_tax_sale_on = s.sold_on, decision = 'review', corroborated_by = NULL
FROM (
    SELECT m.debtor_party_id, m.instrument_uid, m.parcel_uid, max(s.sold_on) AS sold_on
    FROM matches m JOIN sold_lots s ON s.parcel_uid = m.parcel_uid
    LEFT JOIN d_inst i ON i.instrument_uid = m.instrument_uid
    WHERE s.instrument_uid = m.instrument_uid
       OR (m.rule_id = 'lien_names_parcel' AND i.recorded_on <= s.sold_on)
    GROUP BY ALL
) s
WHERE s.debtor_party_id = matches.debtor_party_id AND s.instrument_uid = matches.instrument_uid
  AND s.parcel_uid = matches.parcel_uid;
"""
PARCEL_ON_LIEN_SQL = """
INSERT INTO candidates
SELECT DISTINCT d.party_id, d.instrument_uid, NULL, l.parcel_uid, 'lien_names_parcel',
       l.parcel_uid
FROM debtors d JOIN lots l ON l.instrument_uid = d.instrument_uid
WHERE l.parcel_uid IN (SELECT parcel_uid FROM o_parcel)
  AND (NOT starts_with(d.party_id, 'owner-of:') OR d.party_id = 'owner-of:' || l.parcel_uid);
"""
# Words that say what kind of name it is, not whose: they never make two names one party's.
ROLL_GENERIC = (*STOP, "TRUST", "TRUSTS", "TRUSTEES", "TTEES", "TRS", "REVOCABLE", "REV",
                "IRREVOCABLE", "LIVING", "FAMILY", "ESTATE", "EST", "HEIRS", "DECEASED", "DECD",
                "ETUX", "UX", "ETVIR", "VIR", "LLC", "INC", "CORP", "CORPORATION", "COMPANY",
                "LP", "LLP", "LTD", "PC", "PLLC", "NA", "LIMITED", "PROPERTIES", "PROPERTY",
                "GROUP", "HOLDINGS", "HOLDING", "INVESTMENTS", "INVESTMENT", "REALTY", "REAL",
                "MANAGEMENT", "ENTERPRISES", "ASSOCIATES", "PARTNERS", "PARTNERSHIP", "VENTURES",
                "DEVELOPMENT", "CAPITAL", "SERVICES", "HOMES")  # fmt: skip
# A debt that names its parcel (lien_names_parcel) is matched to it with no name check. Is
# its debtor one of the parcel's owners on the roll now? matches.debtor_on_roll:
#   true   some owner name (each joint owner alone, not the string that prints them all) shares
#          two of the debtor's words, with nicknames read as formal names; or the debtor has
#          one such word (a company's, or a person's with an initial), the owner shares it, and
#          an initial on one side is the first letter of a word on the other, or both are a
#          surname and initials and an initial is the same ("TESTOWNER A M" / "TESTOWNER A")
#   false  every owner name is told apart from the debtor's: it shares too few words, a person
#          owner's JR / SR differs, or it is a company's name with no word to compare against a
#          person's name of two words or more (or the reverse). A surname one letter off is told
#          apart too: without a list of given names, a sibling one letter off (FRANCIS /
#          FRANCES) could not be.
#   NULL   the owner-of: stand-in, a debtor with no word to compare, a bare surname (no
#          initial) the owner shares, a parcel with no owner names, or an owner name that
#          can't be told apart and none that matches
# Words are of two letters or more and not ROLL_GENERIC (THE, TRUST, ESTATE, LLC, ...).
# false makes the match review, not auto: the property has likely changed hands since the
# list was made, and a tax debt can still sit on it.
OWNER_ON_ROLL_SQL = """
CREATE OR REPLACE TEMP MACRO roll_words(n) AS list_distinct(list_filter(string_split(trim(
    regexp_replace(upper(coalesce(n, '')), '[^A-Z0-9]+', ' ', 'g')), ' '),
    lambda w: length(w) >= 2 AND w NOT IN ({generic})));
CREATE OR REPLACE TEMP MACRO roll_initials(k) AS list_distinct(list_filter(
    string_split(coalesce(k, ''), ' '), lambda w: length(w) = 1));
CREATE OR REPLACE TEMP MACRO roll_firsts(ws, drop_) AS list_transform(
    list_filter(ws, lambda w: NOT list_contains(drop_, w)), lambda w: left(w, 1));
ALTER TABLE matches ADD COLUMN debtor_on_roll BOOLEAN;
CREATE TEMP TABLE onroll_lot AS
SELECT DISTINCT debtor_party_id, instrument_uid, parcel_uid FROM matches
WHERE rule_id = 'lien_names_parcel' AND NOT starts_with(debtor_party_id, 'owner-of:');
CREATE TEMP TABLE onroll_d AS
SELECT DISTINCT l.debtor_party_id, l.instrument_uid, l.parcel_uid,
       d.party_kind = 'org' AS org, coalesce(d.suffix_key, '') AS sfx,
       roll_words(CASE WHEN d.party_kind = 'org'
                       THEN coalesce(nullif(d.org_name_norm, ''), d.raw_name)
                       ELSE nick_key(d.name_key) END) AS w,
       CASE WHEN d.party_kind = 'org' THEN []::VARCHAR[]
            ELSE roll_initials(d.name_key) END AS i
FROM onroll_lot l JOIN debtors d ON d.party_id = l.debtor_party_id
 AND d.instrument_uid = l.instrument_uid
WHERE NOT (d.name_variant IS NULL AND EXISTS (
    SELECT 1 FROM debtors x WHERE x.party_id = d.party_id
      AND x.instrument_uid = d.instrument_uid AND x.name_variant = 'joint'));
CREATE TEMP TABLE onroll_o AS
SELECT DISTINCT o.parcel_uid, o.party_kind = 'org' AS org, coalesce(o.suffix_key, '') AS sfx,
       roll_words(CASE WHEN o.party_kind = 'org'
                       THEN coalesce(nullif(o.org_name_norm, ''), o.raw_name)
                       ELSE nick_key(o.name_key) END) AS w,
       CASE WHEN o.party_kind = 'org' THEN []::VARCHAR[]
            ELSE roll_initials(o.name_key) END AS i
FROM owners o
WHERE o.parcel_uid IN (SELECT parcel_uid FROM onroll_lot)
  AND NOT (o.name_variant IS NULL AND EXISTS (
    SELECT 1 FROM owners x WHERE x.party_id = o.party_id AND x.parcel_uid = o.parcel_uid
      AND x.name_variant = 'joint'));
UPDATE matches SET debtor_on_roll = r.on_roll
FROM (
    SELECT debtor_party_id, instrument_uid, parcel_uid,
           -- an owner name that can't be told apart leaves it undecided, not false
           CASE WHEN bool_or(v) THEN true WHEN bool_or(v IS NULL) THEN NULL ELSE false END
               AS on_roll
    FROM (
        SELECT d.debtor_party_id, d.instrument_uid, d.parcel_uid,
               CASE WHEN len(d.w) = 0 OR len(o.w) = 0 THEN
                        -- a person's name (two words or more) is not a company's with none
                        CASE WHEN o.org AND NOT d.org AND len(d.w) >= 2 THEN false
                             WHEN d.org AND NOT o.org AND len(o.w) >= 2 THEN false END
                    WHEN NOT d.org AND NOT o.org AND suffix_conflict(d.sfx, o.sfx) THEN false
                    WHEN len(list_intersect(d.w, o.w)) >= 2 THEN true
                    WHEN len(list_intersect(d.w, o.w)) = 0 THEN false
                    WHEN len(d.w) >= 2 AND len(o.w) >= 2 THEN false
                    WHEN d.org THEN len(d.w) = 1
                    WHEN len(d.w) = 1 AND len(o.w) = 1 THEN CASE
                         WHEN len(d.i) = 0 OR len(o.i) = 0 THEN NULL
                         ELSE len(list_intersect(d.i, o.i)) > 0 END
                    WHEN len(d.w) = 1 AND len(list_intersect(
                             d.i, roll_firsts(o.w, d.w))) > 0 THEN true
                    WHEN len(o.w) = 1 AND len(list_intersect(
                             o.i, roll_firsts(d.w, o.w))) > 0 THEN true
                    WHEN len(d.w) = 1 AND len(d.i) = 0 THEN NULL
                    ELSE false END AS v
        FROM onroll_d d JOIN onroll_o o ON o.parcel_uid = d.parcel_uid
    ) GROUP BY ALL
) r
WHERE r.debtor_party_id = matches.debtor_party_id
  AND r.instrument_uid = matches.instrument_uid AND r.parcel_uid = matches.parcel_uid
  AND matches.rule_id = 'lien_names_parcel';
UPDATE matches SET decision = 'review', corroborated_by = NULL
WHERE rule_id = 'lien_names_parcel' AND decision = 'auto' AND NOT debtor_on_roll;
DROP TABLE onroll_lot; DROP TABLE onroll_d; DROP TABLE onroll_o;
"""
# Every address and the addresses it counts as: itself, and, for a unit, its building
# without the unit ("12 MAIN ST APT 3" <-> "12 MAIN ST"; two different units never pair).
# Every address rule below joins through addr_alias, so a unit never hides a match.
ADDR_ALIAS_SQL = """
CREATE TEMP TABLE addr_base AS
SELECT addr_key, min(base_key) AS base_key FROM addr
WHERE addr_key IS NOT NULL AND base_key IS NOT NULL GROUP BY addr_key;
CREATE TEMP TABLE unit_pair AS
WITH u AS (SELECT addr_key, base_key FROM addr_base WHERE base_key <> addr_key)
SELECT addr_key AS a, base_key AS b FROM u UNION SELECT base_key, addr_key FROM u;
CREATE TEMP TABLE addr_alias AS
SELECT DISTINCT addr_key AS k, addr_key AS k2 FROM addr WHERE addr_key IS NOT NULL
UNION SELECT a, b FROM unit_pair;
"""
NAMES_AT_ADDRESS_SQL = """
CREATE TEMP TABLE debtor_name_at AS
SELECT DISTINCT d.addr_key, d.name_key, d.suffix_key, aa.k2 AS place
FROM debtors d JOIN addr_alias aa ON aa.k = d.addr_key
WHERE d.party_kind <> 'org' AND name_words(d.name_key) >= 2;
-- Owners at an address where a debtor is (all of Florida's took 8 GB).
CREATE TEMP TABLE o_by_addr AS
WITH place AS MATERIALIZED (SELECT DISTINCT place FROM debtor_name_at)
SELECT party_id, parcel_uid, name_key, suffix_key, mail_key AS k FROM owners
WHERE party_kind <> 'org' AND mail_key IN (SELECT place FROM place) AND name_words(name_key) >= 2
UNION
SELECT party_id, parcel_uid, name_key, suffix_key, situs_key FROM owners
WHERE party_kind <> 'org' AND situs_key IN (SELECT place FROM place) AND name_words(name_key) >= 2;
-- Every two different person names, a debtor's and an owner's, found at one address (or its
-- building), once each however many liens and lots they stand for. The rules below compare
-- names only here. Joined to the debtors themselves, a rule that also asks for equal word
-- counts let the planner join every debtor to every owner on that count before looking at
-- the address: hours for a state with a few thousand real pairs (run 50778706763).
CREATE TEMP TABLE addr_names AS
SELECT DISTINCT d.addr_key AS d_addr, d.name_key AS d_name, d.suffix_key AS d_suffix,
       o.k AS o_addr, o.name_key AS o_name, o.suffix_key AS o_suffix,
       suffix_conflict(d.suffix_key, o.suffix_key) AS suffixes_differ
FROM debtor_name_at d
JOIN (SELECT DISTINCT k, name_key, suffix_key FROM o_by_addr) o ON o.k = d.place
WHERE d.name_key <> o.name_key;
DROP TABLE debtor_name_at;
"""


def _near_name_sql(rule: str, same: str) -> str:
    """SQL adding a rule's candidates: debtors and owners at one address whose names (d_name,
    o_name of addr_names) meet the condition `same` and whose suffixes do not conflict."""
    return f"""
INSERT INTO candidates
WITH n AS MATERIALIZED (
    SELECT * FROM addr_names WHERE NOT suffixes_differ AND {same.strip()}
)
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, '{rule}', d.name_key
FROM n JOIN debtors d ON d.addr_key = n.d_addr AND d.name_key = n.d_name
                     AND d.suffix_key = n.d_suffix
JOIN o_by_addr o ON o.k = n.o_addr AND o.name_key = n.o_name AND o.suffix_key = n.o_suffix
WHERE d.party_kind <> 'org';
"""  # noqa: S608 - rule names and conditions are constants


# One name key is the other plus exactly one single-letter word (a middle initial).
INITIAL_RULE_SQL = _near_name_sql(
    "person_name_initial_address",
    """
    abs(name_words(d_name) - name_words(o_name)) = 1
    AND (list_has_all(string_split(o_name, ' '), string_split(d_name, ' '))
         OR list_has_all(string_split(d_name, ' '), string_split(o_name, ' ')))
    AND length(list_filter(
        string_split(CASE WHEN name_words(o_name) > name_words(d_name)
                          THEN o_name ELSE d_name END, ' '),
        lambda w: NOT list_contains(string_split(CASE WHEN name_words(o_name) >
            name_words(d_name) THEN d_name ELSE o_name END, ' '), w))[1]) = 1
""",
)
# Same name, and one address is the other without its unit ("12 MAIN ST APT 3" on the lien,
# "12 MAIN ST" on the roll, or the reverse). Two different units of one building never pair.
UNIT_SQL = """
INSERT INTO candidates
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid,
       'person_name_address_unit', d.name_key
FROM debtors d JOIN unit_pair u ON u.a = d.addr_key
JOIN owners o ON o.name_key = d.name_key AND u.b IN (o.mail_key, o.situs_key)
WHERE d.party_kind <> 'org' AND o.party_kind <> 'org' AND name_words(d.name_key) >= 2
  AND NOT suffix_conflict(d.suffix_key, o.suffix_key)
UNION ALL
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid,
       'org_name_address_unit', d.org_name_norm
FROM debtors d JOIN unit_pair u ON u.a = d.addr_key
JOIN owners o ON o.org_name_norm = d.org_name_norm AND u.b IN (o.mail_key, o.situs_key)
WHERE d.party_kind = 'org' AND o.party_kind = 'org' AND d.org_name_norm <> '';
"""
# Same address, and the same name once nicknames are read as formal names (o_by_addr is
# NAMES_AT_ADDRESS_SQL's owners-by-address table).
NICK_SQL = _near_name_sql(
    "person_nickname_address",
    """
    nick_key(d_name) = nick_key(o_name)
""",
)

# Same address, the same number of name words, and exactly one word on each side differs
# from the other by one edit. Both words at least 3 letters, the words they share include a
# full word (not only initials), and not two real first names (first_names table).
TYPO_SQL = _near_name_sql(
    "person_name_typo_address",
    """
    name_typo(d_name, o_name)
    AND NOT two_first_names(name_only(d_name, o_name)[1], name_only(o_name, d_name)[1])
""",
)
# Same address; one name is the other plus one full word (a middle name, a second surname),
# or the two differ only in a middle initial against a middle name that starts with it.
MIDDLE_SQL = _near_name_sql(
    "person_middle_name_address",
    """
    name_words(o_name) >= 2 AND (
    -- one extra full word on one side, every other word shared
    (abs(name_words(d_name) - name_words(o_name)) = 1
     AND least(name_words(d_name), name_words(o_name)) >= 2
     AND ((len(name_only(d_name, o_name)) = 0
           AND len(name_only(o_name, d_name)) = 1
           AND length(name_only(o_name, d_name)[1]) >= 2)
          OR (len(name_only(o_name, d_name)) = 0
              AND len(name_only(d_name, o_name)) = 1
              AND length(name_only(d_name, o_name)[1]) >= 2)))
    -- an initial against a full word that starts with it
    OR (name_words(d_name) = name_words(o_name)
        AND len(name_only(d_name, o_name)) = 1
        AND len(name_only(o_name, d_name)) = 1
        AND least(length(name_only(d_name, o_name)[1]),
                  length(name_only(o_name, d_name)[1])) = 1
        AND greatest(length(name_only(d_name, o_name)[1]),
                     length(name_only(o_name, d_name)[1])) >= 2
        AND left(name_only(d_name, o_name)[1], 1)
            = left(name_only(o_name, d_name)[1], 1)))
""",
)
# Same address and the same letters once spaces are dropped (name keys keep apostrophes as
# word breaks: O'BRIEN is "O BRIEN"; a source that prints OBRIEN, DELACRUZ or MCDONALD is
# the same name).
SPACING_SQL = _near_name_sql(
    "person_name_spacing_address",
    """
    name_words(d_name) <> name_words(o_name)
    AND list_sort(string_split(replace(d_name, ' ', ''), ''))
        = list_sort(string_split(replace(o_name, ' ', ''), ''))
""",
)


# Every name rule at once: loose_letters(k) is the sorted letters of a name key's full words
# (2+ letters) with nicknames read as formal names, loose_letters_all(k) the same with every
# word (an O of O BRIEN is a letter of the surname, not an initial); initials(k) its
# single-letter words.
LOOSE_SQL = """
CREATE OR REPLACE MACRO initials(k) AS list_sort(list_filter(string_split(k, ' '),
    lambda w: length(w) = 1));
CREATE OR REPLACE MACRO loose_letters(k) AS array_to_string(list_sort(string_split(
    array_to_string(list_filter(string_split(nick_key(k), ' '), lambda w: length(w) >= 2), ''),
    '')), '');
CREATE OR REPLACE MACRO loose_letters_all(k) AS array_to_string(list_sort(string_split(
    replace(nick_key(k), ' ', ''), '')), '');
""" + _near_name_sql(
    "person_loose_name_address",
    """
    len(list_filter(string_split(d_name, ' '), lambda w: length(w) >= 2)) >= 2
  AND len(list_filter(string_split(o_name, ' '), lambda w: length(w) >= 2)) >= 2
  AND (loose_letters(d_name) = loose_letters(o_name)
       OR loose_letters_all(d_name) = loose_letters_all(o_name))
  AND (len(initials(d_name)) = 0 OR len(initials(o_name)) = 0
       OR initials(d_name) = initials(o_name))
""",
)


NAME_CHANGE_SQL = _near_name_sql(
    "person_name_change_address",
    """
    name_words(d_name) = name_words(o_name)
  AND len(name_only(d_name, o_name)) = 1 AND len(name_only(o_name, d_name)) = 1
  AND length(name_only(d_name, o_name)[1]) >= 2
  AND length(name_only(o_name, d_name)[1]) >= 2
  AND damerau_levenshtein(name_only(d_name, o_name)[1],
                          name_only(o_name, d_name)[1]) > 1
  AND NOT (name_only(d_name, o_name)[1] IN (SELECT name FROM first_names)
           AND name_only(o_name, d_name)[1] IN (SELECT name FROM first_names))
  -- the shared words hold the first name, not only a surname (JACKSON) that is one too
  AND EXISTS (SELECT 1 FROM unnest(string_split(d_name, ' ')) t(w)
              WHERE list_contains(string_split(o_name, ' '), t.w)
                AND t.w IN (SELECT name FROM first_names WHERE NOT mostly_surname))
  AND nick_key(d_name) <> nick_key(o_name)
""",
)


def first_names(con: duckdb.DuckDBPyConnection) -> None:
    """first_names(name, mostly_surname): every first name in the 1990 Census lists
    (data/first_names_1990.txt), and whether it is more often a surname, like JACKSON
    (data/surnames_1990.txt)."""
    data = Path(__file__).parent / "data"
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE first_names AS
        SELECT DISTINCT name, name IN (
            SELECT name FROM read_csv(?, header=false, comment='#',
                                      columns={'name': 'VARCHAR'})) AS mostly_surname
        FROM read_csv(?, header=false, comment='#', columns={'name': 'VARCHAR'})
        """,
        [str(data / "surnames_1990.txt"), str(data / "first_names_1990.txt")],
    )
    # name_only(a, b): the words of name key a that are not in b. name_typo(a, b): the same
    # number of words, exactly one differing word on each side, those two words at least 3
    # letters and one edit apart (added, dropped, changed or two swapped), and a shared word
    # of at least 2 letters (not only initials). The caller rules out two real first names.
    from equity.matching.nicknames import SAME_NAME_PAIRS

    con.execute("CREATE OR REPLACE TEMP TABLE same_name_pairs (a VARCHAR, b VARCHAR)")
    con.executemany("INSERT INTO same_name_pairs VALUES (?, ?)",
                    [p for a, b in SAME_NAME_PAIRS for p in ((a, b), (b, a))])  # fmt: skip
    # two_first_names(x, y): both words are real first names and not two spellings of one
    # (JOHN / JOAN: two people; JOHN / JON: one name).
    con.execute("""
        CREATE OR REPLACE MACRO two_first_names(x, y) AS
            x IN (SELECT name FROM first_names) AND y IN (SELECT name FROM first_names)
            AND (x, y) NOT IN (SELECT (a, b) FROM same_name_pairs);
    """)
    con.execute("""
        CREATE OR REPLACE MACRO name_only(a, b) AS list_filter(string_split(a, ' '),
            lambda x: NOT list_contains(string_split(b, ' '), x));
        CREATE OR REPLACE MACRO name_typo(a, b) AS
            a <> b AND name_words(a) = name_words(b)
            AND len(name_only(a, b)) = 1 AND len(name_only(b, a)) = 1
            AND length(name_only(a, b)[1]) >= 3 AND length(name_only(b, a)[1]) >= 3
            AND damerau_levenshtein(name_only(a, b)[1], name_only(b, a)[1]) = 1
            AND len(list_filter(string_split(a, ' '),
                    lambda y: list_contains(string_split(b, ' '), y) AND length(y) >= 2)) >= 1;
    """)


def nick_macro(con: duckdb.DuckDBPyConnection) -> None:
    """nick_key(k): a name key with each nickname replaced by its formal name, re-sorted."""
    from equity.matching.nicknames import nickname_map

    pairs = ", ".join(f"'{k}': '{v}'" for k, v in sorted(nickname_map().items()))
    con.execute(f"""
        CREATE OR REPLACE MACRO nick_key(k) AS array_to_string(list_sort(list_distinct(
            list_transform(string_split(k, ' '), lambda w: coalesce(MAP {{{pairs}}}[w], w)))),
            ' ');
    """)


STREET_TOWN_SQL = """
-- Two addresses whose ZIPs are both printed and differ are two places, whatever the street
-- and town say (the same number on one street name in two parts of Tucson).
CREATE OR REPLACE TEMP MACRO zip_conflict(a, b) AS a IS NOT NULL AND b IS NOT NULL AND a <> b;
INSERT INTO candidates
SELECT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, 'person_name_street_town',
       d.name_key
FROM debtors d JOIN owners o ON o.name_key = d.name_key
WHERE d.party_kind <> 'org' AND o.party_kind <> 'org' AND name_words(d.name_key) >= 2
  AND NOT suffix_conflict(d.suffix_key, o.suffix_key)
  AND d.town_key IS NOT NULL
  AND ((d.town_key = o.mail_town AND NOT zip_conflict(d.zip5, o.mail_zip))
       OR (d.town_key = o.situs_town AND NOT zip_conflict(d.zip5, o.situs_zip)))
UNION ALL
SELECT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid, 'org_name_street_town',
       d.org_name_norm
FROM debtors d JOIN owners o ON o.org_name_norm = d.org_name_norm
WHERE d.party_kind = 'org' AND o.party_kind = 'org' AND d.org_name_norm <> ''
  AND d.town_key IS NOT NULL
  AND ((d.town_key = o.mail_town AND NOT zip_conflict(d.zip5, o.mail_zip))
       OR (d.town_key = o.situs_town AND NOT zip_conflict(d.zip5, o.situs_zip)));
"""

# Company names one way: AND / & / THE, spaces and punctuation dropped.
ORG_LOOSE_MACRO = r"""
CREATE OR REPLACE MACRO org_loose(n) AS regexp_replace(regexp_replace(
    ' ' || upper(coalesce(n, '')) || ' ', '\b(AND|THE)\b|&', ' ', 'g'), '[^A-Z0-9]+', '', 'g');
"""
ORG_LOOSE_SQL = """
INSERT INTO candidates
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid,
       CASE WHEN aa.k2 IN (o.mail_key, o.situs_key) THEN 'org_name_loose_address'
            ELSE 'org_name_loose_zip' END, d.org_name_norm
FROM debtors d JOIN owners o ON org_loose(o.org_name_norm) = org_loose(d.org_name_norm)
LEFT JOIN addr_alias aa ON aa.k = d.addr_key AND aa.k2 IN (o.mail_key, o.situs_key)
WHERE d.party_kind = 'org' AND o.party_kind = 'org' AND d.org_name_norm <> o.org_name_norm
  AND org_loose(d.org_name_norm) <> ''
  AND (aa.k2 IS NOT NULL OR (d.zip5 IS NOT NULL AND d.zip5 IN (o.mail_zip, o.situs_zip)));
"""
# A debtor or owner address with no ZIP has no address key: compare street line and city.
CITY_SQL = """
INSERT INTO candidates
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid,
       'person_name_street_city', d.name_key
FROM debtors d JOIN owners o ON o.name_key = d.name_key
WHERE d.party_kind <> 'org' AND o.party_kind <> 'org' AND name_words(d.name_key) >= 2
  AND NOT suffix_conflict(d.suffix_key, o.suffix_key) AND d.town_key IS NOT NULL
  AND ((d.town_key = o.mail_town AND (d.addr_key IS NULL OR o.mail_key IS NULL))
       OR (d.town_key = o.situs_town AND (d.addr_key IS NULL OR o.situs_key IS NULL)))
UNION ALL
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid,
       'org_name_street_city', d.org_name_norm
FROM debtors d JOIN owners o ON o.org_name_norm = d.org_name_norm
WHERE d.party_kind = 'org' AND o.party_kind = 'org' AND d.org_name_norm <> ''
  AND d.town_key IS NOT NULL
  AND ((d.town_key = o.mail_town AND (d.addr_key IS NULL OR o.mail_key IS NULL))
       OR (d.town_key = o.situs_town AND (d.addr_key IS NULL OR o.situs_key IS NULL)));
"""

# Two addresses one name is known at: a deed, mortgage or owner-role record's party at the
# parcel's property address and at their own address; and one owner name at two mailing
# addresses for one parcel (across roll years). Both directions are kept.
# One table per step, so each is planned knowing how small the one before came out: New York's
# records name 93 million parties, and as one query this filled the disk.
HISTORY_FROM_RECORDS_SQL = """
-- The record parties' printed names that are a debtor's, each normalized once.
CREATE OR REPLACE TEMP TABLE ro_name AS
SELECT raw_name, name_key(raw_name) AS name_key
FROM (SELECT DISTINCT raw_name FROM ro_party
      WHERE coalesce(party_kind, '') <> 'org' AND raw_name IS NOT NULL)
WHERE name_key(raw_name) IN (SELECT name_key FROM debtors WHERE party_kind <> 'org');
CREATE OR REPLACE TEMP TABLE ro_debtor AS
SELECT DISTINCT p.party_id, n.name_key, a.addr_key
FROM ro_party p JOIN ro_name n ON n.raw_name = p.raw_name
JOIN addr a ON a.address_id = p.address_id
WHERE coalesce(p.party_kind, '') <> 'org' AND name_words(n.name_key) >= 2
  AND a.addr_key IS NOT NULL;
CREATE OR REPLACE TEMP TABLE ro_seen AS
SELECT DISTINCT ip.instrument_uid, d.name_key, d.addr_key
FROM ro_ip ip JOIN ro_debtor d ON d.party_id = ip.party_id
WHERE ip.role IN ('grantor', 'grantee', 'borrower', 'owner');
DROP TABLE ro_debtor;
CREATE OR REPLACE TEMP TABLE ro_place AS
SELECT DISTINCT l.instrument_uid, a.addr_key
FROM (SELECT instrument_uid, parcel_uid FROM ro_lot
      WHERE instrument_uid IN (SELECT instrument_uid FROM ro_seen)) l
JOIN roll_lot rl ON rl.k = parcel_key(l.parcel_uid)
JOIN o_parcel pc ON pc.parcel_uid = rl.parcel_uid
JOIN addr a ON a.address_id = pc.situs_address_id
WHERE a.addr_key IS NOT NULL;
INSERT INTO addr_history
SELECT DISTINCT s.name_key, p.addr_key, s.addr_key
FROM ro_seen s JOIN ro_place p ON p.instrument_uid = s.instrument_uid
WHERE p.addr_key <> s.addr_key;
DROP TABLE ro_seen;
DROP TABLE ro_place;
"""
AT_LIEN_SQL = """
CREATE OR REPLACE TEMP TABLE deed_held AS
WITH deeds AS (
    SELECT DISTINCT rl.parcel_uid, i.instrument_uid, i.recorded_on
    FROM ro_inst i JOIN ro_lot l ON l.instrument_uid = i.instrument_uid
    JOIN roll_lot rl ON rl.k = parcel_key(l.parcel_uid)
    WHERE i.doc_type = 'DEED' AND i.recorded_on IS NOT NULL
)
SELECT parcel_uid, instrument_uid, recorded_on,
       -- how long each deed to a person was the parcel's latest: until the next one's date
       min(recorded_on) OVER (PARTITION BY parcel_uid ORDER BY recorded_on
                              RANGE BETWEEN INTERVAL 1 DAY FOLLOWING AND UNBOUNDED FOLLOWING)
           AS next_on
FROM deeds WHERE instrument_uid IN (
    SELECT ip.instrument_uid FROM ro_ip ip JOIN ro_party p ON p.party_id = ip.party_id
    WHERE ip.role = 'grantee' AND coalesce(p.party_kind, '') <> 'org');
CREATE OR REPLACE TEMP TABLE deed_grantee AS
WITH named AS MATERIALIZED (  -- only the grantees with a debtor's name
    SELECT p.party_id, p.raw_name, n.name_key, p.address_id
    FROM ro_party p JOIN ro_name n ON n.raw_name = p.raw_name
    WHERE coalesce(p.party_kind, '') <> 'org'
)
SELECT d.parcel_uid, d.instrument_uid, d.recorded_on, d.next_on, p.name_key,
       suffix_key(p.raw_name) AS suffix_key, a.addr_key, a.zip5
FROM deed_held d JOIN ro_ip ip ON ip.instrument_uid = d.instrument_uid AND ip.role = 'grantee'
JOIN named p ON p.party_id = ip.party_id
LEFT JOIN addr a ON a.address_id = p.address_id;
DROP TABLE deed_held;
DROP TABLE ro_name;
CREATE OR REPLACE TEMP TABLE linked_lot AS
SELECT DISTINCT debtor_party_id AS party_id, instrument_uid, parcel_uid FROM candidates;
INSERT INTO candidates
WITH g AS (
    SELECT dg.*, sa.addr_key AS situs_key, sa.zip5 AS situs_zip
    FROM deed_grantee dg
    LEFT JOIN o_parcel pc ON pc.parcel_uid = dg.parcel_uid
    LEFT JOIN addr sa ON sa.address_id = pc.situs_address_id
), gz AS (
    -- An address key ends in its ZIP, so an address in common is a ZIP in common: joining on
    -- name and ZIP keeps every hit and never builds all the pairs of a common name.
    SELECT *, zip5 AS at_zip FROM g WHERE zip5 IS NOT NULL
    UNION ALL
    SELECT *, situs_zip FROM g WHERE situs_zip IS NOT NULL AND situs_zip IS DISTINCT FROM zip5
)
SELECT DISTINCT dt.party_id, dt.instrument_uid, NULL, g.parcel_uid,
       CASE WHEN EXISTS (SELECT 1 FROM addr_alias aa
                         WHERE aa.k = dt.addr_key AND aa.k2 = g.addr_key)
              OR EXISTS (SELECT 1 FROM addr_alias aa
                         WHERE aa.k = dt.addr_key AND aa.k2 = g.situs_key)
            THEN 'person_owned_at_lien_address' ELSE 'person_owned_at_lien_zip' END,
       dt.name_key
FROM debtors dt JOIN gz g ON g.name_key = dt.name_key AND g.at_zip = dt.zip5
     AND g.recorded_on <= dt.recorded_on
     -- the latest deed on the parcel on or before the lien
     AND (g.next_on IS NULL OR g.next_on > dt.recorded_on)
WHERE dt.party_kind <> 'org' AND name_words(dt.name_key) >= 2
  AND NOT suffix_conflict(dt.suffix_key, g.suffix_key)
  -- only parcels no other rule links the lien to (a current owner match says more)
  AND NOT EXISTS (SELECT 1 FROM linked_lot k WHERE k.party_id = dt.party_id
                  AND k.instrument_uid = dt.instrument_uid AND k.parcel_uid = g.parcel_uid);
"""
FORMER_SQL = """
INSERT INTO addr_history
SELECT DISTINCT o1.name_key, o1.mail_key, o2.mail_key
FROM owners o1 JOIN owners o2 ON o2.parcel_uid = o1.parcel_uid AND o2.name_key = o1.name_key
WHERE o1.party_kind <> 'org' AND name_words(o1.name_key) >= 2
  AND o1.name_key IN (SELECT name_key FROM debtors WHERE party_kind <> 'org')
  AND coalesce(o1.name_variant, 'alias') = 'alias'
  AND o1.mail_key IS NOT NULL AND o2.mail_key IS NOT NULL AND o1.mail_key <> o2.mail_key;
CREATE OR REPLACE TEMP TABLE addr_hist AS
SELECT name_key, a, b FROM addr_history UNION SELECT name_key, b, a FROM addr_history;
INSERT INTO candidates
WITH dp AS MATERIALIZED (
    SELECT d.party_id, d.instrument_uid, d.name_key, d.suffix_key, d.addr_key, aa.k2 AS place
    FROM debtors d JOIN addr_alias aa ON aa.k = d.addr_key
    WHERE d.party_kind <> 'org' AND name_words(d.name_key) >= 2
), other AS MATERIALIZED (  -- each debtor's other addresses first: joined on the name alone,
                            -- every debtor of a common name met every owner of it in the state
    SELECT DISTINCT d.party_id, d.instrument_uid, d.name_key, d.suffix_key, h.b AS place
    FROM dp d JOIN addr_hist h ON h.name_key = d.name_key AND h.a = d.place
    WHERE h.b <> d.addr_key
), ow AS MATERIALIZED (
    SELECT party_id, parcel_uid, name_key, suffix_key, mail_key AS place FROM owners
    WHERE party_kind <> 'org' AND name_key IN (SELECT name_key FROM other)
    UNION
    SELECT party_id, parcel_uid, name_key, suffix_key, situs_key FROM owners
    WHERE party_kind <> 'org' AND name_key IN (SELECT name_key FROM other)
)
SELECT DISTINCT d.party_id, d.instrument_uid, o.party_id, o.parcel_uid,
       'person_name_former_address', d.name_key
FROM other d JOIN ow o ON o.name_key = d.name_key AND o.place = d.place
WHERE NOT suffix_conflict(d.suffix_key, o.suffix_key);
"""

# Parcels no source names an owner for (California rolls publish none): a debtor whose own
# address is the lot's property address may own it or may rent it, so these are review only.
# The roll's homeowner (owner-occupied) exemption for the latest year says an owner lives
# there, which ranks the lead above a plain address match. No name is compared: there is none.
NAMELESS_SQL = """
CREATE TEMP TABLE nameless_lots AS
WITH occ AS (  -- two answers for the latest year: owner-occupied (a flag, never a cut)
    SELECT parcel_uid, homestead FROM o_assess WHERE homestead IS NOT NULL
    QUALIFY row_number() OVER (PARTITION BY parcel_uid
                               ORDER BY tax_year DESC NULLS LAST, homestead DESC) = 1
)
SELECT DISTINCT pc.parcel_uid, a.addr_key, coalesce(occ.homestead, false) AS owner_occupied
FROM o_parcel pc JOIN addr a ON a.address_id = pc.situs_address_id
LEFT JOIN occ ON occ.parcel_uid = pc.parcel_uid
WHERE a.addr_key IS NOT NULL
  AND pc.parcel_uid NOT IN (SELECT parcel_uid FROM owners);
-- One address can be many lots (condo units, a building split into parcels): only an
-- address that is one nameless lot is a lead.
CREATE TEMP TABLE nameless_one AS
SELECT addr_key, min(parcel_uid) AS parcel_uid, bool_or(owner_occupied) AS owner_occupied
FROM nameless_lots GROUP BY addr_key HAVING count(DISTINCT parcel_uid) = 1;
-- Through addr_alias, a debtor in a unit reaches its building's lot and the reverse; an
-- address that reaches more than one nameless lot that way (a condo building's units) is
-- no lead, and a unit's homeowner exemption says nothing about its neighbour: a lot reached
-- through its unit pair is person_at_property.
INSERT INTO candidates
WITH dp AS MATERIALIZED (  -- addresses first, so debtors are never paired with every lot
    SELECT d.party_id, d.instrument_uid, d.addr_key, aa.k2 AS place
    FROM debtors d JOIN addr_alias aa ON aa.k = d.addr_key
    WHERE d.party_kind <> 'org' AND name_words(d.name_key) >= 2
), hits AS (
    SELECT DISTINCT d.party_id, d.instrument_uid, d.addr_key, n.parcel_uid,
           n.owner_occupied AND d.addr_key = d.place AS occupied
    FROM dp d JOIN nameless_one n ON n.addr_key = d.place
), one AS (
    SELECT addr_key FROM hits GROUP BY addr_key HAVING count(DISTINCT parcel_uid) = 1
)
SELECT DISTINCT party_id, instrument_uid, NULL, parcel_uid,
       CASE WHEN occupied THEN 'person_at_owner_occupied_property'
            ELSE 'person_at_property' END, addr_key
FROM hits WHERE addr_key IN (SELECT addr_key FROM one);
"""

# A company owner whose tax bill goes to a person debtor's own address. An address that takes
# bills for more owner names than this is an office (a property manager, a law firm, a bank's
# escrow desk), not someone's home. TODO(Brandon): confirm 10.
MAIL_SHARED_MAX = 10
# An address that more different person debtors than this give is a mail drop, a registered
# agent, a virtual office or a shelter: sharing it links nobody. People are counted, not name
# spellings (a joint string, a middle initial). For a suite, PMB or '#' box the whole building
# is counted (each box or desk has its own number). TODO(Brandon): confirm 5.
DEBTORS_SHARED_MAX = 5
# Words that show a "person" debtor is a business or no one in particular.
_TRADE_WORDS = (
    "UNKNOWN TENANT TENANTS OCCUPANT OCCUPANTS HEIRS DBA SHOP STORE MARKET RESTAURANT CAFE "
    "PIZZA GRILL SALON SPA CLEANERS CLEANING CONSTRUCTION CONTRACTING CONTRACTORS PAINTING "
    "ROOFING PLUMBING ELECTRIC ELECTRICAL ELECTRONIC LANDSCAPING TRUCKING TRANSPORT LOGISTICS "
    "MOTORS AUTO AUTOMOTIVE REPAIR DESIGN DESIGNS STUDIO SOLUTIONS SYSTEMS TECHNOLOGIES "
    "CONSULTING CONSULTANTS ASSOCIATES INDUSTRIES INTERNATIONAL DISTRIBUTION SUPPLY WHOLESALE "
    "IMPORTS PRODUCTS MANAGEMENT MARKETING MEDIA ENGINEERING INSURANCE CLINIC MEDICAL DENTAL "
    "CENTER COMMUNICATIONS CATERING FITNESS SCHOOL ACADEMY INC LLC CORP LTD LLP PLLC SHOPS "
    "SANDWICH DELI GROCERY LIQUOR BAKERY LOUNGE CLUB LODGE MOTEL HOTEL GYM WELLNESS "
    "SPECIALISTS INSTITUTE AGENCY MECHANICAL HEATING COOLING ENVIRONMENTAL EQUIPMENT "
    "PACKAGING CREATIONS BRANDS TRAVEL REALTORS HOSPITAL PHARMACY LC PROPERTY "
)
# Trade words that are also people's surnames (QUAX LODGE): they make no debtor a business and
# stay among the debtor's own words. TODO(Brandon): confirm the list.
TRADE_SURNAMES = {"BANK", "CENTER", "GRILL", "LODGE", "MARKET", "STORE", "TOWN"}
NOT_A_PERSON = sorted(((BUSINESS_WORDS - {"CHURCH"}) | set(_TRADE_WORDS.split())) - TRADE_SURNAMES)
# Owners whose tax bills reach many people's addresses without being anyone's company.
PUBLIC_OWNER = (
    r"\b(CITY|TOWN|VILLAGE|COUNTY|STATE|COMMONWEALTH|PARISH|BOROUGH) OF\b"
    r"|\b(HOUSING|PORT|TRANSIT) AUTHORITY\b|\bSCHOOL DISTRICT\b|\bUNITED STATES\b"
    r"|\bDEP(ARTMEN)?T OF\b"
)
# A trust or life estate that is no company (REAL ESTATE LLC is one). The CO of CO-TRUSTEES /
# CO TTEES is struck before COMPANY_FORM is read: it names the trustees, not a company.
TRUST_OWNER = r"\b(TRUST|TRUSTEES?|TTEES?|TRS?|LIFE ESTATE)\b"
CO_TRUSTEE = r"\bCO[- ]?(TRUSTEES?|TTEES?|TRS?)\b"
COMPANY_FORM = r"\b(LLC|L L C|INC|CORP|CO|LTD|LP|LLP|COMPANY|CORPORATION)\b"
# A mail drop's boxes and desks (STE 3, PMB 12, #12): the whole building is counted. The unit
# ends the street line (a word and one number); STE GENEVIEVE AVE is a street (Sainte).
MAILBOX_UNIT = r" (STE|SUITE|PMB) [^ |]+[|]"
_NOT_PEOPLE = ", ".join(f"'{w}'" for w in NOT_A_PERSON)
ORG_MAILING_SQL = f"""
CREATE TEMP TABLE org_mail AS
WITH busy AS (
    SELECT mail_key FROM owners WHERE mail_key IS NOT NULL
    GROUP BY mail_key
    HAVING count(DISTINCT coalesce(nullif(org_name_norm, ''), name_key)) > {MAIL_SHARED_MAX}
    -- An office building's suites each take few bills; the building takes many.
    UNION
    SELECT o.mail_key FROM owners o JOIN addr_base b ON b.addr_key = o.mail_key
    WHERE b.base_key IN (
        SELECT b2.base_key FROM owners o2 JOIN addr_base b2 ON b2.addr_key = o2.mail_key
        GROUP BY b2.base_key
        HAVING count(DISTINCT coalesce(nullif(o2.org_name_norm, ''), o2.name_key))
               > {MAIL_SHARED_MAX})
), own_lot AS (  -- the company's own property: its tenants share the address
    SELECT DISTINCT org_name_norm, situs_key FROM owners
    WHERE party_kind = 'org' AND situs_key IS NOT NULL
)
SELECT DISTINCT o.party_id, o.parcel_uid, o.mail_key, o.name_key,
       regexp_matches(upper(o.raw_name), '{TRUST_OWNER}')
           AND NOT regexp_matches(regexp_replace(upper(o.raw_name), '{CO_TRUSTEE}', ' ', 'g'),
                                  '{COMPANY_FORM}') AS is_trust
FROM owners o
WHERE o.party_kind = 'org' AND coalesce(o.org_name_norm, '') <> '' AND o.mail_key IS NOT NULL
  AND NOT regexp_matches(upper(o.raw_name), '{PUBLIC_OWNER}')
  AND o.mail_key NOT IN (SELECT mail_key FROM busy)
  AND NOT EXISTS (SELECT 1 FROM own_lot l
                  WHERE l.org_name_norm = o.org_name_norm AND l.situs_key = o.mail_key);
INSERT INTO candidates
WITH people AS MATERIALIZED (
    SELECT party_id, instrument_uid, addr_key, name_key, name_variant FROM debtors
    WHERE party_kind <> 'org' AND name_words(name_key) >= 2 AND addr_key IS NOT NULL
), heads AS (  -- people, not spellings: a joint or alias string counts through its names
    -- only, and a middle initial makes no one else (QUAX B ZORBLE is QUAX ZORBLE); an
    -- initial is kept when it is all that tells two people apart (A ZEL, B ZEL)
    SELECT p.addr_key,
           CASE WHEN len(list_filter(string_split(p.name_key, ' '),
                                     lambda w: length(w) >= 2)) >= 2
                THEN array_to_string(list_filter(string_split(p.name_key, ' '),
                                                 lambda w: length(w) >= 2), ' ')
                ELSE p.name_key END AS person
    FROM people p
    WHERE p.name_variant IS NOT NULL OR NOT EXISTS (
        SELECT 1 FROM debtors v WHERE v.party_id = p.party_id
          AND v.instrument_uid = p.instrument_uid AND v.name_variant IS NOT NULL)
), building AS MATERIALIZED (  -- a mail drop's building: its boxes and desks counted as one
    SELECT addr_key,
           CASE WHEN regexp_matches(addr_key, '{MAILBOX_UNIT}')
                THEN regexp_replace(addr_key, '{MAILBOX_UNIT}', '|')
                WHEN addr_key = base_key THEN addr_key
                -- '#12' prints as a bare number after the street: a box, not an APT
                WHEN regexp_replace(addr_key, ' [^ |]+[|]', '|') = base_key THEN base_key
           END AS bkey
    FROM addr_base
), crowded AS (
    SELECT addr_key FROM heads GROUP BY addr_key
    HAVING count(DISTINCT person) > {DEBTORS_SHARED_MAX}
    UNION
    SELECT addr_key FROM building WHERE bkey IN (
        SELECT b.bkey FROM heads h JOIN building b ON b.addr_key = h.addr_key
        WHERE b.bkey IS NOT NULL
        GROUP BY b.bkey HAVING count(DISTINCT h.person) > {DEBTORS_SHARED_MAX})
), words AS (  -- the words of a name that may be shared: no trade word, and no first name
    -- (MIRA, JAMES; JACKSON is more often a surname) when another word of 2+ letters can be
    -- the surname, even one too short or too trade-like to share (ED KAYE keeps KAYE; MIRA NG
    -- and MIRA SALON keep nothing)
    SELECT name_key,
           CASE WHEN bool_and(given) THEN list(w) FILTER (WHERE shareable)
                ELSE list(w) FILTER (WHERE shareable AND NOT given) END AS own_words
    FROM (SELECT name_key, w, w IN (SELECT name FROM first_names WHERE NOT mostly_surname)
                 AS given, length(w) >= 3 AND w NOT IN ({_NOT_PEOPLE}) AS shareable
          FROM (SELECT DISTINCT name_key, unnest(string_split(name_key, ' ')) AS w
                FROM people)
          WHERE length(w) >= 2)
    GROUP BY name_key
), dp AS MATERIALIZED (  -- addresses first, never every debtor with every owner
    SELECT d.party_id, d.instrument_uid, d.addr_key, aa.k2 AS place,
           list_has_any(string_split(d.name_key, ' '), [{_NOT_PEOPLE}]) AS is_business,
           coalesce(w.own_words, []) AS own_words
    FROM people d JOIN addr_alias aa ON aa.k = d.addr_key
    LEFT JOIN words w ON w.name_key = d.name_key
    WHERE d.addr_key NOT IN (SELECT addr_key FROM crowded)
)
SELECT DISTINCT d.party_id, d.instrument_uid, m.party_id, m.parcel_uid,
       'person_at_org_owner_mailing', d.addr_key
FROM dp d JOIN org_mail m ON m.mail_key = d.place
-- One side's unit unknown (another tenant of the building?), a trust (someone else's in the
-- household?) or a business as debtor (a tenant?): only when the owner's name holds one of the
-- debtor's own words ("CLARK'S DELI" and CLARK DELI LLC).
WHERE (d.place = d.addr_key AND NOT m.is_trust AND NOT d.is_business)
   OR list_has_any(string_split(m.name_key, ' '), d.own_words);
"""  # noqa: S608 - the caps, words and patterns are constants


# Evidence adds up: review rules fall into independent kinds of evidence. Rules of one kind
# are not independent (a name at the same address is also a name in the same ZIP), so they
# count once. A debtor-owner pair that review rules of two or more kinds support is one
# stronger link: decision 'auto', with the kinds in `corroborated_by`. A fixed rule, no
# scores. Rules not listed here (automatic ones) never count.
EVIDENCE_KIND = {
    "place": ("person_name_zip", "person_name_initial_address", "person_nickname_address",
              "person_name_typo_address", "person_middle_name_address",
              "person_name_spacing_address", "person_loose_name_address",
              "person_name_change_address", "person_name_street_city", "org_name_street_city",
              "org_name_loose_zip", "org_name_county"),
    "former_address": ("person_name_former_address",),
    "company_mailing": ("person_at_org_owner_mailing",),
}  # fmt: skip


# Company rules compare org_name, the name without its legal form, so SMITH INC meets
# SMITH LLC. Two forms of different kinds are two registrations: 99.0% of the time in the New
# York registry (docs/org_conflict.md), and 3 of 3 such review matches in the 2026-12-28 hand
# check. Such a pair keeps an auto rule only as review, and a rule that is review already (the
# name and a ZIP, county or town; no address in common) does not match it at all.
ORG_REVIEW_RULES = tuple(r for r, d, _ in RULES if r.startswith("org_") and d == "review")
ORG_FORMS_SQL = """
SELECT DISTINCT d.raw_name, o.raw_name
FROM candidates c
JOIN debtors d ON d.party_id = c.debtor_party_id AND d.instrument_uid = c.instrument_uid
JOIN owners o ON o.party_id = c.owner_party_id AND o.parcel_uid = c.parcel_uid
WHERE starts_with(c.rule_id, 'org_') AND d.party_kind = 'org' AND o.party_kind = 'org'
  AND d.raw_name IS NOT NULL AND o.raw_name IS NOT NULL
"""


# The registry rows that can show a conversion: every name of an entity that carries a name of
# a conflicting pair, the name read with its form taken off (a first cut; conversions_from_history
# reads the forms exactly).
_FORM_SQL = (
    r"\s+(LLC|L L C|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|LP|L P|LTD|LIMITED|"
    r"LLP|LLLP|PLLC|PLC|PC|PA|CHTD|NA|LIMITED LIABILITY COMPANY|LIMITED PARTNERSHIP)$"
)
_BASE_SQL = ("trim(regexp_replace(trim(regexp_replace(upper({c}), '[^A-Z0-9& ]+', ' ', 'g')), "
             f"'{_FORM_SQL}', ''))")  # fmt: skip
HISTORY_SQL = f"""
WITH want AS (SELECT DISTINCT {_BASE_SQL.format(c="n")} AS base FROM org_form_names t(n)),
ids AS (
    SELECT DISTINCT sos_id FROM oc_business
    WHERE sos_id IS NOT NULL AND {_BASE_SQL.format(c="name")} IN (SELECT base FROM want)
)
SELECT DISTINCT sos_id, name FROM oc_business WHERE sos_id IN (SELECT sos_id FROM ids)
"""  # noqa: S608 - constants


def _load_pairs(con: duckdb.DuckDBPyConnection, table: str, pairs: list[tuple[str, str]]) -> None:
    """CREATE TEMP TABLE <table> (n): the names of pairs, through a temporary CSV (an
    executemany of many rows is slow)."""
    import csv

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "pairs.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["d", "o"])
            w.writerows(pairs)
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE {table} AS SELECT d, o FROM read_csv(?, "  # noqa: S608
            "header=true, delim=',', quote='\"', escape='\"', "
            "columns={'d': 'VARCHAR', 'o': 'VARCHAR'})",
            [str(path)],
        )


def registry_conversions(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    registry_sources: list[str],
    pairs: list[tuple[str, str]],
) -> frozenset[tuple[str, frozenset[str]]]:
    """org_conflict.conversions_from_history over the registries' rows for the entities that
    carry a name of these pairs (each source is its own registry: one id in two is two
    entities)."""
    from equity.matching.org_conflict import conversions_from_history

    _load_pairs(con, "org_form_pairs", pairs)
    con.execute("CREATE OR REPLACE TEMP TABLE org_form_names AS "
                "SELECT d AS n FROM org_form_pairs UNION SELECT o FROM org_form_pairs")  # fmt: skip
    rows: list[tuple[str, ...]] = []
    for source in registry_sources:
        con.execute("DROP VIEW IF EXISTS oc_business")
        _view(con, "oc_business", lake, [source], "business")
        rows += [(source, i, n) for i, n in con.execute(HISTORY_SQL).fetchall()]
    con.execute("DROP VIEW IF EXISTS oc_business; DROP TABLE org_form_pairs; "
                "DROP TABLE org_form_names")  # fmt: skip
    return conversions_from_history(rows)


def org_forms(
    con: duckdb.DuckDBPyConnection,
    lake: Path | None = None,
    registry_sources: list[str] | None = None,
) -> None:
    """org_forms (debtor_party_id, instrument_uid, owner_party_id, parcel_uid): the pairs a
    company rule links whose names print legal forms of two kinds (org_conflict.pair_forms_
    conflict, read on the alias that agreed), unless a registry of the run shows one entity that
    carried both (a conversion). Their review-rule candidates are dropped here; the decide step
    sends their auto ones to review, after the step that raises corroborated pairs."""
    from equity.matching.org_conflict import pair_forms_conflict

    rows = con.execute(ORG_FORMS_SQL).fetchall()
    conflicts = [(a, b) for a, b in rows if pair_forms_conflict(a, b)]
    if conflicts and lake is not None and registry_sources:
        conversions = registry_conversions(con, lake, registry_sources, conflicts)
        if conversions:
            conflicts = [(a, b) for a, b in conflicts if pair_forms_conflict(a, b, conversions)]
    _load_pairs(con, "org_form_names", conflicts)
    review = ", ".join(f"'{r}'" for r in ORG_REVIEW_RULES)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE org_forms AS
        SELECT DISTINCT c.debtor_party_id, c.instrument_uid, c.owner_party_id, c.parcel_uid
        FROM candidates c
        JOIN debtors d ON d.party_id = c.debtor_party_id AND d.instrument_uid = c.instrument_uid
        JOIN owners o ON o.party_id = c.owner_party_id AND o.parcel_uid = c.parcel_uid
        JOIN org_form_names f ON f.d = d.raw_name AND f.o = o.raw_name
        WHERE starts_with(c.rule_id, 'org_') AND d.party_kind = 'org' AND o.party_kind = 'org';
        DELETE FROM candidates c USING org_forms f
        WHERE c.rule_id IN ({review}) AND f.debtor_party_id = c.debtor_party_id
          AND f.instrument_uid = c.instrument_uid
          AND f.owner_party_id IS NOT DISTINCT FROM c.owner_party_id
          AND f.parcel_uid = c.parcel_uid;
        DROP TABLE org_form_names;
    """)  # noqa: S608 - the rule ids are constants


def _table_exists(con: duckdb.DuckDBPyConnection, name: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?", [name]
    ).fetchone()
    return bool(row and row[0])


def match(
    con: duckdb.DuckDBPyConnection,
    street_town: bool = False,
    parcel_on_lien: bool = False,
    courts: bool = False,
    lake: Path | None = None,
    registry_sources: list[str] | None = None,
) -> None:
    def timed(name: str, sql: str) -> None:
        with step(con, name):
            con.execute(sql)

    timed("addr_alias", ADDR_ALIAS_SQL)
    timed("match", MATCH_SQL)
    timed("court_county", COURT_COUNTY_SQL)
    timed("names_at_address", NAMES_AT_ADDRESS_SQL)
    timed("initial_rule", INITIAL_RULE_SQL)
    nick_macro(con)
    timed("nick", NICK_SQL)
    first_names(con)
    timed("typo", TYPO_SQL)
    timed("middle", MIDDLE_SQL)
    timed("spacing", SPACING_SQL)
    con.execute(ORG_LOOSE_MACRO)
    timed("org_loose", ORG_LOOSE_SQL)
    timed("city", CITY_SQL)
    con.execute("CREATE OR REPLACE TEMP TABLE addr_history (name_key VARCHAR, a VARCHAR, "
                "b VARCHAR)")  # fmt: skip
    if _table_exists(con, "roll_lot"):
        timed("history_from_records", HISTORY_FROM_RECORDS_SQL)
        timed("at_lien", AT_LIEN_SQL)
    timed("former", FORMER_SQL)
    timed("loose", LOOSE_SQL)
    timed("name_change", NAME_CHANGE_SQL)
    timed("unit", UNIT_SQL)
    if parcel_on_lien:
        timed("parcel_on_lien", PARCEL_ON_LIEN_SQL)
    if street_town:
        timed("street_town", STREET_TOWN_SQL)
    timed("nameless", NAMELESS_SQL)
    timed("org_mailing", ORG_MAILING_SQL)
    # Read only by the rules above: a big state's would sit in temp space to the end of the run.
    drop_tables(con, "nameless_lots", "nameless_one", "org_mail", "addr_hist", "addr_history",
                "linked_lot", "deed_grantee")  # fmt: skip
    with step(con, "org_forms"):
        org_forms(con, lake, registry_sources)
    ranks = " ".join(f"WHEN '{r}' THEN {n}" for r, _, n in RULES)
    tenancy = tenancy_sql("raw_name")
    decisions = " ".join(f"WHEN '{r}' THEN '{d}'" for r, d, _ in RULES)
    evidence = " ".join(f"WHEN '{r}' THEN '{k}'" for k, rules in EVIDENCE_KIND.items()
                        for r in rules)  # fmt: skip
    variant_rank = "CASE WHEN name_variant IN ('trust', 'estate') THEN 1 ELSE 0 END"
    generic = ", ".join(f"'{w}'" for w in ROLL_GENERIC)
    owner_on_roll = OWNER_ON_ROLL_SQL.replace("{generic}", generic)
    timed(
        "decide",
        f"""
        -- One rule can link a pair through two names (the owners' whole name and a trust's
        -- settlor, a debtor's own name and its alias): a trust's or an estate's name, which
        -- reaches review only, loses (the owner's side counts first); otherwise the first key
        -- in name order wins, so the pick never depends on the order rows arrive in.
        CREATE TEMP TABLE tie_pref AS
        WITH t AS (
            SELECT DISTINCT debtor_party_id, instrument_uid, owner_party_id, parcel_uid, key
            FROM (SELECT *, min(key) OVER w <> max(key) OVER w AS tied FROM candidates
                  WINDOW w AS (PARTITION BY debtor_party_id, instrument_uid, owner_party_id,
                               parcel_uid, rule_id))
            WHERE tied
        ), o AS (
            SELECT party_id, parcel_uid, name_key AS key, min({variant_rank}) AS r
            FROM owners GROUP BY ALL
        ), d AS (
            SELECT party_id, instrument_uid, k AS key, min({variant_rank}) AS r
            FROM (SELECT party_id, instrument_uid, name_key AS k, name_variant FROM debtors
                  UNION ALL
                  SELECT party_id, instrument_uid, org_name_norm, name_variant FROM debtors
                  WHERE org_name_norm IS NOT NULL)
            GROUP BY ALL
        )
        SELECT t.*, 4 * coalesce(o.r, 0) + coalesce(d.r, 0) AS pref
        FROM t
        LEFT JOIN o ON o.party_id = t.owner_party_id AND o.parcel_uid = t.parcel_uid
         AND o.key = t.key
        LEFT JOIN d ON d.party_id = t.debtor_party_id AND d.instrument_uid = t.instrument_uid
         AND d.key = t.key;
        CREATE TEMP TABLE matches AS
        SELECT c.debtor_party_id, c.instrument_uid, c.owner_party_id, c.parcel_uid, c.rule_id,
               CASE c.rule_id {decisions} END AS decision, c.key
        FROM candidates c
        LEFT JOIN tie_pref p ON p.debtor_party_id = c.debtor_party_id
         AND p.instrument_uid = c.instrument_uid AND p.owner_party_id = c.owner_party_id
         AND p.parcel_uid = c.parcel_uid AND p.key = c.key
        QUALIFY row_number() OVER (
            PARTITION BY c.debtor_party_id, c.instrument_uid, c.owner_party_id, c.parcel_uid
            ORDER BY CASE c.rule_id {ranks} END, coalesce(p.pref, 0), c.key NULLS LAST) = 1;
        DROP TABLE tie_pref;
        ALTER TABLE matches ADD COLUMN owner_basis VARCHAR;
        ALTER TABLE matches ADD COLUMN owner_seen_on DATE;
        UPDATE matches SET owner_basis = o.owner_basis, owner_seen_on = o.owner_seen_on
        FROM (SELECT party_id, parcel_uid, min(owner_basis) AS owner_basis,
                     max(owner_seen_on) AS owner_seen_on
              FROM owners GROUP BY party_id, parcel_uid) o
        WHERE o.party_id = matches.owner_party_id AND o.parcel_uid = matches.parcel_uid;
        UPDATE matches SET decision = 'review'
        WHERE decision = 'auto'
          AND (starts_with(coalesce(owner_basis, ''), 'record:')
               OR starts_with(coalesce(owner_basis, ''), 'mortgage:'))
          AND owner_seen_on < current_date - INTERVAL {RECORD_OWNER_AUTO_DAYS} DAY;
        -- Which name of the owner string the match used: NULL (the whole string), 'joint'
        -- (one of several owners printed together), 'trust' (a trust's settlor/trustee) or
        -- 'estate' (the deceased of an estate): trusts and estates only reach review.
        ALTER TABLE matches ADD COLUMN owner_name_variant VARCHAR;
        UPDATE matches SET owner_name_variant = v.variant
        FROM (SELECT party_id, parcel_uid, name_key,
                     CASE WHEN bool_or(name_variant IS NULL) THEN NULL
                          ELSE min(name_variant) END AS variant
              FROM owners GROUP BY party_id, parcel_uid, name_key) v
        WHERE v.party_id = matches.owner_party_id AND v.parcel_uid = matches.parcel_uid
          AND v.name_key = matches.key;
        UPDATE matches SET decision = 'review'
        WHERE decision = 'auto' AND owner_name_variant IN ('trust', 'estate');
        -- The form of ownership the owner string states (equity.matching.names.TENANCY):
        -- entireties, joint_survivorship, in_common, life_estate, community, spouses or NULL.
        ALTER TABLE matches ADD COLUMN owner_tenancy VARCHAR;
        UPDATE matches SET owner_tenancy = t.tenancy
        FROM (SELECT party_id, parcel_uid, min({tenancy}) AS tenancy
              FROM owners GROUP BY party_id, parcel_uid) t
        WHERE t.party_id = matches.owner_party_id AND t.parcel_uid = matches.parcel_uid;
        -- The same for the debtor's name: NULL, 'alias' (a DBA/AKA name of the same debtor),
        -- 'joint' or 'trust'. A trust's debt is not its settlor's own: review only.
        ALTER TABLE matches ADD COLUMN debtor_name_variant VARCHAR;
        UPDATE matches SET debtor_name_variant = v.variant
        FROM (SELECT party_id, instrument_uid, k,
                     CASE WHEN bool_or(name_variant IS NULL) THEN NULL
                          ELSE min(name_variant) END AS variant
              FROM (SELECT party_id, instrument_uid, name_key AS k, name_variant FROM debtors
                    UNION ALL
                    SELECT party_id, instrument_uid, org_name_norm, name_variant FROM debtors
                    WHERE org_name_norm IS NOT NULL)
              GROUP BY party_id, instrument_uid, k) v
        WHERE v.party_id = matches.debtor_party_id AND v.instrument_uid = matches.instrument_uid
          AND v.k = matches.key;
        UPDATE matches SET decision = 'review'
        WHERE decision = 'auto' AND debtor_name_variant IN ('trust', 'estate');
        -- A court judgment's debtor: 'named' by the judgment, or 'cant_tell' (a debtor of its
        -- case; the source does not say whom it is against). NULL for other debts.
        ALTER TABLE matches ADD COLUMN judgment_debtor VARCHAR;
        UPDATE matches SET judgment_debtor = d.judgment_debtor
        FROM (SELECT party_id, instrument_uid, min(judgment_debtor) AS judgment_debtor
              FROM debtors WHERE judgment_debtor IS NOT NULL GROUP BY ALL) d
        WHERE d.party_id = matches.debtor_party_id AND d.instrument_uid = matches.instrument_uid;
        -- Two or more independent kinds of review evidence for one pair: one stronger link.
        ALTER TABLE matches ADD COLUMN corroborated_by VARCHAR[];
        UPDATE matches SET corroborated_by = c.kinds, decision = 'auto'
        FROM (SELECT debtor_party_id, instrument_uid, owner_party_id, parcel_uid,
                     list_sort(list_distinct(list(CASE rule_id {evidence} END))) AS kinds
              FROM candidates WHERE CASE rule_id {evidence} END IS NOT NULL
              GROUP BY ALL HAVING count(DISTINCT CASE rule_id {evidence} END) >= 2) c
        WHERE c.debtor_party_id = matches.debtor_party_id
          AND c.instrument_uid = matches.instrument_uid
          AND c.owner_party_id IS NOT DISTINCT FROM matches.owner_party_id
          AND c.parcel_uid = matches.parcel_uid AND matches.decision = 'review'
          AND coalesce(matches.owner_name_variant, '') NOT IN ('trust', 'estate')
          AND coalesce(matches.debtor_name_variant, '') NOT IN ('trust', 'estate');
        -- Last, so no evidence lifts them: debts of a list that never says which were paid.
        UPDATE matches SET decision = 'review', corroborated_by = NULL
        WHERE debtor_party_id IN ({review_only_debtors()});
        {SOLD_LOTS_REVIEW_SQL if _table_exists(con, "sold_lots") else ""}
        -- Company names whose legal forms are of two kinds (org_forms): two registrations, so
        -- no evidence lifts a company rule's match of them above review.
        UPDATE matches SET decision = 'review', corroborated_by = NULL
        FROM org_forms f
        WHERE f.debtor_party_id = matches.debtor_party_id
          AND f.instrument_uid = matches.instrument_uid
          AND f.owner_party_id IS NOT DISTINCT FROM matches.owner_party_id
          AND f.parcel_uid = matches.parcel_uid AND starts_with(matches.rule_id, 'org_')
          AND matches.decision = 'auto';
        DROP TABLE org_forms;
        {owner_on_roll}
        -- The latest year that gives a value; in that year an appraisal before an assessment
        -- (an assessment can be a fraction of value), a value above 0 before a 0 (a row of
        -- land value only), then the lower of two (never overstated).
        CREATE TEMP TABLE parcel_value AS
        SELECT parcel_uid, coalesce(appraised_total, assessed_value) AS value
        FROM o_assess
        WHERE coalesce(appraised_total, assessed_value) IS NOT NULL
        QUALIFY row_number() OVER (PARTITION BY parcel_uid ORDER BY tax_year DESC NULLS LAST,
                                   appraised_total IS NULL,
                                   coalesce(appraised_total, assessed_value) <= 0,
                                   coalesce(appraised_total, assessed_value)) = 1;
        """,  # noqa: S608 - rule names are constants
    )
    if _table_exists(con, "xs_value"):  # parcels of the owner lookup (crossstate)
        con.execute("INSERT INTO parcel_value SELECT * FROM xs_value"
                    " WHERE parcel_uid NOT IN (SELECT parcel_uid FROM parcel_value)")  # fmt: skip
        drop_tables(con, "xs_value")
    con.execute(
        f"""
        CREATE TEMP TABLE value_estimates AS
        WITH lots AS (
            SELECT DISTINCT parcel_uid FROM matches
            WHERE decision = 'auto' AND parcel_uid IS NOT NULL
        ), v AS (
            SELECT parcel_uid, source_id, tax_year, 'appraised' AS basis, appraised_total AS value
            FROM o_assess WHERE appraised_total IS NOT NULL
            UNION ALL
            SELECT parcel_uid, source_id, tax_year, 'assessed', assessed_value
            FROM o_assess WHERE assessed_value IS NOT NULL
        ), d AS (
            SELECT DISTINCT v.* FROM v JOIN lots USING (parcel_uid)
        ), latest AS (
            SELECT *, tax_year = max(tax_year) OVER (PARTITION BY parcel_uid, source_id, basis)
                       AS latest
            FROM d
        )
        SELECT l.*,
               count(DISTINCT source_id) FILTER (WHERE latest AND basis = 'appraised')
                   OVER w AS appraised_sources,
               min(value) FILTER (WHERE latest AND basis = 'appraised') OVER w AS appraised_min,
               max(value) FILTER (WHERE latest AND basis = 'appraised') OVER w AS appraised_max,
               avg(value) FILTER (WHERE latest AND basis = 'appraised') OVER w AS appraised_avg
        FROM latest l
        WINDOW w AS (PARTITION BY parcel_uid);
        CREATE TEMP TABLE debtor_summary AS
        WITH liens AS (
            SELECT party_id, min(raw_name) AS debtor_name,
                   count(*) FILTER (WHERE doc_type <> 'LIS_PENDENS') AS liens,
                   -- A foreclosure filing claims mortgage debt, not a lien to buy, and its
                   -- outcome is not published: counted, never added to open_amount.
                   sum(CASE WHEN NOT released AND doc_type <> 'LIS_PENDENS'
                            THEN principal_amount END) AS open_amount,
                   count(*) FILTER (WHERE doc_type = 'LIS_PENDENS') AS foreclosure_filings,
                   max(recorded_on) FILTER (WHERE doc_type = 'LIS_PENDENS') AS last_foreclosure_on
            FROM (SELECT DISTINCT party_id, raw_name, instrument_uid, doc_type, recorded_on,
                         released, principal_amount
                  FROM debtors) GROUP BY party_id
        ), props AS (
            SELECT mp.debtor_party_id, count(*) AS parcels, sum(v.value) AS parcel_value
            FROM (SELECT DISTINCT debtor_party_id, parcel_uid FROM matches) mp
            LEFT JOIN parcel_value v ON v.parcel_uid = mp.parcel_uid
            GROUP BY mp.debtor_party_id
        ), rules AS (
            SELECT debtor_party_id, min(CASE rule_id {ranks} END) AS best_rank,
                   bool_or(decision = 'auto') AS has_auto
            FROM matches GROUP BY debtor_party_id
        )
        SELECT r.debtor_party_id, l.debtor_name, l.liens, l.open_amount, p.parcels,
               p.parcel_value, r.best_rank, r.has_auto, l.foreclosure_filings,
               l.last_foreclosure_on
        FROM rules r
        JOIN liens l ON l.party_id = r.debtor_party_id
        JOIN props p ON p.debtor_party_id = r.debtor_party_id;
    """,  # noqa: S608 - rule names are constants
    )
    drop_tables(con, "candidates", "roll_lot", "owner_name_variant", "debtor_name_variant")
    with step(con, "people merge"):
        identity.merge(con)
    con.execute("CREATE OR REPLACE TEMP TABLE debt_kind (source_id VARCHAR, kind VARCHAR)")
    kinds = sorted(debt_kinds().items())
    if kinds:
        con.executemany("INSERT INTO debt_kind VALUES (?, ?)", kinds)
    attrs, _restricted = kind_attributes()
    con.execute("CREATE OR REPLACE TEMP TABLE debt_form (source_id VARCHAR, legal_form VARCHAR)")
    forms = sorted((s, attrs[k]["legal_form"]) for s, k in kinds if k in attrs)
    if forms:
        con.executemany("INSERT INTO debt_form VALUES (?, ?)", forms)
    signal = ", ".join(f"'{f}'" for f in SIGNAL_FORMS)
    timed("people", PEOPLE_SUMMARY_SQL.format(signal_forms=signal))
    con.execute(CREDITOR_SQL)
    if _table_exists(con, "c_cp"):
        con.execute(COURT_CREDITOR_SQL)
    if _table_exists(con, "w_cp"):
        con.execute(WRIT_CREDITOR_SQL)
    con.execute(
        "CREATE OR REPLACE TEMP TABLE claim_detail (claim_uid VARCHAR, entry_method VARCHAR,"
        " defendant_represented BOOLEAN, court_level VARCHAR, service_method VARCHAR,"
        " served_on DATE, defendant_appeared BOOLEAN)"
    )
    if _table_exists(con, "c_jd"):
        con.execute(CLAIM_DETAIL_SQL)
    con.execute(
        "CREATE OR REPLACE TEMP TABLE claim_case (claim_uid VARCHAR, case_type VARCHAR,"
        " nature_of_suit VARCHAR)"
    )
    if _table_exists(con, "c_case_raw"):
        con.execute(CLAIM_CASE_SQL)
    con.execute(
        "CREATE OR REPLACE TEMP TABLE claim_attorney (claim_uid VARCHAR, attorney_names VARCHAR[])"
    )
    if _table_exists(con, "c_holder"):
        con.execute(CLAIM_ATTORNEY_SQL)
    timed("claims", CLAIMS_SQL.format(signal_forms=signal))
    drop_tables(con, "unit_pair", "claim_detail", "claim_case", "claim_attorney")


# A debt list that links more than this share of a run's owner parcels (and at least
# OUTLIER_FLOOR of them) is almost always a list that is not what it says: Gwinnett's weekly
# "delinquent" file carried the whole current tax roll and linked ~16% of Georgia's parcels.
OUTLIER_SHARE = 0.10
OUTLIER_FLOOR = 1000


def outliers(con: duckdb.DuckDBPyConnection) -> list[dict[str, object]]:
    """Debt sources whose automatic links cover an implausible share of the owner parcels."""
    rows = con.execute(
        "WITH tot AS (SELECT count(DISTINCT parcel_uid) AS n FROM owners),"
        " per AS (SELECT d.source_id, count(DISTINCT m.parcel_uid) AS n FROM matches m"
        " JOIN (SELECT DISTINCT instrument_uid, source_id FROM debtors) d"
        " USING (instrument_uid) WHERE m.decision = 'auto' AND m.parcel_uid IS NOT NULL"
        " GROUP BY 1)"
        " SELECT per.source_id, per.n, tot.n FROM per, tot"
        " WHERE per.n >= ? AND per.n > ? * tot.n ORDER BY per.n DESC, per.source_id",
        [OUTLIER_FLOOR, OUTLIER_SHARE],
    ).fetchall()
    return [{"source_id": sid, "parcels_linked": n, "owner_parcels": total,
             "share": round(n / total, 3)} for sid, n, total in rows]  # fmt: skip


def summary(con: duckdb.DuckDBPyConnection) -> dict[str, object]:
    def one(sql: str) -> object:
        row = con.execute(sql).fetchone()
        return None if row is None else row[0]

    by_rule = dict(
        con.execute("SELECT rule_id, count(*) FROM matches GROUP BY 1 ORDER BY 1").fetchall()
    )
    auto = "FROM debtor_summary WHERE has_auto"
    return {
        "debtor_parties": one("SELECT count(DISTINCT party_id) FROM debtors"),
        "owner_parties": one("SELECT count(DISTINCT party_id) FROM owners"),
        "matches_by_rule": by_rule,
        "debtors_matched_auto": one(f"SELECT count(*) {auto}"),
        "debtor_names_matched_auto": one(f"SELECT count(DISTINCT debtor_name) {auto}"),
        "debtors_matched_review_only": one(
            "SELECT count(*) FROM debtor_summary WHERE NOT has_auto"
        ),
        "open_amount_auto": one(f"SELECT round(sum(open_amount), 2) {auto}"),
        "parcel_value_auto": one(f"SELECT round(sum(parcel_value), 2) {auto}"),
        # Each judgment once, however many debtors it names (people totals count a joint
        # judgment once per debtor, since each is liable for it).
        "open_judgments_linked": one(
            "SELECT count(DISTINCT d.instrument_uid) FROM debtors d JOIN matches m"
            " ON m.instrument_uid = d.instrument_uid AND m.decision = 'auto'"
            " WHERE NOT d.released AND d.doc_type <> 'LIS_PENDENS'"
        ),
        "open_amount_linked_once": one(
            "SELECT round(sum(a), 2) FROM (SELECT any_value(d.principal_amount) AS a"
            " FROM debtors d JOIN matches m ON m.instrument_uid = d.instrument_uid"
            " AND m.decision = 'auto' WHERE NOT d.released AND d.doc_type <> 'LIS_PENDENS'"
            " GROUP BY d.instrument_uid)"
        ),
        # Open judgments and liens linked to an owner, and their amount, by kind of debt.
        "open_linked_by_kind": {
            k: {"count": n, "amount": a}
            for k, n, a in con.execute(
                "SELECT coalesce(k.kind, 'unlabeled'), count(*), round(sum(amount), 2) FROM ("
                " SELECT d.instrument_uid, any_value(d.source_id) AS source_id,"
                " any_value(d.principal_amount) AS amount FROM debtors d JOIN matches m"
                " ON m.instrument_uid = d.instrument_uid AND m.decision = 'auto'"
                " WHERE NOT d.released AND d.doc_type <> 'LIS_PENDENS' GROUP BY 1) x"
                " LEFT JOIN debt_kind k USING (source_id) GROUP BY 1 ORDER BY 1"
            ).fetchall()
        },
        "outlier_sources": outliers(con),
        "people": one("SELECT count(*) FROM people"),
        # Names shared by people the records do not show to be one (same_name.parquet).
        "same_name_not_confirmed": {
            "names": one("SELECT count(DISTINCT kind || name_key) FROM same_name"),
            "people": one("SELECT count(DISTINCT person_id) FROM same_name"),
        },
        "people_with_parcels": one("SELECT count(*) FROM people WHERE parcels > 0"),
        "people_open_amount_with_parcels": one(
            "SELECT round(sum(open_amount), 2) FROM people WHERE parcels > 0"
        ),
        "people_parcel_value": one(
            "SELECT round(sum(parcel_value), 2) FROM people WHERE parcels > 0"
        ),
    }


def run(
    lake: Path,
    out: Path,
    debtor_sources: list[str],
    owner_sources: list[str],
    mortgage_sources: list[str] | None = None,
    link_sources: list[str] | None = None,
    street_town: bool = False,
    parcel_on_lien: bool = False,
    court_sources: list[str] | None = None,
    writ_sources: list[str] | None = None,
    registry_sources: list[str] | None = None,
    debtor_doc_types: list[str] | dict[str, list[str]] | None = None,
    bankruptcy_sources: list[str] | None = None,
    deed_sources: list[str] | None = None,
    record_owner_sources: list[str] | None = None,
    state_fips: str | None = None,
    out_of_state: tuple[Path, str] | None = None,
) -> dict[str, object]:
    from equity.matching import (
        bankruptcy,
        decisions,
        derived_facts,
        entities,
        equity,
        graph,
        holders,
        lien_status,
        payoffs,
        refused,
        review,
        transfers,
    )

    con = connect(lake, debtor_sources, owner_sources, parcel_on_lien, court_sources,
                  writ_sources, debtor_doc_types, record_owner_sources,
                  out_of_state, link_sources)  # fmt: skip
    match(con, street_town, parcel_on_lien, bool(court_sources), lake, registry_sources)
    with step(con, "payoffs"):
        payoffs.label(con, lake, sorted({*debtor_sources, *(court_sources or []),
                                         *(writ_sources or [])}))  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    spooled = tempfile.TemporaryDirectory(dir=out, prefix=".spool-")
    folder = Path(spooled.name)
    inputs = explain_changes.record(con, out, lake, owner_sources)
    with step(con, "spool"):
        spool(con, folder, *MATCH_TABLES)
        compact(con, folder)
    with step(con, "review"):
        review.build(con)
    with step(con, "decisions"):
        decisions.build(con)
        spool(con, folder, "match_decision", "review_queue")
    tables = [
        "matches",
        "debtor_summary",
        "people",
        "person_of",
        "same_name",
        "claims",
        "review_queue",
        "value_estimates",
        "refused_debtors",
    ]
    tables.extend(decisions.TABLES)
    if registry_sources:
        with step(con, "companies"):
            entities.compute(con, lake, registry_sources, state_fips)
            spool(con, folder, *entities.TABLES, "biz", "biz_key_id")
            compact(con, folder)
        tables.extend(entities.TABLES)
    if bankruptcy_sources:
        with step(con, "bankruptcy"):
            bankruptcy.compute(con, lake, bankruptcy_sources, state_fips)
            drop_tables(con, "bk_debtor", "bk_name_variant")
        tables.extend(bankruptcy.TABLES)
    if deed_sources:  # after entities: the nominee check reads company_people
        with step(con, "transfers"):
            transfers.compute(con, lake, deed_sources)
            drop_tables(con, "transfer_hits", "grantee_summary", "open_debt",
                        "deed_name_variant", "petition_after_deed")  # fmt: skip
            spool(con, folder, "deed_inst", "deed_lot", "deed_party", *transfers.TABLES)
            compact(con, folder)
        tables.extend(transfers.TABLES)
        limit = transfers.nominal_max()
        con.execute(SALE_VALUE_SQL.format(above=0.0 if limit is None else limit))
    if mortgage_sources:
        with step(con, "mortgages"):
            equity.compute(con, lake, mortgage_sources, link_sources or [])
            lien_status.compute(con, lake, mortgage_sources)
            drop_tables(con, "m_docs", "m_ks", "ls_mortgage", "ls_release", "cited",
                        "party_release", "debtor_mortgages", "debtor_checked")  # fmt: skip
            spool(con, folder, "m_names", "mortgage_status")
        tables.append("mortgage_status")
    lien_status.add_judgments(con, lake, sorted(set(debtor_sources) | set(court_sources or [])))
    drop_tables(con, "ls_ce")
    tables.extend(lien_status.TABLES)
    stated_share(con, lake, owner_sources, bool(mortgage_sources))
    spool(con, folder, "debtor_summary", "value_estimates", "lien_status")
    compact(con, folder)
    # after every step whose tables it reads (transfers, entities, equity, lien_status)
    run_sources = sorted({
        *debtor_sources, *owner_sources, *(registry_sources or []), *(court_sources or []),
        *(writ_sources or []), *(deed_sources or []), *(record_owner_sources or []),
        *(mortgage_sources or [])})  # fmt: skip
    with step(con, "derived facts"):
        derived_facts.compute(con, lake, folder, run_sources, owner_sources, deed_sources,
                              court_sources, registry_sources, mortgage_sources)  # fmt: skip
    tables.extend(derived_facts.TABLES)
    unspool(con, folder, "deed_lot", "deed_party", "m_names", "match_subject", "subject_of",
            "subjects", "parcel_value")  # fmt: skip
    compact(con, folder)
    ucc_filings(con, lake, debtor_sources)
    tables.append("ucc_filings")
    coverage(con, lake, run_sources, court_sources or [])
    tables.append("coverage")
    with step(con, "holders"):
        holders.compute(con, lake, run_sources)  # reads claims
    tables.extend(holders.TABLES)
    # last: it reads every step's links (and identifiers from every source the run reads)
    with step(con, "graph"):
        graph.compute(con, lake, run_sources)
    tables.extend(graph.TABLES)
    with step(con, "write"):
        for table in tables:
            path, done = out / f"{table}.parquet", folder / f"{table}.parquet"
            if done.exists():  # spooled: the file itself, not a second copy on a full disk
                path.unlink(missing_ok=True)
                path.hardlink_to(done)
                continue
            con.execute(f"COPY {table} TO '{path.as_posix()}' "
                        "(FORMAT PARQUET, COMPRESSION ZSTD)")  # fmt: skip
    result = summary(con)
    result["inputs"] = inputs
    result["payoffs_not_checked"] = payoffs.summary(con)
    result["refused_debtors"] = refused.summary(con)
    result["review"] = review.summary(con)
    result["decisions"] = decisions.append_log(con, out)
    if registry_sources:
        result["registries"] = entities.summary(con)
    if bankruptcy_sources:
        result["bankruptcy"] = bankruptcy.summary(con)
    if deed_sources:
        result["transfers"] = transfers.summary(con)
    if mortgage_sources:
        result |= equity.summary(con)
    result |= lien_status.summary(con)
    result["derived_facts"] = derived_facts.summary(con)
    result["graph"] = graph.summary(con)
    (out / "summary.json").write_text(json.dumps(result, indent=2, default=str))
    con.close()
    spooled.cleanup()
    return result


# A deed's stated price as a value of the one auto-matched lot it conveys (a price for
# several lots is no one lot's value), by deed year: basis 'sale', the latest marked per
# parcel and source. Prices at or under rules.yaml nominal_consideration_max (once set) are no
# sale value. The appraisal figures of the parcel's other rows are repeated.
SALE_VALUE_SQL = """
INSERT INTO value_estimates BY NAME
WITH one AS (
    SELECT instrument_uid, any_value(parcel_uid) AS parcel_uid FROM deed_lot
    GROUP BY instrument_uid HAVING count(DISTINCT parcel_uid) = 1
), s AS (
    SELECT DISTINCT o.parcel_uid, i.source_id, year(i.recorded_on) AS tax_year,
           'sale' AS basis, i.consideration AS value, i.recorded_on
    FROM one o JOIN deed_inst i USING (instrument_uid)
    WHERE i.consideration > {above!r}
      AND o.parcel_uid IN (SELECT parcel_uid FROM matches
                           WHERE decision = 'auto' AND parcel_uid IS NOT NULL)
), a AS (
    SELECT parcel_uid, any_value(appraised_sources) AS appraised_sources,
           any_value(appraised_min) AS appraised_min, any_value(appraised_max) AS appraised_max,
           any_value(appraised_avg) AS appraised_avg
    FROM value_estimates GROUP BY parcel_uid
)
SELECT s.parcel_uid, s.source_id, s.tax_year, s.basis, s.value,
       s.recorded_on = max(s.recorded_on) OVER (PARTITION BY s.parcel_uid, s.source_id)
           AS latest,
       a.appraised_sources, a.appraised_min, a.appraised_max, a.appraised_avg
FROM s LEFT JOIN a USING (parcel_uid)
"""


# A UCC financing statement's lapse date is the one the filing office publishes on the
# filing loaded (or.sos.ucc and ct.sots.liens load original filings only, co.sos.ucc the
# latest transaction): a continuation not loaded can have moved it, so past_lapse_date reads
# "past the stated lapse date", not "lapsed". The debtor is not tied to a person here unless
# the run counts the filing as a debt (person_of).
UCC_COLS = {"instrument_uid": "VARCHAR", "source_id": "VARCHAR", "doc_type": "VARCHAR",
            "recorded_on": "DATE", "maturity_date": "DATE"}  # fmt: skip
UCC_SQL = """
CREATE OR REPLACE TEMP TABLE ucc_filings AS
WITH f AS (
    SELECT instrument_uid, any_value(source_id) AS source_id, min(recorded_on) AS filed_on,
           max(maturity_date) AS lapse_on
    FROM ucc_inst WHERE doc_type = 'FIXTURE_FILING' {restricted}
    GROUP BY instrument_uid
), names AS (
    SELECT ip.instrument_uid,
           list(DISTINCT p.raw_name ORDER BY p.raw_name)
               FILTER (WHERE ip.role = 'debtor' AND p.raw_name IS NOT NULL) AS debtor_names,
           list(DISTINCT p.raw_name ORDER BY p.raw_name)
               FILTER (WHERE ip.role = 'creditor' AND p.raw_name IS NOT NULL)
               AS secured_party_names,
           list(DISTINCT po.person_id ORDER BY po.person_id)
               FILTER (WHERE ip.role = 'debtor' AND po.person_id IS NOT NULL) AS person_ids
    FROM d_ip ip JOIN f USING (instrument_uid)
    LEFT JOIN d_party p ON p.party_id = ip.party_id
    LEFT JOIN person_of po ON po.party_id = ip.party_id
    GROUP BY ip.instrument_uid
)
SELECT f.instrument_uid AS filing_uid, f.source_id, f.filed_on, f.lapse_on,
       a.as_of, f.lapse_on < a.as_of AS past_lapse_date,
       EXISTS (SELECT 1 FROM d_ref r WHERE r.to_uid = f.instrument_uid
               AND r.ref_type = 'releases') AS released,
       coalesce(n.debtor_names, []) AS debtor_names,
       coalesce(n.secured_party_names, []) AS secured_party_names,
       coalesce(n.person_ids, []) AS person_ids
FROM f LEFT JOIN names n USING (instrument_uid) CROSS JOIN df_as_of a
ORDER BY f.source_id, f.filed_on NULLS LAST, f.instrument_uid
"""


def ucc_filings(con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str]) -> None:
    """`ucc_filings` (after derived_facts, whose as_of it reads; see UCC_SQL)."""
    _view(con, "ucc_inst", lake, sources, "instrument", UCC_COLS)
    restricted = restricted_filter().replace(" i.source_id", " source_id")
    con.execute(UCC_SQL.format(restricted=restricted))


# The share of the title a matched owner holds, where its roll owner string states one
# (lake title_vesting, latest roll date per parcel and owner): stated_share_pct when every
# parcel the debtor is matched to states the same share, and equity_share_est = equity_est
# times that share. Different or missing shares leave both empty: a share is never assumed.
VESTING_COLS = {"parcel_uid": "VARCHAR", "party_id": "VARCHAR", "share_pct": "DOUBLE",
                "share_stated": "BOOLEAN", "valid_from": "DATE"}  # fmt: skip
SHARE_SQL = """
CREATE OR REPLACE TEMP TABLE debtor_summary AS
WITH v AS (
    SELECT parcel_uid, party_id, share_pct FROM o_vesting WHERE share_stated
    QUALIFY row_number() OVER (PARTITION BY parcel_uid, party_id
                               ORDER BY valid_from DESC, share_pct) = 1
), s AS (
    SELECT m.debtor_party_id, count(*) AS lots, count(v.share_pct) AS stated,
           min(v.share_pct) AS lo, max(v.share_pct) AS hi
    FROM (SELECT DISTINCT debtor_party_id, parcel_uid, owner_party_id FROM matches
          WHERE parcel_uid IS NOT NULL) m
    LEFT JOIN v ON v.parcel_uid = m.parcel_uid AND v.party_id = m.owner_party_id
    GROUP BY m.debtor_party_id
), one AS (
    SELECT debtor_party_id, lo AS share FROM s WHERE stated = lots AND lo = hi
)
SELECT d.*, one.share AS stated_share_pct{equity}
FROM debtor_summary d LEFT JOIN one USING (debtor_party_id)
"""


def stated_share(
    con: duckdb.DuckDBPyConnection, lake: Path, owner_sources: list[str], equity: bool
) -> None:
    """debtor_summary.stated_share_pct, and with recorder sources equity_share_est
    (see SHARE_SQL)."""
    _view(con, "o_vesting", lake, owner_sources, "title_vesting", VESTING_COLS)
    col = ", d.equity_est * one.share / 100 AS equity_share_est" if equity else ""
    con.execute(SHARE_SQL.format(equity=col))


COVERAGE_SQL = """
CREATE OR REPLACE TEMP TABLE coverage AS
SELECT source_id, jurisdiction AS county_fips, record_type, min(on_) AS first_on,
       max(on_) AS last_on, count(DISTINCT uid) AS records
FROM (SELECT source_id, jurisdiction, coalesce(doc_type, 'UNKNOWN') AS record_type,
             recorded_on AS on_, instrument_uid AS uid FROM cov_inst
      UNION ALL
      SELECT source_id, jurisdiction, 'COURT_JUDGMENT', entered_on, judgment_uid FROM cov_judg)
WHERE source_id IS NOT NULL AND on_ IS NOT NULL
GROUP BY ALL
ORDER BY source_id, county_fips NULLS LAST, record_type
"""


def coverage(
    con: duckdb.DuckDBPyConnection, lake: Path, sources: list[str], court_sources: list[str]
) -> None:
    """`coverage`: what the run's sources hold, per source, county (the record's jurisdiction)
    and record type (doc type, or COURT_JUDGMENT): first and last dates and distinct records.
    What was loaded, not whether it is complete: nothing reads it to decide a status
    (lien_status reads only the lake's record_coverage, which a source must state)."""
    _view(con, "cov_inst", lake, sources, "instrument")
    _view(con, "cov_judg", lake, court_sources, "judgment")
    con.execute(COVERAGE_SQL)


# Docket sources with no judgments of their own, only the full party names of dockets a
# judgment source names with cut names (see _court_debtors): CourtListener's docket file for
# the FJC IDB judgments.
DOCKET_NAME_SOURCES = ["us.courtlistener.dockets"]
# Federal court money judgments (FJC IDB, its CourtListener copy, EPA judicial cases): every
# run matches the ones in its owners' counties, with the IDB dockets' full names.
FEDERAL_COURTS = ["us.fjc.idb.civil_judgments", "us.fjc.idb.direct.civil_judgments",
                  "us.epa.echo.judicial_cases", *DOCKET_NAME_SOURCES]  # fmt: skip
# National debt lists every run reads as debtors (they link only where a debtor matches one
# of the run's owners): SBA 7(a)/504 and PPP loans charged off, mine safety penalties past due
# (unpaid by definition, with the mine's county) and EPA penalty and cost recovery orders (the
# list does not say which were paid).
FEDERAL_DEBTS = [
    "us.sba.chargeoffs",
    "us.sba.ppp_chargeoffs",
    "us.dol.msha_assessed_penalties",
    "us.epa.echo.administrative_orders",
]
# Debt lists that never say which debts were paid: their matches stay 'review' whatever the
# evidence, directly or through a company. EPA's penalty orders go back to 1978 (owner's ruling,
# 2026-12-29: in review until we know which were paid).
REVIEW_ONLY_DEBTS = ["us.epa.echo.administrative_orders"]


def review_only_debtors() -> str:
    """SQL: the debtor parties of the lists in REVIEW_ONLY_DEBTS."""
    return (
        "SELECT party_id FROM debtors WHERE source_id IN "  # noqa: S608 - fixed source ids
        f"({', '.join(_q(s) for s in REVIEW_ONLY_DEBTS)})"
    )


STATES: dict[str, dict[str, Any]] = {
    "NY": {
        "debtors": ["ny.nyc.acris.personal", "ny.nyc.evictions", "ny.nyc.hpd_hwo_charges",
                    "ny.nyc.hpd_omo_charges",
                    "ny.dtf.child_support_warrants", "ny.dtf.tax_warrants", "ny.nyc.acris.real",
                    "ny.steuben.delinquent_taxes",
                    # DTF top-100 pages: warrants older than the open data (newer ones skipped)
                    "ny.dtf.top100_individuals", "ny.dtf.top100_businesses",
                    "ny.nyc.hpd_litigation", "ny.nyc.oath.judgments",
                    "ny.tompkins.foreclosure_parcels", "ny.albany.delinquent_parcels",
                    "ny.nassau.delinquent_general_taxes", "ny.nassau.delinquent_school_taxes",
                    "ny.erie.in_rem_delinquent_taxes"],
        "owners": ["ny.local_rolls.parcels", "ny.statewide.parcels", "ny.nyc.parcels"],
        "mortgages": ["ny.nyc.acris.real"],
        "links": ["ny.nyc.dof.condo_units"],
        "courts": ["ny.westchester.civil_judgments", *FEDERAL_COURTS],
        "registries": ["ny.sos.business", "ny.sos.name_history"],
        "deeds": ["ny.nyc.acris.real", "ny.sullivan.conveyances"],
        "record_owners": ["ny.nyc.dob_permits", "ny.nyc.dob_job_filings",
                          "ny.nyc.dob_legacy_permits", "ny.nyc.dob_electrical_permits",
                          "ny.nyc.lpc_permits", "ny.nyc.tax_commission_actions"],
    },
    # CT parcel data has no owner ZIP (Mailing_Zip is empty statewide): street + town instead.
    # Allegheny's parcel layer has no owner names, but its liens name the parcel (PIN).
    "PA-ALLEGHENY": {"debtors": ["pa.allegheny.sheriff_sales",
                    "pa.allegheny.delinquent_real_estate_taxes",
                                 "pa.allegheny.conservatorship_filings",
                                 "pa.allegheny.foreclosures", "pa.allegheny.tax_liens",
                                 "pa.pittsburgh.tax_delinquency", "pa.pittsburgh.treasury_sales",
                                 "pa.pittsburgh.pli_violation_citations"],
                     "owners": ["pa.allegheny.parcels", "pa.allegheny.assessments"],
                     "registries": ["pa.dos.business"], "parcel_on_lien": True,
                     "courts": FEDERAL_COURTS,
                     # OPA sale transactions since 2012 (prices, no names), keyed by PARID;
                     # Hampton Township's own deed table names seller and buyer.
                     "deeds": ["pa.allegheny.property_sales", "pa.hampton_twp.property_sales"],
                     "record_owners": ["pa.pittsburgh.pli_permits",
                                       "pa.pittsburgh.condemned_properties"]},
    "CT": {"debtors": ["ct.sots.liens", "ct.enfield.delinquent_taxes"],
           "owners": ["ct.statewide.parcels"], "street_town": True,
           "registries": ["ct.sos.business"], "courts": FEDERAL_COURTS,
           "deeds": ["ct.cama.sales"]},
    # Baltimore City: environmental citation liens name the parcel (block/lot), not a person.
    "MD-BALTIMORE": {"debtors": ["md.baltimore_city.citation_liens",
                                 "md.baltimore_city.in_rem_candidates",
                                 "md.baltimore_city.tax_lien_certificate_sale",
                                 "md.baltimore_city.tax_sale_2026"],
                     "owners": ["md.baltimore_city.parcels"], "parcel_on_lien": True,
                     "deeds": ["md.sdat.transfers_1", "md.sdat.transfers_2",
                               "md.sdat.transfers_3"],
                     "courts": FEDERAL_COURTS},
    # Travis: delinquent property tax accounts and tax-suit judgments, by owner name.
    # Dallas County Tax Office TRW roll: delinquent accounts by Dallas CAD account, the key of
    # the city's copy of the certified roll (Dallas and a one-mile buffer).
    "TX-DALLAS": {"debtors": ["tx.dallas.tax_roll_delinquent",
                              "tx.dallas.personal_property_delinquent",
                              "tx.dallas.mineral_tax_delinquent"],
                  "owners": ["tx.dallas_city.parcels", "tx.dallas.cad_roll"],
                  "parcel_on_lien": True,
                  "courts": ["tx.dallas.county_civil_judgments", *FEDERAL_COURTS]},
    # Tarrant County Tax Office roll: delinquent accounts with owners and mailing addresses
    # (no parcel id in the statewide form), matched by name and address, as for Travis.
    "TX-TARRANT": {"debtors": ["tx.tarrant.tax_roll_delinquent",
                               "tx.tarrant.personal_property_delinquent",
                               "tx.tarrant.mineral_tax_delinquent"],
                   "owners": ["tx.statewide.parcels", "tx.tarrant.mineral_interests"],
                   "parcel_on_lien": True,
                   "courts": ["tx.tarrant.constable3_writ_sales",
                              "tx.tarrant.county_civil_judgments", *FEDERAL_COURTS]},
    "TX-COLLIN": {"debtors": ["tx.collin.tax_roll_delinquent",
                              "tx.collin.personal_property_delinquent"],
                  "owners": ["tx.statewide.parcels"],
                  "parcel_on_lien": True, "courts": FEDERAL_COURTS},
    "TX-DENTON": {"debtors": ["tx.denton.tax_roll_delinquent",
                              "tx.denton.personal_property_delinquent",
                              "tx.denton.mineral_tax_delinquent"],
                  "owners": ["tx.statewide.parcels"], "parcel_on_lien": True,
                  "courts": ["tx.denton.county_civil_judgments",
                             "tx.denton.jp_civil_judgments", *FEDERAL_COURTS]},
    "TX-TRAVIS": {"debtors": ["tx.travis.tax_delinquent"],
                  "owners": ["tx.statewide.parcels", "tx.travis.cad_roll"],
                  "courts": ["tx.travis.jp_civil_judgments", *FEDERAL_COURTS]},
    # Omaha: tax sale certificates (named taxpayers) and county-held liens (PIN only).
    # Plus Nebraska's statewide delinquent-taxpayer list (named, with address) and Sarpy's
    # owners (the Omaha suburbs).
    # Nebraska's statewide layer has no owner names: the statewide delinquent-taxpayer list
    # and delinquent real-property lists against the
    # Lancaster, Cass, Douglas and Sarpy owner layers.
    "NE-COUNTIES": {"debtors": ["ne.dor.delinquent_real_property", "ne.dor.delinquent_taxpayers"],
                    "courts": FEDERAL_COURTS, "parcel_on_lien": True,
                    # The other 30: owner searches of Nebraska Assessors Online.
                    "owners": ["ne.cass.parcels", "ne.douglas.parcels", "ne.hall.parcels",
                               "ne.lancaster.parcels", "ne.sarpy.parcels",
                               "ne.thayer.parcels", "ne.adams.parcels",
                               "ne.washington.parcels",
                               "ne.banner.parcels", "ne.boyd.parcels",
                               "ne.brown.parcels", "ne.buffalo.parcels", "ne.cherry.parcels",
                               "ne.cheyenne.parcels", "ne.clay.parcels", "ne.colfax.parcels",
                               "ne.cuming.parcels", "ne.custer.parcels", "ne.dawson.parcels",
                               "ne.deuel.parcels", "ne.franklin.parcels", "ne.gosper.parcels",
                               "ne.greeley.parcels", "ne.jefferson.parcels", "ne.kearney.parcels",
                               "ne.keith.parcels", "ne.kimball.parcels", "ne.merrick.parcels",
                               "ne.morrill.parcels", "ne.nuckolls.parcels", "ne.pawnee.parcels",
                               "ne.phelps.parcels", "ne.pierce.parcels", "ne.richardson.parcels",
                               "ne.scotts_bluff.parcels", "ne.sioux.parcels", "ne.webster.parcels"],
                    # Statewide last sales (prices, no names), keyed as these county rolls are;
                    # Lancaster's qualified sales 2013-2018.
                    "deeds": ["ne.statewide.last_sale",
                              "ne.lancaster.property_sales_2013_2018",
                              "ne.richardson.property_sales"]},
    "NE-DOUGLAS": {"debtors": ["ne.douglas.tax_liens", "ne.dor.delinquent_taxpayers"],
                   "owners": ["ne.douglas.parcels", "ne.sarpy.parcels"],
                   "parcel_on_lien": True, "courts": FEDERAL_COURTS,
                   "deeds": ["ne.statewide.last_sale"]},
    # Colorado: federal tax and statutory (hospital, other) liens from the SOS UCC system;
    # UCC financing statements name debtors too but are not debts owed on a judgment or lien.
    # Lake County's tax lien sale list names the owner and the parcel. Douglas County
    # sheriff's sale notices name the judgment debtors (defendants) and the judgment amount.
    "CO": {"debtors": ["co.dor.delinquent_taxpayers", "co.douglas.tax_lien_sale",
                       "co.douglas.tax_liens", "co.lake.tax_lien_sale",
                       "co.saguache.tax_lien_sale", "co.sos.ucc", "co.douglas.sheriff_sales",
                       "co.larimer.sheriff_sales", "co.pueblo.tax_lien_sale",
                       "co.arapahoe.delinquent_personal_property",
                       "co.el_paso.delinquent_personal_property"],
           "debtor_doc_types": {"co.sos.ucc": ["TAX_LIEN_FEDERAL", "STATUTORY_LIEN"]},
           "owners": ["co.statewide.parcels", "co.chaffee.parcels",
                      "co.cheyenne.parcels",
                      "co.costilla.parcels",
                      "co.dolores.parcels",
                      "co.kitcarson.parcels",
                      "co.logan.parcels",
                      "co.riogrande.parcels",
                      "co.yuma.parcels",
                      "co.archuleta.parcels",
                      "co.lasanimas.parcels",
                      "co.montrose.parcels",
                      "co.garfield.parcels",
                      "co.sedgwick.parcels"],
           "registries": ["co.sos.business"],
           "parcel_on_lien": True, "courts": FEDERAL_COURTS,
           "deeds": ["co.adams.property_sales", "co.boulder.recorded_documents",
                     "co.denver.property_sales",
                     "co.douglas.property_sales", "co.saguache.property_sales",
                     "co.san_miguel.sales_documents", "co.statewide.last_sale",
                     "co.washington.property_sales", "co.weld.property_sales"]},
    # Detroit blight judgments name both the owner and the ticketed parcel (same parcel_id as
    # the Detroit assessor layer), as does Wayne County's forfeited-property list (its named
    # parties are interested parties, not debtors, so each parcel's owner stands in for the
    # debt); Harris tax-suit judgments name the HCAD account; Washington
    # County sheriff sales list every parcel sold.
    "MI-DETROIT": {"debtors": ["mi.detroit.blight_judgments", "mi.wayne.forfeited_property"],
                   "owners": ["mi.wayne.parcels"],
                   "parcel_on_lien": True, "courts": FEDERAL_COURTS,
                   "deeds": ["mi.detroit.property_sales"],
                   "record_owners": ["mi.detroit.demolition_permits",
                                     "mi.detroit.trades_permits",
                                     "mi.detroit.vacant_property_registrations"]},
    # Bexar County Clerk foreclosure notices (mortgage and tax): no names, each property
    # matched by its address to the statewide parcel at that situs.
    "TX-BEXAR": {"debtors": ["tx.bexar.mortgage_foreclosures", "tx.bexar.tax_foreclosures"],
                 "owners": ["tx.statewide.parcels"], "parcel_on_lien": True,
                 "courts": FEDERAL_COURTS},
    "TX-HARRIS": {"debtors": ["tx.harris.tax_judgments", "tx.tceq.civil_judgments",
                              "tx.tceq.administrative_orders", "tx.harris.delinquent_taxes"],
                  "owners": ["tx.statewide.parcels", "tx.harris.cad_roll"],
                  "parcel_on_lien": True,
                  "courts": ["tx.harris.jp.civil_judgments", "tx.harris.district.civil_judgments",
                             "tx.fort_bend.constable_sales", *FEDERAL_COURTS],
                  # County Clerk real property index: deeds for the transfer facts. Its deeds
                  # of trust and releases are not tied to parcels yet, so not "mortgages".
                  "deeds": ["tx.harris.clerk.rp"]},
    # Hillsborough: recorded judgments and liens (Official Records index), civil judgments,
    # and judgment debtors under a writ of garnishment (with their address).
    "FL": {"debtors": ["fl.hillsborough.or", "fl.dor.tax_warrants", "fl.hernando.or",
                       "fl.putnam.or", "fl.broward.tax_certificates", "fl.lee.nuisance_liens",
                       "fl.miami_dade.code_liens", "fl.miami_dade.code_collections",
                       "fl.miami_dade.waste_judgments", "fl.miami_dade.building_liens",
                       "fl.palm_beach.county_held_certificates",
                       "fl.sarasota.county_held_certificates",
                       "fl.putnam.lands_available", "fl.suwannee.foreclosure_sales",
                       "fl.taylor.foreclosure_sales", "fl.holmes.foreclosure_sales",
                       "fl.dixie.foreclosure_sales"],
           # DOR's NAL roll adds homestead flags, values and mailing line 2 to the statewide
           # layer's owners; NAP (tangible personal property) names business owners.
           "owners": ["fl.statewide.parcels", "fl.dor.nal"],
           "registries": ["fl.dor.nap"],
           "courts": ["fl.hillsborough.civil.cases", "fl.citrus.civil",
                      "fl.duval.sheriff_writ_sales", "fl.palm_beach.sheriff_writ_sales",
                      *FEDERAL_COURTS],
           "writs": ["fl.hillsborough.garnishment"], "parcel_on_lien": True,
           # DOR's sale data file: every sale of the roll year in all 67 counties (prices,
           # no names), keyed <FIPS5>-<PARCEL_ID> as the NAL roll is.
           "deeds": ["fl.hillsborough.or", "fl.hernando.or", "fl.putnam.or", "fl.dor.sdf",
                     "fl.orange.property_sales", "fl.franklin.property_sales",
                     "fl.gilchrist.property_sales",
                     "fl.suwannee.property_sales", "fl.wakulla.property_sales"],
           "record_owners": ["fl.cape_coral.building_permits", "fl.miami_dade.building_permits",
                             "fl.orlando.permit_applications"]},
    # PA L&I lists name employers statewide; county parcel layers with owner names.
    "PA": {"debtors": ["pa.lehigh.sheriff_sales", "pa.montgomery.sheriff_sales",
                       "pa.adams.sheriff_sales", "pa.bradford.sheriff_sales",
                       "pa.butler.sheriff_sales", "pa.greene.sheriff_sales",
                       "pa.luzerne.sheriff_sale_listings", "pa.lycoming.sheriff_sales",
                       "pa.susquehanna.sheriff_sales",
                       "pa.pike.judicial_sale", "pa.carbon.judicial_sale",
                       "pa.philadelphia.sheriff_sales",
                    "pa.berks.upset_sale_unsold", "pa.cumberland.tax_sales",
                       "pa.dli.bllc_noncompliance", "pa.dli.bwc_noncompliance",
                       "pa.dli.uc_liens", "pa.montgomery.judicial_sale",
                       "pa.montgomery.upset_sale", "pa.philadelphia.li_fines",
                       "pa.philadelphia.tax_delinquencies", "pa.washington.judicial_sales",
                       "pa.washington.repository_sales", "pa.washington.sheriff_sales",
                       "pa.washington.upset_sales", "pa.west_chester.upset_sale",
                       "pa.luzerne.sheriff_sales"],
           "owners": ["pa.berks.parcels", "pa.bucks.parcels", "pa.chester.parcels",
                      "pa.erie.parcels", "pa.franklin.parcels", "pa.lancaster.parcels",
                      "pa.mercer.parcels", "pa.montgomery.parcels", "pa.philadelphia.parcels",
                      "pa.washington.parcels", "pa.york.parcels", "pa.cumberland.parcels",
                      "pa.luzerne.parcels", "pa.mckean.parcels", "pa.crawford.parcels",
                      "pa.greene.parcels", "pa.beaver.parcels", "pa.northumberland.parcels",
                      "pa.adams.parcels", "pa.bedford.parcels", "pa.bradford.parcels",
                      "pa.butler.parcels", "pa.carbon.parcels", "pa.centre.parcels",
                      "pa.clearfield.parcels", "pa.fayette.parcels", "pa.forest.parcels",
                      "pa.huntingdon.parcels", "pa.indiana.parcels", "pa.jefferson.parcels",
                      "pa.juniata.parcels", "pa.lebanon.parcels", "pa.lycoming.parcels",
                      "pa.monroe.parcels", "pa.northampton.parcels", "pa.pike.parcels",
                      "pa.potter.parcels", "pa.somerset.parcels", "pa.sullivan.parcels",
                      "pa.tioga.parcels", "pa.venango.parcels", "pa.warren.parcels",
                      "pa.wyoming.parcels", "pa.cameron.parcels", "pa.dauphin.parcels",
                      "pa.schuylkill.parcels", "pa.snyder.parcels", "pa.union.parcels"],
           "parcel_on_lien": True,
           # County prothonotaries. A county whose parcel layer (with owners) is not above
           # matches nothing until it is; Wayne's layer may not be read.
           "courts": ["pa.montgomery.civil_judgments", "pa.lancaster.civil_judgments",
                      "pa.york.civil_judgments", "pa.cumberland.civil_judgments",
                      "pa.wayne.civil_judgments", "pa.dauphin.civil_judgments",
                      "pa.butler.civil_judgments", "pa.bradford.civil_judgments",
                      "pa.greene.civil_judgments",
                      "pa.centre.civil_judgments", "pa.indiana.civil_judgments",
                      "pa.lackawanna.civil_judgments", "pa.lebanon.civil_judgments",
                      "pa.lycoming.civil_judgments", "pa.northampton.civil_judgments",
                      "pa.northampton.suit_judgments",
                      *FEDERAL_COURTS],
           "street_town": True,
           # Philadelphia RTT: mortgages and satisfactions on OPA lots (42101-<opa>), netted
           # by the owner-approved paid rules in equity.py; also the deed source for transfers.
           "deeds": ["pa.philadelphia.rtt"], "mortgages": ["pa.philadelphia.rtt"],
           "record_owners": ["pa.philadelphia.permits", "pa.philadelphia.violations",
                             "pa.philadelphia.appeals", "pa.philadelphia.clean_seal",
                             "pa.philadelphia.demolitions"]},
    # The PA and VT lists publish street and town but no ZIP: street + town rules, as in CT.
    "VT": {"debtors": ["vt.tax.top100_individuals", "vt.tax.top100_businesses",
                       "vt.guildhall.delinquent_taxes", "vt.pittsford.delinquent_taxes",
                       "vt.plymouth.delinquent_taxes", "vt.readsboro.delinquent_taxes",
                       "vt.shrewsbury.delinquent_taxes", "vt.warren.delinquent_taxes",
                       "vt.west_fairlee.delinquent_taxes",
                       "vt.sandgate.delinquent_taxes",
                       "vt.peacham.delinquent_taxes",
                       "vt.rochester.delinquent_taxes",
                       "vt.dorset.delinquent_taxes",
                       "vt.hartland.delinquent_taxes",
                       "vt.johnson.delinquent_taxes"],
           "owners": ["vt.statewide.parcels"], "courts": FEDERAL_COURTS,
           "street_town": True,
           "deeds": ["vt.tax.property_transfers", "vt.tax.property_transfers_archive"]},
    # Chicago DOAH cites the property's street address with no ZIP: street + town rules.
    "IL-COOK": {"debtors": ["il.chicago.building_scofflaws", "il.cook.annual_tax_sale",
                            "il.cook.scavenger_sale", "il.cook.recorder_foreclosures_2011",
                            "il.cook.recorder_foreclosures_2012",
                    "il.chicago.doah_judgments", "il.chicago.doe_judgments",
                            "il.chicago.vacant_building_judgments"], "owners": ["il.cook.parcels"],
                "deeds": ["il.cook.sales", "il.ptax.transfers"],
                "courts": FEDERAL_COURTS, "street_town": True},
    # New Orleans code judgments name the parcel (GeoPIN), not the owner.
    "LA-NOLA": {"debtors": ["la.orleans.sheriff_sales", "la.nola.code_hearing_judgments"],
                "owners": ["la.orleans.parcels"],
                "courts": FEDERAL_COURTS, "parcel_on_lien": True,
                "record_owners": ["la.nola.permits"]},
    # Cincinnati lot abatement cites the property's address only: its parcel is found by
    # situs address (LOTS_SQL) and the charge is owed by that parcel's owner.
    # Cincinnati code cases count only once their costs are assessed on the tax bill.
    "OH": {"debtors": ["oh.cleveland.civil_tickets", "oh.cincinnati.code_enforcement",
                       "oh.cincinnati.lot_abatement", "oh.clermont.tax_delinquent",
                       "oh.hamilton.delinquent_taxes", "oh.lucas.forfeited_land_sale",
                       "oh.mahoning.delinquent_taxes", "oh.medina.delinquent_taxes",
                       "oh.miami.delinquent_taxes", "oh.muskingum.delinquent_taxes",
                       "oh.noble.delinquent_taxes", "oh.williams.delinquent_taxes"],
           "owners": ["oh.allen.parcels", "oh.ashland.parcels", "oh.ashtabula.parcels",
                      "oh.athens.parcels", "oh.auglaize.parcels", "oh.butler.parcels",
                      "oh.carroll.parcels", "oh.champaign.parcels", "oh.clark.parcels",
                      "oh.clermont.parcels", "oh.columbiana.parcels", "oh.darke.parcels",
                      "oh.defiance.parcels", "oh.gallia.parcels", "oh.guernsey.parcels",
                      "oh.hamilton.parcels", "oh.harrison.parcels", "oh.highland.parcels",
                      "oh.hocking.parcels", "oh.jackson.parcels", "oh.lawrence.parcels",
                      "oh.lucas.parcels", "oh.madison.parcels", "oh.mahoning.parcels",
                      "oh.marion.parcels", "oh.meigs.parcels", "oh.mercer.parcels",
                      "oh.miami.parcels",
                      "oh.monroe.parcels", "oh.morrow.parcels", "oh.muskingum.parcels",
                      "oh.noble.parcels", "oh.paulding.parcels", "oh.perry.parcels",
                      "oh.putnam.parcels", "oh.ross.parcels", "oh.seneca.parcels",
                      "oh.shelby.parcels", "oh.van_wert.parcels", "oh.washington.parcels",
                      "oh.williams.parcels", "oh.statewide.parcels"],
           "debtor_doc_types": {"oh.cincinnati.code_enforcement": ["STATUTORY_LIEN"]},
           "parcel_on_lien": True,
           # Certificates of judgment. Crawford and Meigs match nothing until an owner layer
           # names their owners.
           "courts": ["oh.allen.judgment_liens", "oh.auglaize.judgment_liens",
                      "oh.crawford.judgment_liens", "oh.meigs.judgment_liens",
                      "oh.washington.judgment_liens",
                      # Municipal and county courts, and certificates of judgment.
                      "oh.auglaize.municipal_civil_judgments",
                      "oh.butler_area1.county_civil_judgments",
                      "oh.butler_area2.county_civil_judgments",
                      "oh.butler_area3.county_civil_judgments",
                      "oh.cambridge.municipal_civil_judgments", "oh.columbiana.judgment_liens",
                      "oh.columbiana.municipal_civil_judgments",
                      "oh.coshocton.municipal_civil_judgments",
                      "oh.gallipolis.municipal_civil_judgments", "oh.hancock.judgment_liens",
                      "oh.hillsboro.municipal_civil_judgments",
                      "oh.lebanon.municipal_civil_judgments", "oh.noble.county_civil_judgments",
                      "oh.perrysburg.municipal_civil_judgments",
                      "oh.portsmouth.municipal_civil_judgments",
                      "oh.sandusky.county_civil_judgments", "oh.sandusky.judgment_liens",
                      "oh.warren.county_civil_judgments", "oh.warren.judgment_liens",
                      *FEDERAL_COURTS],
           "deeds": ["oh.clermont.property_sales"]},
    # Milwaukee delinquent taxes name the owner, mailing address and tax key (= WI PARCELID).
    "WI-MILWAUKEE": {"debtors": ["wi.milwaukee.delinquent_taxes",
                                 "wi.milwaukee.foreclosure_sales"],
                     "owners": ["wi.statewide.parcels"], "parcel_on_lien": True,
                     "courts": FEDERAL_COURTS},
    # Kenosha County's delinquent tax bills name the owner and the parcel (= WI PARCELID).
    "WI-KENOSHA": {"debtors": ["wi.kenosha.delinquent_taxes"],
                   "owners": ["wi.statewide.parcels"], "parcel_on_lien": True,
                   "courts": FEDERAL_COURTS},
    "VA-RICHMOND": {"debtors": ["va.richmond.tax_delinquent"],
                    "owners": ["va.richmond_city.parcels"], "parcel_on_lien": True,
                    "courts": FEDERAL_COURTS,
                    "deeds": ["va.richmond_city.property_sales"]},
    # North Carolina: Guilford and Buncombe unpaid property taxes, Charlotte municipal liens.
    "NC": {"debtors": ["nc.guilford.tax_foreclosures", "nc.guilford.tax_delinquent",
                       "nc.buncombe.unpaid_bills", "nc.charlotte.municipal_liens",
                       "nc.pitt.delinquent_taxes", "nc.orange.tax_liens_2025",
                       "nc.forsyth.tax_liens_2025", "nc.randolph.tax_liens_2025",
                       "nc.craven.delinquent_taxes", "nc.craven.tax_foreclosures",
                       "nc.pasquotank.delinquent_taxes", "nc.surry.tax_liens_2025",
                       "nc.stanly.tax_liens_2025", "nc.edgecombe.tax_liens_2025",
                       "nc.elkin.delinquent_taxes",
                       "nc.nash.tax_liens_2024", "nc.mcdowell.tax_liens_2025",
                       "nc.davie.tax_liens_2025", "nc.lincoln.tax_liens_2024",
                       "nc.edgecombe.tax_foreclosures", "nc.kania.tax_foreclosures",
                       "nc.harnett.delinquent_taxes", "nc.jackson.delinquent_taxes",
                       "nc.cabarrus.tax_foreclosures", "nc.gaston.tax_foreclosures",
                       "nc.rowan.delinquent_taxes", "nc.new_hanover.delinquent_taxes",
                       "nc.rutherford.delinquent_taxes", "nc.catawba.delinquent_taxes",
                       "nc.davidson.tax_liens_2025", "nc.robeson.tax_foreclosures"],
                    "owners": ["nc.statewide.parcels", "nc.swain.parcels",
                               "nc.craven.parcels", "nc.durham.parcels"], "parcel_on_lien": True,
                    "courts": FEDERAL_COURTS,
           "record_owners": ["nc.raleigh.building_permits"]},
    "AZ-COCHISE": {"debtors": ["az.cochise.tax_liens", "az.cochise.tax_deed_auction"],
                   "owners": ["az.cochise.parcels"],
                   "parcel_on_lien": True, "courts": FEDERAL_COURTS},
    "MS-HARRISON": {"debtors": ["ms.harrison.tax_sale_2026", "ms.harrison.tax_sale_parcels",
                                "ms.warren.unredeemed_tax_sales"],
                    "owners": ["ms.statewide.parcels"],
                    "parcel_on_lien": True, "courts": FEDERAL_COURTS},
    "MS-HINDS": {"debtors": ["ms.hinds.tax_sale_2026"], "owners": ["ms.statewide.parcels"],
                 "parcel_on_lien": True, "courts": FEDERAL_COURTS},
    # street_town: the Pima roll's property addresses carry no ZIP, so a code lien at the
    # owner's own street and town was only review (person_name_street_city); 29 of 30 such
    # matches read by hand on 2026-12-28 were the owner. Approved by the project owner
    # 2027-01-01.
    "AZ-PIMA": {"debtors": ["az.tucson.code_liens"], "owners": ["az.pima.parcels"],
                "courts": FEDERAL_COURTS, "street_town": True},
    "PA-WASHINGTON": {"debtors": ["pa.washington.sheriff_sales"],
                      "owners": ["pa.washington.parcels"], "parcel_on_lien": True,
                      "courts": ["pa.washington.civil_judgments"]},
    # NYC lien sale notices and DOF past-due charges name no one: each is owed by the lot's
    # owner. A run of its own, so the NY run's ACRIS instruments do not take on parcel_on_lien.
    "NY-NYC-LIENSALE": {"debtors": ["ny.nyc.tax_lien_sale", "ny.nyc.dof.past_due_charges"],
                        "owners": ["ny.statewide.parcels", "ny.nyc.parcels"],
                        "parcel_on_lien": True},
    # St. Joseph IN tax sale: named owners and state parcel numbers. Indiana's statewide layer
    # has parcels but no owner names, so debtors link to the parcels their liens name.
    "IN-STJOSEPH": {"debtors": ["in.st_joseph.tax_sale"], "owners": ["in.statewide.parcels"],
                    "parcel_on_lien": True, "courts": FEDERAL_COURTS,
                    "deeds": ["in.st_joseph.transfer_history"]},
    # West Virginia, the pilot state: Bluefield's tax-delinquent list (names and addresses), plus
    # federal court judgments and the national debt lists against WV owners.
    "WV": {"debtors": ["wv.bluefield.tax_delinquent", "wv.berkeley.delinquent_taxes",
                       "wv.boone.delinquent_taxes", "wv.braxton.delinquent_taxes",
                       "wv.brooke.delinquent_taxes", "wv.cabell.delinquent_taxes",
                       "wv.calhoun.delinquent_taxes", "wv.clay.delinquent_taxes",
                       "wv.doddridge.delinquent_taxes", "wv.fayette.delinquent_taxes",
                       "wv.grant.delinquent_taxes", "wv.greenbrier.delinquent_taxes",
                       "wv.hancock.delinquent_taxes", "wv.harrison.delinquent_taxes",
                       "wv.jackson.delinquent_taxes", "wv.jefferson.delinquent_taxes",
                       "wv.kanawha.delinquent_taxes", "wv.lewis.delinquent_taxes",
                       "wv.lincoln.delinquent_taxes", "wv.logan.delinquent_taxes",
                       "wv.marion.delinquent_taxes", "wv.marshall.delinquent_taxes",
                       "wv.mcdowell.delinquent_taxes", "wv.mercer.delinquent_taxes",
                       "wv.mineral.delinquent_taxes", "wv.mingo.delinquent_taxes",
                       "wv.monongalia.delinquent_taxes", "wv.monroe.delinquent_taxes",
                       "wv.morgan.delinquent_taxes", "wv.nicholas.delinquent_taxes",
                       "wv.ohio.delinquent_taxes", "wv.pendleton.delinquent_taxes",
                       "wv.preston.delinquent_taxes", "wv.putnam.delinquent_taxes",
                       "wv.randolph.delinquent_taxes", "wv.roane.delinquent_taxes",
                       "wv.taylor.delinquent_taxes", "wv.upshur.delinquent_taxes",
                       "wv.webster.delinquent_taxes", "wv.wood.delinquent_taxes",
                       "wv.wyoming.delinquent_taxes"],
           "owners": ["wv.statewide.parcels"], "parcel_on_lien": True,
           "courts": FEDERAL_COURTS},
    # Montana's delinquent tax accounts name the parcel by geocode, the statewide layer's key.
    "MT": {"debtors": ["mt.big_horn.delinquent_taxes", "mt.cascade.delinquent_taxes",
                       "mt.fergus.delinquent_taxes", "mt.hill.delinquent_taxes",
                       "mt.lewis_and_clark.delinquent_taxes", "mt.park.delinquent_taxes",
                       "mt.powell.delinquent_taxes", "mt.silver_bow.delinquent_taxes",
                       "mt.daniels.delinquent_taxes", "mt.prairie.delinquent_taxes",
                       "mt.chouteau.delinquent_taxes",
                       "co.bent.delinquent_taxes", "co.conejos.delinquent_taxes",
                       "co.costilla.delinquent_taxes", "co.crowley.delinquent_taxes",
                       "co.gilpin.delinquent_taxes",
                       "co.jackson.delinquent_taxes",
                       "co.lake.delinquent_taxes",
                       "co.ouray.delinquent_taxes",
                       "co.saguache.delinquent_taxes",
                       "ut.salt_lake.delinquent_taxes",
                       "ut.courts.tax_liens",
                       "nd.burleigh.delinquent_taxes", "nd.morton.delinquent_taxes",
                       "nd.ward.delinquent_taxes",
                       "nd.benson.delinquent_taxes", "nd.bottineau.delinquent_taxes",
                       "nd.bowman.delinquent_taxes", "nd.divide.delinquent_taxes",
                       "nd.dunn.delinquent_taxes", "nd.emmons.delinquent_taxes",
                       "nd.grand_forks.delinquent_taxes", "nd.grant.delinquent_taxes",
                       "nd.mclean.delinquent_taxes", "nd.mercer.delinquent_taxes",
                       "nd.mountrail.delinquent_taxes", "nd.nelson.delinquent_taxes",
                       "nd.ramsey.delinquent_taxes", "nd.renville.delinquent_taxes",
                       "nd.richland.delinquent_taxes", "nd.rolette.delinquent_taxes",
                       "nd.sargent.delinquent_taxes", "nd.sheridan.delinquent_taxes",
                       "nd.sioux.delinquent_taxes", "nd.stark.delinquent_taxes",
                       "nd.steele.delinquent_taxes", "nd.traill.delinquent_taxes",
                       "nd.walsh.delinquent_taxes", "nd.williams.delinquent_taxes",
                       "wy.albany.delinquent_taxes", "wy.campbell.delinquent_taxes",
                       "wy.carbon.delinquent_taxes", "wy.converse.delinquent_taxes",
                       "wy.crook.delinquent_taxes", "wy.fremont.delinquent_taxes",
                       "wy.goshen.delinquent_taxes", "wy.johnson.delinquent_taxes",
                       "wy.lincoln.delinquent_taxes", "wy.niobrara.delinquent_taxes",
                       "wy.park.delinquent_taxes", "wy.sheridan.delinquent_taxes",
                       "wy.washakie.delinquent_taxes", "wy.weston.delinquent_taxes",
                       "mt.sweet_grass.delinquent_taxes", "mt.teton.delinquent_taxes"],
           "owners": ["mt.statewide.parcels"], "courts": FEDERAL_COURTS, "parcel_on_lien": True},
    # States and counties whose parcel layers carry owner names and that have no county debt
    # list yet: federal court judgments and the national debt lists (SBA) against their owners.
    "ID": {"debtors": ["id.canyon.sheriff_sales"],
           "owners": ["id.statewide.parcels", "id.bonneville.parcels", "id.twin_falls.parcels",
                      "id.bonner.parcels", "id.valley.parcels",
                      "id.madison.parcels", "id.clearwater.parcels"],
           "courts": FEDERAL_COURTS, "deeds": ["id.bear_lake.property_transfers"]},
    # Pulaski adds the owner mailing addresses the statewide layer lacks.
    "AR": {"debtors": ["ar.cosl.unsold_tax_parcels",
                       "ar.craighead.delinquent_real_estate",
                       "ar.craighead.delinquent_personal_property",
                       "ar.garland.delinquent_real_estate",
                       "ar.garland.delinquent_personal_property",
                       "ar.garland.delinquent_business_property"],
           "owners": ["ar.statewide.parcels", "ar.pulaski.parcels",
                      "ar.garland.parcels"],
           "courts": FEDERAL_COURTS, "parcel_on_lien": True},
    "ND": {"debtors": ["nd.eddy.tax_foreclosure"], "owners": ["nd.statewide.parcels",
                                     "nd.adams.parcels", "nd.benson.parcels", "nd.divide.parcels",
                                     "nd.dunn.parcels", "nd.goldenvalley.parcels",
                                     "nd.grant.parcels", "nd.hettinger.parcels",
                                     "nd.mchenry.parcels", "nd.mcintosh.parcels",
                                     "nd.mclean.parcels", "nd.mountrail.parcels",
                                     "nd.oliver.parcels", "nd.ramsey.parcels",
                                     "nd.renville.parcels", "nd.rolette.parcels",
                                     "nd.sargent.parcels", "nd.sioux.parcels", "nd.steele.parcels",
                                     "nd.bismarck.parcels", "nd.burleigh.parcels",
                                     "nd.cass.parcels", "nd.grandforks.parcels",
                                     "nd.morton.parcels", "nd.ward.parcels", "nd.williams.parcels"],
           "courts": FEDERAL_COURTS,
           "deeds": ["nd.cass.property_sales",
                     "nd.ramsey.recorded_sales"]},
    # Natrona's own owner layer fills the parcels the statewide layer leaves blank.
    "WY": {"debtors": ["wy.park.tax_sale",
                       "wy.albany.tax_sale_2026"],
           "owners": ["wy.statewide.parcels", "wy.natrona.parcels",
                      "wy.campbell.parcels", "wy.converse.parcels", "wy.hot_springs.parcels",
                      "wy.laramie.parcels", "wy.sheridan.parcels"],
           "courts": FEDERAL_COURTS,
           "parcel_on_lien": True,
           "deeds": ["wy.converse.last_deed", "wy.sheridan.last_deed", "wy.hot_springs.last_deed",
                     "wy.natrona.parcel_deeds", "wy.green_river.last_deed"]},
    "MN": {"debtors": ["mn.stearns.sheriff_sales", "mn.st_louis.sheriff_sales",
                       "mn.carlton.tax_forfeited_land_sale", "mn.dakota.sheriff_sales",
                       "mn.mille_lacs.tax_forfeited_land", "mn.wright.tax_forfeited_land",
                       "mn.clay.delinquent_taxes", "mn.morrison.delinquent_taxes",
                       "mn.anoka.delinquent_taxes",
                       "mn.wadena.delinquent_taxes", "mn.lac_qui_parle.delinquent_taxes",
                       "mn.dor.liquor_posting", "mn.dor.cannabis_posting",
                       "mn.lake.foreclosure_sales", "mn.sherburne.foreclosure_sales",
                       "mn.winona.foreclosure_sales", "mn.wright.foreclosure_sales",
                       "mn.goodhue.delinquent_taxes", "mn.washington.delinquent_taxes",
                       "mn.brown.delinquent_taxes", "mn.carlton.delinquent_taxes",
                       "mn.chippewa.delinquent_taxes", "mn.koochiching.delinquent_taxes",
                       "mn.norman.delinquent_taxes", "mn.dor.revoked_sales_tax_permits"],
           "owners": ["mn.statewide.parcels", "mn.metro.parcels", "mn.beltrami.parcels",
                      "mn.carver.parcels", "mn.goodhue.parcels", "mn.kandiyohi.parcels",
                      "mn.rice.parcels", "mn.scott.parcels", "mn.stearns.parcels",
                      "mn.benton.parcels",
                      "mn.brown.parcels",
                      "mn.faribault.parcels",
                      "mn.grant.parcels",
                      "mn.itasca.parcels",
                      "mn.le_sueur.parcels",
                      "mn.mille_lacs.parcels",
                      "mn.swift.parcels",
                      "mn.traverse.parcels",
                      "mn.wadena.parcels",
                      "mn.yellow_medicine.parcels",
                      "mn.clay.parcels"],
           "courts": FEDERAL_COURTS, "parcel_on_lien": True,
           # Minneapolis eCRV sales (2002-2017, 2021-2025), keyed as mn.metro.parcels COUNTY_PIN.
           "deeds": ["mn.grant.parcel_sales", "mn.isanti.parcel_sales", "mn.polk.parcel_sales",
                     "mn.statewide.last_sale", "mn.minneapolis.property_sales",
                     "mn.minneapolis.property_sales_2002_2016",
                     "mn.minneapolis.property_sales_2014_2015",
                     "mn.minneapolis.property_sales_2017",
                     # Statewide eCRV public search: buyer, seller, price; no parcel link.
                     "mn.statewide.ecrv",
                     "mn.moorhead.property_sales"]},
    "MA": {"debtors": ["ma.boston.tax_takings",
                       "ma.grafton.tax_takings", "ma.wellesley.tax_takings",
                       "ma.weymouth.tax_titles",
                       "ma.dor.tax_delinquent_individuals", "ma.dor.tax_delinquent_businesses",
                       "ma.lowell.tax_title", "ma.randolph.tax_title", "ma.littleton.tax_title",
                       "ma.springfield.tax_takings", "ma.methuen.tax_takings",
                       "ma.athol.tax_title", "ma.burlington.tax_takings",
                       "ma.hubbardston.tax_title", "ma.malden.tax_takings",
                       "ma.west_brookfield.tax_title", "ma.west_brookfield.past_due_2025",
                       "ma.west_brookfield.past_due_2026", "ma.wareham.tax_takings",
                       "ma.gloucester.tax_takings", "ma.lunenburg.tax_takings",
                       "ma.bridgewater.tax_takings", "ma.braintree.tax_titles"],
           "owners": ["ma.statewide.parcels"],
           "courts": FEDERAL_COURTS, "deeds": ["ma.statewide.last_sale"]},
    "NV-WASHOE": {"debtors": [], "owners": ["nv.washoe.parcels"], "courts": FEDERAL_COURTS},
    # Clark: the City of Las Vegas copy of the assessor roll (Las Vegas Valley only). Clark
    # sheriff's sales name no one: owed by the owner of the APN (or address) they cite.
    "NV-COUNTIES": {"debtors": ["nv.las_vegas.foreclosure_notices_2020",
                    "nv.clark.delinquent_taxes_fy2026", "nv.clark.sheriff_sales",
                    "nv.douglas.delinquent_taxes", "nv.elko.delinquent_taxes",
                    "nv.eureka.delinquent_taxes", "nv.humboldt.delinquent_taxes",
                    "nv.lander.delinquent_taxes"],
                    "courts": ["nv.clark.justice_civil_judgments", *FEDERAL_COURTS],
                    "parcel_on_lien": True,
                    "owners": ["nv.clark.parcels", "nv.lyon.parcels",
                               "nv.lincoln.parcels",
                               "nv.nye.parcels",
                               "nv.pershing.parcels",
                               "nv.storey.parcels",
                               "nv.carsoncity.parcels",
                               "nv.whitepine.parcels",
                               "nv.douglas.assessor_roll", "nv.elko.assessor_roll",
                               "nv.humboldt.assessor_roll", "nv.lander.parcels"],
                    # Clark County assessor sales since 1950 (grantor, grantee, price) by APN.
                    "deeds": ["nv.clark.property_sales", "nv.douglas.property_sales",
                              "nv.eureka.property_sales", "nv.humboldt.property_sales",
                              "nv.lander.property_sales"],
                    "record_owners": ["nv.las_vegas.abandoned_property_registry"]},
    # County parcel layers with owner names in states (or counties) with no county debt list
    # yet: federal court judgments, the national debt lists (SBA 7(a)/504 and PPP charge-offs)
    # and the state's bankruptcy feeds against those owners.
    "AK": {"debtors": ["ak.fairbanks_north_star.tax_foreclosures"], "courts": FEDERAL_COURTS,
           "parcel_on_lien": True,
           "owners": ["ak.anchorage.parcels", "ak.fairbanks_north_star.parcels",
                      "ak.juneau.parcels", "ak.kenai_peninsula.parcels",
                      "ak.matanuska_susitna.parcels",
                      "ak.bristolbay.parcels", "ak.dillingham.parcels", "ak.haines.parcels",
                      "ak.ketchikan.parcels", "ak.kodiak.parcels", "ak.lakepen.parcels",
                      "ak.nome.parcels", "ak.northslope.parcels", "ak.petersburg.parcels",
                      "ak.valdez.parcels", "ak.wrangell.parcels", "ak.yakutat.parcels"]},
    "AL": {"debtors": ["al.dor.state_held_tax_land", "al.shelby.tax_sale_parcels",
                       "al.houston.tax_liens", "al.mobile.tax_liens",
                       "al.coosa.tax_lien_list"],
           "courts": FEDERAL_COURTS,
           "parcel_on_lien": True,
           "owners": ["al.blount.parcels", "al.cullman.parcels", "al.dekalb.parcels",
                      "al.houston.parcels", "al.jefferson.parcels", "al.lauderdale.parcels",
                      "al.madison.parcels", "al.marshall.parcels", "al.mobile.parcels",
                      "al.montgomery.parcels", "al.morgan.parcels", "al.talladega.parcels",
                      "al.tuscaloosa.parcels", "al.baldwin.parcels", "al.elmore.parcels",
                      "al.etowah.parcels",
                      "al.macon.parcels",
                      "al.bullock.parcels", "al.calhoun.parcels", "al.cherokee.parcels",
                      "al.franklin.parcels", "al.hale.parcels", "al.jackson.parcels",
                      "al.lawrence.parcels", "al.limestone.parcels", "al.st_clair.parcels",
                      "al.winston.parcels", "al.autauga.parcels"],
           "deeds": ["al.houston.last_deed", "al.lauderdale.last_deed"]},
    "AZ-COUNTIES": {"debtors": ["az.coconino.tax_liens", "az.navajo.back_tax_auction",
                                "az.yavapai.tax_sale"],
                    "courts": FEDERAL_COURTS,
                    "parcel_on_lien": True,
                    "owners": ["az.coconino.parcels", "az.mohave.parcels", "az.pinal.parcels",
                               "az.yavapai.parcels", "az.yuma.parcels", "az.apache.parcels",
                               "az.gila.parcels", "az.graham.parcels", "az.greenlee.parcels",
                               "az.la_paz.parcels", "az.navajo.parcels",
                               "az.santa_cruz.parcels"],
                    # every sale of a parcel, with its price and document number (no names)
                    "deeds": ["az.santa_cruz.property_sales"]},
    "GA": {"debtors": ["ga.cobb.delinquent_taxes", "ga.albany.delinquent_taxes",
                       "ga.gwinnett.delinquent_taxes", "ga.dekalb.delinquent_taxes",
                       "ga.richmond.delinquent_taxes", "ga.sugar_hill.tax_sale"],
           "courts": ["ga.magistrate.civil_judgments",
                      "ga.clayton.court_judgments",
                      "ga.columbia.court_judgments",
                      "ga.dougherty.magistrate_judgments",
                      "ga.oconee.magistrate_judgments",
                      "ga.richmond.civil_judgments",
                      *FEDERAL_COURTS],
           "parcel_on_lien": True,
           "owners": ["ga.candler.parcels",
                      "ga.chatham.parcels", "ga.clayton.parcels", "ga.cobb.parcels",
                      "ga.dekalb.parcels", "ga.dougherty.parcels", "ga.fulton.parcels",
                      "ga.gwinnett.parcels", "ga.forsyth.parcels", "ga.cherokee.parcels",
                      "ga.clarke.parcels", "ga.bibb.parcels", "ga.richmond.parcels",
                      "ga.bartow.parcels", "ga.lowndes.parcels",
                      "ga.echols.parcels",
                      "ga.newton.parcels",
                      "ga.henry.parcels",
                      "ga.baldwin.parcels", "ga.barrow.parcels", "ga.brantley.parcels",
                      "ga.bulloch.parcels", "ga.camden.parcels", "ga.coweta.parcels",
                      "ga.decatur.parcels", "ga.dooly.parcels", "ga.douglas.parcels",
                      "ga.effingham.parcels", "ga.fayette.parcels", "ga.floyd.parcels",
                      "ga.glynn.parcels", "ga.greene.parcels", "ga.harris.parcels",
                      "ga.houston.parcels", "ga.jackson.parcels", "ga.jeff_davis.parcels",
                      "ga.jefferson.parcels", "ga.laurens.parcels", "ga.liberty.parcels",
                      "ga.mcintosh.parcels", "ga.morgan.parcels", "ga.peach.parcels",
                      "ga.rockdale.parcels", "ga.screven.parcels", "ga.spalding.parcels",
                      "ga.sumter.parcels", "ga.talbot.parcels", "ga.tattnall.parcels",
                      "ga.taylor.parcels", "ga.telfair.parcels", "ga.thomas.parcels",
                      "ga.turner.parcels", "ga.twiggs.parcels", "ga.union.parcels",
                      "ga.walker.parcels", "ga.whitfield.parcels", "ga.bryan.parcels",
                      "ga.burke.parcels", "ga.butts.parcels", "ga.chattahoochee.parcels",
                      "ga.chattooga.parcels", "ga.clay.parcels", "ga.dawson.parcels",
                      "ga.glascock.parcels", "ga.emanuel.parcels", "ga.evans.parcels",
                      "ga.meriwether.parcels", "ga.toombs.parcels", "ga.columbia.parcels"],
           "deeds": ["ga.cobb.parcel_sales", "ga.dekalb.sales_history",
                     "ga.richmond.property_sales"]},
    # Iowa sheriff sales (CivilView; county websites; Johnson County's PDF listing):
    # foreclosure judgments' debtors at the sold property. Polk County sheriff writs
    # (executions on small-claims and law judgments) match Polk owners (ia.polk.parcels).
    "IA": {"debtors": ["ia.linn.tax_sale_certificates", "ia.monroe.tax_sale",
                       "ia.pottawattamie.sheriff_sales", "ia.story.sheriff_sales",
                       "ia.county_sites.sheriff_sales", "ia.johnson.sheriff_sales",
                       "ia.warren.delinquent_tax_list",
                       "ia.grundy.delinquent_tax_list",
                       "ia.more_county_sites.sheriff_sales", "ia.johnson.delinquent_taxes",
                       "ia.woodbury.delinquent_taxes", "ia.benton.delinquent_taxes",
                       "ia.buena_vista.delinquent_taxes", "ia.buchanan.delinquent_taxes",
                       "ia.dallas.delinquent_taxes", "ia.dubuque.delinquent_taxes",
                       "ia.des_moines.delinquent_taxes", "ia.louisa.delinquent_taxes",
                       "ia.monona.delinquent_taxes", "ia.linn.delinquent_tax_first_half",
                       "ia.linn.delinquent_tax_second_half",
                       "ia.linn.delinquent_special_assessments"],
           "courts": ["ia.polk.sheriff_writs", *FEDERAL_COURTS],
           "registries": ["ia.sos.business"],
           "owners": ["ia.blackhawk.parcels", "ia.dubuque.parcels", "ia.johnson.parcels",
                      "ia.linn.parcels", "ia.polk.parcels", "ia.pottawattamie.parcels",
                      "ia.scott.parcels", "ia.story.parcels", "ia.woodbury.parcels",
                      "ia.monroe.parcels",
                      "ia.wayne.parcels", "ia.bremer.parcels",
                      "ia.buchanan.parcels", "ia.grundy.parcels", "ia.lee.parcels",
                      "ia.marshall.parcels", "ia.crawford.parcels", "ia.decatur.parcels",
                      "ia.kossuth.parcels", "ia.mitchell.parcels", "ia.monona.parcels",
                      "ia.cerro_gordo.parcels", "ia.winneshiek.parcels",
                      "ia.chickasaw.parcels", "ia.dickinson.parcels", "ia.floyd.parcels"],
           "deeds": ["ia.johnson.iowa_city_sales"]},
    "IL-COLLAR": {"debtors": ["il.lake.sheriff_sales",
                              "il.kane.tax_judgments", "il.kane.sheriff_sales",
                              "il.lake.delinquent_taxes", "il.lake.delinquent_taxes_townships"],
                  "courts": FEDERAL_COURTS,
                  "owners": ["il.dupage.parcels", "il.kane.parcels", "il.lake.parcels",
                             "il.mchenry.parcels"]},
    "IL-COUNTIES": {"debtors": ["il.whiteside.delinquent_taxes",
                                "il.macoupin.delinquent_taxes",
                                "il.vermilion.delinquent_taxes",
                                "il.st_clair.delinquent_real_estate",
                                "il.dekalb.tax_judgments", "il.ogle.tax_judgments",
                                "il.adams.sheriff_sales", "il.bond.tax_sale_certificates",
                                "il.crawford.delinquent_taxes",
                                "il.franklin.tax_sale_certificates",
                                "il.jefferson.tax_sale_certificates",
                                "il.madison.tax_sale_certificates",
                                "il.rock_island.delinquent_taxes"], "courts": FEDERAL_COURTS,
                    "parcel_on_lien": True,
                    "owners": ["il.adams.parcels", "il.madison.parcels", "il.peoria.parcels",
                               "il.whiteside.parcels", "il.winnebago.parcels",
                               "il.kendall.parcels", "il.macoupin.parcels", "il.tazewell.parcels",
                               "il.lee.parcels", "il.bond.parcels",
                               "il.boone.parcels", "il.clay.parcels", "il.clinton.parcels",
                               "il.dewitt.parcels", "il.douglas.parcels", "il.franklin.parcels",
                               "il.grundy.parcels", "il.hamilton.parcels", "il.hancock.parcels",
                               "il.henry.parcels", "il.jefferson.parcels", "il.lasalle.parcels",
                               "il.macon.parcels", "il.marshall.parcels", "il.mcdonough.parcels",
                               "il.mercer.parcels", "il.monroe.parcels", "il.morgan.parcels",
                               "il.putnam.parcels", "il.randolph.parcels", "il.stark.parcels",
                               "il.stclair.parcels", "il.washington.parcels", "il.white.parcels",
                               "il.brown.parcels", "il.bureau.parcels", "il.cumberland.parcels",
                               "il.edwards.parcels", "il.fayette.parcels", "il.fulton.parcels",
                               "il.henderson.parcels", "il.jersey.parcels", "il.kankakee.parcels",
                               "il.massac.parcels", "il.schuyler.parcels", "il.vermilion.parcels",
                               "il.warren.parcels", "il.logan.parcels",
                               "il.coles.parcels", "il.ogle.parcels",
                               "il.christian.parcels", "il.edgar.parcels", "il.effingham.parcels",
                               "il.marion.parcels", "il.wabash.parcels"],
                    "deeds": ["il.ptax.transfers"]},
    "KS": {"debtors": ["ks.ellis.delinquent_real_estate", "ks.riley.delinquent_real_estate",
                       "ks.woodson.delinquent_real_estate",
                       "ks.county_courts.tax_foreclosures", "ks.stafford.tax_warrants",
                       "ks.linn.tax_sale", "ks.wyandotte.tax_sale",
                    "ks.shawnee.sheriff_sales", "ks.sedgwick.delinquent_real_estate",
                    "ks.sedgwick.delinquent_personal_property",
                       "ks.leavenworth.tax_sale"], "courts": FEDERAL_COURTS,
           "owners": ["ks.butler.parcels", "ks.dickinson.parcels", "ks.douglas.parcels",
                      "ks.sedgwick.parcels",
                      "ks.shawnee.parcels", "ks.wyandotte.parcels",
                      "ks.harper.parcels", "ks.reno.parcels", "ks.cowley.parcels",
                      "ks.sumner.parcels",
                      "ks.barber.parcels", "ks.ellis.parcels", "ks.ellsworth.parcels",
                      "ks.ford.parcels", "ks.franklin.parcels", "ks.geary.parcels",
                      "ks.harvey.parcels", "ks.montgomery.parcels", "ks.pawnee.parcels",
                      "ks.russell.parcels", "ks.saline.parcels", "ks.cherokee.parcels",
                      "ks.doniphan.parcels", "ks.labette.parcels", "ks.leavenworth.parcels",
                      "ks.republic.parcels"]},
    # Louisville's delinquent bills and its circuit court commissioner sales (upcoming and
    # past) and Kenton's unpaid bills meet owners in the Northern Kentucky layers.
    "KY": {"debtors": ["ky.louisville.code_final_orders", "ky.louisville.metro_foreclosures",
                    "ky.jefferson.delinquent_tax_bills", "ky.jefferson.delinquent_tangible_bills",
                       "ky.county_clerks.delinquent_tax_bills",
                       "ky.dor.delinquent_tax_bills",
                       "ky.jefferson.commissioner_sale_results",
                       "ky.jefferson.commissioner_sales",
                       "ky.kenton.delinquent_tax_bills", "ky.kenton.delinquent_tangible_bills"],
           "courts": FEDERAL_COURTS,
           "owners": ["ky.boone.parcels", "ky.campbell.parcels", "ky.jefferson.parcels",
                      "ky.webster.parcels",
                      "ky.kenton.parcels", "ky.pendleton.parcels",
                      "ky.fayette.parcels", "ky.laurel.parcels", "ky.mccracken.parcels",
                      "ky.nelson.parcels", "ky.shelby.parcels", "ky.simpson.parcels",
                      "ky.warren.parcels"],
           # Louisville's bills name the parcel and often no address of the debtor.
           "parcel_on_lien": True},
    # The adjudicated list names each parcel by its assessment number: 4,495 of its 4,496
    # parcels are on the roll (measured 2026-12-28).
    "LA-EBR": {"debtors": ["la.ebr.adjudicated_parcels"], "courts": FEDERAL_COURTS,
               "owners": ["la.eastbatonrouge.parcels"], "parcel_on_lien": True,
               "deeds": ["la.eastbatonrouge.last_transfer"]},
    "LA-LAFAYETTE": {"debtors": [], "courts": FEDERAL_COURTS, "owners": ["la.lafayette.parcels"]},
    "LA-COUNTIES": {"debtors": ["la.shreveport.adjudicated_property",
                    "la.ascension.sheriff_sales", "la.vermilion.delinquent_taxes",
                                "la.st_john_the_baptist.delinquent_taxes"],
                    "courts": FEDERAL_COURTS,
                    "owners": ["la.ascension.parcels", "la.livingston.parcels",
                               "la.st_bernard.parcels", "la.tangipahoa.parcels",
                               "la.acadia.parcels",
                               "la.calcasieu.parcels",
                               "la.de_soto.parcels",
                               "la.iberville.parcels",
                               "la.ouachita.parcels",
                               "la.st_charles.parcels",
                               "la.st_james.parcels",
                               "la.west_baton_rouge.parcels",
                               "la.west_feliciana.parcels",
                               "la.jefferson_davis.parcels",
                               "la.st_tammany.parcels",
                               "la.terrebonne.parcels"]},
    # California: the state's top-500 delinquent taxpayer lists (FTB personal and corporate,
    # CDTFA) against the San Jose owner table, the only California owner source so far.
    # The other county layers publish no owner names: their lots are found by property address
    # (nameless-lot review leads) and by the LA lists that name the parcel.
    "CA": {"debtors": ["ca.sonoma.defaulted_tax", "ca.imperial.impending_power_to_sell",
                       "ca.imperial.tax_default_list", "ca.san_diego.impending_power_to_sell",
                       "ca.san_joaquin.impending_power_to_sell", "ca.san_joaquin.tax_default_list",
                       "ca.san_diego.tax_default_list", "ca.shasta.tax_default_list",
                       "ca.lassen.impending_power_to_sell",
                    "ca.cdtfa.top500", "ca.ftb.top500_corporate", "ca.ftb.top500_personal",
                       "ca.los_angeles.defaulted_tax", "ca.los_angeles.registered_foreclosures",
                       "ca.modoc.tax_default_list", "ca.modoc.impending_power_to_sell",
                       "ca.el_dorado.tax_sale"],
           "owners": ["ca.san_jose.parcels", "ca.losangeles.parcels", "ca.riverside.parcels",
                      "ca.sanbernardino.parcels", "ca.sandiego.parcels", "ca.alameda.parcels",
                      "ca.amador.parcels", "ca.el_dorado.parcels", "ca.san_mateo.parcels",
                      "ca.santa_barbara.parcels", "ca.trinity.parcels",
                      "ca.el_dorado_egg.parcels", "ca.merced.parcels", "ca.nevada.parcels",
                      "ca.richmond.parcels",
                      "ca.mendocino.parcels", "ca.monterey.parcels", "ca.napa.parcels",
                      "ca.santacruz.parcels", "ca.solano.parcels", "ca.sonoma.parcels",
                      "ca.yolo.parcels", "ca.orange.parcels", "ca.placer.parcels",
                      "ca.sacramento.parcels", "ca.sanjoaquin.parcels", "ca.colusa.parcels",
                      "ca.lake.parcels", "ca.marin.parcels", "ca.sanbenito.parcels",
                      "ca.sutter.parcels", "ca.santaclara.parcels"],
           "courts": FEDERAL_COURTS, "parcel_on_lien": True,
           "record_owners": ["ca.san_jose.building_permits_active",
                             "ca.san_jose.building_permits_expired",
                             "ca.san_jose.building_permits_under_inspection"]},
    "MI-COUNTIES": {"debtors": ["mi.eaton.tax_foreclosure_sale", "mi.kalamazoo.delinquent_2024",
                                "mi.kalamazoo.delinquent_taxes", "mi.kalamazoo.foreclosed_2022",
                                "mi.kalamazoo.forfeited_2018", "mi.kalamazoo.forfeited_2020",
                                "mi.kalamazoo.forfeited_2023", "mi.kalamazoo.forfeited_2024",
                                "mi.kalamazoo.forfeited_parcels", "mi.lenawee.tax_sale"],
                    "courts": FEDERAL_COURTS,
                    "parcel_on_lien": True,
                    "owners": ["mi.branch.parcels",
                               "mi.barry.parcels", "mi.eaton.parcels", "mi.genesee.parcels",
                               "mi.ingham.parcels", "mi.kalamazoo.parcels", "mi.lenawee.parcels",
                               "mi.macomb.parcels", "mi.ottawa.parcels", "mi.allegan.parcels",
                               "mi.grand_traverse.parcels", "mi.sault_ste_marie.parcels",
                               "mi.bay.parcels", "mi.cass.parcels", "mi.clinton.parcels",
                               "mi.ypsilanti_township.parcels",
                               "mi.antrim.parcels", "mi.arenac.parcels", "mi.emmet.parcels",
                               "mi.gratiot.parcels", "mi.hillsdale.parcels", "mi.huron.parcels",
                               "mi.ionia.parcels", "mi.jackson.parcels", "mi.kent.parcels",
                               "mi.lake.parcels", "mi.lapeer.parcels", "mi.manistee.parcels",
                               "mi.mason.parcels", "mi.midland.parcels", "mi.monroe.parcels",
                               "mi.montcalm.parcels", "mi.newaygo.parcels", "mi.oceana.parcels",
                               "mi.osceola.parcels", "mi.roscommon.parcels", "mi.saginaw.parcels",
                               "mi.st_joseph.parcels", "mi.van_buren.parcels",
                               "mi.muskegon.parcels"],
                    "deeds": ["mi.sault_ste_marie.transfers_1", "mi.sault_ste_marie.transfers_2",
                              "mi.sault_ste_marie.transfers_3"]},
    "MO": {"debtors": ["mo.st_louis_county.post_third_sale",
                   "mo.st_francois.delinquent_taxes",
                       "mo.st_louis_city.tax_sales", "mo.dunklin.tax_sale_2026",
                       "mo.butler.tax_sale", "mo.macon.tax_sale", "mo.pettis.tax_sale",
                       "mo.saline.tax_sale", "mo.ste_genevieve.tax_sale",
                       "mo.ste_genevieve.tax_sale_2025"],
           "courts": FEDERAL_COURTS,
           "parcel_on_lien": True,
           "owners": ["mo.greene.parcels", "mo.jackson.parcels", "mo.st_louis_county.parcels",
                      "mo.jefferson.parcels", "mo.platte.parcels", "mo.st_charles.parcels",
                      "mo.st_louis_city.parcels",
                      "mo.bollinger.parcels", "mo.boone.parcels",
                      "mo.adair.parcels", "mo.andrew.parcels", "mo.atchison.parcels",
                      "mo.audrain.parcels", "mo.barry.parcels", "mo.barton.parcels",
                      "mo.bates.parcels", "mo.benton.parcels", "mo.buchanan.parcels",
                      "mo.butler.parcels", "mo.callaway.parcels", "mo.camden.parcels",
                      "mo.cedar.parcels", "mo.chariton.parcels", "mo.christian.parcels",
                      "mo.cooper.parcels", "mo.dade.parcels", "mo.dallas.parcels",
                      "mo.dekalb.parcels", "mo.douglas.parcels", "mo.dunklin.parcels",
                      "mo.franklin.parcels", "mo.gasconade.parcels", "mo.grundy.parcels",
                      "mo.henry.parcels", "mo.holt.parcels", "mo.jasper.parcels",
                      "mo.johnson.parcels", "mo.laclede.parcels", "mo.lafayette.parcels",
                      "mo.lawrence.parcels", "mo.lincoln.parcels", "mo.livingston.parcels",
                      "mo.macon.parcels", "mo.maries.parcels", "mo.marion.parcels",
                      "mo.mcdonald.parcels", "mo.miller.parcels", "mo.moniteau.parcels",
                      "mo.morgan.parcels", "mo.newton.parcels", "mo.osage.parcels",
                      "mo.phelps.parcels", "mo.polk.parcels", "mo.pulaski.parcels",
                      "mo.ralls.parcels", "mo.ray.parcels", "mo.saline.parcels",
                      "mo.st_clair.parcels", "mo.stone.parcels", "mo.taney.parcels",
                      "mo.vernon.parcels", "mo.warren.parcels", "mo.wayne.parcels",
                      "mo.webster.parcels", "mo.worth.parcels", "mo.wright.parcels",
                      "mo.iron.parcels"],
           "deeds": ["mo.greene.last_sale", "mo.st_charles.wentzville_sales_1",
                     "mo.st_charles.wentzville_sales_2", "mo.st_charles.wentzville_sales_3",
                     "mo.st_charles.wentzville_sales_4", "mo.st_louis_city.property_sales"]},
    "NH": {"debtors": [], "courts": FEDERAL_COURTS, "owners": ["nh.nrpc.parcels",
                                                               "nh.bedford.parcels",
                                                               "nh.bristol.parcels",
                                                               "nh.dover.parcels",
                                                               "nh.durham.parcels",
                                                               "nh.goffstown.parcels",
                                                               "nh.hanover.parcels",
                                                               "nh.kingston.parcels",
                                                               "nh.londonderry.parcels",
                                                               "nh.meredith.parcels",
                                                               "nh.new_boston.parcels",
                                                               "nh.newport.parcels",
                                                               "nh.north_hampton.parcels",
                                                               "nh.peterborough.parcels",
                                                               "nh.rochester.parcels",
                                                               "nh.rye.parcels",
                                                               "nh.somersworth.parcels",
                                                               "nh.windham.parcels"]},
    # The PTD auction notices cover Valencia (the same notice as nm.valencia.tax_auction,
    # which stays loaded but is not read, so no debt counts twice), Socorro and Los Alamos.
    "NM": {"debtors": ["nm.ptd.tax_auctions"], "courts": FEDERAL_COURTS,
           "owners": ["nm.bernalillo.parcels", "nm.chaves.parcels", "nm.dona_ana.parcels",
                      "nm.grant.parcels", "nm.sandoval.parcels",
                      "nm.lincoln.parcels",
                      "nm.otero.parcels", "nm.santa_fe.parcels", "nm.valencia.parcels",
                      "nm.lea.parcels", "nm.luna.parcels", "nm.rio_arriba.parcels",
                      "nm.san_juan.parcels", "nm.los_alamos.parcels",
                      "nm.cibola.parcels", "nm.colfax.parcels", "nm.torrance.parcels"],
           "deeds": ["nm.colfax.last_deed", "nm.torrance.last_deed", "nm.torrance.last_deed_2024"]},
    # Sheriff sales on the 26 OKCounties.org county sites and Bryan County's own list, and
    # the Oklahoma Tax Commission Top 100 delinquencies (a tax warrant filed on each, with the
    # co-obligors made personally liable).
    # parcel_on_lien: the Oklahoma County tax roll (config/match_sources/debtors/OK.yaml) names
    # each delinquent parcel; tested 2026-12-28: 19,044 new auto matches, all from that list.
    "OK": {"parcel_on_lien": True,
           "debtors": ["ok.bryan.sheriff_sales", "ok.okcounties.sheriff_sales",
                       "ok.otc.top100_delinquencies"],
           "courts": FEDERAL_COURTS,
           "owners": ["ok.canadian.parcels", "ok.cleveland.parcels", "ok.oklahoma.parcels",
                      "ok.tulsa.parcels",
                      "ok.kay.parcels", "ok.mcclain.parcels",
                      "ok.creek.parcels", "ok.osage.parcels", "ok.rogers.parcels",
                      "ok.wagoner.parcels"]},
    "OR": {"debtor_doc_types": {"or.sos.ucc": ["TAX_LIEN_FEDERAL", "STATUTORY_LIEN"],
                                # lenders' liens on crops: read as UCC filings, never as debts
                                "or.sos.farm_liens": ["TAX_LIEN_FEDERAL", "STATUTORY_LIEN"]},
           "debtors": ["or.sos.ucc", "or.sos.farm_liens", "or.dor.delinquent_taxpayers",
                       "or.deschutes.sheriff_sales", "or.josephine.sheriff_sales",
                       "or.ossa.sheriff_sales"],
           "courts": FEDERAL_COURTS, "registries": ["or.sos.business"],
           "owners": ["or.deschutes.parcels", "or.jackson.parcels", "or.lane.parcels",
                      "or.multnomah.parcels", "or.josephine.parcels", "or.yamhill.parcels",
                      "or.klamath.parcels", "or.umatilla.parcels", "or.jefferson.parcels",
                      "or.baker.parcels", "or.clackamas.parcels", "or.crook.parcels",
                      "or.gilliam.parcels", "or.hood_river.parcels", "or.lake.parcels",
                      "or.washington.parcels", "or.columbia.parcels"],
           "deeds": ["or.jackson.latest_sales"]},
    "SC": {"debtors": ["sc.horry.delinquent_tax_sale", "sc.york.tax_sale",
                       "sc.beaufort.delinquent_taxes",
                       "sc.allendale.delinquent_taxes",
                       "sc.bamberg.delinquent_taxes",
                       "sc.barnwell.delinquent_taxes",
                       "sc.calhoun.delinquent_taxes",
                       "sc.cherokee.delinquent_taxes",
                       "sc.clarendon.delinquent_taxes",
                       "sc.darlington.delinquent_taxes",
                       "sc.dillon.delinquent_taxes",
                       "sc.horry.delinquent_taxes",
                       "sc.kershaw.delinquent_taxes",
                       "sc.laurens.delinquent_taxes",
                       "sc.lee.delinquent_taxes",
                       "sc.lexington.delinquent_taxes",
                       "sc.mccormick.delinquent_taxes",
                       "sc.newberry.delinquent_taxes",
                       "sc.orangeburg.delinquent_taxes",
                       "sc.saluda.delinquent_taxes",
                       "sc.union.delinquent_taxes",
                       "sc.williamsburg.delinquent_taxes",
                       "sc.edgefield.delinquent_taxes",
                       "sc.sumter.delinquent_taxes",
                       "sc.colleton.delinquent_tax_sale", "sc.georgetown.delinquent_tax_sale",
                       "sc.georgetown.tax_sale_sold", "sc.greenville.delinquent_tax_sale",
                       "sc.pickens.delinquent_tax_sale", "sc.charleston.foreclosure_sales",
                       "sc.horry.foreclosure_sales", "sc.anderson.foreclosure_sales",
                       "sc.pickens.foreclosure_sales"],
           "courts": FEDERAL_COURTS,
           "parcel_on_lien": True,
           "owners": ["sc.charleston.parcels", "sc.georgetown.parcels", "sc.greenville.parcels",
                      "sc.horry.parcels", "sc.lancaster.parcels", "sc.lexington.parcels",
                      "sc.spartanburg.parcels", "sc.york.parcels", "sc.beaufort.parcels",
                      "sc.berkeley.parcels", "sc.dorchester.parcels", "sc.pickens.parcels",
                      "sc.sumter.parcels", "sc.florence.parcels",
                      "sc.colleton.parcels", "sc.greenwood.parcels", "sc.mccormick.parcels",
                      "sc.dillon.parcels", "sc.edgefield.parcels", "sc.kershaw.parcels",
                      "sc.richland.parcels", "sc.williamsburg.parcels",
                      "sc.anderson.parcels", "sc.laurens.parcels", "sc.orangeburg.parcels",
                      "sc.saluda.parcels", "sc.hampton.parcels",
                      "sc.calhoun.parcels", "sc.jasper.parcels"],
           # York: the full history holds each parcel's latest deed too, so last_deed is not read.
           "deeds": ["sc.spartanburg.last_deed",
                     "sc.york.sales_history"]},
    # South Dakota's business-tax delinquents (a lien filed on each) against county owners.
    "SD": {"debtors": ["sd.dor.top_delinquent_business", "sd.meade.delinquent_taxes",
                       "sd.perkins.delinquent_taxes"],
           "courts": FEDERAL_COURTS,
           "owners": ["sd.beadle.parcels", "sd.codington.parcels", "sd.lincoln.parcels",
                      "sd.miner.parcels", "sd.minnehaha.parcels", "sd.pennington.parcels",
                      "sd.clark.parcels", "sd.deuel.parcels", "sd.edmunds.parcels",
                      "sd.grant.parcels", "sd.hamlin.parcels", "sd.hand.parcels",
                      "sd.kingsbury.parcels", "sd.moody.parcels", "sd.roberts.parcels",
                      "sd.brookings.parcels", "sd.dewey.parcels",
                      "sd.minnehaha_county.parcels"],
           "deeds": ["sd.lincoln.property_sales",
                     "sd.beadle.last_deed", "sd.dor.property_sales",
                     "sd.dor.property_sales_2021_2022", "sd.minnehaha.commercial_sales_2025",
                     "sd.minnehaha.property_sales", "sd.minnehaha.property_sales_2018",
                     "sd.minnehaha.property_sales_2019", "sd.minnehaha.property_sales_2020",
                     "sd.minnehaha.property_sales_2021", "sd.minnehaha.residential_sales_2025",
                     "sd.pennington.last_deed"]},
    # tennesseetrustee.org counties and towns name the parcel by GISLINK, the tn.owners.parcels key.
    "TN": {"debtors": ["tn.hamilton.delinquent_taxes", "tn.hamilton.personal_property_taxes",
                       "tn.clay.delinquent_taxes", "tn.fentress.delinquent_taxes",
                       "tn.macon.delinquent_taxes", "tn.rhea.delinquent_taxes",
                       "tn.sequatchie.delinquent_taxes", "tn.trousdale.delinquent_taxes",
                       "tn.dunlap.city_delinquent_taxes", "tn.erwin.city_delinquent_taxes",
                       "tn.martin.city_delinquent_taxes", "tn.medina.city_delinquent_taxes",
                       "tn.south_pittsburg.city_delinquent_taxes",
                       "tn.waverly.city_delinquent_taxes",
                       "tn.clinton.city_delinquent_taxes",
                       "tn.dickson.city_delinquent_taxes",
                       "tn.etowah.city_delinquent_taxes",
                       "tn.lewisburg.city_delinquent_taxes",
                       "tn.loudon.city_delinquent_taxes",
                       "tn.cookeville.city_delinquent_taxes",
                       "tn.lawrence.delinquent_taxes", "tn.shelby.delinquent_taxes",
                       "tn.shelby.tax_sale_parcels", "tn.hamilton.tax_sale_parcels",
                       "tn.montgomery.tax_sale_results", "tn.chattanooga.delinquent_tax_suit_2020",
                       "tn.chattanooga.delinquent_tax_suit_2021",
                       "tn.chattanooga.delinquent_tax_suit_2022",
                       "tn.chattanooga.delinquent_tax_suit_2023",
                       "tn.chattanooga.delinquent_tax_suit_2024"],
           "courts": ["tn.davidson.circuit_judgments",
                      *FEDERAL_COURTS],
           "parcel_on_lien": True,
           "owners": ["tn.davidson.parcels", "tn.hamilton.parcels", "tn.rutherford.cama",
                      "tn.washington.parcels", "tn.williamson.parcels", "tn.owners.parcels",
                      "tn.hamblen.parcels",
                      "tn.montgomery.parcels",
                      "tn.sevier.parcels"],
           "deeds": ["tn.rutherford.cama_last_sale"]},
    # Utah County Recorder index: recorded judgment liens, federal and state tax liens and
    # lien notices are debts; its deeds, trust deeds and releases give the open mortgages and
    # the transfers on Utah County parcels (serial = ut.utah.parcels PARCELID).
    "UT": {"debtors": ["ut.box_elder.tax_sale", "ut.morgan.delinquent_taxes",
                       "ut.utah.recorder_index",
                       "ut.iron.delinquent_taxes", "ut.wasatch.delinquent_taxes"],
           "debtor_doc_types": {"ut.utah.recorder_index": [
               "JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "TAX_LIEN_FEDERAL", "TAX_LIEN_STATE",
               "STATUTORY_LIEN", "HOA_LIEN"]},
           "courts": ["ut.courts.weekly_judgments",
                      *FEDERAL_COURTS], "parcel_on_lien": True,
           "owners": ["ut.salt_lake.parcels", "ut.utah.parcels", "ut.weber.parcels",
                      "ut.iron.parcels", "ut.sevier.parcels"],
           "deeds": ["ut.utah.recorder_index"], "mortgages": ["ut.utah.recorder_index"]},
    # Pend Oreille County's recorder index prints the parcel number the owner layer uses: its
    # federal tax liens and lien notices are debts, its deeds of trust and releases the open
    # mortgages, its deeds the transfers.
    "WA": {"debtors": ["wa.king.tax_foreclosure_parcels", "wa.king.rp_tax_receivables",
                       "wa.snohomish.sheriff_sales", "wa.pend_oreille.recorder_index"],
           "debtor_doc_types": {"wa.pend_oreille.recorder_index": [
               "TAX_LIEN_FEDERAL", "STATUTORY_LIEN"]},
           "courts": ["wa.courts.superior_judgments",
                      *FEDERAL_COURTS],
           "owners": ["wa.snohomish.parcels", "wa.spokane.parcels", "wa.thurston.parcels",
                      "wa.whatcom.parcels", "wa.grant.parcels", "wa.island.parcels",
                      "wa.kitsap.parcels", "wa.pierce.parcels", "wa.chelan.parcels",
                      "wa.skamania.parcels", "wa.wahkiakum.parcels",
                      "wa.walla_walla.parcels", "wa.pend_oreille.parcels",
                      "wa.benton.parcels", "wa.grays_harbor.parcels", "wa.whitman.parcels",
                      "wa.douglas.parcels"],
           # Grant County qualifying sales by excise affidavit; Benton's sales by parcel.
           # wa.clark.taxlot_sales is not read: no run has a Clark owner layer.
           "deeds": ["wa.grant.parcel_sales", "wa.benton.sales_history",
                     "wa.pend_oreille.recorder_index"],
           "mortgages": ["wa.pend_oreille.recorder_index"]},
    "VA-COUNTIES": {"debtors": ["va.norfolk.tax_delinquent", "va.virginia_beach.delinquent_taxes",
                                "va.newport_news.delinquent_taxes",
                    "va.fauquier.delinquent_taxes",
                                "va.staunton_city.delinquent_taxes",
                                "va.northampton.unpaid_bills",
                                "va.stafford.delinquent_real_estate",
                                "va.wythe.delinquent_personal_property",
                                "va.fairfax_city.delinquent_real_estate",
                                "va.fairfax_city.delinquent_personal_property",
                                "va.colonial_heights.delinquent_real_estate",
                                "va.danville_city.delinquent_real_estate",
                                "va.frederick.delinquent_personal_property",
                                "va.frederick.delinquent_real_estate",
                                "va.warren.delinquent_real_estate",
                                "va.front_royal.delinquent_real_estate",
                                "va.franklin.delinquent_taxes",
                                "va.charles_city.delinquent_real_estate",
                                "va.southampton.delinquent_real_estate",
                                "va.southampton.delinquent_personal_property",
                                "va.amelia.delinquent_real_estate",
                                "va.amelia.delinquent_personal_property",
                                "va.amelia.delinquent_business_license",
                                "va.bristol_city.delinquent_real_estate",
                                "va.bristol_city.delinquent_personal_property",
                                "va.roanoke_county.delinquent_real_estate"],
                    "courts": FEDERAL_COURTS,
                    "parcel_on_lien": True,
                    "owners": ["va.albemarle.parcels", "va.alexandria_city.parcels",
                               "va.charles_city.parcels",
                               "va.henrico.parcels",
                               "va.chesapeake_city.parcels", "va.chesterfield.parcels",
                               "va.essex.parcels",
                               "va.fauquier.parcels", "va.franklin_city.parcels",
                               "va.gloucester.parcels", "va.isle_of_wight.parcels",
                               "va.james_city.parcels", "va.loudoun.parcels",
                               "va.lynchburg_city.parcels", "va.newport_news_city.parcels",
                               "va.norfolk_city.parcels", "va.portsmouth_city.parcels",
                               "va.prince_william.parcels", "va.spotsylvania.parcels",
                               "va.suffolk_city.parcels", "va.virginia_beach_city.parcels",
                               "va.williamsburg_city.parcels", "va.york.parcels",
                               "va.roanoke_county.parcels",
                               "va.montgomery.parcels", "va.new_kent.parcels",
                               "va.page.parcels",
                               "va.danville_city.parcels", "va.highland.parcels",
                               "va.caroline.parcels", "va.colonial_heights_city.parcels",
                               "va.hopewell_city.parcels", "va.petersburg_city.parcels",
                               "va.radford_city.parcels", "va.salem_city.parcels",
                               "va.wise.parcels", "va.wythe.parcels",
                               "va.amherst.parcels", "va.appomattox.parcels",
                               "va.campbell.parcels", "va.charlottesville_city.parcels",
                               "va.dinwiddie.parcels", "va.fluvanna.parcels",
                               "va.franklin_county.parcels", "va.hanover.parcels",
                               "va.king_and_queen.parcels", "va.lexington_city.parcels",
                               "va.louisa.parcels", "va.mathews.parcels", "va.middlesex.parcels",
                               "va.prince_edward.parcels", "va.pulaski.parcels",
                               "va.staunton_city.parcels", "va.augusta.parcels",
                               "va.harrisonburg_city.parcels", "va.lunenburg.parcels",
                               "va.powhatan.parcels", "va.shenandoah.parcels",
                               "va.stafford.parcels", "va.winchester_city.parcels",
                               "va.halifax.parcels", "va.mecklenburg.parcels",
                               "va.culpeper.parcels", "va.greene.parcels",
                               "va.westmoreland.parcels"],
                    # va.fairfax.real_estate_sales is not read: no Fairfax owner layer here.
                    "deeds": ["va.norfolk.property_transfers", "va.virginia_beach.property_sales",
                              "va.lynchburg.last_sale", "va.charles_city.property_sales",
                              "va.norfolk.property_transfers_2019_2026"],
                    "record_owners": ["va.lynchburg.building_permits",
                                      "va.lynchburg.code_violations"]},
    # Ohio's statewide Name field is a placeholder: county layers carry the owner names.
    "OH-COUNTIES": {"debtors": ["oh.lorain.sheriff_sales", "oh.medina.sheriff_sales",
                                "oh.clermont.sheriff_sale_results", "oh.harrison.sheriff_sales",
                                "oh.hancock.sheriff_sales",
                                "oh.hancock.sheriff_sales_archive",
                                "oh.marion.sheriff_sales", "oh.union.sheriff_sales",
                                "oh.allen.sheriff_sales",
                                "oh.cuyahoga.delinquent_taxes", "oh.cuyahoga.forfeited_land_sale",
                                "oh.franklin.tax_lien_sale", "oh.franklin.delinquent_taxes",
                                "oh.greene.delinquent_taxes", "oh.geauga.delinquent_taxes",
                                "oh.guernsey.delinquent_taxes",
                                "oh.coshocton.delinquent_taxes",
                                "oh.coshocton.sheriff_sales",
                                "oh.henry.delinquent_taxes", "oh.henry.sheriff_sales",
                                "oh.henry.tax_sales",
                                "oh.lorain.delinquent_taxes", "oh.lorain.forfeited_land_sale",
                                "oh.stark.delinquent_taxes", "oh.stark.foreclosures",
                                "oh.stark.civil_sales", "oh.summit.delinquent_taxes",
                                "oh.trumbull.delinquent_taxes", "oh.belmont.delinquent_taxes",
                                "oh.brown.delinquent_taxes", "oh.carroll.delinquent_taxes",
                                "oh.clinton.delinquent_taxes", "oh.erie.delinquent_taxes",
                                "oh.fayette.delinquent_taxes", "oh.holmes.delinquent_taxes",
                                "oh.huron.delinquent_taxes",
                                "oh.knox.delinquent_taxes", "oh.logan.delinquent_taxes",
                                "oh.morgan.delinquent_taxes", "oh.ottawa.delinquent_taxes",
                                "oh.shelby.delinquent_taxes",
                                "oh.stark.forfeited_land_sale"],
                    "courts": ["oh.wayne.judgment_liens", "oh.wayne.municipal_civil_judgments",
                               "oh.rocky_river.municipal_civil_judgments",
                               "oh.south_euclid.municipal_civil_judgments", *FEDERAL_COURTS],
                    "parcel_on_lien": True,
                    "owners": ["oh.clermont.parcels", "oh.cuyahoga.parcels",
                               "oh.fairfield.parcels", "oh.franklin.parcels", "oh.greene.parcels",
                               "oh.coshocton.parcels", "oh.henry.parcels",
                               "oh.holmes.parcels", "oh.lake.parcels", "oh.licking.parcels",
                               "oh.lorain.parcels", "oh.lucas.parcels", "oh.mahoning.parcels",
                               "oh.medina.parcels",
                               "oh.belmont.parcels", "oh.brown.parcels", "oh.clinton.parcels",
                               "oh.erie.parcels", "oh.fayette.parcels", "oh.geauga.parcels",
                               "oh.knox.parcels", "oh.logan.parcels", "oh.morgan.parcels",
                               "oh.ottawa.parcels", "oh.carroll.parcels", "oh.huron.parcels",
                               "oh.shelby.parcels",
                               "oh.pickaway.parcels", "oh.stark.parcels", "oh.summit.parcels",
                               "oh.trumbull.parcels", "oh.tuscarawas.parcels", "oh.wayne.parcels",
                               "oh.delaware.parcels", "oh.union.parcels",
                               "oh.montgomery.parcels"],
                    "deeds": ["oh.union.sales", "oh.cuyahoga.last_transfer",
                              "oh.cuyahoga.parcel_sales",
                              "oh.clermont.property_sales", "oh.franklin.transfers_010",
                              "oh.franklin.transfers_020_277", "oh.franklin.transfers_410_610",
                              "oh.medina.transfers",
                              "oh.stark.property_sales", "oh.trumbull.transfers",
                              "oh.belmont.auditor_transfers", "oh.clinton.auditor_transfers",
                              "oh.erie.auditor_transfers", "oh.huron.auditor_transfers",
                              "oh.knox.auditor_transfers", "oh.logan.auditor_transfers",
                              "oh.ottawa.auditor_transfers", "oh.holmes.auditor_transfers",
                              "oh.lorain.auditor_transfers"],
                    "record_owners": ["oh.franklin.rental_contacts"]},
    "TX-COUNTIES": {"debtors": ["tx.guadalupe.constable_sales", "tx.tabc.credit_law_delinquent"],
                    # Angelina, Calhoun and Wise match nothing until a layer of theirs is here.
                    "courts": ["tx.williamson.jp_civil_judgments",
                               "tx.angelina.district_civil_judgments",
                               "tx.calhoun.district_civil_judgments",
                               "tx.montgomery.district_civil_judgments",
                               "tx.wise.civil_judgments",
                               *FEDERAL_COURTS],
                    "owners": ["tx.collin.parcels", "tx.dallas_city.parcels",
                               "tx.montgomery.parcels", "tx.navarro.parcels",
                               "tx.archer.parcels",
                               "tx.dawson.parcels",
                               "tx.eastland.parcels",
                               "tx.houston.parcels",
                               "tx.winkler.parcels",
                               "tx.smith.parcels",
                               "tx.johnson.parcels",
                               "tx.guadalupe.parcels",
                               "tx.liberty.parcels",
                               "tx.wichita.cad_roll",
                               "tx.atascosa.parcels",
                               "tx.brown.parcels",
                               "tx.midland.parcels",
                               "tx.hood.parcels",
                               "tx.galveston.cad_roll",
                               "tx.cameron.cad_roll",
                               "tx.jefferson.cad_roll",
                               "tx.orange.parcels",
                               "tx.williamson.parcels", "tx.travis.parcels",
                               "tx.jefferson.parcels",
                               "tx.cameron.parcels",
                               "tx.denton.parcels",
                               "tx.ector.parcels",
                               "tx.el_paso.parcels",
                               "tx.fort_bend.parcels",
                               "tx.grayson.parcels",
                               "tx.harris.parcels",
                               "tx.tarrant.parcels",
                               "tx.wichita.parcels",
                               "tx.ellis.parcels",
                               "tx.galveston.parcels",
                               "tx.rockwall.parcels",
                               "tx.webb.parcels",
                               "tx.mclennan.parcels"],
                    "record_owners": ["tx.collin.cad_building_permits"]},
    "MD-COUNTIES": {"debtors": ["md.mhic.guaranty_fund_awards",
                    "md.st_marys.tax_sale", "md.frederick.tax_sale",
                    "md.harford.tax_sale_2026",
                                "md.washington.tax_sale_2026", "md.cecil.tax_sale_2026",
                                "md.anne_arundel.tax_sale_2026",
                                "md.anne_arundel.tax_liens_remaining", "md.calvert.tax_sale_2026",
                                "md.dorchester.tax_sale_2026", "md.allegany.tax_liens_2026"],
                    "courts": FEDERAL_COURTS,
                    "owners": ["md.anne_arundel.parcels", "md.baltimore_county.parcels",
                               "md.carroll.parcels", "md.charles.parcels", "md.dorchester.parcels",
                               "md.harford.parcels", "md.montgomery.parcels",
                               "md.st_marys.parcels", "md.washington.parcels",
                               "md.wicomico.parcels"],
                   "parcel_on_lien": True,
                   # SDAT's three latest transfers per account: keyed 24<county>-<acctid>, which
                   # is the Carroll, Charles, Dorchester, Harford, St. Mary's, Washington and
                   # Wicomico layers' key.
                   "deeds": ["md.sdat.transfers_1", "md.sdat.transfers_2", "md.sdat.transfers_3"]},
    # NJ wage-theft lists name employers; Monmouth's parcel layer names owners (SR-1A is blank).
    # Hawaii: statewide parcels plus Honolulu's owner tables; no state debt list is loaded,
    # so the national debts and federal courts are what it links.
    "HI": {"debtors": [], "owners": ["hi.statewide.parcels", "hi.honolulu.owners",
                                     "hi.maui.parcels", "hi.maui.owners", "hi.kauai.parcels",
                                     "hi.kauai.cpr_units", "hi.hawaii.parcels"],
           "courts": FEDERAL_COURTS},
    # Rhode Island: statewide and Providence parcels, the Secretary of State registry.
    # Puerto Rico: Bayamon and Ponce copies of the CRIM tax roll, and Bayamon latest sales.
    "PR": {"debtors": [], "owners": ["pr.bayamon.parcels", "pr.ponce.parcels"],
           "courts": FEDERAL_COURTS,
           "deeds": ["pr.bayamon.property_sales"]},
    "RI": {"debtors": ["ri.east_providence.tax_sale", "ri.pawtucket.tax_sale",
                       "ri.taxation.delinquent_businesses", "ri.taxation.delinquent_individuals"],
           "owners": ["ri.statewide.parcels", "ri.providence.parcels",
                                     "ri.cranston.parcels", "ri.warwick.parcels",
                                     "ri.portsmouth.parcels",
                                     "ri.glocester.parcels", "ri.new_shoreham.parcels",
                                     "ri.north_kingstown.parcels", "ri.south_kingstown.parcels",
                                     "ri.west_greenwich.parcels",
                      "ri.foster.parcels"],
           "courts": FEDERAL_COURTS, "registries": ["ri.sos.business"]},
    # New Jersey statewide: the 16 county sheriff-sale lists (defendants at the property
    # address) and the NJ labor judgments against the statewide parcels (owner names
    # withheld under Daniel's Law: address rules and nameless-lot leads do the matching).
    "NJ": {"debtors": ["nj.atlantic.sheriff_sales", "nj.bergen.sheriff_sales",
                       "nj.burlington.sheriff_sales", "nj.camden.sheriff_sales",
                       "nj.cape_may.sheriff_sales", "nj.cumberland.sheriff_sales",
                       "nj.essex.sheriff_sales", "nj.gloucester.sheriff_sales",
                       "nj.hudson.sheriff_sales", "nj.hunterdon.sheriff_sales",
                       "nj.middlesex.sheriff_sales", "nj.monmouth.sheriff_sales",
                       "nj.morris.sheriff_sales", "nj.passaic.sheriff_sales",
                       "nj.salem.sheriff_sales", "nj.union.sheriff_sales",
                   "nj.dol.wage_watchlist", "nj.dol.wall", "nj.north_bergen.tax_sale",
                       "nj.bridgeton.municipal_tax_liens",
                       "nj.east_orange.municipal_tax_liens",
                       "nj.hammonton.municipal_tax_liens",
                       "nj.atlantic_egg_harbor_township.municipal_tax_liens",
                       "nj.vineland.municipal_tax_liens",
                       "nj.irvington.municipal_tax_liens",
                       "nj.millville.municipal_tax_liens",
                       "nj.pleasantville.municipal_tax_liens"],
           "owners": ["nj.statewide.parcels"], "courts": FEDERAL_COURTS,
           # Every recorded deed's SR1A (price, transfer fee, lots; names published blank).
           "deeds": ["nj.treasury.sr1a"]},
    "NJ-MONMOUTH": {"debtors": ["nj.dol.wage_watchlist", "nj.dol.wall"], "courts": FEDERAL_COURTS,
                    "owners": ["nj.monmouth.parcels"]},
    # Prince George's County MD owners (the county's property file; MD's statewide layer has no
    # owner names) against the national lists and the MD bankruptcy feeds.
    # Its Foreclosed Property Registry names no one: each filing links to the parcel's owner.
    "MD-PRINCE-GEORGES": {"debtors": ["md.prince_georges.foreclosures"],
                          "owners": ["md.prince_georges.parcels"],
                          "courts": FEDERAL_COURTS, "parcel_on_lien": True},
    # Kent County DE owners against Delaware's top delinquent taxpayer lists.
    "DE": {"debtors": ["de.new_castle.sheriff_sales", "de.sussex.sheriff_sales",
                    "de.kent.sheriff_sale_results",
                    "de.revenue.top_delinquent_personal",
                       "de.revenue.top_delinquent_business"],
           "owners": ["de.kent.parcels", "de.newcastle.parcels", "de.sussex.parcels"],
           "courts": FEDERAL_COURTS},
    # Maricopa: tax liens the annual sale did not sell (State-held), owed by the APN's owner;
    # sheriff's sales (CivilView) name the judgment defendants and the property address.
    "AZ-MARICOPA": {"debtors": ["az.maricopa.delinquent_tax_parcels",
                    "az.maricopa.unsold_tax_liens", "az.maricopa.sheriff_sales"],
                    "owners": ["az.maricopa.parcels"], "parcel_on_lien": True,
                    "courts": FEDERAL_COURTS, "deeds": ["az.maricopa.last_sale"]},
    # Indiana statewide owners plus Marion County's (Indianapolis) mailing addresses. Grant
    # and Morgan County sheriff sale lists name the judgment defendants and the judgment.
    "IN": {"debtors": ["in.delaware.tax_sale", "in.delaware.tax_sale_results",
                       "in.st_joseph.tax_sale", "in.hammond.tax_sale_2027",
                       "in.vanderburgh.tax_sale_2026", "in.grant.sheriff_sales",
                       "in.morgan.sheriff_sales", "in.county_sites.tax_sales",
                       "in.kosciusko.tax_sale_2026",
                       "in.hancock.sheriff_sales", "in.county_sites.tax_sale_ads"],
           "owners": ["in.statewide.parcels", "in.dlgf.parcels", "in.marion.parcels",
                      "in.vanderburgh.parcels", "in.lake.parcels",
                      "in.porter.parcels"],
           "parcel_on_lien": True,
           "courts": ["in.hamilton.judgment_dockets", *FEDERAL_COURTS],
           "deeds": ["in.st_joseph.transfer_history"],
           "record_owners": ["in.dlgf.sales_disclosures"]},
    # DC: prior-year real property tax owed by the lot's owner (OTR extract, keyed by SSL).
    "DC": {"debtors": ["dc.otr.delinquent_taxes"], "owners": ["dc.statewide.parcels"],
           "parcel_on_lien": True, "registries": ["dc.dlcp.business"], "courts": FEDERAL_COURTS,
           # OTR's CAMA sale history per lot (prices, no names), keyed by SSL.
           "deeds": ["dc.otr.property_sales"],
           "record_owners": ["dc.dob.building_permits", "dc.otr.vacant_blighted"]},
    # Maine's statewide table has owners as each town last sent them (2011-2012 for many); the
    # towns' own layers are current. derived_facts.owner_sources_disagree flags the difference.
    "ME": {"debtors": ["me.cushing.unpaid_taxes", "me.cushing.tax_liens_2024",
                       "me.mapleton.delinquent_taxes", "me.orland.unpaid_real_estate",
                       "me.raymond.delinquent_taxes", "me.blue_hill.unpaid_taxes",
                       "me.pownal.unpaid_taxes", "me.thomaston.delinquent_personal_property",
                       "me.thomaston.delinquent_real_estate", "me.durham.outstanding_taxes",
                       "me.chelsea.unpaid_real_estate_2024", "me.bar_harbor.unpaid_real_estate",
                       "me.arundel.tax_liens_2024", "me.cornish.unpaid_taxes",
                       "me.turner.uncollected_taxes", "me.union.delinquent_taxes"],
           "owners": ["me.statewide.parcels", "me.auburn.parcels", "me.bangor.parcels",
                      "me.bar_harbor.parcels", "me.brewer.parcels", "me.bridgton.parcels",
                      "me.brunswick.parcels", "me.camden.parcels", "me.durham.parcels",
                      "me.gorham.parcels", "me.gray.parcels", "me.hampden.parcels",
                      "me.jay.parcels", "me.naples.parcels", "me.old_orchard_beach.parcels",
                      "me.old_town.parcels", "me.orono.parcels", "me.paris.parcels",
                      "me.pittsfield.parcels", "me.portland.parcels", "me.south_portland.parcels",
                      "me.warren.parcels", "me.washington.parcels", "me.wells.parcels",
                      "me.westbrook.parcels"],
           "courts": FEDERAL_COURTS},
    "MS-JACKSON": {"debtors": ["ms.jackson.tax_sale"], "owners": ["ms.statewide.parcels"],
                   "courts": FEDERAL_COURTS},
    "MS-LAUDERDALE": {"debtors": ["ms.lauderdale.delinquent_garbage_fees"],
                      "owners": ["ms.statewide.parcels"], "courts": FEDERAL_COURTS},
    # Its recorder indexes (config/match_sources: Lubbock, Tom Green) name the parcel by its
    # roll id: 5,254 more debts confirmed with parcel_on_lien, none lost (2026-12-28 trial).
    "TX-REAL": {"debtors": ["tx.real.delinquent_taxes"], "owners": ["tx.statewide.parcels"],
                "courts": FEDERAL_COURTS, "parcel_on_lien": True},
    "TX-SABINE": {"debtors": ["tx.sabine.delinquent_taxes"],
                  "owners": ["tx.statewide.parcels"], "parcel_on_lien": True,
                  "courts": FEDERAL_COURTS},
}  # fmt: skip

# The last-sale columns of county parcel layers a run already reads as owners (config/deeds
# <state>.<county>.last_sale: price, date and deed reference, keyed exactly as the parcel
# layer keys its parcels), read as that run's deeds. docs/sources/sale-prices.md lists them.
COUNTY_LAST_SALES: dict[str, list[str]] = {
    "AL": ["al.morgan.last_sale",
           "al.tuscaloosa.last_sale", "al.cullman.last_sale", "al.marshall.last_sale",
           "al.talladega.last_sale", "al.macon.last_sale"],
    "GA": ["ga.bibb.last_sale", "ga.chatham.last_sale", "ga.clayton.last_sale",
           "ga.newton.last_sale",
           "ga.floyd.sales"],
    "IA": ["ia.scott.last_sale", "ia.woodbury.last_sale",
           "ia.story.last_sale", "ia.linn.last_sale"],
    "IN": ["in.vanderburgh.last_sale"],
    "KY": ["ky.boone.sales_history",
           "ky.campbell.last_sale", "ky.pendleton.last_sale"],
    "LA-COUNTIES": ["la.ascension.last_sale", "la.livingston.last_sale",
                    "la.tangipahoa.last_sale",
                    "la.st_bernard.last_sale"],
    "MD-BALTIMORE": ["md.baltimore_city.last_sale"],
    "MD-COUNTIES": ["md.montgomery.last_sale"],
    "ME": ["me.orono.last_sale", "me.brunswick.last_sale", "me.jay.last_sale",
           "me.durham.last_sale", "me.auburn.last_sale", "me.auburn.previous_sale",
           "me.statewide.last_sale", "me.bangor.last_sale"],
    "MI-COUNTIES": ["mi.grand_traverse.last_sale", "mi.cass.last_sale",
                    "mi.midland.parcel_sales"],
    "MI-DETROIT": ["mi.wayne.last_sale"],
    "NC": ["nc.durham.last_sale", "nc.guilford.last_sale", "nc.haywood.property_sales",
           "nc.onslow.last_sale",
           "nc.swain.last_sale", "nc.statewide.last_sale", "nc.statewide.last_sale_text",
           "nc.harnett.property_sales", "nc.new_hanover.property_sales", "nc.catawba.last_sale"],
    "NE-COUNTIES": ["ne.cass.last_sale"],
    "NV-WASHOE": ["nv.washoe.last_sale"],
    "NY": ["ny.niagara.last_sale"],
    "OH": ["oh.mahoning.last_sale", "oh.auglaize.last_sale", "oh.columbiana.last_sale",
           "oh.erie.last_sale", "oh.clinton.last_sale", "oh.logan.last_sale",
           "oh.muskingum.last_sale", "oh.butler.last_sale", "oh.clark.last_sale",
           "oh.darke.last_sale", "oh.defiance.last_sale", "oh.gallia.last_sale",
           "oh.guernsey.last_sale", "oh.highland.last_sale", "oh.miami.last_sale",
           "oh.monroe.last_sale", "oh.putnam.last_sale", "oh.van_wert.last_sale",
           "oh.washington.last_sale", "oh.williams.last_sale", "oh.madison.last_sale",
           "oh.ashland.last_sale", "oh.champaign.last_sale", "oh.hocking.last_sale",
           "oh.jackson.last_sale", "oh.lawrence.last_sale", "oh.marion.last_sale",
           "oh.mercer.last_sale", "oh.morrow.last_sale", "oh.paulding.last_sale",
           "oh.perry.last_sale", "oh.ross.last_sale", "oh.ashtabula.last_sale"],
    "OH-COUNTIES": ["oh.fairfield.last_sale", "oh.greene.last_sale", "oh.holmes.last_sale",
                    "oh.lorain.last_sale", "oh.mahoning.last_sale", "oh.tuscarawas.last_sale",
                    "oh.delaware.last_sale", "oh.wayne.last_sale",
                    "oh.henry.last_sale"],
    "OK": ["ok.cleveland.last_sale", "ok.tulsa.last_sale",
           "ok.kay.last_sale", "ok.mcclain.last_sale"],
    "OR": ["or.josephine.last_sale", "or.klamath.last_sale", "or.multnomah.last_sale",
           "or.yamhill.last_sale"],
    "PA": ["pa.berks.last_sale", "pa.chester.last_sale", "pa.cumberland.last_sale",
           "pa.franklin.last_sale", "pa.mercer.last_sale", "pa.montgomery.last_sale",
           "pa.york.last_sale",
           "pa.northumberland.last_sale", "pa.adams.last_sale", "pa.crawford.last_sale",
           "pa.beaver.last_sale"],
    "RI": ["ri.portsmouth.last_sale",
           "ri.glocester.last_sale",
           "ri.cranston.last_sale", "ri.foster.last_sale"],
    "SC": ["sc.beaufort.last_sale", "sc.berkeley.last_sale", "sc.dorchester.last_sale",
           "sc.georgetown.last_sale", "sc.greenville.last_sale", "sc.lexington.last_sale",
           "sc.mccormick.last_sale", "sc.dillon.last_sale", "sc.williamsburg.last_sale",
           "sc.kershaw.last_sale", "sc.edgefield.last_sale", "sc.horry.last_sale",
           "sc.saluda.last_sale",
           "sc.calhoun.last_sale", "sc.anderson.property_sales",
           "sc.laurens.last_sale"],
    "SD": ["sd.codington.last_sale", "sd.miner.last_sale"],
    "TN": ["tn.davidson.last_sale", "tn.hamilton.sales_history", "tn.washington.last_sale"],
    "TX-COUNTIES": ["tx.travis.last_sale", "tx.ellis.last_sale", "tx.rockwall.last_sale",
                    "tx.mclennan.last_sale"],
    "VA-COUNTIES": ["va.albemarle.last_sale", "va.chesapeake_city.last_sale",
                    "va.chesterfield.last_sale", "va.fauquier.last_sale", "va.henrico.last_sale",
                    "va.roanoke_county.sales_history", "va.spotsylvania.last_sale",
                    "va.danville_city.last_sale", "va.lynchburg_city.last_sale",
                    "va.petersburg_city.last_sale", "va.salem_city.last_sale",
                    "va.hopewell_city.last_sale", "va.wythe.last_sale",
                    "va.prince_william.last_sale", "va.amherst.last_sale",
                    "va.lexington_city.last_sale",
                    "va.culpeper.last_sale", "va.new_kent.last_sale", "va.montgomery.last_sale"],
    "WA": ["wa.thurston.last_sale", "wa.walla_walla.last_sale", "wa.jefferson.last_sale",
           "wa.pend_oreille.last_sale"],
    "AK": ["ak.anchorage.last_sale", "ak.lakepen.last_sale"],
    "CA": ["ca.losangeles.last_sale"],
    "CO": ["co.archuleta.last_sale", "co.garfield.last_sale", "co.kitcarson.last_sale"],
    "ID": ["id.clearwater.last_sale"],
    "IL-COUNTIES": ["il.macoupin.last_sale", "il.fayette.last_sale", "il.ford.last_sale",
                    "il.iroquois.last_sale", "il.jackson.last_sale", "il.lawrence.last_sale",
                    "il.lee.last_sale",
                    "il.putnam.last_sale", "il.wayne.last_sale", "il.woodford.last_sale"],
    "KS": ["ks.shawnee.last_sale"],
    "MN": ["mn.beltrami.last_sale", "mn.brown.last_sale"],
    "MO": ["mo.bollinger.last_sale", "mo.jefferson.last_sale", "mo.st_louis_city.last_sale"],
    "NH": ["nh.rochester.last_sale", "nh.bristol.last_sale", "nh.londonderry.last_sale",
           "nh.dover.last_sale", "nh.peterborough.last_sale"],
    "MA": ["ma.cambridge.property_sales"],
}  # fmt: skip
# Sales histories (every sale, not only the latest) the same runs read as deeds.
COUNTY_SALES_HISTORY: dict[str, list[str]] = {
    "CA": ["ca.alameda.ownership_transfers"],
    "MN": ["mn.wright.sales_history"],
    "NC": ["nc.forsyth.property_sales", "nc.burke.property_sales"],
    "NE-COUNTIES": ["ne.lancaster.recent_sales"],
    "OH": ["oh.harrison.property_sales", "oh.lucas.parcel_sales", "oh.meigs.transfers",
           "oh.seneca.valid_sales"],
    "OH-COUNTIES": ["oh.lucas.parcel_sales"],
    "PA": ["pa.berks.deed_transfers"],
    "VA-COUNTIES": ["va.albemarle.property_sales",
                    "va.halifax.sales_history"],  # keyed as va.halifax.parcels
    "ID": ["id.valley.sales_history"],
    "CO": ["co.riogrande.last_sale"],
    "WA": ["wa.spokane.property_sales"],
}  # fmt: skip
for _lists in (COUNTY_LAST_SALES, COUNTY_SALES_HISTORY):
    for _run, _sales in _lists.items():
        STATES[_run]["deeds"] = [*(STATES[_run].get("deeds") or []), *_sales]

# Ohio auditors' full extracts (config/issg): the delinquent manufactured home taxes. Their
# special assessments are levies, not debts, so not here (as oh.clermont.special_assessments).
# The 12 other counties' lists, and 12 Texas delinquent tax rolls, wait for a sample recorded
# from the county: so far only made-up rows test their readers.
STATES["OH-COUNTIES"]["debtors"] += [
    "oh.fayette.manufactured_home_delinquent",
    "oh.huron.manufactured_home_delinquent",
    "oh.logan.manufactured_home_delinquent",
]


MATCH_SOURCES = CONFIG_DIR / "match_sources"


def add_match_sources(states: dict[str, dict[str, Any]], folder: Path = MATCH_SOURCES) -> None:
    """Add the debtor, court and owner sources of config/match_sources/ to `states`, one file per
    run (the format is in that folder's README). A mistake in a file raises ValueError."""
    for key in ("debtors", "courts", "owners"):
        for path in sorted((folder / key).glob("*.y*ml")):
            where, run_name = f"{key}/{path.name}", path.stem
            if run_name not in states:
                raise ValueError(f"{where}: {run_name} is not a run in STATES")
            spec = states[run_name]
            data = yaml.safe_load(path.read_text())
            if not isinstance(data, dict) or set(data) != {"sources"} or not data["sources"]:
                raise ValueError(f"{where}: wants one key, sources, that is not empty")
            sources = data["sources"]
            right_kind = isinstance(sources, dict if key == "debtors" else list)
            if not right_kind:
                raise ValueError(f"{where}: sources is not the kind of list the README shows")
            names = list(sources)
            twice = sorted({n for n in names if names.count(n) > 1 or n in (spec.get(key) or [])})
            if twice:
                raise ValueError(f"{where}: already read by {run_name}: {', '.join(twice)}")
            spec[key] = [*(spec.get(key) or []), *names]
            if key != "debtors":
                continue
            limits = spec.get("debtor_doc_types") or {}
            if not isinstance(limits, dict):
                raise ValueError(f"{where}: {run_name} limits all its sources to one list")
            limits = dict(limits)
            for name, types in sources.items():
                if types == "all":
                    continue
                if not isinstance(types, list) or not types:
                    raise ValueError(f"{where}: {name} wants a list of doc types, or all")
                limits[name] = types
            if limits:
                spec["debtor_doc_types"] = limits
            # Read for nothing but their debts, so the run gets them cut down to those.
            spec["debts_only"] = [n for n, types in sources.items() if types != "all"]


add_match_sources(STATES)


# Every lake table a state's match reads (for pulling just these onto a fresh machine).
TABLES_READ = ("address", "party", "instrument", "instrument_party", "instrument_ref",
               "instrument_parcel", "owner_snapshot", "parcel", "parcel_assessment",
               "parcel_link", "business", "business_role", "judgment", "judgment_event",
               "case_party", "court_case", "docket_entry", "party_identifier",
               "judgment_detail", "claim_holder", "judgment_lien_filing", "clock_event",
               "title_vesting", "record_coverage", "instrument_case",
               "judgment_obligor", "data_issue")  # fmt: skip


# Lists that name the people behind businesses nationwide (carrier officers, NPI authorized
# officials, 990 officers, Form D related persons, insiders, adviser owners, mine controllers,
# FCC licensees, lobbying registrants), and the owners of registered assets (USPTO trademark
# owners, patent and trademark assignees: a mark or patent is property a creditor can reach).
# Every run reads them, plus its own state's license
# boards, as extra registries filtered to the run's state; they are optional: a run never
# fails for want of them (missing_sources leaves them out), and --list-sources names them
# under "optional_sources" so a loader can pull them.
#
# us.irs.ptin_holders is searched but not read here: its trade names are mostly the firm that
# employs the preparer, so it says where a person works, not what they own.
NATIONAL_REGISTRIES = ["us.cms.nppes", "us.dol.form5500", "us.dol.msha_mines",
                       "us.epa.frs.owners_operators", "us.fcc.uls_amateur",
                       "us.fcc.uls_gmrs", "us.fcc.uls_land_mobile_broadcast",
                       "us.fcc.uls_land_mobile_commercial", "us.fcc.uls_land_mobile_private",
                       "us.fmcsa.carrier_census", "us.irs.990_officers", "us.sec.form_d",
                       "us.sec.iapd_advisers", "us.sec.insiders",
                       "us.senate.lda_registrants", "us.uspto.patent_assignments",
                       "us.uspto.trademark_assignments", "us.uspto.trademark_owners"]  # fmt: skip
# Single-state lists of the people behind businesses that are not license configs.
STATE_REGISTRIES = {"TX": ["tx.rrc.p5_organizations"]}


def run_state(state: str) -> str:
    """A run's two-letter state: 'PA-ALLEGHENY' -> 'PA'."""
    return state.split("-", 1)[0]


def optional_registries(state: str) -> list[str]:
    """National people-behind-business lists plus the run's state license boards."""
    from equity.adapters.licenses import all_license_adapters

    prefix = run_state(state).lower() + "."
    boards = {a.source_id for a in all_license_adapters() if a.source_id.startswith(prefix)}
    return sorted({*NATIONAL_REGISTRIES, *STATE_REGISTRIES.get(run_state(state), []), *boards})


def bankruptcy_sources(state: str) -> list[str]:
    """The enabled bankruptcy-court RSS feeds of a run's state ('OH', 'WI-MILWAUKEE' -> WI)."""
    from equity.matching.bankruptcy import sources_for

    return sources_for(state.split("-", 1)[0])


def state_sources(state: str) -> list[str]:
    """Every source a state's match reads: debtors, courts, owners, mortgages, links, registries."""
    spec = STATES[state]
    keys = ("debtors", "courts", "writs", "owners", "mortgages", "links", "registries", "deeds",
            "record_owners")  # fmt: skip
    return sorted({s for k in keys for s in spec.get(k) or []} | set(bankruptcy_sources(state))
                  | set(FEDERAL_DEBTS))  # fmt: skip


def debts_only(state: str) -> dict[str, list[str]]:
    """The run's sources to cut down to their debts first ({source: doc types}): those of
    config/match_sources/debtors that the run does not also read for deeds or mortgages."""
    spec = STATES[state]
    others = {s for k in ("deeds", "mortgages", "record_owners", "owners", "links", "courts")
              for s in spec.get(k) or []}  # fmt: skip
    return {s: spec["debtor_doc_types"][s] for s in spec.get("debts_only") or []
            if s not in others}  # fmt: skip


def missing_sources(state: str, lake: Path = LAKE) -> list[str]:
    """The sources a state's run reads that have no Parquet in the lake, or whose build has not
    finished (Parquet but no _counts.json, as a killed build leaves it). A run reads a missing
    source as empty or partial, so its counts drop without an error; the summary names them."""
    return [s for s in state_sources(state) if not any((lake / s).glob("*/*.parquet"))
            or not (lake / s / "_counts.json").exists()]  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="equity.matching.resolve")
    ap.add_argument("--state", choices=sorted(STATES))
    ap.add_argument("--list-states", nargs="*", metavar="STATE",
                    help="print the given STATES keys (all when none are given) as a JSON list "
                         "for the weekly match workflow, then stop")  # fmt: skip
    ap.add_argument("--list-sources", action="store_true",
                    help="print the sources and tables this state reads, then stop")  # fmt: skip
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--out", type=Path, default=DERIVED, help="writes <out>/<state>/")
    ap.add_argument(
        "--require-all",
        action="store_true",
        help="refuse to run if a source the state reads is not in the lake",
    )
    ap.add_argument("--without-lookup", action="store_true",
                    help="match without the owner lookup (equity.matching.crossstate): property "
                         "in other states and other runs' counties is not found")  # fmt: skip
    args = ap.parse_args(argv)
    if args.list_states is not None:
        unknown = sorted(set(args.list_states) - set(STATES))
        if unknown:
            ap.error(f"not STATES keys: {', '.join(unknown)}")
        print(json.dumps(sorted(set(args.list_states)) or sorted(STATES)))
        return 0
    if args.state is None:
        ap.error("--state is required")
    if args.list_sources:
        print(json.dumps({"sources": state_sources(args.state), "tables": list(TABLES_READ),
                          "optional_sources": optional_registries(args.state)}))  # fmt: skip
        return 0
    missing = missing_sources(args.state, args.lake)
    if missing:
        print(f"{args.state}: not in the lake, read as empty: {', '.join(missing)}",
              file=sys.stderr)  # fmt: skip
        if args.require_all:
            return 2
    spec = STATES[args.state]
    from equity.matching import crossstate
    from equity.matching.debts_only import trimmed_lake

    lookup = args.out / crossstate.FOLDER
    if not args.without_lookup:
        try:
            crossstate.files(lookup, run_state(args.state), spec["owners"])
        except FileNotFoundError as e:
            print(f"{args.state}: {e}", file=sys.stderr)
            return 2

    with trimmed_lake(args.lake, debts_only(args.state), args.out / args.state.lower()) as lake:
        result = run(lake, args.out / args.state.lower(), [*spec["debtors"], *FEDERAL_DEBTS],
                     spec["owners"],
                     spec.get("mortgages"), spec.get("links"),
                     bool(spec.get("street_town")), bool(spec.get("parcel_on_lien")),
                     spec.get("courts"), spec.get("writs"),
                     [*(spec.get("registries") or []), *optional_registries(args.state)],
                     spec.get("debtor_doc_types"), bankruptcy_sources(args.state),
                     spec.get("deeds"),
                     [*(spec.get("deeds") or []), *(spec.get("record_owners") or []),
                      *(spec.get("mortgages") or [])],
                     state_fips(run_state(args.state)),
                     None if args.without_lookup else (lookup, run_state(args.state)))  # fmt: skip
    result["missing_sources"] = missing
    result["owner_lookup"] = None if args.without_lookup else crossstate.coverage(lookup)
    result["rules_digest"] = explain_changes.rules_digest(spec)
    summary = args.out / args.state.lower() / "summary.json"
    summary.write_text(json.dumps(result, indent=2, default=str))
    json.dump(result, sys.stdout, indent=2, default=str)
    print()
    flagged = result.get("outlier_sources")
    for o in flagged if isinstance(flagged, list) else []:
        print(f"WARNING: {o['source_id']} links {o['parcels_linked']} of {o['owner_parcels']}"
              f" owner parcels ({o['share']:.0%}); check that the list is debts only",
              file=sys.stderr)  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
