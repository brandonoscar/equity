"""Nebraska Assessors Online (nebraskaassessorsonline.us, MIPS Inc.): a county's parcels by owner.

    GET  <url>/search.aspx?county=<name>   the search form of one county
    POST <the same>                        txtName: a part of the owner cell, anywhere in it
    POST <url>/results.aspx?<token>        the next pages of 20 parcels (__doPostBack)

The answer says how many parcels it found. Every page runs the whole search again, so a long
answer is slow to read, and one over MAX_FOUND is asked again as smaller ones. Where the smaller
ones miss too much, the long one is read after all.

Each county writes people its own way (`names` in the config, STYLES): 'LAST, FIRST',
'LAST,FIRST', 'LAST/FIRST', 'LAST/ FIRST' or 'LAST FIRST'. What stands between the names, with each
letter after it (', A' to ', Z'), finds people by first name, then ', JA', ', JB'...; WORDS finds
companies, trusts and public bodies, then by the letter that ends the word before ('N LLC').
Where only a space stands between, ' A' to ' Z' finds every name of two words or more, companies
too. Where the letters after a slice do not find it all (', LLC' ends 'FARMS, LLC'), those before
it are asked too. The smaller answers must hold what the larger one counted: up to MAX_LOST missing
is counted as hidden, more refuses the slice.

Of Banner County's 2,220 parcels, slices like these found 2,173 on 2026-12-23 (97.9%). A name with
neither the separator nor one of WORDS is what is missed.
The search by sale date is not used: it lists only parcels that have a sale (988 there).

The owner cell is lines of text: the owner, perhaps a second one, perhaps 'C/O ...', then the
mailing street. It gives no mailing city, state or ZIP. A third owner is not read.

No login or CAPTCHA; robots.txt answers 404. Every page carries a disclaimer of warranty, nothing
on automated access, copying or reuse (read 2026-12-23).
Used by equity.adapters.csv_parcels (`csv.nebraska_assessors`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import string
from collections.abc import Iterator, Sequence
from urllib.parse import quote

from equity.adapters.devnet_wedge import split_address
from equity.adapters.gsa_search import Client, Export
from equity.adapters.http import Response
from equity.adapters.taxsifter import form_fields

FIELDS = ["Parcel", "Owner", "Owner 2", "Mail Street", "Mail Street 2", "Site Address",
          "Site City", "Site Zip"]  # fmt: skip
HEADS = ["Parcel", "Photo", "Name", "Parcel Address", "Legal"]
WORDS = ("LLC", "INC", "STATE", "TRUST", "COMPANY", "COUNTY", "ENERGY", "L P", "LP", "OIL",
         "LAND", "RANCH", "FARM", "DIST", "ASSOC", "CORP", "CHURCH", "SCHOOL", "RESOURCES",
         "BANK", "CITY", "VILLAGE", "HOUSING", "CEMETERY", "L L C", " CO", "PROPERT", "UNITED",
         "PARTNERS")  # fmt: skip
STYLES = (", ", ",", "/", "/ ", " ")  # what stands between a person's last and first name
PAGE = 20
MAX_FOUND = 400  # parcels in an answer read page by page
MAX_WORD = 1500  # the same for a company word or a slice cut twice: their parts miss too much
MAX_PAGED = 4000  # the same where the parts of an answer do not hold it all
MAX_DEPTH = 6  # characters added to a slice before it is given up
MAX_LOST = 0.03  # share of a cut slice its parts may miss
# No '&': the site cuts a search there (', D&' finds what ', D' does, '& LLC' an error page).
_NEXT = string.ascii_uppercase + " .'-/"
_LAST = string.ascii_uppercase + string.digits + " .,'-()/"
_ROW = re.compile(r"(?s)<tr[^>]*>(.*?)</tr>")
_CELL = re.compile(r"(?s)<td[^>]*>(.*?)</td>")
_LINK = re.compile(r"__doPostBack\('([^']+)'[^>]*>(?:<font[^>]*>)?([^<]*)<")
_ACTION = re.compile(r'<form[^>]*action="\./(results\.aspx\?[^"]+)"')
_CARE = re.compile(r"(?i)(C/O|%|ATTN|ATTENTION)")
_STREET = re.compile(
    r"(?i)(#?\d|P\.? ?O\.? |POB|BOX|R\.?R\.? |RT |RURAL ROUTE|HC |HWY|GENERAL DEL)"
)
_TAG = re.compile(  # a second line that goes on with the first
    r"(?i)\(?(CO-?\s?)?(TRUSTEES?|TTEES?|TRS?|ET\s?AL|ET\s?UX|JTWROS|"
    r"LIFE EST|L/?E|TIC|TOD|AKA|FKA|A NE)\b"
)
_SITUS = re.compile(r"(.*?)\s*\bNE(?:\s+(\d{5})(?:-?\d{4})?)?")


class AssessorSearchError(ValueError):
    """The site did not answer as the search does: nothing is loaded."""


def _text(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def slices(style: str) -> tuple[str, ...]:
    """The searches that together read a county whose names are written in `style`."""
    people = tuple(style + c for c in string.ascii_uppercase)
    return people if style == " " else people + WORDS


def _name(line: str) -> str:
    """'LAST/FIRST' and 'LAST,FIRST' as 'LAST, FIRST'."""
    return " ".join(re.sub(r"(?<=[A-Za-z.)])\s*[/,]\s*(?=[A-Za-z(])", ", ", line).split())


def owner_lines(cell: str, style: str = ", ") -> dict[str, str]:
    """The owners and mailing street of a name cell's lines."""
    text = re.sub(r"\s%\s*(?=[A-Za-z])", "<br />% ", cell)  # 'TESTOWNER A % TESTAGENT'
    lines = [t for t in (_text(p) for p in re.split(r"(?i)<br\s*/?>", text)) if t]
    if not lines:
        return {}
    end = next((i for i, t in enumerate(lines) if i and (_CARE.match(t) or _STREET.match(t))),
               len(lines))  # fmt: skip
    names, mail = lines[:end], lines[end:]
    first, second = names[0], names[1] if len(names) > 1 else ""
    mark = style.strip()
    apart = mark in second if mark else not (first.endswith(("&", ",")) or second[:1] == "&")
    if mark and not apart:  # 'LAST, FIRST' / 'FIRST LAST': two people; two plain lines: one name
        apart = mark in first and not _TAG.match(second) and not first.endswith("&")
    if second and (not apart or _TAG.match(second)):
        first, second = f"{first} {second}", ""
    if second:
        first, second = re.sub(r"(\s*(&|\bAND|,))+$", "", first), re.sub(r"^&\s*", "", second)
    mail.sort(key=lambda t: _STREET.match(t) is None)  # the street before 'C/O ...'
    return {"Owner": _name(first), "Owner 2": _name(second),
            "Mail Street": mail[0] if mail else "",
            "Mail Street 2": ", ".join(mail[1:])}  # fmt: skip


