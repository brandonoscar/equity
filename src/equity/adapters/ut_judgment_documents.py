"""Utah district court judgment documents (config/courts_state/ut.courts.judgment_documents.yaml).

The courts post, for each court day of about the last six months, a zip of the judgment papers
filed that day as PDFs, for the Second (Davis, Morgan, Weber), Third and Fourth Districts. One
partition is one zip (file=slccity/slc20261216.zip). A paper is written by the creditor's lawyer,
so there is no one layout; all have the court's stamp, a caption and a sum in words or a table:

    The Order of the Court is stated below:
    Dated: December 16, 2026                       /s/ ...
    IN THE THIRD JUDICIAL DISTRICT COURT, STATE OF UTAH
    SALT LAKE COUNTY, SALT LAKE DEPARTMENT
    EXAMPLE CREDIT LLC,
          Plaintiff,                    DEFAULT JUDGMENT
    vs.                                 Case No. 269900001
    JANE Q DOE                          Judge: ...
          Defendant.
      Principal                                  $1,000.00
      Total Judgment                             $1,250.00

How it is read:
  - Kept: civil cases only (third digit of the case number 9, debt collection, or 0, other civil).
    Domestic, criminal, probate and tax papers are counted, never stored; nor are evictions.
  - The amount is the printed total; its parts stay in the source record. Costs are apart only
    where the paper awards them on top of its sum. A total that differs
    from the sum of its printed parts is kept with a data_issue (total_not_sum_of_parts).
  - The day entered is the court's stamp, or the day of the zip when there is none.
  - A satisfaction, dismissal, renewal or other order is a docket_entry of its case. The judgment
    it is about was mostly filed on another day, so no judgment_event is written; the matcher
    joins the two by case number (equity.matching.claim_events.PAPER_EVENTS).
  - A judgment here is not a lien on land: in Utah it becomes one when recorded with the county
    recorder, which these papers do not show. No judgment_lien_filing is written.
  - Scans without text and papers whose caption or amount does not read are counted in a
    data_issue, never guessed.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.obligors import AGAINST_DEFENDANTS, obligor_rows
from equity.adapters.pa.legal_journal import join_runs
from equity.adapters.pdf_lists import pdf_lines
from equity.adapters.pdf_table import pdf_engine
from equity.adapters.rows import RecordContext, canonical_json
from equity.adapters.state_parcels import normalized_address
from equity.config import CONFIG_DIR, source_params
from equity.geo import county_by_name
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = CONFIG_DIR / "courts_state" / "ut.courts.judgment_documents.yaml"
SPLIT = 290.0  # points: the caption's right column (title, case number, judge) starts at 300
POLL_DAYS = 10  # a refresh reads the zips of the last days again: some are added to later
MAX_UNREAD = 0.25
MAX_SIDE = 16  # lines from 'vs.' to 'Defendant' in a caption
Line = tuple[str, str]  # a line's text left of SPLIT, and right of it

_ZIP = re.compile(r'href="([a-z0-9]+/[a-z0-9]+?(\d{8})\.zip)"', re.I)
_STAMP = re.compile(r"\bDated: ([A-Z][a-z]+ \d{1,2}, \d{4})")
_CASE = re.compile(r"(?<![\d-])(\d\d\d\d{6})(?![\d-])")
_VS = re.compile(r"(?:[-\u2013]*v\.?|-?vs?\.?-?|versus)(?:$|[\s,:*)]+)", re.I)
_TEXT = re.compile(
    r"\$ ?\d|\$$|judgment is (?:hereby )?(?:entered|granted)|\b\d\d:\d\d [AP]M\b", re.I
)
_ROLE = re.compile(r"\b(?:plaintiff|petitioner|defendant|respondent)", re.I)
_COURT = re.compile(
    r"DISTRICT COURT(?! CLERK| JUDGE)|\bCOUNTY\b|DEPARTMENT|STATE OF UTAH|^_{5}|^[-*=]{5}"
    r"|\d{3}[.-]\d{4}$",
    re.I,
)
_COUNTY = re.compile(r"\b(SALT LAKE|[A-Z]+) COUNTY\b|\bCOUNTY OF (SALT LAKE|[A-Z]+)")
# What a typewriter-style caption prints on the same line, right of a name.
_ASIDE = re.compile(
    r"\s*[*)|:§]*\s*\b(?:(?:\[?PROPOSED\]?|DEFAULT|SATISFACTION|PARTIAL|AMENDED|RENEWED|STIPULATED"
    r"|CONSENT|FINAL|SUMMARY|ORDER|JUDGMENT|ABSTRACT|FULL)\b[A-Z &]*"
    r"|(?:Civil|Case|Judge|Hon|Tier|Debt Collection)\b[ .:#].*)$|\s*[*)|:§]+\s*$",
)
_ASIDE_NO = re.compile(
    r"\s*(?:CIVIL|CASE|JUDGE|Civil|Case)\s*(?:NO|No|NUMBER|#|:).*$|\s*JUDGE:?\s.*$"
)
_ORG = (
    r"(?:corporation|corp|limited liability (?:company|partnership|co)|limited partnership"
    r"|general partnership|partnership|company|national (?:banking )?association|llc|inc|lp"
    r"|business entity|professional corporation|trust|bank|credit union|nonprofit[a-z ]*"
    r"|debt collection (?:company|agency|co)|collection agency|sole proprietorship|d/?b/?a)"
)
# ', a Utah limited liability company,' and ', an individual,' end a name.
_WHAT = re.compile(
    r",?\s*\b(?:an? |each an? |both )"
    rf"(?:individuals?|married[a-z ]*|(?:[A-Za-z-]+ ){{0,4}}{_ORG})\b"
    r"\.?|,?\s*\bindividually(?: and [a-z ]+)?|,?\s*\bet\.? ?al\b\.?",
    re.I,
)
_ALIAS = re.compile(
    r",?\s*\(?\b(?:d/?b/?a|a/?k/?a|f/?k/?a|n/?k/?a|dba|aka|fka|as (?:assignee|successor|servicer"
    r"|trustee|agent)|doing business as|assignee of|successor|on behalf of)\b.*", re.I)  # fmt: skip
_DOES = re.compile(
    r"\b(?:john|jane|roe|doe)\b.*\b(?:does?|roes?)\b.*(?:\d|\b[ivx]+\b)|^does? ?\d", re.I
)
_ORG_END = re.compile(
    r"\b(LLC|INC|LP|LTD|LLP|CORP|L\.L\.C|CO)\.?(?:,?\s+and\s+|,\s+(?=\S+ ))", re.I
)
_STREET = re.compile(r"(?:\d+[A-Z]?(?:-\d+)? \S|P\.? ?O\.? ?(?:BOX|DRAWER)|HC \d)", re.I)
_CITY = re.compile(
    r"(?P<city>[A-Z][A-Z .'-]+?),? +(?P<state>[A-Z]{2}|UTAH) +(?P<zip>\d{5})(?:-\d{4})?,?", re.I
)

_CITY_IN = re.compile(r"\b(?:UT|Utah),? \d{5}\b", re.I)

_MONEY = r"\$? ?(\(?-?\$? ?\(?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d\d)\)?"
_ITEM = re.compile(rf"(?P<label>[A-Za-z(+-].*?)[\s:.=_$<>-]*{_MONEY}[>)]*\*?")
_ITEM_FIRST = re.compile(rf"{_MONEY}[\s:.=_-]+(?P<label>[A-Za-z(].{{2,60}})")
_TOTAL = re.compile(
    r"^(?:=\s*)?(?:grand |current |new |net )?(?:total\b(?! accrued| costs?\b| interest| attorney"
    r"| payments?| credits?| fees?| principal)|judgment (?:total|amount)|amount of judgment)",
    re.I)  # fmt: skip
_AMOUNT = r"\$ ?((?:\d{1,3}(?:,\d{3})+|\d+)\.\d\d)"
_SAID_TOTAL = re.compile(
    r"(?:\btotal judgment(?: amount)?(?: in this (?:action|matter|case))?(?: of| is|:)?|\btotals"
    rf"|\b(?:for|to) a total(?: sum)? of|\btotal (?:sum|amount)(?: of| is)|in toto to) {_AMOUNT}",
    re.I,
)
# 'the principal sum of $18,000.00 plus costs incurred in said action in the amount of $125.00'
_SUM_AND_COSTS = re.compile(
    rf"\bsum of {_AMOUNT},? (?:plus|and|together with)(?: a)?(?: court)?(?: costs\b[^$]{{0,60}})? ?"
    rf"{_AMOUNT}(?P<fee> filing fee)?", re.I)  # fmt: skip
_SUM = re.compile(
    r"(?:(?:in|for) (?:the |a )?(?:total |principal |full |judgment |aggregate )*(?:amount|sum)"
    rf"(?: of)?|judgment (?:in|for|of))[\s:]*{_AMOUNT}(?P<whole>,? which amount is inclusive)?",
    re.I)  # fmt: skip
_DEFAULTED = re.compile(
    r"judgment by default|default (?:has been|is|was) entered|failed to (?:plead|answer|file)", re.I
)
_LESS = re.compile(r"^(?:less|minus|payments?|credits?|paid)\b", re.I)
_BARE_AMOUNT = re.compile(rf"{_MONEY}\*?")
_EVICTION = re.compile(
    r"\bevict|unlawful detainer|order of restitution|restitution of the premises", re.I
)


@dataclass(frozen=True)
class UtDocsConfig:
    source_id: str
    base_url: str
    lists: Mapping[str, str]
    terms: Mapping[str, Any]


def load_config(path: Path = CONFIG) -> UtDocsConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return UtDocsConfig(
        source_id=str(d["source_id"]), base_url=str(d["base_url"]),
        lists={str(k): str(v) for k, v in d["lists"].items()}, terms=d["terms"],
    )  # fmt: skip


def pdf_page_lines(pdf: bytes) -> list[Line]:
    """The PDF's lines, each cut at SPLIT."""
    with pdf_engine("pdfminer"):
        lines = pdf_lines(pdf)
    out: list[Line] = []
    for _, runs in lines:
        shown = [r for r in runs if r.text.strip()]
        if shown:
            sides = ([r for r in shown if r.x < SPLIT], [r for r in shown if r.x >= SPLIT])
            out.append((join_runs(sides[0]), join_runs(sides[1])))
    return out


