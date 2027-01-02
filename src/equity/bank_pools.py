"""Bank pools: every open judgment one bank holds, under its old names too, across every loaded
court. For offering a bank a priced pool of its old judgments in one cash offer.

    uv run python -m equity.bank_pools fetch --out data/derived/bank_pools/lake [--budget-gb 2]
    uv run python -m equity.bank_pools pools --lake data/derived/bank_pools/lake [--min-open 20]
        [--exclude held.csv]

It contacts no one. The output names debtors: it goes under data/derived/ (git-ignored).

The largest banks stay hidden from single leads (Brandon, 2026-12-15: they sell in pools, see
`equity.big_creditors`); this is the separate list of those pools. Nothing here changes that
screen.

How it reads, so that nothing is overstated:

- **Which bank.** A creditor is one of the largest banks when `equity.big_creditors` matches
  its printed name: the FDIC's current name, up to ten former names, its holding company and
  every bank that merged into it. A judgment Wachovia won is in Wells Fargo's pool. A name a
  smaller bank also uses is kept, with `check` saying so. Other banks (by the word rules of
  `equity.creditor_contacts.creditor_kind`) are grouped by their printed name only: their
  old names are not known here, so one of them under two names is two lines.
- **Who holds it.** Where the court records who holds the judgment (`claim_holder`), that
  holder, read exactly as `equity.creditor_contacts` reads it. Where it records only the
  case's parties, the plaintiff: an assignment the court was not told of does not show, and
  `holder` says "plaintiff as filed".
- **A judgment is counted once**, by `equity.creditor_contacts`'s rules (rows of one case that
  share a debtor or an amount; the same exact amount on two dockets).
- **open_on_record**: the record shows no ending (satisfied, vacated). **cant_tell**: the
  court prints no endings at all, so it may be paid. **unclear** and **ended** as
  `equity.creditor_contacts` reads them. Unknown is never "open".
- **left**: the amount less any part payment printed; no interest, no costs. No price: the
  buyer prices the pool.
- **Held already**: `--exclude` takes a private CSV (state, county, docket) of judgments the
  buyer already holds; they are left out and counted (`held_already`).

Recorder indexes (West Virginia's county clerks list judgments as recorded documents): each
judgment of a kind that is money, a judgment lien, or not printed, its creditor as recorded.
Most print no amount and link no release to its judgment, so there every one is `cant_tell`; a
later release between the same parties is counted (`cant_tell_release_seen`), never read as
paid. Where a county's releases print the book/page of the lien they release (on December 2026
data Wood, Jefferson, Lewis and Mineral WV: "G/L 1950/709"), a judgment is `ended` when a
release pointing at it names one of its parties, `unclear` when one points at it but names
none of them, and `open_on_record` when none points at it. Held judgments match there by
book/page.

Money judgments only: a court's `money` judgments where it records holders (as
`equity.creditor_contacts`), and where it records only parties, those typed money, default,
consent or deficiency, or any with an amount.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import duckdb

from equity.big_creditors import BigCreditors
from equity.big_creditors import load as load_big
from equity.creditor_contacts import (
    _CITES,
    _LIEN_CLAIM,
    _NO_DEBT,
    _NO_DEBT_DOCKET,
    COUNTIES,
    County,
    Read,
    _claims,
    _dockets,
    _flat,
    _group,
    _in_case,
    _Judgment,
    _Row,
    _same_debt,
    _spelled_out,
    _without_writs,
    creditor_kind,
    creditor_name,
    reader,
)
from equity.matching.orgs import clean

OUT = Path("data/derived/bank_pools")
LAKE = OUT / "lake"
MIN_OPEN = 20
# The tables read, and their columns: current rows only (superseded_at IS NULL).
NEED = {
    "judgment": ("judgment_uid", "case_uid", "entered_on", "principal", "judgment_type",
                 "retrieved_at"),
    "judgment_event": ("judgment_uid", "event", "event_date", "amount"),
    "party": ("party_id", "raw_name", "party_kind"),
    "court_case": ("case_uid", "case_number_raw", "court_id", "status", "case_type"),
    "judgment_obligor": ("judgment_uid", "party_id"),
    "claim_holder": ("claim_uid", "claim_kind", "holder_party_id"),
    "case_party": ("case_uid", "party_id", "role"),
    # A county recorder's judgment index (West Virginia's county clerks).
    "judgment_lien_filing": ("instrument_uid", "filed_on", "judgment_class", "index_reference"),
    "instrument": ("instrument_uid", "doc_type", "recorded_on", "principal_amount",
                   "legal_desc_raw"),
    "instrument_party": ("instrument_uid", "party_id", "role"),
}  # fmt: skip
_MONEY = ("money", "default", "consent", "deficiency")


def _plaintiff_claims(con: duckdb.DuckDBPyConnection, read: Read, court: str) -> list[_Row]:
    """A court that records only the case's parties: each money judgment's rows, its holder the
    plaintiff (or a party filed as creditor), its debtors the obligors where recorded, else the
    defendants. The same filters as `creditor_contacts._claims`."""
    j = read(court, "judgment", ("judgment_uid", "case_uid", "entered_on", "principal",
                                 "judgment_type", "retrieved_at"))  # fmt: skip
    event = read(court, "judgment_event", ("judgment_uid", "event", "event_date", "amount"))
    party = read(court, "party", ("party_id", "raw_name", "party_kind"))
    case = read(court, "court_case", ("case_uid", "status", "case_type"))
    cp = read(court, "case_party", ("case_uid", "party_id", "role"))
    rows = con.execute(f"""
        WITH p AS MATERIALIZED (SELECT DISTINCT * FROM {party}),
        cp AS MATERIALIZED (SELECT DISTINCT * FROM {cp}),
        ev AS MATERIALIZED (SELECT DISTINCT * FROM {event}),
        ends AS (SELECT DISTINCT judgment_uid FROM ev WHERE event IN ('satisfied', 'vacated')),
        part AS (SELECT judgment_uid, sum(amount) AS paid FROM ev
                 WHERE event = 'partial_satisfaction' GROUP BY 1),
        sold AS (SELECT DISTINCT judgment_uid FROM ev WHERE event = 'assigned'),
        owes AS (SELECT o.judgment_uid, list(DISTINCT (p.raw_name, p.party_kind = 'org')) AS who
                 FROM {read(court, "judgment_obligor", ("judgment_uid", "party_id"))} o
                 JOIN p USING (party_id) GROUP BY 1),
        sued AS (SELECT cp.case_uid, list(DISTINCT (p.raw_name, p.party_kind = 'org')) AS who
                 FROM cp JOIN p USING (party_id) WHERE cp.role IN ('defendant', 'debtor')
                 GROUP BY 1),
        holders AS (SELECT DISTINCT cp.case_uid, p.raw_name FROM cp JOIN p USING (party_id)
                    WHERE cp.role IN ('plaintiff', 'creditor')),
        c AS (SELECT case_uid, bool_or(lower(status) = 'closed') AS closed,
                     max(case_type) AS case_type FROM {case} GROUP BY 1)
        SELECT DISTINCT j.judgment_uid, coalesce(j.case_uid, j.judgment_uid),
               CASE WHEN j.entered_on <= j.retrieved_at::DATE THEN j.entered_on END,
               j.principal, coalesce(part.paid, 0), e.judgment_uid IS NOT NULL,
               coalesce(c.closed, false),
               upper(coalesce(c.case_type, '')) || CASE WHEN s.judgment_uid IS NOT NULL
                   THEN ' ASSIGNMENT OF JUDGMENT' ELSE '' END,
               h.raw_name, coalesce(o.who, d.who)
        FROM {j} j
        JOIN holders h ON h.case_uid = j.case_uid
        LEFT JOIN c ON c.case_uid = j.case_uid
        LEFT JOIN ends e ON e.judgment_uid = j.judgment_uid
        LEFT JOIN part ON part.judgment_uid = j.judgment_uid
        LEFT JOIN sold s ON s.judgment_uid = j.judgment_uid
        LEFT JOIN owes o ON o.judgment_uid = j.judgment_uid
        LEFT JOIN sued d ON d.case_uid = j.case_uid
        WHERE (j.judgment_type IN {_MONEY} OR j.principal > 0) AND trim(h.raw_name) <> ''
        ORDER BY ALL
    """).fetchall()  # noqa: S608  # fmt: skip
    keys: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        keys[r[0]].add(_group(r[8]))
    out = []
    for _uid, case_, entered, amount, paid, ended, closed, filing, raw, who in rows:
        debtors = []
        for n, org in who or ():
            name = clean(n)
            if m := _CITES.search(name):
                name = name[: m.start()]
            debtors.append((name, bool(org)))
        no_debt = _LIEN_CLAIM.search(filing) or (
            not amount and (_NO_DEBT.search(filing) or _NO_DEBT_DOCKET.search(case_)))  # fmt: skip
        itself = _flat(clean(raw)) in {_flat(n) for n, _ in debtors}
        not_theirs = "TAX LIEN" in filing and creditor_kind(raw)[0] != "government"
        if not (no_debt or itself or not_theirs):
            out.append(_Row(case_, entered, amount or None, paid, ended, closed, filing, raw,
                            tuple(debtors), len(keys[_uid]) > 1))  # fmt: skip
    return out


# A recorded judgment's kind as its index entry prints it (config/judgment_classes.yaml). Taken:
# money judgments, judgment liens, and entries that do not say (NULL where no rule set covers).
_RECORDED_KINDS = ("state_money_judgment", "federal_money_judgment", "judgment_lien", "unclear")
_BOOK_PAGE = re.compile(r"^\s*(\d+)\s*/\s*(\d+)")
_CITED = re.compile(r"(?<![\d/,.$])(\d+)\s*/\s*(\d+)(?![\d/])")
_DATE = re.compile(r"\d+\s*/\s*\d+\s*/\s*\d+")
_WORD_BEFORE = re.compile(r"([A-Za-z/&.]+)\s*$")
# The words clerks print before a book/page a release names (G/L 1950/709, BK 12/34, JB 48/31,
# JUD 44/12, DOT 512/3, TDB 300/4): a number after any other word (LOTS 12/13, UNDIVIDED 1/2)
# is not read as one.
_BOOK_WORDS = frozenset({
    "G/L", "GL", "G/", "G//L", "BK", "BKS", "BOOK", "BOOKS", "JB", "JMT", "JUD", "JUDGMENT", "JL",
    "DOT", "DOTS", "DT", "D/T", "TDB", "TB", "DB", "D/B", "CLB", "CL", "STL", "OR", "T/M", "T/L",
    "ML", "FTL", "LIEN", "TRUST", "DEED", "RELEASE", "REL",
})  # fmt: skip
_PARTIAL = re.compile(r"\bPARTIAL\b", re.IGNORECASE)
# A county's releases link to their liens when this share of them prints a book/page, of at
# least LINKED_MIN releases: then a judgment no release points at is open on the record.
LINKED_SHARE = 0.9
LINKED_MIN = 100


@dataclass(frozen=True)
class Recorded:
    """What a recorder index adds to a judgment it lists: the book/page it is filed at, the kind
    its entry prints, and whether a release between the same parties was recorded after it."""

    book_page: str
    kind: str
    release_seen: bool
    # where the county's releases print the book/page they release: the date of the first
    # release pointing at this judgment that names one of its parties; "unclear" when one points
    # at it but names none of them (or has no date); "cant_tell" when the judgment prints no
    # book/page or date; "" when none points at it, or the county links none
    released: str = ""


def _cited(desc: str) -> set[str]:
    """The book/pages a release's description names: after a book word, at its start, or after
    '&' following one. Dates (12/05/2019) and amounts ($1,234/5) are not."""
    text = _DATE.sub(" ", desc)
    out: set[str] = set()
    for m in _CITED.finditer(text):
        before = text[: m.start()]
        word = _WORD_BEFORE.search(before)
        book_word = word[1].upper().rstrip(".").split("-")[-1] if word else ""
        if (not before.strip() or book_word in _BOOK_WORDS or (book_word == "&" and out)
                or (before.rstrip().endswith("-") and out)):  # fmt: skip
            out.add(f"{int(m[1])}/{int(m[2])}")
    return out


def _recorded_claims(
    con: duckdb.DuckDBPyConnection, read: Read, index: str
) -> tuple[list[_Row], dict[tuple[str, str], Recorded], bool]:
    """A county recorder's judgment index (West Virginia's county clerks): each recorded money
    judgment as one row, its holder the creditor as recorded, its debtors as recorded. The index
    mostly links no release to its judgment, so none is read as ended; a release recorded later
    between a debtor and a name of the same creditor is noted (it may as well release a deed of
    trust). Where the county's releases print the book/page they release (linked_releases), a
    full release pointing at a judgment's book/page, not before it, ends it if it names one of
    its parties, and leaves it unclear if it names none."""
    jl = read(index, "judgment_lien_filing", ("instrument_uid", "filed_on", "judgment_class",
                                              "index_reference"))  # fmt: skip
    cols = ("instrument_uid", "doc_type", "recorded_on", "principal_amount")
    ip = read(index, "instrument_party", ("instrument_uid", "party_id", "role"))
    party = read(index, "party", ("party_id", "raw_name", "party_kind"))
    con.execute(f"CREATE OR REPLACE TEMP TABLE _p AS SELECT DISTINCT * FROM {party}")  # noqa: S608
    con.execute(f"CREATE OR REPLACE TEMP TABLE _ip AS SELECT DISTINCT * FROM {ip}")  # noqa: S608
    try:
        ins = read(index, "instrument", (*cols, "legal_desc_raw"))
        con.execute(f"CREATE OR REPLACE TEMP TABLE _i AS SELECT DISTINCT * FROM {ins}")  # noqa: S608
    except duckdb.BinderException:  # no description stored (an older fetch): links unread
        ins = read(index, "instrument", cols)
        con.execute(f"CREATE OR REPLACE TEMP TABLE _i AS SELECT DISTINCT *, "  # noqa: S608
                    f"NULL::VARCHAR AS legal_desc_raw FROM {ins}")  # fmt: skip
    kinds = ", ".join(f"'{k}'" for k in _RECORDED_KINDS)
    rows = con.execute(f"""
        WITH j AS (SELECT instrument_uid, min(filed_on) AS filed_on,
                          max(judgment_class) AS kind, max(index_reference) AS ref
                   FROM {jl} GROUP BY 1
                   HAVING bool_and(judgment_class IS NULL OR judgment_class IN ({kinds}))),
        who AS (SELECT ip.instrument_uid, ip.role, p.raw_name, p.party_kind = 'org' AS org
                FROM _ip ip JOIN _p p USING (party_id) WHERE trim(p.raw_name) <> '')
        SELECT j.instrument_uid, j.filed_on, j.kind, j.ref, max(i.principal_amount),
               list(DISTINCT c.raw_name) FILTER (WHERE c.role = 'creditor'),
               list(DISTINCT (c.raw_name, c.org)) FILTER (WHERE c.role = 'debtor')
        FROM j JOIN who c USING (instrument_uid) LEFT JOIN _i i USING (instrument_uid)
        GROUP BY ALL ORDER BY ALL
    """).fetchall()  # noqa: S608  # fmt: skip
    releases: dict[str, list[tuple[date | None, set[str]]]] = defaultdict(list)
    # a full release's cited book/page -> (recorded on, its party names as compared, groups)
    cited: dict[str, list[tuple[date | None, set[str], set[str]]]] = defaultdict(list)
    # a full release that cites no book/page: its party names as compared -> (on, groups)
    uncited: dict[str, list[tuple[date | None, set[str]]]] = defaultdict(list)
    full = with_ref = 0
    for _uid, on, names, doc, desc in con.execute("""
        SELECT i.instrument_uid, min(i.recorded_on), list(DISTINCT p.raw_name),
               max(i.doc_type), max(i.legal_desc_raw)
        FROM _i i JOIN _ip ip USING (instrument_uid) JOIN _p p USING (party_id)
        WHERE i.doc_type IN ('RELEASE', 'PARTIAL_RELEASE') GROUP BY 1
    """).fetchall():  # fmt: skip
        groups = {_group(n) for n in names}
        for n in names:
            releases[clean(n)].append((on, groups))
        if doc != "RELEASE" or _PARTIAL.search(desc or ""):
            continue  # a partial release frees one property, not the debt
        full += 1
        refs = _cited(desc or "")
        with_ref += bool(refs)
        if not refs:
            for n in names:
                uncited[_flat(clean(n))].append((on, groups))
        for ref in refs:
            cited[ref].append((on, {_flat(clean(n)) for n in names}, groups))
    linked = full >= LINKED_MIN and with_ref >= LINKED_SHARE * full
    out: list[_Row] = []
    seen: dict[tuple[str, str], Recorded] = {}
    for uid, filed, kind, ref, amount, creditors, owed in rows:
        debtors = tuple((clean(n), bool(org)) for n, org in owed or ())
        owing = {_flat(n) for n, _ in debtors}
        creditors = [c for c in creditors or () if _flat(clean(c)) not in owing]
        if not creditors or not debtors:
            continue
        groups = {_group(c) for c in creditors}
        m = _BOOK_PAGE.match(ref or "")
        book_page = f"{int(m[1])}/{int(m[2])}" if m else ""
        link = ""
        if linked and (not book_page or filed is None):
            link = "cant_tell"  # nothing can point at it, or no date to compare: not open
        elif linked:
            assert filed is not None
            parties = owing | {_flat(clean(c)) for c in creditors}
            pointing = cited.get(book_page, [])
            after = sorted((on, ns, gs) for on, ns, gs in pointing
                           if on is not None and on >= filed)  # fmt: skip
            named_ = [on for on, ns, gs in after if ns & parties or gs & groups]
            undated = any(on is None for on, _, _ in pointing)
            # a later release between a debtor and this creditor that cites nothing may be its
            # release with the book/page left off: not open
            bare = any(on is None or on >= filed
                       for d in owing for on, gs in uncited.get(d, ()) if gs & groups)  # fmt: skip
            link = (named_[0].isoformat() if named_
                    else "unclear" if after or undated or bare else "")  # fmt: skip
        for raw in creditors:
            g = _group(raw)
            # A release counts only when both dates are printed and it is not before.
            released = filed is not None and any(
                g in gs and on is not None and on >= filed
                for n, _ in debtors for on, gs in releases.get(n, ()))  # fmt: skip
            out.append(_Row(uid, filed, amount or None, Decimal(0),
                            link not in ("", "unclear", "cant_tell"), link == "unclear",
                            "RECORDED JUDGMENT", raw, debtors, len(groups) > 1))  # fmt: skip
            was = seen.get((uid, g))
            seen[(uid, g)] = Recorded(f"{m[1]}/{m[2]}" if m else "", kind or "not printed",
                                      released or bool(was and was.release_seen), link)  # fmt: skip
    return out, seen, linked


# Second parts of source ids that name a statewide or federal court, not a county.
_NOT_A_COUNTY = {"COURTS", "MAGISTRATE", "FJC", "STATE", "DISTRICT", "SUPERIOR", "JUSTICE"}


def place(source_id: str) -> tuple[str, str]:
    """(state, county) from a source id: 'pa.dauphin.civil_judgments' is PA, DAUPHIN;
    'oh.butler_area3.x' is OH, BUTLER. A statewide or federal court ('ut.courts.x') has no county
    here: ''."""
    parts = source_id.split(".")
    county = (parts[1] if len(parts) > 2 else "").upper()
    county = re.sub(r"_(AREA|DIST|DISTRICT|DIV|DIVISION|MUNI|MUNICIPAL)\w*$", "", county)
    county = county.replace("_", " ")
    return parts[0].upper(), "" if county in _NOT_A_COUNTY else county


def docket_key(raw: str) -> str:
    """One key for one docket however it is printed: 2019-CV-01234, 2019 CV 1234 and
    2019CV1234 agree. Its runs of letters and of digits, each digit run without leading zeros,
    kept apart: 2019-12-345 and 2019-1-2345 do not agree."""
    runs = re.findall(r"[A-Z]+|\d+", str(raw).upper())
    return "-".join(str(int(r)) if r.isdigit() else r for r in runs)


def _bare(key: str) -> str:
    """A docket key without a trailing case-type suffix: Dauphin prints 2019-CV-4321-NT where an
    index may print 2019-CV-4321. The number is the court's own, so the suffix adds nothing."""
    return re.sub(r"(?<=\d)-[A-Z]+$", "", key)


