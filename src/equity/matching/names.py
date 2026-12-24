"""The people inside an owner-name string, so a debtor's own name can meet it.

Owner rolls print several owners and trusts in one string. A name key is the set of a
name's words, so "SMITH JOHN A & JANE B" (words A B JANE JOHN SMITH) never equals the debtor
"JOHN A SMITH" (A JOHN SMITH). owner_name_variants splits such strings deterministically:

  joint   "SMITH JOHN A & JANE B"   -> "SMITH JOHN A", "SMITH JANE B"
          "JOHN A & JANE B SMITH"   -> "JOHN A SMITH", "JANE B SMITH"
          "SMITH JOHN & DOE JANE"   -> "SMITH JOHN", "DOE JANE"
          The shared surname is carried over only when one part is a bare first name (one
          or two words, the second a single letter: 'JANE', 'JANE B'). Rolls print either
          LAST FIRST ("SMITH JOHN A & JANE B": the surname is the first word) or FIRST LAST
          ("JOHN A & JANE B SMITH": the last word); which is told from which part is bare.
  trust   "JOHN A SMITH REVOCABLE TRUST", "SMITH JOHN A TR", "SMITH JOHN A TRUSTEE",
          "JOHN SMITH LIVING TRUST DTD 01/02/2003" -> "JOHN A SMITH" / "SMITH JOHN A" ...
          the settlor's (or trustee's) own name; "SMITH FAMILY TRUST" names no person.

Tenancy and marital tags (ET UX, ET VIR, ET AL, JTWROS, JT TEN, TEN COM, H/W, L/E, LIFE
ESTATE, C/O; Ohio rolls' closing SURV and S&T, Virginia rolls' R/S) are dropped from the
name first. They are kept, not lost: tenancy_tag reads the form of ownership a string states
(TENANCY, strongest first) and matches carry it as owner_tenancy, so entireties, survivorship
and life-estate parcels can be flagged.
A part keeps only if it has at least two words. Names that
split into nothing new give no variants. A business name (one that ends in an entity form
such as LLC or INC, or carries an organization word other than a trust's) is never split:
"SMITH & JONES LLC" names no person. Pure string rules, no lookup tables of people.

Debtor names (debtor_name_variants) also print aliases, each the same debtor:

  alias   "JOHN SMITH DBA SMITH PLUMBING"  -> "JOHN SMITH", "SMITH PLUMBING"
          "JOHN SMITH AKA JACK SMITH", "ACME INC FKA ACME LLC", "T/A", "D/B/A", "N/K/A"
          A sole proprietor's trade name is the person's own debt; each part is then split
          like an owner string ("JOHN & JANE SMITH DBA ..." -> both people, kind 'joint').
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from equity.matching.orgs import _ORG_WORDS, classify

TAGS = re.compile(
    r"\b(ET\s*UX|ETUX|ET\s*VIR|ETVIR|ET\s*AL|ETAL|JTWROS|JT\s*TEN|JTRS|TEN\s*COM|TEN\s*ENT|"
    r"H/W|W/H|L/E|LIFE\s+ESTATE|LIFE\s+EST|C/O|ATTN|DECD|DEC'D|DECEASED|HEIRS|"
    r"[AL]?SURV|SURVIVORSHIP|S&T|R/S)\b"
)
# Forms of ownership an owner string can state, strongest first: (tag, pattern). A string
# that states several gets the first. 'spouses' says the owners are married without naming
# the form (H/W, ET UX); entireties and community property depend on the state, so the tag is
# what the record says, not a conclusion.
TENANCY: tuple[tuple[str, str], ...] = (
    ("entireties", r"\b(TEN\s*ENT|TBE|T/E|TENANTS?\s+BY\s+(THE\s+)?ENTIRET(Y|IES))\b"),
    ("joint_survivorship", r"\b(JTWROS|JT\s*TEN|JTRS|JT\s*WROS|WROS|JOINT\s+TENANTS?|"
                           r"SURV|SURVIVORSHIP|R/S)\b"),
    ("in_common", r"\b(TEN\s*COM|TIC|TENANTS?\s+IN\s+COMMON)\b"),
    ("life_estate", r"\b(L/E|LIFE\s+ESTATE|LIFE\s+EST|LIFE\s+TENANT)\b"),
    ("community", r"\b(COMMUNITY\s+PROPERTY|COMM\s+PROP)\b"),
    ("spouses", r"\b(H/W|W/H|H&W|ET\s*UX|ETUX|ET\s*VIR|ETVIR|HUSBAND\s+(AND|&)\s+WIFE|"
                r"HUSB\s*(AND|&)\s*WIFE|HIS\s+WIFE|HER\s+HUSBAND|MARRIED)\b"),
)  # fmt: skip
_TENANCY = [(tag, re.compile(pat)) for tag, pat in TENANCY]


def tenancy_tag(raw: str | None) -> str | None:
    """The form of ownership an owner string states, or None when it states none."""
    s = (raw or "").upper()
    return next((tag for tag, pat in _TENANCY if pat.search(s)), None)


# A share of the title an owner string states: "50%", "1/2 INT", "UND 1/3", "UNDIV 25%".
# A fraction needs INT/INTEREST/SH/SHARE after it or UND/UNDIV/UNDIVIDED before it, so a date
# ("DTD 01/02/2003") is never a share.
_SHARE_PCT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,4})?)\s*(?:%|PCT\b|PERCENT\b)")
_SHARE_FRAC = re.compile(
    r"(?:\bUND(?:IV(?:IDED)?)?\.?\s+(\d{1,3})\s*/\s*(\d{1,3})\b"
    r"|(?<![\d/])(\d{1,3})\s*/\s*(\d{1,3})\s*(?:INT|INTEREST|SH|SHARE)\b)"
)


def stated_share(raw: str | None) -> Decimal | None:
    """The percent of the title an owner string states (0 < share <= 100), or None."""
    s = (raw or "").upper()
    m = _SHARE_FRAC.search(s)
    if m:
        num, den = (int(g) for g in (m.group(1, 2) if m.group(1) else m.group(3, 4)))
        pct = (Decimal(100) * num / den).quantize(Decimal("0.0001")) if den else None
    else:
        p = _SHARE_PCT.search(s)
        pct = Decimal(p.group(1)) if p else None
    return pct if pct is not None and 0 < pct <= 100 else None


def vesting_form(raw: str | None) -> str:
    """How an owner string says title is held (VOCABULARIES[title_vesting.tenancy_form]): the
    tenancy it states (tenancy_tag), else company, estate or trust by its words, else
    'unknown'. A single plain name is 'unknown', not 'sole': rolls often print only the first
    owner."""
    tag = tenancy_tag(raw)
    if tag:
        return tag
    name = _clean(raw or "")
    if not name:
        return "unknown"
    if _business(name):
        return "company"
    if _estate(raw or "") is not None:
        return "estate"
    if _trust(name) is not None:
        return "trust"
    return "unknown"


# Words that make a string a trust and are not part of the person's name.
TRUST_WORDS = {
    "TRUST", "TR", "TRS", "TRST", "TRUSTEE", "TRUSTEES", "TTEE", "TTEES", "TRSTE",
    "REVOCABLE", "IRREVOCABLE", "REV", "IRREV", "LIVING", "LIV", "FAMILY", "FAM",
    "DECLARATION", "DECL", "AGREEMENT", "AGMT", "DTD", "DATED", "UA", "UAD", "UTD", "UDT",
    "THE", "OF", "FBO", "SURVIVORS", "SURVIVOR", "SEPARATE", "PROPERTY", "JOINT",
    "MARITAL", "BYPASS", "EXEMPT", "QTIP", "GST", "ESTATE", "EST", "NO", "NUMBER", "1", "2",
}  # fmt: skip
# An estate (a deceased owner or debtor): "ESTATE OF JOHN SMITH", "SMITH JOHN EST", "JOHN SMITH
# DECEASED", "HEIRS OF JOHN SMITH". A life estate is a tenancy and REAL ESTATE a business word,
# neither an estate.
ESTATE_MARK = re.compile(r"\b(ESTATE|EST|DECEASED|DECD|DEC'D|HEIRS)\b")
ESTATE_WORDS = {"ESTATE", "EST", "OF", "THE", "HEIRS", "UNKNOWN", "DECEASED", "DECD"}
TRUST_MARK = re.compile(r"\b(TRUST|TR|TRS|TRUSTEE|TRUSTEES|TTEE|TTEES|TRST)\b")
SPLIT = re.compile(r"\s*(?:&|\bAND\b|/|;|\+)\s*")
SUFFIX = {"JR", "SR", "II", "III", "IV", "V", "2ND", "3RD"}
# Organization words that make a name a business; a trust's or an estate's words do not
# (they name the settlor or the deceased).
BUSINESS_WORDS = _ORG_WORDS - {"TRUST", "TRUSTEE", "TRUSTEES", "ESTATE", "ESTATES"}
# Alias markers between two names of one debtor (D.B.A. is read as DBA).
ALIAS = re.compile(
    r"\s*\b(?:D\s*/\s*B\s*/\s*A|DBA|A\s*/\s*K\s*/\s*A|AKA|F\s*/\s*K\s*/\s*A|FKA|"
    r"N\s*/\s*K\s*/\s*A|NKA|T\s*/\s*A|DOING\s+BUSINESS\s+AS|ALSO\s+KNOWN\s+AS|"
    r"FORMERLY\s+KNOWN\s+AS|NOW\s+KNOWN\s+AS|TRADING\s+AS)\b\s*"
)


def _clean(raw: str) -> str:
    s = TAGS.sub(" ", raw.upper())
    s = re.sub(r"\bU\s*/\s*[AD](\s*/\s*[AT])?\b", " ", s)  # U/A, U/D, U/D/T (under agreement)
    s = re.sub(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", " ", s)  # trust dates
    s = re.sub(r"[^A-Z0-9&/;+ ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _bare(words: list[str]) -> bool:
    """A first name alone: 'JANE' or 'JANE B'."""
    core = [w for w in words if w not in SUFFIX]
    return len(core) == 1 or (len(core) == 2 and len(core[1]) == 1)


def _joint(name: str) -> list[str]:
    parts = [p.split() for p in SPLIT.split(name) if p.strip()]
    if len(parts) < 2:
        return []
    out: list[list[str]] = []
    first, last = parts[0], parts[-1]
    if not _bare(first) and all(_bare(p) for p in parts[1:]):
        # LAST FIRST: 'SMITH JOHN A & JANE B' -> the surname is the first part's first word.
        out = [first] + [[first[0], *p] for p in parts[1:]]
    elif (not _bare(last) and any(w not in SUFFIX for w in last)
          and all(_bare(p) for p in parts[:-1])):  # fmt: skip
        # FIRST LAST: 'JOHN A & JANE B SMITH' -> the surname is the last part's last word.
        sur = [w for w in last if w not in SUFFIX][-1]
        out = [[*p, sur] for p in parts[:-1]] + [last]
    elif all(not _bare(p) for p in parts):
        out = parts  # every part a full name already
    names = [" ".join(p) for p in out if len([w for w in p if w not in SUFFIX]) >= 2]
    return names


def _estate(raw: str) -> list[str] | None:
    """The deceased named by an estate's string, or None when it is not an estate."""
    text = re.sub(r"\bLIFE\s+EST(ATE)?\b|\bREAL\s+ESTATE\b", " ", raw.upper())
    if not ESTATE_MARK.search(text):
        return None
    name = " ".join(w for w in _clean(text).split() if w not in ESTATE_WORDS)
    joint = _joint(name)
    if joint:
        return joint
    one = SPLIT.sub(" ", name).split()
    return [" ".join(one)] if len([w for w in one if w not in SUFFIX]) >= 2 else []