def result_rows(
    page: str, cities: Sequence[str], style: str = ", "
) -> tuple[int, list[dict[str, str]]]:
    """(parcels found, the parcels of this page) of one answer."""
    if re.search(r"captcha|turnstile", page, re.IGNORECASE):
        raise AssessorSearchError("the site asks for a CAPTCHA: this county is out")
    found = re.search(r"([\d,]+) Records? Found", page)
    start = page.find('id="dtaResults"')
    if found is None or start < 0:
        if "No Records were found" in _text(page):
            return 0, []
        raise AssessorSearchError("not a search answer")
    rows, heads = [], None
    for row in _ROW.findall(page[page.rfind("<table", 0, start) :]):
        cells = _CELL.findall(row)
        if heads is None:
            heads = [_text(c) for c in cells]
            if heads != HEADS:
                raise AssessorSearchError(f"results columns changed: {heads}")
        elif len(cells) == len(HEADS) and "propdetail.aspx" in cells[0]:
            place = _SITUS.fullmatch(_text(cells[3]))
            street, city = split_address(place[1], cities) if place else ("", "")
            rows.append({"Parcel": _text(cells[0]), **owner_lines(cells[2], style),
                         "Site Address": street, "Site City": city,
                         "Site Zip": (place[2] or "") if place else ""})  # fmt: skip
    return int(found[1].replace(",", "")), rows


