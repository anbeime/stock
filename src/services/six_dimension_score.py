# -*- coding: utf-8 -*-
"""六维诊股确定性评分层（P0-3，2026-12-04）。

设计铁律：
1. 所有分值由本模块从真实数据源计算，LLM 不参与打分，只负责解释报告。
2. 数据源无覆盖时该维度=50（中性）并在 evidence 里显式标注，绝不编造数字。
3. 规则是透明启发式，仅用于结构化展示，不构成投资建议。

输出契约：{score, tech/fund/news/basic/industry/risk: {score, evidence[]}, evidence[], source, computed_at}
"""

from __future__ import annotations

import math
import threading
import time
from datetime import datetime
from typing import Any, Dict, List

from .indicator_registry import REGISTRY

WEIGHTS = {
    "tech": 0.25,
    "fund": 0.20,
    "news": 0.15,
    "basic": 0.15,
    "industry": 0.10,
    "risk": 0.15,
}
NEUTRAL = 50.0
SOURCE_VERSION = "deterministic_rules_v2"
_CACHE: Dict[str, Dict[str, Any]] = {}
_CACHE_TTL = 600
_LOCK = threading.Lock()


def _clip(value: float) -> float:
    return float(max(0.0, min(100.0, value)))


def _num(value: Any) -> float | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        out = float(value)
        return out if math.isfinite(out) else None
    except (TypeError, ValueError):
        return None


def _ev(source: str, field: str, value: Any, note: str = "") -> Dict[str, Any]:
    return {"source": source, "field": field, "value": value, "note": note}


def _dim(score: float, evidence: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"score": _clip(score), "evidence": evidence}


def _technical(df) -> Dict[str, Any]:
    ev: List[Dict[str, Any]] = []
    score = NEUTRAL
    try:
        close = df["close"].astype(float)
        last = float(close.iloc[-1])

        # P1: 与告警/做T 共用 IndicatorRegistry，避免同口径公式各自漂移。
        ma5_result = REGISTRY.compute("ma", df, {"window": 5})
        ma20_result = REGISTRY.compute("ma", df, {"window": 20})
        volume_result = REGISTRY.compute("volume_ratio", df, {"window": 5})
        macd_result = REGISTRY.compute("macd", df, {"fast_period": 12, "slow_period": 26, "signal_period": 9})

        ma5 = _num(ma5_result.value)
        ma20 = _num(ma20_result.value)
        vr = _num(volume_result.value)
        if ma5 is None and "ma5" in df:
            ma5 = _num(df["ma5"].iloc[-1])
        if ma20 is None and "ma20" in df:
            ma20 = _num(df["ma20"].iloc[-1])
        if vr is None and "volume_ratio" in df:
            vr = _num(df["volume_ratio"].iloc[-1])

        for label, fast, weight in (("ma5_vs_close", ma5, 5), ("ma20_vs_close", ma20, 10)):
            if fast is None:
                ev.append(_ev("indicator_registry", label, None, "指标缺失，不计分"))
                continue
            delta = weight if last > fast else -weight
            score += delta
            ev.append(_ev("indicator_registry", label, {"close": last, "ma": fast}, f"close{'高于' if delta > 0 else '不高于'}均线 {delta:+d}"))

        if ma5 is not None and ma20 is not None:
            score += 10 if ma5 > ma20 else -10
            ev.append(_ev("indicator_registry", "ma5_vs_ma20", {"ma5": ma5, "ma20": ma20}, "均线排列"))

        if vr is not None:
            delta = 10 if vr > 1.2 else (-10 if vr < 0.8 else 0)
            score += delta
            ev.append(_ev("indicator_registry", "volume_ratio", vr, f"量比评分 {delta:+d}"))
        else:
            ev.append(_ev("indicator_registry", "volume_ratio", None, "量比缺失，不计分"))

        if len(close) >= 21:
            ret20 = (last / float(close.iloc[-21]) - 1) * 100
            delta = 5 if ret20 > 0 else (-10 if ret20 < -10 else 0)
            score += delta
            ev.append(_ev("daily_bars", "return_20d_pct", round(ret20, 2), f"20日收益评分 {delta:+d}"))

        dif = _num((macd_result.details or {}).get("dif"))
        dea = _num((macd_result.details or {}).get("dea"))
        if dif is not None and dea is not None:
            delta = 10 if dif > dea else -10
            score += delta
            ev.append(_ev("indicator_registry", "macd_dif_vs_dea",
                          {"dif": round(dif, 4), "dea": round(dea, 4)}, f"MACD 评分 {delta:+d}"))
        else:
            ev.append(_ev("indicator_registry", "macd_dif_vs_dea", None, "MACD 无数据，不计分"))
    except Exception as exc:
        ev.append(_ev("daily_bars", "error", str(exc)[:200], "技术面计算失败，保持中性"))
        score = NEUTRAL
    return _dim(score, ev)


