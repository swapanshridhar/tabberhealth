import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson, keys, useDocuments } from '@/api/hooks';
import type { Doc } from '@/api/types';
import { Button, Dialog, EmptyState, ErrorState, Icon, IconButton, PageHeader, Segmented, SkeletonCard } from '@/components/ui';
import { DocStatusLine, useUpload } from '@/components/upload/Upload';
import { fmtBytes, parseDate } from '@/lib/format';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import './Records.css';

const KIND: Record<string, string> = {
  lab: 'Lab report',
  prescription: 'Prescription',
  imaging: 'Scan or X-ray',
  letter: 'Letter',
  discharge: 'Discharge summary',
  note: 'Visit note',
  record: 'Health record',
  other: 'Other',
};
const hasValues = (d: Doc) => Object.values(d.counts ?? {}).some((n) => n > 0);
const kindLabel = (k: string, t: (text: string) => string) => (KIND[k] ? t(KIND[k]) : k.charAt(0).toUpperCase() + k.slice(1));
const hiMonth = new Intl.DateTimeFormat('hi-IN', { month: 'short' });

const METHOD: Record<string, string> = {
  text: 'PDF text',
  rules: 'PDF text',
  ocr: 'OCR',
  vision: 'vision model',
  structured: 'structured data',
};

type Sort = 'collected' | 'added';

