"""Wayne County (PA) Legal Journal on palegalads.org: mortgages and deeds recorded.

The same weekly issues wayne_journal.py reads the judgments from, one partition per issue. The
recorder's list 'MORTGAGES & DEEDS / RECORDED FROM <day> TO <day>' prints, in two columns:

    Information: 250,000.00              Consideration: $250,000.00
    Mortgagor: Doe, Jane                 Mortgagee: Example Bank
           2 - Doe, John                        2 - Mortgage Electronic Registration
                                                    Systems
    Locations: Tax Map                   Municipality
           1 - 07-0-0205-0026-0003-      Damascus Township

What the print does not say, and how it is read:
  - The recording day. Only the period is printed, a week or so, so recorded_on is its last day:
    the real day is up to a week earlier. source_record keeps the period.
  - No recording number, book or page of the recorder. The instrument cites where it was read:
    book_type 'law_journal', book the issue, page the PDF's page.
  - 'Consideration' is the price on a deed and the principal on a mortgage. 'Information' repeats
    a mortgage's amount and names a deed's lot, which goes to legal_desc_raw with the place.
  - A name printed twice ('Example Holdings LLC' and '2 - Example Holdings L L C') is one party.
  - The tax map numbers are printed since October 2026 only ('N/A' before): an older entry has
    the municipality and, on some deeds, the lot.
  - The kind of deed is not printed (a tax claim bureau's deed shows by its grantor).
  - Satisfactions are not printed: a mortgage in this source may have been paid.

Some issues have no list, are not posted, or are another county's journal put up by mistake: each
is a data_issue (issue_without_list, issue_not_posted, issue_of_another_county). An entry whose
sides do not read is counted ('row_unreadable'); an issue with more than one in twenty, or without
a period near its own date, raises.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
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
from equity.adapters.pdf_table import pdf_engine
from equity.adapters.recorder_platform import party_rows
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import norm_parcel_id
from equity.config import CONFIG_DIR
from equity.schema.ids import stable_id

CONFIG = CONFIG_DIR / "recorders" / "pa.wayne.journal_deeds.yaml"
POLL_ISSUES = 4  # a refresh reads the newest issues, against a skipped week
MAX_UNREAD = 0.05

_DAY = r"([A-Z]+ \d{1,2}, ?\d{4})"
_PERIOD = re.compile(rf"RECORDED FROM {_DAY} TO {_DAY}", re.I)
_ISSUE_DAY = re.compile(r"\b([A-Z][a-z]+ \d{1,2}, \d{4})\b")
_VOLUME = re.compile(r"Vol\. ?\d+, ?No")
_FURNITURE = re.compile(
    r"Vol\. ?\d+, ?No|^For further information|office at 570-"
    r"|^\d{1,3}$|^[A-Z][a-z]+ \d{1,2}, \d{4}( ?•)?$|^[\s•]+$"
)
_LABEL = re.compile(
    r"(?P<label>Information|Consideration|Mortgagor|Mortgagee|Grantor|Grantee|Locations):\s*(?P<text>.*)"
)
_RUN_IN = re.compile(r"(\w+:.*\S) ?((?:Consideration|Mortgagee|Grantee|Municipality)\b.*)")
_NEXT = re.compile(r"(?:\d{1,2}|\?) ?[-·] ?(?P<text>.*)")
# '$101.600.00' is printed for '$101,600.00' at times.
_MONEY = re.compile(r"\$? ?(\d+|\d{1,3}(?:[.,]\d{3})+)(?:\.(\d\d))?")
_PARCEL = re.compile(r"\d\d-\d-\d{4}-\d{4}(?:-[0-9A-Z]{4})?(?:-[0-9A-Z]{1,4})?")


@dataclass(frozen=True)
class RecordingsConfig:
    source_id: str
    fips: str
    slug: str
    oldest_issue: tuple[int, int]
    column_split: float
    terms: Mapping[str, Any]


def load_config(path: Path = CONFIG) -> RecordingsConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    volume, number = d["oldest_issue"]
    return RecordingsConfig(
        source_id=str(d["source_id"]), fips=str(d["county"]), slug=str(d["slug"]),
        oldest_issue=(int(volume), int(number)), column_split=float(d["column_split"]),
        terms=d["terms"],
    )  # fmt: skip


@dataclass
class _Entry:
    kind: str
    page: int
    fields: dict[str, list[str]] = field(default_factory=dict)
    # The label each column is under, so that a further line goes to the right one.
    under: dict[bool, str] = field(default_factory=dict)

    def add(self, right: bool, text: str) -> bool:
        """One column's text of a line; False when nothing says what it is."""
        if m := _LABEL.fullmatch(text):
            self.under[right] = m["label"]
            self.fields[m["label"]] = [] if m["label"] == "Locations" else [m["text"]]
            return True
        if right and self.under.get(False) == "Locations" and self.under.get(True) != "Places":
            self.under[True] = "Places"  # the heading 'Municipality'
            self.fields["Places"] = []
            return True
        items = self.fields.get(self.under.get(right, ""))
        if items is None:
            return False
        if (m := _NEXT.fullmatch(text)) and self.under[right] != "Places":
            items.append(m["text"])
        elif self.under[right] == "Places" or not items:
            items.append(text)
        else:
            items[-1] = f"{items[-1]} {text}"
        return True


