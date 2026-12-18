"""Draft Compiled Technologies IDX county configs from each county's own lists (an operator
tool).

    uv run python -m equity.adapters.compiled_idx_scaffold --county 54011 Cabell \\
        http://www.recordscabellcountyclerk.org/ [--county ...] [--samples DIR] [--write]

Nothing here runs in a build. For each county it reads robots.txt, opens the search page
(CompiledIdx.open_session: it stops on a login form, a CAPTCHA or a bot challenge, never
attempted), reads the document type list (grdTypes) and runs one Date Range search over
SAMPLE_SPAN, requests spaced MIN_INTERVAL_S apart. From the sample it keeps only counts: per
type and index side, how many names read as organizations (equity.matching.orgs.classify) and
how many do not. Names are never printed or saved. --samples DIR keeps each county's type
list and counts as DIR/<fips>.json and reads them from there next time.

Each type name is mapped, first match wins, after FEE_SUFFIX ("NO FEE", "NC", "BACK INDEXED
DOCUMENT"...) is stripped:
 1. excluded: CompiledIdx's ALWAYS_EXCLUDED names (vital, family, child-support, criminal,
    medical and military records) and the Tyler/Nebraska vital words, except a deed or trust
    deed (DEATH DEED, a deed signed by a guardian);
 2. tyler_scaffold.V0057_RULES and NOTICE_RULES (transfer on death deeds, homestead,
    covenants, notices of default or sale);
 3. RULES: West Virginia and Ohio clerk names (TRUST DEED, JUDGEMENT, STATE TAX LIEN, ...);
 4. nebraska_deeds_scaffold.RULES (mortgage, trust deed, release, lis pendens, construction
    lien, judgment and deed names) without their creditor sides;
 5. tyler_scaffold.map_type for the state: the reviewed Tyler names, else OTHER.
Judgments stay COURT_ORDER (an abstract of judgment ABSTRACT_OF_JUDGMENT) with other/other
roles: which clerk entries are judgment liens in Ohio and West Virginia is the owner's call,
and no judgment_filings.yaml entry is made.

Party direction. West Virginia clerks index deeds of trust, liens, judgments and releases
under CREDITOR and DEBTOR, which name their roles (CompiledIdx.role_of). For the GRANTOR and
GRANTEE sides a code whose roles name a lender or creditor keeps them only when the sample,
pooled over every county surveyed by the type's mapped name, agrees: at least MIN_ROWS rows,
the lender or creditor side at least 60% organizations and the other side at most 40%.
Too few rows keeps the mapped roles ("unsampled"); a sample that does not agree makes them
other/other ("_neutral").
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.robotparser
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import yaml

from equity.adapters import nebraska_deeds_scaffold, tyler_scaffold
from equity.adapters.compiled_idx import (
    ALWAYS_EXCLUDED,
    GRID_PAGE,
    PLATFORM,
    CompiledIdx,
    IdxConfig,
    SearchRefused,
    grid_column,
)
from equity.adapters.http import USER_AGENT, AccessDenied
from equity.adapters.recorder_platform import ChallengeError
from equity.adapters.tyler_scaffold import Lexicon, Spec, load_lexicon, q, slug
from equity.adapters.tyler_selfservice import RECORDERS_DIR, norm_desc

MIN_INTERVAL_S = 2.5
FIRST_DAY = date(2016, 12, 11)  # owner decision 2026-12-11: load 10 years
INDEX_LAG_DAYS = 14
SPAN_DAYS = 7
SKIP_NAMES = ("PUBLIC", "THE PUBLIC", "UNKNOWN")
SAMPLE_SPAN = (date(2026, 11, 2), date(2026, 11, 13))
# A county whose export is PDF only (results: grid) is sampled one day at a time.
SAMPLE_DAYS = (date(2026, 11, 2), date(2026, 11, 4), date(2026, 11, 5))
MIN_ROWS = 5
TYPES_GRID = "CallFormPanel_contentSplitter_tabSelection_grdTypes"
SIDES_GRID = "CallFormPanel_contentSplitter_tabSelection_grdSubIndex"
STATES = {"39": "OH", "54": "WV"}

# Fee and back-indexing words clerks add to a type name; they do not change what it is.
FEE_SUFFIX = re.compile(
    r"(\s+(-\s*)?(NO FEE|NO FE|WITH FEE|NO CHARGE|NOFEE|N/F|NF|NC|FEE"
    r"|BACK INDEXED DOCUMENT|BACK INDEXED|RECORDATION ONLY|ONLY))+$"
)
VITAL = re.compile(
    tyler_scaffold.EXCLUDE.pattern + "|" + nebraska_deeds_scaffold.VITAL.pattern
    + r"|DEATH (OUT OF COUNTY|RECORD)|\bMINISTER|\bCONFIDENTIAL|\bSEALED|^NAME CHANGE$"
)  # fmt: skip
_A_DEED = re.compile(r"^(?:(?!DEATH CERT|DEATH RECORD).)*\b(DEED|D OF T|DOT)\b")

_JUDG = r"(JUDG(E)?(M(E(N(T)?)?)?|MT|MNT|MENT)?S?|JUDGMNT|JUDGE)"
_REL = r"(RELEASE|RELEASES|REL|RLS)"
RULES: tuple[tuple[re.Pattern[str], Spec], ...] = tuple(
    (re.compile(p), s)
    for p, s in (
        # Deeds of trust (West Virginia's security instrument) and their changes.
        (r"^(TRUST DEEDS?|DEEDS? OF TRUST|DT|D/T|D OF T|CREDIT LINE (D/T|DEED OF TRUST)"
         r"|MEMORANDUM (OF|DEED OF) TRUST)"
         r"( W(/|ITH)? ?PLAT)?$",
         Spec("DEED_OF_TRUST", "borrower", "lender")),
        (r"^(MODIFICATION|AMENDMENT)( OF)? (TRUST DEED|DEED OF TRUST)$|^LOAN MODIFICATION"
         r"( AGREE(MENT)?)?$",
         Spec("MODIFICATION", "borrower", "lender")),
        (r"^(SUBSTITUT(E|ION)|SUCCESSOR|APPOINTMENT|APPT|CHANGE)( OF)? (SUBSTITUTE )?TRUSTEES?$",
         Spec("SUBSTITUTE_TRUSTEE")),
        (r"^(TRUSTEE'?S?|TRUST) (REPORT OF SALE|RS)$|^REPORT OF SALE$",
         Spec("TRUSTEE_REPORT")),
        (r"^(PARTIAL|PART) " + _REL + r"( OF)?( (TRUST DEED|DEED OF TRUST|MORTGAGE))?$",
         Spec("PARTIAL_RELEASE")),
        # Tax liens: the creditor is the government on the CREDITOR side.
        (r"^(STATE|WV|W ?VA|OHIO) (TAX )?LIENS?$|^STATE TAX$", Spec("TAX_LIEN_STATE")),
        (r"^(" + _REL + r"( OF)? (STATE|WV) TAX( LIENS?)?|(STATE|WV) TAX( LIEN)? " + _REL
         + r"|(PARTIAL )?STATE TAX (PARTIAL )?RELEASE)$",
         Spec("RELEASE")),
        (r"^(FEDERAL|FED|IRS) (TAX )?LIENS?$", Spec("TAX_LIEN_FEDERAL")),
        (r"^((FEDERAL|FED|IRS) (TAX )?(LIEN )?" + _REL + r"|" + _REL
         + r" (OF )?(FEDERAL|FED|IRS) (TAX )?LIENS?)$",
         Spec("RELEASE")),
        # Judgments, executions and their releases: roles from the CREDITOR / DEBTOR sides.
        (r"^ABSTRACT (OF )?" + _JUDG + r"$", Spec("ABSTRACT_OF_JUDGMENT")),
        (r"^((STATE|IRS|FEDERAL) )?" + _JUDG + r"( ORDER| LIEN| ENTRY|/LN|,? ABSTRACTS?)?$",
         Spec("COURT_ORDER")),
        (r"^(" + _REL + r"|SATISFACTION)( OF)? " + _JUDG + r"( LIEN)?$|^" + _JUDG + " "
         + _REL + r"$",
         Spec("RELEASE")),
        (r"^(ABSTRACT (OF )?)?(WRIT OF )?EXEC(UTION)?S?( LIEN)?$", Spec("EXECUTION")),
        (r"^(MECHANIC'?S?|MECHANICS'|MATERIALM[AE]N'?S?|CONSTRUCTION) LIENS?$",
         Spec("MECHANICS_LIEN")),
        (r"^STATUTORY LIENS?$", Spec("STATUTORY_LIEN")),
        # Mortgages (Ohio) by their abbreviations.
        (r"^(REL|RELEASE)( OF)? (MTG|MTGE|MORTGAGE|MORTAGE)S?$",
         Spec("RELEASE", "lender", "borrower")),
        (r"^(ASSGN|ASSIGN|ASSIGNMENT)( OF)? (MTG|MTGE|MORTGAGE|MORTAGE)S?$",
         Spec("ASSIGNMENT", "assignor", "assignee")),
        (r"^(SUB|SUBORD|SUBORDINATION)( OF)? (MTG|MTGE|MORTGAGE|MORTAGE)S?$",
         Spec("SUBORDINATION")),
        # Any other release of a lien: the CREDITOR / DEBTOR sides name the roles.
        (r"^(RELEASE|REL)( OF)?( (STATE |STATUTORY |TAX )*LIENS?( STATE TAX)?)?$"
         r"|^STATUTORY RELEASE$|^DEED BOOK RELEASE$",
         Spec("RELEASE")),
        (r"^LIS PEND(ENS)?$", Spec("LIS_PENDENS")),
        (r"^(FINANCING STATEMENT|FIN\.? STATEMENT.*|FIXTURE FILINGS?|UCC.*FIXTURE.*)$",
         Spec("FIXTURE_FILING")),
        (r"^(POWER OF ATTORNEY|POA|CORPORATE POWER OF ATTY|POWER OF ATTY|P OF ATTY)$",
         Spec("POWER_OF_ATTORNEY", "grantor", "grantee")),
        (r"^(DEEDS?|DEED WITH (CONSIDERATION|PLAT)|CORRECTIVE DEED|QUIT ?CLAIM DEED"
         r"|SHERIFF'?S? DEED|AUDITOR'?S? DEED|SURVIVORSHIP DEED|(WARRANTY|WRNTY|WTY) DEED)$",
         Spec("DEED", "grantor", "grantee")),
        # Read as a transfer-on-death deed (Cabell, Wayne index "DEATH DEED"; an owner TODO).
        (r"^DEATH DEED$", Spec("TRANSFER_ON_DEATH_DEED", "grantor", "grantee")),
        (r"^TAX DEED$|^(DEPUTY )?COMMISSIONER'?S? DEED$|^DELINQUENT LAND DEED$",
         Spec("DEED", "grantor", "grantee")),
        (r"^(OIL (AND|&) GAS )?LEASE( AGREEMENT)?$|^MEMORANDUM OF LEASE$",
         Spec("LEASE", "grantor", "grantee")),
        (r"^EASEMENT( AGREEMENT| WITH PLAT)?S?$|^RIGHT OF WAY$", Spec("EASEMENT")),
    )
)  # fmt: skip


@dataclass(frozen=True)
class Mapped:
    name: str
    spec: Spec | None  # None: excluded
    how: str  # excluded, idx_rule, rule, ne_rule, lexicon, lexicon_conflict, default (+ ...)


def base_name(name: str) -> str:
    return FEE_SUFFIX.sub("", norm_desc(name)).strip(" -")


def map_type(name: str, state: str, lex: Lexicon) -> Mapped:
    key = base_name(name)
    full = norm_desc(name)
    if ALWAYS_EXCLUDED.search(full) or (VITAL.search(key) and not _A_DEED.search(key)):
        return Mapped(name, None, "excluded")
    for rx, rule in tyler_scaffold.V0057_RULES + tyler_scaffold.NOTICE_RULES:
        if rx.search(key):
            return Mapped(name, rule, "rule")
    for rx, rule in RULES:
        if rx.search(key):
            return Mapped(name, rule, "idx_rule")
    for rx, rule in nebraska_deeds_scaffold.RULES:
        if rx.search(key):
            # Without the Nebraska creditor side; a lien keeps neutral roles.
            neutral = "creditor" in (rule.grantors, rule.grantees) or rule.creditor_side
            spec = Spec(rule.doc_type) if neutral else Spec(rule.doc_type, rule.grantors,
                                                            rule.grantees)  # fmt: skip
            return Mapped(name, spec, "ne_rule")
    t = tyler_scaffold.map_type(name, key, state, lex)
    if t.spec is None:  # a deed or easement the Tyler words would drop
        return Mapped(name, Spec("OTHER"), "default")
    s = t.spec
    if s.creditor_side is not None or "creditor" in (s.grantors, s.grantees):
        return Mapped(name, Spec(s.doc_type), t.how.removesuffix("_neutral") + "_neutral")
    return Mapped(name, Spec(s.doc_type, s.grantors, s.grantees), t.how)


# --- party direction ---------------------------------------------------------------------

INSTITUTIONS = ("lender", "creditor")


def side_counts(rows: Iterable[Mapping[str, str]]) -> dict[str, Counter[str]]:
    """{type: Counter({"GRANTOR:org": n, "GRANTOR:person": n, ...})}; names are not kept."""
    from equity.matching.orgs import classify

    out: dict[str, Counter[str]] = defaultdict(Counter)
    for r in rows:
        for side, name in ((r["sub"], r["name"]), (r["sub2"], r["other"])):
            if side.strip() and name.strip():
                kind = "org" if classify(name).party_kind == "org" else "person"
                out[r["type"].strip()][f"{side.strip().upper()}:{kind}"] += 1
    return dict(out)


def pooled(samples: Iterable[Mapping[str, Mapping[str, int]]], state: str, lex: Lexicon
           ) -> dict[tuple[str, str, str], Counter[str]]:  # fmt: skip
    """Counts of every county's sample by the mapped (doc_type, grantors, grantees)."""
    out: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    for counts in samples:
        for name, c in counts.items():
            m = map_type(name, state, lex)
            if m.spec is not None:
                out[(m.spec.doc_type, m.spec.grantors, m.spec.grantees)].update(c)
    return dict(out)


