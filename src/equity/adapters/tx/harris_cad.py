"""Harris Central Appraisal District (TX) public data files: owners, values, homestead and
deeds for every real property account.

HCAD publishes its real and personal property database free as tab-delimited text files
(hcad.org > Online Services > Public Data > Download Property Data; 'HCAD's data files are
available to users for import into other applications'). The download page is a small
script: its file list comes from hcad.org/actions/hcad-pdata/default/get-property-downloads
(JSON), and the files are served from download.hcad.org/data/CAMA/<year>/. Layouts:
pdataCodebook.pdf and Definition_help.pdf on the Public Data Help page. Read here, for the
newest tax year listed (2026, certified, files last updated November 29, 2026):

  Real_acct_owner.zip   real_acct.txt   one row per 13-digit account: owner name as mailed
                                         ('mailto'), mailing address, situs (site_addr_1-3),
                                         state class, land / building / extra feature / ag
                                         values, assessed, appraised and market value,
                                         value status
                        owners.txt      one row per account and owner line (ln_num, name,
                                         pct_own)
                        deeds.txt       one row per deed on the account: date of sale (dos),
                                         clerk year and clerk id (the county clerk's file
                                         number), deed id
  Real_jur_exempt.zip   jur_exempt_cd.txt  one row per account and exemption category (a
                                         blank category when the account has none)

The 13-digit account is the parcel key of tx.statewide.parcels and tx.harris.tax_judgments.
Homestead: an exemption category RES (Residential Homestead), PAR (Partial Residential
Homestead) or APR (Apportioned Partial Residential) on the account (desc_r_14_exemption_
category.txt); an account listed with none of them is not a homestead.

25.025: HCAD prints a withheld owner as 'CURRENT OWNER' (every owner line of the account);
such accounts (5,165 on the 2026 files, with 'CURRENT ADDRESS' or no mailing address on
most) are unknown owners. Long owner names wrap onto a second owner line; see owner_names.

download.hcad.org answers Range requests, so only these four members are transferred.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar

import duckdb

from equity.adapters.base import HealthReport
from equity.adapters.http import RangeClient
from equity.adapters.tx.cad_rolls import (
    CadRollAdapter,
    RemoteZip,
    mdy,
    money,
    rows_by_key,
    tsv_rows,
)

PAGE = "https://hcad.org/hcad-online-services/pdata/"
API = "https://hcad.org/actions/hcad-pdata/default"
COUNTY = "48201"
HOMESTEAD = frozenset({"RES", "PAR", "APR"})
WITHHELD = frozenset({"CURRENT OWNER"})
ACCT = ("acct", "yr", "mailto", "mail_addr_1", "mail_addr_2", "mail_city", "mail_state",
        "mail_zip", "mail_country", "site_addr_1", "site_addr_2", "site_addr_3", "state_class",
        "land_val", "bld_val", "x_features_val", "ag_val", "assessed_val", "tot_appr_val",
        "tot_mkt_val", "value_status", "new_own_dt")  # fmt: skip
OWNERS = ("acct", "ln_num", "name", "pct_own")
DEEDS = ("acct", "dos", "clerk_yr", "clerk_id", "deed_id")
EXEMPT = ("acct", "exempt_cat")


def pick(rows: Iterable[Mapping[str, str]], cols: Sequence[str]) -> Iterator[list[str]]:
    """The named columns of each row, account numbers unpadded ('0010010000013   ')."""
    for r in rows:
        acct = (r.get("acct") or "").strip()
        if acct:
            yield [acct, *((r.get(c) or "").strip() for c in cols[1:])]


def owner_names(lines: Sequence[Mapping[str, str]]) -> list[str]:
    """Owner names from an account's owner lines in ln_num order. HCAD wraps a long name onto
    the next line with no ownership share of its own ('RIVERSTONE RANCH AT CLEAR CREEK' +
    'HOMEOWNERS ASSOCIATION INC', 'BOB TESTOWNER & ANN T TESTOWNER' + 'REVOCABLE LIVING TRUST'):
    a zero-share line that starts with a word no owner name starts with (CONTINUES) is joined
    to the line before it. A zero-share line that is a public agency's tract or parcel label
    ('TRACT 13 (WILL CLAY PKWY)', 'PARCEL 59 (US 59 N)') names nobody and is dropped. Every
    other line is an owner of its own (co-owners also carry a zero share)."""
    names: list[str] = []
    for r in sorted(lines, key=lambda r: int(r["ln_num"]) if r["ln_num"].isdigit() else 0):
        name = " ".join(r["name"].split())
        if not name:
            continue
        share = money(r.get("pct_own"))
        zero = share is not None and float(share) == 0
        if zero and names and LABEL.match(name):
            continue
        if zero and names and name.split()[0] in CONTINUES:
            names[-1] = f"{names[-1]} {name}"
        else:
            names.append(name)
    return names


# Words that end an owner name but never begin one (entity forms, trust and association words).
CONTINUES = frozenset({
    "ASSOCIATION", "ASSN", "ASSOC", "INC", "LLC", "LP", "LTD", "CORP", "CORPORATION", "COMPANY",
    "CO", "TRUST", "TRUSTEE", "TRUSTEES", "REVOCABLE", "IRREVOCABLE", "LIVING", "HOMEOWNERS",
    "CONSTRUCTION", "PARTNERSHIP", "FOUNDATION", "FBO", "OF",
})  # fmt: skip
LABEL = re.compile(r"^(PARCEL|TRACT|TR)\s+\S*\d")


def roll_row(acct: Mapping[str, str], owners: Sequence[Mapping[str, str]],
             deeds: Sequence[Mapping[str, str]], exempt: Sequence[Mapping[str, str]]
             ) -> dict[str, Any]:  # fmt: skip
    pending = "pending" in acct["value_status"].lower()
    names = owner_names(owners) or ([acct["mailto"]] if acct["mailto"] else [])
    # One row per account; its categories space-separated ('RES V14 VTX'), blank for none.
    cats = {c for e in exempt for c in e["exempt_cat"].upper().split()}
    land = None if pending else money(acct["land_val"])
    bld = None if pending else money(acct["bld_val"])
    xf = None if pending else money(acct["x_features_val"])
    imprv = None if bld is None and xf is None else str(int(float(bld or 0) + float(xf or 0)))
    country = acct["mail_country"].upper()
    out_deeds = []
    for d in sorted(deeds, key=lambda d: (d["deed_id"].zfill(6), d["clerk_id"])):
        date = mdy(d["dos"])
        if date and d["clerk_id"]:
            out_deeds.append({"number": d["clerk_id"], "book": None, "page": None, "date": date,
                              "note": f"date of sale; clerk year {d['clerk_yr']}"
                              if d["clerk_yr"] else "date of sale"})  # fmt: skip
    year = acct["yr"]
    return {
        "account": acct["acct"],
        "owners": [{"seq": i, "name": n} for i, n in enumerate(names, start=1)],
        "withheld": bool(names) and all(n.upper() in WITHHELD for n in names),
        "mail_address1": acct["mail_addr_1"],
        "mail_address2": acct["mail_addr_2"],
        "mail_city": acct["mail_city"],
        "mail_state": acct["mail_state"] if country in ("", "US", "USA") else "",
        "mail_zip": acct["mail_zip"],
        # '0 COMMERCE ST': no house number assigned, so no situs address
        "situs_address": "" if acct["site_addr_1"].startswith("0 ") else acct["site_addr_1"],
        "situs_city": acct["site_addr_2"],
        "situs_zip": acct["site_addr_3"],
        "state_class": acct["state_class"],
        "tax_year": int(year) if year.isdigit() else None,
        "land": land,
        "improvement": imprv,
        "market": None if pending else money(acct["tot_mkt_val"]),
        "assessed": None if pending else money(acct["assessed_val"]),
        "homestead": bool(cats & HOMESTEAD) if exempt else None,
        "deeds": out_deeds,
    }


class HarrisCadRoll(CadRollAdapter):
    source_id: ClassVar[str] = "tx.harris.cad_roll"
    adapter_version: ClassVar[str] = "1"
    county: ClassVar[str] = COUNTY
    label: ClassVar[str] = "Harris CAD"
    slices: ClassVar[int] = 32  # ~51,000 accounts a slice
    key_table: ClassVar[str] = "acct"
    key_column: ClassVar[str] = "acct"
    placeholders: ClassVar[frozenset[str]] = WITHHELD

    def __init__(self, client: RangeClient | None = None) -> None:
        # hcad.org robots.txt: Crawl-Delay: 3 (download.hcad.org has none: 404)
        self.client = client or RangeClient(min_interval_s=3.0, timeout_s=600.0)

    def source_row(self) -> Mapping[str, Any]:
        return {
            "source_id": self.source_id,
            "kind": "assessor",
            "jurisdiction": COUNTY,
            "access_method": "bulk",
            "base_url": "https://download.hcad.org/data/CAMA/",
            "terms_url": PAGE,
            "terms_summary": (
                "Harris Central Appraisal District Public Data: 'HCAD's data files are "
                "available to users for import into other applications'; 'HCAD does not provide "
                "technical support for the usage of this data'. Free, no login, CAPTCHA or fee; "
                "no license or use restriction stated (read 2026-12-02). hcad.org/robots.txt "
                "(2xx) has no Disallow and asks Crawl-Delay: 3; download.hcad.org/robots.txt "
                "answers 404 (RFC 9309: no rules). Owners shown as 'CURRENT OWNER' (Tax Code "
                "25.025) are loaded as unknown owners."
            ),
            "terms_checked_on": "2026-12-02",
            "robots_checked_on": "2026-12-02",
            "cost_model": "free",
        }

    def _json(self, path: str) -> Any:
        resp = self.client.get(f"{API}/{path}")
        if resp.status != 200:
            raise RuntimeError(f"{self.source_id}: HTTP {resp.status} for {API}/{path}")
        return json.loads(resp.content.decode("utf-8"))

    def downloads(self) -> tuple[str, dict[str, str], str | None]:
        """(tax year, {file name: url} for its real property files, last-updated date)."""
        years = sorted(str(y.get("taxyears") or "").strip() for y in self._json("get-tax-years"))
        year = years[-1]
        files = self._json(f"get-property-downloads?t={year}&c=CAMA&s=Real%20Property")
        urls = {str(f["filename"]).strip(): str(f["downloadLink"]).strip() for f in files}
        flag = self._json(f"get-certification-flag?t={year}")
        updated = str((flag[0] if flag else {}).get("lastUpdatedDate") or "")
        try:
            when = datetime.strptime(updated, "%B %d, %Y").replace(tzinfo=UTC).date().isoformat()
        except ValueError:
            when = None
        return year, urls, when

    def build(self) -> tuple[dict[str, tuple[Sequence[str], Iterable[Sequence[str | None]]]],
                             dict[str, Any]]:  # fmt: skip
        year, urls, updated = self.downloads()
        missing = {"Real_acct_owner.zip", "Real_jur_exempt.zip"} - set(urls)
        if missing:
            raise RuntimeError(f"{self.source_id}: {sorted(missing)} not listed for {year}")
        owner = RemoteZip(self.client, urls["Real_acct_owner.zip"])
        jur = RemoteZip(self.client, urls["Real_jur_exempt.zip"])
        skipped: dict[str, int] = {}
        meta = {"export": urls["Real_acct_owner.zip"], "file_date": updated, "tax_year": year,
                "retrieved_at": self.client.now().astimezone(UTC).isoformat(),
                "skipped_lines": skipped}  # filled while the tables are read  # fmt: skip

        def read(z: RemoteZip, member: str, cols: Sequence[str]) -> Iterator[list[str]]:
            return pick(tsv_rows(z.lines(member), skipped=skipped, name=member), cols)

        return {
            "acct": (ACCT, read(owner, "real_acct.txt", ACCT)),
            "owners": (OWNERS, read(owner, "owners.txt", OWNERS)),
            "deeds": (DEEDS, read(owner, "deeds.txt", DEEDS)),
            "exempt": (EXEMPT, read(jur, "jur_exempt_cd.txt", EXEMPT)),
        }, meta

    def roll_rows(self, con: duckdb.DuckDBPyConnection, keys: Sequence[str],
                  meta: Mapping[str, Any]) -> list[dict[str, Any]]:  # fmt: skip
        accts = rows_by_key(con, "acct", "acct", keys)
        owners = rows_by_key(con, "owners", "acct", keys)
        deeds = rows_by_key(con, "deeds", "acct", keys)
        exempt = rows_by_key(con, "exempt", "acct", keys)
        return [roll_row(accts[k][0], owners.get(k, []), deeds.get(k, []), exempt.get(k, []))
                for k in keys if k in accts]  # fmt: skip

    def health(self) -> HealthReport:
        try:
            year, urls, updated = self.downloads()
            names = set(RemoteZip(self.client, urls["Real_acct_owner.zip"]).members())
        except (RuntimeError, OSError, ValueError, KeyError) as exc:
            return HealthReport(self.source_id, False, datetime.now(UTC), repr(exc))
        ok = {"real_acct.txt", "owners.txt", "deeds.txt"} <= names
        return HealthReport(self.source_id, ok, datetime.now(UTC),
                            f"tax year {year}, updated {updated}",
                            shape=tuple(sorted(names)))  # fmt: skip
