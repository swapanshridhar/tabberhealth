import { parseDate } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

export function DateTile({ at, past }: { at: string; past?: boolean }) {
  const { lang, dow } = useI18n();
  const d = parseDate(at) ?? new Date();
  return (
    <span className={`date-tile ${past ? 'is-past' : ''}`} aria-hidden="true">
      <span className="dow">{past ? d.toLocaleDateString(lang === 'hi' ? 'hi-IN' : undefined, { month: 'short' }) : dow(d)}</span>
      <span className="day">{d.getDate()}</span>
    </span>
  );
}
