import { useMemo, useRef, useState, type PointerEvent as RPointerEvent } from 'react';
import { Link } from 'react-router-dom';
import { line } from 'd3-shape';
import type { Band, SeriesMed, SeriesPoint } from '@/api/types';
import { fmtNum } from '@/lib/format';
import { useElementWidth } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { statusInfo, trustMark } from '@/lib/status';
import { DAY, timeDomain, timeTicks, toDate, valueDomain, xScale, yScale } from './scales';
import { MedLane } from './MedLane';

export interface MarkerChartProps {
  pid: string;
  name: string;
  unit: string | null;
  points: SeriesPoint[];
  band: Band;
  target?: { low: number | null; high: number | null; note?: string | null } | null;
  meds?: SeriesMed[];
  /** visible time window; undefined = all data */
  domain?: [Date, Date] | null;
  /** compare-periods pin date (YYYY-MM-DD) */
  pivot?: string | null;
  pivotLabel?: string;
  height?: number;
  /** drag to zoom; null resets */
  onZoom?: (d: [Date, Date] | null) => void;
  compact?: boolean;
  /** draw against a shared x domain (small multiples) */
  sharedDomain?: [Date, Date];
  showLegend?: boolean;
}

/** Chart margins, exported so lanes drawn outside the chart line up with it. */
export const CHART_MARGIN = { top: 18, right: 16, bottom: 30, left: 48 };
const M = CHART_MARGIN;
const GAP_DAYS = 548; // 18 months without a test: draw a gap, not a line

type Pt = SeriesPoint & { d: Date };

