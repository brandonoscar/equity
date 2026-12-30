"""Infer which party to a recorded judgment owes it (the debtor) when the record does not say.

Most county recorder indexes list a recorded judgment's parties with no side: every party
carries role ``other`` (no debtor/creditor, no grantor/grantee). This module proposes a side
for such instruments **deterministically**, from the parties' own names only — never a model,
never a guess written into the data. The proposal lives in a report and in
``config/party_sides_proposed.yaml``; applying it to the stored data, or reloading, is the
owner's decision.

The rule, per recorded judgment instrument whose parties are unsided:

* Classify each party by name alone (``classify_party``): ``person`` (no organization marker),
  ``government`` (a county, city, state, agency, treasurer, the United States ...),
  ``financial`` (a bank, credit union, mortgage/finance/capital/lending company ...) or
  ``business`` (any other organization).
* A judgment runs in a creditor's favor against a debtor. So where an instrument has at least
  one ``person`` and at least one ``government`` or ``financial`` party, the person(s) are the
  proposed **debtor** and the government/financial party the proposed **creditor** — a strong
  signal. An instrument of exactly one ``person`` and one ``business`` is a weaker signal
  (same direction). Anything else — all persons, all organizations, several of each with no
  clean split — is left ``unclear``.
* Nothing is proposed below the per-instrument confidence; counts are reported per source and
  raw code so a whole code can be judged before any side is trusted.

The rule is checked against sources that *do* record a side (``debtor``/``creditor`` roles,
e.g. ``ny.dutchess.clerk_index``): :func:`validate_against_labeled` measures how often the
name-only rule agrees with the recorder's own label.

Reads the local lake only (``data/lake``); writes nothing to it.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, cast

import duckdb
import yaml

from equity.matching import orgs

if TYPE_CHECKING:
    from collections.abc import Sequence

LAKE = Path("data/lake")

# Recorded-judgment canonical doc types whose parties this module sides.
JUDGMENT_DOC_TYPES: frozenset[str] = frozenset(
    {"JUDGMENT_LIEN", "ABSTRACT_OF_JUDGMENT", "COURT_ORDER"}
)

# Name markers, tested against the cleaned (uppercased, de-punctuated) name as whole words.
_GOVERNMENT: frozenset[str] = frozenset(
    {
        "COUNTY", "CITY", "TOWN", "TOWNSHIP", "VILLAGE", "BOROUGH", "STATE", "COMMONWEALTH",
        "BOARD", "COMMISSION", "COMMISSIONER", "DEPARTMENT", "DEPT", "AUTHORITY", "BUREAU",
        "DISTRICT", "TREASURER", "COLLECTOR", "RECORDER", "SHERIFF", "MUNICIPAL",
        "MUNICIPALITY", "USA", "IRS", "UNITED STATES", "INTERNAL REVENUE", "REVENUE",
        "TAXATION", "GOVERNMENT", "UNEMPLOYMENT", "WORKFORCE", "CHILD SUPPORT", "UNIVERSITY",
        "COLLEGE", "SCHOOL",
    }
)  # fmt: skip
_FINANCIAL: frozenset[str] = frozenset(
    {
        "BANK", "BANKS", "BANCORP", "BANCORPORATION", "CREDIT UNION", "CREDIT", "UNION",
        "MORTGAGE", "FINANCIAL", "FINANCE", "CAPITAL", "LENDING", "LOAN", "LOANS", "SAVINGS",
        "FUNDING", "ACCEPTANCE", "FEDERAL", "FCU", "CU", "RECOVERY", "RECEIVABLES",
        "PORTFOLIO", "ASSET", "ASSETS", "FUND", "INVESTMENTS", "HOLDINGS",
    }
)  # fmt: skip

PERSON, FINANCIAL, GOVERNMENT, BUSINESS = "person", "financial", "government", "business"
DEBTOR, CREDITOR, UNCLEAR = "debtor", "creditor", "unclear"


def classify_party(raw_name: str, party_kind: str | None = None) -> str:
    """One of ``person``/``financial``/``government``/``business`` from the name alone.

    ``party_kind`` is the stored kind, if any; a stored ``org`` is trusted as an organization
    even when no keyword matches, but the name still decides which kind of organization.
    """
    cleaned = orgs.clean(raw_name)
    if not cleaned:
        return PERSON
    words = set(cleaned.split())
    is_org = (party_kind == "org") or orgs.classify(raw_name).party_kind == "org"
    gov = bool(words & _GOVERNMENT) or any(p in cleaned for p in _GOVERNMENT if " " in p)
    fin = bool(words & _FINANCIAL) or any(p in cleaned for p in _FINANCIAL if " " in p)
    if gov and not fin:
        return GOVERNMENT
    if fin and not gov:
        return FINANCIAL
    if gov and fin:  # e.g. "STATE ... BANK" — treat a financial name as financial
        return FINANCIAL
    return BUSINESS if is_org else PERSON


@dataclass(frozen=True)
class SideProposal:
    """The side proposed for one party of one instrument, with the evidence."""

    party_id: str
    side: str  # debtor | creditor | unclear
    party_class: str
    confidence: str  # strong | weak | none


def propose_instrument(parties: Sequence[tuple[str, str, str | None]]) -> list[SideProposal]:
    """Propose a side for each party of one unsided judgment instrument.

    ``parties`` is ``(party_id, raw_name, party_kind)`` for every party on the instrument.
    """
    classed = [(pid, classify_party(name, kind)) for pid, name, kind in parties]
    persons = [pid for pid, cls in classed if cls == PERSON]
    creditors = [pid for pid, cls in classed if cls in (FINANCIAL, GOVERNMENT)]
    businesses = [pid for pid, cls in classed if cls == BUSINESS]
    strong = bool(persons) and bool(creditors)
    weak = not strong and len(persons) == 1 and len(businesses) == 1 and not creditors
    out: list[SideProposal] = []
    for pid, cls in classed:
        if strong:
            if cls == PERSON:
                side = DEBTOR
            elif cls in (FINANCIAL, GOVERNMENT):
                side = CREDITOR
            else:
                side = UNCLEAR
            conf = "strong" if side != UNCLEAR else "none"
        elif weak:
            side = DEBTOR if cls == PERSON else CREDITOR
            conf = "weak"
        else:
            side, conf = UNCLEAR, "none"
        out.append(SideProposal(pid, side, cls, conf))
    return out


@dataclass
class CodeReport:
    """How the rule lands for one (source, raw code): party counts and proposal coverage."""

    source_id: str
    doc_type_raw: str
    instruments: int = 0
    parties: int = 0
    class_counts: Counter[str] = field(default_factory=Counter)
    instrument_outcome: Counter[str] = field(default_factory=Counter)  # strong|weak|unclear

    def as_dict(self) -> dict[str, object]:
        return {
            "source_id": self.source_id,
            "doc_type_raw": self.doc_type_raw,
            "instruments": self.instruments,
            "parties": self.parties,
            "party_class": dict(self.class_counts),
            "instrument_outcome": dict(self.instrument_outcome),
        }

    @property
    def proposed(self) -> int:
        """Instruments the rule sides (strong or weak), i.e. not left unclear."""
        return self.instrument_outcome.get("strong", 0) + self.instrument_outcome.get("weak", 0)


# -- reading the local lake -------------------------------------------------------------------

_PARTS = "/**/*.parquet"


def _has_tables(lake: Path, source_id: str, *tables: str) -> bool:
    return all((lake / source_id / t).is_dir() for t in tables)


def discover_sources(lake: Path = LAKE) -> list[str]:
    """Local sources that carry instruments, their parties, and the party names."""
    return sorted(
        p.name
        for p in lake.iterdir()
        if p.is_dir() and _has_tables(lake, p.name, "instrument", "instrument_party", "party")
    )


def _judgment_parties(
    con: duckdb.DuckDBPyConnection, lake: Path, source_id: str, doc_types: frozenset[str]
) -> dict[str, tuple[str, list[tuple[str, str, str | None]]]]:
    """``instrument_uid -> (doc_type_raw, [(party_id, raw_name, party_kind), ...])`` for this
    source's judgment instruments whose parties are unsided (role ``other``)."""
    base = str(lake / source_id)
    placeholders = ", ".join("?" for _ in doc_types)
    rows = con.execute(
        f"""
        SELECT i.instrument_uid, COALESCE(i.doc_type_raw, i.doc_type) AS code,
               ip.party_id, p.raw_name, p.party_kind
        FROM read_parquet('{base}/instrument{_PARTS}') i
        JOIN read_parquet('{base}/instrument_party{_PARTS}') ip USING (instrument_uid)
        JOIN read_parquet('{base}/party{_PARTS}') p USING (party_id)
        WHERE i.doc_type IN ({placeholders})
          AND i.superseded_at IS NULL AND ip.superseded_at IS NULL AND p.superseded_at IS NULL
        """,  # noqa: S608 - placeholders are bound; base is a trusted local path
        list(doc_types),
    ).fetchall()
    out: dict[str, tuple[str, list[tuple[str, str, str | None]]]] = {}
    for uid, code, party_id, raw_name, party_kind in rows:
        entry = out.setdefault(uid, (code or "", []))
        entry[1].append((party_id, raw_name or "", party_kind))
    return out


