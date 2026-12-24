"""Carbon County (PA) Law Journal on palegalads.org: mortgages recorded, by borrower.

The Carbon County Bar Association's weekly journal ends some issues with a list headed MORTGAGES
(same site and requests as legal_journal.py):

    'The name of the mortgagor appears first, followed by mortgagee, location of property, amount
    of the mortgage, and date of recording.'
    DOE, JANE A., Example Savings Bk., E. Penn, $95,000.00, 02/18/26

One partition per issue; most issues have no list and give no rows. The weekly refresh is a poll of
the newest issues, stored rows dropped.

What the print does not say, and how it is read:
  - No recording number, book or page of the recorder is printed. The instrument cites where it
    was read instead: book_type 'law_journal', book the issue, page the PDF's page.
  - The borrower is in capitals, a person as 'SURNAME, GIVEN'; what follows, up to the last comma
    before the amount, is the lender. Only the first borrower is printed. Lender and municipality
    are abbreviated by the journal ('Bk.', 'Penn For.') and stored as printed.
  - No parcel is printed, only the municipality (legal_desc_raw), so a mortgage here is tied to a
    person by name, never to a parcel. Satisfactions are not printed: a mortgage in this source may
    have been paid.

Rows per entry: instrument (MORTGAGE, principal_amount), party and instrument_party (borrower,
lender). An issue where more than one entry in ten cannot be read raises.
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
from equity.adapters.pa.legal_journal import (
    JournalSite,
    NotPosted,
    issue_links,
    join_runs,
    not_posted_rows,
)
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import Text, pdf_engine
from equity.adapters.recorder_platform import party_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify
from equity.schema.ids import stable_id

CONFIG = CONFIG_DIR / "recorders" / "pa.carbon.journal_mortgages.yaml"
MAX_UNREAD = 0.10
POLL_ISSUES = 4

_ENTRY = re.compile(
    r"(?P<parties>.+?),? ?\$ ?(?P<amount>\d[\d,.-]*?\.\d\d),? ?"
    r"(?P<month>\d\d)/ ?-?(?P<day>\d\d)/ ?-?(?P<year>\d\d)\.?"
)
_CAPS = re.compile(r"(?:(?:Mc|Mac|De|Di|Le|La|Van|Von|O')(?=[A-Z]{2}))?[^a-z]*[A-Z][^a-z]*")
_SUFFIX = re.compile(r"(?:JR|SR|II|III|IV|V)\.?", re.I)
_ORG_TAIL = re.compile(r"(?:LLC|L\.L\.C|INC|LP|L\.P|LTD|CORP|CO)\.?", re.I)


@dataclass(frozen=True)
class CarbonConfig:
    source_id: str
    fips: str
    slug: str
    first_day: date
    column_split: float
    entry_edges: tuple[float, float]
    terms: Mapping[str, Any]
    oldest_issue: tuple[int, int] = (0, 0)  # the titles number volumes in Roman: none is skipped


def load_config(path: Path = CONFIG) -> CarbonConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    left, right = (float(x) for x in d["entry_edges"])
    return CarbonConfig(
        source_id=str(d["source_id"]), fips=str(d["county"]), slug=str(d["slug"]),
        first_day=d["first_day"], column_split=float(d["column_split"]),
        entry_edges=(left, right), terms=d["terms"],
    )  # fmt: skip


def split_parties(text: str) -> tuple[str, str, str] | None:
    """'DOE, JANE, JR., Example Bk., E. Penn' -> (borrower, lender, municipality)."""
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if len(parts) < 3 or not _CAPS.fullmatch(parts[0]):
        return None
    n = 1
    if _ORG_TAIL.fullmatch(parts[1]):
        n = 2
    elif classify(parts[0]).party_kind != "org" and _CAPS.fullmatch(parts[1]):
        n = 2
        while n < len(parts) and _SUFFIX.fullmatch(parts[n]):
            n += 1
    if len(parts) < n + 2:
        return None
    return ", ".join(parts[:n]), ", ".join(parts[n:-1]), parts[-1]


def run_on(text: str, more: str) -> str:
    """A line and the next: a word or number broken by a hyphen is one again ('Mort-' 'gage',
    '$60,-' '000.00'); between capitals the hyphen may be a double name's and stays."""
    if text.endswith("-"):
        return (text[:-1] if re.match(r"[a-z0-9.]", more) else text) + more
    return f"{text} {more}"


