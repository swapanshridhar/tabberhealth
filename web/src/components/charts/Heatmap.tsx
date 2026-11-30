import { useEffect, useMemo, useRef } from 'react';
import { Link } from 'react-router-dom';
import type { Overview } from '@/api/types';
import { fmtNum, parseDate } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { statusInfo } from '@/lib/status';

/**
 * Markers × test dates. Each cell carries the status colour, its symbol and
 * the value, so it reads without colour. Blank = not tested that day.
 */
export function Heatmap({ overview, pid, slugs }: { overview: Overview; pid: string; slugs?: Set<string> }) {
  const scroller = useRef<HTMLDivElement>(null);
  const { t, lang, date } = useI18n();
  const [fCol, fYr] = useMemo(() => {
    const loc = lang === 'hi' ? 'hi-IN' : undefined;
    return [new Intl.DateTimeFormat(loc, { day: 'numeric', month: 'short' }), new Intl.DateTimeFormat(loc, { year: 'numeric' })];
  }, [lang]);
  const dates = overview.dates;
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollLeft = el.scrollWidth; // newest results first in view
  }, [dates.length]);
  const years = dates.map((d) => parseDate(d)?.getFullYear());
  return (
    <div className="heat-wrap" ref={scroller} tabIndex={0} aria-label={t('All results by date. Scroll sideways for older results.')}>
      <table className="heat">
        <caption className="sr-only">{t('All results, markers by test date')}</caption>
        <thead>
          <tr>
            <th scope="col" className="heat-name">
              {t('Marker')}
            </th>
            {dates.map((d, i) => (
              <th key={d} scope="col" className="heat-date">
                {(i === 0 || years[i] !== years[i - 1]) && <span className="heat-year">{fYr.format(parseDate(d) ?? new Date())}</span>}
                {fCol.format(parseDate(d) ?? new Date())}
              </th>
            ))}
          </tr>
        </thead>
        {overview.groups.map((g) => {
          const ms = g.markers.filter((m) => !slugs || slugs.has(m.analyte));
          if (!ms.length) return null;
          return (
            <tbody key={g.system}>
              <tr className="heat-group">
                <th scope="rowgroup" colSpan={dates.length + 1}>
                  <span className="heat-group-label">{g.name}</span>
                </th>
              </tr>
              {ms.map((m) => {
                const byDate = new Map(m.points.map((p) => [p.date, p]));
                return (
                  <tr key={m.analyte}>
                    <th scope="row" className="heat-name">
                      <Link to={`/p/${pid}/labs/${m.analyte}`}>{m.name}</Link>
                    </th>
                    {dates.map((d) => {
                      const p = byDate.get(d);
                      if (!p) return <td key={d} className="heat-cell heat-none" aria-label={t('not tested')} />;
                      const s = statusInfo(p.flag, p.value, m.band);
                      return (
                        <td key={d} className={`heat-cell heat-${s.tone}`} title={`${m.name} ${fmtNum(p.value)} ${m.unit ?? ''} · ${date(d)} · ${t(s.word)}`}>
                          <span aria-hidden="true" className="heat-sym">
                            {s.sym}
                          </span>
                          <span className="num">{fmtNum(p.value)}</span>
                          <span className="sr-only">{t(s.word)}</span>
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          );
        })}
      </table>
    </div>
  );
}
