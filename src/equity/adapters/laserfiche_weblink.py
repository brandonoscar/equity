"""Laserfiche WebLink 10 recorder repositories searched by recording day (Cowlitz County WA's
Auditor's Public Record Search, www.cowlitzinfo.net/WLAudPublic/): one adapter, its config in
config/recorders/*.yaml with platform: laserfiche_weblink.

The WebLink page searches through one JSON service, as its own script sends it:

    POST <base>SearchService.aspx/GetSearchListing
         {"repoName": <repository>, "searchSyn": <Laserfiche search syntax>,
          "searchUuid": "", "sortColumn": "", "startIdx": <first>, "endIdx": <last>,
          "getNewListing": true, "sortOrder": 2, "displayInGridView": true}
      -> {"d": ...} or {"data": {"hitCount": <documents>, "results": [one per DOCUMENT:
          {"name", "entryId", "metadata": [{"name": <field>, "values": [<text>]}]}], ...}}

The search is the template's own field search with no name: every document of the config's
template whose recording-date field is one day,

    {[<template>]:[<date field>]="M/D/YYYY"}

A document's fields are named in the config's `fields:` map (number, date, type, grantor,
grantee, related, parcel and the section, township and range fields). One field holds all of
a side's parties, joined by ", " (Cowlitz writes a person LAST FIRST MIDDLE, with no comma),
so a side is split on ", "; a piece that is only an entity suffix (INC, LLC, N.A.) is joined
back to the name before it. The related-document field is kept as the document's citations
(refs) when the cited number is lower than its own (recorded earlier). Types whose name says
death, marriage, military discharge or birth are dropped before anything is stored.

The repository holds other offices' templates too; the adapter searches only the configured
recorder template and never opens a document or its pages.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any, ClassVar

from equity.adapters.day_index import DayIndexAdapter, DaySearch, SearchRefused, load_config
from equity.adapters.recorder_platform import platform_configs

PLATFORM = "laserfiche_weblink"
PAGE_SIZE = 500
SENSITIVE_TYPES = re.compile(r"DEATH|MARRIAGE|MILITARY|DD[- ]?214|BIRTH", re.I)
# Pieces a ", " split leaves that belong to the name before them.
SUFFIX_PIECES = frozenset({"INC", "INC.", "LLC", "L.L.C.", "NA", "N.A.", "LP", "L.P.", "LLP",
                           "LTD", "LTD.", "CORP", "CORP.", "CO", "CO.", "PLLC", "PC", "P.C.",
                           "PS", "P.S.", "FSB", "F.S.B."})  # fmt: skip
FIELD_KEYS = ("number", "date", "type", "type_desc", "grantor", "grantee", "related", "parcel",
              "section", "township", "range")  # fmt: skip


def _s(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def split_names(value: str) -> list[str]:
    """'DOE JOHN A, ACME, INC' -> ['DOE JOHN A', 'ACME, INC']."""
    out: list[str] = []
    for piece in (p.strip() for p in value.split(", ")):
        if not piece:
            continue
        if out and piece.upper() in SUFFIX_PIECES:
            out[-1] = f"{out[-1]}, {piece}"
        else:
            out.append(piece)
    return list(dict.fromkeys(out))


def parse_listing(text: str) -> tuple[int, list[dict[str, Any]]] | None:
    """(the search's hit count, this page's results); None when the answer is not a listing
    or reports a failure."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    inner = data.get("data", data.get("d"))
    if not isinstance(inner, dict) or inner.get("failed") or _s(inner.get("errMsg")):
        return None
    hits, results = inner.get("hitCount"), inner.get("results")
    if not isinstance(hits, int) or not isinstance(results, list):
        return None
    return hits, results


def metadata(entry: Mapping[str, Any]) -> dict[str, list[str]]:
    """A result's fields: {field name: [values]}."""
    out: dict[str, list[str]] = {}
    for m in entry.get("metadata") or ():
        name = _s(m.get("name"))
        if name:
            out[name] = [v for v in (_s(x) for x in m.get("values") or ()) if v]
    return out


def to_doc(entry: Mapping[str, Any], fields: Mapping[str, str]) -> dict[str, Any] | None:
    """One document from a result; None for a sensitive type."""
    md = metadata(entry)

    def one(key: str) -> str:
        values = md.get(fields.get(key, ""), [])
        return values[0] if values else ""

    code = one("type")
    if SENSITIVE_TYPES.search(code) or SENSITIVE_TYPES.search(one("type_desc")):
        return None
    number = one("number")
    names = {side: [n for v in md.get(fields.get(side, ""), []) for n in split_names(v)]
             for side in ("grantor", "grantee")}  # fmt: skip
    legal = []
    parcel = one("parcel")
    if parcel:
        legal.append(f"PARCEL {parcel}")
    s, t, r = one("section"), one("township"), one("range")
    if s or t or r:
        legal.append(f"S{s} T{t} R{r}".strip())
    mine = int(number) if number.isdigit() else None
    refs = [x for v in md.get(fields.get("related", ""), []) for x in re.split(r"[,\s]+", v)
            if x.isdigit() and mine is not None and int(x) < mine]  # fmt: skip
    return {"number": number, "filed": one("date"), "code": code, "book": None, "page": None,
            "book_type": None, "legal": legal, "grantors": names["grantor"],
            "grantees": names["grantee"], "refs": list(dict.fromkeys(refs))}  # fmt: skip


