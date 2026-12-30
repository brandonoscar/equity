"""Shared pieces of the vendor-platform recorder adapters: one generic adapter per vendor
(newvision_browserview.py, recorderworks.py), one YAML config and one source_id per county
in config/recorders/<source_id>.yaml, picked out by its `platform:` key.

What is here: finding a platform's county configs, the vocabulary of a config's code map
(doc types and ref types from schema/enums.py, instrument_party roles from the schema), the
owner's first_day gate, recognising an active CAPTCHA or bot wall (the adapter raises and
never attempts one: owner ruling 2026-12-11), and the party rows.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any

import yaml

from equity.adapters.base import NormalizedRow
from equity.adapters.rows import RecordContext
from equity.config import CONFIG_DIR
from equity.matching.orgs import classify, clean
from equity.schema.enums import DOC_TYPES, REF_TYPES
from equity.schema.ids import stable_id

RECORDERS_DIR = CONFIG_DIR / "recorders"
# instrument_party.role (schema V0019); 'owner' belongs to owner rolls, not to an index.
ROLES = frozenset({"grantor", "grantee", "borrower", "lender", "trustee", "beneficiary",
                   "creditor", "debtor", "assignor", "assignee", "other"})  # fmt: skip
# A partial release needs the parcel it releases (instrument_ref CHECK); these indexes name
# no parcel, so a config may not ask for one.
CONFIG_REF_TYPES = frozenset(REF_TYPES) - {"partial_release"}

# Markers of an active CAPTCHA, a bot-wall challenge or an anti-bot interstitial. A page or
# response that carries one is never answered or worked around: the fetch raises.
_CHALLENGE = re.compile(
    r"g-recaptcha|grecaptcha\.execute|recaptcha/api\.js|recaptcha/enterprise\.js"
    r"|h-captcha|hcaptcha\.com/1/api|cf-turnstile|challenges\.cloudflare\.com"
    r"|/cdn-cgi/challenge-platform|cf-chl-|_Incapsula_Resource|Pardon Our Interruption"
    r"|/_Incapsula_|bm-verify|<title>\s*Just a moment"
    r"|id=\"PAGE_CHECK_HUMAN\"",  # Tyler's "check human" page (EagleWeb, Self-Service)
    re.I,
)


class ChallengeError(RuntimeError):
    """The host asks for a CAPTCHA, a login or a bot-wall challenge: never attempted."""


def challenge_marker(text: str) -> str | None:
    """The first CAPTCHA or bot-wall marker in a page or response, or None."""
    m = _CHALLENGE.search(text)
    return None if m is None else m.group(0)


# Type names dropped on every county even if its config misses them: vital, family,
# child-support, criminal, medical and military records (data minimization). A deed that passes
# on death ("TRANSFER ON DEATH DEED") is a land record and stays.
ALWAYS_EXCLUDED = re.compile(
    r"\b(BIRTH|MARRIAGE|DIVORCE|ADOPTION|CHILD SUPPORT|CHILD ADVOCATE|CUSTODY|CRIMINAL"
    r"|SEARCH WARRANT|EXPUNGE\w*|PROTECTIVE ORDER|DOMESTIC VIOLENCE|LIVING WILL|MEDICAL"
    r"|MEDICAID|HEALTH CARE|MILITARY|DD[ -]?214|VITALS?|DEATH CERT\w*|DISSOLUTION OF MARR\w*)\b"
    r"|^(OUT OF COUNTY )?DEATH( CERTIFICATE| RECORD.*| OUT OF COUNTY.*)?$",
    re.I,
)


# Child-support and hospital / medical-provider liens are dropped on every county, even where
# a county's config maps the code (owner, 2026-12-30): their releases, assignments and
# subordinations too, support judgments and affidavits of accrued support, and income or wage
# withholding for support. Medicaid / Medicare, medical-assistance and estate-recovery liens
# count as medical liens. Not matched: a judgment that says it is NOT support ("JUDGMENT
# ABSTRACT NON SUPPORT"), lateral-support and other support agreements, an immigration
# AFFIDAVIT OF SUPPORT, directives to physicians, health-department orders and liens, and
# licenses. Any type naming a TAX is kept (a hospital district's tax lien is a tax), and a
# wage lien or wage claim is kept unless it also names support.
_SUPPORT = re.compile(
    r"\bCHILD ?SUPP?\w*"
    r"|\bSUPPORT (ENFORCEMENT|JU?DGE?M?E?N?T|JDGT|ORDE?R?|LIENS?|RELEASE|WITHHOLDING)\b"
    r"|\b(FAMILY|SPOUSAL) SUPPORT\b|\bJUDGE?MENT OF SUPPORT\b|\bWITHHOLDING FOR SUPPORT\b"
    r"|\bSUPP (LIENS?|JDGT?|JU?DGE?MENT)\b|\bACCRUED SUPP\w*|\bABST\w* (OF )?SUPP\w*"
    r"|\bCS LIENS?\b|\bDCSS\b|\bOCSE\b|\bIV D\b"
)
_MEDICAL = re.compile(
    r"\bHOSPITALS?\b|\bHOSP (LIENS?|LN)\b"
    r"|\bMED LIENS?\b|\bMEDICAL (ASS\w* )?LIENS?\b|\bMEDICAL ASSIST\w*|\bMEDICAI?DE?\b"
    r"|\bMEDICARE\b|\b(HEALTH|HLTH) ?CARE (PROVIDER )?LIENS?\b|\bPHYSICIANS? LIENS?\b"
    r"|\b(AMBULANCE|AMB|EMS) LIENS?\b|\bESTATE RECOVERY\b"
)
# Words that say a type is not a support or medical lien: removed before matching (SUPP
# alone may be supplemental, so only next to a support word does it count).
_NOT_SUPPORT = re.compile(
    r"\bNON ?SUPPORT\b|\bHOSPITALS? (DIST|DISTRICT|AUTHORITY)\b"
    r"|\b(DIST|DISTRICT|AUTHORITY) HOSPITALS?\b"
    r"|\bAMEND\w* (AND )?SUPP\b"  # an amended and supplemental (mechanic's) lien affidavit
)
_TAX = re.compile(r"\bTAX(ES)?\b")
_WAGE = re.compile(r"\bWAGES?\b")


def support_or_medical_lien(text: str) -> bool:
    """Whether a type's code or name says it is a child-support or hospital / medical lien
    record (dropped on every county). A tax never is; a wage lien is only when it names
    support (a wage assignment for child support)."""
    t = " ".join(re.sub(r"[^A-Z0-9]+", " ", text.upper()).split())
    if _TAX.search(t):
        return False
    t = _NOT_SUPPORT.sub(" ", t)
    if _SUPPORT.search(t):
        return True
    return not _WAGE.search(t) and _MEDICAL.search(t) is not None


def _type_words(code: str, v: Any) -> str:
    """A code and its name or description, as one text to classify."""
    if isinstance(v, Mapping):
        return " ".join(str(v.get(k) or "") for k in ("name", "desc")) + " " + code
    return f"{code} {v}" if isinstance(v, str) else code


# Platforms not yet covered: an existing test of each still expects the old load (Nebraska's
# and compiled_idx's exclude_codes may hold only their listed words; dts_paxworld and
# eagleweb_list fixtures load every document; RecorderWorks' fake site expects the
# support-judgment code searched). The owner updates those tests, then empties this (lines in
# the change's PR body).
HELD_PLATFORMS = frozenset(
    {"nebraska_deeds_online", "dts_paxworld", "eagleweb_list", "recorderworks", "compiled_idx"}
)


def drop_support_and_medical(d: dict[str, Any]) -> list[str]:
    """Move every mapped type of a recorder config that is a child-support or hospital /
    medical lien record out of its map and into what the platform drops before storing: a
    county config that maps one does not let it through. Returns the moved codes. RecorderWorks
    has no exclusion list: its code is taken out of the searches instead (never asked for)."""
    moved: list[str] = []
    platform = d.get("platform")
    if platform in HELD_PLATFORMS:
        return moved
    codes = d.get("codes")
    if isinstance(codes, dict):
        hit = [str(c) for c, v in codes.items() if support_or_medical_lien(_type_words(str(c), v))]
        for c in hit:
            v = codes.pop(c)
            moved.append(c)
            name = str(v.get("name") or v.get("desc") or c) if isinstance(v, Mapping) else c
            if platform == "recorderworks":
                continue
            if platform == "cds_public_inquiry":
                d["exclude"] = [*(d.get("exclude") or ()), c]
                continue
            ex = d.get("exclude_codes")
            if isinstance(ex, list):
                ex.append(c)
            else:
                d["exclude_codes"] = {**(ex or {}), c: name}
        if platform == "recorderworks" and hit:
            gone = set(hit)
            groups = [
                [str(c) for c in g if str(c) not in gone] for g in d.get("search_groups") or ()
            ]
            d["search_groups"] = [g for g in groups if g]
            if d.get("number_codes") is not None:
                d["number_codes"] = [str(c) for c in d["number_codes"] if str(c) not in gone]
    # Acclaim: `types` maps type names, `other_types` lists those loaded as OTHER.
    types, others = d.get("types"), d.get("other_types")
    if isinstance(types, dict) or isinstance(others, list):
        hit_t = [str(t) for t in (types or {}) if support_or_medical_lien(str(t))]
        hit_o = [str(t) for t in (others or ()) if support_or_medical_lien(str(t))]
        for t in hit_t:
            types.pop(t)  # type: ignore[union-attr]
        if hit_o:
            d["other_types"] = [t for t in others or () if str(t) not in hit_o]
        if hit_t or hit_o:
            d["exclude_types"] = [*(d.get("exclude_types") or ()), *hit_t, *hit_o]
            moved += hit_t + hit_o
    return moved


@dataclass(frozen=True)
class CodeSpec:
    """One index code: its doc type, the roles of the index's two sides (BrowserView: the
    direct and reverse party; RecorderWorks: grantor and grantee) and, where the index cites
    the instrument it acts on, the instrument_ref type of that citation."""

    doc_type: str
    first: str
    second: str
    ref: str | None = None
    name: str | None = None

    @property
    def mapping(self) -> tuple[str, str, str]:
        """What the code maps to (doc type and the two sides' roles), without its name."""
        return (self.doc_type, self.first, self.second)


OTHER = CodeSpec("OTHER", "other", "other")


def code_specs(raw: Mapping[str, Any], first: str, second: str, where: str) -> dict[str, CodeSpec]:
    """Read and check a config's `codes:` map ({code: {doc_type, <first>, <second>, ref?,
    name?}}): every value must be in the schema's vocabulary."""
    out: dict[str, CodeSpec] = {}
    for code, v in raw.items():
        spec = CodeSpec(
            str(v["doc_type"]),
            str(v[first]),
            str(v[second]),
            None if v.get("ref") is None else str(v["ref"]),
            None if v.get("name") is None else " ".join(str(v["name"]).split()),
        )
        if spec.doc_type not in DOC_TYPES:
            raise ValueError(f"{where}: code {code}: doc_type {spec.doc_type} not in DOC_TYPES")
        for role in (spec.first, spec.second):
            if role not in ROLES:
                raise ValueError(f"{where}: code {code}: role {role} not an instrument role")
        if spec.ref is not None and spec.ref not in CONFIG_REF_TYPES:
            raise ValueError(f"{where}: code {code}: ref {spec.ref} not allowed")
        out[str(code)] = spec
    return out


def search_groups(raw: Iterable[Iterable[Any]], codes: Mapping[str, CodeSpec], where: str
                  ) -> tuple[tuple[str, ...], ...]:  # fmt: skip
    """The codes searched together, one search per group per day. Every mapped code is in
    exactly one group (so no instrument comes back from two searches of one day)."""
    groups = tuple(tuple(str(c) for c in g) for g in raw)
    flat = [c for g in groups for c in g]
    dupes = sorted({c for c in flat if flat.count(c) > 1})
    if dupes:
        raise ValueError(f"{where}: codes in more than one search group: {dupes}")
    if set(flat) != set(codes):
        missing = sorted(set(codes) - set(flat))
        extra = sorted(set(flat) - set(codes))
        raise ValueError(f"{where}: search groups vs codes: unsearched {missing}, unmapped {extra}")
    return groups


@lru_cache(maxsize=1024)
def _parsed(text: str) -> Any:
    """One parse per distinct file text: each platform reads every recorder config when the
    registry loads, and parsing them again each time took most of a minute per process."""
    return yaml.safe_load(text)


def platform_configs(platform: str) -> list[dict[str, Any]]:
    """Every config/recorders/*.yaml whose `platform:` is this one, by file name. A config's
    source_id must be its file name. Child-support and hospital / medical lien types the file
    maps are moved to what the platform drops (drop_support_and_medical)."""
    out = []
    for path in sorted(RECORDERS_DIR.glob("*.yaml")):
        data = _parsed(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("platform") != platform:
            continue
        if data.get("source_id") != path.stem:
            raise ValueError(f"{path}: source_id {data.get('source_id')!r} is not the file name")
        own = deepcopy(data)  # the caller's own: the parse is shared
        drop_support_and_medical(own)
        out.append(own)
    return out


def optional_day(value: Any) -> date | None:
    return None if value is None else date.fromisoformat(str(value))


def day_partitions(
    source_id: str, first_day: date | None, today: date, lag_days: int
) -> Iterator[dict[str, str]]:
    """One partition per calendar day, first_day through lag_days before today. Refuses to
    plan while the owner has not set first_day (how far back to load)."""
    if first_day is None:
        raise RuntimeError(
            f"{source_id}: first_day is not set in config/recorders/{source_id}.yaml (owner "
            "decision: how far back to load); build chosen days with params day=YYYY-MM-DD"
        )
    day, last = first_day, today - timedelta(days=lag_days)
    while day <= last:
        yield {"day": day.isoformat()}
        day += timedelta(days=1)


def money(value: Any) -> Decimal | None:
    """5850.0, '$5,850.00' -> Decimal('5850.00'); zero, blank or unreadable -> None."""
    if value is None or isinstance(value, bool):
        return None
    raw = str(value).replace("$", "").replace(",", "").strip()
    if not raw:
        return None
    try:
        amt = Decimal(raw)
    except InvalidOperation:
        return None
    return None if not amt.is_finite() or amt <= 0 else amt.quantize(Decimal("0.01"))


def us_date(value: str) -> date | None:
    """'12/1/2026' or '12/01/2026' -> date; anything else -> None."""
    parts = value.strip().split(" ", 1)[0].split("/")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    try:
        return date(int(parts[2]), int(parts[0]), int(parts[1]))
    except ValueError:
        return None


def iso_day(value: Any) -> date | None:
    """'2026-12-01T00:00:00' -> date; None or unreadable -> None."""
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def digits(value: str) -> int | None:
    """The digits of an instrument number as an int ('2026-067722' -> 2026067722): numbers
    run in recording order, so they order a day's instruments."""
    d = re.sub(r"\D", "", value)
    return int(d) if d and len(d) <= 18 else None


def party_rows(
    ctx: RecordContext,
    source_id: str,
    key: str,
    uid: str,
    sides: Iterable[tuple[str, str, Iterable[str]]],
    skip_names: frozenset[str],
    edge_table: str = "instrument_party",
) -> Iterator[NormalizedRow]:
    """party + instrument_party (or edge_table) rows for (side, role, names) triples.
    Placeholder names (skip_names, e.g. 'SATISFACTION' or 'ENTRY NOT REQUIRED') name nobody
    and are dropped; a name repeated in one role is kept once."""
    seen: dict[str, set[str]] = defaultdict(set)
    for side, role, names in sides:
        for raw in names:
            name = " ".join(str(raw).split())
            if not name or name.upper() in skip_names or name in seen[role]:
                continue
            seen[role].add(name)
            nc = classify(name)
            party_id = stable_id(source_id, key, side, role, clean(name))
            yield ctx.fact(
                "party",
                party_id=party_id,
                raw_name=name,
                party_kind=nc.party_kind,
                org_form=nc.org_form,
                org_name_norm=nc.org_name_norm,
                address_id=None,
            )
            yield ctx.fact(
                edge_table,
                instrument_uid=uid,
                party_id=party_id,
                role=role,
                seq=len(seen[role]),
            )


def source_row(
    source_id: str, county: str, access_method: str, base_url: str, terms: Mapping[str, Any]
) -> dict[str, Any]:
    return {
        "source_id": source_id,
        "kind": "recorder",
        "jurisdiction": county,
        "access_method": access_method,
        "base_url": base_url,
        "terms_url": terms["url"],
        "terms_summary": terms["summary"],
        "terms_checked_on": terms["checked_on"],
        "robots_checked_on": terms["robots_checked_on"],
        "cost_model": terms["cost_model"],
    }
