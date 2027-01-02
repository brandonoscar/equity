"""A private search page: type a name, an address or a parcel number and see the property, the
debts, the owners and the linked names in one place (docs/search_page.md).

    uv run python -m equity.search_page_web --db data/wv.duckdb               # 127.0.0.1:8765
    uv run python -m equity.search_page_web --db data/wv.duckdb --read-dates  # once per build

It answers on this machine only (127.0.0.1), and there is no option to change that: hosting and
logins are the owner's decision. It opens the index read-only (equity.search_page: no model, no
writes), loads nothing from the internet and keeps no log of what was asked.
"""

from __future__ import annotations

import argparse
import json
import queue
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TypeVar
from urllib.parse import parse_qs, urlencode, urlsplit

import duckdb

from equity import search_page as sp
from equity.search_index import connect

T = TypeVar("T")
HOST = "127.0.0.1"  # this machine only: never an option
PORT = 8765
OFF_ROLL = 0.05  # say so on a property's page when more than this share of numbers is off the roll
READERS = 4  # questions answered at once
THREADS = 2  # processor threads each may use, so several people do not queue for them

CSS = """
:root{color-scheme:light dark;--bg:#fff;--ink:#14161a;--soft:#5a626b;--line:#d9dde1;
--field:#0b4a4f;--on:#fff;--link:#0b5d63;--warn:#8a3b00;--warnbg:#fff3e6;--mark:#eef4f4}
@media(prefers-color-scheme:dark){:root{--bg:#0f1416;--ink:#e9edef;--soft:#a3adb5;--line:#2c353a;
--field:#0b3538;--link:#7fd0d6;--warn:#ffc48a;--warnbg:#33231a;--mark:#172225}}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
a{color:var(--link)}main,.in{max-width:1180px;margin:0 auto;padding:0 max(16px,3vw)}
header{background:var(--field);color:var(--on);padding:14px 0}header a{color:var(--on)}
header .in{display:flex;flex-wrap:wrap;gap:10px 18px;align-items:center}
form{display:flex;flex-wrap:wrap;gap:8px;flex:1 1 420px}
input,select,button{font:inherit;min-height:44px;border-radius:4px;border:1px solid var(--line);
padding:0 12px;background:var(--bg);color:var(--ink)}
input{flex:3 1 240px}select{flex:1 1 130px}button{background:var(--ink);color:var(--bg)}
:focus-visible{outline:3px solid #e0a100;outline-offset:1px}
main{padding-top:22px;padding-bottom:60px}
h1{font-size:30px;line-height:1.15;margin:0 0 4px;overflow-wrap:anywhere}
h2{font-size:20px;margin:34px 0 6px}p{margin:6px 0;max-width:76ch}
.soft{color:var(--soft)}.small{font-size:14px}
.note{background:var(--warnbg);color:var(--warn);padding:10px 14px;margin:12px 0;max-width:none}
.facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px 24px;
margin:18px 0;padding:14px 0;border-block:1px solid var(--line)}
.facts b{display:block;font-size:22px;line-height:1.25;overflow-wrap:anywhere}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%}
th,td{text-align:left;vertical-align:top;padding:8px 14px 8px 0;border-bottom:1px solid var(--line)}
th{font-size:14px;color:var(--soft);font-weight:600}th{vertical-align:bottom}
td.n,th.n{text-align:right}td.n{white-space:nowrap}details .ref{max-width:26ch}
.ref{font-size:13px;color:var(--soft);overflow-wrap:anywhere}
.tag{display:inline-block;background:var(--mark);padding:1px 7px;border-radius:3px;font-size:14px}
details>summary{cursor:pointer;padding:6px 0}
"""


# -- drawing -----------------------------------------------------------------------------------


def e(x: Any) -> str:
    return escape("" if x is None else str(x), quote=True)


def money(x: Any) -> str:
    """As printed: cents when there are any."""
    return "" if x is None else f"${float(x):,.2f}".removesuffix(".00")


def link(path: str, text: Any, **q: str | None) -> str:
    args = {k: v for k, v in q.items() if v}
    return f'<a href="{e(path + "?" + urlencode(args))}">{e(text)}</a>'


