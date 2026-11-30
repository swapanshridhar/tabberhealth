import { useEffect, useState } from 'react';
import type { Effort, Workout, WorkoutKind } from '@/api/types';
import { Button, Dialog, Field, FormError, Segmented } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

export const WORKOUT_KINDS: Record<WorkoutKind, string> = {
  walk: 'Walk',
  run: 'Run',
  cycle: 'Cycle',
  swim: 'Swim',
  strength: 'Strength',
  yoga: 'Yoga',
  sport: 'Sport',
  other: 'Other',
};

export interface WorkoutBody {
  kind: WorkoutKind;
  day: string;
  minutes: number;
  distance: number | null;
  distance_unit: 'km' | 'mi' | null;
  effort: Effort | null;
  notes: string | null;
}

const QUICK = [15, 30, 45, 60];

/** Log a workout, or change one. */
export function WorkoutDialog({
  open,
  onClose,
  initial,
  personName,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  initial?: Workout | null;
  personName: string;
  onSave: (b: WorkoutBody) => Promise<unknown>;
}) {
  const { t } = useI18n();
  const [kind, setKind] = useState<WorkoutKind>('walk');
  const [day, setDay] = useState(isoDay());
  const [minutes, setMinutes] = useState('');
  const [distance, setDistance] = useState('');
  const [unit, setUnit] = useState<'km' | 'mi'>('km');
  const [effort, setEffort] = useState<Effort | 'none'>('none');
  const [notes, setNotes] = useState('');
  const [missing, setMissing] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  useEffect(() => {
    if (!open) return;
    setKind(initial?.kind ?? 'walk');
    setDay(initial?.day ?? isoDay());
    setMinutes(initial ? String(initial.minutes) : '');
    setDistance(initial?.distance != null ? String(initial.distance) : '');
    setUnit(initial?.distance_unit ?? 'km');
    setEffort(initial?.effort ?? 'none');
    setNotes(initial?.notes ?? '');
    setMissing(null);
    setErr(null);
  }, [open, initial]);
  const submit = async () => {
    const m = Number(minutes);
    if (!Number.isInteger(m) || m < 1 || m > 1440) return setMissing(t('Say how many minutes, as a whole number.'));
    const dist = distance.trim() ? Number(distance.replace(',', '.')) : null;
    if (dist != null && !(dist > 0)) return setMissing(t('The distance should be a number above 0, or left empty.'));
    if (!day) return setMissing(t('Choose the day.'));
    setMissing(null);
    setBusy(true);
    setErr(null);
    try {
      await onSave({ kind, day, minutes: m, distance: dist, distance_unit: dist != null ? unit : null, effort: effort === 'none' ? null : effort, notes: notes.trim() || null });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={initial ? t('Change this workout') : t('Log exercise')}
      description={initial ? undefined : t('For {name}.', { name: personName })}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {initial ? t('Save') : t('Log it')}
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
        <fieldset className="stack-sm workout-kinds">
          <legend className="label">{t('What')}</legend>
          <div className="row-wrap" style={{ gap: 6 }}>
            {Object.entries(WORKOUT_KINDS).map(([k, v]) => (
              <button key={k} type="button" className="filter-chip" aria-pressed={kind === k} onClick={() => setKind(k as WorkoutKind)}>
                {t(v)}
              </button>
            ))}
          </div>
        </fieldset>
        <div className="form-grid">
          <Field label={t('Day')}>
            <input type="date" className="input" value={day} max={isoDay()} onChange={(e) => setDay(e.target.value)} />
          </Field>
          <Field label={t('Minutes')}>
            <input className="input" type="number" inputMode="numeric" min={1} max={1440} value={minutes} onChange={(e) => setMinutes(e.target.value)} />
          </Field>
        </div>
        <div className="row-wrap" style={{ gap: 6 }} role="group" aria-label={t('Quick minutes')}>
          {QUICK.map((m) => (
            <button key={m} type="button" className="filter-chip" aria-pressed={minutes === String(m)} onClick={() => setMinutes(String(m))}>
              {t('{n} min', { n: m })}
            </button>
          ))}
        </div>
        <div className="form-grid">
          <Field label={t('Distance')} hint={t('If you know it')}>
            <div className="row" style={{ gap: 8 }}>
              <input className="input" inputMode="decimal" value={distance} onChange={(e) => setDistance(e.target.value)} />
              <select className="select" style={{ width: 96 }} value={unit} onChange={(e) => setUnit(e.target.value as 'km' | 'mi')} aria-label={t('Distance in')}>
                <option value="km">km</option>
                <option value="mi">miles</option>
              </select>
            </div>
          </Field>
          <div className="stack-sm">
            <span className="label">{t('How hard it felt')}</span>
            <Segmented
              label={t('How hard it felt')}
              value={effort}
              onChange={setEffort}
              options={[
                { value: 'none', label: t('Not said') },
                { value: 'easy', label: t('Easy') },
                { value: 'moderate', label: t('Moderate') },
                { value: 'hard', label: t('Hard') },
              ]}
            />
          </div>
        </div>
        <Field label={t('Notes')}>
          <textarea className="textarea" rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </Field>
        {missing && (
          <p className="error-text" role="alert">
            {missing}
          </p>
        )}
        <FormError error={err} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}