def rows_of(pdf: bytes, split: float) -> list[tuple[int, float, str]]:
    """(page, x, text) of the PDF's lines in reading order, each line's left column first."""
    with pdf_engine("pdfminer"):
        lines = pdf_lines(pdf)
    out = []
    for page, runs in lines:
        shown = [r for r in runs if r.text.strip()]
        for right in (False, True):
            side = [r for r in shown if (r.x >= split) == right]
            text = join_runs(side)
            # A long name on the left runs into the label of the right column.
            if not right and (m := _RUN_IN.fullmatch(text)):
                out += [(page, side[0].x, m[1]), (page, split, m[2])]
            elif text:
                out.append((page, side[0].x, text))
    return out


def day(text: str) -> date:
    return datetime.strptime(" ".join(text.replace(",", ", ").split()).title(), "%B %d, %Y").date()  # noqa: DTZ007 (a day)


def recorded_period(lines: Sequence[tuple[int, float, str]]) -> tuple[date, date, bool]:
    """(first day, last day, whether a misprinted year was put right) of the issue's list. The
    period ends within two months before the issue's own date."""
    m = next((m for _, _, t in lines if (m := _PERIOD.search(t))), None)
    if m is None:
        raise ValueError("no recording period")
    first, last = day(m[1]), day(m[2])
    issued = next((day(i[1]) for _, _, t in lines
                   if _VOLUME.search(t) and (i := _ISSUE_DAY.search(t))), None)  # fmt: skip
    if issued is None:
        raise ValueError("no date of issue")
    for years in (0, 1, -1):
        try:
            end = last.replace(year=last.year + years)
        except ValueError:
            continue
        if timedelta(0) <= issued - end <= timedelta(days=62):
            start = first.replace(year=end.year)
            start = start if start <= end else start.replace(year=end.year - 1)
            return start, end, (start, end) != (first, last)
    raise ValueError(f"the period ends {last}, the issue is of {issued}")


def names(items: Sequence[str]) -> list[str]:
    out: dict[str, str] = {}
    for item in items:
        if name := " ".join(item.split()).strip(" ,"):
            out.setdefault(re.sub(r"[^A-Z0-9&]", "", name.upper()), name)
    return list(out.values())


