# Access rulings for record sources

Owner decisions on how the loaders may reach county and court sites, and the questions still
open. Each adapter config repeats the ruling it relies on in its `terms:` block
(`owner_decision:`), and the source survey behind these rulings is
`reports/Nationwide recorder and judgment sweep.md`.

## Rulings

| Date | Ruling | Applies to |
|---|---|---|
| 2026-12-09 | Build under a site's "personal or informational use" terms when nothing in them forbids automated access. | `ut.utah.recorder_index` |
| 2026-12-11 | Search-form postbacks (an ordinary form POST, no account) and disclaimer click-throughs (accepting a page of terms with a button, no login) are allowed. | Every recorder and court search adapter added on or after this date |
| 2026-12-11 | New recorder sources load 10 years of history: `first_day: 2016-12-11`. | Every new recorder index (`ut.utah.recorder_index` started at 2016-12-10 under the 2026-12-10 ruling) |
| 2026-12-15 | Recorder indexes load as far back as each site's online index goes. The 10-year window is built first; the earlier days are then appended to the plan newest first (`uv run python -m equity.lake extend <source>`), so finished parts keep their numbers. The first day found for each source, and how it was found, is in `config/recorder_history.yaml`. | Every day-by-day recorder index listed in `config/recorder_history.yaml` |
| 2026-12-15 | A disclaimer that limits how the records may be used, without banning automated access, does not stop a source: Reno KS (a K.S.A. 45-220(c)(2) certification that names and addresses will not be used to sell property or services to the people listed) and Shelby AL ("a valid reason"; no "improperly selling this information, harassment") are loaded. The business's use must keep to such a clause. | `ks.reno.recorder_index`, `al.shelby.recorder_index` |

Adapters still refuse to plan while `first_day` is null, so a source without an owner date never
fetches history by default.

## Still not allowed

These stay out under every ruling above. An adapter that meets one raises (`AccessBlocked`,
`ChallengeError` or the platform's equivalent) and does not retry:

- Logins of any kind, including guest sessions, free or shared accounts and registered-user
  searches.
- CAPTCHAs of any kind (reCAPTCHA v2 or v3, hCaptcha, Turnstile), whether or not a person could
  pass them.
- Bot walls: Cloudflare, Akamai, F5 and Incapsula challenges or blocks.
- robots.txt that disallows the paths used, or that names Claude crawlers.
- Disclaimers or terms that ban automated access, scraping, data mining or mass downloading.
- OCR of scanned images (an ML model under the no-AI rule).

## Open questions for the owner

Each is a `TODO(Brandon)` in the config or a source held out of the build.

- **Copyright and use-limiting notices.** Union County NJ's index footer says "All rights
  reserved". Oregon sheriff sales (`or.ossa.sheriff_sales`) carry the same notice and are held by
  `terms_approved: null`.
- **Statutory list certifications.** Douglas County KS asks the user to certify under K.S.A.
  45-220(c)(2) that name and address lists will not be used to sell or offer anything to the
  people listed. Indiana's 2026 HEA 1360 and the Indiana Rules on Access to Court Records apply to
  `in.hamilton.judgment_dockets` and have not been reviewed.
- **Third-party republications of housing records** (Bexar TX evictions, Alaska eviction
  filings).
- **State law on commercial use of public-record lists** (Washington RCW 42.56.070(8) for the WA
  Digital Archives).
- **Writing for permission or buying bulk data** where terms ban robots but offer a paid or written
  route (Indiana statewide judgments, Erie County NY table index from early 2027).
