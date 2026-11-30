import type { CompareRow } from '@/api/types';
import { fmtNum } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

export function CompareTable({ rows, unitFor }: { rows: CompareRow[]; unitFor?: (r: CompareRow) => string | null }) {
  const { t, lang } = useI18n(); // "Change" here is how much changed; the Hindi for the button is another word
  if (!rows.length) {
    return <p className="muted small">{t('No marker has results on both sides of this date yet.')}</p>;
  }
  return (
    <div className="table-wrap">
      <table className="table">
        <thead>
          <tr>
            <th scope="col">{t('Marker')}</th>
            <th scope="col" className="r">
              {t('Before')}
            </th>
            <th scope="col" className="r">
              {t('After')}
            </th>
            <th scope="col" className="r">
              {lang === 'hi' ? 'बदलाव' : 'Change'}
            </th>
            <th scope="col" className="r">
              {t('Tests')}
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => {
            const unit = unitFor ? unitFor(r) : r.unit;
            const c = r.change_pct;
            return (
              <tr key={r.analyte}>
                <th scope="row" className="strong" style={{ textAlign: 'left', fontWeight: 600 }}>
                  {r.name}
                </th>
                <td className="r num">
                  {fmtNum(r.before)} <span className="unit">{unit}</span>
                </td>
                <td className="r num">
                  {fmtNum(r.after)} <span className="unit">{unit}</span>
                </td>
                <td className="r num strong">
                  {c == null ? '—' : `${c > 0 ? '↑' : c < 0 ? '↓' : ''} ${Math.abs(Math.round(c))}%`}
                </td>
                <td className="r num muted">
                  {r.n_before} · {r.n_after}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export const CAUTION =
  "These moved together; that doesn't mean one caused the other. Your doctor can say how much is down to the medicine.";

