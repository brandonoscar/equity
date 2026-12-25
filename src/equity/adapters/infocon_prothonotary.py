"""Pennsylvania prothonotaries on INFOCON's public inquiry: judgments by the day they were entered.

Lackawanna County's Clerk of Judicial Records publishes the terminal screens of its courthouse
as web pages (config/courts_state/pa.<county>.civil_judgments.yaml, platform
infocon_prothonotary), without an account, fee or CAPTCHA. Every page is one form, and a request
presses one key on it (Enter, Page Down, F5, F12):

    <base>LPAXX01D.aspx                 opening message, then the list of offices
      Enter, option 001.  Enter, option J   the prothonotary's judgment index
      F5                                the filter: entry date from and to
      Enter                             the index of those days, 9 rows a page: a judgment debtor,
                                        the case, the time, what was entered and its amount
      Enter with rows marked            the marked cases one after another, F12 for the next:
                                        filed date, case type, parties, disposition, and every
                                        index line of the case (Page Down for the next four)

The index is by entry date, so a judgment is found on its own day whenever its case was filed.
Its rows are judgments, municipal and tax liens, writs, orders and satisfactions; the adapter
opens a case only for rows that enter a judgment or a state or federal tax lien (config
`case_types`, the first words of what was entered; tax liens are judgment_type 'other', as in the
other Pennsylvania counties). The other rows are counted, not kept: municipal liens (a water or
refuse bill on one property) are as many as all the judgments together.

Rows of one case, time, kind and amount are one judgment, owed by every name the index gives for
it; the creditors are the parties on the other side of the case. A judgment against a garnishee
(a bank or employer that holds the debtor's money) is not the debtor's: counted, not kept. The
case's disposition (satisfied, vacated) and its execution date become events when the case has a
single judgment, as the page does not say which one they belong to; otherwise data_issue
'satisfaction_unmatched'. An amount of $.00 is no amount (data_issue 'judgment_amount_unread').

A judgment satisfied after its day was read shows only when that day is fetched again.

No addresses: each party has a page for one, two more requests a debtor, but none of 29 debtors
sampled from 2019 to 2026 had a street there and three had a city and ZIP code. The debtors are
known by name and county only.

Not read or not kept (data minimization): restitution in criminal cases, custody and support
matters (config `excluded_case_types`), attorneys, document images; the site itself hides
protection from abuse, mental health, minors' settlements and sealed cases.

case_uid carries the entry day: a case with judgments on two days is in two partitions.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urljoin

import yaml

from equity.adapters.base import NormalizedRow
from equity.adapters.caselook_courts import (
    COURTS_DIR,
    MAX_BROKEN,
    CaseLook,
    CaseLookConfig,
    SessionLost,
    config_paths,
    day_of,
    load_config,
    money,
    text,
)
from equity.adapters.rows import RecordContext, canonical_json
from equity.matching.orgs import clean

PLATFORM = "infocon_prothonotary"
START = "LPAXX01D.aspx"
MAX_PAGES = 1200  # of one day's index (a bulk filing of 3,600 municipal liens took 401)

_FORM = re.compile(r'(?s)<form[^>]*action="([^"]+)"')
_INPUT = re.compile(r"(?s)<input\b.*?>")
_ATTR = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_SELECT = re.compile(r'(?s)<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>')
_CHOSEN = re.compile(r"""<option[^>]*selected[^>]*value=["']([^"']*)["']""")
_CAPTCHA = re.compile(r"(?i)captcha|turnstile|just a moment")
_FIELD = re.compile(  # one value; not a block of the page, which holds other fields
    r'(?s)<(span|div)\b[^>]*?id="(?:CenPH_|ctl00\$CenPH\$)(\w+?)_(\w+)(?:\.(\d+))?"[^>]*>'
    r"((?:(?!<(?:span|div)\b).)*?)</\1>"
)
_NOTHING = "Search value found no match"
# What the end of a list says: 'More...' or 'Bottom'.
_MORE = re.compile(r'(?s)id="[^"]*_{end}_End"[^>]*>\s*More')
_KINDS = (("CONFESSION", "confession"), ("NOTE", "confession"), ("CONSENT", "consent"),
          ("DEFAULT", "default"), ("ARBITRAT", "arbitration_award"),
          ("VERDICT", "trial"))  # fmt: skip
_GARNISHEE = re.compile(r"\bGARNISHEE\b", re.IGNORECASE)
# The site's words for the two sides; a lien claim has a creditor and debtors.
_CLAIMING, _OWING = ("Plaintiff", "Creditor"), ("Defendant", "Debtor")
_ENDS = {"SATISFIED": "satisfied", "VACATED": "vacated", "STRICKEN": "vacated"}


@dataclass(frozen=True)
class InfoconConfig(CaseLookConfig):
    office: str = ""  # the prothonotary's number on the list of offices
    excluded_case_types: tuple[str, ...] = ()


def load(path: Path) -> InfoconConfig:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return InfoconConfig(**vars(load_config(path)), office=str(d["office"]),
                         excluded_case_types=tuple(map(str, d["excluded_case_types"])))  # fmt: skip


# -- pages ----------------------------------------------------------------------------------
def form(page: str) -> dict[str, str]:
    """The page's fields as a browser would send them."""
    out: dict[str, str] = {}
    for tag in _INPUT.findall(page):
        a = {k.lower(): html.unescape(v or w) for k, v, w in _ATTR.findall(tag)}
        if a.get("name") and a.get("type", "text").lower() in ("hidden", "text"):
            out[a["name"]] = a.get("value", "")
    for name, options in _SELECT.findall(page):
        chosen = _CHOSEN.search(options)
        out[html.unescape(name)] = chosen.group(1) if chosen else ""
    return out


