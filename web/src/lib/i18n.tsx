import { createContext, Fragment, useContext, useEffect, useMemo, type ReactNode } from 'react';
import { HI } from './hi';
import {
  daysBetween,
  fmtDate,
  fmtDateShort,
  fmtDateTime,
  fmtDow,
  fmtMonthYear,
  fmtTime,
  fmtWeekdayDM,
  greeting as greetingEn,
  parseDate,
  relDay as relDayEn,
  slotLabel as slotEn,
} from './format';

export type Lang = 'en' | 'hi';

export const LanguageContext = createContext<Lang>('en');

const LAST_LANG = 'tabberhealth.lang';

/** The language last used on this device, for the emergency cards that open with no connection, before anyone's
 * signed in: a parent who reads Hindi finds them in Hindi too. Only the language is kept, nothing about anyone. */
export function rememberedLang(): Lang {
  try {
    return localStorage.getItem(LAST_LANG) === 'hi' ? 'hi' : 'en';
  } catch {
    return 'en'; // storage may be blocked
  }
}

/** The signed-in login's language, for everything under it, and the page's own lang so screen readers and fonts follow. */
export function LanguageProvider({ lang, children, remember = false }: { lang: Lang; children: ReactNode; remember?: boolean }) {
  useEffect(() => {
    if (remember) {
      try {
        localStorage.setItem(LAST_LANG, lang);
      } catch {
        /* storage may be blocked */
      }
    }
    document.documentElement.lang = lang;
    return () => {
      document.documentElement.lang = 'en';
    };
  }, [lang, remember]);
  return <LanguageContext.Provider value={lang}>{children}</LanguageContext.Provider>;
}

const WEEKDAYS: Record<string, string> = {
  Mondays: 'सोमवार',
  Tuesdays: 'मंगलवार',
  Wednesdays: 'बुधवार',
  Thursdays: 'गुरुवार',
  Fridays: 'शुक्रवार',
  Saturdays: 'शनिवार',
  Sundays: 'रविवार',
};

/** The English text is the key, so anything not translated yet still reads, in English. */
export function translate(lang: Lang, text: string, vars: Record<string, string | number> = {}): string {
  const out = lang === 'hi' ? (HI[text] ?? text) : text;
  return out.replace(/\{(\w+)\}/g, (all, k: string) => (k in vars ? String(vars[k]) : all));
}

function oftenHi(often: string): string {
  const every = /^Every (\d+) days$/.exec(often);
  if (every) return `हर ${every[1]} दिन में`;
  const month = /^Every month on the (\d+)/.exec(often);
  if (month) return `हर महीने की ${month[1]} तारीख को`;
  if (/days$|s$|s and /.test(often) && Object.keys(WEEKDAYS).some((d) => often.includes(d))) {
    return `हर ${often.replace(/\w+days/g, (d) => WEEKDAYS[d] ?? d).replace(' and ', ' और ')}`;
  }
  return HI[often] ?? often;
}

function relDayHi(s: string | null | undefined): string {
  const d = parseDate(s);
  if (!d) return '';
  const n = daysBetween(new Date(), d);
  if (n === 0) return 'आज';
  if (n === 1) return 'आने वाले कल';
  if (n === -1) return 'बीते कल';
  const abs = Math.abs(n);
  const txt =
    abs < 14 ? `${abs} दिन` : abs < 60 ? `${Math.round(abs / 7)} हफ़्ते` : abs < 730 ? `${Math.round(abs / 30)} महीने` : `${Math.round(abs / 365)} साल`;
  return n > 0 ? `${txt} में` : `${txt} पहले`;
}

const hiFmt = (opts: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat('hi-IN', opts);
const dateHi = hiFmt({ day: 'numeric', month: 'long', year: 'numeric' });
const dayHi = hiFmt({ weekday: 'long', day: 'numeric', month: 'long' });
// The same shapes as format.ts, with Hindi month and day names. hi-IN keeps Western digits.
const HI_DATES = {
  dmy: hiFmt({ day: 'numeric', month: 'short', year: 'numeric' }),
  dm: hiFmt({ day: 'numeric', month: 'short' }),
  my: hiFmt({ month: 'short', year: 'numeric' }),
  dow: hiFmt({ weekday: 'short' }),
  time: hiFmt({ hour: '2-digit', minute: '2-digit' }),
  dmyTime: hiFmt({ day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }),
};
const asDate = (s: string | Date | null | undefined) => (s instanceof Date ? s : parseDate(s ?? null));
const hiDate = (f: Intl.DateTimeFormat, s: string | Date | null | undefined, none = '—') => {
  const d = asDate(s);
  return d ? f.format(d) : none;
};

export function useI18n() {
  const lang = useContext(LanguageContext);
  return useMemo(() => {
    const hi = lang === 'hi';
    const t = (text: string, vars?: Record<string, string | number>) => translate(lang, text, vars);
    return {
      lang,
      t,
      /** One form for 1 and another for every other count, both with {n}: "1 report to review", "{n} reports to review". */
      tn: (n: number, one: string, many: string, vars?: Record<string, string | number>) => t(n === 1 ? one : many, { n: n.toLocaleString(), ...vars }),
      /** Translated, with {name}-style places filled by elements: a bold name inside a sentence, say. */
      rich: (text: string, parts: Record<string, ReactNode>) =>
        (hi ? (HI[text] ?? text) : text).split(/(\{\w+\})/).map((seg, i) => {
          const k = /^\{(\w+)\}$/.exec(seg)?.[1];
          return <Fragment key={i}>{k && k in parts ? parts[k] : seg}</Fragment>;
        }),
      greeting: (d?: Date) => t(greetingEn(d)),
      date: (s: string | Date | null | undefined) => (hi ? hiDate(HI_DATES.dmy, s) : fmtDate(s)),
      dateShort: (s: string | Date | null | undefined) => {
        if (!hi) return fmtDateShort(s);
        const d = asDate(s);
        return d ? (d.getFullYear() === new Date().getFullYear() ? HI_DATES.dm : HI_DATES.dmy).format(d) : '—';
      },
      monthYear: (s: string | Date | null | undefined) => (hi ? hiDate(HI_DATES.my, s) : fmtMonthYear(s)),
      dateTime: (s: string | null | undefined) => (hi ? hiDate(HI_DATES.dmyTime, s) : fmtDateTime(s)),
      time: (s: string | Date | null | undefined) => (hi ? hiDate(HI_DATES.time, s, '') : fmtTime(s)),
      dow: (s: string | Date) => (hi ? HI_DATES.dow.format(asDate(s) ?? new Date()) : fmtDow(s)),
      weekdayDM: (d: Date) => (hi ? dayHi.format(d) : fmtWeekdayDM(d)),
      relDay: (s: string | null | undefined) => (hi ? relDayHi(s) : relDayEn(s)),
      often: (s: string) => (hi ? oftenHi(s) : s),
      slot: (s: string) => {
        const label = slotEn(s);
        return hi ? label.replace(/^[A-Za-z ]+/, (p) => (HI[p.trim()] ?? p.trim()) + ' ') : label;
      },
      /** A long date in Hindi, or null to use the usual English format. */
      longDate: (d: Date | null) => (hi && d ? dateHi.format(d) : null),
      longDay: (d: Date | null) => (hi && d ? dayHi.format(d) : null),
    };
  }, [lang]);
}
