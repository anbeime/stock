# -*- coding: utf-8 -*-
"""Deterministic technical indicator registry (P1).

所有 compute_* 函数只依赖输入的 OHLCV/盘口数据，不调用 LLM、不读写数据库。
注册表用途：
1. 统一指标公式口径（告警、六维评分、做T 因子共用）；
2. 暴露可枚举的指标契约（名称、所需列、最少 K 线数、版本）；
3. 明确无数据时的降级行为：返回 None + evidence，不编造数值。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

import pandas as pd


@dataclass(frozen=True)
class IndicatorSpec:
    name: str
    display_name: str
    category: str
    required_columns: tuple[str, ...]
    min_bars: Callable[[Dict[str, Any]], int]
    description: str
    version: str = "1.0.0"


@dataclass
class IndicatorResult:
    name: str
    value: Any = None
    series: Optional[pd.Series] = None
    frame: Optional[pd.DataFrame] = None
    details: Dict[str, Any] = field(default_factory=dict)
    evidence: List[Dict[str, Any]] = field(default_factory=list)


def _num(value: Any) -> Optional[float]:
    try:
        if value is None or isinstance(value, bool):
            return None
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _column(df: Any, candidates: tuple[str, ...]) -> Optional[pd.Series]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return None
    normalized = {str(col).strip().lower(): col for col in df.columns}
    for candidate in candidates:
        col = normalized.get(candidate.lower())
        if col is not None:
            return pd.to_numeric(df[col], errors="coerce")
    return None


def _close(df: Any) -> Optional[pd.Series]:
    return _column(df, ("close", "close_price", "收盘", "收盘价"))


def _high(df: Any) -> Optional[pd.Series]:
    return _column(df, ("high", "high_price", "最高", "最高价"))


def _low(df: Any) -> Optional[pd.Series]:
    return _column(df, ("low", "low_price", "最低", "最低价"))


def _volume(df: Any) -> Optional[pd.Series]:
    return _column(df, ("volume", "vol", "成交量"))


def _param_int(params: Dict[str, Any], key: str, default: int) -> int:
    value = _num(params.get(key))
    if value is None or value != int(value):
        return default
    return int(value)


def _evidence(source: str, field_name: str, value: Any, note: str) -> Dict[str, Any]:
    return {"source": source, "field": field_name, "value": value, "note": note}


def rsi_series(close: pd.Series, period: int) -> pd.Series:
    """Wilder RSI；与 AlertService 既有口径保持一致。"""
    delta = close.diff()
    gain = delta.where(delta > 0, 0)
    loss = -delta.where(delta < 0, 0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss
    return (100 - (100 / (1 + rs))).fillna(50)


def macd_frame(close: pd.Series, fast_period: int, slow_period: int, signal_period: int) -> pd.DataFrame:
    ema_fast = close.ewm(span=fast_period, adjust=False).mean()
    ema_slow = close.ewm(span=slow_period, adjust=False).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=signal_period, adjust=False).mean()
    return pd.DataFrame({"dif": dif, "dea": dea, "delta": dif - dea})


def kdj_frame(
    high: pd.Series,
    low: pd.Series,
    close: pd.Series,
    period: int,
    k_period: int,
    d_period: int,
) -> pd.DataFrame:
    lowest = low.rolling(window=period).min()
    highest = high.rolling(window=period).max()
    denominator = highest - lowest
    rsv = ((close - lowest) / denominator.mask(denominator == 0) * 100).fillna(50)
    k_value = rsv.ewm(alpha=1 / k_period, adjust=False).mean()
    d_value = k_value.ewm(alpha=1 / d_period, adjust=False).mean()
    return pd.DataFrame({"k": k_value, "d": d_value, "delta": k_value - d_value, "j": 3 * k_value - 2 * d_value})


def cci_series(high: pd.Series, low: pd.Series, close: pd.Series, period: int) -> pd.Series:
    typical = (high + low + close) / 3
    ma = typical.rolling(window=period).mean()
    deviation = typical.rolling(window=period).apply(
        lambda values: float(abs(values - values.mean()).mean()),
        raw=False,
    )
    return (typical - ma) / (0.015 * deviation.mask(deviation == 0))


def atr_series(high: pd.Series, low: pd.Series, close: pd.Series, period: int) -> pd.Series:
    prev_close = close.shift(1)
    true_range = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False).mean()


def _compute_ma(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    close = _close(df)
    window = _param_int(params, "window", 20)
    if close is None or len(close.dropna()) < window:
        return IndicatorResult("ma", evidence=[_evidence("daily_bars", "ma", None, "日线不足或缺少 close")])
    series = close.rolling(window=window).mean()
    value = _num(series.iloc[-1])
    return IndicatorResult(
        "ma",
        value=value,
        series=series,
        details={"window": window, "close": _num(close.iloc[-1]), "ma": value},
        evidence=[_evidence("daily_bars", f"ma{window}", value, "收盘价滚动均值")],
    )


def _compute_rsi(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    close = _close(df)
    period = _param_int(params, "period", 12)
    if close is None or len(close.dropna()) < period + 1:
        return IndicatorResult("rsi", evidence=[_evidence("daily_bars", "rsi", None, "日线不足或缺少 close")])
    series = rsi_series(close, period)
    value = _num(series.iloc[-1])
    return IndicatorResult(
        "rsi",
        value=value,
        series=series,
        details={"period": period, "rsi": value},
        evidence=[_evidence("daily_bars", f"rsi{period}", value, "Wilder RSI")],
    )


def _compute_macd(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    close = _close(df)
    fast = _param_int(params, "fast_period", 12)
    slow = _param_int(params, "slow_period", 26)
    signal = _param_int(params, "signal_period", 9)
    if close is None or len(close.dropna()) < fast:
        return IndicatorResult("macd", evidence=[_evidence("daily_bars", "macd", None, "日线不足或缺少 close")])
    frame = macd_frame(close, fast, slow, signal)
    dif, dea = _num(frame["dif"].iloc[-1]), _num(frame["dea"].iloc[-1])
    delta = _num(frame["delta"].iloc[-1])
    return IndicatorResult(
        "macd",
        value=delta,
        frame=frame,
        details={"fast_period": fast, "slow_period": slow, "signal_period": signal,
                 "dif": dif, "dea": dea, "delta": delta},
        evidence=[_evidence("daily_bars", "macd_dif_vs_dea", {"dif": dif, "dea": dea}, "DIF-DEA 差值")],
    )


def _compute_kdj(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    high, low, close = _high(df), _low(df), _close(df)
    period = _param_int(params, "period", 9)
    k_period = _param_int(params, "k_period", 3)
    d_period = _param_int(params, "d_period", 3)
    if any(series is None for series in (high, low, close)):
        return IndicatorResult("kdj", evidence=[_evidence("daily_bars", "kdj", None, "缺少 high/low/close")])
    frame = kdj_frame(high, low, close, period, k_period, d_period)  # type: ignore[arg-type]
    k_value, d_value = _num(frame["k"].iloc[-1]), _num(frame["d"].iloc[-1])
    delta = _num(frame["delta"].iloc[-1])
    return IndicatorResult(
        "kdj",
        value=delta,
        frame=frame,
        details={"period": period, "k": k_value, "d": d_value, "delta": delta},
        evidence=[_evidence("daily_bars", "kdj_k_vs_d", {"k": k_value, "d": d_value}, "K-D 差值")],
    )


def _compute_cci(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    high, low, close = _high(df), _low(df), _close(df)
    period = _param_int(params, "period", 14)
    if any(series is None for series in (high, low, close)):
        return IndicatorResult("cci", evidence=[_evidence("daily_bars", "cci", None, "缺少 high/low/close")])
    series = cci_series(high, low, close, period)  # type: ignore[arg-type]
    value = _num(series.iloc[-1])
    return IndicatorResult(
        "cci",
        value=value,
        series=series,
        details={"period": period, "cci": value},
        evidence=[_evidence("daily_bars", f"cci{period}", value, "典型价格顺势指标")],
    )


def _compute_volume_ratio(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    volume = _volume(df)
    window = _param_int(params, "window", 20)
    if volume is None or len(volume.dropna()) < window:
        return IndicatorResult("volume_ratio", evidence=[_evidence("daily_bars", "volume_ratio", None, "日线不足或缺少 volume")])
    avg = volume.rolling(window=window).mean()
    value = _num(volume.iloc[-1] / avg.iloc[-1]) if _num(avg.iloc[-1]) else None
    return IndicatorResult(
        "volume_ratio",
        value=value,
        details={"window": window, "volume": _num(volume.iloc[-1]), "avg_volume": _num(avg.iloc[-1])},
        evidence=[_evidence("daily_bars", f"volume_ratio_{window}d", value, "最新成交量 / 均量")],
    )


def _compute_atr(df: Any, params: Dict[str, Any], **_: Any) -> IndicatorResult:
    high, low, close = _high(df), _low(df), _close(df)
    period = _param_int(params, "period", 14)
    if any(series is None for series in (high, low, close)):
        return IndicatorResult("atr", evidence=[_evidence("daily_bars", "atr", None, "缺少 high/low/close")])
    series = atr_series(high, low, close, period)  # type: ignore[arg-type]
    value = _num(series.iloc[-1])
    last_close = _num(close.iloc[-1])  # type: ignore[union-attr]
    atr_pct = _num(value / last_close) if value is not None and last_close else None
    return IndicatorResult(
        "atr",
        value=value,
        series=series,
        details={"period": period, "atr": value, "atr_pct": atr_pct},
        evidence=[_evidence("daily_bars", f"atr{period}_pct", atr_pct, "ATR / 最新收盘价")],
    )


def _float_list(value: Any) -> List[Optional[float]]:
    if not isinstance(value, (list, tuple)):
        return []
    return [_num(item) for item in value]


def _quote_field(quote: Any, field_name: str) -> Any:
    if quote is None:
        return None
    if isinstance(quote, dict):
        return quote.get(field_name)
    return getattr(quote, field_name, None)


def _compute_orderbook_imbalance(df: Any, params: Dict[str, Any], context: Optional[Any] = None, **_: Any) -> IndicatorResult:
    bids = _float_list(_quote_field(context, "bid_volumes"))
    asks = _float_list(_quote_field(context, "ask_volumes"))
    bid_total = sum(v for v in bids if v is not None)
    ask_total = sum(v for v in asks if v is not None)
    if not bids or not asks or (bid_total + ask_total) <= 0:
        return IndicatorResult(
            "orderbook_imbalance",
            evidence=[_evidence("realtime_quote", "bid_ask_imbalance", None, "五档量缺失，按中性处理")],
        )
    value = (bid_total - ask_total) / (bid_total + ask_total)
    return IndicatorResult(
        "orderbook_imbalance",
        value=value,
        details={"bid_volume": bid_total, "ask_volume": ask_total, "levels": min(len(bids), len(asks))},
        evidence=[_evidence("realtime_quote", "bid_ask_imbalance", value, "五档委托量失衡度")],
    )


class IndicatorRegistry:
    """只读注册表；重复注册同名指标会报错，避免静默覆盖。"""

    def __init__(self) -> None:
        self._specs: Dict[str, IndicatorSpec] = {}
        self._computes: Dict[str, Callable[..., IndicatorResult]] = {}

    def register(self, spec: IndicatorSpec, compute: Callable[..., IndicatorResult]) -> None:
        if spec.name in self._specs:
            raise ValueError(f"indicator already registered: {spec.name}")
        self._specs[spec.name] = spec
        self._computes[spec.name] = compute

    def get(self, name: str) -> IndicatorSpec:
        try:
            return self._specs[str(name).strip().lower()]
        except KeyError as exc:
            raise KeyError(f"unknown indicator: {name}") from exc

    def list_specs(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "display_name": spec.display_name,
                "category": spec.category,
                "required_columns": list(spec.required_columns),
                "min_bars": spec.min_bars({}),
                "description": spec.description,
                "version": spec.version,
            }
            for spec in self._specs.values()
        ]

    def compute(
        self,
        name: str,
        df: Any = None,
        params: Optional[Dict[str, Any]] = None,
        context: Optional[Any] = None,
    ) -> IndicatorResult:
        key = str(name).strip().lower()
        if key not in self._computes:
            raise KeyError(f"unknown indicator: {name}")
        return self._computes[key](df, params or {}, context=context)


REGISTRY = IndicatorRegistry()

REGISTRY.register(
    IndicatorSpec("ma", "移动均线", "trend", ("close",), lambda p: _param_int(p, "window", 20), "收盘价滚动均值"),
    _compute_ma,
)
REGISTRY.register(
    IndicatorSpec("rsi", "RSI", "momentum", ("close",), lambda p: _param_int(p, "period", 12) + 1, "Wilder RSI"),
    _compute_rsi,
)
REGISTRY.register(
    IndicatorSpec(
        "macd", "MACD", "trend", ("close",),
        lambda p: _param_int(p, "slow_period", 26) + _param_int(p, "signal_period", 9),
        "DIF/DEA 与柱状差",
    ),
    _compute_macd,
)
REGISTRY.register(
    IndicatorSpec(
        "kdj", "KDJ", "momentum", ("high", "low", "close"),
        lambda p: _param_int(p, "period", 9) + _param_int(p, "k_period", 3) + _param_int(p, "d_period", 3),
        "随机指标 K/D/J",
    ),
    _compute_kdj,
)
REGISTRY.register(
    IndicatorSpec("cci", "CCI", "momentum", ("high", "low", "close"), lambda p: _param_int(p, "period", 14), "典型价格顺势指标"),
    _compute_cci,
)
REGISTRY.register(
    IndicatorSpec("volume_ratio", "量比", "volume", ("volume",), lambda p: _param_int(p, "window", 20), "最新量 / 窗口均量"),
    _compute_volume_ratio,
)
REGISTRY.register(
    IndicatorSpec("atr", "ATR", "volatility", ("high", "low", "close"), lambda p: _param_int(p, "period", 14), "真实波幅均值"),
    _compute_atr,
)
REGISTRY.register(
    IndicatorSpec("orderbook_imbalance", "五档失衡度", "microstructure", (), lambda p: 0, "五档委托量买卖失衡"),
    _compute_orderbook_imbalance,
)