# Part of a Social Security number, or a birth date, after a name: never kept.
_PRIVATE = re.compile(
    r"[\s,(]*\b(?:SSN?|S\.S\.N?\.?|social security(?: (?:number|no\.?))?|DOB"
    r"|D\.O\.B\.?|date of birth)"
    r"[\s:.#]*[\dX*][\dX*/-]{2,}\)?|[\s,(]*[\dX*]{0,3}-[X*]{2}-[\w*]{0,4}\)?"
    r"|[\s,(]*\b\d{3}-\d\d-\d{4}\b\)?"
    r"|[\s,(]*(?<![\w-])[X*]{2,}-\d{4}\b\)?"
    r"|[\s,(]*\blast (?:four|4)\b\D{0,40}\d{4}\)?|[\s,(]*\bSSN\b[\s:.#]*",
    re.I,
)
_UNKNOWN = re.compile(r"[\s,(\"“]*\bwhose (?:true|real|full)\b.*", re.I)


# A caption can print the last four digits of an ID number bare after a person's name. No person's
# name holds four digits, so they are cut there; 'AT 1400 W' (an apartment house) is kept.
_BARE_FOUR = re.compile(r"[\s,'(#]*(?<![\w-])(?<!\bAT )\d{4}\b(?!-?\w)\)?", re.I)
_PLACE = re.compile(r"\bUT\b\W*\d{5}\b")  # 'PROVO, UT 84601': an address line, not a name


