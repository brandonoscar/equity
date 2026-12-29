# Records request kit: liens and judgments that are not online

Draft requests for the records the state gap report found only by request (to-do item 6 in
`reports/State by state gaps and risks.md`). **Nothing here has been sent.** Brandon sends each
one, from the company's own contact details, after rechecking the statute and the office's current
instructions. This is planning material, not legal advice.

## How every request works

1. **Requester block.** The company's name, business mailing address, business phone and a
   business e-mail. A person's name only where a form asks for a contact person.
2. **Ask for a copy of an existing record, not new work.** Offices may refuse to create records
   but must produce existing ones. Use this wording, adjusted to the office:

   > We request an electronic copy of the existing index of [judgments / judgment liens / lien
   > filings] maintained by your office, as exported from your current system: for each entry,
   > the party names and their roles, document type, recording or docket date, book and page or
   > instrument number, amount where indexed, and any satisfaction or release entry. A CSV,
   > spreadsheet or other delimited export is preferred; we do not need images. If there is a
   > fee, please send an estimate before processing.

3. **Purpose, only if asked.** Most offices do not ask. If one does, this statement is accurate:

   > The data will be used internally to maintain a reference database that matches public
   > records (property, court and business filings) to the correct parties. It will not be
   > published, sold or redistributed, and it will not be used for mailing lists or solicitation.

   Do not state a purpose where the law forbids asking for one; where a state requires a
   commercial-purpose statement (Arizona, A.R.S. 39-121.03), answer it truthfully (see
   `reports/Legal reads needed.md`).
4. **Drop deliveries** into `data/manual/<source_id>/` (gitignored) and tell Claude which file
   arrived; an adapter is written against the real file, not a guess at its layout.

## Order: cheapest and most valuable first

| # | Office | What to ask for | Why first | Known cost |
|---|---|---|---|---|
| 1 | Connecticut Department of Revenue Services | The current 90-day delinquency list | Statewide, names, addresses, tax type and amount; public by statute | Free (by e-mail) |
| 2 | Mississippi Department of Revenue | An extract of the State Tax Lien Registry | Every state tax lien enrolled since 2015-01-01; online only one name at a time | Not stated; MS may price data by commercial value |
| 2a | Pennsylvania Department of Revenue | The current Tax Lien Publication List | Every state tax lien the department files with a county prothonotary: name, last known city and county, amount, docket number and docket date; updated monthly | Not stated; ask for an estimate |
| 3 | West Virginia county clerks | Judgment lien and lien indexes | WV's 2015 FOIA amendment bars search and retrieval fees | Copy costs only |
| 4 | Georgia superior court clerks (start with Fulton, Cobb, DeKalb, Gwinnett) | Flat-file export of the lien and judgment index | O.C.G.A. 50-18-71 requires export from existing programs in flat-file form; GSCCCA statewide is paid | Copy or programming cost, estimate first |
| 5 | Florida clerks: Pinellas, Orange, Duval | Official records index export (judgments, liens, satisfactions) | Florida's records law is broad; these three have no free bulk feed in the repo | Clerks quote case by case |
| 6 | Texas county clerks: Tarrant, Fort Bend | Abstract of judgment index export | Abstracts are what make a Texas judgment a lien on land; clerk sites are robots-disallowed | Tarrant charges $8 per abstract copy; ask for the index, not the images |
| 7 | Franklin County, Ohio, Clerk of Courts | Index of certificates of judgment (ORC 2329.02) | In Ohio the lien is the certificate with the common pleas clerk, not the recorder | Not stated |
| 8 | Pennsylvania prothonotaries (start with Philadelphia, Allegheny, Montgomery) | Judgment index export | PA judgment liens are docketed by the prothonotary; no free bulk | Philadelphia civil history is sold for $25,000 flat; ask county by county for the index only |

## 1. Connecticut DRS 90-day delinquency list