def read_entry(e: _Entry) -> dict[str, Any] | None:
    sides = ("Mortgagor", "Mortgagee") if e.kind == "MORTGAGE" else ("Grantor", "Grantee")
    out, into = (names(e.fields.get(s, ())) for s in sides)
    price = " ".join(e.fields.get("Consideration", ())).split()
    # Vol. 14 No. 16 prints a price twice, side by side.
    money = _MONEY.fullmatch(" ".join(price[:1] if len(set(price)) == 1 else price))
    if not out or not into or money is None:
        return None
    printed = [re.sub(r"\s", "", x).replace("·", "-").strip("-.") for x in
               e.fields.get("Locations", ())]  # fmt: skip
    parcels = [x for x in dict.fromkeys(printed) if _PARCEL.fullmatch(x)]
    # 'N/A' in many prints of it; anything else with a number in it is one that did not read.
    odd = [x for x in printed if x not in parcels and re.search(r"\d{3}", x)]
    about = " ".join(" ".join(e.fields.get("Information", ())).split())
    return {
        "kind": e.kind, "page": e.page, "out": out, "into": into,
        "amount": f"{re.sub('[.,]', '', money[1])}.{money[2] or '00'}",
        "parcels": parcels, "odd_parcels": odd,
        "places": list(dict.fromkeys(e.fields.get("Places", ()))),
        "information": about if re.search("[A-Za-z]", about) else "",
    }  # fmt: skip


def read_recordings(lines: Sequence[tuple[int, float, str]], split: float) -> dict[str, Any]:
    """The mortgages and deeds of one issue from its lines (PDF page, x of the first glyph, text),
    each line's left column before its right."""
    if not any(_PERIOD.search(t) or t.startswith("Consideration:") for _, _, t in lines):
        return {"entries": [], "unread": 0, "missing": "issue_without_list"}
    first, last, misprinted = recorded_period(lines)
    start = next(i for i, (_, _, t) in enumerate(lines) if _PERIOD.search(t))
    found: list[_Entry] = []
    kind = ""
    stray = 0
    for page, x, text in lines[start + 1 :]:
        if text in ("MORTGAGES", "DEEDS"):
            kind = text[:-1]
        elif not kind or _FURNITURE.search(text) or "JOURNALOF" in re.sub(r"\s", "", text).upper():
            continue
        elif x < split and text.startswith("Information:"):
            found.append(_Entry(kind, page))
            found[-1].add(False, text)
        elif x < 60 and text.isupper() and "." not in text and not _LABEL.match(text) and (
            not found or found[-1].under.get(False) != "Information"
        ):  # fmt: skip
            break  # the heading of what comes after the list
        elif not found or not found[-1].add(x >= split, text):
            stray += 1
    entries = [read_entry(e) for e in found]
    return {
        "recorded": [first.isoformat(), last.isoformat()], "misprinted": misprinted,
        "entries": [e for e in entries if e], "unread": sum(e is None for e in entries) + stray,
    }  # fmt: skip