def _docket(case_uid: str) -> str:
    """The docket number in a case id: its last part ('pa.dauphin...:2019-CV-1234'), or the one
    before a filing date ('us.<district>:<office>:<docket>:<filed>')."""
    parts = case_uid.split(":")
    if len(parts) > 2 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", parts[-1]):
        return parts[-2]
    return parts[-1]


@dataclass
class Held:
    """Judgments the buyer already holds, by (state, county, docket key)."""

    keys: set[tuple[str, str, str]] = field(default_factory=set)

    @classmethod
    def read(cls, path: Path | None) -> Held:
        if path is None:
            return cls()
        with path.open(newline="", encoding="utf-8-sig") as f:  # Excel writes a BOM
            rows = list(csv.DictReader(f))
        keys = set()
        for r in rows:
            state, county = r["state"].strip().upper(), _county(r["county"])
            cell = _SPACED_BOOK_PAGE.sub(r"\1/\2", r.get("docket") or "")
            for d in re.split(r"\s+/\s+|;", cell):
                keys |= {(state, county, k) for k in _forms(d, state)}
        return cls(keys)

    def has(self, state: str, county: str, docket: str) -> bool:
        """Held in that county; for a court with no county here, held anywhere in the state (a
        held judgment is left out, never a judgment someone else holds counted)."""
        keys = _forms(docket, state)
        if county:
            return any((state, _county(county), k) in self.keys for k in keys)
        return any(s == state and k in keys for s, _, k in self.keys)


