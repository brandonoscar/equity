"""Wayne County (PA) Legal Journal on palegalads.org: judgments, satisfactions and civil actions.

The Wayne County Bar Association's weekly journal, the county's official one, prints the
prothonotary's index in two tables (same site and requests as legal_journal.py):

    JUDGMENTS            NUMBER  LITIGANT  DATE/TIME  DESCRIPTION  AMOUNT
    CIVIL ACTIONS FILED  CASE NO.  INDEXED PARTY  TYPE  DATE  AMOUNT, under headings such as
                         'REAL PROPERTY — MORTGAGE FORECLOSURE RESIDENTIAL'

One row per party. The first table holds everything entered on the judgment docket: judgments,
transcripts, tax and municipal liens, and also satisfactions, vacated judgments, revivals and
executions, each under the judgment's own number. A satisfaction can come years after the judgment,
in another issue, so the whole archive is one partition and one fetch: only together can a
satisfaction be tied to its judgment. A refresh reads it all again (config/refresh.yaml, monthly).

What the print does not say, and how it is read (config `entries`, the first pattern that fits the
description's letters):
  - The judgment table names the debtors only (of the numbers printed in both tables, all but a
    handful of its names are the civil action's defendants). The creditor is the civil action's
    plaintiff where the same number was printed there, else unknown.
  - An event belongs to the judgment of its number; with several, to the one of the same amount.
    It is stored as an event only when it names every debtor of that judgment (data_issue
    'judgment_satisfied_for_some' otherwise) and its judgment is in the archive: most
    satisfactions are of judgments older than the archive, and no entry day is printed for those.
    Every row is a docket_entry of its case either way.
  - A judgment in rem, or one printed without an amount, is stored with type 'other' and its
    litigants as defendants, not debtors: the print does not say that they owe money.
  - Rows that are not judgments (waivers of liens, stipulations against liens, lis pendens, writs,
    verdicts, judgments for possession or title) are docket entries only.
  - The journal is typeset text with a few slips of the press ('5/x8/2021'). A row whose number or
    date does not read is counted, not guessed; an issue with more than one row in ten unread
    raises. A wrong digit that still reads as a number cannot be told: check an amount against the
    prothonotary before relying on it.

Mortgages and deeds in the same journal: wayne_recordings.py.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Fetched, FetchRequest, NormalizedRow
from equity.adapters.countysuite import ENTRY_METHODS, FILING_KINDS, JUDGMENT_TYPES
from equity.adapters.pa.legal_journal import JournalSite, NotPosted, join_runs, not_posted_rows
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import pdf_engine
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = CONFIG_DIR / "courts_state" / "pa.wayne.civil_judgments.yaml"
MAX_UNREAD = 0.10  # share of one issue's rows that may be unreadable
EVENTS = ("satisfied", "vacated", "revived", "execution_issued", "assigned")

_NUMBER = re.compile(r"(?:19|20)\d\d-\d{5}\b")
_DAY = r"[\dl]\d?/ ?[\dl][\dl]?/ ?20[\dl]{2}"  # the press sets some 1s as an l
_AMOUNT = r"[\u2014\u2013-]+|\$?[\d,]*\.\d\d"
_JUDGMENT_ROW = re.compile(
    rf"(?P<number>(?:19|20)\d\d-\d{{5}}) (?P<name>.+?) ?(?P<day>{_DAY})(?: \d?\d: ?\d\d)?"
    rf" (?P<kind>.*?[A-Za-z].*?)(?: ?(?P<amount>{_AMOUNT}))?(?: \d)?"
)
_CIVIL_ROW = re.compile(
    rf"(?P<number>(?:19|20)\d\d-\d{{5}}) (?P<name>.+?)"
    rf" (?P<role>PLAINTIFF|DE[FP]ENDANT|PETITIONER|RESPONDE?A?NT|[A-Z]+) (?P<day>{_DAY})"
    rf"(?: (?:{_AMOUNT}))?",
    re.I,
)
_SIDES = ("PLAIN", "PETIT", "DEF", "DEP", "RESPOND")
_JUDGMENT_HEAD = re.compile(r"NUMBER LITIGANT\b", re.I)
_CIVIL_HEAD = re.compile(r"CASE NO\. INDEXED PARTY\b", re.I)
_END = re.compile(r"MORTGAGES|DEEDS|RECORDED FROM\b.*")
_FURNITURE = re.compile(r"Vol\. ?\d+, No\.|further information on these", re.I)


@dataclass(frozen=True)
class Entry:
    """What a description on the judgment docket is."""

    event: str = ""  # an event on a judgment, else a judgment
    entry_method: str = "unknown"
    filing_kind: str = "docketed"
    court_level: str = "county"
    judgment_type: str = "money"
    in_rem: bool = False  # against the property only: nobody owes it personally
    ignore: bool = False


@dataclass(frozen=True)
class WayneConfig:
    source_id: str
    county: str
    fips: str
    slug: str
    oldest_issue: tuple[int, int]
    entries: tuple[tuple[re.Pattern[str], Entry], ...]
    natures: Mapping[str, str]  # letters of a printed heading -> the heading as spelled
    terms: Mapping[str, Any]

    def entry(self, kind: str) -> Entry | None:
        k = letters(kind)
        return next((e for rx, e in self.entries if rx.search(k)), None)


def letters(text: str) -> str:
    """Letters and slashes only, in capitals: the press drops spaces and mixes cases."""
    return re.sub(r"[^A-Z/]", "", text.upper())


def load_config(path: Path = CONFIG) -> WayneConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    entries = []
    for pattern, spec in d["entries"].items():
        e = Entry(**(spec or {}))
        if e.event and e.event not in EVENTS:
            raise ValueError(f"{path}: {pattern!r}: unknown event {e.event!r}")
        if (e.entry_method not in ENTRY_METHODS or e.filing_kind not in FILING_KINDS
                or e.judgment_type not in JUDGMENT_TYPES):  # fmt: skip
            raise ValueError(f"{path}: {pattern!r}: unknown entry_method, filing_kind or type")
        entries.append((re.compile(pattern), e))
    volume, number = (int(x) for x in d["oldest_issue"])
    return WayneConfig(
        source_id=str(d["source_id"]), county=str(d["county"]), fips=str(d["fips"]),
        slug=str(d["slug"]), oldest_issue=(volume, number), entries=tuple(entries),
        natures={letters(n): n for n in d["natures"]}, terms=d["terms"],
    )  # fmt: skip


# -- reading an issue ----------------------------------------------------------------------
def day(text: str) -> str | None:
    """'7/0l/2019' -> '2019-07-01'; None for a day that does not exist."""
    month, dom, year = (int(x) for x in re.sub("[^0-9l/]", "", text).replace("l", "1").split("/"))
    try:
        return date(year, month, dom).isoformat()
    except ValueError:
        return None


def money(text: str | None) -> str | None:
    """The amount as printed; a dash and zero are no amount."""
    digits = re.sub(r"[^\d.]", "", text or "")
    return digits if digits and Decimal(digits) else None


def read_issue(lines: Sequence[tuple[float, str]], cfg: WayneConfig) -> dict[str, Any]:
    """The rows of both tables of one issue, from its lines (x of the first glyph, text)."""
    judgments: list[dict[str, Any]] = []
    actions: list[dict[str, Any]] = []
    unread = 0
    table = nature = ""
    last: dict[str, Any] | None = None
    for x, text in lines:
        if _JUDGMENT_HEAD.match(text):
            table, last = "judgments", None
        elif _CIVIL_HEAD.match(text):
            table, last = "actions", None
        elif _END.fullmatch(text):
            table, last = "", None
        elif not table or _FURNITURE.search(text):
            continue
        elif _NUMBER.match(text):
            # A row says which table it is of: only the civil actions give a party's side.
            m = _CIVIL_ROW.fullmatch(text)
            action = m is not None and (table == "actions" or m["role"].upper().startswith(_SIDES))
            if not action:
                m = _JUDGMENT_ROW.fullmatch(text)
            on = day(m["day"]) if m else None
            if m is None or on is None:
                unread, last = unread + 1, None
                continue
            last = {"number": m["number"], "name": m["name"].strip(), "day": on}
            if not action:
                last |= {"kind": m["kind"].strip(" .\u00b7"), "amount": money(m["amount"])}
                judgments.append(last)
            else:
                last |= {"role": m["role"].upper(), "nature": nature}
                actions.append(last)
        elif known := cfg.natures.get(letters(text)):
            nature, last = known, None
        elif last is not None and 70 <= x <= 95:
            last["name"] += f" {text}"  # a name that runs on to the next line
        else:
            last = None
    return {"judgments": judgments, "actions": actions, "unread": unread}


def issue_lines(pdf: bytes) -> list[tuple[float, str]]:
    with pdf_engine("pdfminer"):
        lines = pdf_lines(pdf)
    out = []
    for _, runs in lines:
        printed = [r for r in runs if r.text.strip()]
        if text := join_runs(printed):
            out.append((printed[0].x, text))
    return out


class WayneJournal(JournalSite):
    source_id: ClassVar[str] = "pa.wayne.civil_judgments"
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = ("name",)
    config: ClassVar[WayneConfig] = load_config()

    def partitions(self) -> Iterator[dict[str, str]]:
        yield {"issues": "all"}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: issues 'all', or (fixtures) one issue's title with limit, rows per table."""
        p = request.params
        titles = list(self.issues()) if p["issues"] == "all" else [p["issues"]]
        issues: list[dict[str, Any]] = []
        for title in titles:
            try:
                url = self.pdf_url(title)
            except NotPosted:
                issues.append({"issue": title, "pdf": None, "not_posted": True, "judgments": [],
                               "actions": [], "unread": 0})  # fmt: skip
                continue
            body = read_issue(issue_lines(self._get(url)), self.config)
            rows = len(body["judgments"]) + len(body["actions"])
            if body["unread"] > max(MAX_UNREAD * (rows + body["unread"]), 1):
                raise ValueError(f"{self.source_id}: {title}: {body['unread']} rows unread, "
                                 f"{rows} read")  # fmt: skip
            if limit := p.get("limit"):
                body |= {k: body[k][: int(limit)] for k in ("judgments", "actions")}
            issues.append({"issue": title, "pdf": url, **body})
        # A few issues are put up without the tables; most must have them.
        if sum(bool(i["judgments"]) for i in issues) < 0.8 * len(issues):
            raise ValueError(f"{self.source_id}: too few issues with a judgments table")
        url = self.index_url(1) + ("" if p["issues"] == "all" else f"#issue={p['issues']}")
        content = canonical_json({"issues": issues})
        return Fetched(self.source_id, url, self.client.now(), 200, content, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for issue in data["issues"]:
            for row in (*issue["judgments"], *issue["actions"]):
                row["name"] = pseudonym("name", row["name"])
        return canonical_json(data)

    # -- normalize ------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        judgments: dict[str, list[dict[str, Any]]] = {}
        actions: dict[str, list[dict[str, Any]]] = {}
        for issue in json.loads(fetched.content)["issues"]:
            if issue.get("not_posted"):
                yield from not_posted_rows(
                    fetched, self.config.fips, issue["issue"], "docket_entry"
                )
            for table, rows in ((judgments, issue["judgments"]), (actions, issue["actions"])):
                for row in rows:
                    kept = table.setdefault(row["number"], [])
                    if row not in kept:  # an issue reprints some rows of the one before
                        kept.append(row)
            if issue["unread"]:
                said = {"issue": issue["issue"], "rows": issue["unread"]}
                ctx = RecordContext(fetched, self.config.fips, f"issue-{issue['issue']}",
                                    "journal_issue", said)  # fmt: skip
                yield ctx.source_record()
                yield ctx.fact("data_issue", issue_code="row_unreadable",
                               target_table="docket_entry", detail=said)  # fmt: skip
        for number in sorted({*judgments, *actions}):
            yield from self._case(fetched, number, judgments.get(number, []),
                                  actions.get(number, []))  # fmt: skip

    def _party(self, uid: str, name: str) -> str:
        return stable_id(self.source_id, uid, clean(name))

    def _case(
        self,
        fetched: Fetched,
        number: str,
        docket: list[dict[str, Any]],
        actions: list[dict[str, Any]],
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date().isoformat()
        uid = f"pa.wayne:{number}"
        ctx = RecordContext(fetched, cfg.fips, number, "journal_entry",
                            {"number": number, "docket": docket, "actions": actions})  # fmt: skip
        yield ctx.source_record()
        late = [r for r in (*docket, *actions) if r["day"] > today]
        if late:
            yield ctx.fact("data_issue", issue_code="dated_after_retrieval",
                           target_table="docket_entry", detail={"number": number})  # fmt: skip
        docket = [r for r in docket if r["day"] <= today]
        actions = [r for r in actions if r["day"] <= today]
        first_kind = docket[0]["kind"] if docket else None
        yield ctx.fact(
            "court_case", case_uid=uid, court_id="pa.wayne.ccp", case_number_raw=number,
            case_number_norm=number, case_type="CIVIL ACTION" if actions else first_kind,
            nature_of_suit=next((r["nature"] for r in actions if r["nature"]), None),
            filed_on=date.fromisoformat(min(r["day"] for r in actions)) if actions else None,
            closed_on=None, status=None,
        )  # fmt: skip
        roles = {(self._role(r["role"]), clean(r["name"])): r["name"] for r in actions}
        entered = [(r, e) for r in docket if (e := cfg.entry(r["kind"])) is not None]
        for kind in sorted({r["kind"] for r in docket} - {r["kind"] for r, _ in entered}):
            yield ctx.fact("data_issue", issue_code="case_category_unmapped",
                           target_table="docket_entry",
                           detail={"case_uid": uid, "category": kind})  # fmt: skip
        owed = [(r, e) for r, e in entered if not e.event and not e.ignore]
        for r in docket:
            named = clean(r["name"])
            mine = [e for o, e in owed if o is r]
            if mine and r["amount"] and not mine[0].in_rem:
                roles.setdefault(("debtor", named), r["name"])
            elif not any(n == named for _, n in roles):
                roles[("defendant" if mine else "other", named)] = r["name"]
        done: set[str] = set()
        for (role, named), name in sorted(roles.items()):
            if not named or (role == "other" and ("debtor", named) in roles):
                continue
            party_id = self._party(uid, name)
            if party_id not in done:
                done.add(party_id)
                nc = classify(name)
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
            yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
        said = {(r["day"], " ".join(x for x in (r["kind"], r["amount"]) if x)) for r in docket}
        for on, text in sorted(said):
            yield ctx.fact("docket_entry", case_uid=uid, entry_no=None,
                           entry_date=date.fromisoformat(on), text=text)  # fmt: skip
        plaintiffs = sorted({n for r, n in roles if r == "plaintiff" and n})
        yield from self._judgments(ctx, uid, owed, plaintiffs,
                                   [(r, e) for r, e in entered if e.event])  # fmt: skip

    @staticmethod
    def _role(printed: str) -> str:
        if printed.startswith(("PLAIN", "PETIT")):
            return "plaintiff"
        if printed.startswith(("DEF", "DEP", "RESPOND")):
            return "defendant"
        return "other"

    def _judgments(
        self,
        ctx: RecordContext,
        uid: str,
        owed: list[tuple[dict[str, Any], Entry]],
        plaintiffs: list[str],
        events: list[tuple[dict[str, Any], Entry]],
    ) -> Iterator[NormalizedRow]:
        groups: dict[tuple[str, str], list[tuple[dict[str, Any], Entry]]] = {}
        for r, e in sorted(owed, key=lambda p: (p[0]["day"], p[0]["amount"] or "")):
            groups.setdefault((r["day"], r["amount"] or ""), []).append((r, e))
        made: list[tuple[str, str, str, set[str]]] = []
        for i, ((on, amount), rows) in enumerate(groups.items(), 1):
            jid, e, entered = f"{uid}:J{i}", rows[0][1], date.fromisoformat(on)
            debtors = {clean(r["name"]) for r, _ in rows} - {""}
            made.append((jid, on, amount, debtors))
            yield from self._judgment(ctx, uid, jid, entered, amount, e, debtors, plaintiffs)
        seen: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r, e in events:
            seen.setdefault((e.event, r["day"]), []).append(r)
        for (event, on), named in sorted(seen.items()):
            printed = next((r["amount"] for r in named if r["amount"]), None)
            before = [j for j in made if j[1] <= on]
            same = [j for j in before if printed and j[2] == printed]
            fits = same if len(same) == 1 else before
            if len(fits) != 1:
                if fits:
                    yield ctx.fact("data_issue", issue_code="event_of_several_judgments",
                                   target_table="judgment_event",
                                   detail={"case_uid": uid, "event": event, "on": on,
                                           "judgments": len(fits)})  # fmt: skip
                continue
            jid, _, _, debtors = fits[0]
            missing = debtors - {clean(r["name"]) for r in named}
            if missing and event in ("satisfied", "vacated"):
                yield ctx.fact("data_issue", issue_code=f"judgment_{event}_for_some",
                               target_table="judgment_event",
                               detail={"judgment_uid": jid, "on": on, "debtors": len(debtors),
                                       "not_named": len(missing)})  # fmt: skip
                continue
            yield ctx.fact("judgment_event", judgment_uid=jid, event=event,
                           event_date=date.fromisoformat(on),
                           amount=Decimal(printed) if printed else None)  # fmt: skip

    def _judgment(
        self,
        ctx: RecordContext,
        uid: str,
        jid: str,
        entered: date,
        amount: str,
        e: Entry,
        debtors: set[str],
        plaintiffs: list[str],
    ) -> Iterator[NormalizedRow]:
        # Without an amount it is not a judgment for money as far as the print says.
        kind = e.judgment_type if amount and not e.in_rem else "other"
        yield ctx.fact(
            "judgment", judgment_uid=jid, case_uid=uid, entered_on=entered,
            principal=Decimal(amount) if amount else None, interest=None, costs=None, rate=None,
            judgment_type=kind, lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=jid, entry_method=e.entry_method,
            court_level=e.court_level, service_method=None, served_on=None,
            defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
            vacate_result=None, appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        for name in sorted(debtors):
            yield ctx.fact("judgment_obligor", judgment_uid=jid, party_id=self._party(uid, name),
                           role="principal", liability="unknown", liable_amount=None)  # fmt: skip
        for name in plaintiffs:
            if name in debtors:
                continue
            yield ctx.fact(
                "claim_holder", claim_uid=jid, claim_kind="judgment",
                holder_party_id=self._party(uid, name), holder_type="original_creditor",
                held_from=entered, via="original", via_uid=None, attorney_party_id=None,
            )  # fmt: skip
        yield ctx.fact(
            "judgment_lien_filing", judgment_uid=jid, county_fips=self.config.fips, venue="court",
            filing_kind=e.filing_kind, filed_on=entered, instrument_uid=None,
            index_reference=f"{self.config.county} County Prothonotary {uid.split(':', 1)[1]}",
        )  # fmt: skip
