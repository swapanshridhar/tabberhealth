import { useEffect, useState } from 'react';
import type { MedFood, MedIn, MedKind, MedSchedule, Medication } from '@/api/types';
import { Button, Dialog, Field, FormError, Segmented, Switch } from '@/components/ui';
import { isoDay } from '@/lib/format';
import { useI18n } from '@/lib/i18n';

/** An offline list of common medicine names (generic and brands, US and India). Free text always works. */
export const MED_NAMES = [
  'Amlodipine', 'Atorvastatin', 'Rosuvastatin', 'Simvastatin', 'Ezetimibe', 'Metformin', 'Glimepiride', 'Gliclazide',
  'Sitagliptin', 'Empagliflozin', 'Dapagliflozin', 'Semaglutide', 'Tirzepatide', 'Insulin glargine', 'Levothyroxine',
  'Thyronorm', 'Eltroxin', 'Synthroid', 'Lisinopril', 'Ramipril', 'Losartan', 'Telmisartan', 'Olmesartan', 'Valsartan',
  'Hydrochlorothiazide', 'Chlorthalidone', 'Indapamide', 'Furosemide', 'Spironolactone', 'Metoprolol', 'Bisoprolol',
  'Carvedilol', 'Nebivolol', 'Aspirin', 'Clopidogrel', 'Apixaban', 'Rivaroxaban', 'Warfarin', 'Omeprazole',
  'Pantoprazole', 'Esomeprazole', 'Rabeprazole', 'Famotidine', 'Paracetamol', 'Acetaminophen', 'Ibuprofen',
  'Naproxen', 'Dolo 650', 'Crocin', 'Cetirizine', 'Levocetirizine', 'Montelukast', 'Fexofenadine', 'Salbutamol',
  'Budesonide', 'Allopurinol', 'Febuxostat', 'Sertraline', 'Escitalopram', 'Fluoxetine', 'Amitriptyline',
  'Gabapentin', 'Pregabalin', 'Alendronate', 'Prednisone', 'Prednisolone', 'Tamsulosin', 'Finasteride',
  'Vitamin D3 (cholecalciferol)', 'Vitamin B12 (methylcobalamin)', 'Folic acid', 'Iron (ferrous sulfate)',
  'Calcium carbonate', 'Magnesium', 'Omega-3 fish oil', 'Multivitamin', 'Zinc', 'Shelcal', 'Uprise-D3',
];

export const STANDARD_TIMES: { value: string; label: string }[] = [
  { value: '08:00', label: 'Morning' },
  { value: '14:00', label: 'Afternoon' },
  { value: '19:00', label: 'Evening' },
  { value: '21:00', label: 'Night' },
];

export const KIND_LABEL: Record<MedKind, string> = {
  rx: 'Prescription',
  otc: 'Over the counter',
  supplement: 'Supplement',
};