def _share(c: Mapping[str, int], side: str) -> tuple[float, int]:
    org, person = c.get(f"{side}:org", 0), c.get(f"{side}:person", 0)
    return (org / (org + person) if org + person else 0.0), org + person


def directed(m: Mapped, pool: Mapping[tuple[str, str, str], Mapping[str, int]]) -> Mapped:
    """The mapped roles checked on the pooled GRANTOR / GRANTEE sample (module docstring)."""
    s = m.spec
    if s is None or not ({s.grantors, s.grantees} & set(INSTITUTIONS)):
        return m
    c = pool.get((s.doc_type, s.grantors, s.grantees), {})
    first, n1 = _share(c, "GRANTOR")
    second, n2 = _share(c, "GRANTEE")
    if min(n1, n2) < MIN_ROWS:
        return Mapped(m.name, s, m.how + "_unsampled")
    inst, other = (first, second) if s.grantors in INSTITUTIONS else (second, first)
    if inst >= 0.6 and other <= 0.4:
        return Mapped(m.name, s, m.how + "_checked")
    return Mapped(m.name, Spec(s.doc_type), m.how + "_neutral")


# --- rendering ---------------------------------------------------------------------------


def source_id(state: str, county: str) -> str:
    return f"{state.lower()}.{slug(county)}.recorder_index"