def merge_entries(docs: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The site can list one recording number more than once on its day (Cowlitz: 1,154 entries
    of 2,200 days that add something). An entry is the same document when its type is the
    first's, or one of a combined type ("RECON" of "RECON, SUB"), and it shares a name with it or
    one of the two has none: its names, legal descriptions and citations are added to the first.
    Any other entry is kept as a document of its own, with "key" set to number-2, number-3..."""
    out: dict[str, list[dict[str, Any]]] = {}
    lists = ("grantors", "grantees", "legal", "refs")
    for d in docs:
        new = {**d, **{k: list(d[k] or ()) for k in lists}}
        same = out.setdefault(str(d["number"]), [])
        for first in same if str(d["number"]).strip() else ():
            mine, others = ({*x["grantors"], *x["grantees"]} for x in (new, first))
            types = [{t.strip() for t in str(x["code"]).split(",")} for x in (new, first)]
            if (new["filed"] == first["filed"] and types[0] <= types[1]
                    and (mine & others or not mine or not others)):  # fmt: skip
                for k in lists:
                    first[k] = list(dict.fromkeys([*first[k], *new[k]]))
                break
        else:
            if same and str(d["number"]).strip():
                new["key"] = f"{d['number']}-{len(same) + 1}"
            same.append(new)
    return [d for same in out.values() for d in same]


class LaserficheWeblink(DayIndexAdapter):
    """Base class: laserfiche_weblink_adapters() makes one subclass per config."""

    source_id: ClassVar[str] = PLATFORM
    repository: ClassVar[str]
    template: ClassVar[str]
    fields: ClassVar[Mapping[str, str]]

    def stored_docs(self, data: Mapping[str, Any]) -> Iterable[Mapping[str, Any]]:
        return merge_entries(data["docs"])

    @classmethod
    def record_id(cls, d: Mapping[str, Any]) -> str:
        return str(d.get("key") or d["number"]).strip()

    @property
    def search_url(self) -> str:
        return f"{self.config.base_url}SearchService.aspx/GetSearchListing"

    def search_syntax(self, day: date) -> str:
        when = f"{day.month}/{day.day}/{day.year}"
        return f'{{[{self.template}]:[{self.fields["date"]}]="{when}"}}'

    def search(self, day: date, all_pages: bool = True) -> DaySearch:
        results: list[dict[str, Any]] = []
        hits, requests = 0, 0
        while True:
            body = {"repoName": self.repository, "searchSyn": self.search_syntax(day),
                    "searchUuid": "", "sortColumn": "", "startIdx": len(results),
                    "endIdx": len(results) + PAGE_SIZE, "getNewListing": True,
                    "sortOrder": 2, "displayInGridView": True}  # fmt: skip
            url = self.search_url
            resp = self.client.post_bytes(url, json.dumps(body).encode(),
                                          {"Content-Type": "application/json"})  # fmt: skip
            parsed = parse_listing(self.page(url, resp))
            requests += 1
            if parsed is None:
                raise SearchRefused(f"{self.source_id}: the answer to {day} is not a listing")
            hits, part = parsed
            results.extend(part)
            if not all_pages or not part or len(results) >= hits:
                break
        docs = [doc for e in results if (doc := to_doc(e, self.fields)) is not None]
        return DaySearch(total=hits, unit="documents", read=len(results), cap=None,
                         pages=requests, docs=docs)  # fmt: skip


def laserfiche_weblink_adapters() -> tuple[type[DayIndexAdapter], ...]:
    """One adapter class per config/recorders/*.yaml with platform: laserfiche_weblink."""
    out = []
    for d in platform_configs(PLATFORM):
        cfg = load_config(d)
        fields = {str(k): str(v) for k, v in (d.get("fields") or {}).items()}
        missing = [k for k in ("number", "date", "type", "grantor", "grantee") if k not in fields]
        unknown = sorted(set(fields) - set(FIELD_KEYS))
        if missing or unknown:
            raise ValueError(f"config/recorders/{cfg.source_id}.yaml: fields missing {missing}"
                             f" or unknown {unknown}")  # fmt: skip
        name = "LaserficheWeblink_" + cfg.source_id.replace(".", "_")
        out.append(type(name, (LaserficheWeblink,), {
            "source_id": cfg.source_id, "config": cfg, "repository": str(d["repository"]),
            "template": str(d["template"]), "fields": fields}))  # fmt: skip
    return tuple(out)
