# Hidden parties (`equity.connections`)

Who else do the records tie to this debt, name, parcel or case? Every answer from the
`equity-tools` MCP server about a party, parcel, judgment or lead carries the short version, so
nobody has to ask. Nothing here says that anyone is liable, and nothing is scored.

```bash
uv run python -m equity.connections <ref>                      # two steps out, strongest first
uv run python -m equity.connections --name "NAME" --state OH   # every record of that name
uv run python -m equity.connections <ref> --page               # one page, data/derived/connections/
uv run python -m equity.connections <ref> --store              # the links as Parquet, same folder
```

A ref is `source_id:party_id`, `source_id:instrument_uid`, `source_id:case_uid`, a `parcel_uid` or
`source_id:business:<sos_id>`. If one id could be two of these, put `party:`, `doc:`, `case:`,
`parcel:` or `business:` in front. As a tool it is `connections` (`links: true` adds every link row).

## Strengths

| | Label | Means |
|---|---|---|
| 1 | owes | printed as a debtor, borrower or obligor on the same debt |
| 2 | same record | named on one record together; not shown to owe |
| 3 | same identity | the matcher's grade A, or the one registered company of that name in the state |
| 4 | review | the matcher's grade B, or one of several registered companies of that name |
| 5 | lead only | a shared address or name and nothing else |

- A path is as strong as its weakest link.
- "Owes" needs one debt along the whole path. The debtor's co-borrower on another loan is
  strength 2 to this debt.
- A shared name or address is always 5 and is never followed.
- A defendant with no judgment printed against them is 2, not 1. So is someone who signed a
  mortgage or lien as grantor.
- "Owes" is what the document prints. It does not say the debt is still open.

`config/link_rules.yaml` holds the link types, their strengths, the limits and the roles that are
never followed.

## What a step is

One step goes from one name to the next through a record. Another record of the same person
(grade A or B) is not a step. So debtor, their registry record, their company, its other member is
two steps.

Listed, never followed:

- registered agents, lenders, creditors, plaintiffs, trustees, assignors and assignees
- anything tied to more than 50 records (`hubs` in the full answer)
- the other side of a deed, unless the debtor gave the land from 180 days before to 365 days after
  a debt

Same-name and same-address leads are looked up for the starting record only, not for each name
found on the way: a namesake of a co-owner says nothing about the debt.

A lender or creditor is not followed. When it is the starting record, the debtors on its paper
come back as `named_with_it` (strength 2), not as creditors themselves.

`cut` says when an answer is not complete: a party with more than 50 documents (the newest 50 are
read), more than 200 records to grade, or time run out.

## Later companies

Two links say that a company came after a debt:

- `later_company`: the debtor runs a company formed after the debt.
- `successor_company`: the debt is a company's, and someone who runs that company also runs one
  formed later. The note gives the days and names the company that owes.

"Runs" there means a printed role of officer, director, member or manager (`running_roles`). An
organizer, an incorporator or a role kept as `other` is often a filing service or a process address,
so it makes no successor. A company is never its own successor.

Both follow the person's own registry record, or one the matcher grades A or B. A namesake's
company is not reached. Neither link says that the new company owes the old one's debt.

## The network

The `network` tool draws a party's links as nodes and edges (`connections.network`). It draws the
edges of `search --network`, plus `co_borrower`, `got_land` and `later_company`, and keeps this
page's limits:

- Shown and not walked through: a registered agent and the companies it serves, the other roles
  listed above, names at the same address, and anything tied to more than 50 records.
- `hubs` lists what was too big to walk through, with how many records each has.
- Nodes come nearest first, each with its `step`. The party asked about is always the first. At one
  distance land, names and companies come before cases and documents, so those are left out first.
- A name on a suppression list is not shown, not walked through and not in `hubs`.
- `showing` counts them ("200 of 512 nodes, up to 2 steps out"). `cut` says why any are missing.

A same-name record in another source is still walked through, as it always was, so a debtor's lien
record leads to the roll record of that name. The edge says `same_name`: a lead.

## The links as data

One row per link, like a chain of title: `from_node`, `from_name`, `to_node`, `to_name`, `type`,
`strength`, `via` (the kind of record), `document`, `dated`, `from_role`, `to_role`, `note`,
`step`, `path_strength`. `find_again(con, row)` looks a stored row up from its document alone. The
files name people, so they stay under `data/derived/` (git-ignored).

## The "related names" block

At most 10 names, strongest first, and always under 400 tokens by a count that runs high. The last
line counts the rest. It comes as a second text beside the tool's own JSON, which is unchanged. It
starts from the first 5 records of the answer and stops after 8 seconds, saying so. If it fails, it
says that, and the answer itself still arrives.

To show it on the command line, `search.py` needs this after it prints an answer about `refs`
(import inside the function: `connections` imports `search`):

```python
from equity import connections

print(connections.related(con, refs))
```

## From the mentions table

`from_mentions` reads the mentions table (`docs/mentions.md`, PR 330) by name or by record, one
step. The table says which names share a record. It has no party ref and does not say which address
belongs to which name, so it cannot show that two records name one person. Two full steps need the
index, or a `party` column on the table's name rows.

## Measured (2026-12-27)

On four stored sources (one Colorado recorder and roll, one Iowa roll, the Iowa company registry:
845,000 names, 133,000 documents, 352,000 companies), read only:

- 250 random documents: every named party found (826, less 10 blank or "unknown" names that are
  left out on purpose), none that is not on the document. 200 random companies: every officer and
  agent found.
- 980 of 980 sampled links found again from their document. No shared name or address above 5.
- Median 0.1 to 0.3 seconds an answer, slowest 2.8. The block's longest was 353 tokens.
- The same rows copied to 35 million names: median 0.2 to 1.1 seconds with the row locators of PR
  320, 0.4 to 0.9 without. `connections` uses the locators when the index has them.

Not measured: the shared national index (273 million names).

**What recorder data allows.** In that recorder source every document gives its people new party
ids, with no address. So the debtor's other deeds and loans there come back as same-name leads (5),
which are not followed: the person who got the land is one `connections` call away on that lead.
"Got land near the debt" needs a source that keeps one id per person, or a grade A or B record.