def _bare(text: str) -> str:
    text = _UNKNOWN.sub("", _PRIVATE.sub("", text))
    return _ASIDE.sub("", _ASIDE_NO.sub("", text)).strip(" *|_§)")


def split_names(text: str) -> list[str]:
    """The names in one stretch of a caption, without what each is ('an individual'), its trade
    names and the unnamed 'John Does 1-10'."""
    out: dict[str, str] = {}
    text = _PRIVATE.sub("", text)  # again: it can run over two lines
    marked = _ORG_END.sub(r"\1\n", _WHAT.sub("\n", text).replace(";", "\n"))
    for part in marked.split("\n"):
        part = re.sub(r"^(?:[\s,.&]|and\b)+", "", part, flags=re.I)
        part = re.sub(r"(?:[\s,&]|\band)+$", "", part, flags=re.I)
        part = _ALIAS.sub("", part).strip(" ,(")
        part = re.sub(r"(?:,?\s+\(?an?|\s+aA|,?\s+\(A|(?<=,)\s*A|,\s*an? [a-z]+)$", "", part)
        both = re.split(r",?\s+and\s+", part, flags=re.I)
        if len(both) > 1 and classify(part).party_kind != "org":
            named = both if all(len(b.split()) > 1 for b in both) else [part]
        else:
            named = [part]
        for name in named:
            name = " ".join(_ALIAS.sub("", name).split()).strip(" ,(")
            if classify(name).party_kind != "org":
                name = "" if _PLACE.search(name) else _BARE_FOUR.sub("", name).strip(" ,(")
            if len(re.sub(r"[^A-Za-z]", "", name)) > 2 and not _DOES.search(name):
                out.setdefault(clean(name), name)
    return list(out.values())