def report_source(
    con: duckdb.DuckDBPyConnection,
    lake: Path,
    source_id: str,
    doc_types: frozenset[str] = JUDGMENT_DOC_TYPES,
) -> list[CodeReport]:
    """One :class:`CodeReport` per raw judgment code in this source."""
    by_code: dict[str, CodeReport] = {}
    for _uid, (code, parties) in _judgment_parties(con, lake, source_id, doc_types).items():
        rep = by_code.setdefault(code, CodeReport(source_id, code))
        rep.instruments += 1
        rep.parties += len(parties)
        proposals = propose_instrument(parties)
        for pr in proposals:
            rep.class_counts[pr.party_class] += 1
        confs = {pr.confidence for pr in proposals}
        outcome = "strong" if "strong" in confs else "weak" if "weak" in confs else "unclear"
        rep.instrument_outcome[outcome] += 1
    return sorted(by_code.values(), key=lambda r: (-r.instruments, r.doc_type_raw))


def validate_against_labeled(
    con: duckdb.DuckDBPyConnection, lake: Path, source_id: str
) -> dict[str, object] | None:
    """For a source that records ``debtor``/``creditor`` roles, how often the name-only rule
    agrees with the recorder's own label. Returns ``None`` if the source labels no sides."""
    base = str(lake / source_id)
    placeholders = ", ".join("?" for _ in JUDGMENT_DOC_TYPES)
    rows = con.execute(
        f"""
        SELECT ip.role, p.raw_name, p.party_kind
        FROM read_parquet('{base}/instrument{_PARTS}') i
        JOIN read_parquet('{base}/instrument_party{_PARTS}') ip USING (instrument_uid)
        JOIN read_parquet('{base}/party{_PARTS}') p USING (party_id)
        WHERE i.doc_type IN ({placeholders}) AND ip.role IN ('debtor', 'creditor')
          AND i.superseded_at IS NULL AND ip.superseded_at IS NULL AND p.superseded_at IS NULL
        """,  # noqa: S608 - placeholders bound; base is a trusted local path
        list(JUDGMENT_DOC_TYPES),
    ).fetchall()
    if not rows:
        return None
    agree = seen = 0
    confusion: Counter[str] = Counter()
    for role, raw_name, party_kind in rows:
        cls = classify_party(raw_name or "", party_kind)
        predicted = DEBTOR if cls == PERSON else CREDITOR  # person->debtor, org->creditor
        seen += 1
        agree += predicted == role
        confusion[f"{role}->{cls}"] += 1
    return {
        "source_id": source_id,
        "labeled_parties": seen,
        "name_rule_agreement": round(agree / seen, 4) if seen else None,
        "confusion": dict(confusion),
    }


