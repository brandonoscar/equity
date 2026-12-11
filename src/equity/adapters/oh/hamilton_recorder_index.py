"""Hamilton County (OH) Recorder: the Acclaim "Record Date" index, one recording day a partition.

Harris Recording Solutions Acclaim, as a guest, no login: the AcclaimWeb platform adapter
(src/equity/adapters/acclaim.py) driven by config/recorders/oh.hamilton.recorder_index.yaml.
One day is a form postback and then the results grid:

    GET  Search/SearchTypeRecordDate   the form, read once per adapter: whether its reCAPTCHA
                                       branch is on, and the "Released through date"
    POST Search/SearchTypeRecordDate   Date=MM/DD/YYYY (the session cookie keeps the search)
    POST Search/GetSearchResults       Kendo grid JSON, sorted by instrument number, 500 rows
                                       a page: {"Data": [...], "Total": N}

Each grid row is one index entry: instrument number (2026-0096446), recording date,
book/page, document type description, the first Party 1 and first Party 2 name, the
Auditor's parcel number (591-0025-0068-00, mostly on deeds) and a legal description or "8th
Series" book/page. Entries sharing an instrument number are one document (a registered-land
entry beside the unregistered one, a second party, a VOID entry). No amounts, no addresses,
no link from a release to the mortgage it releases. The fetched body keeps those fields
only; documents of excluded types (child-support liens, vital and family records) are
dropped before anything is stored.

reCAPTCHA v3 is loaded on the page but switched off for this search type. If a page ever
switches it on or asks for a CAPTCHA, fetch() raises CaptchaRequired and the build stops: a
CAPTCHA is never attempted.

Parcel numbers BBB-PPPP-NNNN-00 are the CAGIS PARCELID 0BBBPPPPNNNN that
oh.hamilton.delinquent_taxes and oh.cincinnati.* key Hamilton parcels by (parcel_uid
39061-0BBBPPPPNNNN).

Source: https://acclaim-web.hamiltoncountyohio.gov/AcclaimWebLive/ (no robots.txt on the
host, re-read 2026-12-10; the Recorder's main site disallows only its old /hcro-pdi/
search; whether that carries over is the config's TODO(Brandon)). first_day 2016-12-11: the
owner's 10 years (2026-12-11).

This module keeps the Hamilton names (helpers bound to the Hamilton config) the tests and
callers use; the mechanics live in equity.adapters.acclaim.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from typing import Any, ClassVar

from equity.adapters import acclaim
from equity.adapters.acclaim import (
    OTHER as OTHER,
)
from equity.adapters.acclaim import (
    PII_FIELDS as PII_FIELDS,
)
from equity.adapters.acclaim import (
    AcclaimConfig,
    AcclaimRecorderIndex,
)
from equity.adapters.acclaim import (
    CaptchaRequired as CaptchaRequired,
)
from equity.adapters.acclaim import (
    DocSpec as DocSpec,
)
from equity.adapters.acclaim import (
    book_page as book_page,
)
from equity.adapters.acclaim import (
    captcha_required as captcha_required,
)
from equity.adapters.acclaim import (
    doc_key as doc_key,
)
from equity.adapters.acclaim import (
    documents as documents,
)
from equity.adapters.acclaim import (
    legal_text as legal_text,
)
from equity.adapters.acclaim import (
    no_parcel as no_parcel,
)
from equity.adapters.acclaim import (
    record_day as record_day,
)
from equity.adapters.acclaim import (
    released_through as released_through,
)
from equity.adapters.acclaim import (
    row_id as row_id,
)
from equity.adapters.acclaim import (
    type_key as type_key,
)

CONFIG = "recorders/oh.hamilton.recorder_index.yaml"
HamiltonConfig = AcclaimConfig


def load_config() -> AcclaimConfig:
    return acclaim.load_config(CONFIG)


_CFG = load_config()
BASE = _CFG.base_url
SEARCH_URL = _CFG.search_url
GRID_URL = _CFG.grid_url
COUNTY = _CFG.county
HEALTH_DAY = _CFG.health_day
# The grid's own field names: the health check's shape.
GRID_FIELDS = tuple(sorted(_CFG.columns.values()))
RL_SUFFIX = " (RL)"
PLACEHOLDER_NAMES = _CFG.placeholder_names


def type_keys(description: str) -> tuple[str, ...]:
    """The config keys a grid description is looked up under: itself, then without a
    trailing registered-land ' (RL)' ('DIVORCE DECREE (RL)' is a DIVORCE DECREE)."""
    return acclaim.type_keys(description, load_config().type_suffixes)


def grid_row(raw: Mapping[str, Any]) -> dict[str, Any]:
    """The fields kept from one grid row (names, parcel, legal, book/page, type, dates)."""
    return acclaim.grid_row(raw, load_config())


def parse_grid(content: bytes | str) -> tuple[int, list[dict[str, Any]]]:
    """(Total, kept rows) of one GetSearchResults page (see acclaim.parse_grid)."""
    return acclaim.parse_grid(content, load_config())


def parcel_uid(number: str, pattern: re.Pattern[str]) -> str | None:
    """'591-0025-0068-00' -> '39061-059100250068' (the CAGIS PARCELID); None for any other
    shape (another suffix, a consolidation note, a short old number)."""
    return acclaim.parcel_uid(number, replace(load_config(), parcel_pattern=pattern))


def recorded_seq(instrument: str, recorded_on: date) -> int | None:
    """Instrument numbers (2026-0096446, 05-0086920) run in recording order within a year."""
    return acclaim.recorded_seq(instrument, recorded_on, load_config().seq_pattern)


def instrument_uid(key: str) -> str:
    return f"{HamiltonRecorderIndex.source_id}:{key}"


class HamiltonRecorderIndex(AcclaimRecorderIndex):
    source_id: ClassVar[str] = "oh.hamilton.recorder_index"
    config_file: ClassVar[str] = CONFIG
