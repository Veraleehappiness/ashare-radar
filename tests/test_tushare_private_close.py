"""Offline private Tushare adapter contract tests. Mock fixtures only."""
import json
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd

from scripts import tushare_private_close as m

DAY = "20261225"
NOW = datetime(2026, 12, 28, 14, 0, tzinfo=m.TZ)


def sample():
    return pd.DataFrame([
        {"ts_code": code, "trade_date": DAY, "open": 10, "high": 12,
         "low": 9, "close": 11, "pre_close": 10, "pct_chg": 10,
         "vol": 123.45, "amount": 456.7}
        for code in ["600000.SH", "000001.SZ", "920001.BJ"]
    ])


class PrivateCloseTests(unittest.TestCase):
    def test_free_plan_schema_and_units(self):
        pro = Mock()
        pro.daily.return_value = sample()
        result = m.fetch_close_snapshot(pro, DAY, NOW, min_valid=3)
        pro.daily.assert_called_once_with(trade_date=DAY, fields=m.DAILY_FIELDS)
        pro.stock_basic.assert_not_called()
        pro.daily_basic.assert_not_called()
        row = result["stocks"][1]
        self.assertEqual((row["code"], row["exchange"], row["ts_code"]), ("000001", "SZSE", "000001.SZ"))
        self.assertAlmostEqual(row["amount"], 456700)
        self.assertEqual(row["volume"], 123.45)
        self.assertIsNone(row["name"])
        self.assertIsNone(row["pe"])
        self.assertEqual(result["trade_date"], "2026-12-25")
        self.assertIn("NOT live", result["quote_kind"])
        self.assertTrue(result["private_personal_use"])
        self.assertEqual(result["coverage"]["by_exchange"], {"SSE": 1, "SZSE": 1, "BSE": 1})

    def test_optional_scope_permission_failure(self):
        pro = Mock()
        pro.daily.return_value = sample()
        pro.stock_basic.side_effect = RuntimeError("secret hidden")
        pro.daily_basic.side_effect = RuntimeError("secret hidden")
        result = m.fetch_close_snapshot(pro, DAY, NOW, min_valid=3,
                                        include_stock_basic=True, include_daily_basic=True)
        self.assertIsNone(result["stocks"][0]["name"])
        self.assertIsNone(result["stocks"][0]["pe"])
        self.assertNotIn("secret", str(result))

    def test_optional_fields_by_full_identifier_and_exact_session(self):
        pro = Mock()
        pro.daily.return_value = sample()
        pro.stock_basic.return_value = pd.DataFrame([dict(ts_code="600000.SH", symbol="600000",
                                                          name="fictional", exchange="SSE", industry="test")])
        pro.daily_basic.return_value = pd.DataFrame([dict(ts_code="600000.SH", trade_date=DAY,
                                                          volume_ratio=1.1, pe_ttm=12, pb=1.2)])
        result = m.fetch_close_snapshot(pro, DAY, NOW, min_valid=3,
                                        include_stock_basic=True, include_daily_basic=True)
        self.assertEqual(result["stocks"][0]["name"], "fictional")
        self.assertEqual(result["stocks"][0]["pe"], 12)
        self.assertIsNone(result["stocks"][1]["name"])
        self.assertEqual(result["coverage"]["name_count"], 1)

    def test_stale_optional_valuation_not_used(self):
        pro = Mock()
        pro.daily.return_value = sample()
        pro.daily_basic.return_value = pd.DataFrame([dict(ts_code="600000.SH", trade_date="20261224",
                                                          volume_ratio=1.1, pe_ttm=12, pb=1.2)])
        result = m.fetch_close_snapshot(pro, DAY, NOW, min_valid=3, include_daily_basic=True)
        self.assertIsNone(result["stocks"][0]["pe"])

    def test_partial_future_stale_dates_no_network(self):
        pro = Mock()
        for bad in ["20261228","20261229","20261220","20260230"]:
            with self.assertRaises(m.ValidationError):
                m.fetch_close_snapshot(pro,bad,NOW,min_valid=1)
        pro.daily.assert_not_called()

    def test_returned_date_must_match(self):
        bad=sample()
        bad.loc[0,"trade_date"]="20261224"
        with self.assertRaises(m.ValidationError):
            m.normalize_daily(bad,DAY,NOW,min_valid=2)

    def test_duplicates_rejected(self):
        bad=pd.concat([sample(),sample()])
        with self.assertRaises(m.ValidationError):
            m.normalize_daily(bad,DAY,NOW,min_valid=2)

    def test_invalid_prices_and_minimum_coverage(self):
        bad=sample()
        bad.loc[0,"amount"]=-1
        bad.loc[1,"high"]=8
        with self.assertRaises(m.ValidationError):
            m.normalize_daily(bad,DAY,NOW,min_valid=3)

    def test_capped_response_rejected(self):
        with self.assertRaisesRegex(m.ValidationError,"truncated"):
            m.normalize_daily(pd.concat([sample()]*2000,ignore_index=True),DAY,NOW,min_valid=3)

    def test_missing_bse_is_visible(self):
        pro=Mock()
        pro.daily.return_value=sample().iloc[:2]
        result=m.fetch_close_snapshot(pro,DAY,NOW,min_valid=2)
        self.assertTrue(any("BSE coverage absent" in w for w in result["warnings"]))

    def test_cli_injected_private_output_and_token_only_in_env(self):
        pro=Mock()
        pro.daily.return_value=sample()
        factory=Mock(return_value=pro)
        # Reuse the genuine CLI with a test-only coverage override at the adapter boundary.
        original=m.fetch_close_snapshot
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,{"TUSHARE_TOKEN":"test-fixture-only"}), patch.object(
             m,"fetch_close_snapshot",side_effect=lambda *args,**kwargs: original(*args,min_valid=3,**kwargs)):
            out=Path(tmp)/"snapshot.json"
            m.main(["--trade-date",DAY,"--out",str(out)],client_factory=factory,now=NOW)
            saved=json.loads(out.read_text())
            self.assertNotIn("test-fixture-only",str(saved))
            self.assertTrue(saved["private_personal_use"])
            factory.assert_called_once_with("test-fixture-only")

    def test_writer_refuses_repository_output(self):
        with self.assertRaises(m.ValidationError):
            m.write_private({},m.ROOT/"tushare.json")


if __name__ == "__main__":
    unittest.main()