def _trust(name: str) -> list[str] | None:
    """The person names inside a trust's name, or None when the string is not a trust."""
    if not TRUST_MARK.search(name):
        return None
    kept = " ".join(w for w in name.split() if w not in TRUST_WORDS and not w.isdigit())
    joint = _joint(kept)
    if joint:
        return joint
    one = SPLIT.sub(" ", kept).split()
    return [" ".join(one)] if len([w for w in one if w not in SUFFIX]) >= 2 else []


def owner_name_variants(raw: str | None) -> list[tuple[str, str]]:
    """(name, kind) for each person inside an owner string: kind 'joint' (one of several
    owners printed together), 'trust' (the settlor or trustee of a trust) or 'estate' (the
    deceased of an estate). Empty when the string is one plain name or names no person."""
    if not raw:
        return []
    name = _clean(raw)
    if not name or _business(name):
        return []
    found: list[tuple[str, str]] = []
    deceased = _estate(raw)
    settlors = _trust(name)
    if deceased is not None:  # an estate: the deceased ('ESTATE OF JOHN SMITH')
        found += [(n, "estate") for n in deceased]
    elif settlors is not None:  # a trust: its settlors (both, for 'JOHN & JANE SMITH TRUST')
        found += [(n, "trust") for n in settlors]
    else:
        found += [(n, "joint") for n in _joint(name)]
    plain = re.sub(r"\s+", " ", name).strip()
    seen: set[str] = set()
    out = []
    for n, kind in found:
        key = " ".join(sorted(set(n.split())))
        # An estate's deceased is kept even when the cleaned string is the bare name
        # ("JOHN SMITH DECEASED"): the printed string's own key carries the marker.
        if n and (n != plain or kind == "estate") and key not in seen:
            seen.add(key)
            out.append((n, kind))
    return out


