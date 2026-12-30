# The packet for counsel

One claim, one packet: `uv run python -m equity.claim_package <judgment_ref> [--as-of DATE]`
writes `data/derived/claim_packages/<ref>.json`, `.md` (the full package and a file note) and
`.html` (one printable page). Real packets stay under `data/derived/` (git-ignored). A sample
made from the synthetic test world (made-up names) is in
[`samples/lawyer_packet_sample.html`](samples/lawyer_packet_sample.html) and
[`.md`](samples/lawyer_packet_sample.md), for counsel to mark up.

What each part is, and where it comes from (exact rules, no AI):

| Part | Rule | Code |
|---|---|---|
| Date beside every fact | the newest `fetch_log.retrieved_at` of the fact's source in the lake, or in `data/derived/freshness.json` (`freshness refresh`); else the index's `indexed_at`, labelled "read on or before"; else "not known". A parcel takes the oldest date of the sources that hold it | `freshness.py` |
| Stale warning | a debt source (the judgment's, its assignments' and releases') read more than 30 days before the packet's date, or with no known date. The title report warns on its recorder sources; the lead export ends each row with `source_read_on`, `source_read_basis`, `source_stale` | `freshness.stale` |
| Chain of assignments | creditor of record, then each recorded assignment by date. A gap is named when the creditor is not named, an assignor is not the holder before it (sorted-word name key), an assignor or assignee is not named, or an assignment has no date | `claim_package.assignment_chain` |
| Service of process | docket entries whose text says served, service or summons; "not checked" with no docket | `claim_package.service_of_process` |
| Payoff | `equity.payoff.owed` over the court's own record: the amount from the entry date at the rate the court prints, simple interest on actual days over 365, payments to interest first, less the payments the court records. "Not calculated", with the reason, when the court prints no rate, amount or entry date, when a payment has no amount, when the case holds several judgments, or when a release is on record. "Can't tell what is owed", with the figure before any payment, when the data does not hold that court's payment records. No state rate is used: none is approved | `claim_package.payoff` |
| Statutes | the enforcement clock (`config/sol.yaml`: approved with a statute and a confirmer), each drafted rule (`config/state_rules_proposed.yaml`: approved only with `approved_by`, none today), the proposed homestead exemption (`verified`). The page lists the rules used or flagged; the JSON lists all | `claim_package.statutes` |
| Documents to order | the judgment, any abstract, each assignment, an unrecorded assignment where the chain has a gap, the case file or full docket, proof of service when not checked, each release, a title search per parcel | `claim_package.documents_to_order` |

## One ledger

`equity.deal_ledger` (paid, spent, collected, task, done, void) now writes into
`equity.ledger`'s `data/derived/ledger/ledger.jsonl`: each entry is kept verbatim under the
line's `deal_entry`, beside the ledger fields its metrics count (paid is a purchase, spent a
cost, collected a receipt). Copy an old `data/derived/deal_ledger.jsonl` in once:

    uv run python -m equity.ledger merge-deal-ledger

It copies each entry once, never changes the old file, and exits 1 unless both totals checks
match: the deal ledger's summary of the old file against the merged entries, and the
ledger's purchase, cost and receipt sums against paid, spent and collected.
`uv run python -m equity.ledger recovered` gives claims, amount invested and amount recovered
by identity grade and by type of original creditor (entered on the purchase with `--grade`
and `--creditor-type`; "not entered" otherwise): counts and totals only.
