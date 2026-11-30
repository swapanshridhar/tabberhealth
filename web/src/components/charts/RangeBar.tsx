import type { Flag } from '@/api/types';
import { fmtNum, rangeText } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { statusInfo } from '@/lib/status';

/** rangeText in the reader's language: "under 5", "over 2" and "no range" carry words. */
export function rangeWords(t: (text: string, vars?: Record<string, string | number>) => string, low: number | null | undefined, high: number | null | undefined): string {
  const lo = low ?? null;
  const hi = high ?? null;
  if (lo !== null && hi !== null) return rangeText(lo, hi);
  if (hi !== null) return t('under {n}', { n: fmtNum(hi) });
  if (lo !== null) return t('over {n}', { n: fmtNum(lo) });
  return t('no range');
}

/**
 * Position in range: the value placed on its own low · normal · high bar.
 * Answers "how did this test go?" at a glance.
 */
export function RangeBar({
  value,
  low,
  high,
  flag,
  width = 140,
  height = 16,
  unit,
}: {
  value: number | null;
  low: number | null;
  high: number | null;
  flag?: Flag | null;
  width?: number;
  height?: number;
  unit?: string | null;
}) {
  const { t } = useI18n();
  if (value == null || (low == null && high == null)) {
    return <span className="xs muted">{t('no range')}</span>;
  }
  // the normal zone takes the middle 50%; the outer zones scale to fit the value
  let lo = low ?? 0;
  let hi = high ?? lo * 2 + 1;
  if (low == null) lo = Math.min(0, value);
  const span = hi - lo || 1;
  const min = Math.min(lo - span * 0.5, value - span * 0.08);
  const max = Math.max(hi + span * 0.5, value + span * 0.08);
  const sx = (v: number) => ((v - min) / (max - min)) * width;
  const s = statusInfo(flag ?? null, value, { low, high });
  const cx = Math.max(5, Math.min(width - 5, sx(value)));
  const mid = height / 2;
  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      aria-label={t('{value} {unit}, range {range}: {status}', { value: fmtNum(value), unit: unit ?? '', range: rangeWords(t, low, high), status: t(s.word) })}
      className="range-bar"
    >
      <rect x={0} y={mid - 3} width={width} height={6} rx={3} className="rb-track" />
      <rect x={low != null ? sx(lo) : 0} y={mid - 3} width={Math.max(2, (high != null ? sx(hi) : width) - (low != null ? sx(lo) : 0))} height={6} rx={3} className="rb-normal" />
      <circle cx={cx} cy={mid} r={5} className={`rb-dot t-${s.tone}`} />
    </svg>
  );
}
