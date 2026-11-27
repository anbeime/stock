// 通达信「交易区间」策略回测面板（用户口径：出价格位置即买入）
// 默认只跑「交易区间」分支；DAFEN 四分支全集作为对照可选。
// 卖点为回测设定，非原公式内容，页面显式披露。
import { useCallback, useState } from 'react';
import { Play, AlertTriangle } from 'lucide-react';
import { InlineAlert } from '../common';
import { quantApi } from '../../api/quant';
import type { DafenBacktestResponse } from '../../types/quant';

const pct = (v: number | null | undefined) =>
  v == null ? '—' : `${(v * 100).toFixed(2)}%`;

function EquityLine({ values }: { values: number[] }) {
  if (!values.length) return null;
  const w = 720;
  const h = 132;
  const pad = 6;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = hi - lo || 1;
  const pts = values.map((v, i) => {
    const x = pad + (i / Math.max(1, values.length - 1)) * (w - 2 * pad);
    const y = h - pad - ((v - lo) / span) * (h - 2 * pad);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const last = values[values.length - 1];
  const color = last >= 1 ? '#f87171' : '#34d399'; // A 股口径：涨红跌绿
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="mt-3 w-full" role="img" aria-label="回测权益曲线">
      <line x1={pad} y1={h - pad} x2={w - pad} y2={h - pad} stroke="currentColor" strokeOpacity="0.18" />
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.8" strokeLinejoin="round" />
    </svg>
  );
}

export function DafenBacktestPanel() {
  const [codes, setCodes] = useState('');
  const [start, setStart] = useState('2023-01-01');
  const [end, setEnd] = useState('');
  const [holdDays, setHoldDays] = useState(10);
  const [stop, setStop] = useState(-8);
  const [exitMode, setExitMode] = useState<'roll' | 'fixed'>('fixed');
  type SignalMode = 'trade' | 'fen5' | 'cx' | 'yinhe' | 'zqgl' | 'dafen';
  const [signalMode, setSignalMode] = useState<SignalMode>('trade');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<DafenBacktestResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const run = useCallback(async () => {
    setRunning(true);
    setError(null);
    try {
      const list = codes.split(/[,，\s]+/).map((x) => x.trim()).filter(Boolean);
      if (list.length && list.some((x) => !/^\d{6}$/.test(x))) {
        throw new Error('股票代码须为 6 位数字，多个用逗号分隔');
      }
      const res = await quantApi.runDafenBacktest({
        codes: list.length ? list : undefined,
        start: start || undefined,
        end: end || undefined,
        hold_days: holdDays,
        stop: stop / 100,
        exit_mode: exitMode,
        signal_mode: signalMode,
      });
      setResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : '回测失败');
      setResult(null);
    } finally {
      setRunning(false);
    }
  }, [codes, start, end, holdDays, stop, exitMode, signalMode]);

  const m = result?.metrics;
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-subtle bg-elevated/40 p-3">
        <p className="text-xs leading-5 text-secondary-text">
          买入信号 = 公式的 <code className="font-mono text-cyan">交易区间</code> 单独分支（用户口径：出价格位置即买入）。
          原句 <code className="font-mono text-cyan">DRAWTEXT(交易区间 OR 银河 OR ZQGL OR FEN&gt;=5, L-0.12, 价格)</code>
          的其余分支（银河·FEN&gt;=5 / 银河·CX 共振 / ZQGL 强突）均可在下方单独回测，也可切到 DAFEN 全集做对照。
          <span className="text-amber-400"> 卖出规则、成本与止损是回测设定，不属于原公式。</span>
        </p>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="text-xs text-secondary-text">
          股票代码（逗号分隔，留空=本地全池）
          <input value={codes} onChange={(e) => setCodes(e.target.value)} placeholder="如 600519,000858"
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 font-mono text-sm text-foreground outline-none focus:border-accent" />
        </label>
        <label className="text-xs text-secondary-text">
          起始日
          <input type="date" value={start} onChange={(e) => setStart(e.target.value)}
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-accent" />
        </label>
        <label className="text-xs text-secondary-text">
          结束日
          <input type="date" value={end} onChange={(e) => setEnd(e.target.value)}
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-accent" />
        </label>
        <label className="text-xs text-secondary-text">
          最长持有（交易日）
          <input type="number" min={1} max={120} value={holdDays} onChange={(e) => setHoldDays(Number(e.target.value) || 10)}
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-accent" />
        </label>
        <label className="text-xs text-secondary-text">
          止损 %
          <input type="number" min={-50} max={-1} step={0.5} value={stop} onChange={(e) => setStop(Number(e.target.value) || -8)}
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-accent" />
        </label>
        <label className="text-xs text-secondary-text">
          退出方式
          <select value={exitMode} onChange={(e) => setExitMode(e.target.value as 'roll' | 'fixed')}
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-accent">
            <option value="fixed">仅止损 / 到期（卖点非公式内容）</option>
            <option value="roll">加动能连降 2 日离场</option>
          </select>
        </label>
        <label className="text-xs text-secondary-text">
          买点口径
          <select value={signalMode} onChange={(e) => setSignalMode(e.target.value as SignalMode)}
            className="mt-1 w-full rounded-lg border border-subtle bg-background px-3 py-1.5 text-sm text-foreground outline-none focus:border-accent">
            <option value="trade">仅「交易区间」（出价格位置）</option>
            <option value="fen5">仅「银河·FEN&gt;=5 打分」</option>
            <option value="cx">仅「银河·CX 量价共振」</option>
            <option value="yinhe">银河整体（FEN&gt;=5 | CX）</option>
            <option value="zqgl">仅「ZQGL 强突」</option>
            <option value="dafen">DAFEN 四分支并集（对照）</option>
          </select>
        </label>
        <div className="flex items-end">
          <button type="button" onClick={() => void run()} disabled={running}
            className="btn-primary inline-flex items-center gap-2">
            <Play className={running ? 'h-4 w-4 animate-pulse' : 'h-4 w-4'} />
            {running ? '回测中…' : '运行回测'}
          </button>
        </div>
      </div>

      {error ? <InlineAlert variant="danger" title="回测失败" message={error} /> : null}

      {result && m ? (
        <>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
            {[
              ['交易笔数', m.n, 'text-foreground'],
              ['胜率', pct(m.win_rate), 'text-foreground'],
              ['盈亏比 PF', m.profit_factor == null ? '—' : m.profit_factor.toFixed(3), m.profit_factor && m.profit_factor >= 1 ? 'text-rose-400' : 'text-emerald-400'],
              ['篮子累计', pct(m.basket_return), m.basket_return >= 0 ? 'text-rose-400' : 'text-emerald-400'],
              ['夏普', m.sharpe.toFixed(3), 'text-foreground'],
              ['最大回撤', pct(m.max_drawdown), 'text-emerald-400'],
            ].map(([label, value, cls]) => (
              <div key={String(label)} className="rounded-xl border border-border/60 bg-elevated/40 px-4 py-3">
                <p className="text-xs text-secondary-text">{label}</p>
                <p className={`mt-1 text-xl font-semibold ${cls}`}>{value}</p>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-subtle bg-card/50 p-3">
            <p className="text-xs text-secondary-text">
              口径 {result.strategy}（signal_mode={result.params.signal_mode}）·
              窗口 {result.window.start} ~ {result.window.end} · {result.window.trading_days} 交易日 ·
              股票池 {result.universe} 只 · 信号日收盘买入 / T+1 ·
              买佣 {(result.params.buy_commission * 100).toFixed(2)}% / 卖佣 {(result.params.sell_commission * 100).toFixed(2)}% /
              印花 {(result.params.stamp * 100).toFixed(2)}%
            </p>
            <EquityLine values={result.equity} />
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <div className="rounded-xl border border-subtle bg-elevated/40 p-3">
              <p className="text-sm font-medium text-foreground">退出原因</p>
              <div className="mt-2 flex flex-wrap gap-2 text-xs text-secondary-text">
                {Object.entries(m.by_reason).map(([k, v]) => (
                  <span key={k} className="rounded-lg border border-subtle px-2 py-1">{k}: {v}</span>
                ))}
              </div>
              <p className="mt-3 text-sm font-medium text-foreground">买点分支（股·日）</p>
              <div className="mt-2 flex flex-wrap gap-2 text-xs text-secondary-text">
                {Object.entries(m.by_branch_signals).map(([k, v]) => (
                  <span key={k} className="rounded-lg border border-subtle px-2 py-1">{k}: {v}</span>
                ))}
              </div>
            </div>
            <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3">
              <p className="flex items-center gap-2 text-sm font-medium text-amber-400">
                <AlertTriangle className="h-4 w-4" /> 复现边界（必读）
              </p>
              <ul className="mt-2 space-y-1 text-xs leading-5 text-secondary-text">
                {result.limitations.map((s) => <li key={s}>· {s}</li>)}
              </ul>
              <p className="mt-2 text-xs text-tertiary-text">{result.data_note}</p>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-subtle">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase text-muted-text">
                  <th className="px-3 py-2">代码</th><th className="px-3 py-2">买入日</th>
                  <th className="px-3 py-2">卖出日</th><th className="px-3 py-2 text-right">买入价</th>
                  <th className="px-3 py-2 text-right">卖出价</th><th className="px-3 py-2 text-right">净收益</th>
                  <th className="px-3 py-2 text-right">持有</th><th className="px-3 py-2">原因</th>
                </tr>
              </thead>
              <tbody>
                {result.trades.slice(0, 12).map((t, i) => (
                  <tr key={`${t.code}-${t.entry_date}-${i}`} className="border-t border-subtle/60">
                    <td className="px-3 py-1.5 font-mono text-cyan">{t.code}</td>
                    <td className="px-3 py-1.5">{t.entry_date}</td>
                    <td className="px-3 py-1.5">{t.exit_date}</td>
                    <td className="px-3 py-1.5 text-right">{t.entry}</td>
                    <td className="px-3 py-1.5 text-right">{t.exit}</td>
                    <td className={`px-3 py-1.5 text-right ${t.net_ret >= 0 ? 'text-rose-400' : 'text-emerald-400'}`}>{pct(t.net_ret)}</td>
                    <td className="px-3 py-1.5 text-right">{t.hold}</td>
                    <td className="px-3 py-1.5">{t.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {result.trades.length === 0 ? <p className="p-3 text-sm text-secondary-text">该窗口无买入信号</p> : null}
          </div>
        </>
      ) : null}
    </div>
  );
}