- **Legal basis.** C.G.S. § 12-7a requires DRS to keep a public list of state taxes unpaid more
  than 90 days after appeal rights expire, with names, addresses, tax type and amount due.
  ([DRS 90-Day Delinquency List](https://portal.ct.gov/DRS/DRS-Commissioner/90-Day-Delinquency-List/90-Day-Delinquency-List))
- **Route.** E-mail DRS@ct.gov.
- **Draft.**

  > Subject: Request for the 90-Day Delinquency List (C.G.S. § 12-7a)
  >
  > We request an electronic copy of the current 90-Day Delinquency List maintained under
  > C.G.S. § 12-7a, including each listed taxpayer's name, address, tax type and amount due. A
  > CSV or spreadsheet is preferred. Please tell us if there is any fee before processing.
  >
  > [Company name, business address, phone, e-mail]

- **Source id when delivered:** `ct.drs.delinquency_90day` (adapter to be written on delivery).

## 2. Mississippi DOR State Tax Lien Registry

- **What it is.** `www.liens.ms.gov` lists every state tax lien enrolled since 2015-01-01 for
  any DOR-administered tax, searchable only by lien number or one debtor name at a time.
- **Ask for** an export of the registry's lien records (debtor name, address, lien number, tax
  type, amount, enrollment date, release or cancellation entries).
- **Note.** Mississippi agencies may charge fees reflecting a record's commercial value; ask for
  an estimate.
- **Source id when delivered:** `ms.dor.tax_liens`.

## 2a. Pennsylvania DOR Tax Lien Publication List

- **What it is.** The department publishes every state tax lien it files with a county
  prothonotary, updated monthly, on myPATH ("Lien Publication").
  ([PA Tax Liens](https://www.pa.gov/agencies/revenue/tax-compliance/pa-tax-liens))
- **Why a request.** `mypath.pa.gov/robots.txt` disallows every path (read 2026-12-29), so the
  list is not read by program. The amounts are the original lien amounts, not today's balance.
- **Legal basis.** Pennsylvania Right-to-Know Law, 65 P.S. 67.101 and following. Send it to the
  department's open-records officer; recheck the address and form on pa.gov first.
- **Draft.**

  > Subject: Right-to-Know request: Tax Lien Publication List
  >
  > We request an electronic copy of the current Pennsylvania Tax Lien Publication List as the
  > department publishes it on myPATH: for each lien, the taxpayer's name, city, county and
  > state, lien amount, docket number and docket date. A CSV or spreadsheet is preferred. If
  > there is a fee, please send an estimate before processing.
  >
  > [Company name, business address, phone, e-mail]

- **Source id when delivered:** `pa.dor.tax_liens`.

## 3. West Virginia county clerks

- **Why.** The 2015 amendment to the WV FOIA bars search and retrieval fees, so an index export
  costs copy charges only. Start with the largest counties (Kanawha, Berkeley, Cabell,
  Monongalia).
- **Ask for** the judgment lien and lien index (the standard wording above).

## 4. Georgia superior court clerks

- **Legal basis.** O.C.G.A. § 50-18-71 requires agencies to produce records from existing
  programs in flat-file form. The statewide GSCCCA lien index is a paid subscription and is not
  requested here.
- **Ask each clerk** (Fulton, Cobb, DeKalb, Gwinnett first) for a flat-file export of the
  general execution docket and lien index.

## 5. Florida clerks (Pinellas, Orange, Duval)

- **Ask for** the official records index export limited to judgments, liens and their
  satisfactions, with party names, document type, recording date, book/page or instrument
  number, and amount where indexed.
- **Note.** Owners protected under Fla. Stat. § 119.071 are removed from state files; expect the
  same in clerk exports.

## 6. Texas abstracts of judgment (Tarrant, Fort Bend)

- **Why.** A Texas judgment is a lien on land only once an abstract is recorded and indexed. The
  clerks' official-records sites (GovOS `publicsearch.us`) disallow automated access in
  robots.txt, so a request is the only route.
- **Ask for** the abstract-of-judgment index (defendant, plaintiff, amount, recording date,
  instrument number, release entries), not document images.

## 7. Franklin County, Ohio: certificates of judgment

- **Why.** Under ORC 2329.02 the judgment lien is a certificate of judgment filed with the
  common pleas clerk of each county. The clerk's site warns that data mining "will be detected
  and stopped", so a request is the route.
- **Ask for** the index of certificates of judgment with their satisfaction entries.

## 8. Pennsylvania prothonotaries

- **Why.** Judgment liens are docketed by the prothonotary of each county; there is no free bulk
  file, and Philadelphia's full civil history is sold for a $25,000 flat fee.
- **Ask each county** (Philadelphia, Allegheny, Montgomery first) for the judgment index only:
  defendant, plaintiff, amount, entry date, docket number and satisfaction entries.
