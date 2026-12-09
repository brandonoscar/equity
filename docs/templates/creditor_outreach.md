# Judgment purchase inquiry (template)

> **Status: DRAFT. Attorney review is required before first use.** Check state rules on
> judgment assignment, collection-agency licensing and solicitation for each state (see
> `config/action_gate.yaml`). Don't send this until the deal's `licensing` stage passes.
> Fill it only from facts recorded on the deal (`equity.deals show <id>`). Keep filled
> copies in `data/private/deals/` and never commit them.

---

To: {holder_name}, {holder_role: plaintiff / counsel of record}
Re: {court}, Case No. {case_number}, judgment entered {judgment_date}

We are a buyer of court judgments. According to the public docket, a judgment was entered
in your favor in the case above. We would like to know whether you would consider selling
and assigning that judgment for a lump-sum cash payment.

If you are open to it, please let us know:

1. whether any amount has been paid or the judgment satisfied in whole or in part;
2. whether the judgment has been assigned, appealed, or discharged in a bankruptcy that you
   know of;
3. who must sign an assignment (the party itself, a successor, or a trustee).

We pay for the judgment at closing, and our counsel prepares the assignment for filing with
the court. There is no cost to you. If you are not interested, no reply is needed.

{buyer_name}
{buyer_contact}

---

Notes for the sender. Don't send these notes.

- Don't state or suggest anything about the debtor's assets, and don't contact the debtor
  with this letter.
- Don't quote an amount owed beyond what the entered judgment says.
- Write down the date sent and any reply on the deal: `equity.deals set <id> outreach_sent
  <date> --source "letter"`.