# '12 / 345' alone is one book/page; '2019-CV-1 / 2019-CV-2' is two dockets.
_SPACED_BOOK_PAGE = re.compile(r"(?<![\w-])(\d+)\s*/\s*(\d+)(?![\w-])")


def _forms(docket: str, state: str = "") -> set[str]:
    """The keys one printed docket matches: itself, and in New York an index number's year in
    two digits as well as four (12345/2024 is 12345-24). Elsewhere 12/2019 is a book/page."""
    key = _bare(docket_key(docket))
    if not key:
        return set()
    if state == "NY" and (m := re.fullmatch(r"(\d+)-(19|20)(\d\d)", key)):
        return {key, f"{m.group(1)}-{int(m.group(3))}"}
    return {key}


def _county(name: str) -> str:
    """'Dauphin County', 'DAUPHIN' and 'dauphin' are one county."""
    text = re.sub(r"[^A-Z0-9 ]", " ", str(name).upper().replace("_", " "))
    return re.sub(r"\s+(COUNTY|CO|PARISH)$", "", " ".join(text.split()))


# Words the bank word rules let through that name an insurer, not a bank.
_NOT_A_BANK = re.compile(r"\b(INS|INSURANCE|ASSURANCE|INDEMNITY|CASUALTY|SURETY|PLAN)\b")
# A company form a bank does not take: a debt buyer or funding company with BANK in its name.
_COMPANY_FORM = re.compile(r"\b(L\.?\s?L\.?\s?C|L\.?\s?P|LTD|LLLP|PLLC)\b\.?")
# Another holder printed beside the bank: the bank sold or assigned it.
_PASSED_ON = re.compile(r"\b(ASSIGNEE|ASSIGNOR|ASSIGNED|ORIGINAL CREDITOR|SII|SUCCESSOR IN "
                        r"INTEREST|SUCCESSOR BY|PURCHASER|AS SERVICER)\b")  # fmt: skip
