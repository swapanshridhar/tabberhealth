import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api, errorMessage } from '@/api/client';
import { invalidatePerson, keys, useMeds } from '@/api/hooks';
import type { Medication, MedIn, Visit, VisitAfter } from '@/api/types';
import { Button, Dialog, Field, Icon } from '@/components/ui';
import { useUpload } from '@/components/upload/Upload';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';
import { useToast } from '@/lib/toast';
import { ChangeDoseDialog, MedDialog, StopDialog } from '../meds/MedDialogs';
import { VisitDialog, type VisitBody } from './VisitDialog';

const afterKey = (pid: string, vid: string) => ['visit-after', pid, vid] as const;
const named = (m: Medication) => `${m.name}${m.dose ? ` ${m.dose}` : ''}`;

/**
 * What came of a visit: a diagnosis, medicines started, changed or stopped, the next visit. Each is kept where it
 * belongs, a diagnosis in Profile and a medicine in Medicines, with this doctor and the visit's day filled in, so
 * Medicines always knows what's current and what's past. This card gathers them.
 */
export function AfterVisit({ visit, pid, personName, canEdit }: { visit: Visit; pid: string; personName: string; canEdit: boolean }) {
  const qc = useQueryClient();
  const toast = useToast();
  const upload = useUpload();
  const { t, date } = useI18n();
  const day = isoDay(new Date(visit.at));
  const after = useQuery({ queryKey: afterKey(pid, visit.id), queryFn: () => api.get<VisitAfter>(`/people/${pid}/visits/${visit.id}/after`) });
  const meds = useMeds(pid);
  const current = meds.data?.current ?? [];
  const [diagnosis, setDiagnosis] = useState({ name: '', detail: '' });
  const [busy, setBusy] = useState(false);
  const [starting, setStarting] = useState(false);
  const [choosing, setChoosing] = useState<'change' | 'stop' | null>(null);
  const [changing, setChanging] = useState<Medication | null>(null);
  const [stopping, setStopping] = useState<Medication | null>(null);
  const [booking, setBooking] = useState(false);
  const here = useRef<HTMLElement>(null);
  const { hash } = useLocation();
  useEffect(() => {
    if (hash === '#after') here.current?.scrollIntoView({ block: 'start' });
  }, [hash]);
  const preset = useMemo<Partial<MedIn>>(
    () => ({ prescriber: visit.provider, started_on: day, visit_id: visit.id, reason: after.data?.diagnoses[0]?.name ?? '' }),
    [visit.provider, visit.id, day, after.data?.diagnoses],
  );
  const next = useMemo(() => ({ provider: visit.provider, specialty: visit.specialty, reason: 'Follow-up' }), [visit.provider, visit.specialty]);

  const refresh = () => {
    qc.invalidateQueries({ queryKey: afterKey(pid, visit.id) });
    for (const k of [keys.meds(pid), keys.profile(pid), keys.doctors(pid), keys.visits(pid)]) qc.invalidateQueries({ queryKey: k });
    invalidatePerson(qc, pid);
  };
  const run = async (what: () => Promise<unknown>, done: string) => {
    try {
      await what();
      toast.show(done);
      refresh();
    } catch (e) {
      toast.error(errorMessage(e));
      throw e;
    }
  };
  const addDiagnosis = async () => {
    if (!diagnosis.name.trim()) return;
    setBusy(true);
    try {
      await run(
        () =>
          api.post(`/people/${pid}/profile`, {
            kind: 'condition',
            name: diagnosis.name.trim(),
            detail: diagnosis.detail.trim() || null,
            date_from: day,
            diagnosed_by: visit.provider,
            visit_id: visit.id,
          }),
        t('Diagnosis added to Profile'),
      );
      setDiagnosis({ name: '', detail: '' });
    } catch {
      /* said in the toast */
    } finally {
      setBusy(false);
    }
  };

  const a = after.data;
  const nothing = a && !a.diagnoses.length && !a.started.length && !a.changed.length && !a.stopped.length;
  return (
    <section id="after" ref={here} className="card card-pad stack" aria-labelledby="va">
      <div className="section-head">
        <h2 id="va">{t('After the visit')}</h2>
        <span className="muted small">{t('what the doctor found and changed, kept in Profile and Medicines')}</span>
      </div>

      {!!a?.notes?.length && (
        <div className="stack-sm" role="group" aria-labelledby="va-notes">
          <h3 id="va-notes" className="wc-h3">
            {t('The hospital’s notes')}
          </h3>
          {a.notes.map((n) => (
            <p key={n.id} className="after-line">
              <Link to={`/p/${pid}/review/${n.id}`} className="strong">
                {n.title}
              </Link>
              {n.by ? <span className="muted"> · {t('by {name}', { name: n.by })}</span> : null}
            </p>
          ))}
        </div>
      )}

      <div className="stack-sm" role="group" aria-labelledby="va-dx">
        <h3 id="va-dx" className="wc-h3">
          {t('Diagnosis')}
        </h3>
        {a?.diagnoses.map((d) => (
          <p key={d.id} className="after-line">
            <span className="strong">{d.name}</span>
            {d.detail ? <span className="muted"> · {d.detail}</span> : null}
          </p>
        ))}
        {canEdit && (
          <form
            className="row-wrap after-add"
            onSubmit={(e) => {
              e.preventDefault();
              void addDiagnosis();
            }}
          >
            <Field label={t('What was diagnosed')}>
              <input className="input" value={diagnosis.name} placeholder={t('For example high cholesterol')} onChange={(e) => setDiagnosis({ ...diagnosis, name: e.target.value })} />
            </Field>
            <Field label={t('Detail')}>
              <input className="input" value={diagnosis.detail} placeholder={t('Optional')} onChange={(e) => setDiagnosis({ ...diagnosis, detail: e.target.value })} />
            </Field>
            <Button type="submit" busy={busy} disabled={!diagnosis.name.trim()}>
              {t('Add diagnosis')}
            </Button>
          </form>
        )}
      </div>

      <div className="stack-sm" role="group" aria-labelledby="va-meds">
        <h3 id="va-meds" className="wc-h3">
          {t('Medicines')}
        </h3>
        {a?.started.map((m) => (
          <p key={m.id} className="after-line">
            <span className="strong">{t('Started {name}', { name: named(m) })}</span>
            <span className="muted">
              {m.started_on ? ` · ${t('from {date}', { date: date(m.started_on) })}` : ''}
              {m.stopped_on ? ` · ${t('stops {date}', { date: date(m.stopped_on) })}` : ''}
            </span>
          </p>
        ))}
        {a?.changed.map((m) => (
          <p key={m.id} className="after-line">
            <span className="strong">{m.dose ? t('{name} changed to {dose}', { name: m.name, dose: m.dose }) : t('{name} changed', { name: m.name })}</span>
          </p>
        ))}
        {a?.stopped.map((m) => (
          <p key={m.id} className="after-line">
            <span className="strong">{t('Stopped {name}', { name: named(m) })}</span>
            {m.stop_reason ? <span className="muted"> · {m.stop_reason}</span> : null}
          </p>
        ))}
        {canEdit && (
          <div className="row-wrap">
            <Button size="sm" icon="plus" onClick={() => setStarting(true)}>
              {t('Start a medicine')}
            </Button>
            <Button size="sm" variant="ghost" disabled={!current.length} onClick={() => setChoosing('change')}>
              {t('Change a dose')}
            </Button>
            <Button size="sm" variant="ghost" disabled={!current.length} onClick={() => setChoosing('stop')}>
              {t('Stop a medicine')}
            </Button>
          </div>
        )}
      </div>

      {nothing && !canEdit && <p className="muted small">{t('Nothing recorded from this visit.')}</p>}

      {canEdit && (
        <div className="after-grid">
          <button type="button" className="after-item" onClick={() => setBooking(true)}>
            <Icon name="visits" />
            <span className="stack" style={{ gap: 0 }}>
              <span className="strong">{t('Book the next visit')}</span>
              <span className="small muted">{t('With {name}, for the date they gave', { name: visit.provider })}</span>
            </span>
          </button>
          <button type="button" className="after-item" onClick={() => upload.open(undefined, pid)}>
            <Icon name="upload" />
            <span className="stack" style={{ gap: 0 }}>
              <span className="strong">{t('Documents you received')}</span>
              <span className="small muted">{t('Reports, letters, prescriptions')}</span>
            </span>
          </button>
        </div>
      )}

      <MedDialog
        open={starting}
        preset={preset}
        personName={personName}
        onClose={() => setStarting(false)}
        onSave={(v) => run(() => api.post(`/people/${pid}/medications`, v), t('{name} added to Medicines', { name: v.name }))}
      />
      <Dialog open={!!choosing} onClose={() => setChoosing(null)} title={choosing === 'stop' ? t('Which medicine was stopped?') : t('Which medicine changed?')}>
        <div className="stack-sm">
          {current.map((m) => (
            <Button
              key={m.id}
              variant="ghost"
              block
              onClick={() => {
                setChoosing(null);
                if (choosing === 'stop') setStopping(m);
                else setChanging(m);
              }}
            >
              {named(m)}
            </Button>
          ))}
        </div>
      </Dialog>
      <ChangeDoseDialog
        med={changing}
        defaultOn={day}
        onClose={() => setChanging(null)}
        onSave={(v) => run(() => api.post(`/people/${pid}/medications/${changing!.id}/change`, { ...v, visit_id: visit.id }), t('Dose changed in Medicines'))}
      />
      <StopDialog
        med={stopping}
        defaultOn={day}
        onClose={() => setStopping(null)}
        onSave={(v) => run(() => api.post(`/people/${pid}/medications/${stopping!.id}/stop`, { ...v, visit_id: visit.id }), t('Stopped in Medicines'))}
      />
      <VisitDialog
        open={booking}
        preset={next}
        personName={personName}
        onClose={() => setBooking(false)}
        onSave={(b: VisitBody) => run(() => api.post(`/people/${pid}/visits`, b), t('Next visit added'))}
      />
    </section>
  );
}
