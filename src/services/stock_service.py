# -*- coding: utf-8 -*-
"""
===================================
股票数据服务层
===================================

职责：
1. 封装股票数据获取逻辑
2. 提供实时行情和历史数据接口
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List

from src.repositories.stock_repo import StockRepository

logger = logging.getLogger(__name__)


class StockService:
    """
    股票数据服务
    
    封装股票数据获取的业务逻辑
    """
    
    def __init__(self):
        """初始化股票数据服务"""
        self.repo = StockRepository()
    
    def get_realtime_quote(self, stock_code: str) -> Optional[Dict[str, Any]]:
        """
        获取股票实时行情
        
        Args:
            stock_code: 股票代码
            
        Returns:
            实时行情数据字典
        """
        try:
            # 调用数据获取器获取实时行情
            from data_provider.base import DataFetcherManager
            
            manager = DataFetcherManager()
            quote = manager.get_realtime_quote(stock_code)
            
            if quote is None:
                logger.warning(f"获取 {stock_code} 实时行情失败")
                return None

            # 东财/efinance 快照源不含盘口五档，向新浪/腾讯逐笔源补一次。
            # 两者均失败时保持 None，不影响主报价；pytdx 端口在部分环境不可达，故不纳入同步链路。
            if not getattr(quote, "bid_prices", None):
                try:
                    from data_provider.akshare_fetcher import AkshareFetcher

                    probe = AkshareFetcher()
                    for src in ("sina", "tencent"):
                        levels = probe.get_realtime_quote(stock_code, source=src)
                        if levels is not None and getattr(levels, "bid_prices", None):
                            quote.bid_prices = levels.bid_prices
                            quote.bid_volumes = levels.bid_volumes
                            quote.ask_prices = levels.ask_prices
                            quote.ask_volumes = levels.ask_volumes
                            logger.info(f"[五档] {stock_code} 由 {src} 补齐盘口")
                            break
                except Exception as e:
                    logger.debug(f"[五档] {stock_code} 补盘口跳过: {e}")

            # UnifiedRealtimeQuote 是 dataclass，使用 getattr 安全访问字段
            # 字段映射: UnifiedRealtimeQuote -> API 响应
            # - code -> stock_code
            # - name -> stock_name
            # - price -> current_price
            # - change_amount -> change
            # - change_pct -> change_percent
            # - open_price -> open
            # - high -> high
            # - low -> low
            # - pre_close -> prev_close
            # - volume -> volume
            # - amount -> amount
            return {
                "stock_code": getattr(quote, "code", stock_code),
                "stock_name": getattr(quote, "name", None),
                "current_price": getattr(quote, "price", 0.0) or 0.0,
                "change": getattr(quote, "change_amount", None),
                "change_percent": getattr(quote, "change_pct", None),
                "open": getattr(quote, "open_price", None),
                "high": getattr(quote, "high", None),
                "low": getattr(quote, "low", None),
                "prev_close": getattr(quote, "pre_close", None),
                "volume": getattr(quote, "volume", None),
                "amount": getattr(quote, "amount", None),
                "bid_prices": getattr(quote, "bid_prices", None),
                "bid_volumes": getattr(quote, "bid_volumes", None),
                "ask_prices": getattr(quote, "ask_prices", None),
                "ask_volumes": getattr(quote, "ask_volumes", None),
                # 数据时点：优先 provider 真实成交时间；无则明确置 None。
                # 禁止用 datetime.now() 冒充行情时间——周末/盘后会让旧数据显示为"刚刚更新"。
                "update_time": getattr(quote, "provider_timestamp", None),
                "data_time": getattr(quote, "provider_timestamp", None),
                "fetched_at": getattr(quote, "fetched_at", None),
                "is_stale": getattr(quote, "is_stale", None),
                "stale_seconds": getattr(quote, "stale_seconds", None),
                "source": getattr(getattr(quote, "source", None), "value", None),
            }
            
        except ImportError:
            logger.warning("DataFetcherManager 未找到，使用占位数据")
            return self._get_placeholder_quote(stock_code)
        except Exception as e:
            logger.error(f"获取实时行情失败: {e}", exc_info=True)
            return None
    
    def get_history_data(
        self,
        stock_code: str,
        period: str = "daily",
        days: int = 30
    ) -> Dict[str, Any]:
        """
        获取股票历史行情
        
        Args:
            stock_code: 股票代码
            period: K 线周期 (daily/weekly/monthly)
            days: 获取天数
            
        Returns:
            历史行情数据字典
            
        Raises:
            ValueError: 当 period 不是 daily/weekly/monthly 时抛出
        """
        if period not in ("daily", "weekly", "monthly"):
            raise ValueError(
                f"不支持 '{period}' 周期，仅支持 daily/weekly/monthly。"
            )
        
        try:
            # 调用数据获取器获取历史数据
            from data_provider.base import DataFetcherManager
            
            manager = DataFetcherManager()
            # 周/月线由日线重采样得到，需多取日线以覆盖足够的周/月根数。
            # get_daily_data 内部按 days*2 个自然日回看，这里按周 7 / 月 30 天放大，上限 450。
            fetch_days = days
            if period == "weekly":
                fetch_days = min(days * 7, 450)
            elif period == "monthly":
                fetch_days = min(days * 30, 450)
            df, source = manager.get_daily_data(stock_code, days=fetch_days)
            
            if df is None or df.empty:
                logger.warning(f"获取 {stock_code} 历史数据失败")
                return {"stock_code": stock_code, "period": period, "data": []}
            
            df = self._resample_history(df, period)
            if df is None or df.empty:
                logger.warning(f"{stock_code} {period} 重采样后无数据")
                return {"stock_code": stock_code, "period": period, "data": []}
            if period != "daily" and len(df) > days:
                # days 在周/月线下解释为「最近 N 根 K 线」
                df = df.tail(days)

            # 获取股票名称
            stock_name = manager.get_stock_name(stock_code)
            
            # 转换为响应格式
            data = []
            for _, row in df.iterrows():
                date_val = row.get("date")
                if hasattr(date_val, "strftime"):
                    date_str = date_val.strftime("%Y-%m-%d")
                else:
                    date_str = str(date_val)
                
                data.append({
                    "date": date_str,
                    "open": float(row.get("open", 0)),
                    "high": float(row.get("high", 0)),
                    "low": float(row.get("low", 0)),
                    "close": float(row.get("close", 0)),
                    "volume": float(row.get("volume", 0)) if row.get("volume") else None,
                    "amount": float(row.get("amount", 0)) if row.get("amount") else None,
                    "change_percent": float(row.get("pct_chg", 0)) if row.get("pct_chg") else None,
                })
            
            return {
                "stock_code": stock_code,
                "stock_name": stock_name,
                "period": period,
                "data": data,
            }
            
        except ImportError:
            logger.warning("DataFetcherManager 未找到，返回空数据")
            return {"stock_code": stock_code, "period": period, "data": []}
        except Exception as e:
            logger.error(f"获取历史数据失败: {e}", exc_info=True)
            return {"stock_code": stock_code, "period": period, "data": []}
    
    @staticmethod
    def _resample_history(df, period: str):
        """将日线 DataFrame 重采样为周/月线（OHLC 聚合 + 涨跌幅重算）。

        日线列：date/open/high/low/close/volume/amount/pct_chg。
        周线桶按 ISO 周（周五为标签日），月线桶按自然月（月末为标签日），
        避免依赖 pandas 版本相关的 resample freq 别名。
        """
        if period == "daily":
            return df
        try:
            import pandas as pd

            out = df.copy()
            out["date"] = pd.to_datetime(out["date"], errors="coerce")
            out = out.dropna(subset=["date"]).sort_values("date")
            if out.empty:
                return out

            if period == "weekly":
                buckets = out["date"].dt.to_period("W").apply(lambda p: p.end_time.normalize())
            else:
                buckets = out["date"].dt.to_period("M").apply(lambda p: p.end_time.normalize())
            available = set(out.columns)
            out = out.assign(_bucket=buckets).groupby("_bucket", as_index=False)

            agg_spec = {
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
            }
            for col in ("volume", "amount"):
                if col in available:
                    agg_spec[col] = "sum"
            result = out.agg(agg_spec).rename(columns={"_bucket": "date"})
            result = result.sort_values("date").reset_index(drop=True)

            # pct_chg 不能对日涨跌幅求和：按相邻周期收盘价重算，首根用周期内首开->末收。
            closes = result["close"].astype(float)
            pct = closes.pct_change() * 100
            if len(result):
                first_open = float(result.iloc[0]["open"]) if result.iloc[0]["open"] else 0.0
                pct.iloc[0] = ((float(result.iloc[0]["close"]) / first_open) - 1) * 100 if first_open else 0.0
            result["pct_chg"] = pct
            return result
        except Exception as e:
            logger.error(f"重采样 {period} 失败: {e}", exc_info=True)
            return df

    def _get_placeholder_quote(self, stock_code: str) -> Dict[str, Any]:
        """
        获取占位行情数据（用于测试）
        
        Args:
            stock_code: 股票代码
            
        Returns:
            占位行情数据
        """
        return {
            "stock_code": stock_code,
            "stock_name": f"股票{stock_code}",
            "current_price": 0.0,
            "change": None,
            "change_percent": None,
            "open": None,
            "high": None,
            "low": None,
            "prev_close": None,
                "volume": None,
                "amount": None,
                "update_time": None,
                "data_time": None,
                "fetched_at": None,
                "is_stale": None,
                "stale_seconds": None,
                "source": "placeholder",
            }
