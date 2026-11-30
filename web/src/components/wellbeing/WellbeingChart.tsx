import { useMemo, useState } from 'react';
import { line } from 'd3-shape';
import type { Wellbeing, WellbeingDay } from '@/api/types';
import { MedLane } from '@/components/charts/MedLane';
import { DAY, timeTicks, toDate, xScale, yScale } from '@/components/charts/scales';
import { fmtNum } from '@/lib/format';
import { useElementWidth } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';

export type Series = 'feeling' | 'energy' | 'sleep' | 'mood';
export const SERIES: { key: Series; label: string; color: string }[] = [
  { key: 'feeling', label: 'Feeling', color: 'var(--series-1)' },
  { key: 'energy', label: 'Energy', color: 'var(--series-2)' },
  { key: 'sleep', label: 'Sleep', color: 'var(--series-3)' },
  { key: 'mood', label: 'Mood', color: 'var(--series-4)' },
];
const WORD = ['', 'bad', 'not good', 'okay', 'good', 'great'];
const PAIN = ['none', 'mild', 'moderate', 'bad', 'severe'];
// The keys for these words in Hindi. "bad" means a score of 1 in one list and pain in the other, and a key has one translation, so each list keeps its own.
const WORD_KEY = ['', 'Bad', 'Not good', 'Okay', 'Good', 'Great'];
const PAIN_KEY = ['None', 'Mild', 'Moderate', 'bad', 'Severe'];
const M = { top: 14, right: 70, bottom: 6, left: 34 };
const LANE = 22;

/**
 * How someone has been, on the same time axis as their medicines and lab
 * tests: one line per score (1 bad to 5 good), a lane of symptom and pain
 * days, lab test days as ticks, and what a phone or watch recorded. Each line
 * is labelled at its end as well as in the legend; hovering shows the day.
 * Lines are 7-day averages, with each day's own rating as a faint dot.
 */
