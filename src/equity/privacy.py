"""Birth dates and Social Security numbers printed in public records are never stored.

Courts and recorders sometimes print them inside a party's name or a docket line. Every source
is loaded through equity.ingest.load_fetched, which passes its rows through `scrub` first, so no
adapter has to remember to do this. What is cut, from every free-text column:

- a labeled Social Security number, whole, masked or only its last digits ('SSN 000-00-0000',
  'SS# XXX-XX-0000', 'last four of SSN: 0000');
- a masked number without a label ('XXX-XX-0000');
- a labeled birth date ('DOB 1/2/1900', 'born on January 2, 1900').

In the name columns also a bare 000-00-0000. Elsewhere that shape can be a parcel or case number,
so it is kept. Bare dates ('TRUST DATED 1/2/2003') and four bare digits are kept too: nothing says
they are private. An adapter that knows its source prints them bare cuts them itself.

Document pages (equity.documents) are scrubbed with strip_private(prose=True): running court text
writes these out in sentences ('Social Security Number is 000-12-3456', 'born on the 2nd day of
January, 1970'), a bare 000-00-0000 is cut as in a name, and line breaks are kept. The version of
this filter that scrubbed a page is stored with it (FILTER_VERSION), so a later, stricter filter
can re-scrub the pages it needs to.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

# Bump when the filter's rules change, so stored pages can be found and re-scrubbed.
FILTER_VERSION = "p16-r1"

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_DATE = (
    r"(?:[0-9]{1,2}[/.-][0-9]{1,2}[/.-](?:[0-9]{4}|[0-9]{2})(?![0-9])"
    r"|[0-9]{4}-[0-9]{2}-[0-9]{2}(?![0-9])"
    rf"|{_MONTH}\s+[0-9]{{1,2}}(?:st|nd|rd|th)?,?\s+[0-9]{{4}}(?![0-9])"
    # day first ('2 January 1970') and the deed form ('2nd day of January, 1970').
    rf"|[0-9]{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH},?\s+[0-9]{{4}}(?![0-9])"
    rf"|[0-9]{{1,2}}(?:st|nd|rd|th)?\s+day\s+of\s+{_MONTH},?\s+[0-9]{{4}}(?![0-9]))"
)
_SSN = r"(?:SSN|S\.S\.N\.?|SS\s?\#|SS\s?No\b\.?|social security(?:\s(?:number|no\b\.?|\#))?)"
_DIGITS = r"(?:[0-9X*]{3}[- ]?[0-9X*]{2}[- ]?[0-9X*]{4}|[X*-]*[0-9]{4})(?![0-9])"
_OPEN, _CLOSE = r"[\s,;(\[]*", r"[)\]]?"

_LABELED = re.compile(
    # 'DBA SOCIAL SECURITY TRUST # 000-00-0000': the trust is part of the name and stays.
    rf"(?P<kept>\bsocial security trust(?:\s+acc(?:oun)?t)?)[\s:.,\#]*(?:id\s?\#?\s*)?{_DIGITS}|"
    rf"{_OPEN}\b(?:DOB|D\.O\.B\.?|date\s+of\s+birth|birth\s?date|born(?:\s+on)?)"
    rf"[\s:.\#-]*(?:the\s+)?{_DATE}{_CLOSE}"
    # 'last four [of SSN] is/are 0000': the SSN label is optional, and a few filler words
    # ('is', 'are', 'of the defendant is') may sit between the label and the number.
    rf"|{_OPEN}\blast\s+(?:four|4)(?:\s+digits)?(?:\s+of)?(?:\s+(?:the|his|her|their))?"
    rf"(?:\s+{_SSN})?[^0-9\n]{{0,16}}?{_DIGITS}{_CLOSE}"
    rf"|{_OPEN}(?<![A-Za-z]){_SSN}(?!\s+trust\b)"
    rf"(?:[\s:.\#]*\(?(?:last\s+(?:four|4)(?:\s+digits)?|ending(?:\s+in)?)\)?)?"
    rf"[^0-9\n]{{0,24}}?{_DIGITS}{_CLOSE}"
    rf"|{_OPEN}(?<![A-Za-z0-9*-])(?:[X*]{{3}}-?[X*]{{2}}-?[0-9]{{4}}(?![0-9])"
    rf"|[X*]{{1,6}}-[X*]{{1,6}}-?[X*]*[0-9]{{4,}}(?:\.[0-9]+)?"
    rf"|(?=[0-9-]*[X*])[0-9X*]{{3}}-[0-9X*]{{2}}-[0-9X*]{{4}}(?![\w*-])){_CLOSE}",
    re.IGNORECASE,
)
_BARE_SSN = re.compile(
    rf"{_OPEN}(?<![A-Za-z0-9-])[0-9]{{3}}-[0-9]{{2}}-[0-9]{{4}}(?![\w-]){_CLOSE}"
)
# Cheap first look: nearly every value has none of these and is returned as it is.
_MAYBE = re.compile(
    r"SSN|S\.S\.N|SS ?\#|SS ?No|social sec|DOB|D\.O\.B|of\s+birth|birth|\bborn\b"
    r"|last\s+(?:four|4)|[X*]{3}-?[X*]{2}"
    r"|[X*]-[0-9X*]|[0-9]-[X*]"
    r"|[0-9]{3}-[0-9]{2}-[0-9]{4}",
    re.IGNORECASE,
)

NAME_COLUMNS = frozenset({
    "raw_name", "last_name", "first_name", "middle", "org_name_norm", "vesting_raw",
})  # fmt: skip
# Keys, hashes and provenance: never text a clerk typed.
_KEY = re.compile(r"(?:_id|_uid|_sha256|_uri|_hash|_url|_path|_norm_key)$")
_KEYS = frozenset({"jurisdiction", "record_key", "source_uri", "request", "geoid"})
_PROVENANCE = frozenset({"source", "fetch_log", "source_record"})


def strip_private(text: str, *, name: bool = False, prose: bool = False) -> str:
    """The text without birth dates and Social Security numbers; the same text if it has none.

    name:  a party-name column, where a bare 000-00-0000 is cut (elsewhere it may be a parcel or
           case number and is kept).
    prose: running document text (a court page). A bare 000-00-0000 is cut as in a name, and line
           breaks are kept (a field value's are collapsed, which would destroy a page's layout)."""
    if not _MAYBE.search(text):
        return text
    bare = _LABELED.sub(lambda m: m["kept"] or "", text)
    if name or prose:
        bare = _BARE_SSN.sub("", bare)
    if bare == text:
        return text
    if prose:
        # Keep newlines; collapse only the horizontal whitespace a cut can leave behind.
        out = re.sub(r"[^\S\n]+", " ", bare)
        return re.sub(r" *\n *", "\n", out).strip()
    return " ".join(bare.split()).strip(" ,;([")


# What a name that was nothing but a private number becomes: no letters, so it matches nobody
# (the schema does not take a blank name).
NO_NAME = "-"


def _scrub_row(row: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for column, value in row.items():
        if isinstance(value, str) and column not in _KEYS and not _KEY.search(column):
            out[column] = strip_private(value, name=column in NAME_COLUMNS)
    name = out.get("raw_name")
    if isinstance(name, str) and name != row["raw_name"] and not re.search(r"[^\W\d_]", name):
        out["raw_name"] = NO_NAME
    return out


def scrub(by_table: Mapping[str, list[dict[str, Any]]]) -> dict[str, list[dict[str, Any]]]:
    """One fetch's rows by table, scrubbed. A party whose name was nothing but a birth date or a
    Social Security number keeps its row, named NO_NAME, so the debt or case that points to it is
    not lost."""
    return {t: rows if t in _PROVENANCE else [_scrub_row(r) for r in rows]
            for t, rows in by_table.items()}  # fmt: skip