def read_side(lines: Sequence[str]) -> list[dict[str, Any]]:
    """The people or firms of one side of a caption: [{name, address?}]. An address printed under
    names is theirs; a further line is a new name when it and the line before could be whole."""
    out: list[dict[str, Any]] = []
    group: list[str] = []  # names since the last address
    street: list[str] = []

    def close(address: dict[str, str] | None) -> None:
        named = [n for g in group for n in split_names(g)]
        out.extend({"name": n, **({"address": address} if address else {})} for n in named)
        group.clear()
        street.clear()

    for line in lines:
        if street:
            if m := _CITY.fullmatch(line):
                state = "UT" if m["state"].upper() == "UTAH" else m["state"].upper()
                close({"line1": " ".join(street), "city": m["city"].strip(" ,"), "state": state,
                       "zip": m["zip"]})  # fmt: skip
            else:
                street.append(line)
        elif group and _STREET.match(line):
            street.append(line)
        elif (
            group
            and len(line.split()) > 1
            and len(group[-1].split()) > 1
            and not re.search(
                r"\band(?: \S+)?$|&$|\b[ad]/?[kb]/?a$|\ban?$|\bof$|\bthe$", group[-1], re.I
            )
            and not re.match(r"and\b|&|[ad]/?[kb]/?a\b|an?\b|llc|inc", line, re.I)
            and classify(line).party_kind != "org"
            and classify(group[-1]).party_kind != "org"
            and not _WHAT.search(f"{group[-1]} {line}")
        ):
            group.append(line)
        elif group:
            group[-1] = f"{group[-1]} {line}"
        else:
            group.append(line)
    close(None)
    return out


def money(text: str) -> Decimal:
    return Decimal(re.sub(r"[^\d.]", "", text))


