#!/usr/bin/env python3
"""Tushare Pro personal-use, completed-session snapshot. NEVER publish this output.

This standalone adapter is not part of the public market-refresh workflow.
No upstream requests are made at import time. Token is read from environment only.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

TZ = ZoneInfo("Asia/Shanghai")
ROOT = Path(__file__).resolve().parents[1]
DAILY_FIELDS = "ts_code,trade_date,open,high,low,close,pre_close,pct_chg,vol,amount"
BASIC_FIELDS = "ts_code,symbol,name,exchange,industry"
DAILY_BASIC_FIELDS = "ts_code,trade_date,volume_ratio,pe_ttm,pb"
MIN_VALID = 4500
LIMIT = 6000
EXCHANGES = {"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}


class ValidationError(ValueError):
    pass


def validate_date(trade_date: str, now: datetime) -> str:
    if not re.fullmatch(r"\d{8}", trade_date):
        raise ValidationError("Trade date must be YYYYMMDD")
    try:
        day = datetime.strptime(trade_date, "%Y%m%d").date()
    except ValueError:
        raise ValidationError("Invalid trade date") from None
    if now.tzinfo is None:
        raise ValidationError("Timezone-aware clock required")
    local = now.astimezone(TZ)
    age = (local.date() - day).days
    if age < 0 or (age == 0 and local.hour < 17):
        raise ValidationError("Future or not-yet-completed/published session")
    if age > 5:
        raise ValidationError("Requested close is stale (>5 natural days)")
    return day.isoformat()


def number(value):
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError, OverflowError):
        return None


def text_or_none(value):
    if value is None or pd.isna(value):
        return None
    return str(value).strip() or None


def normalize_daily(frame, trade_date, now, min_valid=MIN_VALID):
    day = validate_date(trade_date, now)
    if not isinstance(frame, pd.DataFrame) or not set(DAILY_FIELDS.split(",")).issubset(frame.columns):
        raise ValidationError("Daily quote schema missing required fields")
    if frame.empty:
        raise ValidationError("No daily data on the requested date")
    if len(frame) >= LIMIT:
        raise ValidationError("Daily response may be truncated at the documented row limit")
    if not frame["trade_date"].astype(str).eq(trade_date).all():
        raise ValidationError("Mixed, future, or incorrect returned trading date")
    if frame["ts_code"].duplicated().any():
        raise ValidationError("Duplicate security identifiers")
    stocks = []
    exchange_counts = {name: 0 for name in EXCHANGES.values()}
    for row in frame.to_dict("records"):
        match = re.fullmatch(r"(\d{6})\.(SH|SZ|BJ)", str(row["ts_code"]))
        if not match:
            continue
        code, suffix = match.groups()
        exchange = EXCHANGES[suffix]
        prices = [number(row[k]) for k in ("open", "high", "low", "close")]
        vol, amount = number(row["vol"]), number(row["amount"])
        if (any(p is None or p <= 0 for p in prices) or vol is None or vol < 0
                or amount is None or amount < 0):
            continue
        op, high, low, close = prices
        if high < max(op, close, low) or low > min(op, close, high):
            continue
        if not math.isfinite(amount * 1000):
            continue
        exchange_counts[exchange] += 1
        stocks.append({
            "ts_code": row["ts_code"], "code": code, "exchange": exchange,
            "trade_date": day, "name": None, "industry": None,
            "price": close, "open": op, "high": high, "low": low,
            "pre_close": number(row["pre_close"]), "change_pct": number(row["pct_chg"]),
            "volume": vol,  # already lots (手), matching legacy market schema
            "amount": amount * 1000,  # Tushare thousands of CNY -> CNY
            "volume_ratio": None, "pe": None, "pb": None,
        })
    if len(stocks) < min_valid:
        raise ValidationError(f"Only {len(stocks)} valid daily securities; expected >= {min_valid}")
    if not exchange_counts["SSE"] or not exchange_counts["SZSE"]:
        raise ValidationError("Missing one of the two principal mainland exchanges")
    return stocks, exchange_counts


def optional_records(frame, fields, trade_date=None):
    if not isinstance(frame, pd.DataFrame) or not set(fields.split(",")).issubset(frame.columns):
        raise ValidationError("Optional endpoint schema incomplete")
    if frame.empty or len(frame) >= LIMIT or frame["ts_code"].duplicated().any():
        raise ValidationError("Optional endpoint empty, truncated, or duplicate identifiers")
    if trade_date is not None and not frame["trade_date"].astype(str).eq(trade_date).all():
        raise ValidationError("Optional data date differs from requested session")
    return {row["ts_code"]: row for row in frame.to_dict("records")}


def fetch_close_snapshot(pro, trade_date, now=None, *, min_valid=MIN_VALID,
                         include_stock_basic=False, include_daily_basic=False):
    """Fetch exactly one completed close. Optional endpoints are opt-in by scope."""
    now = now if now is not None else datetime.now(TZ)
    date_label = validate_date(trade_date, now)
    try:
        frame = pro.daily(trade_date=trade_date, fields=DAILY_FIELDS)
    except Exception:
        # Provider error strings may expose credentials. Do not echo them.
        raise ValidationError("Tushare daily request failed (check token, scope and connection)") from None
    stocks, exchange_counts = normalize_daily(frame, trade_date, now, min_valid)
    warnings = []
    if not exchange_counts["BSE"]:
        warnings.append("BSE coverage absent; do not describe as complete A-share universe")
    coverage = {"market_count": len(stocks), "raw_rows": len(frame),
                "invalid_rows": len(frame) - len(stocks), "by_exchange": exchange_counts,
                "name_count": 0, "valuation_count": 0, "scope": "valid returned close records; not a completeness guarantee"}
    if include_stock_basic:
        try:
            basic = optional_records(pro.stock_basic(exchange="", list_status="L", fields=BASIC_FIELDS), BASIC_FIELDS)
            for stock in stocks:
                row = basic.get(stock["ts_code"], {})
                stock["name"] = text_or_none(row.get("name"))
                stock["industry"] = text_or_none(row.get("industry"))
            coverage["name_count"] = sum(s["name"] is not None for s in stocks)
        except Exception:
            for stock in stocks:
                stock["name"] = stock["industry"] = None
            warnings.append("stock_basic unavailable or invalid; metadata remains null")
    else:
        warnings.append("stock_basic not requested; names and industries remain null")
    if include_daily_basic:
        try:
            basic = optional_records(pro.daily_basic(trade_date=trade_date, fields=DAILY_BASIC_FIELDS),
                                     DAILY_BASIC_FIELDS, trade_date)
            for stock in stocks:
                row = basic.get(stock["ts_code"], {})
                ratio = number(row.get("volume_ratio"))
                stock["volume_ratio"] = ratio if ratio is not None and ratio >= 0 else None
                stock["pe"] = number(row.get("pe_ttm"))
                stock["pb"] = number(row.get("pb"))
            coverage["valuation_count"] = sum(s["pe"] is not None or s["pb"] is not None for s in stocks)
        except Exception:
            for stock in stocks:
                stock["volume_ratio"] = stock["pe"] = stock["pb"] = None
            warnings.append("daily_basic unavailable or invalid; optional factors remain null")
    else:
        warnings.append("daily_basic not requested; valuation and volume ratio remain null")
    return {
        "schema": "private-tushare-close-v1", "status": "ok", "private_personal_use": True,
        "generated_at": now.astimezone(TZ).isoformat(), "trade_date": date_label,
        "quote_provider": "Tushare Pro / daily", "quote_kind": "unadjusted completed daily close; NOT live quotes",
        "units": {"price": "CNY/share", "volume": "lots (100 shares)", "amount": "CNY", "change_pct": "percent", "pe": "TTM (not dynamic)"},
        "metadata_basis": "current listed stock metadata when permitted, not historical-as-of metadata",
        "coverage": coverage, "stocks": stocks, "warnings": warnings,
        "history_kind": "no historical strategy series in this standalone snapshot",
    }


def write_private(payload, out: Path):
    out = out.expanduser().resolve()
    if ROOT == out or ROOT in out.parents:
        raise ValidationError("Output must be outside the repository; data is personal only")
    if not out.parent.is_dir():
        raise ValidationError("Private output directory must already exist")
    fd, temp = tempfile.mkstemp(prefix=".tushare_close_", suffix=".json", dir=out.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        # mkstemp creates a private file on POSIX, and replacement preserves its mode.
        os.replace(temp, out)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def main(argv=None, *, client_factory=None, now=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trade-date", required=True, help="YYYYMMDD, latest completed trading date")
    p.add_argument("--out", type=Path, required=True, help="Private JSON path outside repository")
    p.add_argument("--stock-basic", action="store_true", help="Optional, requires token permission")
    p.add_argument("--daily-basic", action="store_true", help="Optional, requires token permission")
    a = p.parse_args(argv)
    now = now if now is not None else datetime.now(TZ)
    token = os.getenv("TUSHARE_TOKEN")
    if not token or not token.strip():
        p.error("TUSHARE_TOKEN environment variable required; do not enter token in arguments or source")
    try:
        validate_date(a.trade_date, now)
        # Validate local output location BEFORE consuming API quota.
        out = a.out.expanduser().resolve()
        if ROOT == out or ROOT in out.parents or not out.parent.is_dir():
            raise ValidationError("Choose an existing private directory outside the repository")
        if client_factory is None:
            import tushare as ts
            client_factory = ts.pro_api
        client = client_factory(token.strip())
        result = fetch_close_snapshot(client, a.trade_date, now,
                                      include_stock_basic=a.stock_basic, include_daily_basic=a.daily_basic)
        write_private(result, out)
        # Aggregate result only, never raw market data or token.
        print(json.dumps({"trade_date": result["trade_date"], "coverage": result["coverage"],
                          "warnings": result["warnings"]}, ensure_ascii=False))
    except ValidationError as exc:
        p.exit(1, f"Error: {exc}\n")
    except Exception:
        p.exit(1, "Private snapshot failed; check dependency, connection, token scope and output permissions.\n")


if __name__ == "__main__":
    main()