export function MarkerChart({
  pid,
  name,
  unit,
  points,
  band,
  target,
  meds,
  domain,
  pivot,
  pivotLabel,
  height = 300,
  onZoom,
  compact,
  sharedDomain,
  showLegend = true,
}: MarkerChartProps) {
  const [ref, width] = useElementWidth<HTMLDivElement>(720);
  const [hover, setHover] = useState<string | null>(null);
  const [pinned, setPinned] = useState<string | null>(null);
  const [drag, setDrag] = useState<{ x0: number; x1: number } | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const { t, date } = useI18n();

  const all: Pt[] = useMemo(() => points.map((p) => ({ ...p, d: toDate(p.date) })), [points]);
  const dom: [Date, Date] = useMemo(() => {
    if (domain) return domain;
    if (sharedDomain) return sharedDomain;
    const ds = all.map((p) => p.d);
    if (pivot) ds.push(toDate(pivot));
    return timeDomain(ds);
  }, [domain, sharedDomain, all, pivot]);
  const visible = all.filter((p) => p.d >= dom[0] && p.d <= dom[1]);

  const iw = Math.max(120, width - M.left - M.right);
  const ih = height - M.top - M.bottom;
  const x = xScale(dom, [0, iw]);
  const y = yScale(
    valueDomain(
      (visible.length ? visible : all).map((p) => p.value),
      [band.low, band.high, target?.low, target?.high],
    ),
    [ih, 0],
  );
  const [ylo, yhi] = y.domain();
  const yTicks = y.ticks(compact ? 3 : 5);
  const xTicks = timeTicks(dom, iw);

  // reference band
  const hasBand = band.low != null || band.high != null;
  const bTop = band.high != null ? y(Math.min(band.high, yhi)) : 0;
  const bBot = band.low != null ? y(Math.max(band.low, ylo)) : ih;

  // line, broken at long gaps
  const segs: Pt[][] = [];
  for (const p of visible) {
    const cur = segs[segs.length - 1];
    if (!cur || p.d.getTime() - cur[cur.length - 1].d.getTime() > GAP_DAYS * DAY) segs.push([p]);
    else cur.push(p);
  }
  const mk = line<Pt>()
    .x((p) => x(p.d))
    .y((p) => y(p.value));

  // compare periods
  const pv = pivot ? toDate(pivot) : null;
  const pvx = pv ? Math.min(iw, Math.max(0, x(pv))) : null;
  const avg = (xs: Pt[]) => (xs.length ? xs.reduce((s, p) => s + p.value, 0) / xs.length : null);
  const before = pv ? avg(all.filter((p) => p.d < pv)) : null;
  const after = pv ? avg(all.filter((p) => p.d >= pv)) : null;

  const activeId = pinned ?? hover;
  const active = visible.find((p) => p.id === activeId) ?? null;

  const toLocalX = (e: RPointerEvent) => {
    const r = svgRef.current?.getBoundingClientRect();
    return r ? Math.min(iw, Math.max(0, e.clientX - r.left - M.left)) : 0;
  };

  const summary = useMemo(() => {
    if (!all.length) return t('{name}: no results yet', { name });
    const first = all[0];
    const last = all[all.length - 1];
    return t('{name} over time: {n} results from {from} ({first}) to {to} ({last} {unit}).', {
      name,
      n: all.length,
      from: date(first.date),
      first: fmtNum(first.value),
      to: date(last.date),
      last: fmtNum(last.value),
      unit: unit ?? '',
    });
  }, [all, name, unit, t, date]);

  return (
    <div className="marker-chart" ref={ref}>
      {showLegend && !compact && (
        <div className="chart-legend" aria-hidden="true">
          {hasBand && (
            <span>
              <span className="lg-band" /> {band.source === 'lab' ? t('Lab range') : t('Typical range')}
            </span>
          )}
          {target && (target.low != null || target.high != null) && (
            <span>
              <span className="lg-target" /> {t('Your target')}
            </span>
          )}
          {all.some((p) => p.flag != null) && <span>{t('○ in range · ◆ borderline · ▲▼ out of range')}</span>}
          {all.some((p) => p.flag == null) && <span>{t('◌ no range to compare with')}</span>}
          <span>{t('● confirmed · ◐ auto-checked')}</span>
        </div>
      )}
      <div className="chart-box" style={{ height }}>
        <svg
          ref={svgRef}
          width={width}
          height={height}
          role="img"
          aria-label={summary}
          onDoubleClick={() => onZoom?.(null)}
        >
          <g transform={`translate(${M.left},${M.top})`}>
            {/* before / after shading */}
            {pvx != null && (
              <>
                <rect x={0} y={0} width={pvx} height={ih} className="c-before" />
                <rect x={pvx} y={0} width={iw - pvx} height={ih} className="c-after" />
              </>
            )}
            {hasBand && bBot > bTop && <rect x={0} y={bTop} width={iw} height={bBot - bTop} className="c-band" />}
            {hasBand && band.high != null && band.high <= yhi && <line x1={0} x2={iw} y1={bTop} y2={bTop} className="c-band-edge" />}
            {hasBand && band.low != null && band.low >= ylo && <line x1={0} x2={iw} y1={bBot} y2={bBot} className="c-band-edge" />}

            {yTicks.map((tick) => (
              <g key={tick}>
                <line x1={0} x2={iw} y1={y(tick)} y2={y(tick)} className="c-grid" />
                <text x={-8} y={y(tick)} dy="0.32em" textAnchor="end" className="c-tick">
                  {fmtNum(tick)}
                </text>
              </g>
            ))}
            {xTicks.map((tick) => (
              <g key={tick.date.getTime()} transform={`translate(${x(tick.date)},${ih})`}>
                <line y1={0} y2={5} className="c-axis" />
                <text y={18} textAnchor="middle" className="c-tick">
                  {tick.label}
                </text>
              </g>
            ))}
            <line x1={0} x2={iw} y1={ih} y2={ih} className="c-axis" />

            {/* target */}
            {target?.high != null && target.high >= ylo && target.high <= yhi && (
              <line x1={0} x2={iw} y1={y(target.high)} y2={y(target.high)} className="c-target" />
            )}
            {target?.low != null && target.low >= ylo && target.low <= yhi && (
              <line x1={0} x2={iw} y1={y(target.low)} y2={y(target.low)} className="c-target" />
            )}

            {/* before / after averages and the pin */}
            {pvx != null && before != null && (
              <line x1={0} x2={pvx} y1={y(before)} y2={y(before)} className="c-avg" />
            )}
            {pvx != null && after != null && <line x1={pvx} x2={iw} y1={y(after)} y2={y(after)} className="c-avg" />}
            {pvx != null && (
              <g>
                <line x1={pvx} x2={pvx} y1={-6} y2={ih} className="c-pin" />
                {!compact && (
                  <text x={pvx + (pvx > iw * 0.7 ? -6 : 6)} y={6} textAnchor={pvx > iw * 0.7 ? 'end' : 'start'} className="c-pin-label">
                    {pivotLabel ?? t('Compare from {date}', { date: date(pivot) })}
                  </text>
                )}
              </g>
            )}

            {/* drag-to-zoom catcher, under the points */}
            {onZoom && (
              <rect
                x={0}
                y={0}
                width={iw}
                height={ih}
                className="c-catch"
                onPointerDown={(e) => {
                  (e.target as Element).setPointerCapture(e.pointerId);
                  const lx = toLocalX(e);
                  setDrag({ x0: lx, x1: lx });
                  setPinned(null);
                }}
                onPointerMove={(e) => drag && setDrag({ ...drag, x1: toLocalX(e) })}
                onPointerUp={() => {
                  if (drag && Math.abs(drag.x1 - drag.x0) > 12) {
                    const a = x.invert(Math.min(drag.x0, drag.x1));
                    const b = x.invert(Math.max(drag.x0, drag.x1));
                    onZoom([a, b]);
                  }
                  setDrag(null);
                }}
              />
            )}
            {drag && <rect x={Math.min(drag.x0, drag.x1)} y={0} width={Math.abs(drag.x1 - drag.x0)} height={ih} className="c-zoom" />}

            {segs.map((s, i) => {
              const d = mk(s);
              return d ? <path key={i} d={d} className="c-line" /> : null;
            })}
            {segs.slice(1).map((s, i) => {
              const prev = segs[i][segs[i].length - 1];
              return (
                <line
                  key={`g${i}`}
                  x1={x(prev.d)}
                  y1={y(prev.value)}
                  x2={x(s[0].d)}
                  y2={y(s[0].value)}
                  className="c-gap"
                />
              );
            })}

            {visible.map((p) => (
              <PointMark
                key={p.id}
                p={p}
                cx={x(p.d)}
                cy={y(p.value)}
                unit={unit}
                band={band}
                active={p.id === activeId}
                onEnter={() => setHover(p.id)}
                onLeave={() => setHover((h) => (h === p.id ? null : h))}
                onClick={() => setPinned((c) => (c === p.id ? null : p.id))}
              />
            ))}
          </g>
        </svg>
        {active && (
          <ChartTip
            pid={pid}
            p={active}
            unit={unit}
            band={band}
            left={M.left + x(active.d)}
            top={M.top + y(active.value)}
            width={width}
            onClose={() => {
              setPinned(null);
              setHover(null);
            }}
          />
        )}
      </div>
      {meds && meds.length > 0 && <MedLane meds={meds} domain={dom} width={width} margin={M} compact={compact} />}
      {onZoom && !compact && domain && (
        <p className="chart-hint">
          {t('Zoomed in.')}{' '}
          <button type="button" className="btn-link" onClick={() => onZoom(null)}>
            {t('Show all')}
          </button>
        </p>
      )}
    </div>
  );
}