# An association of people (realtors, owners), not a national banking association.
_ASSOCIATION_OF = re.compile(r"\bASSOCIATION OF\b")
# A securitization or other trust suing through a bank as its trustee.
_TRUSTEE = re.compile(r"\bTRUSTEE\b|\bTRUST\b.*\b(BY|AS)\b.*\bBANK\b")
_TRAILING_THE = re.compile(r",?\s+THE\s*$", re.IGNORECASE)
_LISTED = re.compile(r"(?:^mega bank | or )(.+?) \(FDIC cert (\d+)")


@dataclass
class Bank:
    """Who a creditor's name says it is: one of the largest banks (by FDIC certificate), another
    bank (by its printed name), or not a bank (None)."""

    key: str
    name: str
    label: str
    mega: bool
    check: str = ""


def bank_of(raw: str, big: BigCreditors) -> Bank | None:
    """The bank a creditor's printed name says holds the judgment, or None where it is not a
    bank, or not the bank alone (an insurer, a company form, an assignee printed beside it)."""
    raw = _TRAILING_THE.sub("", raw)  # 'HUNTINGTON NATIONAL BANK, THE' is The Huntington...
    name = creditor_name(raw)
    text = clean(raw)
    outside = re.sub(r"\([^)]*\)", " ", raw)  # a bank only in brackets is the old creditor
    kind, why = creditor_kind(raw, big)
    if (kind != "bank" or creditor_kind(outside, big)[0] != "bank" or _NOT_A_BANK.search(text)
            or _COMPANY_FORM.search(text) or _PASSED_ON.search(text)
            or _ASSOCIATION_OF.search(text)):  # fmt: skip
        return None
    if _TRUSTEE.search(text):
        # The trust holds it, through the bank as trustee: its own line, never the bank's pool.
        return Bank(f"trust:{_group(raw)}", text, f"{text} (a trust suing by a bank as trustee: "
                    "the trust holds it, not the bank)", False,
                    "a trust's judgment, the bank its trustee")  # fmt: skip
    label = big.match(name) or big.match(_spelled_out(name))
    if label:
        banks = _LISTED.findall(label)
        notes = ["its name is also a smaller bank's"] if big.shared(name) else []
        if len(banks) > 1:
            notes.append("the name is two of the largest banks': which one can't tell")
        key = " or ".join(f"FDIC {cert}" for _, cert in banks) or label
        return Bank(key, " or ".join(n for n, _ in banks) or label, label, True, "; ".join(notes))
    spaced = (name, re.sub(r"\s*&\s*", "&", name), re.sub(r"\s*&\s*", " AND ", name))
    maybe = next(filter(None, map(big.shared, spaced)), None)
    note = f"may be {maybe}: a smaller bank has this name too, so not joined" if maybe else ""
    if "by its brand" in why:
        # One of the largest banks by its brand, but not joined: the FDIC list does not name it
        # (a trust arm, a card affiliate), or a smaller bank uses the name too.
        why_not = ("a smaller bank uses this name too" if maybe
                   else "not on the FDIC list, so its old names are not joined")  # fmt: skip
        return Bank(_group(raw), name, f"{name} (one of the largest banks by its brand; "
                    f"{why_not})", True, note)  # fmt: skip
    return Bank(_group(raw), name, f"{name} (by printed name; old names not known)", False, note)


