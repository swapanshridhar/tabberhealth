import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { keys, useImaging, useScans } from '@/api/hooks';
import type { ImagingStudy } from '@/api/types';
import { Button, Dialog, EmptyState, ErrorState, Icon, PageHeader, PageLoading, Segmented } from '@/components/ui';
import { useUpload } from '@/components/upload/Upload';
import { useAskContext } from '@/lib/ask';
import { useDocumentTitle } from '@/lib/hooks';
import { useI18n } from '@/lib/i18n';
import { usePerson } from '@/lib/person';
import { useToast } from '@/lib/toast';
import { HeldScanCard } from './imaging/HeldScans';
import { ImportProgress, ImportScans } from './imaging/ImportScans';
import { FollowUp } from './imaging/FollowUp';
import { DetailsList } from './imaging/DetailsList';
import { ReportNotes } from './imaging/ReportNotes';
import { MODALITIES, StudyDialog, type StudyBody } from './imaging/StudyDialog';
import { StudyText } from './imaging/StudyText';
import { ReminderDialog } from './reminders/ReminderDialog';
import './imaging/imaging.css';

function Row({
  s,
  to,
  canEdit,
  linkedTo,
  onEdit,
  onDelete,
  onConfirm,
  onRemovePictures,
  onRemind,
  onNotes,
}: {
  s: ImagingStudy;
  to: (sub: string) => string;
  canEdit: boolean;
  /** Arrived here from this scan's reminder. */
  linkedTo: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onConfirm: () => void;
  onRemovePictures: () => void;
  onRemind: () => void;
  onNotes: (b: { my_understanding: string | null; doctor_said: string | null }) => Promise<unknown>;
}) {
  const [open, setOpen] = useState(linkedTo);
  const { t, tn, date } = useI18n();
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (linkedTo) ref.current?.scrollIntoView({ block: 'center' });
  }, [linkedTo]);
  const pending = s.status === 'pending';
  const hasWords = s.findings || s.impression || s.follow_up;
  const images = s.pictures.reduce((n, p) => n + p.images, 0);
  const series = s.pictures.reduce((n, p) => n + p.series, 0);
  return (
    <li ref={ref} className="scan-row">
      <button type="button" className="scan-head" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        <Icon name="scan" size={22} />
        <span className="grow stack" style={{ gap: 2, minWidth: 0 }}>
          <span className="strong">
            {t(s.modality_name)}
            {s.body_part ? <span className="muted"> · {s.body_part}</span> : null}
          </span>
          <span className="small muted">
            {[s.studied_on ? date(s.studied_on) : t('No date'), s.facility, images ? `${tn(series, '1 series', '{n} series')}, ${tn(images, '1 image', '{n} images')}` : null]
              .filter(Boolean)
              .join(' · ')}
          </span>
          {!open && s.impression ? <span className="small scan-preview">{s.impression}</span> : null}
        </span>
        {pending && <span className="badge">{t('To check')}</span>}
        <Icon name={open ? 'chevronDown' : 'chevronRight'} size={18} />
      </button>
      <FollowUp s={s} canEdit={canEdit} to={to} onRemind={onRemind} />
      {open && (
        <div className="scan-body stack">
          {hasWords ? (
            <StudyText study={s} />
          ) : (
            <p className="muted small">
              {images
                ? t('From the scan’s files: the type, date and place are as they’re printed in them. The radiologist’s words aren’t here yet.')
                : t('Nothing from the report is here yet.')}
            </p>
          )}
          <DetailsList
            details={{ clinic: s.facility, address: s.clinic_address, performedBy: s.performed_by, orderedBy: s.ordered_by, orderedOn: s.ordered_on }}
            toCheck={s.details_to_check}
          />
          <ReportNotes notes={s} canEdit={canEdit} onSave={onNotes} />
          {pending && !s.document_id && canEdit && (
            <p className="small muted">{t('Checking it adds it to the timeline and lets Ask know of it. Ask only ever sees these words, never the images.')}</p>
          )}
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            {s.pictures.map((p, i) => (
              <Link key={p.id} to={to(`imaging/view/${p.id}`)} className="btn btn-sm btn-dark">
                <Icon name="scan" size={18} />
                {s.pictures.length > 1 ? t('Look at the images ({n})', { n: i + 1 }) : t('Look at the images')}
              </Link>
            ))}
            {pending && !s.document_id && canEdit && (
              <Button size="sm" variant="ok" icon="check" onClick={onConfirm}>
                {t('Looks right')}
              </Button>
            )}
            {s.document_id && (
              <Link to={to(`review/${s.document_id}`)} className="btn btn-sm btn-dark">
                {pending ? t('Check it against the report') : t('Open the report')}
              </Link>
            )}
            {canEdit && (
              <Button size="sm" variant="ghost" icon="edit" onClick={onEdit}>
                {t('Edit')}
              </Button>
            )}
            {canEdit && !s.document_id && (
              <Button size="sm" variant="ghost" icon="trash" onClick={onDelete}>
                {t('Delete')}
              </Button>
            )}
            {canEdit && s.document_id && images > 0 && (
              <Button size="sm" variant="ghost" icon="trash" onClick={onRemovePictures}>
                {t('Remove the images')}
              </Button>
            )}
          </div>
        </div>
      )}
    </li>
  );
}