def read_amount(texts: Sequence[str]) -> dict[str, Any]:
    """The judgment's printed total and the parts printed before it, from the lines after the
    caption. {'total': None} when no one amount is the judgment's."""
    items: list[tuple[str, Decimal]] = []
    for text in (t.strip() for t in texts):
        if m := _BARE_AMOUNT.fullmatch(text):
            label, printed = "", m[1]  # its label is on a line of its own
        elif m := _ITEM.fullmatch(text):
            label, printed = m["label"], m[2]
        elif m := _ITEM_FIRST.fullmatch(text):
            label, printed = m["label"], m[1]
        else:
            continue
        label = " ".join(label.split()).strip(" :.-_$(<")
        value = money(printed)
        if _TOTAL.search(label):
            added = sum((v for _, v in items), Decimal(0))
            return {"total": str(value), "parts": [[a, str(v)] for a, v in items],
                    "adds_up": added == value if items else None}  # fmt: skip
        if len(label) <= 70 and not label.lower().startswith("total"):
            less = "-" in printed or bool(_LESS.search(label))
            items.append((label, -value if less else value))
    said = " ".join(texts)
    if totals := _SAID_TOTAL.findall(said):
        return {"total": str(money(totals[-1])), "parts": []}
    if (m := _SUM_AND_COSTS.search(said)) and (m["fee"] or "cost" in m[0].lower()):
        return {"total": str(money(m[1])), "costs": str(money(m[2])), "parts": []}
    sums = list(_SUM.finditer(said))
    found = {money(m[1]) for m in sums if m["whole"]} or {money(m[1]) for m in sums}
    return {"total": str(found.pop()) if len(found) == 1 else None, "parts": []}


def read_kind(title: str, body: str) -> str:
    """What the paper is, from the capitals of its caption and what its body says."""
    t = " ".join(title.upper().split())
    if "SATISFACTION" in t:
        return "partial_satisfaction" if "PARTIAL" in t else "satisfaction"
    if re.search(r"RENEW", t):
        return "renewal"
    if re.search(r"VACAT|SET(?:TING)? ASIDE", t):
        return "vacated"
    if "DISMISS" in t:
        return "dismissal"
    if re.search(r"DEFAULT\s+JUDGE?MENT|JUDGE?MENT BY DEFAULT|DEFAULT CERTIFICATE AND JUDGMENT", t):
        return "default"
    if re.search(r"(?:STIPULAT|CONSENT|CONFESS)", t) and re.search("JUDGE?MENT", t):
        return "consent"
    if re.search("JUDGE?MENT", t):
        return "default" if _DEFAULTED.search(body) else "money"
    return "order"


def read_document(lines: Sequence[Line]) -> dict[str, Any]:
    """One paper. {'skip': why} for one that is not kept."""
    whole = [f"{a} {b}".strip() for a, b in lines]
    text = " ".join(whole)
    if len(text) < 100:
        return {"skip": "no_text"}
    case = _CASE.search(re.sub(r"\b(\d\d)-(\d{7})\b", r"\1\2", text))
    if case is None:
        return {"skip": "no_case_number"}
    if case[1][2] not in "09":
        return {"skip": "not_civil"}
    if _EVICTION.search(text):
        return {"skip": "eviction"}
    out: dict[str, Any] = {"case": case[1]}
    if m := _STAMP.search(" ".join(whole[:6])):
        out["stamped"] = _day(m[1]).isoformat()
    vs = next((i for i, (a, _) in enumerate(lines) if _VS.match(a)), None)
    roles = [i for i, (a, _) in enumerate(lines) if _ROLE.search(a) and len(a.split()) <= 8]
    court = [i for i, t in enumerate(whole) if _COURT.search(t)]
    if vs is None:
        # A caption without 'vs.': the word Plaintiff ends one side, Defendant the other.
        head = [i for i in court if "DISTRICT COURT" in whole[i].upper().replace("COURT CLERK", "")]
        ends = [i for i in roles if head and i > head[0] and len(lines[i][0].split()) <= 4]
        if len(ends) < 2:
            return {"skip": "caption_unread", "case": case[1]}
        first_end, second, last = ends[0], ends[0] + 1, ends[1]
    else:
        later = [i for i in roles if i > vs]
        if not later:
            return {"skip": "caption_unread", "case": case[1]}
        first_end, second, last = vs, vs, later[0]
    # Without the word Defendant under the names, the next one is in the paper's text.
    if last - second > MAX_SIDE or any(_TEXT.search(t) for t in whole[second:last]):
        return {"skip": "caption_unread", "case": case[1]}
    start = max((i for i in court if i < first_end), default=-1) + 1
    left = [_bare(a) for a, _ in lines]
    over = [_bare(_ROLE.split(lines[i][0])[0]) for i in range(len(lines))]
    firsts = [over[i] if _ROLE.search(lines[i][0]) else left[i] for i in range(start, first_end)]
    if vs is None:
        firsts.append(over[first_end])
    seconds = [over[i] if _ROLE.search(lines[i][0]) else left[i] for i in range(second, last + 1)]
    if vs is not None:
        seconds[0] = _bare(_VS.sub("", lines[vs][0], count=1))
    firsts = [re.sub(r"^[A-Z ]*DISTRICT COURT [A-Z ]*?COUNTY ", "", x) for x in firsts
              if re.search("[A-Za-z0-9]", x)]  # fmt: skip
    # The court's own address stands above the caption at times.
    for i in reversed(range(len(firsts) - 1)):
        if _CITY_IN.search(firsts[i]):
            firsts = firsts[i + 1 :]
            break
    out["plaintiffs"] = read_side(firsts)
    out["defendants"] = read_side([x for x in seconds if re.search("[A-Za-z0-9]", x)])
    if not out["plaintiffs"] or not out["defendants"]:
        return {"skip": "caption_unread", "case": case[1]}
    if county := _county(whole[: first_end + 1]):
        out["county"] = county
    body = whole[last + 1 :]
    # The title stands in the caption, or alone in capitals right above or below it.
    near = [t for t in body[:4] if t.isupper()]
    title = " ".join([*whole[start : last + 1], *near])
    names = [p["name"] for side in ("plaintiffs", "defendants") for p in out[side]]
    for n in names:
        title = title.replace(n, " ")
    out["kind"] = read_kind(title, " ".join(body))
    if out["kind"] in ("default", "money", "consent"):
        out |= read_amount(body)
        if len(out["defendants"]) > 1:
            # Only what follows 'against': a page's foot names the first defendant alone.
            said = " | ".join(re.findall(r"\bagainst\b(.{0,160})", " ".join(body), re.I))
            said = f" {clean(said)} "
            named = [p for p in out["defendants"] if f" {clean(p['name'])} " in said]
            if named and len(named) < len(out["defendants"]):
                out["against"] = [p["name"] for p in named]
    return out