@dataclass(frozen=True)
class Survey:
    fips: str
    county: str
    base_url: str
    robots_status: int
    checked_on: date
    types: tuple[str, ...]
    sides: tuple[str, ...]
    total: int
    counts: Mapping[str, Mapping[str, int]]
    results: str = "export"
    busiest_day: int = 0  # grid: the most items one sampled day returned

    def to_json(self) -> str:
        return json.dumps({**self.__dict__, "checked_on": self.checked_on.isoformat()},
                          indent=1, sort_keys=True)  # fmt: skip

    @classmethod
    def from_json(cls, text: str) -> Survey:
        d = json.loads(text)
        return cls(d["fips"], d["county"], d["base_url"], int(d["robots_status"]),
                   date.fromisoformat(d["checked_on"]), tuple(d["types"]), tuple(d["sides"]),
                   int(d["total"]), d["counts"], d.get("results", "export"),
                   int(d.get("busiest_day", 0)))  # fmt: skip


def mapped_types(sv: Survey, lex: Lexicon, pool: Mapping[tuple[str, str, str], Mapping[str, int]]
                 ) -> list[Mapped]:  # fmt: skip
    """The county's type list and any type its sample returned that the list lacks."""
    state = STATES[sv.fips[:2]]
    names = list(dict.fromkeys([*sv.types, *sorted(sv.counts)]))
    return sorted((directed(map_type(n, state, lex), pool) for n in names if n.strip()),
                  key=lambda m: m.name)  # fmt: skip