def _risk(df, stock_name: str | None) -> Dict[str, Any]:
    ev: List[Dict[str, Any]] = []
    score = NEUTRAL
    try:
        pct = df["pct_chg"].astype(float).dropna().tail(20)
        if len(pct) >= 10:
            vol_ann = float(pct.std(ddof=1)) * math.sqrt(252) / 100
            delta = 15 if vol_ann < 0.25 else (-15 if vol_ann > 0.50 else 0)
            score += delta
            ev.append(_ev("daily_bars", "volatility_20d_annualized", round(vol_ann, 4), f"年化波动率评分 {delta:+d}"))
        else:
            ev.append(_ev("daily_bars", "volatility_20d_annualized", None, "样本不足，不计分"))

        close = df["close"].astype(float).tail(20)
        if len(close) >= 10:
            dd = float((close / close.cummax() - 1).min())
            delta = 15 if dd > -0.10 else (-15 if dd < -0.25 else 0)
            score += delta
            ev.append(_ev("daily_bars", "max_drawdown_20d", round(dd, 4), f"最大回撤评分 {delta:+d}"))

        if stock_name and "ST" in str(stock_name).upper():
            score -= 30
            ev.append(_ev("stock_name", "st_flag", stock_name, "ST 标记 -30"))
        else:
            ev.append(_ev("stock_name", "st_flag", stock_name or None, "非 ST，不扣分"))
    except Exception as exc:
        ev.append(_ev("daily_bars", "error", str(exc)[:200], "风险面计算失败，保持中性"))
        score = NEUTRAL
    return _dim(score, ev)


def _fundamental(blocks: Dict[str, Any]) -> Dict[str, Any]:
    ev: List[Dict[str, Any]] = []
    score = NEUTRAL
    block = blocks.get("valuation") or {}
    data = block.get("data") or {}
    status = block.get("status")
    pe, pb = _num(data.get("pe_ratio")), _num(data.get("pb_ratio"))
    if pe is not None:
        delta = 15 if 0 < pe <= 30 else (-10 if pe > 60 else 0)
        score += delta
        ev.append(_ev("fundamental_context.valuation", "pe_ratio", pe, f"PE 评分 {delta:+d}"))
    if pb is not None:
        delta = 10 if 0 < pb <= 3 else (-10 if pb > 8 else 0)
        score += delta
        ev.append(_ev("fundamental_context.valuation", "pb_ratio", pb, f"PB 评分 {delta:+d}"))
    if not ev:
        ev.append(_ev("fundamental_context.valuation", "coverage", status, "估值无数据，基本面保持中性"))
    for key in ("growth", "earnings"):
        b = blocks.get(key) or {}
        if (b.get("status") != "ok") or not (b.get("data") or {}):
            ev.append(_ev(f"fundamental_context.{key}", "coverage", b.get("status"),
                          "数据源无覆盖，未纳入打分"))
    return _dim(score, ev)


def _capital(capital_ctx: Dict[str, Any], fundamental_blocks: Dict[str, Any]) -> Dict[str, Any]:
    ev: List[Dict[str, Any]] = []
    score = NEUTRAL
    data = (capital_ctx.get("data") or {}).get("stock_flow") or {}
    status = capital_ctx.get("status")
    inflow, inflow5, inflow10 = (_num(data.get(k)) for k in ("main_net_inflow", "inflow_5d", "inflow_10d"))
    for field, value, weight in (("main_net_inflow", inflow, 20), ("inflow_5d", inflow5, 15), ("inflow_10d", inflow10, 15)):
        if value is None:
            ev.append(_ev("capital_flow_context", field, None, "无数据，不计分"))
            continue
        score += weight if value > 0 else -weight
        ev.append(_ev("capital_flow_context", field, value, f"净额{'流入' if value > 0 else '流出'} {weight:+d}"))
    if not any(v is not None for v in (inflow, inflow5, inflow10)):
        ev.append(_ev("capital_flow_context", "status", status, "资金流源无覆盖（沙箱常见），维持中性"))
        fb = (fundamental_blocks.get("capital_flow") or {})
        ev.append(_ev("fundamental_context.capital_flow", "status", fb.get("status"), "备用资金流源同样无覆盖"))
    return _dim(score, ev)


