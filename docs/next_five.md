# The next five pieces

2026-12-28, 03:20 UTC. For the five sessions whose work is finished or only waits to be merged. Planning only: nothing
was merged, loaded, changed or deleted. It follows `docs/fifteen_sessions.md` (pieces 1 to 19); its "Rules for every session" apply.

| # | Piece | Session | Goal it serves | Start on top of |
|---|---|---|---|---|
| 20 | Mark paid judgments as paid when the payoff cites nothing | Free Search Pt 2 | effective search | PR 331 |
| 21 | Lookups from storage, a few whole states at a time | Data coverage by item type in America | faster search | PR 330 |
| 22 | Say "equity known" property by property, not county by county | Fable-level amplification opportunities | effective search | PR 342 |
| 23 | Put the 136 unread owner lists into the match | County data inventory check | more free data | PR 338 |
| 24 | Find documents hidden under "other", in every state | US real estate data coverage gaps | effective search, no lost data | `main` |

**Do 20 first.** PR 338 adds Florida clerks' judgments to the weekly match, and those clerks' payoffs cite no judgment.

## What was checked today

- **Payoffs.** Duval, Santa Rosa and Brevard FL have no citation table in storage at all. In 12 sampled files from each, 0 of
  2,795 satisfactions cite anything. Lubbock and Tom Green TX releases all cite. How many of the Florida ones pay
  judgments, rather than mortgages, was not counted.
- **A known miss.** PR 336's test case `judgment-paid-uncited` ("a paid judgment whose satisfaction cites nothing") is recorded
  as a miss. PR 331 ties mortgages only.
- **Owner lists.** 136 stored lists with 6,387,651 owner rows are read by no match run, counted from storage against PR 338's
  list of runs.
- **Philadelphia.** In 10 of 517 files, 87.6% of 25,257 mortgages have a parcel number. Of the 3,388 that don't, 98%
  print a street address. Matching that address to the city's parcel list ties only 12% of them, so tying more will not reach the
  owner's 95% line. Asking whether an untied mortgage could be on *this* property can.
- **Lookups from storage.** Taken from PR 330, not rerun: 48 of 48 answered under 2 seconds, on ten Ohio sources.
- **Hidden documents.** Taken from the earlier research, not rerun: 4,077 of 205,112 sampled documents sit in "other" while their
  name says deed, lien, release or judgment.

## Who owns which files

| # | Files only this piece edits |
|---|---|
| 20 | new `matching/judgment_releases.py`, `matching/equity.py`, `forensic.py`, `court_judgments.py`, `docs/judgment_releases.md` |
| 21 | `mentions.py`, `remote_lookup.py`, `docs/mentions.md`, `docs/mentions_benchmark.md` |
| 22 | `mortgage_search.py`, `matching/liens_ahead.py`, `claim_package.py`, `v_parcel_equity` in `search_index.py`, `docs/mortgage_search.md` |
| 23 | new files in `config/match_sources/owners/`, `docs/owner_lists.md` |
| 24 | new `tests/formats/`, new `quality/hidden_types.py`, `docs/hidden_types.md` |

`matching/equity.py` is in both PR 331 and PR 342, so piece 20 owns it from here. If piece 22 needs a line there, it writes the
line in its pull request for piece 20 to add. Nobody edits `resolve.py`, `search.py` or the adapters: other sessions have them.

## First messages

### 20. Free Search Pt 2

```text
Yes, start your next piece in this session: piece 20 of docs/next_five.md on branch claude/sweet-sagan-tgmsto, marking a paid judgment as paid when its payoff cites nothing. Read that file and "Rules for every session" in docs/fifteen_sessions.md first. Build on top of your PR 331.

1. Count first: for each stored clerk's index, how many satisfactions and releases cite nothing, and how many could pay a judgment or a lien instead of a mortgage. Start with Duval, Santa Rosa and Brevard FL, because PR 338 adds their judgments to the weekly match.
2. Write matching/judgment_releases.py with PR 331's idea: same county, same debtor, same creditor or its recorded assignee, payoff on or after the judgment, one payoff closes one judgment. If several judgments fit, say "one of N is paid" and never pick by date. A satisfaction that could pay a mortgage instead stays "unclear".
3. Test it where payoffs do cite (Lubbock and Tom Green TX): hide the citation and see how often the rule is right. Report right, wrong and unclear.
4. Show the result wherever a judgment is shown as open: the match and the lien stack. Piece 22 has claim_package.py: write any line you need there in your pull request. "Paid, by matching parties" is always labelled that way. No lead is dropped.
5. PR 336 has a test case for this, judgment-paid-uncited. Show that it now passes, without editing that branch.

Done when: at least 97% of the judgments called paid are right on the hidden-citation test, and you give the Florida counts before and after. If it can't reach 97%, call them "maybe paid" and say so.
Files you own: matching/judgment_releases.py, matching/equity.py, forensic.py, court_judgments.py, docs/judgment_releases.md.
Use a few stored files, not the 34 GB index, and keep downloads under 5 GB in total. Pull request only. Merging, deleting or replacing stored data, and spending any money each wait for my own yes. Never store Social Security numbers or birth dates.
```