def table(heads: list[str], rows: Iterable[list[str]], numeric: Iterable[int] = ()) -> str:
    """Cells are HTML already escaped by the caller."""
    num = set(numeric)

    def cell(tag: str, i: int, x: str) -> str:
        return f"<{tag}{' class=n' if i in num else ''}>{x}</{tag}>"

    head = "".join(cell("th", i, e(h)) for i, h in enumerate(heads))
    body = "".join("<tr>" + "".join(cell("td", i, c) for i, c in enumerate(r)) + "</tr>"
                   for r in rows)  # fmt: skip
    return (f'<div class=scroll><table><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")  # fmt: skip


def place(p: dict[str, Any]) -> str:
    tail = " ".join(str(x) for x in (p.get("city"), p.get("zip5")) if x)
    return ", ".join(str(x) for x in (sp.street_of(p), tail) if x)


KEPT_OUT = ("Child-support, medical and hospital liens and bills, and cases about children or "
            "protective orders, are held and never shown under a name.")  # fmt: skip


def value_of(p: dict[str, Any]) -> str:
    """The value as the source prints it, saying appraised or assessed, and its year."""
    for kind, word in (("appraised_total", "appraised"), ("assessed_value", "assessed")):
        if p.get(kind) is not None:
            said = money(p[kind])
            others = dict.fromkeys(money(v) for v in p.get("other_values", ()))
            others.pop(said, None)
            return (f"{said} {word}" + (f", {p['tax_year']}" if p.get("tax_year") else "")
                    + "".join(f" (another list says {v})" for v in others))  # fmt: skip
    return "No value, or $0, printed"


def parcel_table(rows: list[dict[str, Any]]) -> str:
    def value(p: dict[str, Any]) -> str:
        if p["on_roll"]:
            return value_of(p)
        off = "not on the property roll held here"
        return f"{value_of(p)}; {off}" if p["value_source"] else off

    return table(["Property", "County", "Owner of record", "Value"], [
        [link("/parcel", place(p) or "no street address held", id=p["parcel_uid"])
         + f'<div class=ref>{e(p["parcel_uid"])}</div>',
         e(sp.county_name(p["parcel_uid"])),
         "<br>".join(few([e(o) for o in p["owners"]], 6)),
         e(value(p))] for p in rows])  # fmt: skip


def few(cells: list[str], most: int) -> list[str]:
    """The first `most`, and how many more there are."""
    more = len(cells) - most
    return [*cells[:most], f"and {more:,} more"] if more > 0 else cells


def counted(got: dict[str, Any]) -> str:
    """How many there are, and how many are drawn when that is fewer."""
    n, shown = got["total"], len(got["rows"])
    return f"{n:,}" + (f", the first {shown} shown" if shown < n else "")


def paper_name(d: dict[str, Any]) -> str:
    """The paper as its county calls it, then the kind it is filed under here."""
    printed = str(d["doc_type_raw"] or "").strip()
    kind = str(d["doc_type"] or "").replace("_", " ").lower()
    over = d.get("ended") or ("paid off" if d["released"] else "")
    paid = f"<br><span class=tag>{e(over)}</span>" if over else ""
    if not printed or printed.lower() == kind:
        return e(printed or kind.capitalize()) + paid
    return f"{e(printed)}{paid}<div class=ref>filed here as {e(kind)}</div>"


def amount_of(d: dict[str, Any]) -> str:
    if len(d.get("amounts") or []) > 1:
        return " or ".join(money(x) for x in d["amounts"])
    if d.get("amount") is not None:
        return money(d["amount"])
    if d.get("consideration") is not None:
        return f"{money(d['consideration'])} price"
    return "<span class=soft>none printed</span>"


def paper_table(docs: list[dict[str, Any]]) -> str:
    """Papers with the names on each; a place printed with no name is not one."""
    return table(["Date", "Paper", "Amount", "Names on it"], [
        [e(sp.printed_date(d["recorded_on"])), paper_name(d) + cite(d), amount_of(d),
         "names withheld" if d["restricted"]
         else "<br>".join(few([f"{names_link(x)} <span class=soft>{e(x['role'])}</span>"
                               for x in d["parties"] if x["raw_name"] != sp.CITED], 40))]
        for d in docs], (2,))  # fmt: skip


def debts_of(x: dict[str, Any]) -> str:
    """Debt papers under a name, never called open: how many are paid off, and how many do not
    print which side the name is on."""
    said = (("paid", "paid off"), ("unsided", "more, side not printed"))
    more = [f"{x[k]:,} {t}" for k, t in said if x[k]]
    return f"{x['debts']:,}" + "".join(f"<div class=ref>{e(m)}</div>" for m in more)


def judgments_of(x: dict[str, Any]) -> str:
    """Court judgments against a name, and those that name it and do not say who owes."""
    said = (("ended", "satisfied or vacated"), ("unsaid", "more, court does not say who owes"))
    more = [f"{x[k]:,} {t}" for k, t in said if x[k]]
    return f"{x['judged']:,}" + "".join(f"<div class=ref>{e(m)}</div>" for m in more)


def case_name(d: dict[str, Any]) -> str:
    """A court case as its court prints it: the kind, its number and what became of it."""
    kind = d["nature_of_suit"] or d["case_type"] or "court case"
    over = f", {sp.printed_date(d['ended_on'])}" if d["ended_on"] else ""
    marks = [f"{d['ended']}{over}"] if d["ended"] else []
    marks += [str(d["status"])] if d["status"] else []
    marks += [f"closed {d['closed_on']}"] if d["closed_on"] else []
    ref = f"{d['source_id']}:{d['judgment_uid'] or d['case_uid']}"
    return (e(str(kind).capitalize()) + f"<div>{e(d['case_number'] or 'no number printed')}</div>"
            + "".join(f"<div><span class=tag>{e(m)}</span></div>" for m in marks)
            + f"<details><summary class=ref>record</summary><div class=ref>{e(ref)}</div>"
            "</details>")  # fmt: skip


def sum_of(d: dict[str, Any]) -> str:
    """A judgment's amount as its court prints it, interest and costs apart."""
    if d["judgment_uid"] is None:
        return "<span class=soft>no judgment held</span>"
    out = []
    for x in d["sums"] or [{}]:
        said = money(x["principal"]) if x.get("principal") else "none printed"
        more = [f"plus {money(x[k])} {k}" for k in ("interest", "costs") if x.get(k)]
        out.append(f"<div>{e(said)}</div>" + "".join(f"<div class=ref>{e(m)}</div>" for m in more))
    if len(d["sums"]) > 1:
        out.append("<div class=ref>stored more than once, with different amounts</div>")
    return "".join(out)


def ends(found: list[str]) -> str:
    return f"some records end {', '.join(found)}" if found else ""


def cite(d: dict[str, Any]) -> str:
    return f"<div class=ref>{e(d['source_id'])} {e(d['instrument_uid'])}</div>"


def names_link(row: dict[str, Any]) -> str:
    return link("/name", row["raw_name"], key=row["name_key"]) if row["name_key"] else e(
        row["raw_name"])  # fmt: skip


class Page:
    """Draws every page from what equity.search_page finds. `cover` is read once, at start."""

    def __init__(self, cover: dict[str, Any]) -> None:
        self.cover = cover
        self.by_fips = {c["fips"]: c for c in cover["counties"]}

    def county(self, c: dict[str, Any], short: bool = False) -> str:
        """A county's name, with its state when the file holds several."""
        name = str(c["county"]).removesuffix(" County") if short else str(c["county"])
        return f"{name}, {c['state']}" if len(self.cover["states"]) > 1 else name

    def listed(self, some: list[dict[str, Any]]) -> str:
        """Counties by name; many of them in several states, how many in each state."""
        if len(self.cover["states"]) < 2 or len(some) <= 12:
            return ("; " if len(self.cover["states"]) > 1 else ", ").join(
                self.county(c, True) for c in some)  # fmt: skip
        n = Counter(c["state"] for c in some)
        whole = Counter(c["state"] for c in self.cover["counties"])
        return ", ".join(f"{k} {v} of {whole[k]}" for k, v in sorted(n.items()))

    def shell(self, title: str, body: str, q: str = "", how: str = "auto",
              county: str | None = None) -> str:  # fmt: skip
        kinds = "".join(
            f'<option value={k}{" selected" if k == how else ""}>{t}</option>'
            for k, t in (("auto", "Anything"), ("name", "Name"), ("address", "Address"),
                         ("parcel", "Parcel number")))  # fmt: skip
        places = '<option value="">All counties</option>' + "".join(
            f'<option value={c["fips"]}{" selected" if c["fips"] == county else ""}>'
            f"{e(self.county(c))}</option>" for c in self.cover["counties"])  # fmt: skip
        return (
            f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{e(title)}</title>"
            '<meta name=viewport content="width=device-width,initial-scale=1">'
            f"<style>{CSS}</style></head><body><header><div class=in>"
            '<a href="/">Property search</a>'
            '<form action="/search"><input id=q name=q autofocus autocomplete=off required '
            f'maxlength={sp.MAX_QUERY} aria-label="Name, address or parcel number" '
            f'placeholder="Name, address or parcel number" value="{e(q)}">'
            f'<select id=how name=how aria-label="What you typed">{kinds}</select>'
            f'<select id=county name=county aria-label=County>{places}</select>'
            "<button>Search</button></form>"
            '<a href="/coverage">What it covers</a></div></header>'
            f"<main>{body}</main></body></html>"
        )  # fmt: skip

    def age(self) -> str:
        c = self.cover
        old = min((x["oldest_read"] for x in c["counties"] if x["oldest_read"]), default=None)
        new = max((x["newest_read"] for x in c["counties"] if x["newest_read"]), default=None)
        read = "When each source was read is not known here (run --read-dates)."
        if old:
            read = f"The records were read from their sources between {old} and {new}."
        return f"{read} This search file was made on {c['made']}. It does not update itself."

    def home(self) -> str:
        c = self.cover
        some = [x for x in c["counties"] if x["properties"]]
        books = [x for x in c["counties"] if x["papers"]]
        lists = [x for x in c["counties"] if x["lists"]]
        facts = [
            (f"{len(some)} of {len(c['counties'])}", "counties with property records"),
            (f"{sum(x['properties'] for x in some):,}", "properties"),
            (f"{len(books)} of {len(c['counties'])}", "counties with recorded papers"),
            (f"{len(lists)} of {len(c['counties'])}", "counties with tax and code lists"),
        ]
        if sales := sum(x["sales"] for x in (*c["counties"], c["nowhere"])):
            facts.append((f"{sales:,}", "sales listed by assessors or the state"))
        if court := [x for x in c["counties"] if x["judgments"]]:
            facts.append((f"{len(court)} of {len(c['counties'])}", "counties with court judgments"))
        return self.shell("Property search", (
            f"<h1>Search {e(', '.join(c['states']) or 'nothing')} property, debts and names</h1>"
            "<p>Type a name, a street address or a parcel number above.</p>"
            + self.facts(facts) + f"<p>{e(self.age())}</p>" + self.gaps()
            + '<p><a href="/coverage">County by county</a></p>'))  # fmt: skip

    @staticmethod
    def facts(rows: list[tuple[str, str]]) -> str:
        return "<div class=facts>" + "".join(
            f"<div><b>{e(v)}</b>{e(k)}</div>" for v, k in rows) + "</div>"  # fmt: skip

    def gaps(self) -> str:
        """What a blank answer does not mean."""
        c = self.cover
        no_book = [x for x in c["counties"] if not x["papers"]]
        say = []
        if len(no_book) == len(c["counties"]):
            say.append("No county's recorded papers are held, so no mortgage or recorded lien "
                       "can show here.")  # fmt: skip
        elif no_book:
            say.append(f"No recorded papers are held for {len(no_book)} counties: "
                       f"{self.listed(no_book)}.")  # fmt: skip
        if court := [x for x in c["counties"] if x["judgments"]]:
            say.append(f"Court judgments are held for {len(court)} of {len(c['counties'])} "
                       f"counties: {self.listed(court)}.")  # fmt: skip
        elif not c["unplaced"] and "court cases" not in c["missing"]:
            say.append("Court cases are held, with no judgments: a case shows that a suit was "
                       "filed, not how it ended.")  # fmt: skip
        if c["unplaced"]:
            say.append(f"{c['unplaced']:,} court judgments are held whose court does not give a "
                       "county.")  # fmt: skip
        bare = sum(x["properties"] - x["addressed"] for x in c["counties"])
        if bare:
            say.append(f"{bare:,} of {sum(x['properties'] for x in c['counties']):,} properties "
                       "are held without their street address: an address finds one only when "
                       "its owner's mailing address, as printed, is that address.")  # fmt: skip
        if adrift := sum(c["nowhere"][k] for k in ("papers", "sales", "lists")):
            say.append(f"{adrift:,} papers and listed sales give no county, so no county's count "
                       "has them.")  # fmt: skip
        lost, loose = (sum(x[k] for x in (*c["counties"], c["nowhere"]))
                       for k in ("lost", "by_name"))  # fmt: skip
        if loose:
            say.append(f"{loose:,} recorded papers print no parcel number, so they can only be "
                       "found by name.")  # fmt: skip
        if lost:
            say.append(f"{lost:,} papers are held with no name and no parcel number: no search "
                       "finds them.")  # fmt: skip
        if c["private"]:
            say.append(KEPT_OUT)
        if c["missing"]:
            say.append(f"No {', '.join(c['missing'])} are in this file.")
        if not c["suppression"]:
            say.append("The private do-not-show list is not on this machine, so no name is hidden.")
        if not say:
            return ""
        return "<p class=note>Finding nothing here never proves there is nothing. " + e(
            " ".join(say)) + "</p>"  # fmt: skip

    def courts(self) -> bool:
        return bool(self.cover["unplaced"]) or any(
            c["judgments"] for c in self.cover["counties"])  # fmt: skip

    def courts_held(self, fips: str | None) -> str:
        """What a page's court judgments were looked for in, for the county it is about or all."""
        held = [c for c in self.cover["counties"] if c["judgments"]]
        if not self.courts():
            return "No court judgments are in this file, so none can show here."
        where = self.by_fips.get(fips or "")
        if where and not where["judgments"]:
            some = " (some held do not give their county)" if self.cover["unplaced"] else ""
            return (f"No court judgments are held for {self.county(where)}, so its own courts' "
                    f"judgments cannot show here{some}.")  # fmt: skip
        if not held:
            return "The courts whose judgments are held do not give a county."
        return (f"Court judgments are held for {len(held)} of {len(self.cover['counties'])} "
                "counties only.")  # fmt: skip

    def coverage(self) -> str:
        rows = []
        for c in self.cover["counties"]:
            span = (f"{sp.printed_date(c['first'])} to {sp.printed_date(c['last'])}"
                    if c["first"] else "")  # fmt: skip
            read = (c["oldest_read"] if c["oldest_read"] == c["newest_read"]
                    else f"{c['oldest_read']} to {c['newest_read']}")  # fmt: skip
            rows.append([
                e(self.county(c)), f"{c['properties']:,}" if c["properties"] else "none held",
                f"{c['addressed']:,}" if c["properties"] else "",
                f"{c['papers']:,}" if c["papers"] else "none held", e(span),
                (f"{c['on_parcel']:,}" if c["papers"] else "") + (
                    f"<div class=ref>{c['off_roll']:,} of the {c['numbers']:,} numbers they print "
                    "are not on the roll</div>" if c["properties"] and c["off_roll"] else ""),
                f"{c['lost']:,}" if c["papers"] or c["lost"] else "",
                f"{c['sales']:,}" if c["sales"] else "none held",
                f"{c['lists']:,}" if c["lists"] else "none held",
                f"{c['judgments']:,}<div class=ref>{e(sp.printed_date(c['judged_first']))} to "
                f"{e(sp.printed_date(c['judged_last']))}</div>" if c["judgments"] else "none held",
                e(read or "not known") + f"<details><summary>{len(c['sources'])} sources</summary>"
                f"<div class=ref>{'<br>'.join(e(x) for x in c['sources'])}</div></details>",
            ])  # fmt: skip
        return self.shell("What it covers", (
            f"<h1>What it covers</h1><p>{e(self.age())}</p>{self.gaps()}"
            + table(["County", "Properties", "With a street address", "Recorded papers",
                     "Dates on the papers",
                     "Papers with a parcel number", "Papers with no name or parcel",
                     "Sales listed by an assessor or the state",
                     "Lines on tax and code lists", "Court judgments",
                     "Read from the source"], rows, (1, 2, 3, 5, 6, 7, 8, 9))))  # fmt: skip

    def results(self, r: dict[str, Any], how: str, county: str | None, took: float) -> str:
        said = f'{e(r["kind"].capitalize())} search for "{e(r["q"])}"'
        where = f" in {e(sp.county_name(county))}" if county else ""
        out = [f"<h1>{said}{where}</h1>"]
        out += [f"<p class=note>{e(x)}</p>" for x in r["notes"]]
        lists = ("parcels", "mailed", "parties", "cited")
        named = r["names"] or r["unread"] or r["kept_back"]
        if not named and not any(r[k]["total"] for k in lists):
            out.append("<p>Nothing found. Check the spelling, or choose what you typed "
                       "in the box above.</p>" + self.gaps())  # fmt: skip
        if r["kept_back"]:
            out.append("<p class=note>A name that fits is on the do-not-show list.</p>")
        if r["parcels"]["total"]:
            out.append(f"<h2>Properties ({counted(r['parcels'])})</h2>"
                       + parcel_table(r["parcels"]["rows"]))  # fmt: skip
        if r["mailed"]["total"]:
            out.append("<h2>Properties whose owner gets mail at this address "
                       f"({counted(r['mailed'])})</h2>"
                       "<p class='soft small'>The property itself may be somewhere else.</p>"
                       + parcel_table(r["mailed"]["rows"]))  # fmt: skip
        if r["parties"]["total"]:
            out.append(f"<h2>Names recorded at this address ({counted(r['parties'])})</h2>"
                       + table(["Name", "Address", "Record"], [
                           [e(p["raw_name"]) if p["raw_name"] == sp.WITHHELD
                            else link("/search", p["raw_name"], q=p["raw_name"], how="name"),
                            e(place(p)), f'<span class=ref>{e(p["ref"])}</span>']
                           for p in r["parties"]["rows"]]))  # fmt: skip
        if r["cited"]["total"]:
            out.append(f"<h2>Lists that print this address ({counted(r['cited'])})</h2>"
                       + paper_table(r["cited"]["rows"]))  # fmt: skip
        if r["names"] or r["unread"]:
            out.append(self.name_list(r, county))
        out.append(f"<p class='soft small'>Answered in {took:.2f} seconds.</p>")
        return self.shell(r["q"], "".join(out), r["q"], how, county)

    def name_list(self, r: dict[str, Any], county: str | None) -> str:
        court = self.courts()
        rows = [
            [link("/name", x["raw_name"], key=x["name_key"], county=county)
             + (f"<div class=ref>{e(ends(x['endings']))}</div>" if x["endings"] else ""),
             e(sp.RULES.get(x["rule"], x["rule"].replace("_", " "))), f"{x['properties']:,}",
             debts_of(x), *([judgments_of(x)] if court else []), f"{x['loans']:,}",
             f"{x['papers']:,}", e(self.places(x["counties"]))]
            for x in r["names"]]  # fmt: skip
        out = (f"<h2>Names ({len(rows)}{' shown' if r['more'] else ''})</h2>"
               "<p class='soft small'>One line is one set of name words, in any order. Two people "
               "can share it, and JR and SR are on the same line.</p>")  # fmt: skip
        if n := r["more"] + r["unread"]:
            wider = "" if len(rows) > sp.MAX_NAMES or not r["more"] else " " + link(
                "/search", "Show more", q=r["q"], how="name", county=county, more="1")  # fmt: skip
            tip = "Type more of the name" + ("." if county else ", or pick a county.")
            hold = (f" {r['unread']:,} of them hold every word you typed, though some name two "
                    "people.") if r["unread"] else ""  # fmt: skip
            out += (f"<p class=note>{n:,} more names are close to it and are not shown.{hold} "
                    f"{tip}{wider}</p>")  # fmt: skip
        return out + table(["Name", "Fits because", "Properties", "Debt papers",
                            *(["Court judgments against"] if court else []), "Mortgages taken",
                            "All papers", "Counties"], rows,
                           range(2, 7 if court else 6))  # fmt: skip

    def places(self, fips: list[str], most: int = 4) -> str:
        names = [self.county(self.by_fips[f], True) if f in self.by_fips
                 else sp.county_name(f) for f in fips]  # fmt: skip
        return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most
                                          else "")  # fmt: skip

    def name(self, p: dict[str, Any], county: str | None, took: float) -> str:
        by: dict[str, list[dict[str, Any]]] = {}
        for d in p["papers"]:
            by.setdefault(d["group"], []).append(d)
        out = [
            f"<h1>{e(p['name'])}</h1><p class=soft>{p['records']:,} records under this name in "
            f"{e(self.places(p['counties'], 8))}</p>",
            "<p class=note>These are records under one name, not proof of one person. Two people "
            "can share a name. Match an address, a middle name or a paper before relying on "
            "it.</p>",
        ]  # fmt: skip
        if county:
            out.append(f"<p class=note>Only {e(sp.county_name(county))} is shown here. "
                       + link("/name", "See every county", key=p["key"]) + "</p>")  # fmt: skip
        if p["flag"]:
            out.append(f"<p class=note>This name is marked {e(p['flag'].replace('_', ' '))}: it "
                       "is not treated as a person who owes.</p>")  # fmt: skip
        if p["endings"]:
            out.append(f"<p class=note>On this page {e(ends(p['endings']))} and others do not end "
                       "the same way. They can be different people: read the name on each "
                       "paper.</p>")  # fmt: skip
        own = p["properties"]
        out.append(f"<h2>Properties owned under this name ({counted(own)})</h2>")
        out.append(parcel_table(own["rows"]) if own["total"] else "<p>None held.</p>")
        out.append(self.court(p, county))
        for g, title in (("owes", "Debts and court orders recorded against this name"),
                         ("unsided", "Debt papers that do not say which side this name is on"),
                         ("loan", "Mortgages and loan papers"),
                         ("payoff", "Payoffs and releases"),
                         ("lent", "Loans this name made"),
                         ("is_owed", "Debts owed to this name"), ("deed", "Deeds"),
                         ("says_lien", "Filed as other, though its printed name says lien"),
                         ("other", "Other papers")):  # fmt: skip
            docs = by.get(g, [])
            if docs or g in ("owes", "loan", "payoff"):
                shown = self.papers(docs, p["key"]) if docs else "<p>None held.</p>"
                if g == "owes" and self.cover["private"]:
                    shown += f"<p class='soft small'>{e(KEPT_OUT)}</p>"
                n = p["counts"].get(g, 0)
                newest = f", the newest {len(docs)} shown" if n > len(docs) else ""
                out.append(f"<h2>{title} ({n:,}{newest})</h2>{shown}")
            if g in ("owes", "loan") and docs:
                out.append(
                    "<p class='soft small'>A payoff may be recorded without naming the paper it "
                    "pays. Check the payoffs below before calling one open.</p>"
                )
        for g, title, unit in (("owner", "Owns a property with them", "properties"),
                               ("paper", "Named on the same paper or court case", "papers"),
                               ("address", "Same mailing address", "sources")):  # fmt: skip
            rows, only = p["linked"][g]["rows"], ""
            if g == "paper" and (
                sum(p["counts"].values()) > len(p["papers"])
                or sum(p["court_counts"].values()) > len(p["court"])
            ):
                only = "Read from the papers and cases shown above only. "
            if g == "owner" and p["properties"]["total"] > sp.MAX_TIED:
                only = f"Read from the first {sp.MAX_TIED:,} properties only. "  # fmt: skip
            if only and not rows:
                out.append(f"<h2>{title}</h2><p class='soft small'>{only}None found there.</p>")
            if rows:
                out.append(f"<h2>{title} ({counted(p['linked'][g])})</h2>"
                           f"<p class='soft small'>{only}"
                           "A lead to follow, not proof of a tie.</p>")  # fmt: skip
                out.append(table(["Name", unit.capitalize()],
                                 [[names_link(x), str(x["n"])] for x in rows], (1,)))  # fmt: skip
        if p["addresses"]:
            out.append("<h2>Addresses printed with this name</h2><p>"
                       + "<br>".join(few([e(a) for a in p["addresses"]], 40)) + "</p>")  # fmt: skip
        if len(p["printed"]) > 1:
            out.append("<p class='soft small'>Also written: "
                       + "; ".join(few([e(x) for x in p["printed"]], 20)) + "</p>")  # fmt: skip
        out.append(f"<p class='soft small'>Answered in {took:.2f} seconds.</p>")
        return self.shell(p["name"], "".join(out), "", "auto", county)

    def court(self, p: dict[str, Any], county: str | None) -> str:
        """The court judgments and cases that name this name, when the file holds any courts."""
        out = []
        for g, title in (("against", "Court judgments against this name"),
                         ("unsaid", "Court judgments that do not say who owes"),
                         ("won", "Court judgments this name won"),
                         ("other", "Court judgments another party owes"),
                         ("case", "Court cases with no judgment held")):  # fmt: skip
            rows = [d for d in p["court"] if d["group"] == g]
            if not rows and not (g == "against" and self.courts()):
                continue
            n = p["court_counts"].get(g, 0)
            newest = f", the newest {len(rows)} shown" if n > len(rows) else ""
            out.append(f"<h2>{title} ({n:,}{newest})</h2>")
            if g == "against":
                out.append(f"<p class='soft small'>{e(self.courts_held(county))}</p>")
            if g == "unsaid":
                out.append("<p class='soft small'>The court lists this name as a party, not "
                           "who won or who owes. Read the case to tell.</p>")  # fmt: skip
            out.append(table(["Date", "Case", "Amount", "Names on it", "County"], [
                [e(sp.printed_date(d["entered_on"] or d["filed_on"]))
                 + ("" if d["entered_on"] else "<div class=ref>filed</div>"),
                 case_name(d), sum_of(d), self.people_on(d["parties"], p["key"]),
                 e(self.places([d["fips"]] if d["fips"] else []))] for d in rows], (2,))
                if rows else "<p>None held.</p>")  # fmt: skip
            if g == "against" and rows:
                out.append("<p class='soft small'>A judgment is marked satisfied only where its "
                           "court's record says so. One with no mark may be paid.</p>")  # fmt: skip
        return "".join(out)

    @staticmethod
    def people_on(parties: list[dict[str, Any]], me: str) -> str:
        who = "<br>".join(
            f"{names_link(x) if x['name_key'] != me else e(x['raw_name'])} "
            f"<span class=soft>{e(x['role'])}</span>" for x in parties[:8])  # fmt: skip
        return who + (f"<br>and {len(parties) - 8} more" if len(parties) > 8 else "")

    def papers(self, docs: list[dict[str, Any]], me: str) -> str:
        rows = []
        for d in docs:
            who = self.people_on(d["parties"], me)
            lots = "<br>".join(few([link("/parcel", u, id=u) for u in d["parcels"]], 5))
            rows.append([e(sp.printed_date(d["recorded_on"])), paper_name(d) + cite(d),
                         amount_of(d), who, e(self.places([d["fips"]] if d["fips"] else [])),
                         lots or "<span class=soft>none printed</span>"])  # fmt: skip
        return table(["Date", "Paper", "Amount", "Names on it", "County", "Parcel"], rows, (2,))

    def parcel(self, p: dict[str, Any], took: float) -> str:
        county = self.by_fips.get(p["uid"][:5])
        out = [
            f"<h1>{e(place(p) or 'No street address held')}</h1>"
            f"<p class=soft>{e(sp.county_name(p['uid']))}, parcel {e(p['uid'])}</p>"
        ]
        facts = [(value_of(p), "value, as the source prints it")]
        if p["on_roll"]:
            facts += [(str(p["land_use"]), "land use")] if p["land_use"] else []
            facts += [(f"{p['acres']:,.2f}", "acres")] if p["acres"] else []
            out.append(self.facts(facts))
        else:
            held = p["value_source"]
            out.append(
                "<p class=note>This number is not on the property roll held here, so its owner "
                + ("is not known. A separate list gives its value.</p>" + self.facts(facts) if held
                   else "and value are not known. The papers and lists below print it.</p>")
            )  # fmt: skip
        rows = [[names_link(o), e(o["mail"]), e(o["observed_on"] or ""),
                 f'<span class=ref>{e(o["ref"])}</span>'] for o in p["owners"]]  # fmt: skip
        out.append(f"<h2>Owners of record ({len(rows)})</h2>")
        if p["kept_back"]:
            out.append("<p class=note>An owner is on the do-not-show list.</p>")
        out.append(table(["Name", "Gets mail at", "As of", "Record"], rows) if rows
                   else "<p>None held.</p>")  # fmt: skip
        out.append(self.on_parcel(p))
        if rows:
            out.append(self.under_name(p, county))
        refs = f"Property record from {', '.join(p['sources'])}. " if p["sources"] else ""
        if p["value_source"] and p["value_source"] not in p["sources"]:
            refs += f"Value from {p['value_source']}. "
        out.append(f"<p class=ref>{e(refs)}Answered in {took:.2f} seconds.</p>")
        return self.shell(place(p) or p["uid"], "".join(out))

    def off_roll(self, p: dict[str, Any]) -> str:
        """Why a paper here may be missing: the county's papers number parcels another way."""
        c = self.by_fips.get(p["uid"][:5])
        if not c or not c["properties"] or c["off_roll"] <= OFF_ROLL * c["numbers"]:
            return ""
        every = c["off_roll"] == c["numbers"]
        return (f"<p class=note>{'All' if every else f'{c["off_roll"]:,}'} of the "
                f"{c['numbers']:,} parcel numbers printed on {e(self.county(c))}'s recorded papers "
                "are not on its property roll, so a mortgage or lien on this property can be "
                "missing here. Look under the owner's name too.</p>")  # fmt: skip

    def on_parcel(self, p: dict[str, Any]) -> str:
        newest = f", the newest {len(p['papers'])} shown" if p["on_it"] > len(p["papers"]) else ""
        out = [f"<h2>Recorded on this property ({p['on_it']:,}{newest})</h2>", self.off_roll(p)]
        if p["papers"]:
            out.append(paper_table(p["papers"]))
        else:
            out.append("<p>No recorded paper held here prints this parcel number.</p>")
        if p["cited"]["total"]:
            n = p["cited"]["sharing"]
            shared = (f"{n:,} properties held here have this address, so which one is meant is "
                      "not known." if n > 1 else "That is a lead, not proof.")  # fmt: skip
            out.append(f"<h2>Printed with this street address ({counted(p['cited'])})</h2>"
                       "<p class=note>These print the address and no parcel number or owner. "
                       f"{shared}</p>" + paper_table(p["cited"]["rows"]))  # fmt: skip
        if p["tax_lists"]:
            out.append("<h2>Delinquent tax list</h2>" + table(
                ["Seen on", "Status printed", "Times listed", "Certificate"],
                [[e(t["observed_on"]), e(t["status_raw"]), e(t["times_listed"]),
                  f'<span class=ref>{e(t["source_id"])} {e(t["certificate_no"])}</span>']
                 for t in p["tax_lists"]]))  # fmt: skip
        return "".join(out)

    def under_name(self, p: dict[str, Any], county: dict[str, Any] | None) -> str:
        s = p["same_name"]
        court = " and court judgments" if self.courts() else ""
        out = [f"<h2>Debts{',' if court else ' and'} mortgages{court} under an owner's name "
               f"({s['total']:,})</h2>"
               "<p class=note>These papers do not print this parcel. They share a name with an "
               "owner, which is a lead, not proof that this owner owes them.</p>"]  # fmt: skip
        if county and not county["papers"]:
            out.append(f"<p class=note>No recorded papers are held for {e(self.county(county))}, "
                       "so its own mortgages and liens cannot show here.</p>")  # fmt: skip
        out.append(f"<p class=note>{e(self.courts_held(p['uid'][:5]))}</p>")
        if s["skipped"]:
            out.append("<p class=note>Not looked up, because the name is one word or is marked as "
                       "no person who owes: " + ", ".join(names_link(x) for x in s["skipped"])
                       + ". Open it to see its papers.</p>")  # fmt: skip
        if not s["rows"]:
            return "".join(out) + (
                "" if len(s["skipped"]) == len({o["raw_name"] for o in p["owners"]})
                else "<p>None held.</p>")  # fmt: skip
        if s["total"] > len(s["rows"]):
            out.append(f"<p>The {len(s['rows'])} best matches are shown, the newest first in each "
                       "grade." + (f" {s['ungraded']:,} older ones were not graded and may match "
                                   "better." if s["ungraded"] else "") + "</p>")  # fmt: skip
        if s["payoffs"]:
            out.append(
                f"<p>{s['payoffs']:,} payoffs are recorded under the same names. A payoff may not "
                "say which paper it pays, so open the name to compare.</p>"
            )
        out.append(table(["Date", "Paper", "Amount", "County", "Owner's name", "Same person?"], [
            [e(sp.printed_date(d["recorded_on"])), paper_name(d) + cite(d), amount_of(d),
             e(self.places([d["fips"]] if d["fips"] else [])),
             link("/name", d["owner"], key=d["name_key"]),
             f'<span class=tag>{e(d["grade"])}</span> '
             f'{e(sp.GRADES.get(d["grade"], "Not the same person by the rules"))}'
             f'<div class=ref>{e(str(d["why"]).replace("_", " "))}'
             f'{"" if d["sided"] else "; the paper does not say who owes"}</div>']
            for d in s["rows"]], (2,)))  # fmt: skip
        return "".join(out)


