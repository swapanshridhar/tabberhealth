import { Link } from 'react-router-dom';
import { useMe, useReviewQueue } from '@/api/hooks';
import type { Doc } from '@/api/types';
import { Avatar, EmptyState, ErrorState, Icon, PageHeader, SkeletonCard } from '@/components/ui';
import { DocStatusLine, useUpload } from '@/components/upload/Upload';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import './Records.css';

/** Everything waiting for a person, across everyone this account looks after. */
export default function ReviewQueue() {
  const q = useReviewQueue();
  const me = useMe();
  const upload = useUpload();
  const { t, tn, date } = useI18n();
  useDocumentTitle(t('To review'));
  const docs = q.data?.documents ?? [];
  const scans = q.data?.scans ?? [];
  const people = me.data?.people ?? [];
  const groups = people
    .map((p) => ({ p, docs: docs.filter((d) => d.person_id === p.id), scans: scans.filter((s) => s.person_id === p.id) }))
    .filter((g) => g.docs.length || g.scans.length);
  const values = docs.reduce((s, d) => s + (d.counts.pending ?? 0), 0);

  return (
    <div className="main-inner">
      <PageHeader
        title={t('To review')}
        sub={
          docs.length
            ? `${tn(docs.length, '1 report', '{n} reports')} · ${tn(values, '1 value waiting, newest first', '{n} values waiting, newest first')}`
            : t('Reports waiting for a person, across your family')
        }
      />
      {q.isLoading && (
        <div className="stack">
          <SkeletonCard lines={2} />
          <SkeletonCard lines={2} />
        </div>
      )}
      {q.error && <ErrorState error={q.error} retry={() => q.refetch()} />}
      {q.data && !docs.length && !scans.length && (
        <EmptyState
          title={t('Nothing waiting')}
          icon="check"
          action={
            <button type="button" className="btn btn-primary" onClick={() => upload.open()}>
              {t('Upload a report')}
            </button>
          }
        >
          {t('New reports are read in the background, then wait here until someone checks the values. Every value links back to the page it came from.')}
        </EmptyState>
      )}
      {groups.map(({ p, docs: ds, scans: held }) => (
        <section key={p.id} className="stack" aria-labelledby={`rq-${p.id}`}>
          <h2 id={`rq-${p.id}`} className="row" style={{ gap: 10 }}>
            <Avatar person={p} />
            {p.name}
            <span className="muted small">{[ds.length ? tn(ds.length, '1 report', '{n} reports') : null, held.length ? tn(held.length, '1 scan', '{n} scans') : null].filter(Boolean).join(' · ')}</span>
          </h2>
          <ul className="card list doc-list">
            {ds.map((d) => (
              <QueueRow key={d.id} d={d} pid={p.id} />
            ))}
            {held.map((s) => (
              <li key={s.id}>
                <div className="list-row doc-row">
                  <span className="doc-icon is-review" aria-hidden="true">
                    <Icon name="scan" />
                  </span>
                  <span className="grow stack" style={{ gap: 2 }}>
                    <span className="strong truncate">{[s.modality_name, s.body_part].filter(Boolean).join(' · ')}</span>
                    <span className="small">{s.printed_name ? t('Scan images for {name} · whose are they?', { name: s.printed_name }) : t('Scan images · whose are they?')}</span>
                    {s.studied_on && <span className="xs muted">{date(s.studied_on)}</span>}
                  </span>
                  <Link to={`/p/${p.id}/imaging`} className="btn btn-sm btn-dark">
                    {t('Choose')}
                  </Link>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function QueueRow({ d, pid }: { d: Doc; pid: string }) {
  const ready = d.status === 'review' || d.status === 'failed';
  const { t, date, dateTime } = useI18n();
  return (
    <li>
      <div className="list-row doc-row">
        <span className={`doc-icon is-${d.status}`} aria-hidden="true">
          <Icon name={d.status === 'failed' ? 'warn' : 'file'} />
        </span>
        <span className="grow stack" style={{ gap: 2 }}>
          <span className="strong truncate">{d.lab_name || d.title || d.filename}</span>
          <span className="small">
            <DocStatusLine d={d} />
          </span>
          <span className="xs muted">
            {d.collected_on
              ? t('Collected {date} · added {when}', { date: date(d.collected_on), when: dateTime(d.created_at) })
              : t('added {when}', { when: dateTime(d.created_at) })}
          </span>
        </span>
        {ready && (
          <Link to={`/p/${pid}/review/${d.id}`} className={`btn btn-sm ${d.status === 'review' ? 'btn-dark' : ''}`}>
            {d.status === 'review' ? t('Review') : t('Open')}
          </Link>
        )}
      </div>
    </li>
  );
}
