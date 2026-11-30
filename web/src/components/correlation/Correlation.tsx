import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { scaleLinear } from 'd3-scale';
import { api } from '@/api/client';
import type { CorrelateOption, CorrelatePattern, Correlation as Data } from '@/api/types';
import { ErrorState, Skeleton } from '@/components/ui';
import { valueDomain } from '@/components/charts/scales';
import { fmtNum } from '@/lib/format';
import { useElementWidth } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import './Correlation.css';

const PATTERN: Record<CorrelatePattern, string> = {
  few: 'Only {n} pairs: too few to say whether these move together.',
  flat: 'One of them didn’t change, so there’s nothing to compare.',
  none: 'No clear pattern: they don’t seem to move together.',
  up: 'When one was higher, the other tended to be higher too.',
  up_strong: 'When one was higher, the other was mostly higher too.',
  down: 'When one was higher, the other tended to be lower.',
  down_strong: 'When one was higher, the other was mostly lower.',
};

const M = { top: 12, right: 16, bottom: 44, left: 56 };

/**
 * Two readings against each other, a lab marker or a body reading on each axis, with what the pattern is in words and
 * what it can't show. `x` and `y` are where it starts, such as the two markers being compared.
 */
export function Correlation({ pid, x: x0, y: y0 }: { pid: string; x?: string; y?: string }) {
  const { t } = useI18n();
  const opts = useQuery({ queryKey: ['correlate-options', pid], queryFn: () => api.get<{ options: CorrelateOption[]; caution: string }>(`/people/${pid}/correlate/options`) });
  const options = opts.data?.options ?? [];
  const [x, setX] = useState(x0 ?? '');
  const [y, setY] = useState(y0 ?? '');
  const has = (k: string) => options.some((o) => o.key === k);
  const xk = (has(x) ? x : '') || options[0]?.key || '';
  const yk = (has(y) && y !== xk ? y : '') || options.find((o) => o.key !== xk)?.key || '';
  const q = useQuery({
    queryKey: ['correlate', pid, xk, yk],
    queryFn: () => api.get<Data>(`/people/${pid}/correlate?x=${encodeURIComponent(xk)}&y=${encodeURIComponent(yk)}`),
    enabled: !!xk && !!yk && xk !== yk,
  });

  const choose = (label: string, value: string, set: (v: string) => void, other: string) => (
    <label className="field cor-pick">
      <span className="label">{label}</span>
      <select className="input" value={value} onChange={(e) => set(e.target.value)}>
        {['lab', 'vital'].map((kind) => {
          const these = options.filter((o) => o.kind === kind);
          return these.length ? (
            <optgroup key={kind} label={kind === 'lab' ? t('Lab tests') : t('Body readings')}>
              {these.map((o) => (
                <option key={o.key} value={o.key} disabled={o.key === other}>
                  {t(o.name)}
                </option>
              ))}
            </optgroup>
          ) : null;
        })}
      </select>
    </label>
  );

  return (
    <section className="card card-pad stack" aria-labelledby="cor-h">
      <div className="stack" style={{ gap: 2 }}>
        <h2 id="cor-h" className="cmp-title">
          {t('Against each other')}
        </h2>
        <p className="small muted">{t('Two readings on one chart, one across and one up, each dot a day they were both measured.')}</p>
      </div>
      {opts.isLoading ? (
        <Skeleton h={60} />
      ) : options.length < 2 ? (
        <p className="small">{t('This needs two kinds of reading with at least three values each. Add more and come back.')}</p>
      ) : (
        <>
          <div className="row-wrap cor-picks">
            {choose(t('Across'), xk, setX, yk)}
            {choose(t('Up'), yk, setY, xk)}
          </div>
          {q.error ? (
            <ErrorState error={q.error} retry={() => q.refetch()} />
          ) : !q.data ? (
            <Skeleton h={260} />
          ) : (
            <>
              <p className="cor-words" role="status">
                {t(PATTERN[q.data.pattern], { n: q.data.n })}
              </p>
              {q.data.n > 0 && <Scatter d={q.data} />}
              <p className="xs muted">
                {q.data.rho != null
                  ? t('{n} pairs. Spearman’s rank correlation: {rho} (−1 to 1; 0 is no pattern).', { n: q.data.n, rho: fmtNum(q.data.rho, 2) })
                  : t('{n} pairs.', { n: q.data.n })}
                {q.data.near_days > 0 && ` ${t('A lab test is paired with the nearest reading within {days} days.', { days: q.data.near_days })}`}
              </p>
              {q.data.n > 0 && <PairTable d={q.data} />}
            </>
          )}
          <p className="small muted cor-caution">{t(opts.data?.caution ?? '')}</p>
        </>
      )}
    </section>
  );
}

