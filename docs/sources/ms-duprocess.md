# Mississippi chancery clerks on DuProcess: access by county

Checked 2026-12-24 (UTC), 28 counties, by plain HTTP: robots.txt, the search page, and the
page's own `Account/isLoginRequired` answer. No search was sent to a county that failed a check.
The rules are in `access-rulings.md`; the adapter is `src/equity/adapters/duprocess.py`.

**Result:** 4 open, 24 out. The 4 open counties already have a config and a load, so nothing new
was built.

## Open

robots.txt is 404 (no restrictions), `isLoginRequired` answers false, no CAPTCHA, and the
"Disclaimer and User Agreement" covers accuracy, liability and informational use, with no clause on
automated access. The live text for Copiah, Lowndes and Madison is identical to the text quoted in
their configs; Marion's was read from the site's own disclaimer lookup.

| County | Config | In the lake, 2026-12-24 21:28 UTC |
|---|---|---|
| Copiah | main | 3,650 of 3,650 days, 38,451 instruments |
| Lowndes | main | 3,650 of 3,650 days, 96,797 instruments |
| Madison | branch `claude/lane-recheck-1797997239`, not merged | 401 of 3,652 days; last written 21:09 UTC by another session |
| Marion | same branch | 1,823 of 3,652 days; last written 21:14 UTC by another session |

Copiah and Lowndes checks: every instrument uid is unique, no party link lacks its instrument, and
six sampled days per county (2017 to 2026) match the live site with none missing and none extra.
Lowndes has one `search_capped` flag (2017-08-28, limit 1,000), but the site returned all 2,055 of
that day's 2,055 instruments. Type names not in the config load as OTHER with an
`unknown_doc_code` issue: 1,027 in Copiah, 442 in Lowndes.

## Out

| County | Why |
|---|---|
| Forrest, George, Greene, Itawamba, Jones, Lamar, Lauderdale, Lee, Noxubee, Oktibbeha, Panola, Pearl River, Perry, Pike, Pontotoc, Sunflower, Tate, Tishomingo, Union (19) | **Login.** `isLoginRequired` answers true for each. George's page also says a registered subscription account has been required since May 2020. robots.txt is 404 on all 19. Their disclaimers were not reviewed: the login already bars them. |
| Jackson | **robots.txt** disallows everything for ClaudeBot, anthropic-ai and Claude-Web. Nothing else was requested. |
| Harrison | **Bot wall.** The search page answers 403 with a Cloudflare "Just a moment..." challenge. |
| Rankin | **robots.txt answers 500**, read as disallow (RFC 9309). Recheck. |
| Clarke | **TLS certificate cannot be verified**, so robots.txt could not be read. Recheck. |
| Wayne | **Connection reset** before robots.txt could be read. Recheck. |

Earlier notes in `vendor-platforms.md` list Forrest and Tate as 403 and Pearl River as 404; all
three now answer, and require a login.

## Personal details published by mistake

None noticed. Only landing pages were opened for the counties that are out. A pattern count over
the stored Copiah and Lowndes instruments found no Social Security number shapes and no SSN or
date-of-birth labels. Document images were not opened.