def render(sv: Survey, mapped: Sequence[Mapped]) -> str:
    state = STATES[sv.fips[:2]]
    sid = source_id(state, sv.county)
    url = sv.base_url + "Default.aspx"
    office = "Recorder" if state == "OH" else "Clerk"
    counts = Counter(m.how for m in mapped)
    robots = ("robots.txt is not found (HTTP 404, an HTML page: RFC 9309, no restrictions)"
              if sv.robots_status >= 400 else
              f"robots.txt (HTTP {sv.robots_status}) allows the search page")  # fmt: skip
    summary = (
        f"The {sv.county} County {office}'s IDX Search (Compiled Technologies) shows no terms"
        " of use, disclaimer or automated-access clause on its search page (checked "
        f"{sv.checked_on.isoformat()}); compiled-technologies.com has no terms page and its"
        " robots.txt allows all. The index search is free and opens without a login; no"
        f" CAPTCHA or bot challenge was served. {robots}. The page posts a browser"
        " fingerprint to Default.aspx/setsession: under the owner's 2026-12-17 ruling the"
        " adapter sends one fixed value, the SHA-256 of the project's declared user agent."
        " Requests are spaced min_interval_s apart."
    )
    judgments = sorted(m.name for m in mapped if m.spec is not None and m.spec.doc_type in (
        "COURT_ORDER", "ABSTRACT_OF_JUDGMENT", "EXECUTION") and re.search(
        r"JUDG|EXECUTION", m.name.upper()))  # fmt: skip
    lines = [
        f"# {sv.county} County, {state}: the county {office.lower()}'s index on Compiled",
        f"# Technologies IDX Search ({url}).",
        "# Read by the generic adapter",
        "# src/equity/adapters/compiled_idx.py (platform: compiled_idx).",
        "#",
        f"# Drafted by equity.adapters.compiled_idx_scaffold on {sv.checked_on.isoformat()} from",
        f"# the county's own type list ({len(sv.types)} types) and a sample search of",
        (
            f"# {SAMPLE_SPAN[0].isoformat()}..{SAMPLE_SPAN[1].isoformat()} ({sv.total} rows),"
            if sv.results == "export"
            else f"# {', '.join(d.isoformat() for d in SAMPLE_DAYS)} ({sv.total} rows, at most"
            f" {sv.busiest_day} a day),"
        )
        + " index sides:",
        f"# {', '.join(sv.sides) or 'none listed'}.",
        "# How each type was mapped:",
        "#   " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())),
        "# (idx_rule = an Ohio / West Virginia clerk name; ne_rule = a Nebraska name pattern;",
        "# lexicon = same name in a reviewed Tyler config; rule = a Tyler pattern; default =",
        "# OTHER; _checked / _neutral / _unsampled = GRANTOR-GRANTEE direction checked on the",
        "# pooled sample, contradicted there (other/other), or too few rows to check).",
        "#",
        "# TODO(Brandon): confirm every mapping. In particular:",
        "#  - CREDITOR and DEBTOR sides name their own roles (lender and borrower on a deed of",
        "#    trust or mortgage code); GRANTOR / GRANTEE roles as above;",
        f"#  - {state}: which clerk entries are judgment liens is the owner's call; judgments load",
        "#    as COURT_ORDER (an abstract as ABSTRACT_OF_JUDGMENT) and no judgment_filings.yaml",
        "#    entry is made. Judgment types on this county's list: "
        + ("; ".join(judgments) if judgments else "none"),
        "#  - exclude_codes: vital, family, child-support, criminal, medical and military",
        "#    records are dropped before anything is stored (the adapter also drops any row on",
        "#    a GROOM, BRIDE, DECEASED or INFANT side).",
        f"platform: {PLATFORM}",
        f"source_id: {sid}",
        f"name: {sv.county} County {state} {office} index (Compiled Technologies IDX Search)",
        f"county_name: {sv.county}",
        f"county_fips: {q(sv.fips)}",
        f"base_url: {sv.base_url}",
        f"first_day: {FIRST_DAY.isoformat()}  # Owner decision 2026-12-11: load 10 years",
        "# A window is loaded once its last day is this many days old (names are indexed after",
        "# recording; a built window is not re-read).",
        f"index_lag_days: {INDEX_LAG_DAYS}",
        *(
            []
            if sv.results == "export"
            else [
                "# This build exports only PDF: each window is read from the search's results",
                f"# grid, {GRID_PAGE} rows a page, one callback a page.",
                "results: grid",
            ]
        ),
        f"span_days: {SPAN_DAYS}",
        f"min_interval_s: {MIN_INTERVAL_S}",
        f"skip_names: [{', '.join(q(s) for s in SKIP_NAMES)}]",
        "terms:",
        f"  url: {url}",
        f"  summary: {q(summary)}",
        f"  checked_on: {sv.checked_on.isoformat()}",
        f"  robots_checked_on: {sv.checked_on.isoformat()}",
        "  cost_model: free",
        '  owner_decision: "2026-12-17: owner allowed Compiled Technologies IDX although each'
        " page fingerprints the browser and posts a hash to Default.aspx/setsession, sending"
        " one fixed value derived from the declared user agent (never a real fingerprint,"
        ' never rotated); every office gate (terms, robots.txt, logins, CAPTCHAs) still applies"',
        "codes:",
    ]
    for m in mapped:
        if m.spec is not None:
            s = m.spec
            lines.append(f"  {q(m.name)}: {{name: {q(m.name)}, doc_type: {s.doc_type},"
                         f" grantors: {s.grantors}, grantees: {s.grantees}}}")  # fmt: skip
    excluded = [m for m in mapped if m.spec is None]
    if excluded:
        lines.append("exclude_codes:")
        lines += [f"  {q(m.name)}: {q(m.name)}" for m in excluded]
    return "\n".join(lines) + "\n"