@dataclass
class Found:
    """One judgment in a pool."""

    bank: Bank
    source: str
    state: str
    county: str
    holder: str
    plaintiff_only: bool
    judgment: _Judgment
    prints_endings: bool
    also_in: tuple[str, ...] = ()
    recorded: Recorded | None = None  # from a recorder's judgment index, not a court

    @property
    def status(self) -> str:
        """open_on_record, cant_tell (the court prints no satisfactions), with_others (another
        creditor is named on it), unclear or ended. Only the first is counted as open."""
        state = self.judgment.state
        if state == "open" and any(r.others for r in self.judgment.rows):
            return "with_others"
        if state == "open" and not self.prints_endings:
            return "cant_tell"
        if state == "open" and self.recorded and self.recorded.released == "cant_tell":
            return "cant_tell"
        return "open_on_record" if state == "open" else state

    @property
    def dockets(self) -> list[str]:
        if self.recorded and self.recorded.book_page:
            return [self.recorded.book_page]
        return sorted({_docket(r.case) for r in self.judgment.rows})


def judgments(
    con: duckdb.DuckDBPyConnection, read: Read, sources: Iterable[str], big: BigCreditors,
    tables: dict[str, set[str]],
) -> list[Found]:  # fmt: skip
    """Every bank-held money judgment of the courts, once each."""
    out: list[Found] = []
    for src in sources:
        have = tables.get(src, set())
        recorded: dict[tuple[str, str], Recorded] = {}
        if "judgment" in have:
            holders = "claim_holder" in have
            rows = _claims(con, read, src) if holders else _plaintiff_claims(con, read, src)
            prints_endings = _prints_satisfactions(con, read, src)
        elif {"judgment_lien_filing", "instrument_party", "party"} <= have:
            rows, recorded, prints_endings = _recorded_claims(con, read, src)
            holders = False
        else:
            continue
        county = COUNTIES.get(_county_key(src), County(src, "", False))
        dockets = _dockets(r.case for r in rows)
        state, place_ = place(src)
        # Each printed name read once; rows grouped by the bank it names (a trustee apart).
        named = {raw: bank_of(raw, big) for raw in {r.creditor for r in rows}}
        rows = _one_bank_is_not_others(rows, named)
        by: dict[str, dict[str, list[_Row]]] = defaultdict(lambda: defaultdict(list))
        for r in rows:
            if (b := named[r.creditor]) is not None:
                by[b.key][r.case].append(r)
        for by_case in by.values():
            raws = sorted({r.creditor for c in by_case.values() for r in c})
            bank = named[raws[0]]
            assert bank is not None
            if recorded:  # each recorded instrument is its own judgment: nothing links two
                found_here = [_Judgment(c) for c in by_case.values()]
            else:
                mine = [j for c in by_case.values() for j in _in_case(c, county.restates)]
                if county.writ_dockets:
                    mine = _without_writs(mine, _dockets(by_case), dockets)
                found_here = _same_debt(mine)
            for j in found_here:
                own = Counter(creditor_name(r.creditor) for r in j.rows)
                printed = sorted(own, key=lambda n: (-own[n], n))[0]
                rec = recorded.get((j.rows[0].case, _group(j.rows[0].creditor)))
                if rec and not rec.release_seen:
                    others = (recorded.get((r.case, _group(r.creditor))) for r in j.rows)
                    if any(o and o.release_seen for o in others):
                        rec = replace(rec, release_seen=True)
                out.append(Found(bank, src, state, place_, printed, not holders and not rec, j,
                                 prints_endings, recorded=rec))  # fmt: skip
    return _across_sources(out)


