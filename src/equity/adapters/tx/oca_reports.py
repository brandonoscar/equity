"""Texas courts' monthly activity reports: every judgment of the month, case by case.

Every Texas clerk reports each month's cases to the Office of Court Administration on one form
(the "TXOCA 2010 ... Civil Report" of Tyler's Odyssey). Some counties post the detailed PDF, which
lists the cases behind each line of the form. One adapter reads them all; each county is a YAML
(config/courts_state/<source_id>.yaml with `platform: tx_oca_reports`).

A report has a section per line of the form ("12. Default Judgments"), split by kind of case
("Consumer/Commercial/Debt"), and in it a row per case: case number, style ("A vs. B"), the date
and the activity. Read here: default, agreed, summary, non-jury, jury and directed-verdict
judgments. The rest (new filings, dismissals, inactive cases) is not kept. Each kind of case and
each section ends with a printed count; a report whose rows do not add up to it is refused.

What a report does not give: the amount, the filing date, any address, and who won. So:

  - principal is empty;
  - a default judgment in a kind of case about money (config `money_kinds`) has type 'default',
    and an agreed one in a debt case ("Consumer/Commercial/Debt") 'consent'; both run against the
    defendants (equity.adapters.obligors). Every other judgment has type 'other' and no obligor:
    an agreed judgment in an injury case is often one that the plaintiff takes nothing. A style
    that names "all other occupants" is a suit for possession, whatever the report files it
    under, and is 'other' too.
  - parties keep the role plaintiff or defendant. A side that lists several people is split
    into names only where the print is plain (party_names); otherwise it stays one name.

A case whose style names no opposing side (name changes, commitments "for the best interest and
protection of", "in the matter of") is counted and dropped when the report is read: its name is
never stored. Kinds of case in config `skip_kinds` (bond forfeitures and other cases tied to a
criminal matter) are left out of the rows.

Partitions: one per report, newest first: the reports the county's page lists (`index`), or the
published files named in the config (`files`). A refresh poll reads the page's newest ones.
"""

from __future__ import annotations

import json
import re
import urllib.parse
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date
from pathlib import Path
from typing import Any, ClassVar

import yaml

from equity.adapters.base import Adapter, Fetched, FetchRequest, HealthReport, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.obligors import AGAINST_DEFENDANTS, obligor_rows
from equity.adapters.pdf_table import Text, page_texts, pdf_engine
from equity.adapters.rows import RecordContext, canonical_json
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

PLATFORM = "tx_oca_reports"
COURTS_DIR = CONFIG_DIR / "courts_state"
DEBT_KIND = "CONSUMER/COMMERCIAL/DEBT"
POLL_REPORTS = 2  # a refresh reads the page's newest reports: the last month's may be revised

# The form's judgment lines -> (judgment_type in a money case, judgment_detail.entry_method).
SECTIONS: dict[str, tuple[str, str]] = {
    "DEFAULT JUDGMENTS": ("default", "default"),
    "AGREED JUDGMENTS": ("consent", "agreed"),
    "SUMMARY JUDGMENTS DISPOSING OF CASES": ("other", "summary"),
    "FINAL JUDGMENTS AFTER NON-JURY TRIAL": ("other", "trial"),
    "FINAL JUDGMENTS BY JUR VERDICTS": ("other", "trial"),  # the form's own spelling
    "FINAL JUDGMENTS BY JURY VERDICTS": ("other", "trial"),
    "FINAL JUDGMENTS BY DIRECTED VERDICTS": ("other", "trial"),
}
# Columns, in points from the left edge (the same in every county's print).
STYLE_X, DATE_X = 110.0, 340.0
TOP, BOTTOM = 700.0, 50.0  # page heading above, page number below
SAME_LINE = 2.0

_HEADING = re.compile(r"^(\d{1,2}[a-z]?)\. ?(?:[a-z]\. )?([A-Za-z].*?)$")
_TOTAL = re.compile(r"^(.*?) Total: (\d+)$")
# A case number; some counties print the date and the activity right after it.
_ROW = re.compile(r"^(?=\S*\d)([A-Z0-9][A-Z0-9-]{3,}?)(?=\d{2}/\d{2}/\d{4}|\s|$)(.*)$")
_DATE = re.compile(r"(\d{2})/(\d{2})/(\d{4})")
_RUN_ON = re.compile(r"\d{2}/\d{2}/\d{4}\s*$")
_PERIOD = re.compile(r"Reporting Period: ([A-Z][a-z]+), (\d{4})")