export function TimesPicker({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const [custom, setCustom] = useState('');
  const { t: tr, slot } = useI18n();
  const toggle = (t: string) => onChange(value.includes(t) ? value.filter((x) => x !== t) : [...value, t].sort());
  const extra = value.filter((v) => !STANDARD_TIMES.some((s) => s.value === v));
  return (
    <fieldset className="times-pick">
      <legend className="label">{tr('When')}</legend>
      <div className="row-wrap">
        {STANDARD_TIMES.map((t) => (
          <button key={t.value} type="button" className="filter-chip" aria-pressed={value.includes(t.value)} onClick={() => toggle(t.value)}>
            {tr(t.label)} <span className="num">{t.value}</span>
          </button>
        ))}
        {extra.map((t) => (
          <button key={t} type="button" className="filter-chip" aria-pressed onClick={() => toggle(t)} aria-label={tr('Remove {time}', { time: t })}>
            {slot(t)} ✕
          </button>
        ))}
      </div>
      <div className="row" style={{ gap: 8 }}>
        <label className="sr-only" htmlFor="custom-time">
          {tr('Another time')}
        </label>
        <input id="custom-time" type="time" className="input input-sm" style={{ maxWidth: 140 }} value={custom} onChange={(e) => setCustom(e.target.value)} />
        <Button
          size="sm"
          disabled={!custom}
          onClick={() => {
            if (custom && !value.includes(custom)) onChange([...value, custom].sort());
            setCustom('');
          }}
        >
          {tr('Add time')}
        </Button>
      </div>
      <span className="hint">{tr('One time for once a day, two for twice a day.')}</span>
    </fieldset>
  );
}

type Often = 'daily' | MedSchedule['kind'] | 'as_needed';

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const EVERY = [2, 3, 4, 5, 6, 7, 10, 14, 21, 28, 30, 60, 90];

/** How often a dose is due, and at what times. */
function HowOften({
  schedule,
  times,
  onChange,
}: {
  schedule?: MedSchedule | null;
  times: string[];
  onChange: (schedule: MedSchedule | null, times: string[]) => void;
}) {
  const often: Often = schedule?.kind ?? (times.length ? 'daily' : 'as_needed');
  const { t } = useI18n();
  const pick = (next: Often) => {
    const t = times.length ? times : ['08:00'];
    const now = new Date();
    if (next === 'as_needed') onChange(null, []);
    else if (next === 'daily') onChange(null, t);
    else if (next === 'weekly') onChange({ kind: 'weekly', days: [(now.getDay() + 6) % 7] }, t);
    else if (next === 'every') onChange({ kind: 'every', every: 2 }, t);
    else onChange({ kind: 'monthly', day: now.getDate() }, t);
  };
  const toggleDay = (s: { kind: 'weekly'; days: number[] }, d: number) => {
    const days = s.days.includes(d) ? s.days.filter((x) => x !== d) : [...s.days, d].sort();
    if (days.length) onChange({ kind: 'weekly', days }, times);
  };
  return (
    <>
      <Field label={t('How often')}>
        <select className="select" value={often} onChange={(e) => pick(e.target.value as Often)}>
          <option value="daily">{t('Every day')}</option>
          <option value="weekly">{t('Some days of the week')}</option>
          <option value="every">{t('Every few days')}</option>
          <option value="monthly">{t('Once a month')}</option>
          <option value="as_needed">{t('As needed')}</option>
        </select>
      </Field>
      {schedule?.kind === 'weekly' && (
        <fieldset className="times-pick">
          <legend className="label">{t('On')}</legend>
          <div className="row-wrap">
            {WEEKDAYS.map((d, i) => (
              <button key={d} type="button" className="filter-chip" aria-pressed={schedule.days.includes(i)} onClick={() => toggleDay(schedule, i)}>
                {t(d)}
              </button>
            ))}
          </div>
        </fieldset>
      )}
      {schedule?.kind === 'every' && (
        <Field label={t('Every')} hint={t('Counted from the day it started.')}>
          <select className="select" value={schedule.every} onChange={(e) => onChange({ kind: 'every', every: Number(e.target.value) }, times)}>
            {EVERY.map((n) => (
              <option key={n} value={n}>
                {t('{n} days', { n })}
              </option>
            ))}
          </select>
        </Field>
      )}
      {schedule?.kind === 'monthly' && (
        <Field label={t('On day')} hint={t('In a shorter month, the last day.')}>
          <select className="select" value={schedule.day} onChange={(e) => onChange({ kind: 'monthly', day: Number(e.target.value) }, times)}>
            {Array.from({ length: 31 }, (_, i) => (
              <option key={i} value={i + 1}>
                {i + 1}
              </option>
            ))}
          </select>
        </Field>
      )}
      {often !== 'as_needed' && <TimesPicker value={times} onChange={(t) => t.length && onChange(schedule ?? null, t)} />}
    </>
  );
}

function FoodPicker({ value, onChange }: { value?: MedFood | null; onChange: (v: MedFood | null) => void }) {
  const { t } = useI18n();
  return (
    <Field label={t('Food')} hint={t('As prescribed, or as the pack says.')}>
      <select className="select" value={value ?? ''} onChange={(e) => onChange((e.target.value || null) as MedFood | null)}>
        <option value="">{t('No instruction')}</option>
        <option value="before">{t('Before food')}</option>
        <option value="with">{t('With food')}</option>
        <option value="after">{t('After food')}</option>
        <option value="empty">{t('On an empty stomach')}</option>
      </select>
    </Field>
  );
}

const blank = (): MedIn => ({
  name: '',
  kind: 'rx',
  dose: '',
  instructions: '',
  times: ['08:00'],
  schedule: null,
  food: null,
  started_on: isoDay(),
  reason: '',
  prescriber: '',
  reminders: true,
  pack_size: null,
  pack_started_on: null,
});

export function fromMed(m: Medication): MedIn {
  return {
    name: m.name,
    kind: m.kind,
    brand: m.brand,
    dose: m.dose ?? '',
    instructions: m.instructions ?? '',
    times: m.times,
    schedule: m.schedule,
    food: m.food,
    started_on: m.started_on,
    stops_on: m.stopped_on && m.stopped_on > isoDay() ? m.stopped_on : null, // a course's planned end
    reason: m.reason ?? '',
    prescriber: m.prescriber ?? '',
    reminders: m.reminders,
    pack_size: m.pack_size,
    pack_started_on: m.pack_started_on,
  };
}

const clean = (v: MedIn): MedIn => ({
  ...v,
  name: v.name.trim(),
  dose: v.dose?.trim() || null,
  instructions: v.instructions?.trim() || null,
  reason: v.reason?.trim() || null,
  prescriber: v.prescriber?.trim() || null,
  started_on: v.started_on || null,
  stops_on: v.stops_on || null,
  pack_started_on: v.pack_started_on || (v.pack_size ? isoDay() : null),
});

/** Add or edit a medicine. */
export function MedDialog({
  open,
  onClose,
  initial,
  preset,
  personName,
  onSave,
}: {
  open: boolean;
  onClose: () => void;
  initial?: Medication | null;
  /** For a new medicine, what's already known: at a visit, who prescribed it and when. */
  preset?: Partial<MedIn>;
  personName: string;
  onSave: (v: MedIn) => Promise<unknown>;
}) {
  const [v, setV] = useState<MedIn>(blank());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t } = useI18n();
  useEffect(() => {
    if (open) {
      setV(initial ? fromMed(initial) : { ...blank(), ...preset });
      setErr(null);
    }
  }, [open, initial, preset]);
  const set = <K extends keyof MedIn>(k: K, val: MedIn[K]) => setV((x) => ({ ...x, [k]: val }));
  const submit = async () => {
    if (!v.name.trim()) {
      setErr(new Error(t('Give the medicine a name.')));
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      await onSave(clean(v));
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
      wide
      title={initial ? t('Edit {name}', { name: initial.name }) : t('Add a medicine')}
      description={
        initial
          ? t('To change the dose, use Change dose instead, so the history is kept.')
          : t('For {name}. Supplements belong here too: the doctor needs both.', { name: personName })
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {initial ? t('Save') : t('Add medicine')}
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
        <Field label={t('Name')} hint={t('Generic or brand name. Pick from the list or type your own.')}>
          <input className="input" list="med-names" value={v.name} onChange={(e) => set('name', e.target.value)} autoFocus required />
        </Field>
        <datalist id="med-names">
          {MED_NAMES.map((n) => (
            <option key={n} value={n} />
          ))}
        </datalist>
        <div className="stack-sm">
          <span className="label">{t('Type')}</span>
          <Segmented<MedKind>
            label={t('Type')}
            value={v.kind}
            onChange={(k) => set('kind', k)}
            options={[
              { value: 'rx', label: t('Prescription') },
              { value: 'otc', label: t('Over the counter') },
              { value: 'supplement', label: t('Supplement') },
            ]}
          />
        </div>
        <div className="form-grid">
          <Field label={t('Dose')} hint={t('For example 10 mg or 2000 IU')}>
            <input className="input" value={v.dose ?? ''} onChange={(e) => set('dose', e.target.value)} />
          </Field>
          <FoodPicker value={v.food} onChange={(f) => set('food', f)} />
        </div>
        <HowOften schedule={v.schedule} times={v.times} onChange={(schedule, times) => setV((x) => ({ ...x, schedule, times }))} />
        <Field label={t('Notes')} hint={t('For example 30 minutes before breakfast, or not with milk')}>
          <input className="input" value={v.instructions ?? ''} onChange={(e) => set('instructions', e.target.value)} />
        </Field>
        <div className="form-grid">
          <Field label={t('Started on')}>
            <input type="date" className="input" value={v.started_on ?? ''} onChange={(e) => set('started_on', e.target.value)} />
          </Field>
          <Field label={t('Stops on')} hint={t('Optional. For a course, such as 7 days of antibiotics')}>
            <input type="date" className="input" value={v.stops_on ?? ''} onChange={(e) => set('stops_on', e.target.value || null)} />
          </Field>
          <Field label={t('Why')} hint={t('For example high cholesterol')}>
            <input className="input" value={v.reason ?? ''} onChange={(e) => set('reason', e.target.value)} />
          </Field>
          <Field label={t('Prescribed by')}>
            <input className="input" value={v.prescriber ?? ''} onChange={(e) => set('prescriber', e.target.value)} />
          </Field>
        </div>
        <Switch
          checked={v.reminders}
          onChange={(b) => set('reminders', b)}
          label={t('Remind me and show it in today’s doses')}
          hint={t('Marking a dose taken is always optional.')}
        />
        <div className="form-grid">
          <Field label={t('Pack size')} hint={t('Tablets or doses in a pack, for refill reminders')}>
            <input
              type="number"
              min={1}
              inputMode="numeric"
              className="input"
              value={v.pack_size ?? ''}
              onChange={(e) => set('pack_size', e.target.value ? Number(e.target.value) : null)}
            />
          </Field>
          <Field label={t('Pack started on')}>
            <input type="date" className="input" value={v.pack_started_on ?? ''} onChange={(e) => set('pack_started_on', e.target.value || null)} />
          </Field>
        </div>
        <FormError error={err} />
        <button type="submit" hidden />
      </form>
    </Dialog>
  );
}

export function ChangeDoseDialog({
  med,
  onClose,
  onSave,
  defaultOn,
}: {
  med: Medication | null;
  /** The day the change is from, such as the day of the visit it was made at. Today if not given. */
  defaultOn?: string;
  onClose: () => void;
  onSave: (v: { dose: string | null; times: string[]; schedule: MedSchedule | null; food: MedFood | null; instructions: string | null; on: string }) => Promise<unknown>;
}) {
  const [dose, setDose] = useState('');
  const [times, setTimes] = useState<string[]>([]);
  const [schedule, setSchedule] = useState<MedSchedule | null>(null);
  const [food, setFood] = useState<MedFood | null>(null);
  const [instr, setInstr] = useState('');
  const [on, setOn] = useState(isoDay());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t, date } = useI18n();
  useEffect(() => {
    if (med) {
      setDose(med.dose ?? '');
      setTimes(med.times);
      setSchedule(med.schedule);
      setFood(med.food);
      setInstr(med.instructions ?? '');
      setOn(defaultOn ?? isoDay());
      setErr(null);
    }
  }, [med, defaultOn]);
  const submit = async () => {
    setBusy(true);
    try {
      await onSave({ dose: dose.trim() || null, times, schedule, food, instructions: instr.trim() || null, on });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={!!med}
      onClose={onClose}
      title={med ? t('Change {name}', { name: med.name }) : t('Change dose')}
      description={
        med
          ? med.started_on
            ? t('Now {dose}, since {date}. The old dose stays in the history.', { dose: med.dose ?? t('no dose recorded'), date: date(med.started_on) })
            : t('Now {dose}. The old dose stays in the history.', { dose: med.dose ?? t('no dose recorded') })
          : undefined
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="primary" busy={busy} onClick={submit}>
            {t('Save change')}
          </Button>
        </>
      }
    >
      <div className="form-grid">
        <Field label={t('New dose')}>
          <input className="input" value={dose} onChange={(e) => setDose(e.target.value)} autoFocus />
        </Field>
        <Field label={t('From')}>
          <input type="date" className="input" value={on} onChange={(e) => setOn(e.target.value)} />
        </Field>
      </div>
      <HowOften
        schedule={schedule}
        times={times}
        onChange={(s, t) => {
          setSchedule(s);
          setTimes(t);
        }}
      />
      <FoodPicker value={food} onChange={setFood} />
      <Field label={t('Notes')}>
        <input className="input" value={instr} onChange={(e) => setInstr(e.target.value)} />
      </Field>
      <FormError error={err} />
    </Dialog>
  );
}

const STOP_REASONS = ['Side effect', 'Finished the course', "Doctor's decision", 'Other'];

export function StopDialog({
  med,
  onClose,
  onSave,
  defaultOn,
}: {
  med: Medication | null;
  defaultOn?: string;
  onClose: () => void;
  onSave: (v: { reason: string; on: string }) => Promise<unknown>;
}) {
  const [reason, setReason] = useState(STOP_REASONS[0]);
  const [other, setOther] = useState('');
  const [on, setOn] = useState(isoDay());
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t } = useI18n();
  useEffect(() => {
    if (med) {
      setReason(STOP_REASONS[0]);
      setOther('');
      setOn(defaultOn ?? isoDay());
      setErr(null);
    }
  }, [med, defaultOn]);
  const submit = async () => {
    setBusy(true);
    try {
      await onSave({ reason: reason === 'Other' ? other.trim() || 'Other' : reason, on });
      onClose();
    } catch (e) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open={!!med}
      onClose={onClose}
      title={med ? t('Stop {name}', { name: med.name }) : t('Stop')}
      description={t('It moves to past medicines and stays on the charts’ medicine lane.')}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>
          <Button variant="dark" busy={busy} onClick={submit}>
            {t('Stop medicine')}
          </Button>
        </>
      }
    >
      <fieldset className="stop-reasons">
        <legend className="label">{t('Why')}</legend>
        {STOP_REASONS.map((r) => (
          <label key={r} className="check">
            <input type="radio" name="stop-reason" checked={reason === r} onChange={() => setReason(r)} />
            {t(r)}
          </label>
        ))}
      </fieldset>
      {reason === 'Other' && (
        <Field label={t('Reason')}>
          <input className="input" value={other} onChange={(e) => setOther(e.target.value)} autoFocus />
        </Field>
      )}
      <Field label={t('Stopped on')}>
        <input type="date" className="input" value={on} onChange={(e) => setOn(e.target.value)} />
      </Field>
      <FormError error={err} />
    </Dialog>
  );
}

export function ConfirmDialog({
  open,
  title,
  body,
  confirm,
  onClose,
  onConfirm,
}: {
  open: boolean;
  title: string;
  body: string;
  confirm: string;
  onClose: () => void;
  onConfirm: () => Promise<unknown>;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const { t } = useI18n();
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            {t('Cancel')}
          </Button>

          <Button
            variant="danger"
            busy={busy}
            onClick={async () => {
              setBusy(true);
              setErr(null);
              try {
                await onConfirm();
                onClose();
              } catch (e) {
                setErr(e);
              } finally {
                setBusy(false);
              }
            }}
          >
            {confirm}
          </Button>
        </>
      }
    >
      <p className="muted">{body}</p>
      <FormError error={err} />
    </Dialog>
  );
}
