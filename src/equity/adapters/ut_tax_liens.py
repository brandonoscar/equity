"""Utah State Courts, "Tax Liens by County" (legacy.utcourts.gov/liens/tax/): the State Tax
Commission's warrants docketed in the district courts, and their releases.

    GET <url>                            the page: per county, one zip per week, about six weeks
    GET <url>files/t<CC><YY><DDD>_new.zip   CC county 01-29, the year and day of the year

Each zip holds one text file of 164-character records (layout: legacy.utcourts.gov/liens/):

    A  court type and location (5), case number (9), 'A', status, warrant number (11), tax
       account (10), cause (70), amount in cents (12), docket date YYMMDD, release date YYMMDD
    N  court (5), case number (9), 'N', name (50), a number masked to its last four digits (9),
       P person or B business, two address lines (30 each), city (16), state (2), zip (10)

Status F is a warrant filed; V, S and W one that is resolved (the Commission sends V whatever the
reason: paid, withdrawn or vacated) with its release date. An A record without a case number names
the court.

NEVER KEPT: the masked number and the tax account number. They are cut out as the record is read.
The child support liens beside this list (/liens/ors/) are not read.

Files older than about six weeks are taken down: poll at least monthly (config append_polls).

No login, no CAPTCHA; robots.txt does not name /liens/ (checked 2026-12-23).
Used by equity.adapters.liens (`api: ut_tax_liens`).
"""

from __future__ import annotations

import csv
import html
import io
import re
import zipfile
from collections.abc import Mapping
from decimal import Decimal

from equity.adapters.gsa_search import Client, Export

NAMES = 10  # debtors a warrant may name here (7 seen)
_DEBTOR = ("Name", "Kind", "Street", "City", "State", "Zip")
FIELDS = ("Court", "Case Number", "County", "Status", "Warrant Number", "Cause", "Amount",
          "Docketed", "Released", "File",
          *(f"{f} {n}" for n in range(1, NAMES + 1) for f in _DEBTOR))  # fmt: skip
WIDTH = 163
STATUSES = "AFSVW"
_PART = re.compile(r'href="(files/t(\d\d)(\d{5})_new\.zip)"|>\s*([A-Z][A-Za-z ]+?) County\s*<')


class UtahLienError(ValueError):
    """The page or a file is not laid out as published: nothing is loaded."""


def _date(yymmdd: str) -> str:
    if not yymmdd.strip().strip("0"):
        return ""
    if not re.fullmatch(r"\d{6}", yymmdd):
        raise UtahLienError("a date is not YYMMDD")
    year = int(yymmdd[:2])
    return f"{1900 + year if year > 60 else 2000 + year}-{yymmdd[2:4]}-{yymmdd[4:]}"


def files(page: str) -> list[tuple[str, str]]:
    """(county name, link) of every weekly file, under the county heading it stands below."""
    out, county, code = [], "", ""
    for m in _PART.finditer(page):
        if m.group(4):
            county, code = html.unescape(m.group(4)), ""
            continue
        if not county or code not in ("", m.group(2)):
            raise UtahLienError(f"{m.group(1)} does not stand below its county")
        code = m.group(2)
        out.append((county, m.group(1)))
    if not out:
        raise UtahLienError("the page lists no file")
    return out


def records(text: str, county: str, name: str) -> list[dict[str, str]]:
    """One row per warrant of a weekly file."""
    rows: dict[str, dict[str, str]] = {}
    debtors: dict[str, list[dict[str, str]]] = {}
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if not line.strip("\x1a "):
            continue
        key, kind = line[:14], line[14:15]
        if len(line) < WIDTH or kind not in ("A", "N"):
            raise UtahLienError(f"{name}: a record is not as published")
        if not key[5:].strip():
            continue  # the court's own line
        if kind == "N":
            who = {"Name": line[15:65], "Kind": line[74], "Street": line[75:105] + line[105:135],
                   "City": line[135:151], "State": line[151:153], "Zip": line[153:158]}  # fmt: skip
            debtors.setdefault(key, []).append({k: " ".join(v.split()) for k, v in who.items()})
            continue
        if line[15] not in STATUSES or not line[107:119].isdigit():
            raise UtahLienError(f"{name}: a warrant is not as published")
        rows[key] = {
            "Court": key[:5], "Case Number": key[5:].strip(), "County": county,
            "Status": line[15], "Warrant Number": line[16:27].strip(),
            "Cause": " ".join(line[37:107].split()),
            "Amount": str(Decimal(line[107:119]) / 100),
            "Docketed": _date(line[119:125]), "Released": _date(line[125:131]), "File": name,
        }  # fmt: skip
    if set(rows) != set(debtors):
        raise UtahLienError(f"{name}: a warrant without a name, or a name without a warrant")
    for key, row in rows.items():
        named = [dict(d) for d in dict.fromkeys(tuple(d.items()) for d in debtors[key])]
        if len(named) > NAMES:
            raise UtahLienError(f"{name}: a warrant names {len(named)} debtors")
        for n, who in enumerate(named, start=1):
            row.update({f"{k} {n}": v for k, v in who.items()})
    return list(rows.values())


def export_liens(client: Client, url: str, params: Mapping[str, str]) -> Export:
    """Every warrant and release on the page, as CSV. `limit` stops after that many."""
    limit = int(params.get("limit") or 0)
    resp = client.get(url)
    if resp.status != 200:
        raise UtahLienError(f"HTTP {resp.status} from {url}")
    found: list[dict[str, str]] = []
    for county, link in files(resp.content.decode("utf-8", errors="replace")):
        if limit and len(found) >= limit:
            break
        packed = client.get(url + link)
        if packed.status != 200:
            raise UtahLienError(f"HTTP {packed.status} from {link}")
        with zipfile.ZipFile(io.BytesIO(packed.content)) as z:
            for member in z.namelist():
                found += records(z.read(member).decode("latin-1"), county, member)
    found = found[:limit] if limit else found
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, FIELDS, restval="")
    writer.writeheader()
    writer.writerows(found)
    return Export(out.getvalue().encode() if found else b"", 0)
