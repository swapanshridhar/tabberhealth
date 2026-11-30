import type { ExerciseWeek } from '@/api/types';
import { fmtNum, parseDate } from '@/lib/format';
import { useElementWidth } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { yScale } from './scales';

const M = { top: 18, right: 8, bottom: 26, left: 36 };
const DOW = { en: new Intl.DateTimeFormat(undefined, { weekday: 'short' }), hi: new Intl.DateTimeFormat('hi-IN', { weekday: 'short' }) };
const DOW_LONG = { en: new Intl.DateTimeFormat(undefined, { weekday: 'long' }), hi: new Intl.DateTimeFormat('hi-IN', { weekday: 'long' }) };

/** Minutes of exercise on each day of one week, Monday first. Only what was logged: no target line. */
export function WeekBars({ week, height = 180 }: { week: ExerciseWeek; height?: number }) {
  const [ref, width] = useElementWidth<HTMLDivElement>(520);
  const { t, lang } = useI18n();
  const dow = DOW[lang];
  const dowLong = DOW_LONG[lang];
  const iw = Math.max(140, width - M.left - M.right);
  const ih = height - M.top - M.bottom;
  const most = Math.max(...week.days.map((d) => d.minutes), 0);
  const y = yScale([0, most > 0 ? most * 1.15 : 60], [ih, 0]);
  const slot = iw / 7;
  const bw = Math.min(36, slot * 0.6);
  const days = week.days.map((d) => ({ ...d, date: parseDate(d.day) ?? new Date() }));
  const said = days.map((d) => `${dowLong.format(d.date)} ${d.minutes}`).join(', ');
  return (
    <div ref={ref} className="chart-box" style={{ height }}>
      <svg width={width} height={height} role="img" aria-label={t('Minutes of exercise each day: {days}', { days: said })}>
        <g transform={`translate(${M.left},${M.top})`}>
          {y.ticks(3).map((tick) => (
            <g key={tick}>
              <line x1={0} x2={iw} y1={y(tick)} y2={y(tick)} className="c-grid" />
              <text x={-8} y={y(tick)} dy="0.32em" textAnchor="end" className="c-tick">
                {fmtNum(tick)}
              </text>
            </g>
          ))}
          <line x1={0} x2={iw} y1={ih} y2={ih} className="c-axis" />
          {days.map((d, i) => {
            const cx = slot * i + slot / 2;
            return (
              <g key={d.day}>
                {d.minutes > 0 && (
                  <>
                    <rect x={cx - bw / 2} y={y(d.minutes)} width={bw} height={Math.max(2, ih - y(d.minutes))} rx={3} className="c-bar">
                      <title>{t('{day}: {n} minutes', { day: dowLong.format(d.date), n: d.minutes })}</title>
                    </rect>
                    <text x={cx} y={y(d.minutes) - 5} textAnchor="middle" className="c-tick">
                      {d.minutes}
                    </text>
                  </>
                )}
                <text x={cx} y={ih + 18} textAnchor="middle" className="c-tick">
                  {dow.format(d.date)}
                </text>
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}