# -- serving -----------------------------------------------------------------------------------


class Site:
    """The index's read-only connections, a few questions at a time, and what each path answers."""

    def __init__(self, con: duckdb.DuckDBPyConnection, page: Page, db: Path | None = None,
                 readers: int = READERS) -> None:  # fmt: skip
        self.page = page
        self._free: queue.Queue[duckdb.DuckDBPyConnection] = queue.Queue()
        con.execute(f"SET threads = {THREADS}")
        # Each reader has its own temporary tables, which search functions make and drop.
        cons = [con, *(connect(db, read_only=True) for _ in range(readers - 1 if db else 0) if db)]
        for c in cons:
            self._free.put(c)
        # Its workers take questions in the order they came, so none is passed over.
        self._pool = ThreadPoolExecutor(len(cons))
        for c in cons:  # one at a time: together they want several times the memory
            sp.ready(c)

    def ask(self, find: Callable[..., T], *args: Any) -> T:
        """`find(con, *args)` on the next free reader."""

        def run() -> T:
            con = self._free.get()
            try:
                return find(con, *args)
            finally:
                self._free.put(con)

        return self._pool.submit(run).result()

    def answer(self, target: str) -> tuple[int, str]:
        """(HTTP status, page) for a request path with its question."""
        try:
            url = urlsplit(target)
        except ValueError:  # http://[bad
            url = urlsplit("/none")
        ask = {k: v[0].strip() for k, v in parse_qs(url.query).items()}
        county = ask.get("county")
        if county not in self.page.by_fips:
            county = None
        t = time.perf_counter()
        if url.path == "/":
            return 200, self.page.home()
        if url.path == "/coverage":
            return 200, self.page.coverage()
        if url.path == "/search":
            how = ask.get("how", "auto")
            most = sp.MORE_NAMES if ask.get("more") else sp.MAX_NAMES
            got = self.ask(sp.find, ask.get("q", ""), how, county, most)
            return 200, self.page.results(got, how, county, time.perf_counter() - t)
        if url.path == "/name" and (who := self.ask(sp.person, ask.get("key", ""), county)):
            if "withheld" in who:
                return 200, self.page.shell("Withheld", "<h1>Name withheld</h1><p>This name is on "
                                            "the private do-not-show list.</p>")  # fmt: skip
            return 200, self.page.name(who, county, time.perf_counter() - t)
        if url.path == "/parcel" and (lot := self.ask(sp.parcel, ask.get("id", ""))):
            return 200, self.page.parcel(lot, time.perf_counter() - t)
        return 404, self.page.shell("Not found", "<h1>Not in this search file</h1>"
                                    + self.page.gaps())  # fmt: skip