### 21. Data coverage by item type in America

```text
Yes, start your next piece in this session: piece 21 of docs/next_five.md on branch claude/sweet-sagan-tgmsto, fast lookups straight from storage for a few whole states. Read that file and "Rules for every session" in docs/fifteen_sessions.md first. Build on top of your PR 330.

Why: a search needs a 34 GB download today. Your test answered from storage in about 0.6 seconds, but only for ten Ohio sources.

1. Add a party column to the mentions table, so a connection can go two steps. PR 346 says one step is the limit without it.
2. Work out the size before building: rows, GB stored, GB downloaded to build, and the monthly cost, for Ohio, Florida, New York and the whole country. Check it against what our storage plan already includes.
3. Build one whole state locally, Ohio, within 5 GB of downloads. If it needs more, build the judgment and owner sources first and say what is left out.
4. Check 200 lookups against the source files. Every answer must match exactly.
5. Write one command that answers a name, address, parcel or case from storage with no index download, and says which sources it covers and how old they are. "Not covered here" must never look like "nothing found".
6. Stop before uploading. Show me the size, the cost and the list of files, and wait for my yes.

Done when: Ohio is built and checked, one more state is sized, and the upload is ready for my decision.
Files you own: mentions.py, remote_lookup.py, docs/mentions.md, docs/mentions_benchmark.md. Do not edit search.py, search_index.py or mcp_server.py.
Pull request only. Merging, uploading, deleting or replacing stored data, and spending any money each wait for my own yes. Never store Social Security numbers or birth dates.
```

### 22. Fable-level amplification opportunities

```text
Yes, start your next piece in this session: piece 22 of docs/next_five.md on branch claude/sweet-sagan-tgmsto, saying "equity known" property by property. Read that file and "Rules for every session" in docs/fifteen_sessions.md first. Build on top of your PR 342, and keep PR 339 healthy while you work.

Why: PR 342 rightly stops claiming equity where mortgages can't be found by parcel, but it judges a whole county at once. Philadelphia falls to "partly searched" because about 12% of its mortgages have no parcel number. About 98% of those print a street address, so for most properties we can still tell that none of them is on it.

1. For one property, list the mortgages in its county with no parcel that could be on it: same house number and street, with ranges like 1625-35 and unit numbers handled, or the same owner's name. A mortgage with neither an address nor a usable name counts as "could be anywhere".
2. Give three answers: searched (nothing left that could be on it), possible mortgage (list it with its reference), and unknown. Count the "could be anywhere" mortgages and show that number.
3. Test it: take mortgages that do have a parcel number, hide the number, and check the rule still lists each one as possible for the right property. A missed mortgage is the error that matters.
4. Run it on Philadelphia, then on Indian River FL and Hamilton OH from a few stored files.
5. Do not change my 95% line. Show me what share is accounted for under the new rule and ask whether that may count.

Done when: at least 99% of the hidden mortgages are caught, and you report how many Philadelphia properties go back to "searched".
Files you own: mortgage_search.py, matching/liens_ahead.py, claim_package.py, v_parcel_equity in search_index.py, docs/mortgage_search.md. Piece 20 owns matching/equity.py: if you need a line there, write it in your pull request. PR 347 also edits claim_package.py, so change only its equity check.
Keep downloads under 5 GB in total and do not pull the 34 GB index. Pull request only. Merging, deleting or replacing stored data, and spending any money each wait for my own yes. Never store Social Security numbers or birth dates.
```