def _business(name: str) -> bool:
    """An entity-form name (LLC, INC, ...) or one with an organization word, unless that word
    is a trust's: a trust names its settlor."""
    c = classify(name)
    return c.org_form is not None or bool(set(name.split()) & BUSINESS_WORDS)


def debtor_name_variants(raw: str | None) -> list[tuple[str, str]]:
    """(name, kind) for each name inside a debtor string: kind 'alias' (a DBA, AKA or FKA
    name of the same debtor, a person or a business) or, as for owners, 'joint' and 'trust'.
    Empty when the string is one plain name."""
    if not raw:
        return []
    # D.B.A. / A.K.A. -> DBA / AKA; any other period separates words ("J.SMITH").
    text = re.sub(r"\b([A-Z])\.\s?([A-Z])\.\s?([A-Z])\b\.?", r"\1\2\3", raw.upper())
    text = text.replace(".", " ")
    parts = [p for p in (_clean(x) for x in ALIAS.split(text)) if p]
    if len(parts) < 2:
        return owner_name_variants(raw)
    found: list[tuple[str, str]] = []
    for part in parts:
        split = owner_name_variants(part)
        if split:
            found += split
        elif not SPLIT.search(part):
            found.append((part, "alias"))
    whole = _clean(text)
    seen: set[str] = set()
    out = []
    for n, kind in found:
        key = " ".join(sorted(set(n.split())))
        if n != whole and key not in seen:
            seen.add(key)
            out.append((n, kind))
    return out


