"""Westchester County (NY) Clerk's land records index (wro.westchesterclerk.com, "Land
Records"): deeds, mortgages, satisfactions, assignments, federal tax liens and UCCs, read
without an account.

The county-built ASP.NET site is the one westchester_judgments.py reads, with the same
session: the front page's Land Records button (no account, no CAPTCHA) opens
landsearch.aspx, whose searches are ASP.NET callbacks. A search by dates alone sends the
last name "_", as the page's own script does. The answer is a grid with ONE ROW PER PARTY:

    Name, Party (1st or 2nd), Other Party, File Date, Doc (a three-letter code), Town (or
    "Liens"/"Miscellaneous" for documents indexed without a town), Control# (nine digits;
    liens filed by liber and page show "12345/ 678"), Notes (Y: a later document is noted
    on this one).

An answer holds at most `displayCount` (1,000) rows and states the true number, and most
business days have more, so a full day is read once per document group (the page's own
list: conveyances, liens, mortgage papers, miscellaneous, satisfactions). The groups of a
day add up to the day (2016-12-13: 308+221+489+48+203 = 1,269, the day's own total). A group
that is itself full is read once per side with the form's own "1st party / 2nd party" choice,
which adds up to the group (2020-07-06, mortgage papers: 691+592 = 1,283); a side that is full
too is reported (search_capped).

The first party is the grantor, mortgagor (borrower) or debtor, the second the grantee,
lender or creditor. The index has no amounts, no property description beyond the town, and
does not say which mortgage a satisfaction ends: only a mortgage's own detail page lists its
satisfaction, one request each, and is not read. Images are paid for and not read.

Liens and UCCs are filed by liber and page, and what is filed later on one (a release, an
amendment, a termination) carries the SAME liber and page. So only the types of ORIGINALS own
their number; a later document is keyed by number, type and date and cites that number.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, load_config, merge_party_rows
from equity.adapters.http import PoliteClient
from equity.adapters.ny.westchester_judgments import ANY_NAME, WroSession, grid_cells, js_date
from equity.adapters.recorder_platform import platform_configs, us_date

PLATFORM = "westchester_land"
ANY = "-1"
COLUMNS = ("Name", "Party", "Other Party", "File Date", "Doc", "Town", "Control#/LbrPg",
           "Notes", "Details")  # fmt: skip
NO_TOWN = ("", "Liens", "Miscellaneous")
SIDES = {"1st": "grantor", "2nd": "grantee"}
# The page's document groups: conveyances, liens, mortgage papers, miscellaneous, satisfactions.
GROUPS = ("1", "2", "3", "4", "5")
PARTY_TYPES = ("0", "1")  # the form's "1st party" and "2nd party"
# The types that open a liber and page: federal tax lien, notice of common charges, UCC-1s.
ORIGINALS = ("FTL", "NCC", "U1C", "CUC")


def party_rows(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One search's rows: number, code, filed (MM/DD/YYYY), side and name of each party."""
    out = []
    for cells, _ in grid_cells(data, COLUMNS):
        name, party, _other, filed, code, town, number, notes = cells[1:9]
        if party not in SIDES:
            raise RuntimeError(f"unknown party side {party!r} in the land grid")
        year, month, day = filed.split("/")
        book, _, page = (part.strip() for part in number.partition("/"))
        out.append({
            "number": f"{book}/{page}" if page else number, "code": code,
            "filed": f"{month}/{day}/{year}", "side": SIDES[party], "names": [name],
            "book": book if page else None, "page": page or None,
            "legal": [] if town in NO_TOWN else [town], "noted": notes == "Y",
        })  # fmt: skip
    return out


class WestchesterLand(WroSession, DayIndexAdapter):
    button: ClassVar[str] = "lnkLand"
    script: ClassVar[str] = "landsearch.js"
    search_page: ClassVar[str] = "landsearch.aspx"
    health_day: ClassVar[date] = date(2025, 2, 4)

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.start_session(client)

    def new_session(self) -> None:
        """The site's session is kept from day to day; ask() renews one that was dropped."""

    def ask_day(
        self, day: date, document: str = ANY, group: str = ANY, side: str = ANY
    ) -> dict[str, Any]:
        """One search of the page's form: every party of the day's documents."""
        party = json.dumps(
            {"firstName": "", "lastName": ANY_NAME, "isBusiness": ANY, "searchType": ANY,
             "partyType": side}, separators=(",", ":"),
        )  # fmt: skip
        return self.ask({"landSearchByName": {
            "parties": [party], "city": ANY, "document": document, "documentGroup": group,
            "onlyUnrecordedDoc": False, "searchTab": "name", "browseName": False,
            "startDate": js_date(day), "endDate": js_date(day),
        }})  # fmt: skip

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        """The day in one answer when it fits, else one answer per document group, else one
        per side of a group."""
        data = self.ask_day(day)
        total, cap = int(data["totalCount"]), int(data["displayCount"])
        answers = [data]
        if all_pages and total > cap:
            answers = []
            for g in GROUPS:
                whole = self.ask_day(day, group=g)
                if int(whole["totalCount"]) > int(whole["displayCount"]):
                    answers += [self.ask_day(day, group=g, side=s) for s in PARTY_TYPES]
                else:
                    answers.append(whole)
        full = [a for a in answers if int(a["totalCount"]) > int(a["displayCount"])]
        rows = [r for a in answers for r in party_rows(a)]
        # A lien and its release filed on one day share a number, not a type.
        by_code: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            by_code.setdefault(r["code"], []).append(r)
        docs = []
        for some in by_code.values():
            first = {r["number"]: r for r in reversed(some)}
            for d in merge_party_rows(some):
                docs.append({**d, "noted": first[d["number"]]["noted"]})
        # `cap` marks a day that is still cut: one side of a document group filled an answer.
        return DaySearch(total=total, unit="party rows", read=len(rows),
                         cap=cap if full else None,
                         pages=len(answers), docs=docs)  # fmt: skip

    def stored_docs(self, data: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        for d in data["docs"]:
            if d["page"] and d["code"] not in ORIGINALS:
                filed = us_date(d["filed"])
                key = f"{d['number']}-{d['code']}-{filed}"
                yield {**d, "key": key, "refs": [d["number"]], "later": True}
            else:
                yield d

    @classmethod
    def record_id(cls, d: Mapping[str, Any]) -> str:
        return str(d.get("key") or d["number"])


def westchester_land_adapters() -> tuple[type[WestchesterLand], ...]:
    """The adapter class of each config/recorders/*.yaml with platform: westchester_land."""
    return tuple(
        type("WestchesterLand_" + str(d["source_id"]).replace(".", "_"), (WestchesterLand,),
             {"source_id": str(d["source_id"]), "config": load_config(d)})
        for d in platform_configs(PLATFORM)
    )  # fmt: skip