function PointMark({
  p,
  cx,
  cy,
  unit,
  band,
  active,
  onEnter,
  onLeave,
  onClick,
}: {
  p: Pt;
  cx: number;
  cy: number;
  unit: string | null;
  band: Band;
  active: boolean;
  onEnter: () => void;
  onLeave: () => void;
  onClick: () => void;
}) {
  const { t, date } = useI18n();
  const s = statusInfo(p.flag, p.value, { low: p.ref_low ?? band.low, high: p.ref_high ?? band.high });
  const auto = p.status === 'auto';
  const r = active ? 6.5 : 5;
  let mark;
  if (s.tone === 'info') {
    mark = <circle cx={cx} cy={cy} r={r} className={`c-pt c-pt-none ${auto ? 'is-auto' : ''}`} />;
  } else if (s.tone === 'ok') {
    mark = <circle cx={cx} cy={cy} r={r} className={`c-pt c-pt-ok ${auto ? 'is-auto' : ''}`} />;
  } else if (s.tone === 'warn') {
    const k = r + 1;
    mark = <path d={`M${cx} ${cy - k}L${cx + k} ${cy}L${cx} ${cy + k}L${cx - k} ${cy}Z`} className={`c-pt c-pt-warn ${auto ? 'is-auto' : ''}`} />;
  } else {
    const k = r + 1.5;
    const up = s.sym === '▲';
    const d = up
      ? `M${cx} ${cy - k}L${cx + k} ${cy + k * 0.75}L${cx - k} ${cy + k * 0.75}Z`
      : `M${cx} ${cy + k}L${cx + k} ${cy - k * 0.75}L${cx - k} ${cy - k * 0.75}Z`;
    mark = <path d={d} className={`c-pt c-pt-out ${auto ? 'is-auto' : ''}`} />;
  }
  return (
    <g
      className="c-pt-g"
      tabIndex={0}
      role="button"
      aria-label={`${t('{value} {unit} on {date}', { value: fmtNum(p.value), unit: unit ?? '', date: date(p.date) })}, ${t(s.word)}${p.lab ? `, ${p.lab}` : ''}`}
      onPointerEnter={onEnter}
      onPointerLeave={onLeave}
      onFocus={onEnter}
      onBlur={onLeave}
      onClick={onClick}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onClick();
        }
      }}
    >
      <circle cx={cx} cy={cy} r={16} className="c-hit" />
      {active && <circle cx={cx} cy={cy} r={11} className="c-halo" />}
      {mark}
    </g>
  );
}

