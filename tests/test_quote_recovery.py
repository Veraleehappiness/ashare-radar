"""Offline AKShare compatibility tests; synthetic frames are test fixtures only."""
import sys
import types
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pandas as pd

from scripts import build_data, quote_recovery as qr


def quotes():
    return pd.DataFrame({
        "代码": [str(i).zfill(6) for i in range(1, 1201)],
        "名称": ["test"] * 1200, "最新价": [10.0] * 1200,
        "成交额": [10000.0] * 1200, "成交量": [1000] * 1200,
    })


def bars(now, last_days_ago=0):
    dates = [now.date() - timedelta(days=i + last_days_ago) for i in reversed(range(150))]
    return pd.DataFrame({"日期": dates, "开盘": 10, "收盘": 10,
                         "最高": 11, "最低": 9, "成交量": 100})


class QuoteRecoveryTests(unittest.TestCase):
    def test_primary_works_without_sina(self):
        module = types.SimpleNamespace(stock_zh_a_spot_em=Mock(return_value=quotes()))
        with patch.dict(sys.modules, {"akshare": module}):
            result, provider = qr.fetch_quotes(sleep=lambda _: None)
        self.assertEqual(provider, "AKShare / 东方财富")
        self.assertEqual(len(result), 1200)

    def test_missing_primary_falls_back_to_renamed_sina(self):
        module = types.SimpleNamespace(stock_zh_a_spot_sina=Mock(return_value=quotes()))
        with patch.dict(sys.modules, {"akshare": module}):
            result, provider = qr.fetch_quotes(sleep=lambda _: None)
        self.assertEqual(provider, "AKShare / 新浪")
        self.assertEqual(result["成交量"].iloc[0], 10)

    def test_primary_error_falls_back_to_legacy_sina(self):
        module = types.SimpleNamespace(stock_zh_a_spot_em=Mock(side_effect=RuntimeError("blocked")),
                                       stock_zh_a_spot=Mock(return_value=quotes()))
        with patch.dict(sys.modules, {"akshare": module}):
            _, provider = qr.fetch_quotes(sleep=lambda _: None)
        self.assertEqual(provider, "AKShare / 新浪")
        self.assertEqual(module.stock_zh_a_spot_em.call_count, 3)

    def test_duplicate_quotes_trigger_fallback(self):
        bad = quotes()
        bad["代码"] = "000001"
        module = types.SimpleNamespace(stock_zh_a_spot_em=Mock(return_value=bad),
                                       stock_zh_a_spot_sina=Mock(return_value=quotes()))
        with patch.dict(sys.modules, {"akshare": module}):
            _, provider = qr.fetch_quotes(sleep=lambda _: None)
        self.assertEqual(provider, "AKShare / 新浪")

    def test_rate_limit_skips_repeated_primary_requests(self):
        rate_limit = type("Push2RateLimitError", (RuntimeError,), {})
        east = Mock(side_effect=rate_limit("blocked"))
        module = types.SimpleNamespace(stock_zh_a_spot_em=east,
                                       stock_zh_a_spot_sina=Mock(return_value=quotes()))
        with patch.dict(sys.modules, {"akshare": module}):
            _, provider = qr.fetch_quotes(sleep=lambda _: None)
        self.assertEqual(provider, "AKShare / 新浪")
        east.assert_called_once()

    def test_timeout_does_not_overlap_retry_and_sina_gets_longer_window(self):
        module = types.SimpleNamespace(stock_zh_a_spot_em=Mock(),
                                       stock_zh_a_spot_sina=Mock())
        with patch.dict(sys.modules, {"akshare": module}), patch.object(
            qr, "bounded_call", side_effect=[TimeoutError("timeout"), quotes()]
        ) as call:
            _, provider = qr.fetch_quotes(sleep=lambda _: None)
        self.assertEqual(provider, "AKShare / 新浪")
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args_list[0].kwargs["timeout_seconds"], 90)
        self.assertEqual(call.call_args_list[1].kwargs["timeout_seconds"], 180)

    def test_all_providers_unavailable(self):
        with patch.dict(sys.modules, {"akshare": types.SimpleNamespace()}):
            with self.assertRaisesRegex(RuntimeError, "拒绝以旧行情"):
                qr.fetch_quotes(sleep=lambda _: None)

    def test_renamed_daily_api_excludes_incomplete_bar(self):
        now = datetime(2026, 12, 28, 14, 0)
        fn = Mock(return_value=bars(now))
        module = types.SimpleNamespace(stock_zh_a_hist_em=fn)
        with patch.dict(sys.modules, {"akshare": module}):
            result = build_data.completed_bars("000001", now)
        self.assertEqual(result.date.iloc[-1].date(), now.date() - timedelta(days=1))
        fn.assert_called_once_with(symbol="000001", period="daily",
                                   start_date="20230101", end_date="20261228", adjust="")

    def test_legacy_daily_api_rejects_stale_bars(self):
        now = datetime(2026, 12, 28, 16, 0)
        module = types.SimpleNamespace(stock_zh_a_hist=Mock(return_value=bars(now, 6)))
        with patch.dict(sys.modules, {"akshare": module}):
            with self.assertRaisesRegex(RuntimeError, "5个自然日"):
                build_data.completed_bars("000001", now)


if __name__ == "__main__":
    unittest.main()