def handler(site: Site) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "equity"
        sys_version = ""

        def do_GET(self) -> None:
            port = self.connection.getsockname()[1]
            # A web page elsewhere can point a name it owns at 127.0.0.1 and read the answer in
            # the browser: only a request made to this machine by its own name is answered.
            if self.headers.get("Host") not in (f"{HOST}:{port}", f"localhost:{port}"):
                self.send(403, "Only this machine is answered.")
                return
            try:
                status, body = site.answer(self.path)
            except Exception as x:  # the page says so; the question itself is never printed
                print(f"search page: {type(x).__name__}", file=sys.stderr)
                status = 500
                body = site.page.shell("Error", "<h1>That search failed</h1><p>This is a fault "
                                       "in the page, not an answer.</p>")  # fmt: skip
            self.send(status, body)

        def send(self, status: int, body: str) -> None:
            data = body.encode()
            self.send_response(status)
            for k, v in (
                ("Content-Type", "text/html; charset=utf-8"),
                ("Content-Length", str(len(data))),
                ("Cache-Control", "no-store"),
                ("Referrer-Policy", "no-referrer"),
                ("X-Content-Type-Options", "nosniff"),
                ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                 "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
            ):  # fmt: skip
                self.send_header(k, v)
            try:
                self.end_headers()
                self.wfile.write(data)
            except ConnectionError:  # the browser left before the answer came
                self.close_connection = True

        def log_message(self, format: str, *args: Any) -> None:
            """Nothing: a request line holds the name that was looked up."""

    return Handler