def _news(fundamental_blocks: Dict[str, Any]) -> Dict[str, Any]:
    ev: List[Dict[str, Any]] = []
    block = fundamental_blocks.get("news") or {}
    data = block.get("data") or {}
    score = NEUTRAL
    sentiment = _num(data.get("sentiment_score"))
    count = _num(data.get("news_count"))
    if sentiment is not None:
        score = NEUTRAL + (min(40.0, max(-40.0, (sentiment - 50) * 0.8)))
        ev.append(_ev("fundamental_context.news", "sentiment_score", sentiment, "按真实资讯情绪分映射"))
    else:
        ev.append(_ev("fundamental_context.news", "coverage", block.get("status", "absent"),
                      "无可用资讯情绪数据，消息面保持中性"))
    if count is not None:
        ev.append(_ev("fundamental_context.news", "news_count", count, "资讯条数仅作参考，不直接计分"))
    return _dim(score, ev)


def _industry(fundamental_blocks: Dict[str, Any], capital_ctx: Dict[str, Any]) -> Dict[str, Any]:
    ev: List[Dict[str, Any]] = []
    score = NEUTRAL
    boards = fundamental_blocks.get("boards") or {}
    bdata = boards.get("data") or {}
    rank = _num(bdata.get("rank_percent")) if isinstance(bdata, dict) else None
    if rank is not None:
        score += 25 if rank >= 70 else (-25 if rank <= 30 else 0)
        ev.append(_ev("fundamental_context.boards", "rank_percent", rank, "板块排名映射"))
    else:
        ev.append(_ev("fundamental_context.boards", "coverage", boards.get("status", "absent"),
                      "板块轴无数据（本机环境受限），行业面保持中性"))
    sectors = (capital_ctx.get("data") or {}).get("sector_rankings") or {}
    ev.append(_ev("capital_flow_context", "sector_rankings_available", bool(sectors),
                  "板块资金流排名存在性（无覆盖时不计分）"))
    return _dim(score, ev)


def compute_six_dimensions(stock_code: str, use_cache: bool = True) -> Dict[str, Any]:
    """从真实数据源计算六维分值；任何维度无数据均为中性 50 并留证据。"""
    code = str(stock_code or "").strip()
    if not code:
        raise ValueError("stock_code required")
    now = time.time()
    if use_cache:
        with _LOCK:
            cached = _CACHE.get(code)
            if cached and now - cached.pop("_ts", 0) < _CACHE_TTL:
                return cached

    from data_provider.base import DataFetcherManager

    manager = DataFetcherManager()
    df = None
    stock_name = None
    try:
        df, _ = manager.get_daily_data(code, days=120)
        stock_name = manager.get_stock_name(code)
    except Exception as exc:
        ev = [_ev("daily_bars", "error", str(exc)[:200], "日线不可用，技术与风险维度维持中性")]
        tech, risk = _dim(NEUTRAL, ev), _dim(NEUTRAL, ev)
    else:
        tech = _technical(df)
        risk = _risk(df, stock_name)

    try:
        fund_blocks = manager.get_fundamental_context(code) or {}
    except Exception as exc:
        fund_blocks = {"_error": str(exc)[:200]}
    try:
        capital_ctx = manager.get_capital_flow_context(code) or {}
    except Exception as exc:
        capital_ctx = {"status": "error", "error": str(exc)[:200]}

    basic = _fundamental(fund_blocks)
    fund = _capital(capital_ctx, fund_blocks)
    news = _news(fund_blocks)
    industry = _industry(fund_blocks, capital_ctx)

    dims = {"tech": tech, "fund": fund, "news": news, "basic": basic,
            "industry": industry, "risk": risk}
    total = sum(dims[k]["score"] * WEIGHTS[k] for k in WEIGHTS)
    evidence = [dict(item, dimension=key) for key, d in dims.items() for item in d["evidence"]]
    payload = {
        "score": round(total, 1),
        **dims,
        "evidence": evidence,
        "source": SOURCE_VERSION,
        "computed_at": datetime.now().isoformat(timespec="seconds"),
    }
    if use_cache:
        with _LOCK:
            _CACHE[code] = dict(payload, _ts=now)
    return payload
