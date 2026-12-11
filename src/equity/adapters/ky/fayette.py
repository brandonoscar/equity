"""Fayette County (KY, Lexington) Clerk recorder: what its two sources share.

www.fayettedeeds.com (software by Business Information Systems) shows recorded instruments two
ways, each a source (config/recorders/ky.fayette.recorder.yaml):

    ky.fayette.recorder_daily_notebook  nontemp.php, today's instruments (fayette_notebook.py)
    ky.fayette.recorder_index           landrecords/index.php, the search by recording day
                                        (fayette_index.py)

Both name an instrument by the clerk's instrument number (YYYYMMDD + a 4-digit sequence), so one
recorded document is one instrument_uid in both, ky.fayette.recorder:<number> (as
ny.nyc.acris.real and .personal share ny.nyc.acris:<document id>), and a cross-reference from
either resolves to it. Both show an instrument type label (MORTGAGE, FED LIEN ...) and the
grantor and grantee names; `codes` maps a label to a doc_type and each side's role, and a label
it does not map loads as OTHER with the raw label kept.
"""

from __future__ import annotations

import html
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from equity.adapters.base import Adapter, NormalizedRow
from equity.adapters.http import PoliteClient
from equity.adapters.rows import RecordContext
from equity.config import CONFIG_DIR, source_params
from equity.matching.orgs import classify, clean
from equity.schema.ids import stable_id

CONFIG = "recorders/ky.fayette.recorder.yaml"
COUNTY = "21067"
UID_PREFIX = "ky.fayette.recorder"

_TAG = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class Code:
    doc_type: str
    grantors: str
    grantees: str
    ref: str | None = None


# A label the config does not map: OTHER, and the page's own sides as roles.
UNMAPPED = Code("OTHER", "grantor", "grantee")


@dataclass(frozen=True)
class Site:
    url: str
    terms: Mapping[str, Any]


@dataclass(frozen=True)
class IndexSettings:
    url: str
    first_day: date | None
    lag_days: int
    cap: int
    principal_doc_types: frozenset[str]
    consideration_doc_types: frozenset[str]
    groups: Mapping[str, tuple[str, ...]]
    terms: Mapping[str, Any]


@dataclass(frozen=True)
class FayetteConfig:
    timezone: str
    codes: Mapping[str, Code]
    legend: Mapping[str, str]
    exclude_codes: frozenset[str]
    notebook: Site
    index: IndexSettings


@cache
def load_config() -> FayetteConfig:
    import yaml

    d = yaml.safe_load((CONFIG_DIR / CONFIG).read_text(encoding="utf-8"))
    ix = d["index"]
    first = ix.get("first_day")
    return FayetteConfig(
        timezone=str(d["timezone"]),
        codes={
            str(k): Code(str(v["doc_type"]), str(v["grantors"]), str(v["grantees"]), v.get("ref"))
            for k, v in d["codes"].items()
        },
        legend={str(k): str(v) for k, v in d["legend"].items()},
        exclude_codes=frozenset(str(c) for c in d["exclude_codes"]),
        notebook=Site(str(d["notebook"]["url"]), d["notebook"]["terms"]),
        index=IndexSettings(
            url=str(ix["url"]),
            first_day=None if first is None else date.fromisoformat(str(first)),
            lag_days=int(ix["lag_days"]),
            cap=int(ix["cap"]),
            principal_doc_types=frozenset(ix["principal_doc_types"]),
            consideration_doc_types=frozenset(ix["consideration_doc_types"]),
            groups={str(k): tuple(str(x) for x in v) for k, v in ix["groups"].items()},
            terms=ix["terms"],
        ),
    )


def text(fragment: str) -> str:
    """An HTML fragment's text, entities decoded and whitespace collapsed."""
    return " ".join(html.unescape(_TAG.sub(" ", fragment)).split())


def instrument_uid(number: str) -> str:
    """ky.fayette.recorder:<the clerk's instrument number>, shared by both sources."""
    return f"{UID_PREFIX}:{number}"


class FayetteClerk(Adapter):
    """Client, config, source row and party rows shared by the Notebook and the search."""

    access_method: ClassVar[str] = "html"

    def __init__(self, client: PoliteClient | None = None) -> None:
        self.config = load_config()
        params = source_params(self.source_id)
        self.client = client or PoliteClient(
            min_interval_s=float(params["min_interval_s"]), timeout_s=120.0
        )

    def site(self) -> Site:
        raise NotImplementedError

    def source_row(self) -> Mapping[str, Any]:
        site = self.site()
        t = site.terms
        return {
            "source_id": self.source_id,
            "kind": "recorder",
            "jurisdiction": COUNTY,
            "access_method": self.access_method,
            "base_url": site.url,
            "terms_url": t["url"],
            "terms_summary": t["summary"],
            "terms_checked_on": t["checked_on"],
            "robots_checked_on": t["robots_checked_on"],
            "cost_model": t["cost_model"],
        }

    def today(self) -> date:
        """The clerk's calendar date now."""
        return self.client.now().astimezone(ZoneInfo(self.config.timezone)).date()

    def spec(self, label: str) -> tuple[Code, bool]:
        """The label's mapping, and whether the clerk's legend (or `codes`) knows the label."""
        spec = self.config.codes.get(label)
        if spec is not None:
            return spec, True
        return UNMAPPED, label in self.config.legend

    def party_rows(
        self,
        ctx: RecordContext,
        uid: str,
        key: str,
        named: Iterable[tuple[str, str]],
        spec: Code,
    ) -> list[NormalizedRow]:
        """party and instrument_party rows for (side, name) pairs in page order, side being
        'grantor' or 'grantee'; a name repeated on one role is written once."""
        out: list[NormalizedRow] = []
        seen: dict[str, set[str]] = defaultdict(set)
        for side, raw in named:
            name = " ".join(raw.split())
            if not clean(name):
                continue
            role = spec.grantees if side == "grantee" else spec.grantors
            if name in seen[role]:
                continue
            seen[role].add(name)
            nc = classify(name)
            party_id = stable_id(self.source_id, key, side, role, clean(name))
            out.append(
                ctx.fact(
                    "party",
                    party_id=party_id,
                    raw_name=name,
                    party_kind=nc.party_kind,
                    org_form=nc.org_form,
                    org_name_norm=nc.org_name_norm,
                    address_id=None,
                )
            )
            out.append(
                ctx.fact(
                    "instrument_party",
                    instrument_uid=uid,
                    party_id=party_id,
                    role=role,
                    seq=len(seen[role]),
                )
            )
        return out
