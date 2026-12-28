# AShare Radar V0.7 private close interface

A separate adaptation of the existing V0.7 interface with no public market
feed, external fonts, remote strategy/history feed, or external AI submission.
This does not alter `site/`, Netlify's existing public project, or the public
GitHub data workflow. The branch contains source and synthetic tests only.

## Build (no token, no market data)

```bash
python scripts/build_private_site.py --out "$HOME/ashare-private-empty"
```

Choose a fresh directory outside this repository. It contains a static site
and a same-origin `data/close.json` placeholder, visible as "私有行情未接入".
Do not deploy to the existing public site. Use a **separate** owner-only private
project, enable owner authentication before provisioning licensed data, and
verify with a signed-out browser that both the site **and direct /data/close.json
URL** are refused, including provider deploy-preview URLs. `_headers` prevents
caching, search indexing and external connections, but is not authentication.

## Data (after private target and token are secure)

Run the private adapter documented in [Tushare private close](tushare-private-close.md).
Then assemble a fresh owner-only deployment directory:

```bash
python scripts/build_private_site.py --out "$HOME/ashare-private-ready" \
 --data "$HOME/private-stock-data/close.json" --verified-private-target
```

The flag is an operator acknowledgement, not an access-control check. Never
use it until owner-only authentication is verified and the destination complies
with the Tushare personal data terms. Never add the generated output to version
control, public CI artifacts, or public hosting. Manual deployment must include
the whole generated directory; only use the authorized private destination.

The browser reads `/data/close.json` only, with same-origin credentials and
redirect rejection. It does not receive or know the token. This release
supports close-date overview, search/filter, price and change, detail, local
watchlist, and manual simulated bookkeeping. It does not claim an intraday
quote, full-market completeness, live executable prices, or a valid historical
strategy result. History, signal tracking, indicator fields and valuation are
unavailable unless separately sourced and verified; browsing never falls back
to public GitHub. External AI transmission is disabled for licensed data.
The existing local storage data uses a separate key because the new origin is
private. Existing public-site watchlist and paper account are not transferred.

## Test-only fixture

```bash
python scripts/build_private_site.py --out "$HOME/ashare-private-fixture" --fixture
python -m http.server 8090 --bind 127.0.0.1 --directory "$HOME/ashare-private-fixture"
```

The fixture has fictional rows, visible synthetic-data warning and simulated
trade prevention. Never deploy it to production. The default build never
includes fixture or licensed quotes. Actual token authorization and provider
coverage remain unverified; current public site and workflows are unchanged.