export default function Records() {
  const { person, canEdit, to } = usePerson();
  const q = useDocuments(person.id);
  const upload = useUpload();
  const qc = useQueryClient();
  const toast = useToast();
  const [search, setSearch] = useState('');
  const [kind, setKind] = useState('all');
  const [sort, setSort] = useState<Sort>('collected');
  const [deleting, setDeleting] = useState<Doc | null>(null);
  const [busy, setBusy] = useState(false);
  const { t, tn, rich, date: fmtDay, lang } = useI18n();
  useDocumentTitle(t('Records'));

  const docs = q.data?.documents ?? [];
  const inbox = docs.filter((d) => d.status !== 'done');
  const library = docs.filter((d) => d.status === 'done');
  const kinds = [...new Set(library.map((d) => d.kind))];

  const shown = useMemo(() => {
    const s = search.trim().toLowerCase();
    return library
      .filter((d) => kind === 'all' || d.kind === kind)
      .filter((d) => !s || `${d.filename} ${d.lab_name ?? ''} ${d.title ?? ''} ${d.ordering_doctor ?? ''}`.toLowerCase().includes(s))
      .sort((a, b) => {
        const ka = sort === 'collected' ? (a.collected_on ?? a.created_at ?? '') : (a.created_at ?? '');
        const kb = sort === 'collected' ? (b.collected_on ?? b.created_at ?? '') : (b.created_at ?? '');
        return kb.localeCompare(ka);
      });
  }, [library, search, kind, sort]);

  const reprocess = async (d: Doc) => {
    try {
      await api.post(`/documents/${d.id}/reprocess`);
      qc.invalidateQueries({ queryKey: keys.docs(person.id) });
      toast.show(t('Reading it again'));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };

  const remove = async () => {
    if (!deleting) return;
    setBusy(true);
    try {
      await api.del(`/documents/${deleting.id}`);
      qc.setQueryData<{ documents: Doc[] }>(keys.docs(person.id), (x) => (x ? { documents: x.documents.filter((d) => d.id !== deleting.id) } : x));
      invalidatePerson(qc, person.id);
      toast.show(t('{name} removed', { name: deleting.filename }));
      setDeleting(null);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Records')}
        sub={
          docs.length
            ? tn(docs.length, "1 document in {name}'s record", "{n} documents in {name}'s record", { name: person.name })
            : t("{name}'s documents", { name: person.name })
        }
        actions={
          canEdit && (
            <Button variant="primary" icon="upload" onClick={() => upload.open(undefined, person.id)}>
              {t('Upload')}
            </Button>
          )
        }
      />

      {q.isLoading && (
        <div className="stack">
          <SkeletonCard lines={2} />
          <SkeletonCard lines={4} />
        </div>
      )}
      {q.error && <ErrorState error={q.error} retry={() => q.refetch()} />}

      {q.data && !docs.length && (
        <EmptyState
          title={t('No documents yet')}
          icon="records"
          action={
            canEdit && (
              <Button variant="primary" icon="upload" onClick={() => upload.open(undefined, person.id)}>
                {t('Upload a report')}
              </Button>
            )
          }
        >
          {t('Lab PDFs, photos of paper reports, ZIPs of years of them, or portal downloads. Each one links to every value read from it.')}
        </EmptyState>
      )}

      {inbox.length > 0 && (
        <section className="stack" aria-labelledby="inbox">
          <div className="section-head">
            <h2 id="inbox">{t('Inbox')}</h2>
            <span className="muted small">{tn(inbox.length, '1 document not yet filed', '{n} documents not yet filed')}</span>
          </div>
          <ul className="card list doc-list">
            {inbox.map((d) => (
              <li key={d.id}>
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
                      {d.collected_on ? `${t('Collected {date}', { date: fmtDay(d.collected_on) })} · ` : hasValues(d) ? `${t('No test date')} · ` : ''}
                      {d.filename}
                    </span>
                  </span>
                  <span className="row" style={{ gap: 6 }}>
                    {d.status === 'failed' && canEdit && (
                      <Button size="sm" onClick={() => reprocess(d)}>
                        {t('Try again')}
                      </Button>
                    )}
                    {(d.status === 'review' || d.status === 'failed') && (
                      <Link to={to(`review/${d.id}`)} className={`btn btn-sm ${d.status === 'review' ? 'btn-dark' : ''}`}>
                        {d.status === 'review' ? t('Review') : t('Open')}
                      </Link>
                    )}
                    {canEdit && <IconButton icon="trash" label={t('Remove {name}', { name: d.filename })} onClick={() => setDeleting(d)} />}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {library.length > 0 && (
        <section className="stack" aria-labelledby="library">
          <div className="section-head">
            <h2 id="library">{t('Library')}</h2>
            <span className="muted small">{tn(library.length, '1 document', '{n} documents')}</span>
          </div>
          <div className="lib-filters">
            <label className="lib-search">
              <Icon name="search" size={16} />
              <span className="sr-only">{t('Search documents')}</span>
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t('Search by file, lab or title')} />
            </label>
            {kinds.length > 1 && (
              <div className="row-wrap" role="group" aria-label={t('Type')}>
                <button type="button" className="filter-chip" aria-pressed={kind === 'all'} onClick={() => setKind('all')}>
                  {t('All')}
                </button>
                {kinds.map((k) => (
                  <button key={k} type="button" className="filter-chip" aria-pressed={kind === k} onClick={() => setKind(k)}>
                    {kindLabel(k, t)}
                  </button>
                ))}
              </div>
            )}
            <Segmented<Sort>
              label={t('Sort by')}
              value={sort}
              onChange={setSort}
              options={[
                { value: 'collected', label: t('Collected') },
                { value: 'added', label: t('Added') },
              ]}
            />
          </div>
          {shown.length ? (
            <ul className="card list doc-list">
              {shown.map((d) => {
                const n = (d.counts.confirmed ?? 0) + (d.counts.auto ?? 0);
                const date = parseDate(d.collected_on ?? d.created_at);
                return (
                  <li key={d.id}>
                    <div className="list-row doc-row">
                      <span className="doc-date num" aria-hidden="true">
                        <span>{date ? (lang === 'hi' ? hiMonth.format(date) : date.toLocaleDateString(undefined, { month: 'short' })) : undefined}</span>
                        <strong>{date?.getFullYear()}</strong>
                      </span>
                      <Link to={to(`review/${d.id}`)} className="grow stack doc-open" style={{ gap: 2 }}>
                        <span className="strong truncate">{d.title || d.lab_name || d.filename}</span>
                        <span className="small muted">
                          {[
                            kindLabel(d.kind, t),
                            n ? tn(n, '1 value', '{n} values') : null,
                            d.collected_on ? t('collected {date}', { date: fmtDay(d.collected_on) }) : hasValues(d) ? t('no test date') : null,
                            d.lab_name && d.title ? d.lab_name : null,
                            d.ordering_doctor,
                          ]
                            .filter(Boolean)
                            .join(' · ')}
                        </span>
                        <span className="xs muted">
                          {d.filename} · {fmtBytes(d.size)}
                          {d.method ? ` · ${t('read from {method}', { method: METHOD[d.method] ? t(METHOD[d.method]) : d.method })}` : ''}
                          {d.counts.auto ? ` · ${t('{n} auto-checked ◐', { n: d.counts.auto })}` : ''}
                          {d.reading_gaps ? ` · ${t('not fully read')}` : ''}
                        </span>
                      </Link>
                      {canEdit && <IconButton icon="trash" label={t('Remove {name}', { name: d.filename })} onClick={() => setDeleting(d)} />}
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="muted">{t('Nothing matches. Try another word or type.')}</p>
          )}
        </section>
      )}

      <Dialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title={t('Remove this document?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              {t('Keep it')}
            </Button>
            <Button variant="danger" busy={busy} onClick={remove}>
              {t('Remove document and its values')}
            </Button>
          </>
        }
      >
        <p>
          {rich("{file} and every value read from it will leave {name}'s charts. This can’t be undone.", { file: <strong>{deleting?.filename}</strong>, name: person.name })}
        </p>
      </Dialog>
    </div>
  );
}
