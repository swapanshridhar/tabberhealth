import { useMemo, useState } from 'react';
import { line } from 'd3-shape';
import type { Vital } from '@/api/types';
import { fmtNum } from '@/lib/format';
import { useElementWidth } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { inUnit } from '@/lib/units';
import { DAY, rollingMean, rollingUsualRange, timeDomain, timeTicks, unbrokenRuns, valueDomain, xScale, yScale } from './scales';

const M = { top: 14, right: 16, bottom: 30, left: 44 };

function Axes({
  x,
  y,
  iw,
  ih,
  dom,
}: {
  x: ReturnType<typeof xScale>;
  y: ReturnType<typeof yScale>;
  iw: number;
  ih: number;
  dom: [Date, Date];
}) {
  return (
    <>
      {y.ticks(4).map((t) => (
        <g key={t}>
          <line x1={0} x2={iw} y1={y(t)} y2={y(t)} className="c-grid" />
          <text x={-8} y={y(t)} dy="0.32em" textAnchor="end" className="c-tick">
            {fmtNum(t)}
          </text>
        </g>
      ))}
      {timeTicks(dom, iw).map((t) => (
        <text key={t.date.getTime()} x={x(t.date)} y={ih + 18} textAnchor="middle" className="c-tick">
          {t.label}
        </text>
      ))}
      <line x1={0} x2={iw} y1={ih} y2={ih} className="c-axis" />
    </>
  );
}

function Tip({ left, top, width, children }: { left: number; top: number; width: number; children: React.ReactNode }) {
  const flip = left > width - 200;
  return (
    <div className="chart-tip" style={{ left: flip ? undefined : left + 12, right: flip ? width - left + 12 : undefined, top: Math.max(0, top - 16) }}>
      {children}
    </div>
  );
}

/**
 * A trend chart for daily readings: faint points, a rolling-mean line
 * (7 days for weight, 30 for heart rate), and an optional goal band. Give it
 * the whole history and `days` to show: the line and the usual range look back
 * past the left edge, so they don't change with the time range. Everything is
 * drawn in `unit`.
 */