def _one_bank_is_not_others(rows: list[_Row], named: dict[str, Bank | None]) -> list[_Row]:
    """A judgment's other creditor that is the same bank (an old name, a bank merged in: Discover
    beside Capital One) is not another creditor. Only cleared where every creditor named in the
    case is that one bank."""
    who: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        b = named.get(r.creditor)
        who[r.case].add(b.key if b else _group(r.creditor))
    return [replace(r, others=False) if r.others and len(who[r.case]) == 1 else r for r in rows]


def _prints_satisfactions(con: duckdb.DuckDBPyConnection, read: Read, court: str) -> bool:
    """Whether the court prints satisfactions at all. A vacatur alone does not count: a court that
    prints only vacaturs says nothing of payment."""
    event = read(court, "judgment_event", ("judgment_uid", "event", "event_date", "amount"))
    sql = (f"SELECT count(*) FROM {event} "  # noqa: S608
           "WHERE event IN ('satisfied', 'partial_satisfaction')")  # fmt: skip
    found = con.execute(sql).fetchone()
    return bool(found and found[0])


_RANK = {"open_on_record": 0, "cant_tell": 1, "with_others": 2, "unclear": 3, "ended": 4}


def _across_sources(found: list[Found]) -> list[Found]:
    """One debt that two loaded sources both list (a court's judgment and the county's lien on
    it): one bank, one state, the exact same amount and a debtor in common. It is kept once, with
    the least open status of the two, and `also_in` names the other source."""
    out: list[Found] = []
    seen: dict[tuple[str, str, Decimal], list[int]] = defaultdict(list)
    for f in found:
        amount = f.judgment.amount
        twin = None
        if amount:
            for i in seen[(f.bank.key, f.state, amount)]:
                g = out[i]
                if g.source != f.source and g.judgment.debtors & f.judgment.debtors:
                    twin = i
                    break
        if twin is None:
            if amount:
                seen[(f.bank.key, f.state, amount)].append(len(out))
            out.append(f)
            continue
        g = out[twin]
        keep, other = (g, f) if _RANK[g.status] >= _RANK[f.status] else (f, g)
        keep.also_in = (*keep.also_in, other.source, *other.also_in)
        out[twin] = keep
    return out