class WayneRecordings(JournalSite):
    source_id: ClassVar[str] = "pa.wayne.journal_deeds"
    adapter_version: ClassVar[str] = "1"
    pii_fields: ClassVar[tuple[str, ...]] = ("out", "into")
    append_polls: ClassVar[bool] = True
    config: ClassVar[RecordingsConfig] = load_config()

    def source_row(self) -> Mapping[str, Any]:
        return {**super().source_row(), "kind": "recorder"}

    def partitions(self) -> Iterator[dict[str, str]]:
        for issue in self.issues():
            yield {"issue": issue}

    def read_issue(self, issue: str) -> dict[str, Any]:
        cfg = self.config
        none: dict[str, Any] = {"issue": issue, "entries": [], "unread": 0}
        try:
            _, pdf = self._pdf(issue)
        except NotPosted:
            return {**none, "missing": "issue_not_posted"}
        lines = rows_of(pdf, cfg.column_split)
        # Vol. 14 Nos. 36 to 41 are Pike County's journal, put up here by mistake.
        rights = [t.upper() for _, _, t in lines if "©" in t and "JOURNAL" in t.upper()]
        if rights and not any("WAYNE" in t for t in rights):
            return {**none, "missing": "issue_of_another_county"}
        try:
            body = read_recordings(lines, cfg.column_split)
        except ValueError as exc:
            raise ValueError(f"{self.source_id}: {issue}: {exc}") from exc
        if "missing" in body:
            return {"issue": issue, **body}
        total = len(body["entries"]) + body["unread"]
        if not total or body["unread"] > max(MAX_UNREAD * total, 2):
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
            half = int(limit) // 2
            for i in issues:  # some of each kind
                i["entries"] = [*i["entries"][:half], *i["entries"][-half:]]
        content = canonical_json({"issues": issues})
        return Fetched(self.source_id, url, self.client.now(), 200, content, "application/json")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for e in (e for issue in data["issues"] for e in issue["entries"]):
            for side in cls.pii_fields:
                e[side] = [pseudonym("name", n) for n in e[side]]
        return canonical_json(data)

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        done: set[str] = set()
        for issue in json.loads(fetched.content)["issues"]:
            title, fips = issue["issue"], self.config.fips
            if missing := issue.get("missing"):
                yield from not_posted_rows(fetched, fips, title, "instrument", missing)
                continue
            said = {"issue": title, "recorded": issue["recorded"], "rows": issue["unread"]}
            for code in (("row_unreadable",) if issue["unread"] else ()) + (
                ("recording_year_misprinted",) if issue["misprinted"] else ()
            ):
                ctx = RecordContext(fetched, fips, f"issue-{title}-{code}", "journal_issue", said)
                yield ctx.source_record()
                yield ctx.fact("data_issue", issue_code=code, target_table="instrument",
                               detail=said)  # fmt: skip
            for e in issue["entries"]:
                key = stable_id(
                    *issue["recorded"], e["kind"], *e["out"], "/", *e["into"], "/",
                    *e["parcels"], *e["places"], e["amount"], e["information"],
                )  # fmt: skip
                if key not in done:
                    done.add(key)
                    yield from self._instrument(fetched, title, issue["recorded"], key, e)

    def _instrument(self, fetched: Fetched, issue: str, recorded: Sequence[str], key: str,
                    e: Mapping[str, Any]) -> Iterator[NormalizedRow]:  # fmt: skip
        fips = self.config.fips
        ctx = RecordContext(fetched, fips, key, "journal_entry", {**e, "recorded": recorded})
        yield ctx.source_record()
        on = date.fromisoformat(recorded[1])
        if on > fetched.retrieved_at.astimezone(UTC).date():
            yield ctx.fact("data_issue", issue_code="recorded_after_retrieval",
                           target_table="instrument", detail={"on": recorded[1]})  # fmt: skip
            return
        uid = f"{self.source_id}:{key}"
        mortgage = e["kind"] == "MORTGAGE"
        amount = Decimal(e["amount"])
        yield ctx.fact(
            "instrument", instrument_uid=uid, instrument_number=None, book_type="law_journal",
            book=issue.replace("-", " "), page=str(e["page"]), doc_type_raw=e["kind"],
            doc_type=e["kind"], recorded_on=on, recorded_seq=None, executed_on=None,
            consideration=None if mortgage else amount, principal_amount=(amount or None)
            if mortgage else None, max_secured_amount=None, maturity_date=None,
            amount_source="index" if mortgage and amount else None,
            legal_desc_raw="; ".join(x for x in (e["information"], *e["places"]) if x) or None,
        )  # fmt: skip
        roles = ("borrower", "lender") if mortgage else ("grantor", "grantee")
        yield from party_rows(
            ctx, self.source_id, key, uid,
            (("grantor", roles[0], e["out"]), ("grantee", roles[1], e["into"])), frozenset(),
        )  # fmt: skip
        for parcel in e["parcels"]:
            yield ctx.fact(
                "instrument_parcel", instrument_uid=uid,
                parcel_uid=f"{fips}-{norm_parcel_id(parcel)}",
                method="index_parcel_id", evidence={"tax_map": parcel},
            )  # fmt: skip
        if e["odd_parcels"]:
            yield ctx.fact("data_issue", issue_code="parcel_id_unreadable",
                           target_table="instrument_parcel",
                           detail={"printed": e["odd_parcels"]})  # fmt: skip