def read_mortgages(
    lines: Sequence[tuple[int, float, str]], edges: tuple[float, float]
) -> dict[str, Any]:
    """The list of one issue from its lines (PDF page, x of the first glyph, text), each page's
    left column before its right. An entry's further lines are indented."""
    head = next((i for i, (_, _, t) in enumerate(lines) if t == "MORTGAGES"), None)
    # The paragraph under the heading ends '... and date of recording.'
    start = next((i for i, (_, _, t) in enumerate(lines) if head is not None and i > head
                  and t.endswith("recording.")), None)  # fmt: skip
    if head is not None and start is None:
        raise ValueError("the MORTGAGES list does not open as it did")
    raw: list[tuple[int, str]] = []
    closed = 0  # entries read when text first followed a finished one
    for page, x, text in lines[start + 1 :] if start is not None else ():
        if not any(-3 <= x - e <= 15 for e in edges):
            if re.search(r"[A-Z]{3}", text) and text.isupper() and "JOURNAL" not in text:
                break  # the centered heading of what comes after the list
            continue  # the page's number, a rule, its running head
        if any(abs(x - e) <= 3 for e in edges):
            raw.append((page, text))
        elif raw and _ENTRY.fullmatch(raw[-1][1]):
            closed = closed or len(raw)
        elif raw:
            raw[-1] = (raw[-1][0], run_on(raw[-1][1], text))
    # An opinion can follow the list with no heading between (Vol. XX No. 11).
    if closed and not any(_ENTRY.fullmatch(text) for _, text in raw[closed:]):
        raw = raw[:closed]
    entries, unread = [], 0
    for page, text in raw:
        m = _ENTRY.fullmatch(text)
        sides = split_parties(m["parties"]) if m else None
        try:
            on = date(2000 + int(m["year"]), int(m["month"]), int(m["day"])) if m else None
        except ValueError:
            on = None
        if m is None or sides is None or on is None:
            unread += 1
            continue
        borrower, lender, place = sides
        amount = Decimal(re.sub(r"[^\d.]", "", m["amount"]))
        entries.append({"page": page, "borrower": borrower, "lender": lender, "place": place,
                        "amount": str(amount), "recorded": on.isoformat()})  # fmt: skip
    # The heading and its paragraph with nothing under them (Vol. XXII No. 16).
    empty = {"list_empty": True} if start is not None and not raw else {}
    return {"entries": entries, "unread": unread, **empty}


def page_lines(pdf: bytes, split: float) -> list[tuple[int, float, str]]:
    with pdf_engine("pdfminer"):
        lines = pdf_lines(pdf)
    pages: dict[int, list[list[Text]]] = {}
    for page, runs in lines:
        pages.setdefault(page, []).append([r for r in runs if r.text.strip()])
    out = []
    for page, rows in sorted(pages.items()):
        for right in (False, True):
            for runs in rows:
                side = [r for r in runs if (r.x >= split) == right]
                if text := join_runs(side):
                    out.append((page, side[0].x, text))
    return out