def _county_key(source_id: str) -> str:
    """creditor_contacts.COUNTIES's name for a court: 'pa.dauphin.civil_judgments' is dauphin_pa."""
    parts = source_id.split(".")
    return f"{parts[1]}_{parts[0]}" if len(parts) > 1 else source_id


Rows = list[dict[str, Any]]


def pools(
    found: list[Found], held: Held, min_open: int = MIN_OPEN, today: date | None = None
) -> tuple[Rows, Rows]:
    """(one row per bank, one row per judgment), the banks with most open judgments first.
    A bank's row is a pool when it has min_open judgments open on the record."""
    today = today or datetime.now(UTC).date()
    rows: list[dict[str, Any]] = []
    banks: dict[str, list[Found]] = defaultdict(list)
    already: Counter[str] = Counter()
    for f in found:
        if any(held.has(f.state, f.county, d) for d in f.dockets):
            already[f.bank.key] += 1
            continue
        banks[f.bank.key].append(f)
        j = f.judgment
        rows.append({
            "bank": f.bank.name, "largest_bank": f.bank.mega, "status": f.status,
            "state": f.state, "county": f.county, "source": f.source,
            "docket": "; ".join(f.dockets), "entered": j.entered,
            "years_old": round((today - j.entered).days / 365.25, 1) if j.entered else None,
            "amount": j.amount, "left": j.left if f.status != "ended" else None,
            "holder_printed": f.holder,
            "holder": _holder(f),
            "kind": f.recorded.kind if f.recorded else "money",
            "release_same_parties": bool(f.recorded and f.recorded.release_seen),
            "release_linked": f.recorded.released if f.recorded else "",
            "against_company": j.company, "foreclosure": j.foreclosure, "assigned": j.assigned,
            "debtors": "; ".join(sorted(j.debtors)),
            "also_in": "; ".join(f.also_in),
        })  # fmt: skip
    out: list[dict[str, Any]] = []
    for key in sorted(set(banks) | set(already)):
        fs = banks.get(key, [])
        bank = (fs[0].bank if fs else None) or next(f.bank for f in found if f.bank.key == key)
        open_ = [f for f in fs if f.status == "open_on_record"]
        cant = [f for f in fs if f.status == "cant_tell"]
        days = sorted(f.judgment.entered for f in open_ + cant if f.judgment.entered)
        names = Counter(f.holder for f in fs)
        counties = Counter(f"{f.state} {f.county}" for f in open_ + cant)
        notes = sorted({f.bank.check for f in fs if f.bank.check} | ({bank.check} - {""}))
        if any(f.plaintiff_only for f in open_ + cant):
            n = sum(f.plaintiff_only for f in open_ + cant)
            notes.append(f"{n} from courts that record only the plaintiff: "
                         "an assignment the court was not told of does not show")  # fmt: skip
        if rec := [f for f in cant if f.recorded]:
            notes.append(f"{len(rec)} from a recorder's judgment index: no release is linked to "
                         "a judgment there, no amount is printed, and the kind is often not "
                         "printed; can't tell if open")  # fmt: skip
        if linked_open := sum(bool(f.recorded) for f in open_):
            notes.append(f"{linked_open} open from a recorder index whose releases name the "
                         "book/page they release: no release points at them (a debt paid and "
                         "never released still shows open)")  # fmt: skip
        seen = sum(bool(f.recorded and f.recorded.release_seen) for f in cant)
        if seen:
            notes.append(f"{seen} have a later release between the same parties recorded: may "
                         "be paid (or a deed of trust released)")  # fmt: skip
        if court_cant := len(cant) - len(rec):
            notes.append(f"{court_cant} in courts that print no satisfactions: may be paid")
        if shared := sum(f.status == "with_others" for f in fs):
            notes.append(f"{shared} name another creditor beside it (held with others, or passed "
                         "on): not counted as open")  # fmt: skip
        if fc := sum(f.judgment.foreclosure for f in open_):
            notes.append(f"{fc} open are mortgage foreclosures: normally collected from that "
                         "property only")  # fmt: skip
        out.append({
            "bank": bank.name, "bank_key": key, "who": bank.label, "largest_bank": bank.mega,
            "pool": len(open_) >= min_open,
            # Open on the record, or in courts that print no satisfactions: a pool if unpaid.
            "pool_if_unpaid": len(open_) < min_open <= len(open_) + len(cant),
            "open_on_record": len(open_), "open_left": _sum(f.judgment.left for f in open_),
            "open_no_amount": sum(f.judgment.amount is None for f in open_),
            "cant_tell": len(cant), "cant_tell_left": _sum(f.judgment.left for f in cant),
            "cant_tell_recorded": sum(bool(f.recorded) for f in cant),
            "cant_tell_release_seen": seen,
            "with_others": sum(f.status == "with_others" for f in fs),
            "unclear": sum(f.status == "unclear" for f in fs),
            "ended": sum(f.status == "ended" for f in fs),
            "held_already": already[key],
            "open_against_companies": sum(f.judgment.company for f in open_),
            "oldest": days[0] if days else None, "newest": days[-1] if days else None,
            "counties": len(counties),
            "where": "; ".join(f"{c} {n}" for c, n in counties.most_common(12)),
            "names_printed": "; ".join(f"{n} ({c})" for n, c in names.most_common(8)),
            "check": "; ".join(notes),
        })  # fmt: skip
    out.sort(key=lambda r: (-int(r["open_on_record"]), -int(r["cant_tell"]),
                            -(r["open_left"] or 0), str(r["bank_key"])))  # fmt: skip
    rows.sort(key=lambda r: (r["bank"], r["status"], r["state"], r["county"], str(r["entered"])))
    return out, rows


