import { useEffect, useState } from 'react';
import type { Visit } from '@/api/types';
import { Button, Dialog, Field, FormError } from '@/components/ui';
import { localDateTimeValue } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

export const SPECIALTIES = [
  'General practice',
  'Cardiology',
  'Endocrinology',
  'Nephrology',
  'Gastroenterology',
  'Dermatology',
  'Orthopaedics',
  'Neurology',
  'Gynaecology',
  'Paediatrics',
  'Psychiatry',
  'Ophthalmology',
  'Dentistry',
  'Physiotherapy',
];

export interface VisitBody {
  at: string;
  provider: string;
  referred_by: string | null;
  specialty: string | null;
  reason: string | null;
  notes: string | null;
  followups: Visit['followups'];
}

export function visitBody(v: Visit, patch: Partial<VisitBody> = {}): VisitBody {
  return {
    at: v.at,
    provider: v.provider,
    referred_by: v.referred_by,
    specialty: v.specialty,
    reason: v.reason,
    notes: v.notes,
    followups: v.followups ?? [],
    ...patch,
  };
}

function nextMorning(): Date {
  const d = new Date();
  d.setDate(d.getDate() + 7);
  d.setHours(10, 0, 0, 0);
  return d;
}

/** Add or edit a visit. */
export function VisitDialog({
  open,
  onClose,
  initial,
  preset,
  onSave,
  personName,
}: {
  open: boolean;
  onClose: () => void;
  initial?: Visit | null;
  /** For a new visit, what's already known: the next one with the same doctor. */
  preset?: Partial<Pick<Visit, 'provider' | 'specialty' | 'reason'>>;
  personName: string;
  /** A new visit that already happened can carry its diagnosis; medicines follow on the visit's page. */
  onSave: (b: VisitBody, diagnosis: string) => Promise<unknown>;
}) {
  const { t } = useI18n();
  const [at, setAt] = useState('');
  const [provider, setProvider] = useState('');
  const [referredBy, setReferredBy] = useState('');
  const [specialty, setSpecialty] = useState('');
  const [reason, setReason] = useState('');
  const [diagnosis, setDiagnosis] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (!open) return;
    setAt(localDateTimeValue(initial ? new Date(initial.at) : nextMorning()));
    setProvider(initial?.provider ?? preset?.provider ?? '');
    setReferredBy(initial?.referred_by ?? '');
    setSpecialty(initial?.specialty ?? preset?.specialty ?? '');
    setReason(initial?.reason ?? preset?.reason ?? '');
    setDiagnosis('');
    setErr(null);
  }, [open, initial, preset]);
  const submit = async () => {
    if (!provider.trim()) return setErr(new Error(t('Who is the visit with?')));
    if (!at) return setErr(new Error(t('Choose a date and time.')));
    setBusy(true);
    try {
      const base: VisitBody = initial
        ? visitBody(initial)
        : { at: '', provider: '', referred_by: null, specialty: null, reason: null, notes: null, followups: [] };
      await onSave({
        ...base,
        at: new Date(at).toISOString(),
        provider: provider.trim(),
        referred_by: referredBy.trim() || null,
        specialty: specialty.trim() || null,
        reason: reason.trim() || null,
      }, happened ? diagnosis.trim() : '');
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  const happened = !initial && !!at && new Date(at).getTime() <= Date.now();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={initial ? t('Edit visit') : t('Add a visit')}
      description={initial ? undefined : t('For {name}. TabberHealth builds a prep sheet from everything since the last visit with this doctor.', { name: personName })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {initial ? t('Save') : t('Add visit')}
          </Button>
        </>
      }
    >
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <Field label={t('With')} hint={t('Doctor or clinic, for example Dr Morgan Demo')}>
          <input className="input" value={provider} onChange={(e) => setProvider(e.target.value)} autoFocus />
        </Field>
        <div className="form-grid">
          <Field label={t('When')}>
            <input type="datetime-local" className="input" value={at} onChange={(e) => setAt(e.target.value)} />
          </Field>
          <Field label={t('Specialty')}>
            <input className="input" list="specialties" value={specialty} onChange={(e) => setSpecialty(e.target.value)} />
          </Field>
        </div>
        <datalist id="specialties">
          {SPECIALTIES.map((s) => (
            <option key={s} value={s} />
          ))}
        </datalist>
        <Field label={t('Reason')} hint={t('Optional, for example lipid follow-up')}>
          <input className="input" value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
        <Field label={t('Referred by')} hint={t('Optional. The doctor who sent you to this one')}>
          <input className="input" value={referredBy} onChange={(e) => setReferredBy(e.target.value)} />
        </Field>
        {happened && (
          <Field label={t('Diagnosis')} hint={t('Optional. What the doctor found. It goes into Profile, and medicines come next.')}>
            <input className="input" value={diagnosis} placeholder={t('For example high cholesterol')} onChange={(e) => setDiagnosis(e.target.value)} />
          </Field>
        )}
        {!initial && !happened && (
          <p className="small muted">{t('After the visit, open it to add the diagnosis and any medicines started, changed or stopped.')}</p>
        )}
        <FormError error={err} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
