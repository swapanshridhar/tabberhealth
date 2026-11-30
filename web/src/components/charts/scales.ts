import { scaleLinear, scaleTime } from 'd3-scale';
import { timeDay } from 'd3-time';
import { parseDate } from '@/lib/format';

export const DAY = 86_400_000;

export function toDate(s: string): Date {
  return parseDate(s) ?? new Date(s);
}

/** A time domain that covers the dates, padded a little on each side. */
export function timeDomain(dates: Date[], padFrac = 0.04, minSpanDays = 60): [Date, Date] {
  if (!dates.length) {
    const now = new Date();
    return [new Date(now.getTime() - 365 * DAY), now];
  }
  let lo = Math.min(...dates.map((d) => d.getTime()));
  let hi = Math.max(...dates.map((d) => d.getTime()));
  if (hi - lo < minSpanDays * DAY) {
    const mid = (lo + hi) / 2;
    lo = mid - (minSpanDays / 2) * DAY;
    hi = mid + (minSpanDays / 2) * DAY;
  }
  const pad = (hi - lo) * padFrac;
  return [new Date(lo - pad), new Date(hi + pad)];
}

/** A y domain covering the values and any reference lines, with headroom. */
export function valueDomain(values: number[], extra: (number | null | undefined)[] = [], padFrac = 0.12): [number, number] {
  const all = [...values, ...extra.filter((v): v is number => typeof v === 'number' && Number.isFinite(v))];
  if (!all.length) return [0, 1];
  let lo = Math.min(...all);
  let hi = Math.max(...all);
  if (lo === hi) {
    lo -= Math.abs(lo) * 0.2 || 1;
    hi += Math.abs(hi) * 0.2 || 1;
  }
  const pad = (hi - lo) * padFrac;
  lo = lo - pad;
  if (Math.min(...all) >= 0 && lo < 0) lo = 0;
  return [lo, hi + pad];
}

export function xScale(domain: [Date, Date], range: [number, number]) {
  return scaleTime().domain(domain).range(range);
}

export function yScale(domain: [number, number], range: [number, number]) {
  return scaleLinear().domain(domain).range(range).nice();
}

const fYear = new Intl.DateTimeFormat(undefined, { year: 'numeric' });
const fMonY = new Intl.DateTimeFormat(undefined, { month: 'short', year: '2-digit' });
const fMon = new Intl.DateTimeFormat(undefined, { month: 'short' });
const fDM = new Intl.DateTimeFormat(undefined, { day: 'numeric', month: 'short' });

/** Ticks and labels for a true time axis, sized to the width. */
export function timeTicks(domain: [Date, Date], width: number): { date: Date; label: string }[] {
  const span = domain[1].getTime() - domain[0].getTime();
  const n = Math.max(2, Math.floor(width / 90));
  const s = scaleTime().domain(domain);
  const ticks = s.ticks(n);
  const years = span > 2.5 * 365 * DAY;
  const months = span > 75 * DAY;
  return ticks.map((d) => ({
    date: d,
    label: years
      ? fYear.format(d)
      : months
        ? d.getMonth() === 0 || ticks.length <= 4
          ? fMonY.format(d)
          : fMon.format(d)
        : fDM.format(d),
  }));
}

/** Rolling mean over a window of days, for trend lines. */
export function rollingMean(points: { t: number; v: number }[], days: number): { t: number; v: number }[] {
  const out: { t: number; v: number }[] = [];
  let start = 0;
  let sum = 0;
  for (let i = 0; i < points.length; i++) {
    sum += points[i].v;
    while (points[i].t - points[start].t > days * DAY) {
      sum -= points[start].v;
      start++;
    }
    out.push({ t: points[i].t, v: sum / (i - start + 1) });
  }
  return out;
}

export interface UsualRange {
  t: number;
  lo: number;
  hi: number;
}

function quantile(sorted: number[], q: number): number {
  const at = (sorted.length - 1) * q;
  const below = Math.floor(at);
  const above = Math.min(below + 1, sorted.length - 1);
  return sorted[below] + (sorted[above] - sorted[below]) * (at - below);
}

/**
 * Someone's usual range at each point: the middle 80% of their readings over
 * the days before it, so one odd reading doesn't widen it and it doesn't depend
 * on what the chart is showing. Null until there are enough readings to say.
 */
export function rollingUsualRange(points: { t: number; v: number }[], days: number, minReadings = 14): (UsualRange | null)[] {
  let start = 0;
  return points.map((p, i) => {
    while (p.t - points[start].t > days * DAY) start++;
    if (i - start + 1 < minReadings) return null;
    const sorted = points
      .slice(start, i + 1)
      .map((x) => x.v)
      .sort((a, b) => a - b);
    return { t: p.t, lo: quantile(sorted, 0.1), hi: quantile(sorted, 0.9) };
  });
}

/** The unbroken stretches of a usual range, so gaps in the data stay gaps. */
export function unbrokenRuns(ranges: (UsualRange | null)[]): UsualRange[][] {
  const runs: UsualRange[][] = [];
  let run: UsualRange[] = [];
  for (const r of ranges) {
    if (r) {
      run.push(r);
    } else if (run.length) {
      runs.push(run);
      run = [];
    }
  }
  if (run.length) runs.push(run);
  return runs;
}

export const startOfDay = (d: Date) => timeDay.floor(d);