export default function Imaging() {
  const { person, canEdit, to } = usePerson();
  const pid = person.id;
  const { t, date } = useI18n();
  useDocumentTitle(`${t('Tests and scans')} · ${person.name}`);
  useAskContext({ label: t('Tests and scans'), context: 'imaging', placeholder: t('Ask what a word in a report means…') });
  const q = useImaging(pid);
  const scans = useScans(pid);
  const upload = useUpload();
  const qc = useQueryClient();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const [kind, setKind] = useState('all');
  const [editing, setEditing] = useState<ImagingStudy | null>(null);
  const [deleting, setDeleting] = useState<ImagingStudy | null>(null);
  const [removing, setRemoving] = useState<ImagingStudy | null>(null);
  const importing = params.get('import') === '1';
  const [reminding, setReminding] = useState<ImagingStudy | null>(null);
  const adding = params.get('add') === '1';

  if (q.isLoading) return <div className="main-inner"><PageLoading /></div>;
  if (q.error) return <div className="main-inner"><ErrorState error={q.error} retry={() => q.refetch()} /></div>;
  const studies = q.data?.studies ?? [];
  const present = [...new Set(studies.map((s) => s.modality))];
  const shown = kind === 'all' ? studies : studies.filter((s) => s.modality === kind);

  const changed = () => {
    qc.invalidateQueries({ queryKey: keys.imaging(pid) });
    qc.invalidateQueries({ queryKey: ['scans', pid] });
    qc.invalidateQueries({ queryKey: keys.timeline(pid) });
    qc.invalidateQueries({ queryKey: keys.today(pid) });
    qc.invalidateQueries({ queryKey: keys.reminders(pid) });
    qc.invalidateQueries({ queryKey: keys.doctors(pid) });
  };
  const add = async (b: StudyBody) => {
    const out = await api.post<{ reminder: { due_on: string } | null }>(`/people/${pid}/imaging`, b);
    changed();
    toast.show(out.reminder ? t('Scan added. Reminder set for {date}', { date: date(out.reminder.due_on) }) : t('Scan added'));
  };
  const closeAdd = () => {
    const p = new URLSearchParams(params);
    p.delete('add');
    p.delete('import');
    setParams(p, { replace: true });
    changed();
  };
  const confirmStudy = async (s: ImagingStudy) => {
    try {
      const out = await api.post<{ reminder: { due_on: string } | null }>(`/people/${pid}/imaging/${s.id}/confirm`);
      changed();
      toast.show(out.reminder ? t('Saved. Reminder set for {date}', { date: date(out.reminder.due_on) }) : t('Saved'));
    } catch (e) {
      toast.error(errorMessage(e));
    }
  };
  const held = scans.data?.held ?? [];
  const recent = (scans.data?.imports ?? []).filter((i) => i.status !== 'receiving');
  const deletingImages = deleting ? deleting.pictures.reduce((n, p) => n + p.images, 0) : 0;

  return (
    <div className="main-inner">
      <PageHeader
        title={t('Tests and scans')}
        sub={t("{name}'s X-rays, MRIs, ECGs and other tests, newest first", { name: person.name })}
        actions={
          canEdit && (
            <div className="row-wrap" style={{ gap: 8 }}>
              <Button icon="upload" onClick={() => upload.open(undefined, pid, 'imaging')}>
                {t('Upload')}
              </Button>
              <Button icon="scan" onClick={() => setParams({ import: '1' })}>
                {t('Import a CD')}
              </Button>
              <Button variant="primary" icon="plus" onClick={() => setParams({ add: '1' })}>
                {t('Add test or scan')}
              </Button>
            </div>
          )
        }
      />
      <p className="small muted">
        {t('TabberHealth keeps your tests and scans and copies what the report says. It doesn’t look at the images or say what they mean: that’s for your doctor.')}
      </p>

      {held.length > 0 && (
        <section className="scan-held" aria-label={t('Waiting for you')}>
          {held.map((h) => (
            <HeldScanCard key={h.id} s={h} />
          ))}
        </section>
      )}

      {canEdit &&
        recent.map((i) => (
          <section key={i.id} className="card card-pad stack-sm" aria-label={t('Imported scan images')}>
            <div className="spread">
              <strong>{i.status === 'done' ? t('Imported') : i.status === 'failed' ? t('Import stopped') : t('Importing scan images')}</strong>
              {(i.status === 'done' || i.status === 'failed') && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={async () => {
                    await api.del(`/people/${pid}/scan-imports/${i.id}`).catch(() => undefined);
                    changed();
                  }}
                >
                  {t('Dismiss')}
                </Button>
              )}
            </div>
            <ImportProgress imp={i} personName={person.name} viewTo={(id) => to(`imaging/view/${id}`)} onClose={() => undefined} />
          </section>
        ))}

      {present.length > 1 && (
        <div className="scan-filter">
          <Segmented
            size="sm"
            label={t('Which tests and scans')}
            value={kind}
            onChange={setKind}
            options={[{ value: 'all', label: t('All') }, ...present.map((m) => ({ value: m, label: MODALITIES[m] ? t(MODALITIES[m]) : m }))]}
          />
        </div>
      )}

      {shown.length ? (
        <ul className="card list">
          {shown.map((s) => (
            <Row
              key={s.id}
              s={s}
              to={to}
              canEdit={canEdit}
              linkedTo={params.get('scan') === s.id}
              onEdit={() => setEditing(s)}
              onDelete={() => setDeleting(s)}
              onConfirm={() => confirmStudy(s)}
              onRemovePictures={() => setRemoving(s)}
              onRemind={() => setReminding(s)}
              onNotes={async (b) => {
                await api.put(`/people/${pid}/imaging/${s.id}/notes`, b);
                changed();
              }}
            />
          ))}
        </ul>
      ) : (
        <EmptyState
          title={t('No tests or scans yet')}
          icon="scan"
          action={
            canEdit ? (
              <div className="row-wrap" style={{ justifyContent: 'center' }}>
                <Button variant="primary" icon="upload" onClick={() => upload.open(undefined, pid, 'imaging')}>
                  {t('Upload a report')}
                </Button>
                <Button icon="scan" onClick={() => setParams({ import: '1' })}>
                  {t('Import a CD')}
                </Button>
              </div>
            ) : undefined
          }
        >
          {t('Upload a report and its date, type and words are copied here for you to check. Import a scan CD to look at its images. Or add one by hand.')}
        </EmptyState>
      )}

      <StudyDialog open={canEdit && adding} personName={person.name} onClose={closeAdd} onSave={add} />
      <ImportScans open={canEdit && importing} onClose={closeAdd} />
      <Dialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        title={t('Remove these images?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              {t('Keep them')}
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  for (const p of removing?.pictures ?? []) await api.del(`/people/${pid}/scans/${p.id}`);
                  changed();
                } catch (e) {
                  toast.error(errorMessage(e));
                }
                setRemoving(null);
              }}
            >
              {t('Remove')}
            </Button>
          </>
        }
      >
        <p className="muted">{t('The scan’s record and its report stay. The images are deleted, and this can’t be undone.')}</p>
      </Dialog>
      <StudyDialog
        open={!!editing}
        initial={editing}
        personName={person.name}
        onClose={() => setEditing(null)}
        onSave={async (b) => {
          await api.put(`/people/${pid}/imaging/${editing?.id}`, b);
          changed();
        }}
      />
      <ReminderDialog
        open={!!reminding}
        title={t('Set a reminder')}
        description={t('It goes on the Reminders page. Change the words or the date if you like.')}
        initial={
          reminding
            ? {
                text: t('{what} follow-up: {text}', { what: t(reminding.modality_name), text: reminding.follow_up ?? '' }).slice(0, 300),
                due_on: reminding.follow_up_status?.due_on ?? null,
              }
            : undefined
        }
        saveLabel={t('Set reminder')}
        onClose={() => setReminding(null)}
        onSave={async (text, due_on) => {
          await api.post(`/people/${pid}/reminders`, { text, due_on, imaging_study_id: reminding?.id });
          changed();
          toast.show(t('Reminder set for {date}', { date: date(due_on) }));
        }}
      />
      <Dialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        title={t('Delete this scan?')}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDeleting(null)}>
              {t('Keep it')}
            </Button>
            <Button
              variant="danger"
              onClick={async () => {
                try {
                  await api.del(`/people/${pid}/imaging/${deleting?.id}`);
                  changed();
                } catch (e) {
                  toast.error(errorMessage(e));
                }
                setDeleting(null);
              }}
            >
              {t('Delete')}
            </Button>
          </>
        }
      >
        <p className="muted">
          {[
            deleting?.follow_up_status?.reminder ? t('Its reminder stays on the Reminders page.') : null,
            deletingImages === 1 ? t('Its image is deleted too.') : deletingImages ? t('Its {n} images are deleted too.', { n: deletingImages.toLocaleString() }) : null,
            t('This can’t be undone.'),
          ]
            .filter(Boolean)
            .join(' ')}
        </p>
      </Dialog>
    </div>
  );
}