def _holder(f: Found) -> str:
    if f.recorded:
        return "creditor as recorded"
    return "plaintiff as filed" if f.plaintiff_only else "holder on record"


def _sum(values: Iterable[Decimal | None]) -> Decimal | None:
    amounts = [v for v in values if v is not None]
    return sum(amounts, Decimal(0)) if amounts else None


def write(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]) if rows else ["bank"])
        w.writeheader()
        w.writerows({k: "" if v is None else v for k, v in r.items()} for r in rows)


def local_tables(lake: Path) -> dict[str, set[str]]:
    """{source: its tables} of a lake folder."""
    return {p.name: {t.name for t in p.iterdir() if t.is_dir() and any(t.glob("*.parquet"))}
            for p in sorted(lake.iterdir()) if p.is_dir()}  # fmt: skip


# -- fetch: the court tables from storage, within a download budget ---------------------------


def plan(listed: dict[str, dict[str, int]], budget: int, spent: int = 0) -> tuple[list[str], int]:
    """The 'source/table' keys to read, in the order given, until the next would pass the budget;
    each is charged its whole stored size (reading fewer columns can only cost less)."""
    take = []
    for key, size in ((k, s) for src in listed.values() for k, s in src.items()):
        if spent + size > budget:
            break
        take.append(key)
        spent += size
    return take, spent


def fetch(sources: list[str], out: Path, budget_gb: float) -> int:  # pragma: no cover - network
    from equity.lake_sync import Store
    from equity.search_index import RemoteSource

    rs = RemoteSource(Store())
    ledger = out / "_downloaded.json"
    done: dict[str, int] = json.loads(ledger.read_text()) if ledger.exists() else {}
    con = duckdb.connect()
    con.execute("LOAD httpfs")
    # The bucket is shared with live loads: few requests at once (about 4 was fine).
    con.execute("SET threads = 3; SET http_retries = 8; SET http_retry_wait_ms = 2000")
    listed: dict[str, dict[str, int]] = {}
    for src in sources:
        for table in NEED:
            if f"{src}/{table}" in done:
                continue
            files, _ = rs.store.list_dir(f"{src}/{table}/")
            size = sum(v for k, v in files.items() if k.endswith(".parquet"))
            if size:
                listed.setdefault(src, {})[f"{src}/{table}"] = size
    take, _ = plan(listed, int(budget_gb * 1e9), sum(done.values()))
    for key in take:
        src, table = key.split("/")
        files = rs.files(src, table)
        have = {c[0] for c in con.execute(
            "DESCRIBE FROM read_parquet(?, union_by_name = true)", [files]).fetchall()}  # fmt: skip
        cols = [c for c in NEED[table] if c in have]
        now = "WHERE superseded_at IS NULL" if "superseded_at" in have else ""
        (out / src / table).mkdir(parents=True, exist_ok=True)
        con.execute(f"COPY (SELECT DISTINCT {', '.join(cols)} FROM read_parquet(?, "  # noqa: S608
                    f"union_by_name = true) {now}) TO '{out / src / table / '00000.parquet'}' "
                    "(FORMAT parquet, COMPRESSION zstd)", [files])  # fmt: skip
        done[key] = listed[src][key]
        ledger.write_text(json.dumps(done, indent=0))
        print(f"{key}: {done[key] / 1e6:.1f} MB charged; {sum(done.values()) / 1e9:.2f} GB")
    left = [k for src in listed.values() for k in src if k not in take]
    print(f"read {len(take)} tables; {len(left)} left for a larger budget")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="copy the court tables from storage")
    f.add_argument("sources", nargs="+")
    f.add_argument("--out", type=Path, default=LAKE)
    f.add_argument("--budget-gb", type=float, default=2.0)
    p = sub.add_parser("pools", help="write the pools from a lake folder")
    p.add_argument("--lake", type=Path, default=LAKE)
    p.add_argument("--out", type=Path, default=OUT)
    p.add_argument("--min-open", type=int, default=MIN_OPEN)
    p.add_argument("--exclude", type=Path, help="private CSV: state, county, docket")
    args = ap.parse_args(argv)
    if args.cmd == "fetch":  # pragma: no cover - network
        return fetch(args.sources, args.out, args.budget_gb)
    con = duckdb.connect()
    tables = local_tables(args.lake)
    found = judgments(con, reader(con, args.lake), sorted(tables), load_big(), tables)
    banks, rows = pools(found, Held.read(args.exclude), args.min_open)
    write(banks, args.out / "banks.csv")
    write([b for b in banks if b["pool"]], args.out / "pools.csv")
    write(rows, args.out / "judgments.csv")
    n = sum(b["pool"] for b in banks)
    print(f"{len(tables)} courts; {len(banks)} banks; {n} pools of {args.min_open}+ open; "
          f"-> {args.out}")  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(main())
