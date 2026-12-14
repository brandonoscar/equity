# Recorder index request: template (draft, not sent)

Status: **draft for counsel review.** Nothing has been sent to any office. No request goes out
until counsel has checked the statute citations for that state (see
`reports/Recorder data records laws by state.md`, whose citations were read only as search
excerpts) and the owner has approved the send list.

## What it asks for, and what it does not

- **Index fields only**, from an export the office's system already produces: instrument
  number, document type, recording date, book and page, grantor names, grantee names, and the
  parcel id or legal description field when the index carries one.
- **No document images**, no Social Security numbers or other redacted fields, nothing the
  office would have to create, review or redact by hand.
- **An itemized cost estimate before any work.** The request authorizes no charge; a fee above
  zero needs the owner's written yes (the project pays for nothing by default).
- **An honest requester statement.** Where the state asks for a purpose, say what it is: a
  business that buys and enforces court judgments, using the index to find which recorded
  documents affect a property. Never claim a non-commercial purpose. Where a state bars or
  surcharges commercial requesters, or refuses non-residents, it is not on the send list.

## Send list (proposed, owner and counsel decide)

The top-ranked states in the recorder law report, where an honest commercial requester is not
barred: Florida, New York (outside NYC, which is already loaded), Texas, Georgia, Maryland.
One request per recording office; start with the most populous county in each state.

## Template

> To: [Recording office name], [Clerk / Recorder / Register of Deeds]
> Re: Public records request under [statute, confirmed by counsel]
>
> I request an electronic copy of the [office]'s official records index for documents recorded
> from [start date] to [end date], limited to these index fields: instrument or document number,
> document type, recording date, book and page, grantor names, grantee names, and the parcel
> identification number or legal description field if the index includes one.
>
> I ask only for an export your system can already produce (for example a CSV, text or Excel
> export, or the file you supply to other bulk subscribers), in its existing format. I do not
> ask for document images, or for any field that is confidential or redacted by law.
>
> Before doing any work that carries a charge, please send me an itemized estimate. I do not
> authorize any charge until I have agreed to the estimate in writing.
>
> [Purpose statement, only where the statute asks for one: "The records will be used by a
> business that purchases and enforces civil judgments, to identify recorded documents that
> affect real property."]
>
> If any part of this request is denied, please cite the exemption that applies and release the
> rest.
>
> [Name, business name, mailing address, email]

## Before sending (checklist)

1. Counsel confirms the statute, the response deadline, the fee rule and any commercial-purpose
   or residency rule for that state.
2. The office's own bulk-data terms (if it sells a subscription) are read: a request is not a
   way around a contract the office already offers.
3. The owner approves each send and the requester identity used.
4. The response, fee estimate and any data received are logged in `config/` as a source with
   `cost_model` and terms, like every other source.