@dataclass(frozen=True)
class OcaConfig:
    source_id: str
    name: str
    county_fips: str
    court_level: str
    uid_prefix: str
    index: str | None  # the page that lists the reports
    link: str | None  # regex on the address of a report it links to
    files: tuple[str, ...]  # or the published files themselves
    money_kinds: frozenset[str]
    skip_kinds: frozenset[str]
    terms: Mapping[str, Any]


def load_config(path: Path) -> OcaConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    cfg = OcaConfig(
        source_id=str(d["source_id"]),
        name=str(d["name"]),
        county_fips=str(d["county_fips"]),
        court_level=str(d["court_level"]),
        uid_prefix=str(d["uid_prefix"]),
        index=d.get("index"),
        link=d.get("link"),
        files=tuple(str(f) for f in d.get("files") or ()),
        money_kinds=frozenset(kind_key(k) for k in d["money_kinds"]),
        skip_kinds=frozenset(kind_key(k) for k in d["skip_kinds"]),
        terms=dict(d["terms"]),
    )
    if bool(cfg.index) == bool(cfg.files) or bool(cfg.index) != bool(cfg.link):
        raise ValueError(f"{path.name}: give an index page with a link pattern, or files")
    return cfg


def config_paths(directory: Path = COURTS_DIR) -> list[Path]:
    return [p for p in sorted(directory.glob("*.yaml"))
            if f"\nplatform: {PLATFORM}\n" in p.read_text(encoding="utf-8")]  # fmt: skip


def kind_key(kind: str) -> str:
    """'Contract: Consumer/Commercial/Debt' (the district form) and 'Consumer/Commercial/Debt'
    (the county form) are one kind of case."""
    return kind.rsplit(": ", 1)[-1].strip().upper()


# -- reading a report ------------------------------------------------------------------------
def _lines(texts: list[Text]) -> list[tuple[float, str, str, str]]:
    """A page's print as lines, top to bottom: (y, left column, style, date and activity).
    The style is set a point higher than its row, so a line is what lies within SAME_LINE."""
    rows: list[tuple[float, list[Text]]] = []
    for t in sorted((t for t in texts if BOTTOM < t.y < TOP), key=lambda t: (-t.y, t.x)):
        if rows and rows[-1][0] - t.y <= SAME_LINE:
            rows[-1][1].append(t)
        else:
            rows.append((t.y, [t]))
    out = []
    for y, line in rows:
        cols = ["", "", ""]
        for t in sorted(line, key=lambda t: t.x):
            i = 0 if t.x < STYLE_X else 1 if t.x < DATE_X else 2
            text = t.text
            if i == 1 and (t.end or 0.0) > DATE_X and (m := _RUN_ON.search(text)):
                text, cols[2] = text[: m.start()], m[0]  # a long name touching its date
            cols[i] = " ".join(f"{cols[i]} {text}".split())
        out.append((y, cols[0], cols[1], cols[2]))
    return out


