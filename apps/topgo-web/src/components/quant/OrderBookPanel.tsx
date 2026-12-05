import type React from 'react';
import { useEffect, useState } from 'react';
import { stocksApi } from '../../api/stocks';
import type { StockQuote } from '../../types/quant';

interface OrderBookPanelProps {
  code: string;
}

const TEXT = {
  zh: { title: '五档盘口', loading: '正在读取五档行情...', empty: '当前数据源未返回五档', bid: '买', ask: '卖', price: '价格', volume: '数量', update: '数据时点', noVolume: '-', stale: '非实时', staleTip: '当前为收盘/盘后数据，非实时行情', unknownTime: '数据源未提供时点' },
  en: { title: 'Level-2 order book', loading: 'Loading order book...', empty: 'No level-2 quote from the current source', bid: 'Bid', ask: 'Ask', price: 'Price', volume: 'Volume', update: 'Data as of', noVolume: '-', stale: 'Delayed', staleTip: 'Closing/post-market data, not live', unknownTime: 'Provider timestamp unavailable' },
  ko: { title: '5단계 호가', loading: '호가 불러오는 중...', empty: '현재 데이터 소스에 호가가 없습니다', bid: '매수', ask: '매도', price: '가격', volume: '수량', update: '데이터 시점', noVolume: '-', stale: '지연', staleTip: '종가/장마감 데이터로 실시간이 아닙니다', unknownTime: '데이터 시점 미제공' },
};

const formatDataTime = (value: string | null | undefined): string => {
  if (!value) return '-';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString('zh-CN', { hour12: false });
};

const formatNumber = (value: number | null | undefined, digits = 2): string => {
  if (value === null || value === undefined || !Number.isFinite(value)) return '-';
  return value.toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
};

const formatVolume = (value: number | null | undefined): string => {
  if (value === null || value === undefined || !Number.isFinite(value)) return '-';
  if (value >= 10000) return `${(value / 10000).toFixed(2)}万`;
  return Math.round(value).toLocaleString('zh-CN');
};

export const OrderBookPanel: React.FC<OrderBookPanelProps> = ({ code }) => {
  const [quote, setQuote] = useState<StockQuote | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    stocksApi.getQuote(code)
      .then((data) => {
        if (!cancelled) setQuote(data);
      })
      .catch((reason: unknown) => {
        if (!cancelled) setError(reason instanceof Error ? reason.message : String(reason));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [code]);

  const text = TEXT.zh;
  const hasBook = Boolean(quote?.bidPrices?.length && quote?.askPrices?.length);
  const changePercent = Number(quote?.changePercent ?? 0);
  const priceColor = changePercent > 0 ? '#e5484d' : changePercent < 0 ? '#22a06b' : undefined;

  return (
    <section className="rounded-xl border border-subtle bg-elevated/40 p-4">
      <div className="mb-3 flex items-baseline justify-between">
        <h3 className="text-sm font-semibold text-foreground">{text.title}</h3>
        <span className="text-xs text-muted-text">{quote?.stockCode || code}</span>
      </div>

      {loading ? <p className="py-8 text-center text-xs text-secondary-text">{text.loading}</p> : null}
      {!loading && error ? <p className="py-4 text-center text-xs text-warning">{error}</p> : null}
      {!loading && !error && !hasBook ? (
        <p className="py-8 text-center text-xs text-secondary-text">{text.empty}</p>
      ) : null}

      {!loading && !error && hasBook && quote ? (
        <div className="space-y-3">
          <div className="flex items-end justify-between">
            <div className="text-2xl font-semibold" style={priceColor ? { color: priceColor } : undefined}>
              {formatNumber(quote.currentPrice)}
            </div>
            <div className="text-xs text-secondary-text" style={priceColor ? { color: priceColor } : undefined}>
              {changePercent >= 0 ? '+' : ''}{formatNumber(changePercent)}%
            </div>
          </div>

          <div className="grid grid-cols-[36px_1fr_1fr] gap-x-2 text-[11px] text-muted-text">
            <span />
            <span className="text-right">{text.price}</span>
            <span className="text-right">{text.volume}</span>
          </div>

          <div className="space-y-1">
            {quote.askPrices!.slice().reverse().map((_, reverseIndex) => {
              const index = Math.min(quote.askPrices!.length - 1, quote.askPrices!.length - 1 - reverseIndex);
              return (
                <div key={`ask-${index}`} className="grid grid-cols-[36px_1fr_1fr] gap-x-2 rounded bg-surface/50 px-2 py-1 text-xs">
                  <span className="text-[#22a06b]">{text.ask}{index + 1}</span>
                  <span className="text-right font-mono text-[#22a06b]">{formatNumber(quote.askPrices![index])}</span>
                  <span className="text-right font-mono text-secondary-text">{formatVolume(quote.askVolumes?.[index])}</span>
                </div>
              );
            })}
          </div>

          <div className="border-y border-subtle py-1 text-center text-[11px] text-muted-text">
            <div>{text.update}: {quote.dataTime || quote.updateTime ? formatDataTime(quote.dataTime || quote.updateTime) : text.unknownTime}</div>
            <div className="mt-0.5 flex items-center justify-center gap-2">
              {quote.source ? <span className="text-muted-text">{quote.source}</span> : null}
              {quote.isStale ? (
                <span className="rounded bg-warning/10 px-1.5 py-0.5 text-warning" title={text.staleTip}>
                  {text.stale}
                </span>
              ) : null}
            </div>
          </div>

          <div className="space-y-1">
            {(quote.bidPrices || []).map((price, index) => (
              <div key={`bid-${index}`} className="grid grid-cols-[36px_1fr_1fr] gap-x-2 rounded bg-surface/50 px-2 py-1 text-xs">
                <span className="text-[#e5484d]">{text.bid}{index + 1}</span>
                <span className="text-right font-mono text-[#e5484d]">{formatNumber(price)}</span>
                <span className="text-right font-mono text-secondary-text">{formatVolume(quote.bidVolumes?.[index])}</span>
              </div>
            ))}
          </div>
        </div>
      ) : null}
    </section>
  );
};
