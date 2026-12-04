# -*- coding: utf-8 -*-
"""P1 indicator registry and multi-factor T observation tests."""

from __future__ import annotations

import unittest

import pandas as pd

from src.services.alert_indicators import (
    compute_required_bars,
    evaluate_indicator_alert,
    normalize_indicator_parameters,
)
from src.services.indicator_registry import REGISTRY


class IndicatorRegistryTestCase(unittest.TestCase):
    def _df(self) -> pd.DataFrame:
        idx = pd.RangeIndex(40)
        close = pd.Series([10 + i * 0.1 for i in range(40)], index=idx)
        return pd.DataFrame({
            "date": pd.date_range("2026-01-01", periods=40, freq="D"),
            "open": close - 0.1,
            "high": close + 0.3,
            "low": close - 0.3,
            "close": close,
            "volume": [1000 + i * 10 for i in range(40)],
        })

    def test_registry_exposes_unique_contracts(self) -> None:
        specs = REGISTRY.list_specs()
        names = [item["name"] for item in specs]
        self.assertEqual(len(names), len(set(names)))
        for expected in ("ma", "rsi", "macd", "kdj", "cci", "volume_ratio", "atr", "orderbook_imbalance"):
            self.assertIn(expected, names)

    def test_registry_computes_deterministic_values(self) -> None:
        df = self._df()
        first = REGISTRY.compute("ma", df, {"window": 5}).value
        second = REGISTRY.compute("ma", df, {"window": 5}).value
        self.assertEqual(first, second)
        self.assertIsNotNone(first)
        self.assertIsNotNone(REGISTRY.compute("rsi", df, {"period": 12}).value)
        self.assertIsNotNone(REGISTRY.compute("macd", df).value)
        self.assertIsNotNone(REGISTRY.compute("volume_ratio", df).value)
        self.assertIsNotNone(REGISTRY.compute("atr", df).value)

    def test_multi_factor_t_accepts_dict_and_object_orderbook(self) -> None:
        params = normalize_indicator_parameters("multi_factor_t", {"score_threshold": 55})
        self.assertEqual(compute_required_bars("multi_factor_t", params), 20)

        class Quote:
            bid_volumes = [100, 200]
            ask_volumes = [50, 60]

        dict_result = evaluate_indicator_alert(
            "multi_factor_t", "TEST", params, self._df(),
            quote={"bid_volumes": [100, 200], "ask_volumes": [50, 60]},
        )
        object_result = evaluate_indicator_alert(
            "multi_factor_t", "TEST", params, self._df(), quote=Quote(),
        )
        self.assertEqual(dict_result.status, object_result.status)
        self.assertEqual(dict_result.observed_value, object_result.observed_value)
        self.assertIn("盘口+10", dict_result.message)


if __name__ == "__main__":
    unittest.main()