def _county(texts: Sequence[str]) -> str | None:
    """The FIPS of the first Utah county a caption names."""
    for m in (m for t in texts for m in _COUNTY.finditer(t.upper())):
        try:
            return county_by_name("UT", m[1] or m[2]).fips5
        except KeyError:
            continue
    return None


def _day(text: str) -> date:
    return datetime.strptime(text, "%B %d, %Y").date()  # noqa: DTZ007 (a day)


TEXTS = {
    "satisfaction": "Satisfaction of judgment", "renewal": "Renewal of judgment",
    "partial_satisfaction": "Partial satisfaction of judgment",
    "vacated": "Order on setting aside or vacating", "dismissal": "Order of dismissal",
    "order": "Order",
}  # fmt: skip


class UtJudgmentDocuments(Adapter):
    source_id: ClassVar[str] = "ut.courts.judgment_documents"
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    pii_fields: ClassVar[tuple[str, ...]] = ("name", "line1", "against")
    append_polls: ClassVar[bool] = True
    config: ClassVar[UtDocsConfig] = load_config()

    def __init__(self, client: PoliteClient | None = None) -> None:
        params = source_params(self.source_id)
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=300.0, retries=6,
        )  # fmt: skip

    def source_row(self) -> Mapping[str, Any]:
        t = self.config.terms
        return {
            "source_id": self.source_id, "kind": "court", "jurisdiction": "49",
            "access_method": self.access_method, "base_url": self.config.base_url,
            "terms_url": t["url"], "terms_summary": str(t["summary"]),
            "terms_checked_on": t["checked_on"], "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }  # fmt: skip

    # -- fetching -------------------------------------------------------------------------
    def _get(self, url: str) -> bytes:
        resp = self.client.get(url)
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} on {url}")
        return resp.content

    def files(self) -> list[tuple[str, date]]:
        """(path, day) of every zip posted now, oldest first."""
        out: dict[str, date] = {}
        for place in self.config.lists:
            page = self._get(f"{self.config.base_url}view.php?loc={place}").decode(
                "utf-8", "replace"
            )
            found = _ZIP.findall(page)
            if not found:
                raise RuntimeError(f"{self.source_id}: the {place} page lists no files")
            out |= {path: datetime.strptime(on, "%Y%m%d").date() for path, on in found}  # noqa: DTZ007
        return sorted(out.items(), key=lambda f: (f[1], f[0]))

    def partitions(self) -> Iterator[dict[str, str]]:
        for path, _ in self.files():
            yield {"file": path}

    def read_file(self, path: str, limit: int | None = None) -> dict[str, Any]:
        found = _ZIP.fullmatch(f'href="{path}"')
        if found is None:
            raise ValueError(f"{self.source_id}: {path!r} is not a dated zip")
        papers: list[dict[str, Any]] = []
        skipped: Counter[str] = Counter()
        with zipfile.ZipFile(io.BytesIO(self._get(self.config.base_url + path))) as z:
            for name in sorted(z.namelist()):
                if limit is not None and len(papers) >= limit:
                    break
                body = z.read(name)
                if not body.startswith(b"%PDF"):
                    skipped["not_pdf"] += 1
                    continue
                paper = read_document(pdf_page_lines(body))
                if why := paper.get("skip"):
                    skipped[why] += 1
                else:
                    papers.append({"paper": name.rsplit(".", 1)[0], **paper})
        unread = skipped["caption_unread"]
        if unread > max(MAX_UNREAD * (len(papers) + unread), 5):
            raise ValueError(f"{self.source_id}: {path}: {unread} captions could not be read")
        day = datetime.strptime(found[2], "%Y%m%d").date()  # noqa: DTZ007 (a day)
        return {"file": path, "day": day.isoformat(), "papers": papers,
                "skipped": dict(sorted(skipped.items()))}  # fmt: skip

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file, or poll (a refresh: the zips of the last POLL_DAYS); limit (fixtures)."""
        p = request.params
        limit = int(p["limit"]) if "limit" in p else None
        if "poll" in p:
            since = self.client.now().astimezone(UTC).date() - timedelta(days=POLL_DAYS)
            paths = [path for path, on in self.files() if on >= since]
        else:
            paths = [p["file"]]
        content = canonical_json({"files": [self.read_file(path, limit) for path in paths]})
        url = self.config.base_url + (paths[0] if len(paths) == 1 else "")
        return Fetched(self.source_id, url, self.client.now(), 200, content, "application/json")

    def health(self) -> HealthReport:
        try:
            n = len(self.files())
        except (RuntimeError, OSError, ValueError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, n > 0, self.client.now(), f"{n} files listed")

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for paper in (p for f in data["files"] for p in f["papers"]):
            for party in (*paper["plaintiffs"], *paper["defendants"]):
                party["name"] = pseudonym("name", party["name"])
                if "address" in party:
                    party["address"]["line1"] = pseudonym("line1", party["address"]["line1"])
            if "against" in paper:
                paper["against"] = [pseudonym("name", n) for n in paper["against"]]
        return canonical_json(data)

    # -- normalizing ----------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        today = fetched.retrieved_at.astimezone(UTC).date()
        done: set[str] = set()
        for f in json.loads(fetched.content)["files"]:
            default = self.config.lists[_place(f["file"], self.config.lists)]
            unread = {k: v for k, v in f["skipped"].items()
                      if k in ("no_text", "no_case_number", "caption_unread", "not_pdf")
                      }  # fmt: skip
            if unread:
                said = {"file": f["file"], **unread}
                ctx = RecordContext(fetched, "49", f["file"], "judgment_file", said)
                yield ctx.source_record()
                yield ctx.fact("data_issue", issue_code="paper_unreadable",
                               target_table="judgment", detail=said)  # fmt: skip
            for paper in f["papers"]:
                if paper["paper"] not in done:
                    done.add(paper["paper"])
                    yield from self._paper(fetched, today, f["day"], paper.get("county") or default,
                                           paper)  # fmt: skip

    def _paper(self, fetched: Fetched, today: date, day: str, fips: str,
               paper: Mapping[str, Any]) -> Iterator[NormalizedRow]:  # fmt: skip
        uid = f"ut.district:{paper['case']}:{paper['paper']}"
        ctx = RecordContext(fetched, fips, paper["paper"], "judgment_document", dict(paper))
        yield ctx.source_record()
        on = date.fromisoformat(paper.get("stamped") or day)
        if on > today:
            yield ctx.fact("data_issue", issue_code="dated_after_retrieval",
                           target_table="judgment", detail={"on": on.isoformat()})  # fmt: skip
            return
        yield ctx.fact(
            "court_case", case_uid=uid, court_id="ut.district", case_number_raw=paper["case"],
            case_number_norm=paper["case"], case_type="civil",
            nature_of_suit="Debt Collection" if paper["case"][2] == "9" else None,
            filed_on=None, closed_on=None, status=None,
        )  # fmt: skip
        only = {clean(n) for n in paper.get("against", ())}
        ids: dict[str, list[str]] = {"plaintiff": [], "defendant": [], "other": []}
        for side, role in (("plaintiffs", "plaintiff"), ("defendants", "defendant")):
            for p in paper[side]:
                # A defendant the judgment does not name did not lose by it.
                as_role = (
                    "other"
                    if role == "defendant" and only and clean(p["name"]) not in only
                    else role
                )
                party_id = stable_id(self.source_id, uid, as_role, clean(p["name"]))
                if party_id in ids[as_role]:
                    continue
                ids[as_role].append(party_id)
                a = p.get("address")
                address = (
                    normalized_address(a["line1"], a["city"], a["state"], a["zip"]) if a else None
                )
                if address is not None:
                    yield NormalizedRow("address", address)
                nc = classify(p["name"])
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=p["name"], party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm,
                    address_id=address["address_id"] if address else None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=as_role)
        kind = paper["kind"]
        if kind in TEXTS:
            yield ctx.fact("docket_entry", case_uid=uid, entry_no=None, entry_date=on,
                           text=TEXTS[kind])  # fmt: skip
            return
        total = Decimal(paper["total"]) if paper["total"] else None
        yield ctx.fact(
            "judgment", judgment_uid=uid, case_uid=uid, entered_on=on, principal=total or None,
            interest=None, costs=Decimal(paper["costs"]) if paper.get("costs") else None,
            rate=None, judgment_type=kind if total else "other",
            lien_instrument_uid=None,
        )  # fmt: skip
        yield ctx.fact(
            "judgment_detail", judgment_uid=uid,
            entry_method={"default": "default", "consent": "consent"}.get(kind, "unknown"),
            court_level="district", service_method=None, served_on=None, defendant_appeared=None,
            defendant_represented=None, vacate_motion_on=None, vacate_result=None,
            appeal_filed_on=None, appeal_result=None,
        )  # fmt: skip
        if not total:
            yield ctx.fact("data_issue", issue_code="amount_unreadable", target_table="judgment",
                           detail={"judgment_uid": uid})  # fmt: skip
        elif paper.get("adds_up") is False:
            yield ctx.fact("data_issue", issue_code="total_not_sum_of_parts",
                           target_table="judgment",
                           detail={"judgment_uid": uid, "total": paper["total"],
                                   "parts": paper["parts"]})  # fmt: skip
        if total and kind in AGAINST_DEFENDANTS:
            yield from obligor_rows(ctx, uid, ids["defendant"])
        for party_id in ids["plaintiff"]:
            yield ctx.fact(
                "claim_holder", claim_uid=uid, claim_kind="judgment", holder_party_id=party_id,
                holder_type="original_creditor", held_from=on, via="original", via_uid=None,
                attorney_party_id=None,
            )  # fmt: skip


def _place(path: str, lists: Mapping[str, str]) -> str:
    return {"slccity": "third", "4th": "fourth", "farmington": "davis"}.get(
        path.split("/", 1)[0], path.split("/", 1)[0])  # fmt: skip