class CarbonJournalMortgages(JournalSite):
    source_id: ClassVar[str] = "pa.carbon.journal_mortgages"
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = ("borrower", "lender")
    append_polls: ClassVar[bool] = True
    config: ClassVar[CarbonConfig] = load_config()

    def source_row(self) -> Mapping[str, Any]:
        return {**super().source_row(), "kind": "recorder"}

    def partitions(self) -> Iterator[dict[str, str]]:
        for issue in self.issues():
            yield {"issue": issue}

    def read_issue(self, issue: str) -> dict[str, Any]:
        cfg = self.config
        try:
            _, pdf = self._pdf(issue)
        except NotPosted:
            return {"issue": issue, "entries": [], "unread": 0, "not_posted": True}
        body = read_mortgages(page_lines(pdf, cfg.column_split), cfg.entry_edges)
        total = len(body["entries"]) + body["unread"]
        if body["unread"] > max(MAX_UNREAD * total, 2):
            raise ValueError(f"{self.source_id}: {issue}: {body['unread']} of {total} entries "
                             "could not be read")  # fmt: skip
        return {"issue": issue, **body}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: issue, or poll (a refresh: the newest POLL_ISSUES issues); limit (fixtures)."""
        p = request.params
        url = self.index_url(1)
        if "poll" in p:
            titles = issue_links(self._page(url), self.config.slug)[:POLL_ISSUES]
            if not titles:
                raise RuntimeError(f"{self.source_id}: the index lists no issues")
        else:
            titles = [p["issue"]]
            url += f"/{p['issue']}"
        issues = [self.read_issue(t) for t in titles]
        if limit := p.get("limit"):
            issues = [{**i, "entries": i["entries"][: int(limit)]} for i in issues]
        content = canonical_json({"issues": issues})
        return Fetched(self.source_id, url, self.client.now(), 200, content, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for e in (e for issue in data["issues"] for e in issue["entries"]):
            for side in ("borrower", "lender"):
                e[side] = pseudonym("name", e[side])
        return canonical_json(data)

    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        done: set[str] = set()
        for issue in json.loads(fetched.content)["issues"]:
            if issue.get("not_posted"):
                yield from not_posted_rows(fetched, cfg.fips, issue["issue"], "instrument")
            if issue.get("list_empty"):
                yield from not_posted_rows(fetched, cfg.fips, issue["issue"], "instrument",
                                           "issue_list_empty")  # fmt: skip
            if issue["unread"]:
                said = {"issue": issue["issue"], "rows": issue["unread"]}
                ctx = RecordContext(fetched, cfg.fips, f"issue-{issue['issue']}",
                                    "journal_issue", said)  # fmt: skip
                yield ctx.source_record()
                yield ctx.fact("data_issue", issue_code="row_unreadable",
                               target_table="instrument", detail=said)  # fmt: skip
            for e in issue["entries"]:
                on = date.fromisoformat(e["recorded"])
                if on < cfg.first_day:
                    continue
                key = stable_id(e["recorded"], e["borrower"], e["lender"], e["place"], e["amount"])
                if key in done:
                    continue
                done.add(key)
                yield from self._mortgage(fetched, today, issue["issue"], key, on, e)

    def _mortgage(self, fetched: Fetched, today: date, issue: str, key: str, on: date,
                  e: Mapping[str, Any]) -> Iterator[NormalizedRow]:  # fmt: skip
        ctx = RecordContext(fetched, self.config.fips, key, "journal_entry", dict(e))
        yield ctx.source_record()
        if on > today:
            yield ctx.fact("data_issue", issue_code="recorded_after_retrieval",
                           target_table="instrument", detail={"on": e["recorded"]})  # fmt: skip
            return
        uid = f"{self.source_id}:{key}"
        amount = Decimal(e["amount"])
        yield ctx.fact(
            "instrument", instrument_uid=uid, instrument_number=None, book_type="law_journal",
            book=issue.replace("-", " "), page=str(e["page"]), doc_type_raw="MORTGAGE",
            doc_type="MORTGAGE", recorded_on=on, recorded_seq=None, executed_on=None,
            consideration=None, principal_amount=amount or None, max_secured_amount=None,
            maturity_date=None, amount_source="index" if amount else None,
            legal_desc_raw=e["place"],
        )  # fmt: skip
        yield from party_rows(
            ctx, self.source_id, key, uid,
            (("grantor", "borrower", [e["borrower"]]), ("grantee", "lender", [e["lender"]])),
            frozenset(),
        )  # fmt: skip
