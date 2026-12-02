# robots.txt policy

One rule for every source, applied by `equity.adapters.http.PoliteClient` (every adapter's
fetches go through it) and tested in `tests/adapters/test_http.py`. It follows RFC 9309
(Robots Exclusion Protocol), section 2.3.1, on the answer to `/robots.txt`:

| Answer | Meaning | What the client does |
|---|---|---|
| 2xx | the file is the rules | obeys them (Disallow, Allow, Crawl-delay) for our user agent |
| 4xx, including 401, 403 and 404 | unavailable: no rules | fetches, at the normal spacing |
| 5xx, or no connection | unreachable | retries twice with backoff, then treats the whole host as disallowed |

So a missing robots file (404: Memphis `maps.memphistn.gov`, Charlotte `gis.charlottenc.gov`,
Bexar `maps.bexar.org`) and ArcGIS Online's 403 "Invalid URL" answer on `services*.arcgis.com`
(UGRC, Louisville, Denver and the rest) both mean allowed. A host whose robots file cannot be
reached (Virginia Beach, Greene MO, Bernalillo NM in `docs/sources/gap-states.md`) is
disallowed until a recheck reaches it.

The only exception is `SCRIPT_PERMISSIONS` in `equity.adapters.http`: an origin whose own
robots file says in words that scripted access to named paths is allowed.

robots.txt is one test among several: a login, CAPTCHA, paywall or terms of use that forbid
the use still keep a source out (each config's `terms.summary` records what was read).
Config summaries describe the robots answer in these words ("answers 403 (RFC 9309: no
rules)"); `tests/test_config.py` fails on a config that calls a 4xx answer a disallow.