# Trust facts an owner string prints (docs/definitions.md "Trust facts"): what the string says
# about a trust, read only where it is printed, never inferred. Bump the version when a pattern
# changes (the search index's trust_facts table carries it).
TRUST_FACTS_VERSION = "1"
# Revocability, as printed. REV alone is also an abbreviation of Reverend, so it counts only
# right before a word of a trust's name (REV LIV TR, REV TRUST); the other forms are
# unambiguous. IRREVOCABLE is tried first (REVOCABLE never matches inside it: no word break).
TRUST_REVOCABILITY: tuple[tuple[str, str], ...] = (
    ("irrevocable", r"\b(IRREVOCABLE|IRREVOC|IRREV)\b"),
    ("revocable", r"\b(REVOCABLE|REVOC)\b|\bREV\b(?=\s+(LIV|LIVING|TR|TRS|TRST|TRUST|FAM|"
                  r"FAMILY)\b)"),
)  # fmt: skip
_REVOCABILITY = [(v, re.compile(p)) for v, p in TRUST_REVOCABILITY]
# Words that only a trust's own name carries before TR or TRST ("SMITH FAMILY REV TR"): there
# the abbreviation is the trust's name, elsewhere ("SMITH JOHN A TR") it may be the trustee.
_NAME_QUALIFIERS = {"REVOCABLE", "IRREVOCABLE", "REVOC", "IRREVOC", "REV", "IRREV", "LIVING",
                    "LIV", "FAMILY", "FAM"}  # fmt: skip
_TRUST_END = re.compile(r"\b(TRUST|TRST|TR)\b")
# A trust number printed right after the trust word ("LAND TRUST NO 1234", "TRUST #5").
_TRUST_NO = re.compile(r"(?:\s+(?:NO\.?|NUMBER)\s*|\s*#\s*)\d[0-9A-Z-]*\b")
# TRUST followed by one of these names a company (BANK & TRUST CO, WILMINGTON TRUST NA).
_COMPANY_AFTER = {"CO", "COMPANY", "CORP", "CORPORATION", "INC", "BANK", "NA", "N",
                  "NATIONAL", "LLC", "LTD", "ASSOCIATION", "ASSN", "FSB", "SERVICES", "SVCS",
                  "GROUP"}  # fmt: skip