# -- running over the lake --------------------------------------------------------------------


def run(lake: Path = LAKE, doc_types: frozenset[str] = JUDGMENT_DOC_TYPES) -> dict[str, object]:
    """Report every local source's judgment codes and validate on label-bearing sources."""
    con = duckdb.connect()
    reports: list[CodeReport] = []
    validations: list[dict[str, object]] = []
    for source_id in discover_sources(lake):
        source_reports = report_source(con, lake, source_id, doc_types)
        reports.extend(r for r in source_reports if r.instruments)
        v = validate_against_labeled(con, lake, source_id)
        if v is not None:
            validations.append(v)
    return {
        "doc_types": sorted(doc_types),
        "codes": [r.as_dict() for r in reports],
        "validation": validations,
    }


def proposed_config(result: dict[str, object]) -> dict[str, object]:
    """The shape written to config/party_sides_proposed.yaml: per source and code, the rule's
    proposed debtor side and its coverage, with a header saying it is a proposal, not data."""
    codes = result.get("codes", [])
    assert isinstance(codes, list)
    by_source: dict[str, dict[str, object]] = defaultdict(dict)
    for code in codes:
        assert isinstance(code, dict)
        sid, raw = str(code["source_id"]), str(code["doc_type_raw"])
        insts = cast("int", code["instruments"])
        outcome = code["instrument_outcome"]
        assert isinstance(outcome, dict)
        sided = int(outcome.get("strong", 0)) + int(outcome.get("weak", 0))
        by_source[sid][raw] = {
            "instruments": insts,
            "sided": sided,
            "coverage": round(sided / insts, 3) if insts else 0.0,
            "rule": "person=debtor, financial/government=creditor",
            "party_class": code["party_class"],
        }
    return {
        "_note": (
            "PROPOSED judgment sides, inferred deterministically from party names "
            "(src/equity/quality/party_sides.py). Not applied to stored data; applying or "
            "reloading needs the owner's review. 'unclear' instruments get no side."
        ),
        "sources": dict(sorted(by_source.items())),
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Propose judgment debtor/creditor sides by name.")
    ap.add_argument("--lake", type=Path, default=LAKE)
    ap.add_argument("--report", type=Path, help="write the full JSON report here")
    ap.add_argument("--config", type=Path, help="write config/party_sides_proposed.yaml here")
    args = ap.parse_args(argv)
    result = run(args.lake)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2, sort_keys=True))
    if args.config:
        args.config.write_text(yaml.safe_dump(proposed_config(result), sort_keys=False))
    codes = result["codes"]
    assert isinstance(codes, list)
    print(f"{len(codes)} judgment codes across the local lake")
    val = result["validation"]
    assert isinstance(val, list)
    for v in val:
        assert isinstance(v, dict)
        print(
            f"  validate {v['source_id']}: name-rule agreement {v['name_rule_agreement']} "
            f"on {v['labeled_parties']} labeled parties"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
