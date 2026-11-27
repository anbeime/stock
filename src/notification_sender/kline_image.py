# -*- coding: utf-8 -*-
"""飞书推送股票 K 线配图：真实日线 + PIL 绘图 + 飞书图片上传。

能力：
1. extract_stock_codes(content) —— 从推送文本里提取股票代码（匹配「名称(600519)」口径）。
2. render_kline_png(code, days) —— 复用 StockService 真日线画蜡烛图（红涨绿跌 + MA5/10/20 + 成交量）。
3. FeishuKlineImages.attach() —— 上传图片拿 image_key，供 interactive 卡片嵌图。

红标：
- 数据必须来自 StockService.get_history_data，失败返回 None，绝不编造 K 线。
- 任何异常都降级：图片生成/上传失败不影响原文本推送。
- 默认最多 4 张，避免消息过长；可用 FEISHU_KLINE_MAX 调整。
"""
import io
import logging
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_STOCK_RE = re.compile(r'[（(]\s*(\d{6})\s*[）)]')
_CACHE_TTL = 300  # 同代码 5 分钟内复用图片
_cache: Dict[str, Tuple[float, bytes]] = {}
_cache_lock = threading.Lock()

# A 股习惯：红涨绿跌
_UP = (214, 48, 49)
_DOWN = (14, 148, 69)
_BG = (255, 255, 255)
_GRID = (232, 234, 238)
_TEXT = (32, 38, 48)
_MUTED = (110, 118, 130)
_MA_COLORS = [(230, 145, 40), (45, 110, 190), (150, 80, 190)]


def extract_stock_codes(content: str, limit: int = 4) -> List[str]:
    """提取推送文本中的股票代码，去重保序。"""
    codes: List[str] = []
    for code in _STOCK_RE.findall(content or ''):
        if code not in codes:
            codes.append(code)
        if len(codes) >= limit:
            break
    return codes