# --- the site ----------------------------------------------------------------------------


class Refused(RuntimeError):
    """robots.txt bars the search or names Claude crawlers."""


def check_robots(status: int, text: str, base_url: str) -> None:
    if status != 200 or "<html" in text[:500].lower():
        return  # not found (some hosts answer 200 with their HTML error page)
    if re.search(r"claude|anthropic", text, re.I):
        raise Refused(f"{base_url}robots.txt names Claude crawlers")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(text.splitlines())
    if not rp.can_fetch(USER_AGENT, base_url + "Default.aspx"):
        raise Refused(f"{base_url}robots.txt disallows the search")


def survey(
    fips: str, county: str, base_url: str, results: str = "export"
) -> Survey:  # pragma: no cover - network
    state = STATES[fips[:2]]
    cfg = IdxConfig(source_id(state, county), county, county, fips, base_url, None,
                    INDEX_LAG_DAYS, SPAN_DAYS, MIN_INTERVAL_S,
                    frozenset(), {}, {}, {}, results)  # fmt: skip
    cls = type("Scaffold", (CompiledIdx,), {"source_id": cfg.source_id, "config": cfg})
    adapter: CompiledIdx = cls()
    host = re.match(r"https?://[^/]+/", base_url)
    assert host is not None
    try:
        robots = adapter.client.get(host.group(0) + "robots.txt")
    except AccessDenied as err:
        raise Refused(str(err)) from err
    check_robots(robots.status, robots.content.decode("utf-8", errors="replace"), base_url)
    page = adapter.open_session()
    busiest = 0
    if results == "export":
        try:
            total, rows = adapter.search(*SAMPLE_SPAN)
        except SearchRefused as err:
            if "not a spreadsheet" not in str(err):
                raise
            return survey(fips, county, base_url, "grid")
    else:
        total, rows = 0, []
        for day in SAMPLE_DAYS:
            n, got = adapter.search(day, day)
            total, busiest = total + n, max(busiest, n)
            rows += got
    return Survey(fips, county, base_url, robots.status, datetime.now(UTC).date(),
                  tuple(grid_column(page, TYPES_GRID)), tuple(grid_column(page, SIDES_GRID)),
                  total, {k: dict(v) for k, v in side_counts(rows).items()}, results,
                  busiest)  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - network
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--county", nargs=3, action="append", metavar=("FIPS", "NAME", "BASE_URL"),
                    required=True)  # fmt: skip
    ap.add_argument("--samples", type=Path, help="keep and reuse surveys in this directory")
    ap.add_argument("--write", action="store_true", help="write config/recorders/<sid>.yaml")
    args = ap.parse_args(argv)
    surveys = []
    for fips, county, base in args.county:
        saved = None if args.samples is None else args.samples / f"{fips}.json"
        if saved is not None and saved.exists():
            surveys.append(Survey.from_json(saved.read_text()))
            continue
        try:
            sv = survey(fips, county, base)
        except (Refused, ChallengeError, SearchRefused, RuntimeError, OSError) as err:
            print(f"{county}: refused: {err}", file=sys.stderr)
            continue
        if saved is not None:
            saved.parent.mkdir(parents=True, exist_ok=True)
            saved.write_text(sv.to_json())
        surveys.append(sv)
    lex = load_lexicon()
    for state in sorted({STATES[s.fips[:2]] for s in surveys}):
        mine = [s for s in surveys if STATES[s.fips[:2]] == state]
        pool = pooled((s.counts for s in surveys), state, lex)
        for sv in mine:
            text = render(sv, mapped_types(sv, lex, pool))
            yaml.safe_load(text)  # the draft must parse
            path = RECORDERS_DIR / f"{source_id(state, sv.county)}.yaml"
            if not args.write:
                print(text)
            elif path.exists():
                print(f"kept: {path} exists", file=sys.stderr)
            else:
                path.write_text(text, encoding="utf-8")
                print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