def read_report(pdf: bytes) -> dict[str, Any]:
    """{'period': 'October 2026', 'judgments': [{number, style (its printed lines), date, kind,
    section}], 'without_sides': cases dropped for naming no opposing side}. Raises when a
    section's rows do not match its printed counts."""
    texts = page_texts(pdf)
    if not any(_PERIOD.search(t.text) for t in texts):
        # "Microsoft Print to PDF" (Dallas, January 2026): the built-in reader cannot decode it.
        with pdf_engine("pdfminer"):
            texts = page_texts(pdf)
    pages: dict[int, list[Text]] = defaultdict(list)
    for t in texts:
        pages[t.page].append(t)
    period: str | None = None
    section: str | None = None
    kind = ""
    found: list[dict[str, Any]] = []
    row: dict[str, Any] | None = None
    printed: Counter[tuple[str, str]] = Counter()
    for page in sorted(pages):
        if period is None:
            m = next((m for t in pages[page] if (m := _PERIOD.search(t.text))), None)
            period = f"{m[1]} {m[2]}" if m else None
        for _y, left, style, right in _lines(pages[page]):
            if total := _TOTAL.match(left):
                row = None
                head = _HEADING.match(total[1])
                title = head[2] if head else total[1]
                if section and title.upper() == section:
                    printed[(section, "")] = int(total[2])
                    section = None
                elif section:
                    printed[(section, total[1])] = int(total[2])
                continue
            if (h := _HEADING.match(left)) and not style and not right:
                row = None
                section = h[2].upper() if h[2].upper() in SECTIONS else None
                kind = ""
                continue
            if section is None:
                continue
            if left.startswith("Case Number") or (style == "Style" and left.startswith("Case")):
                continue
            m = _ROW.match(left)
            when = _DATE.search(f"{m[2]} {right}") if m else None
            if m and when:
                row = {"number": m[1], "style": [style] if style else [],
                       "date": when[0], "kind": kind, "section": section}  # fmt: skip
                found.append(row)
            elif left and not style and not right:
                kind, row = left, None
            elif style and row is None and found and not left:
                found[-1]["style"].append(style)  # a style that runs over the page
            elif style and row is not None:
                row["style"].append(style)
    if period is None:
        raise RuntimeError("not a TXOCA civil report: no reporting period")
    read: Counter[tuple[str, str]] = Counter()
    for r in found:
        read[(r["section"], "")] += 1
        read[(r["section"], r["kind"])] += 1
    if read != printed:
        differ = [k for k in read.keys() | printed.keys() if read[k] != printed[k]]
        off = {" / ".join(k): (read[k], printed[k]) for k in sorted(differ)}
        raise RuntimeError(f"{period}: rows read do not match the printed counts {off}")
    opposed = [r for r in found if sides(" ".join(r["style"])) is not None]
    return {"period": period, "judgments": opposed, "without_sides": len(found) - len(opposed)}


# -- a style's parties ------------------------------------------------------------------------
# 'vs', 'v.', and Dallas's 'vs.' printed against the next name.
_VERSUS = re.compile(r"\s+(?:vs?\.?\s+|vs\.(?=\S))", re.IGNORECASE)
_OCCUPANTS = re.compile(r",?\s*(?:&|\band\b)?\s*(?:any\s+and\s+)?\ball\s+(?:other\s+)?occupants?\b"
                        r"(?:\s+of\s+[^,;]*)?", re.IGNORECASE)  # fmt: skip
_ET_AL = re.compile(r"[.,]?\s*\bet\.?\s*al\b\.?", re.IGNORECASE)
# What follows a comma and still belongs to the name before it.
_TAIL = re.compile(
    r"^(?:INC|LLC|L\.?L\.?C|L\.?P|LTD|L\.?L\.?P|P\.?C|P\.?L\.?L\.?C|P\.?A|N\.?A|CO|CORP\w*|COMPANY|"
    r"LIMITED|TRUST\w*|JR|SR|II|III|IV|M\.?D|D\.?D\.?S|D\.?O|ESQ)\b\.?", re.IGNORECASE)  # fmt: skip
# A side that says in what capacity someone sues, or on whose behalf: not split.
_CAPACITY = re.compile(
    r"\b(?:individually|as|aka|a/k/a|dba|d/b/a|fka|f/k/a|estate|behalf|next\s+friend|assignee|"
    r"successors?|by|through|for|on|of|the|trust|minor|heirs?)\b", re.IGNORECASE)  # fmt: skip


