"""The bank, mortgage company or tax service a tax roll names for a parcel, sorted by written
rules (config/lender_listings.yaml) into parcel_lender_listing.listing_kind (V0061).

A parcel config opts in with:

    lender_listing:
      field: MORTGAGE_COMPANY     # the publisher's column
      values: names               # names | codes
      none_values: [NO LENDER]    # optional: values with which the publisher says there is none
      filler: '[0 -]+'            # optional: a regex; a value that is wholly this says nothing

Kinds: tax_service, lender_name, code (values: codes, and not a tax service's name),
none_stated, other_name (any other name: often the owner, a manager or a public body). A blank
or filler value gives no row: it is unknown, not "no mortgage".
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import yaml

from equity.config import CONFIG_DIR

RULES_PATH = CONFIG_DIR / "lender_listings.yaml"
VALUES = ("names", "codes")


def _words(value: str) -> str:
    """Uppercase, punctuation to spaces, so 'US BANK, N.A.' and 'Us Bank' compare by word."""
    return " ".join(re.sub(r"[^A-Z0-9&]+", " ", value.upper()).split())


def _any_word(phrases: list[str]) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(re.escape(_words(p)) for p in phrases) + r")\b")


@dataclass(frozen=True)
class Rules:
    tax_service_names: tuple[str, ...]
    tax_service: re.Pattern[str]
    lender: re.Pattern[str]
    not_lender: re.Pattern[str]


@lru_cache(maxsize=1)
def rules() -> Rules:
    data = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    names = [str(n) for n in data["tax_service_names"]]
    starts = "|".join(re.escape(_words(n)) for n in names)
    phrases = _any_word(data["tax_service_phrases"]).pattern
    return Rules(
        tax_service_names=tuple(names),
        tax_service=re.compile(rf"^(?:{starts})\b|{phrases}"),
        lender=_any_word(data["lender_words"]),
        not_lender=_any_word(data["not_lender_phrases"]),
    )


@dataclass(frozen=True)
class LenderListing:
    field: str
    values: str
    none_values: frozenset[str]
    filler: re.Pattern[str] | None

    def read(self, raw: Any) -> tuple[str, str] | None:
        """(listed_as, listing_kind) for one published value, or None when it says nothing."""
        text = " ".join(str(raw).split()) if raw is not None else ""
        if not text or (self.filler is not None and self.filler.fullmatch(text.upper())):
            return None
        words = _words(text)
        if words in self.none_values:
            return text, "none_stated"
        r = rules()
        if r.tax_service.search(words):
            return text, "tax_service"
        if self.values == "codes":
            return text, "code"
        if r.lender.search(words) and not r.not_lender.search(words):
            return text, "lender_name"
        return text, "other_name"

    @property
    def public_values(self) -> tuple[str, ...]:
        """Values that name no person, kept as they are in recorded fixtures."""
        return (*rules().tax_service_names, *sorted(self.none_values))


def lender_listing(spec: Mapping[str, Any]) -> LenderListing:
    """The config block, checked; ValueError says what is wrong."""
    unknown = set(spec) - {"field", "values", "none_values", "filler"}
    if unknown:
        raise ValueError(f"unknown keys {sorted(unknown)}")
    if not spec.get("field") or spec.get("values") not in VALUES:
        raise ValueError(f"needs field and values (one of {VALUES})")
    filler = spec.get("filler")
    return LenderListing(
        field=str(spec["field"]),
        values=str(spec["values"]),
        none_values=frozenset(_words(str(v)) for v in spec.get("none_values") or ()),
        filler=re.compile(str(filler)) if filler else None,
    )
