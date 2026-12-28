# Tushare Pro private session-close adapter (review only)

This adapter is deliberately **not** an input to the public dashboard, public
GitHub data branch, CI artifact uploads, Pages or Netlify public builds. Only
personal viewing in an approved private environment is intended. The interface
permission does not itself grant redistribution rights. Review the provider's
[personal data terms](https://tushare.pro/document/1?doc_id=405) before using it.

## Interface access

- [daily](https://tushare.pro/document/2?doc_id=27): choose one completed trading
  date, unadjusted daily data. The [120-point plan](https://tushare.pro/document/1?doc_id=290)
  allows unadjusted daily only; no access to other endpoints is assumed.
- [stock_basic](https://tushare.pro/document/2?doc_id=25): explicitly opt in only
  with permitted scope; current name and industry metadata, not a historical
  point-in-time security master.
- [daily_basic](https://tushare.pro/document/2?doc_id=32): opt in only with
  permitted scope; valuation and volume ratio, using the same trade date.
- No live/intraday quotes, adjusted histories, portfolio trading, derived
  strategy signals, or public data distribution in this isolated adapter.

## Private, manual execution

Use a Python virtual environment in a private computer/server and install
Tushare plus pandas separately from the existing production requirements.
Do not store a token in source, shell command arguments, chat, a public GitHub
secret used by a public publishing workflow, or logs. The CLI only accepts an
environment variable. For example, in an interactive Bash session:

```bash
python -m pip install tushare 'pandas>=2.1,<3'
read -rs -p "Tushare Pro token: " TUSHARE_TOKEN; echo
export TUSHARE_TOKEN
mkdir -p "$HOME/private-stock-data"
chmod 700 "$HOME/private-stock-data"
# Substitute the latest CONFIRMED completed trading session date.
python scripts/tushare_private_close.py --trade-date 20261225 --out "$HOME/private-stock-data/close.json"
unset TUSHARE_TOKEN
```

Add `--stock-basic` or `--daily-basic` **only** if your token has those
permissions. The CLI logs summary counts rather than the raw payload or token.
Do not synchronize the output directory to a publicly accessible server,
repository, cache, or artifact store. The file is created atomically outside
the repository.

Trade dates require YYYYMMDD; same-day data is refused before 17:00 CST.
Weekends/holidays require selecting the actual latest exchange session;
the adapter will not guess the calendar or silently use another date. It rejects
a response with another trade date, a date over five natural days old, an empty
response, duplicate TS codes, fewer than 4,500 valid rows, an entire missing
SH/SZ exchange, or the documented 6,000-row cap. An absent BSE count is warned
about, and per-exchange counts are always reported. These are minimum integrity
checks, not a claim of whole-market completeness. Verify actual coverage after
secure token setup.

Volume uses lots (手; 100 shares) and turnover converts thousands of CNY to CNY.
The daily series excludes post-close auction volume/turnover as documented.
Optional fields remain null without entitlement, valid matching data or name
metadata. Numeric PE is explicitly TTM, not the legacy dynamic PE definition.
Full `ts_code` and `exchange` remain present even though a six-digit `code` is
provided. `trade_date` is the actual data session, distinct from generation
time. Output schema is `private-tushare-close-v1` and not the current public
dashboard payload.

## Offline testing

```bash
python -m unittest tests.test_tushare_private_close -v
```

The tests inject a mock client and synthetic fixtures; no token, live API,
or external data submission occurs. Live coverage and token scope must be
verified only after the user securely configures the token and chooses a
private deployment path. Current public production workflow remains untouched.
