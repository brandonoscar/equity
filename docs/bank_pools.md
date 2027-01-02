# Bank pools

A list of the open judgments that one bank holds, counted under the bank's old names too and
across every loaded court. Use it to offer a bank one cash price for 20 or more of its old
judgments. The largest banks stay hidden from single leads (decided 2026-12-15, see
`equity.big_creditors`). This list is separate from those leads and changes nothing in them.

```bash
uv run python -m equity.bank_pools fetch <source> ... --out data/derived/bank_pools/lake --budget-gb 2
uv run python -m equity.bank_pools pools --lake data/derived/bank_pools/lake --exclude <held.csv>
```

`fetch` copies the current rows of the seven court tables it reads (`judgment`,
`judgment_event`, `party`, `court_case`, `judgment_obligor`, `claim_holder`, `case_party`) from
storage. It reads the tables in the order given and stops before the next one would go over
the budget. Each table counts at its full stored size. Storage bills downloads, so a larger
budget needs the owner's yes.

`pools` writes three files to `data/derived/bank_pools/` (git-ignored, because they name
debtors):

| File | One row per | What it holds |
|---|---|---|
| `banks.csv` | bank | counts by status, amount left, counties, oldest and newest, the names printed, `check` notes |
| `pools.csv` | bank with `--min-open` (20) or more open on the record | the same columns |
| `judgments.csv` | judgment | bank, status, court, docket, entered, age, amount, left, debtors |

## How it reads

- **Which bank.** For the largest banks (FDIC, $10B+), the creditor's printed name is matched
  to `config/big_creditors.json`. That list includes up to ten former names, the holding
  company and every bank that merged in, so a judgment won by Wachovia counts in Wells
  Fargo's pool. If a smaller bank uses the same name, the judgment stays in the pool and
  `check` says so. If the name belongs to two of the largest banks, it gets its own line
  marked "can't tell". All other banks are grouped by printed name only, because their old
  names are not known here. A name that a smaller bank shares with one of the largest stays
  on its own line, and `check` names the large bank it may be. Insurers and trusts suing
  through a bank as trustee are flagged or left out. Debt buyers, funding companies,
  governments and people are left out.
- **Who holds it.** Where the court records the holder (`claim_holder`), that holder is used,
  read the same way as `equity.creditor_contacts`. Where the court records only the parties,
  the plaintiff is used and `holder` says "plaintiff as filed". If a judgment was assigned
  and the court was not told, the assignment does not show.
- **Counted once** by the rules of `equity.creditor_contacts`: rows of one case that share a
  debtor or an amount count as one judgment, and so does the same exact amount on two dockets.
- **Status.**
  - `open_on_record`: the record shows no satisfaction or vacatur.
  - `cant_tell`: the court prints no satisfactions at all (Harris County JP is one), or the
    judgment comes from a recorder index (below), so it may already be paid. It is never
    counted as open.
  - `with_others`: another creditor is named on the same judgment (held jointly, or passed
    on). It is not counted as open, and it counts in each bank's line that is named.
  - `unclear` and `ended`: as `equity.creditor_contacts` reads them.
  - `pool_if_unpaid` marks a bank that would reach the minimum if its `cant_tell` judgments
    were unpaid.
- **Left** is the amount minus any partial payment printed. It adds no interest or costs.
  There is no price: the buyer prices the pool.
- **Held already.** `--exclude` takes a private CSV with the columns `state,county,docket` for
  judgments the buyer already holds. Those are left out and counted in `held_already`. A cell
  can list several dockets separated by `/`. A docket matches however it is printed: spacing,
  dashes, leading zeros and a trailing type suffix such as `-NT` don't matter, and a New York
  index number's year may be printed in two or four digits. A recorder-index judgment matches
  by the book/page it is recorded at (`12/345`).
- **One debt in two sources** of one state (same bank, same exact amount, a shared debtor) is
  counted once; `also_in` names the other source.
- **Trusts suing by a bank as trustee** get their own line (`trust:`): the trust holds the
  judgment, not the bank.

## Recorder indexes (West Virginia)

West Virginia's county clerks list judgments as recorded documents: `judgment_lien_filing`
with the instrument, its parties and the book/page. `pools` reads a source that has
`judgment_lien_filing`, `instrument_party` and `party` (and `instrument` if present):

- Taken: entries whose kind (`judgment_class`, `config/judgment_classes.yaml`) is a state or
  federal money judgment, a judgment lien, or `unclear` (the entry does not say). Tax liens,
  other liens and criminal-case judgments are left out. `kind` shows which.
- The holder is the creditor as recorded (`holder` says so). An assignment recorded as a
  separate document is not linked.
- In most counties no release is linked to its judgment and almost no amount is printed, so
  every one is `cant_tell` with no amount (or `with_others` when another creditor is named on
  it). `cant_tell_recorded` counts them. An entry with any filing row of a left-out kind is left
  out.
- **Counties whose releases name what they release.** Some clerks print the book/page of the
  lien a release frees ("G/L 1950/709", "RELEASE - JB 48/31", "REL BK 12/34"). A county counts
  as linked when at least 90% of its full releases print a book/page, of at least 100
  (`LINKED_SHARE`, `LINKED_MIN`): decided from the data each run, no county list. On the
  December 2026 data: Wood, Jefferson, Lewis and Mineral. There:
  - a full release recorded on or after the judgment that cites its book/page and names one of
    its parties (a debtor, or a name of the creditor) ends it (`ended`; `release_linked` gives
    the date);
  - one that cites it but names none of its parties makes it `unclear` (`release_linked` =
    `unclear`): the same book/page may be another lien's in another book;
  - a partial release (doc type, or "PARTIAL" in its description) frees one property, not the
    debt: it is not an ending;
  - a later full release between a debtor and the creditor that cites no book/page at all
    (or one the reader cannot read, such as "G/L 10-100") also makes it `unclear`;
  - a judgment that prints no book/page or no filed date, and a citing release with no date,
    are never read as open (`cant_tell`, `unclear`);
  - with no release citing it, the judgment is `open_on_record`, as a court that prints
    satisfactions: a debt paid and never released still shows open.
  - A number counts as a citation only after a book word (G/L, BK, BOOK, JB, JMT, JUD, DOT, TDB,
    DB, DT, STL, OR...), at the start of the description, or after "&" following one. Dates
    (12/05/2019) and amounts ($1,234/5) are dropped; "LOTS 12/13" or "UNDIVIDED 1/2" are not
    citations.
  - Kept choice: a release naming only the creditor ends the judgment whatever book word it
    prints. On the linked counties' data judgment and trust book numbers do not overlap, so no
    such collision was found.
  - An instrument table stored without descriptions (a lake fetched before this rule) reads as
    not linked: fetch `instrument` again to read the links.
- A release recorded after the judgment between a debtor and a name of the same creditor is
  counted in `cant_tell_release_seen` (`release_same_parties` per judgment). Both dates must be
  printed. It may be the judgment's release, or a deed of trust's: it is never read as paid.
- The same judgment recorded twice in one county counts twice: nothing links the two entries.

## What it does not cover

- **Other recorder indexes** (most of New York, Florida and Ohio) record judgments as plain
  instruments without `judgment_lien_filing` rows. They are not read yet.
- **Courts with no endings printed** give `cant_tell`, never `open`.
- **Old names of banks under $10B** are not joined.
