# -*- coding: utf-8 -*-
"""行情数据时点不得伪造：provider 时间优先，缺失时如实为 None。"""

import unittest
from unittest.mock import MagicMock, patch

from data_provider.tushare_fetcher import TushareFetcher
from src.agent.tools.data_tools import _handle_get_realtime_quote
from src.services.stock_service import StockService


class _Quote:
    code = "000001"
    name = "平安银行"
    price = 12.19
    change_pct = 0.74
    change_amount = 0.09
    volume = 1000
    amount = 10000.0
    volume_ratio = None
    turnover_rate = None
    amplitude = None
    open_price = 12.09
    high = 12.2
    low = 11.92
    pre_close = 12.1
    pe_ratio = None
    pb_ratio = None
    total_mv = None
    circ_mv = None
    change_60d = None
    bid_prices = None
    bid_volumes = None
    ask_prices = None
    ask_volumes = None
    source = MagicMock(value="tushare")
    provider_timestamp = "2026-12-04T07:36:00+00:00"
    fetched_at = "2026-12-05T02:54:06+00:00"
    is_stale = True
    stale_seconds = 69486


class TestQuoteDataTimestamp(unittest.TestCase):
    def test_tushare_row_keeps_provider_time(self):
        row = {"date": "2026-12-04", "time": "15:36:00"}
        self.assertEqual(
            TushareFetcher._provider_timestamp_from_row(row),
            "2026-12-04T15:36:00+08:00",
        )
        self.assertEqual(
            TushareFetcher._provider_timestamp_from_row({"trade_date": "20261204", "trade_time": "2026-12-04 15:36:00"}),
            "2026-12-04T15:36:00+08:00",
        )
        self.assertIsNone(TushareFetcher._provider_timestamp_from_row({"date": "2026-12-04"}))

    def test_service_never_fakes_update_time(self):
        service = StockService()
        with patch("data_provider.base.DataFetcherManager.get_realtime_quote", return_value=_Quote()):
            result = service.get_realtime_quote("000001")
        self.assertEqual(result["update_time"], "2026-12-04T07:36:00+00:00")
        self.assertEqual(result["data_time"], result["update_time"])
        self.assertTrue(result["is_stale"])
        self.assertEqual(result["stale_seconds"], 69486)

    def test_service_unknown_time_stays_none(self):
        quote = _Quote()
        quote.provider_timestamp = None
        quote.is_stale = None
        quote.stale_seconds = None
        service = StockService()
        with patch("data_provider.base.DataFetcherManager.get_realtime_quote", return_value=quote):
            result = service.get_realtime_quote("000001")
        self.assertIsNone(result["update_time"])
        self.assertIsNone(result["data_time"])

    def test_agent_tool_exposes_time_metadata(self):
        with patch("src.agent.tools.data_tools._get_fetcher_manager") as manager_factory:
            manager_factory.return_value.get_realtime_quote.return_value = _Quote()
            result = _handle_get_realtime_quote("000001")
        self.assertEqual(result["data_time"], "2026-12-04T07:36:00+00:00")
        self.assertTrue(result["is_stale"])
        self.assertEqual(result["stale_seconds"], 69486)


if __name__ == "__main__":
    unittest.main()