def sides(style: str) -> tuple[str, str] | None:
    """'A vs. B' -> ('A', 'B'); None when the style names no opposing side."""
    parts = _VERSUS.split(f" {' '.join(style.split())} ", maxsplit=1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None
    return parts[0].strip(" ,;"), parts[1].strip(" ,;")


def party_names(side: str) -> list[str]:
    """The names on one side. Split at ';', at a comma and at 'and'/'&' only when every piece is
    then a full name (two words or more) and nothing in the side states a capacity, a trust or
    an estate; an 'and' only where neither the whole nor a piece is an organization. Anything
    less plain stays one name, as printed."""
    text = _ET_AL.sub("", _OCCUPANTS.sub("", side)).strip(" ,;&")
    if not text:
        return []
    out: list[str] = []
    for part in (p.strip(" ,") for p in text.split(";")):
        pieces: list[str] = []
        for piece in (p.strip() for p in part.split(",")):
            if pieces and _TAIL.match(piece):
                pieces[-1] = f"{pieces[-1]}, {piece}"
            elif piece:
                pieces.append(re.sub(r"^(?:and|&)\s+", "", piece, flags=re.IGNORECASE))
        if _CAPACITY.search(part) or any(" " not in p for p in pieces):
            pieces = [part] if part else []
        for piece in pieces:
            both = re.split(r"\s+(?:and|&)\s+", piece, flags=re.IGNORECASE)
            plain = (
                len(both) > 1
                and not _CAPACITY.search(piece)
                and all(" " in b for b in both)
                and all(classify(b).party_kind != "org" for b in (piece, *both))
            )
            out += both if plain else [piece]
    return list(dict.fromkeys(out))


def us_date(value: str) -> date | None:
    m = _DATE.fullmatch(value)
    try:
        return date(int(m[3]), int(m[1]), int(m[2])) if m else None
    except ValueError:
        return None


class OcaReports(Adapter):
    """One county's reports; subclasses (adapter_for) carry its config."""

    config: ClassVar[OcaConfig]
    adapter_version: ClassVar[str] = "1"
    access_method: ClassVar[str] = "bulk"
    append_polls: ClassVar[bool] = True
    pii_fields: ClassVar[tuple[str, ...]] = ("style",)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.client = client or PoliteClient(
            min_interval_s=float(source_params(self.source_id)["min_interval_s"]), timeout_s=180.0
        )

    def source_row(self) -> Mapping[str, Any]:
        cfg = self.config
        t = cfg.terms
        return {
            "source_id": self.source_id,
            "kind": "court",
            "jurisdiction": cfg.county_fips,
            "access_method": self.access_method,
            "base_url": cfg.index or cfg.files[0],
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def reports(self) -> list[str]:
        """The addresses of the county's reports, in its own order (newest first)."""
        cfg = self.config
        if cfg.index is None or cfg.link is None:
            return list(cfg.files)
        resp = self.client.get(cfg.index)
        if resp.status != 200:
            raise RuntimeError(f"HTTP {resp.status} from {cfg.index}")
        page = resp.content.decode("utf-8", errors="replace")
        links = [urllib.parse.urljoin(cfg.index, h.replace("&amp;", "&"))
                 for h in re.findall(r'href="([^"]+)"', page)]  # fmt: skip
        found = list(dict.fromkeys(h for h in links if re.search(cfg.link, h)))
        if not found:
            raise RuntimeError(f"no report listed on {cfg.index}")
        return found

    def partitions(self) -> Iterator[dict[str, str]]:
        for url in self.reports():
            yield {"file": url}

    def fetch(self, request: FetchRequest) -> Fetched:
        """params: file (a report's address) or poll (the page's newest reports); limit (the
        first N judgments of each section and kind of case) for fixtures."""
        p = request.params
        urls = self.reports()[:POLL_REPORTS] if "poll" in p else [p["file"]]
        reports = []
        for url in urls:
            resp = self.client.get(urllib.parse.quote(url, safe=":/%"))
            if resp.status != 200:
                raise RuntimeError(f"HTTP {resp.status} from {url}")
            report = read_report(resp.content)
            if "limit" in p:
                kept: Counter[tuple[str, str]] = Counter()
                few = []
                for j in report["judgments"]:
                    kept[(j["section"], j["kind"])] += 1
                    if kept[(j["section"], j["kind"])] <= int(p["limit"]):
                        few.append(j)
                report["judgments"] = few
            reports.append({"url": url, **report})
        return Fetched(self.source_id, urls[0], self.client.now(), 200,
                       canonical_json({"reports": reports}), "application/json")  # fmt: skip

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        """Each side of a style becomes a pseudonym of the same kind; case numbers become test
        numbers that keep the court's suffix."""
        from equity.adapters.record import pseudonym  # the recorder imports the registry

        data = json.loads(content)
        n = 0
        for report in data["reports"]:
            for j in report["judgments"]:
                n += 1
                j["number"] = f"TEST-{n:04d}-{j['number'].rsplit('-', 1)[-1][-2:]}"
                both = sides(" ".join(j["style"]))
                occupants = (
                    "& ALL OTHER OCCUPANTS" if _OCCUPANTS.search(" ".join(j["style"])) else ""
                )
                assert both is not None  # read_report keeps no other
                left, right = (
                    "; ".join(pseudonym("name", x) for x in party_names(s)) for s in both
                )
                j["style"] = [
                    left or "TESTOWNER",
                    "vs.",
                    f"{right or 'TESTOWNER'} {occupants}".strip(),
                ]
        return canonical_json(data)

    def health(self) -> HealthReport:
        try:
            found = self.reports()
        except (RuntimeError, OSError) as exc:
            return HealthReport(self.source_id, False, self.client.now(), repr(exc))
        return HealthReport(self.source_id, True, self.client.now(), f"{len(found)} reports")

    # -- rows ---------------------------------------------------------------------------
    def normalize(self, fetched: Fetched) -> Iterator[NormalizedRow]:
        cases: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for report in json.loads(fetched.content)["reports"]:
            for j in report["judgments"]:
                if kind_key(j["kind"]) not in self.config.skip_kinds:
                    cases[j["number"]].append(j)
        for number in sorted(cases):
            yield from self._case(fetched, number, cases[number])

    def _case(
        self, fetched: Fetched, number: str, entries: list[dict[str, Any]]
    ) -> Iterator[NormalizedRow]:
        cfg = self.config
        today = fetched.retrieved_at.astimezone(UTC).date()
        uid = f"{cfg.uid_prefix}:{number}"
        ctx = RecordContext(fetched, cfg.county_fips, number, "activity_report_case", entries)
        yield ctx.source_record()
        style = " ".join(" ".join(entries[0]["style"]).split())
        court = re.sub(r"[^a-z0-9]", "", number.rsplit("-", 1)[-1].lower())
        yield ctx.fact(
            "court_case", case_uid=uid,
            court_id=f"{cfg.uid_prefix}.{court}" if len(court) == 1 else cfg.uid_prefix,
            case_number_raw=number, case_number_norm=number, case_type="civil",
            nature_of_suit=entries[0]["kind"] or None, filed_on=None, closed_on=None, status=None,
        )  # fmt: skip
        defendants: list[str] = []
        both = sides(style)
        for role, side in zip(("plaintiff", "defendant"), both or (), strict=False):
            for name in party_names(side):
                party_id = stable_id(self.source_id, uid, role, clean(name))
                nc = classify(name)
                yield ctx.fact(
                    "party", party_id=party_id, raw_name=name, party_kind=nc.party_kind,
                    org_form=nc.org_form, org_name_norm=nc.org_name_norm, address_id=None,
                )  # fmt: skip
                yield ctx.fact("case_party", case_uid=uid, party_id=party_id, role=role)
                if role == "defendant" and party_id not in defendants:
                    defendants.append(party_id)
        done: set[str] = set()
        for e in entries:
            on = us_date(e["date"])
            jtype, method = SECTIONS[e["section"]]
            if on is None or on > today:
                yield ctx.fact("data_issue", issue_code="judgment_date_missing",
                               target_table="judgment", detail={"case_uid": uid})  # fmt: skip
                continue
            kind = kind_key(e["kind"])
            money = kind == DEBT_KIND or (kind in cfg.money_kinds and jtype != "consent")
            if not money or _OCCUPANTS.search(style):
                jtype = "other"  # the report does not say that money was awarded
            jid = f"{uid}:{on.isoformat()}:{method}"
            if jid in done:  # the same judgment printed in two reports
                continue
            done.add(jid)
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=uid, entered_on=on, principal=None,
                interest=None, costs=None, rate=None, judgment_type=jtype,
                lien_instrument_uid=None,
            )  # fmt: skip
            yield ctx.fact(
                "judgment_detail", judgment_uid=jid, entry_method=method,
                court_level=cfg.court_level, service_method=None, served_on=None,
                defendant_appeared=None, defendant_represented=None, vacate_motion_on=None,
                vacate_result=None, appeal_filed_on=None, appeal_result=None,
            )  # fmt: skip
            yield from obligor_rows(ctx, jid, defendants if jtype in AGAINST_DEFENDANTS else [])


def adapter_for(cfg: OcaConfig) -> type[OcaReports]:
    return type("OcaReports_" + cfg.source_id.replace(".", "_"), (OcaReports,),
                {"config": cfg, "source_id": cfg.source_id, "__module__": __name__})  # fmt: skip


def all_oca_reports_adapters(directory: Path = COURTS_DIR) -> list[type[OcaReports]]:
    return [adapter_for(load_config(p)) for p in config_paths(directory)]
