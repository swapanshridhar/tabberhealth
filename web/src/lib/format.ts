// Dates and numbers, formatted the same way everywhere.
// Dates from the API are ISO strings; a bare YYYY-MM-DD is a calendar day
// and must not shift with the time zone, so it is parsed as local midnight.

export function parseDate(s: string | null | undefined): Date | null {
  if (!s) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
}

const LOCALE = undefined; // the browser's

const fmt = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat(LOCALE, opts);
const F = {
  dmy: fmt({ day: 'numeric', month: 'short', year: 'numeric' }),
  dm: fmt({ day: 'numeric', month: 'short' }),
  my: fmt({ month: 'short', year: 'numeric' }),
  mLong: fmt({ month: 'long', year: 'numeric' }),
  long: fmt({ weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }),
  weekdayDM: fmt({ weekday: 'long', day: 'numeric', month: 'long' }),
  dow: fmt({ weekday: 'short' }),
  time: fmt({ hour: '2-digit', minute: '2-digit' }),
  dmyTime: fmt({ day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }),
};

/** "12 Mar 2025" */
export const fmtDate = (s: string | Date | null | undefined) => {
  const d = s instanceof Date ? s : parseDate(s);
  return d ? F.dmy.format(d) : '—';
};
/** "12 Mar" when this year, else "12 Mar 2025" */
export const fmtDateShort = (s: string | Date | null | undefined) => {
  const d = s instanceof Date ? s : parseDate(s);
  if (!d) return '—';
  return d.getFullYear() === new Date().getFullYear() ? F.dm.format(d) : F.dmy.format(d);
};
export const fmtMonthYear = (s: string | Date | null | undefined) => {
  const d = s instanceof Date ? s : parseDate(s);
  return d ? F.my.format(d) : '—';
};
export const fmtMonthLong = (s: string | Date | null | undefined) => {
  const d = s instanceof Date ? s : parseDate(s);
  return d ? F.mLong.format(d) : '—';
};
export const fmtLong = (s: string | Date | null | undefined) => {
  const d = s instanceof Date ? s : parseDate(s);
  return d ? F.long.format(d) : '—';
};
export const fmtWeekdayDM = (d: Date) => F.weekdayDM.format(d);
export const fmtDow = (s: string | Date) => F.dow.format(s instanceof Date ? s : parseDate(s) ?? new Date());
export const fmtTime = (s: string | Date | null | undefined) => {
  const d = s instanceof Date ? s : parseDate(s ?? null);
  return d ? F.time.format(d) : '';
};
export const fmtDateTime = (s: string | null | undefined) => {
  const d = parseDate(s);
  return d ? F.dmyTime.format(d) : '—';
};

/** YYYY-MM-DD for a local date. */
export function isoDay(d: Date = new Date()): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

/** Value for <input type="datetime-local">. */
export function localDateTimeValue(d: Date = new Date()): string {
  return `${isoDay(d)}T${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

export function daysBetween(a: Date, b: Date): number {
  const A = Date.UTC(a.getFullYear(), a.getMonth(), a.getDate());
  const B = Date.UTC(b.getFullYear(), b.getMonth(), b.getDate());
  return Math.round((B - A) / 86_400_000);
}

/** "today", "tomorrow", "in 5 days", "3 days ago", "in 2 months" */
export function relDay(s: string | null | undefined): string {
  const d = parseDate(s);
  if (!d) return '';
  const n = daysBetween(new Date(), d);
  if (n === 0) return 'today';
  if (n === 1) return 'tomorrow';
  if (n === -1) return 'yesterday';
  const abs = Math.abs(n);
  let txt: string;
  if (abs < 14) txt = `${abs} days`;
  else if (abs < 60) txt = `${Math.round(abs / 7)} weeks`;
  else if (abs < 730) txt = `${Math.round(abs / 30)} months`;
  else txt = `${Math.round(abs / 365)} years`;
  return n > 0 ? `in ${txt}` : `${txt} ago`;
}

export function greeting(d = new Date()): string {
  const h = d.getHours();
  if (h < 5) return 'Good evening';
  if (h < 12) return 'Good morning';
  if (h < 17) return 'Good afternoon';
  return 'Good evening';
}

/** A lab value: up to 3 significant decimals, trailing zeros trimmed. */
/** Is an urgent result recent enough to act on now? The same 30 days as the banner on Today. */
export const urgentIsNew = (date: string) => Date.now() - new Date(date).getTime() <= 31 * 86_400_000;

export function fmtNum(v: number | null | undefined, maxDecimals?: number): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  const abs = Math.abs(v);
  const dec = maxDecimals ?? (abs >= 100 ? 0 : abs >= 10 ? 1 : abs >= 1 ? 2 : 3);
  const r = Number(v.toFixed(dec));
  return r.toLocaleString(LOCALE, { maximumFractionDigits: dec });
}

export function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  const r = Math.round(v);
  if (r === 0) return 'no change';
  return `${r > 0 ? '+' : '−'}${Math.abs(r)}%`;
}

export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
  return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
}

export function rangeText(low: number | null | undefined, high: number | null | undefined): string {
  const lo = low ?? null;
  const hi = high ?? null;
  if (lo !== null && hi !== null) return `${fmtNum(lo)}–${fmtNum(hi)}`;
  if (hi !== null) return `under ${fmtNum(hi)}`;
  if (lo !== null) return `over ${fmtNum(lo)}`;
  return 'no range';
}

export function plural(n: number, one: string, many?: string): string {
  return `${n.toLocaleString()} ${n === 1 ? one : (many ?? one + 's')}`;
}

export function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? '') + (parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? '') : '')).toUpperCase() || '?';
}

export function ageFrom(birth: string | null | undefined): number | null {
  const d = parseDate(birth);
  if (!d) return null;
  const now = new Date();
  let a = now.getFullYear() - d.getFullYear();
  if (now.getMonth() < d.getMonth() || (now.getMonth() === d.getMonth() && now.getDate() < d.getDate())) a--;
  return a;
}

/** "Morning", "08:00" → readable slot */
export function slotLabel(slot: string): string {
  if (slot === 'any') return 'Any time';
  const m = /^(\d{1,2}):(\d{2})$/.exec(slot);
  if (m) {
    const h = Number(m[1]);
    const part = h < 12 ? 'Morning' : h < 17 ? 'Afternoon' : h < 21 ? 'Evening' : 'Night';
    return `${part} · ${slot}`;
  }
  return slot.charAt(0).toUpperCase() + slot.slice(1);
}
