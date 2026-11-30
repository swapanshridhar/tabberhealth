import { useUsage } from '@/api/hooks';
import type { Usage } from '@/api/types';
import { Skeleton } from '@/components/ui';
import { fmtBytes } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

const secs = (s: number | null) => (s == null ? '—' : s < 60 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`);

/** The last 30 days in numbers: a row of stat tiles, no charts. */
export function UsageCard() {
  const { t, tn, date } = useI18n();
  const q = useUsage();
  const u = q.data;
  return (
    <section className="card card-pad stack" aria-labelledby="usage-title">
      <div className="spread">
        <h3 id="usage-title">{t('Last 30 days')}</h3>
        <span className="xs muted">{t('Counts and timings only')}</span>
      </div>
      {!u ? (
        <Skeleton h={120} />
      ) : (
        <div className="usage-grid">
          <Tile label={t('Reports read')} value={u.reports.total}>
            {u.reports.total
              ? [
                  u.reports.by_ai && t('{n} by the AI', { n: u.reports.by_ai }),
                  u.reports.by_rules && t('{n} by the built-in rules', { n: u.reports.by_rules }),
                  u.reports.imported && t('{n} imported', { n: u.reports.imported }),
                ]
                  .filter(Boolean)
                  .join(' · ')
              : t('None yet')}
            {u.reports.failed > 0 && (
              <span className="usage-note">{tn(u.reports.failed, '{n} report couldn’t be read', '{n} reports couldn’t be read')}</span>
            )}
          </Tile>
          <Tile label={t('Time to read a report')} value={secs(u.reports.seconds_ai ?? u.reports.seconds_rules)}>
            {u.reports.seconds_ai != null
              ? t('With the AI; {time} with the rules', { time: secs(u.reports.seconds_rules) })
              : u.reports.seconds_rules != null
                ? t('With the built-in rules')
                : t('Typical, once reports come in')}
          </Tile>
          <Tile label={t('Values filed')} value={u.values.confirmed + u.values.auto}>
            {t('{n} waiting for review', { n: u.values.waiting })}
            {u.values.rejected > 0 ? ` · ${t('{n} set aside', { n: u.values.rejected })}` : ''}
          </Tile>
          <Tile label={t('Questions answered')} value={u.questions.total}>
            {u.questions.total
              ? [
                  u.questions.seconds != null && t('Typically in {time}', { time: secs(u.questions.seconds) }),
                  u.questions.outside > 0 && t('{n} went to an AI outside the network', { n: u.questions.outside }),
                  u.questions.seconds == null && !u.questions.outside && t('All answered on your network'),
                ]
                  .filter(Boolean)
                  .join(' · ')
              : t('None yet')}
          </Tile>
          <Tile label={t('Stored')} value={fmtBytes(u.storage.documents_bytes + (u.storage.database_bytes ?? 0))}>
            {`${t('Documents {size}', { size: fmtBytes(u.storage.documents_bytes) })}${u.storage.database_bytes != null ? ` · ${t('database {size}', { size: fmtBytes(u.storage.database_bytes) })}` : ''}`}
          </Tile>
          <Tile label={t('Backups kept')} value={u.backups.count}>
            {u.backups.count
              ? t('{size} · last {date}', { size: fmtBytes(u.backups.bytes), date: u.backups.last_at ? date(u.backups.last_at.slice(0, 10)) : '—' })
              : t('None yet')}
          </Tile>
        </div>
      )}
      {u && <AccuracyTable acc={u.accuracy} />}
      {u && (
        <p className="xs muted">
          {tn(u.people, '{n} person', '{n} people')} · {tn(u.accounts, '{n} account', '{n} accounts')}.{' '}
          {t('For a dashboard of your own, TabberHealth can serve these numbers to Prometheus or Uptime Kuma (TABBERHEALTH_METRICS, see the install guide).')}
        </p>
      )}
    </section>
  );
}

function Tile({ label, value, children }: { label: string; value: number | string; children?: React.ReactNode }) {
  return (
    <div className="usage-tile">
      <span className="label">{label}</span>
      <span className="usage-value num">{value}</span>
      <span className="small muted">{children}</span>
    </div>
  );
}

/** Reading accuracy from the reviews: where reading reports goes well, and where it doesn't. */
function AccuracyTable({ acc }: { acc: Usage['accuracy'] }) {
  const { t } = useI18n();
  return (
    <div className="stack-sm">
      <span className="label">{t('Reading accuracy, from your reviews (last {n} days)', { n: acc.days })}</span>
      {!acc.all ? (
        <p className="small muted">{t('Shows up once reports have been reviewed: every value you confirm, correct or set aside counts.')}</p>
      ) : (
        <div className="table-wrap">
          <table className="table accuracy">
            <thead>
              <tr>
                <th scope="col">{t('Read by')}</th>
                <th scope="col" className="num">{t('Values reviewed')}</th>
                <th scope="col" className="num">{t('Read right')}</th>
                <th scope="col" className="num">{t('Corrected')}</th>
                <th scope="col" className="num">{t('Not a value')}</th>
              </tr>
            </thead>
            <tbody>
              {acc.by_how.map((g) => (
                <tr key={g.how}>
                  <th scope="row">{g.how}</th>
                  <td className="num">{g.reviewed}</td>
                  <td className="num">{g.right_pct != null ? `${g.right_pct}%` : g.right}</td>
                  <td className="num">{g.corrected}</td>
                  <td className="num">{g.not_a_value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {acc.all && acc.all.right_pct == null && <p className="xs muted">{t('Percentages appear after 10 reviewed values.')}</p>}
    </div>
  );
}
