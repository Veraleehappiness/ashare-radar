#!/usr/bin/env python3
"""Assemble the private static deployment package outside the repository.

No network requests. No raw data in default package. Real data optional ONLY
after a private, owner-authenticated destination has been verified.
"""
import argparse
import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "private-site"
FILES = ("index.html", "style.css", "app.js", "_headers")


def build(out, source=None, fixture=False, private_verified=False):
    out = out.expanduser().resolve()
    if ROOT == out or ROOT in out.parents:
        raise ValueError("Output must be outside the repository")
    if out.exists():
        raise ValueError("Output already exists; choose a fresh directory")
    if fixture and source:
        raise ValueError("Cannot combine fixture with live data")
    payload = None
    if source:
        if not private_verified:
            raise ValueError("Real data needs a verified owner-authenticated private target")
        source = source.expanduser().resolve()
        if ROOT == source or ROOT in source.parents:
            raise ValueError("Keep licensed data outside the repository")
        with source.open(encoding="utf-8") as f:
            payload = json.load(f)
        if (payload.get("schema") != "private-tushare-close-v1"
                or payload.get("private_personal_use") is not True
                or payload.get("fixture") or payload.get("status") != "ok"
                or not isinstance(payload.get("stocks"), list)
                or len(payload["stocks"]) < 4500):
            raise ValueError("Not a validated real private-close snapshot")
    if fixture:
        now = datetime.now(ZoneInfo("Asia/Shanghai"))
        day = (now.date() - timedelta(days=1)).isoformat()
        stocks = []
        for code, exchange, suffix, pct in (("999001", "SSE", "SH", 1.0), ("999002", "SZSE", "SZ", -1.0)):
            stocks.append({"code": code, "ts_code": code+"."+suffix, "exchange": exchange,
                           "trade_date": day, "name": "合成测试样本", "price": 10, "amount": 10000,
                           "volume": 10, "change_pct": pct, "pe": None, "pb": None})
        payload = {"fixture": True, "schema": "private-tushare-close-v1", "private_personal_use": True,
                   "status": "ok", "trade_date": day, "generated_at": now.isoformat(),
                   "quote_provider": "SYNTHETIC TEST ONLY", "quote_kind": "合成测试，非真实市场",
                   "stocks": stocks, "coverage": {"market_count": 2, "raw_rows": 2,
                   "invalid_rows": 0,"by_exchange": {"SSE":1,"SZSE":1,"BSE":0},
                   "name_count":2,"valuation_count":0},"warnings":["合成测试夹具，不可用于投资或交易"] }
    out.mkdir(mode=0o700, parents=True)
    for filename in FILES:
        shutil.copyfile(ASSETS / filename, out / filename)
    (out / "data").mkdir(mode=0o700)
    if payload is None:
        # Deliberate fail-closed placeholder, NOT a real quote.
        payload = {"schema":"private-tushare-close-v1", "status":"pending",
                   "private_personal_use":True,"stocks":[]}
    target = out / "data" / "close.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    target.chmod(0o600)
    print("Built", "SYNTHETIC PREVIEW; NEVER DEPLOY" if fixture else "private site files", out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data", type=Path)
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--verified-private-target", action="store_true")
    args = parser.parse_args()
    build(args.out,args.data,args.fixture,args.verified_private_target)


if __name__=="__main__":
    main()