def records(page: str, name: str) -> list[dict[str, str]]:
    """The rows of one list on the page (e.g. CASDTA2), with the page's number for each."""
    rows: dict[str, dict[str, str]] = {}
    for _, record, field, number, value in _FIELD.findall(page):
        if record == name and number:
            rows.setdefault(number, {"row": number})[field] = text(value)
    return [rows[n] for n in sorted(rows, key=int)]


def record(page: str, name: str) -> dict[str, str]:
    """The single fields of one block of the page (e.g. SCHCTL1)."""
    return {field: text(value) for _, block, field, number, value in _FIELD.findall(page)
            if block == name and not number}  # fmt: skip


def more(page: str, name: str) -> bool:
    return re.search(_MORE.pattern.replace("{end}", name), page) is not None


def on_day(value: str) -> str:
    return "" if value in ("", "00/00/0000") else value


def parties_of(page: str) -> list[dict[str, str]]:
    return [
        {"row": r["row"], "side": r.get("STYPE", "").title(), "name": r["SNAM"],
         "address": "", "city": "", "outcome": ""}
        for r in records(page, "SCHDTA1") if r.get("SNAM")
    ]  # fmt: skip


class InfoconProthonotary(CaseLook):
    """Base class; adapter_for() makes one subclass per county config."""

    source_id: ClassVar[str] = "infocon_prothonotary.base"
    config: ClassVar[InfoconConfig]
    max_rows: ClassVar[int | None] = None
    _screen: tuple[str, str] = ("", "")  # (address, page) of the screen the session is on
    _at_index: bool = False  # the session is on the index of a day that was read to its end

    # -- fetching ---------------------------------------------------------------------------
    def _show(self, url: str, fields: Mapping[str, str] | None = None) -> str:
        r = self.client.get(url) if fields is None else self.client.post_form(url, fields)
        page = r.content.decode("utf-8", "replace")
        if _CAPTCHA.search(page):
            raise RuntimeError(f"{self.source_id}: the site now shows a CAPTCHA; stop")
        action = _FORM.search(page)
        if r.status != 200 or action is None:
            raise SessionLost(f"HTTP {r.status}, no screen")
        # Each screen lives in its own folder, and the form's address is relative to it.
        landed = self.transport.landed if self.transport is not None else r.url
        self._screen = (urljoin(landed, html.unescape(action.group(1))), page)
        return page

    def _press(self, key: str, **values: str) -> str:
        """Press a key on the current screen, with values typed into it."""
        url, page = self._screen
        fields = form(page)
        control = next((n for n in fields if n.startswith("ctl00$FKeyPH$")), None)
        if control is None:
            raise SessionLost("a screen without keys")
        fields[control] = key
        for name, value in values.items():
            if f"ctl00$CenPH${name}" not in fields:
                raise SessionLost(f"a screen without {name}")
            fields[f"ctl00$CenPH${name}"] = value
        return self._show(url, fields)

    def _index(self, day: date) -> str:
        """The first page of the day's judgment index: from the index of the day read before
        when that day ended well, else in a new session."""
        go_on, self._at_index = self._at_index, False
        if go_on:
            try:
                self._press("F12")  # to the index without a filter
                return self._filtered(day)
            except SessionLost:
                pass  # it expired
        if self.cookies is not None:
            self.cookies.clear()
        self._show(urljoin(self.config.base_url, START))
        self._press("Enter")
        self._press("Enter", MNULIN_OPTION=self.config.office)
        self._press("Enter", PRMPT_OPT="J")
        return self._filtered(day)

    def _filtered(self, day: date) -> str:
        self._press("F5")
        said = f"{day:%m/%d/%Y}"
        page = self._press("Enter", POS2DT_WKFDT=said, POS2DT_WKTDT=said, POS2DT_WKPC="A")
        if "CASDTA2" not in page:
            raise SessionLost("not the filtered index")
        return page

    def entered(self, said: str, amount: str) -> bool:
        """Whether an index row enters a judgment for money, or a tax lien. A final judgment
        without an amount settles a title or a right, not a debt."""
        said = said.upper()
        return said.startswith(self.config.case_types) and bool(
            "FINAL" not in said or money(amount)
        )

    def excluded(self, case: Mapping[str, Any]) -> bool:
        """By creditor; the Commonwealth's tax liens stay, its other judgments do not."""
        if any("LIEN" in x["text"].upper() for x in case["judgments"]):
            return False
        return super().excluded(case)

    def _read(self, page: str) -> dict[str, Any]:
        """The case on the screen, with every line of its judgment history (four a screen)."""
        top, parties = record(page, "SCHCTL1"), parties_of(page)
        found = records(page, "SCHDTA2")
        while more(page, "SCHDTA2"):
            page = self._press("PgDn")
            following = records(page, "SCHDTA2")
            if record(page, "SCHCTL1").get("PCASE") != top["PCASE"] or not following \
                    or following[0]["row"] == found[-1]["row"]:  # fmt: skip
                raise SessionLost("the judgment history does not go on")
            found += following
        lines = [
            {"text": x.get("JSDESC", ""), "amount": x.get("JSJAMT", ""), "name": x["JSNAM"]}
            for x in found if x.get("JSNAM")
        ]  # fmt: skip
        return {
            "number": top["PCASE"], "filed": on_day(top.get("FDATE", "")), "judged": "",
            "cause": top.get("DCADES", ""), "status": top.get("HDCDES", ""),
            "ended": on_day(top.get("SATDAT", "")), "executed": on_day(top.get("EXDTE", "")),
            "parties": parties, "lines": lines, "docket": [],
        }  # fmt: skip

    def _open_cases(self, rows: list[dict[str, str]], read: dict[str, Any], failed: Any) -> None:
        """Read the cases of these index rows; ends on the index page they are on."""
        self._press("Enter", **{f"CASDTA2_S2SEL.{r['row']}": "1" for r in rows})
        for r in rows:
            number = r["S2CASE"]
            try:
                page = self._screen[1]
                if record(page, "SCHCTL1").get("PCASE") != number:
                    raise SessionLost("another case than the one marked")
                read[number] = self._read(page)
                self._press("F12")
            except SessionLost:
                failed[number] += 1
                raise
        if "CASDTA2" not in self._screen[1]:
            raise SessionLost("not back at the index")

    def _day(self, day: date, limit: int, read: dict[str, Any], failed: Any) -> dict[str, Any]:
        """The day's cases; `read` and `failed` carry over when a lost session starts it again."""
        page = self._index(day)
        left_out = {"no_judgment": 0, "garnishee": 0, "creditor": 0, "case_type": 0}
        entries: dict[str, list[dict[str, str]]] = {}
        broken: list[str] = []
        listed = 0
        for _ in range(MAX_PAGES):
            rows = [r for r in records(page, "CASDTA2") if r.get("S2CASE")]
            if any(r.get("S2FDT") != f"{day:%m/%d/%Y}" for r in rows):
                raise RuntimeError(f"{self.source_id}: the index shows another day than {day}")
            if not rows and (listed or _NOTHING not in page):
                raise SessionLost("a page of the index without rows")
            listed += len(rows)
            fresh: dict[str, dict[str, str]] = {}
            for r in rows:
                if not self.entered(r["S2JDSC"], r.get("S2JAMT", "")):
                    left_out["no_judgment"] += 1
                    continue
                name = " ".join(x for x in (r.get("S2NAM1", ""), r.get("S2NAM2", "")) if x)
                if _GARNISHEE.search(name):
                    left_out["garnishee"] += 1
                    continue
                entries.setdefault(r["S2CASE"], []).append({
                    "name": name, "text": r["S2JDSC"], "time": r.get("S2FTM", ""),
                    "amount": r.get("S2JAMT", ""),
                })  # fmt: skip
                if r["S2CASE"] not in read:
                    fresh.setdefault(r["S2CASE"], r)
            for number in [n for n in fresh if failed[n] >= 2]:
                if number not in broken:
                    broken.append(number)
                del fresh[number]
            if len(broken) > MAX_BROKEN:
                raise SessionLost(f"{len(broken)} cases could not be read")
            if fresh:
                self._open_cases(list(fresh.values()), read, failed)
            if not more(page, "CASDTA2") or (limit and len(read) >= limit):
                break
            page = self._press("PgDn")
        else:
            raise RuntimeError(f"{self.source_id}: {day} has more than {MAX_PAGES} pages")
        self._at_index = True
        kept: list[dict[str, Any]] = []
        for number, found in entries.items():
            if number not in read or (limit and len(kept) >= limit):
                continue
            case = {**read[number], "judged": f"{day:%m/%d/%Y}", "judgments": found}
            if case["cause"].upper().startswith(self.config.excluded_case_types):
                left_out["case_type"] += 1
            elif self.excluded(case):
                left_out["creditor"] += 1
            else:
                kept.append(case)
        return {"day": day.isoformat(), "total": listed, "listed": listed,
                "cases_opened": len(read), "left_out": left_out, "broken": broken,
                "cases": kept}  # fmt: skip

    def case_type(self, number: str) -> str:
        return "civil"

    @classmethod
    def scrub_fixture(cls, content: bytes) -> bytes:
        import json

        from equity.adapters.record import pseudonym

        data = json.loads(content)
        for case in data["cases"]:
            for x in (*case["parties"], *case["judgments"], *case["lines"]):
                x["name"] = pseudonym("name", clean(x["name"]))
        return canonical_json(data)

    # -- normalizing ------------------------------------------------------------------------
    def case_uid(self, case: Mapping[str, Any]) -> str:
        day = day_of(case["judged"])
        return f"{self.config.case_prefix}:{case['number']}:{day:%Y%m%d}"

    def _trial(self, ctx: RecordContext, case: Mapping[str, Any]) -> Iterator[NormalizedRow]:
        yield ctx.source_record()
        entered = day_of(case["judged"])
        assert entered is not None  # the partition's own day
        groups: dict[tuple[str, str, str], list[str]] = {}
        for x in case["judgments"]:
            groups.setdefault((x["time"], x["text"].upper(), x["amount"]), []).append(x["name"])
        parties = [p for p in case["parties"] if clean(p["name"])]
        by_name = {clean(p["name"]): p for p in reversed(parties)}
        jids: list[str] = []
        seen: set[tuple[str, str]] = set()
        for n, ((_, said, amount), indexed) in enumerate(groups.items(), start=1):
            debtors = [
                by_name.get(clean(name), {"side": "Defendant", "name": name, "address": "",
                                          "city": "", "outcome": ""})
                for name in indexed if clean(name)
            ]  # fmt: skip
            # A judgment on a counterclaim is against the plaintiff, for the defendant.
            counter = all(any(w in p["side"] for w in _CLAIMING) for p in debtors)
            opposite = _OWING if counter else _CLAIMING
            creditors = [p for p in parties if any(w in p["side"] for w in opposite)]
            jid = f"{self.case_uid(case)}:J{n}"
            if not debtors:
                yield ctx.fact("data_issue", issue_code="judgment_sides_unread",
                               target_table="judgment",
                               detail={"case": case["number"], "judgment": n})  # fmt: skip
                continue
            for row in self._case(ctx, case, debtors, creditors, jid):
                # A second judgment repeats neither the case nor the parties it shares.
                if (key := (row.table, repr(sorted(row.row.items())))) not in seen:
                    seen.add(key)
                    yield row
            jids.append(jid)
            principal = money(amount) or None
            lien = "LIEN" in said
            yield ctx.fact(
                "judgment", judgment_uid=jid, case_uid=self.case_uid(case), entered_on=entered,
                principal=principal, interest=None, costs=None, rate=None,
                judgment_type="other" if lien else "money", lien_instrument_uid=None,
            )  # fmt: skip
            magistrate = said.endswith("DJ")
            how = next((m for word, m in _KINDS if word in said), "unknown")
            yield self._detail(ctx, jid, "justice" if magistrate else self.config.court_level, how)
            if principal is None:
                yield ctx.fact("data_issue", issue_code="judgment_amount_unread",
                               target_table="judgment", detail={"judgment_uid": jid})  # fmt: skip
            kind = (
                "transcript"
                if magistrate
                else "certified_copy"
                if lien or "FOREIGN" in said
                else None
            )
            yield ctx.fact(
                "judgment_lien_filing", judgment_uid=jid, county_fips=self.config.fips,
                venue="court", filing_kind=kind or "docketed", filed_on=entered,
                instrument_uid=None, index_reference=f"{self.config.name} {case['number']}",
            )  # fmt: skip
        yield from self._events(ctx, case, jids)

    def _events(
        self, ctx: RecordContext, case: Mapping[str, Any], jids: list[str]
    ) -> Iterator[NormalizedRow]:
        """The case's end and execution, when it can only be this judgment's."""
        event, on = _ENDS.get(case["status"].upper()), day_of(case["ended"])
        amounts = {(x["text"].upper(), x["amount"]) for x in case["lines"]
                   if self.entered(x["text"], x["amount"])}  # fmt: skip
        if len(jids) == 1 and len(amounts) <= 1:
            if event and on:
                yield ctx.fact("judgment_event", judgment_uid=jids[0], event=event,
                               event_date=on, amount=None)  # fmt: skip
            if (writ := day_of(case["executed"])) is not None:
                yield ctx.fact("judgment_event", judgment_uid=jids[0], event="execution_issued",
                               event_date=writ, amount=None)  # fmt: skip
        elif event and jids:
            yield ctx.fact("data_issue", issue_code="satisfaction_unmatched",
                           target_table="judgment_event",
                           detail={"case": case["number"], "judgments": len(amounts),
                                   "event": event, "on": case["ended"]})  # fmt: skip


def adapter_for(cfg: InfoconConfig) -> type[InfoconProthonotary]:
    return type(
        "Infocon_" + cfg.source_id.replace(".", "_"), (InfoconProthonotary,),
        {"config": cfg, "source_id": cfg.source_id, "__module__": __name__},
    )  # fmt: skip


def all_infocon_adapters(directory: Path = COURTS_DIR) -> list[type[InfoconProthonotary]]:
    return [adapter_for(load(p)) for p in config_paths(directory, PLATFORM)]