export function TrendChart({
  vitals,
  unit,
  label,
  window = 7,
  baseline,
  goal,
  height = 240,
  days,
}: {
  vitals: Vital[];
  unit: string;
  label: string;
  window?: number;
  /** draw the person's usual range over the window ("unusual for you") */
  baseline?: boolean;
  goal?: { low: number | null; high: number | null } | null;
  height?: number;
  days?: number;
}) {
  const [ref, width] = useElementWidth<HTMLDivElement>(640);
  const [hover, setHover] = useState<number | null>(null);
  const { t, date, dateTime } = useI18n();
  const pts = useMemo(
    () =>
      vitals
        .flatMap((r) => {
          const v = inUnit(r.metric, r.value, r.unit, unit);
          if (v == null) return [];
          return [{ t: new Date(r.at).getTime(), v, at: r.at, entered: v !== r.value ? `${fmtNum(r.value)} ${r.unit}` : null }];
        })
        .sort((a, b) => a.t - b.t),
    [vitals, unit],
  );
  const since = days ? Date.now() - days * DAY : -Infinity;
  const shown = pts.filter((p) => p.t >= since);
  const trend = rollingMean(pts, window).filter((p) => p.t >= since);
  const usual = baseline ? rollingUsualRange(pts, window).filter((_, i) => pts[i].t >= since) : [];
  const dom = timeDomain(shown.map((p) => new Date(p.t)), 0.02, 14);
  const iw = Math.max(120, width - M.left - M.right);
  const ih = height - M.top - M.bottom;
  const x = xScale(dom, [0, iw]);
  const y = yScale(
    valueDomain(shown.map((p) => p.v), [goal?.low, goal?.high, ...usual.flatMap((r) => (r ? [r.lo, r.hi] : []))], 0.15),
    [ih, 0],
  );
  const mk = line<{ t: number; v: number }>()
    .x((p) => x(new Date(p.t)))
    .y((p) => y(p.v));
  const area = unbrokenRuns(usual)
    .map(
      (run) =>
        `M${run.map((r) => `${x(new Date(r.t))},${y(r.hi)}`).join('L')}L${[...run]
          .reverse()
          .map((r) => `${x(new Date(r.t))},${y(r.lo)}`)
          .join('L')}Z`,
    )
    .join('');
  const h = hover != null ? shown[hover] : null;
  const last = shown[shown.length - 1];
  return (
    <div ref={ref} className="chart-box" style={{ height }}>
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={
          last
            ? t('{label}: {n} readings, latest {value} {unit} on {date}', { label: t(label), n: shown.length, value: fmtNum(last.v), unit, date: date(last.at) })
            : t('{label}: {n} readings', { label: t(label), n: shown.length })
        }
        onPointerLeave={() => setHover(null)}
      >
        <g transform={`translate(${M.left},${M.top})`}>
          {goal && (goal.low != null || goal.high != null) && (
            <rect
              x={0}
              width={iw}
              y={goal.high != null ? y(goal.high) : 0}
              height={Math.max(0, (goal.low != null ? y(goal.low) : ih) - (goal.high != null ? y(goal.high) : 0))}
              className="c-band"
            />
          )}
          <Axes x={x} y={y} iw={iw} ih={ih} dom={dom} />
          {area && <path d={area} className="c-baseline" />}
          {shown.map((p, i) => (
            <circle key={i} cx={x(new Date(p.t))} cy={y(p.v)} r={hover === i ? 5 : 2.6} className="c-dot-faint" />
          ))}
          {trend.length > 1 && <path d={mk(trend) ?? ''} className="c-trend" />}
          <rect
            x={0}
            y={0}
            width={iw}
            height={ih}
            className="c-catch"
            onPointerMove={(e) => {
              const r = (e.currentTarget as SVGRectElement).getBoundingClientRect();
              const ms = x.invert(e.clientX - r.left).getTime();
              let best = 0;
              shown.forEach((p, i) => {
                if (Math.abs(p.t - ms) < Math.abs(shown[best].t - ms)) best = i;
              });
              setHover(shown.length ? best : null);
            }}
          />
        </g>
      </svg>
      {h && (
        <Tip left={M.left + x(new Date(h.t))} top={M.top + y(h.v)} width={width}>
          <strong className="num">
            {fmtNum(h.v)} <span className="unit">{unit}</span>
          </strong>
          <div className="small">{dateTime(h.at)}</div>
          {h.entered && <div className="xs muted">{t('Entered as {value}', { value: h.entered })}</div>}
          {trend[hover!] && <div className="xs muted">{t('{n}-day average {value} {unit}', { n: window, value: fmtNum(trend[hover!].v), unit })}</div>}
        </Tip>
      )}
    </div>
  );
}

/**
 * Blood pressure as range bars: one bar per reading from diastolic to
 * systolic, a usual-target band, and weekly average lines.
 */