def parts(term: str, style: str, depth: int) -> Iterator[list[str]]:
    """Sets of smaller slices of one that found too many: the next where one is not enough."""
    if term not in WORDS and term.startswith(style):  # ', J' -> ', JA'
        yield [term + c for c in _NEXT]
    # 'LLC' -> 'N LLC' -> 'IN LLC'; ' CO' -> 'N CO'; ', LLC' -> 'S, LLC'
    gap = " " if term in WORDS and not depth and not term.startswith(" ") else ""
    yield [f"{c}{gap}{term}" for c in _LAST]
    if gap:  # inside a longer word: 'INC' in 'VINCENT'
        yield [f"{c}{term}" for c in _LAST if c != " "]


class _County:
    def __init__(self, client: Client, base: str, county: str, cities: Sequence[str],
                 style: str) -> None:  # fmt: skip
        if style not in STYLES:
            raise AssessorSearchError(f"{county}: names {style!r} is none of {STYLES}")
        self.style = style
        self.client, self.base, self.cities = client, base.rstrip("/"), cities
        self.url = f"{self.base}/search.aspx?county={quote(county)}"
        page = self._page(client.get(self.url), "search page")
        self.form = {k: v for k, v in form_fields(page).items() if not k.startswith("btnSubmit")}
        if "txtName" not in self.form or "captcha" in page.lower():
            raise AssessorSearchError(f"{county}: no owner search form, or one with a CAPTCHA")
        self.hidden = 0

    @staticmethod
    def _page(resp: Response, what: str) -> str:
        if resp.status != 200:
            raise AssessorSearchError(f"{what}: HTTP {resp.status}")
        return resp.content.decode("utf-8", "replace")

    def pages(self, page: str, total: int, limit: int) -> dict[str, dict[str, str]]:
        """Every parcel of an answer, its first page given."""
        out: dict[str, dict[str, str]] = {}
        number = 1
        while True:
            _, rows = result_rows(page, self.cities, self.style)
            if len(rows) != min(PAGE, total - PAGE * (number - 1)):
                raise AssessorSearchError(f"page {number} of {total} parcels holds {len(rows)}")
            out |= {r["Parcel"]: r for r in rows}
            if number * PAGE >= min(total, limit):
                return out
            number += 1
            action = _ACTION.search(page)
            links = [(t, x.strip()) for t, x in _LINK.findall(html.unescape(page))]
            go = [t for t, x in links if x == str(number)] or [t for t, x in links if x == "..."][
                -1:
            ]
            if action is None or not go:
                raise AssessorSearchError(f"no link to page {number} of {total} parcels")
            fields = {**form_fields(page), "__EVENTTARGET": go[0], "__EVENTARGUMENT": ""}
            url = f"{self.base}/{html.unescape(action[1])}"
            page = self._page(self.client.post_form(url, fields), f"page {number}")

    def search(self, term: str) -> str:
        fields = {**self.form, "txtName": term, "btnSubmit3": "Search"}
        return self._page(self.client.post_form(self.url, fields), f"search {term!r}")

    def slice(self, term: str, limit: int, depth: int = 0) -> dict[str, dict[str, str]]:
        page = self.search(term)
        total, _ = result_rows(page, self.cities, self.style)
        if total == 0:
            return {}
        most_read = MAX_WORD if term in WORDS or depth > 1 else MAX_FOUND
        if total <= most_read or limit < total:
            return self.pages(page, total, limit)
        if depth == MAX_DEPTH:
            raise AssessorSearchError(f"{term!r} still finds {total} parcels")
        out: dict[str, dict[str, str]] = {}
        lost, most = total, max(5, MAX_LOST * total)
        for smaller in parts(term, self.style, depth):
            for part in smaller:
                out |= self.slice(part, limit, depth + 1)
            lost = max(0, total - len(out))
            if lost <= most:
                break
        if lost > most and total <= MAX_PAGED:
            return self.pages(self.search(term), total, limit)  # its pages, not the last part's
        if lost > most:
            raise AssessorSearchError(f"the parts of {term!r} hold {len(out)} of {total} parcels")
        self.hidden += lost if depth == 0 else 0
        return out


def export_parcels(client: Client, url: str, county: str, term: str, cities: Sequence[str],
                   limit: int | None = None, style: str = ", ") -> Export:  # fmt: skip
    """The parcels whose owner cell holds `term`, as CSV; `limit` reads only the first pages."""
    site = _County(client, url, county, cities, style)
    rows = site.slice(term, limit or 10**9)
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS, restval="", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows[k] for k in sorted(rows)[:limit])
    return Export(out.getvalue().encode(), hidden=site.hidden)