def _font(size: int):
    from PIL import ImageFont
    for path in (r'C:\Windows\Fonts\msyh.ttc', r'C:\Windows\Fonts\simhei.ttf',
                 r'/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _ma(values: List[float], window: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= window:
            running -= values[i - window]
        out.append(running / window if i >= window - 1 else None)
    return out


def render_kline_png(code: str, days: int = 60) -> Optional[bytes]:
    """真实日线画 K 线图，返回 PNG bytes；取数/绘图失败返回 None。"""
    try:
        from PIL import Image, ImageDraw
        from src.services.stock_service import StockService

        hist = StockService().get_history_data(code, period='daily', days=days)
        rows = (hist or {}).get('data') or []
        candles = []
        for r in rows:
            try:
                o, h, l, c = (float(r['open']), float(r['high']),
                              float(r['low']), float(r['close']))
                v = float(r.get('volume') or 0)
                d = str(r.get('date') or '')[:10]
                if d and h >= l > 0:
                    candles.append((d, o, h, l, c, v))
            except (KeyError, TypeError, ValueError):
                continue
        if len(candles) < 5:
            logger.warning('K线数据不足，跳过配图: %s (%d根)', code, len(candles))
            return None

        candles = candles[-days:]
        name = (hist or {}).get('stock_name') or code
        closes = [x[4] for x in candles]
        volumes = [x[5] for x in candles]
        mas = [_ma(closes, w) for w in (5, 10, 20)]

        W, H = 760, 430
        left, right, top = 16, 16, 56
        price_h, vol_top, vol_h = 250, 326, 66
        plot_w = W - left - right
        img = Image.new('RGB', (W, H), _BG)
        draw = ImageDraw.Draw(img)
        f_small, f_title = _font(14), _font(19)

        last, prev = candles[-1][4], candles[-2][4]
        pct = (last / prev - 1) * 100 if prev else 0.0
        color = _UP if pct >= 0 else _DOWN
        draw.text((left, 12), f'{name}  {code}', font=f_title, fill=_TEXT)
        draw.text((left, 36), f'最新 {last:.2f}  {pct:+.2f}%   数据截止 {candles[-1][0]}',
                  font=f_small, fill=color)

        hi = max(x[2] for x in candles)
        lo = min(x[3] for x in candles)
        pad = max((hi - lo) * 0.06, hi * 0.01)
        hi += pad
        lo -= pad
        y_range = max(hi - lo, 0.01)
        vmax = max(volumes) or 1.0

        def yprice(p: float) -> float:
            return top + (hi - p) / y_range * price_h

        # 网格 + 价格刻度
        for i in range(5):
            y = top + price_h * i / 4
            draw.line([(left, y), (W - right, y)], fill=_GRID, width=1)
            p = hi - y_range * i / 4
            draw.text((W - right - 62, y - 8), f'{p:.2f}', font=f_small, fill=_MUTED)

        step = plot_w / len(candles)
        bw = max(step * 0.62, 2.0)
        for i, (d, o, h, l, c, v) in enumerate(candles):
            x = left + step * (i + 0.5)
            up = c >= o
            col = _UP if up else _DOWN
            draw.line([(x, yprice(h)), (x, yprice(l))], fill=col, width=1)
            y1, y2 = yprice(max(o, c)), yprice(min(o, c))
            draw.rectangle([x - bw / 2, y1, x + bw / 2, max(y2, y1 + 1)], fill=col)
            vh = v / vmax * vol_h
            draw.rectangle([x - bw / 2, vol_top + vol_h - vh, x + bw / 2, vol_top + vol_h], fill=col)

        # 均线
        for series, mcolor in zip(mas, _MA_COLORS):
            pts = [(left + step * (i + 0.5), yprice(v))
                   for i, v in enumerate(series) if v is not None]
            if len(pts) > 1:
                draw.line(pts, fill=mcolor, width=1)

        draw.line([(left, vol_top), (W - right, vol_top)], fill=_GRID, width=1)
        draw.text((left, vol_top - 18), '成交量', font=f_small, fill=_MUTED)
        legend = '  '.join(f'MA{w}' for w in (5, 10, 20))
        draw.text((left, H - 22), f'{legend}    红涨绿跌    K线仅作复盘参考，不构成投资建议',
                  font=f_small, fill=_MUTED)
        draw.text((W - right - 205, H - 22), f'{candles[0][0]} ~ {candles[-1][0]}',
                  font=f_small, fill=_MUTED)

        out = io.BytesIO()
        img.save(out, format='PNG', optimize=True)
        raw = out.getvalue()
        with _cache_lock:
            _cache[code] = (time.time(), raw)
        return raw
    except Exception as e:
        logger.warning('K线配图生成失败 %s: %s: %s', code, type(e).__name__, e)
        return None


def kline_png(code: str, days: int = 60) -> Optional[bytes]:
    """带 5 分钟缓存的配图入口。"""
    with _cache_lock:
        hit = _cache.get(code)
        if hit and time.time() - hit[0] < _CACHE_TTL:
            return hit[1]
    return render_kline_png(code, days=days)


class FeishuKlineImages:
    """上传 K 线图到飞书，产出卡片 image 元素所需的 img_key。"""

    def __init__(self, client: Any, app_id: str, app_secret: str, domain: Any):
        self.client = client
        self.app_id = app_id
        self.app_secret = app_secret
        self.domain = domain
        self._sdk_ready = False
        try:
            from lark_oapi.api.im.v1 import CreateImageRequest, CreateImageRequestBody
            self._Req = CreateImageRequest
            self._Body = CreateImageRequestBody
            self._sdk_ready = True
        except ImportError:
            logger.warning('lark-oapi 无 CreateImageRequest，跳过 K 线配图')

    def attach(self, content: str, max_images: int = 4) -> List[str]:
        """上传并返回 image_key 列表。

        红标：本租户 interactive 卡片不支持 image 块（_err 11310_），
        因此不能塞进 card.elements；改用原生 msg_type=image 消息逐张发送。
        """
        if not self._sdk_ready or self.client is None:
            return []
        keys: List[str] = []
        for code in extract_stock_codes(content, limit=max_images):
            png = kline_png(code)
            if not png:
                continue
            key = self._upload(code, png)
            if key:
                keys.append(key)
        if keys:
            logger.info('飞书 K 线上传成功: %d 张', len(keys))
        return keys

    def _upload(self, code: str, png: bytes) -> Optional[str]:
        try:
            body = (self._Body.builder()
                    .image_type('message')
                    .image(io.BytesIO(png))  # type: ignore[arg-type]
                    .build())
            req = self._Req.builder().request_body(body).build()
            resp = self.client.im.v1.image.create(req)
            if resp.success() and resp.data and resp.data.image_key:
                return str(resp.data.image_key)
            logger.warning('飞书图片上传失败 %s: code=%s msg=%s', code,
                           getattr(resp, 'code', '?'), getattr(resp, 'msg', '?'))
        except Exception as e:
            logger.warning('飞书图片上传异常 %s: %s: %s', code, type(e).__name__, e)
        return None