export function WellbeingChart({
  w,
  shown,
  wearable,
}: {
  w: Wellbeing;
  shown: Series[];
  wearable: 'none' | 'steps' | 'sleep';
}) {
  const [ref, width] = useElementWidth<HTMLDivElement>(720);
  const [hover, setHover] = useState<WellbeingDay | null>(null);
  const { t, lang, date } = useI18n();
  const word = (i: number) => (lang === 'hi' ? t(WORD_KEY[i] ?? '') : WORD[i]);
  const pain = (i: number) => (lang === 'hi' ? t(PAIN_KEY[i] ?? '') : PAIN[i]);
  const end = new Date();
  const dom: [Date, Date] = [new Date(end.getTime() - w.days * DAY), new Date(end.getTime() + DAY)];
  const iw = Math.max(160, width - M.left - M.right);
  const plotH = 170;
  const wear = wearable === 'none' ? [] : w.wearables[wearable];
  const lanes = 1 + (wear.length ? 1 : 0);
  const height = M.top + plotH + 12 + lanes * LANE + 22;
  const x = xScale(dom, [0, iw]);
  const y = yScale([0.6, 5.4], [plotH, 0]);
  const series = SERIES.filter((s) => shown.includes(s.key) && (s.key !== 'mood' || w.can_mood));
  const pts = (k: Series) => w.series.filter((d) => d[k] != null).map((d) => ({ t: toDate(d.day), v: d[k] as number }));
  // Daily ratings are whole numbers that jump about, so each line is the
  // average of the week up to that day; the days themselves are the dots.
  const avg7 = (p: { t: Date; v: number }[]) =>
    p.map((q) => {
      const wk = p.filter((r) => r.t <= q.t && q.t.getTime() - r.t.getTime() < 7 * DAY);
      return { t: q.t, v: wk.reduce((a, r) => a + r.v, 0) / wk.length };
    });
  const mk = line<{ t: Date; v: number }>()
    .x((p) => x(p.t))
    .y((p) => y(p.v));
  // Where each line's name goes: at its last point, nudged apart so close lines don't print over each other.
  const labelY = new Map<Series, number>();
  const ends = series
    .map((s) => ({ k: s.key, p: avg7(pts(s.key)) }))
    .filter((e) => e.p.length)
    .map((e) => ({ k: e.k, y: y(e.p[e.p.length - 1].v) }))
    .sort((a, b) => a.y - b.y);
  ends.forEach((e, i) => labelY.set(e.k, i ? Math.max(e.y, labelY.get(ends[i - 1].k)! + 13) : e.y));
  const wearMax = Math.max(1, ...wear.map((p) => p.value));
  const laneY = M.top + plotH + 12;
  const byDay = useMemo(() => new Map(w.series.map((d) => [d.day, d])), [w.series]);

  const pick = (clientX: number, left: number) => {
    const t = x.invert(clientX - left).getTime();
    let best: WellbeingDay | null = null;
    for (const d of w.series) if (!best || Math.abs(toDate(d.day).getTime() - t) < Math.abs(toDate(best.day).getTime() - t)) best = d;
    setHover(best && Math.abs(toDate(best.day).getTime() - t) < 4 * DAY ? best : null);
  };

  return (
    <div className="stack-sm">
      <div ref={ref} className="chart-box wb-chart" style={{ height }}>
        <svg width={width} height={height} role="img" aria-label={t('How it has been over {days} days: {n} days with a check-in', { days: w.days, n: w.series.length })} onPointerLeave={() => setHover(null)}>
          <g transform={`translate(${M.left},${M.top})`}>
            {[1, 3, 5].map((tick) => (
              <g key={tick}>
                <line x1={0} x2={iw} y1={y(tick)} y2={y(tick)} className="c-grid" />
                <text x={-8} y={y(tick)} dy="0.32em" textAnchor="end" className="c-tick">
                  {tick}
                </text>
              </g>
            ))}
            <text x={-8} y={y(5) - 10} textAnchor="end" className="c-tick">
              {t('good')}
            </text>
            {w.lab_days.map((d) => (
              <path key={d} d={`M${x(toDate(d))},${plotH} l-4,6 h8 z`} className="wb-lab" aria-hidden="true" />
            ))}
            {series.map((s) => {
              const p = pts(s.key);
              const smooth = avg7(p);
              const last = smooth[smooth.length - 1];
              return (
                <g key={s.key}>
                  {p.map((q) => (
                    <circle key={q.t.getTime()} cx={x(q.t)} cy={y(q.v)} r={p.length > 40 ? 2 : 3} fill={s.color} className="wb-day" />
                  ))}
                  {p.length > 1 && <path d={mk(smooth) ?? ''} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />}
                  {last && (
                    <text x={x(last.t) + 8} y={labelY.get(s.key)} dy="0.32em" className="wb-label">
                      {t(s.label)}
                    </text>
                  )}
                </g>
              );
            })}
            {hover && <line x1={x(toDate(hover.day))} x2={x(toDate(hover.day))} y1={0} y2={plotH + 12 + lanes * LANE} className="wb-cross" />}
          </g>
          <g transform={`translate(${M.left},${laneY})`}>
            <text x={-M.left} y={-4} className="c-tick">
              {t('symptoms')}
            </text>
            {w.series
              .filter((d) => d.symptoms.length || (d.pain ?? 0) > 0)
              .map((d) => (
                <circle key={d.day} cx={x(toDate(d.day))} cy={LANE / 2} r={3 + Math.min(4, d.symptoms.length + (d.pain ?? 0))} className="wb-sym" />
              ))}
            {wear.length > 0 && (
              <g transform={`translate(0,${LANE})`}>
                <text x={-8} y={LANE / 2} dy="0.32em" textAnchor="end" className="c-tick">
                  {wearable === 'steps' ? t('steps') : t('sleep h')}
                </text>
                {wear.map((p) => {
                  const h = Math.max(1, (p.value / wearMax) * (LANE - 4));
                  return <rect key={p.day} x={x(toDate(p.day)) - 1.5} y={LANE - 2 - h} width={3} height={h} rx={1} className="wb-wear" />;
                })}
              </g>
            )}
            {timeTicks(dom, iw).map((tick) => (
              <text key={tick.date.getTime()} x={x(tick.date)} y={lanes * LANE + 16} textAnchor="middle" className="c-tick">
                {tick.label}
              </text>
            ))}
          </g>
          <rect
            x={M.left}
            y={0}
            width={iw}
            height={height}
            className="c-catch"
            onPointerMove={(e) => pick(e.clientX, (e.currentTarget as SVGRectElement).getBoundingClientRect().left)}
          />
        </svg>
        {hover && (
          <div className="chart-tip" style={tipPos(M.left + x(toDate(hover.day)), width)}>
            <strong>{date(hover.day)}</strong>
            {series.map((s) =>
              hover[s.key] != null ? (
                <div key={s.key} className="small row" style={{ gap: 6 }}>
                  <span className="wb-swatch" style={{ background: s.color }} aria-hidden="true" />
                  {t(s.label)}: {fmtNum(hover[s.key] as number)} ({word(Math.round(hover[s.key] as number))})
                </div>
              ) : null,
            )}
            {hover.pain != null && <div className="small">{t('Pain: {level}', { level: pain(hover.pain) })}</div>}
            {hover.symptoms.length > 0 && <div className="small">{hover.symptoms.map((x) => t(x)).join(', ')}</div>}
            {w.lab_days.includes(hover.day) && <div className="xs muted">{t('Lab test that day')}</div>}
            {wear.find((p) => p.day === hover.day) && (
              <div className="xs muted">
                {wearable === 'steps'
                  ? t('{n} steps', { n: fmtNum(wear.find((p) => p.day === hover.day)!.value) })
                  : t('{n} h sleep', { n: wear.find((p) => p.day === hover.day)!.value })}
              </div>
            )}
          </div>
        )}
      </div>
      {w.medications.some((m) => m.started_on) && (
        <MedLane meds={w.medications} domain={dom} width={width} margin={{ left: M.left, right: M.right }} compact />
      )}
      {!byDay.size && <p className="small muted">{t('Check-ins will draw here, next to medicines and lab tests.')}</p>}
    </div>
  );
}

function tipPos(left: number, width: number): React.CSSProperties {
  const flip = left > width - 220;
  return { left: flip ? undefined : left + 12, right: flip ? width - left + 12 : undefined, top: 0 };
}
