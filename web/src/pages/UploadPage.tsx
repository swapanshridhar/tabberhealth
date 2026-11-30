import { useRef } from 'react';
import { Link } from 'react-router-dom';
import { useDocuments } from '@/api/hooks';
import { Avatar, EmptyState, Icon, PageHeader, SkeletonCard } from '@/components/ui';
import { DocStatusLine, useUpload } from '@/components/upload/Upload';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import './Records.css';

const ACCEPT = '.pdf,.png,.jpg,.jpeg,.heic,.webp,.tif,.tiff,.zip,.xml,.json,.csv,.db,.sqlite,application/pdf,image/*,application/zip';

/** A full-page way in for phones: photograph a paper report, or pick files. */
export default function UploadPage() {
  const { person, canEdit, to } = usePerson();
  const upload = useUpload();
  const docs = useDocuments(person.id);
  const pick = useRef<HTMLInputElement>(null);
  const { t, date } = useI18n();
  useDocumentTitle(t('Add a report'));

  const hand = (list: FileList | null) => {
    if (list?.length) upload.open(Array.from(list), person.id);
  };

  const recent = (docs.data?.documents ?? []).slice(0, 8);

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Add a report')}
        sub={
          <span className="row" style={{ gap: 8 }}>
            <Avatar person={person} size="sm" /> {t("Goes to {name}'s record", { name: person.name })}
          </span>
        }
      />
      {canEdit ? (
        <div className="up-actions">
          <button type="button" className="up-big is-primary" onClick={() => upload.scan(person.id)}>
            <Icon name="camera" size={28} />
            <span className="up-title">{t('Photograph a report')}</span>
            <span className="small muted">{t('Each page, cropped and made into one PDF. It goes to whoever’s name is on it.')}</span>
          </button>
          <button type="button" className="up-big" onClick={() => pick.current?.click()}>
            <Icon name="file" size={28} />
            <span className="up-title">{t('Choose files')}</span>
            <span className="small muted">{t('PDFs, photos, ZIPs of many reports, portal downloads, or exports from Apple Health, Health Connect, Whoop or ABHA.')}</span>
          </button>
          <input ref={pick} type="file" accept={ACCEPT} multiple hidden onChange={(e) => hand(e.target.files)} />
        </div>
      ) : (
        <EmptyState title={t('View only')}>{t("You can see {name}'s record but not add to it. Ask them or their caregiver to upload.", { name: person.name })}</EmptyState>
      )}

      <section className="stack" aria-labelledby="recent">
        <div className="section-head">
          <h2 id="recent">{t('Recent')}</h2>
          <Link to={to('records')} className="small">
            {t('All records')}
          </Link>
        </div>
        {docs.isLoading && <SkeletonCard lines={3} />}
        {docs.data && !recent.length && <p className="muted">{t('Nothing uploaded yet. Reports you add show here while they’re read.')}</p>}
        {recent.length > 0 && (
          <ul className="card list doc-list">
            {recent.map((d) => (
              <li key={d.id}>
                <div className="list-row doc-row">
                  <span className={`doc-icon is-${d.status}`} aria-hidden="true">
                    <Icon name={d.status === 'failed' ? 'warn' : 'file'} />
                  </span>
                  <span className="grow stack" style={{ gap: 2 }}>
                    <span className="strong truncate">{d.lab_name || d.title || d.filename}</span>
                    <span className="small">
                      <DocStatusLine d={d} />
                      {d.collected_on ? <span className="muted"> · {date(d.collected_on)}</span> : null}
                    </span>
                    {d.status !== 'failed' && d.import_note?.[0] && <span className="small muted">{d.import_note[0]}</span>}
                  </span>
                  {d.status !== 'queued' && d.status !== 'processing' && (
                    <Link to={to(`review/${d.id}`)} className={`btn btn-sm ${d.status === 'review' ? 'btn-dark' : ''}`}>
                      {d.status === 'review' ? t('Review') : t('Open')}
                    </Link>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