export function ChartTip({
  pid,
  p,
  unit,
  band,
  left,
  top,
  width,
  onClose,
}: {
  pid: string;
  p: SeriesPoint;
  unit: string | null;
  band: Band;
  left: number;
  top: number;
  width: number;
  onClose?: () => void;
}) {
  const { t, date } = useI18n();
  const s = statusInfo(p.flag, p.value, { low: p.ref_low ?? band.low, high: p.ref_high ?? band.high });
  const mark = trustMark(p.status);
  const flip = left > width - 220;
  const printedDiffers = p.printed.unit && unit && p.printed.unit !== unit;
  return (
    <div
      className="chart-tip"
      style={{ left: flip ? undefined : left + 14, right: flip ? width - left + 14 : undefined, top: Math.max(0, top - 20) }}
      role="dialog"
      aria-label={t('Result details')}
      onKeyDown={(e) => e.key === 'Escape' && onClose?.()}
    >
      <div className="row" style={{ gap: 8 }}>
        <strong className="num tip-value">
          {fmtNum(p.value)} <span className="unit">{unit}</span>
        </strong>
        <span className={`chip chip-${s.tone === 'info' ? 'outline' : s.tone}`}>
          {s.sym} {t(s.word)}
        </span>
      </div>
      {printedDiffers && (
        <div className="xs muted">
          {t('Printed as {value} {unit}', { value: fmtNum(p.printed.value), unit: p.printed.unit ?? '' })}
        </div>
      )}
      <div className="small">
        {date(p.date)}
        {p.lab ? ` · ${p.lab}` : ''}
      </div>
      <div className="xs muted">
        {mark.sym} {t(mark.word)}
      </div>
      {p.document_id && (
        <Link className="tip-link" to={`/p/${pid}/review/${p.document_id}?result=${p.id}`}>
          {t('Open the source page →')}
        </Link>
      )}
    </div>
  );
}