# Where a trust's printed name can start: after a comma, semicolon or bracket, after "TRUSTEE
# OF" (and TTEE, TR, TRS ... OF, FOR, UNDER), after C/O, FBO, U/A, or a date marker.
_NAME_START = re.compile(
    r"[,;()]|\bC\s*/\s*O\b|\bFBO\b|\bU\s*/\s*[AD](\s*/\s*[ADT])?\b|\b(DTD|DATED)\b|"
    r"\b(AS\s+)?(TRUSTEES?|TTEES?|TRSTEES?|TRSTE|TRS|TR)\s+(OF|FOR|UNDER)\b"
)
_LEADING = re.compile(r"^(?:[\s&+/.-]|AND\b|\d{1,2}\s*[/-]\s*\d{1,2}\s*[/-]\s*\d{2,4}\b)+")
_MONTHS = {"JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8,
           "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}  # fmt: skip
# A trust's date: a marker (DTD, DATED, U/A, U/A/D, UAD, UTD, UDT, U/D, U/D/T), optionally
# DTD or DATED again, then a date as month/day/year or "MONTH DAY, YEAR".
_TRUST_DATE = re.compile(
    r"\b(?:DTD|DATED|U\s*/\s*[AD](?:\s*/\s*[ADT])?|UAD|UTD|UDT|UA)\b\.?\s*(?:(?:DTD|DATED)\b\.?\s*)?"
    r"(?:(?P<m>\d{1,2})\s*[/-]\s*(?P<d>\d{1,2})\s*[/-]\s*(?P<y>\d{4}|\d{2})\b"
    r"|(?P<mon>JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\.?\s+(?P<md>\d{1,2})"
    r"(?:ST|ND|RD|TH)?,?\s+(?P<my>\d{4})\b)"
)


def _trust_date(m: re.Match[str]) -> tuple[str, date | None]:
    """The printed date and, when it prints a four-digit year and is a real day, that date.
    A two-digit year prints no century, so it gives no date (the text is kept)."""
    if m.group("mon"):
        y, mo, d = m.group("my"), _MONTHS[m.group("mon")], int(m.group("md"))
        text = m.group(0)[m.start("mon") - m.start(0) :]
    else:
        y, mo, d = m.group("y"), int(m.group("m")), int(m.group("d"))
        text = m.group(0)[m.start("m") - m.start(0) :]
    when = None
    if len(y) == 4:
        try:
            when = date(int(y), mo, d)
        except ValueError:
            when = None
    return text.strip(), when


def _trust_names(s: str) -> list[str]:
    """Each trust name the string prints, as printed: from where the name can start
    (_NAME_START, or after the previous name) to the trust word and any trust number."""
    out: list[str] = []
    floor = 0
    for m in _TRUST_END.finditer(s):
        before = s[: m.start()].split()
        prev = before[-1] if before else ""
        after = s[m.end() :].split()
        if m.group(1) != "TRUST" and prev not in _NAME_QUALIFIERS:
            continue  # TR, TRST: the trustee's mark unless a trust's name word comes first
        if prev in ("&", "AND") or (after and after[0].strip(".,") in _COMPANY_AFTER):
            continue  # BANK & TRUST, TRUST COMPANY: a company's name
        if prev == "OF" and len(before) >= 2 and before[-2] == "DEED":
            continue  # DEED OF TRUST: a document
        end = m.end()
        num = _TRUST_NO.match(s, end)
        if num:
            end = num.end()
        start = max([floor, *(x.end() for x in _NAME_START.finditer(s, floor, m.start()))])
        name = _LEADING.sub("", s[start:end]).strip()
        words = re.findall(r"[A-Z0-9]+", name)
        if any(w not in TRUST_WORDS for w in words):  # names something beyond trust words
            out.append(name)
        floor = end
    return out


def trust_facts(raw: str | None) -> list[dict[str, Any]]:
    """The trust facts an owner string prints, each {fact, value, value_date, printed}:
    trust_name (the trust's printed name), trust_revocability (revocable or irrevocable, as
    printed) and trust_date (the date after DTD, DATED, U/A ...; value_date only when the
    year has four digits). Upper case, spaces collapsed. Empty when the string is not a
    trust's (no TRUST, TR, TRUSTEE, TTEE ...) or prints none of them: nothing is inferred."""
    s = re.sub(r"\s+", " ", (raw or "").upper()).strip()
    if not s or not TRUST_MARK.search(s):
        return []
    out: list[dict[str, Any]] = []
    for name in _trust_names(s):
        out.append({"fact": "trust_name", "value": name, "value_date": None, "printed": name})
    for value, pat in _REVOCABILITY:
        hit = pat.search(s)
        if hit:
            out.append({"fact": "trust_revocability", "value": value, "value_date": None,
                        "printed": hit.group(0)})  # fmt: skip
    for m in _TRUST_DATE.finditer(s):
        text, when = _trust_date(m)
        out.append({"fact": "trust_date", "value": when.isoformat() if when else text,
                    "value_date": when, "printed": m.group(0).strip()})  # fmt: skip
    return out