function Scatter({ d }: { d: Data }) {
  const { t, date } = useI18n();
  const [ref, width] = useElementWidth<HTMLDivElement>(600);
  const [hover, setHover] = useState<number | null>(null);
  const height = 300;
  const iw = Math.max(80, width - M.left - M.right);
  const ih = height - M.top - M.bottom;
  const { x, y } = useMemo(
    () => ({
      x: scaleLinear().domain(valueDomain(d.pairs.map((p) => p.x), [], 0.08)).range([0, iw]).nice(),
      y: scaleLinear().domain(valueDomain(d.pairs.map((p) => p.y), [], 0.08)).range([ih, 0]).nice(),
    }),
    [d.pairs, iw, ih],
  );
  const label = (s: { name: string; unit: string | null }) => `${t(s.name)}${s.unit ? ` (${s.unit})` : ''}`;
  const p = hover != null ? d.pairs[hover] : null;
  return (
    <div className="cor-chart" ref={ref}>
      <svg width={width} height={height} role="img" aria-label={t('{y} against {x}, {n} pairs', { x: t(d.x.name), y: t(d.y.name), n: d.n })}>
        <g transform={`translate(${M.left},${M.top})`}>
          {y.ticks(5).map((v) => (
            <g key={`y${v}`}>
              <line x1={0} x2={iw} y1={y(v)} y2={y(v)} className="c-grid" />
              <text x={-8} y={y(v)} dy="0.32em" textAnchor="end" className="c-tick">
                {fmtNum(v)}
              </text>
            </g>
          ))}
          {x.ticks(Math.max(2, Math.floor(iw / 90))).map((v) => (
            <g key={`x${v}`} transform={`translate(${x(v)},${ih})`}>
              <line y1={0} y2={5} className="c-axis" />
              <text y={18} textAnchor="middle" className="c-tick">
                {fmtNum(v)}
              </text>
            </g>
          ))}
          <line x1={0} x2={iw} y1={ih} y2={ih} className="c-axis" />
          <line x1={0} x2={0} y1={0} y2={ih} className="c-axis" />
          <text x={iw / 2} y={ih + 38} textAnchor="middle" className="c-tick cor-axis-name">
            {label(d.x)}
          </text>
          <text transform={`translate(${-44},${ih / 2}) rotate(-90)`} textAnchor="middle" className="c-tick cor-axis-name">
            {label(d.y)}
          </text>
          {d.pairs.map((pt, i) => (
            <g
              key={pt.date + i}
              className="c-pt-g"
              tabIndex={0}
              aria-label={t('{x} and {y} on {date}', { x: `${fmtNum(pt.x)} ${d.x.unit ?? ''}`.trim(), y: `${fmtNum(pt.y)} ${d.y.unit ?? ''}`.trim(), date: date(pt.date) })}
              onPointerEnter={() => setHover(i)}
              onPointerLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
            >
              <circle cx={x(pt.x)} cy={y(pt.y)} r={14} className="c-hit" />
              <circle cx={x(pt.x)} cy={y(pt.y)} r={hover === i ? 6 : 4.5} className="cor-dot" />
            </g>
          ))}
        </g>
      </svg>
      {p && (
        <div className="chart-tip" style={{ left: Math.min(M.left + x(p.x) + 14, width - 200), top: Math.max(0, M.top + y(p.y) - 30) }} role="status">
          <div className="small">
            <strong>{t(d.x.name)}</strong>: {fmtNum(p.x)} {d.x.unit}
          </div>
          <div className="small">
            <strong>{t(d.y.name)}</strong>: {fmtNum(p.y)} {d.y.unit}
          </div>
          <div className="xs muted">{p.other_date !== p.date ? `${date(p.date)} · ${date(p.other_date)}` : date(p.date)}</div>
        </div>
      )}
    </div>
  );
}

function PairTable({ d }: { d: Data }) {
  const { t, date } = useI18n();
  return (
    <details className="disclosure">
      <summary>{t('The pairs as a table')}</summary>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">{t('Date')}</th>
              <th scope="col">{t(d.x.name)}</th>
              <th scope="col">{t(d.y.name)}</th>
            </tr>
          </thead>
          <tbody>
            {d.pairs.map((p, i) => (
              <tr key={p.date + i}>
                <td>{p.other_date !== p.date ? `${date(p.date)} · ${date(p.other_date)}` : date(p.date)}</td>
                <td className="num">
                  {fmtNum(p.x)} <span className="unit">{d.x.unit}</span>
                </td>
                <td className="num">
                  {fmtNum(p.y)} <span className="unit">{d.y.unit}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
