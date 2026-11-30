import { useI18n } from '@/lib/i18n';

export interface DetailValues {
  clinic: string | null;
  address: string | null;
  performedBy: string | null;
  orderedBy: string | null;
  orderedOn: string | null;
  testDate?: string | null;
}

/** Date, clinic and who was involved, as the report prints them or someone typed them. */
/** With showEmpty, what wasn't found is listed too, so it's plain what's left to add. */
export function DetailsList({ details, toCheck, showEmpty }: { details: DetailValues; toCheck: boolean; showEmpty?: boolean }) {
  const { t, date } = useI18n();
  const rows: [string, string | null | undefined][] = [
    ['Test date', details.testDate ? date(details.testDate) : null],
    ['Clinic', details.clinic],
    ['Clinic address', details.address],
    ['Done or read by', details.performedBy],
    ['Doctor who asked for it', details.orderedBy],
    ['Asked for on', details.orderedOn ? date(details.orderedOn) : null],
  ];
  const shown = showEmpty ? rows : rows.filter(([, v]) => v);
  if (!shown.length) return null;
  return (
    <div className="stack-sm">
      <div className="row-wrap" style={{ gap: 8, alignItems: 'center' }}>
        <span className="eyebrow">{t('Details')}</span>
        {toCheck && <span className="badge">{t('To check')}</span>}
      </div>
      <dl className="report-details">
        {shown.map(([k, v]) => (
          <div key={k}>
            <dt className="small muted">{t(k)}</dt>
            <dd className={v ? undefined : 'muted'}>{v ?? t('Not found on the report')}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
