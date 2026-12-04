import type React from 'react';
import type { ReportLanguage, SixDimensionScore } from '../../types/analysis';

interface SixDimensionPanelProps {
  data?: SixDimensionScore | null;
  language: ReportLanguage;
}

const DIMENSION_KEYS = ['tech', 'fund', 'news', 'basic', 'industry', 'risk'] as const;

const LABELS: Record<ReportLanguage, Record<string, string>> = {
  zh: {
    title: '六维确定性评分',
    neutral: '工具化评分 · 无数据维度按中性 50 处理，不构成投资建议',
    source: '规则版本',
    evidence: '证据条数',
    updated: '计算时间',
    tech: '技术面',
    fund: '资金面',
    news: '消息面',
    basic: '基本面',
    industry: '行业面',
    risk: '风险面',
  },
  en: {
    title: 'Deterministic six-dimension score',
    neutral: 'Tool score · uncovered dimensions stay neutral at 50; not investment advice',
    source: 'Rule version',
    evidence: 'Evidence items',
    updated: 'Computed at',
    tech: 'Technical',
    fund: 'Capital flow',
    news: 'News',
    basic: 'Fundamentals',
    industry: 'Industry',
    risk: 'Risk',
  },
  ko: {
    title: '결정적 6차원 점수',
    neutral: '도구 점수 · 데이터 없는 항목은 중립 50으로 처리하며 투자 조언이 아닙니다',
    source: '규칙 버전',
    evidence: '증거 수',
    updated: '계산 시각',
    tech: '기술',
    fund: '자금',
    news: '뉴스',
    basic: '기본',
    industry: '산업',
    risk: '위험',
  },
};

export const SixDimensionPanel: React.FC<SixDimensionPanelProps> = ({ data, language }) => {
  if (!data) return null;
  const text = LABELS[language] || LABELS.zh;
  const evidenceCount = data.evidence?.length ?? 0;

  return (
    <section className="rounded-xl border border-subtle bg-elevated/40 p-4">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-foreground">{text.title}</h3>
        <div className="text-xs text-secondary-text">
          <span className="mr-3">{text.source}: {data.source}</span>
          <span className="mr-3">{text.evidence}: {evidenceCount}</span>
          <span>{text.updated}: {data.computedAt}</span>
        </div>
      </div>

      <div className="mb-4 flex items-center gap-3">
        <div className="text-3xl font-semibold text-cyan">{Number(data.score).toFixed(1)}</div>
        <div className="h-2 flex-1 overflow-hidden rounded-full bg-subtle">
          <div
            className="h-full rounded-full bg-gradient-to-r from-cyan/60 to-cyan"
            style={{ width: `${Math.max(0, Math.min(100, Number(data.score) || 0))}%` }}
          />
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {DIMENSION_KEYS.map((key) => {
          const item = data[key];
          const score = Number(item?.score ?? 50);
          return (
            <div key={key} className="rounded-lg border border-subtle/70 bg-surface/50 p-3">
              <div className="mb-1 flex items-center justify-between text-xs">
                <span className="text-secondary-text">{text[key]}</span>
                <span className="font-mono text-foreground">{score.toFixed(0)}</span>
              </div>
              <div className="h-1.5 overflow-hidden rounded-full bg-subtle">
                <div
                  className="h-full rounded-full bg-primary/70"
                  style={{ width: `${Math.max(0, Math.min(100, score))}%` }}
                />
              </div>
              <p className="mt-1 text-[11px] text-muted-text">
                {item?.evidence?.length ?? 0} {text.evidence}
              </p>
            </div>
          );
        })}
      </div>

      <p className="mt-3 text-xs text-muted-text">{text.neutral}</p>
    </section>
  );
};