export function BPChart({ vitals, height = 260, days }: { vitals: Vital[]; height?: number; days?: number }) {
  const [ref, width] = useElementWidth<HTMLDivElement>(640);
  const [hover, setHover] = useState<number | null>(null);
  const { t, dateTime } = useI18n();
  const pts = useMemo(
    () =>
      vitals
        .filter((v) => v.value2 != null)
        .map((v) => ({ t: new Date(v.at).getTime(), sys: v.value, dia: v.value2 as number, at: v.at }))
        .sort((a, b) => a.t - b.t),
    [vitals],
  );
  const shown = days ? pts.filter((p) => p.t >= Date.now() - days * DAY) : pts;
  const dom = timeDomain(shown.map((p) => new Date(p.t)), 0.03, 14);
  const iw = Math.max(120, width - M.left - M.right);
  const ih = height - M.top - M.bottom;
  const x = xScale(dom, [0, iw]);
  const y = yScale(valueDomain([...shown.map((p) => p.sys), ...shown.map((p) => p.dia)], [60, 140], 0.08), [ih, 0]);
  const sysAvg = rollingMean(shown.map((p) => ({ t: p.t, v: p.sys })), 7);
  const diaAvg = rollingMean(shown.map((p) => ({ t: p.t, v: p.dia })), 7);
  const mk = line<{ t: number; v: number }>()
    .x((p) => x(new Date(p.t)))
    .y((p) => y(p.v));
  const h = hover != null ? shown[hover] : null;
  const barW = Math.max(3, Math.min(8, iw / Math.max(1, shown.length) - 2));
  const avgSys = shown.length ? Math.round(shown.reduce((s, p) => s + p.sys, 0) / shown.length) : null;
  const avgDia = shown.length ? Math.round(shown.reduce((s, p) => s + p.dia, 0) / shown.length) : null;
  return (
    <div ref={ref}>
      <div className="chart-legend" aria-hidden="true">
        <span>
          <span className="lg-band" /> {t('Usual target, under 130/80')}
        </span>
        <span>
          <span className="lg-bar" /> {t('One reading, diastolic to systolic')}
        </span>
        <span>
          <span className="lg-trend" /> {t('Weekly average')}
        </span>
      </div>
      <div className="chart-box" style={{ height }}>
        <svg
          width={width}
          height={height}
          role="img"
          aria-label={
            avgSys
              ? t('Blood pressure: {n} readings, average {sys}/{dia}', { n: shown.length, sys: avgSys, dia: avgDia ?? '' })
              : t('Blood pressure: {n} readings', { n: shown.length })
          }
          onPointerLeave={() => setHover(null)}
        >
          <g transform={`translate(${M.left},${M.top})`}>
            <rect x={0} width={iw} y={y(130)} height={Math.max(0, y(80) - y(130))} className="c-band" />
            <Axes x={x} y={y} iw={iw} ih={ih} dom={dom} />
            {shown.map((p, i) => {
              const cx = x(new Date(p.t));
              const high = p.sys >= 130 || p.dia >= 80;
              return (
                <g
                  key={i}
                  tabIndex={0}
                  role="button"
                  aria-label={t('{value} on {date}', { value: `${p.sys}/${p.dia}`, date: dateTime(p.at) })}
                  onPointerEnter={() => setHover(i)}
                  onFocus={() => setHover(i)}
                  onBlur={() => setHover(null)}
                  className="c-pt-g"
                >
                  <rect x={cx - 8} y={y(p.sys) - 6} width={16} height={y(p.dia) - y(p.sys) + 12} className="c-hit" />
                  <rect x={cx - barW / 2} y={y(p.sys)} width={barW} height={Math.max(2, y(p.dia) - y(p.sys))} rx={barW / 2} className={`c-bpbar ${high ? 'is-high' : ''} ${hover === i ? 'is-active' : ''}`} />
                </g>
              );
            })}
            {sysAvg.length > 1 && <path d={mk(sysAvg) ?? ''} className="c-trend" />}
            {diaAvg.length > 1 && <path d={mk(diaAvg) ?? ''} className="c-trend" />}
          </g>
        </svg>
        {h && (
          <Tip left={M.left + x(new Date(h.t))} top={M.top + y(h.sys)} width={width}>
            <strong className="num">
              {h.sys}/{h.dia} <span className="unit">mmHg</span>
            </strong>
            <div className="small">{dateTime(h.at)}</div>
          </Tip>
        )}
      </div>
    </div>
  );
}

/** Bars per day, for counts (steps, sleep hours). */
export function BarsChart({ vitals, unit, label, target, height = 220 }: { vitals: Vital[]; unit: string; label: string; target?: number; height?: number }) {
  const [ref, width] = useElementWidth<HTMLDivElement>(640);
  const { t, date } = useI18n();
  const pts = vitals.map((v) => ({ t: new Date(v.at).getTime(), v: v.value })).sort((a, b) => a.t - b.t);
  const dom = timeDomain(pts.map((p) => new Date(p.t)), 0.02, 14);
  const iw = Math.max(120, width - M.left - M.right);
  const ih = height - M.top - M.bottom;
  const x = xScale(dom, [0, iw]);
  const y = yScale([0, Math.max(...pts.map((p) => p.v), target ?? 0) * 1.1 || 1], [ih, 0]);
  const bw = Math.max(2, Math.min(14, (iw / Math.max(1, (dom[1].getTime() - dom[0].getTime()) / DAY)) * 0.7));
  return (
    <div ref={ref} className="chart-box" style={{ height }}>
      <svg width={width} height={height} role="img" aria-label={t('{label}: {n} days', { label: t(label), n: pts.length })}>
        <g transform={`translate(${M.left},${M.top})`}>
          <Axes x={x} y={y} iw={iw} ih={ih} dom={dom} />
          {pts.map((p, i) => (
            <rect key={i} x={x(new Date(p.t)) - bw / 2} y={y(p.v)} width={bw} height={ih - y(p.v)} rx={2} className="c-bar">
              <title>{`${fmtNum(p.v)} ${unit} · ${date(new Date(p.t))}`}</title>
            </rect>
          ))}
          {target != null && <line x1={0} x2={iw} y1={y(target)} y2={y(target)} className="c-target" />}
        </g>
      </svg>
    </div>
  );
}