def dates_file(db: Path) -> Path:
    return db.with_suffix(".read.json")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The private search page, on this machine only.")
    ap.add_argument("--db", type=Path, required=True, help="the search file to read")
    ap.add_argument("--port", type=int, default=PORT)
    dates = "ask the lake when each source was read, keep the days beside --db, and stop"
    ap.add_argument("--read-dates", action="store_true", help=dates)
    ap.add_argument("--lake", type=Path, help="a local lake for --read-dates (default: storage)")
    args = ap.parse_args(argv)
    if not args.db.exists():
        print(f"no search file at {args.db}", file=sys.stderr)
        return 2
    con = connect(args.db, read_only=True)
    if args.read_dates:
        got = sp.read_dates(con, _lake(con, args.lake))
        dates_file(args.db).write_text(json.dumps(got, indent=1), encoding="utf-8")
        print(f"{len(got)} sources dated in {dates_file(args.db)}")
        return 0
    kept = dates_file(args.db)
    read = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    site = Site(con, Page(sp.coverage(con, read)), args.db)
    with ThreadingHTTPServer((HOST, args.port), handler(site)) as server:
        print(f"http://{HOST}:{server.server_address[1]} (this machine only; Ctrl-C stops it)",
              flush=True)  # fmt: skip
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print()
    return 0


def _lake(con: duckdb.DuckDBPyConnection, lake: Path | None) -> Any:
    from equity import search_index as si

    if lake is not None:
        return si.FileSource(lake)
    con.execute("LOAD httpfs")  # pragma: no cover (storage)
    return si.RemoteSource(si._store())  # pragma: no cover (storage)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