### 23. County data inventory check

```text
Yes, start your next piece in this session: piece 23 of docs/next_five.md on branch claude/sweet-sagan-tgmsto, putting the owner lists we already store into the weekly match. This is piece 19 of docs/fifteen_sessions.md, brought up to date. Read both, and its "Rules for every session", first. Build on top of PR 338.

Why: 136 stored owner lists with 6.39 million rows are read by no match run. The largest are Bexar TX (723,652), El Paso CO (416,142), Rutherford TN (181,206), Benton AR (174,276) and Bell TX (167,011). The data is free and already here.

1. List all 136, largest first: has names, has mailing addresses, date read, registered on main or in PR 343, held for its site's terms, or a duplicate of a statewide list.
2. Leave out any without names, any held for terms, and any marked as a duplicate. Another session registers sources (PR 343), so do not register them yourself: list the ones that still need it.
3. Add the rest through files in config/match_sources/owners/. Where a county list and a statewide list overlap, prefer the one with mailing addresses, and tell me each choice.
4. Run three states before and after on your own machine: new matches by rule, matches lost, time and disk. No match may be lost.
5. Check 30 new matches against the stored records and report how many hold up. A name match alone stays a lead, never proof.

Done when: unread owner rows fall from 6.39 million to under 1 million, or you explain what holds the rest back.
Files you own: config/match_sources/owners/ and docs/owner_lists.md. Do not edit resolve.py, the debtor and court lists, or the loaders.
Keep downloads under 5 GB in total. Do not start the hosted weekly match. Pull request only. Merging, deleting or replacing stored data, and spending any money each wait for my own yes. Never store Social Security numbers or birth dates.
```

### 24. US real estate data coverage gaps

```text
Yes, start your next piece in this session: piece 24 of docs/next_five.md on branch claude/sweet-sagan-tgmsto, finding documents hidden under "other". It takes steps 1 to 4 of piece 18 in docs/fifteen_sessions.md. Read both, and its "Rules for every session", first. Build on main. PR 332 stays as it is until I decide on the rule layout.

Why: counties use their own codes. When we don't know a code, the document is stored as "other", and a search for liens or judgments misses it. In one sample, 4,077 of 205,112 documents were in "other" while their name said deed, lien, release or judgment.

1. Recount from stored files, for every county index we can sample within 5 GB: each code that lands in "other", its name, how many documents, and the county. Largest first.
2. Sort them into: clearly a deed, mortgage, judgment, lien or release; unclear; and rightly "other". Use the county's own code list where it is public. Never guess from a short code alone.
3. Write quality/hidden_types.py: it lists new unknown codes with their counts and fails when a code whose name says lien, judgment or release is in "other". Prove it with a planted case.
4. Start tests/formats/: for the ten most used kinds of reader, write by hand what one saved sample says (fields, who owes, who is owed, dates, amounts, parcel). Swapping the two sides must fail the test.
5. Propose the code changes as a list for my review, with how many documents each would move. config/doc_types.yaml is protected: do not change it, or any adapter config, until I say yes.

Done when: the list covers at least 100 counties, the check catches the planted case, and ten kinds of reader have a hand-written test.
Files you own: tests/formats/, quality/hidden_types.py, docs/hidden_types.md.
Replace every real name in a sample with TESTOWNER names. Pull request only. Merging, reloading, deleting or replacing stored data, and spending any money each wait for my own yes. Never store Social Security numbers or birth dates.
```

## Needs a decision

- **PR 338 and PR 343 disagree on California labor judgments.** 338 adds that source to the weekly match (872 debts matched). 343 holds
  it, because a paid judgment there would show as open. Recommended: take it out of 338 until the paid status is read.
- **Florida clerks in PR 338.** Merge now, with "payoffs not checked" shown on those debts, or wait for piece 20? Recommended: show
  the label if it merges first.

## Not chosen, and why

- **Tying Philadelphia's mortgages by address:** tested above, ties too few.
- **Colorado lists, company lists, second copy of the data, faster local search:** open in PRs 341, 337, 344 and 320.
- **Accuracy of title reports (29%) and lien order (12%):** still with the session on PR 336. Pieces 20 and 22 remove two of the causes.
- **State time limits:** wait for the rule layout and Trey's approval.
